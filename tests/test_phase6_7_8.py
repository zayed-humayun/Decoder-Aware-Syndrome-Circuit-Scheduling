"""Tests for Phases 6 to 8: retries, PropHunt's circuits, decoding windows."""
import json
import os
import pickle

import numpy as np
import pytest

from das import DecodingPuzzle, NoiseModel, get_code, memory_circuit, published_round, quantize_priors
from das.minsum import IntegerMinSum
from das.native import fast_minsum, native_available
from das.prophunt import Schedule, _AllowListUnpickler, cnot_layers
from das.prophunt import memory_circuit as prophunt_circuit
from das.retry import RetryDecoder, RetrySettings, candidate_faults, trial_sets

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def _bb72(rounds: int = 3, p: float = 0.006, basis: str = "Z"):
    code = get_code("bb72")
    circuit = memory_circuit(code, published_round(code), rounds, NoiseModel.uniform(p), basis)
    return code, circuit, DecodingPuzzle.from_circuit(circuit, code)


# --------------------------------------------------------------------------
# study 1: retries
# --------------------------------------------------------------------------
def test_flip_counting_does_not_change_the_answer():
    _, circuit, puzzle = _bb72()
    decoder = IntegerMinSum(puzzle.check_matrix().tocsr(), quantize_priors(puzzle.priors()), max_passes=30)
    for syndrome in circuit.compile_detector_sampler(seed=1).sample(20):
        guess, passes, fits = decoder.decode(syndrome)
        guess2, passes2, fits2, flips = decoder.decode_counting_flips(syndrome)
        assert np.array_equal(guess, guess2) and passes == passes2 and fits == fits2
        assert flips.min() >= 0 and flips.max() <= passes
        assert np.all(flips[guess == 1] >= 1)  # a fault guessed "happened" changed its guess at least once
        if passes == 0:
            assert not flips.any()


@pytest.mark.skipif(not native_available(), reason="needs a C compiler")
def test_fast_decoder_equals_the_reference():
    _, circuit, puzzle = _bb72()
    matrix, confidences = puzzle.check_matrix().tocsr(), quantize_priors(puzzle.priors())
    reference = fast_minsum(matrix, confidences, max_passes=40, native=False)
    fast = fast_minsum(matrix, confidences, max_passes=40, native=True)
    stuck = 0
    for syndrome in circuit.compile_detector_sampler(seed=2).sample(60):
        a, b = reference.decode_counting_flips(syndrome), fast.decode_counting_flips(syndrome)
        assert np.array_equal(a[0], b[0]) and a[1] == b[1] and a[2] == b[2] and np.array_equal(a[3], b[3])
        stuck += not a[2]
        a, b = reference.decode(syndrome, 7), fast.decode(syndrome, 7)  # a different pass limit for one call
        assert np.array_equal(a[0], b[0]) and a[1] == b[1] and a[2] == b[2] and a[1] <= 7
    assert stuck >= 3  # the test must include puzzles BP cannot solve


def test_candidates_and_trial_sets():
    flips = np.array([0, 5, 2, 5, 0, 9, 1])
    assert candidate_faults(flips, 4).tolist() == [5, 1, 3, 2]
    assert candidate_faults(flips, 50).tolist() == [5, 1, 3, 2, 6]  # never a fault that did not flip
    settings = RetrySettings(candidates=5, max_weight=3, trials_per_weight=4)
    candidates = candidate_faults(flips, 50)
    sets = trial_sets(candidates, settings, np.random.default_rng(0))
    assert [s.tolist() for s in sets[:5]] == [[5], [1], [3], [2], [6]]
    assert [len(s) for s in sets[5:]] == [2] * 4 + [3] * 4
    for chosen in sets:
        assert len(set(chosen.tolist())) == len(chosen) and set(chosen.tolist()) <= set(candidates.tolist())
    assert trial_sets(np.array([], dtype=np.int64), settings, np.random.default_rng(0)) == []


