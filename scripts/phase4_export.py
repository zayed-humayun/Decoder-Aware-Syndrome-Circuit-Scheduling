"""Phase 4: write one decoding puzzle and test cases as a C header for the RISC-V decoders.

The header holds the puzzle (detector by detector, and as the small table of
das/pattern.py), a set of sampled test cases, and for each test case what the
Python reference decoder (das/minsum.py) answers. riscv/bench.c compares.

Usage:
    python scripts/phase4_export.py OUT.h --code bb144 --tests 40
    python scripts/phase4_export.py OUT.h --code bb144 --sx -051423 --sz 051423- --p 0.004
"""
import argparse
import os
import sys

import numpy as np

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
from das import PUBLISHED_SX, PUBLISHED_SZ, DecodingPuzzle, NoiseModel, get_code, memory_circuit, published_round  # noqa: E402
from das.minsum import IntegerMinSum, guess_hash, quantize_priors  # noqa: E402
from das.pattern import pattern_layout, torus_word  # noqa: E402


def parse_order(text: str | None, default: tuple) -> tuple:
    if text is None:
        return default
    return tuple(None if ch == "-" else int(ch) for ch in text)


def c_array(ctype: str, name: str, values, per_line: int = 16) -> str:
    values = [int(v) for v in values]
    rows = [", ".join(str(v) for v in values[i:i + per_line]) for i in range(0, len(values), per_line)]
    return f"static const {ctype} {name}[] = {{\n    " + ",\n    ".join(rows) + "\n};\n"


def prepare(args) -> dict:
    """The puzzle of the chosen code and gate order, in the pattern numbering, with its whole-number confidences."""
    code = get_code(args.code)
    sx, sz = parse_order(args.sx, PUBLISHED_SX), parse_order(args.sz, PUBLISHED_SZ)
    rounds = args.rounds or code.published_distance
    circuit = memory_circuit(code, published_round(code, sx, sz), rounds, NoiseModel.uniform(args.p), args.basis)
    puzzle = DecodingPuzzle.from_circuit(circuit, code)
    layout = pattern_layout(puzzle, code)
    matrix = layout.check_matrix()
    order_text = "".join("-" if d is None else str(d) for d in sx) + "/" + "".join("-" if d is None else str(d) for d in sz)
    return {
        "code": code, "circuit": circuit, "puzzle": puzzle, "layout": layout, "matrix": matrix, "rounds": rounds,
        "llr": quantize_priors(puzzle.priors()[layout.col_order], args.scale),
        "class_llr": quantize_priors(layout.priors, args.scale),
        "order_text": order_text, "name": f"{args.code}_{order_text}_r{rounds}_{args.basis}_p{args.p}",
    }


def puzzle_arrays(layout, matrix, llr, class_llr) -> list[str]:
    """The puzzle as C arrays and the `PUZZLE` structure of riscv/minsum.h."""
    row_weights = np.diff(matrix.indptr)
    col_weights = np.bincount(matrix.indices, minlength=matrix.shape[1])
    row_class_ptr = np.searchsorted(layout.edge_row_class, np.arange(layout.row_classes + 1))
    return [
        c_array("uint32_t", "d_row_ptr", matrix.indptr),
        c_array("uint16_t", "d_col", matrix.indices),
        c_array("int16_t", "d_llr", llr),
        c_array("uint16_t", "d_pc_row_ptr", row_class_ptr),
        c_array("uint16_t", "d_pc_col_class", layout.edge_col_class),
        c_array("uint8_t", "d_pc_shift", layout.edge_shift),
        c_array("uint8_t", "d_pc_inverse", layout.inverse_shift),
        c_array("uint16_t", "d_pc_shift_table", layout.shifts.ravel(), per_line=layout.lanes),
        c_array("uint32_t", "d_pc_torus", [torus_word(layout.grid, step) for step in layout.shift_steps], per_line=8),
        c_array("int16_t", "d_pc_llr", class_llr),
        "static const ms_puzzle PUZZLE = {\n"
        f"    {matrix.shape[0]}, {matrix.shape[1]}, {matrix.nnz}, {int(row_weights.max())}, {int(col_weights.max())},\n"
        "    d_row_ptr, d_col, d_llr,\n"
        f"    {layout.lanes}, {layout.row_classes}, {layout.col_classes}, {layout.edge_classes}, {len(layout.shifts)},\n"
        "    d_pc_row_ptr, d_pc_col_class, d_pc_shift, d_pc_inverse, d_pc_shift_table, d_pc_llr, d_pc_torus,\n};\n",
    ]


