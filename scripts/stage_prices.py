#!/usr/bin/env python
"""Price the chip decoder's stages for any gate order's decoding puzzle (existing project files are only read).

For one code, gate order (sx, sz), round layout ("native" = das.published_round, "common" = das.uniform_round),
error rate p and idle factor w (noise = NoiseModel(p, w*p, p, p)) this script

  a. exports the puzzle, the two retry tables and test cases as a C header (scripts/retries_export.export, with
     the round layout and the noise model patched in from here),
  b. builds riscv/bench_retry.c for RISC-V with clang, with the flags of scripts/retries_riscv.build,
  c. checks the decoder bit for bit against the Python reference under QEMU (rule "mixed") at 256 and 1024 bits,
     for the widest batch that fits in register group 4 (the last entry of retries_riscv.shapes),
  d. logs every executed instruction per stage under Spike (retries_riscv.log_instructions, "slide" decoder) and
     prices the stages on SpacemiT X60 (256 bits) and SpacemiT A100 (1024 bits) with retries_riscv.stage_costs,
  e. prints the stage costs and saves everything as JSON.

Everything is written under --out (default: results/time_limits/pricing/<tag>/). scripts/time_limits_report.py prices
collects the runs into results/time_limits/prices.json.

Usage (run with the project's Python; PYTHONPATH must hold the pymatching/sinter stubs):
    python scripts/stage_prices.py --code bb72 --layout native --p 0.003 --w 1 --compare-stored bb72
    python scripts/stage_prices.py --code bb72 --sx 30-1524 --sz 1524-30 --layout common --p 0.003 --w 0
    python scripts/stage_prices.py --code bb144 --layout common --bits 1024 --stuck 10 --solved 4 --pool 400

From Python:
    import stage_prices
    result = stage_prices.price("bb72", (3, 0, None, 1, 5, 2, 4), (1, 5, 2, 4, None, 3, 0), "common", 0.003, 1.0)
    result["stage_costs"]["spacemit_x60"]["cycles_per_unit"]   # feed to retries_riscv.decode_cycles
"""
import sys

sys.dont_write_bytecode = True  # nothing may be written under the project folder, not even __pycache__

import argparse  # noqa: E402
import concurrent.futures  # noqa: E402
import contextlib  # noqa: E402
import hashlib  # noqa: E402
import json  # noqa: E402
import math  # noqa: E402
import os  # noqa: E402
import shutil  # noqa: E402
import subprocess  # noqa: E402
import time  # noqa: E402

HERE = os.path.dirname(os.path.abspath(__file__))
PROJECT = os.environ.get("DAS_PROJECT") or os.path.dirname(HERE)
SPIKE = os.environ.get("SPIKE") or shutil.which("spike") or "spike"
PK = os.environ.get("PK") or shutil.which("pk") or "pk"

sys.path.insert(0, PROJECT)
sys.path.insert(0, os.path.join(PROJECT, "scripts"))
import numpy as np  # noqa: E402
import riscv_export  # noqa: E402
import timing  # noqa: E402
import retries_export  # noqa: E402
import retries_riscv  # noqa: E402
from das import NoiseModel, cost, published_round, uniform_round  # noqa: E402

# the two processors of the project's main tables (scripts/retries_riscv_report.MAIN_CHIPS); the clock speeds are the
# ones named in data/rvv_timings.json ("about") and results/retries_riscv.md
CHIPS = {256: "spacemit_x60", 1024: "spacemit_a100"}
CLOCK_GHZ = {"spacemit_x60": 1.6, "spacemit_a100": 2.1}
RULE = "mixed"
KIND = "slide"


def order_text(order) -> str:
    """(None, 1, 4, 3, 5, 0, 2) or "-143502" -> "-143502"."""
    if isinstance(order, str):
        return order
    return "".join("-" if d is None else str(d) for d in order)


class _Noise:
    """Stands in for das.NoiseModel inside riscv_export.prepare, which only calls NoiseModel.uniform(p)."""

    def __init__(self, w: float):
        self.w = w

    def uniform(self, p: float) -> NoiseModel:
        return NoiseModel(p, self.w * p, p, p)


