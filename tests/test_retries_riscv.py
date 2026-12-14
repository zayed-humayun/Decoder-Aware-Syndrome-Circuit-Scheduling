"""Tests for the retry decoder on RISC-V: the fixed retry tables, the batch rule, the lane layout, and the C decoder."""
import argparse
import os
import shutil
import subprocess
import sys

import numpy as np
import pytest

from das import DecodingPuzzle, NoiseModel, cost, get_code, memory_circuit, published_round
from das.minsum import quantize_priors
from das.pattern import pattern_layout, torus_rotate
from das.retry import RetryDecoder, RetryPlan, RetrySettings, batched_pick, candidate_faults, decode_with_plan

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "scripts"))


def test_retry_tables_are_fixed_and_well_formed():
    one = RetryPlan.one_fault(50)
    assert one.ranks == tuple((t,) for t in range(50))
    mixed = RetryPlan.mixed(100)
    assert mixed.ranks == RetryPlan.mixed(100).ranks  # the same table every time
    assert [len(ranks) for ranks in mixed.ranks[:20]] == list(range(1, 11)) * 2  # 1 to 10 assumed faults take turns
    assert [ranks for ranks in mixed.ranks if len(ranks) == 1] == [(k,) for k in range(10)]
    for ranks in mixed.ranks:
        assert list(ranks) == sorted(set(ranks)) and 0 <= ranks[0] and ranks[-1] < 50
    # a retry that names a candidate the stuck decoder does not have is skipped
    assert one.usable(7) == list(range(7))
    assert all(max(mixed.ranks[t]) < 12 for t in mixed.usable(12)) and len(mixed.usable(50)) == 100


def test_batch_rule():
    passes = np.array([60, 12, 9, 60, 9, 3])
    fits = np.array([False, True, True, False, True, True])
    # one at a time: retry 0 fails after all 60 passes, retry 1 fits after 12
    assert batched_pick(passes, fits, 1, 60) == (1, [60, 12])
    # two at a time: the first batch stops when retry 1 fits
    assert batched_pick(passes, fits, 2, 60) == (1, [12])
    # three at a time: retry 2 fits first
    assert batched_pick(passes, fits, 3, 60) == (2, [9])
    # five at a time: retries 2 and 4 fit at the same pass, the lower number wins
    assert batched_pick(passes, fits, 5, 60) == (2, [9])
    assert batched_pick(passes, fits, 6, 60) == (5, [3])
    # nothing fits: every batch runs to the limit
    assert batched_pick(np.array([60] * 5), np.zeros(5, dtype=bool), 2, 60) == (None, [60, 60, 60])
    assert batched_pick(np.zeros(0, dtype=np.int64), np.zeros(0, dtype=bool), 4, 60) == (None, [])


def test_blocks_share_one_rotation_of_a_wider_grid():
    """The layout of riscv/minsum_retry.c: lane = grid position x blocks + block. Rotating the wide grid of
    l rows and m x blocks columns by (a, b x blocks) rotates every block's own l-by-m grid by (a, b)."""
    rng = np.random.default_rng(5)
    for l, m, blocks in ((6, 6, 3), (12, 6, 7), (6, 6, 14), (3, 5, 4), (9, 2, 1)):
        each = rng.integers(-100, 100, size=(blocks, l * m))
        wide = each.T.reshape(-1)  # wide[p * blocks + block] = each[block][p]
        for a in range(l):
            for b in range(m):
                turned = torus_rotate(wide, (l, m * blocks), (a, b * blocks))
                for block in range(blocks):
                    assert np.array_equal(turned[block::blocks], torus_rotate(each[block], (l, m), (a, b)))


def test_blocks_rotate_with_slides():
    """The same rotation as riscv/minsum_retry_kernel.inc does it: slides by whole rows, then by column steps
    with a mask for the columns that wrap round."""
    def slide_down(values, by):  # lane i takes lane i + by; the top lanes take zeros
        return np.concatenate([values[by:], np.zeros(by, dtype=values.dtype)])

    def slide_up(into, values, by, mask=None):  # lane i >= by takes lane i - by, where the mask allows
        out = into.copy()
        lanes = np.arange(len(values)) >= by
        if mask is not None:
            lanes &= mask
        out[lanes] = values[np.arange(len(values))[lanes] - by]
        return out

    rng = np.random.default_rng(6)
    for l, m, blocks in ((6, 6, 3), (12, 6, 7), (4, 3, 5)):
        lanes = l * m * blocks
        wide = rng.integers(-100, 100, size=lanes)
        column = np.arange(lanes) // blocks % m
        for a in range(l):
            for b in range(m):
                rows = a * m * blocks
                turned = slide_up(slide_down(wide, rows), wide, lanes - rows) if rows else wide
                if b:
                    turned = slide_up(slide_down(turned, b * blocks), turned, (m - b) * blocks, column >= m - b)
                assert np.array_equal(turned, torus_rotate(wide, (l, m * blocks), (a, b * blocks)))


