"""The repeating pattern of a decoding puzzle, written out for a decoder to use.

`das.symmetry` measures how much of the code's shift pattern a puzzle keeps.
This module goes one step further for puzzles that keep all of it: it
re-numbers the faults so that the whole puzzle is described by a small table.

Numbering
---------
* A code with l x m positions has N = l*m shifts ("lanes").
* Detector  layer*N + position  is lane `position` of row class `layer`
  (this is already the numbering used everywhere else).
* Faults are re-numbered as  class*N + lane : lane g of a class is its first
  fault shifted by g.

Then every connection of the puzzle belongs to one of a few *edge classes*
(row class, fault class, shift): row lane p of the row class is connected to
fault lane p + shift of the fault class, for all p at once. A vector
processor can treat one edge class as one vector operation on N lanes.
"""
from __future__ import annotations

from dataclasses import dataclass

import numpy as np
import scipy.sparse as sp

from .codes import BBCode
from .puzzle import DecodingPuzzle


@dataclass
class PatternLayout:
    lanes: int                    # N = l*m
    row_classes: int              # detector layers
    col_classes: int              # fault classes
    col_order: np.ndarray         # col_order[new fault number] = old fault number
    priors: np.ndarray            # one prior per fault class
    edge_row_class: np.ndarray    # per edge class, sorted by row class
    edge_col_class: np.ndarray
    edge_shift: np.ndarray        # index into `shifts`
    shifts: np.ndarray            # table: shifts[s][p] = lane p moved by shift s
    inverse_shift: np.ndarray     # inverse_shift[s] = index of the opposite shift
    grid: tuple = (0, 0)          # (l, m): lane p sits at row p // m, column p % m of an l-by-m grid
    shift_steps: np.ndarray | None = None  # shift_steps[s] = (a, b): shift s moves a rows and b columns

    @property
    def edge_classes(self) -> int:
        return len(self.edge_row_class)

    def check_matrix(self) -> sp.csr_matrix:
        """The whole puzzle rebuilt from the small table (faults in the new numbering)."""
        n = self.lanes
        lane = np.arange(n)
        rows = np.concatenate([r * n + lane for r in self.edge_row_class])
        cols = np.concatenate([c * n + self.shifts[s] for c, s in zip(self.edge_col_class, self.edge_shift)])
        data = np.ones(len(rows), dtype=np.uint8)
        matrix = sp.csr_matrix((data, (rows, cols)), shape=(self.row_classes * n, self.col_classes * n))
        matrix.sort_indices()
        return matrix

    def table_bytes(self) -> int:
        """Bytes a decoder needs to describe the puzzle's connections with this layout."""
        per_edge_class = 2 + 1  # fault class (16 bits) and shift number (8 bits)
        return self.edge_classes * per_edge_class + self.shifts.size * 2


def pattern_layout(puzzle: DecodingPuzzle, code: BBCode) -> PatternLayout:
    """Find the fault classes and edge classes of a puzzle that keeps the full shift pattern.

    Raises ValueError if the puzzle does not have the pattern (for example
    when each check uses its own gate order).
    """
    n = code.n2
    if puzzle.checks_per_layer != n:
        raise ValueError("the puzzle does not have one detector per check and layer")
    moved = np.array([[code.translate(p, *code.position(g)) for p in range(n)] for g in range(n)])  # moved[g][p] = p + g

    by_support: dict[frozenset[int], int] = {}
    for j, fault in enumerate(puzzle.faults):
        if not fault.detectors:
            raise ValueError("a fault sets off no detector")
        if fault.detectors in by_support:
            raise ValueError("two faults set off the same detectors")
        by_support[fault.detectors] = j

    def shifted(detectors: frozenset[int], g: int) -> frozenset[int]:
        return frozenset((d // n) * n + int(moved[g][d % n]) for d in detectors)

    col_order: list[int] = []
    priors: list[float] = []
    class_supports: list[list[int]] = []
    placed: set[int] = set()
    for j, fault in enumerate(puzzle.faults):
        if j in placed:
            continue
        members = []
        for g in range(n):
            image = by_support.get(shifted(fault.detectors, g))
            if image is None:
                raise ValueError("the puzzle does not keep the shift pattern")
            members.append(image)
        if len(set(members)) != n or placed.intersection(members):
            raise ValueError("a fault is unchanged by some shift; this layout does not cover that case")
        probabilities = [puzzle.faults[i].probability for i in members]
        if max(probabilities) - min(probabilities) > 1e-9 * max(probabilities):
            raise ValueError("faults of one class have different probabilities")
        placed.update(members)
        col_order.extend(members)
        priors.append(fault.probability)
        class_supports.append(sorted(fault.detectors))

    # Edge classes: the first fault of class c sets off detector (layer, position q).
    # Then row lane p of that layer is connected to fault lane p - q.
    opposite = np.array([code.index(-code.position(g)[0], -code.position(g)[1]) for g in range(n)])
    edges = sorted((d // n, c, int(opposite[d % n])) for c, support in enumerate(class_supports) for d in support)
    used = sorted({g for _, _, g in edges} | {int(opposite[g]) for _, _, g in edges})
    number = {g: s for s, g in enumerate(used)}
    return PatternLayout(
        lanes=n,
        row_classes=puzzle.layers,
        col_classes=len(priors),
        col_order=np.array(col_order),
        priors=np.array(priors),
        edge_row_class=np.array([r for r, _, _ in edges]),
        edge_col_class=np.array([c for _, c, _ in edges]),
        edge_shift=np.array([number[g] for _, _, g in edges]),
        shifts=moved[used],
        inverse_shift=np.array([number[int(opposite[g])] for g in used]),
        grid=(code.l, code.m),
        shift_steps=np.array([code.position(g) for g in used]),
    )


def torus_rotate(values: np.ndarray, grid: tuple, step: tuple) -> np.ndarray:
    """What the custom "torus rotate" instruction does (riscv/spike_ext/torus_ext.cc).

    The lanes are an l-by-m grid, row by row. Lane (i, j) of the result is lane
    ((i + a) mod l, (j + b) mod m) of the input, for step = (a, b).
    """
    l, m = grid
    a, b = step
    lane = np.arange(l * m)
    return np.asarray(values)[((lane // m + a) % l) * m + (lane % m + b) % m]


def torus_word(grid: tuple, step: tuple) -> int:
    """The instruction's operand: a | b << 8 | l << 16 | m << 24."""
    l, m = grid
    a, b = step
    if not (0 < l < 256 and 0 < m < 256):
        raise ValueError("the grid does not fit in 8 bits per side")
    return int(a % l) | int(b % m) << 8 | l << 16 | m << 24