@contextlib.contextmanager
def patched(layout: str, w: float, captured: dict | None = None):
    """riscv_export.prepare hard-codes published_round(code, sx, sz) and NoiseModel.uniform(p): swap the two names it
    looks up (and wrap prepare itself to see what it made) for the time of one call. Nothing in the project is edited."""
    if layout not in ("native", "common"):
        raise ValueError("layout must be 'native' (published_round) or 'common' (uniform_round)")
    kept = (riscv_export.published_round, riscv_export.NoiseModel, riscv_export.prepare)

    def prepare(a):
        made = kept[2](a)
        if captured is not None:
            captured.update(made)
        return made

    riscv_export.published_round = published_round if layout == "native" else (lambda c, x, z: uniform_round(c, x, z))
    riscv_export.NoiseModel = _Noise(w)
    riscv_export.prepare = prepare
    try:
        yield
    finally:
        riscv_export.published_round, riscv_export.NoiseModel, riscv_export.prepare = kept


def facts_of(made: dict) -> dict:
    """Fingerprints of a prepared puzzle: same connections <=> same matrix hash (hardware numbering of faults included)."""
    matrix, class_llr, layout_made = made["matrix"], np.asarray(made["class_llr"]), made["layout"]
    shape = hashlib.sha1()
    for part in (matrix.indptr, matrix.indices):
        shape.update(np.ascontiguousarray(part, dtype=np.int64).tobytes())
    table = hashlib.sha1()
    for part in (layout_made.edge_row_class, layout_made.edge_col_class, layout_made.edge_shift, layout_made.shift_steps):
        table.update(np.ascontiguousarray(part, dtype=np.int64).tobytes())
    return {
        "rounds": made["rounds"], "detectors_in_circuit": int(made["circuit"].num_detectors),
        "circuit_ticks": int(str(made["circuit"]).count("TICK")),
        "matrix_sha1": shape.hexdigest()[:16], "edge_table_sha1": table.hexdigest()[:16],
        "class_confidence_min": int(class_llr.min()), "class_confidence_max": int(class_llr.max()),
        "class_confidences_distinct": sorted(int(v) for v in set(class_llr.tolist())),
        "class_confidence_sha1": hashlib.sha1(np.ascontiguousarray(class_llr, dtype=np.int64).tobytes()).hexdigest()[:16],
    }


def puzzle_facts(code: str, sx, sz, layout: str, p: float, w: float, basis: str = "X", rounds: int | None = None,
                 scale: int = 8) -> dict:
    """Only build the puzzle (no test cases, no C): its size and fingerprints. A few seconds."""
    args = argparse.Namespace(code=code, sx=order_text(sx), sz=order_text(sz), rounds=rounds, basis=basis, p=p, scale=scale)
    with patched(layout, w):
        made = riscv_export.prepare(args)
    return {**riscv_export.puzzle_info(made["name"], made["layout"], made["matrix"]), **facts_of(made)}


def export(out: str, code: str, sx, sz, layout: str, p: float, w: float, stuck: int, solved: int, pool: int,
           seed: int = 23, basis: str = "X", rounds: int | None = None, scale: int = 8) -> tuple[dict, dict]:
    """retries_export.export for any layout and idle factor. Returns (info as retries_riscv stores it, extra facts)."""
    args = argparse.Namespace(out=out, code=code, sx=order_text(sx), sz=order_text(sz), rounds=rounds, basis=basis, p=p,
                              scale=scale, stuck=stuck, solved=solved, pool=pool, seed=seed)
    captured: dict = {}
    with patched(layout, w, captured):
        info = retries_export.export(args)
    return info, facts_of(captured)


def build(folder: str) -> None:
    """clang exactly as scripts/retries_riscv.build, but into `folder` (which holds retry_data.h)."""
    sources = [os.path.join(PROJECT, "riscv", name) for name in retries_riscv.SOURCES]
    subprocess.run(["clang", "--target=riscv64-linux-gnu", "-O2", "-static", "-Wall", "-Wextra", "-I", os.path.join(PROJECT, "riscv"),
                    "-I", folder, "-march=rv64gcv", *sources, "-o", os.path.join(folder, "bench_retry")], check=True)


