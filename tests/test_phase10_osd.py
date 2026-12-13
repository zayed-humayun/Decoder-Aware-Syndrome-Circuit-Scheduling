"""Phase 10, part 4: the comparison with BP+OSD (scripts/phase10_osd.py)."""
import os
import sys

import numpy as np
import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "scripts"))

pytest.importorskip("ldpc")
import phase9_link as link  # noqa: E402
import phase10_osd as osd  # noqa: E402

NAME = link.condition_name("bb72", "native", "published", 0.003, 1.0)


def test_run_by_run_counts_by_hand():
    chip = np.array([True, True, False, False, True, False])  # fails
    other = np.array([True, False, True, False, False, False])
    found = osd.against(chip, other)
    assert (found["only_chip_fails"], found["only_bposd_fails"], found["both_fail"]) == (2, 1, 1)
    assert found["p"] == pytest.approx(1.0)  # 2 against 1 says nothing
    assert osd.against(np.zeros(4, dtype=bool), np.zeros(4, dtype=bool))["p"] == 1.0


def test_verdict_needs_a_clear_difference():
    entry = {"chip": {"x": {"against_bposd": {"only_chip_fails": 1, "only_bposd_fails": 20, "p": 0.0001}},
                      "y": {"against_bposd": {"only_chip_fails": 9, "only_bposd_fails": 11, "p": 0.8}}}}
    assert osd.verdict(entry, "x") == "chip decoder fails less"
    assert osd.verdict(entry, "y") == "cannot tell apart"


@pytest.mark.skipif(not os.path.exists(link.path_of(NAME + ".npz")), reason="needs the stored runs of Phase 9")
def test_bposd_decodes_the_stored_runs():
    """The first chunk of each experiment is simulated again: it must be the stored runs, and BP+OSD must answer every one."""
    found = osd.osd_condition(NAME, 1, 1000, chunks=1)
    record, facts = link.load(NAME)
    assert len(found["rows"]) == 2 * facts["chunk"]
    assert list(found["rows"][:3]) == [0, 1, 2] and found["rows"][facts["chunk"]] == facts["shots_per_basis"]
    assert np.array_equal(found["first_passes"], record["passes"][found["rows"]])
    assert not found["unexplained"].any()
    assert found["bp_solved"].sum() >= found["first_fits"].sum() * 0.9  # exact BP with 1,000 passes solves about what the chip's first try solves
    assert found["wrong"].mean() < 0.1
