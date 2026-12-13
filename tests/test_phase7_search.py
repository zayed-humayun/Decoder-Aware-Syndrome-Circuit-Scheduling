"""Tests for Phase 7, part 2: the searches on the 72-qubit code (the parts that do not need PropHunt itself)."""
import os
import random
import sys

import pytest

from das import DecodingPuzzle, NoiseModel, get_code, is_deterministic, layered_round, memory_circuit, uniform_round
from das.orders import shared_qubit_directions

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "scripts"))

import phase7_search as search  # noqa: E402
from phase6_retries import ORDERS  # noqa: E402

CODE = get_code("bb72")
SHARED = shared_qubit_directions(CODE)


def _works(spec, rounds: int = 2) -> bool:
    return all(is_deterministic(memory_circuit(CODE, spec, rounds, NoiseModel.uniform(0.003), basis)) for basis in "XZ")


def test_layers_given_one_by_one_are_the_same_circuit():
    sx, sz = ORDERS["bb72"]["published"]
    xs, zs = [CODE.x_support(c) for c in range(CODE.n2)], [CODE.z_support(c) for c in range(CODE.n2)]
    layers = []
    for dx, dz in zip(sx, sz):
        layer = [(CODE.n + c, xs[c][dx]) for c in range(CODE.n2)] if dx is not None else []
        layer += [(zs[c][dz], CODE.n + CODE.n2 + c) for c in range(CODE.n2)] if dz is not None else []
        layers.append(layer)
    noise = NoiseModel.uniform(0.003)
    for basis in "XZ":
        assert str(memory_circuit(CODE, layered_round(CODE, layers), 3, noise, basis)) == str(memory_circuit(CODE, uniform_round(CODE, sx, sz), 3, noise, basis))
    with pytest.raises(ValueError):
        layered_round(CODE, [[(CODE.n, 0), (CODE.n + 1, 0)]])  # data qubit 0 twice in one layer


@pytest.mark.parametrize("name", ["published", "smaller puzzle"])
def test_an_order_survives_its_short_description(name):
    sx, sz = ORDERS["bb72"][name]
    state = search.state_of(sx, sz)
    assert len(state[0]) == len(state[1]) == 6 and len(search.same_half_pairs()) == 18
    assert search.commutes(state, SHARED)
    packed = search.layers_of(state)
    assert packed is not None and len(packed[0]) == len(packed[1]) <= len(sx)
    assert search.state_of(*packed) == state  # nothing about who acts before whom was lost
    assert _works(uniform_round(CODE, *packed))


def test_orders_that_contradict_each_other_or_do_not_commute_are_caught():
    px, pz, first = search.state_of(*ORDERS["bb72"]["published"])
    one_pair = next(iter(first))
    assert not search.commutes((px, pz, first ^ {one_pair}), SHARED)  # one flip alone: the two checks disturb each other
    # X before Z on one qubit and Z before X on another, against the checks' own orders: no layering exists
    i, j = px[-1], next(d for d in pz if (d < 3) == (px[-1] < 3))
    k, m = px[0], next(d for d in reversed(pz) if (d < 3) == (px[0] < 3))
    assert pz.index(j) < pz.index(m)
    cyclic = (first | {(i, j)}) - {(k, m)}  # X's last gate before Z's early gate, and Z's late gate before X's first gate
    assert search.layers_of((px, pz, frozenset(cyclic))) is None


def test_one_step_changes_that_pass_the_rule_are_working_circuits():
    sx, sz = ORDERS["bb72"]["smaller puzzle"]
    moves = search.layer_moves(sx, sz)
    assert len({state for state, _ in moves}) == len(moves) and all(what for _, what in moves)
    passing = [(state, what) for state, what in moves if search.commutes(state, SHARED) and search.layers_of(state) is not None]
    failing = [(state, what) for state, what in moves if not search.commutes(state, SHARED) and search.layers_of(state) is not None]
    assert passing and failing
    picker = random.Random(5)
    for state, _ in picker.sample(passing, 4):
        assert _works(uniform_round(CODE, *search.layers_of(state)))
    for state, _ in picker.sample(failing, 2):
        assert not _works(uniform_round(CODE, *search.layers_of(state)))


