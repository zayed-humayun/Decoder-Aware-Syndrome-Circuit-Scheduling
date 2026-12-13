"""Step 1 helpers: general gate orders (rests anywhere, 7 or 8 layers), their validity, and spill measures."""
import itertools, random, sys
import numpy as np
sys.path.insert(0, "/home/user/decoder-aware-scheduling")
from das import DecodingPuzzle, NoiseModel, get_code, memory_circuit, uniform_round, is_deterministic
from das.orders import shared_qubit_directions

NAMED = {
    "IBM": ((None, 1, 4, 3, 5, 0, 2), (3, 5, 0, 1, 2, 4, None)),
    "smaller": ((None, 0, 3, 1, 5, 2, 4), (1, 5, 2, 4, 0, 3, None)),
    "repaired": ((3, 0, None, 1, 5, 2, 4), (1, 5, 2, 4, None, 3, 0)),
    "Proxima-7": ((0, 1, 4, 3, 5, None, 2), (None, 5, 0, 1, 2, 3, 4)),
    "Proxima-8": ((2, 3, 4, None, 0, None, 5, 1), (4, 2, None, 3, None, 0, 1, 5)),
}


def valid_general(shared, sx, sz):
    """Fast test (rules 1 and 2 of das.orders) for orders of any length with rests anywhere."""
    for a, b in zip(sx, sz):
        if a is not None and b is not None and (a < 3) == (b < 3):
            return False
    xl = {d: t for t, d in enumerate(sx) if d is not None}
    zl = {d: t for t, d in enumerate(sz) if d is not None}
    for pairs in shared:
        if sum(1 for dx, dz in pairs if xl[dx] < zl[dz]) % 2:
            return False
    return True


def random_order(rng, layers):
    """A random pair that satisfies rule 1 (may fail rule 2)."""
    rests = layers - 6
    while True:
        rx = set(rng.sample(range(layers), rests)); rz = set(rng.sample(range(layers), rests))
        ax = [t for t in range(layers) if t not in rx]
        left_x = set(rng.sample(ax, 3))  # layers where X checks act on the left half (directions 0..2)
        # Z must act on the other half wherever X acts
        need = {}
        ok = True
        for t in range(layers):
            if t in rz: continue
            if t in rx: need[t] = None
            else: need[t] = "R" if t in left_x else "L"   # Z half: L = directions 0..2, R = 3..5
        fixed_l = [t for t, v in need.items() if v == "L"]; fixed_r = [t for t, v in need.items() if v == "R"]
        free = [t for t, v in need.items() if v is None]
        if len(fixed_l) > 3 or len(fixed_r) > 3: continue
        rng.shuffle(free)
        zl = fixed_l + free[:3 - len(fixed_l)]; zr = fixed_r + free[3 - len(fixed_l):]
        if len(zl) != 3 or len(zr) != 3: continue
        sx = [None] * layers; sz = [None] * layers
        for t, d in zip(sorted(left_x), rng.sample([0, 1, 2], 3)): sx[t] = d
        for t, d in zip([t for t in ax if t not in left_x], rng.sample([3, 4, 5], 3)): sx[t] = d
        for t, d in zip(zl, rng.sample([0, 1, 2], 3)): sz[t] = d
        for t, d in zip(zr, rng.sample([3, 4, 5], 3)): sz[t] = d
        return tuple(sx), tuple(sz)


def measures(code_name, sx, sz, rounds=6, p=0.003):
    """Spill and related numbers for one order (X and Z experiments pooled)."""
    code = get_code(code_name)
    tot = two = 0; mass = mass_two = late = 0.0; nnz = 0; cols = 0
    for basis in "XZ":
        circ = memory_circuit(code, uniform_round(code, sx, sz), rounds, NoiseModel.uniform(p), basis)
        puzzle = DecodingPuzzle.from_circuit(circ, code)
        H = puzzle.check_matrix().tocsc(); H.sort_indices(); pri = puzzle.priors()
        layer = H.indices // code.n2
        for j in range(H.shape[1]):
            l = layer[H.indptr[j]:H.indptr[j + 1]]
            if len(l) == 0: continue
            tot += 1; mass += pri[j]; nnz += len(l)
            if l.max() != l.min():
                two += 1; mass_two += pri[j]
                late += pri[j] * float(np.sum(l == l.max())) / len(l)
    return {"faults": tot, "connections": nnz, "two_round_faults": two, "spill": mass_two / mass, "late": late / mass, "mass": mass / rounds, "mass_two": mass_two / rounds,
            "spill_count": two / tot}


def deterministic(code_name, sx, sz):
    code = get_code(code_name)
    return all(is_deterministic(memory_circuit(code, uniform_round(code, sx, sz), 3, NoiseModel.uniform(0.0), b)) for b in "XZ")
