"""The chip decoder with its rescue stage against Relay-BP, on the same runs; and rescue on top of Relay-BP.

Relay-BP (Müller et al., IBM, 2025) is a decoder made of BP only: a first leg of min-sum BP with memory, then up to
`num_sets` further legs, each started from the last one with new memory strengths, until `stop_nconv` legs have given an
answer that fits; the most likely of those answers is kept. It is run here from IBM's public package `relay-bp`
(pip install relay-bp), with the settings of that package's own decoder for circuits (memory strength 0.1 in the first
leg of 80 passes, legs of 60 passes with strengths drawn from -0.24 to 0.66), on exactly the runs of the time-limit study (same seeds).

    run      simulate the runs of one stored condition again (checked against scripts/compare_bposd.py's record of the
             same runs), decode them with Relay-BP stopping at its first answer and at its fifth, and, where Relay-BP
             ends without an answer, run the rescue chain of the rescue study on the guess it is left with.
    report   results/compare_relay.md and results/compare_relay/relay.json.

Usage:
    python scripts/compare_relay.py run --code bb144 [--p 0.003] [--legs 300]
    python scripts/compare_relay.py run --code bb288
    python scripts/compare_relay.py report
"""
import argparse
import glob
import json
import multiprocessing as mp
import os
import sys
import time

import numpy as np
from scipy.stats import binomtest

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.environ.get("DAS_ROOT") or os.path.dirname(HERE)
OUT = os.environ.get("RELAY_OUT") or os.path.join(ROOT, "results", "compare_relay")
OSD = os.environ.get("OSD_OUT") or os.path.join(ROOT, "results", "compare_bposd")
sys.path.insert(0, HERE)
if "bb288" in sys.argv:  # the 288-qubit code lives in its own folders: let its script point the others there first
    import rescue_288 as larger

    larger.tell_the_other_scripts()
import time_limits as link  # noqa: E402
import time_limits_report as nine  # noqa: E402

from das import quantize_priors  # noqa: E402
from das.rescue import Rescuer, RescueSettings  # noqa: E402
from das.retry import RetryDecoder  # noqa: E402

CODE_WORDS = {"bb72": "72-qubit code", "bb144": "144-qubit code", "bb288": "288-qubit code"}
STOPS = (1, 5)  # Relay-BP stops at its first answer, or at its fifth and keeps the most likely
FIRST_LEG, LEG, FIRST_STRENGTH, STRENGTHS = 80, 60, 0.1, (-0.24, 0.66)
RESCUE = RescueSettings()  # as the rescue study: up to 3 leftover runs of up to 100 passes
CHIP_FORMS = (("as_built", "chip decoder as built (first try and retries)"), ("end_first", "chip decoder with rescue at the end (first answer)"),
              ("end_thorough", "chip decoder with rescue at the end (thorough)"), ("early", "chip decoder with rescue started early"))

_W: dict = {}


def _init(code: str, layout: str, order: str, p: float, idle: float, basis: str, first_passes: int, legs: int) -> None:
    import relay_bp  # imported here so the rest of the project works without the package

    _, circuit, puzzle, lay = link.build(code, layout, order, p, idle, basis)
    matrix, priors = lay.check_matrix(), np.asarray(puzzle.priors()[lay.col_order], dtype=np.float64)
    chip = RetryDecoder(matrix, quantize_priors(priors), link.settings_for(first_passes))
    _W.update(circuit=circuit, matrix=matrix.tocsr().astype(np.int32),
              observables=puzzle.observable_matrix().tocsr()[:, lay.col_order].astype(np.int32),
              chip=chip, rescuer=Rescuer(chip, RESCUE),
              relay={stop: relay_bp.RelayDecoderF64(matrix.tocsr().astype(np.uint8), error_priors=priors, gamma0=FIRST_STRENGTH, pre_iter=FIRST_LEG,
                                                    num_sets=legs, set_max_iter=LEG, gamma_dist_interval=STRENGTHS, stop_nconv=stop,
                                                    stopping_criterion="nconv") for stop in STOPS})


