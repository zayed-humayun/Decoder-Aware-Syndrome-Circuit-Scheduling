"""Phase 7, part 2: letting PropHunt search on this project's own code.

Part 1 (archive/phase7_part1_prophunt_circuits/phase7_prophunt.py) scored the circuits PropHunt shipped for its
own codes. Here PropHunt itself is run on the 72-qubit bivariate bicycle code,
starting from a gate order of this project, in two ways:

* `prophunt`: PropHunt as published (Viszlai, Maurya, Tannu, Martonosi, Chong;
  github.com/jviszlai/PropHunt). It changes one check at a time and, among the
  changes that work, takes the one with the fewest gate layers. It does not
  look at the decoder.
* `symmetric`: a decoder-aware variant written for this project on top of
  PropHunt's own error model and error search. Every change is made to all
  checks of a type at once, so the circuit keeps the code's repeating pattern,
  which the vector decoder of Phases 4 to 6 depends on. Among the changes that
  work it takes the one with the smallest decoding puzzle.

`grade` then gives the circuits found this project's scores (puzzle size, BP
passes, failures with the trusted decoder), all in one common layout.

The two search commands need a copy of PropHunt and a few extra packages; the
other commands need only the circuits stored in results/phase7_search.json.

    git clone https://github.com/jviszlai/PropHunt       (commit 4b04cd0f42 was used)
    pip install z3-solver==4.15.1.0 galois networkx parse python-sat cirq-core qldpc
    PROPHUNT_DIR=path/to/PropHunt python scripts/phase7_search.py prophunt --start "smaller puzzle"
    PROPHUNT_DIR=path/to/PropHunt python scripts/phase7_search.py symmetric --start "smaller puzzle"
    python scripts/phase7_search.py grade --p 0.003 --shots 30000 --workers 4
    python scripts/phase7_search.py report

One difference from PropHunt's own set-up: PropHunt calls the MaxSAT solver
loandra, a separate program. Here the same question goes to a solver from the
python-sat package (linear search, stopped after a time limit and asked for its
best answer so far, which is also how loandra is used). Nothing else in
PropHunt is changed; its files are imported as they are.
"""
import argparse
import contextlib
import io
import json
import multiprocessing as mp
import os
import re
import subprocess
import sys
import threading
import time

import numpy as np

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
from das import get_code  # noqa: E402
from das.prophunt import Schedule  # noqa: E402
from phase6_retries import ORDERS  # noqa: E402

JSON_PATH = os.path.join(ROOT, "results", "phase7_search.json")  # PropHunt as published
SYMMETRIC_PATH = os.path.join(ROOT, "results", "phase7_search_symmetric.json")  # the decoder-aware variant
REPORT_PATH = os.path.join(ROOT, "results", "phase7_search.md")
SOLVE_SECONDS = 20  # time limit of one MaxSAT question (PropHunt gives loandra 180 s on many more cores)
CODE = "bb72"


# --------------------------------------------------------------------------
# results file
# --------------------------------------------------------------------------
def load(path: str = JSON_PATH) -> dict:
    if os.path.exists(path):
        with open(path) as handle:
            return json.load(handle)
    return {"runs": {}}


def save(data: dict, path: str = JSON_PATH) -> None:
    with open(path + ".tmp", "w") as handle:
        json.dump(data, handle, indent=1)
    os.replace(path + ".tmp", path)


# --------------------------------------------------------------------------
# PropHunt, imported from its own repository
# --------------------------------------------------------------------------
def solve_anytime(wdimacs: str, timeout, new_tmp_file=None, solve_times=[]) -> str:
    """Stands in for PropHunt's call to the loandra program: same question, same form of answer.

    The question is a MaxSAT problem as text: hard clauses (lines starting with h) and soft clauses of weight 1,
    each of which says "this error did not happen". The answer is one character, 0 or 1, per variable.
    """
    from pysat.examples.lsu import LSU
    from pysat.formula import WCNF
    formula, top = WCNF(), 0
    for line in wdimacs.splitlines():
        parts = line.split()
        if not parts:
            continue
        literals = [int(v) for v in parts[1:-1]]
        if parts[-1] != "0":
            raise ValueError("unexpected line in the MaxSAT problem")
        top = max([top] + [abs(v) for v in literals])
        if parts[0] == "h":
            formula.append(literals)
        else:
            if len(literals) != 1 or literals[0] > 0:
                raise ValueError("a soft clause should be one negated error variable")
            formula.append(literals, weight=int(parts[0]))
    start = time.time()
    solver = LSU(formula, solver="g4", expect_interrupt=True)
    timer = threading.Timer(SOLVE_SECONDS, solver.interrupt)
    timer.start()
    solver.solve()
    timer.cancel()
    model = list(solver.get_model() or [])
    solver.delete()
    solve_times.append(time.time() - start)
    if not model:  # no answer in time: say "every error happened", which PropHunt discards as too heavy
        return "1" * top
    true = {v for v in model if v > 0}
    return "".join("1" if v in true else "0" for v in range(1, top + 1))


def load_prophunt():
    folder = os.environ.get("PROPHUNT_DIR")
    if not folder or not os.path.isdir(os.path.join(folder, "prop_hunt")):
        sys.exit("set PROPHUNT_DIR to a copy of github.com/jviszlai/PropHunt (see the top of this file)")
    sys.path.append(folder)
    import prop_hunt.ambiguous_error as ambiguous_error
    from prop_hunt.prop_graph import PropagationGraph
    from prop_hunt.prop_hunt import PropHuntCompiler
    ambiguous_error._solve_maxsat = solve_anytime
    commit = subprocess.run(["git", "-C", folder, "rev-parse", "HEAD"], capture_output=True, text=True).stdout.strip()
    return ambiguous_error, PropagationGraph, PropHuntCompiler, commit


def ids(code):
    """PropHunt's numbering: X checks, then Z checks, then data qubits."""
    n2 = code.n2
    return (lambda c: c), (lambda c: n2 + c), (lambda q: 2 * n2 + q)


def layer_times(code, sx, sz) -> dict:
    """(check, data qubit) -> CNOT layer, in PropHunt's numbering, for a gate order shared by all checks of a type."""
    x_id, z_id, data_id = ids(code)
    when = {}
    for c in range(code.n2):
        xs, zs = code.x_support(c), code.z_support(c)
        for t, d in enumerate(sx):
            if d is not None:
                when[(x_id(c), data_id(xs[d]))] = t
        for t, d in enumerate(sz):
            if d is not None:
                when[(z_id(c), data_id(zs[d]))] = t
    return when


