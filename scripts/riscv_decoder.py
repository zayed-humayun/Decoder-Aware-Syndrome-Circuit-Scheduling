"""Build the RISC-V decoders, check them, and count instructions.

For each puzzle below this script
  1. writes the puzzle and test cases as a C header (scripts/riscv_export.py),
  2. builds the plain decoder (no vector instructions) and the vector decoders with clang,
  3. runs them under QEMU at several vector lengths and checks every answer against the Python reference,
  4. runs them under Spike (with the proxy kernel pk) and reads the processor's instruction counter.

Results go to results/riscv_decoder.json and results/riscv_decoder.md.

Needs: clang with the RISC-V target, the riscv64 cross libraries, qemu-riscv64, and for step 4
Spike and pk (give their paths with --spike and --pk, or the environment variables SPIKE and PK).

Usage:
    python scripts/riscv_decoder.py --spike /path/to/spike --pk /path/to/pk
    python scripts/riscv_decoder.py --only bb72 --tests 20          (quick)
"""
import argparse
import collections
import json
import os
import re
import shutil
import subprocess
import sys
import time

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.join(ROOT, "scripts"))
import riscv_export  # noqa: E402

RESULTS_JSON = os.path.join(ROOT, "results", "riscv_decoder.json")
RESULTS_MD = os.path.join(ROOT, "results", "riscv_decoder.md")
BUILD = os.path.join(ROOT, "riscv", "build")
VECTOR_BITS = (128, 256, 512, 1024)

# key: (label, export settings). The error rate only sets the starting confidences and the test cases.
PUZZLES = {
    "bb72": ("72-qubit code, published order", {"code": "bb72", "p": 0.003, "tests": 60}),
    "bb144": ("144-qubit code, published order", {"code": "bb144", "p": 0.004, "tests": 40}),
    "bb144_small": ("144-qubit code, smaller-puzzle order", {"code": "bb144", "sx": "-051423", "sz": "051423-", "p": 0.004, "tests": 40}),
}
SOURCES = ("bench.c", "minsum_scalar.c", "minsum_vector.c", "minsum_pattern.c", "minsum_slide.c", "minsum_torus.c")


def fields(line: str) -> dict:
    out = {}
    for item in line.split():
        if "=" in item:
            key, value = item.split("=", 1)
            out[key] = int(value) if re.fullmatch(r"-?\d+", value) else value
    return out


def last_line(text: str) -> str:
    lines = [line for line in text.strip().splitlines() if line.startswith("kind=")]
    return lines[-1] if lines else ""


def build(key: str, settings: dict) -> dict:
    folder = os.path.join(BUILD, key)
    os.makedirs(folder, exist_ok=True)
    args = argparse.Namespace(
        out=os.path.join(folder, "puzzle_data.h"), code=settings["code"], sx=settings.get("sx"), sz=settings.get("sz"),
        rounds=None, basis="X", p=settings["p"], scale=8, tests=settings["tests"], max_passes=100, seed=11,
    )
    info = riscv_export.export(args)
    common = ["clang", "--target=riscv64-linux-gnu", "-O2", "-static", "-I", os.path.join(ROOT, "riscv"), "-I", folder]
    plain = [os.path.join(ROOT, "riscv", name) for name in SOURCES[:2]]
    everything = [os.path.join(ROOT, "riscv", name) for name in SOURCES]
    subprocess.run(common + ["-march=rv64gc", *plain, "-o", os.path.join(folder, "bench_plain")], check=True)
    subprocess.run(common + ["-march=rv64gcv", *everything, "-o", os.path.join(folder, "bench_vector")], check=True)
    return info


def runs_for(folder: str):
    """(decoder, vector bits or None, program)"""
    yield "scalar", None, os.path.join(folder, "bench_plain")
    for bits in VECTOR_BITS:
        for kind in ("vector", "pattern"):
            yield kind, bits, os.path.join(folder, "bench_vector")


def check_with_qemu(folder: str) -> list[dict]:
    out = []
    for kind, bits, program in runs_for(folder):
        command = ["qemu-riscv64"] + (["-cpu", f"rv64,v=true,vlen={bits}"] if bits else []) + [program, kind]
        result = fields(last_line(subprocess.run(command, capture_output=True, text=True).stdout))
        out.append({"decoder": kind, "vector_bits": bits, "status": result.get("status"), "mismatches": result.get("mismatches"), "passes": result.get("passes")})
    return out


def count_with_spike(folder: str, spike: str, pk: str) -> list[dict]:
    out = []
    for kind, bits, program in runs_for(folder):
        isa = "rv64gc_zicntr" if bits is None else f"rv64gcv_zicntr_zvl{bits}b"
        start = time.time()
        run = subprocess.run([spike, f"--isa={isa}", pk, program, kind, "count"], capture_output=True, text=True)
        result = fields(last_line(run.stdout))
        result.update({"decoder": kind, "vector_bits": bits, "seconds": round(time.time() - start, 1)})
        if not result.get("status"):
            result["status"] = "failed"
            result["output"] = (run.stdout + run.stderr)[-300:]
        out.append(result)
        print(f"  spike {kind} {bits}: {result.get('status')} mismatches={result.get('mismatches')} "
              f"check={result.get('check_instructions')} fault={result.get('fault_instructions')} {result['seconds']} s", flush=True)
    return out


