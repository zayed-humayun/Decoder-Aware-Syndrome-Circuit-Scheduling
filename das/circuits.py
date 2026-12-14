"""Check circuits ("syndrome measurement circuits") and memory experiments.

One *round* of error correction is described by a `RoundSpec`: a list of time
steps, each holding operations that act on different qubits at the same time.
The gate ORDER inside a round is the thing this project studies, so a round is
kept as plain data that is easy to generate, change and inspect.

Operations
----------
("PX", q)        prepare ancilla q in |+>
("PZ", q)        prepare ancilla q in |0>
("MX", q)        measure ancilla q in the X basis
("MZ", q)        measure ancilla q in the Z basis
("MRX", q)       measure ancilla q in the X basis, then prepare it in |+> again
("MRZ", q)       measure ancilla q in the Z basis, then prepare it in |0> again
("CX", c, t)     CNOT with control c and target t

Noise model (same as Bravyi et al., arXiv:2308.07915)
----------------------------------------------------
Every operation can fail:
* a CNOT is followed by a random two-qubit Pauli error (probability p_cnot),
* a preparation produces the wrong state (p_prep),
* a measurement reports the wrong result (p_meas),
* a qubit that holds information but is not used in a time step suffers a
  random Pauli error (p_idle).
"""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Sequence

import stim

from .codes import BBCode

Op = tuple

# Gate schedule of the depth-7 circuit published with arXiv:2308.07915.
# Entry t says which of its six neighbours a check couples to in CNOT layer t.
PUBLISHED_SX: tuple = (None, 1, 4, 3, 5, 0, 2)
PUBLISHED_SZ: tuple = (3, 5, 0, 1, 2, 4, None)

# Gate schedules found by the tuning tool Proxima (Zhang et al., arXiv:2611.19715,
# Table 4), written in the same way. In that paper's names, X checks use
# A1 A2 A3 B1 B2 B3 = 0..5 and Z checks use B1' B2' B3' A1' A2' A3' = 0..5.
PROXIMA_7_SX: tuple = (0, 1, 4, 3, 5, None, 2)
PROXIMA_7_SZ: tuple = (None, 5, 0, 1, 2, 3, 4)
PROXIMA_8_SX: tuple = (2, 3, 4, None, 0, None, 5, 1)
PROXIMA_8_SZ: tuple = (4, 2, None, 3, None, 0, 1, 5)


@dataclass(frozen=True)
class NoiseModel:
    p_cnot: float
    p_idle: float
    p_prep: float
    p_meas: float
    # Which waiting qubits pick up the idle error: "all", "data" or "checks". Only the PropHunt search uses the last
    # two, to find out where a circuit pays for its waiting.
    idle_on: str = "all"

    @classmethod
    def uniform(cls, p: float) -> "NoiseModel":
        """Every operation fails with the same probability p."""
        return cls(p, p, p, p)

    @classmethod
    def gates_only(cls, p: float) -> "NoiseModel":
        """Like `uniform` but without idle errors (the simplified model used in the pilot)."""
        return cls(p, 0.0, p, p)


@dataclass
class RoundSpec:
    """One round of checks as a list of time steps."""

    name: str
    steps: list[list[Op]]
    # Preparations that must happen once before the first round, for circuits
    # that prepare an ancilla at the end of the previous round.
    carry_in: list[Op] = field(default_factory=list)

    @property
    def depth(self) -> int:
        return len(self.steps)

    @property
    def cnot_layers(self) -> int:
        return sum(1 for step in self.steps if any(op[0] == "CX" for op in step))


# --------------------------------------------------------------------------
# qubit numbering inside a circuit
# --------------------------------------------------------------------------
def x_ancilla(code: BBCode, check: int) -> int:
    return code.n + check


def z_ancilla(code: BBCode, check: int) -> int:
    return code.n + code.n2 + check


