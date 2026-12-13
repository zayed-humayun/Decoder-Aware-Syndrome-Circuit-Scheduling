"""Accuracy figures published for the standard check circuit.

Source: Bravyi, Cross, Gambetta, Maslov, Rall, Yoder, "High-threshold and
low-overhead fault-tolerant quantum memory", arXiv:2308.07915v2, Table 1 and
Table 6.

The paper measures the logical error rate per round of checks for physical
error rates p >= 0.001 and summarises it with the fitted curve

    p_L(p) = p^(d_circ / 2) * exp(c0 + c1 * p + c2 * p^2)

The raw data points are not published, so the fitted curve is the reference
used here. It is a summary of their measurements, not the measurements
themselves, and it is only meant for roughly 0.001 <= p <= 0.006.
"""
from __future__ import annotations

import math

# d_circ is the upper bound on the circuit-level distance used in the fit.
PUBLISHED_FIT = {
    "bb72": {"d_circ": 6, "c0": 11.09, "c1": 365.6, "c2": -16088.0},
    "bb90": {"d_circ": 8, "c0": 15.08, "c1": 524.8, "c2": -12670.0},
    "bb108": {"d_circ": 8, "c0": 13.91, "c1": 895.0, "c2": -46137.0},
    "bb144": {"d_circ": 10, "c0": 18.04, "c1": 1337.0, "c2": -96007.0},
    "bb288": {"d_circ": 18, "c0": 32.04, "c1": 3522.0, "c2": -294482.0},
}

# Table 1: pseudo-threshold and logical error rate per round at p = 0.001 and p = 0.0001.
PUBLISHED_TABLE = {
    "bb72": {"pseudo_threshold": 0.0048, "p_l_at_1e-3": 7e-5, "p_l_at_1e-4": 7e-8},
    "bb90": {"pseudo_threshold": 0.0053, "p_l_at_1e-3": 5e-6, "p_l_at_1e-4": 4e-10},
    "bb108": {"pseudo_threshold": 0.0058, "p_l_at_1e-3": 3e-6, "p_l_at_1e-4": 1e-10},
    "bb144": {"pseudo_threshold": 0.0065, "p_l_at_1e-3": 2e-7, "p_l_at_1e-4": 8e-13},
    "bb288": {"pseudo_threshold": 0.0069, "p_l_at_1e-3": 2e-12, "p_l_at_1e-4": 1e-22},
}


def published_logical_error_rate(code_name: str, p: float) -> float:
    """Published logical error rate per round (fitted curve) for the standard circuit."""
    fit = PUBLISHED_FIT[code_name]
    return p ** (fit["d_circ"] / 2) * math.exp(fit["c0"] + fit["c1"] * p + fit["c2"] * p * p)
