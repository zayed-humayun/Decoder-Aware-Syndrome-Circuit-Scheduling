"""A custom instruction for the lane shuffle, and a time estimate for every decoder.

This script
  1. builds the Spike add-on that gives the simulator the "torus rotate" instruction
     (riscv/spike_ext/torus_ext.cc) and tests the instruction on its own (riscv/torus_test.c),
  2. runs the four vector decoders under Spike at four vector lengths and checks every answer against
     the Python reference:
         vector    many detectors at a time, indexed loads from memory           (the RISC-V decoder study)
         pattern   one edge class at a time, lanes re-ordered with vrgather       (the RISC-V decoder study)
         slide     the same, lanes re-ordered with up to four standard slides     (new)
         torus     the same, lanes re-ordered with the custom instruction         (new)
  3. logs every instruction of the first test cases and prices it with the measured timings of real
     processors that have the same vector length (das/cost.py, data/rvv_timings.json).

Results go to results/timing.json and results/timing.md.

Needs: what the RISC-V decoder study needs (clang, the riscv64 cross libraries, Spike and pk), plus g++ and Spike's
installed headers to build the add-on.

Usage:
    python scripts/timing.py --spike /path/to/spike --pk /path/to/pk
    python scripts/timing.py --report            (only rewrite the report from the stored results)
"""
import argparse
import concurrent.futures
import json
import os
import shutil
import subprocess
import sys
import time

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.join(ROOT, "scripts"))
import riscv_profile  # noqa: E402
import riscv_decoder  # noqa: E402
from das import cost  # noqa: E402

RESULTS_JSON = os.path.join(ROOT, "results", "timing.json")
RESULTS_MD = os.path.join(ROOT, "results", "timing.md")
BUILD = riscv_decoder.BUILD
EXTENSION = os.path.join(BUILD, "libtorus.so")
DECODERS = ("vector", "pattern", "slide", "torus")
NAMES = {
    "vector": "ordinary vector (memory lookups)",
    "pattern": "pattern-aware, general lane permute (`vrgather`)",
    "slide": "pattern-aware, standard slides",
    "torus": "pattern-aware, custom instruction",
}
DECODES = {"bb72": 6, "bb144": 3, "bb144_small": 3}  # test cases whose instructions are logged


def spike_options() -> tuple:
    return (f"--extlib={EXTENSION}", "--extension=torus")


def build_extension(spike: str) -> None:
    prefix = os.path.dirname(os.path.dirname(os.path.abspath(spike)))
    include = os.path.join(prefix, "include")
    os.makedirs(BUILD, exist_ok=True)
    subprocess.run(["g++", "-O2", "-shared", "-fPIC", "-std=c++2a", "-I", include, "-I", os.path.join(include, "riscv"),
                    os.path.join(ROOT, "riscv", "spike_ext", "torus_ext.cc"), "-o", EXTENSION], check=True)


def test_instruction(spike: str, pk: str) -> list[dict]:
    program = os.path.join(BUILD, "torus_test")
    subprocess.run(["clang", "--target=riscv64-linux-gnu", "-O2", "-static", "-march=rv64gcv", "-I", os.path.join(ROOT, "riscv"),
                    os.path.join(ROOT, "riscv", "torus_test.c"), "-o", program], check=True)
    out = []
    for bits in riscv_decoder.VECTOR_BITS:
        run = subprocess.run([spike, *spike_options(), f"--isa=rv64gcv_zicntr_zvl{bits}b", pk, program], capture_output=True, text=True)
        lines = [line for line in run.stdout.splitlines() if line.startswith("status=")]
        result = riscv_decoder.fields(lines[-1]) if lines else {"status": "failed"}
        out.append({"vector_bits": bits, "status": result.get("status"), "grids": result.get("grids")})
    return out