def widest_shape(lanes: int, bits: int) -> tuple[int, int] | None:
    """(register group, retries side by side): as many as fit in register group 4 (the last of retries_riscv.shapes)."""
    found = retries_riscv.shapes(lanes, bits)
    return found[-1] if found else None


def qemu_check(folder: str, bits: int, group: int, blocks: int) -> dict:
    """All test cases, rule "mixed", compared with the Python reference inside bench_retry (mismatches must be 0)."""
    result = retries_riscv.run_bench(["qemu-riscv64", "-cpu", f"rv64,v=true,vlen={bits}", os.path.join(folder, "bench_retry"),
                                   KIND, RULE, str(group), str(blocks)])
    return {"vector_bits": bits, "group": group, "blocks": blocks, "rule": RULE, "status": result.get("status"),
            "mismatches": result.get("mismatches"), "tests": result.get("tests"), "stuck": result.get("stuck"),
            "rescued": result.get("rescued"), "seconds": result["seconds"], **({"output": result["output"]} if "output" in result else {})}


def tests_to_log(info: dict, blocks: int) -> tuple[list[int], list[str]]:
    """retries_riscv.tests_to_log (one solved test + the two stuck tests a retry solves soonest), with a fallback when
    no stuck test is solved by a retry: then the first stuck test is logged whole (every batch, 60 passes each)."""
    notes = []
    tests = retries_riscv.tests_to_log(info, RULE, blocks)
    stuck = [t for t, s in enumerate(info["test_stuck"]) if s]
    logged_stuck = [t for t in tests if info["test_stuck"][t]]
    if not stuck:
        notes.append("no test case on which BP is stuck: rank, spread, batch_* and finish cannot be priced (cost 0.0)")
    elif not logged_stuck:
        tests = tests + stuck[:1]
        notes.append(f"no stuck test is solved by a retry at {blocks} side by side: logged stuck test {stuck[0]} whole; "
                     "'finish' has no unit (cost 0.0)")
    elif len(logged_stuck) < 2:
        notes.append(f"only one stuck test is solved by a retry at {blocks} side by side")
    return tests, notes


def _log_job(job: tuple) -> tuple[dict | None, float]:
    start = time.time()
    log = retries_riscv.log_instructions(job)
    return log, round(time.time() - start, 1)


def price_log(log: dict, chip_key: str, chip: dict) -> dict:
    stage, missing = retries_riscv.stage_costs(log, chip)
    instructions = retries_riscv.stage_instructions(log)
    blocks = log["blocks"]
    retries = len(retries_export.plans()[RULE].ranks)
    batches = math.ceil(retries / blocks)
    worst = retries_riscv.decode_cycles(stage, retries_export.SETTINGS.first_passes, 1, batches,
                                     batches * retries_export.SETTINGS.trial_passes, 0)
    ghz = CLOCK_GHZ.get(chip_key)
    return {
        "chip": chip_key, "chip_name": chip["name"], "vector_bits": chip["vector_bits"], "clock_ghz": ghz,
        "decoder": log["decoder"], "rule": log["rule"], "group": log["group"], "first_group": log["first_group"], "blocks": blocks,
        "logged_tests": log["tests"], "units": log["units"],
        "cycles_per_unit": stage,                      # the dict retries_riscv.decode_cycles wants
        "instructions_per_unit": instructions,
        "cycles_first_pass": stage["first_check"] + stage["first_fault"],
        "cycles_batch_pass": stage["batch_check"] + stage["batch_fault"],
        "unpriced": missing,
        # every pass of the first run and every batch of the table used up, nothing solved
        "worst_case_cycles": worst, "worst_case_microseconds": worst / (ghz * 1000) if ghz else None,
        "microseconds_first_pass": (stage["first_check"] + stage["first_fault"]) / (ghz * 1000) if ghz else None,
        "microseconds_batch_pass": (stage["batch_check"] + stage["batch_fault"]) / (ghz * 1000) if ghz else None,
    }


