"""Which gate order fails least when the chip decoder has only so much time?

One decode = one whole memory experiment. The decoder is stopped when its time budget is used up. A run fails if
it is late (no fitting answer written by then; a run the decoder never solves is late at every budget) or wrong
(the answer flips a logical qubit). Every run's decode time comes from what the decoder did in that run
(scripts/time_limits.py) and the cycles of each stage for that gate order's own puzzle (results/time_limits/prices.json).
The times are estimates from instruction logs, not measurements on a board.

    prices      collect the stage prices of the twelve puzzles (scripts/stage_prices.py) into results/time_limits/prices.json
    structure   prove that one price list per (code, gate order, experiment) is enough, and that the IBM layout
                and the common layout are the same puzzle when waiting costs nothing
    report      results/time_limits.md and results/time_limits/link.json
"""
import argparse
import hashlib
import json
import math
import os
import sys

import numpy as np

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import time_limits as link  # noqa: E402
from time_limits import OUT, ROOT, SETTINGS, UNUSABLE  # noqa: E402

import retries_riscv  # noqa: E402
from das.retry import batched_pick  # noqa: E402
from das.scoring import wilson_interval  # noqa: E402

P = 0.003
IDLES = (1.0, 0.1, 0.0)  # waiting (idle) error rate as a multiple of p
IDLE_WORDS = {1.0: "waiting errors at full strength", 0.1: "waiting errors at one tenth", 0.0: "no waiting errors"}
ORDER_NAMES = ("published", "smaller puzzle", "repaired")
CODES = ("bb72", "bb144")
CODE_WORDS = {"bb72": "72-qubit code", "bb144": "144-qubit code"}
# "as run": every order in the layout it would be run in. The repaired order rests in the middle of the round,
# which IBM's 8-step round cannot express, so it exists in the common layout only.
ARMS = {
    "as run": {"published": "native", "smaller puzzle": "native", "repaired": "common"},
    "same layout": {"published": "common", "smaller puzzle": "common", "repaired": "common"},
}
CHIPS = ("spacemit_a100", "spacemit_x60")  # the first one is the main table
TABLE = {"bb72": "one", "bb144": "mixed"}  # retry table, fixed for all orders: 50 one-fault retries / 100 retries of 1 to 10 faults
OTHER_TABLE = {"one": "mixed", "mixed": "one"}
# Time budgets in microseconds per decode, fixed before looking at the orders' results: "tight" is about a quarter
# of the time the published order's full first run (100 passes) takes, "roomy" two to three times that time.
ANCHORS = {
    "spacemit_a100": {"bb72": (500.0, 5000.0), "bb144": (1000.0, 10000.0)},
    "spacemit_x60": {"bb72": (500.0, 5000.0), "bb144": (2500.0, 25000.0)},
}
BUDGET_NAMES = ("tight", "roomy", "no limit")
Z95 = 1.96
Z_VERDICT = 3.34  # two-sided 5% shared over 60 comparisons
LEVEL = (0.87, 1.15)  # "level": the whole interval of the ratio lies in here
FEWEST = 20  # under this many failures on either side: cannot tell
PRICE_DOUBT = 0.04  # the price of a pass is trusted to 4%: verdicts are recomputed with the other order's times 4% up and down
SHORT_FIRST_RUNS = (25,)  # robustness: the same decoder with a shorter first run
GRID_US_PER_ROUND = np.geomspace(10.0, 10000.0, 61)


def load_prices() -> dict:
    with open(os.path.join(OUT, "prices.json")) as handle:
        return json.load(handle)


# --------------------------------------------------------------------------
# from a record to decode times
# --------------------------------------------------------------------------
def stuck_outcomes(record: dict, key: str, blocks: int) -> dict:
    """For every stuck run, with the table's retries `blocks` at a time: batches run, their passes, did one fit, was it wrong."""
    rows = len(record["stuck_at"])
    out = {"batches": np.zeros(rows), "batch_passes": np.zeros(rows), "found": np.zeros(rows, dtype=bool), "wrong": np.zeros(rows, dtype=bool)}
    for row in range(rows):
        row_passes = record[f"{key}_passes"][row]
        usable = np.flatnonzero(row_passes != UNUSABLE)
        winner, spent = batched_pick(row_passes[usable].astype(np.int64), record[f"{key}_fits"][row][usable], blocks, SETTINGS.trial_passes)
        out["batches"][row], out["batch_passes"][row] = len(spent), sum(spent)
        if winner is not None:
            out["found"][row], out["wrong"][row] = True, record[f"{key}_wrong"][row, usable[winner]]
    return out


