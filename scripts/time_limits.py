"""Link the parts. Which gate order wins when the chip decoder has a fixed time budget?

Earlier studies graded gate orders with a software decoder (BP plus a slow clean-up step) and built the chip
decoder (whole-number min-sum BP with retries, riscv/minsum_retry.c) for the published gate order. This script
puts the two together: every gate order is decoded by exactly the chip decoder's rules (das/retry.py, the Python
reference the RISC-V code is bit-exact against), every simulated run is kept, and each run is turned into a
decode time with the chip decoder's stage prices for that order's own puzzle.

    run     simulate one condition (code, layout, gate order, error rate, strength of waiting errors) and keep,
            for every run, what the chip decoder would do: passes of the first run, and for a stuck run the
            passes / fit / right-or-wrong of every retry of both built-in tables. Any rule, any number of retries
            side by side and any time budget can then be worked out afterwards without simulating again.
    check   prove that `run` is the same simulation as scripts/retries_simulate.py (identical totals).

Results: results/time_limits/<condition>.npz (+ .json with the condition and its puzzle).
"""
import argparse
import json
import multiprocessing as mp
import os
import sys
import time

import numpy as np

ROOT = os.environ.get("DAS_ROOT") or os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.join(ROOT, "scripts"))
from das import PUBLISHED_SX, PUBLISHED_SZ, DecodingPuzzle, NoiseModel, get_code, memory_circuit, published_round, quantize_priors, uniform_round  # noqa: E402
from das.pattern import pattern_layout  # noqa: E402
from das.retry import RetryDecoder, RetrySettings, batched_pick, candidate_faults  # noqa: E402
from retries_export import SETTINGS, plans  # noqa: E402
from retries import seed_of  # noqa: E402

OUT = os.environ.get("LINK_OUT") or os.path.join(ROOT, "results", "time_limits")
UNUSABLE = 255  # a retry the stuck decoder had too few candidates for


def order(text: str) -> tuple:
    return tuple(None if ch == "-" else int(ch) for ch in text)


# Gate orders: one tuple per CNOT layer for the X checks and one for the Z checks (None: the check qubits rest).
ORDERS = {
    "published": {"bb72": (PUBLISHED_SX, PUBLISHED_SZ), "bb144": (PUBLISHED_SX, PUBLISHED_SZ)},
    # The gate-order grading: 5.6% fewer connections, easier to fool (5 faults instead of 6 on bb72, 9 instead of 10 on bb144)
    "smaller puzzle": {"bb72": (order("-031524"), order("152403-")), "bb144": (order("-051423"), order("051423-"))},
    # The PropHunt search: the smaller-puzzle order repaired by the search (rests in the middle of the round)
    "repaired": {"bb72": ((3, 0, None, 1, 5, 2, 4), (1, 5, 2, 4, None, 3, 0)), "bb144": ((3, 0, None, 1, 5, 2, 4), (1, 5, 2, 4, None, 3, 0))},
}
LAYOUTS = ("native", "common")  # native: IBM's 8-step round (rests at the ends only); common: CNOT layers, then one measure step


def condition_name(code: str, layout: str, order_name: str, p: float, idle: float, first_passes: int = SETTINGS.first_passes) -> str:
    name = f"{code}_{layout}_{order_name.replace(' ', '-')}_p{p:g}_w{idle:g}"
    return name if first_passes == SETTINGS.first_passes else f"{name}_F{first_passes}"


def settings_for(first_passes: int) -> RetrySettings:
    """The chip decoder's settings with another limit on the first run (the limit is one number in its table header)."""
    return RetrySettings(first_passes=first_passes, trial_passes=SETTINGS.trial_passes, candidates=SETTINGS.candidates,
                         max_weight=SETTINGS.max_weight, trials_per_weight=SETTINGS.trials_per_weight)


def build(code_name: str, layout: str, order_name: str, p: float, idle: float, basis: str):
    """The circuit and its puzzle, numbered as the hardware numbers it."""
    code = get_code(code_name)
    sx, sz = ORDERS[order_name][code_name]
    spec = published_round(code, sx, sz) if layout == "native" else uniform_round(code, sx, sz)
    circuit = memory_circuit(code, spec, code.published_distance, NoiseModel(p, idle * p, p, p), basis)
    puzzle = DecodingPuzzle.from_circuit(circuit, code)
    return code, circuit, puzzle, pattern_layout(puzzle, code)


_W: dict = {}


