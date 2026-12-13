"""The repeating pattern of a decoding puzzle.

A bivariate bicycle code looks the same after shifting everything by one
position in either of its two directions. If the check circuit treats every
check the same way, the decoding puzzle inherits this: shifting all detectors
of a fault gives another fault. The puzzle is then many shifted copies of a
small "base" piece, and a decoder only has to store that base piece.

This module measures how much of that pattern a given puzzle has.
"""
from __future__ import annotations

from .codes import BBCode


def _shift_map(code: BBCode, layers: int, da: int, db: int) -> dict[int, int]:
    n2 = code.n2
    return {
        layer * n2 + check: layer * n2 + code.translate(check, da, db)
        for layer in range(layers)
        for check in range(n2)
    }


def pattern_report(supports: set[frozenset[int]], code: BBCode, layers: int) -> dict:
    """Measure the shift symmetry of a set of detector patterns.

    Returns
    -------
    pattern_kept      fraction of patterns whose two unit shifts are also present
    has_full_pattern  True when that fraction is exactly 1
    base_patterns     number of patterns up to shifts (None without the full pattern)
    base_edges        connections up to shifts (None without the full pattern)
    edges             connections in the whole puzzle
    edges_to_store    base_edges with the full pattern, otherwise edges
    time_pattern_kept fraction of middle-of-the-experiment patterns that reappear one round later
    """
    n2 = code.n2
    generators = [_shift_map(code, layers, 1, 0), _shift_map(code, layers, 0, 1)]
    edges = sum(len(s) for s in supports)

    kept = sum(1 for s in supports if all(frozenset(g[d] for d in s) in supports for g in generators))
    full = bool(supports) and kept == len(supports)

    base_patterns = base_edges = None
    if full:
        seen: set[frozenset[int]] = set()
        base_patterns = base_edges = 0
        for s in supports:
            if s in seen:
                continue
            orbit, stack = {s}, [s]
            while stack:
                current = stack.pop()
                for g in generators:
                    image = frozenset(g[d] for d in current)
                    if image not in orbit:
                        orbit.add(image)
                        stack.append(image)
            seen |= orbit
            base_patterns += 1
            base_edges += len(s)

    bulk = [s for s in supports if min(s) // n2 >= 1 and max(s) // n2 <= layers - 3]
    time_kept = sum(1 for s in bulk if frozenset(d + n2 for d in s) in supports)

    return {
        "pattern_kept": kept / len(supports) if supports else 0.0,
        "has_full_pattern": full,
        "base_patterns": base_patterns,
        "base_edges": base_edges,
        "edges": edges,
        "edges_to_store": base_edges if full else edges,
        "time_pattern_kept": time_kept / len(bulk) if bulk else float("nan"),
    }