# --------------------------------------------------------------------------
# families of check circuits
# --------------------------------------------------------------------------
def published_round(code: BBCode, sx: Sequence = PUBLISHED_SX, sz: Sequence = PUBLISHED_SZ) -> RoundSpec:
    """The interleaved depth-7 circuit of Bravyi et al. (8 time steps per round).

    X and Z checks are measured at the same time. `sx` and `sz` give, for each
    of the 7 CNOT layers, the direction each X / Z check couples to (None =
    the check does nothing in that layer). Not every choice is a valid
    circuit; use `is_deterministic` on the resulting memory circuit to test.
    """
    if len(sx) != 7 or len(sz) != 7 or sx[0] is not None or sz[6] is not None:
        raise ValueError("expected 7 layers with sx[0] and sz[6] idle, as in the published circuit")
    checks = range(code.n2)
    xs = [code.x_support(c) for c in checks]
    zs = [code.z_support(c) for c in checks]
    xa = [x_ancilla(code, c) for c in checks]
    za = [z_ancilla(code, c) for c in checks]

    steps: list[list[Op]] = []
    # step 0: prepare X ancillas, first Z-check CNOT layer
    steps.append([("PX", q) for q in xa] + [("CX", zs[c][sz[0]], za[c]) for c in checks])
    # steps 1-5: one X-check layer and one Z-check layer together
    for t in range(1, 6):
        steps.append([("CX", xa[c], xs[c][sx[t]]) for c in checks] + [("CX", zs[c][sz[t]], za[c]) for c in checks])
    # step 6: measure Z ancillas, last X-check CNOT layer
    steps.append([("MZ", q) for q in za] + [("CX", xa[c], xs[c][sx[6]]) for c in checks])
    # step 7: measure X ancillas, prepare Z ancillas for the next round
    steps.append([("MX", q) for q in xa] + [("PZ", q) for q in za])
    return RoundSpec("published", steps, carry_in=[("PZ", q) for q in za])


def uniform_round(code: BBCode, sx: Sequence, sz: Sequence, name: str = "uniform") -> RoundSpec:
    """Any gate order shared by all X checks and by all Z checks, with rests anywhere.

    `sx` and `sz` have one entry per CNOT layer (None = the checks rest), so
    the number of layers is free. After the last layer every ancilla is
    measured and prepared again in one extra time step. This is the layout
    Proxima (arXiv:2611.19715) uses to compare schedules of different length.
    Unlike `published_round` it does not tuck preparation and measurement into
    the resting layers, so a resting ancilla picks up an idle error.
    Not every choice is a valid circuit; test with `is_deterministic`.
    """
    if len(sx) != len(sz):
        raise ValueError("sx and sz need the same number of layers")
    for order in (sx, sz):
        if sorted(v for v in order if v is not None) != list(range(6)):
            raise ValueError("each order must use every one of the six neighbours exactly once")
    checks = range(code.n2)
    xs = [code.x_support(c) for c in checks]
    zs = [code.z_support(c) for c in checks]
    xa = [x_ancilla(code, c) for c in checks]
    za = [z_ancilla(code, c) for c in checks]
    steps: list[list[Op]] = []
    for dx, dz in zip(sx, sz):
        step: list[Op] = []
        if dx is not None:
            step += [("CX", xa[c], xs[c][dx]) for c in checks]
        if dz is not None:
            step += [("CX", zs[c][dz], za[c]) for c in checks]
        steps.append(step)
    steps.append([("MRX", q) for q in xa] + [("MRZ", q) for q in za])
    return RoundSpec(name, steps, carry_in=[("PX", q) for q in xa] + [("PZ", q) for q in za])


def layered_round(code: BBCode, layers: Sequence, name: str = "layered") -> RoundSpec:
    """Any list of CNOT layers, each a list of (control, target), in the layout of `uniform_round`.

    After the last layer every ancilla is measured and prepared again in one extra time step. The gates need not
    be the same for every check, so this also takes circuits that a tool changed one check at a time.
    """
    steps: list[list[Op]] = []
    for layer in layers:
        used = [q for pair in layer for q in pair]
        if len(set(used)) != len(used):
            raise ValueError("a qubit is used twice in one layer")
        steps.append([("CX", int(control), int(target)) for control, target in layer])
    xa = [x_ancilla(code, c) for c in range(code.n2)]
    za = [z_ancilla(code, c) for c in range(code.n2)]
    steps.append([("MRX", q) for q in xa] + [("MRZ", q) for q in za])
    return RoundSpec(name, steps, carry_in=[("PX", q) for q in xa] + [("PZ", q) for q in za])


