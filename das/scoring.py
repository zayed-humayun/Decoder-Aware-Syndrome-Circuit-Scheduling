"""Scoring a check circuit.

Two scores, both measured by simulation:

* **Decoder effort**: how hard the cheap message-passing decoder ("BP") has
  to work on the puzzles this circuit produces: how often it solves the
  puzzle on its own and how many passes it needs.
* **Accuracy**: how often the stored information comes out wrong when a
  trusted, slow decoder (BP followed by OSD) is used.

One simulated run ("shot") gives both: the trusted decoder runs BP first and
only falls back to the slow OSD step when BP gets stuck, so the BP part of
the run is exactly what the cheap decoder would have done.

Needs the `ldpc` package (https://github.com/quantumgizmos/ldpc).
"""
from __future__ import annotations

import math
import multiprocessing as mp
import time
from dataclasses import dataclass, field

import numpy as np
import stim

from .circuits import NoiseModel, RoundSpec, memory_circuit
from .codes import BBCode
from .puzzle import DecodingPuzzle
from .symmetry import pattern_report


# --------------------------------------------------------------------------
# decoder settings
# --------------------------------------------------------------------------
@dataclass(frozen=True)
class DecoderSettings:
    """Settings of the trusted decoder.

    The defaults follow the published simulations of Bravyi et al.
    (min-sum BP, combination-sweep OSD of order 7), with one change: BP may
    run for at most 1,000 passes instead of 10,000, which makes simulations
    several times faster.

    ms_scaling_factor = 0 selects the `ldpc` package's growing damping factor
    1 - 2^(-pass number): 1/2, 3/4, 7/8, ... Any other value is used as a
    fixed damping factor.
    """

    max_iter: int = 1000
    ms_scaling_factor: float = 0.0
    schedule: str = "parallel"
    osd_method: str = "OSD_CS"
    osd_order: int = 7


def make_decoder(puzzle_matrix, priors, settings: DecoderSettings):
    from ldpc import BpOsdDecoder  # imported here so the rest of the package works without ldpc

    return BpOsdDecoder(
        puzzle_matrix,
        error_channel=[float(x) for x in priors],
        bp_method="minimum_sum",
        ms_scaling_factor=settings.ms_scaling_factor,
        max_iter=settings.max_iter,
        schedule=settings.schedule,
        osd_method=settings.osd_method,
        osd_order=settings.osd_order,
    )


def passes_used(decoder, syndrome) -> int:
    """BP passes the `ldpc` decoder spent on the case it has just decoded.

    When no detector fired there is nothing to decode: the decoder returns at
    once and leaves its pass counter at the previous case's value. Such a case
    counts as 0 passes here.
    """
    return int(decoder.iter) if np.any(syndrome) else 0


# --------------------------------------------------------------------------
# statistics helpers
# --------------------------------------------------------------------------
def wilson_interval(failures: int, shots: int, z: float = 1.96) -> tuple[float, float]:
    """95% confidence interval (Wilson score) for a failure probability."""
    if shots == 0:
        return (0.0, 1.0)
    rate = failures / shots
    denominator = 1 + z * z / shots
    centre = (rate + z * z / (2 * shots)) / denominator
    half = z * math.sqrt(rate * (1 - rate) / shots + z * z / (4 * shots * shots)) / denominator
    return (max(0.0, centre - half), min(1.0, centre + half))


def per_round(probability: float, rounds: int) -> float:
    """Turn a failure probability over a whole experiment into a rate per round."""
    return 1.0 - (1.0 - probability) ** (1.0 / rounds)


def either_fails(p_x: float, p_z: float) -> float:
    """Probability that at least one of the two experiments (X and Z) fails."""
    return 1.0 - (1.0 - p_x) * (1.0 - p_z)