def instruction_mix(folder: str, spike: str, pk: str, kind: str, bits: int | None, limit: int = 3_000_000) -> dict:
    """Which instructions the decoder executes most (from Spike's instruction log of the start of a run)."""
    isa = "rv64gc_zicntr" if bits is None else f"rv64gcv_zicntr_zvl{bits}b"
    program = os.path.join(folder, "bench_plain" if bits is None else "bench_vector")
    process = subprocess.Popen([spike, "-l", f"--isa={isa}", pk, program, kind], stderr=subprocess.PIPE, stdout=subprocess.DEVNULL, text=True)
    names = collections.Counter()
    seen = 0
    # skip everything before main's work begins: only user-mode addresses of the program count
    for line in process.stderr:
        match = re.match(r"core\s+\d+: 0x([0-9a-f]+) \(0x[0-9a-f]+\) (\S+)", line)
        if not match or int(match.group(1), 16) >= 0x80000000:
            continue
        names[match.group(2)] += 1
        seen += 1
        if seen >= limit:
            break
    process.kill()
    return dict(names.most_common(40))


def per_pass(result: dict, tests: int) -> dict | None:
    if result.get("status") != "ok" or not result.get("check_instructions"):
        return None
    passes = result["passes"]
    check = result["check_instructions"] / (passes + tests)  # every decode ends with one extra test of the guess
    fault = result["fault_instructions"] / passes
    return {"check": check, "fault": fault, "pass": check + fault}


def compare_orders(data: dict, first: str = "bb144", second: str = "bb144_small") -> list[str]:
    """The same code with two gate orders: what the smaller puzzle saves in the decoder."""
    if first not in data or second not in data or not data[first].get("spike") or not data[second].get("spike"):
        return []
    a, b = data[first], data[second]
    lines = [
        "\n## Published order against the smaller-puzzle order (144-qubit code)\n",
        f"Connections: {a['puzzle']['edges']:,} against {b['puzzle']['edges']:,} "
        f"({b['puzzle']['edges'] / a['puzzle']['edges']:.3f} of the published order's). "
        f"BP passes on the {a['puzzle']['tests']} test cases: {a['puzzle']['passes']:,} against {b['puzzle']['passes']:,}. "
        "The test cases are drawn separately for each order, so the pass counts here are a small sample; "
        "The gate-order grading measured passes and failure rates on thousands of cases.\n",
        "| Decoder | Vector length (bits) | Instructions per pass, published | Instructions per pass, smaller puzzle | Ratio | All test cases, published | All test cases, smaller puzzle | Ratio |",
        "|---|---|---|---|---|---|---|---|",
    ]
    other = {(r["decoder"], r["vector_bits"]): r for r in b["spike"]}
    for r in a["spike"]:
        twin = other.get((r["decoder"], r["vector_bits"]))
        one, two = per_pass(r, a["puzzle"]["tests"]), per_pass(twin, b["puzzle"]["tests"]) if twin else None
        if not one or not two:
            continue
        whole_one = r["check_instructions"] + r["fault_instructions"]
        whole_two = twin["check_instructions"] + twin["fault_instructions"]
        name = {"scalar": "plain"}.get(r["decoder"], r["decoder"])
        lines.append(
            f"| {name} | {r['vector_bits'] or 'none'} | {one['pass']:,.0f} | {two['pass']:,.0f} | {two['pass'] / one['pass']:.3f} | "
            f"{whole_one:,} | {whole_two:,} | {whole_two / whole_one:.3f} |"
        )
    return lines


