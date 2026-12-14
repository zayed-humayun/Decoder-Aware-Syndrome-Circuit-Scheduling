# Which gate order wins when the chip decoder has only so much time?

Earlier studies graded gate orders with a software decoder and built the chip decoder for one gate order. Here the two meet: three gate orders, each decoded by the chip decoder's exact rules, each run timed with that order's own puzzle on the chip, and the decoder stopped when its time is up.

- **A run fails** if it is late (no fitting answer by the deadline) or wrong (the answer flips a logical qubit).
- **Gate orders:** published (IBM's), smaller puzzle (5.6% fewer connections, easier to fool), repaired (the smaller puzzle fixed by the gate-order search).
- **As run:** the published and smaller-puzzle orders in IBM's 8-step round, the repaired order in the common round (it rests mid-round, which IBM's round cannot express).
- **Decoder:** as built (first run up to 100 passes, then retries of up to 60 passes), retry table fixed for all orders (50 one-fault retries on the 72-qubit code, 100 mixed retries on the 144-qubit code).
- **Errors:** every gate, reset and measurement fails with probability 0.003; waiting qubits at full strength, one tenth, or not at all. One decode = one whole experiment (6 rounds on the 72-qubit code, 12 on the 144-qubit code), X and Z experiments together.
- **Times are estimates** (instruction logs from Spike priced per instruction), not measurements on a board.
- **Words in brackets** compare with the published order: fewer / more failures, level (within 0.87–1.15 times), or cannot tell (interval at z = 3.34, or under 20 failures). † = the word changes if this order's decode times are off by 4%.

## In short

SpacemiT A100, every order as it would be run. Share of runs late or wrong, the order against the published one.

- **Short on time, the smaller-puzzle order fails less often than the published one.** Tight budget, waiting errors at full strength: 72-qubit code 11.6% against 15.2% (0.76 times, 95% interval 0.75–0.78: fewer); 144-qubit code 34.9% against 43.8% (0.80 times, 95% interval 0.78–0.82: fewer).
- **With more time it is no better.** Roomy budget: 72-qubit code 1.87% against 1.87% (1.00 times, 95% interval 0.94–1.06: level); 144-qubit code 2.54% against 2.41% (1.05 times, 95% interval 0.93–1.19: cannot tell). No limit: 72-qubit code 1.62% against 1.62% (1.00 times, 95% interval 0.93–1.07: level); 144-qubit code 0.45% against 0.34% (1.32 times, 95% interval 0.97–1.81: cannot tell).
- **The repaired order does not help when waiting errors are at full strength.** Tight: 72-qubit code 14.4% against 15.2% (0.95 times, 95% interval 0.93–0.97: fewer); 144-qubit code 42.3% against 43.8% (0.97 times, 95% interval 0.94–0.99: level). Roomy: 72-qubit code 2.18% against 1.87% (1.16 times, 95% interval 1.10–1.24: more); 144-qubit code 3.68% against 2.41% (1.53 times, 95% interval 1.36–1.71: more).
- **It helps when waiting errors are weak.** Tight budget, waiting errors at one tenth: 72-qubit code 6.62% against 9.19% (0.72 times, 95% interval 0.70–0.74: fewer); 144-qubit code 21.5% against 29.1% (0.74 times, 95% interval 0.71–0.76: fewer).
- **Why the smaller puzzle is faster** (72-qubit code): 12.8 passes of the first run instead of 15.3, and a cheaper pass. Average decode 304 µs against 374 µs; with the published order's price per pass it would be 321 µs, so most of the saving is the passes.
- **The finding does not depend on the decoder's long first run.** First run cut to 25 passes, 72-qubit code, tight budget: 12.3% against 15.7% (0.79 times, 95% interval 0.76–0.81: fewer).

## Main table: SpacemiT A100 (2.1 GHz), every order as it would be run

Share of runs that are late or wrong.

**72-qubit code, waiting errors at full strength** (14 retries side by side; per round of checks: tight = 83 µs, roomy = 833 µs)

