"""Decoding a long experiment a few rounds at a time ("sliding window").

A real decoder cannot wait for the whole experiment: it looks at a window of
W rounds of detectors, decides which faults happened, keeps only the decisions
about the oldest round (they are final), moves on by one round and repeats.
A small window is cheap but sees less of the future, so its decisions are
worse.

The adaptive scheme follows the idea of ADaPT (Oberoi, Viszlai, Chong, arXiv
2605.01149): decode with a small window first, and only when that attempt
cannot be trusted decode the same place again with a bigger window. This is my
own implementation with a simpler trust signal than the paper's: the small
window is trusted when BP solved it by itself within a set number of passes
(the paper uses a measure built from the decoder's soft output).

`WindowPlan` decodes a window with the trusted decoder (BP, then the slow
clean-up step when BP is stuck). `RetryWindowPlan` is the version the RISC-V
decoder can run from end to end: the whole-number BP of the RISC-V decoder study and, when it
is stuck, the retries of the retry study. Nothing else: no clean-up step anywhere.
"""
from __future__ import annotations

import hashlib
from dataclasses import dataclass

import numpy as np
import scipy.sparse as sp

from .minsum import quantize_priors
from .puzzle import DecodingPuzzle
from .retry import RetryDecoder, RetryPlan, RetrySettings, decode_in_batches
from .scoring import DecoderSettings, make_decoder, passes_used

PASS_CAP = 100  # passes are counted up to this limit, as everywhere in the project


@dataclass(frozen=True)
class WindowPolicy:
    name: str
    size: int  # rounds of detectors in the window tried first
    bigger: int | None = None  # window used instead when the first attempt is not trusted
    trust_passes: int = PASS_CAP  # the first attempt is trusted if BP alone solved it within this many passes
    # When BP is stuck but its own guess already explains the window's oldest round, take that guess instead of the
    # clean-up step's (see RetryRule; off in the window study).
    oldest: bool = False


class _Window:
    """One position of the window: its part of the puzzle and its decoder."""

    def __init__(self, plan: "WindowPlan", start: int, size: int):
        per, layers = plan.per_layer, plan.layers
        end = min(layers, start + size)
        self.final = start + size >= layers
        self.rows = slice(start * per, end * per)
        self.cols = np.flatnonzero((plan.first_layer >= start) & (plan.first_layer < start + size))
        self.matrix = plan.matrix[self.rows][:, self.cols].tocsr()
        self.connections = int(self.matrix.nnz)
        keep = np.arange(len(self.cols)) if self.final else np.flatnonzero(plan.first_layer[self.cols] == start)
        self.keep = keep  # the decisions that become final here
        kept = self.cols[keep]
        self.flips = plan.matrix[:, kept].tocsr().astype(np.int32)  # effect of the final decisions on all detectors
        self.observables = plan.observables[:, kept].tocsr().astype(np.int32)
        self.decoder = plan.decoder_for(self.matrix, plan.priors[self.cols])