def compare_with_stored(result: dict, key: str) -> list[dict]:
    """Like with like: the project's stored log of the same decoder, shape and rule, priced by the same function."""
    with open(os.path.join(PROJECT, "results", "retries_riscv.json")) as handle:
        block = json.load(handle)["puzzles"][key]
    timings = cost.load_timings()
    rows = []
    same_puzzle = {name: (block["puzzle"].get(name), result["puzzle"].get(name)) for name in
                   ("name", "rows", "cols", "edges", "lanes", "row_classes", "col_classes", "edge_classes", "shifts", "tests", "stuck",
                    "first_passes", "fewest_candidates")}
    rows.append({"what": "puzzle facts (stored, mine)", "values": same_puzzle,
                 "equal": all(a == b for a, b in same_puzzle.values())})
    rows.append({"what": "per-test reference tables (test_stuck, test_rescued, test_batch_passes, rescued, batch_passes, batches)",
                 "equal": all(block["puzzle"].get(name) == result["puzzle"].get(name) for name in
                              ("test_stuck", "test_rescued", "test_batch_passes", "rescued", "batch_passes", "batches"))})
    for chip_key, mine in result["stage_costs"].items():
        chip = timings["chips"][chip_key]
        log = retries_riscv.find(block["logs"], decoder=KIND, vector_bits=chip["vector_bits"], group=mine["group"], blocks=mine["blocks"], rule=RULE)
        if not log:
            rows.append({"what": f"{chip_key}: no stored log for group {mine['group']}, blocks {mine['blocks']}", "equal": False})
            continue
        stored, _ = retries_riscv.stage_costs(log, chip)
        worst = max(abs(stored[s] - mine["cycles_per_unit"][s]) / stored[s] if stored[s] else abs(mine["cycles_per_unit"][s]) for s in stored)
        mine_log = retries_riscv.find(result["logs"], vector_bits=chip["vector_bits"], group=mine["group"], blocks=mine["blocks"])
        rows.append({
            "what": f"{chip_key}: stage costs, group {mine['group']}, {mine['blocks']} side by side",
            "stored_tests": log["tests"], "my_tests": mine["logged_tests"], "stored_units": log["units"], "my_units": mine["units"],
            "stored": stored, "mine": mine["cycles_per_unit"], "largest_relative_difference": worst,
            "executed_lists_identical": bool(mine_log and mine_log["executed"] == log["executed"]),
            "equal": worst == 0.0,
        })
    return rows


