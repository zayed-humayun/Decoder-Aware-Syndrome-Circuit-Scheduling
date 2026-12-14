"""The rescue stage on RISC-V.

Until here the rescue stage ran in Python only, and its time was an estimate ("priced as retry passes"). This script
builds it for RISC-V vectors (riscv/minsum_rescue.c), checks it bit for bit against the Python reference
(das/rescue.py, decode_as_chip) and measures what it costs, instruction by instruction, the way the retry and time-limit studies
measured the retry decoder.

    export   for a condition of the time-limit study (results/time_limits/<condition>): write its puzzle, the retry tables and
             test cases as a C header. The test cases are stored runs of that condition, simulated again from
             their seeds: runs that no retry solves (the rescue stage's own cases), stuck runs a retry solves,
             and runs BP solves. For each test case and each policy (rescue at the end, early, both) the header
             holds what the reference answers for 1 to 16 chains side by side.
    check    build riscv/bench_rescue.c with clang and run every test case under QEMU at 256 and 1024 bits, every
             policy: the decoder must agree with the reference on every number, the answer included.
    price    log every executed instruction of a few decodes under Spike, stage by stage, and price each stage with
             the measured instruction timings of the SpacemiT X60 and A100 (das/cost.py).
    report   results/rescue_riscv.md and results/rescue_riscv/riscv.json.

Needs clang with the RISC-V target, qemu-riscv64, and for `price` Spike and pk (SPIKE and PK, or --spike/--pk).
"""
import argparse
import collections
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import time

import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import riscv_export  # noqa: E402
import riscv_decoder  # noqa: E402
import retries_export  # noqa: E402
import retries_riscv  # noqa: E402
import time_limits as link  # noqa: E402
import time_limits_report as nine  # noqa: E402
import rescue_study as ten  # noqa: E402
from riscv_export import c_array  # noqa: E402
from retries_export import c_table, candidate_hash, plan_source, plans  # noqa: E402
from retries import seed_of  # noqa: E402
from time_limits import ROOT, SETTINGS, UNUSABLE  # noqa: E402

from das import cost, quantize_priors  # noqa: E402
from das.minsum import guess_hash  # noqa: E402
from das.rescue import AT_THE_END, BOTH, EARLY, decode_as_chip  # noqa: E402
from das.retry import RetryDecoder  # noqa: E402

OUT = os.environ.get("RISCV_OUT") or os.path.join(ROOT, "results", "rescue_riscv")
BUILD = os.path.join(ROOT, "riscv", "build")
POLICIES = {"end": AT_THE_END, "early": EARLY, "both": BOTH}
BLOCK_OPTIONS = 16
SOURCES = ("bench_rescue.c", "minsum_rescue.c", "retry_marks.c")
SECTIONS = retries_riscv.SECTIONS + ("keep_first", "keep_batch", "left_lone", "left_batch", "lone_setup", "lone_check", "lone_fault",
                                  "chains_setup", "chains_check", "chains_fault", "widen", "seen", "rescue_finish")
CHIPS = {256: "spacemit_x60", 1024: "spacemit_a100"}
CLOCK_GHZ = {"spacemit_x60": 1.6, "spacemit_a100": 2.1}
FIELDS = ("converged", "winner", "batches", "batch_passes", "kept", "stage", "chain", "round", "lone_batches", "lone_passes",
          "wide_batches", "wide_passes", "guess_hash")
CTYPE = {"guess_hash": "uint32_t", "batch_passes": "int32_t", "lone_passes": "int32_t", "wide_passes": "int32_t"}


# --------------------------------------------------------------------------
# export
# --------------------------------------------------------------------------
def folder_of(name: str, basis: str) -> str:
    return os.path.join(BUILD, f"rescue_{name}_{basis}")


