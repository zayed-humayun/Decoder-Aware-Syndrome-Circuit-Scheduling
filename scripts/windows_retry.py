"""Windows decoded by the hardware's decoder alone.

The window study (scripts/windows.py) decoded every window with BP and, when BP was
stuck, the slow clean-up step (OSD), which the RISC-V decoder cannot run. Here the
windows are decoded with what the RISC-V retry decoder does run: whole-number
BP and, when it is stuck, retries from a fixed table, several side by side.
Nothing else, so this is the whole decoder for a long experiment.

The runs are the same simulated runs as in the window study (same seeds), so the two
can be compared run by run. Two of the window study's policies are decoded again here as the
reference, and their failure counts are checked against the stored ones.

Usage:
    python scripts/windows_retry.py run --code bb72 --p 0.003 0.002 --workers 4
    python scripts/windows_retry.py report
(`run --add` decodes only the policies a stored experiment does not have yet, on the same runs.)
Results: results/windows_retry.json and results/windows_retry.md
"""
import argparse
import json
import multiprocessing as mp
import os
import sys
import time

import numpy as np

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
from das import DecoderSettings, DecodingPuzzle, NoiseModel, cost, get_code, memory_circuit, published_round, wilson_interval  # noqa: E402
from das.retry import RetryPlan, RetrySettings  # noqa: E402
from das.window import PASS_CAP, RETRY_COUNT_KEYS, RetryRule, RetryWindowPlan, RetryWindowPolicy, WindowPlan, WindowPolicy  # noqa: E402
import windows  # noqa: E402
from retries import CODE_LABEL, ORDERS, seed_of  # noqa: E402

JSON_PATH = os.path.join(ROOT, "results", "windows_retry.json")
REPORT_PATH = os.path.join(ROOT, "results", "windows_retry.md")
SETTINGS = RetrySettings()
WIDE = {"bb72": 14, "bb144": 7}  # most retries side by side in 1024-bit registers (the RISC-V retry decoder)
NARROW = 3  # retries side by side in 256-bit registers (72-qubit code), or in one 1024-bit register group of 2
CHIPS = ("spacemit_a100", "spacemit_x60")
REFERENCE_KEYS = windows.COUNT_KEYS + ("oldest_only", "failures", "worse", "better")
KEYS = RETRY_COUNT_KEYS + ("failures", "worse", "better")
LAZY_CLEANUP = "clean-up only if BP's guess leaves the oldest round unexplained"
WHEN = {
    "never": "a retry must explain the whole window",
    "last": "a retry must explain the whole window; if none does, a guess that explains the oldest round is taken",
    "first": "retries only if BP's guess leaves the oldest round unexplained",
}


def spec_list(code_name: str) -> list[dict]:
    """The policies, as plain data (also stored with the results)."""
    d = get_code(code_name).published_distance
    small, wide = d // 3, WIDE[code_name]
    tables = {
        f"one batch of {NARROW}": ("one", NARROW, NARROW), f"one batch of {wide}": ("one", wide, wide),
        f"table of 50, {NARROW} at a time": ("one", NARROW, None), f"table of 50, {wide} at a time": ("one", wide, None),
        f"table of 100, {wide} at a time": ("mixed", wide, None),
    }
    out = []

    def add(window: str, retries: str, oldest: str = "never", small_retries: str | None = None, extra_rounds: int = 0) -> None:
        plan, blocks, budget = tables.get(retries, (None, 1, None))
        more = f"and {extra_rounds} more" if extra_rounds else ""
        out.append({"name": " | ".join(x for x in (window, retries, oldest if plan else "", small_retries or "", more) if x),
                    "window": window, "retries": retries, "oldest": oldest if plan else "", "plan": plan, "blocks": blocks,
                    "budget": budget, "size": d if window.startswith("fixed") else small,
                    "bigger": None if window.startswith("fixed") else d, "small_retries": small_retries, "extra_rounds": extra_rounds})

    fixed, adaptive = f"fixed {d}", f"{small}, then {d} if BP is stuck"
    table, table_of_100 = f"table of 50, {wide} at a time", f"table of 100, {wide} at a time"
    add(fixed, "none")
    for name in (f"one batch of {NARROW}", f"one batch of {wide}", table, table_of_100):
        add(fixed, name, "never")
    add(fixed, table, "last")
    for name in tables:
        add(fixed, name, "first")
    add(adaptive, "none")
    add(adaptive, table, "never")
    for name in tables:
        if name != table_of_100:
            add(adaptive, name, "first")
    add(f"{small} with retries, then {d} if they fail", table, "first", f"one batch of {wide}")
    # the guess must explain the oldest round and the next one or two as well (an acceptance margin)
    add(fixed, table, "first", extra_rounds=1)
    add(fixed, table, "first", extra_rounds=2)
    add(adaptive, table, "first", extra_rounds=1)
    return out


