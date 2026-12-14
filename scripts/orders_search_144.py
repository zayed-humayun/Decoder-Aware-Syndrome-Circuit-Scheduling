"""Look for a better gate order on the 144-qubit code, then test the best ones with the chip decoder.

On the 144-qubit code the order with the smaller puzzle (the time-limit study) decodes faster but is easier to fool than IBM's,
and it fails more often. This search looks next to it for an order that keeps the smaller puzzle and is as hard to
fool as IBM's.

    screen sizes             every order one layer-step away from the smaller-puzzle order and from the order repaired
                             on the 72-qubit code (all checks of a type alike, common layout, valid circuits only), and
                             the references: size of the decoding puzzle (connections, 4 rounds, X and Z averaged)
    screen fooling KEYS N    how small a set of faults fools the decoder: BP+OSD on N random logical combinations per
                             experiment (das.distance.circuit_distance_bound, 4 rounds, seed 0), and the share of tries
                             that find a set of 12 faults or fewer (rarer is better). KEYS: comma-separated, as in the file
    run ...                  the chip-decoder simulation of scripts/time_limits.py for the orders found, same settings
                             (`--folder link_seed1 --seed 1` for a second batch). Example:
                             run --orders "searched 3" --layout native --idle 1 --shots 10000
    report                   results/orders_search_144.md

Prices on the simulated RISC-V chip come from scripts/stage_prices.py (command lines in the report).
Results: results/orders_search_144/ (screen.json, link/, link_seed1/, pricing/).
"""
import argparse
import json
import math
import multiprocessing as mp
import os
import sys
import time

import numpy as np

ROOT = os.environ.get("DAS_ROOT") or os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.join(ROOT, "scripts"))
from das import DecodingPuzzle, NoiseModel, get_code, memory_circuit, published_round, uniform_round  # noqa: E402

OUT = os.path.join(ROOT, "results", "orders_search_144")
SCREEN = os.path.join(OUT, "screen.json")
REPORT = os.path.join(ROOT, "results", "orders_search_144.md")
CODE = "bb144"
ROUNDS = 4
CHIP = "spacemit_a100"

# The orders taken further (text: X checks / Z checks, one digit per CNOT layer, "-" = the checks rest).
FOUND = {
    "searched 1": ("common", "40-1523", "0524-31"),
    "searched 2": ("common", "30-1425", "2514-30"),
    "searched 3": ("native", "-514230", "305142-"),
    "searched 4": ("native", "-251403", "031425-"),  # gives the same puzzle as searched 3 (see the report)
}


def order(text: str) -> tuple:
    return tuple(None if ch == "-" else int(ch) for ch in text)


def text_of(layers) -> str:
    return "".join("-" if d is None else str(d) for d in layers)


def key_of(sx, sz, layout: str = "common") -> str:
    return f"{layout}:{text_of(sx)}/{text_of(sz)}"


def load_screen() -> dict:
    if not os.path.exists(SCREEN):
        return {}
    with open(SCREEN) as handle:
        return json.load(handle)


def save_screen(data: dict) -> None:
    os.makedirs(OUT, exist_ok=True)
    with open(SCREEN + ".tmp", "w") as handle:
        json.dump(data, handle, indent=1)
    os.replace(SCREEN + ".tmp", SCREEN)


# --------------------------------------------------------------------------
# screen
# --------------------------------------------------------------------------
def puzzle(sx, sz, basis: str, layout: str = "common") -> DecodingPuzzle:
    code = get_code(CODE)
    spec = uniform_round(code, sx, sz) if layout == "common" else published_round(code, sx, sz)
    return DecodingPuzzle.from_circuit(memory_circuit(code, spec, ROUNDS, NoiseModel.uniform(0.003), basis), code)


def size_job(item):
    sx, sz, layout = item
    try:
        size = sum(int(puzzle(sx, sz, b, layout).check_matrix().nnz) for b in "XZ") / 2
        return key_of(sx, sz, layout), {"sx": list(sx), "sz": list(sz), "layout": layout, "layers": len(sx), "connections": size}
    except Exception as error:  # an order the circuit builder refuses
        return key_of(sx, sz, layout), {"sx": list(sx), "sz": list(sz), "layout": layout, "error": str(error)[:200]}