def _asap_layers(sequences: list[list[tuple[int, int]]]) -> list[list[tuple[int, int]]]:
    """Pack CNOTs into layers, as early as possible.

    Each inner list is the ordered CNOT sequence of one check. A check's own
    order is kept, and no qubit is used twice in a layer.
    """
    layers: list[list[tuple[int, int]]] = []
    busy: list[set[int]] = []
    next_free = [0] * len(sequences)
    longest = max((len(s) for s in sequences), default=0)
    for k in range(longest):
        for i, sequence in enumerate(sequences):
            if k >= len(sequence):
                continue
            control, target = sequence[k]
            layer = next_free[i]
            while True:
                if layer == len(layers):
                    layers.append([])
                    busy.append(set())
                if control not in busy[layer] and target not in busy[layer]:
                    break
                layer += 1
            layers[layer].append((control, target))
            busy[layer].update((control, target))
            next_free[i] = layer + 1
    return layers


def _per_check_orders(order, n_checks: int) -> list[list[int]]:
    if order is None:
        order = list(range(6))
    if len(order) == 6 and all(isinstance(v, int) for v in order):
        orders = [list(order)] * n_checks  # one order shared by every check
    else:
        orders = [list(o) for o in order]  # one order per check
    if len(orders) != n_checks or any(sorted(o) != list(range(6)) for o in orders):
        raise ValueError("an order must be a permutation of 0..5, either one for all checks or one per check")
    return orders


def sequential_round(code: BBCode, order_x=None, order_z=None) -> RoundSpec:
    """All X checks first, then all Z checks.

    This family is always a valid circuit, whatever the gate order, which
    makes it convenient for exploring many orders. `order_x` / `order_z` are
    either one permutation of the six directions (shared by every check, so
    the circuit keeps the code's shift symmetry) or a list with one
    permutation per check.
    """
    checks = range(code.n2)
    ox = _per_check_orders(order_x, code.n2)
    oz = _per_check_orders(order_z, code.n2)
    xa = [x_ancilla(code, c) for c in checks]
    za = [z_ancilla(code, c) for c in checks]
    x_sequences = [[(xa[c], code.x_support(c)[d]) for d in ox[c]] for c in checks]
    z_sequences = [[(code.z_support(c)[d], za[c]) for d in oz[c]] for c in checks]

    steps: list[list[Op]] = [[("PX", q) for q in xa]]
    steps += [[("CX", c, t) for c, t in layer] for layer in _asap_layers(x_sequences)]
    steps.append([("MX", q) for q in xa] + [("PZ", q) for q in za])
    steps += [[("CX", c, t) for c, t in layer] for layer in _asap_layers(z_sequences)]
    steps.append([("MZ", q) for q in za])
    return RoundSpec("sequential", steps)


