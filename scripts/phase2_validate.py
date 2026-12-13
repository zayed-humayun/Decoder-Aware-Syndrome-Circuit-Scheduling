"""Phase 2 check: does our accuracy for the standard circuit agree with the published one?

For each code and error rate this simulates the published check circuit,
decodes with the trusted decoder, and compares the logical failure rate per
round with the curve published by Bravyi et al. (arXiv:2308.07915).

Usage:
    python scripts/phase2_validate.py                 # all points (about 45 minutes on 4 cores)
    python scripts/phase2_validate.py --quick         # a few fast points (about 1 minute)
    python scripts/phase2_validate.py --only bb72     # one code
    python scripts/phase2_validate.py --workers 8

Results are saved after every point to results/phase2_validation.json, so an
interrupted run can be continued; finished points are not repeated unless
--force is given. The table is written to results/phase2_validation.md.
"""
import argparse
import json
import math
import os
import sys
import time

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
from das import (  # noqa: E402
    PUBLISHED_TABLE,
    NoiseModel,
    get_code,
    published_logical_error_rate,
    published_round,
    score_circuit,
)

# code -> list of (error rate, most shots per experiment, stop after this many failures per experiment)
POINTS = {
    "bb72": [(0.001, 600_000, 100), (0.002, 150_000, 200), (0.003, 60_000, 200), (0.004, 30_000, 200),
             (0.005, 15_000, 200), (0.006, 5_000, 200)],
    "bb90": [(0.002, 150_000, 60), (0.003, 40_000, 100), (0.004, 12_000, 100), (0.005, 4_000, 100), (0.006, 2_000, 100)],
    "bb108": [(0.003, 40_000, 100), (0.004, 10_000, 100), (0.005, 4_000, 100), (0.006, 2_000, 100), (0.007, 1_000, 100)],
    "bb144": [(0.003, 40_000, 60), (0.004, 8_000, 100), (0.005, 2_500, 100), (0.006, 1_000, 100), (0.007, 600, 100)],
}
QUICK = {"bb72": [(0.003, 8_000, 60), (0.005, 3_000, 60)], "bb144": [(0.005, 400, 30)]}
JSON_PATH = os.path.join(ROOT, "results", "phase2_validation.json")
MD_PATH = os.path.join(ROOT, "results", "phase2_validation.md")


def break_even(points: list[tuple[float, float]], k: int) -> float | None:
    """Error rate at which the failure rate per round equals k * p ("pseudo-threshold").

    Found by straight-line interpolation, on logarithmic axes, between the two
    measured points on either side of the crossing. None if there is no crossing.
    """
    points = sorted(points)
    for (p1, l1), (p2, l2) in zip(points, points[1:]):
        r1, r2 = l1 / (k * p1), l2 / (k * p2)
        if r1 < 1 <= r2:
            t = math.log(1 / r1) / math.log(r2 / r1)
            return math.exp(math.log(p1) + t * math.log(p2 / p1))
    return None


