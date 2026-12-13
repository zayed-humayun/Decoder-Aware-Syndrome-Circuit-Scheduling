"""Probe: does "Rescue A" (residual decoding of the failed runs' hard decisions, BP only; from the bpsf-rescue repository)
help the chip decoder on the runs that no retry solves?

For a stored phase 9 record, the unsolved runs (stuck, and no retry of the table fits) are simulated again from their seeds.
For each, the hard decision of the first run and of every retry is taken; the leftover syndrome of each is decoded by the
same BP (up to `rounds` times in a row); a chain that fits gives an answer.

usage: rescue_probe.py <code> <layout> <order> <idle> <table> [limit] [rounds]
"""
import json
import multiprocessing as mp
import os
import sys
import time

import numpy as np

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import phase9_link as link  # noqa: E402
from phase9_link import SETTINGS, UNUSABLE  # noqa: E402
from das import quantize_priors  # noqa: E402
from das.retry import RetryDecoder, candidate_faults  # noqa: E402
from phase6_export import plans  # noqa: E402
from phase6_retries import seed_of  # noqa: E402

_W: dict = {}


def _init(code, layout, order, p, idle, basis, table):
    _, circuit, puzzle, lay = link.build(code, layout, order, p, idle, basis)
    matrix = lay.check_matrix()
    priors = quantize_priors(puzzle.priors()[lay.col_order])
    _W.update(circuit=circuit, matrix=matrix.astype(np.int32), observables=puzzle.observable_matrix().tocsr()[:, lay.col_order].astype(np.int32),
              retry=RetryDecoder(matrix, priors, SETTINGS), plan=plans()[table], cost=np.asarray(priors, dtype=np.float64))


def chain(det, guess, rounds, limit):
    """Decode what the guess leaves unexplained, up to `rounds` times. Returns (answer or None, passes used)."""
    decoder, matrix = _W["retry"].decoder, _W["matrix"]
    guess = guess.astype(np.uint8).copy()
    passes, seen = 0, set()
    for _ in range(rounds):
        left = det ^ ((matrix @ guess.astype(np.int32)) & 1).astype(np.uint8)
        key = left.tobytes()
        if key in seen:
            return None, passes
        seen.add(key)
        extra, used, fits = decoder.decode(left, limit)
        passes += int(used)
        guess = guess ^ extra.astype(np.uint8)
        if fits:
            return guess, passes
    return None, passes


def _work(task):
    chunk_size, seed, shots, limit, rounds = task
    retry, plan, observables = _W["retry"], _W["plan"], _W["observables"]
    detectors, actual = _W["circuit"].compile_detector_sampler(seed=seed).sample(chunk_size, separate_observables=True)
    detectors = detectors.astype(np.uint8)
    out = []
    for shot in shots:
        det = detectors[shot]
        wrong = lambda answer: bool(np.any(((observables @ answer.astype(np.int32)) & 1).astype(bool) != actual[shot]))  # noqa: E731
        guess, used, fit, flips = retry.decoder.decode_counting_flips(det)
        assert not fit
        candidates = candidate_faults(flips, SETTINGS.candidates)
        hard = [guess.astype(np.uint8)]
        for t in plan.usable(len(candidates)):
            assumed = candidates[list(plan.ranks[t])]
            trial, _, fits = retry.decoder.decode(retry.flipped_syndrome(det, assumed), SETTINGS.trial_passes)
            assert not fits, "this run was unsolved in the record"
            trial = trial.astype(np.uint8).copy()
            trial[assumed] ^= 1
            hard.append(trial)
        found = []  # (position of the failed run, weight, wrong, passes of its chain)
        spent = []
        for position, g in enumerate(hard):
            answer, passes = chain(det, g, rounds, limit)
            spent.append(passes)
            if answer is not None:
                found.append((position, int(answer.sum()), wrong(answer), passes))
        out.append({"runs": len(hard), "found": found, "spent": spent})
    return out


def main():
    code, layout, order, idle, table = sys.argv[1], sys.argv[2], sys.argv[3], float(sys.argv[4]), sys.argv[5]
    limit = int(sys.argv[6]) if len(sys.argv) > 6 else 100
    rounds = int(sys.argv[7]) if len(sys.argv) > 7 else 3
    name = link.condition_name(code, layout, order, 0.003, idle)
    record, facts = link.load(name)
    assert facts["seed"] == 0
    per_basis, chunk = facts["shots_per_basis"], facts["chunk"]
    usable = record[f"{table}_passes"] != UNUSABLE
    unsolved_rows = np.flatnonzero(~(record[f"{table}_fits"] & usable).any(axis=1))
    unsolved = record["stuck_at"][unsolved_rows]
    totals = link.totals_of(record, table, 7)
    start = time.time()
    results = []
    for number, basis in enumerate("XZ"):
        mine = unsolved[record["basis"][unsolved] == number] - number * per_basis
        by_chunk: dict = {}
        for run in mine:
            by_chunk.setdefault(int(run) // chunk, []).append(int(run) % chunk)
        tasks = [(chunk, seed_of(number, index), shots, limit, rounds) for index, shots in sorted(by_chunk.items())]
        with mp.get_context().Pool(4, initializer=_init, initargs=(code, layout, order, 0.003, idle, basis, table)) as pool:
            for part in pool.imap(_work, tasks):
                results.extend(part)
    n = len(record["passes"])
    rescued = [r for r in results if r["found"]]
    by_weight = [min(r["found"], key=lambda f: (f[1], f[0])) for r in rescued]
    first = [min(r["found"], key=lambda f: f[0]) for r in rescued]
    first_run_only = [r["found"][0] for r in results if r["found"] and r["found"][0][0] == 0]
    eight = [min((f for f in r["found"] if f[0] < 8), key=lambda f: (f[1], f[0])) for r in results if any(f[0] < 8 for f in r["found"])]
    summary = {
        "record": name, "table": table, "limit": limit, "rounds": rounds, "runs": n, "failures_before": totals["failures"],
        "of_which_unsolved": len(unsolved), "of_which_wrong_answers": totals["failures"] - len(unsolved),
        "unsolved_with_an_answer_after_rescue": len(rescued),
        "least_weight_of_all": {"right": sum(not f[2] for f in by_weight), "wrong": sum(f[2] for f in by_weight)},
        "first_that_fits_in_table_order": {"right": sum(not f[2] for f in first), "wrong": sum(f[2] for f in first)},
        "first_run_only": {"answers": len(first_run_only), "right": sum(not f[2] for f in first_run_only)},
        "first_run_and_7_retries_least_weight": {"answers": len(eight), "right": sum(not f[2] for f in eight)},
        "mean_passes_all_chains": float(np.mean([sum(r["spent"]) for r in results])) if results else 0.0,
        "mean_passes_until_first_fit": float(np.mean([sum(r["spent"][:min(f[0] for f in r["found"]) + 1]) for r in rescued])) if rescued else 0.0,
        "seconds": round(time.time() - start),
    }
    summary["failures_after_least_weight"] = totals["failures"] - summary["least_weight_of_all"]["right"]
    summary["failures_after_first_fit"] = totals["failures"] - summary["first_that_fits_in_table_order"]["right"]
    print(json.dumps(summary, indent=1), flush=True)
    with open(os.path.join(os.path.dirname(os.path.abspath(__file__)), "out", f"rescue_probe_{name}_{table}_L{limit}_R{rounds}.json"), "w") as handle:
        json.dump(summary, handle, indent=1)


if __name__ == "__main__":
    main()
