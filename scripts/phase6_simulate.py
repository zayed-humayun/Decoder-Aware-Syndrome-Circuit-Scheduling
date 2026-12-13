"""How well the hardware's retry rules decode, and how many passes they use.

The RISC-V retry decoder (riscv/minsum_retry.c) follows fixed rules: a fixed
table of retries, run a few at a time, the first one to fit wins. This script
decodes many simulated runs with exactly those rules (das/retry.py, the same
Python reference the RISC-V decoder is checked against) and counts wrong
answers, batches and passes for every number of retries side by side.

The simulated runs are the same ones as in scripts/phase6_retries.py (same
seeds, and the same number of runs per seed, which is what --chunk sets), so
its numbers for BP alone must come out identical; scripts/phase6_report.py
checks that. Faults are numbered as the hardware numbers them
(das/pattern.py), which decides ties between candidates.

Usage (the commands behind the stored results):
    python scripts/phase6_simulate.py run --code bb72 --p 0.003 --shots 12000
    python scripts/phase6_simulate.py run --code bb72 --p 0.001 --shots 40000 --chunk 500
    python scripts/phase6_simulate.py run --code bb144 --p 0.003 --shots 3000 --chunk 50
    python scripts/phase6_simulate.py run --code bb144 --p 0.004 --shots 1500 --chunk 50
Results: results/phase6_simulation.json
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
sys.path.insert(0, os.path.join(ROOT, "scripts"))
from das import DecodingPuzzle, NoiseModel, get_code, memory_circuit, published_round, quantize_priors  # noqa: E402
from das.pattern import pattern_layout  # noqa: E402
from das.retry import PlanRecord, RetryDecoder, candidate_faults  # noqa: E402
from phase6_retries import ORDERS, key_of, seed_of  # noqa: E402
from phase6_export import SETTINGS, plans  # noqa: E402

JSON_PATH = os.path.join(ROOT, "results", "phase6_simulation.json")
BLOCKS = (1, 2, 3, 4, 7, 14)  # retries side by side
# "single": one batch of one-fault retries and no more. "one": the whole one-fault table (50 retries).
# "mixed": the whole table of 100 retries that assume 1 to 10 faults.
RULES = ("single", "one", "mixed")

_W: dict = {}


def _init(code_name: str, order_name: str, basis: str, p: float) -> None:
    code = get_code(code_name)
    sx, sz = ORDERS[code_name][order_name]
    circuit = memory_circuit(code, published_round(code, sx, sz), code.published_distance, NoiseModel.uniform(p), basis)
    puzzle = DecodingPuzzle.from_circuit(circuit, code)
    layout = pattern_layout(puzzle, code)
    _W.update(
        circuit=circuit,
        observables=puzzle.observable_matrix().tocsr()[:, layout.col_order].astype(np.int32),
        retry=RetryDecoder(layout.check_matrix(), quantize_priors(puzzle.priors()[layout.col_order]), SETTINGS),
        plans=plans(),
    )


def empty_counts() -> dict:
    counts = {"shots": 0, "bp_passes": 0, "bp_stuck": 0, "bp_wrong": 0, "candidates": 0, "few_candidates": 0, "seconds": 0.0}
    for rule in RULES:
        for blocks in BLOCKS:
            for what in ("unsolved", "wrong", "batches", "batch_passes", "retries"):
                counts[f"{what}_{rule}_{blocks}"] = 0
    return counts


def merge(total: dict, part: dict) -> None:
    for key, value in part.items():
        total[key] += value


def decode_all(retry: RetryDecoder, syndrome: np.ndarray, table: dict) -> tuple[PlanRecord, dict]:
    """BP once, then every retry of both tables once (a retry that both tables contain is run once)."""
    guess, passes, fits, flips = retry.decoder.decode_counting_flips(syndrome)
    first = PlanRecord(guess, passes, fits)
    if fits:
        return first, {}
    candidates = candidate_faults(flips, SETTINGS.candidates)
    done: dict = {}
    records = {}
    for key, plan in table.items():
        usable = plan.usable(len(candidates))
        record = PlanRecord(guess, passes, fits, candidates, np.array(usable, dtype=np.int64),
                            np.zeros(len(usable), dtype=np.int64), np.zeros(len(usable), dtype=bool), [None] * len(usable))
        for position, t in enumerate(usable):
            ranks = plan.ranks[t]
            if ranks not in done:
                assumed = candidates[list(ranks)]
                trial_guess, trial_passes, trial_fits = retry.decoder.decode(retry.flipped_syndrome(syndrome, assumed), SETTINGS.trial_passes)
                if trial_fits:
                    trial_guess[assumed] ^= 1
                done[ranks] = (trial_passes, trial_fits, trial_guess if trial_fits else None)
            record.trial_passes[position], record.trial_fits[position], record.trial_guess[position] = done[ranks]
        records[key] = record
    return first, records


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
        first, records = decode_all(retry, detectors[shot], _W["plans"])
        counts["bp_passes"] += first.passes
        if first.fits:
            counts["bp_wrong"] += wrong(first.guess, shot)
            continue
        counts["bp_stuck"] += 1
        found = len(records["one"].candidates)
        counts["candidates"] += found
        counts["few_candidates"] += found < SETTINGS.candidates
        verdict: dict = {}  # (rule's table, position of the winner) -> wrong?
        for rule in RULES:
            record = records["mixed" if rule == "mixed" else "one"]
            for blocks in BLOCKS:
                winner, spent = record.batched(blocks, SETTINGS.trial_passes, blocks if rule == "single" else None)
                tag = f"{rule}_{blocks}"
                counts[f"batches_{tag}"] += len(spent)
                counts[f"batch_passes_{tag}"] += sum(spent)
                counts[f"retries_{tag}"] += min(len(spent) * blocks, int(len(record.trial) if rule != "single" else min(blocks, len(record.trial))))
                if winner is None:
                    counts[f"unsolved_{tag}"] += 1
                    continue
                where = (rule == "mixed", winner)
                if where not in verdict:
                    verdict[where] = wrong(record.trial_guess[winner], shot)
                counts[f"wrong_{tag}"] += verdict[where]
    counts["seconds"] = time.perf_counter() - start
    return counts


def run_one(code: str, order_name: str, basis: str, p: float, shots: int, workers: int, seed: int, chunk: int) -> dict:
    sizes = [chunk] * (shots // chunk) + ([shots % chunk] if shots % chunk else [])
    tasks = [(size, seed_of(seed, index)) for index, size in enumerate(sizes)]
    total = empty_counts()
    with mp.get_context().Pool(workers, initializer=_init, initargs=(code, order_name, basis, p)) as pool:
        for part in pool.imap(_chunk, tasks):
            merge(total, part)
    return total


def load() -> dict:
    if os.path.exists(JSON_PATH):
        with open(JSON_PATH) as handle:
            return json.load(handle)
    return {"settings": {}, "runs": {}}


def failures(counts: dict, tag: str) -> int:
    return counts["bp_wrong"] + counts[f"unsolved_{tag}"] + counts[f"wrong_{tag}"]


def pooled(data: dict, code: str, order_name: str, p: float) -> dict | None:
    """X and Z experiments added together."""
    total = None
    for basis in "XZ":
        part = data["runs"].get(key_of(code, order_name, basis, p))
        if part is None:
            continue
        if total is None:
            total = empty_counts()
        merge(total, {k: v for k, v in part.items() if k in total})
    return total


def run(args) -> None:
    data = load()
    table = plans()
    data["settings"] = {
        "first_passes": SETTINGS.first_passes, "trial_passes": SETTINGS.trial_passes, "candidates": SETTINGS.candidates,
        "blocks": list(BLOCKS), "rules": list(RULES), "plans": {key: plan.name for key, plan in table.items()},
    }
    for p in args.p:
        for order_name in args.orders:
            for number, basis in enumerate(args.bases):
                start = time.time()
                seed = args.seed * 2 + number  # as in scripts/phase6_retries.py: the same simulated runs
                counts = run_one(args.code, order_name, basis, p, args.shots, args.workers, seed, args.chunk)
                counts.update(code=args.code, order=order_name, basis=basis, p=p, seed=args.seed, chunk=args.chunk)
                data["runs"][key_of(args.code, order_name, basis, p)] = counts
                with open(JSON_PATH, "w") as handle:
                    json.dump(data, handle, indent=1)
                stuck = counts["bp_stuck"]
                print(
                    f"{args.code} {order_name} {basis} p={p}: {counts['shots']} runs, BP stuck {stuck}, wrong: BP alone "
                    f"{stuck + counts['bp_wrong']}, one batch of 3: {failures(counts, 'single_3')}, table of 50 by 3: "
                    f"{failures(counts, 'one_3')}, by 14: {failures(counts, 'one_14')}, table of 100 by 7: {failures(counts, 'mixed_7')}"
                    f"  [{time.time() - start:.0f} s]", flush=True)


def main() -> None:
    parser = argparse.ArgumentParser()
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
    args = parser.parse_args()
    run(args)


if __name__ == "__main__":
    main()