def _init(code_name: str, layout: str, order_name: str, p: float, idle: float, basis: str, first_passes: int = SETTINGS.first_passes) -> None:
    code, circuit, puzzle, lay = build(code_name, layout, order_name, p, idle, basis)
    _W.update(
        circuit=circuit,
        observables=puzzle.observable_matrix().tocsr()[:, lay.col_order].astype(np.int32),
        retry=RetryDecoder(lay.check_matrix(), quantize_priors(puzzle.priors()[lay.col_order]), settings_for(first_passes)),
        plans=plans(),
    )


def _chunk(task: tuple) -> dict:
    """Decode `shots` simulated runs; for a stuck run, every retry of both tables once (as scripts/retries_simulate.py)."""
    shots, seed = task
    start = time.perf_counter()
    retry: RetryDecoder = _W["retry"]
    observables = _W["observables"]
    table = _W["plans"]
    detectors, actual = _W["circuit"].compile_detector_sampler(seed=seed).sample(shots, separate_observables=True)
    detectors = detectors.astype(np.uint8)

    def wrong(guess, shot) -> bool:
        return bool(np.any(((observables @ guess.astype(np.int32)) & 1).astype(bool) != actual[shot]))

    passes = np.zeros(shots, dtype=np.uint8)
    fits = np.zeros(shots, dtype=bool)
    bp_wrong = np.zeros(shots, dtype=bool)
    stuck_at, candidates_found = [], []
    rows = {key: {"passes": [], "fits": [], "wrong": []} for key in table}
    for shot in range(shots):
        guess, used, fit, flips = retry.decoder.decode_counting_flips(detectors[shot])
        passes[shot], fits[shot] = used, fit
        bp_wrong[shot] = wrong(guess, shot)  # for a stuck run: of BP's own guess, which does not fit
        if fit:
            continue
        candidates = candidate_faults(flips, SETTINGS.candidates)
        stuck_at.append(shot)
        candidates_found.append(len(candidates))
        done: dict = {}
        for key, plan in table.items():
            row_passes = np.full(len(plan.ranks), UNUSABLE, dtype=np.uint8)
            row_fits = np.zeros(len(plan.ranks), dtype=bool)
            row_wrong = np.zeros(len(plan.ranks), dtype=bool)
            for t in plan.usable(len(candidates)):
                ranks = plan.ranks[t]
                if ranks not in done:
                    assumed = candidates[list(ranks)]
                    trial_guess, trial_passes, trial_fits = retry.decoder.decode(retry.flipped_syndrome(detectors[shot], assumed), SETTINGS.trial_passes)
                    is_wrong = False
                    if trial_fits:
                        trial_guess[assumed] ^= 1
                        is_wrong = wrong(trial_guess, shot)
                    done[ranks] = (trial_passes, trial_fits, is_wrong)
                row_passes[t], row_fits[t], row_wrong[t] = done[ranks]
            rows[key]["passes"].append(row_passes)
            rows[key]["fits"].append(row_fits)
            rows[key]["wrong"].append(row_wrong)
    out = {"passes": passes, "fits": fits, "bp_wrong": bp_wrong, "stuck_at": np.array(stuck_at, dtype=np.int64),
           "candidates": np.array(candidates_found, dtype=np.uint8), "seconds": time.perf_counter() - start}
    for key, plan in table.items():
        width = len(plan.ranks)
        out[f"{key}_passes"] = np.array(rows[key]["passes"], dtype=np.uint8).reshape(-1, width)
        out[f"{key}_fits"] = np.array(rows[key]["fits"], dtype=bool).reshape(-1, width)
        out[f"{key}_wrong"] = np.array(rows[key]["wrong"], dtype=bool).reshape(-1, width)
    return out


