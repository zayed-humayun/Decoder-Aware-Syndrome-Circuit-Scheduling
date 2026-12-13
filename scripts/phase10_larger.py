"""Phase 10, part 3: the 288-qubit code. Does the rescue stage gain more on a larger code?

The chip decoder was built and priced for the 72- and the 144-qubit code. Here the same decoder (same settings and
the same table of 100 retries as for the 144-qubit code, 7 retries side by side) is run in Python on the
[[288,12,18]] code with IBM's published gate order, and the rescue stage is added at the end (Phase 10) and early
(Phase 10, part 2). The scripts of those phases do the work; this one only tells them about the new code.

    run      simulate (as scripts/phase9_link.py), then the rescue stage and its control for the unsolved runs
             (as scripts/phase10_rescue.py), then the early rescue stage for the stuck runs (as scripts/phase10_early.py).
    report   results/phase10_larger.md and results/phase10_larger/larger.json.

There is no RISC-V build of the decoder for this code, so its times are a second-hand estimate: the stage prices of
the 144-qubit code on the SpacemiT A100, multiplied by the ratio of the two puzzles' numbers of connections.
"""
import argparse
import copy
import json
import os
import sys
import time

import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.environ.get("DAS_ROOT") or os.path.dirname(HERE)
OUT = os.environ.get("LARGER_OUT") or os.path.join(ROOT, "results", "phase10_larger")
os.environ["LINK_OUT"], os.environ["RESCUE_OUT"], os.environ["EARLY_OUT"] = (os.path.join(OUT, part) for part in ("runs", "rescue", "early"))
sys.path.insert(0, HERE)
import phase9_link as link  # noqa: E402
import phase9_report as nine  # noqa: E402
import phase10_early as early  # noqa: E402
import phase10_rescue as ten  # noqa: E402

from das import PUBLISHED_SX, PUBLISHED_SZ  # noqa: E402

CODE, LAYOUT, ORDER, IDLE = "bb288", "native", "published", 1.0
BLOCKS = 7  # retries side by side, as for the 144-qubit code
LIKE = "bb144"  # the code whose stage prices are scaled
NAME = link.condition_name(CODE, LAYOUT, ORDER, nine.P, IDLE)
SMALLER = os.path.join(ROOT, "results", "phase10_early", "early.json")  # the same tables for the 72- and the 144-qubit code


def tell_the_other_scripts() -> None:
    """Add the 288-qubit code to what the scripts of Phases 9 and 10 know (worker processes inherit this)."""
    link.ORDERS[ORDER][CODE] = (PUBLISHED_SX, PUBLISHED_SZ)
    nine.TABLE[CODE] = "mixed"
    nine.CODE_WORDS[CODE] = "288-qubit code"
    every = link.plans
    link.plans = lambda: {"mixed": every()["mixed"]}  # only the table this decoder uses is simulated
    early.blocks_of = lambda code, order: BLOCKS
    with open(os.path.join(ROOT, "results", "phase9_link", "prices.json")) as handle:
        prices = json.load(handle)
    with open(os.path.join(ROOT, "results", "phase9_link", link.condition_name(LIKE, LAYOUT, ORDER, nine.P, IDLE) + ".json")) as handle:
        like_connections = json.load(handle)["puzzle"]["connections"]

    def load_prices() -> dict:
        out = copy.deepcopy(prices)
        with open(link.path_of(NAME + ".json")) as handle:
            ratio = json.load(handle)["puzzle"]["connections"] / like_connections
        for basis in "XZ":
            entry = copy.deepcopy(prices["puzzles"][f"{LIKE}|{ORDER}|{basis}"]["chips"][early.CHIP])
            entry["cycles_per_unit"] = {stage: cycles * ratio for stage, cycles in entry["cycles_per_unit"].items()}
            entry["blocks"] = BLOCKS
            out["puzzles"][f"{CODE}|{ORDER}|{basis}"] = {"chips": {early.CHIP: entry}}
        return out

    nine.load_prices = load_prices