# --------------------------------------------------------------------------
# memory experiment
# --------------------------------------------------------------------------
def memory_circuit(code: BBCode, spec: RoundSpec, rounds: int, noise: NoiseModel, basis: str = "X") -> stim.Circuit:
    """A full memory experiment as a Stim circuit.

    Prepare all data qubits in the chosen basis, run `rounds` rounds of
    checks, then measure all data qubits. The circuit declares

    * detectors: the checks of the chosen basis type, compared between
      consecutive rounds, numbered  layer * n2 + check  with layers 0..rounds
      (the last layer comes from the final data measurement);
    * observables: the k logical operators of the chosen basis type.

    With basis "X" the experiment protects against Z-type errors, with basis
    "Z" against X-type errors.
    """
    if basis not in ("X", "Z"):
        raise ValueError("basis must be 'X' or 'Z'")
    n, n2 = code.n, code.n2
    data = list(range(n))
    basis_ancillas = [x_ancilla(code, c) if basis == "X" else z_ancilla(code, c) for c in range(n2)]
    basis_measure = "MX" if basis == "X" else "MZ"

    circuit = stim.Circuit()
    live: set[int] = set()  # qubits that currently hold information
    n_meas = 0
    last_meas: dict[int, int] = {}

    def rec(absolute_index: int) -> stim.GateTarget:
        return stim.target_rec(absolute_index - n_meas)

    def prepare(kind: str, qubits: list[int]) -> None:
        if not qubits:
            return
        circuit.append("RX" if kind == "PX" else "R", qubits)
        if noise.p_prep > 0:
            circuit.append("Z_ERROR" if kind == "PX" else "X_ERROR", qubits, noise.p_prep)
        live.update(qubits)

    def measure(kind: str, qubits: list[int]) -> dict[int, int | None]:
        """Measure and return, for each qubit, the index of its previous measurement."""
        nonlocal n_meas
        previous: dict[int, int | None] = {}
        if not qubits:
            return previous
        if noise.p_meas > 0:
            circuit.append("Z_ERROR" if kind == "MX" else "X_ERROR", qubits, noise.p_meas)
        circuit.append("MX" if kind == "MX" else "M", qubits)
        for q in qubits:
            previous[q] = last_meas.get(q)
            last_meas[q] = n_meas
            n_meas += 1
            live.discard(q)
        return previous

    # ----- start: data qubits, plus ancillas the first round expects ready ---
    prepare("PX" if basis == "X" else "PZ", data)
    prepare("PX", [op[1] for op in spec.carry_in if op[0] == "PX"])
    prepare("PZ", [op[1] for op in spec.carry_in if op[0] == "PZ"])
    circuit.append("TICK")

    # ----- rounds ------------------------------------------------------------
    for layer in range(rounds):
        detectors_this_round = False
        for step in spec.steps:
            px = [op[1] for op in step if op[0] == "PX"]
            pz = [op[1] for op in step if op[0] == "PZ"]
            mx = [op[1] for op in step if op[0] == "MX"]
            mz = [op[1] for op in step if op[0] == "MZ"]
            mrx = [op[1] for op in step if op[0] == "MRX"]
            mrz = [op[1] for op in step if op[0] == "MRZ"]
            cx = [(op[1], op[2]) for op in step if op[0] == "CX"]
            touched = px + pz + mx + mz + mrx + mrz + [q for pair in cx for q in pair]
            if len(touched) != len(set(touched)):
                raise ValueError("a qubit is used twice in one time step")
            idle = sorted(live - set(touched))
            if noise.idle_on == "data":
                idle = [q for q in idle if q < n]
            elif noise.idle_on == "checks":
                idle = [q for q in idle if q >= n]
            elif noise.idle_on != "all":
                raise ValueError("idle_on must be 'all', 'data' or 'checks'")

            prepare("PX", px)
            prepare("PZ", pz)
            if cx:
                flat = [q for pair in cx for q in pair]
                circuit.append("CX", flat)
                if noise.p_cnot > 0:
                    circuit.append("DEPOLARIZE2", flat, noise.p_cnot)
            if idle and noise.p_idle > 0:
                circuit.append("DEPOLARIZE1", idle, noise.p_idle)
            previous = {}
            previous.update(measure("MX", mx + mrx))
            previous.update(measure("MZ", mz + mrz))
            prepare("PX", mrx)
            prepare("PZ", mrz)

            measured_now = (mx + mrx) if basis_measure == "MX" else (mz + mrz)
            if measured_now:
                if set(measured_now) != set(basis_ancillas):
                    raise ValueError("all checks of the chosen basis must be measured in the same time step")
                for check, q in enumerate(basis_ancillas):
                    targets = [rec(last_meas[q])]
                    if previous[q] is not None:
                        targets.append(rec(previous[q]))
                    a, b = code.position(check)
                    circuit.append("DETECTOR", targets, [a, b, layer])
                detectors_this_round = True
            circuit.append("TICK")
        if not detectors_this_round:
            raise ValueError("the round never measures the checks of the chosen basis")

    # ----- end: measure the data and compare with the last round -------------
    first_data_record = n_meas
    if noise.p_meas > 0:
        circuit.append("Z_ERROR" if basis == "X" else "X_ERROR", data, noise.p_meas)
    circuit.append("MX" if basis == "X" else "M", data)
    n_meas += n
    for check, q in enumerate(basis_ancillas):
        support = code.x_support(check) if basis == "X" else code.z_support(check)
        a, b = code.position(check)
        circuit.append("DETECTOR", [rec(first_data_record + d) for d in support] + [rec(last_meas[q])], [a, b, rounds])
    logicals = code.logical_x if basis == "X" else code.logical_z
    for j, row in enumerate(logicals):
        circuit.append("OBSERVABLE_INCLUDE", [rec(first_data_record + int(d)) for d in row.nonzero()[0]], j)
    return circuit


def is_deterministic(circuit: stim.Circuit) -> bool:
    """True if every detector and observable has a fixed value when there is no noise.

    A gate order that breaks the checks (for example an invalid interleaving of
    X and Z checks) fails this test.
    """
    try:
        circuit.detector_error_model(decompose_errors=False)
    except ValueError:
        return False
    return True
