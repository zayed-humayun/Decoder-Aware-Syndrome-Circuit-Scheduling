"""Error bars for: extra errors per round from a 2-round window  vs  amount of two-round error.  usage: boot2.py <win.json> <table.json> [old.json]"""
import json, sys
import numpy as np
from scipy.stats import spearmanr, pearsonr
raw = {r["order"]: r for r in json.load(open(sys.argv[1]))}
if len(sys.argv) > 3:
    for r in json.load(open(sys.argv[3])): raw[r["order"]] = r
table = json.load(open(sys.argv[2]))
rng = np.random.default_rng(11)
def draw(t, size):
    r = raw[t["order"]]; n, w = r["runs"], r["wrong"]
    if f"{size}_only" in w:                                   # paired counts known: resample the four outcomes together
        only, rev = w[f"{size}_only"], w[f"whole_not_{size}"]; both = w[str(size)] - only
        c = rng.multinomial(n, [both / n, only / n, rev / n, 1 - (both + only + rev) / n])
        a, b = c[0] + c[2], c[0] + c[1]
    else:                                                     # older rows: independent draws (wider than the truth)
        a, b = rng.binomial(n, w["whole"] / n), rng.binomial(n, w[str(size)] / n)
    a, b = max(a, 1), max(b, 1)
    return (-np.log(1 - b / n) + np.log(1 - a / n)) / r["rounds"]
for size in (2, 3):
    for x in ("mass_two", "spill", "mass"):
        xs = [t[x] for t in table]; sp, pe = [], []
        for _ in range(3000):
            ys = [draw(t, size) for t in table]
            sp.append(spearmanr(xs, ys).statistic); pe.append(pearsonr(xs, ys).statistic)
        a = np.percentile(sp, [2.5, 50, 97.5]); b = np.percentile(pe, [2.5, 50, 97.5])
        print(f"window {size} extra vs {x:9}: rank {a[1]:+.2f} ({a[0]:+.2f} to {a[2]:+.2f})   straight-line {b[1]:+.2f} ({b[0]:+.2f} to {b[2]:+.2f})   {len(table)} circuits")
# straight-line fit of the window-2 extra against the two-round amount, relative to IBM
ibm = next(t for t in table if t["order"] == "IBM")
x = np.array([t["mass_two"] / ibm["mass_two"] for t in table]); y = np.array([1e3 * t["x2"] for t in table])
k, c = np.polyfit(x, y, 1)
print(f"fit: extra per 1,000 rounds = {k:.1f} * (amount relative to IBM) {c:+.1f};  reaches zero at {-c / k:.2f} of IBM's amount;  IBM {1e3 * ibm['x2']:.1f}, worst {y.max():.1f}")
