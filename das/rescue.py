"""Rescue: an answer for the runs that no retry solves (the rescue study).

When BP is stuck and no retry of the table fits either, the decoder of the retry study gives up. But every failed run
ends with a guess that explains almost all detectors. The rescue stage uses those guesses. It is "Rescue A:
residual decoding" of the BP-SF Rescue project (github.com/zayed-humayun/bpsf-rescue), rebuilt here on the
project's whole-number decoder:

1. Take the guess g of a failed run (for a retry: its guess with the assumed faults added back, so that it is
   a guess for the original puzzle).
2. Work out which detectors g leaves unexplained (the "leftover"), and run the same BP on just those.
3. If that run fits, g plus its answer explains the original puzzle exactly. If it does not, add its guess to g
   and try again, for at most `rounds` runs in a row (a "chain").
4. Do this for every failed run, and choose among the answers by one of three rules:
   "first"    stop at the first answer that turns up;
   "round"    let every chain finish its current leftover run, and stop after the first round that gives an
              answer; the most likely answer of that round wins (the "stage" rule of BP-SF Rescue);
   "thorough" run every chain to its end; the most likely answer of all wins (BP-SF Rescue's headline rule).
   "Most likely" is the lowest summed starting confidence of the answer's faults, the measure the retry decoder
   already uses for its own "likely" rule.

Only BP is used, so the stage fits the chip decoder: a chain is one more retry whose starting puzzle is a
leftover instead of the original puzzle with a few faults assumed.
"""
from __future__ import annotations

from dataclasses import dataclass, field

import numpy as np

from .retry import RetryDecoder, RetryPlan, candidate_faults


@dataclass(frozen=True)
class RescueSettings:
    passes: int = 100  # limit of each leftover run
    rounds: int = 3  # leftover runs in a row, at most


@dataclass
class Chain:
    """What became of one failed run's guess."""

    source: int  # -1: the first run; otherwise the number of the retry in the table
    left: int  # detectors the failed run's guess left unexplained
    passes: list[int] = field(default_factory=list)  # passes of each leftover run
    answer: np.ndarray | None = None  # fits the original puzzle, or None
    cost: int = 0  # of an answer: summed starting confidence of its faults (lower = more likely)

    @property
    def fits(self) -> bool:
        return self.answer is not None

    @property
    def weight(self) -> int:
        return int(self.answer.sum())


class Rescuer:
    """The rescue stage on one decoding puzzle."""

    def __init__(self, retry: RetryDecoder, settings: RescueSettings = RescueSettings()):
        self.retry = retry
        self.settings = settings
        self.rows = retry.columns.tocsr().astype(np.int32)  # detectors by faults

    def leftover(self, syndrome: np.ndarray, guess: np.ndarray) -> np.ndarray:
        """The detectors a guess does not explain."""
        return (np.asarray(syndrome, dtype=np.uint8) & 1) ^ ((self.rows @ guess.astype(np.int32)) & 1).astype(np.uint8)

    def chain(self, syndrome: np.ndarray, guess: np.ndarray, source: int = -1) -> Chain:
        """Decode what a failed run's guess leaves unexplained, again and again, until a run fits or the rounds are used up."""
        guess = guess.astype(np.uint8).copy()
        left = self.leftover(syndrome, guess)
        out = Chain(source, int(left.sum()))
        seen = set()
        for _ in range(self.settings.rounds):
            key = left.tobytes()
            if key in seen:  # the same leftover again: more rounds cannot help
                break
            seen.add(key)
            extra, used, fits = self.retry.decoder.decode(left, self.settings.passes)
            out.passes.append(int(used))
            guess ^= extra.astype(np.uint8)
            if fits:
                out.answer = guess
                out.cost = int(self.retry.confidences[guess.astype(bool)].sum())
                break
            left = self.leftover(syndrome, guess)
        return out

    def failed_guesses(self, syndrome: np.ndarray, plan: RetryPlan) -> list[tuple[int, np.ndarray]] | None:
        """(source, guess for the original puzzle) of the first run and of every usable retry of the table.

        None if the run is not an unsolved one (the first run or one of the retries fits)."""
        settings = self.retry.settings
        guess, _, fits, flips = self.retry.decoder.decode_counting_flips(syndrome)
        if fits:
            return None
        out = [(-1, guess.astype(np.uint8))]
        candidates = candidate_faults(flips, settings.candidates)
        for number in plan.usable(len(candidates)):
            assumed = candidates[list(plan.ranks[number])]
            trial, _, trial_fits = self.retry.decoder.decode(self.retry.flipped_syndrome(syndrome, assumed), settings.trial_passes)
            if trial_fits:
                return None
            trial = trial.astype(np.uint8).copy()
            trial[assumed] ^= 1
            out.append((number, trial))
        return out

    def chains(self, syndrome: np.ndarray, plan: RetryPlan) -> list[Chain] | None:
        """One chain per failed run of an unsolved run (None if the run is solved without rescue)."""
        guesses = self.failed_guesses(syndrome, plan)
        if guesses is None:
            return None
        return [self.chain(syndrome, guess, source) for source, guess in guesses]