def graph_from_order(PropagationGraph, code, sx, sz):
    """PropHunt's description of the circuit with gate order (sx, sz): every check's qubits in the order it
    touches them, and for every data qubit which of its checks acts first."""
    x_id, z_id, data_id = ids(code)
    when = layer_times(code, sx, sz)
    x_checks = {x_id(c): [data_id(code.x_support(c)[d]) for d in sx if d is not None] for c in range(code.n2)}
    z_checks = {z_id(c): [data_id(code.z_support(c)[d]) for d in sz if d is not None] for c in range(code.n2)}
    logical_z = [[data_id(q) for q in np.flatnonzero(row)] for row in np.asarray(code.logical_z)]
    logical_x = [[data_id(q) for q in np.flatnonzero(row)] for row in np.asarray(code.logical_x)]
    graph = PropagationGraph(z_checks, x_checks, logical_z, logical_x)
    graph.graph.remove_edges_from(list(graph.graph.edges(keys=True)))
    for qubit, checks in graph.data_list.items():
        times = sorted((when[(check, qubit)], check) for check in checks)
        if len({t for t, _ in times}) != len(times):
            raise ValueError("two gates on one data qubit in the same layer")
        for i, (_, first) in enumerate(times):
            for _, later in times[i + 1:]:
                graph.graph.add_edge(first, later, data=qubit, key=qubit)
    return graph


def schedule_of(graph) -> dict:
    """A PropHunt circuit as plain lists (the format of data/prophunt_schedules.json)."""
    before: dict = {}
    for first, later, qubit in graph.graph.edges(data="data"):
        before.setdefault((int(later), int(qubit)), set()).add(int(first))
    return Schedule(
        {int(c): [int(q) for q in qubits] for c, qubits in graph.z_checks.items()},
        {int(c): [int(q) for q in qubits] for c, qubits in graph.x_checks.items()},
        [[int(q) for q in op.data_list] for op in graph.operators if op.basis == "Z"],
        [[int(q) for q in op.data_list] for op in graph.operators if op.basis == "X"],
        [int(q) for q in graph.data_list], before).as_dict()


def graph_of(PropagationGraph, stored: dict):
    schedule = Schedule.from_dict(stored)
    graph = PropagationGraph({c: list(q) for c, q in schedule.z_checks.items()}, {c: list(q) for c, q in schedule.x_checks.items()},
                             schedule.z_logicals, schedule.x_logicals)
    graph.graph.remove_edges_from(list(graph.graph.edges(keys=True)))
    for (check, qubit), earlier in schedule.before.items():
        for first in earlier:
            graph.graph.add_edge(first, check, data=qubit, key=qubit)
    return graph


def weights_found(ambiguous_error, graph, samples: int, workers: int) -> dict:
    """PropHunt's error search, summarised: weight of each logical error it found -> how many."""
    check, observables = graph.error_map_to_mats()
    found: dict = {}
    for error in ambiguous_error.error_sampler(graph, 2 * graph.d, samples, workers):
        vector = np.zeros(check.shape[1])
        vector[list(error)] = 1
        if not np.count_nonzero((check @ vector) % 2) and np.count_nonzero((observables @ vector) % 2):
            found[len(error)] = found.get(len(error), 0) + 1
    return dict(sorted(found.items()))


# --------------------------------------------------------------------------
# PropHunt as published
# --------------------------------------------------------------------------
def run_prophunt(args) -> None:
    ambiguous_error, PropagationGraph, PropHuntCompiler, commit = load_prophunt()
    code = get_code(CODE)
    data = load()
    key = f"prophunt|{args.start}"
    run = data["runs"].get(key)
    if run is None or args.restart:
        graph = graph_from_order(PropagationGraph, code, *ORDERS[CODE][args.start])
        run = {"method": "prophunt", "start": args.start, "code": CODE, "prophunt_commit": commit, "samples": args.samples,
               "solver": f"python-sat LSU, {SOLVE_SECONDS} s per question", "idle": 0,
               "steps": [{"layers": len(graph.to_sched()), "schedule": schedule_of(graph)}]}
        data["runs"][key] = run
        save(data)
    graph = graph_of(PropagationGraph, run["steps"][-1]["schedule"])
    compiler = PropHuntCompiler(graph)
    while len(run["steps"]) - 1 < args.iterations and run["idle"] < 3:
        start = time.time()
        text = io.StringIO()
        with contextlib.redirect_stdout(text):
            compiler.compile(1, code.published_distance, args.samples, args.workers)  # one iteration of PropHunt's own loop
        said = text.getvalue()
        d_eff = int(re.search(r"d_eff=(\d+)", said).group(1))
        errors = int(re.search(r"Number Min Weight Errors: (\d+)", said).group(1))
        changes = int(re.search(r"Number Changes Made: (\d+)", said).group(1))
        run["idle"] = 0 if changes else run["idle"] + 1
        run["steps"].append({"d_eff_seen": d_eff, "errors_worked_on": errors, "changes": changes, "seconds": round(time.time() - start),
                             "layers": len(compiler.prop_graph.to_sched()), "schedule": schedule_of(compiler.prop_graph)})
        save(data)
        print(f"{key} iteration {len(run['steps']) - 1}: smallest logical error seen {d_eff}, worked on {errors}, changes {changes}, "
              f"layers {run['steps'][-1]['layers']}  [{time.time() - start:.0f} s]", flush=True)
    print(f"{key}: stopped after {len(run['steps']) - 1} iterations" + (" (no change three times in a row)" if run["idle"] >= 3 else ""), flush=True)


# --------------------------------------------------------------------------
# the decoder-aware variant: every change is made to all checks of a type
# --------------------------------------------------------------------------
# A gate order shared by all checks of a type is described by three things:
#   px, pz   the order in which an X check / a Z check touches its six neighbours ("directions" 0..5),
#   first    the pairs (i, j) for which an X check's gate in direction i comes before a Z check's gate in
#            direction j on the data qubit the two share. Directions 0..2 act on one half of the data qubits and
#            3..5 on the other, so there are 18 such pairs.
# Everything else follows: the layers are the earliest ones that respect these orders.
def same_half_pairs() -> list:
    return [(i, j) for i in range(6) for j in range(6) if (i < 3) == (j < 3)]


