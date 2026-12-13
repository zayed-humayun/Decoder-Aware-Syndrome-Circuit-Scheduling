"""Phase 7: what do PropHunt's improved circuits cost the decoder?

PropHunt (Viszlai, Maurya, Tannu, Martonosi, Chong; ASPLOS 2026) rewrites check
circuits gate by gate so that they fail less often. It never looks at the
decoder's work. This script takes the circuits PropHunt's repository ships,
before and after its improvement, and gives them this project's scores: size of
the decoding puzzle, BP passes, work, and failure rate with the trusted decoder.

Nothing from the PropHunt repository is run. `extract` reads its saved circuits
with the allow-list reader in das/prophunt.py and stores the first and last
circuit of each code in data/prophunt_schedules.json; `run` needs only that file.

Usage:
    python scripts/phase7_prophunt.py extract --repo path/to/PropHunt
    python scripts/phase7_prophunt.py run --p 0.003 --shots 40000 --workers 4
    python scripts/phase7_prophunt.py report
Results: results/phase7_prophunt.json and results/phase7_prophunt.md
"""
import argparse
import json
import os
import subprocess
import sys
import time

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
from das import DecoderSettings, DecodingPuzzle, run_decoding, wilson_interval  # noqa: E402
from das.prophunt import Schedule, cnot_layers, load_checkpoints, load_reported_rates, memory_circuit  # noqa: E402

DATA_PATH = os.path.join(ROOT, "data", "prophunt_schedules.json")
JSON_PATH = os.path.join(ROOT, "results", "phase7_prophunt.json")
REPORT_PATH = os.path.join(ROOT, "results", "phase7_prophunt.md")

# key -> (folder in PropHunt's data, rounds parameter d, label, the error rates PropHunt reports for it)
SURFACE_P = [1e-3, 3e-3, 5e-3, 7e-3, 9e-3, 1e-2]
OTHER_P = [5e-4, 1e-3, 3e-3, 5e-3, 7e-3]
CODES = {
    "surface_3": ("surface/d_3", 3, "Surface code [[9,1,3]]", SURFACE_P),
    "surface_5": ("surface/d_5", 5, "Surface code [[25,1,5]]", SURFACE_P),
    "surface_7": ("surface/d_7", 7, "Surface code [[49,1,7]]", SURFACE_P),
    "surface_9": ("surface/d_9", 9, "Surface code [[81,1,9]]", SURFACE_P),
    "lp_3": ("lp/d_3", 3, "LP code [[39,3,3]]", OTHER_P),
    "rqt_6": ("rqt/d_6", 6, "RQT code [[60,2,6]]", OTHER_P),
    "rqt_di_54": ("rqt_di_54/d_4", 4, "RQT code [[54,11,4]]", OTHER_P),
    "rqt_di_108": ("rqt_di_108/d_4", 4, "RQT code [[108,18,4]]", OTHER_P),
}


def extract(args) -> None:
    folder = os.path.join(args.repo, "scripts", "data")
    commit = subprocess.run(["git", "-C", args.repo, "rev-parse", "HEAD"], capture_output=True, text=True).stdout.strip()
    out = {
        "source": "https://github.com/jviszlai/PropHunt, scripts/data/*/checkpoint_graphs.pkl and iter_data.pkl",
        "commit": commit,
        "licence": "MIT License, Copyright (c) 2025 Joshua Viszlai",
        "note": "First and last saved circuit of each code, re-encoded as plain lists by scripts/phase7_prophunt.py. "
                "'before' lists, for a check and one of its qubits, the checks that act on that qubit earlier.",
        "codes": {},
    }
    for key, (sub, d, label, p_values) in CODES.items():
        steps = load_checkpoints(os.path.join(folder, sub, "checkpoint_graphs.pkl"))
        rates = load_reported_rates(os.path.join(folder, sub, "iter_data.pkl"))
        comparable = len(rates) == len(steps)  # otherwise the saved circuits and the reported rates are from different runs
        out["codes"][key] = {
            "label": label, "d": d, "saved_steps": len(steps), "reported_steps": len(rates),
            "layers_per_step": [len(cnot_layers(step)) for step in steps],
            "reported_p": p_values,
            "reported_rate_before": rates[0],
            "reported_rate_after": rates[len(steps) - 1] if comparable else None,
            "before": steps[0].as_dict(), "after": steps[-1].as_dict(),
        }
        print(f"{label}: {len(steps)} saved circuits, gate layers {len(cnot_layers(steps[0]))} -> {len(cnot_layers(steps[-1]))}")
    with open(DATA_PATH, "w") as handle:
        json.dump(out, handle, separators=(",", ":"))
    print(f"wrote {DATA_PATH} ({os.path.getsize(DATA_PATH) // 1024} kB)")