def _chunk(task: tuple) -> dict:
    shots, seed = task
    start = time.perf_counter()
    detectors, actual = _W["circuit"].compile_detector_sampler(seed=seed).sample(shots, separate_observables=True)
    detectors = detectors.astype(np.uint8)
    matrix, observables = _W["matrix"], _W["observables"]

    def explains(guess, shot) -> bool:
        return not np.any(((matrix @ guess) & 1).astype(np.uint8) != detectors[shot])

    def wrong(guess, shot) -> bool:
        return bool(np.any(((observables @ guess) & 1).astype(bool) != actual[shot]))

    out = {"first_passes": np.zeros(shots, dtype=np.uint8), "first_fits": np.zeros(shots, dtype=bool)}
    for shot in range(shots):  # the chip decoder's first try, only to check that these are the stored runs
        _, out["first_passes"][shot], out["first_fits"][shot], _ = _W["chip"].decoder.decode_counting_flips(detectors[shot])
    for stop in STOPS:
        out.update({f"answer_{stop}": np.zeros(shots, dtype=bool), f"wrong_{stop}": np.zeros(shots, dtype=bool),
                    f"passes_{stop}": np.zeros(shots, dtype=np.int32), f"rescued_{stop}": np.zeros(shots, dtype=bool),
                    f"rescue_wrong_{stop}": np.zeros(shots, dtype=bool), f"left_{stop}": np.full(shots, -1, dtype=np.int32)})
        for shot in range(shots):
            result = _W["relay"][stop].decode_detailed(detectors[shot])
            guess = np.asarray(result.decoding).astype(np.int32)
            out[f"passes_{stop}"][shot] = int(result.iterations)
            if bool(result.success):
                if not explains(guess, shot):
                    raise RuntimeError("a Relay-BP answer does not explain its puzzle")
                out[f"answer_{stop}"][shot], out[f"wrong_{stop}"][shot] = True, wrong(guess, shot)
                continue
            # no answer: the rescue chain of the rescue study on the guess Relay-BP is left with
            left = (((matrix @ guess) & 1).astype(np.uint8) ^ detectors[shot])
            out[f"left_{stop}"][shot] = int(left.sum())
            chain = _W["rescuer"].chain(detectors[shot], guess.astype(np.uint8))
            if chain.answer is not None:
                answer = np.asarray(chain.answer).astype(np.int32)
                if not explains(answer, shot):
                    raise RuntimeError("a rescue answer does not explain its puzzle")
                out[f"rescued_{stop}"][shot], out[f"rescue_wrong_{stop}"][shot] = True, wrong(answer, shot)
    out["seconds"] = time.perf_counter() - start
    return out


