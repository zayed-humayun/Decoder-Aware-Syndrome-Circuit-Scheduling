"""Tests for Phase 4: the pattern table, the whole-number decoder, and the C decoders."""
import argparse
import os
import random
import shutil
import subprocess
import sys

import numpy as np
import pytest

from das import DecodingPuzzle, NoiseModel, get_code, memory_circuit, published_round, sequential_round
from das.minsum import IntegerMinSum, quantize_priors
from das.pattern import pattern_layout

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "scripts"))


def _published(rounds: int = 3, p: float = 0.003):
    code = get_code("bb72")
    circuit = memory_circuit(code, published_round(code), rounds, NoiseModel.uniform(p), "X")
    return code, circuit, DecodingPuzzle.from_circuit(circuit, code)


def test_pattern_table_rebuilds_the_puzzle_exactly():
    code, _, puzzle = _published()
    layout = pattern_layout(puzzle, code)
    original = puzzle.check_matrix().tocsc()[:, layout.col_order].tocsr()
    rebuilt = layout.check_matrix()
    assert (original != rebuilt).nnz == 0
    assert layout.lanes == 36 and layout.row_classes == 4
    assert layout.col_classes * 36 == len(puzzle.faults)
    assert layout.edge_classes * 36 == rebuilt.nnz
    # opposite shifts undo each other
    for s, back in enumerate(layout.inverse_shift):
        assert np.array_equal(layout.shifts[s][layout.shifts[back]], np.arange(36))
    assert layout.table_bytes() < rebuilt.nnz * 2 / 5  # far smaller than one 16-bit index per connection


def test_pattern_table_needs_the_pattern():
    code = get_code("bb72")
    rng = random.Random(3)
    own_order = [rng.sample(range(6), 6) for _ in range(code.n2)]
    circuit = memory_circuit(code, sequential_round(code, own_order, own_order), 3, NoiseModel.uniform(0.003), "X")
    with pytest.raises(ValueError):
        pattern_layout(DecodingPuzzle.from_circuit(circuit, code), code)


def test_whole_number_decoder_on_easy_cases():
    code, _, puzzle = _published()
    matrix = puzzle.check_matrix().tocsr()
    decoder = IntegerMinSum(matrix, quantize_priors(puzzle.priors()))
    guess, passes, fits = decoder.decode(np.zeros(matrix.shape[0], dtype=np.uint8))
    assert fits and passes == 0 and not guess.any()
    rng = np.random.default_rng(4)
    for fault in rng.choice(matrix.shape[1], size=25, replace=False):
        syndrome = np.asarray(matrix[:, [fault]].todense()).ravel()
        guess, passes, fits = decoder.decode(syndrome)
        assert fits and 1 <= passes <= 20
        assert np.array_equal((matrix @ guess) % 2, syndrome)


def test_whole_number_decoder_is_as_good_as_the_exact_one():
    ldpc = pytest.importorskip("ldpc")
    code, circuit, puzzle = _published(rounds=6)
    matrix = puzzle.check_matrix().tocsr()
    detectors = circuit.compile_detector_sampler(seed=5).sample(300)
    whole = IntegerMinSum(matrix, quantize_priors(puzzle.priors()))
    exact = ldpc.BpDecoder(
        matrix, error_channel=list(puzzle.priors()), max_iter=100, bp_method="minimum_sum",
        ms_scaling_factor=0.0, schedule="parallel",
    )
    solved_whole = sum(whole.decode(s)[2] for s in detectors)
    solved_exact = 0
    for s in detectors:
        exact.decode(s.astype(np.uint8))
        solved_exact += bool(exact.converge)
    assert solved_exact > 250
    assert abs(solved_whole - solved_exact) <= 12  # within 4 percentage points on 300 cases


def _export(folder, tests: int = 12) -> dict:
    import phase4_export

    args = argparse.Namespace(
        out=str(folder / "puzzle_data.h"), code="bb72", sx=None, sz=None, rounds=3, basis="X", p=0.004,
        scale=8, tests=tests, max_passes=100, seed=11,
    )
    return phase4_export.export(args)


def _fields(line: str) -> dict:
    return dict(item.split("=", 1) for item in line.split())


