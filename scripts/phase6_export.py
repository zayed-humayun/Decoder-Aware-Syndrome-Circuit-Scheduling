"""Write one decoding puzzle, retry tables and test cases as a C header for the RISC-V retry decoders.

The header holds the puzzle (as scripts/phase4_export.py writes it), the two
fixed tables of retries, a set of test cases (mostly ones on which BP gets
stuck), and for each test case what the Python reference (das/retry.py)
answers for every number of retries side by side from 1 to 16.
riscv/bench_retry.c compares.

Usage:
    python scripts/phase6_export.py OUT.h --code bb72 --p 0.003
"""
import argparse
import os
import sys

import numpy as np

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.join(ROOT, "scripts"))
import phase4_export  # noqa: E402
from phase4_export import c_array  # noqa: E402
from das.minsum import guess_hash  # noqa: E402
from das.retry import RetryDecoder, RetryPlan, RetrySettings, decode_with_plan  # noqa: E402

BLOCK_OPTIONS = 16
SETTINGS = RetrySettings()
PLAN_KEYS = ("one", "mixed")  # the two tables
# The rules the test program can run: a whole table, or "single" = one batch of one-fault retries and no more.
RULES = ("one", "mixed", "single")


def plans() -> dict:
    """The two tables of retries the hardware decoder is built and judged with."""
    return {"one": RetryPlan.one_fault(SETTINGS.candidates),
            "mixed": RetryPlan.mixed(100, SETTINGS.candidates, SETTINGS.max_weight)}


def candidate_hash(candidates: np.ndarray) -> int:
    """FNV-1a over the candidates' fault numbers, two bytes each, low byte first (as in riscv/minsum_retry.c)."""
    value = 0x811C9DC5
    for fault in np.asarray(candidates).tolist():
        value = ((value ^ (fault & 255)) * 0x01000193) & 0xFFFFFFFF
        value = ((value ^ (fault >> 8)) * 0x01000193) & 0xFFFFFFFF
    return value


def c_table(ctype: str, name: str, table: np.ndarray) -> str:
    """A [plans][block options][tests] array."""
    text = f"static const {ctype} {name}[{table.shape[0]}][{table.shape[1]}][{table.shape[2]}] = {{\n"
    for plan in table:
        text += "    {\n" + "".join("        {" + ", ".join(str(int(v)) for v in row) + "},\n" for row in plan) + "    },\n"
    return text + "};\n"


def plan_source(key: str, plan: RetryPlan) -> str:
    pointer = np.concatenate([[0], np.cumsum([len(ranks) for ranks in plan.ranks])])
    return (
        c_array("uint16_t", f"plan_{key}_ptr", pointer)
        + c_array("uint8_t", f"plan_{key}_rank", [r for ranks in plan.ranks for r in ranks])
        + c_array("uint8_t", f"plan_{key}_max", [max(ranks) for ranks in plan.ranks])
    )


def choose_tests(decoder: RetryDecoder, detectors: np.ndarray, stuck: int, solved: int) -> np.ndarray:
    """The first `stuck` samples on which BP gets stuck and the first `solved` on which it does not, in sampling order."""
    chosen, left = [], {True: solved, False: stuck}
    for number, syndrome in enumerate(detectors):
        fits = decoder.decoder.decode(syndrome)[2]
        if left[fits]:
            left[fits] -= 1
            chosen.append(number)
        if not any(left.values()):
            break
    return np.array(chosen)