def _decoder(rounds: int = 3, p: float = 0.006):
    code = get_code("bb72")
    circuit = memory_circuit(code, published_round(code), rounds, NoiseModel.uniform(p), "X")
    puzzle = DecodingPuzzle.from_circuit(circuit, code)
    layout = pattern_layout(puzzle, code)
    matrix = layout.check_matrix()
    return circuit, matrix, RetryDecoder(matrix, quantize_priors(puzzle.priors()[layout.col_order]), RetrySettings())


def test_reference_runs_the_table_as_written():
    circuit, matrix, decoder = _decoder()
    plan = RetryPlan.mixed(100)
    detectors = circuit.compile_detector_sampler(seed=3).sample(400).astype(np.uint8)
    stuck = rescued = 0
    for syndrome in detectors:
        record = decode_with_plan(decoder, syndrome, plan)
        if record.fits:
            assert record.trial is None and record.batched(3, 60) == (None, [])
            continue
        stuck += 1
        flips = decoder.decoder.decode_counting_flips(syndrome)[3]
        assert np.array_equal(record.candidates, candidate_faults(flips, 50))
        assert list(record.trial) == plan.usable(len(record.candidates))
        # every retry is BP on the puzzle that is left, and a retry that fits explains the observed detectors
        for position, t in enumerate(record.trial):
            assumed = record.candidates[list(plan.ranks[t])]
            guess, passes, fits = decoder.decoder.decode(decoder.flipped_syndrome(syndrome, assumed), 60)
            assert (passes, fits) == (record.trial_passes[position], record.trial_fits[position])
            if fits:
                assert np.array_equal((matrix @ record.trial_guess[position]) & 1, syndrome)
        for blocks in (1, 3, 7):
            winner, spent = record.batched(blocks, 60)
            if winner is None:
                assert not record.trial_fits.any() and spent == [60] * -(-len(record.trial) // blocks)
                continue
            rescued += blocks == 3
            batch = winner // blocks
            assert spent == [60] * batch + [record.trial_passes[winner]]
            assert not record.trial_fits[:batch * blocks].any()  # no earlier batch had a retry that fits
            inside = slice(batch * blocks, (batch + 1) * blocks)
            assert record.trial_passes[winner] == record.trial_passes[inside][record.trial_fits[inside]].min()
        # a budget cuts the table short: one batch of three one-fault retries
        short = decode_with_plan(decoder, syndrome, RetryPlan.one_fault(50))
        assert short.batched(3, 60, budget=3) == batched_pick(short.trial_passes[:3], short.trial_fits[:3], 3, 60)
    assert stuck >= 5 and rescued >= 3


def test_shapes_and_decode_time():
    import retries_riscv

    assert retries_riscv.shapes(36, 128) == [(4, 1)]
    assert retries_riscv.shapes(36, 256) == [(2, 1), (4, 3)]
    assert retries_riscv.shapes(36, 1024) == [(1, 1), (1, 3), (2, 7), (4, 14)]
    assert retries_riscv.shapes(72, 128) == []
    assert retries_riscv.shapes(72, 1024) == [(1, 1), (2, 3), (4, 7)]
    stage = dict.fromkeys(retries_riscv.UNIT_OF, 0.0)
    stage.update(first_check=10.0, first_fault=5.0, batch_check=30.0, batch_fault=20.0, rank=7.0, batch_setup=3.0, finish=2.0)
    # BP alone, 4 passes: 5 sweeps over the detectors and 4 over the faults
    assert retries_riscv.decode_cycles(stage, 4, 0, 0, 0, 0) == pytest.approx(5 * 10 + 4 * 5)
    # stuck after 100 passes, then two batches of 60 and 9 passes
    assert retries_riscv.decode_cycles(stage, 100, 1, 2, 69, 1) == pytest.approx(
        101 * 10 + 100 * 5 + 7 + 2 * (3 + 30) + 69 * (30 + 20) + 2)


def test_stand_in_prices():
    chip = cost.load_timings()["chips"]["spacemit_x60"]
    assert cost.instruction_price(chip, "vmerge.vim", False, 8, 2.0) is None  # no such row in the tables
    total, unpriced = cost.cycles_of(chip, [["vmerge.vim", False, 8, 2.0, 3], ["add", False, 8, 1.0, 4], ["vnosuch.vv", False, 8, 1.0, 2]])
    assert unpriced == {"vnosuch.vv e8m1": 2}
    assert total == pytest.approx(3 * cost.instruction_price(chip, "vmerge.vvm", False, 8, 2.0) + 4 * cost.plain_price(chip))
    total, unpriced = cost.cycles_of(chip, [["vse32.v", False, 32, 1.0, 1]])
    assert not unpriced and total == pytest.approx(cost.instruction_price(chip, "vse8.v", False, 8, 1.0))


def _export(folder, **changes) -> dict:
    import retries_export

    settings = dict(out=str(folder / "retry_data.h"), code="bb72", sx=None, sz=None, rounds=3, basis="X", p=0.006, scale=8,
                    stuck=5, solved=2, pool=600, seed=23)
    settings.update(changes)
    return retries_export.export(argparse.Namespace(**settings))


def _build(folder):
    clang = shutil.which("clang")
    if clang is None:
        pytest.skip("needs clang with the RISC-V target")
    binary = folder / "bench_retry"
    sources = [os.path.join(ROOT, "riscv", name) for name in ("bench_retry.c", "minsum_retry.c", "minsum_retry_torus.c", "retry_marks.c")]
    build = subprocess.run([clang, "--target=riscv64-linux-gnu", "-march=rv64gcv", "-O2", "-static", "-I", os.path.join(ROOT, "riscv"),
                            "-I", str(folder), *sources, "-o", str(binary)], capture_output=True, text=True)
    if build.returncode != 0:
        pytest.skip("clang cannot build RISC-V programs here (cross libraries missing)")
    return binary


def _fields(text: str) -> dict:
    lines = [line for line in text.strip().splitlines() if line.startswith("kind=")]
    return dict(item.split("=", 1) for item in lines[-1].split() if "=" in item) if lines else {}


def test_export_writes_the_reference_answers(tmp_path):
    info = _export(tmp_path)
    text = (tmp_path / "retry_data.h").read_text()
    for name in ("RT_PLANS", "rt_syndrome", "rt_first_passes", "rt_candidate_hash", "rt_winner", "rt_batch_passes", "rt_guess_hash"):
        assert name in text
    assert info["tests"] == 8 and info["stuck"] == 5  # five stuck cases, two solved, and "nothing fired"
    # more retries side by side never means more passes, and a whole table solves at least what one batch solves
    for rule in ("one", "mixed", "single"):
        assert info["batch_passes"][rule] == sorted(info["batch_passes"][rule], reverse=True) or rule == "single"
    assert all(a >= b for a, b in zip(info["rescued"]["one"], info["rescued"]["single"]))
    assert info["rescued"]["single"] == sorted(info["rescued"]["single"])


def test_riscv_retry_decoder_matches_the_reference(tmp_path):
    qemu = shutil.which("qemu-riscv64")
    if qemu is None:
        pytest.skip("needs qemu-riscv64")
    info = _export(tmp_path)
    binary = _build(tmp_path)
    ran = 0
    for bits, group, blocks in ((128, 4, 0), (256, 2, 0), (256, 4, 0), (256, 4, 2), (1024, 1, 1), (1024, 2, 0), (1024, 4, 0), (1024, 4, 9)):
        for rule in ("one", "mixed", "single"):
            run = subprocess.run([qemu, "-cpu", f"rv64,v=true,vlen={bits}", str(binary), "slide", rule, str(group), str(blocks)],
                                 capture_output=True, text=True)
            result = _fields(run.stdout)
            assert result.get("status") == "ok" and result["mismatches"] == "0", (bits, group, blocks, rule, run.stdout[-300:], run.stderr[-300:])
            side_by_side = int(result["blocks"])
            assert side_by_side == (blocks or group * bits // 8 // 36)
            assert int(result["stuck"]) == info["stuck"] and int(result["first_passes"]) == info["first_passes"]
            assert int(result["rescued"]) == info["rescued"][rule][side_by_side - 1]
            assert int(result["batch_passes"]) == info["batch_passes"][rule][side_by_side - 1]
            ran += 1
    assert ran == 24
    # vectors too short for the request, and a subset of the test cases
    run = subprocess.run([qemu, "-cpu", "rv64,v=true,vlen=128", str(binary), "slide", "one", "1", "0"], capture_output=True, text=True)
    assert _fields(run.stdout)["status"] == "vectors_too_short"
    run = subprocess.run([qemu, "-cpu", "rv64,v=true,vlen=256", str(binary), "slide", "one", "4", "0", "plain", "0,7"], capture_output=True, text=True)
    assert _fields(run.stdout)["tests"] == "2" and _fields(run.stdout)["mismatches"] == "0"


def _spike_tools():
    spike = os.environ.get("SPIKE") or shutil.which("spike")
    pk = os.environ.get("PK") or shutil.which("pk")
    if not (spike and pk and shutil.which("g++")):
        pytest.skip("needs g++, Spike and pk (SPIKE and PK can point to them)")
    return spike, pk


def _extension(folder, spike: str) -> str:
    include = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(spike))), "include")
    library = str(folder / "libtorus.so")
    build = subprocess.run(["g++", "-O2", "-shared", "-fPIC", "-std=c++2a", "-I", include, "-I", os.path.join(include, "riscv"),
                            os.path.join(ROOT, "riscv", "spike_ext", "torus_ext.cc"), "-o", library], capture_output=True, text=True)
    if build.returncode != 0:
        pytest.skip("Spike's headers are not installed next to it")
    return library


