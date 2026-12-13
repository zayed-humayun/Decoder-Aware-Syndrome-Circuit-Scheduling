"""Tests for Phase 10, part 2: the time model of a decoder whose rescue stage starts early (hand counts)."""
import os
import sys

import numpy as np

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "scripts"))

import phase10_early as early  # noqa: E402
from phase9_link import UNUSABLE  # noqa: E402

NOT_RUN, NO_CHAIN = early.NOT_RUN, early.NO_CHAIN
PRICE = {"first_setup": 1, "first_guess": 2, "first_check": 10, "first_fault": 5, "rank": 3, "spread": 4,
         "batch_setup": 7, "batch_check": 20, "batch_fault": 11, "finish": 6}
CLOCK = 0.001  # so that a cycle is a microsecond
BLOCKS = 2
STUCK = 1 + 2 + 101 * 10 + 100 * 5 + 3 + 4  # a first run of 100 passes, then ranking the candidates
BATCH = 7 + 20 + 60 * 31  # a batch of retries in which none fits
LONE = 1 + 2 + 2 * 10  # setting up a lone chain's try


def record_and_chains():
    """Three runs. Run 0: solved by the first run in 4 passes. Run 1: stuck, the fourth retry fits after 20 passes.
    Run 2: stuck, no retry fits."""
    width = 6
    retry_passes = np.full((2, width), UNUSABLE, dtype=np.uint8)
    retry_passes[:, :4] = 60
    retry_passes[0, 3] = 20
    retry_fits = np.zeros((2, width), dtype=bool)
    retry_fits[0, 3] = True
    record = {"passes": np.array([4, 100, 100], dtype=np.uint8), "fits": np.array([True, False, False]), "bp_wrong": np.array([False, True, True]),
              "basis": np.zeros(3, dtype=np.uint8), "stuck_at": np.array([1, 2]), "mixed_passes": retry_passes, "mixed_fits": retry_fits,
              "mixed_wrong": np.zeros((2, width), dtype=bool)}
    chains = 1 + early.BATCHES * BLOCKS
    which = early.LIMITS.index(30)
    found = {"source": np.full((2, chains), NO_CHAIN, dtype=np.int16), "fits": np.zeros((2, chains, len(early.LIMITS)), dtype=bool),
             "wrong": np.zeros((2, chains, len(early.LIMITS)), dtype=bool), "cost": np.zeros((2, chains, len(early.LIMITS)), dtype=np.int32),
             "round_passes": np.full((2, chains, len(early.LIMITS), early.ROUNDS), NOT_RUN, dtype=np.uint8)}

    def chain(row, place, source, tries, fits=False, wrong=False, cost=0):
        found["source"][row, place] = source
        found["round_passes"][row, place, which, :len(tries)] = tries
        found["fits"][row, place, which], found["wrong"][row, place, which], found["cost"][row, place, which] = fits, wrong, cost

    # run 1: the first run's guess is rescued at its second try; of the first batch's guesses one is rescued, wrongly
    chain(0, 0, -1, [30, 12], fits=True)
    chain(0, 1, 0, [30, 30, 30])
    chain(0, 2, 1, [9], fits=True, wrong=True)
    # run 2: nothing for the first run's guess; the second guess of the first batch is rescued at its second try
    chain(1, 0, -1, [30, 30, 30])
    chain(1, 1, 0, [30, 30, 30])
    chain(1, 2, 1, [30, 5], fits=True, cost=7)
    chain(1, 3, 2, [4], fits=True, wrong=True, cost=3)
    chain(1, 4, 3, [30, 30, 30])
    return record, found


def times(**how):
    record, found = record_and_chains()
    return early.decoder_times(record, found, (PRICE, PRICE), CLOCK, BLOCKS, "mixed", **how)


def test_as_built():
    us, right = times()
    assert us[0] == 1 + 2 + 5 * 10 + 4 * 5 and right[0]
    assert us[1] == STUCK + BATCH + (7 + 20 + 20 * 31 + 6) and right[1]
    assert us[2] == STUCK + 2 * BATCH and not right[2]


def test_shorter_retries_lose_the_late_answer():
    us, right = times(retry_limit=15)
    assert us[1] == STUCK + 2 * (7 + 20 + 15 * 31) and not right[1]


def test_lone_chain_after_the_first_run():
    us, right = times(stages=(0,), limit=30, rounds=2)
    assert us[1] == STUCK + (LONE + 30 * 15) + (LONE + 12 * 15 + 6) and right[1]
    assert us[2] == STUCK + 2 * (LONE + 30 * 15) + 2 * BATCH and not right[2]


def test_a_stage_tries_only_the_new_guesses_and_a_wrong_answer_counts_as_a_failure():
    us, right = times(stages=(0, 1), limit=30, rounds=1)
    assert us[1] == STUCK + (LONE + 30 * 15) + BATCH + (7 + 2 * 20 + 9 * 31 + 6) and not right[1]


def test_round_by_round_in_batches():
    for rule in ("first", "round"):
        us, right = times(stages=(1,), limit=30, rounds=2, rule=rule)
        # three chains, two side by side: two batches in each round; the answer comes in the second batch of round 2
        assert us[2] == STUCK + BATCH + 3 * (7 + 2 * 20 + 30 * 31) + (7 + 2 * 20 + 5 * 31 + 6) and right[2]
    us, right = times(stages=(1,), limit=30, rounds=1)
    assert us[2] == STUCK + BATCH + 2 * (7 + 2 * 20 + 30 * 31) + BATCH and not right[2]  # no answer: the rest of the table


def test_rescue_at_the_end():
    us, right = times(final={1: (True, False, (100.0, 100.0))})
    assert us[2] == STUCK + 2 * BATCH + 100 and right[2]
    assert us[1] == STUCK + BATCH + (7 + 20 + 20 * 31 + 6)  # a run with an answer never reaches it
