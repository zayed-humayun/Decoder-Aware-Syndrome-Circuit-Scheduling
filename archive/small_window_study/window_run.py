"""Window test for a set of gate orders (common layout, uniform noise, BP <= 100 passes + clean-up per window).

usage: window_run.py <code> <p> <rounds> <shots per basis> <sizes e.g. 2,3,4> <orders.json> <out.json> [label ...]
Keeps, per order: wrong answers for each window size and for whole-history decoding, and the paired counts
(window wrong while whole right, and the reverse). Skips orders already in <out.json>.
"""
import json, multiprocessing as mp, os, sys, time
import numpy as np
sys.path.insert(0, "/home/user/decoder-aware-scheduling")
from das import DecoderSettings, DecodingPuzzle, NoiseModel, get_code, memory_circuit, uniform_round
from das.scoring import make_decoder
from das.window import PASS_CAP, WindowPlan, WindowPolicy

_W = {}

def _init(code_name, sx, sz, basis, p, rounds, sizes):
    code = get_code(code_name)
    circuit = memory_circuit(code, uniform_round(code, sx, sz), rounds, NoiseModel.uniform(p), basis)
    puzzle = DecodingPuzzle.from_circuit(circuit, code)
    settings = DecoderSettings(max_iter=PASS_CAP)
    _W.update(circuit=circuit, plan=WindowPlan(puzzle, settings), sizes=sizes,
              whole=make_decoder(puzzle.check_matrix().tocsr(), puzzle.priors(), settings),
              observables=puzzle.observable_matrix().tocsr().astype(np.int32))

def _chunk(task):
    shots, seed = task
    plan, sizes = _W["plan"], _W["sizes"]
    detectors, actual = _W["circuit"].compile_detector_sampler(seed=seed).sample(shots, separate_observables=True)
    detectors = detectors.astype(np.uint8)
    out = {"whole": 0}
    for s in sizes: out.update({str(s): 0, f"{s}_only": 0, f"whole_not_{s}": 0})
    for shot in range(shots):
        guess = np.asarray(_W["whole"].decode(detectors[shot])).astype(np.int32)
        whole_bad = bool(np.any(((_W["observables"] @ guess) & 1).astype(bool) != actual[shot]))
        out["whole"] += whole_bad
        for s in sizes:
            predicted = plan.decode(detectors[shot], WindowPolicy(f"fixed {s}", s))
            bad = bool(np.any(predicted.astype(bool) != actual[shot]))
            out[str(s)] += bad; out[f"{s}_only"] += bad and not whole_bad; out[f"whole_not_{s}"] += whole_bad and not bad
    return out

def main():
    code_name, p, rounds, shots = sys.argv[1], float(sys.argv[2]), int(sys.argv[3]), int(sys.argv[4])
    sizes = tuple(int(v) for v in sys.argv[5].split(","))
    orders = json.load(open(sys.argv[6])); path = sys.argv[7]
    labels = sys.argv[8:] or list(orders)
    rows = json.load(open(path)) if os.path.exists(path) else []
    done = {r["order"] for r in rows}
    for label in labels:
        if label in done: continue
        sx = tuple(orders[label]["sx"]); sz = tuple(orders[label]["sz"])
        total = None; start = time.time()
        for number, basis in enumerate("XZ"):
            tasks = [(50, 1000 * (number + 1) + i) for i in range(shots // 50)]
            with mp.get_context().Pool(4, initializer=_init, initargs=(code_name, sx, sz, basis, p, rounds, sizes)) as pool:
                for part in pool.imap(_chunk, tasks):
                    total = part if total is None else {k: total[k] + v for k, v in part.items()}
        row = {"code": code_name, "p": p, "rounds": rounds, "order": label, "sx": list(sx), "sz": list(sz),
               "runs": 2 * (shots // 50) * 50, "wrong": total, "seconds": round(time.time() - start)}
        rows.append(row); print(json.dumps(row), flush=True)
        json.dump(rows, open(path, "w"), indent=1)

if __name__ == "__main__":
    main()