def state_of(sx, sz) -> tuple:
    px = tuple(d for d in sx if d is not None)
    pz = tuple(d for d in sz if d is not None)
    tx = {d: t for t, d in enumerate(sx) if d is not None}
    tz = {d: t for t, d in enumerate(sz) if d is not None}
    return px, pz, frozenset((i, j) for i, j in same_half_pairs() if tx[i] < tz[j])


def layers_of(state) -> tuple | None:
    """(sx, sz) with rests, as short as the orders allow, or None if the orders contradict each other."""
    px, pz, first = state
    jobs = [("X", d) for d in px] + [("Z", d) for d in pz]
    edges = [(("X", a), ("X", b)) for a, b in zip(px, px[1:])] + [(("Z", a), ("Z", b)) for a, b in zip(pz, pz[1:])]
    edges += [(("X", i), ("Z", j)) if (i, j) in first else (("Z", j), ("X", i)) for i, j in same_half_pairs()]
    level = dict.fromkeys(jobs, 0)
    for _ in range(len(jobs) + 1):
        changed = False
        for a, b in edges:
            if level[b] < level[a] + 1:
                level[b], changed = level[a] + 1, True
        if not changed:
            break
    else:
        return None  # a cycle
    depth = max(level.values()) + 1
    sx, sz = [None] * depth, [None] * depth
    for (kind, d), t in level.items():
        (sx if kind == "X" else sz)[t] = d
    return tuple(sx), tuple(sz)


def commutes(state, shared) -> bool:
    """Every X check and Z check that share qubits touch an even number of them in the order "X first"."""
    return all(sum((i, j) in state[2] for i, j in group) % 2 == 0 for group in shared)


def candidate_states(code, state, errors, shared) -> list:
    """PropHunt's two kinds of change for the gates in a logical error, each made to all checks of a type.

    1. A check-qubit error that spreads to the qubits the check touches later: move another neighbour of that
       check type to the place of the faulty gate (PropHunt: the same move in one check's own list).
    2. An error that reaches a data qubit: swap the order of the faulty gate and another gate on that qubit.
       Two gates of the same check type: swap the two directions in that type's order. Gates of an X and a Z
       check: flip who is first, together with one other shared qubit of the same two checks, which keeps the two
       checks from disturbing each other (PropHunt flips one such pair of one X and one Z check).
    """
    px, pz, first = state
    n2 = code.n2
    out, seen = [], {state}

    def add(candidate, what):
        if candidate not in seen:
            seen.add(candidate)
            out.append((candidate, what))

    for error in errors:
        is_x = error.qubit1 < n2
        check = error.qubit1 if is_x else error.qubit1 - n2
        qubit = error.qubit2 - 2 * n2
        support = code.x_support(check) if is_x else code.z_support(check)
        direction = support.index(qubit)
        order = px if is_x else pz
        own = "X" if is_x else "Z"
        if error.pauli1 in (own, "Y"):  # the error spreads from the check qubit
            back = 1 if error.pauli2 in (own, "Y") else 0
            place = max(order.index(direction) - back, 0)
            for i in range(6):
                if i != place:
                    moved = list(order)
                    pivot = moved.pop(i)
                    moved.insert(place, pivot)
                    add((tuple(moved), pz, first) if is_x else (px, tuple(moved), first),
                        f"{own} checks: neighbour {pivot} moved to place {place}")
        if error.pauli2 != "I":  # the error reaches the data qubit
            for other in range(6):  # another gate of the same check type on this qubit
                if other != direction and (other < 3) == (direction < 3):
                    swapped = list(order)
                    a, b = swapped.index(direction), swapped.index(other)
                    swapped[a], swapped[b] = swapped[b], swapped[a]
                    add((tuple(swapped), pz, first) if is_x else (px, tuple(swapped), first),
                        f"{own} checks: neighbours {direction} and {other} swapped")
            for other in range(6):  # a gate of the other check type on this qubit
                if (other < 3) != (direction < 3):
                    continue
                pair = (direction, other) if is_x else (other, direction)
                for group in shared:
                    if pair in group:
                        for partner in group:
                            if partner != pair:
                                add((px, pz, first ^ {pair, partner}), f"who is first flipped for X{pair[0]}/Z{pair[1]} and X{partner[0]}/Z{partner[1]}")
    return out


def _one_type_moves(sequence: list) -> dict:
    """One check type's layers after one step: two layers swapped, or one layer's gate moved to another place
    (the gates in between shift by one). The unchanged order is included, with an empty description."""
    out = {tuple(sequence): ""}
    for a in range(len(sequence)):
        for b in range(len(sequence)):
            for move in ("swapped with", "moved to"):
                changed = list(sequence)
                if move == "swapped with":
                    if a >= b:
                        continue
                    changed[a], changed[b] = changed[b], changed[a]
                else:
                    if a == b:
                        continue
                    changed.insert(b, changed.pop(a))
                out.setdefault(tuple(changed), f"layer {a} {move} layer {b}")
    return out


def layer_moves(sx, sz) -> list:
    """Every order at most one step away for the X checks and one for the Z checks, in terms of layers, also with
    one extra layer to move into. Who is first on each shared data qubit then follows from the layers. Orders that
    use a data qubit twice in a layer are left out."""
    out: dict = {}
    for extra in ([], [None]):
        x_moves, z_moves = _one_type_moves(list(sx) + extra), _one_type_moves(list(sz) + extra)
        for new_x, how_x in x_moves.items():
            for new_z, how_z in z_moves.items():
                if any(x is not None and z is not None and (x < 3) == (z < 3) for x, z in zip(new_x, new_z)):
                    continue
                what = "; ".join(f"{kind} checks: {how}" for kind, how in (("X", how_x), ("Z", how_z)) if how)
                if what:
                    out.setdefault(state_of(new_x, new_z), what + (" (one layer added)" if extra else ""))
    return list(out.items())


def puzzle_size(code, sx, sz, rounds: int) -> float:
    """Connections of the decoding puzzle (X and Z experiments averaged), in the common layout, with this project's noise."""
    from das import DecodingPuzzle, NoiseModel, memory_circuit, uniform_round
    spec = uniform_round(code, sx, sz)
    sizes = []
    for basis in "XZ":
        puzzle = DecodingPuzzle.from_circuit(memory_circuit(code, spec, rounds, NoiseModel.uniform(0.003), basis), code)
        sizes.append(puzzle.stats()["edges"])
    return sum(sizes) / 2