def test_retries_give_answers_that_fit_the_original_puzzle():
    _, circuit, puzzle = _bb72()
    matrix = puzzle.check_matrix().tocsr()
    retry = RetryDecoder(matrix, quantize_priors(puzzle.priors()), RetrySettings(first_passes=30, trial_passes=30))
    stuck = solved_by_retry = 0
    for number, syndrome in enumerate(circuit.compile_detector_sampler(seed=3).sample(80)):
        record = retry.decode(syndrome, np.random.default_rng(number))
        if record.fits:
            assert record.trial_fits is None
            continue
        stuck += 1
        assert len(record.trial_fits) == len(record.trial_weight) == len(record.trial_guess)
        for fits, guess in zip(record.trial_fits, record.trial_guess):
            assert (guess is not None) == bool(fits)
            if fits:  # with the assumed faults added back, the guess explains the detectors that fired
                assert np.array_equal((matrix @ guess.astype(np.int32)) & 1, syndrome.astype(np.int32))
        everything = np.arange(len(record.trial_fits))
        first, likely = record.pick(everything, "first"), record.pick(everything, "likely")
        if record.trial_fits.any():
            solved_by_retry += 1
            fitting = np.flatnonzero(record.trial_fits)
            assert record.trial_passes[first] == record.trial_passes[fitting].min()
            assert record.trial_cost[likely] == record.trial_cost[fitting].min()
        else:
            assert first is None and likely is None
        assert record.one_fault(3).tolist() == [0, 1, 2][: int((record.trial_weight == 1).sum())]
        mixed = record.mixed(10)
        assert len(set(mixed.tolist())) == len(mixed) and record.trial_weight[mixed].tolist() == sorted(set(record.trial_weight.tolist()))[:10]
    assert stuck >= 5 and solved_by_retry >= 3


def test_assuming_a_fault_flips_exactly_its_detectors():
    _, _, puzzle = _bb72()
    matrix = puzzle.check_matrix().tocsc()
    retry = RetryDecoder(matrix, quantize_priors(puzzle.priors()))
    syndrome = np.zeros(matrix.shape[0], dtype=np.uint8)
    faults = np.array([3, 40, 41])
    expected = np.asarray(matrix[:, faults].sum(axis=1)).ravel() & 1
    assert np.array_equal(retry.flipped_syndrome(syndrome, faults), expected)
    assert not syndrome.any()  # the caller's syndrome is left alone


# --------------------------------------------------------------------------
# study 2: PropHunt's circuits
# --------------------------------------------------------------------------
def _stored():
    with open(os.path.join(ROOT, "data", "prophunt_schedules.json")) as handle:
        return json.load(handle)


def test_reader_refuses_anything_but_plain_data():
    with pytest.raises(pickle.UnpicklingError):
        import io
        _AllowListUnpickler(io.BytesIO(pickle.dumps(print))).load()
    with pytest.raises(pickle.UnpicklingError):
        import io
        _AllowListUnpickler(io.BytesIO(pickle.dumps(os.path.join))).load()
    import io
    assert _AllowListUnpickler(io.BytesIO(pickle.dumps({"a": [1, 2.5, "x"], "b": np.float64(3.0)}))).load()["a"] == [1, 2.5, "x"]


@pytest.mark.parametrize("key", ["surface_3", "lp_3", "rqt_6"])
def test_prophunt_layers_are_valid_circuits(key):
    entry = _stored()["codes"][key]
    for which in ("before", "after"):
        schedule = Schedule.from_dict(entry[which])
        assert Schedule.from_dict(schedule.as_dict()).as_dict() == schedule.as_dict()
        layers = cnot_layers(schedule)
        when = {}
        for number, layer in enumerate(layers):
            used = [q for pair in layer for q in pair]
            assert len(used) == len(set(used))  # no qubit twice in a layer
            for control, target in layer:
                check, qubit = (target, control) if target in schedule.z_checks else (control, target)
                assert qubit in schedule.checks[check] and (check, qubit) not in when
                when[(check, qubit)] = number
        assert len(when) == sum(len(q) for q in schedule.checks.values())  # every gate exactly once
        for (check, qubit), earlier in schedule.before.items():
            for other in earlier:
                assert when[(other, qubit)] < when[(check, qubit)]
        assert len(layers) == entry["layers_per_step"][0 if which == "before" else -1]


