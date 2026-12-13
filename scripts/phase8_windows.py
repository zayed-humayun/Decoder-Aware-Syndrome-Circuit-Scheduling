"""Phase 8: small and adaptive decoding windows.

A long memory experiment is decoded a window of W rounds at a time (das/window.py),
keeping one round of decisions per step. Compared on the same simulated runs:

* fixed windows of d, 2d/3, d/2 and d/3 rounds (d = code distance; d is the usual choice),
* adaptive windows in the spirit of ADaPT (Oberoi, Viszlai, Chong): a small window
  first, and a bigger one only where BP did not solve the small one quickly,
* the whole experiment decoded at once (not possible in real time; the reference).

Inside every window the decoder is BP (at most 100 passes) followed by the slow
clean-up step (OSD) when BP is stuck.

Usage:
    python scripts/phase8_windows.py run --code bb72 --p 0.003 --shots 6000 --workers 4
    python scripts/phase8_windows.py report
Results: results/phase8_windows.json and results/phase8_windows.md
"""
import argparse
import json
import multiprocessing as mp
import os
import sys
import time

import numpy as np

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
from das import DecoderSettings, DecodingPuzzle, NoiseModel, get_code, memory_circuit, published_round, wilson_interval  # noqa: E402
from das.scoring import make_decoder, passes_used  # noqa: E402
from das.window import PASS_CAP, WindowPlan, WindowPolicy  # noqa: E402
from phase6_retries import CODE_LABEL, ORDERS, seed_of  # noqa: E402

JSON_PATH = os.path.join(ROOT, "results", "phase8_windows.json")
REPORT_PATH = os.path.join(ROOT, "results", "phase8_windows.md")
QUICK = 10  # "solved quickly": within this many BP passes
COUNT_KEYS = ("windows", "bigger", "passes", "work", "cleanup")