class WindowPlan:
    """A decoding puzzle cut into windows."""

    def __init__(self, puzzle: DecodingPuzzle, settings: DecoderSettings = DecoderSettings(max_iter=PASS_CAP)):
        self.settings = settings
        self.per_layer, self.layers = puzzle.checks_per_layer, puzzle.layers
        matrix = puzzle.check_matrix().tocsc()
        matrix.sort_indices()
        weights = np.diff(matrix.indptr)
        if np.any(weights == 0):
            raise ValueError("a fault sets off no detector")
        first = matrix.indices[matrix.indptr[:-1]] // self.per_layer
        last = matrix.indices[matrix.indptr[1:] - 1] // self.per_layer
        if np.any(last - first > 1):
            raise ValueError("a fault spans more than two rounds of detectors")
        self.first_layer = first
        self.matrix = matrix.tocsr()
        self.observables = puzzle.observable_matrix().tocsc()
        self.priors = puzzle.priors()
        self.n_observables = self.observables.shape[0]
        self._windows: dict[tuple[int, int], _Window] = {}
        self._decoders: dict[bytes, object] = {}
        self._heads: dict[tuple[int, int, int], sp.csr_matrix] = {}

    def explains_oldest(self, window: _Window, start: int, left: np.ndarray, extra_rounds: int = 0):
        """A test for a guess: do its final decisions explain every detector of the window's oldest round?

        Only faults of the oldest round and of the round before (already final) touch those detectors, so a
        guess that passes leaves no detector behind when the window moves on, even if it does not fit further on.
        In the decoder this is the usual test "does the guess fit", restricted to the rows of the oldest round.
        Windowed decoders in the literature call this accepting on the core (Wang, Zhao, Li and Mueller,
        arXiv 2610.13879).

        extra_rounds: the guess must also explain the detectors of that many rounds after the oldest one, the
        "acceptance margin" of Sodhani and Parhi (arXiv 2611.34481). Those detectors are also touched by faults
        that are not final yet, so the whole guess is tested; what becomes final is the same.
        """
        key = (start, window.matrix.shape[0], extra_rounds)
        if extra_rounds:
            rows = min((1 + extra_rounds) * self.per_layer, window.matrix.shape[0])
            if key not in self._heads:
                self._heads[key] = window.matrix[:rows].tocsr().astype(np.int32)
            wide, wide_target = self._heads[key], left[window.rows][:rows]
            return lambda guess: bool(np.array_equal((wide @ guess.astype(np.int32)) & 1, wide_target))
        if key not in self._heads:
            self._heads[key] = window.matrix[:self.per_layer][:, window.keep].tocsr().astype(np.int32)
        head, keep, target = self._heads[key], window.keep, left[window.rows][:self.per_layer]
        return lambda guess: bool(np.array_equal((head @ guess[keep].astype(np.int32)) & 1, target))

    def decoder_for(self, matrix: sp.csr_matrix, priors: np.ndarray):
        """A decoder for this part of the puzzle, shared by every window with exactly the same part.

        Away from the start and the end of the experiment all windows of one
        size are the same puzzle, so one decoder serves them all. Sharing
        changes no answer (a decoder keeps nothing from one case to the next)
        and saves most of the memory.
        """
        matrix.sort_indices()
        digest = hashlib.sha256()
        digest.update(np.asarray(matrix.shape, dtype=np.int64).tobytes())
        digest.update(matrix.indptr.astype(np.int64).tobytes())
        digest.update(matrix.indices.astype(np.int64).tobytes())
        digest.update(np.ascontiguousarray(priors, dtype=np.float64).tobytes())
        key = digest.digest()
        if key not in self._decoders:
            self._decoders[key] = make_decoder(matrix, priors, self.settings)
        return self._decoders[key]

    def window(self, start: int, size: int) -> _Window:
        key = (start, min(size, self.layers - start))
        if key not in self._windows:
            self._windows[key] = _Window(self, start, size)
        return self._windows[key]

    def decode(self, syndrome: np.ndarray, policy: WindowPolicy, counts: dict | None = None) -> np.ndarray:
        """Slide the window over one run. Returns the predicted flips of the logical observables.

        counts (optional) collects: windows, bigger (second attempts), passes,
        work (connections x passes), cleanup (windows where BP was stuck and
        the slow clean-up step ran).
        """
        left = np.array(syndrome, dtype=np.uint8) & 1  # detectors not yet explained by final decisions
        predicted = np.zeros(self.n_observables, dtype=np.uint8)
        start = 0
        while True:
            window = self.window(start, policy.size)
            guess, passes, solved = self._attempt(window, left, counts)
            if policy.bigger and not window.final and not (solved and passes <= policy.trust_passes):
                window = self.window(start, policy.bigger)
                if counts is not None:
                    counts["bigger"] += 1
                guess, passes, solved = self._attempt(window, left, counts)
            if policy.oldest and not solved and not window.final:
                own = np.asarray(window.decoder.bp_decoding)  # BP's guess, before the clean-up step replaced it
                if self.explains_oldest(window, start, left)(own):
                    guess = own
                    if counts is not None and "oldest_only" in counts:
                        counts["oldest_only"] += 1
            final = guess[window.keep].astype(np.int32)
            left ^= ((window.flips @ final) & 1).astype(np.uint8)
            predicted ^= ((window.observables @ final) & 1).astype(np.uint8)
            if window.final:
                return predicted
            start += 1

    @staticmethod
    def _attempt(window: _Window, left: np.ndarray, counts: dict | None):
        decoder = window.decoder
        part = left[window.rows]
        guess = np.asarray(decoder.decode(part))
        solved = bool(decoder.converge)
        passes = min(passes_used(decoder, part), PASS_CAP) if solved else PASS_CAP
        if counts is not None:
            counts["windows"] += 1
            counts["passes"] += passes
            counts["work"] += passes * window.connections
            counts["cleanup"] += not solved
        return guess, passes, solved


# --- windows the hardware can decode alone: whole-number BP and retries, no clean-up step ---------------

@dataclass(frozen=True)
class RetryRule:
    """What a window does when BP is stuck: nothing, or retries from a fixed table, `blocks` at a time.

    oldest: what to do with a guess that does not fit the whole window but whose final decisions explain the
    oldest round, the only round that is never looked at again. "never": it is no better than any other guess
    that does not fit. "last": if no retry fits, such a guess is taken (BP's own, else a retry's). "first": BP's
    own guess is taken at once if it is such a guess, and the retries are skipped.
    extra_rounds: such a guess must also explain that many rounds after the oldest one.
    """

    name: str
    plan: RetryPlan | None = None  # None: BP only
    blocks: int = 1  # retries side by side in the registers
    budget: int | None = None  # use only the table's first `budget` retries (one batch: budget = blocks)
    oldest: str = "never"
    extra_rounds: int = 0


