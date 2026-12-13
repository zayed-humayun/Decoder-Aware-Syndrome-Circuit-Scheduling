"""Fresh-seed recheck on the 72-qubit code, then the same two orders on the 144-qubit code."""
import sys, json
sys.path.insert(0, __import__("os").path.dirname(__import__("os").path.dirname(__import__("os").path.abspath(__file__))))
from das import *
CAND = {
    "published": (PUBLISHED_SX, PUBLISHED_SZ),
    "small 6": ((None, 5, 0, 3, 2, 4, 1), (4, 1, 5, 0, 3, 2, None)),
    "small 2": ((None, 2, 5, 0, 3, 1, 4), (1, 4, 0, 3, 2, 5, None)),
}
def line(label, sc):
    c, a = sc.cost(), sc.accuracy()
    print(f"{sc.code} {label:10s} conn {c['connections']:.0f} store {c['connections_to_store']:.0f} maxrow {c['largest_row']} pattern {c['pattern_kept']:.2f} | BP alone(100) {c['bp_solved_within_100']*100:.1f}% (30) {c['bp_solved_within_30']*100:.1f}% passes {c['mean_iterations_cap_100']:.1f} | fail/round {a['failure_per_round']:.2e} ({a['failure_per_round_low']:.2e}-{a['failure_per_round_high']:.2e}) {a['failures']}/{a['shots']}", flush=True)

part = sys.argv[1]
if part == "bb72":
    code = get_code("bb72")
    for label, (sx, sz) in CAND.items():
        line(label, score_circuit(code, published_round(code, sx, sz), 6, NoiseModel.uniform(0.003), shots=80000, max_failures=600, workers=4, seed=777, label=label))
elif part == "bb144shape":
    code = get_code("bb144")
    for label, (sx, sz) in CAND.items():
        for basis in "XZ":
            c = memory_circuit(code, published_round(code, sx, sz), 12, NoiseModel.uniform(0.003), basis)
            if not is_deterministic(c):
                print(label, basis, "INVALID on bb144"); continue
            pz = DecodingPuzzle.from_circuit(c, code); st = pz.stats(); rp = pattern_report(pz.detector_supports(), code, pz.layers)
            print("bb144", label, basis, "faults", st["faults"], "conn", st["edges"], "maxrow", st["max_row_weight"], "maxcol", st["max_col_weight"], "store", rp["edges_to_store"], "pattern", rp["pattern_kept"], flush=True)
else:
    code = get_code("bb144"); p = float(sys.argv[2]); labels = sys.argv[3:]
    for label in labels:
        sx, sz = CAND[label]
        line(label, score_circuit(code, published_round(code, sx, sz), 12, NoiseModel.uniform(p), shots=8000, max_failures=100, workers=4, seed=2026, label=label))
