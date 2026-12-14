"""Tests: the per-run record of the chip decoder, decode times, deadlines and the words of a comparison."""
import json
import math
import os
import sys

import numpy as np
import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "scripts"))


def test_gate_orders_and_names():
    import time_limits as link
    from das import get_code, published_round

    for by_code in link.ORDERS.values():
        for sx, sz in by_code.values():
            for order in (sx, sz):  # every neighbour once, and one layer of rest
                assert sorted(g for g in order if g is not None) == list(range(6)) and order.count(None) == 1
    # the repaired order rests in the middle of the round, which IBM's 8-step round cannot express
    with pytest.raises(Exception):
        published_round(get_code("bb72"), *link.ORDERS["repaired"]["bb72"])
    assert link.condition_name("bb72", "native", "smaller puzzle", 0.003, 0.1) == "bb72_native_smaller-puzzle_p0.003_w0.1"
    assert link.condition_name("bb144", "common", "repaired", 0.003, 1.0, 25) == "bb144_common_repaired_p0.003_w1_F25"
    assert link.settings_for(25).first_passes == 25 and link.settings_for(25).trial_passes == link.SETTINGS.trial_passes


def test_record_holds_the_runs_of_retries_simulate():
    """Every total scripts/retries_simulate.py counts can be read off the per-run record of the same simulated runs."""
    import retries_simulate
    import time_limits as link

    shots, chunk = 120, 60
    record = link.simulate("bb72", "native", "published", 0.003, 1.0, shots, 1, 0, chunk)
    assert len(record["passes"]) == 2 * shots and len(record["stuck_at"]) > 0  # the retries are covered
    assert record["one_passes"].shape == (len(record["stuck_at"]), 50) and record["mixed_passes"].shape == (len(record["stuck_at"]), 100)
    for number, basis in enumerate("XZ"):
        want = retries_simulate.run_one("bb72", "published", basis, 0.003, shots, 1, number, chunk)
        part = link.part_of(record, np.flatnonzero(record["basis"] == number))
        for rule, key in (("single", "one"), ("one", "one"), ("mixed", "mixed")):
            for blocks in (1, 3, 14):
                got = link.totals_of(part, key, blocks, blocks if rule == "single" else None)
                tag = f"{rule}_{blocks}"
                assert (got["bp_passes"], got["bp_stuck"], got["bp_wrong"]) == (want["bp_passes"], want["bp_stuck"], want["bp_wrong"])
                assert (got["unsolved"], got["wrong"], got["batches"], got["batch_passes"]) == (
                    want[f"unsolved_{tag}"], want[f"wrong_{tag}"], want[f"batches_{tag}"], want[f"batch_passes_{tag}"])


def small_record() -> dict:
    """Four runs: X solved in 4 passes; X stuck and rescued by the second batch; Z stuck and never solved; Z solved but wrong."""
    unusable = 255
    return {
        "passes": np.array([4, 100, 100, 7], dtype=np.uint8), "fits": np.array([True, False, False, True]),
        "bp_wrong": np.array([False, True, True, True]), "basis": np.array([0, 0, 1, 1], dtype=np.uint8),
        "stuck_at": np.array([1, 2]), "candidates": np.array([50, 3], dtype=np.uint8),
        "one_passes": np.array([[60, 60, 60, 9, 5, 60], [60, 60, 60, unusable, unusable, unusable]], dtype=np.uint8),
        "one_fits": np.array([[False, False, False, True, True, False], [False] * 6]),
        "one_wrong": np.array([[False, False, False, True, False, False], [False] * 6]),
        "cpu_seconds": np.array(0.0),
    }


