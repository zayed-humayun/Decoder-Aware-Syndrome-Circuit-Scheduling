"""How much did the pass-count slip change the stored numbers of the decoder scoring and the gate-order grading?

The `ldpc` decoder returns at once when no detector fired, and its pass counter
then still shows the previous case. Until the retry study, this project
read that counter for every case, so a run with nothing to decode was counted
with the passes of the run before it instead of 0. `das/scoring.py` now counts
such a run as 0 passes.

This script decodes the same runs once and reports the average BP passes both
ways, for the gate orders graded in the gate-order grading. It shows where the stored numbers
(produced before the correction) are off and by how much.

    python scripts/pass_count_check.py --code bb72 --p 0.001 0.002 0.003
"""
from __future__ import annotations

import argparse
import os
import sys

import numpy as np

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
sys.path.insert(0, os.path.dirname(__file__))

from das import PUBLISHED_SX, PUBLISHED_SZ, DecoderSettings, DecodingPuzzle, NoiseModel, get_code, memory_circuit, published_round  # noqa: E402
from das.scoring import make_decoder  # noqa: E402
from retries import order  # noqa: E402

ORDERS = {
    "bb72": {
        "published": (PUBLISHED_SX, PUBLISHED_SZ),
        "smaller puzzle, family 1": order("-031524", "152403-"),
        "smaller puzzle, family 3": order("-041523", "052413-"),
    },
    "bb144": {"published": (PUBLISHED_SX, PUBLISHED_SZ), "smaller puzzle": order("-051423", "051423-")},
}
CAP = 100  # passes are counted up to this limit, as in the reports


def measure(code_name: str, gate_order, p: float, rounds: int, shots: int, seed: int) -> dict:
    code = get_code(code_name)
    spec = published_round(code, *gate_order)
    out = {"shots": 0, "quiet": 0, "old": 0.0, "new": 0.0, "old_stuck": 0, "new_stuck": 0, "connections": 0}
    for number, basis in enumerate("XZ"):
        circuit = memory_circuit(code, spec, rounds=rounds, noise=NoiseModel.uniform(p), basis=basis)
        puzzle = DecodingPuzzle.from_circuit(circuit, code)
        matrix = puzzle.check_matrix().tocsr()
        decoder = make_decoder(matrix, puzzle.priors(), DecoderSettings())
        detectors = circuit.compile_detector_sampler(seed=seed * 2 + number).sample(shots).astype(np.uint8)
        out["connections"] += int(matrix.nnz)
        for syndrome in detectors:
            decoder.decode(syndrome)
            quiet = not syndrome.any()
            solved = bool(decoder.converge)
            counter = int(decoder.iter)
            old = min(counter, CAP) if solved else CAP
            new = 0 if quiet else old
            out["shots"] += 1
            out["quiet"] += quiet
            out["old"] += old
            out["new"] += new
            out["old_stuck"] += (not solved) or counter > CAP
            out["new_stuck"] += (not quiet) and ((not solved) or counter > CAP)
    return out


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--code", default="bb72", choices=list(ORDERS))
    parser.add_argument("--p", type=float, nargs="+", default=[0.001, 0.002, 0.003])
    parser.add_argument("--rounds", type=int, default=None, help="default: the code distance")
    parser.add_argument("--shots", type=int, default=50000, help="runs per experiment (X and Z each)")
    parser.add_argument("--seed", type=int, default=0)
    args = parser.parse_args()
    rounds = args.rounds or get_code(args.code).published_distance
    print("| Error rate | Gate order | Runs with nothing to decode | BP passes, as stored | BP passes, corrected | "
          "Work against the published order, as stored | corrected | BP stuck, as stored | corrected |")
    print("|---|---|---|---|---|---|---|---|---|")
    for p in args.p:
        rows = {name: measure(args.code, gate_order, p, rounds, args.shots, args.seed) for name, gate_order in ORDERS[args.code].items()}
        base = rows["published"]
        for name, r in rows.items():
            n = r["shots"]
            old_work = (r["connections"] * r["old"]) / (base["connections"] * base["old"])
            new_work = (r["connections"] * r["new"]) / (base["connections"] * base["new"])
            print(f"| {p} | {name} | {100 * r['quiet'] / n:.2f}% | {r['old'] / n:.2f} | {r['new'] / n:.2f} | "
                  f"{old_work:.3f} | {new_work:.3f} | {100 * r['old_stuck'] / n:.3f}% | {100 * r['new_stuck'] / n:.3f}% |", flush=True)


if __name__ == "__main__":
    main()