_JUDGE: dict = {}


def _judge(candidate) -> int:
    """How many of the logical errors looked at does this order fix, by PropHunt's own test: after the change, the
    detectors an error set off must tell it apart."""
    j = _JUDGE
    graph = graph_from_order(j["PropagationGraph"], j["code"], *layers_of(candidate))
    graph.d = j["d"]
    error_map = graph.generate_errors()
    position = {fault: i for i, fault in enumerate(error_map)}
    check, observables = graph.error_map_to_mats(error_map=error_map)
    fixed = 0
    for faults, rows in j["targets"]:
        columns = np.array([position[fault] for fault in faults if fault in position], dtype=int)
        fixed += not (len(columns) and j["ambiguous_error"].check_ambiguity(check, observables, rows, columns))
    return fixed


def run_symmetric(args) -> None:
    from das.orders import shared_qubit_directions
    ambiguous_error, PropagationGraph, _, commit = load_prophunt()
    code = get_code(CODE)
    d = code.published_distance
    shared = shared_qubit_directions(code)
    data = load(SYMMETRIC_PATH)
    key = f"symmetric|{args.start}"
    run = data["runs"].get(key)
    if run is None or args.restart:
        state = state_of(*ORDERS[CODE][args.start])
        sx, sz = layers_of(state)
        run = {"method": "symmetric", "start": args.start, "code": CODE, "prophunt_commit": commit, "samples": args.samples,
               "solver": f"python-sat LSU, {SOLVE_SECONDS} s per question", "done": False,
               "steps": [{"sx": sx, "sz": sz, "layers": len(sx), "connections": puzzle_size(code, sx, sz, d)}]}
        data["runs"][key] = run
        save(data, SYMMETRIC_PATH)
    visited = {state_of(tuple(step["sx"]), tuple(step["sz"])) for step in run["steps"]}
    while len(run["steps"]) - 1 < args.iterations and not run["done"]:
        start = time.time()
        last = run["steps"][-1]
        state = state_of(tuple(last["sx"]), tuple(last["sz"]))
        graph = graph_from_order(PropagationGraph, code, tuple(last["sx"]), tuple(last["sz"]))
        graph.d = d
        error_map = graph.generate_errors()
        keys = list(error_map)
        check, observables = graph.error_map_to_mats(error_map=error_map)
        found, searches = [], 0
        for attempt in range(1 + args.confirm):  # a clean search is repeated before it is believed
            searches += args.samples
            for error in ambiguous_error.error_sampler(graph, 2 * d, args.samples, args.workers):
                vector = np.zeros(check.shape[1])
                vector[list(error)] = 1
                if not np.count_nonzero((check @ vector) % 2) and np.count_nonzero((observables @ vector) % 2):
                    found.append(error)
            if any(len(error) < d for error in found):
                break
        weights: dict = {}
        for error in found:
            weights[len(error)] = weights.get(len(error), 0) + 1
        last["logical_errors_found"] = dict(sorted(weights.items()))
        last["searches"] = searches
        smallest = min(weights) if weights else None
        if smallest is None or smallest >= d:
            run["done"] = True
            save(data, SYMMETRIC_PATH)
            print(f"{key}: no logical error below {d} faults found in {searches} searches; stopping", flush=True)
            break
        smallest_errors = [e for e in found if len(e) == smallest][:args.errors]
        targets = [([keys[i] for i in error], np.where((check[:, error] == 1).any(axis=1))[0]) for error in smallest_errors]
        candidates: dict = {}
        for faults, _ in targets:
            for candidate, what in candidate_states(code, state, faults, shared):
                candidates.setdefault(candidate, what)
        for candidate, what in layer_moves(tuple(last["sx"]), tuple(last["sz"])):
            candidates.setdefault(candidate, what)
        todo = [(candidate, what) for candidate, what in candidates.items()
                if candidate not in visited and commutes(candidate, shared) and layers_of(candidate) is not None]
        tried = len(todo)
        _JUDGE.update(ambiguous_error=ambiguous_error, PropagationGraph=PropagationGraph, code=code, d=d, targets=targets)
        with mp.get_context("fork").Pool(args.workers) as pool:
            fixed_counts = pool.map(_judge, [candidate for candidate, _ in todo], chunksize=4)
        options = []
        for (candidate, what), fixed in zip(todo, fixed_counts):
            if fixed:
                layers = layers_of(candidate)
                options.append({"state": candidate, "what": what, "sx": layers[0], "sz": layers[1], "layers": len(layers[0]), "fixed": fixed,
                                "connections": puzzle_size(code, layers[0], layers[1], d)})
        last["changes_tried"] = tried
        if not options:
            run["done"] = True
            last["note"] = "no change passed PropHunt's test"
            save(data, SYMMETRIC_PATH)
            print(f"{key}: smallest logical error {smallest}; none of {tried} changes passed; stopping", flush=True)
            break
        # decoder-aware choice: fix as many of the errors looked at as possible, then the smallest puzzle, then the fewest layers
        options.sort(key=lambda option: (-option["fixed"], option["connections"], option["layers"]))
        best = options[0]
        visited.add(best["state"])
        last["options"] = [{k: v for k, v in option.items() if k != "state"} for option in options]
        run["steps"].append({"sx": best["sx"], "sz": best["sz"], "layers": best["layers"], "connections": best["connections"],
                             "change": best["what"], "errors_looked_at": len(targets), "errors_fixed": best["fixed"],
                             "changes_that_passed": len(options), "seconds": round(time.time() - start)})
        save(data, SYMMETRIC_PATH)
        print(f"{key} iteration {len(run['steps']) - 1}: smallest logical error seen {smallest} ({weights[smallest]} found); {len(options)} of {tried} "
              f"changes passed; took: {best['what']} (fixes {best['fixed']} of {len(targets)}) -> {best['layers']} layers, "
              f"{best['connections']:.0f} connections  [{time.time() - start:.0f} s]", flush=True)


# --------------------------------------------------------------------------
# judging and grading the circuits found
# --------------------------------------------------------------------------
GRADES_PATH = os.path.join(ROOT, "results", "phase7_search_grades.json")
START_LABEL = {"published": "published order", "smaller puzzle": "smaller-puzzle order"}


