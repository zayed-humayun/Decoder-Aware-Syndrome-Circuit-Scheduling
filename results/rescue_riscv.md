# The rescue stage on RISC-V

Until here the rescue stage ran in Python only, and its time on the chips was an estimate ("priced as retry passes").
It is now built for RISC-V vectors (`riscv/minsum_rescue.c`, on top of the retry decoder of the retry study), checked bit for bit
against the Python reference (`das/rescue.py`, `decode_as_chip`) and priced instruction by instruction like the retry decoder.

What the vector code does: it keeps every failed guess as bits; before a rescue stage it computes each kept guess's leftover
(what the guess does not explain) with one sweep over the checks; it then runs the chains side by side in the lanes of the
retry batches (the first run's own guess alone runs in the first run's lanes), drops a chain whose leftover has been seen
before, and adds the guesses of a chain together when it fits. Only the rule "first answer" is built.

## 1. Same answers as the reference

Every test decode is a stored run of the time-limit study, simulated again from its seed. A run agrees when the answer, the retry or chain
that gave it, the stage and round, and every batch and pass count equal the reference's. Run under QEMU.

| code | vector bits | register group × side by side | policies | decodes checked | disagreements |
|---|---|---|---|---|---|
| 144-qubit code | 256 | 4×1 | both, early, end | 48 | 0 |
| 144-qubit code | 1024 | 4×7 | both, early, end | 48 | 0 |
| 72-qubit code | 128 | 4×1 | both, early, end | 54 | 0 |
| 72-qubit code | 256 | 2×1, 4×3 | both, early, end | 108 | 0 |
| 72-qubit code | 512 | 1×1, 2×3, 4×7 | both, early, end | 162 | 0 |
| 72-qubit code | 1024 | 1×1, 1×3, 2×7, 4×14 | both, early, end | 216 | 0 |

Test cases per code: 144-qubit code: 4 × rescue answers in its first leftover run, 3 × rescue answers in a later leftover run, 2 × nothing answers, 4 × a retry would answer, 2 × BP answers, 1 × no detector fired; 72-qubit code: 4 × rescue answers in its first leftover run, 3 × rescue answers in a later leftover run, 8 × a retry would answer, 2 × BP answers, 1 × no detector fired.

## 2. What it costs, against what the tables charged

A few decodes of each kind were logged under Spike, every executed instruction priced with the measured timings of the chip
(`data/rvv_timings.json`). "Charged" is what the time tables of the rescue study assumed for the same decode: a pass of a chain
costs what a pass of a retry costs, a leftover run of the first guess alone costs what a first-run pass costs.