| gate order | runs | average decode | tight (500 µs) | roomy (5.00 ms) | no limit |
|---|---|---|---|---|---|
| published | 100,000 | 374 µs | 15.2% | 1.87% | 1.62% |
| smaller puzzle | 100,000 | 304 µs | 11.6% (fewer) | 1.87% (level) | 1.62% (level) |
| repaired | 100,000 | 387 µs | 14.4% (fewer †) | 2.18% (more) | 1.80% (cannot tell) |

**72-qubit code, waiting errors at one tenth** (14 retries side by side; per round of checks: tight = 83 µs, roomy = 833 µs)

| gate order | runs | average decode | tight (500 µs) | roomy (5.00 ms) | no limit |
|---|---|---|---|---|---|
| published | 100,000 | 229 µs | 9.19% | 0.60% | 0.51% |
| smaller puzzle | 100,000 | 197 µs | 7.73% (fewer) | 0.59% (cannot tell) | 0.52% (cannot tell) |
| repaired | 100,000 | 174 µs | 6.62% (fewer) | 0.54% (cannot tell) | 0.47% (cannot tell) |

**72-qubit code, no waiting errors** (14 retries side by side; per round of checks: tight = 83 µs, roomy = 833 µs)

| gate order | runs | average decode | tight (500 µs) | roomy (5.00 ms) | no limit |
|---|---|---|---|---|---|
| published | 100,000 | 216 µs | 8.33% | 0.52% | 0.44% |
| smaller puzzle | 100,000 | 184 µs | 7.23% (fewer) | 0.53% (cannot tell) | 0.46% (cannot tell) |
| repaired | 100,000 | 162 µs | 5.88% (fewer) | 0.46% (cannot tell) | 0.39% (cannot tell) |

**144-qubit code, waiting errors at full strength** (7 retries side by side; per round of checks: tight = 83 µs, roomy = 833 µs)

| gate order | runs | average decode | tight (1.00 ms) | roomy (10.0 ms) | no limit |
|---|---|---|---|---|---|
| published | 20,000 | 2.22 ms | 43.8% | 2.41% | 0.34% |
| smaller puzzle | 20,000 | 2.02 ms | 34.9% (fewer) | 2.54% (cannot tell) | 0.45% (cannot tell) |
| repaired | 20,000 | 2.77 ms | 42.3% (level †) | 3.68% (more) | 0.72% (more) |

**144-qubit code, waiting errors at one tenth** (7 retries side by side; per round of checks: tight = 83 µs, roomy = 833 µs)

| gate order | runs | average decode | tight (1.00 ms) | roomy (10.0 ms) | no limit |
|---|---|---|---|---|---|
| published | 20,000 | 1.18 ms | 29.1% | 0.60% | 0.04% |
| smaller puzzle | 20,000 | 1.17 ms | 25.6% (fewer) | 0.85% (cannot tell) | 0.11% (cannot tell) |
| repaired | 20,000 | 1.00 ms | 21.5% (fewer) | 0.62% (cannot tell) | 0.11% (cannot tell) |

**144-qubit code, no waiting errors** (7 retries side by side; per round of checks: tight = 83 µs, roomy = 833 µs)

| gate order | runs | average decode | tight (1.00 ms) | roomy (10.0 ms) | no limit |
|---|---|---|---|---|---|
| published | 20,000 | 1.15 ms | 26.5% | 0.58% | 0.08% |
| smaller puzzle | 20,000 | 1.07 ms | 25.0% (fewer †) | 0.66% (cannot tell) | 0.08% (cannot tell) |
| repaired | 20,000 | 879 µs | 19.6% (fewer) | 0.47% (cannot tell) | 0.07% (cannot tell) |

## Second processor: SpacemiT X60 (1.6 GHz), every order as it would be run

Share of runs that are late or wrong.

**72-qubit code, waiting errors at full strength** (3 retries side by side; per round of checks: tight = 83 µs, roomy = 833 µs)

| gate order | runs | average decode | tight (500 µs) | roomy (5.00 ms) | no limit |
|---|---|---|---|---|---|
| published | 100,000 | 658 µs | 21.4% | 2.56% | 1.60% |
| smaller puzzle | 100,000 | 547 µs | 14.7% (fewer) | 2.40% (cannot tell) | 1.60% (level) |
| repaired | 100,000 | 738 µs | 18.2% (fewer) | 3.02% (more) | 1.74% (cannot tell) |

