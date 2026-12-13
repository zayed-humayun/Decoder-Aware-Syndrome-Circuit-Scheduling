"""Phase 2 side check: does stopping BP early change the accuracy?

The published simulations let BP run for up to 10,000 passes before the OSD
step; this project stops at 1,000 to save time. This decodes the same
simulated runs with limits of 100, 1,000 and 10,000 passes and prints the
failure counts.

Usage:
    python scripts/phase2_bp_limit_check.py                      # 72-qubit code, p = 0.005 (about 10 minutes on 4 cores)
    python scripts/phase2_bp_limit_check.py bb72 0.003 6000      # code, error rate, shots per experiment
"""
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
from das import DecoderSettings, DecodingPuzzle, NoiseModel, get_code, memory_circuit, published_round, run_decoding  # noqa: E402


def main() -> None:
    name = sys.argv[1] if len(sys.argv) > 1 else "bb72"
    p = float(sys.argv[2]) if len(sys.argv) > 2 else 0.005
    shots = int(sys.argv[3]) if len(sys.argv) > 3 else 6000
    code = get_code(name)
    for basis in "XZ":
        circuit = memory_circuit(code, published_round(code), code.published_distance, NoiseModel.uniform(p), basis)
        puzzle = DecodingPuzzle.from_circuit(circuit, code)
        for limit in (100, 1000, 10000):
            stats = run_decoding(circuit, puzzle, DecoderSettings(max_iter=limit), shots=shots, workers=os.cpu_count() or 1, seed=4242)
            low, high = stats.failure_interval()
            print(
                f"{code} p={p} {basis} experiment, BP limit {limit:6d}: {stats.failures} failures in {stats.shots} runs "
                f"= {stats.failure_rate:.4f} ({low:.4f} to {high:.4f}); BP solved {stats.solved_by_bp() * 100:.1f}% alone",
                flush=True,
            )


if __name__ == "__main__":
    main()
