"""Reading the check circuits that PropHunt produced, to score them for decoder cost.

PropHunt (Viszlai, Maurya, Tannu, Martonosi, Chong; ASPLOS 2026, arXiv
2601.17580; code at github.com/jviszlai/PropHunt, MIT licence, Copyright (c)
2025 Joshua Viszlai) improves check circuits one gate at a time so that they
fail less often. Its repository ships the circuits it found, before and after,
for eight codes (`scripts/data/<code>/d_<d>/checkpoint_graphs.pkl`).

This module does three things, all with code written for this project; nothing
from the PropHunt repository is imported or run:

* `load_checkpoints` reads one of those files. They are Python pickle files,
  which can run code when loaded, so they are read with an allow-list: numbers
  are rebuilt as numbers and every class the file names becomes an inert
  container. A file that names anything else is refused.
* `cnot_layers` turns a saved circuit into layers of gates. PropHunt stores,
  for each pair of checks that share a qubit, which of them acts on the qubit
  first, and builds the layers greedily; this is a re-implementation of that
  rule (`PropagationGraph.to_sched` in PropHunt).
* `memory_circuit` builds the memory experiment PropHunt itself simulates
  (`PropagationGraph.stim_circ`): perfect start and end, d + 1 noisy rounds,
  noise on gates and measurements, none on idle qubits.
"""
from __future__ import annotations

import pickle
from dataclasses import dataclass, field

import numpy as np
import stim


@dataclass
class Schedule:
    """One check circuit as PropHunt stores it."""

    z_checks: dict[int, list[int]]  # check (its ancilla qubit) -> data qubits, in PropHunt's stored order
    x_checks: dict[int, list[int]]
    z_logicals: list[list[int]]
    x_logicals: list[list[int]]
    data: list[int]
    # (check, data qubit) -> checks that must act on that data qubit earlier
    before: dict[tuple[int, int], set[int]] = field(default_factory=dict)

    @property
    def checks(self) -> dict[int, list[int]]:
        return {**self.z_checks, **self.x_checks}

    def as_dict(self) -> dict:
        return {
            "z_checks": [[check, qubits] for check, qubits in self.z_checks.items()],
            "x_checks": [[check, qubits] for check, qubits in self.x_checks.items()],
            "z_logicals": self.z_logicals, "x_logicals": self.x_logicals, "data": self.data,
            "before": [[check, qubit, sorted(earlier)] for (check, qubit), earlier in sorted(self.before.items()) if earlier],
        }

    @classmethod
    def from_dict(cls, stored: dict) -> "Schedule":
        return cls(
            {int(check): [int(q) for q in qubits] for check, qubits in stored["z_checks"]},
            {int(check): [int(q) for q in qubits] for check, qubits in stored["x_checks"]},
            [[int(q) for q in op] for op in stored["z_logicals"]], [[int(q) for q in op] for op in stored["x_logicals"]],
            [int(q) for q in stored["data"]],
            {(int(check), int(qubit)): {int(e) for e in earlier} for check, qubit, earlier in stored["before"]},
        )


# --------------------------------------------------------------------------
# reading the pickle files safely
# --------------------------------------------------------------------------
class _Inert:
    """Stands in for any class named in the file: keeps the stored state, runs nothing."""

    def __init__(self, *args, **kwargs):
        self.args = args

    def __setstate__(self, state):
        self.state = state


class _AllowListUnpickler(pickle.Unpickler):
    def find_class(self, module: str, name: str):
        if module in ("numpy.core.multiarray", "numpy._core.multiarray") and name in ("scalar", "_reconstruct"):
            return getattr(np._core.multiarray if hasattr(np, "_core") else np.core.multiarray, name)
        if module == "numpy" and name in ("dtype", "ndarray"):
            return getattr(np, name)
        if module.split(".")[0] in ("prop_hunt", "networkx"):
            return type(name, (_Inert,), {})
        raise pickle.UnpicklingError(f"refused: the file names {module}.{name}")


def _load(path: str):
    with open(path, "rb") as handle:
        return _AllowListUnpickler(handle).load()


def _plain(value):
    """Numbers as Python ints, containers as lists."""
    if isinstance(value, (list, tuple, set, frozenset)):
        return [_plain(v) for v in value]
    return int(value)


def _schedule(graph: _Inert) -> Schedule:
    state = graph.state
    operators = [op.state for op in state["operators"]]
    preds = state["graph"].state["_pred"]
    before: dict[tuple[int, int], set[int]] = {}
    for check, sources in preds.items():
        for earlier, edges in sources.items():
            for edge in edges.values():
                before.setdefault((int(check), int(edge["data"])), set()).add(int(earlier))
    return Schedule(
        {int(check): _plain(qubits) for check, qubits in state["z_checks"].items()},
        {int(check): _plain(qubits) for check, qubits in state["x_checks"].items()},
        [_plain(op["data_list"]) for op in operators if op["basis"] == "Z"],
        [_plain(op["data_list"]) for op in operators if op["basis"] == "X"],
        [int(q) for q in state["data_list"]],
        before,
    )


def load_checkpoints(path: str) -> list[Schedule]:
    """The circuits saved in one checkpoint_graphs.pkl: first the starting circuit, then one per improvement step."""
    return [_schedule(graph) for graph in _load(path)]