def relay_condition(name: str, workers: int, legs: int, chunks: int | None = None) -> dict:
    """Relay-BP on the runs of a stored condition (all of them, or the first `chunks` chunks of each experiment)."""
    _, facts = link.load(name)
    shots, chunk = facts["shots_per_basis"], facts["chunk"]
    parts, rows, seconds = [], [], 0.0
    for number, basis in enumerate("XZ"):
        sizes = [chunk] * (shots // chunk) + ([shots % chunk] if shots % chunk else [])
        tasks = [(size, link.seed_of(facts["seed"] * 2 + number, index)) for index, size in enumerate(sizes)][:chunks]
        at = number * shots
        with mp.get_context().Pool(workers, initializer=_init, initargs=(facts["code"], facts["layout"], facts["order"], facts["p"], facts["idle"],
                                                                        basis, facts["first_passes"], legs)) as pool:
            for part in pool.imap(_chunk, tasks):
                rows.append(np.arange(at, at + len(part["first_passes"])))
                at += len(part["first_passes"])
                seconds += part.pop("seconds")
                parts.append(part)
    out = {key: np.concatenate([part[key] for part in parts]) for key in parts[0]}
    out["rows"] = np.concatenate(rows)
    out["cpu_seconds"] = np.array(seconds)
    return out


def osd_path(name: str) -> str:
    return os.path.join(OSD, f"{name}_bp1000.npz")


def run(args) -> None:
    os.makedirs(OUT, exist_ok=True)
    name = larger.NAME if args.code == "bb288" else link.condition_name(args.code, args.layout, args.order, args.p, args.idle)
    path = os.path.join(OUT, f"{name}_legs{args.legs}")
    if os.path.exists(path + ".npz") and not args.again:
        print(f"{name}: already done")
        return
    if not os.path.exists(osd_path(name)):
        raise RuntimeError(f"run scripts/compare_bposd.py for {name} first: its record of the same runs is the yardstick and the check")
    start = time.time()
    found = relay_condition(name, args.workers, args.legs, args.chunks)
    rows = found["rows"]
    with np.load(osd_path(name)) as data:  # the same runs, as scripts/compare_bposd.py simulated and checked them against the stored record
        if not np.array_equal(data["rows"][: len(rows)], rows) and args.chunks is None:
            raise RuntimeError("the BP+OSD record holds other runs")
        at = {int(row): i for i, row in enumerate(data["rows"])}
        pick = np.array([at[int(row)] for row in rows])
        found["bposd_wrong"] = data["wrong"][pick]
        for form, _ in CHIP_FORMS:
            found[f"right_{form}"], found[f"us_{form}"] = data[f"right_{form}"][pick], data[f"us_{form}"][pick]
    record, facts = link.load(name)
    if not (np.array_equal(found["first_passes"], record["passes"][rows]) and np.array_equal(found["first_fits"], record["fits"][rows])):
        raise RuntimeError("the simulated runs are not the stored ones")
    facts = {key: facts[key] for key in ("code", "layout", "order", "p", "idle", "shots_per_basis")}
    facts.update(legs=args.legs, runs=int(len(rows)), whole=args.chunks is None, wall_seconds=round(time.time() - start))
    np.savez_compressed(path + ".npz", **found)
    with open(path + ".json", "w") as handle:
        json.dump(facts, handle, indent=1)
    words = "; ".join(f"stop at answer {stop}: fails on {int((~found[f'answer_{stop}'] | found[f'wrong_{stop}']).sum())}"
                      f" ({int((~found[f'answer_{stop}']).sum())} without an answer, rescue then answers {int(found[f'rescued_{stop}'].sum())})" for stop in STOPS)
    print(f"{name}: {len(rows)} runs, Relay-BP {words}; chip decoder with rescue fails on {int((~found['right_end_first']).sum())},"
          f" BP+OSD on {int(found['bposd_wrong'].sum())}  [{time.time() - start:.0f} s]", flush=True)


# --------------------------------------------------------------------------
# report
# --------------------------------------------------------------------------
def against(mine_fails: np.ndarray, other_fails: np.ndarray) -> dict:
    only_mine, only_other = int((mine_fails & ~other_fails).sum()), int((other_fails & ~mine_fails).sum())
    return {"only_first_fails": only_mine, "only_second_fails": only_other, "both_fail": int((mine_fails & other_fails).sum()),
            "p": float(binomtest(only_mine, only_mine + only_other, 0.5).pvalue) if only_mine + only_other else 1.0}


def lone_pass_us(code: str, order: str) -> float | None:
    """Estimated time of one pass of a lone BP run on the SpacemiT A100 (average of the X and the Z puzzle), from the time-limit study's prices."""
    try:
        runs = nine.Runs(nine.load_prices())
        entries = [runs.chip_entry(code, order, basis, "spacemit_a100") for basis in "XZ"]
    except Exception:
        return None
    cycles = np.mean([e["cycles_per_unit"]["first_check"] + e["cycles_per_unit"]["first_fault"] for e in entries])
    return float(cycles / (entries[0]["clock_ghz"] * 1000.0))


def collect() -> dict:
    out = {"conditions": []}
    for path in sorted(glob.glob(os.path.join(OUT, "*_legs*.json"))):
        with open(path) as handle:
            facts = json.load(handle)
        if not facts["whole"]:
            continue
        with np.load(path[:-5] + ".npz") as data:
            found = {key: data[key] for key in data.files}
        entry = dict(facts, bposd_fail=int(found["bposd_wrong"].sum()), chip={}, relay={})
        for form, _ in CHIP_FORMS:
            entry["chip"][form] = {"fail": int((~found[f"right_{form}"]).sum()), "mean_us": float(found[f"us_{form}"].mean())}
        for stop in STOPS:
            fails = ~found[f"answer_{stop}"] | found[f"wrong_{stop}"]
            with_rescue = fails & ~(found[f"rescued_{stop}"] & ~found[f"rescue_wrong_{stop}"])
            passes = found[f"passes_{stop}"]
            entry["relay"][str(stop)] = {
                "fail": int(fails.sum()), "no_answer": int((~found[f"answer_{stop}"]).sum()), "wrong": int((found[f"answer_{stop}"] & found[f"wrong_{stop}"]).sum()),
                "rescue_answers": int(found[f"rescued_{stop}"].sum()), "rescue_wrong": int((found[f"rescued_{stop}"] & found[f"rescue_wrong_{stop}"]).sum()),
                "fail_with_rescue": int(with_rescue.sum()), "mean_passes": float(passes.mean()), "most_passes": int(passes.max()),
                "passes_99": float(np.percentile(passes, 99)), "passes_999": float(np.percentile(passes, 99.9)),
                "against_chip": {form: against(~found[f"right_{form}"], fails) for form, _ in CHIP_FORMS},
                "against_bposd": against(found["bposd_wrong"], fails)}
        if facts["code"] != "bb288":  # the chip's prices exist for the 72- and the 144-qubit code
            entry["lone_pass_us"] = lone_pass_us(facts["code"], facts["order"])
        out["conditions"].append(entry)
    order = {"bb72": 0, "bb144": 1, "bb288": 2}
    out["conditions"].sort(key=lambda e: (e["p"], order[e["code"]], nine.ORDER_NAMES.index(e["order"]), e["legs"]))
    return out


def p_words(p: float) -> str:
    return "p < 0.001" if p < 0.001 else f"p = {p:.3f}"


def verdict(found: dict, first: str, second: str) -> str:
    if found["p"] >= 0.05:
        return "cannot tell apart"
    return f"{first} fails less" if found["only_first_fails"] < found["only_second_fails"] else f"{second} fails less"


def write(data: dict) -> None:
    lines = ["# The chip decoder with rescue against Relay-BP, on the same runs", "",
             "Made by `scripts/compare_relay.py report`. Relay-BP (Müller et al., IBM, 2025) is the strongest published decoder made of BP only.",
             f"It is run from IBM's public package `relay-bp` with that package's settings for circuits: a first leg of {FIRST_LEG} passes with",
             f"memory strength {FIRST_STRENGTH}, then legs of {LEG} passes with strengths drawn from {STRENGTHS[0]} to {STRENGTHS[1]}, exact numbers. *Relay-BP-1* stops at",
             "its first answer; *Relay-BP-5* goes on to its fifth and keeps the most likely. Both decode exactly the runs of the time-limit study and of the",
             "288-qubit experiment (same seeds). Waiting errors at full strength, IBM's published gate order, no time limit. A *failure* is a wrong",
             "or missing answer.", ""]
    lines += ["## In short", ""]
    for entry in data["conditions"]:
        one, five = entry["relay"]["1"], entry["relay"]["5"]
        found = five["against_chip"]["end_first"]
        lines.append(f"- **{CODE_WORDS[entry['code']]}, error rate {entry['p']:g}, {entry['runs']:,} runs:** Relay-BP-1 fails on {one['fail']:,} ({one['no_answer']:,} without an"
                     f" answer), Relay-BP-5 on {five['fail']:,}; the chip decoder as built on {entry['chip']['as_built']['fail']:,}, with rescue at the end on"
                     f" {entry['chip']['end_first']['fail']:,}; BP+OSD on {entry['bposd_fail']:,}. Run by run, only the chip decoder with rescue fails on"
                     f" {found['only_first_fails']:,} runs and only Relay-BP-5 on {found['only_second_fails']:,} ({p_words(found['p'])}:"
                     f" {verdict(found, 'the chip decoder', 'Relay-BP')}).")
    lines += ["", "## Failures", "",
              "| code | error rate | runs | BP+OSD | chip decoder as built | with rescue (first answer) | with rescue (thorough) | Relay-BP-1 | Relay-BP-5 |",
              "|---|---:|---:|---:|---:|---:|---:|---:|---:|"]
    for entry in data["conditions"]:
        chip = entry["chip"]
        lines.append(f"| {CODE_WORDS[entry['code']]} | {entry['p']:g} | {entry['runs']:,} | {entry['bposd_fail']:,} | {chip['as_built']['fail']:,} | {chip['end_first']['fail']:,} |"
                     f" {chip['end_thorough']['fail']:,} | {entry['relay']['1']['fail']:,} | {entry['relay']['5']['fail']:,} |")
    lines += ["", "## Run by run", "", "Runs on which only one of the two decoders fails (sign test).", "",
              "| code | error rate | first decoder | second decoder | only the first fails | only the second fails | both fail | |", "|---|---:|---|---|---:|---:|---:|---|"]
    for entry in data["conditions"]:
        for stop in STOPS:
            relay = entry["relay"][str(stop)]
            for form, words in CHIP_FORMS[:3]:
                found = relay["against_chip"][form]
                lines.append(f"| {CODE_WORDS[entry['code']]} | {entry['p']:g} | {words} | Relay-BP-{stop} | {found['only_first_fails']:,} | {found['only_second_fails']:,} |"
                             f" {found['both_fail']:,} | {p_words(found['p'])}: {verdict(found, 'the chip decoder', 'Relay-BP')} |")
            found = relay["against_bposd"]
            lines.append(f"| {CODE_WORDS[entry['code']]} | {entry['p']:g} | BP+OSD | Relay-BP-{stop} | {found['only_first_fails']:,} | {found['only_second_fails']:,} |"
                         f" {found['both_fail']:,} | {p_words(found['p'])}: {verdict(found, 'BP+OSD', 'Relay-BP')} |")
    lines += ["", "## Does rescue help Relay-BP?", "",
              "Where Relay-BP ends without an answer, the rescue chain of the rescue study (up to 3 leftover runs of up to 100 passes, the chip's",
              "whole-number BP) is run on the one guess Relay-BP is left with.", "",
              "| code | error rate | Relay-BP | fails | of those: no answer | wrong answer | rescue answers | of those wrong | fails with rescue |", "|---|---:|---|---:|---:|---:|---:|---:|---:|"]
    for entry in data["conditions"]:
        for stop in STOPS:
            relay = entry["relay"][str(stop)]
            lines.append(f"| {CODE_WORDS[entry['code']]} | {entry['p']:g} | Relay-BP-{stop} | {relay['fail']:,} | {relay['no_answer']:,} | {relay['wrong']:,} | {relay['rescue_answers']:,} |"
                         f" {relay['rescue_wrong']:,} | {relay['fail_with_rescue']:,} |")
    lines += ["", "## Work", "",
              "BP passes Relay-BP runs one after the other (its legs cannot run side by side: each starts from the last). The time is an estimate",
              "for the SpacemiT A100 that prices a Relay-BP pass as one pass of the chip's lone first try; Relay-BP was not built for the chip.", "",
              "| code | error rate | Relay-BP | average passes | 99 of 100 runs within | 999 of 1,000 within | most | average time (estimate) | chip decoder as built | with rescue started early |",
              "|---|---:|---|---:|---:|---:|---:|---:|---:|---:|"]
    for entry in data["conditions"]:
        for stop in STOPS:
            relay = entry["relay"][str(stop)]
            price = entry.get("lone_pass_us")
            words = f"{relay['mean_passes'] * price / 1000.0:.2f} ms" if price else "no price"
            mine = (f"{entry['chip']['as_built']['mean_us'] / 1000.0:.2f} ms", f"{entry['chip']['early']['mean_us'] / 1000.0:.2f} ms")
            lines.append(f"| {CODE_WORDS[entry['code']]} | {entry['p']:g} | Relay-BP-{stop} | {relay['mean_passes']:.0f} | {relay['passes_99']:.0f} | {relay['passes_999']:.0f} |"
                         f" {relay['most_passes']:,} | {words} | {mine[0]} | {mine[1]} |")
    lines += ["", "## What was checked, and limits", "",
              "- The runs are simulated again from their seeds; the chip decoder's first try must take the stored number of passes on every run,",
              "  or the script stops. Every Relay-BP answer and every rescue answer is checked to explain all detectors of its run.",
              "- Relay-BP runs in exact numbers with its package's settings; nothing was tuned for these circuits, for it or against it.",
              "- Rescue on top of Relay-BP sees one guess only (the package returns the last one), not one per leg.",
              "- Relay-BP's time on the chip is a rough estimate: its pass also updates a memory term, which the chip's pass does not have.",
              "- The 288-qubit code has no chip prices of its own (see `results/rescue_288.md`), so no time is given for it.", ""]
    with open(os.path.join(ROOT, "results", "compare_relay.md"), "w") as handle:
        handle.write("\n".join(lines))
    print("wrote results/compare_relay.md")


def report(args) -> None:
    data = collect()
    with open(os.path.join(OUT, "relay.json"), "w") as handle:
        json.dump(data, handle, indent=1)
    write(data)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = parser.add_subparsers(dest="command", required=True)
    r = sub.add_parser("run")
    r.add_argument("--code", required=True, choices=list(CODE_WORDS))
    r.add_argument("--layout", default="native", choices=link.LAYOUTS)
    r.add_argument("--order", default="published")
    r.add_argument("--p", type=float, default=nine.P)
    r.add_argument("--idle", type=float, default=1.0)
    r.add_argument("--legs", type=int, default=300, help="legs of Relay-BP after the first one, at most")
    r.add_argument("--workers", type=int, default=4)
    r.add_argument("--chunks", type=int, default=None, help="only the first chunks of each experiment (a trial; not used by the report)")
    r.add_argument("--again", action="store_true")
    sub.add_parser("report")
    args = parser.parse_args()
    {"run": run, "report": report}[args.command](args)


if __name__ == "__main__":
    main()