def test_plain_c_decoder_matches_the_reference(tmp_path):
    compiler = shutil.which("cc") or shutil.which("gcc")
    if compiler is None:
        pytest.skip("no C compiler")
    info = _export(tmp_path)
    binary = tmp_path / "bench"
    sources = [os.path.join(ROOT, "riscv", name) for name in ("bench.c", "minsum_scalar.c")]
    subprocess.run([compiler, "-O2", "-I", os.path.join(ROOT, "riscv"), "-I", str(tmp_path), *sources, "-o", str(binary)], check=True)
    result = _fields(subprocess.run([str(binary), "scalar"], capture_output=True, text=True, check=True).stdout)
    assert result["status"] == "ok" and result["mismatches"] == "0"
    assert int(result["passes"]) == info["passes"] and int(result["converged"]) == info["converged"]


def test_riscv_vector_decoders_match_the_reference(tmp_path):
    clang, qemu = shutil.which("clang"), shutil.which("qemu-riscv64")
    if clang is None or qemu is None:
        pytest.skip("needs clang with the RISC-V target and qemu-riscv64")
    info = _export(tmp_path)
    binary = tmp_path / "bench_v"
    sources = [os.path.join(ROOT, "riscv", name) for name in ("bench.c", "minsum_scalar.c", "minsum_vector.c", "minsum_pattern.c", "minsum_slide.c", "minsum_torus.c")]
    build = subprocess.run(
        [clang, "--target=riscv64-linux-gnu", "-march=rv64gcv", "-O2", "-static", "-I", os.path.join(ROOT, "riscv"),
         "-I", str(tmp_path), *sources, "-o", str(binary)],
        capture_output=True, text=True,
    )
    if build.returncode != 0:
        pytest.skip("clang cannot build RISC-V programs here (cross libraries missing)")
    for bits in (128, 512):
        for kind in ("vector", "pattern", "slide"):  # the torus decoder needs the custom instruction: tests/test_phase5.py
            run = subprocess.run([qemu, "-cpu", f"rv64,v=true,vlen={bits}", str(binary), kind], capture_output=True, text=True)
            result = _fields(run.stdout.strip().splitlines()[-1])
            assert result["status"] == "ok" and result["mismatches"] == "0", (bits, kind, run.stdout, run.stderr)
            assert int(result["passes"]) == info["passes"]


def test_profile_sorts_instructions_and_counts_registers():
    import phase4_profile as profile

    assert profile.classify("c.addi", 8) == ("plain", 0)
    assert profile.classify("vsetvli", 8) == ("setup", 0)
    assert profile.classify("vluxei16.v", 8) == ("memory lookup", 16)
    assert profile.classify("vle16.v", 8) == ("load/store", 16)
    assert profile.classify("vrgather.vv", 16) == ("lane shuffle", 16)
    assert profile.classify("vrgatherei16.vv", 8) == ("lane shuffle", 16)
    assert profile.classify("vwsub.wv", 8) == ("arithmetic", 16)
    assert profile.classify("vmxor.mm", 8) == ("arithmetic", 1)
    # a full group of 8-bit lanes at 256 bits fills one register; its 16-bit partner two
    assert profile.registers_filled(8, 8, 1.0, 256, None) == 1
    assert profile.registers_filled(16, 8, 1.0, 256, None) == 2
    # 72 lanes in use: 8-bit data fills three 256-bit registers, 16-bit data five, masks one
    assert profile.registers_filled(8, 8, 4.0, 256, 72) == 3
    assert profile.registers_filled(16, 16, 8.0, 256, 72) == 5
    assert profile.registers_filled(1, 8, 4.0, 256, 72) == 1
    assert profile.registers_filled(0, 8, 4.0, 256, 72) == 0


def test_report_compares_the_two_orders():
    import phase4_run as run

    def block(edges, check, fault, passes):
        return {
            "puzzle": {"edges": edges, "tests": 2, "passes": passes},
            "spike": [{"decoder": "pattern", "vector_bits": 256, "status": "ok", "passes": passes,
                       "check_instructions": check, "fault_instructions": fault}],
        }

    lines = run.compare_orders({"bb144": block(100, 1200, 1000, 10), "bb144_small": block(90, 1080, 900, 10)})
    assert any("0.900" in line and "pattern" in line for line in lines)
    assert run.compare_orders({"bb144": block(100, 1200, 1000, 10)}) == []
