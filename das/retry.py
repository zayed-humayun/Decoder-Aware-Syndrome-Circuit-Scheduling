"""Retries instead of the slow clean-up step.

When the cheap message-passing decoder (BP) gets stuck, the trusted decoder
used for scoring runs a slow clean-up step (OSD) that is hard to build in hardware.
An alternative from Wang, Li and Mueller ("Fully Parallelized BP Decoding for
Quantum LDPC Codes Can Outperform BP-OSD", HPCA 2026; extended in arXiv
2610.13879), called BP-SF: look at which faults the stuck decoder kept
changing its mind about, assume a few of them happened, and run BP again on
what is left. Each such "retry" is an ordinary, independent BP run, so many
can run side by side.

This module is my own implementation of that idea on top of the project's
whole-number decoder (das/minsum.py), not the authors' code:

1. Run BP for `first_passes` passes and count, for every fault, how often its
   guess flipped from one pass to the next.
2. If BP got stuck, take the `candidates` faults that flipped most.
3. Each retry assumes a small set of those candidates happened: the detectors
   those faults touch are flipped in the puzzle, and BP runs for at most
   `trial_passes` passes on the changed puzzle.
4. The first retry whose guess fits wins; the assumed faults are added back,
   so the answer fits the original puzzle.

Differences from the paper, to be plain about them: the retries here are the
same whole-number min-sum decoder started afresh (the newer paper uses a
variant with memory, started from the stuck decoder's state), the retries
that assume one fault take the candidates in order (most flips first), and the
sets of two or more faults are drawn at random from the candidates. Besides
the paper's rule "the first retry to fit wins", `RetryRecord.pick` can also
wait for all retries and take the most likely guess that fits.
"""
from __future__ import annotations

from dataclasses import dataclass

import numpy as np
import scipy.sparse as sp

from .native import fast_minsum


@dataclass(frozen=True)
class RetrySettings:
    first_passes: int = 100  # the hardware decoder's limit in the RISC-V decoder study
    trial_passes: int = 60
    candidates: int = 50
    max_weight: int = 10  # a retry assumes between 1 and this many faults
    trials_per_weight: int = 10  # for two faults and more; one-fault retries exist for every candidate


def candidate_faults(flips: np.ndarray, limit: int) -> np.ndarray:
    """The faults whose guess flipped most often (most flips first, ties by number); never one that did not flip."""
    order = np.lexsort((np.arange(len(flips)), -flips.astype(np.int64)))[:limit]
    return order[flips[order] > 0]


def trial_sets(candidates: np.ndarray, settings: RetrySettings, rng: np.random.Generator) -> list[np.ndarray]:
    """The faults each retry assumes.

    First one retry per candidate that assumes just that fault (most flips
    first). Then, for two faults up to `max_weight` faults, `trials_per_weight`
    retries each, their faults drawn at random from the candidates.
    """
    sets = [candidates[k:k + 1] for k in range(len(candidates))]
    for weight in range(2, settings.max_weight + 1):
        if weight > len(candidates):
            break
        for _ in range(settings.trials_per_weight):
            sets.append(np.sort(rng.choice(candidates, size=weight, replace=False)))
    return sets