def check_one(job: tuple) -> dict:
    folder, spike, pk, kind, bits = job
    start = time.time()
    run = subprocess.run([spike, *spike_options(), f"--isa=rv64gcv_zicntr_zvl{bits}b", pk, os.path.join(folder, "bench_vector"), kind, "count"],
                         capture_output=True, text=True)
    result = riscv_decoder.fields(riscv_decoder.last_line(run.stdout))
    result.update({"decoder": kind, "vector_bits": bits, "seconds": round(time.time() - start, 1)})
    if not result.get("status"):
        result["status"] = "failed"
        result["output"] = (run.stdout + run.stderr)[-300:]
    return result


def profile_one(job: tuple) -> dict | None:
    folder, spike, pk, kind, bits, decodes, lanes = job
    return riscv_profile.profile(folder, spike, pk, kind, bits, decodes, None if kind == "vector" else lanes, spike_options())


def estimates(profiles: list[dict], info: dict, timings: dict) -> list[dict]:
    """Every (processor, decoder, pricing choice) with the estimated cycles per pass."""
    lookup_lanes = {"check": info["max_row"] * info["rows"], "fault": info["max_col"] * info["cols"]}
    out = []
    for chip_key, chip in timings["chips"].items():
        for run in profiles:
            if run["vector_bits"] != chip["vector_bits"]:
                continue
            for rotate in (("two slides", "one slide") if run["decoder"] == "torus" else (None,)):
                for plain_name, plain in (("measured", None), ("one cycle", 1.0)):
                    result = cost.cycles_per_pass(chip, run, lookup_lanes if run["decoder"] == "vector" else None,
                                                  rotate or "two slides", plain)
                    out.append({"chip": chip_key, "decoder": run["decoder"], "rotate": rotate, "plain": plain_name,
                                "cycles": {k: round(v, 1) for k, v in result["cycles"].items()},
                                "total": round(result["total"], 1), "unpriced": result["unpriced"]})
    return out


def find(rows: list[dict], **wanted) -> dict | None:
    for row in rows:
        if all(row.get(key) == value for key, value in wanted.items()):
            return row
    return None


VARIANTS = (("vector", None), ("pattern", None), ("slide", None), ("torus", "two slides"), ("torus", "one slide"))


def variant_name(decoder: str, rotate: str | None) -> str:
    if decoder != "torus":
        return NAMES[decoder]
    return NAMES[decoder] + (", priced as two slides" if rotate == "two slides" else ", priced as one slide")