**72-qubit code, waiting errors at one tenth** (3 retries side by side; per round of checks: tight = 83 µs, roomy = 833 µs)

| gate order | runs | average decode | tight (500 µs) | roomy (5.00 ms) | no limit |
|---|---|---|---|---|---|
| published | 100,000 | 363 µs | 13.3% | 0.88% | 0.50% |
| smaller puzzle | 100,000 | 316 µs | 10.2% (fewer) | 0.87% (cannot tell) | 0.52% (cannot tell) |
| repaired | 100,000 | 278 µs | 8.56% (fewer) | 0.77% (cannot tell) | 0.46% (cannot tell) |

**72-qubit code, no waiting errors** (3 retries side by side; per round of checks: tight = 83 µs, roomy = 833 µs)

| gate order | runs | average decode | tight (500 µs) | roomy (5.00 ms) | no limit |
|---|---|---|---|---|---|
| published | 100,000 | 340 µs | 12.3% | 0.79% | 0.44% |
| smaller puzzle | 100,000 | 292 µs | 9.49% (fewer) | 0.77% (cannot tell) | 0.44% (cannot tell) |
| repaired | 100,000 | 256 µs | 7.78% (fewer) | 0.66% (fewer) | 0.39% (cannot tell) |

**144-qubit code, waiting errors at full strength** (retries one at a time; per round of checks: tight = 208 µs, roomy = 2083 µs)

| gate order | runs | average decode | tight (2.50 ms) | roomy (25.0 ms) | no limit |
|---|---|---|---|---|---|
| published | 20,000 | 7.69 ms | 43.8% | 4.17% | 0.34% |
| smaller puzzle | 20,000 | 7.36 ms | 34.9% (fewer) | 4.26% (cannot tell) | 0.46% (cannot tell) |
| repaired | 20,000 | 10.7 ms | 42.3% (level †) | 6.31% (more) | 0.73% (more) |

**144-qubit code, waiting errors at one tenth** (retries one at a time; per round of checks: tight = 208 µs, roomy = 2083 µs)

| gate order | runs | average decode | tight (2.50 ms) | roomy (25.0 ms) | no limit |
|---|---|---|---|---|---|
| published | 20,000 | 3.43 ms | 29.1% | 1.44% | 0.04% |
| smaller puzzle | 20,000 | 3.73 ms | 25.6% (fewer) | 1.81% (cannot tell) | 0.11% (cannot tell) |
| repaired | 20,000 | 3.12 ms | 21.5% (fewer) | 1.36% (cannot tell) | 0.11% (cannot tell) |

**144-qubit code, no waiting errors** (retries one at a time; per round of checks: tight = 208 µs, roomy = 2083 µs)

| gate order | runs | average decode | tight (2.50 ms) | roomy (25.0 ms) | no limit |
|---|---|---|---|---|---|
| published | 20,000 | 3.40 ms | 26.5% | 1.17% | 0.08% |
| smaller puzzle | 20,000 | 3.30 ms | 25.0% (fewer †) | 1.53% (cannot tell †) | 0.08% (cannot tell) |
| repaired | 20,000 | 2.67 ms | 19.6% (fewer) | 1.17% (cannot tell) | 0.07% (cannot tell) |

## Control: all three orders in the same (common) round

SpacemiT A100. This removes the layout as a reason, but it handicaps the published order, whose own round is better for it.

**72-qubit code, waiting errors at full strength**

| gate order | runs | average decode | tight (500 µs) | roomy (5.00 ms) | no limit |
|---|---|---|---|---|---|
| published | 100,000 | 413 µs | 16.6% | 2.04% | 1.71% |
| smaller puzzle | 100,000 | 325 µs | 12.6% (fewer) | 2.00% (level) | 1.76% (cannot tell) |
| repaired | 100,000 | 387 µs | 14.4% (fewer) | 2.18% (cannot tell) | 1.80% (cannot tell) |