BP_ONLY = RetryRule("BP only")
RETRY_COUNT_KEYS = ("windows", "bigger", "passes", "work", "stuck", "retried", "retried_work", "batches", "batches_work",
                    "batch_passes", "batch_work", "rescued", "oldest_only", "gave_up", "unexplained")


@dataclass(frozen=True)
class RetryWindowPolicy:
    """A window size, an optional bigger window for a second try, and the retries used in each.

    A fixed window (bigger None) decodes with `rule`. With a bigger window, the small window is decoded with
    `small_rule` first (BP only unless stated), and where that does not fit, the bigger window with `rule`.
    """

    name: str
    size: int
    rule: RetryRule = BP_ONLY
    bigger: int | None = None
    small_rule: RetryRule = BP_ONLY


class RetryWindowPlan(WindowPlan):
    """A decoding puzzle cut into windows that are decoded with whole-number BP and retries."""

    def __init__(self, puzzle: DecodingPuzzle, settings: RetrySettings = RetrySettings(), scale: int = 8):
        self.retry_settings, self.scale = settings, scale
        super().__init__(puzzle, DecoderSettings(max_iter=settings.first_passes))

    def decoder_for(self, matrix: sp.csr_matrix, priors: np.ndarray):
        matrix.sort_indices()
        digest = hashlib.sha256()
        digest.update(np.asarray(matrix.shape, dtype=np.int64).tobytes())
        digest.update(matrix.indptr.astype(np.int64).tobytes())
        digest.update(matrix.indices.astype(np.int64).tobytes())
        confidences = quantize_priors(priors, self.scale)
        digest.update(np.ascontiguousarray(confidences, dtype=np.int64).tobytes())
        key = digest.digest()
        if key not in self._decoders:
            self._decoders[key] = RetryDecoder(matrix, confidences, self.retry_settings)
        return self._decoders[key]

    def decode(self, syndrome: np.ndarray, policy: RetryWindowPolicy, counts: dict | None = None) -> np.ndarray:
        """Slide the window over one run. Returns the predicted flips of the logical observables.

        counts (optional) collects, over all window decodings: windows, bigger (second attempts), passes and
        work (connections x passes) of the first runs, stuck (BP did not solve it), retried (retries were run)
        and retried_work (the connections of those windows), batches and batches_work (connections x batches),
        batch_passes and batch_work (connections x passes) of the retries, rescued (a retry fitted), oldest_only
        (decisions made final from a guess that explains the oldest round but not the whole window), gave_up
        (decisions made final from a guess that does not fit and was not accepted as explaining the oldest
        round) and unexplained (detectors no final decision explains, at the end of the run).
        """
        left = np.array(syndrome, dtype=np.uint8) & 1
        predicted = np.zeros(self.n_observables, dtype=np.uint8)
        start = 0
        while True:
            window = self.window(start, policy.size)
            if policy.bigger and not window.final:
                result = self._retry_attempt(window, start, left, policy.small_rule, counts, False)
                if not result.fits:
                    window = self.window(start, policy.bigger)
                    if counts is not None:
                        counts["bigger"] += 1
                    result = self._retry_attempt(window, start, left, policy.rule, counts, True)
            else:
                result = self._retry_attempt(window, start, left, policy.rule, counts, True)
            if counts is not None:
                counts["oldest_only"] += result.accepted
                counts["gave_up"] += not (result.fits or result.accepted)
            final = result.guess[window.keep].astype(np.int32)
            left ^= ((window.flips @ final) & 1).astype(np.uint8)
            predicted ^= ((window.observables @ final) & 1).astype(np.uint8)
            if window.final:
                if counts is not None:
                    counts["unexplained"] += int(left.sum())
                return predicted
            start += 1

    def _retry_attempt(self, window: _Window, start: int, left: np.ndarray, rule: RetryRule, counts: dict | None, last: bool):
        """Decode one window. last: its decisions become final whatever happens (no bigger window follows)."""
        accept = None
        if last and rule.oldest != "never" and not window.final:
            accept = self.explains_oldest(window, start, left, rule.extra_rounds)
        result = decode_in_batches(window.decoder, left[window.rows], rule.plan, rule.blocks, rule.budget,
                                   accept, rule.oldest == "first")
        if counts is not None:
            counts["windows"] += 1
            counts["passes"] += result.passes
            counts["work"] += result.passes * window.connections
            counts["stuck"] += not result.bp_fits
            counts["retried"] += bool(result.batch_passes)
            counts["retried_work"] += window.connections * bool(result.batch_passes)
            counts["batches"] += len(result.batch_passes)
            counts["batches_work"] += len(result.batch_passes) * window.connections
            counts["batch_passes"] += sum(result.batch_passes)
            counts["batch_work"] += sum(result.batch_passes) * window.connections
            counts["rescued"] += result.winner is not None
        return result