def all_runs() -> dict:
    runs = {}
    for path in (JSON_PATH, SYMMETRIC_PATH):
        runs.update(load(path)["runs"])
    return runs


def spec_of(code, run: dict, step: dict):
    """One stored circuit as a round of this project, in the common layout (gate layers, then one step that
    measures and prepares every check qubit)."""
    from das import layered_round, uniform_round
    from das.prophunt import cnot_layers
    if run["method"] == "symmetric":
        return uniform_round(code, tuple(step["sx"]), tuple(step["sz"]))
    n2 = code.n2
    ours = lambda q: code.n + q if q < 2 * n2 else q - 2 * n2  # noqa: E731  PropHunt's numbering -> this project's
    return layered_round(code, [[(ours(c), ours(t)) for c, t in layer] for layer in cnot_layers(Schedule.from_dict(step["schedule"]))])


def store(section: str, entry: str, value: dict) -> None:
    """Add one result to the grades file. The file is read again first, so that two commands running at the same
    time (say `judge` and `grade`) do not wipe out each other's results."""
    grades = load(GRADES_PATH)
    grades.setdefault(section, {})[entry] = value
    save(grades, GRADES_PATH)


def circuits_to_grade(match: list | None = None) -> dict:
    """name -> what it is and how to build it: the published order in its own layout (for reference), each starting
    order once, then the last circuit of every run that changed something. match: only names containing one of these."""
    out = {"published layout": {"start": "published", "method": "native", "steps": 0}}
    runs = all_runs()
    for start in ORDERS[CODE]:
        if any(run["start"] == start for run in runs.values()):
            out[f"start|{start}"] = {"start": start, "method": None, "steps": 0, "order": ORDERS[CODE][start]}
    for key, run in runs.items():
        steps = len(run["steps"]) - 1
        changed = steps and (run["method"] == "symmetric" or any(step["changes"] for step in run["steps"][1:]))
        if changed:
            out[f"{key}|{steps}"] = {"start": run["start"], "method": run["method"], "steps": steps, "run": run, "step": run["steps"][-1]}
    return {name: circuit for name, circuit in out.items() if not match or any(part in name for part in match)}


def _spec(code, circuit: dict):
    from das import published_round, uniform_round
    if circuit["method"] == "native":
        return published_round(code)
    return uniform_round(code, *circuit["order"]) if circuit["method"] is None else spec_of(code, circuit["run"], circuit["step"])


def searched_already(name: str, circuit: dict) -> dict | None:
    """PropHunt's error search on this circuit as the decoder-aware run itself recorded it, if it did."""
    runs = all_runs()
    if circuit["method"] == "symmetric":
        step = circuit["step"]
    elif circuit["method"] is None and f"symmetric|{circuit['start']}" in runs:
        step = runs[f"symmetric|{circuit['start']}"]["steps"][0]
    else:
        return None
    if "searches" not in step:
        return None
    return {"searches": step["searches"], "found": {str(w): n for w, n in step["logical_errors_found"].items()}}


def run_judge(args) -> None:
    """PropHunt's own error search on each starting order and on the last circuit of every run, with more searches
    than one iteration uses."""
    ambiguous_error, PropagationGraph, _, _ = load_prophunt()
    code = get_code(CODE)
    grades = load(GRADES_PATH)
    grades.setdefault("judged", {})
    for name, circuit in circuits_to_grade(args.match).items():
        if circuit["method"] == "native" or (searched_already(name, circuit) and not args.restart):
            continue  # the same gates as the published order, or searched during the run itself
        if name in grades["judged"] and grades["judged"][name]["searches"] >= args.samples and not args.restart:
            continue
        start = time.time()
        if circuit["method"] is None:
            graph = graph_from_order(PropagationGraph, code, *circuit["order"])
        elif circuit["method"] == "symmetric":
            graph = graph_from_order(PropagationGraph, code, tuple(circuit["step"]["sx"]), tuple(circuit["step"]["sz"]))
        else:
            graph = graph_of(PropagationGraph, circuit["step"]["schedule"])
        graph.d = code.published_distance
        found = weights_found(ambiguous_error, graph, args.samples, args.workers)
        store("judged", name, {"searches": args.samples, "found": {str(weight): count for weight, count in found.items()}})
        print(f"{name}: logical errors found in {args.samples} searches (faults: how many) {found}  [{time.time() - start:.0f} s]", flush=True)


def waiting_section(waiting: float) -> str:
    """Where the grades for one strength of waiting errors are stored (1 = as likely as a gate fault, 0 = none)."""
    return "graded" if waiting == 1 else "graded_gates_only" if waiting == 0 else f"graded_waiting_{waiting:g}"


def run_grade(args) -> None:
    from das import DecoderSettings, DecodingPuzzle, NoiseModel, circuit_distance_bound, memory_circuit, score_circuit
    code = get_code(CODE)
    rounds = code.published_distance
    # PropHunt's own assumption is that a waiting qubit picks up no error; this project's is that it picks one up as
    # often as a gate fails. --waiting sets the ratio (0 = PropHunt's, 1 = this project's).
    waiting = 0.0 if args.gates_only else args.waiting
    noise_of = lambda p: NoiseModel(p, waiting * p, p, p, idle_on=args.waiting_on)  # noqa: E731
    section = waiting_section(waiting) if args.waiting_on == "all" else f"graded_waiting_on_{args.waiting_on}"
    if args.waiting_on != "all" and waiting != 1:
        raise SystemExit("--waiting-on goes with the full strength of waiting errors only")
    grades = load(GRADES_PATH)
    grades.setdefault(section, {})
    for name, circuit in circuits_to_grade(args.match).items():
        entry = f"{name}|{args.p}"
        if entry in grades[section] and not args.restart:
            continue
        start = time.time()
        spec = _spec(code, circuit)
        score = score_circuit(code, spec, rounds, noise_of(args.p), shots=args.shots, max_failures=args.failures,
                              settings=DecoderSettings(), workers=args.workers, seed=args.seed, label=name)
        fooled = {}
        for basis in "XZ" if args.trials > 0 else "":
            puzzle = DecodingPuzzle.from_circuit(memory_circuit(code, spec, rounds, noise_of(0.003), basis), code)
            fooled[basis] = circuit_distance_bound(puzzle, trials=args.trials, workers=args.workers, seed=args.seed)
        cost, accuracy = score.cost(), score.accuracy()
        fooled_by = min(f["bound"] for f in fooled.values()) if fooled else None
        store(section, entry, {"circuit": name, "p": args.p, "rounds": rounds, "layers": spec.cnot_layers, "cost": cost, "accuracy": accuracy,
                               "fooled_by": fooled_by, "fooled_trials": args.trials,
                               "fooled_found": {b: {str(w): n for w, n in f["found"].items()} for b, f in fooled.items()}})
        print(f"{entry} (waiting errors x {waiting:g} on {args.waiting_on}): layers {spec.cnot_layers}, connections {cost['connections']:.0f}, "
              f"pattern kept {cost['pattern_kept']:.2f}, BP passes {cost['mean_iterations_cap_100']:.2f}, fooled by {fooled_by}, "
              f"failures {accuracy['failures']}/{accuracy['shots']}  [{time.time() - start:.0f} s]", flush=True)
    report()