**72-qubit code, waiting errors at one tenth**

| gate order | runs | average decode | tight (500 µs) | roomy (5.00 ms) | no limit |
|---|---|---|---|---|---|
| published | 100,000 | 232 µs | 9.21% | 0.62% | 0.51% |
| smaller puzzle | 100,000 | 199 µs | 7.83% (fewer) | 0.63% (cannot tell) | 0.55% (cannot tell) |
| repaired | 100,000 | 174 µs | 6.62% (fewer) | 0.54% (cannot tell) | 0.47% (cannot tell) |

**72-qubit code, no waiting errors**

| gate order | runs | average decode | tight (500 µs) | roomy (5.00 ms) | no limit |
|---|---|---|---|---|---|
| published | 100,000 | 216 µs | 8.33% | 0.52% | 0.44% |
| smaller puzzle | 100,000 | 184 µs | 7.23% (fewer) | 0.53% (cannot tell) | 0.46% (cannot tell) |
| repaired | 100,000 | 162 µs | 5.88% (fewer) | 0.46% (cannot tell) | 0.39% (cannot tell) |

**144-qubit code, waiting errors at full strength**

| gate order | runs | average decode | tight (1.00 ms) | roomy (10.0 ms) | no limit |
|---|---|---|---|---|---|
| published | 20,000 | 2.66 ms | 47.1% | 3.06% | 0.53% |
| smaller puzzle | 20,000 | 2.44 ms | 37.9% (fewer) | 3.17% (cannot tell) | 0.63% (cannot tell) |
| repaired | 20,000 | 2.77 ms | 42.3% (fewer) | 3.68% (more †) | 0.72% (cannot tell) |

**144-qubit code, waiting errors at one tenth**

| gate order | runs | average decode | tight (1.00 ms) | roomy (10.0 ms) | no limit |
|---|---|---|---|---|---|
| published | 20,000 | 1.21 ms | 29.2% | 0.67% | 0.06% |
| smaller puzzle | 20,000 | 1.16 ms | 26.1% (fewer) | 0.88% (cannot tell) | 0.06% (cannot tell) |
| repaired | 20,000 | 1.00 ms | 21.5% (fewer) | 0.62% (cannot tell) | 0.11% (cannot tell) |

**144-qubit code, no waiting errors**

| gate order | runs | average decode | tight (1.00 ms) | roomy (10.0 ms) | no limit |
|---|---|---|---|---|---|
| published | 20,000 | 1.15 ms | 26.5% | 0.58% | 0.08% |
| smaller puzzle | 20,000 | 1.07 ms | 25.0% (fewer †) | 0.66% (cannot tell) | 0.08% (cannot tell) |
| repaired | 20,000 | 879 µs | 19.6% (fewer) | 0.47% (cannot tell) | 0.07% (cannot tell) |

## Robustness: the same decoder with a shorter first run

