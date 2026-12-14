"""Can the rescue stage start earlier and try for less long, so that it helps under a time limit?

In the rescue study the rescue stage runs after the whole table of retries has failed, and each of its tries may take as
many passes as a first run. That is why it changes nothing under the time limits of the time-limit study. Here it is moved
forward: after the first run and the first k batches of retries have failed, the guesses of those failed runs are
rescued at once, with a shorter limit on each try; if that gives no answer, the rest of the table follows.

    run      for a condition of the time-limit study: simulate its stuck runs again from their seeds, and for the first run and the
             first batches of retries (as long as none of them fits) keep what a rescue chain does with each guess,
             for each pass limit (results/rescue_early/<condition>.npz). The retries are checked against the record.
    table    failures (late or wrong) against the time limit, for the decoder as built, for the decoder with shorter
             retries (the control: is the gain just from giving up sooner?), and for early rescue.

The batches are those of the SpacemiT A100 (the main chip of the time-limit and rescue studies). Times are estimates, priced as in
scripts/rescue_study.py.
"""
import argparse
import json
import multiprocessing as mp
import os
import sys
import time

import numpy as np

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import time_limits as link  # noqa: E402
import time_limits_report as nine  # noqa: E402
from time_limits import ROOT, SETTINGS, UNUSABLE  # noqa: E402

from das import quantize_priors  # noqa: E402
from das.rescue import Rescuer, RescueSettings  # noqa: E402
from das.retry import RetryDecoder, candidate_faults  # noqa: E402
from scipy.stats import binomtest  # noqa: E402
from retries_export import plans  # noqa: E402
from retries import seed_of  # noqa: E402

OUT = os.environ.get("EARLY_OUT") or os.path.join(ROOT, "results", "rescue_early")
CHIP = "spacemit_a100"
LIMITS = (30, 60)  # pass limits of a rescue try
BATCHES = 3  # the rescue stage may start after this many batches of retries, at most
ROUNDS = 3
NOT_RUN = 255
NO_CHAIN = -2

_W: dict = {}


def _init(code: str, layout: str, order: str, p: float, idle: float, basis: str, table: str, blocks: int) -> None:
    _, circuit, puzzle, lay = link.build(code, layout, order, p, idle, basis)
    retry = RetryDecoder(lay.check_matrix(), quantize_priors(puzzle.priors()[lay.col_order]), SETTINGS)
    _W.update(circuit=circuit, observables=puzzle.observable_matrix().tocsr()[:, lay.col_order].astype(np.int32), retry=retry,
              plan=plans()[table], blocks=blocks, rescuers=[Rescuer(retry, RescueSettings(passes=limit, rounds=ROUNDS)) for limit in LIMITS])


def _chunk(task: tuple) -> list:
    """The stuck runs of one chunk: the guesses the chip holds after the first run and after each of the first batches
    of retries (while none fits), and one rescue chain per guess and pass limit."""
    size, seed, shots, stored_passes, stored_fits = task
    retry, plan, blocks, rescuers = _W["retry"], _W["plan"], _W["blocks"], _W["rescuers"]
    detectors, actual = _W["circuit"].compile_detector_sampler(seed=seed).sample(size, separate_observables=True)
    detectors = detectors.astype(np.uint8)
    width = 1 + BATCHES * blocks
    out = []
    for at, shot in enumerate(shots):
        syndrome = detectors[shot]
        guess, _, fits, flips = retry.decoder.decode_counting_flips(syndrome)
        if fits:
            raise RuntimeError("a run the record calls stuck is solved here: not the same simulated runs")
        candidates = candidate_faults(flips, SETTINGS.candidates)
        usable = plan.usable(len(candidates))
        guesses = [(-1, guess.astype(np.uint8))]
        for batch in range(BATCHES):
            numbers = usable[batch * blocks:(batch + 1) * blocks]
            new, one_fits = [], False
            for number in numbers:
                assumed = candidates[list(plan.ranks[number])]
                trial, used, trial_fits = retry.decoder.decode(retry.flipped_syndrome(syndrome, assumed), SETTINGS.trial_passes)
                if used != stored_passes[at][number] or bool(trial_fits) != bool(stored_fits[at][number]):
                    raise RuntimeError("a retry does not match the record: not the same simulated runs")
                one_fits |= bool(trial_fits)
                trial = trial.astype(np.uint8).copy()
                trial[assumed] ^= 1
                new.append((number, trial))
            if one_fits or not numbers:
                break  # the chip stops here (or the table has run out)
            guesses.extend(new)
        row = {"source": np.full(width, NO_CHAIN, dtype=np.int16), "left": np.zeros(width, dtype=np.uint16),
               "fits": np.zeros((width, len(LIMITS)), dtype=bool), "wrong": np.zeros((width, len(LIMITS)), dtype=bool),
               "cost": np.zeros((width, len(LIMITS)), dtype=np.int32), "round_passes": np.full((width, len(LIMITS), ROUNDS), NOT_RUN, dtype=np.uint8)}
        for place, (source, failed) in enumerate(guesses):
            row["source"][place] = source
            for which, rescuer in enumerate(rescuers):
                chain = rescuer.chain(syndrome, failed, source)
                row["left"][place] = chain.left
                row["round_passes"][place, which, :len(chain.passes)] = chain.passes
                if chain.fits:
                    if rescuer.leftover(syndrome, chain.answer).any():
                        raise RuntimeError("a rescue answer does not explain the puzzle")
                    row["fits"][place, which], row["cost"][place, which] = True, chain.cost
                    row["wrong"][place, which] = bool(np.any(((_W["observables"] @ chain.answer.astype(np.int32)) & 1).astype(bool) != actual[shot]))
        out.append(row)
    return out