def syndromes_of(circuit, facts: dict, basis_number: int, runs: list) -> dict:
    """The detectors of stored runs of one basis, simulated again from their seeds: {run number within the basis: detectors}."""
    per_basis, chunk = facts["shots_per_basis"], facts["chunk"]
    sizes = [chunk] * (per_basis // chunk) + ([per_basis % chunk] if per_basis % chunk else [])
    out, sampled = {}, {}
    for run in runs:
        index = run // chunk
        if index not in sampled:
            sampled[index] = circuit.compile_detector_sampler(seed=seed_of(facts["seed"] * 2 + basis_number, index)).sample(sizes[index]).astype(np.uint8)
        out[run] = sampled[index][run % chunk]
    return out


def choose_runs(record: dict, facts: dict, found: dict | None, table: str, basis_number: int, wanted: dict) -> dict:
    """Run numbers (within the basis) of the test cases, by kind.

    no_answer: no retry fits and no rescue chain either;  late: no retry fits, a chain fits but none in its first leftover run;
    rescued: no retry fits, a chain fits in its first leftover run;  retry: BP is stuck and a retry fits;  solved: BP fits."""
    per_basis = facts["shots_per_basis"]
    mine = lambda runs: [int(run) - basis_number * per_basis for run in runs if record["basis"][run] == basis_number]  # noqa: E731
    rows, unsolved = ten.unsolved_of(record, table)
    kinds: dict = {"no_answer": [], "late": [], "rescued": []}
    if found is not None:
        if not np.array_equal(found["runs"], unsolved):
            raise RuntimeError("the rescue record is not of these runs")
        for at, run in enumerate(unsolved):
            fits = found["fits"][at]
            tries = (found["round_passes"][at] != ten.NOT_RUN).sum(axis=1)
            kind = "no_answer" if not fits.any() else ("late" if tries[fits].min() > 1 else "rescued")
            kinds[kind].append(run)
    else:
        kinds["rescued"] = list(unsolved)
    is_unsolved = np.zeros(len(record["passes"]), dtype=bool)
    is_unsolved[unsolved] = True
    kinds["retry"] = [run for run in record["stuck_at"] if not is_unsolved[run]]
    kinds["solved"] = np.flatnonzero(record["fits"]).tolist()
    return {kind: mine(runs)[:wanted.get(kind, 0)] for kind, runs in kinds.items()}


def export(args) -> dict:
    name = link.condition_name(args.code, args.layout, args.order, args.p, args.idle)
    record, facts = link.load(name)
    table = nine.TABLE[args.code]
    basis_number = "XZ".index(args.basis)
    _, circuit, puzzle, lay = link.build(args.code, args.layout, args.order, args.p, args.idle, args.basis)
    matrix = lay.check_matrix()
    llr = quantize_priors(puzzle.priors()[lay.col_order])
    retry = RetryDecoder(matrix, llr, SETTINGS)
    plan = plans()[table]
    wanted = {"no_answer": args.no_answer, "late": args.late, "rescued": args.rescued, "retry": args.retry, "solved": args.solved}
    chosen = choose_runs(record, facts, ten.load(name), table, basis_number, wanted)
    runs = [run for kind in ("rescued", "late", "no_answer", "retry", "solved") for run in chosen[kind]]
    kind_of = [kind for kind in ("rescued", "late", "no_answer", "retry", "solved") for _ in chosen[kind]] + ["nothing fired"]
    sampled = syndromes_of(circuit, facts, basis_number, runs)
    detectors = np.vstack([sampled[run] for run in runs] + [np.zeros(matrix.shape[0], dtype=np.uint8)])
    tests = len(detectors)

    shape = (len(POLICIES), BLOCK_OPTIONS, tests)
    tables = {field: np.zeros(shape, dtype=np.int64) for field in FIELDS}
    first_passes, first_converged, candidates, hashes = [], [], [], []
    for t, syndrome in enumerate(detectors):
        cache: dict = {}
        for which, policy in enumerate(POLICIES.values()):
            for blocks in range(1, BLOCK_OPTIONS + 1):
                run = decode_as_chip(retry, syndrome, plan, blocks, policy, cache)
                if run.fits and ((matrix @ run.guess.astype(np.int32)) & 1 != syndrome).any():
                    raise RuntimeError("an answer of the reference does not explain its puzzle")
                values = {"converged": run.fits, "winner": run.winner, "batches": len(run.batch_passes), "batch_passes": sum(run.batch_passes),
                          "kept": run.kept, "stage": run.stage, "chain": run.chain, "round": run.round, "lone_batches": run.lone_batches,
                          "lone_passes": run.lone_passes, "wide_batches": run.wide_batches, "wide_passes": run.wide_passes,
                          "guess_hash": guess_hash(run.guess)}
                for field in FIELDS:
                    tables[field][which, blocks - 1, t] = values[field]
        guess, passes, fits, flips = cache["first"]
        first_passes.append(int(passes))
        first_converged.append(int(fits))
        ranked = link.candidate_faults(flips, SETTINGS.candidates) if not fits else np.zeros(0, dtype=np.int64)
        candidates.append(len(ranked))
        hashes.append(candidate_hash(ranked) if not fits else 0)

    every = plans()
    keys = list(every)
    packed = np.packbits(detectors, axis=1, bitorder="little")
    after = sorted({k for policy in POLICIES.values() for k in policy.stages})
    policy_rows = "".join(
        f'    {{"{key}", {len(policy.stages)}, rs_after, {policy.early.passes}, {policy.early.rounds}, '
        f"{policy.final.passes if policy.final else 0}, {policy.final.rounds if policy.final else 0}}},\n" for key, policy in POLICIES.items())
    for policy in POLICIES.values():
        if policy.stages and list(policy.stages) != after:
            raise ValueError("every policy with early stages must have the same ones")
    folder = folder_of(name, args.basis)
    os.makedirs(folder, exist_ok=True)
    parts = [
        f"/* Generated by scripts/rescue_riscv.py export. Condition {name} of the time-limit study, {args.basis} experiment. */\n",
        '#include "minsum.h"\n#include "retry.h"\n#include "rescue.h"\n',
        f'#define PUZZLE_NAME "{name}_{args.basis}"\n#define RT_TEST_COUNT {tests}\n#define RS_BLOCK_OPTIONS {BLOCK_OPTIONS}\n'
        f"#define RS_TABLE {keys.index(table)}\n#define RS_POLICY_COUNT {len(POLICIES)}\n",
        *riscv_export.puzzle_arrays(lay, matrix, llr, quantize_priors(lay.priors)),
        *(plan_source(key, every[key]) for key in keys),
        "static const rt_plan RT_PLANS[] = {\n" + "".join(
            f'    {{"{every[key].name}", {len(every[key].ranks)}, plan_{key}_ptr, plan_{key}_rank, plan_{key}_max, '
            f"{SETTINGS.candidates}, {SETTINGS.first_passes}, {SETTINGS.trial_passes}}},\n" for key in keys) + "};\n",
        c_array("uint8_t", "rs_after", after or [0]),
        "static const rs_policy RS_POLICIES[] = {\n" + policy_rows + "};\n",
        f"static const uint8_t rt_syndrome[RT_TEST_COUNT][{packed.shape[1]}] = {{\n"
        + "".join("    {" + ", ".join(str(int(v)) for v in row) + "},\n" for row in packed) + "};\n",
        c_array("int16_t", "rt_first_passes", first_passes),
        c_array("uint8_t", "rt_first_converged", first_converged),
        c_array("int16_t", "rt_candidates", candidates),
        c_array("uint32_t", "rt_candidate_hash", hashes, per_line=8),
        *(c_table(CTYPE.get(field, "int16_t"), "rs_" + field, tables[field]) for field in FIELDS),
    ]
    with open(os.path.join(folder, "rescue_data.h"), "w") as handle:
        handle.write("\n".join(parts))
    info = {"condition": name, "basis": args.basis, "table": table, "tests": tests, "kinds": kind_of, "runs": runs,
            "rows": int(matrix.shape[0]), "cols": int(matrix.shape[1]), "edges": int(matrix.nnz), "lanes": int(lay.lanes),
            "row_classes": int(lay.row_classes), "col_classes": int(lay.col_classes), "edge_classes": int(lay.edge_classes),
            "first_converged": first_converged, "first_passes": first_passes,
            "reference": {key: {field: tables[field][which].tolist() for field in FIELDS if field != "guess_hash"}
                          for which, key in enumerate(POLICIES)}}
    with open(os.path.join(folder, "info.json"), "w") as handle:
        json.dump(info, handle)
    return info


# --------------------------------------------------------------------------
# build and check
# --------------------------------------------------------------------------
def build(folder: str) -> None:
    sources = [os.path.join(ROOT, "riscv", source) for source in SOURCES]
    subprocess.run(["clang", "--target=riscv64-linux-gnu", "-O2", "-static", "-Wall", "-Wextra", "-I", os.path.join(ROOT, "riscv"),
                    "-I", folder, "-march=rv64gcv", *sources, "-o", os.path.join(folder, "bench_rescue")], check=True)


def load_info(folder: str) -> dict:
    with open(os.path.join(folder, "info.json")) as handle:
        return json.load(handle)


def qemu(folder: str, bits: int, policy: str, group: int, blocks: int) -> dict:
    result = retries_riscv.run_bench(["qemu-riscv64", "-cpu", f"rv64,v=true,vlen={bits}", os.path.join(folder, "bench_rescue"),
                                   policy, str(group), str(blocks)])
    return {"vector_bits": bits, "policy": policy, "group": group, "blocks": blocks, **result}


def check(args) -> list:
    name = link.condition_name(args.code, args.layout, args.order, args.p, args.idle)
    folder = folder_of(name, args.basis)
    build(folder)
    lanes = load_info(folder)["lanes"]
    rows = []
    for bits in args.bits:
        shapes = retries_riscv.shapes(lanes, bits) if args.every_shape else retries_riscv.shapes(lanes, bits)[-1:]
        for group, blocks in shapes:
            for policy in POLICIES:
                row = qemu(folder, bits, policy, group, blocks)
                rows.append(row)
                print(f"  qemu {bits} bits, group {group}, {blocks} side by side, {policy}: {row.get('status')}, mismatches {row.get('mismatches')} "
                      f"of {row.get('tests')} tests ({row.get('stuck')} stuck: {row.get('by_retry')} by a retry, {row.get('by_rescue')} by rescue, "
                      f"{row.get('unsolved')} unsolved) [{row['seconds']} s]" + (f" first wrong test {row.get('first_wrong')}" if row.get("mismatches") else "")
                      + (f" {row.get('output')}" if row.get("status") != "ok" else ""), flush=True)
    os.makedirs(OUT, exist_ok=True)
    with open(os.path.join(OUT, f"check_{name}_{args.basis}.json"), "w") as handle:
        json.dump(rows, handle, indent=1)
    return rows


# --------------------------------------------------------------------------
# price: every instruction of a few decodes, by stage (Spike)
# --------------------------------------------------------------------------
AS_BUILT = retries_riscv.SECTIONS[1:]  # the retry decoder's stages
RESCUE = SECTIONS[len(retries_riscv.SECTIONS):]  # what the rescue stage adds
KEEPING = ("keep_first", "keep_batch")  # paid by every stuck decode, also one that a retry solves


def log_decodes(folder: str, spike: str, pk: str, bits: int, group: int, blocks: int, policy: str, tests: list) -> list | None:
    """Every instruction of the chosen test decodes, per decode and stage (as retries_riscv.log_instructions reads Spike's log)."""
    command = [spike, "-l", f"--isa=rv64gcv_zicntr_zvl{bits}b", pk, os.path.join(folder, "bench_rescue"), policy, str(group), str(blocks),
               "count", ",".join(str(t) for t in tests)]
    segments: list = []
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
        result = riscv_decoder.fields(riscv_decoder.last_line(printed.read()))
    trace = result.get("trace", "")
    if result.get("status") != "ok" or result.get("mismatches") != 0 or result.get("trace_full") or len(trace) != len(segments):
        return None
    decodes: list = []
    before = None
    for letter, segment in zip(trace, segments):
        name = SECTIONS[ord(letter) - ord("A")]
        if name == "first_setup":
            decodes.append({"test": tests[len(decodes)], "stages": {section: collections.Counter() for section in SECTIONS[1:]},
                            "entries": dict.fromkeys(SECTIONS[1:], 0), "chain_batches": 0})
        if name != "outside":
            decodes[-1]["stages"][name].update(segment)
            decodes[-1]["entries"][name] += 1
            decodes[-1]["chain_batches"] += name == "chains_check" and before == "chains_setup"
        before = name
    for decode in decodes:
        decode["executed"] = {section: sorted([n, masked, sew, lmul, count] for (n, (sew, lmul), masked), count in counter.items())
                              for section, counter in decode.pop("stages").items()}
    return decodes


def estimate_cycles(c: dict, reference: dict) -> dict:
    """What the tables of the rescue study charge for a decode, from the retry decoder's stage prices (c) and the reference's counts.

    as_built: scripts/retries_riscv.decode_cycles. rescue: scripts/rescue_study.rescue_cycles for batches of chains and
    scripts/rescue_early.decoder_times for a lone chain."""
    as_built = retries_riscv.decode_cycles(c, reference["first_passes"], reference["stuck"], reference["batches"], reference["batch_passes"],
                                        reference["winner"] >= 0)
    rescue = (reference["wide_batches"] * (c["batch_setup"] + 2 * c["batch_check"]) + reference["wide_passes"] * (c["batch_check"] + c["batch_fault"])
              + reference["lone_batches"] * (c["first_setup"] + c["first_guess"] + 2 * c["first_check"])
              + reference["lone_passes"] * (c["first_check"] + c["first_fault"]) + (reference["stage"] >= 0) * c["finish"])
    return {"as_built": as_built, "rescue": rescue}


def tests_to_log(info: dict, most: dict) -> list:
    """A few test cases of each kind, in the header's order."""
    left, out = dict(most), []
    for t, kind in enumerate(info["kinds"]):
        if left.get(kind, 0) > 0:
            left[kind] -= 1
            out.append(t)
    return out


def price(args) -> None:
    if not (args.spike and args.pk):
        sys.exit("Spike and pk are needed (--spike, --pk, or SPIKE and PK)")
    name = link.condition_name(args.code, args.layout, args.order, args.p, args.idle)
    folder = folder_of(name, args.basis)
    info = load_info(folder)
    timings = cost.load_timings()
    stored = nine.load_prices()["puzzles"].get(f"{args.code}|{args.order}|{args.basis}")
    most = {"rescued": args.rescued, "late": args.late, "no_answer": args.no_answer, "retry": args.retry, "solved": 1}
    tests = tests_to_log(info, most)
    rows = []
    for bits in args.bits:
        chip_key = CHIPS[bits]
        chip = timings["chips"][chip_key]
        group, blocks = retries_riscv.shapes(info["lanes"], bits)[-1]
        entry = stored["chips"].get(chip_key) if stored else None
        if entry is not None and entry["blocks"] != blocks:
            entry = None
        for policy in args.policies:
            start = time.time()
            decodes = log_decodes(folder, args.spike, args.pk, bits, group, blocks, policy, tests)
            if decodes is None:
                print(f"  {bits} bits, {policy}: the Spike log failed (wrong answer, bad status or the trace does not match)", flush=True)
                continue
            for decode in decodes:
                t = decode["test"]
                ref = info["reference"][policy]
                reference = {field: ref[field][blocks - 1][t] for field in ref}
                reference.update(first_passes=info["first_passes"][t], stuck=1 - info["first_converged"][t])
                cycles, instructions, unpriced = {}, {}, {}
                for section, entries in decode["executed"].items():
                    cycles[section], missing = cost.cycles_of(chip, entries)
                    instructions[section] = sum(e[4] for e in entries)
                    unpriced.update(missing)
                row = {"chip": chip_key, "vector_bits": bits, "group": group, "blocks": blocks, "policy": policy, "test": t, "kind": info["kinds"][t],
                       "reference": reference, "entries": decode["entries"], "chain_batches": decode["chain_batches"],
                       "cycles": cycles, "instructions": instructions, "unpriced": unpriced,
                       "measured": {"as_built": sum(cycles[s] for s in AS_BUILT), "rescue": sum(cycles[s] for s in RESCUE),
                                    "keeping": sum(cycles[s] for s in KEEPING)}}
                if entry is not None:
                    row["estimate"] = estimate_cycles(entry["cycles_per_unit"], reference)
                rows.append(row)
            print(f"  {bits} bits ({chip['name']}), group {group}, {blocks} side by side, {policy}: {len(decodes)} decodes logged "
                  f"[{time.time() - start:.0f} s]", flush=True)
            for row in rows[-len(decodes):]:
                text = f"    test {row['test']} ({row['kind']}): rescue stage {row['measured']['rescue']:,.0f} cycles"
                if "estimate" in row and row["estimate"]["rescue"]:
                    text += (f", the tables charge {row['estimate']['rescue']:,.0f} ({100 * row['measured']['rescue'] / row['estimate']['rescue']:.1f}%); "
                             f"rest of the decode {row['measured']['as_built']:,.0f} against {row['estimate']['as_built']:,.0f}")
                print(text + (f"; unpriced {row['unpriced']}" if row["unpriced"] else ""), flush=True)
    os.makedirs(OUT, exist_ok=True)
    with open(os.path.join(OUT, f"price_{name}_{args.basis}.json"), "w") as handle:
        json.dump({"condition": name, "basis": args.basis, "code": args.code, "order": args.order, "tests": tests, "rows": rows,
                   "puzzle": {key: info[key] for key in ("rows", "cols", "edges", "lanes", "row_classes", "col_classes", "edge_classes")}}, handle)


# --------------------------------------------------------------------------
# report
# --------------------------------------------------------------------------
CODE_WORDS = {"bb72": "72-qubit code", "bb144": "144-qubit code", "bb288": "288-qubit code"}
POLICY_WORDS = {"end": "rescue at the end", "early": "rescue started early", "both": "early and at the end"}
KIND_WORDS = {"rescued": "rescue answers in its first leftover run", "late": "rescue answers in a later leftover run",
              "no_answer": "nothing answers", "retry": "a retry would answer", "solved": "BP answers", "nothing fired": "no detector fired"}
CHIP_WORDS = {"spacemit_x60": "SpacemiT X60 (256 bits)", "spacemit_a100": "SpacemiT A100 (1024 bits)"}


def ms(cycles: float, chip: str) -> float:
    return cycles / (CLOCK_GHZ[chip] * 1e6)


def code_of(name: str) -> str:
    return name.split("_")[0]


def unit_prices(rows: list) -> dict:
    """What one pass and one batch of the rescue stage cost, from the logged decodes of one chip."""
    total = collections.Counter()
    for row in rows:
        ref, cycles = row["reference"], row["cycles"]
        total["wide_passes"] += ref["wide_passes"]
        total["wide_batches"] += ref["wide_batches"]
        total["lone_passes"] += ref["lone_passes"]
        total["lone_batches"] += ref["lone_batches"]
        total["wide_pass_cycles"] += cycles["chains_fault"] + cycles["chains_check"] * ref["wide_passes"] / max(1, row["entries"]["chains_check"])
        total["lone_pass_cycles"] += cycles["lone_fault"] + cycles["lone_check"] * ref["lone_passes"] / max(1, row["entries"]["lone_check"])
        total["rescue"] += row["measured"]["rescue"]
    out = {}
    if total["wide_passes"]:
        out["wide_pass"] = total["wide_pass_cycles"] / total["wide_passes"]
    if total["lone_passes"]:
        out["lone_pass"] = total["lone_pass_cycles"] / total["lone_passes"]
    batches = total["wide_batches"] + total["lone_batches"]
    if batches:
        out["around_a_batch"] = (total["rescue"] - total["wide_pass_cycles"] - total["lone_pass_cycles"]) / batches
    return out


def report() -> None:
    import glob

    checks, prices = {}, {}
    for path in sorted(glob.glob(os.path.join(OUT, "check_*.json"))):
        with open(path) as handle:
            checks[os.path.basename(path)[len("check_"):-len(".json")]] = json.load(handle)
    for path in sorted(glob.glob(os.path.join(OUT, "price_*.json"))):
        with open(path) as handle:
            prices[os.path.basename(path)[len("price_"):-len(".json")]] = json.load(handle)
    if not checks:
        sys.exit("no checks stored: run `check` first")
    stored = nine.load_prices()["puzzles"]
    summary: dict = {"checks": [], "prices": [], "units": [], "keeping": []}

    lines = [
        "# The rescue stage on RISC-V", "",
        "Until here the rescue stage ran in Python only, and its time on the chips was an estimate (\"priced as retry passes\").",
        "It is now built for RISC-V vectors (`riscv/minsum_rescue.c`, on top of the retry decoder of the retry study), checked bit for bit",
        "against the Python reference (`das/rescue.py`, `decode_as_chip`) and priced instruction by instruction like the retry decoder.", "",
        "What the vector code does: it keeps every failed guess as bits; before a rescue stage it computes each kept guess's leftover",
        "(what the guess does not explain) with one sweep over the checks; it then runs the chains side by side in the lanes of the",
        "retry batches (the first run's own guess alone runs in the first run's lanes), drops a chain whose leftover has been seen",
        "before, and adds the guesses of a chain together when it fits. Only the rule \"first answer\" is built.", "",
        "## 1. Same answers as the reference", "",
        "Every test decode is a stored run of the time-limit study, simulated again from its seed. A run agrees when the answer, the retry or chain",
        "that gave it, the stage and round, and every batch and pass count equal the reference's. Run under QEMU.", "",
        "| code | vector bits | register group × side by side | policies | decodes checked | disagreements |",
        "|---|---|---|---|---|---|",
    ]
    for name, rows in checks.items():
        for bits in sorted({row["vector_bits"] for row in rows}):
            mine = [row for row in rows if row["vector_bits"] == bits]
            shapes = sorted({(row["group"], row["blocks"]) for row in mine})
            bad = sum(row.get("mismatches", 0) for row in mine) + sum(row.get("tests", 1) for row in mine if row.get("status") != "ok")
            decodes = sum(row.get("tests", 0) for row in mine)
            lines.append(f"| {CODE_WORDS[code_of(name)]} | {bits} | {', '.join(f'{g}×{b}' for g, b in shapes)} | "
                         f"{', '.join(sorted({row['policy'] for row in mine}))} | {decodes:,} | {bad} |")
            summary["checks"].append({"condition": name, "vector_bits": bits, "shapes": shapes, "runs": len(mine), "decodes": decodes,
                                      "disagreements": bad})
    kinds = {}
    for name in checks:
        folder = os.path.join(BUILD, f"rescue_{name}")
        if os.path.exists(os.path.join(folder, "info.json")):
            kinds[name] = collections.Counter(load_info(folder)["kinds"])
    if kinds:
        lines += ["", "Test cases per code: " + "; ".join(
            f"{CODE_WORDS[code_of(name)]}: " + ", ".join(f"{count} × {KIND_WORDS[kind]}" for kind, count in counter.items())
            for name, counter in kinds.items()) + "."]

    lines += ["", "## 2. What it costs, against what the tables charged", "",
              "A few decodes of each kind were logged under Spike, every executed instruction priced with the measured timings of the chip",
              "(`data/rvv_timings.json`). \"Charged\" is what the time tables of the rescue study assumed for the same decode: a pass of a chain",
              "costs what a pass of a retry costs, a leftover run of the first guess alone costs what a first-run pass costs.", "",
              "| code | chip, side by side | policy | test case | rescue stage measured | charged | measured ÷ charged | rest of the decode measured | charged |",
              "|---|---|---|---|---|---|---|---|---|"]
    unpriced: dict = {}
    for name, stored_price in prices.items():
        for row in stored_price["rows"]:
            unpriced.update(row["unpriced"])
            if "estimate" not in row:
                continue
            measured, charged = row["measured"], row["estimate"]
            entry = {"condition": name, "chip": row["chip"], "blocks": row["blocks"], "policy": row["policy"], "test": row["test"],
                     "kind": row["kind"], "rescue_cycles": measured["rescue"], "rescue_charged": charged["rescue"],
                     "rest_cycles": measured["as_built"], "rest_charged": charged["as_built"], "keeping_cycles": measured["keeping"]}
            summary["prices"].append(entry)
            if not charged["rescue"]:
                continue
            lines.append(f"| {CODE_WORDS[code_of(name)]} | {CHIP_WORDS[row['chip']]}, {row['blocks']} | {POLICY_WORDS[row['policy']]} | "
                         f"{KIND_WORDS[row['kind']]} | {ms(measured['rescue'], row['chip']):.2f} ms | {ms(charged['rescue'], row['chip']):.2f} ms | "
                         f"{100 * measured['rescue'] / charged['rescue']:.0f}% | {ms(measured['as_built'], row['chip']):.2f} ms | "
                         f"{ms(charged['as_built'], row['chip']):.2f} ms |")
    priced = [e for e in summary["prices"] if e["rescue_charged"]]
    if priced:
        ratios = [e["rescue_cycles"] / e["rescue_charged"] for e in priced]
        whole = sum(e["rescue_cycles"] for e in priced) / sum(e["rescue_charged"] for e in priced)
        summary["measured_over_charged"] = {"least": min(ratios), "most": max(ratios), "all_decodes": whole, "decodes": len(priced)}
        lines += ["", f"Over the {len(priced)} logged decodes with a rescue stage, the stage costs {100 * min(ratios):.0f}% to {100 * max(ratios):.1f}% "
                      f"of what the tables charged ({100 * whole:.0f}% of the charged total). " +
                  ("So the time tables of the rescue study hold; they are slightly on the safe side." if max(ratios) <= 1.02 else
                   "Where it is above 100%, the tables of the rescue study were too low by that much.")]

    lines += ["", "## 3. Where the cost goes", "",
              "| code | chip | one pass of a batch of chains | one pass of a batch of retries | one pass of the first guess alone | one first-run pass | "
              "everything else, per leftover run |", "|---|---|---|---|---|---|---|"]
    for name, stored_price in prices.items():
        for chip in sorted({row["chip"] for row in stored_price["rows"]}):
            rows = [row for row in stored_price["rows"] if row["chip"] == chip]
            units = unit_prices(rows)
            entry = (stored.get(f"{stored_price['code']}|{stored_price['order']}|{stored_price['basis']}") or {"chips": {}})["chips"].get(chip)
            c = entry["cycles_per_unit"] if entry and entry["blocks"] == rows[0]["blocks"] else None
            cell = lambda value: f"{value:,.0f} cycles" if value is not None else "-"  # noqa: E731
            lines.append(f"| {CODE_WORDS[code_of(name)]} | {CHIP_WORDS[chip]} | {cell(units.get('wide_pass'))} | "
                         f"{cell(c['batch_check'] + c['batch_fault'] if c else None)} | {cell(units.get('lone_pass'))} | "
                         f"{cell(c['first_check'] + c['first_fault'] if c else None)} | {cell(units.get('around_a_batch'))} |")
            summary["units"].append({"condition": name, "chip": chip, **units,
                                     "retry_pass": c["batch_check"] + c["batch_fault"] if c else None,
                                     "first_pass": c["first_check"] + c["first_fault"] if c else None})
    lines += ["", "\"Everything else\" is what the rescue stage adds around its passes: keeping the guesses, the leftover sweeps, moving",
              "leftovers into the lanes, the check for a leftover seen before, and adding the guesses together at the end."]

    kept = [e for e in summary["prices"] if not e["rescue_charged"] and e["keeping_cycles"]]
    if kept:
        lines += ["", "## 4. What decodes without a rescue stage pay", "",
                  "A stuck decode that a retry solves pays only for keeping the first run's guess:", ""]
        for e in kept:
            share = e["keeping_cycles"] / e["rest_cycles"]
            lines.append(f"- {CODE_WORDS[code_of(e['condition'])]}, {CHIP_WORDS[e['chip']]}, {POLICY_WORDS[e['policy']]}: "
                         f"{e['keeping_cycles']:,.0f} cycles on top of {e['rest_cycles']:,.0f} ({100 * share:.2f}%)")
            summary["keeping"].append({**e, "share": share})
        lines += ["", "A decode that BP solves pays nothing."]

    lines += ["", f"## {5 if kept else 4}. Memory", "",
              "| code | vector bits, side by side | bytes the rescue stage adds to the decoder's state |", "|---|---|---|"]
    for name, rows in checks.items():
        for bits in sorted({row["vector_bits"] for row in rows}):
            widest = max((row for row in rows if row["vector_bits"] == bits and "rescue_state_bytes" in row), key=lambda row: row["blocks"], default=None)
            if widest:
                lines.append(f"| {CODE_WORDS[code_of(name)]} | {bits}, {widest['blocks']} | {widest['rescue_state_bytes']:,} |")
    lines += ["", "## Limits", "",
              "- X experiment and IBM's published gate order only; the 288-qubit code is not built.",
              "- Timings are priced from the measured instruction timings of the two chips, as everywhere in this project; not run on a board.",
              "- Only the rule \"first answer\" is built (the \"thorough\" rule needs every chain run to its end; same passes, no early stop).",
              "- Instructions without a measured timing: " + (", ".join(f"{key} × {count}" for key, count in sorted(unpriced.items())) if unpriced else "none") + ".",
              ""]
    with open(os.path.join(ROOT, "results", "rescue_riscv.md"), "w") as handle:
        handle.write("\n".join(lines))
    with open(os.path.join(OUT, "riscv.json"), "w") as handle:
        json.dump(summary, handle, indent=1)
    print("\n".join(lines))


def main() -> None:
    parser = argparse.ArgumentParser()
    sub = parser.add_subparsers(dest="command", required=True)
    for command in ("export", "check", "price"):
        s = sub.add_parser(command)
        s.add_argument("--code", default="bb72")
        s.add_argument("--layout", default="native")
        s.add_argument("--order", default="published")
        s.add_argument("--p", type=float, default=nine.P)
        s.add_argument("--idle", type=float, default=1.0)
        s.add_argument("--basis", default="X", choices=["X", "Z"])
        if command == "export":
            s.add_argument("--rescued", type=int, default=4, help="test cases a chain solves in its first leftover run")
            s.add_argument("--late", type=int, default=3, help="test cases a chain solves, but none in its first leftover run")
            s.add_argument("--no-answer", type=int, default=2, help="test cases no retry and no chain solves")
            s.add_argument("--retry", type=int, default=4, help="test cases on which BP is stuck and a retry fits")
            s.add_argument("--solved", type=int, default=2, help="test cases BP solves itself")
        else:
            s.add_argument("--bits", type=int, nargs="*", default=[256, 1024])
        if command == "check":
            s.add_argument("--every-shape", action="store_true", help="every register group and batch width, not only the widest")
        if command == "price":
            s.add_argument("--spike", default=os.environ.get("SPIKE") or shutil.which("spike"))
            s.add_argument("--pk", default=os.environ.get("PK") or shutil.which("pk"))
            s.add_argument("--policies", nargs="*", default=["end", "both"], choices=list(POLICIES))
            s.add_argument("--rescued", type=int, default=2, help="test cases of each kind to log")
            s.add_argument("--late", type=int, default=2)
            s.add_argument("--no-answer", type=int, default=1)
            s.add_argument("--retry", type=int, default=2)
    sub.add_parser("report")
    args = parser.parse_args()
    if args.command == "export":
        start = time.time()
        info = export(args)
        print(f"{info['condition']} {info['basis']}: {info['tests']} test cases ({collections.Counter(info['kinds'])}), "
              f"{info['rows']} detectors, {info['cols']} faults, {info['lanes']} lanes  [{time.time() - start:.0f} s]")
    elif args.command == "check":
        rows = check(args)
        if any(row.get("status") != "ok" or row.get("mismatches") for row in rows):
            sys.exit("the RISC-V decoder does not agree with the reference")
    elif args.command == "price":
        price(args)
    else:
        report()


if __name__ == "__main__":
    main()
