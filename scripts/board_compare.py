"""Compare timings measured on a real RISC-V board with the estimate.

`riscv/board_timing.sh` runs the retry decoder on a board and prints, for every register group and
number of retries side by side, how many nanoseconds each stage of the decodes took. This script
turns them into cycles (nanoseconds x clock frequency) and puts them next to the estimate stored
in results/retries_riscv.json for the same processor.

Usage:
    python scripts/board_compare.py measured.txt --puzzle bb72 --chip spacemit_x60 --ghz 1.6
"""
import argparse
import json
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.join(ROOT, "scripts"))
import riscv_decoder  # noqa: E402
import retries_riscv  # noqa: E402
from das import cost  # noqa: E402

STAGES = (("one pass of the first run", "first_pass"), ("one pass of a batch", "batch_pass"), ("ranking the candidates", "rank"),
          ("copying the detectors", "spread"), ("setting up a batch", "batch_setup"), ("writing out the winner", "finish"))


def per_unit(row: dict) -> dict:
    """Time (or cycles) of each stage per time it happens, from one line of the test program."""
    decodes = row["tests"] * row.get("repeats", 1)
    out = {"first_pass": row["first_check"] / (row["first_passes"] + decodes) + row["first_fault"] / max(row["first_passes"], 1)}
    if row["batch_passes"]:
        out["batch_pass"] = row["batch_check"] / (row["batch_passes"] + row["batches"]) + row["batch_fault"] / row["batch_passes"]
        out["batch_setup"] = row["batch_setup"] / row["batches"]
    if row["stuck"]:
        out["rank"] = row["rank"] / row["stuck"]
        out["spread"] = row["spread"] / row["stuck"]
    if row["rescued"]:
        out["finish"] = row["finish"] / row["rescued"]
    return out


def estimated(log: dict, chip: dict) -> dict:
    stage, _ = retries_riscv.stage_costs(log, chip)
    return {"first_pass": stage["first_check"] + stage["first_fault"], "batch_pass": stage["batch_check"] + stage["batch_fault"],
            "rank": stage["rank"], "spread": stage["spread"], "batch_setup": stage["batch_setup"], "finish": stage["finish"]}


def compare(lines: list[str], logs: list, chip: dict, ghz: float) -> list[str]:
    out = ["| Rule | Register group | Retries side by side | Stage | Measured (ns) | Measured (cycles) | Estimated (cycles) | Measured / estimated |",
           "|---|---|---|---|---|---|---|---|"]
    passes = {}
    seen = set()
    for line in lines:
        row = riscv_decoder.fields(line)
        if row.get("status") != "ok" or row.get("unit") != "nanoseconds":
            continue
        shape = (row["plan"], row["group"], row["blocks"])
        if shape in seen:  # "as many as fit" can be the same as "one"
            continue
        seen.add(shape)
        if row["mismatches"]:
            out.append(f"| {row['plan']} | {row['group']} | {row['blocks']} | WRONG ANSWERS: {row['mismatches']} test cases | | | | |")
            continue
        measured = per_unit(row)
        log = next((entry for entry in logs if entry["decoder"] == "slide" and entry["vector_bits"] == row["vector_bits"]
                    and entry["group"] == row["group"] and entry["blocks"] == row["blocks"] and entry["rule"] == row["plan"]), None)
        guess = estimated(log, chip) if log else {}
        for label, key in STAGES:
            if key not in measured:
                continue
            cycles = measured[key] * ghz
            there = guess.get(key)
            out.append(f"| {row['plan']} | {row['group']} | {row['blocks']} | {label} | {measured[key]:,.0f} | {cycles:,.0f} | "
                       + (f"{there:,.0f} | {cycles / there:.2f} |" if there else " | |"))
        if "batch_pass" in measured:
            passes[row["plan"], row["group"], row["blocks"]] = (measured["batch_pass"], guess.get("batch_pass"))
    # the number the design rests on: what a pass for B retries costs against a pass for one
    ratios = []
    for (rule, group, blocks), (time, guess) in sorted(passes.items()):
        base = next((v for (r, _, b), v in sorted(passes.items()) if r == rule and b == 1), None)
        if blocks > 1 and base:
            text = f"- {rule}, {blocks} retries side by side (register group {group}): a pass takes {time / base[0]:.2f}x a pass for one retry"
            ratios.append(text + (f" (estimated {guess / base[1]:.2f}x)" if guess and base[1] else ""))
    return out + [""] + ratios


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("measured", help="what riscv/board_timing.sh printed")
    parser.add_argument("--puzzle", default="bb72", choices=list(retries_riscv.PUZZLES))
    parser.add_argument("--chip", default="spacemit_x60", help="the processor's key in data/rvv_timings.json")
    parser.add_argument("--ghz", type=float, required=True, help="the processor's clock frequency while the program ran")
    args = parser.parse_args()
    chip = cost.load_timings()["chips"][args.chip]
    with open(retries_riscv.RESULTS_JSON) as handle:
        logs = json.load(handle)["puzzles"][args.puzzle].get("logs", [])
    with open(args.measured) as handle:
        lines = [line for line in handle if line.startswith("kind=")]
    print(f"{chip['name']} at {args.ghz} GHz, puzzle {args.puzzle}\n")
    print("\n".join(compare(lines, logs, chip, args.ghz)))


if __name__ == "__main__":
    main()