| code | chip, side by side | policy | test case | rescue stage measured | charged | measured ÷ charged | rest of the decode measured | charged |
|---|---|---|---|---|---|---|---|---|
| 144-qubit code | SpacemiT A100 (1024 bits), 7 | rescue at the end | rescue answers in its first leftover run | 7.44 ms | 7.43 ms | 100% | 102.37 ms | 102.36 ms |
| 144-qubit code | SpacemiT A100 (1024 bits), 7 | rescue at the end | rescue answers in its first leftover run | 11.47 ms | 11.50 ms | 100% | 102.37 ms | 102.36 ms |
| 144-qubit code | SpacemiT A100 (1024 bits), 7 | rescue at the end | rescue answers in a later leftover run | 259.33 ms | 260.23 ms | 100% | 102.37 ms | 102.36 ms |
| 144-qubit code | SpacemiT A100 (1024 bits), 7 | early and at the end | rescue answers in its first leftover run | 7.27 ms | 7.47 ms | 97% | 10.23 ms | 10.23 ms |
| 144-qubit code | SpacemiT A100 (1024 bits), 7 | early and at the end | rescue answers in its first leftover run | 9.31 ms | 9.59 ms | 97% | 16.81 ms | 16.81 ms |
| 144-qubit code | SpacemiT A100 (1024 bits), 7 | early and at the end | rescue answers in a later leftover run | 281.54 ms | 282.98 ms | 99% | 102.37 ms | 102.36 ms |
| 144-qubit code | SpacemiT A100 (1024 bits), 7 | early and at the end | a retry would answer | 1.83 ms | 1.94 ms | 94% | 3.65 ms | 3.65 ms |
| 144-qubit code | SpacemiT A100 (1024 bits), 7 | early and at the end | a retry would answer | 0.17 ms | 0.20 ms | 85% | 3.65 ms | 3.65 ms |
| 72-qubit code | SpacemiT A100 (1024 bits), 14 | rescue at the end | rescue answers in its first leftover run | 7.56 ms | 7.58 ms | 100% | 15.06 ms | 15.07 ms |
| 72-qubit code | SpacemiT A100 (1024 bits), 14 | rescue at the end | rescue answers in its first leftover run | 0.25 ms | 0.26 ms | 97% | 15.06 ms | 15.07 ms |
| 72-qubit code | SpacemiT A100 (1024 bits), 14 | rescue at the end | rescue answers in a later leftover run | 22.83 ms | 22.91 ms | 100% | 15.06 ms | 15.07 ms |
| 72-qubit code | SpacemiT A100 (1024 bits), 14 | rescue at the end | rescue answers in a later leftover run | 22.29 ms | 22.37 ms | 100% | 15.06 ms | 15.07 ms |
| 72-qubit code | SpacemiT A100 (1024 bits), 14 | early and at the end | rescue answers in its first leftover run | 3.00 ms | 3.11 ms | 97% | 5.14 ms | 5.14 ms |
| 72-qubit code | SpacemiT A100 (1024 bits), 14 | early and at the end | rescue answers in its first leftover run | 0.64 ms | 0.69 ms | 93% | 1.83 ms | 1.83 ms |
| 72-qubit code | SpacemiT A100 (1024 bits), 14 | early and at the end | rescue answers in a later leftover run | 3.82 ms | 3.92 ms | 97% | 5.14 ms | 5.14 ms |
| 72-qubit code | SpacemiT A100 (1024 bits), 14 | early and at the end | rescue answers in a later leftover run | 4.15 ms | 4.25 ms | 98% | 5.14 ms | 5.14 ms |
| 72-qubit code | SpacemiT A100 (1024 bits), 14 | early and at the end | a retry would answer | 0.31 ms | 0.34 ms | 93% | 1.83 ms | 1.83 ms |
| 72-qubit code | SpacemiT A100 (1024 bits), 14 | early and at the end | a retry would answer | 0.80 ms | 0.85 ms | 94% | 1.83 ms | 1.83 ms |
| 72-qubit code | SpacemiT X60 (256 bits), 3 | rescue at the end | rescue answers in its first leftover run | 35.20 ms | 35.30 ms | 100% | 45.48 ms | 45.49 ms |
| 72-qubit code | SpacemiT X60 (256 bits), 3 | rescue at the end | rescue answers in its first leftover run | 4.41 ms | 4.41 ms | 100% | 45.48 ms | 45.49 ms |
| 72-qubit code | SpacemiT X60 (256 bits), 3 | rescue at the end | rescue answers in a later leftover run | 84.64 ms | 84.96 ms | 100% | 45.48 ms | 45.49 ms |
| 72-qubit code | SpacemiT X60 (256 bits), 3 | rescue at the end | rescue answers in a later leftover run | 75.84 ms | 76.11 ms | 100% | 45.48 ms | 45.49 ms |
| 72-qubit code | SpacemiT X60 (256 bits), 3 | early and at the end | rescue answers in its first leftover run | 5.89 ms | 6.10 ms | 97% | 7.61 ms | 7.61 ms |
| 72-qubit code | SpacemiT X60 (256 bits), 3 | early and at the end | rescue answers in its first leftover run | 0.88 ms | 0.96 ms | 91% | 2.56 ms | 2.56 ms |
| 72-qubit code | SpacemiT X60 (256 bits), 3 | early and at the end | rescue answers in a later leftover run | 8.72 ms | 8.98 ms | 97% | 10.13 ms | 10.13 ms |
| 72-qubit code | SpacemiT X60 (256 bits), 3 | early and at the end | rescue answers in a later leftover run | 6.39 ms | 6.60 ms | 97% | 7.61 ms | 7.61 ms |
| 72-qubit code | SpacemiT X60 (256 bits), 3 | early and at the end | a retry would answer | 0.43 ms | 0.47 ms | 91% | 2.56 ms | 2.56 ms |
| 72-qubit code | SpacemiT X60 (256 bits), 3 | early and at the end | a retry would answer | 1.09 ms | 1.19 ms | 92% | 2.56 ms | 2.56 ms |

