"""Tests for Phase 1: codes, check circuits and decoding puzzles.

Run with:  python -m pytest -q
"""
import random

import numpy as np
import pytest

from das import (
    CATALOGUE,
    PUBLISHED_SZ,
    DecodingPuzzle,
    NoiseModel,
    get_code,
    gf2,
    is_deterministic,
    memory_circuit,
    pattern_report,
    published_round,
    sequential_round,
)

# Fingerprint of the 936 x 8784 matrix found in
# github.com/ikerferand/QLDPC-Min-Sum-Decoder (936x8784/Hmatrixn144.h).
# scripts/compare_with_reference.py recomputes it from that file.
REFERENCE_FINGERPRINT = "6e8f885ef2218ce51c5613da2816e20f5861fdbd35671b07250b2c652b38f714"

EXPECTED_K = {"bb72": 12, "bb90": 8, "bb108": 8, "bb144": 12, "bb288": 12}
NOISE = NoiseModel.uniform(0.003)


# ----- codes -----------------------------------------------------------------
@pytest.mark.parametrize("name", sorted(CATALOGUE))
def test_code_parameters(name):
    code = get_code(name)
    assert code.n == 2 * code.l * code.m
    assert code.k == EXPECTED_K[name]
    assert all(len(set(code.x_support(c))) == 6 and len(set(code.z_support(c))) == 6 for c in range(code.n2))
    # every X check must overlap every Z check on an even number of qubits
    assert not ((code.hx.astype(int) @ code.hz.T.astype(int)) % 2).any()


@pytest.mark.parametrize("name", ["bb72", "bb90", "bb144"])
def test_logical_operators(name):
    code = get_code(name)
    lx, lz = code.logical_x.astype(int), code.logical_z.astype(int)
    assert lx.shape == (code.k, code.n) and lz.shape == (code.k, code.n)
    assert not ((code.hz.astype(int) @ lx.T) % 2).any()  # logical X commutes with Z checks
    assert not ((code.hx.astype(int) @ lz.T) % 2).any()  # logical Z commutes with X checks
    assert gf2.rank(np.vstack([code.hx, code.logical_x])) == gf2.rank(code.hx) + code.k
    assert gf2.rank((lx @ lz.T) % 2) == code.k  # the two sets pair up into k logical qubits


# ----- circuits --------------------------------------------------------------
@pytest.mark.parametrize("basis", ["X", "Z"])
def test_published_circuit_is_quiet_without_noise(basis):
    code = get_code("bb72")
    circuit = memory_circuit(code, published_round(code), rounds=3, noise=NoiseModel.uniform(0.0), basis=basis)
    detectors, observables = circuit.compile_detector_sampler(seed=1).sample(20, separate_observables=True)
    assert not detectors.any() and not observables.any()


def test_published_round_shape():
    spec = published_round(get_code("bb72"))
    assert spec.depth == 8 and spec.cnot_layers == 7


def test_invalid_interleaving_is_detected():
    code = get_code("bb72")
    good = memory_circuit(code, published_round(code), 2, NOISE, "X")
    bad = memory_circuit(code, published_round(code, (None, 0, 4, 3, 5, 1, 2), PUBLISHED_SZ), 2, NOISE, "X")
    assert is_deterministic(good)
    assert not is_deterministic(bad)


def test_sequential_circuit_is_valid_for_any_order():
    code = get_code("bb72")
    rng = random.Random(7)
    shared_x, shared_z = rng.sample(range(6), 6), rng.sample(range(6), 6)
    per_check = [rng.sample(range(6), 6) for _ in range(code.n2)]
    for order_x, order_z in [(shared_x, shared_z), (per_check, per_check[::-1])]:
        for basis in ("X", "Z"):
            circuit = memory_circuit(code, sequential_round(code, order_x, order_z), 2, NOISE, basis)
            assert is_deterministic(circuit)


def test_shared_order_gives_twelve_cnot_layers():
    spec = sequential_round(get_code("bb72"), [5, 3, 1, 0, 2, 4], [2, 0, 4, 1, 5, 3])
    assert spec.cnot_layers == 12


# ----- puzzles ---------------------------------------------------------------
def test_reproduces_published_matrix_of_the_144_qubit_code():
    code = get_code("bb144")
    circuit = memory_circuit(code, published_round(code), rounds=12, noise=NOISE, basis="X")
    puzzle = DecodingPuzzle.from_circuit(circuit, code)
    stats = puzzle.stats()
    assert stats["detectors"] == 936
    assert stats["faults"] == stats["distinct_patterns"] == 8784
    assert stats["edges"] == 30672
    assert (stats["row_weight_first_layer"], stats["row_weight_middle_layer"], stats["row_weight_last_layer"]) == ([25], [35], [16])
    assert puzzle.n_observables == 12
    assert puzzle.fingerprint() == REFERENCE_FINGERPRINT

    report = pattern_report(puzzle.detector_supports(), code, puzzle.layers)
    assert report["has_full_pattern"] and report["time_pattern_kept"] == 1.0
    assert report["base_patterns"] == 122 and report["base_edges"] == 426


def test_matrices_match_the_fault_list():
    code = get_code("bb72")
    puzzle = DecodingPuzzle.from_circuit(memory_circuit(code, published_round(code), 3, NOISE, "X"), code)
    h, obs, priors = puzzle.check_matrix(), puzzle.observable_matrix(), puzzle.priors()
    assert h.shape == (puzzle.n_detectors, len(puzzle.faults))
    assert obs.shape == (code.k, len(puzzle.faults))
    assert h.nnz == sum(len(f.detectors) for f in puzzle.faults)
    assert ((priors > 0) & (priors < 0.5)).all()


def test_pattern_survives_shared_orders_but_not_per_check_orders():
    code = get_code("bb72")
    rng = random.Random(3)
    shared = sequential_round(code, rng.sample(range(6), 6), rng.sample(range(6), 6))
    mixed = sequential_round(
        code,
        [rng.sample(range(6), 6) for _ in range(code.n2)],
        [rng.sample(range(6), 6) for _ in range(code.n2)],
    )
    reports = []
    for spec in (shared, mixed):
        puzzle = DecodingPuzzle.from_circuit(memory_circuit(code, spec, 4, NOISE, "X"), code)
        reports.append(pattern_report(puzzle.detector_supports(), code, puzzle.layers))
    assert reports[0]["has_full_pattern"] and reports[0]["edges_to_store"] * code.n2 == reports[0]["edges"]
    assert not reports[1]["has_full_pattern"] and reports[1]["edges_to_store"] == reports[1]["edges"]