def test_prophunt_experiment_is_a_proper_memory_experiment():
    entry = _stored()["codes"]["surface_3"]
    schedule = Schedule.from_dict(entry["after"])
    for basis, watched in (("Z", len(schedule.z_checks)), ("X", len(schedule.x_checks))):
        circuit = prophunt_circuit(schedule, 0.001, entry["d"], basis)
        model = circuit.detector_error_model()  # fails if a detector is not predictable without noise
        assert model.num_detectors == watched * (entry["d"] + 2)
        assert model.num_observables == 1
        puzzle = DecodingPuzzle.from_circuit(circuit, checks_per_layer=watched)
        assert puzzle.layers == entry["d"] + 2 and puzzle.stats()["undetectable_faults"] == 0
        # without noise nothing fires and nothing flips
        quiet = prophunt_circuit(schedule, 0.0, entry["d"], basis).compile_detector_sampler(seed=1).sample(20, separate_observables=True)
        assert not quiet[0].any() and not quiet[1].any()


# --------------------------------------------------------------------------
# study 3: windows
# --------------------------------------------------------------------------
def _window_setup(rounds: int = 8, p: float = 0.003):
    pytest.importorskip("ldpc")
    from das.window import WindowPlan
    code, circuit, puzzle = _bb72(rounds, p)
    return circuit, puzzle, WindowPlan(puzzle)


def test_windows_decide_every_fault_exactly_once():
    _, puzzle, plan = _window_setup()
    for size in (2, 3, 6):
        decided = []
        start = 0
        while True:
            window = plan.window(start, size)
            decided += window.cols[window.keep].tolist()
            assert window.matrix.shape == ((min(plan.layers, start + size) - start) * plan.per_layer, len(window.cols))
            if window.final:
                break
            start += 1
        assert sorted(decided) == list(range(len(puzzle.faults)))


def test_one_window_over_everything_is_the_ordinary_decoder():
    from das import DecoderSettings
    from das.scoring import make_decoder
    from das.window import WindowPolicy
    circuit, puzzle, plan = _window_setup()
    whole = make_decoder(puzzle.check_matrix().tocsr(), puzzle.priors(), DecoderSettings(max_iter=100))
    observables = puzzle.observable_matrix().tocsr().astype(np.int32)
    policy = WindowPolicy("everything", plan.layers)
    for syndrome in circuit.compile_detector_sampler(seed=4).sample(15):
        expected = (observables @ np.asarray(whole.decode(syndrome)).astype(np.int32)) & 1
        assert np.array_equal(plan.decode(syndrome, policy), expected)


def test_windows_handle_single_faults_and_count_their_work():
    from das.window import WindowPolicy
    circuit, puzzle, plan = _window_setup()
    matrix, observables = puzzle.check_matrix().tocsc(), puzzle.observable_matrix().tocsc()
    policy = WindowPolicy("fixed 3", 3)
    counts = {key: 0 for key in ("windows", "bigger", "passes", "work", "cleanup")}
    assert not plan.decode(np.zeros(matrix.shape[0], dtype=np.uint8), policy, counts).any()
    assert counts["windows"] == plan.layers - 3 + 1 and counts["passes"] == 0 and counts["bigger"] == 0
    rng = np.random.default_rng(5)
    for fault in rng.choice(matrix.shape[1], size=25, replace=False):
        syndrome = np.asarray(matrix[:, [fault]].todense()).ravel()
        expected = np.asarray(observables[:, [fault]].todense()).ravel()
        assert np.array_equal(plan.decode(syndrome, policy), expected)


def test_adaptive_window_that_never_trusts_equals_the_big_window():
    from das.window import WindowPolicy
    circuit, _, plan = _window_setup()
    big = WindowPolicy("fixed 6", 6)
    never = WindowPolicy("2, then always 6", 2, 6, trust_passes=-1)
    always = WindowPolicy("2, never 6", 2, 6, trust_passes=10**9)
    small = WindowPolicy("fixed 2", 2)
    counts = {key: 0 for key in ("windows", "bigger", "passes", "work", "cleanup")}
    for syndrome in circuit.compile_detector_sampler(seed=6).sample(12):
        assert np.array_equal(plan.decode(syndrome, never, counts), plan.decode(syndrome, big))
    assert counts["bigger"] > 0
    # trusting every attempt that BP solved differs from the small window only where BP was stuck
    for syndrome in circuit.compile_detector_sampler(seed=7).sample(12):
        counts = {key: 0 for key in ("windows", "bigger", "passes", "work", "cleanup")}
        adaptive = plan.decode(syndrome, always, counts)
        if counts["bigger"] == 0:
            assert np.array_equal(adaptive, plan.decode(syndrome, small))