def puzzle_info(name: str, layout, matrix) -> dict:
    row_weights = np.diff(matrix.indptr)
    col_weights = np.bincount(matrix.indices, minlength=matrix.shape[1])
    return {
        "name": name, "rows": matrix.shape[0], "cols": matrix.shape[1], "edges": int(matrix.nnz),
        "max_row": int(row_weights.max()), "max_col": int(col_weights.max()),
        "lanes": layout.lanes, "row_classes": layout.row_classes, "col_classes": layout.col_classes,
        "edge_classes": layout.edge_classes, "shifts": len(layout.shifts),
    }


def export(args) -> dict:
    made = prepare(args)
    code, circuit, layout, matrix, llr, rounds = (made[k] for k in ("code", "circuit", "layout", "matrix", "llr", "rounds"))
    decoder = IntegerMinSum(matrix, llr, max_passes=args.max_passes)

    detectors = circuit.compile_detector_sampler(seed=args.seed).sample(args.tests)
    passes, converged, hashes = [], [], []
    for syndrome in detectors:
        guess, used, fits = decoder.decode(syndrome)
        passes.append(used)
        converged.append(int(fits))
        hashes.append(guess_hash(guess))
    packed = np.packbits(detectors.astype(np.uint8), axis=1, bitorder="little")

    parts = [
        f"/* Generated by scripts/phase4_export.py. {code}, gate order {made['order_text']}, {rounds} rounds,\n"
        f" * {args.basis} experiment, error rate {args.p}, confidence scale {args.scale}. */\n",
        '#include "minsum.h"\n',
        f'#define PUZZLE_NAME "{made["name"]}"\n#define TEST_COUNT {args.tests}\n#define TEST_MAX_PASSES {args.max_passes}\n',
        *puzzle_arrays(layout, matrix, llr, made["class_llr"]),
        f"static const uint8_t test_syndrome[TEST_COUNT][{packed.shape[1]}] = {{\n"
        + "".join("    {" + ", ".join(str(int(v)) for v in row) + "},\n" for row in packed) + "};\n",
        c_array("int16_t", "test_passes", passes),
        c_array("uint8_t", "test_converged", converged),
        c_array("uint32_t", "test_hash", hashes, per_line=8),
    ]
    with open(args.out, "w") as handle:
        handle.write("\n".join(parts))
    info = puzzle_info(made["name"], layout, matrix)
    info.update({"tests": args.tests, "passes": int(sum(passes)), "converged": int(sum(converged))})
    return info


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("out")
    parser.add_argument("--code", default="bb72")
    parser.add_argument("--sx", default=None, help="X-check gate order, e.g. -143502 (default: published)")
    parser.add_argument("--sz", default=None, help="Z-check gate order, e.g. 350124- (default: published)")
    parser.add_argument("--rounds", type=int, default=None)
    parser.add_argument("--basis", default="X")
    parser.add_argument("--p", type=float, default=0.003)
    parser.add_argument("--scale", type=int, default=8, help="confidence = round(scale * ln((1-p)/p))")
    parser.add_argument("--tests", type=int, default=40)
    parser.add_argument("--max-passes", type=int, default=100)
    parser.add_argument("--seed", type=int, default=11)
    print(export(parser.parse_args()))


if __name__ == "__main__":
    main()