def policies(d: int) -> list[WindowPolicy]:
    half, third = d // 2, d // 3
    out = [WindowPolicy(f"fixed {w}", w) for w in (d, 2 * d // 3, half, third)]
    for small, big in ((third, half), (third, d), (half, d)):
        out.append(WindowPolicy(f"{small}, then {big} if BP is stuck", small, big, PASS_CAP))
        out.append(WindowPolicy(f"{small}, then {big} unless BP solved it within {QUICK} passes", small, big, QUICK))
    return out


_W: dict = {}


def _init(code_name: str, order_name: str, basis: str, p: float, rounds: int) -> None:
    code = get_code(code_name)
    sx, sz = ORDERS[code_name][order_name]
    circuit = memory_circuit(code, published_round(code, sx, sz), rounds, NoiseModel.uniform(p), basis)
    puzzle = DecodingPuzzle.from_circuit(circuit, code)
    settings = DecoderSettings(max_iter=PASS_CAP)
    matrix = puzzle.check_matrix().tocsr()
    _W.update(
        circuit=circuit, plan=WindowPlan(puzzle, settings), policies=policies(code.published_distance),
        whole=make_decoder(matrix, puzzle.priors(), settings), observables=puzzle.observable_matrix().tocsr().astype(np.int32),
        connections=int(matrix.nnz),
    )


def empty(names: list[str]) -> dict:
    return {name: dict({key: 0 for key in COUNT_KEYS}, failures=0) for name in names}


def _chunk(task: tuple[int, int]) -> dict:
    shots, seed = task
    plan: WindowPlan = _W["plan"]
    detectors, actual = _W["circuit"].compile_detector_sampler(seed=seed).sample(shots, separate_observables=True)
    detectors = detectors.astype(np.uint8)
    out = empty([policy.name for policy in _W["policies"]] + ["whole"])
    for shot in range(shots):
        syndrome = detectors[shot]
        for policy in _W["policies"]:
            counts = out[policy.name]
            predicted = plan.decode(syndrome, policy, counts)
            counts["failures"] += bool(np.any(predicted.astype(bool) != actual[shot]))
        whole = _W["whole"]
        guess = np.asarray(whole.decode(syndrome)).astype(np.int32)
        solved = bool(whole.converge)
        passes = min(passes_used(whole, syndrome), PASS_CAP) if solved else PASS_CAP
        counts = out["whole"]
        counts["windows"] += 1
        counts["passes"] += passes
        counts["work"] += passes * _W["connections"]
        counts["cleanup"] += not solved
        counts["failures"] += bool(np.any(((_W["observables"] @ guess) & 1).astype(bool) != actual[shot]))
    return out


def run(args) -> None:
    data = load()
    code = get_code(args.code)
    rounds = args.rounds or 5 * code.published_distance
    for p in args.p:
        for order_name in args.orders:
            for number, basis in enumerate(args.bases):
                start = time.time()
                sizes = [args.chunk] * (args.shots // args.chunk) + ([args.shots % args.chunk] if args.shots % args.chunk else [])
                tasks = [(size, seed_of(args.seed * 2 + number, index)) for index, size in enumerate(sizes)]
                total = None
                with mp.get_context().Pool(args.workers, initializer=_init, initargs=(args.code, order_name, basis, p, rounds)) as pool:
                    for part in pool.imap(_chunk, tasks):
                        if total is None:
                            total = part
                        else:
                            for name, counts in part.items():
                                for key, value in counts.items():
                                    total[name][key] += value
                block = {"code": args.code, "order": order_name, "basis": basis, "p": p, "rounds": rounds,
                         "shots": args.shots, "seed": args.seed, "policies": total}
                data["runs"][f"{args.code}|{order_name}|{basis}|{p}"] = block
                with open(JSON_PATH, "w") as handle:
                    json.dump(data, handle, indent=1)
                d = code.published_distance
                print(f"{args.code} {order_name} {basis} p={p} ({rounds} rounds, {args.shots} runs): failures "
                      + ", ".join(f"{name}: {total[name]['failures']}" for name in (f"fixed {d}", f"fixed {d // 2}", f"fixed {d // 3}", "whole"))
                      + f"  [{time.time() - start:.0f} s]", flush=True)
    report()


def load() -> dict:
    if os.path.exists(JSON_PATH):
        with open(JSON_PATH) as handle:
            return json.load(handle)
    return {"runs": {}}


def pooled(data: dict, code: str, order_name: str, p: float) -> dict | None:
    """X and Z experiments added together."""
    blocks = [data["runs"].get(f"{code}|{order_name}|{basis}|{p}") for basis in "XZ"]
    blocks = [block for block in blocks if block]
    if not blocks:
        return None
    total = {"shots": sum(block["shots"] for block in blocks), "rounds": blocks[0]["rounds"], "bases": len(blocks), "policies": {}}
    for name in blocks[0]["policies"]:
        total["policies"][name] = {key: sum(block["policies"][name][key] for block in blocks) for key in COUNT_KEYS + ("failures",)}
    return total


def report() -> None:
    data = load()
    lines = [
        "# Phase 8: small and adaptive decoding windows",
        "",
        "Idea from ADaPT (Oberoi, Viszlai, Chong, arXiv 2605.01149); the implementation is my own (`das/window.py`) and",
        "uses a simpler trust signal than the paper.",
        "",
        "- A long memory experiment is decoded one window of W rounds at a time; each step makes the decisions about the",
        "  oldest round final and moves on by one round. The usual choice is W = d (the code distance).",
        "- **Adaptive**: decode with a small window first; where that attempt is not trusted, decode the same place again",
        f"  with a bigger window. Two trust rules: BP solved the small window at all (within {PASS_CAP} passes), or BP solved it",
        f"  within {QUICK} passes.",
        f"- Inside every window: BP, at most {PASS_CAP} passes, then the slow clean-up step (OSD) if BP is stuck.",
        "- **Failures per round**: 95% interval in brackets, X and Z experiments added together. **Work per round**:",
        "  connections x BP passes summed over all windows, divided by the number of rounds, with the window of d rounds",
        "  as 1 (it is what the pattern-aware RISC-V decoder's time follows: its instructions per pass grow with the",
        "  connections). A window in which no detector is left to explain needs no decoding and counts as 0 passes.",
        "  **Second tries**: share of steps where the bigger window was used. **Clean-up**: share of window decodings",
        "  where BP was stuck and OSD ran.",
        "- **All at once** decodes the whole experiment in one piece. It cannot be done in real time and is only a reference.",
    ]
    for code_name in ORDERS:
        d = get_code(code_name).published_distance
        ps = sorted({block["p"] for block in data["runs"].values() if block["code"] == code_name}, reverse=True)
        for p in ps:
            totals = [(name, pooled(data, code_name, name, p)) for name in ORDERS[code_name]]
            totals = [(name, total) for name, total in totals if total]
            if not totals:
                continue
            rounds = totals[0][1]["rounds"]
            lines += ["", f"## {CODE_LABEL[code_name].split(',')[0]}, {rounds} rounds, error rate {p}", ""]
            lines.append("Runs: " + ", ".join(f"{name} order {total['shots']:,}" for name, total in totals) + ".")
            for name, total in totals:
                lines += ["", f"{name.capitalize()} order:", ""]
                lines.append("| Window | Failures per round | Work per round | BP passes per window | Second tries | Clean-up |")
                lines.append("|---|---|---|---|---|---|")
                base = total["policies"][f"fixed {d}"]["work"]
                names = [n for n in total["policies"] if n != "whole"] + ["whole"]
                for policy in names:
                    c = total["policies"][policy]
                    low, high = wilson_interval(c["failures"], total["shots"])
                    per = lambda x: 1 - (1 - x) ** (1 / rounds)  # noqa: E731
                    label = "all at once (reference)" if policy == "whole" else policy
                    steps = c["windows"] - c["bigger"]
                    lines.append(
                        f"| {label} | {per(c['failures'] / total['shots']):.2e} ({per(low):.2e} to {per(high):.2e}) | "
                        f"{c['work'] / base:.2f} | {c['passes'] / c['windows']:.1f} | "
                        f"{'' if policy == 'whole' or not c['bigger'] and 'then' not in policy else f'{100 * c['bigger'] / steps:.1f}%'} | "
                        f"{100 * c['cleanup'] / c['windows']:.1f}% |")
    with open(REPORT_PATH, "w") as handle:
        handle.write("\n".join(lines) + "\n")
    print(f"wrote {REPORT_PATH}")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    sub = parser.add_subparsers(dest="command", required=True)
    r = sub.add_parser("run")
    r.add_argument("--code", required=True, choices=list(ORDERS))
    r.add_argument("--p", type=float, nargs="+", required=True)
    r.add_argument("--rounds", type=int, default=None, help="rounds of the experiment (default: 5 x the code distance)")
    r.add_argument("--shots", type=int, default=2000, help="runs per experiment (X and Z each)")
    r.add_argument("--orders", nargs="+", default=["published", "smaller puzzle"])
    r.add_argument("--bases", default="XZ")
    r.add_argument("--workers", type=int, default=os.cpu_count() or 1)
    r.add_argument("--chunk", type=int, default=50)
    r.add_argument("--seed", type=int, default=0)
    sub.add_parser("report")
    args = parser.parse_args()
    if args.command == "run":
        run(args)
    else:
        report()


if __name__ == "__main__":
    main()