def price(code: str, sx, sz, layout: str, p: float, w: float, *, out: str | None = None, bits=(256, 1024), stuck: int | None = None,
          solved: int | None = None, pool: int | None = None, max_pool: int = 64000, workers: int = 2, log_workers: int = 1,
          basis: str = "X", qemu: bool = True, compare_stored: str | None = None, spike: str = SPIKE, pk: str = PK) -> dict:
    sx, sz = order_text(sx), order_text(sz)
    # test cases as scripts/retries_riscv.PUZZLES chooses them: bb72 16 stuck + 6 solved of 4000, bb144 10 + 4 of 400
    small = code == "bb72"
    stuck = stuck if stuck is not None else (16 if small else 10)
    solved = solved if solved is not None else (6 if small else 4)
    pool = pool if pool is not None else (4000 if small else 400)
    tag = f"{code}_{layout}_{sx}_{sz}_p{p}_w{w:g}" + ("" if basis == "X" else f"_{basis}")
    folder = out or os.path.join(PROJECT, "results", "time_limits", "pricing", tag)
    os.makedirs(folder, exist_ok=True)
    seconds: dict = {}
    problems: list[str] = []
    began = time.time()

    # a. export (the pool of samples grows until BP is stuck on enough of them)
    start = time.time()
    pools = []
    while True:
        pools.append(pool)
        try:
            info, extra = export(os.path.join(folder, "retry_data.h"), code, sx, sz, layout, p, w, stuck, solved, pool, basis=basis)
        except ValueError as error:
            if "empty" not in str(error) or pool * 4 > max_pool:  # min() of no stuck test in retries_export.export
                raise
            problems.append(f"export with a pool of {pool} samples found no stuck test case (retries_export.export raises "
                            f"'{error}'); pool x4")
            pool *= 4
            continue
        if info["stuck"] >= stuck or pool * 4 > max_pool:
            break
        problems.append(f"export with a pool of {pool} samples found only {info['stuck']} of {stuck} stuck test cases; pool x4")
        pool *= 4
    seconds["export"] = round(time.time() - start, 1)
    if info["stuck"] < stuck:
        problems.append(f"only {info['stuck']} of {stuck} stuck test cases in the largest pool tried ({pool})")
    if extra["class_confidence_max"] > 127:  # riscv/minsum.h MS_LIMIT; totals are 16-bit, so this is legal
        problems.append(f"note: a starting confidence of {extra['class_confidence_max']} is above the 8-bit message limit 127 "
                        "(legal: confidences and totals are 16-bit; messages saturate)")
    lanes = info["lanes"]
    print(f"{tag}: exported in {seconds['export']} s: {info['rows']} detectors, {info['cols']} faults, {info['edges']} connections, "
          f"{lanes} lanes, {info['edge_classes']} edge classes, {info['shifts']} shifts; {info['tests']} tests ({info['stuck']} stuck), "
          f"pool {pool}", flush=True)

    # b. build
    start = time.time()
    build(folder)
    seconds["build"] = round(time.time() - start, 1)

    wanted = []
    for b in bits:
        shape = widest_shape(lanes, b)
        if shape is None:
            problems.append(f"{lanes} lanes do not fit in register group 4 at {b} bits")
        else:
            wanted.append((b, *shape))

    # c. QEMU: bit-exact against the Python reference
    checks = []
    if qemu:
        start = time.time()
        with concurrent.futures.ThreadPoolExecutor(workers) as executor:
            checks = list(executor.map(lambda s: qemu_check(folder, *s), wanted))
        seconds["qemu"] = round(time.time() - start, 1)
        for row in checks:
            print(f"  qemu {row['vector_bits']} bits, group {row['group']}, {row['blocks']} side by side: {row['status']}, "
                  f"mismatches {row['mismatches']} of {row['tests']} tests ({row['stuck']} stuck, {row['rescued']} rescued) "
                  f"[{row['seconds']} s]", flush=True)
            if row["status"] != "ok" or row["mismatches"] != 0:
                problems.append(f"QEMU check failed at {row['vector_bits']} bits: {row}")

    # d. Spike: every instruction of a few decodes, by stage
    start = time.time()
    jobs, notes = [], []
    for b, group, blocks in wanted:
        tests, why = tests_to_log(info, blocks)
        notes += [f"{b} bits: {text}" for text in why]
        jobs.append((folder, spike, pk, KIND, b, group, blocks, RULE, tests))
    problems += notes
    if log_workers > 1:
        with concurrent.futures.ProcessPoolExecutor(log_workers) as executor:
            logged = list(executor.map(_log_job, jobs))
    else:
        logged = [_log_job(job) for job in jobs]
    seconds["spike_log"] = round(time.time() - start, 1)
    timings = cost.load_timings()
    logs, stage_costs = [], {}
    for job, (log, took) in zip(jobs, logged):
        b = job[4]
        seconds[f"spike_log_{b}"] = took
        if log is None:
            problems.append(f"Spike log at {b} bits failed (wrong answer, bad status or the trace does not match the log)")
            continue
        logs.append(log)
        chip_key = CHIPS.get(b)
        if chip_key is None:
            problems.append(f"no main processor with {b}-bit vectors")
            continue
        priced = price_log(log, chip_key, timings["chips"][chip_key])
        priced["log_seconds"] = took
        stage_costs[chip_key] = priced
        if priced["unpriced"]:
            problems.append(f"{chip_key}: instructions without a price: {priced['unpriced']}")
    seconds["total"] = round(time.time() - began, 1)

    result = {
        "tag": tag, "folder": folder,
        "settings": {"code": code, "sx": sx, "sz": sz, "layout": layout, "p": p, "w": w,
                     "noise": {"p_cnot": p, "p_idle": w * p, "p_prep": p, "p_meas": p}, "basis": basis, "rule": RULE, "decoder": KIND,
                     "stuck_wanted": stuck, "solved_wanted": solved, "pool": pool, "pools_tried": pools, "seed": 23},
        "puzzle": info, "puzzle_extra": extra, "seconds": seconds, "qemu": checks, "stage_costs": stage_costs,
        "problems": problems, "logs": logs,
    }
    if compare_stored:
        result["stored_comparison"] = compare_with_stored(result, compare_stored)
    with open(os.path.join(folder, "stage_costs.json"), "w") as handle:
        json.dump(result, handle, indent=1)
    show(result)
    return result


