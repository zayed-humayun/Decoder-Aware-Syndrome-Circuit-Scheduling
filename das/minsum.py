"""The hardware decoder's arithmetic, written in Python as the reference.

This is the min-sum form of belief propagation (BP) with whole numbers only,
exactly as the C decoders in `riscv/` compute it, so their results can be
compared bit for bit.

* Each fault has a starting confidence  round(scale * ln((1-p)/p)),  kept in
  16 bits. Positive means "probably did not happen".
* Messages between detectors and faults are 8-bit, limited to -127..127.
* One pass: every detector sends each of its faults the smallest confidence
  among its *other* faults (with the sign that makes the detector agree with
  what was observed), then every fault adds up what it received.
* Messages are scaled by 1 - 1/2^pass, done with a shift (the "growing"
  damping factor that the decoder scoring found to work best).
* Before each pass the current guess is tested against the observed
  detectors; decoding stops as soon as it fits.
"""
from __future__ import annotations

import numpy as np
import scipy.sparse as sp

MESSAGE_LIMIT = 127


def quantize_priors(priors: np.ndarray, scale: int = 8) -> np.ndarray:
    """Starting confidence of each fault as a whole number (at least 1)."""
    llr = np.rint(scale * np.log((1.0 - priors) / priors))
    return np.clip(llr, 1, 32000).astype(np.int16)


class IntegerMinSum:
    """Whole-number min-sum BP on one decoding puzzle."""

    def __init__(self, check_matrix, confidences: np.ndarray, max_passes: int = 100, limit: int = MESSAGE_LIMIT):
        matrix = sp.csr_matrix(check_matrix)
        matrix.sort_indices()
        if np.any(np.diff(matrix.indptr) == 0):
            raise ValueError("a detector has no fault")
        self.rows, self.cols = matrix.shape
        self.starts = matrix.indptr[:-1].astype(np.int64)
        self.col = matrix.indices.astype(np.int64)
        self.row = np.repeat(np.arange(self.rows), np.diff(matrix.indptr))
        self.confidences = np.asarray(confidences, dtype=np.int64)
        self.max_passes = max_passes
        self.limit = limit

    def decode(self, syndrome: np.ndarray) -> tuple[np.ndarray, int, bool]:
        """Returns (guess: 1 where a fault is believed to have happened, passes used, fits the syndrome)."""
        return self._run(syndrome, None)

    def decode_counting_flips(self, syndrome: np.ndarray) -> tuple[np.ndarray, int, bool, np.ndarray]:
        """Like decode, and also counts for every fault how often its guess changed from one pass to the next.

        Faults whose guess keeps changing are the ones the decoder cannot make up
        its mind about; das/retry.py uses them to choose what to try next.
        """
        flips = np.zeros(self.cols, dtype=np.int32)
        return (*self._run(syndrome, flips), flips)

    def _run(self, syndrome: np.ndarray, flips: np.ndarray | None) -> tuple[np.ndarray, int, bool]:
        syndrome = np.asarray(syndrome).astype(np.int64) & 1
        total = self.confidences.copy()
        message = np.zeros(len(self.col), dtype=np.int64)
        for number in range(1, self.max_passes + 2):
            gathered = total[self.col]
            parity = np.add.reduceat((gathered < 0).astype(np.int64), self.starts) & 1
            if np.array_equal(parity, syndrome):
                return (total < 0).astype(np.uint8), number - 1, True
            if number > self.max_passes:
                break
            # detectors to faults
            value = np.clip(gathered - message, -self.limit, self.limit)
            size = np.abs(value)
            negative = (value < 0).astype(np.int64)
            smallest = np.minimum.reduceat(size, self.starts)
            is_smallest = size == smallest[self.row]
            ties = np.add.reduceat(is_smallest.astype(np.int64), self.starts)
            runner_up = np.minimum.reduceat(np.where(is_smallest, self.limit, size), self.starts)
            second = np.where(ties >= 2, smallest, runner_up)
            out = np.where(is_smallest, second[self.row], smallest[self.row])
            out = out - (out >> min(number, 7))
            sign = (syndrome ^ (np.add.reduceat(negative, self.starts) & 1))[self.row] ^ negative
            message = np.where(sign == 1, -out, out)
            # faults add up
            before = total < 0
            total = self.confidences + np.bincount(self.col, weights=message, minlength=self.cols).astype(np.int64)
            if flips is not None:
                flips += before != (total < 0)
        return (total < 0).astype(np.uint8), self.max_passes, False


def guess_hash(guess: np.ndarray) -> int:
    """A 32-bit fingerprint of a guess (FNV-1a over its 0/1 bytes), the same as in the C code."""
    value = 0x811C9DC5
    for byte in np.asarray(guess, dtype=np.uint8).tolist():
        value = ((value ^ byte) * 0x01000193) & 0xFFFFFFFF
    return value