def test_the_stand_in_solver_answers_like_a_maxsat_solver():
    pytest.importorskip("pysat")
    # variables 1..3 are "this error happened"; at least one of 1, 2 and at least one of 2, 3: the cheapest answer is 2 alone
    problem = "h 1 2 0\nh 2 3 0\n1 -1 0\n1 -2 0\n1 -3 0\n"
    assert search.solve_anytime(problem, 180) == "010"
    with pytest.raises(ValueError):
        search.solve_anytime("1 1 2 0\n", 180)


def test_stored_circuits_are_working_circuits():
    runs = search.all_runs()
    if not runs:
        pytest.skip("no search results stored")
    for key, run in runs.items():
        for index in sorted({0, len(run["steps"]) - 1}):
            spec = search.spec_of(CODE, run, run["steps"][index])
            assert _works(spec), (key, index)
        start = search.spec_of(CODE, run, run["steps"][0])  # every run starts from the order it names
        named = uniform_round(CODE, *ORDERS["bb72"][run["start"]])
        size = lambda spec: DecodingPuzzle.from_circuit(memory_circuit(CODE, spec, 3, NoiseModel.uniform(0.003), "Z"), CODE).stats()["edges"]  # noqa: E731
        assert size(start) == size(named)


def _waiting_errors(noise, sx, sz) -> int:
    circuit = memory_circuit(CODE, uniform_round(CODE, sx, sz), 6, noise, "X")
    return sum(len(instruction.targets_copy()) for instruction in circuit.flattened() if instruction.name == "DEPOLARIZE1")


def test_waiting_errors_can_be_put_on_data_or_check_qubits_alone():
    p = 0.003
    for name in ("published", "smaller puzzle"):
        sx, sz = ORDERS["bb72"][name]
        everyone = _waiting_errors(NoiseModel.uniform(p), sx, sz)
        data = _waiting_errors(NoiseModel(p, p, p, p, idle_on="data"), sx, sz)
        checks = _waiting_errors(NoiseModel(p, p, p, p, idle_on="checks"), sx, sz)
        # per round: every data qubit waits in one gate layer and in the measuring step, every check qubit in one layer
        assert (data, checks) == (6 * 2 * CODE.n, 6 * 2 * CODE.n2) and everyone == data + checks
        assert _waiting_errors(NoiseModel.gates_only(p), sx, sz) == 0
        assert str(memory_circuit(CODE, uniform_round(CODE, sx, sz), 2, NoiseModel(p, p, p, p, idle_on="all"), "Z")) == \
            str(memory_circuit(CODE, uniform_round(CODE, sx, sz), 2, NoiseModel.uniform(p), "Z"))
    with pytest.raises(ValueError):
        memory_circuit(CODE, uniform_round(CODE, *ORDERS["bb72"]["published"]), 1, NoiseModel(p, p, p, p, idle_on="nobody"), "X")


def test_each_strength_of_waiting_errors_has_its_own_place_in_the_results():
    assert search.waiting_section(1.0) == "graded" and search.waiting_section(0.0) == "graded_gates_only"
    assert search.waiting_section(0.1) == "graded_waiting_0.1"


def test_the_repaired_order_is_a_working_circuit_with_the_small_puzzle_and_rests_between_its_gates():
    run = search.all_runs().get("symmetric|smaller puzzle")
    if not run or len(run["steps"]) < 2:
        pytest.skip("the decoder-aware search has not been run")
    sx, sz = tuple(run["steps"][-1]["sx"]), tuple(run["steps"][-1]["sz"])
    spec = uniform_round(CODE, sx, sz)
    assert _works(spec) and spec.cnot_layers == 7
    assert sx.index(None) not in (0, 6) and sz.index(None) not in (0, 6)
    start = uniform_round(CODE, *ORDERS["bb72"]["smaller puzzle"])
    noise = NoiseModel.uniform(0.003)
    size = lambda s: DecodingPuzzle.from_circuit(memory_circuit(CODE, s, 6, noise, "X"), CODE).check_matrix().nnz  # noqa: E731
    assert size(spec) == size(start)
