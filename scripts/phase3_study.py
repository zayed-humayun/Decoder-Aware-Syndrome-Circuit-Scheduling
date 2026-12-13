"""Phase 3, step 2: grade the families of same-length gate orders.

Run scripts/phase3_orders.py first. Every result is added to
results/phase3_study.json as soon as it is measured, so runs can be stopped,
continued and topped up with more simulated runs (use a new --seed).

Usage:
    python scripts/phase3_study.py distance bb72 --trials 300
        how few faults can fool one order of each family (both experiments)

    python scripts/phase3_study.py distance bb144 --rounds 4 --trials 6000 --families 1 14
        the same for a large code: short experiment, long search, chosen families

    python scripts/phase3_study.py accuracy bb72 --p 0.003 --failures 400 --members 2
        decoder effort and accuracy for 2 orders of every family

    python scripts/phase3_study.py accuracy bb144 --p 0.003 --failures 100 --shots 30000 --families 1 6 --seed 2
        the same for chosen families only (family numbers as in results/phase3_orders.md)

    python scripts/phase3_study.py report
        write results/phase3.md from everything measured so far
"""
import argparse
import json
import os
import sys
import time

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
from das import (  # noqa: E402
    PUBLISHED_SX,
    PUBLISHED_SZ,
    DecodingPuzzle,
    NoiseModel,
    either_fails,
    get_code,
    memory_circuit,
    per_round,
    published_round,
    score_circuit,
    wilson_interval,
)
from das.distance import circuit_distance_bound  # noqa: E402

ORDERS_PATH = os.path.join(ROOT, "results", "phase3_orders.json")
STUDY_PATH = os.path.join(ROOT, "results", "phase3_study.json")
TOOLS_PATH = os.path.join(ROOT, "results", "phase3_tools.json")  # made by scripts/phase3_tools.py
REPORT_PATH = os.path.join(ROOT, "results", "phase3.md")


# ----- storage ------------------------------------------------------------------
def load(path: str) -> dict:
    if os.path.exists(path):
        with open(path) as handle:
            return json.load(handle)
    return {}


def save(study: dict) -> None:
    with open(STUDY_PATH + ".tmp", "w") as handle:
        json.dump(study, handle, indent=1)
    os.replace(STUDY_PATH + ".tmp", STUDY_PATH)


def order_key(order) -> str:
    return json.dumps([list(order[0]), list(order[1])])


