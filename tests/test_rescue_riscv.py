"""Tests for the rescue stage as the chip runs it: the Python reference (das/rescue.py, decode_as_chip) and the RISC-V build."""
import argparse
import os
import shutil
import sys

import numpy as np
import pytest

from das import quantize_priors
from das.rescue import AT_THE_END, BOTH, EARLY, Rescuer, decode_as_chip, first
from das.retry import RetryDecoder, RetryPlan

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "scripts"))


def _noisy_runs(shots: int = 150):
    """The 72-qubit code at a high error rate, where runs that no retry solves are common."""
    import time_limits as link

    _, circuit, puzzle, lay = link.build("bb72", "native", "published", 0.006, 1.0, "X")
    matrix = lay.check_matrix()
    retry = RetryDecoder(matrix, quantize_priors(puzzle.priors()[lay.col_order]), link.SETTINGS)
    detectors, _ = circuit.compile_detector_sampler(seed=3).sample(shots, separate_observables=True)
    return matrix, retry, detectors.astype(np.uint8)


def test_the_chip_reference_agrees_with_the_rescue_rules():
    """Rescue at the end, as the chip runs it, gives the answer of the rule "first answer", for every batch width."""
    matrix, retry, detectors = _noisy_runs()
    plan = RetryPlan.one_fault(50)
    rescuer = Rescuer(retry)
    unsolved = answers = lone = 0
    for syndrome in detectors:
        chains = rescuer.chains(syndrome, plan)
        cache: dict = {}
        fits = set()
        for blocks in (1, 3, 14):
            run = decode_as_chip(retry, syndrome, plan, blocks, AT_THE_END, cache)
            fits.add(run.fits)
            if run.fits:
                assert not ((matrix @ run.guess.astype(np.int32)) & 1 != syndrome).any()
            if chains is None:  # BP or a retry solves it: no rescue stage runs
                assert run.fits and run.stage == -1 and run.rescue_batches == 0
                assert run.bp_fits == (run.winner == -1) and (run.kept == 0) == run.bp_fits
                continue
            best = first(chains, blocks)
            assert run.winner == -1 and run.kept == len(chains) and not run.bp_fits
            assert run.batch_passes == [retry.settings.trial_passes] * -(-(len(chains) - 1) // blocks)
            assert run.fits == (best is not None)
            if best is None:
                assert run.stage == -1 and run.rescue_passes == run.rescue_batches * AT_THE_END.final.passes
            else:
                assert np.array_equal(run.guess, best.answer)
                assert (run.stage, run.chain, run.round) == (0, chains.index(best), len(best.passes))
            # the first run's guess runs alone only when chains are not side by side
            assert (run.lone_batches > 0) == (blocks == 1 or len(chains) == 1)
            lone += run.lone_batches > 0
        assert len(fits) == 1  # whether it is solved does not depend on how many run side by side
        if chains is not None:
            unsolved += 1
            answers += fits.pop()
    assert unsolved > 0 and answers > 0 and lone > 0


def test_early_stages_answer_sooner_and_never_lose_an_answer():
    matrix, retry, detectors = _noisy_runs(100)
    plan = RetryPlan.one_fault(50)
    early_answers = sooner = 0
    for syndrome in detectors:
        cache: dict = {}
        end = decode_as_chip(retry, syndrome, plan, 14, AT_THE_END, cache)
        both = decode_as_chip(retry, syndrome, plan, 14, BOTH, cache)
        early = decode_as_chip(retry, syndrome, plan, 14, EARLY, cache)
        if end.bp_fits:
            assert both.bp_fits and early.bp_fits and both.rescue_batches == early.rescue_batches == 0
            continue
        for run in (both, early):
            if run.fits:
                assert not ((matrix @ run.guess.astype(np.int32)) & 1 != syndrome).any()
            assert run.lone_batches >= 1  # the first early stage tries the first run's guess on its own
            if 0 <= run.stage < len(BOTH.stages):
                assert run.round <= BOTH.early.rounds and run.winner == -1
        assert both.fits or not end.fits  # with a final stage nothing is lost
        assert early.stage < len(EARLY.stages)  # no final stage
        if early.fits and early.stage >= 0:
            early_answers += 1
            sooner += len(early.batch_passes) < len(end.batch_passes)
    assert early_answers > 0 and sooner > 0


def _riscv(tmp_path, monkeypatch):
    """scripts/rescue_riscv.py, writing into a temporary folder, with a small export of the stored 72-qubit condition."""
    if shutil.which("clang") is None or shutil.which("qemu-riscv64") is None:
        pytest.skip("needs clang with the RISC-V target and qemu-riscv64")
    import rescue_riscv as riscv

    monkeypatch.setattr(riscv, "BUILD", str(tmp_path / "build"))
    monkeypatch.setattr(riscv, "OUT", str(tmp_path / "out"))
    settings = argparse.Namespace(code="bb72", layout="native", order="published", p=0.003, idle=1.0, basis="X",
                                  rescued=2, late=1, no_answer=1, retry=2, solved=1)
    try:
        info = riscv.export(settings)
    except FileNotFoundError:
        pytest.skip("needs the stored runs of the time-limit and rescue studies (results/time_limits, results/rescue_study)")
    return riscv, settings, info


def test_riscv_rescue_decoder_matches_the_reference(tmp_path, monkeypatch):
    riscv, settings, info = _riscv(tmp_path, monkeypatch)
    assert info["tests"] == len(info["kinds"]) >= 6 and info["kinds"][-1] == "nothing fired"
    for policy in ("end", "early", "both"):  # more side by side never loses an answer when rescue runs at the end
        solved = [sum(row) for row in info["reference"][policy]["converged"]]
        assert policy != "end" or len(set(solved)) == 1
    settings.bits, settings.every_shape = [256, 1024], False
    try:
        rows = riscv.check(settings)
    except Exception as error:  # clang without the RISC-V libraries
        pytest.skip(f"cannot build RISC-V programs here: {error}")
    assert len(rows) == 6
    for row in rows:
        assert row["status"] == "ok" and row["mismatches"] == 0, row
        assert row["tests"] == info["tests"] and row["blocks"] == (3 if row["vector_bits"] == 256 else 14)
        reference = info["reference"][row["policy"]]
        assert row["by_rescue"] == sum(stage >= 0 for stage in reference["stage"][row["blocks"] - 1])
        assert row["wide_passes"] == sum(reference["wide_passes"][row["blocks"] - 1])
        assert row["lone_passes"] == sum(reference["lone_passes"][row["blocks"] - 1])


def test_the_rescue_stage_costs_about_what_the_tables_charge(tmp_path, monkeypatch):
    spike = os.environ.get("SPIKE") or shutil.which("spike")
    pk = os.environ.get("PK") or shutil.which("pk")
    if not (spike and pk):
        pytest.skip("needs Spike and pk (SPIKE and PK can point to them)")
    riscv, settings, info = _riscv(tmp_path, monkeypatch)
    try:
        riscv.build(riscv.folder_of(info["condition"], "X"))
    except Exception as error:
        pytest.skip(f"cannot build RISC-V programs here: {error}")
    settings.bits, settings.policies, settings.spike, settings.pk = [1024], ["both"], spike, pk
    settings.rescued, settings.late, settings.no_answer, settings.retry = 1, 0, 0, 0
    riscv.price(settings)
    import json

    with open(os.path.join(riscv.OUT, f"price_{info['condition']}_X.json")) as handle:
        rows = json.load(handle)["rows"]
    assert [row["kind"] for row in rows] == ["rescued", "solved"]
    rescued, solved = rows
    assert not rescued["unpriced"] and not solved["unpriced"]
    assert solved["measured"]["rescue"] == 0  # a decode BP solves pays nothing for the rescue stage
    assert rescued["reference"]["stage"] >= 0 and rescued["measured"]["rescue"] > 0
    assert 0.8 < rescued["measured"]["rescue"] / rescued["estimate"]["rescue"] < 1.05
    assert 0.98 < rescued["measured"]["as_built"] / rescued["estimate"]["as_built"] < 1.02
