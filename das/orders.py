"""All gate orders that are as short as the published check circuit.

The published circuit measures X and Z checks at the same time in 7 CNOT
layers: X checks rest in the first layer, Z checks in the last. A gate order
in this family is a pair

    sx = (None, d1, ..., d6)     the neighbour each X check couples to in layers 0..6
    sz = (e0, ..., e5, None)     the same for Z checks

where d1..d6 and e0..e5 are each some order of the six neighbours 0..5, and
every check of a type uses the same order (so the circuit keeps the code's
repeating pattern). There are 720 x 720 such pairs; only some are circuits
that work.

A pair works when two rules hold:

1. No qubit is used twice in a layer. X and Z checks that act in the same
   layer must therefore act on different halves of the data qubits.
2. Every X check and Z check that share data qubits must touch an even number
   of the shared qubits in the order "X check first". Otherwise the two
   checks disturb each other and the measured values are random.

`is_valid_order` applies these rules directly, which is thousands of times
faster than building the circuit and asking Stim (`is_deterministic`); the
tests confirm that the two methods agree.
"""
from __future__ import annotations

import collections
import hashlib
import itertools

import numpy as np

from .circuits import NoiseModel, memory_circuit, published_round
from .codes import BBCode
from .puzzle import DecodingPuzzle

Order = tuple  # (sx, sz)


def shared_qubit_directions(code: BBCode) -> list[list[tuple[int, int]]]:
    """For X check 0 and every Z check that shares qubits with it: the shared qubits,
    each as (direction seen from the X check, direction seen from the Z check).

    X check 0 is enough: every other X check is a shifted copy of it.
    """
    x_direction = {q: d for d, q in enumerate(code.x_support(0))}
    result = []
    for z_check in range(code.n2):
        shared = [(x_direction[q], d) for d, q in enumerate(code.z_support(z_check)) if q in x_direction]
        if shared:
            result.append(shared)
    return result


def is_valid_order(code: BBCode, sx, sz, _shared=None) -> bool:
    """True if (sx, sz) is a working check circuit for this code."""
    if len(sx) != 7 or len(sz) != 7 or sx[0] is not None or sz[6] is not None:
        return False
    if sorted(sx[1:]) != list(range(6)) or sorted(sz[:6]) != list(range(6)):
        return False
    # rule 1: different halves in the layers where both types act
    if any((sx[t] < 3) == (sz[t] < 3) for t in range(1, 6)):
        return False
    # rule 2: even number of "X check first" among shared qubits
    x_layer = {d: t for t, d in enumerate(sx) if d is not None}
    z_layer = {d: t for t, d in enumerate(sz) if d is not None}
    shared = shared_qubit_directions(code) if _shared is None else _shared
    for pairs in shared:
        if sum(1 for dx, dz in pairs if x_layer[dx] < z_layer[dz]) % 2:
            return False
    return True


def candidate_orders():
    """All 25,920 pairs that satisfy rule 1 (rule 1 does not depend on the code)."""
    z_orders = [p + (None,) for p in itertools.permutations(range(6))]
    for p in itertools.permutations(range(6)):
        sx = (None,) + p
        for sz in z_orders:
            if all((sx[t] < 3) != (sz[t] < 3) for t in range(1, 6)):
                yield sx, sz


def valid_orders(code: BBCode) -> list[Order]:
    """Every working same-length gate order for this code."""
    shared = shared_qubit_directions(code)
    return [(sx, sz) for sx, sz in candidate_orders() if is_valid_order(code, sx, sz, shared)]


# --------------------------------------------------------------------------
# what the puzzle of an order looks like
# --------------------------------------------------------------------------
def _overlap_profile(matrix) -> str:
    """A fingerprint of a 0/1 matrix that does not change when rows or columns are relabelled.

    For every row: its weight and the sorted list of how many columns it shares
    with each other row. The collection of these, over all rows, is hashed.
    """
    gram = (matrix @ matrix.T).toarray()
    profiles = collections.Counter()
    for r in range(gram.shape[0]):
        row = gram[r]
        others = np.delete(row, r)
        profiles[(int(row[r]), tuple(np.sort(others[others > 0]).tolist()))] += 1
    text = repr(sorted(profiles.items()))
    return hashlib.sha256(text.encode()).hexdigest()[:16]


def order_shape(code: BBCode, sx, sz, rounds: int = 3, p: float = 0.003) -> dict:
    """Size and fingerprint of the decoding puzzles (X and Z experiment) of a gate order.

    `look` is a fingerprint built from weights, fault probabilities and
    overlaps. Two orders whose puzzles are the same up to relabelling always
    get the same `look`; the reverse is likely but not guaranteed. Swapping
    the roles of the X and Z experiments does not change it.
    """
    spec = published_round(code, sx, sz)
    shape: dict = {"sx": tuple(sx), "sz": tuple(sz)}
    looks = []
    for basis in "XZ":
        circuit = memory_circuit(code, spec, rounds, NoiseModel.uniform(p), basis)
        puzzle = DecodingPuzzle.from_circuit(circuit, code)
        stats = puzzle.stats()
        h = puzzle.check_matrix().astype(np.int32).tocsr()
        columns = sorted(collections.Counter(
            (len(f.detectors), round(f.probability, 10)) for f in puzzle.faults
        ).items())
        parts = [repr(columns), _overlap_profile(h), _overlap_profile(h.T.tocsr())]
        looks.append(hashlib.sha256("|".join(parts).encode()).hexdigest()[:16])
        shape[basis] = {
            "faults": stats["faults"],
            "connections": stats["edges"],
            "largest_row": stats["max_row_weight"],
            "largest_column": stats["max_col_weight"],
        }
    shape["connections"] = shape["X"]["connections"] + shape["Z"]["connections"]
    shape["largest_row"] = max(shape["X"]["largest_row"], shape["Z"]["largest_row"])
    shape["largest_column"] = max(shape["X"]["largest_column"], shape["Z"]["largest_column"])
    shape["look"] = "+".join(sorted(looks))
    return shape