def thorough(chains: list[Chain]) -> Chain | None:
    """Wait for every chain; the most likely answer wins (the earliest failed run if several tie)."""
    fitting = [chain for chain in chains if chain.fits]
    return min(fitting, key=lambda chain: chain.cost) if fitting else None  # min keeps the first of equals


def by_round(chains: list[Chain]) -> Chain | None:
    """Every chain runs its first leftover run; if some fit, the most likely of those wins. If none does, the same
    for the second run of every chain, and so on (the earliest failed run if several tie)."""
    for number in range(max((len(chain.passes) for chain in chains), default=0)):
        fitting = [chain for chain in chains if chain.fits and len(chain.passes) == number + 1]
        if fitting:
            return min(fitting, key=lambda chain: chain.cost)
    return None


def first(chains: list[Chain], blocks: int = 1) -> Chain | None:
    """Stop at the first answer, the way the chip would run the chains: round by round, `blocks` chains side by side.

    In a batch the chain that fits after the fewest passes wins (the lowest numbered one if several fit at the same pass)."""
    rounds = max((len(chain.passes) for chain in chains), default=0)
    for number in range(rounds):
        alive = [chain for chain in chains if len(chain.passes) > number]
        for start in range(0, len(alive), blocks):
            fitting = [chain for chain in alive[start:start + blocks] if chain.fits and len(chain.passes) == number + 1]
            if fitting:
                return min(fitting, key=lambda chain: chain.passes[number])
    return None


# --- the rescue stage as the chip runs it (the reference for riscv/minsum_rescue.c) -------------------

@dataclass(frozen=True)
class RescuePolicy:
    """When the chip decoder runs rescue stages.

    stages: an early stage after the first run and this many batches of retries have failed, for each number given.
        An early stage tries every kept guess that no earlier stage has tried, with the `early` settings.
    final: the stage after the whole table has failed; it tries every kept guess (None: no such stage)."""

    stages: tuple = ()
    early: RescueSettings = RescueSettings(passes=30, rounds=2)
    final: RescueSettings | None = RescueSettings()


AT_THE_END = RescuePolicy()
EARLY = RescuePolicy(stages=(0, 1, 2, 3), final=None)
BOTH = RescuePolicy(stages=(0, 1, 2, 3))


@dataclass
class ChipRun:
    """One syndrome decoded as the chip decodes it: BP, batches of retries, and rescue stages where the policy has them."""

    guess: np.ndarray  # the answer (BP's own guess if nothing fits)
    fits: bool
    bp_fits: bool
    passes: int  # of the first run
    candidates: int = 0
    batch_passes: list = field(default_factory=list)  # passes of each batch of retries that ran
    retries: int = 0  # retries started
    winner: int = -1  # number in the table of the retry that fits, or -1
    kept: int = 0  # guesses kept for rescue: the first run's, and one per retry of every batch without an answer
    stage: int = -1  # the rescue stage that gave the answer (early stages count from 0, the final one comes last), or -1
    chain: int = -1  # the kept guess whose chain gave it: 0 = the first run's, k = the k-th retry's
    round: int = 0  # in which of its leftover runs (1, 2, ...)
    lone_batches: int = 0  # leftover runs of the first run's guess on its own, in the first run's lanes
    lone_passes: int = 0
    wide_batches: int = 0  # batches of chains side by side
    wide_passes: int = 0

    @property
    def rescue_batches(self) -> int:
        return self.lone_batches + self.wide_batches

    @property
    def rescue_passes(self) -> int:
        return self.lone_passes + self.wide_passes