def policy_of(spec: dict) -> RetryWindowPolicy:
    plans = {"one": RetryPlan.one_fault(), "mixed": RetryPlan.mixed(), None: None}
    rule = RetryRule(spec["retries"], plans[spec["plan"]], spec["blocks"], spec["budget"], spec["oldest"] or "never", spec.get("extra_rounds", 0))
    small_rule = RetryRule("BP only")
    if spec["small_retries"]:
        blocks = int(spec["small_retries"].split()[-1])
        small_rule = RetryRule(spec["small_retries"], plans["one"], blocks, blocks)
    return RetryWindowPolicy(spec["name"], spec["size"], rule, spec["bigger"], small_rule)


def references(code_name: str) -> list[WindowPolicy]:
    """Two policies of the window study (BP, then the clean-up step), with its names, and the first one again with the
    rule that BP's own guess is taken when it explains the oldest round."""
    d = get_code(code_name).published_distance
    return [WindowPolicy(f"fixed {d}", d), WindowPolicy(f"{d // 3}, then {d} if BP is stuck", d // 3, d, PASS_CAP),
            WindowPolicy(f"fixed {d} | {LAZY_CLEANUP}", d, oldest=True)]


_W: dict = {}


def _init(code_name: str, order_name: str, basis: str, p: float, rounds: int, only: tuple | None = None) -> None:
    code = get_code(code_name)
    sx, sz = ORDERS[code_name][order_name]
    circuit = memory_circuit(code, published_round(code, sx, sz), rounds, NoiseModel.uniform(p), basis)
    puzzle = DecodingPuzzle.from_circuit(circuit, code)
    _W.update(circuit=circuit, trusted=WindowPlan(puzzle, DecoderSettings(max_iter=PASS_CAP)), references=references(code_name),
              plan=RetryWindowPlan(puzzle, SETTINGS),
              policies=[policy_of(spec) for spec in spec_list(code_name) if only is None or spec["name"] in only])


def _chunk(task: tuple[int, int]) -> dict:
    shots, seed = task
    detectors, actual = _W["circuit"].compile_detector_sampler(seed=seed).sample(shots, separate_observables=True)
    detectors = detectors.astype(np.uint8)
    out = {"reference": {policy.name: dict.fromkeys(REFERENCE_KEYS, 0) for policy in _W["references"]},
           "policies": {policy.name: dict.fromkeys(KEYS, 0) for policy in _W["policies"]}}
    for shot in range(shots):
        syndrome = detectors[shot]
        base = None
        for policy in _W["references"]:
            counts = out["reference"][policy.name]
            failed = bool(np.any(_W["trusted"].decode(syndrome, policy, counts).astype(bool) != actual[shot]))
            counts["failures"] += failed
            base = failed if base is None else base  # the first reference (the window of d rounds) is the yardstick
            counts["worse"] += failed and not base
            counts["better"] += base and not failed
        for policy in _W["policies"]:
            counts = out["policies"][policy.name]
            failed = bool(np.any(_W["plan"].decode(syndrome, policy, counts).astype(bool) != actual[shot]))
            counts["failures"] += failed
            counts["worse"] += failed and not base
            counts["better"] += base and not failed
    return out


def load() -> dict:
    if os.path.exists(JSON_PATH):
        with open(JSON_PATH) as handle:
            return json.load(handle)
    return {"runs": {}}


def run(args) -> None:
    data = load()
    code = get_code(args.code)
    rounds = args.rounds or 5 * code.published_distance
    stored = windows.load()["runs"]
    for p in args.p:
        for order_name in args.orders:
            for number, basis in enumerate(args.bases):
                start = time.time()
                key = f"{args.code}|{order_name}|{basis}|{p}"
                only = None
                if args.add:  # decode only the policies this stored experiment does not have yet, on the same runs
                    block = data["runs"].get(key)
                    if not block or (block["shots"], block["seed"], block["rounds"], block["chunk"]) != (args.shots, args.seed, rounds, args.chunk):
                        print(f"{key}: no stored experiment with these settings; skipped", flush=True)
                        continue
                    have = {spec["name"] for spec in block["specs"]}
                    new_specs = [spec for spec in spec_list(args.code) if spec["name"] not in have]
                    if not new_specs:
                        continue
                    only = tuple(spec["name"] for spec in new_specs)
                sizes = [args.chunk] * (args.shots // args.chunk) + ([args.shots % args.chunk] if args.shots % args.chunk else [])
                tasks = [(size, seed_of(args.seed * 2 + number, index)) for index, size in enumerate(sizes)]
                total = None
                with mp.get_context().Pool(args.workers, initializer=_init, initargs=(args.code, order_name, basis, p, rounds, only)) as pool:
                    for part in pool.imap(_chunk, tasks):
                        if total is None:
                            total = part
                        else:
                            for group in total:
                                for name, counts in part[group].items():
                                    for count, value in counts.items():
                                        total[group][name][count] += value
                if args.add:
                    if total["reference"] != block["reference"]:  # every count of the three reference policies must come out the same
                        print(f"{key}: the reference came out differently; nothing added", flush=True)
                        continue
                    block["policies"].update(total["policies"])
                    block["specs"] += new_specs
                    with open(JSON_PATH, "w") as handle:
                        json.dump(data, handle, indent=1)
                    print(f"{key}: added " + ", ".join(f"{name}: {counts['failures']} failures" for name, counts in total["policies"].items())
                          + f" (reference {list(total['reference'].values())[0]['failures']})  [{time.time() - start:.0f} s]", flush=True)
                    continue
                # the same runs as the window study? Compare the reference policies' failure counts with the stored ones.
                earlier = stored.get(key)
                same = None
                if earlier and (earlier["shots"], earlier["seed"], earlier["rounds"]) == (args.shots, args.seed, rounds):
                    same = all(total["reference"][name][count] == earlier["policies"][name][count]
                               for name in total["reference"] if name in earlier["policies"] for count in windows.COUNT_KEYS + ("failures",))
                data["runs"][key] = {"code": args.code, "order": order_name, "basis": basis, "p": p, "rounds": rounds,
                                     "shots": args.shots, "seed": args.seed, "chunk": args.chunk, "same_runs_as_part_1": same,
                                     "specs": spec_list(args.code), **total}
                with open(JSON_PATH, "w") as handle:
                    json.dump(data, handle, indent=1)
                names = list(total["policies"])
                print(f"{args.code} {order_name} {basis} p={p} ({rounds} rounds, {args.shots} runs): failures reference "
                      f"{list(total['reference'].values())[0]['failures']}, BP only {total['policies'][names[0]]['failures']}, "
                      + ", ".join(f"{name}: {total['policies'][name]['failures']}" for name in names[1:] if "first" in name and "fixed" in name)
                      + f"; same runs as the window study: {same}  [{time.time() - start:.0f} s]", flush=True)
    report()


# --------------------------------------------------------------------------
# what a retry costs, from the measurements of the RISC-V retry decoder
# --------------------------------------------------------------------------
def stage_prices(code_name: str, chip_key: str, blocks: int) -> dict | None:
    """Costs of the retry stages for `blocks` retries side by side, in passes of the first run on the same chip."""
    import retries_riscv
    block = retries_riscv.load().get("puzzles", {}).get(code_name)
    chip = cost.load_timings()["chips"][chip_key]
    log = retries_riscv.find(block["logs"], decoder="slide", vector_bits=chip["vector_bits"], blocks=blocks, rule="mixed") if block else None
    if not log:
        return None
    stage, _ = retries_riscv.stage_costs(log, chip)
    one_pass = stage["first_check"] + stage["first_fault"]
    return {"pass": (stage["batch_check"] + stage["batch_fault"]) / one_pass, "start": (stage["rank"] + stage["spread"]) / one_pass,
            "batch": (stage["batch_setup"] + stage["batch_check"]) / one_pass, "chip": chip["name"]}


def time_units(counts: dict, price: dict | None) -> float | None:
    """Estimated time in units of (one first-run pass over one connection): the first runs, and for the retries the
    passes, the start of the retries (ranking, copying the detectors) and the start of each batch."""
    if counts.get("batch_passes") and price is None:
        return None
    if not counts.get("batch_passes"):
        return counts["work"]
    return (counts["work"] + price["pass"] * counts["batch_work"] + price["start"] * counts["retried_work"]
            + price["batch"] * counts["batches_work"])


# --------------------------------------------------------------------------
# report
# --------------------------------------------------------------------------
def pooled(data: dict, code: str, order_name: str, p: float) -> dict | None:
    """X and Z experiments added together."""
    blocks = [data["runs"].get(f"{code}|{order_name}|{basis}|{p}") for basis in "XZ"]
    blocks = [block for block in blocks if block]
    if not blocks:
        return None
    total = {"shots": sum(block["shots"] for block in blocks), "rounds": blocks[0]["rounds"], "specs": blocks[0]["specs"],
             "same": [block["same_runs_as_part_1"] for block in blocks], "reference": {}, "policies": {}}
    for group in ("reference", "policies"):
        for name, counts in blocks[0][group].items():
            total[group][name] = {key: sum(block[group][name][key] for block in blocks) for key in counts}
    return total


def sign_test(worse: int, better: int) -> float:
    """Two-sided exact test: could `worse` and `better` be the two sides of a fair coin?"""
    from scipy.stats import binomtest
    return binomtest(worse, worse + better, 0.5).pvalue if worse + better else 1.0


def verdict(worse: int, better: int) -> str:
    p = sign_test(worse, better)
    if p >= 0.05:
        return "no clear difference"
    return "worse" if worse > better else "better"


def table(code_name: str, total: dict) -> list[str]:
    rounds, shots = total["rounds"], total["shots"]
    per = lambda x: 1 - (1 - x) ** (1 / rounds)  # noqa: E731
    reference_name = list(total["reference"])[0]
    base_work = total["policies"][total["specs"][0]["name"]]["work"]  # the window of d rounds, BP only
    chips = [key for key in CHIPS if stage_prices(code_name, key, NARROW)]
    names = {key: cost.load_timings()["chips"][key]["name"] for key in chips}
    lines = ["| Window | When BP is stuck | Failures per round | Against the reference: fails where it is right / right where it fails | "
             + " | ".join(f"Time per round, {names[key]}" for key in chips)
             + " | BP stuck | Retries run | Retry fitted | Only the oldest round explained | Nothing accepted |",
             "|---|---|---|---|" + "---|" * len(chips) + "---|---|---|---|---|"]
    for name, counts in total["reference"].items():
        low, high = wilson_interval(counts["failures"], shots)
        window, _, rule = name.partition(" | ")
        note = "the reference" if name == reference_name else rule or "as in the window study"
        against = "" if name == reference_name else f"{counts['worse']} / {counts['better']}: {verdict(counts['worse'], counts['better'])}"
        lines.append(f"| {window} | **the clean-up step** ({note}) | "
                     f"{per(counts['failures'] / shots):.2e} ({per(low):.2e} to {per(high):.2e}) | {against} | "
                     + " | ".join("not possible" for _ in chips) + f" | {100 * counts['cleanup'] / counts['windows']:.1f}% | | | "
                     + (f"{100 * counts['oldest_only'] / counts['windows']:.2f}%" if rule else "") + " | |")
    for spec in total["specs"]:
        c = total["policies"][spec["name"]]
        low, high = wilson_interval(c["failures"], shots)
        when = "nothing: BP's guess is used" if not spec["plan"] else f"{spec['retries']}; {WHEN[spec['oldest']]}"
        if spec.get("extra_rounds"):
            when = when.replace("the oldest round", f"the oldest {1 + spec['extra_rounds']} rounds")
        if spec["small_retries"]:
            when = f"small window: {spec['small_retries']}; big window: {when}"
        cells = []
        for key in chips:
            units = time_units(c, stage_prices(code_name, key, spec["blocks"]) if spec["plan"] else None)
            if spec["small_retries"]:
                units = None  # two batch sizes in one policy: not priced
            cells.append(("not estimated" if spec["small_retries"] else "") if units is None else f"{units / base_work:.2f}")
        w = c["windows"]
        lines.append(
            f"| {spec['window']} | {when} | {per(c['failures'] / shots):.2e} ({per(low):.2e} to {per(high):.2e}) | "
            f"{c['worse']} / {c['better']}: {verdict(c['worse'], c['better'])} | " + " | ".join(cells)
            + f" | {100 * c['stuck'] / w:.1f}% | {100 * c['retried'] / w:.1f}% | {100 * c['rescued'] / w:.1f}% | "
            f"{100 * c['oldest_only'] / w:.2f}% | {100 * c['gave_up'] / w:.2f}% |")
    return lines


def report() -> None:
    data = load()
    L = [
        "# Windows decoded by the hardware's decoder alone",
        "",
        "The window study (`results/windows.md`) decoded every window with BP and, when BP was stuck, the slow clean-up step",
        "(OSD). The RISC-V decoder cannot run that step. Here every window is decoded with what the RISC-V retry decoder",
        "does run: whole-number BP (at most 100 passes) and, when it is stuck, retries from a fixed table, several",
        "side by side in the vector registers (at most 60 passes each). Nothing else. This joins the RISC-V decoders and the window study",
        "into one decoder for a long experiment (`das/window.py`, `RetryWindowPlan`).",
        "",
        "## What a window adds to one retry decode",
        "",
        "A window's decisions about its oldest round become final; the rest of the window is decoded again after the",
        "window moves. That gives a stuck window a choice the retry study did not have:",
        "",
        f"- **{WHEN['never'].capitalize()}** (as in the retry study). If none does, BP's guess is used although it does not fit.",
        "- **A guess that explains the oldest round is good enough.** The detectors of the oldest round are the only ones",
        "  never looked at again, and only the decisions that become final touch them. So a guess can be wrong further on",
        "  and still leave nothing behind. In the decoder this is the usual test \"does the guess fit\" restricted to the",
        "  rows of the oldest round: one more mask, no new arithmetic. Two uses of it are tried:",
        f"  - *{WHEN['last']}* (BP's own first, else the first retry's in the order they ran);",
        f"  - *{WHEN['first']}*: if BP's own guess explains the oldest round, it is taken at once and no retry runs.",
        "",
        "  Accepting a window on the part that becomes final is not new: windowed BP-SF decides this way (Wang, Zhao, Li",
        "  and Mueller, arXiv 2610.13879, on a GPU, with 7 rounds becoming final at a time). Sodhani and Parhi (arXiv",
        "  2611.34481) add an acceptance margin: the guess must explain one more round on each side. The rows that say",
        "  \"the oldest 2 rounds\" or \"the oldest 3 rounds\" are that margin here, where one round becomes final at a time.",
        "  New here: the rule on a whole-number vector decoder, compared run by run with the clean-up step, with its cost.",
        "",
        "## How to read the tables",
        "",
        "- The runs are the runs of the window study (same seeds), X and Z experiments added together.",
        "- The trusted decoder and the hardware's decoder differ in more than the clean-up step: the first uses the decoder",
        "  library's BP, the second whole-number BP with the settings of the retry study. A difference between a row and the",
        "  reference is a difference between the two decoders as set up in this project.",
        "- **The reference** is the window study's window of d rounds with the clean-up step. \"Fails where it is right / right where",
        "  it fails\" counts the runs on which a policy and the reference disagree; the word after it says whether that",
        "  split is further from even than chance allows (exact two-sided sign test, 5% level).",
        "- **Time per round** is an estimate, with the window of d rounds and BP only as 1. It adds the first runs",
        "  (connections x passes), the retries (connections x passes x the measured cost of a pass that serves B retries),",
        "  and the stages that happen once per stuck window and once per batch, all from the instruction logs of the RISC-V retry",
        "  decoder. Those were measured on one puzzle per code; using them for windows of other sizes assumes the cost per",
        "  connection is the same. A batch of more retries than a processor's registers hold is left empty.",
        "- **BP stuck**: share of window decodings BP did not solve. **Retries run / Retry fitted**: share where retries",
        "  ran and where one explained the whole window. **Only the oldest round explained**: decisions made final from a",
        "  guess that explains the oldest round but not the whole window. **Nothing accepted**: decisions made final from",
        "  a guess that passed no test (BP's own).",
    ]
    checks = []
    for code_name in ORDERS:
        ps = sorted({block["p"] for block in data["runs"].values() if block["code"] == code_name}, reverse=True)
        for p in ps:
            totals = [(name, pooled(data, code_name, name, p)) for name in ORDERS[code_name]]
            totals = [(name, total) for name, total in totals if total]
            if not totals:
                continue
            L += ["", f"## {CODE_LABEL[code_name].split(',')[0]}, {totals[0][1]['rounds']} rounds, error rate {p}", ""]
            L.append("Runs: " + ", ".join(f"{name} order {total['shots']:,}" for name, total in totals) + ".")
            for name, total in totals:
                L += ["", f"{name.capitalize()} order:", ""] + table(code_name, total)
                checks += total["same"]
    L += ["", "## Are these the runs of the window study?", ""]
    if checks and all(check is True for check in checks):
        L.append(f"Yes. In {'all ' + str(len(checks)) + ' experiments' if len(checks) > 1 else 'the one experiment so far'} the two policies of the window study that were decoded again here give exactly the")
        L.append("failure count and the BP work stored by the window study.")
    else:
        L.append(f"Checked in {sum(check is True for check in checks)} of {len(checks)} experiments (the others have no matching run in the window study"
                 f"{' or differ: ' + str(sum(check is False for check in checks)) + ' differ' if any(check is False for check in checks) else ''}).")
    with open(REPORT_PATH, "w") as handle:
        handle.write("\n".join(L) + "\n")
    print(f"wrote {REPORT_PATH}")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    sub = parser.add_subparsers(dest="command", required=True)
    r = sub.add_parser("run")
    r.add_argument("--code", required=True, choices=list(ORDERS))
    r.add_argument("--p", type=float, nargs="+", required=True)
    r.add_argument("--rounds", type=int, default=None, help="rounds of the experiment (default: 5 x the code distance)")
    r.add_argument("--shots", type=int, default=2000, help="runs per experiment (X and Z each)")
    r.add_argument("--orders", nargs="+", default=["published", "smaller puzzle"])
    r.add_argument("--bases", default="XZ")
    r.add_argument("--workers", type=int, default=os.cpu_count() or 1)
    r.add_argument("--chunk", type=int, default=25, help="runs per seed; the window study used 25 for the 72-qubit code and 10 for the 144-qubit code")
    r.add_argument("--seed", type=int, default=0)
    r.add_argument("--add", action="store_true", help="only decode policies that the stored experiments do not have yet, and add them")
    sub.add_parser("report")
    args = parser.parse_args()
    if args.command == "run":
        run(args)
    else:
        report()


if __name__ == "__main__":
    main()