def run_cycles(record: dict, c_by_basis: tuple, stuck: dict) -> tuple[np.ndarray, np.ndarray]:
    """(cycles until the decoder stops, the answer is right) for every run.

    c_by_basis: cycles per unit of each stage for the X and for the Z experiment. The stages are added exactly as
    scripts/retries_riscv.py decode_cycles adds them (a BP run of n passes makes n + 1 sweeps over the detectors)."""
    passes = record["passes"].astype(np.float64)
    basis = record["basis"]
    get = lambda name: np.where(basis == 0, c_by_basis[0][name], c_by_basis[1][name])  # noqa: E731
    cycles = get("first_setup") + get("first_guess") + (passes + 1) * get("first_check") + passes * get("first_fault")
    right = record["fits"] & ~record["bp_wrong"]
    at = record["stuck_at"]
    pick = lambda name: get(name)[at]  # noqa: E731
    cycles[at] += (pick("rank") + pick("spread") + stuck["batches"] * (pick("batch_setup") + pick("batch_check"))
                   + stuck["batch_passes"] * (pick("batch_check") + pick("batch_fault")) + stuck["found"] * pick("finish"))
    right[at] = stuck["found"] & ~stuck["wrong"]
    return cycles, right


class Runs:
    """The records on disk, and the decode times they give."""

    def __init__(self, prices: dict):
        self.prices = prices
        self.records: dict = {}
        self.stuck: dict = {}

    def name(self, code: str, layout: str, order: str, idle: float, first_passes: int = SETTINGS.first_passes) -> str:
        if idle == 0 and layout == "native":
            layout = "common"  # the same puzzle when waiting costs nothing (checked by `structure`)
        return link.condition_name(code, layout, order, P, idle, first_passes)

    def record(self, name: str):
        if name not in self.records:
            self.records[name] = link.load(name) if os.path.exists(link.path_of(name + ".npz")) else None
        return self.records[name]

    def chip_entry(self, code: str, order: str, basis: str, chip: str) -> dict:
        return self.prices["puzzles"][f"{code}|{order}|{basis}"]["chips"][chip]

    def stuck_of(self, name: str, record: dict, key: str, blocks: int) -> dict:
        tag = (name, key, blocks)
        if tag not in self.stuck:
            self.stuck[tag] = stuck_outcomes(record, key, blocks)
        return self.stuck[tag]

    def times(self, name: str, code: str, order: str, chip: str, key: str | None = None, priced_as: str | None = None,
              record: dict | None = None) -> tuple[np.ndarray, np.ndarray]:
        """(microseconds until the decoder stops, the answer is right) for every run of a record.

        priced_as: use another order's prices (to separate "fewer passes" from "a cheaper pass")."""
        if record is None:
            record = self.record(name)[0]
        entries = [self.chip_entry(code, priced_as or order, basis, chip) for basis in "XZ"]
        blocks = entries[0]["blocks"]
        assert entries[1]["blocks"] == blocks
        cycles, right = run_cycles(record, tuple(e["cycles_per_unit"] for e in entries), self.stuck_of(name, record, key or TABLE[code], blocks))
        return cycles / (entries[0]["clock_ghz"] * 1000.0), right


def failures(us: np.ndarray, right: np.ndarray, budget: float, pick: np.ndarray | None = None) -> int:
    """Runs that are late or wrong when the decoder is stopped after `budget` microseconds."""
    good = right & (us <= budget)
    return int(len(us) - good.sum()) if pick is None else int(pick.sum() - (good & pick).sum())


def ratio_interval(fails_a: int, runs_a: int, fails_b: int, runs_b: int, z: float) -> tuple[float, float, float] | None:
    """Failure rate of a divided by that of b, with its interval (normal approximation on the logarithm)."""
    if min(fails_a, fails_b) < 1:
        return None
    ratio = (fails_a / runs_a) / (fails_b / runs_b)
    spread = z * math.sqrt(max(0.0, 1 / fails_a - 1 / runs_a + 1 / fails_b - 1 / runs_b))
    return ratio, ratio * math.exp(-spread), ratio * math.exp(spread)


def verdict(fails_a: int, runs_a: int, fails_b: int, runs_b: int) -> str:
    """Does a fail less often than b? Words: fewer, more, level, cannot tell."""
    if min(fails_a, fails_b) < FEWEST:
        return "cannot tell"
    _, low, high = ratio_interval(fails_a, runs_a, fails_b, runs_b, Z_VERDICT)
    if high < 1:
        return "fewer"
    if low > 1:
        return "more"
    if low >= LEVEL[0] and high <= LEVEL[1]:
        return "level"
    return "cannot tell"


def budgets_of(chip: str, code: str) -> dict:
    tight, roomy = ANCHORS[chip][code]
    return {"tight": tight, "roomy": roomy, "no limit": math.inf}