def family_members(name: str, members: int) -> dict[int, list]:
    """Family number -> the orders to study (the family's example first, then others spread through it)."""
    orders = load(ORDERS_PATH)
    if name not in orders:
        sys.exit(f"run scripts/phase3_orders.py {name} first")
    chosen = {}
    for family in orders[name]["families"]:
        all_members = sorted(
            (tuple(s["sx"]), tuple(s["sz"])) for s in orders[name]["shapes"] if s["look"] == family["look"]
        )
        first = (tuple(family["example"][0]), tuple(family["example"][1]))
        if family["has_published"]:
            first = (PUBLISHED_SX, PUBLISHED_SZ)
        rest = [m for m in all_members if m != first]
        step = max(1, len(rest) // max(1, members - 1)) if members > 1 else 1
        picks = [first] + rest[::step][: members - 1]
        chosen[family["family"]] = picks
    return chosen


def rounds_for(code) -> int:
    return code.published_distance


# ----- measurements -------------------------------------------------------------
def run_distance(args) -> None:
    code = get_code(args.code)
    study = load(STUDY_PATH)
    block = study.setdefault(args.code, {})
    for family, picks in family_members(args.code, args.members).items():
        if args.families and family not in args.families:
            continue
        for order in picks:
            record = block.setdefault(order_key(order), {"family": family, "sx": order[0], "sz": order[1]})
            previous = record.get("distance")
            if previous and previous["trials"] >= args.trials and set(args.bases) <= set(previous.get("bases", "XZ")) and not args.force:
                continue
            start = time.time()
            rounds = args.rounds or rounds_for(code)
            result = {"trials": args.trials, "rounds": rounds, "bases": args.bases}
            for basis in args.bases:
                circuit = memory_circuit(code, published_round(code, *order), rounds, NoiseModel.uniform(0.003), basis)
                puzzle = DecodingPuzzle.from_circuit(circuit, code)
                result[basis] = circuit_distance_bound(puzzle, trials=args.trials, workers=args.workers, seed=args.seed)
            result["bound"] = min(result[b]["bound"] for b in args.bases)
            if previous and previous.get("bound") is not None:
                result["bound"] = min(result["bound"], previous["bound"])  # a bound never gets worse
            record["distance"] = result
            save(study)
            detail = ", ".join(f"{b} {result[b]['bound']} x{result[b]['found'][result[b]['bound']]}" for b in args.bases)
            print(f"{args.code} family {family} {order}: fooled by {result['bound']} faults ({detail}), {time.time() - start:.0f} s", flush=True)


def run_accuracy(args) -> None:
    code = get_code(args.code)
    study = load(STUDY_PATH)
    block = study.setdefault(args.code, {})
    for family, picks in family_members(args.code, args.members).items():
        if args.families and family not in args.families:
            continue
        for order in picks:
            record = block.setdefault(order_key(order), {"family": family, "sx": order[0], "sz": order[1]})
            runs = record.setdefault("runs", [])
            if any(r["p"] == args.p and r["seed"] == args.seed for r in runs) and not args.force:
                continue
            start = time.time()
            score = score_circuit(
                code, published_round(code, *order), rounds_for(code), NoiseModel.uniform(args.p),
                shots=args.shots, max_failures=args.failures, workers=args.workers, seed=args.seed,
            )
            cost = score.cost()
            run = {
                "p": args.p, "seed": args.seed, "rounds": score.rounds,
                "connections": cost["connections"], "connections_to_store": cost["connections_to_store"],
                "largest_row": cost["largest_row"], "pattern_kept": cost["pattern_kept"],
                "bases": {b: s.decoding.as_dict() for b, s in score.bases.items()},
                "seconds": round(time.time() - start, 1),
            }
            runs.append(run)
            save(study)
            accuracy = score.accuracy()
            print(
                f"{args.code} family {family} p={args.p} {order}: {accuracy['failure_per_round']:.2e} "
                f"({accuracy['failure_per_round_low']:.2e} to {accuracy['failure_per_round_high']:.2e}), "
                f"{accuracy['failures']} failures in {accuracy['shots']:,} runs, BP passes {cost['mean_iterations_cap_100']:.1f}, "
                f"{run['seconds']} s",
                flush=True,
            )


# ----- report -------------------------------------------------------------------
def pooled(runs: list[dict], p: float) -> dict | None:
    """Add up all runs of one order at one error rate."""
    runs = [r for r in runs if r["p"] == p]
    if not runs:
        return None
    rates, lows, highs, total = [], [], [], {"shots": 0, "failures": 0}
    effort = {"bp_solved_within_100": 0.0, "bp_solved_within_30": 0.0, "mean_iterations_cap_100": 0.0}
    weight = 0
    for basis in "XZ":
        shots = sum(r["bases"][basis]["shots"] for r in runs)
        failures = sum(r["bases"][basis]["failures"] for r in runs)
        low, high = wilson_interval(failures, shots)
        rates.append(failures / shots)
        lows.append(low)
        highs.append(high)
        total["shots"] += shots
        total["failures"] += failures
        for r in runs:
            for key in effort:
                effort[key] += r["bases"][basis][key] * r["bases"][basis]["shots"]
            weight += r["bases"][basis]["shots"]
    rounds = runs[0]["rounds"]
    return {
        "rate": per_round(either_fails(*rates), rounds),
        "low": per_round(either_fails(*lows), rounds),
        "high": per_round(either_fails(*highs), rounds),
        **total,
        **{key: value / weight for key, value in effort.items()},
        "connections": runs[0]["connections"],
        "connections_to_store": runs[0]["connections_to_store"],
        "largest_row": runs[0]["largest_row"],
    }


def order_text(record: dict, published_key: str, key: str) -> str:
    text = "".join("-" if d is None else str(d) for d in record["sx"]) + " / " + "".join("-" if d is None else str(d) for d in record["sz"])
    return text + (" (published)" if key == published_key else "")


def tools_tables(code, block: dict, published_record: dict | None) -> list[str]:
    """Tables for the gate orders taken from a published tuning tool (scripts/phase3_tools.py)."""
    lines = [
        "\nGate orders from a published tuning tool (Proxima, arXiv:2611.19715), all built in one common layout "
        "(the CNOT layers, then one step that measures and re-prepares every ancilla), so their numbers compare "
        "with each other. The IBM order in the IBM layout, from the tables above, is repeated for reference.\n",
    ]

    def text(order) -> str:
        return "".join("-" if d is None else str(d) for d in order)

    for p in sorted({r["p"] for record in block.values() for r in record.get("runs", [])}):
        reference = pooled(block.get("ibm_uniform", {}).get("runs", []), p)
        lines.append(f"\nError rate {p}, {rounds_for(code)} rounds:\n")
        lines.append("| Circuit | Gate order (X checks / Z checks) | Fooled by | Connections | Heaviest row | BP passes | Work per run (IBM order = 1) | Failures per round | Runs | Failures |")
        lines.append("|---|---|---|---|---|---|---|---|---|---|")
        rows = [(record["label"], record) for record in block.values()]
        if published_record:
            rows.append(("IBM order, IBM layout", published_record))
        for label, record in rows:
            data = pooled(record.get("runs", []), p)
            if not data:
                continue
            work = data["connections"] * data["mean_iterations_cap_100"]
            relative = f"{work / (reference['connections'] * reference['mean_iterations_cap_100']):.2f}" if reference else ""
            lines.append(
                f"| {label} | {text(record['sx'])} / {text(record['sz'])} | {record.get('distance', {}).get('bound', '')} | "
                f"{data['connections']:.0f} | {data['largest_row']} | {data['mean_iterations_cap_100']:.1f} | {relative} | "
                f"{data['rate']:.2e} ({data['low']:.2e} to {data['high']:.2e}) | {data['shots']:,} | {data['failures']} |"
            )
    searched = [(record["label"], record["distance"]) for record in block.values() if record.get("distance")]
    if searched:
        lines.append("\nSearch behind \"fooled by\" (rounds, trials per experiment, experiments): " + "; ".join(
            f"{label}: {d['rounds']}, {d['trials']:,}, {d['bases']}" for label, d in searched) + ".")
    return lines


def run_report(args) -> None:
    study = load(STUDY_PATH)
    orders = load(ORDERS_PATH)
    published_key = order_key((PUBLISHED_SX, PUBLISHED_SZ))
    lines = [
        "# Phase 3 results: every same-length gate order, graded\n",
        "The 936 working gate orders fall into a few families of look-alike puzzles for each code "
        "(`results/phase3_orders.md`). One or two orders of each family are graded here. "
        "A gate order is written as the neighbour used in each of the 7 layers, `-` meaning the checks rest.\n",
        "- **Fooled by**: the smallest number of faults found that changes the stored information without\n"
        "  setting off any detector (an upper bound on the circuit distance). Larger is better.\n"
        "- **Work per run**: connections x average BP passes (BP stopped at 100 passes), relative to the\n"
        "  published order. Smaller is better.\n"
        "- **Failures per round**: with the trusted decoder, 95% interval in brackets. Smaller is better.\n",
    ]
    tools = load(TOOLS_PATH)
    for name in list(study) + [n for n in tools if n not in study]:
        block = study.get(name, {})
        code = get_code(name)
        if not block:
            lines.append(f"\n## {code}\n")
            lines += tools_tables(code, tools[name], None)
            continue
        families = {f["family"]: f for f in orders.get(name, {}).get("families", [])}
        rows = sorted(((record["family"], key, record) for key, record in block.items()), key=lambda row: (row[0], row[1]))
        lines.append(f"\n## {code}: {len(families)} families\n")

        lines.append("How few faults fool one order of each family:\n")
        lines.append("| Family | Orders in family | Puzzle size | Gate order (X checks / Z checks) | Fooled by | Search (rounds, trials per experiment, experiments) |")
        lines.append("|---|---|---|---|---|---|")
        sizes = sorted({f["connections"] for f in families.values()})
        for family, key, record in rows:
            distance = record.get("distance")
            if not distance:
                continue
            info = families.get(family, {})
            size = "smaller" if len(sizes) > 1 and info.get("connections") == sizes[0] else "standard"
            search = f"{distance.get('rounds', rounds_for(code))}, {distance['trials']:,}, {distance.get('bases', 'XZ')}"
            lines.append(f"| {family} | {info.get('orders', '')} | {size} | {order_text(record, published_key, key)} | {distance['bound']} | {search} |")

        for p in sorted({r["p"] for _, _, record in rows for r in record.get("runs", [])}):
            reference = pooled(block.get(published_key, {}).get("runs", []), p)
            lines.append(f"\nDecoder effort and accuracy at error rate {p}, {rounds_for(code)} rounds:\n")
            lines.append("| Family | Gate order (X checks / Z checks) | Fooled by | Connections | To store | Heaviest row | BP passes | Work per run | Failures per round | Runs | Failures |")
            lines.append("|---|---|---|---|---|---|---|---|---|---|---|")
            for family, key, record in rows:
                data = pooled(record.get("runs", []), p)
                if not data:
                    continue
                work = data["connections"] * data["mean_iterations_cap_100"]
                relative = f"{work / (reference['connections'] * reference['mean_iterations_cap_100']):.2f}" if reference else ""
                lines.append(
                    f"| {family} | {order_text(record, published_key, key)} | {record.get('distance', {}).get('bound', '')} | "
                    f"{data['connections']:.0f} | {data['connections_to_store']:.0f} | {data['largest_row']} | "
                    f"{data['mean_iterations_cap_100']:.1f} | {relative} | "
                    f"{data['rate']:.2e} ({data['low']:.2e} to {data['high']:.2e}) | {data['shots']:,} | {data['failures']} |"
                )
        if name in tools:
            lines += tools_tables(code, tools[name], block.get(published_key))
    lines.append("\nGenerated by `scripts/phase3_study.py report`.\n")
    with open(REPORT_PATH, "w") as handle:
        handle.write("\n".join(lines))
    print("\n".join(lines))


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("action", choices=["distance", "accuracy", "report"])
    parser.add_argument("code", nargs="?", default="bb72")
    parser.add_argument("--p", type=float, default=0.003)
    parser.add_argument("--failures", type=int, default=400, help="stop each experiment after this many failures")
    parser.add_argument("--shots", type=int, default=60000, help="most runs per experiment")
    parser.add_argument("--members", type=int, default=1, help="orders to study per family")
    parser.add_argument("--families", type=int, nargs="*", default=None)
    parser.add_argument("--trials", type=int, default=300)
    parser.add_argument("--rounds", type=int, default=None, help="rounds for the distance search (default: the code distance)")
    parser.add_argument("--bases", default="XZ", help="experiments for the distance search: X, Z or XZ")
    parser.add_argument("--seed", type=int, default=1)
    parser.add_argument("--workers", type=int, default=os.cpu_count() or 1)
    parser.add_argument("--force", action="store_true")
    args = parser.parse_args()
    {"distance": run_distance, "accuracy": run_accuracy, "report": run_report}[args.action](args)


if __name__ == "__main__":
    main()
