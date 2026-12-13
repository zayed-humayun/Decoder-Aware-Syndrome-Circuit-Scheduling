"""Sample valid orders with rests anywhere and measure their spill. usage: sample_orders.py <n7> <n8> <out.json>"""
import json, multiprocessing as mp, random, sys, time
from spill_lib import *

def work(item):
    label, sx, sz = item
    m = measures("bb72", sx, sz)
    m.update(label=label, sx=list(sx), sz=list(sz), layers=len(sx))
    return m

if __name__ == "__main__":
    n7, n8, path = int(sys.argv[1]), int(sys.argv[2]), sys.argv[3]
    shared = shared_qubit_directions(get_code("bb72")); shared144 = shared_qubit_directions(get_code("bb144"))
    rng = random.Random(2026)
    items = [(k, *v) for k, v in NAMED.items()]; seen = {v for v in NAMED.values()}
    for layers, n in ((7, n7), (8, n8)):
        got = tries = 0
        while got < n:
            tries += 1
            sx, sz = random_order(rng, layers)
            if (sx, sz) in seen or not valid_general(shared, sx, sz) or not valid_general(shared144, sx, sz): continue
            seen.add((sx, sz)); items.append((f"r{layers}-{got}", sx, sz)); got += 1
        print(layers, "layers:", got, "valid of", tries, "tries", flush=True)
    t = time.time()
    with mp.Pool(4) as pool:
        rows = pool.map(work, items, chunksize=2)
    json.dump(rows, open(path, "w"), indent=0)
    print("measured", len(rows), "orders in", round(time.time() - t), "s")
