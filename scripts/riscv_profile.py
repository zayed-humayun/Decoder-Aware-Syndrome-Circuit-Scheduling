"""Where the decoder's instructions go (bottleneck analysis).

Runs a decoder under Spike with the instruction log on, and sorts every instruction executed inside
the two halves of a BP pass into kinds:

  plain              ordinary (non-vector) instructions: loop counters, addresses, branches
  setup              vsetvli: telling the processor the lane size and count
  load/store         vector loads and stores of neighbouring memory
  memory lookup      indexed vector loads ("gathers"): one memory address per lane
  lane shuffle       re-ordering lanes inside registers (vrgather; in the time estimate also slides and vtrot)
  arithmetic         everything else done on vectors (add, compare, min, max, masks)

The two halves are found from the decoder's own reads of the instruction counter, which appear in the
log. A second count weights each vector instruction by the number of vector registers its data fills
("register operations"): an instruction whose lanes fill three registers is three registers' worth of
work. This is still a count of work, not of time.

Usage:
    python scripts/riscv_profile.py --spike /path/to/spike --pk /path/to/pk
"""
import argparse
import collections
import json
import os
import re
import shutil
import subprocess
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
BUILD = os.path.join(ROOT, "riscv", "build")
RESULTS_JSON = os.path.join(ROOT, "results", "riscv_profile.json")
RESULTS_MD = os.path.join(ROOT, "results", "riscv_profile.md")

KINDS = ("plain", "setup", "load/store", "memory lookup", "lane shuffle", "arithmetic")
RUNS = {
    "bb72": [("scalar", None), ("vector", 128), ("pattern", 128), ("vector", 256), ("pattern", 256), ("vector", 512), ("pattern", 512)],
    "bb144": [("vector", 256), ("pattern", 256), ("vector", 512), ("pattern", 512), ("vector", 1024), ("pattern", 1024)],
}
MEMORY = re.compile(r"v(le|se|luxei|loxei|suxei|soxei|lse|sse)(\d+)")
WHOLE = re.compile(r"v(?:l(\d)re\d+|s(\d)r|mv(\d)r)")  # whole-register load, store, copy: the digit is the register count


def classify(name: str, sew: int) -> tuple[str, int]:
    """(kind, bits per lane of the widest operand) for one instruction; 0 bits = no vector data, 1 = masks."""
    if not name.startswith("v"):
        return "plain", 0
    if name.startswith("vset"):
        return "setup", 0
    base, _, form = name.partition(".")
    if base in ("vlm", "vsm"):  # a mask loaded from or stored to memory
        return "load/store", 1
    if form in ("mm", "m"):  # mask registers only: one bit per lane
        return "arithmetic", 1
    if WHOLE.fullmatch(base):
        return ("arithmetic" if base.startswith("vmv") else "load/store"), sew
    memory = MEMORY.fullmatch(base)
    if memory:
        return ("memory lookup" if "x" in memory.group(1) else "load/store"), max(sew, int(memory.group(2)))
    if base == "vrgatherei16":
        return "lane shuffle", max(sew, 16)
    if base in ("vrgather", "vtrot", "vslidedown", "vslideup"):  # vtrot: the custom torus rotate of the time estimate
        return "lane shuffle", sew
    if base.startswith(("vw", "vnclip", "vnsr")):  # one operand is twice as wide
        return "arithmetic", 2 * sew
    return "arithmetic", sew