def run_candidates(args) -> None:
    """Grade every change of the decoder-aware search's first step that tied with the one it took (the same number
    of fooling sets removed, the smallest puzzle, the fewest layers), with this project's full scoring."""
    from das import DecoderSettings, DecodingPuzzle, NoiseModel, circuit_distance_bound, memory_circuit, score_circuit, uniform_round
    code = get_code(CODE)
    rounds = code.published_distance
    noise_of = NoiseModel.gates_only if args.gates_only else NoiseModel.uniform
    section = "candidates_gates_only" if args.gates_only else "candidates"
    key = f"symmetric|{args.start}"
    options = all_runs()[key]["steps"][0]["options"]
    best = (options[0]["fixed"], options[0]["connections"], options[0]["layers"])
    grades = load(GRADES_PATH)
    grades.setdefault(section, {})
    for index, option in enumerate(options):
        entry = f"{key}|{index}|{args.p}"
        if (option["fixed"], option["connections"], option["layers"]) != best or (entry in grades[section] and not args.restart):
            continue
        start = time.time()
        spec = uniform_round(code, tuple(option["sx"]), tuple(option["sz"]))
        score = score_circuit(code, spec, rounds, noise_of(args.p), shots=args.shots, max_failures=args.failures,
                              settings=DecoderSettings(), workers=args.workers, seed=args.seed, label=entry)
        fooled = {}
        for basis in "XZ" if args.trials > 0 else "":
            puzzle = DecodingPuzzle.from_circuit(memory_circuit(code, spec, rounds, noise_of(0.003), basis), code)
            fooled[basis] = circuit_distance_bound(puzzle, trials=args.trials, workers=args.workers, seed=args.seed)
        cost, accuracy = score.cost(), score.accuracy()
        fooled_by = min(f["bound"] for f in fooled.values()) if fooled else None
        store(section, entry, {"run": key, "index": index, "taken": index == 0, "what": option["what"], "sx": option["sx"], "sz": option["sz"],
                               "p": args.p, "layers": option["layers"], "cost": cost, "accuracy": accuracy,
                               "fooled_by": fooled_by, "fooled_trials": args.trials})
        print(f"{entry}{' (no waiting errors)' if args.gates_only else ''}: {option['what']}: connections {cost['connections']:.0f}, BP passes "
              f"{cost['mean_iterations_cap_100']:.2f}, fooled by {fooled_by}, failures {accuracy['failures']}/{accuracy['shots']}"
              f"  [{time.time() - start:.0f} s]", flush=True)
    report()