def test_both_versions_in_spike_and_their_instruction_counts(tmp_path):
    import timing
    import retries_riscv

    spike, pk = _spike_tools()
    info = _export(tmp_path)
    binary = _build(tmp_path)
    library = _extension(tmp_path, spike)
    counts = {}
    for kind in ("slide", "torus"):
        for group, blocks in ((1, 1), (4, 14)):
            run = subprocess.run([spike, f"--extlib={library}", "--extension=torus", "--isa=rv64gcv_zicntr_zvl1024b", pk, str(binary),
                                  kind, "mixed", str(group), str(blocks), "count"], capture_output=True, text=True)
            result = _fields(run.stdout)
            assert result.get("status") == "ok" and result["mismatches"] == "0", (kind, group, blocks, run.stdout[-300:], run.stderr[-300:])
            assert int(result["batch_passes"]) == info["batch_passes"]["mixed"][blocks - 1]
            sweeps = int(result["batch_passes"]) + int(result["batches"])
            counts[kind, blocks] = (int(result["batch_check"]) / sweeps, int(result["batch_fault"]) / int(result["batch_passes"]))
            # the letters that cut up an instruction log: one per read of the counter
            trace = result["trace"]
            assert result["trace_full"] == "0" and trace.count("B") == info["tests"] and trace.count("F") == info["stuck"]
            assert trace.count("J") == int(result["batch_passes"]) and trace.count("I") == sweeps
    for kind in ("slide", "torus"):
        # fourteen retries side by side take about as many instructions per pass as one retry (the registers are wider)
        for half in (0, 1):
            assert counts[kind, 14][half] < 1.03 * counts[kind, 1][half]
    assert counts["torus", 14][0] < counts["slide", 14][0]  # one instruction in place of up to four slides

    # the instruction log, cut up by stage, agrees with the processor's own counter
    saved = timing.EXTENSION
    timing.EXTENSION = library
    try:
        log = retries_riscv.log_instructions((str(tmp_path), spike, pk, "slide", 1024, 4, 14, "mixed",
                                               retries_riscv.tests_to_log(info, "mixed", 14)))
    finally:
        timing.EXTENSION = saved
    assert log is not None and log["units"]["decodes"] == 3 and log["units"]["stuck"] == 2 and log["units"]["rescued"] == 2
    per_unit = retries_riscv.stage_instructions(log)
    assert per_unit["batch_check"] == pytest.approx(counts["slide", 14][0], rel=0.02)
    assert per_unit["batch_fault"] == pytest.approx(counts["slide", 14][1], rel=0.02)
    chip = cost.load_timings()["chips"]["spacemit_a100"]
    cycles, missing = retries_riscv.stage_costs(log, chip)
    assert not missing and cycles["batch_check"] > cycles["first_check"] > 0
    # no instruction that the measured processors run one lane at a time has crept into the passes
    for stage in ("first_check", "first_fault", "batch_check", "batch_fault", "first_setup", "batch_setup"):
        assert not any(entry[0].startswith(("vlse", "vsse", "vrgather", "vlux", "vsux")) for entry in log["executed"][stage]), stage
