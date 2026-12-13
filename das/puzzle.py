"""The decoding puzzle that a check circuit hands to the decoder.

A noisy circuit has many places where a single thing can go wrong (a
"fault"). Each fault flips a particular set of detectors and possibly some
logical observables. Faults that flip exactly the same things are merged.

The puzzle is the list of distinct faults. Written as a matrix it has one row
per detector and one column per fault: this is the matrix a belief-propagation
decoder works on, and its size and structure are the "decoder workload" this
project measures.
"""
from __future__ import annotations

import collections
import hashlib
from dataclasses import dataclass

import numpy as np
import scipy.sparse as sp
import stim

from .codes import BBCode


@dataclass(frozen=True)
class Fault:
    detectors: frozenset[int]
    observables: frozenset[int]
    probability: float


@dataclass
class DecodingPuzzle:
    n_detectors: int
    n_observables: int
    faults: list[Fault]
    checks_per_layer: int
    layers: int

    # ----- construction ------------------------------------------------------
    @classmethod
    def from_circuit(cls, circuit: stim.Circuit, code: BBCode | None = None, *, checks_per_layer: int | None = None) -> "DecodingPuzzle":
        """The puzzle of a memory experiment. Give the code, or for other codes the number of checks watched per round."""
        if checks_per_layer is None:
            checks_per_layer = code.n2
        dem = circuit.detector_error_model(decompose_errors=False)
        faults: list[Fault] = []
        for instruction in dem.flattened():
            if instruction.type != "error":
                continue
            targets = instruction.targets_copy()
            detectors = frozenset(t.val for t in targets if t.is_relative_detector_id())
            observables = frozenset(t.val for t in targets if t.is_logical_observable_id())
            faults.append(Fault(detectors, observables, float(instruction.args_copy()[0])))
        n_detectors = dem.num_detectors
        if n_detectors % checks_per_layer:
            raise ValueError("number of detectors is not a multiple of the number of checks")
        return cls(n_detectors, dem.num_observables, faults, checks_per_layer, n_detectors // checks_per_layer)

    # ----- matrices ------------------------------------------------------------
    def check_matrix(self) -> sp.csc_matrix:
        """Detectors (rows) by faults (columns)."""
        rows = [d for fault in self.faults for d in sorted(fault.detectors)]
        cols = [j for j, fault in enumerate(self.faults) for _ in fault.detectors]
        data = np.ones(len(rows), dtype=np.uint8)
        return sp.csc_matrix((data, (rows, cols)), shape=(self.n_detectors, len(self.faults)))

    def observable_matrix(self) -> sp.csc_matrix:
        """Logical observables (rows) by faults (columns)."""
        rows = [o for fault in self.faults for o in sorted(fault.observables)]
        cols = [j for j, fault in enumerate(self.faults) for _ in fault.observables]
        data = np.ones(len(rows), dtype=np.uint8)
        return sp.csc_matrix((data, (rows, cols)), shape=(self.n_observables, len(self.faults)))

    def priors(self) -> np.ndarray:
        """Probability of each fault."""
        return np.array([fault.probability for fault in self.faults])

    def save(self, path: str) -> None:
        """Save the matrices and priors to a compressed .npz file."""
        h, obs = self.check_matrix().tocoo(), self.observable_matrix().tocoo()
        np.savez_compressed(
            path,
            h_row=h.row, h_col=h.col, l_row=obs.row, l_col=obs.col, priors=self.priors(),
            shape=np.array([self.n_detectors, self.n_observables, len(self.faults)]),
            layout=np.array([self.checks_per_layer, self.layers]),
        )

    # ----- structure -----------------------------------------------------------
    def detector_supports(self) -> set[frozenset[int]]:
        """The distinct detector patterns (what the decoder can actually tell apart)."""
        return {fault.detectors for fault in self.faults if fault.detectors}

    def stats(self) -> dict:
        supports = self.detector_supports()
        row_weight = collections.Counter(d for s in supports for d in s)
        per_layer = []
        for layer in range(self.layers):
            base = layer * self.checks_per_layer
            per_layer.append(sorted({row_weight[base + c] for c in range(self.checks_per_layer)}))
        return {
            "detectors": self.n_detectors,
            "faults": len(self.faults),
            "distinct_patterns": len(supports),
            "undetectable_faults": sum(1 for f in self.faults if not f.detectors),
            "edges": sum(len(s) for s in supports),
            "max_row_weight": max(row_weight.values(), default=0),
            "max_col_weight": max((len(s) for s in supports), default=0),
            "row_weight_first_layer": per_layer[0],
            "row_weight_middle_layer": per_layer[len(per_layer) // 2],
            "row_weight_last_layer": per_layer[-1],
            "col_weight_histogram": dict(sorted(collections.Counter(len(s) for s in supports).items())),
        }

    def fingerprint(self) -> str:
        """A short hash of the set of detector patterns, to compare two puzzles exactly."""
        return fingerprint_of(self.detector_supports())


def fingerprint_of(supports) -> str:
    lines = sorted(",".join(str(d) for d in sorted(s)) for s in supports)
    return hashlib.sha256("\n".join(lines).encode()).hexdigest()
