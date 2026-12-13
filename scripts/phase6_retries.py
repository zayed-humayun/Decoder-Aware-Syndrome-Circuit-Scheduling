"""Phase 6, part 1: retries instead of the slow clean-up step, in simulation.

Decodes the same simulated runs three ways and counts wrong answers:

* BP alone: the whole-number decoder of Phases 4 and 5 (100 passes).
* BP with retries (das/retry.py, after Wang, Li and Mueller's BP-SF): when BP
  is stuck, up to 100 short retries, each assuming a few of the faults BP kept
  changing its mind about. Any smaller retry budget is judged from the same
  run, because the retries are numbered and a budget of n uses the first n.
* The trusted decoder of Phase 2 (BP, then the slow clean-up step OSD).

It also runs BP alone for 1,000 passes on the runs where BP was stuck, to see
whether simply waiting longer would do the same job.

Usage:
    python scripts/phase6_retries.py run --code bb72 --p 0.003 --shots 20000 --workers 4
    python scripts/phase6_retries.py run --code bb144 --p 0.004 --shots 6000 --workers 4
    python scripts/phase6_retries.py report
Results: results/phase6_retries.json and results/phase6_retries.md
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
from das import DecodingPuzzle, DecoderSettings, NoiseModel, get_code, memory_circuit, published_round, quantize_priors, wilson_interval  # noqa: E402
from das.circuits import PUBLISHED_SX, PUBLISHED_SZ  # noqa: E402
from das.cost import cycles_per_pass, load_timings  # noqa: E402
from das.native import fast_minsum, native_available  # noqa: E402
from das.retry import RetryDecoder, RetrySettings  # noqa: E402
from das.scoring import make_decoder  # noqa: E402

RESULTS = os.path.join(ROOT, "results")
JSON_PATH = os.path.join(RESULTS, "phase6_retries.json")
REPORT_PATH = os.path.join(RESULTS, "phase6_retries.md")


def order(text_x: str, text_z: str) -> tuple:
    def parse(text):
        return tuple(None if ch == "-" else int(ch) for ch in text)
    return parse(text_x), parse(text_z)


# The published order and the best smaller-puzzle order of Phase 3, for each code.
ORDERS = {
    "bb72": {"published": (PUBLISHED_SX, PUBLISHED_SZ), "smaller puzzle": order("-031524", "152403-")},
    "bb144": {"published": (PUBLISHED_SX, PUBLISHED_SZ), "smaller puzzle": order("-051423", "051423-")},
}
CODE_LABEL = {"bb72": "72-qubit code, 6 rounds", "bb144": "144-qubit code, 12 rounds"}
LONG_PASSES = 1000
SETTINGS = RetrySettings()
# Retry policies judged from the same runs: (key, which retries, how many, which one wins).
# "one": every retry assumes a single fault, the candidates in order (as in the paper's simplest test).
# "mixed": retries assuming 1 to 10 faults take turns (the paper's full scheme uses 10 of each = 100).
# "first": the first retry to fit wins. "likely": wait for all and take the most likely guess that fits.
POLICIES = (
    ("one_1", "one", 1, "first"), ("one_3", "one", 3, "first"), ("one_7", "one", 7, "first"), ("one_10", "one", 10, "first"),
    ("one_14", "one", 14, "first"), ("one_20", "one", 20, "first"), ("one_50", "one", 50, "first"),
    ("mixed_10", "mixed", 10, "first"), ("mixed_50", "mixed", 50, "first"), ("mixed_100", "mixed", 100, "first"),
    ("one_14_likely", "one", 14, "likely"), ("one_50_likely", "one", 50, "likely"), ("mixed_100_likely", "mixed", 100, "likely"),
)
# Lanes one puzzle uses in the pattern-aware decoder of Phases 4 and 5 (l x m checks of one kind).
LANES_PER_PUZZLE = {"bb72": 36, "bb144": 72, "bb144_small": 72}  # keys of results/phase5.json
POLICY_LABEL = {
    "one": "{n} retries, one assumed fault each", "mixed": "{n} retries, 1 to 10 assumed faults",
}
POLICY_LABEL_ONE = "1 retry, one assumed fault"

_W: dict = {}


def _init(code_name: str, order_name: str, basis: str, p: float) -> None:
    import stim  # noqa: F401  (imported in the worker)

    code = get_code(code_name)
    sx, sz = ORDERS[code_name][order_name]
    circuit = memory_circuit(code, published_round(code, sx, sz), code.published_distance, NoiseModel.uniform(p), basis)
    puzzle = DecodingPuzzle.from_circuit(circuit, code)
    matrix = puzzle.check_matrix().tocsr()
    confidences = quantize_priors(puzzle.priors())
    _W.update(
        circuit=circuit,
        observables=puzzle.observable_matrix().tocsr().astype(np.int32),
        retry=RetryDecoder(matrix, confidences, SETTINGS),
        long=fast_minsum(matrix, confidences, max_passes=LONG_PASSES),
        trusted=make_decoder(matrix, puzzle.priors(), DecoderSettings()),
        connections=int(matrix.nnz),
    )


def empty_counts() -> dict:
    counts = {
        "shots": 0, "bp_passes": 0, "bp_stuck": 0, "bp_wrong": 0,  # bp_wrong: BP's guess fits but is wrong
        "trusted_failures": 0, "trusted_failures_when_bp_stuck": 0,
        "long_solved": 0, "long_wrong": 0, "long_passes": 0,
        "candidates": 0, "retries_that_fit": 0, "retries_that_fit_and_are_right": 0, "retries_run": 0,
        "seconds": 0.0,
    }
    for key, _, _, _ in POLICIES:
        counts[f"unsolved_{key}"] = 0
        counts[f"wrong_{key}"] = 0
        counts[f"wait_{key}"] = 0  # passes until the winning retry is known
        counts[f"work_{key}"] = 0  # passes summed over the retries that run side by side until then
        counts[f"both_fail_{key}"] = 0  # wrong here and wrong with the trusted decoder
    return counts


def merge(total: dict, part: dict) -> None:
    for key, value in part.items():
        if isinstance(value, list):
            total[key] = [a + b for a, b in zip(total[key], value)]
        else:
            total[key] += value


def _chunk(task: tuple[int, int]) -> dict:
    shots, seed = task
    start = time.perf_counter()
    retry: RetryDecoder = _W["retry"]
    observables = _W["observables"]
    detectors, actual = _W["circuit"].compile_detector_sampler(seed=seed).sample(shots, separate_observables=True)
    detectors = detectors.astype(np.uint8)
    counts = empty_counts()
    counts["shots"] = shots

    def wrong(guess, shot) -> bool:
        return bool(np.any(((observables @ guess.astype(np.int32)) & 1).astype(bool) != actual[shot]))

    for shot in range(shots):
        syndrome = detectors[shot]
        record = retry.decode(syndrome, np.random.default_rng([seed, shot]))
        trusted_wrong = wrong(np.asarray(_W["trusted"].decode(syndrome)), shot)
        counts["trusted_failures"] += trusted_wrong
        counts["bp_passes"] += record.passes
        if record.fits:
            counts["bp_wrong"] += wrong(record.guess, shot)
            continue
        counts["bp_stuck"] += 1
        counts["trusted_failures_when_bp_stuck"] += trusted_wrong
        long_guess, long_passes, long_fits = _W["long"].decode(syndrome)
        counts["long_passes"] += long_passes
        if long_fits:
            counts["long_solved"] += 1
            counts["long_wrong"] += wrong(long_guess, shot)
        counts["candidates"] += int(min(SETTINGS.candidates, (record.flips > 0).sum()))
        fits = record.trial_fits
        right = np.array([g is not None and not wrong(g, shot) for g in record.trial_guess], dtype=bool)
        counts["retries_run"] += len(fits)
        counts["retries_that_fit"] += int(fits.sum())
        counts["retries_that_fit_and_are_right"] += int(right.sum())
        for key, group, budget, rule in POLICIES:
            trials = record.one_fault(budget) if group == "one" else record.mixed(budget)
            winner = record.pick(trials, rule)
            used = record.trial_passes[trials]
            if winner is None:
                counts[f"unsolved_{key}"] += 1
                counts[f"wait_{key}"] += SETTINGS.trial_passes if len(trials) else 0
                counts[f"work_{key}"] += int(used.sum())
                counts[f"both_fail_{key}"] += trusted_wrong
                continue
            counts[f"wrong_{key}"] += not right[winner]
            counts[f"both_fail_{key}"] += trusted_wrong and not right[winner]
            if rule == "first":
                counts[f"wait_{key}"] += int(record.trial_passes[winner])
                counts[f"work_{key}"] += int(np.minimum(used, record.trial_passes[winner]).sum())
            else:
                counts[f"wait_{key}"] += int(used.max())
                counts[f"work_{key}"] += int(used.sum())
    counts["seconds"] = time.perf_counter() - start
    return counts


def seed_of(seed: int, index: int) -> int:
    return int(np.random.SeedSequence([seed, index]).generate_state(1, dtype=np.uint64)[0] >> np.uint64(1))


def run_one(code: str, order_name: str, basis: str, p: float, shots: int, workers: int, seed: int, chunk: int) -> dict:
    sizes = [chunk] * (shots // chunk) + ([shots % chunk] if shots % chunk else [])
    tasks = [(size, seed_of(seed, index)) for index, size in enumerate(sizes)]
    total = empty_counts()
    with mp.get_context().Pool(workers, initializer=_init, initargs=(code, order_name, basis, p)) as pool:
        for part in pool.imap(_chunk, tasks):
            merge(total, part)
    return total


def key_of(code, order_name, basis, p) -> str:
    return f"{code}|{order_name}|{basis}|{p}"


def load() -> dict:
    if os.path.exists(JSON_PATH):
        with open(JSON_PATH) as handle:
            return json.load(handle)
    return {"settings": {}, "runs": {}}


def run(args) -> None:
    if not native_available():
        print("note: no C compiler found, using the slow Python decoder", flush=True)
    data = load()
    data["settings"] = {
        "first_passes": SETTINGS.first_passes, "trial_passes": SETTINGS.trial_passes, "candidates": SETTINGS.candidates,
        "max_weight": SETTINGS.max_weight, "trials_per_weight": SETTINGS.trials_per_weight, "long_passes": LONG_PASSES,
        "policies": [list(policy) for policy in POLICIES],
    }
    for p in args.p:
        for order_name in args.orders:
            for number, basis in enumerate(args.bases):
                start = time.time()
                seed = args.seed * 2 + number  # the same runs for both gate orders would need the same circuit; seeds only fix repeatability
                counts = run_one(args.code, order_name, basis, p, args.shots, args.workers, seed, args.chunk)
                counts.update(code=args.code, order=order_name, basis=basis, p=p, seed=args.seed)
                data["runs"][key_of(args.code, order_name, basis, p)] = counts
                with open(JSON_PATH, "w") as handle:
                    json.dump(data, handle, indent=1)
                stuck = counts["bp_stuck"]
                print(
                    f"{args.code} {order_name} {basis} p={p}: {counts['shots']} runs, BP stuck {stuck} "
                    f"({100 * stuck / counts['shots']:.1f}%), wrong: BP alone {stuck + counts['bp_wrong']}, "
                    f"10 one-fault retries {failures_with(counts, 'one_10')}, 100 mixed retries {failures_with(counts, 'mixed_100')}, "
                    f"trusted {counts['trusted_failures']}  [{time.time() - start:.0f} s]", flush=True)
    report()


# --------------------------------------------------------------------------
# report
# --------------------------------------------------------------------------
def pooled(data: dict, code: str, order_name: str, p: float) -> dict | None:
    """X and Z experiments added together."""
    total = None
    for basis in "XZ":
        part = data["runs"].get(key_of(code, order_name, basis, p))
        if part is None:
            continue
        numbers = {k: v for k, v in part.items() if k not in ("code", "order", "basis", "p", "seed")}
        if total is None:
            total = empty_counts()
            total["bases"] = ""
        merge(total, numbers)
        total["bases"] += basis
    return total


def rate(failures: int, shots: int) -> str:
    low, high = wilson_interval(failures, shots)
    return f"{100 * failures / shots:.2f}% ({100 * low:.2f} to {100 * high:.2f})"


def failures_with(counts: dict, key: str) -> int:
    return counts["bp_wrong"] + counts[f"unsolved_{key}"] + counts[f"wrong_{key}"]


def policy_label(key: str) -> str:
    _, group, budget, rule = next(policy for policy in POLICIES if policy[0] == key)
    label = POLICY_LABEL_ONE if (group, budget) == ("one", 1) else POLICY_LABEL[group].format(n=budget)
    return label + (", most likely fit wins" if rule == "likely" else "")


def report() -> None:
    data = load()
    s = data["settings"]
    lines = [
        "# Phase 6, part 1: retries instead of the slow clean-up step",
        "",
        "Idea from Wang, Li and Mueller (BP-SF: HPCA 2026 and arXiv 2610.13879); the implementation here is my own",
        "(`das/retry.py`), built on the project's whole-number decoder. It is not the authors' code and does not use",
        "their exact settings.",
        "",
        f"- **BP alone**: the whole-number decoder of Phases 4 and 5, at most {s['first_passes']} passes. Stuck counts as a failure.",
        f"- **Retries**: when BP is stuck, the {s['candidates']} faults whose guess flipped most often are the candidates.",
        f"  Each retry assumes a few of them happened and runs BP again for at most {s['trial_passes']} passes. Two ways of",
        "  choosing what to assume: *one fault each* (retry k assumes the k-th candidate), or *1 to 10 faults* (random",
        "  sets of candidates, the sizes taking turns). Unless stated otherwise the first retry to fit wins, so that",
        "  retries can run side by side and stop together.",
        "- **Trusted decoder**: BP (1,000 passes) followed by the slow clean-up step (OSD), as in Phase 2.",
        f"- **BP, {s['long_passes']:,} passes**: BP alone, simply allowed to run ten times longer.",
        "",
        "Every decoder sees the same simulated runs. Failure rates are per run (X and Z experiments added together),",
        "with 95% intervals in brackets. All retry policies are judged on the same runs, so picking the best one",
        "afterwards flatters it a little.",
    ]
    for code in ORDERS:
        ps = sorted({run["p"] for run in data["runs"].values() if run["code"] == code}, reverse=True)
        for p in ps:
            rows = [(name, pooled(data, code, name, p)) for name in ORDERS[code]]
            rows = [(name, counts) for name, counts in rows if counts]
            if not rows:
                continue
            lines += ["", f"## {CODE_LABEL[code]}, error rate {p}", ""]
            lines.append("Runs: " + ", ".join(f"{name} order {c['shots']:,}" + (f" ({c['bases']} only)" if c["bases"] != "XZ" else "") for name, c in rows) + ".")
            lines += ["", "Wrong answers:", ""]
            lines.append("| Decoder | " + " | ".join(f"{name} order" for name, _ in rows) + " |")
            lines.append("|---|" + "---|" * len(rows))

            def row(label, failures):
                lines.append(f"| {label} | " + " | ".join(rate(failures(c), c["shots"]) for _, c in rows) + " |")

            row("BP alone", lambda c: c["bp_stuck"] + c["bp_wrong"])
            row(f"BP, {s['long_passes']:,} passes", lambda c: c["bp_wrong"] + (c["bp_stuck"] - c["long_solved"]) + c["long_wrong"])
            for key, _, _, _ in POLICIES:
                row("BP + " + policy_label(key), lambda c, key=key: failures_with(c, key))
            row("Trusted decoder (BP + OSD)", lambda c: c["trusted_failures"])

            lines += ["", "How often retries are needed, and what they cost (passes are BP passes over the whole puzzle):", ""]
            lines.append("| | " + " | ".join(f"{name} order" for name, _ in rows) + " |")
            lines.append("|---|" + "---|" * len(rows))

            def plain(label, value):
                lines.append(f"| {label} | " + " | ".join(value(c) for _, c in rows) + " |")

            plain("Runs where BP is stuck (retries needed)", lambda c: f"{100 * c['bp_stuck'] / c['shots']:.2f}%")
            plain("BP passes per run, before any retry", lambda c: f"{c['bp_passes'] / c['shots']:.1f}")
            for key in ("one_3", "one_10", "one_50", "mixed_100"):
                label = policy_label(key)
                plain(f"Still stuck after {label}", lambda c, key=key: f"{100 * c[f'unsolved_{key}'] / c['shots']:.3f}%")
                plain(f"Passes until a retry wins, {label}", lambda c, key=key: f"{c[f'wait_{key}'] / max(1, c['bp_stuck']):.1f}")
                plain(f"Retry passes added per run (all retries counted), {label}", lambda c, key=key: f"{c[f'work_{key}'] / c['shots']:.1f}")
            plain("Share of all retries that fit", lambda c: f"{100 * c['retries_that_fit'] / max(1, c['retries_run']):.0f}%")
            plain("Of the retries that fit, share that is right", lambda c: f"{100 * c['retries_that_fit_and_are_right'] / max(1, c['retries_that_fit']):.0f}%")
            plain("Wrong with the trusted decoder / of those, also wrong with 50 one-fault retries",
                  lambda c: f"{c['trusted_failures']:,} / {c['both_fail_one_50']:,}")
    lines += risc_v_section(data)
    with open(REPORT_PATH, "w") as handle:
        handle.write("\n".join(lines) + "\n")
    print(f"wrote {REPORT_PATH}")


def packing_options(code: str, decoder: str = "slide") -> list[dict]:
    """How many puzzles fit side by side in the pattern-aware decoder's registers, and what a pass then costs.

    Takes the instructions the decoder executed in Phase 5 (results/phase5.json) and prices them again with
    every vector instruction moved to a register group 2 or 4 times as large (das/cost.py). A group g of a
    V-bit processor has g x V/8 lanes for the 8-bit messages; a puzzle uses N of them.
    """
    path = os.path.join(RESULTS, "phase5.json")
    if not os.path.exists(path):
        return []
    with open(path) as handle:
        profiles = json.load(handle)["puzzles"][code]["profiles"]
    lanes_per_puzzle = LANES_PER_PUZZLE[code]
    options = []
    for chip in load_timings()["chips"].values():
        run = next((r for r in profiles if r["decoder"] == decoder and r["vector_bits"] == chip["vector_bits"]), None)
        if run is None:
            continue
        group = min(entry[3] for half in run["executed"].values() for entry in half if entry[0] == "vse8.v")
        base = None
        for factor in (1, 2, 4):
            if group * factor > 4:  # the 16-bit totals need twice the group, and 8 is the largest
                break
            scaled = dict(run, executed={
                half: [[name, masked, sew, lmul * factor if name.startswith("v") and not name.startswith("vset") else lmul, count]
                       for name, masked, sew, lmul, count in entries]
                for half, entries in run["executed"].items()})
            priced = cycles_per_pass(chip, scaled)
            if priced["unpriced"]:
                continue
            base = priced["total"] if base is None else base
            puzzles = int(group * factor * chip["vector_bits"] // 8) // lanes_per_puzzle
            options.append({"chip": chip["name"], "bits": chip["vector_bits"], "group": int(group * factor), "puzzles": puzzles,
                            "cycles": priced["total"], "price": priced["total"] / base})
    return options


def risc_v_section(data: dict) -> list[str]:
    """What the retries would cost on the pattern-aware RISC-V decoder: the estimate made before it was built."""
    stored = {budget: key for key, group, budget, rule in POLICIES if group == "one" and rule == "first"}
    lines = [
        "",
        "## On the RISC-V decoder: retries side by side in one set of registers (the estimate made before building it)",
        "",
        "**Part 2 of this phase builds and checks this decoder: see `results/phase6_riscv.md`**, which also puts the built",
        "decoder's numbers next to this estimate. The numbers below are the estimate as it was made before the decoder existed.",
        "",
        "The pattern-aware decoder of Phases 4 and 5 keeps one puzzle in N vector lanes (N = 36 for the 72-qubit code, 72",
        "for the 144-qubit code). The retries are independent puzzles of the same shape, so several can sit side by side",
        "in the same registers and share every instruction. How many fit depends on the register group: a group of g",
        "registers of V bits has g x V/8 lanes. A larger group holds more retries, but each instruction on it costs more",
        "time, so this is not free. The table prices it with the Phase 5 time estimate: the instructions the slide",
        "version executed, priced again with the larger register group (`das/cost.py`).",
        "",
        "- **Price of a pass**: estimated time of one pass over all the side-by-side puzzles, with an ordinary pass (one",
        "  puzzle, smallest group that fits) as 1.",
        "- **Retry passes per unit of time**: retries x 1 / price. Above 1 means side by side beats one retry at a time.",
        "- **Wrong answers** and **extra time**: from the simulation above, with exactly that many one-fault retries.",
        "  Extra time is the average added to a run's decoding time (retries are only needed when BP is stuck).",
        "",
        "Not in this estimate: the lane rotation has to work on every block of N lanes, and each block needs its own",
        "test for \"fits\"; those few extra instructions are not in the price. The prices are measured at full register",
        "length, as in Phase 5.",
    ]
    for code in ORDERS:
        options = packing_options(code)
        ps = sorted({run["p"] for run in data["runs"].values() if run["code"] == code}, reverse=True)
        for p in ps:
            rows = [(name, pooled(data, code, name, p)) for name in ORDERS[code]]
            rows = [(name, counts) for name, counts in rows if counts]
            if not rows or not options:
                continue
            lines += ["", f"{CODE_LABEL[code]}, error rate {p}:", ""]
            lines.append("| Processor | Register group | Retries side by side | Price of a pass | Retry passes per unit of time | "
                         + " | ".join(f"Wrong answers, {name} order | Extra time, {name} order" for name, _ in rows) + " |")
            lines.append("|---|---|---|---|---|" + "---|---|" * len(rows))
            lines.append("| any | | 0 (BP alone) | | | " + " | ".join(f"{rate(c['bp_stuck'] + c['bp_wrong'], c['shots'])} | none" for _, c in rows) + " |")
            for option in options:
                key = stored.get(option["puzzles"])
                if key is None:
                    continue
                cells = []
                for _, c in rows:
                    extra = option["price"] * c[f"wait_{key}"] / max(1, c["bp_passes"])
                    cells.append(f"{rate(failures_with(c, key), c['shots'])} | +{100 * extra:.0f}%")
                lines.append(f"| {option['chip']} ({option['bits']} bits) | {option['group']} | {option['puzzles']} | {option['price']:.2f} | "
                             f"{option['puzzles'] / option['price']:.2f} | " + " | ".join(cells) + " |")
            lines.append("| (trusted decoder, for comparison) | | | | | " + " | ".join(f"{rate(c['trusted_failures'], c['shots'])} | " for _, c in rows) + " |")
    return lines


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    sub = parser.add_subparsers(dest="command", required=True)
    r = sub.add_parser("run")
    r.add_argument("--code", required=True, choices=list(ORDERS))
    r.add_argument("--p", type=float, nargs="+", required=True)
    r.add_argument("--shots", type=int, default=2000, help="runs per experiment (X and Z each)")
    r.add_argument("--orders", nargs="+", default=["published", "smaller puzzle"])
    r.add_argument("--bases", default="XZ")
    r.add_argument("--workers", type=int, default=os.cpu_count() or 1)
    r.add_argument("--chunk", type=int, default=100)
    r.add_argument("--seed", type=int, default=0)
    sub.add_parser("report")
    args = parser.parse_args()
    if args.command == "run":
        run(args)
    else:
        report()


if __name__ == "__main__":
    main()