def write_markdown(results: dict) -> str:
    lines = [
        "| Code | Error rate p | Rounds | Shots | Failures | Our failures per round (95% interval) | Published | Ours / published |",
        "|---|---|---|---|---|---|---|---|",
    ]
    ratios = []
    for key in sorted(results, key=lambda k: (results[k]["n"], results[k]["p"])):
        r = results[key]
        ratios.append(r["ratio"])
        lines.append(
            f"| {r['code_label']} | {r['p']} | {r['rounds']} | {r['shots']:,} | {r['failures']} | "
            f"{r['ours']:.2e} ({r['low']:.2e} to {r['high']:.2e}) | {r['published']:.2e} | {r['ratio']:.2f} |"
        )
    table = "\n".join(lines)
    summary = f"Ratios range from {min(ratios):.2f} to {max(ratios):.2f} over {len(ratios)} points." if ratios else ""

    threshold_lines = [
        "| Code | Our break-even error rate | Published (Table 1) | Ours / published |",
        "|---|---|---|---|",
    ]
    for name in sorted({r["code"] for r in results.values()}, key=lambda c: get_code(c).n):
        code = get_code(name)
        points = [(r["p"], r["ours"]) for r in results.values() if r["code"] == name]
        ours = break_even(points, code.k)
        published = PUBLISHED_TABLE[name]["pseudo_threshold"]
        if ours is None:
            threshold_lines.append(f"| {code} | not reached by the measured points | {published} | |")
        else:
            threshold_lines.append(f"| {code} | {ours:.4f} | {published} | {ours / published:.2f} |")
    thresholds = "\n".join(threshold_lines)
    text = (
        "# Phase 2 check: accuracy of the standard circuit\n\n"
        "Our simulation of the published check circuit, decoded with the trusted decoder (BP + OSD),\n"
        "compared with the fitted curve published in arXiv:2308.07915 (Table 6).\n\n"
        "- A run fails if either the X experiment or the Z experiment gives a wrong logical result.\n"
        "- Rounds = code distance, as in the paper. Rates are per round.\n"
        "- Known differences from the paper's setup: BP is limited to 1,000 passes (paper: 10,000);\n"
        "  the X and Z experiments are simulated separately; the experiment ends with a noisy\n"
        "  measurement of all data qubits (paper: two noise-free rounds); the published number is a\n"
        "  fitted curve, not the raw data points.\n\n"
        f"{table}\n\n{summary}\n\n"
        "## Break-even error rate\n\n"
        "The error rate at which the code stops helping: failures per round = number of logical qubits x p.\n"
        "The paper calls this the pseudo-threshold and lists it in Table 1. Ours is interpolated between\n"
        "the two measured points on either side of the crossing.\n\n"
        f"{thresholds}\n\nGenerated by `scripts/phase2_validate.py`.\n"
    )
    with open(MD_PATH, "w") as handle:
        handle.write(text)
    return table + "\n\n" + thresholds


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--quick", action="store_true")
    parser.add_argument("--only", nargs="*", default=None, help="code names, e.g. bb72 bb144")
    parser.add_argument("--workers", type=int, default=os.cpu_count() or 1)
    parser.add_argument("--force", action="store_true", help="repeat points that are already saved")
    args = parser.parse_args()

    points = QUICK if args.quick else POINTS
    results = {}
    if os.path.exists(JSON_PATH) and not args.force and not args.quick:
        with open(JSON_PATH) as handle:
            results = json.load(handle)

    for name, plan in points.items():
        if args.only and name not in args.only:
            continue
        code = get_code(name)
        rounds = code.published_distance
        for p, shots, max_failures in plan:
            key = f"{name}@{p}"
            if key in results:
                print(f"{key}: already done, skipping", flush=True)
                continue
            start = time.time()
            score = score_circuit(
                code, published_round(code), rounds, NoiseModel.uniform(p),
                shots=shots, max_failures=max_failures, workers=args.workers, seed=2026, label="published",
            )
            accuracy = score.accuracy()
            published = published_logical_error_rate(name, p)
            results[key] = {
                "code": name, "code_label": str(code), "n": code.n, "p": p, "rounds": rounds,
                "shots": accuracy["shots"], "failures": accuracy["failures"],
                "ours": accuracy["failure_per_round"], "low": accuracy["failure_per_round_low"],
                "high": accuracy["failure_per_round_high"], "published": published,
                "ratio": accuracy["failure_per_round"] / published,
                "per_basis": {b: s.decoding.as_dict() for b, s in score.bases.items()},
                "seconds": round(time.time() - start, 1),
            }
            r = results[key]
            print(
                f"{key}: ours {r['ours']:.2e} ({r['low']:.2e} to {r['high']:.2e}), published {published:.2e}, "
                f"ratio {r['ratio']:.2f}, {r['failures']} failures in {r['shots']:,} shots, {r['seconds']} s",
                flush=True,
            )
            if not args.quick:
                with open(JSON_PATH, "w") as handle:
                    json.dump(results, handle, indent=1)
    if args.quick:
        return
    print()
    print(write_markdown(results))
    print(f"\nwrote {MD_PATH}")


if __name__ == "__main__":
    main()