def test_a_run_with_nothing_to_decode_counts_no_passes():
    # The library returns at once when no detector fired and keeps the last case's pass count.
    from das import DecoderSettings
    from das.scoring import make_decoder, passes_used
    from das.window import WindowPolicy
    circuit, puzzle, plan = _window_setup()
    matrix = puzzle.check_matrix().tocsr()
    decoder = make_decoder(matrix, puzzle.priors(), DecoderSettings(max_iter=100))
    busy = next(s for s in circuit.compile_detector_sampler(seed=7).sample(20).astype(np.uint8) if s.any())
    quiet = np.zeros(matrix.shape[0], dtype=np.uint8)
    decoder.decode(busy)
    assert passes_used(decoder, busy) >= 1
    assert not np.asarray(decoder.decode(quiet)).any() and decoder.converge
    assert passes_used(decoder, quiet) == 0
    policy = WindowPolicy("fixed 3", 3)
    plan.decode(busy, policy)  # the windows' decoders have now been used
    counts = {key: 0 for key in ("windows", "bigger", "passes", "work", "cleanup")}
    assert not plan.decode(quiet, policy, counts).any()
    assert counts["passes"] == 0 and counts["work"] == 0 and counts["cleanup"] == 0


def test_windows_with_the_same_part_of_the_puzzle_share_a_decoder():
    from das.scoring import make_decoder
    from das.window import WindowPlan, WindowPolicy
    circuit, puzzle, plan = _window_setup(rounds=10)

    class Unshared(WindowPlan):
        def decoder_for(self, matrix, priors):
            return make_decoder(matrix, priors, self.settings)

    plain = Unshared(puzzle)
    keys = ("windows", "bigger", "passes", "work", "cleanup")
    for policy in (WindowPolicy("fixed 3", 3), WindowPolicy("2, then 4", 2, 4, trust_passes=10)):
        for syndrome in circuit.compile_detector_sampler(seed=8).sample(10):
            ours, theirs = dict.fromkeys(keys, 0), dict.fromkeys(keys, 0)
            assert np.array_equal(plan.decode(syndrome, policy, ours), plain.decode(syndrome, policy, theirs))
            assert ours == theirs
    assert len(plan._decoders) < len(plan._windows) == len(plain._windows)


# --------------------------------------------------------------------------
# Phase 8, part 2: windows decoded with whole-number BP and retries only
# --------------------------------------------------------------------------
RETRY_KEYS = None


def _retry_setup(rounds: int = 10, p: float = 0.004):
    from das.window import RETRY_COUNT_KEYS, RetryWindowPlan
    global RETRY_KEYS
    RETRY_KEYS = RETRY_COUNT_KEYS
    code, circuit, puzzle = _bb72(rounds, p)
    return circuit, puzzle, RetryWindowPlan(puzzle)


def test_batches_run_one_after_the_other_equal_the_full_record():
    # decode_in_batches runs only the retries the hardware would run; decode_with_plan runs all of them.
    from das.retry import RetryPlan, decode_in_batches, decode_with_plan
    _, circuit, puzzle = _bb72(6, 0.004)
    settings = RetrySettings()
    decoder = RetryDecoder(puzzle.check_matrix().tocsr(), quantize_priors(puzzle.priors()), settings)
    stuck = rescued = 0
    for syndrome in circuit.compile_detector_sampler(seed=11).sample(120).astype(np.uint8):
        for plan in (RetryPlan.one_fault(), RetryPlan.mixed()):
            record = decode_with_plan(decoder, syndrome, plan)
            for blocks, budget in ((1, None), (3, None), (14, 14), (7, 20)):
                winner, spent = record.batched(blocks, settings.trial_passes, budget)
                result = decode_in_batches(decoder, syndrome, plan, blocks, budget)
                assert result.winner == winner and result.batch_passes == spent
                assert np.array_equal(result.guess, record.answer(winner))
                assert result.bp_fits == record.fits and result.fits == (record.fits or winner is not None)
            stuck += not record.fits
            rescued += record.batched(14, settings.trial_passes)[0] is not None
        alone = decode_in_batches(decoder, syndrome, None)
        assert np.array_equal(alone.guess, record.guess) and alone.batch_passes == []
    assert stuck >= 10 and rescued >= 5  # the test must include stuck puzzles and rescues