def load_reported_rates(path: str) -> dict[int, list[float]]:
    """PropHunt's own failure rates per round (iter_data.pkl): step -> one value per error rate."""
    return {int(step): [float(v) for v in values] for step, values in _load(path).items()}


# --------------------------------------------------------------------------
# gate layers
# --------------------------------------------------------------------------
def cnot_layers(schedule: Schedule) -> list[list[tuple[int, int]]]:
    """Layers of (control, target) gates for one round, built by PropHunt's greedy rule.

    In each layer every check, in stored order, takes its first data qubit that
    is not done yet, provided neither is busy in this layer and every check
    that must act on that qubit earlier has done so. X checks control, Z
    checks are targets.
    """
    checks = schedule.checks
    done: set[tuple[int, int]] = set()
    remaining = sum(len(qubits) for qubits in checks.values())
    layers = []
    while remaining:
        layer, busy = [], set()
        for check, qubits in checks.items():
            for qubit in qubits:
                if (check, qubit) in done or check in busy or qubit in busy:
                    continue
                if all((earlier, qubit) in done for earlier in schedule.before.get((check, qubit), ())):
                    layer.append((qubit, check) if check in schedule.z_checks else (check, qubit))
                    done.add((check, qubit))
                    busy.update((check, qubit))
                    remaining -= 1
                break
        if not layer:
            raise ValueError("the stored order cannot be scheduled")
        layers.append(layer)
    return layers


# --------------------------------------------------------------------------
# the memory experiment
# --------------------------------------------------------------------------
def memory_circuit(schedule: Schedule, p: float, rounds: int, basis: str = "Z") -> stim.Circuit:
    """PropHunt's memory experiment for one of its circuits.

    Perfect measurement of all checks at the start and at the end; in between,
    `rounds` + 1 noisy rounds. Noise of strength p after every gate and before
    every measurement; idle qubits are noiseless (PropHunt's default). Each
    stored qubit is tied to a noiseless helper qubit, so that the logical
    observables are known exactly at the start. Detectors: the checks of the
    chosen basis, each round compared with the one before.
    """
    if basis not in ("X", "Z"):
        raise ValueError("basis must be X or Z")
    z_ancilla, x_ancilla = list(schedule.z_checks), list(schedule.x_checks)
    ancilla = z_ancilla + x_ancilla
    qubits = ancilla + schedule.data
    helpers = [max(qubits) + 1 + i for i in range(len(schedule.z_logicals))]
    watched = z_ancilla if basis == "Z" else x_ancilla
    layers = cnot_layers(schedule)
    circuit = stim.Circuit()
    measured = 0  # measurements so far
    last: dict[int, int] = {}  # check -> number of its latest measurement

    def record(index: int) -> stim.GateTarget:
        return stim.target_rec(index - measured)

    def product(pauli: str, members: list[int]) -> list:
        target = stim.target_z if pauli == "Z" else stim.target_x
        out = []
        for qubit in members:
            out += [target(qubit), stim.target_combiner()]
        return out[:-1]

    def perfect_checks() -> dict[int, int]:
        nonlocal measured
        now = {}
        for check in z_ancilla:
            circuit.append("MPP", product("Z", schedule.z_checks[check]))
            now[check] = measured
            measured += 1
        for check in x_ancilla:
            circuit.append("MPP", product("X", schedule.x_checks[check]))
            now[check] = measured
            measured += 1
        return now

    def compare(now: dict[int, int]) -> None:
        for check in watched:
            circuit.append("DETECTOR", [record(now[check]), record(last[check])])
        last.update(now)

    def noisy_round() -> dict[int, int]:
        nonlocal measured
        circuit.append("H", x_ancilla)
        circuit.append("DEPOLARIZE1", x_ancilla, p)
        circuit.append("TICK")
        for layer in layers:
            flat = [q for pair in layer for q in pair]
            circuit.append("CX", flat)
            circuit.append("DEPOLARIZE2", flat, p)
            circuit.append("TICK")
        circuit.append("H", x_ancilla)
        circuit.append("DEPOLARIZE1", x_ancilla, p)
        circuit.append("TICK")
        circuit.append("X_ERROR", ancilla, p)
        circuit.append("MR", ancilla)
        circuit.append("TICK")
        now = {check: measured + i for i, check in enumerate(ancilla)}
        measured += len(ancilla)
        return now

    circuit.append("R", helpers + qubits)
    last.update(perfect_checks())
    for helper, z_op, x_op in zip(helpers, schedule.z_logicals, schedule.x_logicals):
        circuit.append("MPP", product("Z", [helper] + z_op))
        circuit.append("MPP", product("X", [helper] + x_op))
        measured += 2
        for qubit in z_op:  # fix the sign of the X-type pair, as PropHunt does
            circuit.append("CZ", [stim.target_rec(-1), qubit])
    for _ in range(rounds + 1):
        compare(noisy_round())
    compare(perfect_checks())
    for number, (helper, z_op, x_op) in enumerate(zip(helpers, schedule.z_logicals, schedule.x_logicals)):
        circuit.append("MPP", product("Z", [helper] + z_op))
        circuit.append("MPP", product("X", [helper] + x_op))
        measured += 2
        circuit.append("OBSERVABLE_INCLUDE", [stim.target_rec(-2 if basis == "Z" else -1)], number)
    return circuit