The decoder as built lets its first run go on for 100 passes, which wastes time under a deadline. Here the first run stops after 25 passes (the limit is one number in the decoder's table; this variant was simulated with the Python reference, not rebuilt for RISC-V).

**72-qubit code, waiting errors at full strength, first run up to 25 passes** (SpacemiT A100)

| gate order | runs | average decode | tight (500 µs) | roomy (5.00 ms) | no limit |
|---|---|---|---|---|---|
| published | 50,000 | 320 µs | 15.7% | 1.85% | 1.70% |
| smaller puzzle | 50,000 | 246 µs | 12.3% (fewer) | 1.88% (cannot tell) | 1.74% (cannot tell) |
| repaired | 50,000 | 315 µs | 15.3% (level) | 2.09% (cannot tell) | 1.87% (cannot tell) |

## Why: fewer passes or a cheaper pass?

Average decode time on the SpacemiT A100, as run, waiting errors at full strength. 'With the published order's prices' gives the order the published puzzle's cost per pass, so what is left is the number of passes.

| code | gate order | passes of the first run | stuck runs | average decode | with the published order's prices |
|---|---|---|---|---|---|
| 72-qubit code | published | 15.3 | 4.8% | 374 µs | 374 µs |
| 72-qubit code | smaller puzzle | 12.8 | 4.7% | 304 µs | 321 µs |
| 72-qubit code | repaired | 15.3 | 6.1% | 387 µs | 409 µs |
| 144-qubit code | published | 35.5 | 12.0% | 2.22 ms | 2.22 ms |
| 144-qubit code | smaller puzzle | 32.4 | 14.0% | 2.02 ms | 2.16 ms |
| 144-qubit code | repaired | 37.8 | 17.2% | 2.77 ms | 2.94 ms |

## Checks

- Same runs as the retry study (`bb72_published_p0.003_chunk100`): 24,000 runs compared with `results/retries_simulation.json`, 0 totals differ.
- Same runs as the retry study (`bb72_smaller-puzzle_p0.003_chunk100`): 24,000 runs compared with `results/retries_simulation.json`, 0 totals differ.
- Same runs as the retry study (`bb144_native_published_p0.003_w1`): 6,000 runs compared with `results/retries_simulation.json`, 0 totals differ.
- Same runs as the retry study (`bb144_native_smaller-puzzle_p0.003_w1`): 6,000 runs compared with `results/retries_simulation.json`, 0 totals differ.
- Time accounting: in 232 cases the average of the per-run times equals the retry study's formula on the averages (largest gap 4.3e-16), and the failures without a limit equal the totals (0 differ).
- One price list per puzzle is enough: in 12 puzzles the connections are the same in both layouts and at every strength of waiting errors: yes. Without waiting errors IBM's round and the common round are the same puzzle: yes.
- The statistics on a known case: one order against itself (two halves of the same record), 8 cases × 3 budgets: verdicts seen: cannot tell, level.
- The other retry table: 22 of the words change, 0 of them from fewer to more or back:
    - spacemit_a100|bb72|as run|1 smaller puzzle roomy: level -> cannot tell
    - spacemit_a100|bb72|as run|1 repaired roomy: more -> cannot tell
    - spacemit_a100|bb72|as run|0 repaired roomy: cannot tell -> fewer
    - spacemit_a100|bb72|same layout|1 smaller puzzle no limit: cannot tell -> level
    - spacemit_a100|bb72|same layout|1 repaired roomy: cannot tell -> level
    - spacemit_a100|bb72|same layout|1 repaired no limit: cannot tell -> level
    - spacemit_a100|bb72|same layout|0.1 repaired roomy: cannot tell -> fewer
    - spacemit_a100|bb72|same layout|0 repaired roomy: cannot tell -> fewer
    - spacemit_a100|bb144|as run|0 smaller puzzle roomy: cannot tell -> more
    - spacemit_a100|bb144|as run|0 smaller puzzle no limit: cannot tell -> more
    - spacemit_a100|bb144|same layout|1 smaller puzzle no limit: cannot tell -> more
    - spacemit_a100|bb144|same layout|1 repaired no limit: cannot tell -> more
    - spacemit_a100|bb144|same layout|0 smaller puzzle roomy: cannot tell -> more
    - spacemit_a100|bb144|same layout|0 smaller puzzle no limit: cannot tell -> more
    - spacemit_x60|bb72|as run|0.1 repaired roomy: cannot tell -> fewer
    - spacemit_x60|bb72|same layout|1 smaller puzzle no limit: cannot tell -> level
    - spacemit_x60|bb72|same layout|1 repaired no limit: cannot tell -> level
    - spacemit_x60|bb144|as run|0 smaller puzzle no limit: cannot tell -> more
    - spacemit_x60|bb144|same layout|1 smaller puzzle no limit: cannot tell -> more
    - spacemit_x60|bb144|same layout|1 repaired no limit: cannot tell -> more
    - spacemit_x60|bb144|same layout|0.1 smaller puzzle roomy: cannot tell -> more
    - spacemit_x60|bb144|same layout|0 smaller puzzle no limit: cannot tell -> more
- Every puzzle's RISC-V decoder was checked bit for bit against the Python reference under QEMU (0 mismatches), and no instruction was left unpriced (`results/time_limits/prices.json`).