def export(args) -> dict:
    made = phase4_export.prepare(args)
    layout, matrix, llr = made["layout"], made["matrix"], made["llr"]
    decoder = RetryDecoder(matrix, llr, SETTINGS)
    pool = made["circuit"].compile_detector_sampler(seed=args.seed).sample(args.pool)
    chosen = choose_tests(decoder, pool, args.stuck, args.solved)
    detectors = np.vstack([pool[chosen], np.zeros((1, pool.shape[1]), dtype=pool.dtype)])  # and the case "nothing fired"
    tests = len(detectors)
    table = plans()

    first_passes, first_converged, candidates, candidate_hashes = [], [], [], []
    shape = (len(RULES), BLOCK_OPTIONS, tests)
    winner, batches, batch_passes, hashes = (np.zeros(shape, dtype=np.int64) for _ in range(4))
    rescued = np.zeros(shape, dtype=np.int64)
    for t, syndrome in enumerate(detectors):
        records = {key: decode_with_plan(decoder, syndrome, table[key]) for key in PLAN_KEYS}
        for which, rule in enumerate(RULES):
            record = records["one" if rule == "single" else rule]
            if which == 0:
                first_passes.append(record.passes)
                first_converged.append(int(record.fits))
                found = record.candidates if record.candidates is not None else np.zeros(0, dtype=np.int64)
                candidates.append(len(found))
                candidate_hashes.append(candidate_hash(found) if not record.fits else 0)
            for blocks in range(1, BLOCK_OPTIONS + 1):
                position, spent = record.batched(blocks, SETTINGS.trial_passes, blocks if rule == "single" else None)
                b = blocks - 1
                winner[which, b, t] = -1 if position is None else record.trial[position]
                batches[which, b, t] = len(spent)
                batch_passes[which, b, t] = sum(spent)
                hashes[which, b, t] = guess_hash(record.answer(position))
                rescued[which, b, t] = position is not None

    packed = np.packbits(detectors.astype(np.uint8), axis=1, bitorder="little")
    parts = [
        f"/* Generated by scripts/phase6_export.py. {made['code']}, gate order {made['order_text']}, {made['rounds']} rounds,\n"
        f" * {args.basis} experiment, error rate {args.p}, confidence scale {args.scale}. */\n",
        '#include "minsum.h"\n#include "retry.h"\n',
        f'#define PUZZLE_NAME "{made["name"]}"\n#define RT_TEST_COUNT {tests}\n#define RT_BLOCK_OPTIONS {BLOCK_OPTIONS}\n',
        *phase4_export.puzzle_arrays(layout, matrix, llr, made["class_llr"]),
        *(plan_source(key, table[key]) for key in PLAN_KEYS),
        "static const rt_plan RT_PLANS[] = {\n" + "".join(
            f'    {{"{table[key].name}", {len(table[key].ranks)}, plan_{key}_ptr, plan_{key}_rank, plan_{key}_max, '
            f"{SETTINGS.candidates}, {SETTINGS.first_passes}, {SETTINGS.trial_passes}}},\n" for key in PLAN_KEYS) + "};\n",
        f"static const uint8_t rt_syndrome[RT_TEST_COUNT][{packed.shape[1]}] = {{\n"
        + "".join("    {" + ", ".join(str(int(v)) for v in row) + "},\n" for row in packed) + "};\n",
        c_array("int16_t", "rt_first_passes", first_passes),
        c_array("uint8_t", "rt_first_converged", first_converged),
        c_array("int16_t", "rt_candidates", candidates),
        c_array("uint32_t", "rt_candidate_hash", candidate_hashes, per_line=8),
        c_table("int16_t", "rt_winner", winner),
        c_table("int16_t", "rt_batches", batches),
        c_table("int32_t", "rt_batch_passes", batch_passes),
        c_table("uint32_t", "rt_guess_hash", hashes),
    ]
    with open(args.out, "w") as handle:
        handle.write("\n".join(parts))
    info = phase4_export.puzzle_info(made["name"], layout, matrix)
    info.update({
        "tests": tests, "stuck": tests - int(sum(first_converged)), "first_passes": int(sum(first_passes)),
        "fewest_candidates": int(min(c for c, fits in zip(candidates, first_converged) if not fits)),
        # per plan and number of blocks: how many test cases a retry solves, and the passes of all batches
        "rescued": {key: rescued[which].sum(axis=1).tolist() for which, key in enumerate(RULES)},
        "batch_passes": {key: batch_passes[which].sum(axis=1).tolist() for which, key in enumerate(RULES)},
        "batches": {key: batches[which].sum(axis=1).tolist() for which, key in enumerate(RULES)},
        # per test case, to choose which ones to log instruction by instruction
        "test_stuck": [1 - c for c in first_converged],
        "test_rescued": {key: rescued[which].tolist() for which, key in enumerate(RULES)},
        "test_batch_passes": {key: batch_passes[which].tolist() for which, key in enumerate(RULES)},
        "plan_bytes": {key: 2 * (len(table[key].ranks) + 1) + sum(len(r) for r in table[key].ranks) + len(table[key].ranks)
                       for key in PLAN_KEYS},
    })
    return info


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("out")
    parser.add_argument("--code", default="bb72")
    parser.add_argument("--sx", default=None)
    parser.add_argument("--sz", default=None)
    parser.add_argument("--rounds", type=int, default=None)
    parser.add_argument("--basis", default="X")
    parser.add_argument("--p", type=float, default=0.003)
    parser.add_argument("--scale", type=int, default=8)
    parser.add_argument("--stuck", type=int, default=16, help="test cases on which BP gets stuck")
    parser.add_argument("--solved", type=int, default=6, help="test cases BP solves itself")
    parser.add_argument("--pool", type=int, default=4000, help="samples to choose the test cases from")
    parser.add_argument("--seed", type=int, default=23)
    print(export(parser.parse_args()))


if __name__ == "__main__":
    main()
