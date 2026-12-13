"""Where do a circuit's two-round errors come from?  Switch on one error source at a time."""
import sys
import numpy as np
sys.path.insert(0, "/home/user/decoder-aware-scheduling")
from das import DecodingPuzzle, NoiseModel, get_code, memory_circuit, uniform_round
from spill_lib import NAMED

def amounts(code, sx, sz, noise, rounds=6):
    one = two = 0.0
    for basis in "XZ":
        puzzle = DecodingPuzzle.from_circuit(memory_circuit(code, uniform_round(code, sx, sz), rounds, noise, basis), code)
        H = puzzle.check_matrix().tocsc(); pri = np.asarray(puzzle.priors())
        for j in range(H.shape[1]):
            layers = H.indices[H.indptr[j]:H.indptr[j + 1]] // code.n2
            if len(layers) and layers.max() > layers.min(): two += pri[j]
            else: one += pri[j]
    return one / rounds, two / rounds

code = get_code("bb72"); p = 0.003
SOURCES = {"gates (CNOT)": NoiseModel(p, 0, 0, 0), "waiting, data qubits": NoiseModel(0, p, 0, 0, idle_on="data"),
           "waiting, check qubits": NoiseModel(0, p, 0, 0, idle_on="checks"), "reset": NoiseModel(0, 0, p, 0), "measurement": NoiseModel(0, 0, 0, p)}
for name in ("IBM", "repaired", "Proxima-8"):
    sx, sz = NAMED[name]
    total = amounts(code, sx, sz, NoiseModel.uniform(p))
    print(f"{name}: two-round amount {total[1]:.3f}, one-round {total[0]:.3f}")
    for label, noise in SOURCES.items():
        one, two = amounts(code, sx, sz, noise)
        print(f"   {label:22} two-round {two:.3f} ({100 * two / total[1]:4.1f}% of the two-round amount)   one-round {one:.3f}")