def summary(us: np.ndarray, right: np.ndarray, record: dict, budgets: dict) -> dict:
    runs = len(us)
    is_x = record["basis"] == 0
    out = {"runs": runs, "runs_X": int(is_x.sum()), "passes_per_run": float(record["passes"].mean()), "stuck_share": float((~record["fits"]).mean()),
           "mean_us": float(us.mean()), "median_us": float(np.median(us)), "p99_us": float(np.percentile(us, 99)), "slowest_us": float(us.max()),
           "budgets": {}}
    for label, budget in budgets.items():
        fails = failures(us, right, budget)
        late = int((us > budget).sum())
        low, high = wilson_interval(fails, runs)
        out["budgets"][label] = {"microseconds": None if math.isinf(budget) else budget, "fail": fails, "late": late, "wrong_in_time": fails - late,
                                 "fail_X": failures(us, right, budget, is_x), "fail_Z": failures(us, right, budget, ~is_x),
                                 "share": fails / runs, "interval": [low, high]}
    return out


def against(mine: dict, base: dict) -> dict:
    """An order against the published order, budget by budget."""
    out = {}
    for label in mine["budgets"]:
        a, b = mine["budgets"][label], base["budgets"][label]
        entry = {"verdict": verdict(a["fail"], mine["runs"], b["fail"], base["runs"])}
        for name, z in (("ratio95", Z95), ("ratio_verdict", Z_VERDICT)):
            found = ratio_interval(a["fail"], mine["runs"], b["fail"], base["runs"], z)
            entry[name] = None if found is None else [round(v, 4) for v in found]
        for basis in "XZ":
            found = ratio_interval(a[f"fail_{basis}"], mine[f"runs_{basis}"] if basis == "X" else mine["runs"] - mine["runs_X"],
                                   b[f"fail_{basis}"], base["runs_X"] if basis == "X" else base["runs"] - base["runs_X"], Z95)
            entry[f"ratio_{basis}"] = None if found is None else round(found[0], 4)
        out[label] = entry
    return out


def curve(us: np.ndarray, right: np.ndarray, rounds: int) -> list:
    """Share of runs late or wrong at each budget of the grid (microseconds per round)."""
    order = np.argsort(us, kind="stable")
    good = np.concatenate([[0], np.cumsum(right[order])])
    return [round(float(1 - good[np.searchsorted(us[order], g * rounds, side="right")] / len(us)), 6) for g in GRID_US_PER_ROUND]


def block(runs: Runs, chip: str, code: str, layouts: dict, idle: float, first_passes: int = SETTINGS.first_passes, key: str | None = None,
          with_curves: bool = False) -> dict | None:
    """The three orders under one setting: summaries, and the two other orders against the published one."""
    budgets = budgets_of(chip, code)
    names = {order: runs.name(code, layouts[order], order, idle, first_passes) for order in ORDER_NAMES}
    if runs.record(names["published"]) is None:
        return None
    out = {"orders": {}, "missing": [order for order in ORDER_NAMES if runs.record(names[order]) is None]}
    for order in ORDER_NAMES:
        found = runs.record(names[order])
        if found is None:
            continue
        record, facts = found
        us, right = runs.times(names[order], code, order, chip, key)
        entry = summary(us, right, record, budgets)
        entry["record"] = names[order]
        entry["rounds"] = facts["puzzle"]["rounds"]
        if with_curves:
            entry["curve"] = curve(us, right, facts["puzzle"]["rounds"])
        out["orders"][order] = entry
    base = out["orders"]["published"]
    for order in ORDER_NAMES[1:]:
        if order not in out["orders"]:
            continue
        entry = out["orders"][order]
        entry["against_published"] = against(entry, base)
        record = runs.record(names[order])[0]
        # the same verdicts if this order's prices are off by 4% either way, and if it is given the published order's prices
        doubts = {}
        us, right = runs.times(names[order], code, order, chip, key)
        for label, factor in (("times_down", 1 - PRICE_DOUBT), ("times_up", 1 + PRICE_DOUBT)):
            doubts[label] = against(summary(us * factor, right, record, budgets), base)
        us_same, right_same = runs.times(names[order], code, order, chip, key, priced_as="published")
        doubts["published_prices"] = against(summary(us_same, right_same, record, budgets), base)
        entry["doubts"] = {label: {budget: found[budget]["verdict"] for budget in found} for label, found in doubts.items()}
        entry["mean_us_published_prices"] = float(us_same.mean())
    return out


