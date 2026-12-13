"""Score a sample of the 'small puzzle' gate orders against the published one (72-qubit code)."""
import sys, json, random
sys.path.insert(0, __import__("os").path.dirname(__import__("os").path.dirname(__import__("os").path.abspath(__file__))))
from das import *
code = get_code("bb72")
res = json.load(open("all_orders_bb72.json"))
small = [r for r in res if r["X"]["edges"] == 4968]
big = [r for r in res if r["X"]["edges"] == 5256]
rng = random.Random(1)
picks = [("published", (PUBLISHED_SX, PUBLISHED_SZ))]
picks += [(f"small {i}", (tuple(r["sx"]), tuple(r["sz"]))) for i, r in enumerate(rng.sample(small, 8))]
picks += [(f"standard-size {i}", (tuple(r["sx"]), tuple(r["sz"]))) for i, r in enumerate(rng.sample(big, 4))]
out = []
for label, (sx, sz) in picks:
    sc = score_circuit(code, published_round(code, sx, sz), 6, NoiseModel.uniform(0.003), shots=40000, max_failures=200, workers=4, seed=31, label=label)
    c, a = sc.cost(), sc.accuracy()
    out.append({"label": label, "sx": sx, "sz": sz, "cost": c, "accuracy": a})
    print(f"{label:16s} conn {c['connections']:.0f} store {c['connections_to_store']:.0f} maxrow {c['largest_row']} | BP alone(100) {c['bp_solved_within_100']*100:.1f}% (30) {c['bp_solved_within_30']*100:.1f}% passes {c['mean_iterations_cap_100']:.1f} | fail/round {a['failure_per_round']:.2e} ({a['failure_per_round_low']:.2e}-{a['failure_per_round_high']:.2e}) {a['failures']}/{a['shots']} | sx {sx} sz {sz}", flush=True)
json.dump(out, open("score_small_bb72.json", "w"))