def simulate(code: str, layout: str, order_name: str, p: float, idle: float, shots: int, workers: int, seed: int, chunk: int,
             first_passes: int = SETTINGS.first_passes) -> dict:
    """X and Z experiments, `shots` runs each, one record per run (X runs first)."""
    parts, seconds, offset = [], 0.0, 0
    for number, basis in enumerate("XZ"):
        sizes = [chunk] * (shots // chunk) + ([shots % chunk] if shots % chunk else [])
        tasks = [(size, seed_of(seed * 2 + number, index)) for index, size in enumerate(sizes)]  # as scripts/retries_simulate.py
        with mp.get_context().Pool(workers, initializer=_init, initargs=(code, layout, order_name, p, idle, basis, first_passes)) as pool:
            for part in pool.imap(_chunk, tasks):
                part["stuck_at"] = part["stuck_at"] + offset
                part["basis"] = np.full(len(part["passes"]), number, dtype=np.uint8)
                offset += len(part["passes"])
                seconds += part.pop("seconds")
                parts.append(part)
    record = {name: np.concatenate([part[name] for part in parts]) for name in parts[0]}
    record["cpu_seconds"] = np.array(seconds)
    return record


def puzzle_facts(code: str, layout: str, order_name: str, p: float, idle: float) -> dict:
    _, circuit, puzzle, lay = build(code, layout, order_name, p, idle, "X")
    matrix = lay.check_matrix()
    sx, sz = ORDERS[order_name][code]
    return {"sx": list(sx), "sz": list(sz), "rounds": get_code(code).published_distance, "detectors": int(matrix.shape[0]),
            "faults": int(matrix.shape[1]), "connections": int(matrix.nnz), "edge_classes": int(lay.edge_classes),
            "heaviest_row": int(np.diff(matrix.indptr).max())}


def path_of(name: str) -> str:
    return os.path.join(OUT, name)


def run(args) -> None:
    os.makedirs(OUT, exist_ok=True)
    for order_name in args.orders:
        for idle in args.idle:
            name = condition_name(args.code, args.layout, order_name, args.p, idle, args.first_passes)
            if os.path.exists(path_of(name + ".npz")) and not args.again:
                print(f"{name}: already there", flush=True)
                continue
            start = time.time()
            record = simulate(args.code, args.layout, order_name, args.p, idle, args.shots, args.workers, args.seed, args.chunk, args.first_passes)
            np.savez_compressed(path_of(name + ".npz"), **record)
            facts = {"code": args.code, "layout": args.layout, "order": order_name, "p": args.p, "idle": idle, "shots_per_basis": args.shots,
                     "seed": args.seed, "chunk": args.chunk, "first_passes": args.first_passes, "trial_passes": SETTINGS.trial_passes,
                     "candidates": SETTINGS.candidates, "puzzle": puzzle_facts(args.code, args.layout, order_name, args.p, idle),
                     "wall_seconds": round(time.time() - start)}
            with open(path_of(name + ".json"), "w") as handle:
                json.dump(facts, handle, indent=1)
            totals = totals_of(record, "mixed", 7)
            n = len(record["passes"])
            print(f"{name}: {n} runs, {record['passes'].mean():.1f} passes per run, BP stuck {100 * (~record['fits']).mean():.2f}%, "
                  f"wrong with the table of 100 by 7: {100 * totals['failures'] / n:.2f}%  [{time.time() - start:.0f} s]", flush=True)


def load(name: str) -> tuple[dict, dict]:
    with np.load(path_of(name + ".npz")) as data:
        record = {key: data[key] for key in data.files}
    with open(path_of(name + ".json")) as handle:
        return record, json.load(handle)


# --------------------------------------------------------------------------
# from a record to what a rule does
# --------------------------------------------------------------------------
def batches_of(record: dict, key: str, blocks: int, retries: int | None = None) -> list:
    """For every stuck run: (winner's number in the table or None, passes of each batch), retries `blocks` at a time.

    retries: use only the table's first `retries` entries (None: the whole table)."""
    out = []
    limit = SETTINGS.trial_passes
    for row_passes, row_fits in zip(record[f"{key}_passes"], record[f"{key}_fits"]):
        usable = np.flatnonzero(row_passes != UNUSABLE)
        if retries is not None:
            usable = usable[usable < retries]
        winner, spent = batched_pick(row_passes[usable].astype(np.int64), row_fits[usable], blocks, limit)
        out.append((None if winner is None else int(usable[winner]), spent))
    return out


def totals_of(record: dict, key: str, blocks: int, retries: int | None = None) -> dict:
    """The totals scripts/retries_simulate.py keeps, from a record."""
    stuck = ~record["fits"]
    totals = {"shots": len(record["passes"]), "bp_passes": int(record["passes"].astype(np.int64).sum()), "bp_stuck": int(stuck.sum()),
              "bp_wrong": int(record["bp_wrong"][record["fits"]].sum()), "unsolved": 0, "wrong": 0, "batches": 0, "batch_passes": 0}
    for row, (winner, spent) in enumerate(batches_of(record, key, blocks, retries)):
        totals["batches"] += len(spent)
        totals["batch_passes"] += sum(spent)
        if winner is None:
            totals["unsolved"] += 1
        else:
            totals["wrong"] += bool(record[f"{key}_wrong"][row, winner])
    totals["failures"] = totals["bp_wrong"] + totals["unsolved"] + totals["wrong"]
    return totals


def part_of(record: dict, runs: np.ndarray) -> dict:
    """The given runs of a record (their numbers, rising), as a record of its own."""
    stuck_rows = np.flatnonzero(np.isin(record["stuck_at"], runs))
    part = {}
    for name, values in record.items():
        if name in ("passes", "fits", "bp_wrong", "basis"):
            part[name] = values[runs]
        elif name == "stuck_at":
            part[name] = np.searchsorted(runs, values[stuck_rows])
        else:
            part[name] = values[stuck_rows] if values.ndim else values
    return part


def differences_from_stored(record: dict, code: str, order_name: str, p: float, chunk: int) -> tuple[int, list[str]]:
    """Compare the first runs of a record (native layout, full-strength waiting errors, seed 0) with the totals that
    scripts/retries_simulate.py stored for the same runs. Returns (runs compared, the totals that differ)."""
    with open(os.path.join(ROOT, "results", "retries_simulation.json")) as handle:
        stored = json.load(handle)["runs"]
    compared, different = 0, []
    for number, basis in enumerate("XZ"):
        want = stored[f"{code}|{order_name}|{basis}|{p}"]
        mine = np.flatnonzero(record["basis"] == number)
        if want["chunk"] != chunk or len(mine) < want["shots"]:
            raise ValueError(f"the stored run has {want['shots']} runs in chunks of {want['chunk']}: not the same runs as this record")
        part = part_of(record, mine[:want["shots"]])
        compared += want["shots"]
        for rule, key, retries_of in (("single", "one", lambda b: b), ("one", "one", lambda b: None), ("mixed", "mixed", lambda b: None)):
            for blocks in (1, 2, 3, 4, 7, 14):
                got = totals_of(part, key, blocks, retries_of(blocks))
                tag = f"{rule}_{blocks}"
                pairs = [("bp_passes", got["bp_passes"], want["bp_passes"]), ("bp_stuck", got["bp_stuck"], want["bp_stuck"]),
                         ("bp_wrong", got["bp_wrong"], want["bp_wrong"]), ("unsolved", got["unsolved"], want[f"unsolved_{tag}"]),
                         ("wrong", got["wrong"], want[f"wrong_{tag}"]), ("batches", got["batches"], want[f"batches_{tag}"]),
                         ("batch_passes", got["batch_passes"], want[f"batch_passes_{tag}"])]
                different += [f"{basis} {tag} {what}: {a} here, {b} stored" for what, a, b in pairs if a != b]
    return compared, different


def check(args) -> None:
    """The same runs as scripts/retries_simulate.py must give identical totals (native layout, full-strength waiting errors)."""
    record = simulate(args.code, "native", args.order, args.p, 1.0, args.shots, args.workers, 0, args.chunk)
    os.makedirs(os.path.join(OUT, "check"), exist_ok=True)
    np.savez_compressed(os.path.join(OUT, "check", f"{args.code}_{args.order.replace(' ', '-')}_p{args.p:g}_chunk{args.chunk}.npz"), **record)
    compared, different = differences_from_stored(record, args.code, args.order, args.p, args.chunk)
    for line in different:
        print("DIFFERENT", line)
    print(f"{args.code} {args.order} p={args.p}: {compared} runs compared with scripts/retries_simulate.py, {len(different)} totals differ", flush=True)
    if different:
        sys.exit(1)


def main() -> None:
    parser = argparse.ArgumentParser()
    sub = parser.add_subparsers(dest="command", required=True)
    r = sub.add_parser("run")
    r.add_argument("--code", required=True, choices=["bb72", "bb144"])
    r.add_argument("--layout", default="common", choices=LAYOUTS)
    r.add_argument("--orders", nargs="+", default=list(ORDERS))
    r.add_argument("--p", type=float, default=0.003)
    r.add_argument("--idle", type=float, nargs="+", default=[1.0], help="waiting (idle) error rate as a multiple of p")
    r.add_argument("--shots", type=int, default=2000, help="runs per experiment (X and Z each)")
    r.add_argument("--workers", type=int, default=os.cpu_count() or 1)
    r.add_argument("--chunk", type=int, default=100)
    r.add_argument("--seed", type=int, default=0)
    r.add_argument("--again", action="store_true")
    r.add_argument("--first-passes", type=int, default=SETTINGS.first_passes, help="limit on the first run (the chip decoder as built: 100)")
    c = sub.add_parser("check")
    c.add_argument("--code", default="bb72")
    c.add_argument("--order", default="published")
    c.add_argument("--p", type=float, default=0.003)
    c.add_argument("--shots", type=int, default=12000)
    c.add_argument("--chunk", type=int, default=100)
    c.add_argument("--workers", type=int, default=os.cpu_count() or 1)
    args = parser.parse_args()
    {"run": run, "check": check}[args.command](args)


if __name__ == "__main__":
    main()