def report() -> None:
    runs, grades = all_runs(), load(GRADES_PATH)
    graded, judged = grades.get("graded", {}), grades.get("judged", {})
    circuits = circuits_to_grade()
    L: list[str] = []
    add = L.append
    add("# Phase 7, part 2: letting PropHunt search on the 72-qubit code\n")
    add("Part 1 (`archive/phase7_part1_prophunt_circuits/phase7_prophunt.md`) scored the circuits PropHunt shipped for its own codes. Here PropHunt itself")
    add("is run on this project's 72-qubit code, starting from two gate orders of Phase 3: the **published order** and the")
    add("**smaller-puzzle order**, which gives the decoder 5.6% fewer connections but is fooled by 5 faults instead of 6.")
    add("The question: can a search repair the cheaper order, and what does the repair cost the decoder?\n")
    add("Two searches:\n")
    add("- **PropHunt as published** (github.com/jviszlai/PropHunt, its own files imported unchanged). It looks for small sets")
    add("  of gate faults that fool the circuit, then changes single checks: the order in which one check touches its")
    add("  qubits, or which of two checks touches a shared qubit first. Among the changes that work it takes the one with")
    add("  the fewest gate layers. It does not look at the decoder. It also works on fooling sets of exactly 6 faults,")
    add("  the code's own limit, so it keeps changing a circuit that cannot get better by this measure.")
    add("- **Decoder-aware variant**, written for this project on top of PropHunt's error model, error search and test.")
    add("  Every change is made to all 36 checks of a type at once, so the circuit keeps the code's repeating pattern, which")
    add("  the pattern-aware vector decoder of Phases 4 to 6 needs. The moves: one step for the X checks and one for the Z")
    add("  checks (two layers swapped, or a gate moved to another layer, also into one extra layer), and PropHunt's own two")
    add("  kinds of change made to all checks. A change passes if PropHunt's test says it removes at least one of the")
    add("  smallest fooling sets found; among those it takes the one that removes most of them, then the smallest")
    add("  decoding puzzle, then the fewest layers. It stops when repeated searches find no fooling set below 6 faults.\n")
    add("One difference from PropHunt's own set-up: its MaxSAT questions go to a solver from the python-sat package")
    add(f"(linear search, {SOLVE_SECONDS} s per question, best answer so far) instead of the separate program loandra, which was")
    add("not built here. PropHunt gives loandra 180 s. Both searches are random; a repeat finds different circuits.\n")

    add("## What the searches did")
    for key, run in runs.items():
        steps = run["steps"]
        method = "PropHunt as published" if run["method"] == "prophunt" else "Decoder-aware variant"
        add(f"\n### {method}, from the {START_LABEL[run['start']]}\n")
        add(f"{run['samples']} error searches per iteration (PropHunt commit {run['prophunt_commit'][:10]}).\n")
        if run["method"] == "prophunt":
            add("| Iteration | Smallest fooling set seen | Fooling sets worked on | Changes made | Gate layers after | Minutes |")
            add("|---|---|---|---|---|---|")
            for index, step in enumerate(steps[1:], 1):
                add(f"| {index} | {step['d_eff_seen']} | {step['errors_worked_on']} | {step['changes']} | {step['layers']} | {step['seconds'] / 60:.0f} |")
            total = sum(step["changes"] for step in steps[1:])
            add(f"\n{total} changes in {len(steps) - 1} iterations, from {steps[0]['layers']} to {steps[-1]['layers']} gate layers; "
                + ("the search stopped by itself (no change three times in a row)." if run.get("idle", 0) >= 3 else "stopped at the iteration limit."))
        else:
            add("| Iteration | Fooling sets found (faults: how many) | Changes tried | Passed PropHunt's test | Change taken | Gate layers after | Connections after |")
            add("|---|---|---|---|---|---|---|")
            for index, step in enumerate(steps):
                found = ", ".join(f"{w}: {n}" for w, n in step.get("logical_errors_found", {}).items())
                found = f"{found or 'none'} (in {step['searches']} searches)" if "searches" in step else "not searched"
                after = steps[index + 1] if index + 1 < len(steps) else None
                if after:
                    add(f"| {index + 1} | {found} | {step.get('changes_tried', '')} | {after['changes_that_passed']} | {after['change']} "
                        f"(removes {after['errors_fixed']} of {after['errors_looked_at']}) | {after['layers']} | {after['connections']:.0f} |")
                else:
                    why = step.get("note") or ("none: nothing below 6 faults left" if run.get("done") else "none: iteration limit")
                    add(f"| {index + 1} | {found} | {step.get('changes_tried', '')} | | {why} | | |")
            add(f"\nStart: {steps[0]['layers']} layers, {steps[0]['connections']:.0f} connections. Last order: X checks "
                f"`{tuple(steps[-1]['sx'])}`, Z checks `{tuple(steps[-1]['sz'])}` (one entry per gate layer: which neighbour, None = rest).")

    work = lambda g: g["cost"]["connections"] * g["cost"]["mean_iterations_cap_100"]  # noqa: E731

    def circuit_rows(table: dict, p: float) -> None:
        base = table.get(f"start|published|{p}")
        add("| Start | Circuit | Gate layers | Pattern kept | Connections | BP passes | BP stuck | Work | Fooled by: this project's search | Fooled by: PropHunt's search | Failures per round (95% interval) | Runs |")
        add("|---|---|---|---|---|---|---|---|---|---|---|---|")
        for name, circuit in circuits.items():
            g = table.get(f"{name}|{p}")
            if not g or not base:
                continue
            label = {None: "start", "native": "the published layout, for reference (each check prepared and measured inside its rest, so no check qubit waits)",
                     "prophunt": f"after PropHunt as published ({circuit['steps']} iterations)",
                     "symmetric": f"after the decoder-aware variant ({circuit['steps']} change{'s' if circuit['steps'] > 1 else ''})"}[circuit["method"]]
            cost, accuracy = g["cost"], g["accuracy"]
            j = judged.get(name) or searched_already(name, circuit)
            seen = (f"{min(int(w) for w in j['found'])} ({j['searches']} searches)" if j["found"] else f"none found ({j['searches']} searches)") if j else ""
            fooled = f"{g['fooled_by']} ({g['fooled_trials']} trials each for X and Z)" if g.get("fooled_by") is not None else "not searched"
            add(f"| {START_LABEL[circuit['start']]} | {label} | {g['layers']} | {100 * cost['pattern_kept']:.0f}% | {cost['connections']:,.0f} | "
                f"{cost['mean_iterations_cap_100']:.2f} | {100 * (1 - cost['bp_solved_within_100']):.1f}% | "
                f"{work(g) / work(base):.2f} | {fooled} | {seen} | "
                f"{accuracy['failure_per_round']:.2e} ({accuracy['failure_per_round_low']:.2e} to {accuracy['failure_per_round_high']:.2e}) | {accuracy['shots']:,} |")

    for p in sorted({g["p"] for g in graded.values()}, reverse=True):
        add(f"\n## The circuits, with this project's scores (error rate {p})\n")
        add("All circuits in one common layout: the gate layers, then one step that measures and prepares every check qubit")
        add("(the layout Phase 3 uses to compare circuits of different length; a resting qubit picks up an error as often")
        add("as a gate fails).")
        add("6 rounds, X and Z experiments, the trusted decoder.\n")
        add("- **Pattern kept**: share of the puzzle's connections that reappear when the puzzle is shifted along the code. The")
        add("  pattern-aware decoder of Phases 4 to 6 needs 100%.")
        add("- **Work**: connections x BP passes, with the published order as 1.")
        add("- **Fooled by**: the smallest set of faults found that fools the circuit, by this project's own search (Phase 3, all")
        add("  kinds of fault) and by PropHunt's search (gate faults only, more searches than during the run). Both are random")
        add("  searches, so a number is an upper bound, and 6 is the most this code allows.\n")
        circuit_rows(graded, p)
    gates_only = grades.get("graded_gates_only", {})
    weaker = sorted(((float(name.rsplit("_", 1)[1]), table) for name, table in grades.items()
                     if name.startswith("graded_waiting_") and not name.startswith("graded_waiting_on_")), reverse=True)
    for waiting, table in weaker + ([(0.0, gates_only)] if gates_only else []):
        for p in sorted({g["p"] for g in table.values()}, reverse=True):
            if waiting:
                add(f"\n## The same circuits when a waiting qubit's error is {waiting:g} times as likely as a gate's (error rate {p})\n")
                add("Between the two extremes: this project's model charges a waiting qubit as much as a gate, PropHunt's charges it")
                add("nothing. On real machines a waiting qubit usually fails less often than a two-qubit gate. Same layout, rounds")
                add("and decoder; work is relative to the published order, scored the same way.\n")
            else:
                add(f"\n## The same circuits when a waiting qubit picks up no error (error rate {p})\n")
                add("PropHunt's own error model has faults on gates, preparations and measurements only, so a longer circuit costs it")
                add("nothing. The first table charges every resting qubit an error in every time step, which a circuit with more gate")
                add("layers pays more often, and which a check qubit that rests between its gates passes on to several data qubits.")
                add("Here the same circuits are scored without that charge, to separate what the changes to the gate order do from")
                add("what the waiting does. Same layout, rounds and decoder; work is again relative to the published order, scored")
                add("the same way.\n")
            circuit_rows(table, p)
    for who, text in (("checks", "check qubits"), ("data", "data qubits")):
        table = grades.get(f"graded_waiting_on_{who}", {})
        for p in sorted({g["p"] for g in table.values()}, reverse=True):
            add(f"\n## Waiting errors on the {text} only (error rate {p})\n")
            add(f"To find out where a circuit pays for its waiting: the first table's errors, but only the waiting {text}")
            add("pick one up. Same layout, rounds and decoder; work is relative to the published order, scored the same way.\n")
            circuit_rows(table, p)
    candidates, quiet = grades.get("candidates", {}), grades.get("candidates_gates_only", {})
    for p in sorted({c["p"] for c in candidates.values()}, reverse=True):
        rows = {name: c for name, c in candidates.items() if c["p"] == p}
        base, quiet_base = graded.get(f"start|published|{p}"), gates_only.get(f"start|published|{p}")
        if not rows or not base:
            continue
        start_name = next(iter(rows.values()))["run"].split("|")[1]
        add(f"\n## Every repair that tied in the decoder-aware search's first step (error rate {p})\n")
        add(f"From the {START_LABEL[start_name]}, {len(rows)} changes removed all the fooling sets looked at and kept the smallest puzzle and")
        add("the fewest layers. The search took the first. Here all of them get the full score, with and without errors on")
        add("waiting qubits, so that the choice can be judged on the decoder's measured work and on the failure rate instead")
        add("of the puzzle's size alone. All have 7 gate layers, 7,344 connections and keep the pattern. Sorted by the smallest")
        add("fooling set found (this project's search, all kinds of fault), then by work. Work is relative to the published")
        add("order under the same errors.\n")
        add("| Change (to all checks of a type) | Taken by the search | Fooled by | BP passes | Work | Failures per round (95% interval) | Runs "
            "| No waiting errors: BP passes | Work | Failures per round (95% interval) | Runs |")
        add("|---|---|---|---|---|---|---|---|---|---|---|")
        rate = lambda a: f"{a['failure_per_round']:.2e} ({a['failure_per_round_low']:.2e} to {a['failure_per_round_high']:.2e})"  # noqa: E731
        for name, c in sorted(rows.items(), key=lambda item: (-item[1]["fooled_by"], work(item[1]))):
            q = quiet.get(name)
            second = (f"{q['cost']['mean_iterations_cap_100']:.2f} | {work(q) / work(quiet_base):.2f} | {rate(q['accuracy'])} | {q['accuracy']['shots']:,}"
                      if q and quiet_base else " | | | ")
            add(f"| {c['what']} | {'yes' if c['taken'] else ''} | {c['fooled_by']} | {c['cost']['mean_iterations_cap_100']:.2f} | "
                f"{work(c) / work(base):.2f} | {rate(c['accuracy'])} | {c['accuracy']['shots']:,} | {second} |")
    with open(REPORT_PATH, "w") as handle:
        handle.write("\n".join(L) + "\n")
    print(f"wrote {REPORT_PATH}")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    sub = parser.add_subparsers(dest="command", required=True)
    for name in ("prophunt", "symmetric"):
        s = sub.add_parser(name)
        s.add_argument("--start", default="smaller puzzle", choices=list(ORDERS[CODE]))
        s.add_argument("--iterations", type=int, default=10)
        s.add_argument("--samples", type=int, default=200, help="error searches per iteration")
        s.add_argument("--errors", type=int, default=6, help="symmetric: how many of the smallest logical errors a change is tested against")
        s.add_argument("--confirm", type=int, default=2, help="symmetric: repeat a search that found nothing this many times before stopping")
        s.add_argument("--workers", type=int, default=os.cpu_count() or 1)
        s.add_argument("--restart", action="store_true")
    j = sub.add_parser("judge")
    j.add_argument("--match", nargs="+", default=None, help="only circuits whose name contains one of these words")
    j.add_argument("--samples", type=int, default=600)
    j.add_argument("--workers", type=int, default=os.cpu_count() or 1)
    j.add_argument("--restart", action="store_true")
    g = sub.add_parser("grade")
    g.add_argument("--match", nargs="+", default=None, help="only circuits whose name contains one of these words")
    g.add_argument("--p", type=float, default=0.003)
    g.add_argument("--shots", type=int, default=20000, help="most runs per experiment (X and Z each)")
    g.add_argument("--failures", type=int, default=400, help="stop an experiment after this many failures")
    g.add_argument("--trials", type=int, default=300, help="trials of this project's own search for small fooling sets")
    g.add_argument("--seed", type=int, default=1)
    g.add_argument("--workers", type=int, default=os.cpu_count() or 1)
    g.add_argument("--restart", action="store_true")
    g.add_argument("--gates-only", action="store_true", help="no errors on waiting qubits (PropHunt's own assumption); the same as --waiting 0")
    g.add_argument("--waiting-on", default="all", choices=["all", "data", "checks"], help="which waiting qubits pick up an error (stored and reported separately)")
    g.add_argument("--waiting", type=float, default=1.0, help="how likely a waiting qubit's error is, as a multiple of a gate's (stored and reported separately)")
    c = sub.add_parser("candidates")
    c.add_argument("--start", default="smaller puzzle", choices=list(ORDERS[CODE]))
    c.add_argument("--p", type=float, default=0.003)
    c.add_argument("--shots", type=int, default=40000, help="most runs per experiment (X and Z each)")
    c.add_argument("--failures", type=int, default=100000)
    c.add_argument("--trials", type=int, default=300)
    c.add_argument("--seed", type=int, default=1)
    c.add_argument("--workers", type=int, default=os.cpu_count() or 1)
    c.add_argument("--restart", action="store_true")
    c.add_argument("--gates-only", action="store_true", help="no errors on waiting qubits; stored and reported separately")
    sub.add_parser("report")
    args = parser.parse_args()
    {"prophunt": run_prophunt, "symmetric": run_symmetric, "judge": run_judge, "grade": run_grade,
     "candidates": run_candidates}.get(args.command, lambda _: report())(args)


if __name__ == "__main__":
    main()