def candidates() -> dict:
    from das.orders import shared_qubit_directions
    from orders_search import commutes, layer_moves, layers_of, state_of
    from time_limits import ORDERS
    shared = shared_qubit_directions(get_code(CODE))
    starts = {"smaller puzzle": ORDERS["smaller puzzle"][CODE], "repaired on bb72": ORDERS["repaired"][CODE]}
    out = {}
    for name, (sx, sz) in starts.items():
        sx, sz = layers_of(state_of(sx, sz))
        out[(tuple(sx), tuple(sz))] = f"start: {name}"
        for state, what in layer_moves(sx, sz):
            if commutes(state, shared) and layers_of(state) is not None:
                out.setdefault(layers_of(state), f"{name}: {what}")
    return out


def screen(args) -> None:
    data = load_screen()
    if args.step == "sizes":
        from time_limits import ORDERS
        found = candidates()
        items = [(sx, sz, "common") for (sx, sz) in found] + [(*ORDERS["published"][CODE], "native"), (*ORDERS["published"][CODE], "common"),
                                                              (*ORDERS["smaller puzzle"][CODE], "native")]
        items += [(order(sx), order(sz), layout) for layout, sx, sz in FOUND.values() if layout == "native"]
        items = [item for item in items if key_of(*item) not in data]
        print(f"{len(found)} candidates, {len(items)} to size", flush=True)
        with mp.get_context("fork").Pool(args.workers) as pool:
            for key, entry in pool.imap_unordered(size_job, items, chunksize=2):
                entry["how"] = found.get((tuple(entry["sx"]), tuple(entry["sz"])), "reference") if entry["layout"] == "common" else "reference"
                data[key] = entry
        save_screen(data)
    else:
        from das.distance import circuit_distance_bound
        keys, trials = args.keys.split(","), args.trials
        for key in keys:
            entry = data[key]
            if f"fooling_{trials}" in entry:
                continue
            start = time.time()
            result = {"trials": trials, "rounds": ROUNDS}
            for basis in "XZ":
                result[basis] = circuit_distance_bound(puzzle(tuple(entry["sx"]), tuple(entry["sz"]), basis, entry["layout"]),
                                                       trials=trials, workers=args.workers, seed=0)
            result["bound"] = min(result[b]["bound"] for b in "XZ")
            result["share_le12"] = sum(sum(c for w, c in result[b]["found"].items() if int(w) <= 12) for b in "XZ") / (2 * trials)
            entry[f"fooling_{trials}"] = result
            save_screen(data)
            print(f"{key}: fooled by {result['bound']} faults (X {result['X']['bound']}, Z {result['Z']['bound']}), "
                  f"tries finding 12 or fewer {100 * result['share_le12']:.1f}%  [{time.time() - start:.0f} s]", flush=True)


# --------------------------------------------------------------------------
# run (scripts/time_limits.py with the orders found)
# --------------------------------------------------------------------------
def run(argv: list) -> None:
    import time_limits as link
    parser = argparse.ArgumentParser(add_help=False)
    parser.add_argument("--folder", default="link")
    known, rest = parser.parse_known_args(argv)
    link.OUT = os.path.join(OUT, known.folder)
    for name, (_, sx, sz) in FOUND.items():
        link.ORDERS[name] = {CODE: (order(sx), order(sz))}
    sys.argv = ["time_limits.py", "run", "--code", CODE, *rest]
    link.main()