# --------------------------------------------------------------------------
# result of decoding many shots
# --------------------------------------------------------------------------
@dataclass
class DecodeStats:
    """Counts collected while decoding shots of one memory experiment."""

    max_iter: int
    shots: int = 0
    failures: int = 0  # wrong logical result after the trusted decoder (BP, then OSD if needed)
    bp_converged: int = 0  # shots that BP solved on its own
    bp_converged_wrong: int = 0  # ... of which the logical result was wrong anyway
    decode_seconds: float = 0.0
    # iteration_counts[i] = number of shots that BP solved after exactly i passes
    iteration_counts: np.ndarray = field(default=None)

    def __post_init__(self) -> None:
        if self.iteration_counts is None:
            self.iteration_counts = np.zeros(self.max_iter + 1, dtype=np.int64)

    def merge(self, other: "DecodeStats") -> None:
        if other.max_iter != self.max_iter:
            raise ValueError("cannot merge results from different decoder settings")
        self.shots += other.shots
        self.failures += other.failures
        self.bp_converged += other.bp_converged
        self.bp_converged_wrong += other.bp_converged_wrong
        self.decode_seconds += other.decode_seconds
        self.iteration_counts = self.iteration_counts + other.iteration_counts

    # ----- accuracy -----------------------------------------------------------
    @property
    def failure_rate(self) -> float:
        return self.failures / self.shots if self.shots else float("nan")

    def failure_interval(self) -> tuple[float, float]:
        return wilson_interval(self.failures, self.shots)

    # ----- decoder effort -----------------------------------------------------
    def solved_by_bp(self, within: int | None = None) -> float:
        """Share of shots BP solved on its own, optionally within a number of passes."""
        if not self.shots:
            return float("nan")
        if within is None or within >= self.max_iter:
            return self.bp_converged / self.shots
        return float(self.iteration_counts[: within + 1].sum()) / self.shots

    def mean_iterations(self, cap: int | None = None) -> float:
        """Average number of BP passes per shot when BP is stopped after `cap` passes."""
        if not self.shots:
            return float("nan")
        cap = self.max_iter if cap is None else min(cap, self.max_iter)
        passes = np.minimum(np.arange(self.max_iter + 1), cap)
        solved = float((passes * self.iteration_counts).sum())
        unsolved = self.shots - int(self.iteration_counts.sum())
        return (solved + cap * unsolved) / self.shots

    def bp_alone_failure_rate(self, within: int | None = None) -> float:
        """Failure rate if BP were the only decoder (not solved counts as a failure).

        An upper estimate when `within` is below max_iter: the few shots that BP
        solved but got logically wrong are counted even if they took longer.
        """
        if not self.shots:
            return float("nan")
        return min(1.0, 1.0 - self.solved_by_bp(within) + self.bp_converged_wrong / self.shots)

    def as_dict(self) -> dict:
        low, high = self.failure_interval()
        return {
            "shots": self.shots,
            "failures": self.failures,
            "failure_rate": self.failure_rate,
            "failure_rate_low": low,
            "failure_rate_high": high,
            "bp_converged": self.bp_converged,
            "bp_converged_wrong": self.bp_converged_wrong,
            "bp_solved": self.solved_by_bp(),
            "bp_solved_within_100": self.solved_by_bp(100),
            "bp_solved_within_30": self.solved_by_bp(30),
            "mean_iterations_cap_100": self.mean_iterations(100),
            "mean_iterations": self.mean_iterations(),
            "decode_ms_per_shot": 1000 * self.decode_seconds / self.shots if self.shots else float("nan"),
            "max_iter": self.max_iter,
        }


# --------------------------------------------------------------------------
# sampling and decoding
# --------------------------------------------------------------------------
_WORKER: dict = {}


def _init_worker(circuit_text: str, h, observables, priors, settings: DecoderSettings) -> None:
    _WORKER["circuit"] = stim.Circuit(circuit_text)
    _WORKER["h"] = h
    _WORKER["observables_t"] = observables.T.astype(np.int32).tocsr()  # faults x observables
    _WORKER["settings"] = settings
    _WORKER["decoder"] = make_decoder(h, priors, settings)


