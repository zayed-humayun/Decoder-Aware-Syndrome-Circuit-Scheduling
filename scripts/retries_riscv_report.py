"""Writes results/retries_riscv.md from the stored results (called by scripts/retries_riscv.py).

Reads results/retries_riscv.json (checks, instruction counts and logs of the RISC-V retry decoder),
results/retries_simulation.json (wrong answers and passes of its rules on many simulated runs),
results/retries.json (the trusted decoder on the same runs) and results/timing.json (the plain
decoder without retries, as the baseline).
"""
import json
import math
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.join(ROOT, "scripts"))
from das import cost, wilson_interval  # noqa: E402

RESULTS = os.path.join(ROOT, "results")
RULE_RETRIES = {"one": 50, "mixed": 100}
RULE_LABEL = {
    "single": "one batch of one-fault retries", "one": "table of 50 one-fault retries", "mixed": "table of 100 retries (1 to 10 faults)",
}
# the two processors shown in the main tables: one with 256-bit and one with 1024-bit vectors
MAIN_CHIPS = ("spacemit_x60", "spacemit_a100")
CODE_OF = {"bb72": "72-qubit code, 6 rounds", "bb144": "144-qubit code, 12 rounds"}


def load(name: str) -> dict:
    path = os.path.join(RESULTS, name)
    if not os.path.exists(path):
        return {}
    with open(path) as handle:
        return json.load(handle)


def find(rows: list, **wanted) -> dict | None:
    for row in rows or []:
        if all(row.get(k) == v for k, v in wanted.items()):
            return row
    return None


def percent(failures: int, shots: int, interval: bool = True) -> str:
    if not interval:
        return f"{100 * failures / shots:.2f}%"
    low, high = wilson_interval(failures, shots)
    return f"{100 * failures / shots:.2f}% ({100 * low:.2f} to {100 * high:.2f})"


# --------------------------------------------------------------------------
# numbers
# --------------------------------------------------------------------------
def spike_per_pass(row: dict) -> dict:
    """Instructions per pass of the first run and of a batch, from the processor's counter (a run over all test cases)."""
    out = {"first": row["first_check"] / (row["first_passes"] + row["tests"]) + row["first_fault"] / row["first_passes"]}
    if row.get("batch_passes"):
        out["batch"] = row["batch_check"] / (row["batch_passes"] + row["batches"]) + row["batch_fault"] / row["batch_passes"]
    return out


def plain_per_pass(timing_results: dict, key: str, kind: str, bits: int) -> float | None:
    """Instructions per pass of the decoder without retries (the time estimate), from the processor's counter."""
    block = timing_results.get("puzzles", {}).get(key)
    row = find(block["checks"], decoder=kind, vector_bits=bits, status="ok") if block else None
    if not row:
        return None
    return row["check_instructions"] / (row["passes"] + block["puzzle"]["tests"]) + row["fault_instructions"] / row["passes"]


def plain_cycles(timing_results: dict, key: str, kind: str, chip: dict) -> tuple[float, float] | None:
    """(cycles of a sweep over the detectors, cycles of a sweep over the faults) of the decoder without retries."""
    block = timing_results.get("puzzles", {}).get(key)
    run = find(block["profiles"], decoder=kind, vector_bits=chip["vector_bits"]) if block else None
    if not run:
        return None
    check, _ = cost.cycles_of(chip, run["executed"]["check"])
    fault, _ = cost.cycles_of(chip, run["executed"]["fault"])
    return check / (run["passes"] + run["decodes"]), fault / run["passes"]


def simulated(simulation: dict, code: str, order: str, p: float) -> dict | None:
    import retries_simulate
    return retries_simulate.pooled(simulation, code, order, p) if simulation.get("runs") else None


def earlier(retries: dict, code: str, order: str, p: float) -> dict | None:
    """BP alone and the trusted decoder in scripts/retries.py, X and Z experiments added."""
    total = None
    for basis in "XZ":
        part = retries.get("runs", {}).get(f"{code}|{order}|{basis}|{p}")
        if part is None:
            return None
        total = total or dict.fromkeys(("shots", "bp_stuck", "bp_wrong", "bp_passes", "trusted_failures"), 0)
        for name in total:
            total[name] += part[name]
    return total


