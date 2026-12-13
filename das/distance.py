"""How few faults can fool a check circuit ("circuit distance").

A set of faults fools the circuit when it sets off no detector at all but
still changes the stored information. The smallest number of faults that can
do this is the circuit distance: the larger it is, the faster the failure
rate drops as the hardware gets better. Two circuits can have the same
accuracy at today's error rates and still differ here.

Finding the exact minimum is too hard, so this searches for small fooling
sets and reports the smallest one found. The result is therefore an UPPER
BOUND: the true distance cannot be larger, but it could be smaller.

Method (the one used by Bravyi et al., arXiv:2308.07915, Section 6): pick a
random combination of the logical observables, then ask the BP+OSD decoder
for a likely set of faults that flips that combination and no detector.
Repeat many times and keep the smallest set.

Needs the `ldpc` package.
"""
from __future__ import annotations

import collections
import multiprocessing as mp

import numpy as np
import scipy.sparse as sp

from .puzzle import DecodingPuzzle

_STATE: dict = {}


def _init(h, observables, error_rate: float, max_iter: int, osd_order: int, jitter: float) -> None:
    _STATE.update(h=h, observables=observables, error_rate=error_rate, max_iter=max_iter, osd_order=osd_order, jitter=jitter)


def _one_trial(seed: int) -> int:
    from ldpc import BpOsdDecoder

    h, observables = _STATE["h"], _STATE["observables"]
    rng = np.random.default_rng(seed)
    k = observables.shape[0]
    while True:
        combination = rng.integers(0, 2, size=k)
        if combination.any():
            break
    row = sp.csr_matrix((combination @ observables.toarray()) % 2, dtype=np.uint8)
    if row.nnz == 0:
        return -1
    stacked = sp.vstack([h, row]).tocsr()
    # Give every fault a slightly different made-up probability, different in every
    # trial, so that repeated trials explore different fault sets.
    jitter = _STATE["jitter"]
    channel = _STATE["error_rate"] * rng.uniform(1.0 - jitter, 1.0 + jitter, size=stacked.shape[1])
    decoder = BpOsdDecoder(
        stacked, error_channel=[float(x) for x in channel], bp_method="minimum_sum", ms_scaling_factor=0.0,
        max_iter=_STATE["max_iter"], schedule="parallel", osd_method="OSD_CS", osd_order=_STATE["osd_order"],
    )
    syndrome = np.zeros(stacked.shape[0], dtype=np.uint8)
    syndrome[-1] = 1
    estimate = decoder.decode(syndrome)
    if np.any((stacked @ estimate) % 2 != syndrome):
        return -1  # the decoder did not return a fooling set
    return int(estimate.sum())


def circuit_distance_bound(
    puzzle: DecodingPuzzle,
    *,
    trials: int = 200,
    workers: int = 1,
    seed: int = 0,
    error_rate: float = 0.01,
    max_iter: int = 100,
    osd_order: int = 10,
    jitter: float = 0.9,
) -> dict:
    """Search for small fault sets that fool the circuit.

    Returns {"bound": smallest size found, "found": {size: how many trials found it}, "trials": ...}.

    The search is random, and small sets are rare finds: for the published
    circuit of the 144-qubit code, 6,000 trials on a 4-round experiment found
    the size reported in the paper (10) only twice. Use a short experiment
    (about 4 rounds) and thousands of trials for large codes, and compare
    circuits only when they were searched equally hard.
    """
    h = puzzle.check_matrix().astype(np.uint8).tocsr()
    observables = puzzle.observable_matrix().astype(np.uint8).tocsr()
    args = (h, observables, error_rate, max_iter, osd_order, jitter)
    seeds = [int(s) for s in np.random.SeedSequence(seed).generate_state(trials)]
    if workers <= 1:
        _init(*args)
        weights = [_one_trial(s) for s in seeds]
    else:
        with mp.get_context().Pool(workers, initializer=_init, initargs=args) as pool:
            weights = pool.map(_one_trial, seeds, chunksize=max(1, trials // (4 * workers)))
    found = collections.Counter(w for w in weights if w > 0)
    return {
        "bound": min(found) if found else None,
        "found": dict(sorted(found.items())),
        "trials": trials,
        "failed_trials": sum(1 for w in weights if w <= 0),
    }
