"""Tests for Phase 10: the rescue stage for the runs that no retry solves."""
import os
import sys

import numpy as np
import scipy.sparse as sp

from das import quantize_priors
from das.rescue import Chain, Rescuer, RescueSettings, by_round, first, thorough
from das.retry import RetryDecoder, RetryPlan

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "scripts"))


def chain_of(source, passes, cost=None):
    """A chain that ran the given passes; it fits (with an answer of that cost) if a cost is given."""
    answer = None if cost is None else np.array([1, 0, 0], dtype=np.uint8)
    return Chain(source, 3, list(passes), answer, 0 if cost is None else cost)


def test_leftover_and_chain_on_a_small_puzzle():
    # a chain of five faults between six detectors: fault k flips detectors k and k + 1
    matrix = sp.csr_matrix(np.array([[1 if row in (col, col + 1) else 0 for col in range(5)] for row in range(6)], dtype=np.uint8))
    confidences = quantize_priors(np.full(5, 0.01))
    rescuer = Rescuer(RetryDecoder(matrix, confidences), RescueSettings(passes=20, rounds=3))
    truth = np.array([0, 1, 0, 0, 1], dtype=np.uint8)
    syndrome = (matrix @ truth) & 1
    guess = np.array([0, 1, 0, 0, 0], dtype=np.uint8)  # explains all but the last fault
    left = rescuer.leftover(syndrome, guess)
    assert left.tolist() == [0, 0, 0, 0, 1, 1]
    chain = rescuer.chain(syndrome, guess, source=7)
    assert chain.source == 7 and chain.left == 2 and chain.fits and len(chain.passes) == 1
    assert not rescuer.leftover(syndrome, chain.answer).any()  # the answer explains the puzzle exactly
    assert chain.answer.tolist() == truth.tolist() and chain.weight == 2
    assert chain.cost == int(np.asarray(confidences)[[1, 4]].sum())  # the summed confidences of its two faults
    # a guess that already explains everything leaves nothing, and the chain returns it after an empty run
    assert rescuer.chain(syndrome, truth).answer.tolist() == truth.tolist()


def test_rules_for_choosing_the_answer():
    chains = [chain_of(-1, [100, 100, 100]), chain_of(0, [100, 12], cost=40), chain_of(1, [9], cost=60),
              chain_of(2, [30], cost=50), chain_of(3, [100, 100, 100]), chain_of(4, [100, 100, 5], cost=40)]
    # thorough: the most likely answer of all, the earliest failed run of equals
    assert thorough(chains).source == 0
    # best of the round: chains 1 and 2 fit in round 1; the more likely of the two wins, although chain 0 is better still
    assert by_round(chains).source == 2
    # first answer, one at a time: round 1 in order, so the first chain that fits in its first run wins
    assert first(chains, 1).source == 1
    # three side by side: the first batch (-1, 0, 1) has one chain that fits in round 1
    assert first(chains, 3).source == 1
    # six side by side: of the two that fit in round 1, the one that needs fewer passes
    assert first(chains, 6).source == 1
    nothing = [chain_of(-1, [100, 100, 100])]
    assert first(nothing, 4) is None and by_round(nothing) is None and thorough(nothing) is None
    # nothing fits in round 1: the answer comes from round 2
    late = [chain_of(-1, [100, 40], cost=70), chain_of(0, [100, 20], cost=30), chain_of(1, [100, 100, 10], cost=10)]
    assert first(late, 1).source == -1 and first(late, 2).source == 0
    assert by_round(late).source == 0 and thorough(late).source == 1