def test_decode_time_of_every_run():
    import retries_riscv
    import time_limits as link
    import time_limits_report as report

    record = small_record()
    c_x = {name: float(3 + 7 * k) for k, name in enumerate(retries_riscv.UNIT_OF)}
    c_z = {name: 2 * value for name, value in c_x.items()}
    stuck = report.stuck_outcomes(record, "one", 3)
    # run 1: the first batch of three finds nothing (60 passes), in the second the retry that fits first (5 passes) wins
    assert stuck["batches"].tolist() == [2, 1] and stuck["batch_passes"].tolist() == [65, 60]
    assert stuck["found"].tolist() == [True, False] and stuck["wrong"].tolist() == [False, False]
    cycles, right = report.run_cycles(record, (c_x, c_z), stuck)
    assert cycles.tolist() == pytest.approx([
        retries_riscv.decode_cycles(c_x, 4, 0, 0, 0, 0), retries_riscv.decode_cycles(c_x, 100, 1, 2, 65, 1),
        retries_riscv.decode_cycles(c_z, 100, 1, 1, 60, 0), retries_riscv.decode_cycles(c_z, 7, 0, 0, 0, 0)])
    assert right.tolist() == [True, True, False, False]
    # a deadline: late or wrong. The rescued run is right but slow; the unsolved run and the wrong run fail at any budget
    assert report.failures(cycles, right, math.inf) == 2
    assert report.failures(cycles, right, cycles[1]) == 2 and report.failures(cycles, right, cycles[1] - 1) == 3
    assert report.failures(cycles, right, cycles[0] - 1) == 4
    assert report.failures(cycles, right, math.inf, record["basis"] == 0) == 0 and report.failures(cycles, right, math.inf, record["basis"] == 1) == 2
    # the failures without a limit are the totals of the retry study
    assert link.totals_of(record, "one", 3)["failures"] == 2
    # a part of a record is a record
    part = link.part_of(record, np.array([2, 3]))
    assert part["stuck_at"].tolist() == [0] and part["one_passes"].shape == (1, 6) and part["passes"].tolist() == [100, 7]
    # more time never means more failures
    shares = report.curve(cycles, right, 1)
    assert all(a >= b for a, b in zip(shares, shares[1:]))


def test_words_of_a_comparison():
    import time_limits_report as report

    assert report.verdict(100, 10_000, 200, 10_000) == "fewer"
    assert report.verdict(200, 10_000, 100, 10_000) == "more"
    assert report.verdict(5_000, 100_000, 5_000, 100_000) == "level"
    assert report.verdict(100, 10_000, 110, 10_000) == "cannot tell"
    assert report.verdict(5, 10_000, 400, 10_000) == "cannot tell"  # too few failures on one side
    ratio, low, high = report.ratio_interval(100, 10_000, 200, 10_000, 1.96)
    spread = 1.96 * math.sqrt(1 / 100 - 1 / 10_000 + 1 / 200 - 1 / 10_000)
    assert (ratio, low, high) == pytest.approx((0.5, 0.5 * math.exp(-spread), 0.5 * math.exp(spread)))
    assert report.ratio_interval(0, 10_000, 200, 10_000, 1.96) is None


def test_every_puzzle_is_priced_and_matches_the_reference():
    import time_limits as link

    path = os.path.join(link.OUT, "prices.json")
    if not os.path.exists(path):
        pytest.skip("results/time_limits/prices.json is not there")
    with open(path) as handle:
        prices = json.load(handle)["puzzles"]
    assert set(prices) == {f"{code}|{order}|{basis}" for code in ("bb72", "bb144") for order in link.ORDERS for basis in "XZ"}
    for entry in prices.values():
        assert all(check["status"] == "ok" and check["mismatches"] == 0 for check in entry["qemu"])
        assert set(entry["chips"]) == {"spacemit_x60", "spacemit_a100"}
    # the smaller puzzle is cheaper per pass than the published one on both processors
    for chip in ("spacemit_x60", "spacemit_a100"):
        assert prices["bb72|smaller puzzle|X"]["chips"][chip]["cycles_first_pass"] < prices["bb72|published|X"]["chips"][chip]["cycles_first_pass"]