def show(result: dict) -> None:
    for chip_key, row in result["stage_costs"].items():
        c = row["cycles_per_unit"]
        print(f"  {row['chip_name']} ({row['vector_bits']} bits, group {row['group']}, {row['blocks']} side by side; logged tests "
              f"{row['logged_tests']}, {row['log_seconds']} s)")
        print(f"    pass of the first run {row['cycles_first_pass']:,.1f} cycles (check {c['first_check']:,.1f} + fault {c['first_fault']:,.1f})"
              f" = {row['microseconds_first_pass']:.2f} us;  pass of a batch {row['cycles_batch_pass']:,.1f} cycles "
              f"(check {c['batch_check']:,.1f} + fault {c['batch_fault']:,.1f}) = {row['microseconds_batch_pass']:.2f} us")
        print("    once: " + ", ".join(f"{name} {c[name]:,.0f}" for name in ("first_setup", "first_guess", "rank", "spread", "batch_setup", "finish")))
        print(f"    worst case (100 passes + every batch x 60 passes): {row['worst_case_cycles']:,.0f} cycles = "
              f"{row['worst_case_microseconds']:,.0f} us;  unpriced: {row['unpriced'] or 'none'}")
    for row in result.get("stored_comparison", []):
        if "largest_relative_difference" in row:
            print(f"  stored vs mine, {row['what']}: largest relative difference {row['largest_relative_difference']:.2e}; "
                  f"same logged tests: {row['stored_tests'] == row['my_tests']}; identical instruction lists: {row['executed_lists_identical']}")
        else:
            print(f"  stored vs mine, {row['what']}: {'equal' if row['equal'] else 'DIFFERENT'}")
    print(f"  seconds: {result['seconds']}")
    for text in result["problems"]:
        print("  PROBLEM:", text)
    print(f"  saved {os.path.join(result['folder'], 'stage_costs.json')}", flush=True)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--code", default="bb72")
    parser.add_argument("--sx", default="-143502", help="X-check gate order, '-' = rest (default: published)")
    parser.add_argument("--sz", default="350124-", help="Z-check gate order (default: published)")
    parser.add_argument("--layout", default="native", choices=["native", "common"])
    parser.add_argument("--p", type=float, default=0.003)
    parser.add_argument("--w", type=float, default=1.0, help="idle error = w * p")
    parser.add_argument("--bits", type=int, nargs="*", default=[256, 1024])
    parser.add_argument("--stuck", type=int, default=None)
    parser.add_argument("--solved", type=int, default=None)
    parser.add_argument("--pool", type=int, default=None)
    parser.add_argument("--max-pool", type=int, default=64000)
    parser.add_argument("--workers", type=int, default=2, help="QEMU checks at a time")
    parser.add_argument("--log-workers", type=int, default=1, help="Spike logs at a time (each keeps two cores busy)")
    parser.add_argument("--basis", default="X", choices=["X", "Z"], help="memory experiment (the project prices X only)")
    parser.add_argument("--no-qemu", action="store_true")
    parser.add_argument("--facts-only", action="store_true", help="only build the puzzle and print its size and fingerprints")
    parser.add_argument("--compare-stored", default=None, help="key in results/retries_riscv.json, e.g. bb72")
    parser.add_argument("--out", default=None)
    args = parser.parse_args()
    if args.facts_only:
        print(json.dumps(puzzle_facts(args.code, args.sx, args.sz, args.layout, args.p, args.w, args.basis), indent=1))
        return
    price(args.code, args.sx, args.sz, args.layout, args.p, args.w, out=args.out, bits=tuple(args.bits), stuck=args.stuck,
          solved=args.solved, pool=args.pool, max_pool=args.max_pool, workers=args.workers, log_workers=args.log_workers,
          basis=args.basis, qemu=not args.no_qemu, compare_stored=args.compare_stored)


if __name__ == "__main__":
    main()
