"""Decisive early test: among ALL same-length interleaved gate orders (X and Z orders both varied),
which are valid, and do their decoding puzzles differ?"""
import sys, itertools, collections, time, json
import multiprocessing as mp
sys.path.insert(0, __import__("os").path.dirname(__import__("os").path.dirname(__import__("os").path.abspath(__file__))))
from das import *

CODE = get_code(sys.argv[1] if len(sys.argv) > 1 else "bb72")
ROUNDS = 4
ZERO = NoiseModel(0.0, 0.0, 0.0, 0.0)

def valid(pair):
    sx, sz = pair
    try:
        spec = published_round(CODE, sx, sz)
        for basis in "XZ":
            if not is_deterministic(memory_circuit(CODE, spec, 2, ZERO, basis)):
                return None
    except ValueError:
        return None
    return pair

def stats(pair):
    sx, sz = pair
    spec = published_round(CODE, sx, sz)
    out = {"sx": sx, "sz": sz}
    for basis in "XZ":
        c = memory_circuit(CODE, spec, ROUNDS, NoiseModel.uniform(0.003), basis)
        pz = DecodingPuzzle.from_circuit(c, CODE)
        st = pz.stats(); rp = pattern_report(pz.detector_supports(), CODE, pz.layers)
        out[basis] = {"faults": st["faults"], "edges": st["edges"], "maxrow": st["max_row_weight"], "maxcol": st["max_col_weight"],
                      "hist": st["col_weight_histogram"], "store": rp["edges_to_store"], "pattern": rp["pattern_kept"]}
    return out

if __name__ == "__main__":
    t = time.time()
    pairs = []
    for px in itertools.permutations(range(6)):
        sx = (None,) + px
        for pz_ in itertools.permutations(range(6)):
            sz = pz_ + (None,)
            if all((sx[k] < 3) != (sz[k] < 3) for k in range(1, 6)):
                pairs.append((sx, sz))
    print("left/right-compatible pairs:", len(pairs), flush=True)
    # sanity: known invalid order must be rejected, published accepted
    assert valid((PUBLISHED_SX, PUBLISHED_SZ)) is not None
    assert valid(((None,0,4,3,5,1,2), PUBLISHED_SZ)) is None
    with mp.Pool(4) as pool:
        ok = [p for p in pool.imap_unordered(valid, pairs, chunksize=128) if p is not None]
        print("valid circuits:", len(ok), "time", round(time.time()-t, 1), flush=True)
        res = list(pool.imap_unordered(stats, ok, chunksize=16))
    print("stats time", round(time.time()-t, 1), flush=True)
    json.dump(res, open(f"all_orders_{CODE.name}.json", "w"))
    groups = collections.Counter(); ex = {}
    for r in res:
        key = (r["X"]["faults"], r["X"]["edges"], r["Z"]["faults"], r["Z"]["edges"], r["X"]["maxrow"], r["Z"]["maxrow"], r["X"]["store"], r["Z"]["store"],
               json.dumps(r["X"]["hist"]), json.dumps(r["Z"]["hist"]))
        groups[key] += 1; ex.setdefault(key, (r["sx"], r["sz"]))
    print("distinct puzzle shapes:", len(groups))
    for key in sorted(groups, key=lambda k: k[1] + k[3]):
        print(groups[key], "circuits | X faults/edges", key[0], key[1], "| Z", key[2], key[3], "| max row", key[4], key[5], "| store", key[6], key[7], "| hist X", key[8], "| e.g.", ex[key])