def _chunk_seed(seed: int, index: int) -> int:
    return int(np.random.SeedSequence([seed, index]).generate_state(1, dtype=np.uint64)[0] >> np.uint64(1))


def _run_chunk(task: tuple[int, int]) -> DecodeStats:
    shots, seed = task
    settings: DecoderSettings = _WORKER["settings"]
    decoder = _WORKER["decoder"]
    sampler = _WORKER["circuit"].compile_detector_sampler(seed=seed)
    detectors, observables = sampler.sample(shots, separate_observables=True)
    detectors = detectors.astype(np.uint8)

    stats = DecodeStats(settings.max_iter, shots=shots)
    estimates = np.zeros((shots, _WORKER["h"].shape[1]), dtype=np.uint8)
    converged = np.zeros(shots, dtype=bool)
    start = time.perf_counter()
    for s in range(shots):
        estimates[s] = decoder.decode(detectors[s])
        if decoder.converge:
            converged[s] = True
            stats.iteration_counts[min(passes_used(decoder, detectors[s]), settings.max_iter)] += 1
    stats.decode_seconds = time.perf_counter() - start

    predicted = (estimates @ _WORKER["observables_t"]) % 2
    wrong = np.any(predicted.astype(bool) != observables, axis=1)
    stats.failures = int(wrong.sum())
    stats.bp_converged = int(converged.sum())
    stats.bp_converged_wrong = int((wrong & converged).sum())
    return stats


