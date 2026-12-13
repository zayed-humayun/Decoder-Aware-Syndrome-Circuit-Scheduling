"""Pilot: does the gate order of the check circuit change the decoder's workload?
BB code memory experiment (Z basis), X checks then Z checks each round, gate noise + measurement/reset noise, no idle noise."""
import sys, time, random, collections, statistics
import numpy as np, scipy.sparse as sp, stim
from ldpc import BpDecoder

def bb_code(l, m, A, B):
    n2 = l * m
    idx = lambda a, b: (a % l) * m + (b % m)
    xs = [[idx(a+i, b+j) for i, j in A] + [n2 + idx(a+i, b+j) for i, j in B] for a in range(l) for b in range(m)]
    zs = [[idx(a-i, b-j) for i, j in B] + [n2 + idx(a-i, b-j) for i, j in A] for a in range(l) for b in range(m)]
    for x in xs:
        for z in zs: assert len(set(x) & set(z)) % 2 == 0
    return xs, zs

def build(l, m, xs, zs, ordx, ordz, rounds, p):
    nc = l * m; n = 2 * nc
    xa = [n + c for c in range(nc)]; za = [n + nc + c for c in range(nc)]
    c = stim.Circuit()
    c.append('R', range(n)); c.append('X_ERROR', range(n), p)
    for t in range(rounds):
        c.append('RX', xa); c.append('Z_ERROR', xa, p); c.append('R', za); c.append('X_ERROR', za, p)
        for k in range(6):
            for ch in range(nc):
                d = xs[ch][ordx[ch][k]]; c.append('CX', [xa[ch], d]); c.append('DEPOLARIZE2', [xa[ch], d], p)
        for k in range(6):
            for ch in range(nc):
                d = zs[ch][ordz[ch][k]]; c.append('CX', [d, za[ch]]); c.append('DEPOLARIZE2', [d, za[ch]], p)
        c.append('Z_ERROR', xa, p); c.append('MX', xa); c.append('X_ERROR', za, p); c.append('M', za)
        for ch in range(nc):
            recs = [stim.target_rec(-nc + ch)] + ([stim.target_rec(-3 * nc + ch)] if t else [])
            c.append('DETECTOR', recs)
    c.append('X_ERROR', range(n), p); c.append('M', range(n))
    for ch in range(nc):
        c.append('DETECTOR', [stim.target_rec(-n + q) for q in zs[ch]] + [stim.target_rec(-n - nc + ch)])
    return c

def dem_columns(c):
    cols = {}
    for inst in c.detector_error_model(decompose_errors=False).flattened():
        if inst.type != 'error': continue
        s = frozenset(t.val for t in inst.targets_copy() if t.is_relative_detector_id())
        if not s: continue
        q = inst.args_copy()[0]; p0 = cols.get(s, 0.0); cols[s] = p0 * (1 - q) + q * (1 - p0)
    return cols

def symmetry(cols, l, m, layers):
    nc = l * m
    def shift(da, db):
        return {t * nc + a * m + b: t * nc + ((a + da) % l) * m + (b + db) % m for t in range(layers) for a in range(l) for b in range(m)}
    gens = [shift(1, 0), shift(0, 1)]
    S = set(cols)
    kept = sum(1 for s in S if all(frozenset(g[r] for r in s) in S for g in gens))
    if kept < len(S): return kept / len(S), None
    seen, base_edges = set(), 0
    for s in S:
        if s in seen: continue
        orb, stack = {s}, [s]
        while stack:
            x = stack.pop()
            for g in gens:
                y = frozenset(g[r] for r in x)
                if y not in orb: orb.add(y); stack.append(y)
        seen |= orb; base_edges += len(s) if len(orb) == nc else len(s) * len(orb)
    return 1.0, base_edges

def bp_effort(c, cols, ndet, shots, max_iter, seed):
    keys = list(cols); rows, cc = [], []
    for j, s in enumerate(keys):
        for r in s: rows.append(r); cc.append(j)
    H = sp.csr_matrix((np.ones(len(rows), dtype=np.uint8), (rows, cc)), shape=(ndet, len(keys)))
    d = BpDecoder(H, error_channel=[cols[k] for k in keys], max_iter=max_iter, bp_method='minimum_sum', ms_scaling_factor=0.75, schedule='parallel')
    syn = c.compile_detector_sampler(seed=seed).sample(shots).astype(np.uint8)
    conv, its = 0, []
    for s in syn:
        d.decode(s); conv += bool(d.converge); its.append(d.iter if d.converge else max_iter)
    return conv / shots, sum(its) / shots

def run(name, l, m, A, B, rounds, p, n_uniform, n_percheck, shots, max_iter, seed=1):
    rng = random.Random(seed); xs, zs = bb_code(l, m, A, B); nc = l * m; ndet = nc * (rounds + 1)
    print(f'\n##### {name}: {2*nc} data qubits, {rounds} rounds, p={p}, {shots} shots/circuit, BP max {max_iter} iterations')
    print(f'{"kind":10s} {"faults":>7s} {"edges":>7s} {"maxrow":>6s} {"pattern":>8s} {"edges_to_store":>14s} {"BP_ok%":>7s} {"avg_iters":>9s}')
    res = collections.defaultdict(list)
    def one(kind, ordx, ordz, i):
        c = build(l, m, xs, zs, ordx, ordz, rounds, p); cols = dem_columns(c)
        edges = sum(len(s) for s in cols); roww = collections.Counter(r for s in cols for r in s)
        frac, base = symmetry(cols, l, m, rounds + 1)
        ok, it = bp_effort(c, cols, ndet, shots, max_iter, 100 + i) if shots else (float('nan'), float('nan'))
        store = base if base is not None else edges
        res[kind].append((len(cols), edges, max(roww.values()), frac, store, ok, it))
        print(f'{kind:10s} {len(cols):7d} {edges:7d} {max(roww.values()):6d} {frac*100:7.1f}% {store:14d} {ok*100:7.1f} {it:9.1f}', flush=True)
    for i in range(n_uniform):
        px = list(range(6)); pz = list(range(6))
        if i: rng.shuffle(px); rng.shuffle(pz)
        one('uniform', [px] * nc, [pz] * nc, i)
    for i in range(n_percheck):
        one('per-check', [rng.sample(range(6), 6) for _ in range(nc)], [rng.sample(range(6), 6) for _ in range(nc)], 1000 + i)
    print('--- summary (min / median / max) ---')
    for kind, v in res.items():
        for nm, k in [('faults', 0), ('edges', 1), ('edges_to_store', 4), ('BP_ok%', 5), ('avg_iters', 6)]:
            xs_ = [r[k] * (100 if nm == 'BP_ok%' else 1) for r in v]
            print(f'{kind:10s} {nm:15s} {min(xs_):10.1f} {statistics.median(xs_):10.1f} {max(xs_):10.1f}')

A = [(3, 0), (0, 1), (0, 2)]; B = [(0, 3), (1, 0), (2, 0)]
t0 = time.time()
which = sys.argv[1]
if which == 'small':
    run('[[72,12,6]]', 6, 6, A, B, rounds=6, p=0.003, n_uniform=30, n_percheck=8, shots=2000, max_iter=100)
else:
    run('[[144,12,12]] gross code', 12, 6, A, B, rounds=12, p=0.003, n_uniform=8, n_percheck=3, shots=300, max_iter=100)
print(f'\nelapsed {time.time()-t0:.0f}s')
