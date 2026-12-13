"""Small linear-algebra helpers over GF(2) (arithmetic modulo 2).

The matrices here are tiny (a few hundred rows and columns), so plain
Gaussian elimination with numpy is fast enough and easy to read.
"""
from __future__ import annotations

import numpy as np


def row_reduce(matrix) -> tuple[np.ndarray, list[int]]:
    """Reduced row-echelon form over GF(2).

    Returns (reduced_rows, pivot_columns). Zero rows are dropped, so the
    number of returned rows equals the rank.
    """
    r_mat = (np.array(matrix, dtype=np.uint8) & 1).copy()
    n_rows, n_cols = r_mat.shape
    pivots: list[int] = []
    row = 0
    for col in range(n_cols):
        if row >= n_rows:
            break
        candidates = np.nonzero(r_mat[row:, col])[0]
        if candidates.size == 0:
            continue
        pivot = row + int(candidates[0])
        if pivot != row:
            r_mat[[row, pivot]] = r_mat[[pivot, row]]
        others = r_mat[:, col].astype(bool)
        others[row] = False
        r_mat[others] ^= r_mat[row]
        pivots.append(col)
        row += 1
    return r_mat[:row], pivots


def rank(matrix) -> int:
    """Rank of a binary matrix over GF(2)."""
    return len(row_reduce(matrix)[1])


def nullspace(matrix) -> np.ndarray:
    """Basis (as rows) of all binary vectors v with matrix @ v = 0 (mod 2)."""
    matrix = np.array(matrix, dtype=np.uint8) & 1
    reduced, pivots = row_reduce(matrix)
    n_cols = matrix.shape[1]
    pivot_set = set(pivots)
    free = [c for c in range(n_cols) if c not in pivot_set]
    basis = np.zeros((len(free), n_cols), dtype=np.uint8)
    for i, free_col in enumerate(free):
        basis[i, free_col] = 1
        for r, pivot_col in enumerate(pivots):
            if reduced[r, free_col]:
                basis[i, pivot_col] = 1
    return basis


def quotient_basis(kernel_of, modulo) -> np.ndarray:
    """Vectors in the null space of `kernel_of` that are independent modulo the rows of `modulo`.

    For a CSS code this gives the logical operators: for example the logical
    X operators are the X-type strings that commute with every Z check
    (kernel of H_Z) but are not products of X checks (rows of H_X).
    """
    modulo = np.array(modulo, dtype=np.uint8) & 1
    chosen = []
    current = modulo
    current_rank = rank(current)
    for vector in nullspace(kernel_of):
        candidate = np.vstack([current, vector])
        candidate_rank = rank(candidate)
        if candidate_rank > current_rank:
            chosen.append(vector)
            current, current_rank = candidate, candidate_rank
    if not chosen:
        return np.zeros((0, modulo.shape[1]), dtype=np.uint8)
    return np.array(chosen, dtype=np.uint8)
