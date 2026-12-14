"""Decoder-aware syndrome circuit scheduling.

What is in it:
- codes, check circuits and decoding puzzles (das.codes, das.circuits, das.puzzle)
- scoring a gate order: decoder effort and accuracy (das.scoring)
- all same-length gate orders (das.orders) and circuit distance (das.distance)
- the puzzle's repeating pattern as a table (das.pattern) and the hardware decoder's arithmetic (das.minsum)
- the custom "torus rotate" instruction's meaning in Python (das.pattern.torus_rotate)
- retries when BP is stuck (das.retry) and rescue for the runs no retry solves (das.rescue)
- PropHunt's circuits (das.prophunt)
- decoding a long experiment one window at a time (das.window)
"""
from .codes import BBCode, CATALOGUE, get_code
from .circuits import (
    NoiseModel,
    RoundSpec,
    PUBLISHED_SX,
    PUBLISHED_SZ,
    PROXIMA_7_SX,
    PROXIMA_7_SZ,
    PROXIMA_8_SX,
    PROXIMA_8_SZ,
    published_round,
    uniform_round,
    layered_round,
    sequential_round,
    memory_circuit,
    is_deterministic,
)
from .puzzle import DecodingPuzzle, Fault, fingerprint_of
from .symmetry import pattern_report
from .scoring import (
    DecoderSettings,
    DecodeStats,
    CircuitScore,
    run_decoding,
    score_circuit,
    wilson_interval,
    per_round,
    either_fails,
)
from .published import PUBLISHED_FIT, PUBLISHED_TABLE, published_logical_error_rate
from .orders import candidate_orders, is_valid_order, order_shape, valid_orders
from .distance import circuit_distance_bound
from .pattern import PatternLayout, pattern_layout, torus_rotate, torus_word
from .minsum import IntegerMinSum, quantize_priors

__all__ = [
    "BBCode", "CATALOGUE", "get_code",
    "NoiseModel", "RoundSpec", "PUBLISHED_SX", "PUBLISHED_SZ",
    "PROXIMA_7_SX", "PROXIMA_7_SZ", "PROXIMA_8_SX", "PROXIMA_8_SZ",
    "published_round", "uniform_round", "layered_round", "sequential_round", "memory_circuit", "is_deterministic",
    "DecodingPuzzle", "Fault", "fingerprint_of", "pattern_report",
    "DecoderSettings", "DecodeStats", "CircuitScore", "run_decoding", "score_circuit",
    "wilson_interval", "per_round", "either_fails",
    "PUBLISHED_FIT", "PUBLISHED_TABLE", "published_logical_error_rate",
    "candidate_orders", "is_valid_order", "order_shape", "valid_orders", "circuit_distance_bound",
    "PatternLayout", "pattern_layout", "torus_rotate", "torus_word", "IntegerMinSum", "quantize_priors",
]
