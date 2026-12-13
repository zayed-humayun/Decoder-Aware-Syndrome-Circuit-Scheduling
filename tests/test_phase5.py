"""Tests for Phase 5: the torus rotate, the slides that replace it, the instruction in Spike, and the time estimate."""
import argparse
import os
import shutil
import subprocess
import sys

import numpy as np
import pytest

from das import DecodingPuzzle, NoiseModel, get_code, memory_circuit, published_round
from das import cost
from das.pattern import pattern_layout, torus_rotate, torus_word

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "scripts"))


def test_every_shift_of_the_puzzle_is_a_torus_rotation():
    code = get_code("bb72")
    circuit = memory_circuit(code, published_round(code), 3, NoiseModel.uniform(0.003), "X")
    layout = pattern_layout(DecodingPuzzle.from_circuit(circuit, code), code)
    assert layout.grid == (code.l, code.m) and len(layout.shift_steps) == len(layout.shifts)
    lanes = np.arange(layout.lanes)
    for table, step in zip(layout.shifts, layout.shift_steps):
        assert np.array_equal(torus_rotate(lanes, layout.grid, step), table)


def test_torus_word_packs_the_four_numbers():
    assert torus_word((12, 6), (3, 5)) == 3 | 5 << 8 | 12 << 16 | 6 << 24
    assert torus_word((6, 6), (0, 0)) == 6 << 16 | 6 << 24
    with pytest.raises(ValueError):
        torus_word((300, 6), (0, 0))
    with pytest.raises(ValueError):
        torus_word((0, 6), (0, 0))


def _rotate_with_slides(values: np.ndarray, grid: tuple, step: tuple, register_lanes: int) -> np.ndarray:
    """The slide decoder's way (riscv/minsum_pattern_kernel.inc), on a register group of `register_lanes` lanes."""
    (l, m), (a, b) = grid, step
    vl = l * m

    def slide_down(source, amount):  # lane p takes source[p + amount]; past the register's end it reads 0
        out = np.zeros(register_lanes, dtype=source.dtype)
        out[: register_lanes - amount] = source[amount:]
        return out

    def slide_up(target, source, amount, mask=None):  # lanes amount..vl-1 take source[p - amount], where the mask allows
        out = target.copy()
        for p in range(amount, vl):
            if mask is None or mask[p]:
                out[p] = source[p - amount]
        return out

    out = np.full(register_lanes, -1, dtype=np.int64)
    out[:vl] = values
    if a:
        out = slide_up(slide_down(out, a * m), out, vl - a * m)
    if b:
        wraps = (np.arange(register_lanes) % m) >= m - b
        out = slide_up(slide_down(out, b), out, m - b, wraps)
    return out[:vl]


def test_four_slides_do_the_same_as_the_torus_rotation():
    for grid, register_lanes in (((6, 6), 64), ((12, 6), 128), ((9, 6), 64), ((5, 1), 8), ((3, 4), 12)):
        values = np.arange(grid[0] * grid[1]) * 7 + 3
        for a in range(grid[0]):
            for b in range(grid[1]):
                assert np.array_equal(_rotate_with_slides(values, grid, (a, b), register_lanes), torus_rotate(values, grid, (a, b)))


def test_prices_come_from_the_measurements():
    timings = cost.load_timings()
    assert timings["source"]["repository"].endswith("rvv-bench-results")
    chip = timings["chips"]["spacemit_x60"]
    assert chip["vector_bits"] == 256
    assert cost.column(8, 4.0) == "e8m4" and cost.column(16, 0.5) == "e16mf2"
    gather = cost.instruction_price(chip, "vrgather.vv", False, 16, 8.0)
    slide_down = cost.instruction_price(chip, "vslidedown.vx", False, 16, 8.0)
    slide_up = cost.instruction_price(chip, "vslideup.vx", False, 16, 8.0)
    assert gather > 5 * (slide_down + slide_up)  # the general permute is far dearer than two slides on this processor
    # the custom instruction is priced from the slides
    assert cost.instruction_price(chip, "vtrot.vx", False, 16, 8.0, "two slides") == slide_down + slide_up
    assert cost.instruction_price(chip, "vtrot.vx", False, 16, 8.0, "one slide") == slide_down
    # a 16-bit load while 8-bit lanes are in force is the 16-bit load of twice the register group
    assert cost.instruction_price(chip, "vle16.v", False, 8, 4.0) == cost.instruction_price(chip, "vle16.v", False, 16, 8.0)
    # whole-register loads and stores are priced as unit-stride ones; plain instructions and vsetvli alike
    assert cost.instruction_price(chip, "vl4re8.v", False, 16, 8.0) == cost.instruction_price(chip, "vle8.v", False, 8, 4.0)
    assert cost.instruction_price(chip, "vs4r.v", False, 16, 8.0) == cost.instruction_price(chip, "vse8.v", False, 8, 4.0)
    assert cost.instruction_price(chip, "c.addi", False, 8, 1.0) == cost.instruction_price(chip, "vsetvli", False, 8, 1.0) == cost.plain_price(chip)
    assert cost.instruction_price(chip, "c.addi", False, 8, 1.0, plain=1.0) == 1.0
    assert cost.instruction_price(chip, "vnosuch.vv", False, 8, 1.0) is None
    assert cost.instruction_price(chip, "vluxei16.v", False, 8, 1.0) is None  # priced per lane instead
    for other in timings["chips"].values():
        assert 0.1 < cost.lookup_price_per_lane(other) < 5
    assert cost.kind_of("vluxei16.v") == "memory lookup" and cost.kind_of("vtrot.vx") == "lane shuffle"
    assert cost.kind_of("vslideup.vx") == "lane shuffle" and cost.kind_of("vlm.v") == "load/store"
    assert cost.kind_of("vmv4r.v") == "arithmetic" and cost.kind_of("vsetvli") == "plain"