def write_report(data: dict) -> None:
    lines = [
        "# The decoder on a RISC-V vector processor\n",
        "Three decoders, same arithmetic (whole-number min-sum, `das/minsum.py`), same answers:\n",
        "- **plain**: ordinary C, one connection at a time, built without vector instructions;",
        "- **vector**: many detectors at a time; needs indexed loads from memory (gathers);",
        "- **pattern**: one edge class of the repeating pattern at a time; lanes are re-ordered inside the",
        "  processor, nothing is looked up in memory by index.\n",
        "\"Instructions per pass\" is the processor's own instruction counter (Spike), divided by the BP passes run.",
        "It is not time: a vector instruction does more work than a plain one, and an indexed load from memory",
        "usually costs far more than other vector instructions. \"Register group\" is how many vector registers",
        "one operation uses at once (LMUL).\n",
    ]
    for key, block in data.items():
        info, tests = block["puzzle"], block["puzzle"]["tests"]
        lines.append(f"\n## {block['label']}\n")
        lines.append(
            f"{info['rows']} detectors, {info['cols']} faults, {info['edges']:,} connections; as a pattern: {info['lanes']} lanes, "
            f"{info['row_classes']} detector classes, {info['col_classes']} fault classes, {info['edge_classes']} edge classes. "
            f"{tests} test cases, {info['passes']} BP passes in total.\n"
        )
        wrong = [r for r in block.get("qemu", []) if r["status"] == "ok" and r["mismatches"] != 0]
        ran = [r for r in block.get("qemu", []) if r["status"] == "ok"]
        skipped = [r for r in block.get("qemu", []) if r["status"] != "ok"]
        lines.append(
            f"Check under QEMU: {len(ran)} decoder and vector-length combinations ran, {len(ran) - len(wrong)} gave exactly the "
            f"reference answers on all {tests} test cases"
            + (f"; {len(skipped)} could not run ({', '.join(sorted({str(r['status']) for r in skipped}))})." if skipped else ".")
            + "\n"
        )
        if not block.get("spike"):
            continue
        plain = next((per_pass(r, tests) for r in block["spike"] if r["decoder"] == "scalar"), None)
        lines.append("| Decoder | Vector length (bits) | Register group | Instructions per pass | Detectors to faults | Faults add up | Fewer than plain | Connection tables (bytes) | Messages and totals (bytes) |")
        lines.append("|---|---|---|---|---|---|---|---|---|")
        for r in block["spike"]:
            numbers = per_pass(r, tests)
            name = {"scalar": "plain", "vector": "vector", "pattern": "pattern"}[r["decoder"]]
            bits = r["vector_bits"] or "none"
            if numbers is None:
                lines.append(f"| {name} | {bits} | | not run: {r.get('status')} | | | | | |")
                continue
            ratio = f"{plain['pass'] / numbers['pass']:.0f}x" if plain and r["decoder"] != "scalar" else ""
            lines.append(
                f"| {name} | {bits} | {r.get('register_group') or ''} | {numbers['pass']:,.0f} | {numbers['check']:,.0f} | {numbers['fault']:,.0f} | "
                f"{ratio} | {r['table_bytes']:,} | {r['state_bytes']:,} |"
            )
        lookups = block.get("lookups")
        if lookups:
            lines.append(
                f"\nPer pass, the vector decoder loads {lookups['vector_gathered']:,} values from memory by index; "
                f"the pattern decoder loads none and instead re-orders {lookups['pattern_permuted']:,} lanes inside registers.\n"
            )
    lines.extend(compare_orders(data))
    lines.append("\nWhich kinds of instruction these are: `results/riscv_profile.md` (`scripts/riscv_profile.py`).")
    lines.append("\nGenerated by `scripts/riscv_decoder.py`.\n")
    with open(RESULTS_MD, "w") as handle:
        handle.write("\n".join(lines))


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--only", nargs="*", default=list(PUZZLES), choices=list(PUZZLES))
    parser.add_argument("--tests", type=int, default=None, help="test cases per puzzle (default: as listed in this file)")
    parser.add_argument("--spike", default=os.environ.get("SPIKE") or shutil.which("spike"))
    parser.add_argument("--pk", default=os.environ.get("PK") or shutil.which("pk"))
    parser.add_argument("--mix", action="store_true", help="also record which instructions are executed most (kept in the JSON)")
    parser.add_argument("--report", action="store_true", help="only rewrite results/riscv_decoder.md from the stored results")
    args = parser.parse_args()

    data = {}
    if os.path.exists(RESULTS_JSON):
        with open(RESULTS_JSON) as handle:
            data = json.load(handle)
    if args.report:
        write_report(data)
        print("wrote", RESULTS_MD)
        return
    for key in args.only:
        label, settings = PUZZLES[key]
        settings = dict(settings, tests=args.tests or settings["tests"])
        print(f"{label}: building", flush=True)
        info = build(key, settings)
        folder = os.path.join(BUILD, key)
        block = {"label": label, "settings": settings, "puzzle": info}
        block["qemu"] = check_with_qemu(folder)
        bad = [r for r in block["qemu"] if r["status"] == "ok" and r["mismatches"] != 0]
        print(f"  qemu: {sum(r['status'] == 'ok' for r in block['qemu'])} ran, {len(bad)} with wrong answers", flush=True)
        block["lookups"] = {
            "vector_gathered": info["max_row"] * info["rows"] + info["max_col"] * info["cols"],
            "pattern_permuted": 2 * info["edge_classes"] * info["lanes"],
        }
        if args.spike and args.pk:
            block["spike"] = count_with_spike(folder, args.spike, args.pk)
            if args.mix:
                block["mix"] = [
                    {"decoder": kind, "vector_bits": bits, "counts": instruction_mix(folder, args.spike, args.pk, kind, bits)}
                    for kind, bits in (("scalar", None), ("vector", 256), ("pattern", 256))
                ]
        else:
            print("  Spike or pk not found: instruction counts skipped", flush=True)
        data[key] = block
        with open(RESULTS_JSON, "w") as handle:
            json.dump(data, handle, indent=1)
        write_report(data)
    print("wrote", RESULTS_MD)


if __name__ == "__main__":
    main()