def load_results() -> dict:
    if os.path.exists(JSON_PATH):
        with open(JSON_PATH) as handle:
            return json.load(handle)
    return {"runs": {}}


def run(args) -> None:
    with open(DATA_PATH) as handle:
        stored = json.load(handle)["codes"]
    results = load_results()
    for key in args.codes:
        entry = stored[key]
        d = entry["d"]
        for p in args.p:
            for which in ("before", "after"):
                schedule = Schedule.from_dict(entry[which])
                start = time.time()
                block = {"code": key, "which": which, "p": p, "d": d, "layers": len(cnot_layers(schedule)), "bases": {}}
                for number, basis in enumerate("ZX"):
                    circuit = memory_circuit(schedule, p, d, basis)
                    watched = len(schedule.z_checks if basis == "Z" else schedule.x_checks)
                    puzzle = DecodingPuzzle.from_circuit(circuit, checks_per_layer=watched)
                    stats = run_decoding(circuit, puzzle, DecoderSettings(), shots=args.shots, max_failures=args.failures,
                                         workers=args.workers, seed=args.seed * 2 + number, chunk_shots=args.chunk)
                    structure = puzzle.stats()
                    block["bases"][basis] = {
                        "faults": structure["faults"], "connections": structure["edges"], "heaviest_row": structure["max_row_weight"],
                        "detectors": structure["detectors"],
                        "shots": stats.shots, "failures": stats.failures,
                        "bp_passes": stats.mean_iterations(100), "bp_solved": stats.solved_by_bp(100),
                    }
                results["runs"][f"{key}|{which}|{p}"] = block
                with open(JSON_PATH, "w") as handle:
                    json.dump(results, handle, indent=1)
                z, x = block["bases"]["Z"], block["bases"]["X"]
                print(f"{entry['label']} {which} p={p}: layers {block['layers']}, connections {z['connections']}+{x['connections']}, "
                      f"BP passes {z['bp_passes']:.1f}/{x['bp_passes']:.1f}, failures {z['failures']}/{z['shots']} + {x['failures']}/{x['shots']} "
                      f"[{time.time() - start:.0f} s]", flush=True)
    report()


def summary(block: dict) -> dict:
    """X and Z experiments together."""
    bases = block["bases"].values()
    shots = sum(b["shots"] for b in bases)
    failures = sum(b["failures"] for b in bases)
    connections = sum(b["connections"] for b in bases) / 2
    passes = sum(b["bp_passes"] for b in bases) / 2
    low, high = wilson_interval(failures, shots)
    d = block["d"]
    return {
        "layers": block["layers"], "faults": sum(b["faults"] for b in bases) / 2, "connections": connections,
        "heaviest_row": max(b["heaviest_row"] for b in bases), "passes": passes,
        "stuck": 1 - sum(b["bp_solved"] for b in bases) / 2,
        "work": sum(b["connections"] * b["bp_passes"] for b in bases) / 2,
        "shots": shots, "failures": failures,
        # PropHunt's own convention: failures / (d x runs)
        "rate": failures / (d * shots), "rate_low": low / d, "rate_high": high / d,
    }


