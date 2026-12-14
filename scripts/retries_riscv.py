"""The retry decoder on RISC-V: build it, check it, count its instructions and estimate its time.

For each puzzle below this script
  1. writes the puzzle, the retry tables and test cases as a C header (scripts/retries_export.py) and
     builds riscv/bench_retry.c with clang,
  2. runs the decoder under QEMU at four vector lengths, for every register group, every rule and
     every number of retries side by side, and checks each answer against the Python reference,
  3. runs both versions (standard slides, custom instruction) under Spike, checks again and reads the
     processor's instruction counter for each stage of a decode,
  4. logs every instruction of a few decodes and prices each stage with the measured timings of real
     processors (das/cost.py),
  5. combines the prices with the pass statistics of scripts/retries_simulate.py into an average and a
     worst-case decode time.

Results go to results/retries_riscv.json and results/retries_riscv.md.

Needs: clang with the RISC-V target, the riscv64 cross libraries, qemu-riscv64, Spike and pk (give
their paths with --spike and --pk, or the environment variables SPIKE and PK), and the Spike add-on
built by scripts/timing.py (riscv/build/libtorus.so).

Usage:
    python scripts/retries_riscv.py run --spike /path/to/spike --pk /path/to/pk
    python scripts/retries_riscv.py report
"""
import argparse
import collections
import concurrent.futures
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import time

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.join(ROOT, "scripts"))
import riscv_decoder  # noqa: E402
import timing  # noqa: E402
import retries_export  # noqa: E402
from das import cost  # noqa: E402

RESULTS_JSON = os.path.join(ROOT, "results", "retries_riscv.json")
RESULTS_MD = os.path.join(ROOT, "results", "retries_riscv.md")
SIMULATION_JSON = os.path.join(ROOT, "results", "retries_simulation.json")
BUILD = riscv_decoder.BUILD
VECTOR_BITS = (128, 256, 512, 1024)
GROUPS = (1, 2, 4)
KINDS = ("slide", "torus")
RULES = retries_export.RULES
SOURCES = ("bench_retry.c", "minsum_retry.c", "minsum_retry_torus.c", "retry_marks.c")
SECTIONS = ("outside", "first_setup", "first_check", "first_fault", "first_guess", "rank", "spread",
            "batch_setup", "batch_check", "batch_fault", "finish")

# key: (label, export settings). The error rate only sets the starting confidences and the test cases.
# The same three puzzles as in the RISC-V decoder study (scripts/riscv_decoder.py), whose plain decoders are the baseline.
PUZZLES = {
    "bb72": ("72-qubit code, published order", {"code": "bb72", "p": 0.003, "stuck": 16, "solved": 6, "pool": 4000}),
    "bb144": ("144-qubit code, published order", {"code": "bb144", "p": 0.004, "stuck": 10, "solved": 4, "pool": 400}),
    "bb144_small": ("144-qubit code, smaller-puzzle order",
                    {"code": "bb144", "sx": "-051423", "sz": "051423-", "p": 0.004, "stuck": 10, "solved": 4, "pool": 400}),
}
# the simulated runs (scripts/retries_simulate.py) that belong to each puzzle: code, gate order, error rates
SIMULATED = {
    "bb72": ("bb72", "published", (0.003, 0.001)),
    "bb144": ("bb144", "published", (0.003, 0.004)), "bb144_small": ("bb144", "smaller puzzle", (0.003, 0.004)),
}


# --------------------------------------------------------------------------
# build and check
# --------------------------------------------------------------------------
def build(key: str) -> dict:
    settings = PUZZLES[key][1]
    folder = os.path.join(BUILD, "retry_" + key)
    os.makedirs(folder, exist_ok=True)
    args = argparse.Namespace(
        out=os.path.join(folder, "retry_data.h"), code=settings["code"], sx=settings.get("sx"), sz=settings.get("sz"),
        rounds=None, basis="X", p=settings["p"], scale=8, stuck=settings["stuck"], solved=settings["solved"],
        pool=settings["pool"], seed=23,
    )
    info = retries_export.export(args)
    sources = [os.path.join(ROOT, "riscv", name) for name in SOURCES]
    subprocess.run(["clang", "--target=riscv64-linux-gnu", "-O2", "-static", "-Wall", "-Wextra", "-I", os.path.join(ROOT, "riscv"),
                    "-I", folder, "-march=rv64gcv", *sources, "-o", os.path.join(folder, "bench_retry")], check=True)
    return info


