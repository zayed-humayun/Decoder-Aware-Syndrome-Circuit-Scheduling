"""Does the loss from small windows follow spill?  usage: analyse.py <win.json> [<old 4,000-run json>] [bb144]"""
import json, math, sys
import numpy as np
from scipy.stats import spearmanr, pearsonr

rows = json.load(open(sys.argv[1]))
if len(sys.argv) > 2 and sys.argv[2] != "-":
    for r in json.load(open(sys.argv[2])):
        w = r["wrong"] if "wrong" in r else r
        rows.append(r)
meas = json.load(open("testset.json"))
if len(sys.argv) > 3:
    m144 = json.load(open("measures144.json"))
    for k in meas: meas[k].update(m144[k])

def rate(k, n, rounds): return -math.log(1 - k / n) / rounds
table = []
for r in rows:
    n, rounds, w = r["runs"], r["rounds"], r["wrong"]
    m = meas[r["order"]]
    e = {s: rate(w[s], n, rounds) for s in ("whole", "2", "3", "4") if s in w}
    table.append(dict(order=r["order"], layers=m["layers"], spill=m["spill"], late=m["late"], mass_two=m["mass_two"], mass=m["mass"],
                      runs=n, **{f"w{s}": w[s] for s in e}, **{f"e{s}": v for s, v in e.items()},
                      r2=e["2"] / e["whole"], r3=e["3"] / e["whole"], r4=e["4"] / e["whole"],
                      x2=(e["2"] - e["whole"]), x3=(e["3"] - e["whole"])))
table.sort(key=lambda t: (t["spill"], t["late"]))
print("order      L  spill   late   2rmass  runs  whole   w4    w3    w2   |  w2/whole  w3/whole  w4/whole")
for t in table:
    print(f'{t["order"]:10} {t["layers"]} {t["spill"]:.4f} {t["late"]:.4f} {t["mass_two"]:.3f} {t["runs"]:5} {t["wwhole"]:5} {t["w4"]:5} {t["w3"]:5} {t["w2"]:5}  |  {t["r2"]:6.2f}  {t["r3"]:8.2f}  {t["r4"]:8.2f}')

def corr(sub, name):
    print(f"\n{name}: {len(sub)} circuits")
    for y, ylab in (("r2", "window-2 / whole"), ("r3", "window-3 / whole"), ("r4", "window-4 / whole"), ("e2", "window-2 rate"), ("e3", "window-3 rate"), ("ewhole", "whole rate")):
        line = f"  {ylab:18}"
        for x in ("spill", "late", "mass_two", "mass"):
            a = [t[x] for t in sub]; b = [t[y] for t in sub]
            rho = spearmanr(a, b).statistic; pr = pearsonr(a, b).statistic
            line += f"  {x}: rank {rho:+.2f} lin {pr:+.2f} |"
        print(line)
corr(table, "all")
corr([t for t in table if t["layers"] == 7], "7-layer only")
json.dump(table, open(sys.argv[1].replace(".json", "_table.json"), "w"), indent=1)