LONGER = 200  # the control: let the first run go on to this many passes instead of 100


def _longer_chunk(task: tuple) -> list:
    """The stuck runs of one chunk, with the first run allowed LONGER passes: (passes at which it fits or NOT_RUN, wrong)."""
    size, seed, shots = task
    retry = _W["retry"]
    detectors, actual = _W["circuit"].compile_detector_sampler(seed=seed).sample(size, separate_observables=True)
    detectors = detectors.astype(np.uint8)
    out = []
    for shot in shots:
        guess, used, fits = retry.decoder.decode(detectors[shot], LONGER)
        if fits and used <= SETTINGS.first_passes:
            raise RuntimeError("a run the record calls stuck is solved here: not the same simulated runs")
        wrong = bool(fits) and bool(np.any(((_W["observables"] @ guess.astype(np.int32)) & 1).astype(bool) != actual[shot]))
        out.append((int(used) if fits else NOT_RUN, wrong))
    return out


def longer_condition(name: str, workers: int) -> dict:
    record, facts = link.load(name)
    code, table = facts["code"], nine.TABLE[facts["code"]]
    per_basis, chunk = facts["shots_per_basis"], facts["chunk"]
    stuck = record["stuck_at"]
    parts = []
    for number, basis in enumerate("XZ"):
        by_chunk: dict = {}
        for run_number in stuck[record["basis"][stuck] == number]:
            run_number = int(run_number) - number * per_basis
            by_chunk.setdefault(run_number // chunk, []).append(run_number % chunk)
        sizes = [chunk] * (per_basis // chunk) + ([per_basis % chunk] if per_basis % chunk else [])
        tasks = [(sizes[index], seed_of(facts["seed"] * 2 + number, index), shots) for index, shots in sorted(by_chunk.items())]
        with mp.get_context().Pool(workers, initializer=_init, initargs=(code, facts["layout"], facts["order"], facts["p"], facts["idle"], basis, table, 1)) as pool:
            for part in pool.imap(_longer_chunk, tasks):
                parts.extend(part)
    if len(parts) != len(stuck):
        raise RuntimeError("not every stuck run was done")
    return {"longer_passes": np.array([part[0] for part in parts], dtype=np.uint8), "longer_wrong": np.array([part[1] for part in parts], dtype=bool)}


def longer(args) -> None:
    os.makedirs(OUT, exist_ok=True)
    for order in args.orders:
        for idle in args.idle:
            name = link.condition_name(args.code, args.layout, order, args.p, idle)
            start = time.time()
            found = longer_condition(name, args.workers)
            np.savez_compressed(os.path.join(OUT, name + "_longer.npz"), **found)
            fits = found["longer_passes"] != NOT_RUN
            print(f"{name}: of {len(fits)} stuck runs, a first run of {LONGER} passes instead of {SETTINGS.first_passes} solves {int(fits.sum())} "
                  f"({int((fits & (found['longer_passes'] <= 130)).sum())} by pass 130, {int((fits & (found['longer_passes'] <= 160)).sum())} by pass 160), "
                  f"{int(found['longer_wrong'].sum())} wrong  [{time.time() - start:.0f} s]", flush=True)


def blocks_of(code: str, order: str) -> int:
    return nine.load_prices()["puzzles"][f"{code}|{order}|X"]["chips"][CHIP]["blocks"]


def early_condition(name: str, workers: int) -> dict:
    record, facts = link.load(name)
    if facts["first_passes"] != SETTINGS.first_passes:
        raise ValueError("the rescue stage is run for the decoder as built")
    code, table = facts["code"], nine.TABLE[facts["code"]]
    blocks = blocks_of(code, facts["order"])
    per_basis, chunk = facts["shots_per_basis"], facts["chunk"]
    stuck = record["stuck_at"]
    parts = []
    for number, basis in enumerate("XZ"):
        rows = np.flatnonzero(record["basis"][stuck] == number)
        by_chunk: dict = {}
        for row in rows:
            run = int(stuck[row]) - number * per_basis
            by_chunk.setdefault(run // chunk, []).append((run % chunk, int(row)))
        sizes = [chunk] * (per_basis // chunk) + ([per_basis % chunk] if per_basis % chunk else [])
        tasks = []
        for index, pairs in sorted(by_chunk.items()):
            shots, mine = [pair[0] for pair in pairs], [pair[1] for pair in pairs]
            tasks.append((sizes[index], seed_of(facts["seed"] * 2 + number, index), shots, record[f"{table}_passes"][mine], record[f"{table}_fits"][mine]))
        with mp.get_context().Pool(workers, initializer=_init, initargs=(code, facts["layout"], facts["order"], facts["p"], facts["idle"], basis, table, blocks)) as pool:
            for part in pool.imap(_chunk, tasks):
                parts.extend(part)
    if len(parts) != len(stuck):
        raise RuntimeError("not every stuck run was done")
    out = {key: np.stack([part[key] for part in parts]) for key in parts[0]}
    out["blocks"] = np.array(blocks)
    return out


def run(args) -> None:
    os.makedirs(OUT, exist_ok=True)
    for order in args.orders:
        for idle in args.idle:
            name = link.condition_name(args.code, args.layout, order, args.p, idle)
            target = os.path.join(OUT, name + ".npz")
            if os.path.exists(target) and not args.again:
                print(f"{name}: already there", flush=True)
                continue
            start = time.time()
            found = early_condition(name, args.workers)
            np.savez_compressed(target, **found)
            with open(os.path.join(OUT, name + ".json"), "w") as handle:
                json.dump({"condition": name, "chip": CHIP, "limits": LIMITS, "batches": BATCHES, "rounds": ROUNDS, "stuck": int(len(found["source"])),
                           "seconds": round(time.time() - start)}, handle, indent=1)
            print(f"{name}: {len(found['source'])} stuck runs  [{time.time() - start:.0f} s]", flush=True)


# --------------------------------------------------------------------------
# from the chains to a decoder with a time limit
# --------------------------------------------------------------------------
def load(name: str) -> dict | None:
    path = os.path.join(OUT, name + ".npz")
    if not os.path.exists(path):
        return None
    with np.load(path) as data:
        return {key: data[key] for key in data.files}


def decoder_times(record: dict, found: dict | None, prices: tuple, clock_ghz: float, blocks: int, table: str, stages: tuple = (),
                  limit: int = 60, rounds: int = ROUNDS, rule: str = "first", retry_limit: int = SETTINGS.trial_passes,
                  final: dict | None = None) -> tuple[np.ndarray, np.ndarray]:
    """(microseconds until the decoder stops, its answer is right) for every run of a record.

    stages (): the decoder as built, but with at most `retry_limit` passes for a retry (60: exactly as built).
    stages (k, ...): a rescue stage after the first run and k batches of retries have failed, for each k given. A stage
        runs one chain for each guess the chip holds that no earlier stage has tried (`blocks` side by side, at most
        `limit` passes a try, `rounds` tries in a row). If no chain gives an answer, the retries go on.
        Rule first: a batch stops at its first answer, which wins. Rule round: every batch of the round is finished,
        and the most likely answer of the round wins.
        The batches before the last stage use 60 passes (their guesses are the stored ones); the retries after it
        use `retry_limit`.
    final: the rescue stage of the rescue study for the runs that are still unsolved after the whole table (its "first answer"
        rule, 100 passes a try, every failed run's guess): {row among the stuck runs: (answer found, wrong, cycles)}."""
    if final is not None and retry_limit != SETTINGS.trial_passes:
        raise ValueError("the rescue stage of the rescue study was run for the table as built")
    passes = record["passes"].astype(np.float64)
    basis = record["basis"]
    get = lambda name: np.where(basis == 0, prices[0][name], prices[1][name])  # noqa: E731
    cycles = get("first_setup") + get("first_guess") + (passes + 1) * get("first_check") + passes * get("first_fault")
    right = record["fits"] & ~record["bp_wrong"]
    which = LIMITS.index(limit) if stages else None
    for row, run_number in enumerate(record["stuck_at"]):
        c = prices[int(basis[run_number])]
        pass_cost = c["batch_check"] + c["batch_fault"]
        spent = c["rank"] + c["spread"]
        usable = np.flatnonzero(record[f"{table}_passes"][row] != UNUSABLE)
        retry_passes = record[f"{table}_passes"][row][usable].astype(np.int64)
        retry_fits, retry_wrong = record[f"{table}_fits"][row][usable], record[f"{table}_wrong"][row][usable]
        batches = -(-len(usable) // blocks)
        answer = None  # None: no answer yet; otherwise is it right

        def retries(first: int, last: int, most: int):
            nonlocal spent, answer
            for batch in range(first, last):
                mine = slice(batch * blocks, (batch + 1) * blocks)
                fitting = np.flatnonzero(retry_fits[mine] & (retry_passes[mine] <= most))
                spent += c["batch_setup"] + c["batch_check"]
                if len(fitting):
                    winner = fitting[np.argmin(retry_passes[mine][fitting])]
                    spent += retry_passes[mine][winner] * pass_cost + c["finish"]
                    answer = not retry_wrong[mine][winner]
                    return
                spent += most * pass_cost

        def rescue(held: np.ndarray):
            nonlocal spent, answer
            tries = found["round_passes"][row][held, which]  # chains by rounds
            fits, wrong, cost = found["fits"][row][held, which], found["wrong"][row][held, which], found["cost"][row][held, which]
            rounds_run = (tries != NOT_RUN).sum(axis=1)
            for number in range(rounds):
                alive = np.flatnonzero(tries[:, number] != NOT_RUN)
                ended: list = []
                for start in range(0, len(alive), blocks):
                    batch = alive[start:start + blocks]
                    ends_here = batch[fits[batch] & (rounds_run[batch] == number + 1)]
                    longest = int(tries[batch, number].max())
                    if len(held) == 1:  # a lone chain runs as a first run does, on what its guess leaves unexplained
                        spent += c["first_setup"] + c["first_guess"] + 2 * c["first_check"]
                        pass_here = c["first_check"] + c["first_fault"]
                    else:  # a batch of chains: a batch of retries, plus one sweep to form what is left unexplained
                        spent += c["batch_setup"] + 2 * c["batch_check"]
                        pass_here = pass_cost
                    if rule == "first" and len(ends_here):
                        winner = ends_here[np.argmin(tries[ends_here, number])]
                        spent += int(tries[winner, number]) * pass_here + c["finish"]
                        answer = not wrong[winner]
                        return
                    spent += longest * pass_here
                    ended.extend(ends_here.tolist())
                if rule == "round" and ended:
                    winner = ended[int(np.argmin(cost[ended]))]
                    spent += c["finish"]
                    answer = not wrong[winner]
                    return

        at, tried = 0, 0  # batches of retries run, guesses a rescue stage has tried
        for stage in stages:
            stage = min(stage, batches)
            retries(at, stage, SETTINGS.trial_passes)
            at = stage
            if answer is not None:
                break
            held = np.flatnonzero(found["source"][row] != NO_CHAIN)[tried:1 + stage * blocks]
            tried = 1 + stage * blocks
            if len(held):
                rescue(held)
            if answer is not None:
                break
        if answer is None:
            retries(at, batches, retry_limit)
        if answer is None and final is not None:
            found_one, wrong_one, extra = final[row]  # a run without an answer here is one of the rescue study's unsolved runs
            spent += extra[int(basis[run_number])]
            if found_one:
                answer = not wrong_one
        cycles[run_number] += spent
        right[run_number] = bool(answer)
    return cycles / (clock_ghz * 1000.0), right


def stage_words(stages: tuple) -> str:
    if len(stages) == 1:
        return f"after {stages[0]} batches"
    return "after the first run and each of the first " + str(stages[-1]) + " batches"


CHOSEN = {"stages": (0, 1, 2, 3), "limit": 30, "rounds": 2, "rule": "first", "retry_limit": SETTINGS.trial_passes}  # fixed before the other orders were looked at


def final_stage(name: str, prices: tuple, blocks: int) -> dict | None:
    """the rescue study's rescue stage (first answer) for each of its unsolved runs: (answer found, wrong, cycles for X and Z prices)."""
    import rescue_study as ten
    found = ten.load(name)
    if found is None:
        return None
    outcome = ten.rule_outcomes(found, blocks)["first"]
    cycles = [ten.rescue_cycles(c, outcome) for c in prices]
    return {int(row): (bool(outcome["found"][at]), bool(outcome["wrong"][at]), (float(cycles[0][at]), float(cycles[1][at])))
            for at, row in enumerate(found["rows"])}


AT_THE_END = "as built, rescue at the end (the rescue study)"
BOTH = "early rescue and rescue at the end"


def policies() -> list:
    out = [("as built", {})]
    out += [(f"retries of {most} passes", {"retry_limit": most}) for most in (20, 30, 40)]
    plans_of_stages = [(k,) for k in range(BATCHES + 1)] + [tuple(range(n + 1)) for n in range(1, BATCHES + 1)]
    for stages in plans_of_stages:
        for limit in LIMITS:
            for rounds in (1, 2, 3):
                for rule in ("first", "round"):
                    for most in (60, 30):
                        out.append((f"rescue {stage_words(stages)}, {limit} passes, {rounds} tries, {rule}, later retries {most}",
                                    {"stages": stages, "limit": limit, "rounds": rounds, "rule": rule, "retry_limit": most}))
    return out


def budgets_ms(code: str) -> tuple:
    grids = {"bb72": (0.5, 1, 2, 3, 5, 7.5, 10, 15, 20, float("inf")), "bb144": (5, 10, 15, 20, 30, 50, 75, 100, 150, float("inf")),
             "bb288": (15, 30, 45, 60, 90, 150, 225, 300, 450, float("inf"))}  # about the same number of passes for each code
    return grids[code]


def condition_table(name: str) -> dict | None:
    """Failures (late or wrong) for every decoder and time limit, and the check that 'as built' is the time-limit study's decoder."""
    loaded, found = (link.load(name) if os.path.exists(link.path_of(name + ".npz")) else None), load(name)
    if loaded is None or found is None:
        return None
    record, facts = loaded
    code, order = facts["code"], facts["order"]
    runs = nine.Runs(nine.load_prices())
    entries = [runs.chip_entry(code, order, basis, CHIP) for basis in "XZ"]
    prices, clock, blocks = tuple(e["cycles_per_unit"] for e in entries), entries[0]["clock_ghz"], entries[0]["blocks"]
    if blocks != int(found["blocks"]):
        raise RuntimeError("the chains were made for another batch width")
    table = nine.TABLE[code]
    out = {"runs": int(len(record["passes"])), "stuck": int(len(record["stuck_at"])), "decoders": {}}
    final = final_stage(name, prices, blocks)
    todo = policies()
    if final is not None:
        todo += [(AT_THE_END, {"final": final}), (BOTH, dict(CHOSEN, final=final))]
    for label, how in todo:
        us, right = decoder_times(record, found, prices, clock, blocks, table, **how)
        how = {key: value for key, value in how.items() if key != "final"}
        if label == "as built":
            old_us, old_right = runs.times(name, code, order, CHIP)
            if not (np.allclose(us, old_us) and np.array_equal(right, old_right)):
                raise RuntimeError("'as built' is not the decoder of the time-limit study")
        out["decoders"][label] = {"how": how, "mean_us": float(us.mean()),
                                  "fail": {str(budget): nine.failures(us, right, budget * 1000.0) for budget in budgets_ms(code)}}
        if label == "as built":
            base_us, base_right = us, right
        if how == CHOSEN and label != BOTH:
            out["chosen"] = label
            out["chosen_against_as_built"] = {}
            for budget in budgets_ms(code):  # run by run: which of the two fails
                mine, base = ~(right & (us <= budget * 1000.0)), ~(base_right & (base_us <= budget * 1000.0))
                only_base, only_mine = int((base & ~mine).sum()), int((mine & ~base).sum())
                out["chosen_against_as_built"][str(budget)] = {
                    "only_as_built_fails": only_base, "only_chosen_fails": only_mine,
                    "p": float(binomtest(only_base, only_base + only_mine, 0.5).pvalue) if only_base + only_mine else 1.0}
    out["budgets_ms"] = [str(budget) for budget in budgets_ms(code)]
    return out


def table(args) -> None:
    for order in args.orders:
        for idle in args.idle:
            name = link.condition_name(args.code, args.layout, order, args.p, idle)
            found = condition_table(name)
            if found is None:
                print(f"{name}: not there")
                continue
            with open(os.path.join(OUT, name + "_table.json"), "w") as handle:
                json.dump(found, handle, indent=1)
            print(f"\n{name}: {found['runs']} runs, {found['stuck']} stuck. Failures (late or wrong) by time limit in ms:")
            budgets = found["budgets_ms"]
            print(f"{'decoder':104s} " + " ".join(f"{b:>5s}" for b in budgets) + "  mean ms")
            shown = [label for label in found["decoders"] if "rescue" not in label] + [found["chosen"]] + [label for label in (AT_THE_END, BOTH) if label in found["decoders"]]
            for budget in budgets:  # the best rescue decoder at each limit (chosen after the fact: an upper bound)
                best = min((label for label in found["decoders"] if label.startswith("rescue")), key=lambda label: found["decoders"][label]["fail"][budget])
                if best not in shown:
                    shown.append(best)
            for label in shown:
                entry = found["decoders"][label]
                mark = "* " if label == found["chosen"] else "  "
                print(f"{mark + label:104s} " + " ".join(f"{entry['fail'][b]:5d}" for b in budgets) + f"  {entry['mean_us'] / 1000:6.2f}")
            print("  * against as built, run by run (only as built fails / only * fails / p): "
                  + "  ".join(f"{b}: {v['only_as_built_fails']}/{v['only_chosen_fails']}/{v['p']:.3f}" for b, v in found["chosen_against_as_built"].items()))


# --------------------------------------------------------------------------
# the report
# --------------------------------------------------------------------------
CONDITIONS = {"bb144": (("native", "published"), ("native", "smaller puzzle"), ("common", "repaired")),
              "bb72": (("native", "published"), ("native", "smaller puzzle"), ("common", "repaired"))}
ROWS = (("as built", "as built (the time-limit study)"), (None, "rescue started early"), (AT_THE_END, "rescue at the end only (the rescue study)"), (BOTH, "early and at the end"))


def lone_chain(name: str) -> dict:
    """What one plain run on what the first run's guess leaves unexplained does for the stuck runs, against the same
    number of passes spent on letting the first run go on."""
    found = load(name)
    which = LIMITS.index(CHOSEN["limit"])
    tries = (found["round_passes"][:, 0, which, :] != NOT_RUN).sum(axis=1)
    fits, wrong = found["fits"][:, 0, which], found["wrong"][:, 0, which]
    out = {"stuck": int(len(fits)), "pass_limit": CHOSEN["limit"],
           "answers_by_try": [int((fits & (tries <= number)).sum()) for number in (1, 2, 3)],
           "wrong_by_try": [int((fits & wrong & (tries <= number)).sum()) for number in (1, 2, 3)]}
    path = os.path.join(OUT, name + "_longer.npz")
    if os.path.exists(path):
        with np.load(path) as data:
            longer_passes, longer_wrong = data["longer_passes"], data["longer_wrong"]
        solved = longer_passes != NOT_RUN
        out["longer_first_run"] = {str(extra): int((solved & (longer_passes <= SETTINGS.first_passes + extra)).sum()) for extra in (30, 60, 100)}
        out["longer_first_run"]["wrong"] = int(longer_wrong.sum())
    return out


def collect() -> dict:
    data: dict = {"chip": CHIP, "chosen": {key: (list(value) if isinstance(value, tuple) else value) for key, value in CHOSEN.items()}, "codes": {}}
    for code, conditions in CONDITIONS.items():
        data["codes"][code] = {}
        for layout, order in conditions:
            name = link.condition_name(code, layout, order, nine.P, 1.0)
            found = condition_table(name)
            if found is None:
                continue
            found["lone_chain"] = lone_chain(name)
            found["best_after_the_fact"] = {budget: min((label for label in found["decoders"] if label.startswith("rescue")),
                                                         key=lambda label: found["decoders"][label]["fail"][budget]) for budget in found["budgets_ms"]}
            data["codes"][code][order] = found
    return data


def limit_words(budget: str) -> str:
    return "no limit" if budget == "inf" else f"{budget} ms"


def in_short(data: dict) -> list[str]:
    """The findings, with their numbers taken from the tables."""
    def row(code: str, label: str | None, budget: str) -> str:
        return ", ".join(str(found["decoders"][label or found["chosen"]]["fail"][budget]) for found in data["codes"][code].values())

    def mean(code: str, label: str | None) -> str:
        return ", ".join(f"{found['decoders'][label or found['chosen']]['mean_us'] / 1000:.2f}" for found in data["codes"][code].values())

    out = []
    if data["codes"].get("bb144"):
        first = next(iter(data["codes"]["bb144"].values()))
        lone = first["lone_chain"]
        out += [f"- **144-qubit code: starting the rescue stage early gives fewer failures at every time limit from 10 ms up, on all three gate orders.**"
                f" At 20 ms: {row('bb144', 'as built', '20')} failures as built, {row('bb144', None, '20')} with early rescue"
                f" (published, smaller puzzle, repaired order). At 50 ms: {row('bb144', 'as built', '50')} against {row('bb144', None, '50')}.",
                f"- It is also faster on average: {mean('bb144', 'as built')} ms as built, {mean('bb144', None)} ms with early rescue.",
                f"- The cheapest part does most of it. When the first run is stuck, one plain run on what its guess leaves unexplained answers"
                f" {lone['answers_by_try'][1]:,} of {lone['stuck']:,} stuck runs within two tries of {lone['pass_limit']} passes ({lone['wrong_by_try'][1]} wrong; published order)."
                + (f" The same 60 passes spent on letting the first run go on answer {lone['longer_first_run']['60']:,}." if "longer_first_run" in lone else ""),
                f"- With no time limit, rescue at the end alone (the rescue study) stays the most accurate: {row('bb144', AT_THE_END, 'inf')} failures,"
                f" against {row('bb144', BOTH, 'inf')} for early rescue and rescue at the end together."]
    if data["codes"].get("bb72"):
        first = next(iter(data["codes"]["bb72"].values()))
        lone = first["lone_chain"]
        out += [f"- **72-qubit code: early rescue makes things worse** from 3 ms up (no limit: {row('bb72', 'as built', 'inf')} failures as built,"
                f" {row('bb72', None, 'inf')} with early rescue). On this small code a rescue answer is often the wrong one:"
                f" {lone['wrong_by_try'][1]:,} of {lone['answers_by_try'][1]:,} for the plain run after the first run (published order).",
                "- So early rescue is a setting for the larger code, not a free gain. Whether it keeps helping on a still larger code is not tested here."]
    return out


def write(data: dict) -> None:
    lines = ["# The rescue stage started early", "",
             "Made by `scripts/rescue_early.py report`. All numbers: p = 0.003, waiting errors at full strength, SpacemiT A100,",
             "the X and the Z experiment together. A *failure* is a run whose answer is wrong, missing, or later than the time limit.",
             "Times are estimates: a rescue try is priced as a retry of the same puzzle. The stage built for RISC-V costs 85% to 100% of",
             "that on the decodes logged (`results/rescue_riscv.md`).", "",
             "## In short", ""] + in_short(data) + ["",
             "## The idea", "",
             "In the rescue study the rescue stage waits until the whole table of retries has failed, so it is slow and changes nothing",
             "under a time limit. Here it starts at once. *Rescue* means: take the guess of a failed run, work out which detectors",
             "it leaves unexplained, and run the same decoder on just those.", "",
             f"The design that is tested (fixed after looking at the published order of the 144-qubit code only, before the other",
             f"orders and the 72-qubit code were tabulated):", "",
             f"1. First run (100 passes, as built). If it is stuck: one plain run on what its guess leaves unexplained, at most",
             f"   {CHOSEN['limit']} passes, {CHOSEN['rounds']} tries in a row. This costs a third of a batch of retries per pass.",
             f"2. Then the retries as built, a batch at a time. After each of the first {CHOSEN['stages'][-1]} batches that fails: the same rescue for",
             "   that batch's guesses, side by side.",
             "3. The first answer wins. If there is none, the rest of the table follows.", ""]
    for code, orders in data["codes"].items():
        if not orders:
            continue
        lines += [f"## {nine.CODE_WORDS[code].capitalize()}", ""]
        for order, found in orders.items():
            budgets = found["budgets_ms"]
            lines += [f"**{order.capitalize()} gate order** ({found['runs']:,} runs, {found['stuck']:,} stuck after the first run). Failures by time limit:", "",
                      "| decoder | " + " | ".join(limit_words(b) for b in budgets) + " | average time |", "|---|" + "---:|" * (len(budgets) + 1)]
            for label, words in ROWS:
                label = label or found["chosen"]
                if label not in found["decoders"]:
                    continue
                entry = found["decoders"][label]
                lines.append(f"| {words} | " + " | ".join(str(entry["fail"][b]) for b in budgets) + f" | {entry['mean_us'] / 1000:.2f} ms |")
            test = found["chosen_against_as_built"]
            sure = [limit_words(b) for b in budgets if test[b]["p"] < 0.01 and test[b]["only_as_built_fails"] > test[b]["only_chosen_fails"]]
            worse = [limit_words(b) for b in budgets if test[b]["p"] < 0.01 and test[b]["only_as_built_fails"] < test[b]["only_chosen_fails"]]
            lines += ["", "Run by run against the decoder as built (sign test, p < 0.01): early rescue is better at "
                      + (", ".join(sure) if sure else "none of the limits") + ("; worse at " + ", ".join(worse) if worse else "") + ".", ""]
        lines += ["Controls and details:", ""]
        for order, found in orders.items():
            lone = found["lone_chain"]
            text = (f"- {order.capitalize()}: of {lone['stuck']:,} stuck runs, the plain run on what the first run leaves unexplained answers "
                    f"{lone['answers_by_try'][0]:,} at its first try and {lone['answers_by_try'][1]:,} within two ({lone['wrong_by_try'][1]} of them wrong).")
            if "longer_first_run" in lone:
                more = lone["longer_first_run"]
                text += (f" Letting the first run go on instead answers {more['30']:,} within 30 more passes and {more['60']:,} within 60 more"
                         f" ({more['wrong']} wrong).")
            shorter = {most: found["decoders"][f"retries of {most} passes"]["fail"] for most in (20, 30, 40)}
            base = found["decoders"]["as built"]["fail"]
            wins = [f"{limit_words(b)} ({min(shorter[m][b] for m in shorter)} against {base[b]})" for b in found["budgets_ms"]
                    if min(shorter[m][b] for m in shorter) < base[b]]
            text += " Shorter retries (20, 30 or 40 passes instead of 60, no rescue) beat the decoder as built " + ("only at " + ", ".join(wins) if wins else "at none of the limits") + "."
            lines.append(text)
        lines.append("")
    lines += ["## What was checked", "",
              "- Every retry of the new runs was compared with the stored record of the time-limit study (passes and whether it fits): all equal.",
              "- Every rescue answer was checked to explain all detectors of its run.",
              "- The time model with no rescue stage gives exactly the times and answers of the time-limit study, and with rescue at the end only",
              "  it gives the failures of the rescue study.",
              "- `tests/test_rescue_early.py`: the time model against hand counts.", "",
              "## Limits", "",
              "- Times of the rescue stage are estimates, and only the A100's batch width was tried.",
              f"- The design was chosen on one gate order of the 144-qubit code; the other two orders are the test. {len(policies()) - 5} other designs were also",
              "  tabulated (`results/rescue_early/early.json`, `best_after_the_fact`); the best of them at a given limit is a little better",
              "  than the fixed design, but it was picked after seeing the results.",
              "- One noise level, 20,000 and 100,000 runs: differences of a few failures mean nothing.", ""]
    with open(os.path.join(ROOT, "results", "rescue_early.md"), "w") as handle:
        handle.write("\n".join(lines))


def report(args) -> None:
    data = collect()
    os.makedirs(OUT, exist_ok=True)
    with open(os.path.join(OUT, "early.json"), "w") as handle:
        json.dump(data, handle, indent=1)
    write(data)
    print("wrote results/rescue_early.md")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = parser.add_subparsers(dest="command", required=True)
    for command in ("run", "table", "longer"):
        one = sub.add_parser(command)
        one.add_argument("--code", default="bb144")
        one.add_argument("--layout", default="native")
        one.add_argument("--orders", nargs="+", default=["published"])
        one.add_argument("--p", type=float, default=nine.P)
        one.add_argument("--idle", type=float, nargs="+", default=[1.0])
        one.add_argument("--workers", type=int, default=4)
        one.add_argument("--again", action="store_true")
    sub.add_parser("report")
    args = parser.parse_args()
    {"run": run, "table": table, "longer": longer, "report": report}[args.command](args)


if __name__ == "__main__":
    main()