def first_group(lanes: int, bits: int) -> int | None:
    """The smallest register group that holds one puzzle's lanes (8-bit lanes)."""
    return next((g for g in GROUPS if g * bits // 8 >= lanes), None)


def shapes(lanes: int, bits: int) -> list[tuple[int, int]]:
    """(register group, retries side by side) worth running at this vector length: one retry at a time in
    the first run's register group, and as many as fit in every register group."""
    first = first_group(lanes, bits)
    if first is None:
        return []
    out = [(first, 1)]
    for group in GROUPS:
        most = min(group * bits // 8 // lanes, retries_export.BLOCK_OPTIONS)
        if most >= 1 and (group, most) not in out:
            out.append((group, most))
    return out


def run_bench(command: list, timeout: int = 3600) -> dict:
    start = time.time()
    try:
        done = subprocess.run(command, capture_output=True, text=True, timeout=timeout)
        result = riscv_decoder.fields(riscv_decoder.last_line(done.stdout))
        if not result.get("status"):
            result = {"status": "failed", "output": (done.stdout + done.stderr)[-300:]}
    except subprocess.TimeoutExpired:
        result = {"status": "timeout"}
    result.pop("trace", None)
    result["seconds"] = round(time.time() - start, 1)
    return result


def check_with_qemu(key: str, lanes: int, workers: int) -> list[dict]:
    program = os.path.join(BUILD, "retry_" + key, "bench_retry")
    jobs = []
    for bits in VECTOR_BITS:
        wanted = [(group, blocks, rule) for group, blocks in shapes(lanes, bits) for rule in RULES]
        if bits == VECTOR_BITS[-1]:  # and every number of retries side by side in the largest registers
            most = min(4 * bits // 8 // lanes, retries_export.BLOCK_OPTIONS)
            wanted += [(4, blocks, rule) for blocks in range(1, most) for rule in ("one", "mixed") if (4, blocks) not in shapes(lanes, bits)]
        for group, blocks, rule in wanted:
            jobs.append(({"vector_bits": bits, "group": group, "blocks": blocks, "rule": rule},
                         ["qemu-riscv64", "-cpu", f"rv64,v=true,vlen={bits}", program, "slide", rule, str(group), str(blocks)]))
    with concurrent.futures.ThreadPoolExecutor(workers) as pool:
        results = list(pool.map(lambda job: run_bench(job[1]), jobs))
    return [{**what, "status": r.get("status"), "mismatches": r.get("mismatches"), "tests": r.get("tests"), "seconds": r["seconds"]}
            for (what, _), r in zip(jobs, results)]


def check_with_spike(key: str, lanes: int, spike: str, pk: str, workers: int) -> list[dict]:
    program = os.path.join(BUILD, "retry_" + key, "bench_retry")
    jobs = []
    for kind in KINDS:
        for bits in VECTOR_BITS:
            for group, blocks in shapes(lanes, bits):
                for rule in RULES:
                    jobs.append(({"decoder": kind, "vector_bits": bits, "group": group, "blocks": blocks, "rule": rule},
                                 [spike, *timing.spike_options(), f"--isa=rv64gcv_zicntr_zvl{bits}b", pk, program, kind, rule,
                                  str(group), str(blocks), "count"]))
    with concurrent.futures.ThreadPoolExecutor(workers) as pool:
        results = list(pool.map(lambda job: run_bench(job[1]), jobs))
    return [{**r, **what} for (what, _), r in zip(jobs, results)]


# --------------------------------------------------------------------------
# instruction logs
# --------------------------------------------------------------------------
def tests_to_log(info: dict, rule: str, blocks: int) -> list[int]:
    """A few test cases that pass through every stage without running for long: one that BP solves and the
    two stuck ones that a retry solves soonest."""
    stuck = info["test_stuck"]
    solved = [t for t, s in enumerate(stuck) if not s][:1]
    rescued = [t for t, s in enumerate(stuck) if s and info["test_rescued"][rule][blocks - 1][t]]
    rescued.sort(key=lambda t: info["test_batch_passes"][rule][blocks - 1][t])
    return solved + rescued[:2]


def log_instructions(job: tuple) -> dict | None:
    """Every instruction of a few decodes, sorted by the stage of the decode it belongs to."""
    folder, spike, pk, kind, bits, group, blocks, rule, tests = job
    command = [spike, "-l", *timing.spike_options(), f"--isa=rv64gcv_zicntr_zvl{bits}b", pk, os.path.join(folder, "bench_retry"),
               kind, rule, str(group), str(blocks), "count", ",".join(str(t) for t in tests)]
    segments: list[collections.Counter] = []
    current = None
    vtype = (8, 1.0)
    with tempfile.TemporaryFile("w+") as printed:
        process = subprocess.Popen(command, stderr=subprocess.PIPE, stdout=printed, text=True)
        for line in process.stderr:
            if not line.startswith("core"):
                continue
            part = line.split(None, 5)
            if len(part) < 5:
                continue
            address = part[2]
            if address[2:10] != "00000000" or address[10] >= "8":  # the kernel, not the program
                continue
            name = part[4]
            operands = part[5] if len(part) > 5 else ""
            if name == "csrr" and operands.rstrip().endswith("instret"):
                current = collections.Counter()
                segments.append(current)
                continue
            if current is None:
                continue
            if name.startswith("vset"):
                found = re.search(r"e(\d+), m(f?)(\d+)", operands)
                if found:
                    size = int(found.group(3))
                    vtype = (int(found.group(1)), 1 / size if found.group(2) else float(size))
            current[(name, vtype, operands.rstrip().endswith("v0.t"))] += 1
        process.wait()
        printed.seek(0)
        line = riscv_decoder.last_line(printed.read())
    result = riscv_decoder.fields(line)
    trace = result.get("trace", "")
    if result.get("status") != "ok" or result.get("mismatches") != 0 or result.get("trace_full") or len(trace) != len(segments):
        return None
    stages = {name: collections.Counter() for name in SECTIONS}
    entries = dict.fromkeys(SECTIONS, 0)
    batches = 0
    before = None
    for letter, segment in zip(trace, segments):
        name = SECTIONS[ord(letter) - ord("A")]
        stages[name].update(segment)
        entries[name] += 1
        batches += name == "batch_check" and before == "batch_setup"
        before = name
    return {
        "decoder": kind, "vector_bits": bits, "group": group, "first_group": result["first_group"], "blocks": blocks, "rule": rule,
        "tests": tests,
        # how often each stage happened in the logged decodes
        "units": {"decodes": entries["first_setup"], "first_sweeps": entries["first_check"], "first_passes": entries["first_fault"],
                  "stuck": entries["rank"], "batches": batches, "batch_sweeps": entries["batch_check"],
                  "batch_passes": entries["batch_fault"], "rescued": entries["finish"]},
        "executed": {name: sorted([n, masked, sew, lmul, count] for (n, (sew, lmul), masked), count in counter.items())
                     for name, counter in stages.items() if name != "outside"},
    }


# What one "unit" of each stage is, to turn a stage's instructions into a cost per unit.
UNIT_OF = {"first_setup": "decodes", "first_check": "first_sweeps", "first_fault": "first_passes", "first_guess": "decodes",
           "rank": "stuck", "spread": "stuck", "batch_setup": "batches", "batch_check": "batch_sweeps",
           "batch_fault": "batch_passes", "finish": "rescued"}


def stage_costs(log: dict, chip: dict, rotate: str = "two slides", plain: float | None = None) -> tuple[dict, dict]:
    """(cycles per unit of each stage, instructions without a price)."""
    out, missing = {}, {}
    for stage, entries in log["executed"].items():
        units = log["units"][UNIT_OF[stage]]
        cycles, unpriced = cost.cycles_of(chip, entries, rotate, plain)
        out[stage] = cycles / units if units else 0.0
        missing.update(unpriced)
    return out, missing


def stage_instructions(log: dict) -> dict:
    return {stage: (sum(e[4] for e in entries) / log["units"][UNIT_OF[stage]] if log["units"][UNIT_OF[stage]] else 0.0)
            for stage, entries in log["executed"].items()}


def decode_cycles(c: dict, first_passes: float, stuck: float, batches: float, batch_passes: float, rescued: float) -> float:
    """Cycles of a decode from the cost of each stage and how often each stage happens (averages or a worst case).
    A BP run of n passes makes n + 1 sweeps over the detectors: the last one only finds out that the guess fits."""
    return (c["first_setup"] + c["first_guess"] + (first_passes + 1) * c["first_check"] + first_passes * c["first_fault"]
            + stuck * (c["rank"] + c["spread"]) + batches * (c["batch_setup"] + c["batch_check"])
            + batch_passes * (c["batch_check"] + c["batch_fault"]) + rescued * c["finish"])


# --------------------------------------------------------------------------
# run
# --------------------------------------------------------------------------
def load() -> dict:
    if os.path.exists(RESULTS_JSON):
        with open(RESULTS_JSON) as handle:
            return json.load(handle)
    return {"puzzles": {}}


def save(data: dict) -> None:
    with open(RESULTS_JSON, "w") as handle:
        json.dump(data, handle, indent=1)


def run(args) -> None:
    if not (args.spike and args.pk):
        sys.exit("Spike and pk are needed (--spike, --pk)")
    if not os.path.exists(timing.EXTENSION):
        timing.build_extension(args.spike)
    data = load()
    timings = cost.load_timings()
    data["chips"] = {key: {"name": chip["name"], "vector_bits": chip["vector_bits"]} for key, chip in timings["chips"].items()}
    data["settings"] = {"first_passes": retries_export.SETTINGS.first_passes, "trial_passes": retries_export.SETTINGS.trial_passes,
                        "candidates": retries_export.SETTINGS.candidates,
                        "plans": {key: {"name": plan.name, "retries": len(plan.ranks)} for key, plan in retries_export.plans().items()}}
    priced_bits = sorted({chip["vector_bits"] for chip in timings["chips"].values()})
    for key in args.only:
        label = PUZZLES[key][0]
        start = time.time()
        print(f"{key}: building", flush=True)
        info = build(key)
        block = {"label": label, "puzzle": info}
        lanes = info["lanes"]
        if "qemu" in args.steps:
            block["qemu"] = check_with_qemu(key, lanes, args.workers)
            ran = [r for r in block["qemu"] if r["status"] == "ok"]
            print(f"  qemu: {len(ran)} of {len(block['qemu'])} runs ok, {sum(r['mismatches'] != 0 for r in ran)} with wrong answers "
                  f"[{time.time() - start:.0f} s]", flush=True)
        if "spike" in args.steps:
            block["spike"] = check_with_spike(key, lanes, args.spike, args.pk, args.workers)
            ran = [r for r in block["spike"] if r["status"] == "ok"]
            print(f"  spike: {len(ran)} of {len(block['spike'])} runs ok, {sum(r['mismatches'] != 0 for r in ran)} with wrong answers "
                  f"[{time.time() - start:.0f} s]", flush=True)
        if "log" in args.steps:
            folder = os.path.join(BUILD, "retry_" + key)
            jobs = [(folder, args.spike, args.pk, kind, bits, group, blocks, rule, tests_to_log(info, rule, blocks))
                    for kind in KINDS for bits in priced_bits for group, blocks in shapes(lanes, bits) for rule in ("one", "mixed")]
            with concurrent.futures.ProcessPoolExecutor(args.workers) as pool:
                logs = list(pool.map(log_instructions, jobs))
            block["logs"] = [log for log in logs if log is not None]
            print(f"  instruction logs: {len(block['logs'])} of {len(jobs)} [{time.time() - start:.0f} s]", flush=True)
        kept = data["puzzles"].get(key, {})
        kept.update(block)
        data["puzzles"][key] = kept
        save(data)
    report()


# --------------------------------------------------------------------------
# report
# --------------------------------------------------------------------------
def find(rows: list, **wanted) -> dict | None:
    for row in rows:
        if all(row.get(k) == v for k, v in wanted.items()):
            return row
    return None


def report() -> None:
    import retries_riscv_report
    retries_riscv_report.write(load())
    print("wrote", RESULTS_MD)


def main() -> None:
    parser = argparse.ArgumentParser()
    sub = parser.add_subparsers(dest="command", required=True)
    r = sub.add_parser("run")
    r.add_argument("--only", nargs="*", default=list(PUZZLES), choices=list(PUZZLES))
    r.add_argument("--steps", nargs="*", default=["qemu", "spike", "log"], choices=["qemu", "spike", "log"])
    r.add_argument("--workers", type=int, default=os.cpu_count() or 1)
    r.add_argument("--spike", default=os.environ.get("SPIKE") or shutil.which("spike"))
    r.add_argument("--pk", default=os.environ.get("PK") or shutil.which("pk"))
    sub.add_parser("report")
    args = parser.parse_args()
    if args.command == "run":
        run(args)
    else:
        report()


if __name__ == "__main__":
    main()