@dataclass
class RetryRecord:
    """Everything that happened while decoding one syndrome."""

    guess: np.ndarray  # BP's own guess
    passes: int
    fits: bool
    flips: np.ndarray | None = None
    # one entry per retry (empty if BP solved the puzzle itself)
    trial_weight: np.ndarray | None = None  # how many faults the retry assumed
    trial_passes: np.ndarray | None = None
    trial_fits: np.ndarray | None = None
    trial_cost: np.ndarray | None = None  # for a retry that fits: summed starting confidence of its guessed faults (lower = more likely)
    trial_guess: list | None = None  # final guess of each retry that fits (assumed faults added back), else None

    def one_fault(self, budget: int) -> np.ndarray:
        """Numbers of the first `budget` retries that assume a single fault."""
        return np.flatnonzero(self.trial_weight == 1)[:budget]

    def mixed(self, budget: int, per_weight: int = 10) -> np.ndarray:
        """Numbers of the first `budget` retries when the weights take turns.

        Uses the first `per_weight` retries of every weight, in the order: one
        fault, two faults, ..., then the second retry of each weight, and so on.
        """
        groups = [np.flatnonzero(self.trial_weight == w)[:per_weight] for w in np.unique(self.trial_weight)]
        order = [group[k] for k in range(per_weight) for group in groups if k < len(group)]
        return np.array(order[:budget], dtype=np.int64)

    def pick(self, trials: np.ndarray, rule: str = "first") -> int | None:
        """Number of the winning retry among `trials`, or None if none of them fits.

        "first": the retry that fits after the fewest passes (lowest number on a
        tie), which is the first to finish when retries run side by side.
        "likely": wait for all of them and take the most likely guess that fits.
        """
        if self.trial_fits is None or not len(trials):
            return None
        trials = np.asarray(trials)
        fitting = trials[self.trial_fits[trials]]
        if not len(fitting):
            return None
        key = self.trial_passes if rule == "first" else self.trial_cost
        return int(fitting[np.argmin(key[fitting])])


class RetryDecoder:
    """BP with retries on one decoding puzzle."""

    def __init__(self, check_matrix, confidences: np.ndarray, settings: RetrySettings = RetrySettings(), native: bool | None = None):
        self.settings = settings
        matrix = sp.csr_matrix(check_matrix)
        self.columns = matrix.tocsc()
        self.columns.sort_indices()
        self.confidences = np.asarray(confidences, dtype=np.int64)
        self.decoder = fast_minsum(matrix, confidences, max_passes=settings.first_passes, native=native)

    def flipped_syndrome(self, syndrome: np.ndarray, faults: np.ndarray) -> np.ndarray:
        """The puzzle that is left if these faults are assumed to have happened."""
        changed = np.array(syndrome, dtype=np.uint8) & 1
        pointer, rows = self.columns.indptr, self.columns.indices
        for fault in faults:
            changed[rows[pointer[fault]:pointer[fault + 1]]] ^= 1
        return changed

    def decode(self, syndrome: np.ndarray, rng: np.random.Generator) -> RetryRecord:
        """Run BP, and every retry if BP got stuck (so that any retry budget can be judged afterwards)."""
        settings = self.settings
        guess, passes, fits, flips = self.decoder.decode_counting_flips(syndrome)
        record = RetryRecord(guess, passes, fits, flips)
        if fits:
            return record
        sets = trial_sets(candidate_faults(flips, settings.candidates), settings, rng)
        record.trial_weight = np.array([len(s) for s in sets], dtype=np.int64)
        record.trial_passes = np.zeros(len(sets), dtype=np.int64)
        record.trial_fits = np.zeros(len(sets), dtype=bool)
        record.trial_cost = np.zeros(len(sets), dtype=np.int64)
        record.trial_guess = [None] * len(sets)
        for number, assumed in enumerate(sets):
            trial_guess, trial_passes, trial_fits = self.decoder.decode(self.flipped_syndrome(syndrome, assumed), settings.trial_passes)
            record.trial_passes[number] = trial_passes
            record.trial_fits[number] = trial_fits
            if trial_fits:
                trial_guess[assumed] ^= 1  # add the assumed faults back: now it fits the original puzzle
                record.trial_guess[number] = trial_guess
                record.trial_cost[number] = int(self.confidences[trial_guess.astype(bool)].sum())
        return record


# --- the retries as hardware runs them: a fixed table of retries, several side by side -----------------