def test_the_report_counts_what_the_rules_do():
    import phase10_rescue as ten

    rng = np.random.default_rng(5)
    width, rounds = 9, 3
    for blocks in (1, 3, 7):
        found = {key: [] for key in ("round_passes", "fits", "cost", "wrong")}
        all_chains = []
        for _ in range(40):
            chains = []
            passes = np.full((width, rounds), ten.NOT_RUN, dtype=np.uint8)
            fits, cost, wrong = np.zeros(width, dtype=bool), np.zeros(width, dtype=np.int32), np.zeros(width, dtype=bool)
            for at in range(width):
                ends = int(rng.integers(1, rounds + 2))  # the round in which the chain fits; rounds + 1: never
                run = [100] * min(ends - 1, rounds) + ([int(rng.integers(1, 100))] if ends <= rounds else [])
                passes[at, :len(run)] = run
                if ends <= rounds:
                    fits[at], cost[at], wrong[at] = True, int(rng.integers(1, 9)), bool(rng.integers(0, 2))
                chain = chain_of(at, run, int(cost[at]) if fits[at] else None)
                chain.is_wrong = bool(wrong[at])
                chains.append(chain)
            all_chains.append(chains)
            for key, value in (("round_passes", passes), ("fits", fits), ("cost", cost), ("wrong", wrong)):
                found[key].append(value)
        found = {key: np.stack(value) for key, value in found.items()}
        found["runs"] = np.arange(40)
        outcomes = ten.rule_outcomes(found, blocks)
        for at, chains in enumerate(all_chains):
            for rule, winner in (("first", first(chains, blocks)), ("round", by_round(chains)), ("thorough", thorough(chains))):
                assert outcomes[rule]["found"][at] == (winner is not None)
                if winner is not None:
                    assert outcomes[rule]["wrong"][at] == winner.is_wrong
        # with one round only, the rules see just the chains that fit in their first run
        one = ten.rule_outcomes(found, blocks, rounds=1)
        for at, chains in enumerate(all_chains):
            short = [chain_of(chain.source, chain.passes[:1], chain.cost if chain.fits and len(chain.passes) == 1 else None) for chain in chains]
            assert one["thorough"]["found"][at] == (thorough(short) is not None)
            assert one["thorough"]["passes"][at] <= outcomes["thorough"]["passes"][at]
    # the work on the chip, by hand: three chains, two side by side
    found = {"runs": np.arange(1), "fits": np.array([[False, True, True]]), "cost": np.array([[0, 50, 30]]), "wrong": np.array([[False, False, True]]),
             "round_passes": np.array([[[100, 100, 100], [100, 30, ten.NOT_RUN], [100, 100, 8]]], dtype=np.uint8)}
    got = ten.rule_outcomes(found, 2)
    # first answer: round 1 has batches (0, 1) and (2), 100 passes each; round 2: batch (0, 1) stops when chain 1 fits after 30 passes
    assert got["first"]["batches"][0] == 3 and got["first"]["passes"][0] == 230 and got["first"]["found"][0] and not got["first"]["wrong"][0]
    # best of the round: round 2 is run to its end, batches (0, 1) and (2) at 100 passes each; chain 1 is its only answer
    assert got["round"]["batches"][0] == 4 and got["round"]["passes"][0] == 400 and got["round"]["found"][0] and not got["round"]["wrong"][0]
    # thorough: every batch of every round to its end; round 3 has one batch, the two chains still going (0 and 2), so
    # 100 + 100, 100 + 100, 100; the more likely answer (cost 30) wins, and it is wrong
    assert got["thorough"]["batches"][0] == 5 and got["thorough"]["passes"][0] == 500 and got["thorough"]["wrong"][0]
    price = {"batch_setup": 2.0, "batch_check": 10.0, "batch_fault": 5.0, "finish": 7.0}
    assert ten.rescue_cycles(price, got["first"])[0] == 3 * (2 + 20) + 230 * 15 + 7
    assert ten.retry_cycles(price, got["first"])[0] == 3 * (2 + 10) + 230 * 15 + 7


def test_the_control_gets_new_retries_and_as_much_work():
    import phase10_rescue as ten
    from phase6_export import plans

    for code in ("bb72", "bb144"):
        table = plans()[ten.nine.TABLE[code]]
        more = ten.more_retries(code)
        assert len(more) == ten.RETRIES_PER_CHAIN * (1 + len(table.ranks))
        assert len(set(more)) == len(more) and not set(more) & {tuple(ranks) for ranks in table.ranks}
        assert all(0 <= rank < ten.SETTINGS.candidates for ranks in more for rank in ranks)
        # at least as many BP passes as every chain run to its end
        assert len(more) * ten.SETTINGS.trial_passes >= (1 + len(table.ranks)) * ten.RESCUE.rounds * ten.RESCUE.passes
    # the control's counts, by hand: five retries, two side by side, the last one unusable
    found = {"runs": np.arange(1), "more_passes": np.array([[60, 20, 60, 10, ten.UNUSABLE]], dtype=np.uint8), "more_fits": np.array([[False, True, False, True, False]]),
             "more_cost": np.array([[0, 90, 0, 70, 0]]), "more_wrong": np.array([[False, True, False, False, False]])}
    got = ten.control_outcomes(found, 2)
    # first: the first batch stops when retry 1 fits after 20 passes, and its answer is wrong
    assert got["first"]["batches"][0] == 1 and got["first"]["passes"][0] == 20 and got["first"]["wrong"][0]
    # likely: both batches run to their end (60 + 60), and the more likely answer (retry 3) is right
    assert got["likely"]["batches"][0] == 2 and got["likely"]["passes"][0] == 120 and got["likely"]["found"][0] and not got["likely"]["wrong"][0]


def test_rescue_on_simulated_unsolved_runs():
    """At a high error rate unsolved runs are common: every rescue answer must explain the puzzle, and solved runs are left alone."""
    import phase9_link as link

    _, circuit, puzzle, lay = link.build("bb72", "native", "published", 0.006, 1.0, "X")
    retry = RetryDecoder(lay.check_matrix(), quantize_priors(puzzle.priors()[lay.col_order]), link.SETTINGS)
    rescuer = Rescuer(retry)
    plan = RetryPlan.one_fault(50)
    detectors, _ = circuit.compile_detector_sampler(seed=3).sample(150, separate_observables=True)
    unsolved = answers = 0
    for syndrome in detectors.astype(np.uint8):
        chains = rescuer.chains(syndrome, plan)
        if chains is None:
            assert rescuer.failed_guesses(syndrome, plan) is None
            continue
        unsolved += 1
        assert chains[0].source == -1 and all(chain.left > 0 for chain in chains)
        for chain in chains:
            assert 1 <= len(chain.passes) <= rescuer.settings.rounds
            if chain.fits:
                answers += 1
                assert not rescuer.leftover(syndrome, chain.answer).any()
                assert chain.cost == int(retry.confidences[chain.answer.astype(bool)].sum())
    assert unsolved > 0 and answers > 0