def test_a_weaker_test_is_used_only_when_nothing_fits():
    from das.retry import RetryPlan, decode_in_batches
    _, circuit, puzzle = _bb72(6, 0.004)
    matrix = puzzle.check_matrix().tocsr()
    decoder = RetryDecoder(matrix, quantize_priors(puzzle.priors()), RetrySettings())
    plan = RetryPlan.one_fault()
    head = matrix[:36].astype(np.int32)
    seen_last = seen_first = 0
    for syndrome in circuit.compile_detector_sampler(seed=12).sample(150).astype(np.uint8):
        accept = lambda guess: bool(np.array_equal((head @ guess.astype(np.int32)) & 1, syndrome[:36]))  # noqa: E731
        strict = decode_in_batches(decoder, syndrome, plan, 3, 3)
        last = decode_in_batches(decoder, syndrome, plan, 3, 3, accept)
        first = decode_in_batches(decoder, syndrome, plan, 3, 3, accept, True)
        if strict.fits:  # a guess that fits is never replaced
            assert last.fits and not last.accepted and np.array_equal(last.guess, strict.guess)
        else:
            assert not last.fits and last.batch_passes == strict.batch_passes
            assert last.accepted == accept(last.guess)
            seen_last += last.accepted
        if first.accepted and not first.batch_passes:  # BP's own guess passed the weaker test: no retry ran
            assert accept(first.guess) and not first.fits
            seen_first += 1
        if strict.bp_fits:
            assert not first.accepted and np.array_equal(first.guess, strict.guess)
    assert seen_last >= 1 and seen_first >= 3


def test_one_window_over_everything_with_bp_only_is_the_hardware_decoder():
    from das.window import RetryWindowPolicy
    circuit, puzzle, plan = _retry_setup(rounds=6)
    whole = fast_minsum(puzzle.check_matrix().tocsr(), quantize_priors(puzzle.priors()), max_passes=100)
    observables = puzzle.observable_matrix().tocsr().astype(np.int32)
    policy = RetryWindowPolicy("everything", plan.layers)
    for syndrome in circuit.compile_detector_sampler(seed=13).sample(25).astype(np.uint8):
        guess, passes, _ = whole.decode(syndrome)
        counts = dict.fromkeys(RETRY_KEYS, 0)
        assert np.array_equal(plan.decode(syndrome, policy, counts), (observables @ guess.astype(np.int32)) & 1)
        assert counts["windows"] == 1 and counts["passes"] == passes and counts["batches"] == 0


def test_only_final_decisions_touch_the_oldest_round():
    # the reason a guess that explains the oldest round leaves nothing behind
    _, _, plan = _retry_setup()
    for size in (2, 6):
        for start in range(plan.layers - size):
            window = plan.window(start, size)
            assert not window.final
            head = window.matrix[:plan.per_layer].tocsc()
            touching = np.flatnonzero(np.diff(head.indptr))
            assert set(touching) <= set(window.keep.tolist())