# --------------------------------------------------------------------------
# checks
# --------------------------------------------------------------------------
def check_accounting(runs: Runs) -> dict:
    """Two ways to the same numbers, for every record on disk:
    the average of the per-run cycles equals scripts/retries_riscv.py decode_cycles of the averages, and
    the failures without a time limit equal BP wrong + unsolved + wrong of the totals."""
    worst, cells, bad = 0.0, 0, []
    for file in sorted(os.listdir(OUT)):
        if not file.endswith(".npz"):
            continue
        name = file[:-4]
        record, facts = runs.record(name)
        code, order = facts["code"], facts["order"]
        for chip in CHIPS:
            for key in ("one", "mixed"):
                for number, basis in enumerate("XZ"):
                    part = link.part_of(record, np.flatnonzero(record["basis"] == number))
                    entry = runs.chip_entry(code, order, basis, chip)
                    stuck = stuck_outcomes(part, key, entry["blocks"])
                    cycles, right = run_cycles(part, (entry["cycles_per_unit"], entry["cycles_per_unit"]), stuck)
                    shots = len(cycles)
                    want = retries_riscv.decode_cycles(entry["cycles_per_unit"], part["passes"].mean(), len(part["stuck_at"]) / shots,
                                                    stuck["batches"].sum() / shots, stuck["batch_passes"].sum() / shots, stuck["found"].sum() / shots)
                    worst = max(worst, abs(cycles.mean() - want) / want)
                    totals = link.totals_of(part, key, entry["blocks"])
                    if totals["failures"] != shots - int(right.sum()):
                        bad.append(f"{name} {chip} {key} {basis}")
                    cells += 1
    return {"cells": cells, "largest_relative_gap_of_average_cycles": worst, "failure_counts_that_differ": bad}


def check_stored(runs: Runs) -> list:
    """Records that hold the very runs scripts/retries_simulate.py stored (same seeds): every total must be identical."""
    out = []
    folder = os.path.join(OUT, "check")
    found = []
    for file in sorted(os.listdir(folder)) if os.path.isdir(folder) else []:
        code, order, _, chunk = file[:-4].split("_")
        with np.load(os.path.join(folder, file)) as data:
            found.append((file[:-4], code, order.replace("-", " "), int(chunk[5:]), {name: data[name] for name in data.files}))
    for code in CODES:
        for order in ("published", "smaller puzzle"):
            name = link.condition_name(code, "native", order, P, 1.0)
            loaded = runs.record(name)
            if loaded is not None and loaded[1]["seed"] == 0:
                found.append((name, code, order, loaded[1]["chunk"], loaded[0]))
    for name, code, order, chunk, record in found:
        try:
            compared, different = link.differences_from_stored(record, code, order, P, chunk)
        except ValueError:
            continue  # other seeds than the stored run: nothing to compare
        out.append({"record": name, "runs_compared": compared, "totals_that_differ": different})
    return out