def report() -> None:
    results = load_results()
    with open(DATA_PATH) as handle:
        stored = json.load(handle)
    lines = [
        "# Phase 7: what PropHunt's improved circuits cost the decoder",
        "",
        "PropHunt (Viszlai, Maurya, Tannu, Martonosi, Chong; ASPLOS 2026, arXiv 2601.17580) rewrites a check circuit gate by",
        "gate so that it fails less often. It does not look at the decoder's work. Here its own before and after",
        f"circuits, as shipped in its repository (commit {stored['commit'][:10]}), get this project's scores.",
        "",
        "- The circuits are read from PropHunt's saved files with an allow-list reader; none of its code is run. The gate",
        "  layers and the memory experiment are rebuilt by `das/prophunt.py` following PropHunt's own rules (perfect start and",
        "  end, d + 1 noisy rounds, noise on gates and measurements, none on idle qubits).",
        "- **Connections**: size of the decoding puzzle. **BP passes**: average, BP stopped at 100; a run in which no",
        "  detector fired needs no decoding and counts as 0 passes (on the small codes most runs are like that, so the",
        "  average is below 1). **Work**: connections x passes, with the circuit before improvement as 1.",
        "- **Failures per round**: with this project's trusted decoder (BP then OSD), counted PropHunt's way",
        "  (failures / (d x runs), X and Z experiments together), 95% interval in brackets.",
        "- **PropHunt's own figure**: the failure rate stored in its repository for the same circuit and error rate, where",
        "  there is one. It used different decoders (matching for surface codes, BP+LSD with 30 passes for the others), so",
        "  only rough agreement is expected; it is a check that the circuits were rebuilt correctly.",
        "- PropHunt did not test the bivariate bicycle codes of this project, so these are its codes, not ours.",
    ]
    ps = sorted({block["p"] for block in results["runs"].values()}, reverse=True)
    for p in ps:
        lines += ["", f"## Error rate {p}", ""]
        lines.append("| Code | Circuit | Gate layers | Connections | Heaviest row | BP passes | BP stuck | Work | Failures per round | PropHunt's own figure | Runs |")
        lines.append("|---|---|---|---|---|---|---|---|---|---|---|")
        for key, (_, _, label, p_values) in CODES.items():
            before = results["runs"].get(f"{key}|before|{p}")
            after = results["runs"].get(f"{key}|after|{p}")
            if not before or not after:
                continue
            base = summary(before)
            entry = stored["codes"][key]
            for which, block in (("before", before), ("after PropHunt", after)):
                s = summary(block)
                reported = entry["reported_rate_before" if which == "before" else "reported_rate_after"]
                own = f"{reported[p_values.index(p)]:.2e}" if reported and p in p_values else "none"
                lines.append(
                    f"| {label if which == 'before' else ''} | {which} | {s['layers']} | {s['connections']:,.0f} | {s['heaviest_row']} | "
                    f"{s['passes']:.2f} | {100 * s['stuck']:.2f}% | {s['work'] / base['work']:.2f} | "
                    f"{s['rate']:.2e} ({s['rate_low']:.2e} to {s['rate_high']:.2e}) | {own} | {s['shots']:,} |")
    with open(REPORT_PATH, "w") as handle:
        handle.write("\n".join(lines) + "\n")
    print(f"wrote {REPORT_PATH}")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    sub = parser.add_subparsers(dest="command", required=True)
    e = sub.add_parser("extract")
    e.add_argument("--repo", required=True, help="a clone of github.com/jviszlai/PropHunt")
    r = sub.add_parser("run")
    r.add_argument("--codes", nargs="+", default=list(CODES), choices=list(CODES))
    r.add_argument("--p", type=float, nargs="+", default=[0.003])
    r.add_argument("--shots", type=int, default=40000, help="most runs per experiment (X and Z each)")
    r.add_argument("--failures", type=int, default=400, help="stop an experiment after this many failures")
    r.add_argument("--workers", type=int, default=os.cpu_count() or 1)
    r.add_argument("--chunk", type=int, default=500)
    r.add_argument("--seed", type=int, default=0)
    sub.add_parser("report")
    args = parser.parse_args()
    {"extract": extract, "run": run, "report": lambda _: report()}[args.command](args)


if __name__ == "__main__":
    main()
