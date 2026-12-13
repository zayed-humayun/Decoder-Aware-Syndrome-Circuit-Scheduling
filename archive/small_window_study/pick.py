"""Choose the test set: every 7-layer spill class at least twice, plus a spread of 8-layer orders."""
import json, collections
from spill_lib import NAMED, deterministic
rows = json.load(open("pool.json"))
named = {r["label"]: r for r in rows if r["label"] in NAMED}
cls7 = collections.defaultdict(list)
for r in rows:
    if r["layers"] == 7 and r["label"] not in NAMED:
        cls7[(round(r["spill"], 4), round(r["late"], 4))].append(r)
want7 = {(0.5488, 0.2744): 1, (0.5588, 0.2758): 2, (0.5588, 0.283): 1, (0.5683, 0.2841): 2, (0.6016, 0.3008): 1,
         (0.6193, 0.3096): 2, (0.6613, 0.3218): 2, (0.6613, 0.3395): 2, (0.7034, 0.3517): 1}
picked = []
for key, n in want7.items():
    pool = cls7[key]
    # prefer different rest positions from each other
    seen = set(); got = 0
    for r in pool:
        rest = (r["sx"].index(None), r["sz"].index(None))
        if rest in seen: continue
        seen.add(rest); picked.append(r); got += 1
        if got == n: break
    assert got == n, key
r8 = sorted((r for r in rows if r["layers"] == 8 and r["label"] not in NAMED), key=lambda r: r["mass_two"])
def first(cond):
    for r in r8:
        if cond(r) and r not in picked: return r
picked.append(r8[0])                                                    # least two-round mass among 8-layer
picked.append(first(lambda r: r["two_round_faults"] == 2592))          # fewest two-round faults
picked.append(first(lambda r: abs(r["spill"] - 0.5869) < 5e-4))
picked.append(first(lambda r: abs(r["spill"] - 0.6617) < 5e-4))
picked.append(first(lambda r: abs(r["spill"] - 0.7461) < 5e-4))
out = {}
for r in list(named.values()) + picked:
    ok = deterministic("bb72", tuple(r["sx"]), tuple(r["sz"])) and deterministic("bb144", tuple(r["sx"]), tuple(r["sz"]))
    assert ok, r["label"]
    out[r["label"]] = r
json.dump(out, open("testset.json", "w"), indent=0)
for k, r in out.items():
    print(k.ljust(10), r["layers"], "spill %.4f late %.4f two-round mass %.3f" % (r["spill"], r["late"], r["mass_two"]), r["sx"], r["sz"])
print(len(out), "circuits, all checked with Stim on bb72 and bb144")
