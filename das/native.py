"""A fast copy of the whole-number decoder for this computer.

`das/minsum.py` is the reference and is slow (a few thousandths of a second
per pass on the larger puzzles). The retry and window studies run millions of passes,
so the same arithmetic is also written in plain C (`das/native/minsum_native.c`),
compiled on first use with the system C compiler and called from Python.

`fast_minsum(...)` returns the C version when a compiler is available and the
Python reference otherwise. Both give identical answers.
"""
from __future__ import annotations

import ctypes
import hashlib
import os
import shutil
import subprocess

import numpy as np
import scipy.sparse as sp

from .minsum import MESSAGE_LIMIT, IntegerMinSum

_HERE = os.path.join(os.path.dirname(os.path.abspath(__file__)), "native")
_SOURCE = os.path.join(_HERE, "minsum_native.c")
_LIBRARY: list = []  # [ctypes library or None], filled on first use


def _library():
    if _LIBRARY:
        return _LIBRARY[0]
    library = None
    compiler = shutil.which(os.environ.get("CC", "cc"))
    if compiler and os.path.exists(_SOURCE):
        with open(_SOURCE, "rb") as handle:
            tag = hashlib.sha256(handle.read()).hexdigest()[:12]
        folder = os.environ.get("DAS_NATIVE_DIR", os.path.join(_HERE, "build"))
        path = os.path.join(folder, f"minsum_native_{tag}.so")
        try:
            if not os.path.exists(path):
                os.makedirs(folder, exist_ok=True)
                temporary = f"{path}.{os.getpid()}.tmp"
                subprocess.run([compiler, "-O2", "-shared", "-fPIC", _SOURCE, "-o", temporary], check=True, capture_output=True)
                os.replace(temporary, path)
            library = ctypes.CDLL(path)
            library.das_minsum_decode.restype = ctypes.c_int
        except (OSError, subprocess.CalledProcessError):
            library = None
    _LIBRARY.append(library)
    return library


def native_available() -> bool:
    return _library() is not None


class NativeMinSum:
    """Same answers as das.minsum.IntegerMinSum, computed by the C code."""

    def __init__(self, check_matrix, confidences: np.ndarray, max_passes: int = 100, limit: int = MESSAGE_LIMIT):
        library = _library()
        if library is None:
            raise RuntimeError("no C compiler: use das.minsum.IntegerMinSum")
        matrix = sp.csr_matrix(check_matrix)
        matrix.sort_indices()
        if np.any(np.diff(matrix.indptr) == 0):
            raise ValueError("a detector has no fault")
        self.rows, self.cols = matrix.shape
        self.max_passes = max_passes
        self.limit = limit
        self._decode = library.das_minsum_decode
        self._row_ptr = np.ascontiguousarray(matrix.indptr, dtype=np.int32)
        self._col = np.ascontiguousarray(matrix.indices, dtype=np.int32)
        self._llr = np.ascontiguousarray(confidences, dtype=np.int16)
        self._total = np.zeros(self.cols, dtype=np.int32)
        self._message = np.zeros(len(self._col), dtype=np.int32)

    def decode(self, syndrome: np.ndarray, max_passes: int | None = None) -> tuple[np.ndarray, int, bool]:
        return self._run(syndrome, None, max_passes)

    def decode_counting_flips(self, syndrome: np.ndarray, max_passes: int | None = None):
        flips = np.zeros(self.cols, dtype=np.int32)
        return (*self._run(syndrome, flips, max_passes), flips)

    def _run(self, syndrome, flips, max_passes):
        syndrome = np.ascontiguousarray(np.asarray(syndrome).astype(np.uint8) & 1)
        guess = np.zeros(self.cols, dtype=np.uint8)
        converged = ctypes.c_int32(0)
        pointer = lambda array: array.ctypes.data_as(ctypes.c_void_p)  # noqa: E731
        passes = self._decode(
            ctypes.c_int(self.rows), ctypes.c_int(self.cols), pointer(self._row_ptr), pointer(self._col), pointer(self._llr),
            pointer(syndrome), ctypes.c_int(self.max_passes if max_passes is None else max_passes), ctypes.c_int(self.limit),
            pointer(guess), pointer(flips) if flips is not None else None, ctypes.byref(converged),
            pointer(self._total), pointer(self._message),
        )
        return guess, int(passes), bool(converged.value)


class _Reference(IntegerMinSum):
    """The Python reference with the same optional `max_passes` argument as NativeMinSum."""

    def decode(self, syndrome, max_passes=None):
        return self._with(max_passes, super().decode, syndrome)

    def decode_counting_flips(self, syndrome, max_passes=None):
        return self._with(max_passes, super().decode_counting_flips, syndrome)

    def _with(self, max_passes, function, syndrome):
        if max_passes is None:
            return function(syndrome)
        kept, self.max_passes = self.max_passes, max_passes
        try:
            return function(syndrome)
        finally:
            self.max_passes = kept


def fast_minsum(check_matrix, confidences: np.ndarray, max_passes: int = 100, limit: int = MESSAGE_LIMIT, native: bool | None = None):
    """The whole-number decoder: the C version if it can be built, else the Python reference.

    native=True insists on the C version, native=False on the Python one.
    """
    if native is None:
        native = native_available()
    if native:
        return NativeMinSum(check_matrix, confidences, max_passes, limit)
    return _Reference(check_matrix, confidences, max_passes, limit)
