"""The chip decoder with its rescue stage against the standard heavy decoder (BP+OSD), on the same runs.

BP+OSD is the trusted decoder of the earlier studies (`das/scoring.py`): min-sum BP in exact numbers, then, when BP is stuck,
ordered statistics decoding (combination sweep of order 7), which needs Gaussian elimination. Here it decodes exactly
the runs of the time-limit study (the same seeds), so the two decoders can be compared run by run.

    run      simulate the runs of one stored condition again, check that they are the stored ones (the chip decoder's
             first run must take the stored number of passes on every run), decode them with BP+OSD, and store, run by
             run, whether BP+OSD is wrong and whether each form of the chip decoder is right (no time limit).
    report   results/compare_bposd.md and results/compare_bposd/osd.json.

Usage:
    python scripts/compare_bposd.py run --code bb144 [--layout native] [--order published] [--max-iter 1000] [--workers 4]
    python scripts/compare_bposd.py run --code bb288      (the condition of scripts/rescue_288.py)
    python scripts/compare_bposd.py report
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
OUT = os.environ.get("OSD_OUT") or os.path.join(ROOT, "results", "compare_bposd")
sys.path.insert(0, HERE)
if "bb288" in sys.argv:  # the 288-qubit code lives in its own folders: let its script point the others there first
    import rescue_288 as larger

    larger.tell_the_other_scripts()
import time_limits as link  # noqa: E402
import time_limits_report as nine  # noqa: E402
import rescue_early as early  # noqa: E402
import rescue_study as ten  # noqa: E402

from das import quantize_priors  # noqa: E402
from das.retry import RetryDecoder  # noqa: E402
from das.scoring import DecoderSettings, make_decoder, passes_used  # noqa: E402

CODE_WORDS = {"bb72": "72-qubit code", "bb144": "144-qubit code", "bb288": "288-qubit code"}
FORMS = (("as_built", "chip decoder as built (first try and retries)"),
         ("end_first", "with rescue at the end (first answer)"),
         ("end_thorough", "with rescue at the end (thorough)"),
         ("early", "with rescue started early"),
         ("both", "with rescue started early and at the end"))
HEADLINE = "end_first"

_W: dict = {}


def _init(code: str, layout: str, order: str, p: float, idle: float, basis: str, first_passes: int, max_iter: int) -> None:
    _, circuit, puzzle, lay = link.build(code, layout, order, p, idle, basis)
    matrix, priors = lay.check_matrix(), puzzle.priors()[lay.col_order]
    _W.update(circuit=circuit, matrix=matrix.tocsr().astype(np.int32),
              observables=puzzle.observable_matrix().tocsr()[:, lay.col_order].astype(np.int32),
              chip=RetryDecoder(matrix, quantize_priors(priors), link.settings_for(first_passes)),
              trusted=make_decoder(matrix, priors, DecoderSettings(max_iter=max_iter)))


def _chunk(task: tuple) -> dict:
    shots, seed = task
    start = time.perf_counter()
    detectors, actual = _W["circuit"].compile_detector_sampler(seed=seed).sample(shots, separate_observables=True)
    detectors = detectors.astype(np.uint8)
    matrix, observables, trusted = _W["matrix"], _W["observables"], _W["trusted"]
    out = {name: np.zeros(shots, dtype=kind) for name, kind in (("first_passes", np.uint8), ("first_fits", bool), ("wrong", bool),
                                                                 ("bp_solved", bool), ("passes", np.int32), ("unexplained", bool))}
    for shot in range(shots):
        _, out["first_passes"][shot], out["first_fits"][shot], _ = _W["chip"].decoder.decode_counting_flips(detectors[shot])
        guess = np.asarray(trusted.decode(detectors[shot])).astype(np.int32)
        out["bp_solved"][shot] = bool(trusted.converge)
        out["passes"][shot] = passes_used(trusted, detectors[shot])
        out["unexplained"][shot] = bool(np.any(((matrix @ guess) & 1).astype(np.uint8) != detectors[shot]))
        out["wrong"][shot] = bool(np.any(((observables @ guess) & 1).astype(bool) != actual[shot]))
    out["seconds"] = time.perf_counter() - start
    return out


def osd_condition(name: str, workers: int, max_iter: int, chunks: int | None = None) -> dict:
    """BP+OSD on the runs of a stored condition (all of them, or the first `chunks` chunks of each experiment)."""
    record, facts = link.load(name)
    shots, chunk = facts["shots_per_basis"], facts["chunk"]
    parts, rows, seconds = [], [], 0.0
    for number, basis in enumerate("XZ"):
        sizes = [chunk] * (shots // chunk) + ([shots % chunk] if shots % chunk else [])
        tasks = [(size, link.seed_of(facts["seed"] * 2 + number, index)) for index, size in enumerate(sizes)][:chunks]
        at = number * shots
        with mp.get_context().Pool(workers, initializer=_init, initargs=(facts["code"], facts["layout"], facts["order"], facts["p"], facts["idle"],
                                                                        basis, facts["first_passes"], max_iter)) as pool:
            for part in pool.imap(_chunk, tasks):
                rows.append(np.arange(at, at + len(part["wrong"])))
                at += len(part["wrong"])
                seconds += part.pop("seconds")
                parts.append(part)
    out = {key: np.concatenate([part[key] for part in parts]) for key in parts[0]}
    out["rows"] = np.concatenate(rows)
    if not (np.array_equal(out["first_passes"], record["passes"][out["rows"]]) and np.array_equal(out["first_fits"], record["fits"][out["rows"]])):
        raise RuntimeError("the simulated runs are not the stored ones")
    if out["unexplained"].any():
        raise RuntimeError("a BP+OSD answer does not explain its puzzle")
    out["cpu_seconds"] = np.array(seconds)
    return out


def chip_outcomes(name: str) -> dict:
    """For every run: is each form of the chip decoder right, without a time limit; and its decode time (estimate, in microseconds)."""
    record, facts = link.load(name)
    code, order = facts["code"], facts["order"]
    runs = nine.Runs(nine.load_prices())
    entries = [runs.chip_entry(code, order, basis, early.CHIP) for basis in "XZ"]
    prices, clock, blocks = tuple(e["cycles_per_unit"] for e in entries), entries[0]["clock_ghz"], entries[0]["blocks"]
    table = nine.TABLE[code]
    chains, at_the_end = early.load(name), ten.load(name)
    if chains is None or at_the_end is None:
        raise RuntimeError(f"no rescue results for {name}: run scripts/rescue_study.py and scripts/rescue_early.py first")

    def final(rule: str) -> dict:
        outcome = ten.rule_outcomes(at_the_end, blocks)[rule]
        cycles = [ten.rescue_cycles(c, outcome) for c in prices]
        return {int(row): (bool(outcome["found"][i]), bool(outcome["wrong"][i]), (float(cycles[0][i]), float(cycles[1][i])))
                for i, row in enumerate(at_the_end["rows"])}

    hows = {"as_built": {}, "end_first": {"final": final("first")}, "end_thorough": {"final": final("thorough")},
            "early": dict(early.CHOSEN), "both": dict(early.CHOSEN, final=final("first"))}
    out = {}
    for form, how in hows.items():
        us, right = early.decoder_times(record, chains, prices, clock, blocks, table, **how)
        out[f"right_{form}"], out[f"us_{form}"] = right, us
    old_us, old_right = runs.times(name, code, order, early.CHIP)
    if not (np.allclose(out["us_as_built"], old_us) and np.array_equal(out["right_as_built"], old_right)):
        raise RuntimeError("'as built' is not the decoder of the time-limit study")
    return out


def path_of(name: str, max_iter: int) -> str:
    return os.path.join(OUT, f"{name}_bp{max_iter}")


def run(args) -> None:
    os.makedirs(OUT, exist_ok=True)
    name = larger.NAME if args.code == "bb288" else link.condition_name(args.code, args.layout, args.order, args.p, args.idle)
    path = path_of(name, args.max_iter)
    if os.path.exists(path + ".npz") and not args.again:
        print(f"{name}: already done")
        return
    start = time.time()
    found = osd_condition(name, args.workers, args.max_iter, args.chunks)
    chip = chip_outcomes(name)
    rows = found["rows"]
    found.update({key: value[rows] for key, value in chip.items()})
    _, facts = link.load(name)
    facts = {key: facts[key] for key in ("code", "layout", "order", "p", "idle", "shots_per_basis")}
    facts.update(max_iter=args.max_iter, osd="combination sweep of order 7", runs=int(len(rows)), whole=args.chunks is None,
                 wall_seconds=round(time.time() - start))
    np.savez_compressed(path + ".npz", **found)
    with open(path + ".json", "w") as handle:
        json.dump(facts, handle, indent=1)
    print(f"{name}: {len(rows)} runs, BP+OSD wrong on {int(found['wrong'].sum())} (its heavy step ran on {int((~found['bp_solved']).sum())});"
          f" chip decoder as built fails on {int((~found['right_as_built']).sum())}, with rescue at the end on {int((~found['right_' + HEADLINE]).sum())}"
          f"  [{time.time() - start:.0f} s]", flush=True)


# --------------------------------------------------------------------------
# report
# --------------------------------------------------------------------------
def against(mine_fails: np.ndarray, other_fails: np.ndarray) -> dict:
    only_mine, only_other = int((mine_fails & ~other_fails).sum()), int((other_fails & ~mine_fails).sum())
    return {"only_chip_fails": only_mine, "only_bposd_fails": only_other, "both_fail": int((mine_fails & other_fails).sum()),
            "p": float(binomtest(only_mine, only_mine + only_other, 0.5).pvalue) if only_mine + only_other else 1.0}


def collect() -> dict:
    out = {"conditions": []}
    for path in sorted(glob.glob(os.path.join(OUT, "*.json"))):
        if os.path.basename(path) == "osd.json":
            continue
        with open(path) as handle:
            facts = json.load(handle)
        if not facts["whole"]:
            continue
        with np.load(path[:-5] + ".npz") as data:
            found = {key: data[key] for key in data.files}
        entry = dict(facts, bposd={"fail": int(found["wrong"].sum()), "heavy_step_runs": int((~found["bp_solved"]).sum()),
                                   "wrong_after_heavy_step": int((found["wrong"] & ~found["bp_solved"]).sum()),
                                   "mean_passes": float(found["passes"].mean())}, chip={})
        for form, _ in FORMS:
            fails = ~found[f"right_{form}"]
            entry["chip"][form] = {"fail": int(fails.sum()), "mean_us": float(found[f"us_{form}"].mean()), "against_bposd": against(fails, found["wrong"])}
        out["conditions"].append(entry)
    order = {"bb72": 0, "bb144": 1, "bb288": 2}
    out["conditions"].sort(key=lambda e: (e["p"], order[e["code"]], nine.ORDER_NAMES.index(e["order"]), e["max_iter"]))
    return out


def p_words(p: float) -> str:
    return "p < 0.001" if p < 0.001 else f"p = {p:.3f}"


def verdict(entry: dict, form: str) -> str:
    found = entry["chip"][form]["against_bposd"]
    if found["p"] >= 0.05:
        return "cannot tell apart"
    return "chip decoder fails less" if found["only_chip_fails"] < found["only_bposd_fails"] else "BP+OSD fails less"


def write(data: dict) -> None:
    lines = ["# The chip decoder with rescue against BP+OSD, on the same runs", "",
             "Made by `scripts/compare_bposd.py report`. BP+OSD is the standard accurate decoder for these codes and this project's trusted",
             "decoder: min-sum BP in exact numbers, then, when BP is stuck, ordered statistics decoding (combination sweep of order 7),",
             "which needs Gaussian elimination. It decodes here exactly the runs of the time-limit study and of the 288-qubit experiment (same seeds;",
             "checked: the chip decoder's first try takes the stored number of passes on every run). Waiting errors at full",
             "strength, no time limit. A *failure* is a wrong or missing answer. BP+OSD always gives an answer; the chip decoder may not.", ""]
    main = [e for e in data["conditions"] if e["order"] == "published" and e["max_iter"] == 1000]
    lines += ["## In short", ""]
    for entry in main:
        words, chip, bposd = CODE_WORDS[entry["code"]], entry["chip"], entry["bposd"]
        found = chip[HEADLINE]["against_bposd"]
        lines.append(f"- **{words}, error rate {entry['p']:g}, {entry['runs']:,} runs:** BP+OSD fails on {bposd['fail']:,}; the chip decoder as built on {chip['as_built']['fail']:,},"
                     f" with rescue at the end on {chip[HEADLINE]['fail']:,}. Run by run, only the chip decoder with rescue fails on"
                     f" {found['only_chip_fails']:,} runs and only BP+OSD on {found['only_bposd_fails']:,} ({p_words(found['p'])}: {verdict(entry, HEADLINE)})."
                     f" BP+OSD needed its heavy step on {bposd['heavy_step_runs']:,} runs.")
    for entry in data["conditions"]:
        if entry["order"] == "published" and entry["max_iter"] != 1000:
            found = entry["chip"][HEADLINE]["against_bposd"]
            lines.append(f"- **{CODE_WORDS[entry['code']]} at error rate {entry['p']:g} again, BP+OSD with {entry['max_iter']:,} BP passes (the published setting):** BP+OSD fails on"
                         f" {entry['bposd']['fail']:,}; run by run, only the chip decoder with rescue fails on {found['only_chip_fails']:,} runs and only BP+OSD on"
                         f" {found['only_bposd_fails']:,} ({p_words(found['p'])}: {verdict(entry, HEADLINE)}).")
    lines += ["- **How good is this BP+OSD?** In the decoder scoring (`results/decoder_validation.md`) it gave the published accuracy of the 144-qubit code at this",
              "  error rate (1.00 times the published figure) and 1.24 times the published failures on the 72-qubit code. So the 72-qubit row is",
              "  not a win over the published decoder; the 144-qubit row is a like-for-like comparison."]
    lines += ["", "## Failures, IBM's published gate order (BP of BP+OSD: at most 1,000 passes)", "",
              "| decoder | " + " | ".join(f"{CODE_WORDS[e['code']]}, error rate {e['p']:g} ({e['runs']:,} runs)" for e in main) + " |", "|---|" + "---:|" * len(main)]
    lines.append("| BP+OSD | " + " | ".join(f"{e['bposd']['fail']:,}" for e in main) + " |")
    for form, words in FORMS:
        lines.append(f"| {words} | " + " | ".join(f"{e['chip'][form]['fail']:,}" for e in main) + " |")
    lines += ["", "## Run by run against BP+OSD", "",
              "Runs on which only one of the two decoders fails (sign test). Both decode the same runs, so this is the fair comparison.", "",
              "| code | error rate | gate order | BP passes of BP+OSD | chip decoder | only it fails | only BP+OSD fails | both fail | |", "|---|---:|---|---:|---|---:|---:|---:|---|"]
    for entry in data["conditions"]:
        for form, words in FORMS:
            found = entry["chip"][form]["against_bposd"]
            lines.append(f"| {CODE_WORDS[entry['code']]} | {entry['p']:g} | {entry['order']} | {entry['max_iter']:,} | {words} | {found['only_chip_fails']:,} | {found['only_bposd_fails']:,} |"
                         f" {found['both_fail']:,} | {p_words(found['p'])}: {verdict(entry, form)} |")
    lines += ["", "## What BP+OSD spends", "",
              "| code | error rate | gate order | BP passes allowed | runs | average BP passes | runs that need the heavy step | of those, wrong |", "|---|---:|---|---:|---:|---:|---:|---:|"]
    for entry in data["conditions"]:
        bposd = entry["bposd"]
        lines.append(f"| {CODE_WORDS[entry['code']]} | {entry['p']:g} | {entry['order']} | {entry['max_iter']:,} | {entry['runs']:,} | {bposd['mean_passes']:.0f} | {bposd['heavy_step_runs']:,} |"
                     f" {bposd['wrong_after_heavy_step']:,} |")
    lines += ["", "## What was checked, and limits", "",
              "- Every run is simulated again from its seed; the chip decoder's first try must take the stored number of passes and fit or not",
              "  as stored, on every run, or the script stops. Every BP+OSD answer is checked to explain all detectors of its run.",
              "- The chip decoder's numbers are recomputed from the stored runs and must equal the time-limit study's ('as built') exactly.",
              "- BP+OSD runs its BP in exact numbers with up to 1,000 passes (10,000 where the table says so); the chip decoder runs 8-bit",
              "  whole numbers with 100 passes in its first try. BP+OSD's settings are the published ones (Bravyi et al.), not tuned further.",
              "- No time is given for BP+OSD: it has no chip version here. The comparison is of accuracy only.",
              "- The run counts of each code are those of the earlier studies.", ""]
    with open(os.path.join(ROOT, "results", "compare_bposd.md"), "w") as handle:
        handle.write("\n".join(lines))
    print("wrote results/compare_bposd.md")


def report(args) -> None:
    data = collect()
    with open(os.path.join(OUT, "osd.json"), "w") as handle:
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
    r.add_argument("--max-iter", type=int, default=1000, help="BP passes of BP+OSD before its heavy step")
    r.add_argument("--workers", type=int, default=4)
    r.add_argument("--chunks", type=int, default=None, help="only the first chunks of each experiment (a trial; not used by the report)")
    r.add_argument("--again", action="store_true")
    sub.add_parser("report")
    args = parser.parse_args()
    {"run": run, "report": report}[args.command](args)


if __name__ == "__main__":
    main()