def registers_filled(bits_per_lane: int, sew: int, lmul: float, vector_bits: int, lanes: int | None, name: str = "") -> int:
    """Vector registers that one instruction's data fills. `lanes` = lanes in use, if fewer than the group holds."""
    if bits_per_lane == 0:
        return 0
    whole = WHOLE.fullmatch(name.partition(".")[0])
    if whole:
        return int(next(digit for digit in whole.groups() if digit))
    most = int(lmul * vector_bits / sew)  # lanes the register group can hold
    used = min(lanes, most) if lanes else most
    return max(1, -(-used * bits_per_lane // vector_bits))


def profile(folder: str, spike: str, pk: str, kind: str, bits: int | None, decodes: int, lanes: int | None = None,
            spike_options: tuple = ()) -> dict | None:
    """`lanes`: lanes the decoder fills per instruction when that is fewer than a register group holds.
    `spike_options`: extra options for Spike, e.g. to load a custom instruction."""
    isa = "rv64gc_zicntr" if bits is None else f"rv64gcv_zicntr_zvl{bits}b"
    program = os.path.join(folder, "bench_plain" if bits is None else "bench_vector")
    process = subprocess.Popen([spike, "-l", *spike_options, f"--isa={isa}", pk, program, kind, "count"],
                               stderr=subprocess.PIPE, stdout=subprocess.DEVNULL, text=True)
    halves = {"check": collections.Counter(), "fault": collections.Counter(), "other": collections.Counter()}
    passes = done = 0
    first_marker = None
    segments: list[collections.Counter] = []
    current = None
    vtype = (8, 1.0)

    def finish(parts: list[collections.Counter]) -> int:
        """parts[i] = instructions between counter read i and i+1 of one decode; the last read is the caller's."""
        count = 0
        last = len(parts) - 1
        for i, part in enumerate(parts):
            if i == 0 or (i - 1) % 3 == 2 or (i == last and (i - 1) % 3 == 1):
                halves["other"].update(part)
            elif (i - 1) % 3 == 0:
                halves["check"].update(part)
            else:
                halves["fault"].update(part)
                count += 1
        return count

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
            if first_marker is None:
                first_marker = address
            if address == first_marker:  # the benchmark's read before a decode
                if segments:
                    passes += finish(segments[:-1])  # drop what ran after the decode returned
                    done += 1
                    if done >= decodes:
                        break
                segments = []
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
    else:
        if segments:
            passes += finish(segments[:-1])
            done += 1
    process.kill()
    process.wait()
    if not done or not passes:
        return None

    out = {"decoder": kind, "vector_bits": bits, "decodes": done, "passes": passes, "halves": {}}
    for half, counter in halves.items():
        instructions = dict.fromkeys(KINDS, 0)
        registers = dict.fromkeys(KINDS, 0.0)
        for (name, (sew, lmul), _masked), count in counter.items():
            what, lane_bits = classify(name, sew)
            instructions[what] += count
            registers[what] += count * registers_filled(lane_bits, sew, lmul, bits or 64, lanes, name)
        out["halves"][half] = {"instructions": instructions, "register_operations": registers}
    # every instruction with the lane size and register group in force, and whether it ran under a mask,
    # for pricing (das/cost.py)
    out["executed"] = {
        half: sorted([name, masked, sew, lmul, count] for (name, (sew, lmul), masked), count in halves[half].items())
        for half in ("check", "fault")
    }
    return out


def per_pass(result: dict) -> dict:
    """Instructions and register operations in one BP pass, by kind."""
    passes, decodes = result["passes"], result["decodes"]
    out = {"instructions": dict.fromkeys(KINDS, 0.0), "register_operations": dict.fromkeys(KINDS, 0.0)}
    for half, share in (("check", passes + decodes), ("fault", passes)):  # each decode ends with one extra check
        for measure in out:
            for what, value in result["halves"][half][measure].items():
                out[measure][what] += value / share
    return out


def write_report(data: dict) -> None:
    lines = [
        "# Where the decoder's work goes\n",
        "Every instruction executed inside a BP pass, sorted by kind (from Spike's instruction log).\n",
        "- **plain**: ordinary instructions (loop counters, addresses, branches);",
        "- **setup**: telling the processor the lane size and count (`vsetvli`);",
        "- **load/store**: vector loads and stores of neighbouring memory;",
        "- **memory lookup**: indexed vector loads (gathers): one memory address per lane;",
        "- **lane shuffle**: re-ordering lanes inside registers (`vrgather`);",
        "- **arithmetic**: the rest (subtract, compare, minimum, masks).\n",
        "\"Register operations\" counts each vector instruction once for every vector register its data fills, so",
        "an instruction whose lanes fill three registers counts three. It is a fairer measure of work than the",
        "plain instruction count when the decoders use registers differently, but it is still not time: on real",
        "processors a memory lookup or a lane shuffle usually costs several times more than an addition of the",
        "same width, and some processors do the work of a whole register group even when part of it is unused.\n",
    ]
    for key, block in data.items():
        lines.append(f"\n## {block['label']}\n")
        lines.append("| Decoder | Vector length (bits) | Plain instructions per pass | Vector instructions per pass | Register operations per pass | of which memory lookup | of which lane shuffle | of which load/store | of which arithmetic |")
        lines.append("|---|---|---|---|---|---|---|---|---|")
        for result in block["runs"]:
            numbers = per_pass(result)
            plain = numbers["instructions"]["plain"] + numbers["instructions"]["setup"]
            vector = sum(numbers["instructions"][what] for what in KINDS[2:])
            registers = numbers["register_operations"]
            total = sum(registers.values())
            name = {"scalar": "plain"}.get(result["decoder"], result["decoder"])

            def share(what: str) -> str:
                return f"{registers[what]:,.0f} ({100 * registers[what] / total:.0f}%)" if total else ""

            lines.append(
                f"| {name} | {result['vector_bits'] or 'none'} | {plain:,.0f} | {vector:,.0f} | {total:,.0f} | "
                f"{share('memory lookup')} | {share('lane shuffle')} | {share('load/store')} | {share('arithmetic')} |"
            )
        lines.append(f"\nMeasured over the first {block['runs'][0]['decodes']} test cases of the puzzle.\n")
    lines.append("\nGenerated by `scripts/riscv_profile.py`.\n")
    with open(RESULTS_MD, "w") as handle:
        handle.write("\n".join(lines))


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--only", nargs="*", default=list(RUNS), choices=list(RUNS))
    parser.add_argument("--decodes", type=int, default=6, help="test cases to profile per run")
    parser.add_argument("--spike", default=os.environ.get("SPIKE") or shutil.which("spike"))
    parser.add_argument("--pk", default=os.environ.get("PK") or shutil.which("pk"))
    args = parser.parse_args()
    if not (args.spike and args.pk):
        sys.exit("Spike and pk are needed (--spike, --pk)")
    with open(os.path.join(ROOT, "results", "riscv_decoder.json")) as handle:
        decoder_results = json.load(handle)
    labels = {key: block["label"] for key, block in decoder_results.items()}
    puzzles = {key: block["puzzle"] for key, block in decoder_results.items()}
    data = {}
    if os.path.exists(RESULTS_JSON):
        with open(RESULTS_JSON) as handle:
            data = json.load(handle)
    for key in args.only:
        runs = []
        for kind, bits in RUNS[key]:
            lanes = puzzles[key]["lanes"] if kind != "vector" else None
            result = profile(os.path.join(BUILD, key), args.spike, args.pk, kind, bits, args.decodes, lanes)
            if result is None:
                print(f"{key} {kind} {bits}: no result", flush=True)
                continue
            numbers = per_pass(result)
            print(f"{key} {kind} {bits}: {result['passes']} passes, {sum(numbers['instructions'].values()):,.0f} instructions and "
                  f"{sum(numbers['register_operations'].values()):,.0f} register operations per pass", flush=True)
            runs.append(result)
        data[key] = {"label": labels.get(key, key), "runs": runs}
        with open(RESULTS_JSON, "w") as handle:
            json.dump(data, handle, indent=1)
        write_report(data)
    print("wrote", RESULTS_MD)


if __name__ == "__main__":
    main()