def decode_as_chip(retry: RetryDecoder, syndrome: np.ndarray, plan: RetryPlan, blocks: int, policy: RescuePolicy = AT_THE_END,
                   cache: dict | None = None) -> ChipRun:
    """BP, the plan's retries `blocks` at a time, and the policy's rescue stages, in the order the chip runs them.

    A rescue stage runs its chains round by round, `blocks` side by side; a batch stops at the first pass at which one of
    its chains fits, and that chain's answer is the decoder's (the lowest numbered chain if several fit at that pass).
    cache: pass the same dict to decode the same syndrome again (another batch width or policy) without repeating BP runs.
    """
    settings = retry.settings
    cache = {} if cache is None else cache
    if "first" not in cache:
        cache["first"] = retry.decoder.decode_counting_flips(syndrome)
    guess, passes, fits, flips = cache["first"]
    out = ChipRun(guess, bool(fits), bool(fits), int(passes))
    if fits:
        return out
    candidates = candidate_faults(flips, settings.candidates)
    usable = plan.usable(len(candidates))
    out.candidates = len(candidates)
    held = [guess.astype(np.uint8)]  # the kept guesses, each one a guess for the original puzzle
    batches = -(-len(usable) // blocks)

    def trial(position: int) -> tuple:
        key = ("trial", usable[position])
        if key not in cache:
            assumed = candidates[list(plan.ranks[usable[position]])]
            found, used, found_fits = retry.decoder.decode(retry.flipped_syndrome(syndrome, assumed), settings.trial_passes)
            found = found.astype(np.uint8).copy()
            found[assumed] ^= 1
            cache[key] = (found, int(used), bool(found_fits))
        return cache[key]

    def retries(first: int, last: int) -> bool:
        for batch in range(first, last):
            mine = [trial(position) for position in range(batch * blocks, min((batch + 1) * blocks, len(usable)))]
            out.retries += len(mine)
            fitting = [at for at, (_, _, trial_fits) in enumerate(mine) if trial_fits]
            if fitting:
                best = min(fitting, key=lambda at: mine[at][1])  # the lowest numbered of equals
                out.batch_passes.append(mine[best][1])
                out.guess, out.fits, out.winner = mine[best][0], True, usable[batch * blocks + best]
                return True
            out.batch_passes.append(settings.trial_passes)
            held.extend(found for found, _, _ in mine)
        return False

    def stage(number: int, numbers: list, how: RescueSettings) -> bool:
        rescuer = Rescuer(retry, how)
        chains = []
        for c in numbers:
            key = ("chain", c, how.passes, how.rounds)
            if key not in cache:
                cache[key] = rescuer.chain(syndrome, held[c], c)
            chains.append(cache[key])
        widened = False  # the first run's guess has shared a batch with others: from then on it runs in the wide lanes
        for at in range(how.rounds):
            alive = [chain for chain in chains if len(chain.passes) > at]
            for start in range(0, len(alive), blocks):
                batch = alive[start:start + blocks]
                lone = len(batch) == 1 and batch[0].source == 0 and not widened
                widened |= not lone and batch[0].source == 0
                fitting = [chain for chain in batch if chain.fits and len(chain.passes) == at + 1]
                spent = min(chain.passes[at] for chain in fitting) if fitting else how.passes
                if lone:
                    out.lone_batches, out.lone_passes = out.lone_batches + 1, out.lone_passes + spent
                else:
                    out.wide_batches, out.wide_passes = out.wide_batches + 1, out.wide_passes + spent
                if fitting:
                    best = min(fitting, key=lambda chain: chain.passes[at])
                    out.guess, out.fits, out.stage, out.chain, out.round = best.answer, True, number, best.source, at + 1
                    return True
        return False

    def stages() -> None:
        done, tried = 0, 0  # batches of retries run, guesses a rescue stage has tried
        for number, after in enumerate(policy.stages):
            after = min(after, batches)
            if retries(done, after):
                return
            done = after
            mine = list(range(tried, min(1 + after * blocks, len(held))))
            tried = 1 + after * blocks
            if mine and stage(number, mine, policy.early):
                return
        if retries(done, batches):
            return
        if policy.final is not None:
            stage(len(policy.stages), list(range(len(held))), policy.final)

    stages()
    out.kept = len(held)
    return out
