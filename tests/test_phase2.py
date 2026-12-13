"""Tests for Phase 2: scoring (decoder effort and accuracy)."""
import math

import numpy as np
import pytest

from das import (
    PUBLISHED_FIT,
    PUBLISHED_TABLE,
    DecoderSettings,
    DecodeStats,
    DecodingPuzzle,
    NoiseModel,
    either_fails,
    get_code,
    memory_circuit,
    per_round,
    published_logical_error_rate,
    published_round,
    run_decoding,
    score_circuit,
    sequential_round,
    wilson_interval,
)


# ----- arithmetic (no decoder needed) -----------------------------------------
def test_wilson_interval():
    low, high = wilson_interval(10, 100)
    assert low == pytest.approx(0.0552, abs=2e-4) and high == pytest.approx(0.1744, abs=2e-4)
    assert wilson_interval(0, 50)[0] == 0.0
    assert wilson_interval(50, 50)[1] == 1.0
    for failures, shots in [(1, 10), (7, 1000), (300, 400)]:
        low, high = wilson_interval(failures, shots)
        assert low < failures / shots < high


def test_per_round_and_either_fails():
    assert per_round(1 - (1 - 0.01) ** 6, 6) == pytest.approx(0.01)
    assert either_fails(0.2, 0.0) == pytest.approx(0.2)
    assert either_fails(0.5, 0.5) == pytest.approx(0.75)


def test_published_curve_matches_published_table():
    # The fitted curve (Table 6) must reproduce the extrapolated values of Table 1.
    for name, row in PUBLISHED_TABLE.items():
        assert published_logical_error_rate(name, 1e-4) == pytest.approx(row["p_l_at_1e-4"], rel=0.25)
        assert published_logical_error_rate(name, 1e-3) == pytest.approx(row["p_l_at_1e-3"], rel=0.35)
    assert set(PUBLISHED_FIT) == set(PUBLISHED_TABLE)


def test_decode_stats_arithmetic():
    stats = DecodeStats(max_iter=10, shots=10, failures=2, bp_converged=8, bp_converged_wrong=1)
    stats.iteration_counts[1] = 4  # four shots solved after 1 pass
    stats.iteration_counts[3] = 2
    stats.iteration_counts[9] = 2  # two shots stay unsolved
    assert stats.failure_rate == 0.2
    assert stats.solved_by_bp() == 0.8
    assert stats.solved_by_bp(within=3) == 0.6
    assert stats.mean_iterations() == pytest.approx((4 * 1 + 2 * 3 + 2 * 9 + 2 * 10) / 10)
    assert stats.mean_iterations(cap=5) == pytest.approx((4 * 1 + 2 * 3 + 2 * 5 + 2 * 5) / 10)
    assert stats.bp_alone_failure_rate() == pytest.approx(0.3)
    other = DecodeStats(max_iter=10, shots=5, failures=1, bp_converged=5)
    other.iteration_counts[2] = 5
    stats.merge(other)
    assert (stats.shots, stats.failures, stats.bp_converged) == (15, 3, 13)
    assert int(stats.iteration_counts.sum()) == 13
    with pytest.raises(ValueError):
        stats.merge(DecodeStats(max_iter=20))


# ----- decoding (needs the ldpc package) --------------------------------------
ldpc = pytest.importorskip("ldpc")


@pytest.fixture(scope="module")
def bb72_setup():
    code = get_code("bb72")
    circuit = memory_circuit(code, published_round(code), 6, NoiseModel.uniform(0.005), "X")
    return code, circuit, DecodingPuzzle.from_circuit(circuit, code)


def test_single_faults_are_decoded_correctly(bb72_setup):
    # Feed the decoder the alarm pattern of one known fault: it must explain it
    # with something that has the same effect on the stored information.
    from das.scoring import make_decoder

    _, _, puzzle = bb72_setup
    h, observables = puzzle.check_matrix().tocsc(), puzzle.observable_matrix().tocsc()
    decoder = make_decoder(h.tocsr(), puzzle.priors(), DecoderSettings())
    rng = np.random.default_rng(0)
    for fault in rng.choice(h.shape[1], size=60, replace=False):
        syndrome = np.asarray(h[:, fault].todense()).ravel().astype(np.uint8)
        estimate = decoder.decode(syndrome)
        assert np.array_equal((h @ estimate) % 2, syndrome)
        expected = np.asarray(observables[:, fault].todense()).ravel() % 2
        assert np.array_equal((observables @ estimate) % 2, expected)


