"""Bivariate bicycle (BB) quantum LDPC codes.

A BB code is defined by two small polynomials A and B in two variables x and y
with x^l = 1 and y^m = 1 (Bravyi et al., arXiv:2308.07915, Section 4):

    A = A1 + A2 + A3        B = B1 + B2 + B3

Each term is a monomial x^i y^j. The code has n = 2*l*m data qubits, split into
a "left" and a "right" block of l*m qubits each, and l*m checks of each type.

Indexing used everywhere in this project
----------------------------------------
* A position (a, b) with 0 <= a < l and 0 <= b < m has index a*m + b.
* Left data qubits are 0 .. l*m-1, right data qubits are l*m .. 2*l*m-1.
* Every check touches six data qubits. We call them "directions" 0..5, in the
  same order as the reference implementation that accompanies the paper:
      X check: 0,1,2 = left  qubits via A1,A2,A3;  3,4,5 = right qubits via B1,B2,B3
      Z check: 0,1,2 = left  qubits via B1,B2,B3;  3,4,5 = right qubits via A1,A2,A3
"""
from __future__ import annotations

from dataclasses import dataclass
from functools import cached_property

import numpy as np

from . import gf2

Term = tuple[int, int]  # (i, j) meaning the monomial x^i * y^j


@dataclass(frozen=True)
class BBCode:
    name: str
    l: int
    m: int
    a_terms: tuple[Term, Term, Term]
    b_terms: tuple[Term, Term, Term]
    published_distance: int | None = None  # taken from the paper, not re-computed here

    # ----- sizes -----------------------------------------------------------
    @property
    def n2(self) -> int:
        """Number of checks of each type (also the size of each data block)."""
        return self.l * self.m

    @property
    def n(self) -> int:
        """Number of data qubits."""
        return 2 * self.n2

    # ----- geometry --------------------------------------------------------
    def index(self, a: int, b: int) -> int:
        return (a % self.l) * self.m + (b % self.m)

    def position(self, index: int) -> tuple[int, int]:
        return divmod(index, self.m)

    def translate(self, index: int, da: int, db: int) -> int:
        """Shift a check (or block position) by (da, db) on the l-by-m torus."""
        a, b = self.position(index)
        return self.index(a + da, b + db)

    def x_support(self, check: int) -> list[int]:
        """The six data qubits of X check `check`, in direction order 0..5."""
        a, b = self.position(check)
        left = [self.index(a + i, b + j) for i, j in self.a_terms]
        right = [self.n2 + self.index(a + i, b + j) for i, j in self.b_terms]
        return left + right

    def z_support(self, check: int) -> list[int]:
        """The six data qubits of Z check `check`, in direction order 0..5."""
        a, b = self.position(check)
        left = [self.index(a - i, b - j) for i, j in self.b_terms]
        right = [self.n2 + self.index(a - i, b - j) for i, j in self.a_terms]
        return left + right

    # ----- check matrices and logical operators -----------------------------
    @cached_property
    def hx(self) -> np.ndarray:
        h = np.zeros((self.n2, self.n), dtype=np.uint8)
        for check in range(self.n2):
            for q in self.x_support(check):
                h[check, q] ^= 1
        return h

    @cached_property
    def hz(self) -> np.ndarray:
        h = np.zeros((self.n2, self.n), dtype=np.uint8)
        for check in range(self.n2):
            for q in self.z_support(check):
                h[check, q] ^= 1
        return h

    @cached_property
    def k(self) -> int:
        """Number of logical qubits."""
        return self.n - gf2.rank(self.hx) - gf2.rank(self.hz)

    @cached_property
    def logical_x(self) -> np.ndarray:
        """k logical X operators (rows): commute with all Z checks, not X stabilisers."""
        return gf2.quotient_basis(kernel_of=self.hz, modulo=self.hx)

    @cached_property
    def logical_z(self) -> np.ndarray:
        """k logical Z operators (rows): commute with all X checks, not Z stabilisers."""
        return gf2.quotient_basis(kernel_of=self.hx, modulo=self.hz)

    def __str__(self) -> str:
        d = self.published_distance if self.published_distance is not None else "?"
        return f"[[{self.n},{self.k},{d}]]"


def _bb(name, l, m, a, b, distance):
    (a1, a2, a3), (b1, b2, b3) = a, b
    # A = x^a1 + y^a2 + y^a3      B = y^b1 + x^b2 + x^b3
    return BBCode(name, l, m, ((a1, 0), (0, a2), (0, a3)), ((0, b1), (b2, 0), (b3, 0)), distance)


# Parameters from Table 3 of arXiv:2308.07915 (also listed in the authors' reference script).
CATALOGUE: dict[str, BBCode] = {
    "bb72": _bb("bb72", 6, 6, (3, 1, 2), (3, 1, 2), 6),
    "bb90": _bb("bb90", 15, 3, (9, 1, 2), (0, 2, 7), 10),
    "bb108": _bb("bb108", 9, 6, (3, 1, 2), (3, 1, 2), 10),
    "bb144": _bb("bb144", 12, 6, (3, 1, 2), (3, 1, 2), 12),
    "bb288": _bb("bb288", 12, 12, (3, 2, 7), (3, 1, 2), 18),
}


def get_code(name: str) -> BBCode:
    try:
        return CATALOGUE[name]
    except KeyError:
        raise KeyError(f"unknown code {name!r}; choose from {sorted(CATALOGUE)}") from None