def test_cycles_per_pass_adds_up():
    chip = cost.load_timings()["chips"]["spacemit_x60"]
    run = {
        "passes": 9, "decodes": 1,  # 10 check sweeps, 9 fault sweeps
        "executed": {
            "check": [["c.add", False, 8, 1.0, 100], ["vadd.vv", False, 8, 1.0, 50], ["vluxei16.v", False, 8, 1.0, 20]],
            "fault": [["vtrot.vx", False, 8, 4.0, 18], ["vnosuch.vv", False, 8, 1.0, 9]],
        },
    }
    result = cost.cycles_per_pass(chip, run, {"check": 64, "fault": 0}, "one slide", plain=1.0)
    assert result["cycles"]["plain"] == pytest.approx(10.0)
    assert result["cycles"]["arithmetic"] == pytest.approx(5 * cost.instruction_price(chip, "vadd.vv", False, 8, 1.0))
    assert result["cycles"]["lane shuffle"] == pytest.approx(2 * cost.instruction_price(chip, "vslidedown.vx", False, 8, 4.0))
    assert result["cycles"]["memory lookup"] == pytest.approx(64 * cost.lookup_price_per_lane(chip, 1.0))
    assert result["unpriced"] == {"vnosuch.vv e8m1": 1.0}
    assert result["total"] == pytest.approx(sum(result["cycles"].values()))
    # without the number of lanes a memory lookup cannot be priced, and that is reported
    assert "vluxei16.v" in cost.cycles_per_pass(chip, run)["unpriced"]


def _tools():
    clang = shutil.which("clang")
    spike = os.environ.get("SPIKE") or shutil.which("spike")
    pk = os.environ.get("PK") or shutil.which("pk")
    if not (clang and spike and pk and shutil.which("g++")):
        pytest.skip("needs clang with the RISC-V target, g++, Spike and pk (SPIKE and PK can point to them)")
    return clang, spike, pk


def _extension(folder, spike: str) -> str:
    include = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(spike))), "include")
    library = str(folder / "libtorus.so")
    build = subprocess.run(["g++", "-O2", "-shared", "-fPIC", "-std=c++2a", "-I", include, "-I", os.path.join(include, "riscv"),
                            os.path.join(ROOT, "riscv", "spike_ext", "torus_ext.cc"), "-o", library], capture_output=True, text=True)
    if build.returncode != 0:
        pytest.skip("Spike's headers are not installed next to it")
    return library


def test_the_instruction_in_spike(tmp_path):
    clang, spike, pk = _tools()
    library = _extension(tmp_path, spike)
    program = tmp_path / "torus_test"
    build = subprocess.run([clang, "--target=riscv64-linux-gnu", "-march=rv64gcv", "-O2", "-static", "-I", os.path.join(ROOT, "riscv"),
                            os.path.join(ROOT, "riscv", "torus_test.c"), "-o", str(program)], capture_output=True, text=True)
    if build.returncode != 0:
        pytest.skip("clang cannot build RISC-V programs here (cross libraries missing)")
    for bits, grids in ((256, 5), (1024, 5)):
        run = subprocess.run([spike, f"--extlib={library}", "--extension=torus", f"--isa=rv64gcv_zicntr_zvl{bits}b", pk, str(program)],
                             capture_output=True, text=True)
        assert f"status=ok grids={grids}" in run.stdout, (bits, run.stdout[-300:], run.stderr[-300:])
    # without the add-on the instruction does not exist
    run = subprocess.run([spike, "--isa=rv64gcv_zicntr_zvl256b", pk, str(program)], capture_output=True, text=True)
    assert "status=ok" not in run.stdout


def test_torus_decoder_matches_the_reference_in_spike(tmp_path):
    import phase4_export

    clang, spike, pk = _tools()
    library = _extension(tmp_path, spike)
    args = argparse.Namespace(out=str(tmp_path / "puzzle_data.h"), code="bb72", sx=None, sz=None, rounds=3, basis="X", p=0.004,
                              scale=8, tests=8, max_passes=100, seed=11)
    info = phase4_export.export(args)
    binary = tmp_path / "bench_v"
    sources = [os.path.join(ROOT, "riscv", name) for name in ("bench.c", "minsum_scalar.c", "minsum_vector.c", "minsum_pattern.c", "minsum_slide.c", "minsum_torus.c")]
    build = subprocess.run([clang, "--target=riscv64-linux-gnu", "-march=rv64gcv", "-O2", "-static", "-I", os.path.join(ROOT, "riscv"),
                            "-I", str(tmp_path), *sources, "-o", str(binary)], capture_output=True, text=True)
    if build.returncode != 0:
        pytest.skip("clang cannot build RISC-V programs here (cross libraries missing)")
    tables = {}
    for kind in ("pattern", "slide", "torus"):
        run = subprocess.run([spike, f"--extlib={library}", "--extension=torus", "--isa=rv64gcv_zicntr_zvl256b", pk, str(binary), kind, "count"],
                             capture_output=True, text=True)
        line = [text for text in run.stdout.splitlines() if text.startswith("kind=")][-1]
        result = dict(item.split("=", 1) for item in line.split())
        assert result["status"] == "ok" and result["mismatches"] == "0", (kind, run.stdout[-300:])
        assert int(result["passes"]) == info["passes"]
        tables[kind] = int(result["table_bytes"])
    assert tables["torus"] < tables["slide"] < tables["pattern"]
