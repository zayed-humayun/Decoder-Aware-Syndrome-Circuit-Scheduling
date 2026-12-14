"""Tests: the gate orders found on the 144-qubit code are valid circuits with the smaller puzzle."""
import os
import sys

import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "scripts"))


def test_orders_found_are_valid_and_smaller():
    import orders_search_144 as search
    from das import PUBLISHED_SX, PUBLISHED_SZ, get_code, published_round

    def size(sx, sz, layout):
        return sum(int(search.puzzle(sx, sz, basis, layout).check_matrix().nnz) for basis in "XZ")

    ibm = size(PUBLISHED_SX, PUBLISHED_SZ, "native")
    for name, (layout, sx, sz) in search.FOUND.items():
        sx, sz = search.order(sx), search.order(sz)
        assert search.text_of(sx) == search.FOUND[name][1] and search.text_of(sz) == search.FOUND[name][2]
        for layers in (sx, sz):  # every neighbour once, one layer of rest
            assert sorted(d for d in layers if d is not None) == list(range(6)) and layers.count(None) == 1
        assert size(sx, sz, layout) < ibm  # the smaller puzzle (9,936 connections against 10,512, X and Z averaged)
        if layout == "common":  # these rest in the middle of the round, which IBM's 8-step round cannot express
            with pytest.raises(Exception):
                published_round(get_code("bb144"), sx, sz)


def test_run_uses_its_own_folder(monkeypatch, tmp_path):
    """`run` writes to results/orders_search_144/<folder>, never into the time-limit study's results."""
    import time_limits as link
    import orders_search_144 as search

    seen = {}
    monkeypatch.setattr(search, "OUT", str(tmp_path))
    monkeypatch.setattr(link, "main", lambda: seen.update(out=link.OUT, argv=list(sys.argv), orders=dict(link.ORDERS)))
    monkeypatch.setattr(link, "ORDERS", dict(link.ORDERS))
    monkeypatch.setattr(link, "OUT", link.OUT)
    monkeypatch.setattr(sys, "argv", list(sys.argv))
    search.run(["--folder", "link_seed1", "--orders", "searched 3", "--layout", "native", "--seed", "1"])
    assert seen["out"] == os.path.join(str(tmp_path), "link_seed1")
    assert seen["argv"][1:4] == ["run", "--code", "bb144"] and "--folder" not in seen["argv"]
    assert seen["orders"]["searched 3"]["bb144"] == (search.order("-514230"), search.order("305142-"))
