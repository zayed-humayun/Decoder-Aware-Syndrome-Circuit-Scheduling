# Archive

Parts of the project that the final result does not use. Nothing here was deleted; it was moved out of the way so that
the main folders hold only the chain that leads to the results in the top-level `README.md`.

The scripts here were written to run from their old places. To run one again, move it back first (old place in the
table).

| Folder or file | Old place | What it is | Why it is here |
|---|---|---|---|
| `pilot/` | `pilot/` | The two quick experiments that motivated the project | Simplified model; replaced by Phases 1 to 3 |
| `preview_phase3/` | `preview_phase3/` | A first look at gate orders before Phase 3 | Replaced by `das/orders.py` and `scripts/phase3_*.py` |
| `phase7_part1_prophunt_circuits/` | `scripts/phase7_prophunt.py`, `results/phase7_prophunt.*` | Phase 7, part 1: the circuits another group's tool (PropHunt) shipped for its own eight codes, graded with this project's decoder | A side result on other codes; nothing later builds on it. Finding: those circuits fail 1.7 to 3.3 times less often and need 0.85 to 1.08 times the decoder work |
| `small_window_study/` | `results/step1/` | A study of when decoding a few rounds at a time loses accuracy | Exploratory; the final experiments decode whole runs |
| `rescue_probe/` | `results/rescue_probe/` | The quick check made before the rescue stage was built | Replaced by Phase 10 (`scripts/phase10_rescue.py`) |
| `SUMMARY_phases_1_to_8.md` | `SUMMARY.md` | One-page summary written after Phase 8 | Replaced by the top-level `README.md`, which also covers Phases 9 and 10 |

Still in the main folders although the headline results do not need them, because other scripts or tests import them:
the decoding-window code (`das/window.py`, `scripts/phase8_*.py`), the reader for PropHunt's circuits
(`das/prophunt.py`, used by the gate-order search of Phase 7), and the earlier RISC-V decoder variants
(`riscv/minsum_vector.c`, `riscv/minsum_pattern.c`, `riscv/minsum_slide.c`), which the comparison table of Phase 4 runs.