def run(args) -> None:
    for folder in (link.OUT, ten.OUT, early.OUT):
        os.makedirs(folder, exist_ok=True)
    if not os.path.exists(link.path_of(NAME + ".npz")):
        start = time.time()
        record = link.simulate(CODE, LAYOUT, ORDER, nine.P, IDLE, args.shots, args.workers, 0, 50)
        np.savez_compressed(link.path_of(NAME + ".npz"), **record)
        with open(link.path_of(NAME + ".json"), "w") as handle:
            json.dump({"code": CODE, "layout": LAYOUT, "order": ORDER, "p": nine.P, "idle": IDLE, "shots_per_basis": args.shots, "seed": 0, "chunk": 50,
                       "first_passes": link.SETTINGS.first_passes, "trial_passes": link.SETTINGS.trial_passes, "candidates": link.SETTINGS.candidates,
                       "puzzle": link.puzzle_facts(CODE, LAYOUT, ORDER, nine.P, IDLE), "wall_seconds": round(time.time() - start)}, handle, indent=1)
        rows, _ = ten.unsolved_of(record, "mixed")
        print(f"{NAME}: {len(record['passes'])} runs, {len(record['stuck_at'])} stuck after the first run, {len(rows)} unsolved after the table  "
              f"[{time.time() - start:.0f} s]", flush=True)
    if not os.path.exists(os.path.join(ten.OUT, NAME + ".npz")):
        start = time.time()
        found = ten.rescue_condition(NAME, args.workers)
        np.savez_compressed(os.path.join(ten.OUT, NAME + ".npz"), **found)
        print(f"rescue at the end: {len(found['runs'])} unsolved runs, {int(found['fits'].any(axis=1).sum())} with an answer after rescue, "
              f"{int(found['more_fits'].any(axis=1).sum())} after more retries instead  [{time.time() - start:.0f} s]", flush=True)
    if not os.path.exists(os.path.join(early.OUT, NAME + ".npz")):
        start = time.time()
        found = early.early_condition(NAME, args.workers)
        np.savez_compressed(os.path.join(early.OUT, NAME + ".npz"), **found)
        print(f"early rescue: {len(found['source'])} stuck runs  [{time.time() - start:.0f} s]", flush=True)
    if not os.path.exists(os.path.join(early.OUT, NAME + "_longer.npz")):
        start = time.time()
        found = early.longer_condition(NAME, args.workers)
        np.savez_compressed(os.path.join(early.OUT, NAME + "_longer.npz"), **found)
        print(f"longer first run: solves {int((found['longer_passes'] != early.NOT_RUN).sum())} stuck runs  [{time.time() - start:.0f} s]", flush=True)
    print("ALL DONE", flush=True)


# --------------------------------------------------------------------------
# the report
# --------------------------------------------------------------------------
def collect() -> dict:
    table = early.condition_table(NAME)
    table["lone_chain"] = early.lone_chain(NAME)
    record, facts = link.load(NAME)
    found = ten.load(NAME)
    runs = nine.Runs(nine.load_prices())
    us, right = runs.times(NAME, CODE, ORDER, early.CHIP)
    as_built = int(len(us) - right.sum())
    rules = ten.rule_outcomes(found, BLOCKS)
    control = ten.control_outcomes(found, BLOCKS)
    saved = lambda outcome: int((outcome["found"] & ~outcome["wrong"]).sum())  # noqa: E731
    thorough, likely = rules["thorough"], control["likely"]
    only_rescue = int(((thorough["found"] & ~thorough["wrong"]) & ~(likely["found"] & ~likely["wrong"])).sum())
    only_retries = int(((likely["found"] & ~likely["wrong"]) & ~(thorough["found"] & ~thorough["wrong"])).sum())
    out = {"condition": NAME, "facts": facts, "blocks": BLOCKS, "table": table, "unsolved": int(len(found["runs"])),
           "no_limit": {"as built": as_built, **{f"rescue at the end, {rule}": as_built - saved(rules[rule]) for rule in ten.RULES},
                        **{f"more retries instead, {rule}": as_built - saved(control[rule]) for rule in ten.CONTROL_RULES}},
           "answers": {"rescue": {"with_answer": int(thorough["found"].sum()), "wrong": int((thorough["found"] & thorough["wrong"]).sum())},
                       "more_retries": {"with_answer": int(likely["found"].sum()), "wrong": int((likely["found"] & likely["wrong"]).sum())}},
           "work_per_unsolved_run_in_batch_passes": {"rescue, thorough": float(thorough["passes"].mean()) if len(found["runs"]) else None,
                                                     "more retries, likely": float(likely["passes"].mean()) if len(found["runs"]) else None},
           "run_by_run": {"only_rescue_right": only_rescue, "only_more_retries_right": only_retries,
                          "p": float(ten.binomtest(only_rescue, only_rescue + only_retries, 0.5).pvalue) if only_rescue + only_retries else 1.0},
           "wrong_answers_as_built": int(((record["fits"] & record["bp_wrong"]).sum()))}
    if os.path.exists(SMALLER):
        with open(SMALLER) as handle:
            smaller = json.load(handle)["codes"]
        out["smaller_codes"] = {code: orders[ORDER] for code, orders in smaller.items() if ORDER in orders}
    return out