Over the 28 logged decodes with a rescue stage, the stage costs 85% to 100.1% of what the tables charged (99% of the charged total). So the time tables of the rescue study hold; they are slightly on the safe side.

## 3. Where the cost goes

| code | chip | one pass of a batch of chains | one pass of a batch of retries | one pass of the first guess alone | one first-run pass | everything else, per leftover run |
|---|---|---|---|---|---|---|
| 144-qubit code | SpacemiT A100 (1024 bits) | 227,250 cycles | 227,249 cycles | 72,141 cycles | 75,182 cycles | 249,871 cycles |
| 72-qubit code | SpacemiT A100 (1024 bits) | 114,256 cycles | 114,244 cycles | 36,292 cycles | 37,836 cycles | 110,507 cycles |
| 72-qubit code | SpacemiT X60 (256 bits) | 66,379 cycles | 66,381 cycles | 37,808 cycles | 40,377 cycles | 79,631 cycles |

"Everything else" is what the rescue stage adds around its passes: keeping the guesses, the leftover sweeps, moving
leftovers into the lanes, the check for a leftover seen before, and adding the guesses together at the end.

## 4. What decodes without a rescue stage pay

A stuck decode that a retry solves pays only for keeping the first run's guess:

- 144-qubit code, SpacemiT A100 (1024 bits), rescue at the end: 2,161 cycles on top of 11,047,716 (0.02%)
- 144-qubit code, SpacemiT A100 (1024 bits), rescue at the end: 2,161 cycles on top of 12,638,031 (0.02%)
- 72-qubit code, SpacemiT A100 (1024 bits), rescue at the end: 1,115 cycles on top of 4,285,207 (0.03%)
- 72-qubit code, SpacemiT A100 (1024 bits), rescue at the end: 1,115 cycles on top of 4,399,931 (0.03%)
- 72-qubit code, SpacemiT X60 (256 bits), rescue at the end: 1,601 cycles on top of 4,352,932 (0.04%)
- 72-qubit code, SpacemiT X60 (256 bits), rescue at the end: 1,601 cycles on top of 4,618,942 (0.03%)

A decode that BP solves pays nothing.

## 5. Memory

| code | vector bits, side by side | bytes the rescue stage adds to the decoder's state |
|---|---|---|
| 144-qubit code | 256, 1 | 391,114 |
| 144-qubit code | 1024, 7 | 465,846 |
| 72-qubit code | 128, 1 | 59,194 |
| 72-qubit code | 256, 3 | 61,018 |
| 72-qubit code | 512, 7 | 74,797 |
| 72-qubit code | 1024, 14 | 91,570 |

## Limits

- X experiment and IBM's published gate order only; the 288-qubit code is not built.
- Timings are priced from the measured instruction timings of the two chips, as everywhere in this project; not run on a board.
- Only the rule "first answer" is built (the "thorough" rule needs every chain run to its end; same passes, no early stop).
- Instructions without a measured timing: none.