def write_report(data: dict) -> None:
    chips = data["chips"]
    lines = [
        "# A custom instruction for the lane shuffle, and a time estimate\n",
        "The RISC-V decoder study ended with a count of instructions and a warning: a count is not time. The pattern-aware decoder",
        "replaces memory lookups by a re-ordering of lanes inside registers (`vrgather`), and on real processors",
        "that instruction is expensive. This study does three things:\n",
        "1. it prices every instruction with published measurements from real RISC-V processors, to turn the counts",
        "   into an estimate of time;",
        "2. it adds a decoder that does the lane re-ordering with ordinary slide instructions;",
        "3. it adds a new instruction that does the re-ordering in one step, puts it in the Spike simulator, and",
        "   runs the decoder with it.\n",
        "## The new instruction\n",
        "The lanes of a bivariate bicycle code form a grid of `l` rows and `m` columns that wraps round on both",
        "sides (a torus): 12 x 6 = 72 lanes for the 144-qubit code. Every re-ordering the decoder needs is a",
        "rotation of that grid: all rows move by `a`, and all columns by `b`.\n",
        "```",
        "vtrot.vx vd, vs2, rs1        (\"vector torus rotate\")",
        "",
        "    x[rs1] = a | b << 8 | l << 16 | m << 24",
        "    vd[i*m + j] = vs2[((i + a) mod l)*m + ((j + b) mod m)]      for lanes below l*m",
        "    vd[k]       = vs2[k]                                        for the other lanes below vl",
        "```\n",
        "- Lane size and register group come from the vector settings in force, like any vector instruction.",
        "- Illegal if `vd` and `vs2` are the same register, if `l` or `m` is 0, or if `l*m` lanes do not fit.",
        "- Encoding: the `custom-0` major opcode (0x0B), funct3 = 4, funct7 = 1. In assembly:",
        "  `.insn r 0x0b, 0x4, 0x01, vd, rs1, vs2`.",
        "- Simulator: `riscv/spike_ext/torus_ext.cc`, a Spike add-on loaded with",
        "  `--extlib=libtorus.so --extension=torus`. Spike itself is not changed.",
        "- From C: `riscv/torus.h`.\n",
        "For the 144-qubit code the general permute needs a table of 72 lane numbers for each of the 19 shifts.",
        "The new instruction needs one 4-byte number per shift.\n",
        "## Does it work\n",
    ]
    tests = data.get("instruction_test", [])
    if tests:
        ok = [t for t in tests if t["status"] == "ok"]
        lines.append(f"- The instruction on its own (`riscv/torus_test.c`): every rotation of five grids, 8-bit and 16-bit lanes, "
                     f"compared with plain C. Correct at {len(ok)} of {len(tests)} vector lengths "
                     f"({', '.join(str(t['vector_bits']) for t in ok)} bits).")
    total = wrong = short = 0
    for block in data["puzzles"].values():
        for result in block["checks"]:
            if result["status"] == "vectors_too_short":
                short += 1
            elif result["status"] == "ok":
                total += 1
                wrong += result["mismatches"] != 0
            else:
                wrong += 1
                total += 1
    lines.append(f"- The decoders under Spike, every test case compared with the Python reference (same guess, same number "
                 f"of passes): {total - wrong} of {total} runs exactly right. {short} more combinations cannot run because "
                 f"the lanes do not fit in vectors that short.\n")

    lines.append("## Instructions and tables\n")
    for key, block in data["puzzles"].items():
        info = block["puzzle"]
        lines.append(f"\n### {block['label']}\n")
        lines.append(f"{info['lanes']} lanes, {info['edge_classes']} edge classes, {info['shifts']} shifts.\n")
        bits_list = sorted({r["vector_bits"] for r in block["checks"]})
        lines.append("| Decoder | Tables (bytes) | " + " | ".join(f"Instructions per pass, {b} bits" for b in bits_list) + " |")
        lines.append("|---|---|" + "---|" * len(bits_list))
        for kind in DECODERS:
            cells = []
            table = ""
            for bits in bits_list:
                result = find(block["checks"], decoder=kind, vector_bits=bits)
                numbers = riscv_decoder.per_pass(result, info["tests"]) if result else None
                cells.append(f"{numbers['pass']:,.0f}" if numbers else "lanes do not fit")
                if numbers:
                    table = f"{result['table_bytes']:,}"
            lines.append(f"| {NAMES[kind]} | {table} | " + " | ".join(cells) + " |")

    source = data["timings_source"]
    lines += [
        "\n## The time estimate: how it is made\n",
        "Each instruction a decoder executes in a pass is given a price in processor cycles, and the prices are added up.",
        f"The prices are measurements on real processors from [rvv-bench-results]({source['repository']})",
        f"(commit {source['commit'][:10]}, {source['commit_date']}): {source['what']}.\n",
        "| Processor | Vector length (bits) | What it is | Plain instruction (cycles) | Memory lookup (cycles per lane) |",
        "|---|---|---|---|---|",
    ]
    for chip in chips.values():
        lines.append(f"| {chip['name']} | {chip['vector_bits']} | {chip['about']} | {chip['plain_price']:.2f} | {chip['lookup_price_per_lane']:.2f} |")
    lines += [
        "\nThis is a first-order estimate, not a cycle-accurate simulation. What it leaves out and what it assumes:\n",
        "- Each price is the instruction's throughput when it runs alone in a tight loop. Cache misses, branch",
        "  mispredictions and waiting between neighbouring instructions are not modelled.",
        "- A plain (non-vector) instruction and `vsetvli` are priced at the processor's measured `add`.",
        "  The sensitivity table below repeats the estimate with 1 cycle each.",
        "- The measurements have no row for indexed loads. The memory lookup is priced per lane from the same",
        "  source's lookup-table loop (load, mask, indexed load, store) after subtracting the other instructions.",
        "  It is the least certain price, and it only affects the ordinary vector decoder.",
        "- The new instruction exists on no processor. It is priced like the standard slide instructions, which do",
        "  the same kind of work (move every lane by an amount given at run time): once as **two slides** (one",
        "  `vslidedown` plus one `vslideup`, the cautious price) and once as **one slide**.",
        "- Processors are matched to runs by vector length: the 256-bit processors price the 256-bit run, the",
        "  1024-bit processor prices the 1024-bit run.\n",
    ]

    lines.append("## Estimated time per pass\n")
    lines.append("Thousands of cycles for one BP pass. In brackets: compared with the ordinary vector decoder on the same processor.\n")
    for key, block in data["puzzles"].items():
        lines.append(f"\n### {block['label']}\n")
        chip_keys = [c for c in chips if find(block["estimates"], chip=c, decoder="vector", plain="measured")]
        lines.append("| Decoder | " + " | ".join(f"{chips[c]['name']} ({chips[c]['vector_bits']} bits)" for c in chip_keys) + " |")
        lines.append("|---|" + "---|" * len(chip_keys))
        for decoder, rotate in VARIANTS:
            cells = []
            for c in chip_keys:
                base = find(block["estimates"], chip=c, decoder="vector", plain="measured")["total"]
                row = find(block["estimates"], chip=c, decoder=decoder, rotate=rotate, plain="measured")
                cells.append(f"{row['total'] / 1000:,.1f} ({row['total'] / base:.2f}x)" if row else "")
            lines.append(f"| {variant_name(decoder, rotate)} | " + " | ".join(cells) + " |")

    main_key = "bb144" if "bb144" in data["puzzles"] else next(iter(data["puzzles"]))
    block = data["puzzles"][main_key]
    lines.append(f"\n## Where the time goes ({block['label']})\n")
    lines.append("Thousands of cycles per pass, by kind of instruction.\n")
    for c, chip in chips.items():
        if not find(block["estimates"], chip=c, decoder="vector", plain="measured"):
            continue
        lines.append(f"\n**{chip['name']}** ({chip['vector_bits']} bits)\n")
        lines.append("| Decoder | Plain and setup | Load/store | Memory lookup | Lane shuffle | Arithmetic | Total |")
        lines.append("|---|---|---|---|---|---|---|")
        for decoder, rotate in VARIANTS:
            row = find(block["estimates"], chip=c, decoder=decoder, rotate=rotate, plain="measured")
            if not row:
                continue
            k = row["cycles"]
            lines.append(f"| {variant_name(decoder, rotate)} | {k['plain'] / 1000:,.1f} | {k['load/store'] / 1000:,.1f} | "
                         f"{k['memory lookup'] / 1000:,.1f} | {k['lane shuffle'] / 1000:,.1f} | {k['arithmetic'] / 1000:,.1f} | "
                         f"{row['total'] / 1000:,.1f} |")

    lines.append(f"\n## Sensitivity: plain instructions at 1 cycle each ({block['label']})\n")
    lines.append("The same estimate with every plain instruction and `vsetvli` priced at 1 cycle. Thousands of cycles per pass; "
                 "in brackets: compared with the ordinary vector decoder.\n")
    chip_keys = [c for c in chips if find(block["estimates"], chip=c, decoder="vector", plain="one cycle")]
    lines.append("| Decoder | " + " | ".join(chips[c]["name"] for c in chip_keys) + " |")
    lines.append("|---|" + "---|" * len(chip_keys))
    for decoder, rotate in VARIANTS:
        cells = []
        for c in chip_keys:
            base = find(block["estimates"], chip=c, decoder="vector", plain="one cycle")["total"]
            row = find(block["estimates"], chip=c, decoder=decoder, rotate=rotate, plain="one cycle")
            cells.append(f"{row['total'] / 1000:,.1f} ({row['total'] / base:.2f}x)" if row else "")
        lines.append(f"| {variant_name(decoder, rotate)} | " + " | ".join(cells) + " |")

    if "bb144" in data["puzzles"] and "bb144_small" in data["puzzles"]:
        big, small = data["puzzles"]["bb144"], data["puzzles"]["bb144_small"]
        lines.append("\n## The smaller-puzzle gate order under the time estimate\n")
        lines.append("The gate-order grading found a gate order for the 144-qubit code with a smaller decoding puzzle "
                     f"({small['puzzle']['edges']:,} connections instead of {big['puzzle']['edges']:,}) that fails more often. "
                     "Estimated cycles per pass with that order, divided by the published order's:\n")
        chip_keys = [c for c in chips if find(big["estimates"], chip=c, decoder="vector", plain="measured")]
        lines.append("| Decoder | " + " | ".join(chips[c]["name"] for c in chip_keys) + " |")
        lines.append("|---|" + "---|" * len(chip_keys))
        ratios = {}
        for decoder, rotate in VARIANTS:
            cells = []
            for c in chip_keys:
                a = find(small["estimates"], chip=c, decoder=decoder, rotate=rotate, plain="measured")
                b = find(big["estimates"], chip=c, decoder=decoder, rotate=rotate, plain="measured")
                cells.append(f"{a['total'] / b['total']:.3f}" if a and b else "")
                if a and b:
                    ratios.setdefault(decoder == "vector", []).append(a["total"] / b["total"])
            lines.append(f"| {variant_name(decoder, rotate)} | " + " | ".join(cells) + " |")
        if ratios.get(True) and ratios.get(False):
            lines.append(f"\nSo the smaller puzzle saves {100 * (1 - max(ratios[False])):.0f}% to {100 * (1 - min(ratios[False])):.0f}% of the "
                         f"estimated time per pass in the pattern-aware decoders and {100 * (1 - max(ratios[True])):.0f}% to "
                         f"{100 * (1 - min(ratios[True])):.0f}% in the ordinary vector decoder, close to what the instruction counts of "
                         "The RISC-V decoder study said. It still fails about 30% more often, so the trade-off of the gate-order grading stands.\n")

    lines += [
        "\n## What the new instruction would cost in hardware\n",
        "No hardware was designed in this project, so this is an argument, not a measurement.\n",
        "- A general permute (`vrgather`) lets every output lane pick any input lane: one N-way choice per lane, each",
        "  with its own selector. That is why the in-order processors above need 64 to 256 cycles for it on a large",
        "  register group.",
        "- A slide moves all lanes by the same amount: a barrel shifter, log2(N) layers of two-way choices with one",
        "  shared selector per layer. The same processors do it in 8 to 17 cycles.",
        "- A torus rotate is two such shifters one after the other: one over the `l` rows and one over the `m` columns",
        "  inside each row. That is log2(l) + log2(m) layers, about the same depth as a single slide, plus the logic",
        "  that turns `l`, `m`, `a`, `b` into selectors. Because `l` and `m` are given at run time, the layers have to",
        "  handle grids that are not powers of two, which a real design would have to work out.",
        "- So \"one slide\" is the price if the instruction is built as its own unit, and \"two slides\" if it is built",
        "  cheaply from the existing slide hardware.\n",
        "## Limits\n",
        "- The times are estimates from per-instruction measurements, not a cycle-accurate simulation and not a run on",
        "  hardware. The planned cycle-accurate run on an open-source vector processor (Ara) was not done: it needs",
        "  the instruction written as hardware, which is a project of its own.",
        "- The new instruction's price is an assumption. Its correctness is tested; its speed is not measured.",
        "- The instruction only helps codes whose lanes form such a grid (bivariate bicycle codes and relatives).",
        "- The memory-lookup price is derived, not measured directly, and only one 1024-bit processor has data.",
        "- The decoders use the compiler's code as it comes, with two small fixes described in the README. Hand-tuned",
        "  assembly could change every row.",
        "- Even the best estimate here is tens of microseconds per pass at these processors' clock speeds, so a",
        "  full decode takes milliseconds. Real-time decoding for superconducting qubits needs about a microsecond",
        "  per round. This study is about relative cost and where the time goes, not about meeting that budget.\n",
        "\nGenerated by `scripts/timing.py`.\n",
    ]
    with open(RESULTS_MD, "w") as handle:
        handle.write("\n".join(lines))


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--only", nargs="*", default=list(riscv_decoder.PUZZLES), choices=list(riscv_decoder.PUZZLES))
    parser.add_argument("--spike", default=os.environ.get("SPIKE") or shutil.which("spike"))
    parser.add_argument("--pk", default=os.environ.get("PK") or shutil.which("pk"))
    parser.add_argument("--no-build", action="store_true", help="use the decoders already built by scripts/riscv_decoder.py")
    parser.add_argument("--report", action="store_true", help="only rewrite results/timing.md from the stored results")
    parser.add_argument("--workers", type=int, default=os.cpu_count() or 1)
    args = parser.parse_args()

    data = {"puzzles": {}}
    if os.path.exists(RESULTS_JSON):
        with open(RESULTS_JSON) as handle:
            data = json.load(handle)
    timings = cost.load_timings()
    data["timings_source"] = timings["source"]
    data["chips"] = {
        key: {"name": chip["name"], "vector_bits": chip["vector_bits"], "about": chip["about"],
              "plain_price": cost.plain_price(chip), "lookup_price_per_lane": round(cost.lookup_price_per_lane(chip), 3)}
        for key, chip in timings["chips"].items()
    }
    if args.report:
        for block in data["puzzles"].values():  # re-price from the stored instruction lists
            block["estimates"] = estimates(block["profiles"], block["puzzle"], timings)
        write_report(data)
        print("wrote", RESULTS_MD)
        return
    if not (args.spike and args.pk):
        sys.exit("Spike and pk are needed (--spike, --pk)")

    build_extension(args.spike)
    data["instruction_test"] = test_instruction(args.spike, args.pk)
    print("instruction test:", ", ".join(f"{t['vector_bits']} bits {t['status']}" for t in data["instruction_test"]), flush=True)
    profile_bits = sorted({chip["vector_bits"] for chip in timings["chips"].values()})
    for key in args.only:
        label, settings = riscv_decoder.PUZZLES[key]
        folder = os.path.join(BUILD, key)
        if args.no_build:
            with open(riscv_decoder.RESULTS_JSON) as handle:
                info = json.load(handle)[key]["puzzle"]
        else:
            print(f"{label}: building", flush=True)
            info = riscv_decoder.build(key, settings)
        block = {"label": label, "puzzle": info}
        jobs = [(folder, args.spike, args.pk, kind, bits) for kind in DECODERS for bits in riscv_decoder.VECTOR_BITS]
        with concurrent.futures.ThreadPoolExecutor(args.workers) as pool:
            block["checks"] = list(pool.map(check_one, jobs))
        for result in block["checks"]:
            print(f"  {key} {result['decoder']} {result['vector_bits']}: {result['status']} mismatches={result.get('mismatches')} "
                  f"{result['seconds']} s", flush=True)
        jobs = [(folder, args.spike, args.pk, kind, bits, DECODES.get(key, 3), info["lanes"]) for bits in profile_bits for kind in DECODERS]
        with concurrent.futures.ProcessPoolExecutor(args.workers) as pool:
            block["profiles"] = [result for result in pool.map(profile_one, jobs) if result]
        print(f"  {key}: logged {len(block['profiles'])} runs", flush=True)
        block["estimates"] = estimates(block["profiles"], info, timings)
        unpriced = {name for row in block["estimates"] for name in row["unpriced"]}
        if unpriced:
            print(f"  {key}: no price for {sorted(unpriced)}", flush=True)
        data["puzzles"][key] = block
        with open(RESULTS_JSON, "w") as handle:
            json.dump(data, handle, indent=1)
        write_report(data)
    print("wrote", RESULTS_MD)


if __name__ == "__main__":
    main()
