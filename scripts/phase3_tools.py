"""Phase 3, step 3: grade gate orders taken from a published tuning tool.

Proxima (Zhang et al., arXiv:2611.19715, Table 4) gives two gate orders for
these codes: one with 7 CNOT layers and one with 8. The rests sit in other
places than in the IBM circuit, so all three are built here in one common
layout (`das.uniform_round`: the CNOT layers, then one step that measures and
re-prepares every ancilla). The IBM order is graded in that layout too, which
ties these numbers to the ones from scripts/phase3_study.py.

Results go to results/phase3_tools.json, in the same form as
results/phase3_study.json; `python scripts/phase3_study.py report` prints both.

Usage:
    python scripts/phase3_tools.py accuracy bb72 --p 0.003 --failures 400
    python scripts/phase3_tools.py accuracy bb144 --p 0.004 --failures 150 --shots 40000
    python scripts/phase3_tools.py distance bb72 --trials 300
    python scripts/phase3_tools.py distance bb144 --rounds 4 --trials 4000 --bases X
"""
import argparse
import json
import os
import sys
import time

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
from das import (  # noqa: E402
    PROXIMA_7_SX,
    PROXIMA_7_SZ,
    PROXIMA_8_SX,
    PROXIMA_8_SZ,
    PUBLISHED_SX,
    PUBLISHED_SZ,
    DecodingPuzzle,
    NoiseModel,
    get_code,
    memory_circuit,
    score_circuit,
    uniform_round,
)
from das.distance import circuit_distance_bound  # noqa: E402

TOOLS_PATH = os.path.join(ROOT, "results", "phase3_tools.json")

CIRCUITS = {
    "ibm_uniform": {"label": "IBM order, 7 layers", "sx": PUBLISHED_SX, "sz": PUBLISHED_SZ},
    "proxima7": {"label": "Proxima order, 7 layers", "sx": PROXIMA_7_SX, "sz": PROXIMA_7_SZ},
    "proxima8": {"label": "Proxima order, 8 layers", "sx": PROXIMA_8_SX, "sz": PROXIMA_8_SZ},
}


def load() -> dict:
    if os.path.exists(TOOLS_PATH):
        with open(TOOLS_PATH) as handle:
            return json.load(handle)
    return {}


def save(data: dict) -> None:
    with open(TOOLS_PATH + ".tmp", "w") as handle:
        json.dump(data, handle, indent=1)
    os.replace(TOOLS_PATH + ".tmp", TOOLS_PATH)


def record_for(block: dict, key: str, code) -> dict:
    entry = CIRCUITS[key]
    spec = uniform_round(code, entry["sx"], entry["sz"])
    return block.setdefault(key, {
        "label": entry["label"], "sx": list(entry["sx"]), "sz": list(entry["sz"]),
        "layout": "uniform", "time_steps": spec.depth, "cnot_layers": spec.cnot_layers,
    })


def run_accuracy(args) -> None:
    code = get_code(args.code)
    data = load()
    block = data.setdefault(args.code, {})
    for key in args.circuits:
        record = record_for(block, key, code)
        runs = record.setdefault("runs", [])
        if any(r["p"] == args.p and r["seed"] == args.seed for r in runs) and not args.force:
            continue
        start = time.time()
        spec = uniform_round(code, CIRCUITS[key]["sx"], CIRCUITS[key]["sz"])
        score = score_circuit(
            code, spec, code.published_distance, NoiseModel.uniform(args.p),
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
        save(data)
        accuracy = score.accuracy()
        print(
            f"{args.code} {key} p={args.p}: {accuracy['failure_per_round']:.2e} "
            f"({accuracy['failure_per_round_low']:.2e} to {accuracy['failure_per_round_high']:.2e}), "
            f"{accuracy['failures']} failures in {accuracy['shots']:,} runs, connections {cost['connections']:.0f}, "
            f"BP passes {cost['mean_iterations_cap_100']:.1f}, {run['seconds']} s",
            flush=True,
        )


def run_distance(args) -> None:
    code = get_code(args.code)
    data = load()
    block = data.setdefault(args.code, {})
    for key in args.circuits:
        record = record_for(block, key, code)
        previous = record.get("distance")
        if previous and previous["trials"] >= args.trials and set(args.bases) <= set(previous.get("bases", "XZ")) and not args.force:
            continue
        start = time.time()
        rounds = args.rounds or code.published_distance
        spec = uniform_round(code, CIRCUITS[key]["sx"], CIRCUITS[key]["sz"])
        result = {"trials": args.trials, "rounds": rounds, "bases": args.bases}
        for basis in args.bases:
            puzzle = DecodingPuzzle.from_circuit(memory_circuit(code, spec, rounds, NoiseModel.uniform(0.003), basis), code)
            result[basis] = circuit_distance_bound(puzzle, trials=args.trials, workers=args.workers, seed=args.seed)
        result["bound"] = min(result[b]["bound"] for b in args.bases)
        if previous and previous.get("bound") is not None:
            result["bound"] = min(result["bound"], previous["bound"])  # a bound never gets worse
        record["distance"] = result
        save(data)
        detail = ", ".join(f"{b} {result[b]['bound']} x{result[b]['found'][result[b]['bound']]}" for b in args.bases)
        print(f"{args.code} {key}: fooled by {result['bound']} faults ({detail}), {time.time() - start:.0f} s", flush=True)


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("action", choices=["accuracy", "distance"])
    parser.add_argument("code", nargs="?", default="bb72")
    parser.add_argument("--circuits", nargs="*", default=list(CIRCUITS), choices=list(CIRCUITS))
    parser.add_argument("--p", type=float, default=0.003)
    parser.add_argument("--failures", type=int, default=400, help="stop each experiment after this many failures")
    parser.add_argument("--shots", type=int, default=60000, help="most runs per experiment")
    parser.add_argument("--trials", type=int, default=300)
    parser.add_argument("--rounds", type=int, default=None, help="rounds for the distance search (default: the code distance)")
    parser.add_argument("--bases", default="XZ", help="experiments for the distance search: X, Z or XZ")
    parser.add_argument("--seed", type=int, default=1)
    parser.add_argument("--workers", type=int, default=os.cpu_count() or 1)
    parser.add_argument("--force", action="store_true")
    args = parser.parse_args()
    {"accuracy": run_accuracy, "distance": run_distance}[args.action](args)


if __name__ == "__main__":
    main()