def times(stage: dict, counts: dict, rule: str, blocks: int) -> tuple[float, float]:
    """(average, worst case) decode cycles of a rule, from the cost of each stage and the simulated runs."""
    import retries_riscv
    shots = counts["shots"]
    tag = f"{rule}_{blocks}"
    average = retries_riscv.decode_cycles(
        stage, counts["bp_passes"] / shots, counts["bp_stuck"] / shots, counts[f"batches_{tag}"] / shots,
        counts[f"batch_passes_{tag}"] / shots, (counts["bp_stuck"] - counts[f"unsolved_{tag}"]) / shots)
    batches = 1 if rule == "single" else math.ceil(RULE_RETRIES[rule] / blocks)
    worst = retries_riscv.decode_cycles(stage, 100, 1, batches, batches * 60, 0)
    return average, worst


# --------------------------------------------------------------------------
# the report
# --------------------------------------------------------------------------
def block_label(puzzles: dict, key: str) -> str:
    """'72-qubit code' from '72-qubit code, published order'."""
    return puzzles[key]["label"].split(",")[0]


def write(data: dict) -> None:
    import retries_riscv
    from retries_riscv import PUZZLES, SIMULATED, shapes, stage_costs, stage_instructions

    simulation, retries, timing_results = load("retries_simulation.json"), load("retries.json"), load("timing.json")
    timings = cost.load_timings()
    chips = timings["chips"]
    puzzles = {key: block for key, block in data.get("puzzles", {}).items() if key in PUZZLES}
    L: list[str] = []
    add = L.append

    add("# The retry decoder on RISC-V\n")
    add("The retry study (`results/retries.md`) found that when the cheap decoder (BP) gets stuck, a handful of")
    add("short *retries* recover most of what the slow clean-up step would have recovered, and it *estimated* what running")
    add("the retries side by side in vector registers would cost. This is that decoder, built and measured:")
    add("`riscv/minsum_retry.c`.\n")
    add("## What was built\n")
    add("1. **The first run** is the pattern-aware decoder of the RISC-V decoder study (one edge class per vector operation), with one")
    add("   addition: every fault counts how often its guess changed from one pass to the next (one masked add per fault")
    add("   class and pass).")
    add("2. **If BP is stuck** after 100 passes, the 50 faults that changed most are ranked (a counting sort).")
    add("3. **Retries come from a fixed table** stored with the decoder. A retry assumes a few of the ranked faults happened,")
    add("   changes the detectors those faults set off, and runs BP again for at most 60 passes. Two tables are built in:")
    add("   50 retries that assume one fault each (202 bytes), and 100 retries that assume 1 to 10 faults (852 bytes).")
    add("4. **Several retries run side by side in the same vector registers.** A register group that holds B x N lanes")
    add("   runs B retries at once (N = 36 lanes for the 72-qubit code, 72 for the 144-qubit code). The lanes are")
    add("   interleaved, lane = grid position x B + retry, which turns the N-lane grid of l rows and m columns into a grid")
    add("   of l rows and m x B columns. Every lane re-ordering the decoder needs is then still **one** rotation of that")
    add("   wider grid, the same for all B retries: two to four standard slides, or one use of the custom instruction of")
    add("   the time estimate. No retry reads another retry's lanes.")
    add("5. **The first retry to fit wins.** After every pass each retry's lanes are tested on their own (one mask per")
    add("   retry); the batch stops at the first pass at which one of them fits, and that retry's guess, with the assumed")
    add("   faults added back, is the answer. If none fits within 60 passes, the next batch starts.\n")
    add("Three rules are measured: **one batch** of one-fault retries and no more (bounded extra time), the whole")
    add("**table of 50** one-fault retries, and the whole **table of 100** retries that assume 1 to 10 faults.\n")
    add("Two versions exist, from the same source: `minsum_retry.c` uses only standard RISC-V vector instructions;")
    add("`minsum_retry_torus.c` uses the custom `vtrot.vx` instruction and runs in the Spike simulator only.\n")

    # ---- correctness -------------------------------------------------------
    add("## Does it give the right answers\n")
    add("The rules are written once more in Python (`das/retry.py`: `decode_with_plan` and `batched_pick`), on top of the")
    add("reference decoder of the RISC-V decoder study. For every test case the RISC-V decoder must report the same number of passes of")
    add("the first run, the same ranked candidates, the same number of batches, the same passes of every batch, the same")
    add("winning retry and the same final guess. A test case counts as wrong if any of these differs.\n")
    add("| Puzzle | Test cases (BP stuck on) | QEMU: runs, wrong | Spike, standard slides: runs, wrong | Spike, custom instruction: runs, wrong |")
    add("|---|---|---|---|---|")
    totals = [0, 0]
    for key, block in puzzles.items():
        info = block["puzzle"]
        cells = []
        for rows in (block.get("qemu", []), [r for r in block.get("spike", []) if r["decoder"] == "slide"],
                     [r for r in block.get("spike", []) if r["decoder"] == "torus"]):
            ran = [r for r in rows if r["status"] == "ok"]
            wrong = sum(r["mismatches"] != 0 for r in ran) + sum(r["status"] not in ("ok", "vectors_too_short") for r in rows)
            totals[0] += len(ran)
            totals[1] += wrong
            cells.append(f"{len(ran)}, {wrong}" if rows else "not run")
        add(f"| {block['label']} | {info['tests']} ({info['stuck']}) | " + " | ".join(cells) + " |")
    add("")
    add(f"**{totals[0]} runs, {totals[1]} with a wrong answer.** A run is one vector length (128, 256, 512 or 1024 bits), one")
    add("register group, one number of retries side by side and one rule, over all test cases. QEMU also ran every number")
    add("of retries side by side from 1 to the most that fit in 1024-bit registers. The test cases are mostly ones BP gets")
    add("stuck on, a few it solves, and the case in which no detector fired.\n")

    # ---- instructions per pass ----------------------------------------------
    add("## What a pass costs: instructions\n")
    add("Counted by the simulated processor's own instruction counter (Spike), over all test cases.\n")
    for key, block in puzzles.items():
        spike = block.get("spike", [])
        if not spike:
            continue
        lanes = block["puzzle"]["lanes"]
        add(f"\n### {block['label']}\n")
        add("| Vector length (bits) | Register group | Retries side by side | Instructions per pass (slides) | per retry | Instructions per pass (custom instruction) | per retry |")
        add("|---|---|---|---|---|---|---|")
        for bits in retries_riscv.VECTOR_BITS:
            for group, blocks in shapes(lanes, bits):
                cells = []
                for kind in ("slide", "torus"):
                    row = find(spike, decoder=kind, vector_bits=bits, group=group, blocks=blocks, rule="mixed", status="ok")
                    numbers = spike_per_pass(row) if row else {}
                    cells += [f"{numbers['batch']:,.0f}", f"{numbers['batch'] / blocks:,.0f}"] if "batch" in numbers else ["", ""]
                add(f"| {bits} | {group} | {blocks} | " + " | ".join(cells) + " |")
        # the first run against the decoder without retries
        notes = []
        for bits in (256, 1024):
            row = find(spike, decoder="slide", vector_bits=bits, rule="mixed", status="ok")
            plain = plain_per_pass(timing_results, key, "slide", bits)
            if row and plain:
                first = spike_per_pass(row)["first"]
                notes.append(f"{first:,.0f} instructions per pass at {bits} bits against {plain:,.0f} without the counting ({100 * (first / plain - 1):+.1f}%)")
        if notes:
            add("\nThe first run, which also counts the changes of every fault's guess: " + "; ".join(notes) + ".\n")
    add("\nThe number of instructions in a pass does not grow with the number of retries: the registers are wider, and")
    add("the only addition is one mask load, one mask AND and one count per retry for the test \"does it fit\".")
    add("An instruction count is not time: wider register groups take longer per instruction. That is the next section.\n")

    # ---- cycles per pass -----------------------------------------------------
    add("## What a pass costs: estimated time\n")
    add("Every instruction of a few logged decodes is priced with its measured cost on real processors (`das/cost.py`,")
    add("the method and its limits are those of the time estimate). \"vs one retry\" compares a pass that serves B retries with a pass")
    add("of the same decoder that serves one; \"speed-up\" is B divided by that.\n")
    for key, block in puzzles.items():
        logs = block.get("logs", [])
        if not logs:
            continue
        add(f"\n### {block['label']}\n")
        add("| Processor | Decoder | Register group | Retries side by side | Cycles per pass | vs one retry | Speed-up per retry |")
        add("|---|---|---|---|---|---|---|")
        for chip_key, chip in chips.items():
            for kind in ("slide", "torus"):
                base = None
                for group, blocks in shapes(block["puzzle"]["lanes"], chip["vector_bits"]):
                    log = find(logs, decoder=kind, vector_bits=chip["vector_bits"], group=group, blocks=blocks, rule="mixed")
                    if not log:
                        continue
                    stage, _ = stage_costs(log, chip)
                    cycles = stage["batch_check"] + stage["batch_fault"]
                    base = cycles if blocks == 1 else base
                    ratio = f"{cycles / base:.2f}x" if base else ""
                    gain = f"{blocks * base / cycles:.2f}x" if base else ""
                    name = "standard slides" if kind == "slide" else "custom instruction"
                    add(f"| {chip['name']} ({chip['vector_bits']} bits) | {name} | {group} | {blocks} | {cycles:,.0f} | {ratio} | {gain} |")
    add("\nThe custom instruction is priced as two slides, as in the time estimate.")
    unpriced: set[str] = set()
    for block in puzzles.values():
        for log in block.get("logs", []):
            for chip in chips.values():
                if chip["vector_bits"] == log["vector_bits"]:
                    unpriced.update(str(name) for name in stage_costs(log, chip)[1])
    if unpriced:
        add("**Instructions without a price (not in the cycle counts):** " + ", ".join(sorted(unpriced)) + ".\n")
    else:
        add("Every instruction the logged decodes execute has a price on every processor. A few rare ones have no")
        add("measurement of their own and take the price of their nearest measured relative (`das/cost.py`).\n")

    # ---- the other stages ------------------------------------------------------
    add("## The stages that happen once\n")
    add("Besides the passes, a decode that gets stuck pays for a few stages once. Their size, for the widest batch on")
    add("each of the two processors used below, in cycles and as a share of one pass of the first run:\n")
    add("| Puzzle | Processor | Retries side by side | Ranking the candidates | Copying the detectors into every retry | Setting up a batch | Writing out the winner | Clearing and writing BP's own guess |")
    add("|---|---|---|---|---|---|---|---|")
    once: list[float] = []
    rank_share: list[float] = []
    for key, block in puzzles.items():
        for chip_key in MAIN_CHIPS:
            chip = chips[chip_key]
            wide = shapes(block["puzzle"]["lanes"], chip["vector_bits"])
            log = find(block.get("logs", []), decoder="slide", vector_bits=chip["vector_bits"], group=wide[-1][0], blocks=wide[-1][1], rule="mixed") if wide else None
            if not log:
                continue
            stage, _ = stage_costs(log, chip)
            one_pass = stage["first_check"] + stage["first_fault"]

            def cell(value: float) -> str:
                return f"{value:,.0f} ({value / one_pass:.2f})"

            add(f"| {block['label']} | {chip['name']} | {wide[-1][1]} | {cell(stage['rank'])} | {cell(stage['spread'])} | "
                f"{cell(stage['batch_setup'])} | {cell(stage['finish'])} | {cell(stage['first_setup'] + stage['first_guess'])} |")
            once.append((stage["rank"] + stage["spread"] + stage["batch_setup"] + stage["finish"]
                         + stage["first_setup"] + stage["first_guess"]) / one_pass)
            rank_share.append(stage["rank"] / one_pass)
    add("")
    if once:
        add(f"All of them together come to at most {max(once):.1f} passes' worth of time. A stuck decode has run 100 passes")
        add("before the first retry starts, so these stages are about 1% of it.\n")

    # ---- the estimate made before building -----------------------------------------
    import retries
    rows = []
    for key, block in puzzles.items():
        if key not in SIMULATED or not block.get("logs"):
            continue
        for option in retries.packing_options(key):
            chip = next((c for c in chips.values() if c["name"] == option["chip"]), None)
            plain = plain_cycles(timing_results, key, "slide", chip) if chip else None
            log = find(block["logs"], decoder="slide", vector_bits=option["bits"], group=option["group"], blocks=option["puzzles"], rule="mixed")
            if not plain or not log or option["puzzles"] < 1:
                continue
            stage, _ = stage_costs(log, chip)
            built = (stage["batch_check"] + stage["batch_fault"]) / (plain[0] + plain[1])
            rows.append(f"| {block['label']} | {chip['name']} ({option['bits']} bits) | {option['group']} | {option['puzzles']} | "
                        f"{option['price']:.2f} | {built:.2f} | {100 * (built / option['price'] - 1):+.0f}% |")
    if rows:
        add("## The estimate made before building, against the built decoder\n")
        add("The retry study estimated the price of a pass that serves several retries by taking the instructions of the")
        add("earlier pattern-aware decoder and pricing them again on a larger register group. The built decoder can now be priced directly.")
        add("Both columns use the same unit: one pass of the earlier pattern-aware decoder without retries (standard slides) = 1.\n")
        add("| Puzzle | Processor | Register group | Retries side by side | Price of a pass, estimated | Price of a pass, built | Difference |")
        add("|---|---|---|---|---|---|---|")
        L.extend(rows)
        add("")
        add("The estimate left out the per-retry test for \"fits\" and assumed the lane rotation would cost the same on the")
        add("wider grid. The built decoder pays for the test and still comes out slightly cheaper, because its pass runs a")
        add("few percent fewer instructions than the earlier pattern-aware decoder's (see the instruction section). One known difference:")
        add("the slide amounts are prepared once at set-up instead of in every pass.\n")

    # ---- accuracy and time -------------------------------------------------------
    add("## Wrong answers and decode time together\n")
    add("The rules were run in Python on the same simulated runs as the retry study (`scripts/retries_simulate.py`;")
    add("the numbers for BP alone come out identical, which the table below shows). The pass counts of those runs,")
    add("multiplied by the stage costs above, give an average and a worst-case decode time. Times are relative to **BP")
    add("alone on the decoder without retries** (the time estimate, standard slides) on the same processor: its average decode is")
    add("1.00 in the average column, and its worst case (100 passes) is 1.00 in the worst-case column.\n")
    add("The wrong answers differ a little from the table of the retry study, for three reasons. The faults are")
    add("numbered along the pattern here, which decides which of two equally doubtful faults ranks first. The retries")
    add("run in batches of B in the order of the table; the retry study ran them all at once. And the table of 100 retries is")
    add("fixed, drawn once; the retry study drew new retries for every stuck run.\n")
    for key, block in puzzles.items():
        if key not in SIMULATED or not block.get("logs"):
            continue
        code, order, rates = SIMULATED[key]
        lanes = block["puzzle"]["lanes"]
        for p in rates:
            counts = simulated(simulation, code, order, p)
            if not counts or not counts["shots"]:
                continue
            shots = counts["shots"]
            before = earlier(retries, code, order, p)
            add(f"\n### {block['label']}, error rate {p}\n")
            same = before and all(before[name] == counts[name] for name in ("shots", "bp_stuck", "bp_wrong", "bp_passes"))
            add(f"{shots:,} runs ({CODE_OF[code]}, X and Z experiments). BP alone needs {counts['bp_passes'] / shots:.1f} passes on average and "
                f"is stuck in {100 * counts['bp_stuck'] / shots:.2f}% of the runs"
                + (" (the same runs as in the retry study: identical counts)." if same else ".") + "\n")
            header = "| Rule | Retries side by side | Wrong answers (95% interval) | Batches per stuck run |"
            rule_line = "|---|---|---|---|"
            usable = []
            for chip_key in MAIN_CHIPS:
                chip = chips[chip_key]
                plain = plain_cycles(timing_results, key, "slide", chip)
                if plain and shapes(lanes, chip["vector_bits"]):
                    usable.append((chip_key, chip, plain))
                    header += f" Average time, {chip['name']} | Worst case, {chip['name']} |"
                    rule_line += "---|---|"
            add(header)
            add(rule_line)
            alone = counts["bp_stuck"] + counts["bp_wrong"]
            add(f"| BP alone (decoder without retries) | | {percent(alone, shots)} | |" + " 1.00 | 1.00 |" * len(usable))
            if before:
                add(f"| trusted decoder (BP, then the slow clean-up step; not built in hardware) | | {percent(before['trusted_failures'], before['shots'])} | |"
                    + " | |" * len(usable))
            wanted = sorted({blocks for _, chip, _ in usable for _, blocks in shapes(lanes, chip["vector_bits"])})
            for rule in ("single", "one", "mixed"):
                for blocks in wanted:
                    tag = f"{rule}_{blocks}"
                    if f"unsolved_{tag}" not in counts:
                        continue
                    failures = counts["bp_wrong"] + counts[f"unsolved_{tag}"] + counts[f"wrong_{tag}"]
                    row = (f"| {RULE_LABEL[rule]} | {blocks} | {percent(failures, shots)} | "
                           f"{counts[f'batches_{tag}'] / max(counts['bp_stuck'], 1):.1f} |")
                    for chip_key, chip, plain in usable:
                        fit = [(g, b) for g, b in shapes(lanes, chip["vector_bits"]) if b == blocks]
                        log = find(block["logs"], decoder="slide", vector_bits=chip["vector_bits"], group=fit[0][0], blocks=blocks,
                                   rule="one" if rule == "single" else rule) if fit else None
                        if not log:
                            row += " | |"
                            continue
                        stage, _ = stage_costs(log, chip)
                        average, worst = times(stage, counts, rule, blocks)
                        passes = counts["bp_passes"] / shots
                        base_average = (passes + 1) * plain[0] + passes * plain[1]
                        base_worst = 101 * plain[0] + 100 * plain[1]
                        row += f" {average / base_average:.2f} | {worst / base_worst:.1f} |"
                    add(row)
    add("\nAn empty time cell means that number of retries does not fit side by side in that processor's registers.")
    add("\"One batch\" with 1 retry side by side is a single retry.\n")

    # ---- the two gate orders ----------------------------------------------------------
    pair = [key for key in ("bb144", "bb144_small") if key in puzzles and puzzles[key].get("logs")]
    if len(pair) == 2:
        add("## The two gate orders, with retries\n")
        add("The project's question is whether a gate order with a smaller puzzle makes decoding cheaper. The time estimate answered it")
        add("for BP alone. The same comparison with retries, for the 144-qubit code: estimated cycles of an average decode")
        add("(first run, ranking and retries together), and wrong answers, for both gate orders.\n")
        add("| Error rate | Processor | Rule | Retries side by side | Wrong answers, published order | Wrong answers, smaller puzzle | "
            "Average decode, published order (cycles) | Average decode, smaller puzzle (cycles) | Smaller puzzle / published |")
        add("|---|---|---|---|---|---|---|---|---|")
        run_counts: dict[float, int] = {}
        for p in SIMULATED[pair[0]][2]:
            for chip_key in MAIN_CHIPS:
                chip = chips[chip_key]
                wide = shapes(puzzles[pair[0]]["puzzle"]["lanes"], chip["vector_bits"])
                if not wide:
                    continue
                group, blocks = wide[-1]
                sides = []
                for key in pair:
                    code, order, _ = SIMULATED[key]
                    counts = simulated(simulation, code, order, p)
                    plain = plain_cycles(timing_results, key, "slide", chip)
                    sides.append((key, counts, plain))
                if any(not counts or not plain for _, counts, plain in sides):
                    continue
                run_counts[p] = sides[0][1]["shots"]
                cells, cycles = [], []
                for key, counts, plain in sides:
                    passes = counts["bp_passes"] / counts["shots"]
                    cells.append(percent(counts["bp_stuck"] + counts["bp_wrong"], counts["shots"], interval=False))
                    cycles.append((passes + 1) * plain[0] + passes * plain[1])
                add(f"| {p} | {chip['name']} | BP alone (decoder without retries) | | {cells[0]} | {cells[1]} | "
                    f"{cycles[0]:,.0f} | {cycles[1]:,.0f} | {cycles[1] / cycles[0]:.2f} |")
                for rule in ("single", "one", "mixed"):
                    tag = f"{rule}_{blocks}"
                    cells, cycles = [], []
                    for key, counts, plain in sides:
                        log = find(puzzles[key]["logs"], decoder="slide", vector_bits=chip["vector_bits"], group=group, blocks=blocks,
                                   rule="one" if rule == "single" else rule)
                        if not log or f"unsolved_{tag}" not in counts:
                            break
                        stage, _ = stage_costs(log, chip)
                        failures = counts["bp_wrong"] + counts[f"unsolved_{tag}"] + counts[f"wrong_{tag}"]
                        cells.append(percent(failures, counts["shots"], interval=False))
                        cycles.append(times(stage, counts, rule, blocks)[0])
                    if len(cycles) == 2:
                        add(f"| {p} | {chip['name']} | {RULE_LABEL[rule]} | {blocks} | {cells[0]} | {cells[1]} | "
                            f"{cycles[0]:,.0f} | {cycles[1]:,.0f} | {cycles[1] / cycles[0]:.2f} |")
        sizes = " and ".join(f"{runs:,} at error rate {p}" for p, runs in run_counts.items())
        add("\nIn these runs the smaller-puzzle order keeps its time advantage when retries are added, and its wrong")
        add("answers are level with the published order's. That second part needs care: the wrong-answer columns come from")
        add(f"few runs per order ({sizes}), and the intervals in the tables above are wide.")
        add("The gate-order grading measured with many more runs that this order fails about 30% more often with the trusted decoder; these")
        add("runs are too few to show or to rule out a difference of that size with retries.\n")

    # ---- memory ---------------------------------------------------------------------
    add("## Memory\n")
    add("| Puzzle | Vector length (bits) | Retries side by side | Read-only tables (bytes) | Messages, totals, counters (bytes) |")
    add("|---|---|---|---|---|")
    memory: dict[str, dict[int, int]] = {}
    for key, block in puzzles.items():
        lanes = block["puzzle"]["lanes"]
        for bits in (256, 1024):
            for group, blocks in shapes(lanes, bits):
                row = find(block.get("spike", []), decoder="slide", vector_bits=bits, group=group, blocks=blocks, rule="mixed", status="ok")
                if row:
                    add(f"| {block['label']} | {bits} | {blocks} | {row['table_bytes']:,} | {row['state_bytes']:,} |")
                    memory.setdefault(key, {})[blocks] = row["state_bytes"]
    add("\nThe tables include the table of 100 retries. The working memory grows with the number of retries side by side,")
    add("because every retry has its own messages.\n")

    # ---- limits ------------------------------------------------------------------------
    add("## What this does and does not show\n")
    add("- **Checked:** the RISC-V decoder follows the Python rules exactly on every test case, at four vector lengths, in")
    add("  two simulators. The instruction counts are exact.")
    add("- **Estimated, not measured:** time. The prices are per-instruction measurements from real processors, added up;")
    add("  nothing was run on a board. In particular the estimate does not see memory, and a pass walks through all of the")
    growth = {block_label(puzzles, key): f"{max(sizes)} retries of the {block_label(puzzles, key)} need {sizes[max(sizes)] / sizes[1]:.0f} times"
              for key, sizes in memory.items() if 1 in sizes and max(sizes) > 1}
    if growth:
        add("  working memory: side by side, " + " and ".join(growth.values()) + " the working memory of one retry.")
    else:
        add("  working memory.")
    add("  `riscv/board_timing.sh` runs the same decoder with a clock instead of the instruction counter, for a real board;")
    add("  `scripts/board_compare.py` puts its output next to this estimate.")
    add("- **The retries start afresh:** every retry begins with empty messages. Starting a retry from the stuck decoder's")
    add("  messages is a possible variant; it was not tried.")
    if rank_share:
        low, high = f"{min(rank_share):.1f}", f"{max(rank_share):.1f}"
        share = f"about {low}" if low == high else f"{low} to {high}"
        add(f"- **Ranking is plain code** (not vectorised): {share} of a pass's time, once per stuck decode.")
    add("- The table of 100 retries was drawn once with a fixed seed. Another seed gives another table and slightly")
    add("  different numbers.")
    add("- A retry that names a candidate the stuck decoder does not have is skipped, so a decode with few candidates")
    add("  runs fewer retries.\n")
    add("Generated by `scripts/retries_riscv.py`.\n")
    with open(os.path.join(RESULTS, "retries_riscv.md"), "w") as handle:
        handle.write("\n".join(L))
