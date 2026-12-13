"""Tests for Phase 3: all same-length gate orders, their families, and circuit distance."""
import random

import pytest

from das import (
    PROXIMA_7_SX,
    PROXIMA_7_SZ,
    PROXIMA_8_SX,
    PROXIMA_8_SZ,
    PUBLISHED_SX,
    PUBLISHED_SZ,
    DecodingPuzzle,
    NoiseModel,
    get_code,
    is_deterministic,
    memory_circuit,
    published_round,
    uniform_round,
)
from das.orders import candidate_orders, is_valid_order, order_shape, valid_orders

PUBLISHED = (PUBLISHED_SX, PUBLISHED_SZ)
SMALL_GOOD = ((None, 5, 0, 3, 2, 4, 1), (4, 1, 5, 0, 3, 2, None))  # smaller puzzle, fooled by 5 faults on the 72-qubit code
SMALL_WEAK = ((None, 0, 4, 1, 3, 2, 5), (2, 5, 0, 4, 1, 3, None))  # smaller puzzle, fooled by 3 faults
SAME_FAMILY_AS_PUBLISHED = ((None, 0, 3, 4, 5, 1, 2), (4, 5, 1, 0, 2, 3, None))
ZERO_NOISE = NoiseModel(0.0, 0.0, 0.0, 0.0)


def _stim_says_valid(code, order) -> bool:
    try:
        spec = published_round(code, *order)
        return all(is_deterministic(memory_circuit(code, spec, 2, ZERO_NOISE, basis)) for basis in "XZ")
    except ValueError:
        return False


def test_there_are_936_working_orders_and_they_are_the_same_for_every_code():
    candidates = list(candidate_orders())
    assert len(candidates) == 25920
    small = set(valid_orders(get_code("bb72")))
    assert len(small) == 936 and PUBLISHED in small and SMALL_GOOD in small
    assert set(valid_orders(get_code("bb144"))) == small
    assert set(valid_orders(get_code("bb90"))) == small


def test_fast_rule_agrees_with_stim():
    code = get_code("bb72")
    rng = random.Random(0)
    working = valid_orders(code)
    sample = rng.sample(working, 25) + rng.sample(list(candidate_orders()), 150)
    for order in sample:
        assert is_valid_order(code, *order) == _stim_says_valid(code, order), order


def test_invalid_orders_are_rejected():
    code = get_code("bb72")
    assert is_valid_order(code, *PUBLISHED)
    assert not is_valid_order(code, (None, 0, 4, 3, 5, 1, 2), PUBLISHED_SZ)  # checks disturb each other
    assert not is_valid_order(code, (None, 4, 1, 3, 5, 0, 2), PUBLISHED_SZ)  # a qubit used twice in a layer
    assert not is_valid_order(code, (1, 4, 3, 5, 0, 2, None), PUBLISHED_SZ)  # wrong layout
    assert not is_valid_order(code, (None, 1, 1, 3, 5, 0, 2), PUBLISHED_SZ)  # not an order of the six neighbours


def test_shapes_and_families():
    code = get_code("bb72")
    published = order_shape(code, *PUBLISHED)
    small = order_shape(code, *SMALL_GOOD)
    assert (published["connections"], published["largest_row"], published["largest_column"]) == (7992, 35, 6)
    assert (small["connections"], small["largest_row"], small["largest_column"]) == (7560, 33, 5)
    assert published["X"]["faults"] == small["X"]["faults"]
    assert published["look"] != small["look"]
    assert order_shape(code, *SAME_FAMILY_AS_PUBLISHED)["look"] == published["look"]
    assert order_shape(code, *SMALL_WEAK)["look"] != small["look"]


def test_circuit_distance_bound():
    pytest.importorskip("ldpc")
    from das.distance import circuit_distance_bound

    code = get_code("bb72")

    def bound(order, trials):
        circuit = memory_circuit(code, published_round(code, *order), 6, NoiseModel.uniform(0.003), "X")
        return circuit_distance_bound(DecodingPuzzle.from_circuit(circuit, code), trials=trials, seed=5)

    published = bound(PUBLISHED, 120)
    assert published["bound"] == 6  # the value given in the paper for this code
    assert published["failed_trials"] == 0 and sum(published["found"].values()) == 120
    assert bound(SMALL_GOOD, 120)["bound"] == 5
    assert bound(SMALL_WEAK, 40)["bound"] == 3


def test_common_layout_and_orders_from_a_published_tool():
    """The Proxima orders rest in other layers (and one has 8 layers); they build valid circuits in the common layout."""
    code = get_code("bb72")
    connections = {}
    orders = {"ibm": PUBLISHED, "proxima7": (PROXIMA_7_SX, PROXIMA_7_SZ), "proxima8": (PROXIMA_8_SX, PROXIMA_8_SZ)}
    for label, (sx, sz) in orders.items():
        spec = uniform_round(code, sx, sz)
        assert spec.cnot_layers == len(sx) and spec.depth == len(sx) + 1
        assert all(is_deterministic(memory_circuit(code, spec, 2, ZERO_NOISE, basis)) for basis in "XZ")
        puzzle = DecodingPuzzle.from_circuit(memory_circuit(code, spec, 3, NoiseModel.uniform(0.003), "X"), code)
        connections[label] = int(puzzle.check_matrix().nnz)
    ibm_layout = memory_circuit(code, published_round(code), 3, NoiseModel.uniform(0.003), "X")
    # the same order gives the same connections in either layout; the 8-layer order gives the smaller puzzle
    assert connections["ibm"] == int(DecodingPuzzle.from_circuit(ibm_layout, code).check_matrix().nnz) == 3996
    assert connections["proxima7"] == 3996 and connections["proxima8"] == 3780


def test_common_layout_rejects_broken_orders():
    code = get_code("bb72")
    with pytest.raises(ValueError):
        uniform_round(code, (0, 1, 2, 3, 4, None, None), PUBLISHED_SZ)  # one neighbour is never used
    with pytest.raises(ValueError):
        uniform_round(code, PUBLISHED_SX, PROXIMA_8_SZ)  # different numbers of layers

    def works(sx, sz) -> bool:
        try:
            spec = uniform_round(code, sx, sz)
            return all(is_deterministic(memory_circuit(code, spec, 2, ZERO_NOISE, basis)) for basis in "XZ")
        except ValueError:
            return False

    assert works(*PUBLISHED)
    swapped = (None, 4, 1, 3, 5, 0, 2)  # the published X order with two layers exchanged
    assert not is_valid_order(code, swapped, PUBLISHED_SZ)
    assert not works(swapped, PUBLISHED_SZ)


def test_circuit_distance_bound_of_the_eight_layer_order():
    pytest.importorskip("ldpc")
    from das.distance import circuit_distance_bound

    code = get_code("bb72")
    spec = uniform_round(code, PROXIMA_8_SX, PROXIMA_8_SZ)
    circuit = memory_circuit(code, spec, 6, NoiseModel.uniform(0.003), "X")
    assert circuit_distance_bound(DecodingPuzzle.from_circuit(circuit, code), trials=60, seed=5)["bound"] == 6
