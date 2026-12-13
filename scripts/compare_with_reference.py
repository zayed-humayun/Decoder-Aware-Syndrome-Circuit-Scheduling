"""Compare our generated puzzle for the 144-qubit code with a published matrix.

Usage:
    python scripts/compare_with_reference.py path/to/Hmatrixn144.h

The file is the 936 x 8784 matrix from the repository
github.com/ikerferand/QLDPC-Min-Sum-Decoder (folder 936x8784). It is not
copied into this project; download it yourself if you want to rerun this.
The comparison is exact: every column of one matrix must appear in the other.
"""
import collections
import re
import sys

sys.path.insert(0, __file__.rsplit("/scripts/", 1)[0])
from das import DecodingPuzzle, NoiseModel, fingerprint_of, get_code, memory_circuit, published_round  # noqa: E402


def read_reference(path: str) -> set[frozenset[int]]:
    text = open(path).read()
    lengths = [int(v) for v in re.search(r"h_lengths\[\d+\]\s*=\s*\{([^}]*)\}", text).group(1).split(",")]
    body = re.search(r"h_indices\[\d+\]\[\d+\]\s*=\s*\{(.*?)\};", text, re.S).group(1)
    rows = [[int(v) for v in row.split(",") if v.strip()] for row in re.findall(r"\{([^{}]*)\}", body)]
    columns = collections.defaultdict(set)
    for r, row in enumerate(rows):
        for c in row[: lengths[r]]:
            columns[c].add(r)
    return {frozenset(s) for s in columns.values()}


def main() -> None:
    reference = read_reference(sys.argv[1])
    code = get_code("bb144")
    print(f"reference: {len(reference)} columns, {sum(map(len, reference))} connections, fingerprint {fingerprint_of(reference)[:16]}")
    for basis in ("X", "Z"):
        circuit = memory_circuit(code, published_round(code), rounds=12, noise=NoiseModel.uniform(0.003), basis=basis)
        ours = DecodingPuzzle.from_circuit(circuit, code).detector_supports()
        print(
            f"ours, basis {basis}: {len(ours)} columns, {sum(map(len, ours))} connections, "
            f"fingerprint {fingerprint_of(ours)[:16]} -> identical to reference: {ours == reference} "
            f"(shared {len(ours & reference)}, only ours {len(ours - reference)}, only reference {len(reference - ours)})"
        )


if __name__ == "__main__":
    main()
