# First look ahead to Phase 3

**Replaced by Phase 3** (`das/orders.py`, `scripts/phase3_*.py`, `results/phase3.md`).
The gate order these experiments picked as the best ("small 6") turned out to
be easy to fool on the 144-qubit code: 6 faults are enough, against 10 for the
published order. Use the Phase 3 results, not the numbers in this folder.

Quick experiments run at the end of Phase 2 to decide whether the project is
worth continuing. They are not cleaned up or covered by tests. Run them from
inside this folder; the scoring ones need the `ldpc` package.

- `all_orders.py bb72`: tries every same-length gate order (X and Z orders
  both changed), keeps the valid circuits, and groups their puzzles by size.
  About 3 minutes on 4 cores. Output: `all_orders_bb72.json`.
- `score_small.py`: scores a sample of the smaller-puzzle orders against the
  published one on the 72-qubit code. Output: `score_small_bb72.json`.
- `confirm.py bb72`, `confirm.py bb144shape`, `confirm.py bb144 0.004 "small 6"`:
  re-test of the two best orders with fresh runs, and the same orders on the
  144-qubit code.

Results are in the main README.