@dataclass(frozen=True)
class RetryPlan:
    """A fixed table of retries, small enough to store in a decoder's read-only memory.

    ranks[t] lists the candidates retry t assumes, by rank: 0 is the fault that
    flipped most, 1 the next, and so on. A retry that names a rank the stuck
    decoder has no candidate for is skipped.
    """

    name: str
    ranks: tuple

    @staticmethod
    def one_fault(retries: int = 50) -> "RetryPlan":
        """Retry t assumes candidate t alone."""
        return RetryPlan(f"one fault x{retries}", tuple((t,) for t in range(retries)))

    @staticmethod
    def mixed(retries: int = 100, candidates: int = 50, max_weight: int = 10, seed: int = 2026) -> "RetryPlan":
        """Retries that assume 1, 2, ..., max_weight faults take turns.

        The k-th one-fault retry assumes candidate k. The others assume a set drawn
        at random from the first `candidates` ranks, once, when the table is made:
        the same seed always gives the same table.
        """
        rng = np.random.default_rng(seed)
        ranks = []
        for t in range(retries):
            weight = t % max_weight + 1
            if weight == 1:
                ranks.append((t // max_weight,))
            else:
                ranks.append(tuple(int(r) for r in np.sort(rng.choice(candidates, size=weight, replace=False))))
        return RetryPlan(f"mixed x{retries}", tuple(ranks))

    def usable(self, candidates: int) -> list[int]:
        """Numbers of the retries that can run when the stuck decoder has this many candidates."""
        return [t for t, ranks in enumerate(self.ranks) if max(ranks) < candidates]


def batched_pick(passes: np.ndarray, fits: np.ndarray, blocks: int, limit: int) -> tuple[int | None, list[int]]:
    """What happens when the retries run `blocks` at a time, one batch after the other.

    A batch stops at the first pass at which one of its retries fits (the lowest
    numbered one if several fit at the same pass), and that retry wins. A batch
    in which none fits runs all `limit` passes, and the next batch starts.

    passes, fits: the result of each retry run on its own, in the order they are started.
    Returns (position of the winning retry or None, passes run by each batch).
    """
    spent = []
    for start in range(0, len(passes), blocks):
        chunk_passes, chunk_fits = passes[start:start + blocks], fits[start:start + blocks]
        fitting = np.flatnonzero(chunk_fits)
        if len(fitting):
            best = int(fitting[np.argmin(chunk_passes[fitting])])
            spent.append(int(chunk_passes[best]))
            return start + best, spent
        spent.append(limit)
    return None, spent


@dataclass
class PlanRecord:
    """One syndrome decoded with a fixed table of retries; every usable retry was run on its own."""

    guess: np.ndarray  # BP's own guess
    passes: int
    fits: bool
    candidates: np.ndarray | None = None  # the ranked candidates (empty if BP solved the puzzle itself)
    trial: np.ndarray | None = None  # number in the plan of each usable retry
    trial_passes: np.ndarray | None = None
    trial_fits: np.ndarray | None = None
    trial_guess: list | None = None  # for a retry that fits: its guess with the assumed faults added back

    def batched(self, blocks: int, limit: int, budget: int | None = None) -> tuple[int | None, list[int]]:
        """(winning retry's position among the usable ones or None, passes of each batch) for this batch width.

        `budget`: use only the plan's first `budget` retries.
        """
        if self.trial is None:
            return None, []
        keep = len(self.trial) if budget is None else int(np.searchsorted(self.trial, budget))
        return batched_pick(self.trial_passes[:keep], self.trial_fits[:keep], blocks, limit)

    def answer(self, winner: int | None) -> np.ndarray:
        """The final guess: the winning retry's, or BP's own if no retry won."""
        return self.guess if winner is None else self.trial_guess[winner]


def decode_with_plan(decoder: RetryDecoder, syndrome: np.ndarray, plan: RetryPlan) -> PlanRecord:
    """Run BP, and if it got stuck every usable retry of the plan, each on its own."""
    settings = decoder.settings
    guess, passes, fits, flips = decoder.decoder.decode_counting_flips(syndrome)
    record = PlanRecord(guess, passes, fits)
    if fits:
        return record
    record.candidates = candidate_faults(flips, settings.candidates)
    usable = plan.usable(len(record.candidates))
    record.trial = np.array(usable, dtype=np.int64)
    record.trial_passes = np.zeros(len(usable), dtype=np.int64)
    record.trial_fits = np.zeros(len(usable), dtype=bool)
    record.trial_guess = [None] * len(usable)
    for position, t in enumerate(usable):
        assumed = record.candidates[list(plan.ranks[t])]
        trial_guess, trial_passes, trial_fits = decoder.decoder.decode(decoder.flipped_syndrome(syndrome, assumed), settings.trial_passes)
        record.trial_passes[position] = trial_passes
        record.trial_fits[position] = trial_fits
        if trial_fits:
            trial_guess[assumed] ^= 1
            record.trial_guess[position] = trial_guess
    return record


@dataclass
class BatchResult:
    """One syndrome decoded as the hardware decodes it: BP, then batches of retries until one fits."""

    guess: np.ndarray  # the answer: BP's own guess, or a retry's with the assumed faults added back
    fits: bool  # the answer explains the whole syndrome
    bp_fits: bool  # BP solved it without retries
    passes: int  # passes of the first run
    batch_passes: list  # passes run by each batch of retries (empty if BP solved it)
    winner: int | None = None  # position of the winning retry among the usable ones
    candidates: int = 0
    accepted: bool = False  # nothing fitted, but this guess passed the weaker test `accept`


def decode_in_batches(decoder: RetryDecoder, syndrome: np.ndarray, plan: RetryPlan | None, blocks: int = 1,
                      budget: int | None = None, accept=None, accept_early: bool = False) -> BatchResult:
    """BP, and if it is stuck the plan's retries `blocks` at a time, stopping at the first batch in which one fits.

    Gives the same answer as `decode_with_plan(...)` followed by `batched(blocks, limit, budget)`, but runs only
    the retries the hardware would run, so it is the one to use inside a longer simulation. plan None: BP only.

    accept (optional): a weaker test, a function of a guess. If nothing fits, the first guess that passes it is
    returned instead (BP's own, then the retries' in the order they ran), marked `accepted`. With accept_early,
    BP's own guess is tested right after the first run and the retries are skipped if it passes.
    """
    settings = decoder.settings
    if plan is None:
        guess, passes, fits = decoder.decoder.decode(syndrome)
        return BatchResult(guess, fits, fits, passes, [], accepted=bool(not fits and accept is not None and accept(guess)))
    guess, passes, fits, flips = decoder.decoder.decode_counting_flips(syndrome)
    if fits:
        return BatchResult(guess, True, True, passes, [])
    spare = guess if accept is not None and accept(guess) else None
    if spare is not None and accept_early:
        return BatchResult(spare, False, False, passes, [], accepted=True)
    candidates = candidate_faults(flips, settings.candidates)
    usable = [t for t in plan.usable(len(candidates)) if budget is None or t < budget]
    spent: list[int] = []
    for start in range(0, len(usable), blocks):
        best, best_passes, best_guess = None, settings.trial_passes + 1, None
        for position in range(start, min(start + blocks, len(usable))):
            assumed = candidates[list(plan.ranks[usable[position]])]
            # a later retry of the batch wins only by fitting in fewer passes, so it need not run longer than that
            trial_guess, trial_passes, trial_fits = decoder.decoder.decode(
                decoder.flipped_syndrome(syndrome, assumed), min(settings.trial_passes, best_passes - 1))
            if trial_fits:
                trial_guess[assumed] ^= 1
                best, best_passes, best_guess = position, trial_passes, trial_guess
                if best_passes == 0:
                    break
            elif best is None and spare is None and accept is not None:
                trial_guess[assumed] ^= 1
                if accept(trial_guess):
                    spare = trial_guess
        if best is not None:
            spent.append(int(best_passes))
            return BatchResult(best_guess, True, False, passes, spent, best, len(candidates))
        spent.append(settings.trial_passes)
    if spare is not None:
        return BatchResult(spare, False, False, passes, spent, None, len(candidates), accepted=True)
    return BatchResult(guess, False, False, passes, spent, None, len(candidates))
