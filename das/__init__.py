"""Decoder-aware syndrome circuit scheduling.

Phase 1: check circuits and decoding puzzles. Phase 2: scoring (decoder effort and accuracy).
Phase 3: all same-length gate orders (das.orders) and circuit distance (das.distance).
Phase 4: the puzzle's repeating pattern as a table (das.pattern) and the hardware decoder's arithmetic (das.minsum).
Phase 5: the custom "torus rotate" instruction's meaning in Python (das.pattern.torus_rotate).
Phase 6: retries when BP is stuck (das.retry). Phase 7: PropHunt's circuits (das.prophunt).
Phase 8: decoding a long experiment one window at a time, with the clean-up step or with BP and retries only (das.window).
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