def test_windows_with_retries_leave_nothing_behind_unless_they_give_up():
    from das.retry import RetryPlan
    from das.window import RetryRule, RetryWindowPolicy
    circuit, _, plan = _retry_setup()
    table = RetryPlan.one_fault()
    policies = [
        RetryWindowPolicy("6, BP only", 6),
        RetryWindowPolicy("6, strict", 6, RetryRule("table", table, 14)),
        RetryWindowPolicy("6, last", 6, RetryRule("table", table, 14, oldest="last")),
        RetryWindowPolicy("6, first", 6, RetryRule("table", table, 14, oldest="first")),
        RetryWindowPolicy("2 then 6, first", 2, RetryRule("table", table, 14, oldest="first"), 6),
        RetryWindowPolicy("2 with retries then 6", 2, RetryRule("table", table, 14, oldest="first"), 6, RetryRule("batch", table, 3, 3)),
    ]
    totals = {policy.name: dict.fromkeys(RETRY_KEYS, 0) for policy in policies}
    clean = 0
    for syndrome in circuit.compile_detector_sampler(seed=14).sample(40).astype(np.uint8):
        for policy in policies:
            counts = dict.fromkeys(RETRY_KEYS, 0)
            plan.decode(syndrome, policy, counts)
            if counts["gave_up"] == 0:
                assert counts["unexplained"] == 0
                clean += 1
            assert counts["rescued"] <= counts["retried"] <= counts["stuck"] <= counts["windows"]
            assert counts["batch_work"] <= 60 * counts["batches_work"] and counts["bigger"] <= counts["windows"]
            for key, value in counts.items():
                totals[policy.name][key] += value
    assert clean >= 40
    bp, strict, last, first = (totals[name] for name in ("6, BP only", "6, strict", "6, last", "6, first"))
    assert bp["stuck"] > 20 and bp["gave_up"] == bp["stuck"] and bp["retried"] == 0  # BP only: a stuck window is given up
    assert strict["rescued"] > 0 and strict["gave_up"] < bp["gave_up"] and strict["oldest_only"] == 0
    assert last["oldest_only"] > 0 and last["gave_up"] <= strict["gave_up"]
    assert first["retried"] < strict["retried"] and first["oldest_only"] >= last["oldest_only"]  # most stuck windows need no retry
    assert totals["2 then 6, first"]["bigger"] > 0 and totals["2 with retries then 6"]["bigger"] < totals["2 then 6, first"]["bigger"]


def test_a_guess_can_be_asked_to_explain_more_than_the_oldest_round():
    from das.retry import RetryPlan
    from das.window import RetryRule, RetryWindowPolicy
    circuit, _, plan = _retry_setup()
    table = RetryPlan.one_fault()
    policies = [RetryWindowPolicy(f"{extra} more", 6, RetryRule("table", table, 14, oldest="first", extra_rounds=extra)) for extra in (0, 1, 2, 5)]
    strict = RetryWindowPolicy("strict", 6, RetryRule("table", table, 14))
    totals = {policy.name: dict.fromkeys(RETRY_KEYS, 0) for policy in policies + [strict]}
    for syndrome in circuit.compile_detector_sampler(seed=16).sample(30).astype(np.uint8):
        answers = {}
        for policy in policies + [strict]:
            counts = dict.fromkeys(RETRY_KEYS, 0)
            answers[policy.name] = plan.decode(syndrome, policy, counts)
            assert counts["unexplained"] == 0 or counts["gave_up"] > 0
            for key, value in counts.items():
                totals[policy.name][key] += value
        # all six rounds of the window: only a guess that fits everything passes, which is the strict rule
        assert np.array_equal(answers["5 more"], answers["strict"])
    kept = [totals[policy.name]["oldest_only"] for policy in policies]
    assert kept[0] >= kept[1] >= kept[2] >= kept[3] == 0 and kept[0] > kept[2]  # a wider test passes fewer guesses
    retried = [totals[policy.name]["retried"] for policy in policies]
    assert retried[0] <= retried[1] <= retried[2] <= retried[3] == totals["strict"]["retried"]


def test_clean_up_reference_can_take_bps_guess_for_the_oldest_round():
    pytest.importorskip("ldpc")
    from das.window import WindowPlan, WindowPolicy
    code, circuit, puzzle = _bb72(10, 0.004)
    plan = WindowPlan(puzzle)
    keys = ("windows", "bigger", "passes", "work", "cleanup", "oldest_only")
    plain, lazy = dict.fromkeys(keys, 0), dict.fromkeys(keys, 0)
    for syndrome in circuit.compile_detector_sampler(seed=15).sample(30).astype(np.uint8):
        plan.decode(syndrome, WindowPolicy("fixed 6", 6), plain)
        plan.decode(syndrome, WindowPolicy("fixed 6, lazy", 6, oldest=True), lazy)
    assert plain["oldest_only"] == 0 and 0 < lazy["oldest_only"] <= lazy["cleanup"]
    assert plain["windows"] == lazy["windows"]
