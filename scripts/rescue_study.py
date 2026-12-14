"""A rescue stage for the runs that no retry solves.

The chip decoder of the retry and time-limit studies gives up on a run when BP is stuck and no retry of its table fits. The rescue
stage (das/rescue.py; "Rescue A" of github.com/zayed-humayun/bpsf-rescue) takes the guesses of those failed runs,
decodes what each leaves unexplained with the same BP, and so finds an answer for most of them.

    run      for a condition of the time-limit study (results/time_limits/<condition>.npz): simulate its unsolved runs again from
             their seeds, run one rescue chain per failed run, and keep what every chain did
             (results/rescue_study/<condition>.npz). Any rule for choosing the answer, any number of rounds and
             any batch width can then be worked out afterwards. The same runs also get the control: the same
             amount of work spent on more retries instead of on rescue.
    report   results/rescue_study.md and results/rescue_study/rescue.json: failures and decode time without
             rescue, with each rescue rule and with the control, for every gate order as it would be run.

The time of the rescue stage is priced: its passes cost what retry passes of the same puzzle cost. The stage built
for RISC-V (scripts/rescue_riscv.py) costs 85% to 100% of that on the decodes logged (results/rescue_riscv.md).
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
from das.retry import RetryDecoder, RetryPlan, batched_pick, candidate_faults  # noqa: E402
from das.scoring import wilson_interval  # noqa: E402
from scipy.stats import binomtest  # noqa: E402
from retries_export import plans  # noqa: E402
from retries import seed_of  # noqa: E402

OUT = os.environ.get("RESCUE_OUT") or os.path.join(ROOT, "results", "rescue_study")
RESCUE = RescueSettings()
NOT_RUN = 255
NO_CHAIN = -2
RULES = ("first", "round", "thorough")
CONTROL_RULES = ("first", "likely")
# the control: a chain may run rounds x passes BP passes and a retry trial_passes, so every chain is matched by this many retries
RETRIES_PER_CHAIN = -(-RESCUE.rounds * RESCUE.passes // SETTINGS.trial_passes)

_W: dict = {}


def more_retries(code: str) -> tuple:
    """The control's retries: sets of assumed faults (by candidate rank) that the code's own table does not have.

    First every single candidate the table leaves out, then sets of 2 to 10 candidates drawn the way the mixed table
    draws them (other seeds), until there are RETRIES_PER_CHAIN retries for every chain of the rescue stage."""
    table = plans()[nine.TABLE[code]]
    want = RETRIES_PER_CHAIN * (1 + len(table.ranks))
    seen = {tuple(int(rank) for rank in ranks) for ranks in table.ranks}
    out: list = []

    def take(ranks) -> None:
        ranks = tuple(int(rank) for rank in ranks)
        if ranks not in seen and len(out) < want:
            seen.add(ranks)
            out.append(ranks)

    for rank in range(SETTINGS.candidates):
        take((rank,))
    seed = 3000
    while len(out) < want:
        for ranks in RetryPlan.mixed(100, SETTINGS.candidates, SETTINGS.max_weight, seed).ranks:
            if len(ranks) > 1:
                take(ranks)
        seed += 1
    return tuple(out)


def _init(code: str, layout: str, order: str, p: float, idle: float, basis: str, table: str) -> None:
    _, circuit, puzzle, lay = link.build(code, layout, order, p, idle, basis)
    retry = RetryDecoder(lay.check_matrix(), quantize_priors(puzzle.priors()[lay.col_order]), SETTINGS)
    _W.update(circuit=circuit, observables=puzzle.observable_matrix().tocsr()[:, lay.col_order].astype(np.int32),
              rescuer=Rescuer(retry, RESCUE), plan=plans()[table], more=more_retries(code))


def _is_wrong(answer: np.ndarray, actual: np.ndarray) -> bool:
    return bool(np.any(((_W["observables"] @ answer.astype(np.int32)) & 1).astype(bool) != actual))


def _more(syndrome: np.ndarray, actual: np.ndarray) -> dict:
    """The control on one unsolved run: every usable extra retry, run on its own."""
    rescuer, sets = _W["rescuer"], _W["more"]
    retry = rescuer.retry
    _, _, _, flips = retry.decoder.decode_counting_flips(syndrome)
    candidates = candidate_faults(flips, retry.settings.candidates)
    out = {"more_passes": np.full(len(sets), UNUSABLE, dtype=np.uint8), "more_fits": np.zeros(len(sets), dtype=bool),
           "more_cost": np.zeros(len(sets), dtype=np.int32), "more_wrong": np.zeros(len(sets), dtype=bool)}
    for number, ranks in enumerate(sets):
        if max(ranks) >= len(candidates):
            continue
        assumed = candidates[list(ranks)]
        guess, used, fits = retry.decoder.decode(retry.flipped_syndrome(syndrome, assumed), retry.settings.trial_passes)
        out["more_passes"][number], out["more_fits"][number] = used, fits
        if fits:
            guess = guess.astype(np.uint8).copy()
            guess[assumed] ^= 1
            if rescuer.leftover(syndrome, guess).any():
                raise RuntimeError("a retry's answer does not explain the puzzle")
            out["more_cost"][number] = int(retry.confidences[guess.astype(bool)].sum())
            out["more_wrong"][number] = _is_wrong(guess, actual)
    return out


def _chunk(task: tuple) -> list:
    """The unsolved runs of one chunk of simulated runs: one rescue chain per failed run, and the control."""
    size, seed, shots = task
    rescuer, plan = _W["rescuer"], _W["plan"]
    detectors, actual = _W["circuit"].compile_detector_sampler(seed=seed).sample(size, separate_observables=True)
    detectors = detectors.astype(np.uint8)
    width = 1 + len(plan.ranks)
    out = []
    for shot in shots:
        chains = rescuer.chains(detectors[shot], plan)
        if chains is None:
            raise RuntimeError("a run the record calls unsolved is solved here: not the same simulated runs")
        row = {"source": np.full(width, NO_CHAIN, dtype=np.int16), "left": np.zeros(width, dtype=np.uint16), "fits": np.zeros(width, dtype=bool),
               "weight": np.zeros(width, dtype=np.int32), "cost": np.zeros(width, dtype=np.int32), "wrong": np.zeros(width, dtype=bool),
               "round_passes": np.full((width, RESCUE.rounds), NOT_RUN, dtype=np.uint8)}
        for at, chain in enumerate(chains):
            row["source"][at], row["left"][at], row["fits"][at] = chain.source, chain.left, chain.fits
            row["round_passes"][at, :len(chain.passes)] = chain.passes
            if chain.fits:
                if rescuer.leftover(detectors[shot], chain.answer).any():
                    raise RuntimeError("a rescue answer does not explain the puzzle")
                row["weight"][at], row["cost"][at] = chain.weight, chain.cost
                row["wrong"][at] = _is_wrong(chain.answer, actual[shot])
        row.update(_more(detectors[shot], actual[shot]))
        out.append(row)
    return out


def unsolved_of(record: dict, table: str) -> tuple[np.ndarray, np.ndarray]:
    """(rows among the stuck runs, run numbers) of the runs for which no usable retry of the table fits."""
    usable = record[f"{table}_passes"] != UNUSABLE
    rows = np.flatnonzero(~(record[f"{table}_fits"] & usable).any(axis=1))
    return rows, record["stuck_at"][rows]


def rescue_condition(name: str, workers: int) -> dict:
    record, facts = link.load(name)
    if facts["first_passes"] != SETTINGS.first_passes:
        raise ValueError("the rescue stage is run for the decoder as built")
    code, table = facts["code"], nine.TABLE[facts["code"]]
    rows, runs = unsolved_of(record, table)
    per_basis, chunk = facts["shots_per_basis"], facts["chunk"]
    parts = []
    for number, basis in enumerate("XZ"):
        mine = runs[record["basis"][runs] == number] - number * per_basis
        by_chunk: dict = {}
        for run in mine:
            by_chunk.setdefault(int(run) // chunk, []).append(int(run) % chunk)
        sizes = [chunk] * (per_basis // chunk) + ([per_basis % chunk] if per_basis % chunk else [])
        tasks = [(sizes[index], seed_of(facts["seed"] * 2 + number, index), shots) for index, shots in sorted(by_chunk.items())]
        with mp.get_context().Pool(workers, initializer=_init, initargs=(code, facts["layout"], facts["order"], facts["p"], facts["idle"], basis, table)) as pool:
            for part in pool.imap(_chunk, tasks):
                parts.extend(part)
    width, more = 1 + len(plans()[table].ranks), len(more_retries(code))
    empty = {"source": np.zeros((0, width), dtype=np.int16), "left": np.zeros((0, width), dtype=np.uint16), "fits": np.zeros((0, width), dtype=bool),
             "weight": np.zeros((0, width), dtype=np.int32), "cost": np.zeros((0, width), dtype=np.int32), "wrong": np.zeros((0, width), dtype=bool),
             "round_passes": np.zeros((0, width, RESCUE.rounds), dtype=np.uint8),
             "more_passes": np.zeros((0, more), dtype=np.uint8), "more_fits": np.zeros((0, more), dtype=bool),
             "more_cost": np.zeros((0, more), dtype=np.int32), "more_wrong": np.zeros((0, more), dtype=bool)}
    out = {key: (np.stack([part[key] for part in parts]) if parts else empty[key]) for key in empty}
    out["runs"], out["rows"] = runs, rows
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
            found = rescue_condition(name, args.workers)
            np.savez_compressed(target, **found)
            with open(os.path.join(OUT, name + ".json"), "w") as handle:
                json.dump({"condition": name, "table": nine.TABLE[args.code], "passes": RESCUE.passes, "rounds": RESCUE.rounds,
                           "control_retries": int(found["more_passes"].shape[1]), "unsolved": int(len(found["runs"])),
                           "seconds": round(time.time() - start)}, handle, indent=1)
            with_answer = int(found["fits"].any(axis=1).sum())
            with_more = int(found["more_fits"].any(axis=1).sum())
            print(f"{name}: {len(found['runs'])} unsolved runs, {with_answer} with an answer after rescue, {with_more} after more retries instead  "
                  f"[{time.time() - start:.0f} s]", flush=True)


# --------------------------------------------------------------------------
# from the chains to what a rule does on the chip
# --------------------------------------------------------------------------
def load(name: str) -> dict | None:
    path = os.path.join(OUT, name + ".npz")
    if not os.path.exists(path):
        return None
    with np.load(path) as data:
        return {key: data[key] for key in data.files}


def _blank(count: int, rules: tuple) -> dict:
    return {rule: {"found": np.zeros(count, dtype=bool), "wrong": np.zeros(count, dtype=bool), "batches": np.zeros(count), "passes": np.zeros(count)}
            for rule in rules}


def rule_outcomes(found: dict, blocks: int, rounds: int | None = None) -> dict:
    """For every unsolved run and every rule: is there an answer, is it wrong, and the batches and passes the chip runs.

    The chip runs the chains round by round, the chains still going `blocks` side by side.
    first:    a batch stops at the first pass at which one of its chains fits, and that chain wins.
    round:    every batch of a round runs until all its chains have stopped (a chain that does not fit runs all its
              passes); after the first round in which a chain fits, the most likely answer of that round wins.
    thorough: every batch of every round runs to its end, and the most likely answer of all wins.
    rounds: use only the first so many leftover runs of every chain (default: all that were run)."""
    count = len(found["runs"])
    out = _blank(count, RULES)
    limit = found["round_passes"].shape[2] if rounds is None else rounds
    for at in range(count):
        passes, cost, wrong = found["round_passes"][at][:, :limit], found["cost"][at], found["wrong"][at]
        rounds_run = (found["round_passes"][at] != NOT_RUN).sum(axis=1)  # of each chain
        fits = found["fits"][at] & (rounds_run <= limit)
        done = {"first": False, "round": False}
        for number in range(limit):
            alive = np.flatnonzero(passes[:, number] != NOT_RUN)
            ended: list = []
            for start in range(0, len(alive), blocks):
                batch = alive[start:start + blocks]
                ends_here = batch[fits[batch] & (rounds_run[batch] == number + 1)]
                longest = int(passes[batch, number].max())
                out["thorough"]["batches"][at] += 1
                out["thorough"]["passes"][at] += longest
                if not done["round"]:
                    out["round"]["batches"][at] += 1
                    out["round"]["passes"][at] += longest
                    ended.extend(ends_here.tolist())
                if not done["first"]:
                    out["first"]["batches"][at] += 1
                    if len(ends_here):
                        winner = ends_here[np.argmin(passes[ends_here, number])]  # the lowest numbered of equals
                        out["first"]["passes"][at] += int(passes[winner, number])
                        out["first"]["found"][at], out["first"]["wrong"][at] = True, wrong[winner]
                        done["first"] = True
                    else:
                        out["first"]["passes"][at] += longest
            if ended and not done["round"]:
                winner = ended[int(np.argmin(cost[ended]))]
                out["round"]["found"][at], out["round"]["wrong"][at] = True, wrong[winner]
                done["round"] = True
        fitting = np.flatnonzero(fits)
        if len(fitting):
            winner = fitting[np.argmin(cost[fitting])]
            out["thorough"]["found"][at], out["thorough"]["wrong"][at] = True, wrong[winner]
    return out


def control_outcomes(found: dict, blocks: int) -> dict:
    """The control, `blocks` extra retries side by side. first: as the chip's retries (a batch stops at the first fit,
    and that retry wins). likely: every batch runs to its end, and the most likely answer wins."""
    count = len(found["runs"])
    out = _blank(count, CONTROL_RULES)
    for at in range(count):
        usable = np.flatnonzero(found["more_passes"][at] != UNUSABLE)
        passes, fits = found["more_passes"][at][usable].astype(np.int64), found["more_fits"][at][usable]
        cost, wrong = found["more_cost"][at][usable], found["more_wrong"][at][usable]
        winner, spent = batched_pick(passes, fits, blocks, SETTINGS.trial_passes)
        out["first"]["batches"][at], out["first"]["passes"][at] = len(spent), sum(spent)
        if winner is not None:
            out["first"]["found"][at], out["first"]["wrong"][at] = True, wrong[winner]
        for start in range(0, len(usable), blocks):
            out["likely"]["batches"][at] += 1
            out["likely"]["passes"][at] += int(passes[start:start + blocks].max())
        fitting = np.flatnonzero(fits)
        if len(fitting):
            winner = fitting[np.argmin(cost[fitting])]
            out["likely"]["found"][at], out["likely"]["wrong"][at] = True, wrong[winner]
    return out


def rescue_cycles(c: dict, outcome: dict) -> np.ndarray:
    """Cycles of the rescue stage, priced with the stages of the retry decoder: a batch of chains is a batch of retries
    whose starting puzzles are leftovers, so each batch costs a set-up, one sweep over the detectors to form the leftovers
    and the usual first sweep, and each pass costs a batch pass; writing the answer costs a finish."""
    return (outcome["batches"] * (c["batch_setup"] + 2 * c["batch_check"]) + outcome["passes"] * (c["batch_check"] + c["batch_fault"])
            + outcome["found"] * c["finish"])


def retry_cycles(c: dict, outcome: dict) -> np.ndarray:
    """Cycles of more batches of retries, as the time-limit study prices them."""
    return (outcome["batches"] * (c["batch_setup"] + c["batch_check"]) + outcome["passes"] * (c["batch_check"] + c["batch_fault"])
            + outcome["found"] * c["finish"])


def fewest_faults(found: dict) -> np.ndarray:
    """Is the answer wrong (or missing) if the thorough rule keeps the answer with the fewest faults instead of the most likely one."""
    bad = np.ones(len(found["runs"]), dtype=bool)
    for at in range(len(bad)):
        fitting = np.flatnonzero(found["fits"][at])
        if len(fitting):
            bad[at] = found["wrong"][at][fitting[np.argmin(found["weight"][at][fitting])]]
    return bad


def summarise(runs: nine.Runs, name: str, code: str, order: str, chip: str) -> dict | None:
    loaded, found = runs.record(name), load(name)
    if loaded is None or found is None:
        return None
    record, facts = loaded
    us, right = runs.times(name, code, order, chip)
    entries = [runs.chip_entry(code, order, basis, chip) for basis in "XZ"]
    blocks, clock = entries[0]["blocks"], entries[0]["clock_ghz"] * 1000.0
    total, unsolved = len(us), len(found["runs"])
    budgets = nine.budgets_of(chip, code)
    basis = record["basis"][found["runs"]]
    out = {"runs": total, "unsolved": int(unsolved), "rounds": facts["puzzle"]["rounds"], "detectors": facts["puzzle"]["detectors"],
           "faults": facts["puzzle"]["faults"], "chains": int(found["fits"].shape[1]), "control_retries": int(found["more_passes"].shape[1]),
           "blocks": blocks,
           "median_detectors_left_by_a_failed_run": float(np.median(found["left"][found["source"] != NO_CHAIN])) if unsolved else None,
           "budgets_us": {label: None if np.isinf(budget) else budget for label, budget in budgets.items()},
           "rules": {"none": {"fail": int(total - right.sum()), "mean_us": float(us.mean()), "slowest_us": float(us.max()),
                              "budgets": {label: nine.failures(us, right, budget) for label, budget in budgets.items()}}}}

    def entry(outcome: dict, cycles: np.ndarray) -> dict:
        new_us, new_right = us.copy(), right.copy()
        new_us[found["runs"]] += cycles / clock
        new_right[found["runs"]] = outcome["found"] & ~outcome["wrong"]
        saved = found["runs"][outcome["found"] & ~outcome["wrong"]]
        return {"fail": int(total - new_right.sum()), "mean_us": float(new_us.mean()), "slowest_us": float(new_us.max()),
                "with_answer": int(outcome["found"].sum()), "answers_wrong": int((outcome["found"] & outcome["wrong"]).sum()),
                "mean_extra_us_per_unsolved_run": float((cycles / clock).mean()) if unsolved else 0.0,
                "mean_batch_passes_per_unsolved_run": float(outcome["passes"].mean()) if unsolved else 0.0,
                "median_us_of_a_saved_run": float(np.median(new_us[saved])) if len(saved) else None,
                "budgets": {label: nine.failures(new_us, new_right, budget) for label, budget in budgets.items()}}

    price = lambda cycles_of, outcome: np.where(basis == 0, cycles_of(entries[0]["cycles_per_unit"], outcome),  # noqa: E731
                                                cycles_of(entries[1]["cycles_per_unit"], outcome))
    rules, control = rule_outcomes(found, blocks), control_outcomes(found, blocks)
    for rule, outcome in rules.items():
        out["rules"][rule] = entry(outcome, price(rescue_cycles, outcome))
    out["control"] = {rule: entry(outcome, price(retry_cycles, outcome)) for rule, outcome in control.items()}
    good = lambda outcome: outcome["found"] & ~outcome["wrong"]  # noqa: E731
    out["same_runs"] = {rule: {"only_rescue_right": int((good(rules[rule]) & ~good(control["likely"])).sum()),
                               "only_more_retries_right": int((~good(rules[rule]) & good(control["likely"])).sum())} for rule in RULES}
    out["fewer_rounds"] = {}
    for rounds in range(1, RESCUE.rounds + 1):
        outcome = rule_outcomes(found, blocks, rounds)["thorough"]
        out["fewer_rounds"][str(rounds)] = entry(outcome, price(rescue_cycles, outcome))
    out["thorough_by_fewest_faults"] = {"fail": int(out["rules"]["none"]["fail"] - unsolved + fewest_faults(found).sum())}
    for group in (out["rules"], out["control"], out["fewer_rounds"]):
        for item in group.values():
            item["share"] = item["fail"] / total
            item["interval"] = list(wilson_interval(item["fail"], total))
    return out


def collect() -> dict:
    runs = nine.Runs(nine.load_prices())
    data = {"settings": {"passes": RESCUE.passes, "rounds": RESCUE.rounds, "retry_table": nine.TABLE, "error_rate": nine.P,
                         "control_retries_per_chain": RETRIES_PER_CHAIN,
                         "cost": "rescue passes priced as retry passes of the same puzzle; the RISC-V build is measured against this in results/rescue_riscv.md"}, "tables": {}}
    for chip in nine.CHIPS:
        for code in nine.CODES:
            for idle in nine.IDLES:
                block = {}
                for order in nine.ORDER_NAMES:
                    name = runs.name(code, nine.ARMS["as run"][order], order, idle)
                    found = summarise(runs, name, code, order, chip)
                    if found is not None:
                        found["record"] = name
                        block[order] = found
                if "published" in block:
                    base = block["published"]
                    for order, entry in block.items():
                        if order == "published":
                            continue
                        entry["against_published"] = {}
                        for rule in entry["rules"]:
                            a, b = entry["rules"][rule]["fail"], base["rules"][rule]["fail"]
                            ratio = nine.ratio_interval(a, entry["runs"], b, base["runs"], nine.Z95)
                            entry["against_published"][rule] = {"verdict": nine.verdict(a, entry["runs"], b, base["runs"]),
                                                                "ratio95": None if ratio is None else [round(v, 3) for v in ratio]}
                if block:
                    data["tables"][f"{chip}|{code}|{idle:g}"] = block
    return data


def per_thousand(fail: int, runs: int) -> str:
    return f"{1000 * fail / runs:.2f}"


def write(data: dict) -> None:
    L: list[str] = []
    add = L.append
    prices = nine.load_prices()["puzzles"]
    chip_name = lambda chip: prices["bb72|published|X"]["chips"][chip]["name"]  # noqa: E731
    main = nine.CHIPS[0]
    add("# A rescue stage for the runs that no retry solves")
    add("")
    add("The chip decoder gives up on a run when BP is stuck and no retry fits. Each of those failed runs still ends with a guess that explains "
        "almost all detectors. The rescue stage decodes, with the same BP, only what such a guess leaves unexplained; if that fits, the two together "
        "are an answer. It is Rescue A (residual decoding) of the BP-SF Rescue project (github.com/zayed-humayun/bpsf-rescue), rebuilt on this "
        "project's whole-number decoder (`das/rescue.py`).")
    add("")
    add(f"- **Chains:** one per failed run (the first run and every retry of the table), each up to {RESCUE.rounds} leftover runs of up to {RESCUE.passes} passes.")
    add("- **Three rules for choosing the answer:**")
    add("    - *first answer*: stop at the first chain that fits;")
    add("    - *best of the round*: let all chains finish the round, stop after the first round with an answer, keep the most likely answer of that round;")
    add("    - *thorough*: run every chain to its end and keep the most likely answer of all (the headline rule of BP-SF Rescue).")
    add(f"- **Control (\"more retries instead\"):** the same unsolved runs get {RETRIES_PER_CHAIN} more retries for every chain "
        f"(a chain may run {RESCUE.rounds * RESCUE.passes} passes, a retry {SETTINGS.trial_passes}), so the control may do as much work as the thorough rule. "
        "The most likely of its answers is kept.")
    add(f"- **Setting:** the runs of the time-limit study (p = {nine.P}, every gate order as it would be run). Failures = wrong or no answer, without a time limit.")
    add("- **Time:** rescue passes are priced as retry passes of the same puzzle. The stage built for RISC-V costs 85% to 100% "
        "of that on the decodes logged (`results/rescue_riscv.md`).")
    add("")
    add("## In short")
    add("")
    for code in nine.CODES:
        block = data["tables"].get(f"{main}|{code}|1")
        if not block or "published" not in block:
            continue
        e = block["published"]
        none, first, by_round, thorough = (e["rules"][rule] for rule in ("none",) + RULES)
        control = e["control"]["likely"]
        add(f"- **{nine.CODE_WORDS[code]}, published order, waiting errors at full strength, {e['runs']:,} runs:**")
        add(f"    - Failures: {none['fail']} without rescue, {first['fail']} with the first answer, {by_round['fail']} with the best of the round, "
            f"{thorough['fail']} with the thorough rule.")
        add(f"    - Of {e['unsolved']} unsolved runs, {thorough['with_answer']} get an answer ({thorough['answers_wrong']} of them wrong). "
            f"A failed run's guess leaves a median of {e['median_detectors_left_by_a_failed_run']:.0f} of {e['detectors']} detectors unexplained.")
        add(f"    - Control: more retries instead of rescue leave {control['fail']} failures ({control['with_answer']} of the {e['unsolved']} unsolved runs get an answer, "
            f"{control['answers_wrong']} wrong), for {control['mean_batch_passes_per_unsolved_run']:,.0f} batch passes per unsolved run against "
            f"{thorough['mean_batch_passes_per_unsolved_run']:,.0f} for the thorough rule.")
        add(f"    - Cost on the {chip_name(main)}: an unsolved run takes {nine.time_words(first['mean_extra_us_per_unsolved_run'])} more with the first answer, "
            f"{nine.time_words(by_round['mean_extra_us_per_unsolved_run'])} with the best of the round and {nine.time_words(thorough['mean_extra_us_per_unsolved_run'])} "
            f"with the thorough rule. The average decode goes from {nine.time_words(none['mean_us'])} to {nine.time_words(first['mean_us'])}, "
            f"{nine.time_words(by_round['mean_us'])} and {nine.time_words(thorough['mean_us'])}.")
        if first.get("median_us_of_a_saved_run"):
            limits = e["budgets_us"]
            add(f"    - Rescue is a slow lane: a run saved by the first answer ends after a median of {nine.time_words(first['median_us_of_a_saved_run'])}. "
                f"With the limits of the time-limit study ({nine.time_words(limits['tight'])} and {nine.time_words(limits['roomy'])} per decode) it saves nothing: "
                f"{none['budgets']['roomy']} runs late or wrong at the roomy limit with or without rescue.")
        kb = (e["faults"] + e["detectors"]) / 8 * e["chains"] / 1024
        add(f"    - Memory: the chip would have to keep the guess of every failed run and what it leaves unexplained, about {kb:.0f} KB "
            f"({e['chains']} failed runs of {e['faults']:,} faults and {e['detectors']} detectors, one bit each).")
    add("")
    for number, chip in enumerate(nine.CHIPS):
        add(f"## {'Main table' if number == 0 else 'Second processor'}: {chip_name(chip)}")
        add("")
        add("Failures per 1,000 runs without a time limit (count in brackets). The word compares the order with the published one under the same rule. "
            "Times are the average decode over all runs.")
        add("")
        for code in nine.CODES:
            for idle in nine.IDLES:
                block = data["tables"].get(f"{chip}|{code}|{idle:g}")
                if not block:
                    continue
                add(f"**{nine.CODE_WORDS[code]}, {nine.IDLE_WORDS[idle]}**")
                add("")
                add("| gate order | runs | unsolved | no rescue | first answer | best of the round | thorough | more retries instead | "
                    "average decode: none / first / round / thorough |")
                add("|---|---|---|---|---|---|---|---|---|")
                for order in nine.ORDER_NAMES:
                    e = block.get(order)
                    if e is None:
                        add(f"| {order} | not run | | | | | | | |")
                        continue
                    cells = []
                    for rule in ("none",) + RULES:
                        text = f"{per_thousand(e['rules'][rule]['fail'], e['runs'])} ({e['rules'][rule]['fail']})"
                        if "against_published" in e:
                            text += f" {e['against_published'][rule]['verdict']}"
                        cells.append(text)
                        for label in ("tight", "roomy"):
                            assert e["rules"][rule]["budgets"][label] == e["rules"]["none"]["budgets"][label], "rescue changed a count under a time limit"
                    cells.append(f"{per_thousand(e['control']['likely']['fail'], e['runs'])} ({e['control']['likely']['fail']})")
                    times = " / ".join(nine.time_words(e["rules"][rule]["mean_us"]) for rule in ("none",) + RULES)
                    add(f"| {order} | {e['runs']:,} | {e['unsolved']} | {' | '.join(cells)} | {times} |")
                add("")
        add("With the tight and the roomy time limit of the time-limit study, no count in these tables changes with rescue (checked for every row): "
            "an unsolved run has used more than the limit before rescue starts.")
        add("")
    add("## Rescue against more retries, and how many rounds are worth it")
    add("")
    add(f"All gate orders together, waiting errors at full strength, {chip_name(main)}. \"Right\" = unsolved runs that end with the right answer. "
        "Work = batch passes per unsolved run (a batch pass is one BP pass of all chains or retries that run side by side).")
    add("")
    add("| code | unsolved runs | what is done with them | right | wrong answer | no answer | work | time per unsolved run |")
    add("|---|---|---|---|---|---|---|---|")
    for code in nine.CODES:
        block = data["tables"].get(f"{main}|{code}|1")
        if not block:
            continue
        unsolved = sum(e["unsolved"] for e in block.values())
        if not unsolved:
            continue
        rows = [("rescue, first answer", lambda e: e["rules"]["first"]), ("rescue, best of the round", lambda e: e["rules"]["round"])]
        rows += [(f"rescue, thorough, {rounds} round{'s' if rounds > 1 else ''}", lambda e, rounds=rounds: e["fewer_rounds"][str(rounds)])
                 for rounds in range(1, RESCUE.rounds + 1)]
        rows += [("more retries instead, first that fits", lambda e: e["control"]["first"]), ("more retries instead, most likely", lambda e: e["control"]["likely"])]
        for label, pick in rows:
            answered = sum(pick(e)["with_answer"] for e in block.values())
            wrong = sum(pick(e)["answers_wrong"] for e in block.values())
            work = sum(pick(e)["mean_batch_passes_per_unsolved_run"] * e["unsolved"] for e in block.values()) / unsolved
            extra = sum(pick(e)["mean_extra_us_per_unsolved_run"] * e["unsolved"] for e in block.values()) / unsolved
            add(f"| {nine.CODE_WORDS[code]} | {unsolved} | {label} | {answered - wrong} | {wrong} | {unsolved - answered} | {work:,.0f} | {nine.time_words(extra)} |")
    add("")
    add("Run by run (the same unsolved runs, thorough rescue against the most likely answer of more retries):")
    add("")
    for code in nine.CODES:
        block = data["tables"].get(f"{main}|{code}|1")
        if block:
            only_rescue = sum(e["same_runs"]["thorough"]["only_rescue_right"] for e in block.values())
            only_more = sum(e["same_runs"]["thorough"]["only_more_retries_right"] for e in block.values())
            chance = binomtest(only_rescue, only_rescue + only_more).pvalue if only_rescue + only_more else 1.0
            add(f"- {nine.CODE_WORDS[code]}: only rescue is right on {only_rescue} runs, only more retries on {only_more} "
                f"({'a difference this large would be very unlikely by chance, p < 0.001' if chance < 0.001 else f'no clear difference, p = {chance:.2f}'}).")
    add("")
    lines = []
    for code in nine.CODES:
        block = data["tables"].get(f"{main}|{code}|1")
        if block:
            likely = sum(e["rules"]["thorough"]["fail"] for e in block.values())
            fewest = sum(e["thorough_by_fewest_faults"]["fail"] for e in block.values())
            lines.append(f"{nine.CODE_WORDS[code]}: {likely} failures with the most likely answer, {fewest} with the answer of fewest faults")
    add("The thorough rule keeps the most likely answer, as BP-SF Rescue does. Keeping the answer with the fewest faults instead "
        f"(all gate orders together, waiting errors at full strength): {'; '.join(lines)}.")
    add("")
    add("## What was checked")
    add("")
    add("- Every unsolved run is simulated again from its seed and must be unsolved again; every rescue answer and every answer of the control "
        "is checked to explain the puzzle exactly (the run stops otherwise).")
    add("- An independent recount, written from the definition alone (it keeps the answer with the fewest faults), agrees with this code on the "
        "144-qubit code at full waiting strength: published order 62 unsolved runs, 55 with an answer, 48 right; smaller puzzle 70, 67 and 56.")
    add("- The stage was compared line by line with BP-SF Rescue. Deliberate differences: the chip's 8-bit BP and fixed retry tables instead of "
        "floating-point BP and random retries; no memo of repeated leftovers.")
    add("- `tests/test_rescue.py`: the chain on a small puzzle, the three rules, the report's counts against the rules, and a small simulation.")
    os.makedirs(OUT, exist_ok=True)
    with open(os.path.join(OUT, "rescue.json"), "w") as handle:
        json.dump(data, handle, indent=1)
    with open(os.environ.get("RESCUE_NOTE") or os.path.join(ROOT, "results", "rescue_study.md"), "w") as handle:
        handle.write("\n".join(L) + "\n")
    print("\n".join(L))


def main() -> None:
    parser = argparse.ArgumentParser()
    sub = parser.add_subparsers(dest="command", required=True)
    r = sub.add_parser("run")
    r.add_argument("--code", required=True, choices=["bb72", "bb144"])
    r.add_argument("--layout", default="native", choices=link.LAYOUTS)
    r.add_argument("--orders", nargs="+", default=["published", "smaller puzzle"])
    r.add_argument("--p", type=float, default=nine.P)
    r.add_argument("--idle", type=float, nargs="+", default=[1.0])
    r.add_argument("--workers", type=int, default=os.cpu_count() or 1)
    r.add_argument("--again", action="store_true")
    sub.add_parser("report")
    args = parser.parse_args()
    if args.command == "run":
        run(args)
    else:
        write(collect())


if __name__ == "__main__":
    main()