def run_decoding(
    circuit: stim.Circuit,
    puzzle: DecodingPuzzle,
    settings: DecoderSettings = DecoderSettings(),
    *,
    shots: int,
    max_failures: int | None = None,
    workers: int = 1,
    seed: int = 0,
    chunk_shots: int = 250,
) -> DecodeStats:
    """Simulate a memory experiment and decode every shot.

    Runs up to `shots` shots in chunks. With `max_failures`, stops after the
    first chunk at which that many failures have been seen (saves time when
    failures are common). The result does not depend on the number of
    workers: chunk number i always uses the same random seed, and chunks are
    counted in order.
    """
    sizes = [chunk_shots] * (shots // chunk_shots) + ([shots % chunk_shots] if shots % chunk_shots else [])
    tasks = [(size, _chunk_seed(seed, index)) for index, size in enumerate(sizes)]
    init_args = (str(circuit), puzzle.check_matrix().tocsr(), puzzle.observable_matrix().tocsr(), puzzle.priors(), settings)
    total = DecodeStats(settings.max_iter)

    def enough() -> bool:
        return max_failures is not None and total.failures >= max_failures

    if workers <= 1 or len(tasks) <= 1:
        _init_worker(*init_args)
        for task in tasks:
            total.merge(_run_chunk(task))
            if enough():
                break
        return total

    with mp.get_context().Pool(workers, initializer=_init_worker, initargs=init_args) as pool:
        # Hand out tasks a few at a time so that stopping early wastes little work.
        index = 0
        pending: list = []
        while (index < len(tasks) or pending) and not enough():
            while index < len(tasks) and len(pending) < 2 * workers:
                pending.append(pool.apply_async(_run_chunk, (tasks[index],)))
                index += 1
            total.merge(pending.pop(0).get())
        pool.terminate()
    return total


# --------------------------------------------------------------------------
# the full score of one check circuit
# --------------------------------------------------------------------------
@dataclass
class BasisScore:
    basis: str
    structure: dict  # size and pattern of the decoding puzzle
    decoding: DecodeStats


@dataclass
class CircuitScore:
    code: str
    circuit: str
    rounds: int
    steps_per_round: int
    noise: NoiseModel
    bases: dict[str, BasisScore]

    # ----- decoder effort -----------------------------------------------------
    def _mean(self, getter) -> float:
        return float(np.mean([getter(b) for b in self.bases.values()]))

    def cost(self) -> dict:
        """Decoder effort, averaged over the experiments (X and Z)."""
        return {
            "faults": self._mean(lambda b: b.structure["faults"]),
            "connections": self._mean(lambda b: b.structure["edges"]),
            "connections_to_store": self._mean(lambda b: b.structure["edges_to_store"]),
            "pattern_kept": self._mean(lambda b: b.structure["pattern_kept"]),
            "largest_row": max(b.structure["max_row_weight"] for b in self.bases.values()),
            "bp_solved_within_100": self._mean(lambda b: b.decoding.solved_by_bp(100)),
            "bp_solved_within_30": self._mean(lambda b: b.decoding.solved_by_bp(30)),
            "mean_iterations_cap_100": self._mean(lambda b: b.decoding.mean_iterations(100)),
        }

    # ----- accuracy -----------------------------------------------------------
    def accuracy(self) -> dict:
        """Logical failure rate per round with the trusted decoder.

        With both experiments present, a run counts as failed if either the X
        or the Z experiment fails, which is how Bravyi et al. count. The
        interval combines the two 95% intervals end to end, so it is slightly
        wider than a true 95% interval.
        """
        rates, lows, highs = [], [], []
        for b in self.bases.values():
            low, high = b.decoding.failure_interval()
            rates.append(b.decoding.failure_rate)
            lows.append(low)
            highs.append(high)
        if len(rates) == 2:
            rate, low, high = either_fails(*rates), either_fails(*lows), either_fails(*highs)
        else:
            rate, low, high = rates[0], lows[0], highs[0]
        return {
            "failure_per_round": per_round(rate, self.rounds),
            "failure_per_round_low": per_round(low, self.rounds),
            "failure_per_round_high": per_round(high, self.rounds),
            "failure_per_experiment": rate,
            "shots": sum(b.decoding.shots for b in self.bases.values()),
            "failures": sum(b.decoding.failures for b in self.bases.values()),
            "bases": "+".join(self.bases),
        }

    def as_dict(self) -> dict:
        return {
            "code": self.code,
            "circuit": self.circuit,
            "rounds": self.rounds,
            "steps_per_round": self.steps_per_round,
            "noise": {"p_cnot": self.noise.p_cnot, "p_idle": self.noise.p_idle, "p_prep": self.noise.p_prep, "p_meas": self.noise.p_meas},
            "cost": self.cost(),
            "accuracy": self.accuracy(),
            "per_basis": {
                name: {"structure": {k: v for k, v in b.structure.items() if k != "col_weight_histogram"}, "decoding": b.decoding.as_dict()}
                for name, b in self.bases.items()
            },
        }


def score_circuit(
    code: BBCode,
    spec: RoundSpec,
    rounds: int,
    noise: NoiseModel,
    *,
    shots: int,
    max_failures: int | None = None,
    settings: DecoderSettings = DecoderSettings(),
    bases: tuple[str, ...] = ("X", "Z"),
    workers: int = 1,
    seed: int = 0,
    label: str | None = None,
) -> CircuitScore:
    """Score one check circuit: decoder effort and accuracy.

    `shots` and `max_failures` apply to each experiment (X and Z) separately.
    """
    scored: dict[str, BasisScore] = {}
    for number, basis in enumerate(bases):
        circuit = memory_circuit(code, spec, rounds, noise, basis)
        puzzle = DecodingPuzzle.from_circuit(circuit, code)
        structure = puzzle.stats()
        structure.update(pattern_report(puzzle.detector_supports(), code, puzzle.layers))
        decoding = run_decoding(
            circuit, puzzle, settings, shots=shots, max_failures=max_failures, workers=workers, seed=seed * 2 + number
        )
        scored[basis] = BasisScore(basis, structure, decoding)
    return CircuitScore(code.name, label or spec.name, rounds, spec.depth, noise, scored)