# --------------------------------------------------------------------------
# report
# --------------------------------------------------------------------------
def report(args) -> None:
    import time_limits_report as nine
    prices = nine.load_prices()["puzzles"]
    rng = np.random.default_rng(11)

    def stored_prices(name):
        return tuple(prices[f"{CODE}|{name}|{b}"]["chips"][CHIP]["cycles_per_unit"] for b in "XZ")

    def new_prices(name):
        tag = name.replace(" ", "-")
        out = []
        for b in "XZ":
            with open(os.path.join(OUT, "pricing", f"{tag}_{b}", "stage_costs.json")) as handle:
                out.append(json.load(handle)["stage_costs"][CHIP]["cycles_per_unit"])
        return tuple(out)

    def times(path, c):
        """Decode time (µs, SpacemiT A100 at 2.1 GHz, the chip decoder as built: 'mixed' table, 7 retries side by side)
        and right-or-wrong of every run; None if the runs are not there."""
        if not os.path.exists(path):
            return None
        with np.load(path) as data:
            record = {k: data[k] for k in data.files}
        stuck = nine.stuck_outcomes(record, "mixed", 7)
        cycles, right = nine.run_cycles(record, c, stuck)
        return cycles / 2100.0, right, float(record["passes"].mean())

    def deadline(us, right, target):
        """Shortest time limit at which at most `target` of the runs are late or wrong (inf if none)."""
        need = math.ceil(len(us) * (1 - target))
        good = np.sort(us[right])
        return float(good[need - 1]) if need <= len(good) else math.inf

    def ibm(p, idle, folder):
        name = f"{CODE}_native_published_p{p:g}_w{idle:g}.npz"
        path = os.path.join(OUT, folder, name) if folder != "time_limits" else os.path.join(ROOT, "results", "time_limits", name)
        return times(path, stored_prices("published"))

    def found(name, p, idle, folder):
        layout = FOUND[name][0]
        return times(os.path.join(OUT, folder, f"{CODE}_{layout}_{name.replace(' ', '-')}_p{p:g}_w{idle:g}.npz"), new_prices(name))

    def joined(*runs):
        return tuple(np.concatenate([r[i] for r in runs]) for i in range(2)) + (float(np.mean([r[2] for r in runs])),)

    def fails(r):
        return int((~r[1]).sum())

    def ratio_text(a, b):
        r = nine.ratio_interval(fails(b), len(b[0]), fails(a), len(a[0]), 1.96)
        return "-" if r is None else f"{r[0]:.2f} ({r[1]:.2f} to {r[2]:.2f})"

    def boot(a, b, what):
        """b's number divided by a's, with a 95% range from 400 resamples of each set of runs; None when the limit is
        not reached in more than 1% of the resamples (the failures without a limit are close to the target)."""
        def value(r):
            return r[0].mean() if what == "mean" else deadline(r[0], r[1], what)
        point = value(b) / value(a)
        pairs = []
        for _ in range(400):
            ia, ib = rng.integers(0, len(a[0]), len(a[0])), rng.integers(0, len(b[0]), len(b[0]))
            pairs.append((value((b[0][ib], b[1][ib])), value((a[0][ia], a[1][ia]))))
        pairs = np.array(pairs)
        finite = np.isfinite(pairs).all(axis=1)
        if not np.isfinite(point) or finite.mean() < 0.99:
            return None
        draws = pairs[finite, 0] / pairs[finite, 1]
        return point, np.percentile(draws, 2.5), np.percentile(draws, 97.5)

    def boot_text(r):
        return "- (too close to the failures without a limit)" if r is None else f"{r[0]:.2f} ({r[1]:.2f} to {r[2]:.2f})"

    data = load_screen()
    lines = ["# A better gate order for the 144-qubit code", "",
             "Made by `scripts/orders_search_144.py report`. Error rate 0.003, the chip decoder as built (first run of up to 100 passes, then",
             "the 'mixed' table of 100 retries, 7 side by side), decode times on the SpacemiT A100 (1024-bit vectors, 2.1 GHz) from",
             "each order's own prices (`scripts/stage_prices.py`). A *failure* is a wrong or missing answer. *Fooled by N faults*: the",
             "smallest set of faults found that the decoder cannot tell from no error (an upper bound, 4 rounds).", ""]

    # --- the screen -------------------------------------------------------------------------------------------------
    origin = lambda v: v.get("how", "").split(":")[0]  # noqa: E731
    near = {k: v for k, v in data.items() if origin(v) in ("smaller puzzle", "repaired on bb72")}  # one step from a start
    fewest = min(e["connections"] for e in near.values())
    small = {k: v for k, v in near.items() if v["connections"] == fewest}
    tested = {k: v for k, v in data.items() if (k in small or origin(v) == "start") and "fooling_600" in v}

    def rests(v):
        ends = v["sx"].index(None) in (0, len(v["sx"]) - 1) and v["sz"].index(None) in (0, len(v["sz"]) - 1)
        return "ends only" if ends else "mid-round"

    by_share = sorted(tested.items(), key=lambda kv: (kv[1]["fooling_600"]["share_le12"], -kv[1]["fooling_600"]["bound"]))
    ends_only = [kv for kv in by_share if rests(kv[1]) == "ends only"]

    # --- the runs ---------------------------------------------------------------------------------------------------
    p, w1, w01, p4 = 0.003, 1.0, 0.1, 0.004
    base = ibm(p, w1, "time_limits")
    first = [("IBM (published)", "native", base, stored_prices("published")),
             ("smaller puzzle (the time-limit study)", "native", times(os.path.join(ROOT, "results", "time_limits", f"{CODE}_native_smaller-puzzle_p0.003_w1.npz"),
                                                        stored_prices("smaller puzzle")), None),
             ("repaired on bb72 (the time-limit study)", "common", times(os.path.join(ROOT, "results", "time_limits", f"{CODE}_common_repaired_p0.003_w1.npz"),
                                                           stored_prices("repaired")), None)]
    first += [(f"{name} ({FOUND[name][1]}/{FOUND[name][2]})", FOUND[name][0], found(name, p, w1, "link"), None) for name in FOUND]
    first = [row for row in first if row[2] is not None]
    new0, new1, ibm1 = found("searched 3", p, w1, "link"), found("searched 3", p, w1, "link_seed1"), ibm(p, w1, "link_seed1")
    pooled = (joined(base, ibm1), joined(new0, new1)) if new1 is not None and ibm1 is not None else None
    weak = (ibm(p, w01, "time_limits"), found("searched 3", p, w01, "link"))
    high = (ibm(p4, w1, "time_limits"), found("searched 3", p4, w1, "link"))

    best = FOUND["searched 3"]
    ibm_size = data["native:-143502/350124-"]["connections"]
    lines += ["## In short", ""]
    lines.append(f"- **Searched:** {len(near)} orders one layer-step away from two starting orders (the smaller-puzzle order and the order "
                 f"repaired on the 72-qubit code). {len(small)} of them keep the smaller puzzle ({fewest:,.0f} connections against IBM's "
                 f"{ibm_size:,.0f}, {100 * (1 - fewest / ibm_size):.1f}% fewer); they and the two starting orders were tested for how easily "
                 "they are fooled.")
    lines.append(f"- **Found:** `{best[1]}/{best[2]}`, one step from the smaller-puzzle order. Its checks rest only at the ends of the round, "
                 f"as in IBM's order, so it runs in IBM's 8-step layout. The runner-up of that kind, `{FOUND['searched 4'][1]}/{FOUND['searched 4'][2]}`, "
                 "is very likely a mirror image of it (same puzzle size and loop counts, and the same numbers of stuck runs and failures), "
                 "so it is not counted as a second result.")
    if pooled:
        a, b = pooled
        mean = boot(a, b, "mean")
        d5 = boot(a, b, 0.05)
        lines.append(f"- **As accurate as IBM's:** over two batches of 20,000 runs each, IBM's order fails on {fails(a)} of {len(a[0]):,}, the new "
                     f"one on {fails(b)} (ratio {ratio_text(a, b)}: cannot tell apart).")
        lines.append(f"- **Faster:** mean decode {a[0].mean() / 1000:.2f} ms against {b[0].mean() / 1000:.2f} ms "
                     f"({100 * (1 - mean[0]):.0f}% faster, 95% range {100 * (1 - mean[2]):.0f}% to {100 * (1 - mean[1]):.0f}%); the time limit "
                     f"that keeps failures at 5% is {100 * (1 - d5[0]):.0f}% shorter ({deadline(*a[:2], 0.05) / 1000:.2f} ms against "
                     f"{deadline(*b[:2], 0.05) / 1000:.2f} ms). Each pass is a little cheaper (smaller puzzle) and the first run needs fewer passes.")
    if high[0] is not None and high[1] is not None:
        a, b = high
        lines.append(f"- **At error rate 0.004 it fails less often than IBM's:** {100 * fails(b) / len(b[0]):.2f}% of {len(b[0]):,} runs against "
                     f"{100 * fails(a) / len(a[0]):.2f}% of {len(a[0]):,} (ratio {ratio_text(a, b)}), and decodes "
                     f"{100 * (1 - boot(a, b, 'mean')[0]):.0f}% faster on average.")
    mid = [found(name, p, w1, "link") for name in ("searched 1", "searched 2")]
    if all(r is not None for r in mid):
        lines.append(f"- **Orders that rest in the middle of the round lose:** the two best of those on the fooling test fail on "
                     f"{fails(mid[0])} and {fails(mid[1])} of 20,000 runs against IBM's {fails(base)}, because a resting check qubit "
                     "collects waiting errors.")
    fool = {k: data[k].get("fooling_6000") for k in ("native:-143502/350124-", f"native:{best[1]}/{best[2]}")}
    if all(fool.values()):
        low = {k: sum(v[b]["found"].get(str(w), 0) for b in "XZ" for w in (10, 11)) for k, v in fool.items()}
        lines.append(f"- **Fooling, closer look (6,000 tries per experiment):** both are fooled by {fool['native:-143502/350124-']['bound']} faults "
                     f"at the least; the new order turns up a set of 10 or 11 faults more often ({low[f'native:{best[1]}/{best[2]}']} against "
                     f"{low['native:-143502/350124-']} of 12,000 tries), so at lower error rates than tested here it may fall behind.")
    lines.append("")

    lines += ["## 1. The screen", "",
              "Each candidate changes one CNOT layer of the X checks and one of the Z checks (a move or a swap of layers) and keeps",
              "every check of a type alike, so the decoder's pattern is kept. All were built in the common layout (CNOT layers, then",
              "one measure step), which allows a rest anywhere. *Tries finding 12 or fewer*: share of 1,200 tries (600 per experiment)",
              "that found a fooling set of 12 faults or fewer.", "",
              "| order (X / Z) | from | checks rest | fooled by | tries finding 12 or fewer | connections |", "|---|---|---|---:|---:|---:|"]
    refs = [("native:-143502/350124-", "IBM (published), its own layout"), ("common:-143502/350124-", "IBM (published), common layout"),
            ("native:-051423/051423-", "smaller puzzle (the time-limit study)")]
    for key, label in refs:
        v = data[key]
        f = v.get("fooling_600")
        if f:
            lines.append(f"| `{text_of(v['sx'])}/{text_of(v['sz'])}` | {label} | ends only | {f['bound']} | {100 * f['share_le12']:.1f}% | {v['connections']:,.0f} |")
    shown = by_share[:8] + [kv for kv in ends_only if kv not in by_share[:8]][:2]
    for key, v in shown:
        f = v["fooling_600"]
        lines.append(f"| `{text_of(v['sx'])}/{text_of(v['sz'])}` | {v['how'].split(':')[0]} | {rests(v)} | {f['bound']} | {100 * f['share_le12']:.1f}% | {v['connections']:,.0f} |")
    lines += ["", f"Shown: the 8 best of the {len(tested)} tested, then the next that rest only at the ends. Taken further: the two best that rest mid-round "
              f"(`{FOUND['searched 1'][1]}/{FOUND['searched 1'][2]}`, `{FOUND['searched 2'][1]}/{FOUND['searched 2'][2]}`) and the two best "
              "that rest only at the ends, run in IBM's own layout.", ""]

    lines += ["## 2. The chip decoder, first batch", "",
              "20,000 runs each (10,000 per experiment), waiting errors at full strength, seed 0 (the runs of the time-limit study for the first three).", "",
              "| order | layout | failures | against IBM | first-run passes | mean decode | limit for 5% | limit for 1% |",
              "|---|---|---:|---:|---:|---:|---:|---:|"]
    for label, layout, r, _ in first:
        lines.append(f"| {label} | {layout} | {fails(r)} | {ratio_text(base, r)} | {r[2]:.1f} | {r[0].mean() / 1000:.2f} ms | "
                     f"{deadline(r[0], r[1], 0.05) / 1000:.2f} ms | {deadline(r[0], r[1], 0.01) / 1000:.2f} ms |")
    lines += ["", "*Limit for 5%*: the shortest time limit at which at most 5% of runs are late or wrong.", ""]

    lines += ["## 3. Checks on the best order", "",
              "IBM's order against `" + best[1] + "/" + best[2] + "`. Ranges: 95%, failures from the usual interval on the ratio, times from",
              "400 resamples of the runs.", "",
              "| test | runs (each) | IBM fails | new fails | ratio | mean decode, new / IBM | limit for 5%, new / IBM |",
              "|---|---:|---:|---:|---:|---:|---:|"]
    tests = [("first batch (seed 0)", base, new0), ("second batch (seed 1)", ibm1, new1)]
    if pooled:
        tests.append(("both batches", *pooled))
    tests += [("weak waiting errors (x0.1)", *weak), ("error rate 0.004", *high)]
    for label, a, b in tests:
        if a is None or b is None:
            continue
        runs = f"{len(a[0]):,}" if len(a[0]) == len(b[0]) else f"{len(a[0]):,} / {len(b[0]):,}"
        lines.append(f"| {label} | {runs} | {fails(a)} | {fails(b)} | {ratio_text(a, b)} | {boot_text(boot(a, b, 'mean'))} | "
                     f"{boot_text(boot(a, b, 0.05))} |")
    lines += ["", "The runs at error rate 0.004 and with weak waiting errors for IBM's order are those of the time-limit study (same seed; 4,000 runs",
              "at 0.004). At 0.004 both orders fail on 4% to 5% of runs even without a time limit, so no limit for 5% is given.", ""]

    if all(fool.values()):
        lines += ["### Fooling, closer look", "", "6,000 tries per experiment (12,000 in all), 4 rounds, seed 0. Sets found, by number of faults:", "",
                  "| order | fooled by | 10 | 11 | 12 | tries finding 12 or fewer |", "|---|---:|---:|---:|---:|---:|"]
        for key, label in (("native:-143502/350124-", "IBM (published)"), (f"native:{best[1]}/{best[2]}", f"`{best[1]}/{best[2]}`")):
            f = fool[key]
            count = lambda w: sum(f[b]["found"].get(str(w), 0) for b in "XZ")  # noqa: E731
            lines.append(f"| {label} | {f['bound']} | {count(10)} | {count(11)} | {count(12)} | {100 * f['share_le12']:.1f}% |")
        lines.append("")

    lines += ["## 4. Price per pass on the chip", "",
              "From Spike logs of each order's own puzzle (`scripts/stage_prices.py`), SpacemiT A100, X experiment. Every exported",
              "puzzle was checked bit for bit against the Python reference in QEMU (0 mismatches).", "",
              "| order | first-run pass | pass of a batch of retries |", "|---|---:|---:|"]
    per_pass = lambda e: f"{e['cycles_first_pass'] / (1000 * e['clock_ghz']):.1f} µs | {e['cycles_batch_pass'] / (1000 * e['clock_ghz']):.1f} µs"  # noqa: E731
    lines.append(f"| IBM (published) | {per_pass(prices[f'{CODE}|published|X']['chips'][CHIP])} |")
    for name, (layout, sx, sz) in FOUND.items():
        path = os.path.join(OUT, "pricing", f"{name.replace(' ', '-')}_X", "stage_costs.json")
        if os.path.exists(path):
            with open(path) as handle:
                lines.append(f"| {name} (`{sx}/{sz}`) | {per_pass(json.load(handle)['stage_costs'][CHIP])} |")
    lines += ["", "Command line, e.g.: `python scripts/stage_prices.py --code bb144 --sx=-514230 --sz=305142- --layout native --p 0.003 --w 1 "
              "--bits 1024 --workers 1 --basis X --out results/orders_search_144/pricing/searched-3_X`", ""]

    lines += ["## Limits", "",
              "- One code (144 qubits), one error rate for the main test, the chip decoder as built; the rescue stage of the rescue study was not run on the new order.",
              "- The new order is as accurate as IBM's within the measurement (two batches); a difference of up to about a third either way cannot be ruled out.",
              "- The search was small: one layer-step around two starting orders, all checks of a type alike. Fooling numbers are upper bounds.",
              "- At lower error rates the larger number of 10- and 11-fault fooling sets may make the new order fail more often than IBM's; not measured.",
              "- Times are from the simulated chip (Spike prices), not a real board.", ""]
    with open(REPORT, "w") as handle:
        handle.write("\n".join(lines))
    print("\n".join(lines))


def main() -> None:
    if len(sys.argv) > 1 and sys.argv[1] == "run":
        run(sys.argv[2:])
        return
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = parser.add_subparsers(dest="command", required=True)
    s = sub.add_parser("screen")
    s.add_argument("step", choices=["sizes", "fooling"])
    s.add_argument("keys", nargs="?", default="")
    s.add_argument("trials", nargs="?", type=int, default=600)
    s.add_argument("--workers", type=int, default=4)
    sub.add_parser("run", help="scripts/time_limits.py run, with the orders found (and --folder)")
    sub.add_parser("report")
    args = parser.parse_args()
    {"screen": screen, "report": report}[args.command](args)


if __name__ == "__main__":
    main()