def write(data: dict) -> None:
    table, facts, none = data["table"], data["facts"], data["no_limit"]
    runs = table["runs"]
    per = lambda count, total: f"{10000 * count / total:.0f}"  # noqa: E731
    lone = table["lone_chain"]
    lines = ["# Phase 10, part 3: the 288-qubit code", "",
             "Made by `scripts/phase10_larger.py report`. The [[288,12,18]] code, IBM's published gate order, p = 0.003, waiting errors at",
             f"full strength, {facts['puzzle']['rounds']} rounds, the X and the Z experiment together ({runs:,} runs). The decoder is the chip decoder with the",
             "settings of the 144-qubit code (first run of 100 passes, table of 100 retries of 60 passes, 7 side by side), run in Python.",
             "A *failure* is a run whose answer is wrong or missing (or, in the last table, later than the time limit).", "",
             "## In short", ""]
    best = none["rescue at the end, thorough"]
    lines += [f"- Without rescue the decoder fails on {none['as built']} of {runs:,} runs. In {data['unsolved']} of them it has no answer at all (no retry fits);"
              f" its answers are wrong in {none['as built'] - data['unsolved']}.",
              f"- With the rescue stage at the end: {none['rescue at the end, first']} failures (first answer), {none['rescue at the end, round']} (best of the round),"
              f" {best} (thorough).",
              f"- The same work spent on more retries instead: {none['more retries instead, likely']} failures. Run by run, only rescue is right on"
              f" {data['run_by_run']['only_rescue_right']} unsolved runs and only more retries on {data['run_by_run']['only_more_retries_right']}"
              f" ({'p < 0.001' if data['run_by_run']['p'] < 0.001 else 'p = %.3f' % data['run_by_run']['p']}).",
              f"- Rescue answers are wrong on {data['answers']['rescue']['wrong']} of the {data['answers']['rescue']['with_answer']} unsolved runs it answers."]
    if "smaller_codes" in data:
        lines += ["", "Against the smaller codes (published gate order, no time limit, failures per 10,000 runs):", "",
                  "| code | runs | as built | rescue at the end (first answer) | rescue started early | early and at the end |", "|---|---:|---:|---:|---:|---:|"]
        rows = [(nine.CODE_WORDS[code], found) for code, found in data["smaller_codes"].items()] + [(nine.CODE_WORDS[CODE], table)]
        for words, found in rows:
            get = lambda label: per(found["decoders"][label]["fail"]["inf"], found["runs"]) if label in found["decoders"] else "-"  # noqa: E731
            lines.append(f"| {words} | {found['runs']:,} | {get('as built')} | {get(early.AT_THE_END)} | {get(found['chosen'])} | {get(early.BOTH)} |")
    budgets = table["budgets_ms"]
    lines += ["", "## Early rescue and time limits (times are a second-hand estimate)", "",
              f"Of {lone['stuck']:,} runs that are stuck after the first run, one plain run on what the first run's guess leaves unexplained answers"
              f" {lone['answers_by_try'][0]:,} at its first try and {lone['answers_by_try'][1]:,} within two ({lone['wrong_by_try'][1]} of them wrong)."
              + (f" Letting the first run go on instead answers {lone['longer_first_run']['30']:,} within 30 more passes and {lone['longer_first_run']['60']:,} within 60 more."
                 if "longer_first_run" in lone else ""), "",
              "Failures by time limit:", "",
              "| decoder | " + " | ".join(early.limit_words(b) for b in budgets) + " | average time |", "|---|" + "---:|" * (len(budgets) + 1)]
    for label, words in early.ROWS:
        label = label or table["chosen"]
        if label in table["decoders"]:
            entry = table["decoders"][label]
            lines.append(f"| {words} | " + " | ".join(str(entry["fail"][b]) for b in budgets) + f" | {entry['mean_us'] / 1000:.2f} ms |")
    lines += ["", "## What was checked, and limits", "",
              "- The scripts of Phases 9 and 10 did the work, with their own checks: the unsolved and the stuck runs are simulated again",
              "  from their seeds and must match the record; every rescue answer must explain all detectors of its run.",
              "- No RISC-V build exists for this code. Times are the stage prices of the 144-qubit code on the SpacemiT A100 multiplied by",
              f"  the ratio of connections ({facts['puzzle']['connections']:,} here), with 7 retries side by side as there. They are rough.",
              "- The decoder's settings were not tuned for this code, and the early design is the one fixed on the 144-qubit code.",
              f"- One noise level, one gate order, {runs:,} runs. No failure in {runs:,} runs does not mean none ever: it only says the"
              f" true rate is very likely below {round(3 * 10000 / runs)} per 10,000 runs.", ""]
    with open(os.path.join(ROOT, "results", "phase10_larger.md"), "w") as handle:
        handle.write("\n".join(lines))


def report(args) -> None:
    data = collect()
    with open(os.path.join(OUT, "larger.json"), "w") as handle:
        json.dump(data, handle, indent=1)
    write(data)
    print("wrote results/phase10_larger.md")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = parser.add_subparsers(dest="command", required=True)
    one = sub.add_parser("run")
    one.add_argument("--shots", type=int, default=5000, help="runs of each of the X and the Z experiment")
    one.add_argument("--workers", type=int, default=4)
    sub.add_parser("report")
    args = parser.parse_args()
    tell_the_other_scripts()
    {"run": run, "report": report}[args.command](args)


if __name__ == "__main__":
    main()