def test_no_failures_at_very_low_noise():
    code = get_code("bb72")
    circuit = memory_circuit(code, published_round(code), 3, NoiseModel.uniform(1e-4), "Z")
    stats = run_decoding(circuit, DecodingPuzzle.from_circuit(circuit, code), shots=400, seed=3)
    assert stats.shots == 400 and stats.failures == 0
    assert stats.solved_by_bp() > 0.99
    assert stats.mean_iterations() < 3


def test_failures_are_seen_at_very_high_noise():
    # Far above the threshold the stored information is scrambled; if this
    # reported few failures, the failure test itself would be broken.
    code = get_code("bb72")
    circuit = memory_circuit(code, published_round(code), 3, NoiseModel.uniform(0.03), "X")
    settings = DecoderSettings(max_iter=30, osd_method="OSD_0", osd_order=0)
    stats = run_decoding(circuit, DecodingPuzzle.from_circuit(circuit, code), settings, shots=200, seed=3)
    assert stats.failure_rate > 0.5


def test_result_does_not_depend_on_number_of_workers(bb72_setup):
    _, circuit, puzzle = bb72_setup
    settings = DecoderSettings(max_iter=100)
    one = run_decoding(circuit, puzzle, settings, shots=300, workers=1, seed=11, chunk_shots=100)
    two = run_decoding(circuit, puzzle, settings, shots=300, workers=2, seed=11, chunk_shots=100)
    again = run_decoding(circuit, puzzle, settings, shots=300, workers=1, seed=11, chunk_shots=100)
    assert one.as_dict()["failures"] == two.as_dict()["failures"] == again.as_dict()["failures"]
    assert np.array_equal(one.iteration_counts, two.iteration_counts)
    assert one.shots == two.shots == 300


def test_early_stop(bb72_setup):
    _, circuit, puzzle = bb72_setup
    settings = DecoderSettings(max_iter=100)
    stats = run_decoding(circuit, puzzle, settings, shots=5000, max_failures=5, seed=1, chunk_shots=100)
    assert stats.failures >= 5 and stats.shots < 5000 and stats.shots % 100 == 0


def test_accuracy_is_near_published_value(bb72_setup):
    # Rough regression check (the full comparison is scripts/phase2_validate.py):
    # at p = 0.005 the published curve gives about 3.4% per round for both
    # experiments together, so about half of that for one experiment.
    _, circuit, puzzle = bb72_setup
    stats = run_decoding(circuit, puzzle, DecoderSettings(max_iter=200), shots=1500, seed=5)
    ours = per_round(stats.failure_rate, 6)
    published_one_experiment = published_logical_error_rate("bb72", 0.005) / 2
    assert published_one_experiment / 2 < ours < published_one_experiment * 2


def test_score_circuit_reports_cost_and_accuracy():
    code = get_code("bb72")
    settings = DecoderSettings(max_iter=100)
    standard = score_circuit(code, published_round(code), 6, NoiseModel.uniform(0.004), shots=300, settings=settings, seed=2)
    cost, accuracy = standard.cost(), standard.accuracy()
    assert cost["faults"] == 2232 and cost["connections"] == 7776 and cost["connections_to_store"] == 216
    assert cost["pattern_kept"] == 1.0
    assert 0 < cost["bp_solved_within_100"] <= 1 and cost["bp_solved_within_30"] <= cost["bp_solved_within_100"]
    assert accuracy["shots"] == 600 and accuracy["bases"] == "X+Z"
    assert accuracy["failure_per_round_low"] <= accuracy["failure_per_round"] <= accuracy["failure_per_round_high"]
    assert math.isfinite(standard.as_dict()["per_basis"]["X"]["decoding"]["decode_ms_per_shot"])

    # A slower circuit (more waiting, so more errors) must score worse on accuracy.
    slow = score_circuit(code, sequential_round(code), 6, NoiseModel.uniform(0.004), shots=300, settings=settings, seed=2)
    assert slow.steps_per_round > standard.steps_per_round
    assert slow.cost()["connections"] > cost["connections"]
    assert slow.accuracy()["failure_per_round"] > accuracy["failure_per_round"]