def check_same_order_twice(runs: Runs) -> list:
    """The statistics on a case with a known answer: the two halves of one record (even and odd chunks) are the same order,
    so 'fewer' or 'more' must not come out."""
    out = []
    for code in CODES:
        for layout in ("native", "common"):
            name = link.condition_name(code, layout, "published", P, 1.0)
            loaded = runs.record(name)
            if loaded is None:
                continue
            record, facts = loaded
            per_basis = facts["shots_per_basis"]
            index = np.arange(len(record["passes"]))
            even = ((index % per_basis) // facts["chunk"]) % 2 == 0
            for chip in CHIPS:
                budgets = budgets_of(chip, code)
                halves = []
                for pick in (even, ~even):
                    part = link.part_of(record, np.flatnonzero(pick))
                    us, right = runs.times(name + ("|even" if pick is even else "|odd"), code, "published", chip, record=part)
                    halves.append(summary(us, right, part, budgets))
                found = against(halves[0], halves[1])
                out.append({"record": name, "chip": chip, "verdicts": {label: found[label]["verdict"] for label in found},
                            "ratios": {label: found[label]["ratio95"] for label in found}})
    return out


def structure(args) -> None:
    """One price list per (code, order, experiment) is enough if the connections of the puzzle do not depend on the layout
    or on how strong waiting errors are. Also: at zero waiting errors the IBM layout and the common layout are one puzzle."""
    prices = load_prices()
    out = {}
    for code in args.codes:
        for order in ORDER_NAMES:
            for basis in "XZ":
                seen = {}
                for layout in ("native", "common"):
                    if layout == "native" and ARMS["as run"][order] != "native":
                        continue
                    for idle in IDLES:
                        _, circuit, puzzle, lay = link.build(code, layout, order, P, idle, basis)
                        matrix = lay.check_matrix()
                        shape = hashlib.sha1()
                        for part in (matrix.indptr, matrix.indices):
                            shape.update(np.ascontiguousarray(part, dtype=np.int64).tobytes())
                        priors = puzzle.priors()[lay.col_order]
                        seen[f"{layout} w={idle:g}"] = {
                            "matrix_sha1": shape.hexdigest()[:16],
                            "priors_sha1": hashlib.sha1(np.ascontiguousarray(link.quantize_priors(priors)).tobytes()).hexdigest()[:16],
                            "faults_per_run": round(float(priors.sum()), 4)}
                priced = prices["puzzles"][f"{code}|{order}|{basis}"]["matrix_sha1"]
                entry = {"settings": seen, "priced_matrix_sha1": priced,
                         "same_connections_everywhere": all(s["matrix_sha1"] == priced for s in seen.values())}
                if "native w=0" in seen:
                    entry["layouts_identical_without_waiting_errors"] = seen["native w=0"] == seen["common w=0"]
                out[f"{code}|{order}|{basis}"] = entry
                print(code, order, basis, entry["same_connections_everywhere"], entry.get("layouts_identical_without_waiting_errors"),
                      {k: v["faults_per_run"] for k, v in seen.items()}, flush=True)
    path = os.path.join(OUT, "structure.json")
    kept = {}
    if os.path.exists(path):
        with open(path) as handle:
            kept = json.load(handle)
    kept.update(out)
    with open(path, "w") as handle:
        json.dump(kept, handle, indent=1)


# --------------------------------------------------------------------------
# the report
# --------------------------------------------------------------------------
def collect() -> dict:
    prices = load_prices()
    runs = Runs(prices)
    data = {
        "settings": {
            "error_rate": P, "waiting_error_factors": list(IDLES), "arms": ARMS, "retry_table": TABLE, "budgets_microseconds_per_decode": ANCHORS,
            "z_printed": Z95, "z_verdict": Z_VERDICT, "level_band": list(LEVEL), "fewest_failures": FEWEST, "price_doubt": PRICE_DOUBT,
            "first_passes": SETTINGS.first_passes, "trial_passes": SETTINGS.trial_passes, "grid_microseconds_per_round": [round(float(g), 3) for g in GRID_US_PER_ROUND],
            "chips": {chip: {"name": runs.chip_entry("bb72", "published", "X", chip)["name"], "clock_ghz": runs.chip_entry("bb72", "published", "X", chip)["clock_ghz"],
                             "retries_side_by_side": {code: runs.chip_entry(code, "published", "X", chip)["blocks"] for code in CODES}} for chip in CHIPS},
        },
        "tables": {}, "other_retry_table": {}, "shorter_first_run": {},
    }
    for chip in CHIPS:
        for code in CODES:
            for arm, layouts in ARMS.items():
                for idle in IDLES:
                    tag = f"{chip}|{code}|{arm}|{idle:g}"
                    found = block(runs, chip, code, layouts, idle, with_curves=True)
                    if found is not None:
                        data["tables"][tag] = found
                    other = block(runs, chip, code, layouts, idle, key=OTHER_TABLE[TABLE[code]])
                    if other is not None:
                        data["other_retry_table"][tag] = {order: {"share": {b: e["budgets"][b]["share"] for b in BUDGET_NAMES},
                                                                  "verdicts": {b: e["against_published"][b]["verdict"] for b in BUDGET_NAMES} if "against_published" in e else None}
                                                          for order, e in other["orders"].items()}
                    for first in SHORT_FIRST_RUNS:
                        short = block(runs, chip, code, layouts, idle, first_passes=first, with_curves=True)
                        if short is not None:
                            data["shorter_first_run"][f"{tag}|{first}"] = short
    data["checks"] = {"accounting": check_accounting(runs), "stored_runs": check_stored(runs), "same_order_twice": check_same_order_twice(runs)}
    path = os.path.join(OUT, "structure.json")
    if os.path.exists(path):
        with open(path) as handle:
            found = json.load(handle)
        data["checks"]["structure"] = {
            "puzzles": len(found), "same_connections_everywhere": all(e["same_connections_everywhere"] for e in found.values()),
            "layouts_identical_without_waiting_errors": all(e.get("layouts_identical_without_waiting_errors", True) for e in found.values()),
            "faults_per_run": {tag: {k: v["faults_per_run"] for k, v in e["settings"].items()} for tag, e in found.items() if tag.endswith("|X")}}
    return data


def percent(share: float) -> str:
    return f"{100 * share:.2f}%" if share < 0.0995 else f"{100 * share:.1f}%"


def time_words(us: float) -> str:
    return f"{us / 1000:.1f} ms" if us >= 9995 else f"{us / 1000:.2f} ms" if us >= 999.5 else f"{us:.0f} µs"


def table_lines(found: dict, chip: str, code: str) -> list[str]:
    budgets = budgets_of(chip, code)
    heads = [f"{name} ({time_words(budgets[name])})" if name != "no limit" else "no limit" for name in BUDGET_NAMES]
    lines = [f"| gate order | runs | average decode | {' | '.join(heads)} |", "|---|---|---|---|---|---|"]
    for order in ORDER_NAMES:
        entry = found["orders"].get(order)
        if entry is None:
            lines.append(f"| {order} | not run | | | | |")
            continue
        cells = []
        for name in BUDGET_NAMES:
            text = percent(entry["budgets"][name]["share"])
            if "against_published" in entry:
                word = entry["against_published"][name]["verdict"]
                doubts = {entry["doubts"][label][name] for label in ("times_down", "times_up")}
                text += f" ({word}{'' if doubts == {word} else ' †'})"
            cells.append(text)
        lines.append(f"| {order} | {entry['runs']:,} | {time_words(entry['mean_us'])} | {' | '.join(cells)} |")
    return lines


def versus(found: dict, order: str, label: str) -> str:
    """'11.6% against 15.2% (0.76 times, 95% interval 0.74-0.78: fewer)': an order against the published one."""
    mine, base = found["orders"][order], found["orders"]["published"]
    entry = mine["against_published"][label]
    text = f"{percent(mine['budgets'][label]['share'])} against {percent(base['budgets'][label]['share'])}"
    if entry["ratio95"]:
        ratio, low, high = entry["ratio95"]
        text += f" ({ratio:.2f} times, 95% interval {low:.2f}–{high:.2f}: {entry['verdict']})"
    return text


def in_short(data: dict) -> list[str]:
    """The findings in words, every number taken from the tables."""
    chip = CHIPS[0]
    at = lambda idle: {code: data["tables"].get(f"{chip}|{code}|as run|{idle:g}") for code in CODES}  # noqa: E731
    both = lambda found, order, label: "; ".join(  # noqa: E731
        f"{CODE_WORDS[code]} {versus(found[code], order, label)}" for code in CODES if found[code] and order in found[code]["orders"])
    full, weak = at(1.0), at(0.1)
    lines = [
        "- **Short on time, the smaller-puzzle order fails less often than the published one.** Tight budget, waiting errors at full strength: "
        f"{both(full, 'smaller puzzle', 'tight')}.",
        f"- **With more time it is no better.** Roomy budget: {both(full, 'smaller puzzle', 'roomy')}. No limit: {both(full, 'smaller puzzle', 'no limit')}.",
        "- **The repaired order does not help when waiting errors are at full strength.** "
        f"Tight: {both(full, 'repaired', 'tight')}. Roomy: {both(full, 'repaired', 'roomy')}.",
        f"- **It helps when waiting errors are weak.** Tight budget, waiting errors at one tenth: {both(weak, 'repaired', 'tight')}.",
    ]
    small = full["bb72"]["orders"] if full["bb72"] else {}
    if "smaller puzzle" in small:
        a, b = small["published"], small["smaller puzzle"]
        lines.append(f"- **Why the smaller puzzle is faster** (72-qubit code): {b['passes_per_run']:.1f} passes of the first run instead of {a['passes_per_run']:.1f}, "
                     f"and a cheaper pass. Average decode {time_words(b['mean_us'])} against {time_words(a['mean_us'])}; with the published order's price per pass it "
                     f"would be {time_words(b['mean_us_published_prices'])}, so most of the saving is the passes.")
    short = data["shorter_first_run"].get(f"{chip}|bb72|as run|1|{SHORT_FIRST_RUNS[0]}")
    if short and "smaller puzzle" in short["orders"]:
        lines.append(f"- **The finding does not depend on the decoder's long first run.** First run cut to {SHORT_FIRST_RUNS[0]} passes, 72-qubit code, tight budget: "
                     f"{versus(short, 'smaller puzzle', 'tight')}.")
    return lines


def collect_prices(args) -> None:
    """Put the stage prices of every puzzle (one run of scripts/stage_prices.py each) into results/time_limits/prices.json."""
    tags = {"published": {"bb72": "-143502_350124-", "bb144": "-143502_350124-"}, "smaller puzzle": {"bb72": "-031524_152403-", "bb144": "-051423_051423-"},
            "repaired": {"bb72": "30-1524_1524-30", "bb144": "30-1524_1524-30"}}
    out = {"about": "Cycles of each stage of the chip decoder (riscv/minsum_retry.c) for each gate order's own puzzle: instruction logs from Spike, "
                    "priced per instruction (das/cost.py). Made by scripts/stage_prices.py. Every puzzle was also run under QEMU against the "
                    "Python reference (mismatches must be 0).",
           "noise": "p = 0.003, common layout, full-strength waiting errors (the connections of a puzzle do not depend on layout or waiting errors)",
           "puzzles": {}}
    for code in CODES:
        for order in ORDER_NAMES:
            for basis in "XZ":
                folder = os.path.join(args.runs, f"{code}_common_{tags[order][code]}_p0.003_w1" + ("_Z" if basis == "Z" else ""))
                with open(os.path.join(folder, "stage_costs.json")) as handle:
                    d = json.load(handle)
                assert not d["problems"], (folder, d["problems"])
                assert d["settings"]["basis"] == basis and d["settings"]["code"] == code, folder
                assert all(q["status"] == "ok" and q["mismatches"] == 0 for q in d["qemu"]), folder
                entry = {"rows": d["puzzle"]["rows"], "cols": d["puzzle"]["cols"], "edges": d["puzzle"]["edges"], "edge_classes": d["puzzle"]["edge_classes"],
                         "matrix_sha1": d["puzzle_extra"]["matrix_sha1"], "edge_table_sha1": d["puzzle_extra"]["edge_table_sha1"],
                         "qemu": [{k: q[k] for k in ("vector_bits", "blocks", "rule", "status", "mismatches", "tests", "stuck", "rescued")} for q in d["qemu"]],
                         "chips": {}}
                for chip, c in d["stage_costs"].items():
                    assert not c["unpriced"], (folder, chip, c["unpriced"])
                    entry["chips"][chip] = {"name": c["chip_name"], "vector_bits": c["vector_bits"], "clock_ghz": c["clock_ghz"], "blocks": c["blocks"],
                                            "cycles_per_unit": {k: round(v, 3) for k, v in c["cycles_per_unit"].items()},
                                            "cycles_first_pass": round(c["cycles_first_pass"], 1), "cycles_batch_pass": round(c["cycles_batch_pass"], 1),
                                            "logged_units": c["units"]}
                out["puzzles"][f"{code}|{order}|{basis}"] = entry
    os.makedirs(OUT, exist_ok=True)
    with open(os.path.join(OUT, "prices.json"), "w") as handle:
        json.dump(out, handle, indent=1)
    print(f"{len(out['puzzles'])} puzzles priced")


def write(data: dict) -> None:
    L: list[str] = []
    add = L.append
    chips = data["settings"]["chips"]
    add("# Which gate order wins when the chip decoder has only so much time?")
    add("")
    add("Earlier studies graded gate orders with a software decoder and built the chip decoder for one gate order. Here the two meet: "
        "three gate orders, each decoded by the chip decoder's exact rules, each run timed with that order's own puzzle on the chip, "
        "and the decoder stopped when its time is up.")
    add("")
    add("- **A run fails** if it is late (no fitting answer by the deadline) or wrong (the answer flips a logical qubit).")
    add("- **Gate orders:** published (IBM's), smaller puzzle (5.6% fewer connections, easier to fool), repaired (the smaller puzzle fixed by the gate-order search).")
    add("- **As run:** the published and smaller-puzzle orders in IBM's 8-step round, the repaired order in the common round (it rests mid-round, which IBM's round cannot express).")
    add(f"- **Decoder:** as built (first run up to {SETTINGS.first_passes} passes, then retries of up to {SETTINGS.trial_passes} passes), "
        f"retry table fixed for all orders (50 one-fault retries on the 72-qubit code, 100 mixed retries on the 144-qubit code).")
    add(f"- **Errors:** every gate, reset and measurement fails with probability {P}; waiting qubits at full strength, one tenth, or not at all. "
        "One decode = one whole experiment (6 rounds on the 72-qubit code, 12 on the 144-qubit code), X and Z experiments together.")
    add("- **Times are estimates** (instruction logs from Spike priced per instruction), not measurements on a board.")
    add(f"- **Words in brackets** compare with the published order: fewer / more failures, level (within {LEVEL[0]}–{LEVEL[1]} times), or cannot tell "
        f"(interval at z = {Z_VERDICT}, or under {FEWEST} failures). † = the word changes if this order's decode times are off by {round(100 * PRICE_DOUBT)}%.")
    add("")
    add("## In short")
    add("")
    add(f"{chips[CHIPS[0]]['name']}, every order as it would be run. Share of runs late or wrong, the order against the published one.")
    add("")
    L.extend(in_short(data))
    add("")
    for number, chip in enumerate(CHIPS):
        add(f"## {'Main table' if number == 0 else 'Second processor'}: {chips[chip]['name']} ({chips[chip]['clock_ghz']} GHz), every order as it would be run")
        add("")
        add("Share of runs that are late or wrong.")
        add("")
        for code in CODES:
            for idle in IDLES:
                found = data["tables"].get(f"{chip}|{code}|as run|{idle:g}")
                if found is None:
                    continue
                side = chips[chip]['retries_side_by_side'][code]
                rounds = found["orders"]["published"]["rounds"]
                tight, roomy = ANCHORS[chip][code]
                add(f"**{CODE_WORDS[code]}, {IDLE_WORDS[idle]}** ({'retries one at a time' if side == 1 else f'{side} retries side by side'}; "
                    f"per round of checks: tight = {tight / rounds:.0f} µs, roomy = {roomy / rounds:.0f} µs)")
                add("")
                L.extend(table_lines(found, chip, code))
                add("")
    add("## Control: all three orders in the same (common) round")
    add("")
    add(f"{chips[CHIPS[0]]['name']}. This removes the layout as a reason, but it handicaps the published order, whose own round is better for it.")
    add("")
    for code in CODES:
        for idle in IDLES:
            found = data["tables"].get(f"{CHIPS[0]}|{code}|same layout|{idle:g}")
            if found is None:
                continue
            add(f"**{CODE_WORDS[code]}, {IDLE_WORDS[idle]}**")
            add("")
            L.extend(table_lines(found, CHIPS[0], code))
            add("")
    if data["shorter_first_run"]:
        add("## Robustness: the same decoder with a shorter first run")
        add("")
        add("The decoder as built lets its first run go on for 100 passes, which wastes time under a deadline. Here the first run stops after "
            f"{' or '.join(str(f) for f in SHORT_FIRST_RUNS)} passes (the limit is one number in the decoder's table; this variant was simulated with the Python reference, not rebuilt for RISC-V).")
        add("")
        for tag, found in data["shorter_first_run"].items():
            chip, code, arm, idle, first = tag.split("|")
            if chip != CHIPS[0] or arm != "as run":
                continue
            add(f"**{CODE_WORDS[code]}, {IDLE_WORDS[float(idle)]}, first run up to {first} passes** ({chips[chip]['name']})")
            add("")
            L.extend(table_lines(found, chip, code))
            add("")
    add("## Why: fewer passes or a cheaper pass?")
    add("")
    add(f"Average decode time on the {chips[CHIPS[0]]['name']}, as run, waiting errors at full strength. "
        "'With the published order's prices' gives the order the published puzzle's cost per pass, so what is left is the number of passes.")
    add("")
    add("| code | gate order | passes of the first run | stuck runs | average decode | with the published order's prices |")
    add("|---|---|---|---|---|---|")
    for code in CODES:
        found = data["tables"].get(f"{CHIPS[0]}|{code}|as run|1")
        if found is None:
            continue
        for order in ORDER_NAMES:
            entry = found["orders"].get(order)
            if entry is None:
                continue
            same = entry.get("mean_us_published_prices", entry["mean_us"])
            add(f"| {CODE_WORDS[code]} | {order} | {entry['passes_per_run']:.1f} | {100 * entry['stuck_share']:.1f}% | {time_words(entry['mean_us'])} | {time_words(same)} |")
    add("")
    add("## Checks")
    add("")
    checks = data["checks"]
    for item in checks["stored_runs"]:
        add(f"- Same runs as the retry study (`{item['record']}`): {item['runs_compared']:,} runs compared with `results/retries_simulation.json`, "
            f"{len(item['totals_that_differ'])} totals differ.")
    acc = checks["accounting"]
    add(f"- Time accounting: in {acc['cells']} cases the average of the per-run times equals the retry study's formula on the averages "
        f"(largest gap {acc['largest_relative_gap_of_average_cycles']:.1e}), and the failures without a limit equal the totals "
        f"({len(acc['failure_counts_that_differ'])} differ).")
    if "structure" in checks:
        s = checks["structure"]
        add(f"- One price list per puzzle is enough: in {s['puzzles']} puzzles the connections are the same in both layouts and at every strength of waiting errors: "
            f"{'yes' if s['same_connections_everywhere'] else 'NO'}. Without waiting errors IBM's round and the common round are the same puzzle: "
            f"{'yes' if s['layouts_identical_without_waiting_errors'] else 'NO'}.")
    twice = checks["same_order_twice"]
    words = sorted({word for item in twice for word in item["verdicts"].values()})
    add(f"- The statistics on a known case: one order against itself (two halves of the same record), {len(twice)} cases × 3 budgets: verdicts seen: {', '.join(words)}.")
    changed = []
    for tag, orders in data["other_retry_table"].items():
        for order, entry in orders.items():
            if entry["verdicts"] is None or tag not in data["tables"] or order not in data["tables"][tag]["orders"]:
                continue
            for name in BUDGET_NAMES:
                main = data["tables"][tag]["orders"][order]["against_published"][name]["verdict"]
                if entry["verdicts"][name] != main:
                    changed.append(f"{tag} {order} {name}: {main} -> {entry['verdicts'][name]}")
    data["checks"]["verdicts_changed_by_other_retry_table"] = changed
    flips = [line for line in changed if {"fewer", "more"} == set(line.split(": ")[1].split(" -> "))]
    add(f"- The other retry table: {len(changed)} of the words change, {len(flips)} of them from fewer to more or back" + (":" if changed else "."))
    for line in changed:
        add(f"    - {line}")
    add("- Every puzzle's RISC-V decoder was checked bit for bit against the Python reference under QEMU (0 mismatches), and no instruction was left unpriced (`results/time_limits/prices.json`).")
    add("")
    with open(os.path.join(OUT, "link.json"), "w") as handle:
        json.dump(data, handle, indent=1)
    target = os.environ.get("LINK_NOTE") or os.path.join(ROOT, "results", "time_limits.md")
    with open(target, "w") as handle:
        handle.write("\n".join(L))
    print("\n".join(L))


def main() -> None:
    parser = argparse.ArgumentParser()
    sub = parser.add_subparsers(dest="command", required=True)
    s = sub.add_parser("structure")
    s.add_argument("--codes", nargs="+", default=list(CODES))
    sub.add_parser("report")
    c = sub.add_parser("prices")
    c.add_argument("--runs", default=os.path.join(OUT, "pricing"), help="folder with one run of scripts/stage_prices.py per puzzle")
    args = parser.parse_args()
    if args.command == "structure":
        structure(args)
    elif args.command == "prices":
        collect_prices(args)
    else:
        write(collect())


if __name__ == "__main__":
    main()
