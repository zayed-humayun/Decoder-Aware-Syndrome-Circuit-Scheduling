# The retry decoder on RISC-V

The retry study (`results/retries.md`) found that when the cheap decoder (BP) gets stuck, a handful of
short *retries* recover most of what the slow clean-up step would have recovered, and it *estimated* what running
the retries side by side in vector registers would cost. This is that decoder, built and measured:
`riscv/minsum_retry.c`.

## What was built

1. **The first run** is the pattern-aware decoder of the RISC-V decoder study (one edge class per vector operation), with one
   addition: every fault counts how often its guess changed from one pass to the next (one masked add per fault
   class and pass).
2. **If BP is stuck** after 100 passes, the 50 faults that changed most are ranked (a counting sort).
3. **Retries come from a fixed table** stored with the decoder. A retry assumes a few of the ranked faults happened,
   changes the detectors those faults set off, and runs BP again for at most 60 passes. Two tables are built in:
   50 retries that assume one fault each (202 bytes), and 100 retries that assume 1 to 10 faults (852 bytes).
4. **Several retries run side by side in the same vector registers.** A register group that holds B x N lanes
   runs B retries at once (N = 36 lanes for the 72-qubit code, 72 for the 144-qubit code). The lanes are
   interleaved, lane = grid position x B + retry, which turns the N-lane grid of l rows and m columns into a grid
   of l rows and m x B columns. Every lane re-ordering the decoder needs is then still **one** rotation of that
   wider grid, the same for all B retries: two to four standard slides, or one use of the custom instruction of
   the time estimate. No retry reads another retry's lanes.
5. **The first retry to fit wins.** After every pass each retry's lanes are tested on their own (one mask per
   retry); the batch stops at the first pass at which one of them fits, and that retry's guess, with the assumed
   faults added back, is the answer. If none fits within 60 passes, the next batch starts.

Three rules are measured: **one batch** of one-fault retries and no more (bounded extra time), the whole
**table of 50** one-fault retries, and the whole **table of 100** retries that assume 1 to 10 faults.

Two versions exist, from the same source: `minsum_retry.c` uses only standard RISC-V vector instructions;
`minsum_retry_torus.c` uses the custom `vtrot.vx` instruction and runs in the Spike simulator only.

## Does it give the right answers

The rules are written once more in Python (`das/retry.py`: `decode_with_plan` and `batched_pick`), on top of the
reference decoder of the RISC-V decoder study. For every test case the RISC-V decoder must report the same number of passes of
the first run, the same ranked candidates, the same number of batches, the same passes of every batch, the same
winning retry and the same final guess. A test case counts as wrong if any of these differs.

| Puzzle | Test cases (BP stuck on) | QEMU: runs, wrong | Spike, standard slides: runs, wrong | Spike, custom instruction: runs, wrong |
|---|---|---|---|---|
| 72-qubit code, published order | 23 (16) | 56, 0 | 30, 0 | 30, 0 |
| 144-qubit code, published order | 15 (10) | 30, 0 | 18, 0 | 18, 0 |
| 144-qubit code, smaller-puzzle order | 15 (10) | 30, 0 | 18, 0 | 18, 0 |

**248 runs, 0 with a wrong answer.** A run is one vector length (128, 256, 512 or 1024 bits), one
register group, one number of retries side by side and one rule, over all test cases. QEMU also ran every number
of retries side by side from 1 to the most that fit in 1024-bit registers. The test cases are mostly ones BP gets
stuck on, a few it solves, and the case in which no detector fired.

## What a pass costs: instructions

Counted by the simulated processor's own instruction counter (Spike), over all test cases.


### 72-qubit code, published order

| Vector length (bits) | Register group | Retries side by side | Instructions per pass (slides) | per retry | Instructions per pass (custom instruction) | per retry |
|---|---|---|---|---|---|---|
| 128 | 4 | 1 | 20,817 | 20,817 | 17,164 | 17,164 |
| 256 | 2 | 1 | 20,770 | 20,770 | 17,122 | 17,122 |
| 256 | 4 | 3 | 20,844 | 6,948 | 17,191 | 5,730 |
| 512 | 1 | 1 | 20,849 | 20,849 | 17,122 | 17,122 |
| 512 | 2 | 3 | 20,797 | 6,932 | 17,149 | 5,716 |
| 512 | 4 | 7 | 20,879 | 2,983 | 17,226 | 2,461 |
| 1024 | 1 | 1 | 20,849 | 20,849 | 17,122 | 17,122 |
| 1024 | 1 | 3 | 20,876 | 6,959 | 17,149 | 5,716 |
| 1024 | 2 | 7 | 20,832 | 2,976 | 17,184 | 2,455 |
| 1024 | 4 | 14 | 20,935 | 1,495 | 17,282 | 1,234 |

The first run, which also counts the changes of every fault's guess: 21,517 instructions per pass at 256 bits against 22,433 without the counting (-4.1%); 21,596 instructions per pass at 1024 bits against 22,512 without the counting (-4.1%).


### 144-qubit code, published order

| Vector length (bits) | Register group | Retries side by side | Instructions per pass (slides) | per retry | Instructions per pass (custom instruction) | per retry |
|---|---|---|---|---|---|---|
| 256 | 4 | 1 | 40,965 | 40,965 | 33,718 | 33,718 |
| 512 | 2 | 1 | 40,888 | 40,888 | 33,640 | 33,640 |
| 512 | 4 | 3 | 40,992 | 13,664 | 33,745 | 11,248 |
| 1024 | 1 | 1 | 41,069 | 41,069 | 33,640 | 33,640 |
| 1024 | 2 | 3 | 40,915 | 13,638 | 33,667 | 11,222 |
| 1024 | 4 | 7 | 41,026 | 5,861 | 33,779 | 4,826 |

The first run, which also counts the changes of every fault's guess: 42,435 instructions per pass at 256 bits against 44,305 without the counting (-4.2%); 42,538 instructions per pass at 1024 bits against 44,448 without the counting (-4.3%).


### 144-qubit code, smaller-puzzle order

| Vector length (bits) | Register group | Retries side by side | Instructions per pass (slides) | per retry | Instructions per pass (custom instruction) | per retry |
|---|---|---|---|---|---|---|
| 256 | 4 | 1 | 39,009 | 39,009 | 32,062 | 32,062 |
| 512 | 2 | 1 | 38,920 | 38,920 | 31,984 | 31,984 |
| 512 | 4 | 3 | 39,037 | 13,012 | 32,090 | 10,697 |
| 1024 | 1 | 1 | 39,077 | 39,077 | 31,984 | 31,984 |
| 1024 | 2 | 3 | 38,948 | 12,983 | 32,012 | 10,671 |
| 1024 | 4 | 7 | 39,071 | 5,582 | 32,124 | 4,589 |

The first run, which also counts the changes of every fault's guess: 40,478 instructions per pass at 256 bits against 42,133 without the counting (-3.9%); 40,546 instructions per pass at 1024 bits against 42,240 without the counting (-4.0%).


The number of instructions in a pass does not grow with the number of retries: the registers are wider, and
the only addition is one mask load, one mask AND and one count per retry for the test "does it fit".
An instruction count is not time: wider register groups take longer per instruction. That is the next section.

## What a pass costs: estimated time

Every instruction of a few logged decodes is priced with its measured cost on real processors (`das/cost.py`,
the method and its limits are those of the time estimate). "vs one retry" compares a pass that serves B retries with a pass
of the same decoder that serves one; "speed-up" is B divided by that.


### 72-qubit code, published order

| Processor | Decoder | Register group | Retries side by side | Cycles per pass | vs one retry | Speed-up per retry |
|---|---|---|---|---|---|---|
| SpacemiT X60 (256 bits) | standard slides | 2 | 1 | 37,811 | 1.00x | 1.00x |
| SpacemiT X60 (256 bits) | standard slides | 4 | 3 | 66,381 | 1.76x | 1.71x |
| SpacemiT X60 (256 bits) | custom instruction | 2 | 1 | 34,882 | 1.00x | 1.00x |
| SpacemiT X60 (256 bits) | custom instruction | 4 | 3 | 62,387 | 1.79x | 1.68x |
| SpacemiT X100 (256 bits) | standard slides | 2 | 1 | 31,976 | 1.00x | 1.00x |
| SpacemiT X100 (256 bits) | standard slides | 4 | 3 | 58,184 | 1.82x | 1.65x |
| SpacemiT X100 (256 bits) | custom instruction | 2 | 1 | 29,566 | 1.00x | 1.00x |
| SpacemiT X100 (256 bits) | custom instruction | 4 | 3 | 54,731 | 1.85x | 1.62x |
| Tenstorrent Ascalon X (256 bits) | standard slides | 2 | 1 | 16,069 | 1.00x | 1.00x |
| Tenstorrent Ascalon X (256 bits) | standard slides | 4 | 3 | 31,545 | 1.96x | 1.53x |
| Tenstorrent Ascalon X (256 bits) | custom instruction | 2 | 1 | 14,228 | 1.00x | 1.00x |
| Tenstorrent Ascalon X (256 bits) | custom instruction | 4 | 3 | 28,303 | 1.99x | 1.51x |
| SpacemiT A100 (1024 bits) | standard slides | 1 | 1 | 36,295 | 1.00x | 1.00x |
| SpacemiT A100 (1024 bits) | standard slides | 1 | 3 | 36,316 | 1.00x | 3.00x |
| SpacemiT A100 (1024 bits) | standard slides | 2 | 7 | 61,772 | 1.70x | 4.11x |
| SpacemiT A100 (1024 bits) | standard slides | 4 | 14 | 114,257 | 3.15x | 4.45x |
| SpacemiT A100 (1024 bits) | custom instruction | 1 | 1 | 32,738 | 1.00x | 1.00x |
| SpacemiT A100 (1024 bits) | custom instruction | 1 | 3 | 32,758 | 1.00x | 3.00x |
| SpacemiT A100 (1024 bits) | custom instruction | 2 | 7 | 56,824 | 1.74x | 4.03x |
| SpacemiT A100 (1024 bits) | custom instruction | 4 | 14 | 105,970 | 3.24x | 4.33x |

### 144-qubit code, published order

| Processor | Decoder | Register group | Retries side by side | Cycles per pass | vs one retry | Speed-up per retry |
|---|---|---|---|---|---|---|
| SpacemiT X60 (256 bits) | standard slides | 4 | 1 | 131,186 | 1.00x | 1.00x |
| SpacemiT X60 (256 bits) | custom instruction | 4 | 1 | 122,862 | 1.00x | 1.00x |
| SpacemiT X100 (256 bits) | standard slides | 4 | 1 | 115,142 | 1.00x | 1.00x |
| SpacemiT X100 (256 bits) | custom instruction | 4 | 1 | 107,788 | 1.00x | 1.00x |
| Tenstorrent Ascalon X (256 bits) | standard slides | 4 | 1 | 62,766 | 1.00x | 1.00x |
| Tenstorrent Ascalon X (256 bits) | custom instruction | 4 | 1 | 55,741 | 1.00x | 1.00x |
| SpacemiT A100 (1024 bits) | standard slides | 1 | 1 | 72,141 | 1.00x | 1.00x |
| SpacemiT A100 (1024 bits) | standard slides | 2 | 3 | 122,889 | 1.70x | 1.76x |
| SpacemiT A100 (1024 bits) | standard slides | 4 | 7 | 227,251 | 3.15x | 2.22x |
| SpacemiT A100 (1024 bits) | custom instruction | 1 | 1 | 64,466 | 1.00x | 1.00x |
| SpacemiT A100 (1024 bits) | custom instruction | 2 | 3 | 111,870 | 1.74x | 1.73x |
| SpacemiT A100 (1024 bits) | custom instruction | 4 | 7 | 208,611 | 3.24x | 2.16x |

### 144-qubit code, smaller-puzzle order

| Processor | Decoder | Register group | Retries side by side | Cycles per pass | vs one retry | Speed-up per retry |
|---|---|---|---|---|---|---|
| SpacemiT X60 (256 bits) | standard slides | 4 | 1 | 124,137 | 1.00x | 1.00x |
| SpacemiT X60 (256 bits) | custom instruction | 4 | 1 | 116,355 | 1.00x | 1.00x |
| SpacemiT X100 (256 bits) | standard slides | 4 | 1 | 108,762 | 1.00x | 1.00x |
| SpacemiT X100 (256 bits) | custom instruction | 4 | 1 | 102,013 | 1.00x | 1.00x |
| Tenstorrent Ascalon X (256 bits) | standard slides | 4 | 1 | 59,096 | 1.00x | 1.00x |
| Tenstorrent Ascalon X (256 bits) | custom instruction | 4 | 1 | 52,735 | 1.00x | 1.00x |
| SpacemiT A100 (1024 bits) | standard slides | 1 | 1 | 67,969 | 1.00x | 1.00x |
| SpacemiT A100 (1024 bits) | standard slides | 2 | 3 | 115,546 | 1.70x | 1.76x |
| SpacemiT A100 (1024 bits) | standard slides | 4 | 7 | 213,631 | 3.14x | 2.23x |
| SpacemiT A100 (1024 bits) | custom instruction | 1 | 1 | 61,043 | 1.00x | 1.00x |
| SpacemiT A100 (1024 bits) | custom instruction | 2 | 3 | 105,837 | 1.73x | 1.73x |
| SpacemiT A100 (1024 bits) | custom instruction | 4 | 7 | 197,261 | 3.23x | 2.17x |

The custom instruction is priced as two slides, as in the time estimate.
Every instruction the logged decodes execute has a price on every processor. A few rare ones have no
measurement of their own and take the price of their nearest measured relative (`das/cost.py`).

## The stages that happen once

Besides the passes, a decode that gets stuck pays for a few stages once. Their size, for the widest batch on
each of the two processors used below, in cycles and as a share of one pass of the first run:

| Puzzle | Processor | Retries side by side | Ranking the candidates | Copying the detectors into every retry | Setting up a batch | Writing out the winner | Clearing and writing BP's own guess |
|---|---|---|---|---|---|---|---|
| 72-qubit code, published order | SpacemiT X60 | 3 | 19,560 (0.48) | 675 (0.02) | 5,349 (0.13) | 5,756 (0.14) | 4,515 (0.11) |
| 72-qubit code, published order | SpacemiT A100 | 14 | 19,532 (0.52) | 7,396 (0.20) | 9,650 (0.26) | 10,278 (0.27) | 2,617 (0.07) |
| 144-qubit code, published order | SpacemiT X60 | 1 | 73,122 (0.52) | 1,201 (0.01) | 7,901 (0.06) | 7,588 (0.05) | 15,944 (0.11) |
| 144-qubit code, published order | SpacemiT A100 | 7 | 73,122 (0.97) | 13,688 (0.18) | 12,655 (0.17) | 20,059 (0.27) | 5,356 (0.07) |
| 144-qubit code, smaller-puzzle order | SpacemiT X60 | 1 | 73,092 (0.54) | 1,201 (0.01) | 7,754 (0.06) | 7,588 (0.06) | 15,815 (0.12) |
| 144-qubit code, smaller-puzzle order | SpacemiT A100 | 7 | 73,092 (1.03) | 13,688 (0.19) | 12,230 (0.17) | 20,054 (0.28) | 5,338 (0.08) |

All of them together come to at most 1.8 passes' worth of time. A stuck decode has run 100 passes
before the first retry starts, so these stages are about 1% of it.

## The estimate made before building, against the built decoder

The retry study estimated the price of a pass that serves several retries by taking the instructions of the
earlier pattern-aware decoder and pricing them again on a larger register group. The built decoder can now be priced directly.
Both columns use the same unit: one pass of the earlier pattern-aware decoder without retries (standard slides) = 1.

| Puzzle | Processor | Register group | Retries side by side | Price of a pass, estimated | Price of a pass, built | Difference |
|---|---|---|---|---|---|---|
| 72-qubit code, published order | SpacemiT X60 (256 bits) | 2 | 1 | 1.00 | 0.97 | -3% |
| 72-qubit code, published order | SpacemiT X60 (256 bits) | 4 | 3 | 1.73 | 1.71 | -1% |
| 72-qubit code, published order | SpacemiT X100 (256 bits) | 2 | 1 | 1.00 | 0.98 | -2% |
| 72-qubit code, published order | SpacemiT X100 (256 bits) | 4 | 3 | 1.79 | 1.77 | -1% |
| 72-qubit code, published order | Tenstorrent Ascalon X (256 bits) | 2 | 1 | 1.00 | 0.96 | -4% |
| 72-qubit code, published order | Tenstorrent Ascalon X (256 bits) | 4 | 3 | 1.92 | 1.89 | -2% |
| 72-qubit code, published order | SpacemiT A100 (1024 bits) | 1 | 3 | 1.00 | 0.97 | -3% |
| 72-qubit code, published order | SpacemiT A100 (1024 bits) | 2 | 7 | 1.68 | 1.66 | -2% |
| 72-qubit code, published order | SpacemiT A100 (1024 bits) | 4 | 14 | 3.07 | 3.06 | -0% |
| 144-qubit code, published order | SpacemiT X60 (256 bits) | 4 | 1 | 1.00 | 0.98 | -2% |
| 144-qubit code, published order | SpacemiT X100 (256 bits) | 4 | 1 | 1.00 | 0.99 | -1% |
| 144-qubit code, published order | Tenstorrent Ascalon X (256 bits) | 4 | 1 | 1.00 | 0.98 | -2% |
| 144-qubit code, published order | SpacemiT A100 (1024 bits) | 1 | 1 | 1.00 | 0.97 | -3% |
| 144-qubit code, published order | SpacemiT A100 (1024 bits) | 2 | 3 | 1.68 | 1.66 | -2% |
| 144-qubit code, published order | SpacemiT A100 (1024 bits) | 4 | 7 | 3.08 | 3.06 | -1% |
| 144-qubit code, smaller-puzzle order | SpacemiT X60 (256 bits) | 4 | 1 | 1.00 | 0.98 | -2% |
| 144-qubit code, smaller-puzzle order | SpacemiT X100 (256 bits) | 4 | 1 | 1.00 | 0.99 | -1% |
| 144-qubit code, smaller-puzzle order | Tenstorrent Ascalon X (256 bits) | 4 | 1 | 1.00 | 0.98 | -2% |
| 144-qubit code, smaller-puzzle order | SpacemiT A100 (1024 bits) | 1 | 1 | 1.00 | 0.97 | -3% |
| 144-qubit code, smaller-puzzle order | SpacemiT A100 (1024 bits) | 2 | 3 | 1.68 | 1.65 | -2% |
| 144-qubit code, smaller-puzzle order | SpacemiT A100 (1024 bits) | 4 | 7 | 3.07 | 3.05 | -1% |

The estimate left out the per-retry test for "fits" and assumed the lane rotation would cost the same on the
wider grid. The built decoder pays for the test and still comes out slightly cheaper, because its pass runs a
few percent fewer instructions than the earlier pattern-aware decoder's (see the instruction section). One known difference:
the slide amounts are prepared once at set-up instead of in every pass.

## Wrong answers and decode time together

The rules were run in Python on the same simulated runs as the retry study (`scripts/retries_simulate.py`;
the numbers for BP alone come out identical, which the table below shows). The pass counts of those runs,
multiplied by the stage costs above, give an average and a worst-case decode time. Times are relative to **BP
alone on the decoder without retries** (the time estimate, standard slides) on the same processor: its average decode is
1.00 in the average column, and its worst case (100 passes) is 1.00 in the worst-case column.

The wrong answers differ a little from the table of the retry study, for three reasons. The faults are
numbered along the pattern here, which decides which of two equally doubtful faults ranks first. The retries
run in batches of B in the order of the table; the retry study ran them all at once. And the table of 100 retries is
fixed, drawn once; the retry study drew new retries for every stuck run.


### 72-qubit code, published order, error rate 0.003

24,000 runs (72-qubit code, 6 rounds, X and Z experiments). BP alone needs 15.5 passes on average and is stuck in 4.98% of the runs (the same runs as in the retry study: identical counts).

| Rule | Retries side by side | Wrong answers (95% interval) | Batches per stuck run | Average time, SpacemiT X60 | Worst case, SpacemiT X60 | Average time, SpacemiT A100 | Worst case, SpacemiT A100 |
|---|---|---|---|---|---|---|---|
| BP alone (decoder without retries) | | 5.58% (5.30 to 5.88) | | 1.00 | 1.00 | 1.00 | 1.00 |
| trusted decoder (BP, then the slow clean-up step; not built in hardware) | | 1.79% (1.63 to 1.96) | | | | | |
| one batch of one-fault retries | 1 | 3.41% (3.19 to 3.65) | 1.0 | 1.17 | 1.6 | 1.14 | 1.6 |
| one batch of one-fault retries | 3 | 2.55% (2.36 to 2.76) | 1.0 | 1.21 | 2.1 | 1.11 | 1.6 |
| one batch of one-fault retries | 7 | 2.16% (1.99 to 2.35) | 1.0 | | | 1.14 | 2.0 |
| one batch of one-fault retries | 14 | 1.88% (1.71 to 2.05) | 1.0 | | | 1.20 | 2.9 |
| table of 50 one-fault retries | 1 | 1.63% (1.48 to 1.80) | 7.0 | 2.21 | 30.4 | 2.19 | 30.4 |
| table of 50 one-fault retries | 3 | 1.65% (1.50 to 1.82) | 2.8 | 1.74 | 18.6 | 1.42 | 11.0 |
| table of 50 one-fault retries | 7 | 1.63% (1.48 to 1.80) | 1.7 | | | 1.33 | 9.0 |
| table of 50 one-fault retries | 14 | 1.61% (1.46 to 1.78) | 1.3 | | | 1.33 | 8.4 |
| table of 100 retries (1 to 10 faults) | 1 | 2.05% (1.88 to 2.24) | 6.4 | 2.09 | 59.8 | 2.06 | 59.7 |
| table of 100 retries (1 to 10 faults) | 3 | 2.11% (1.93 to 2.30) | 2.6 | 1.66 | 36.2 | 1.37 | 21.0 |
| table of 100 retries (1 to 10 faults) | 7 | 2.11% (1.94 to 2.30) | 1.6 | | | 1.28 | 16.0 |
| table of 100 retries (1 to 10 faults) | 14 | 2.14% (1.96 to 2.33) | 1.2 | | | 1.27 | 15.8 |

### 72-qubit code, published order, error rate 0.001

80,000 runs (72-qubit code, 6 rounds, X and Z experiments). BP alone needs 3.1 passes on average and is stuck in 0.15% of the runs (the same runs as in the retry study: identical counts).

| Rule | Retries side by side | Wrong answers (95% interval) | Batches per stuck run | Average time, SpacemiT X60 | Worst case, SpacemiT X60 | Average time, SpacemiT A100 | Worst case, SpacemiT A100 |
|---|---|---|---|---|---|---|---|
| BP alone (decoder without retries) | | 0.18% (0.15 to 0.21) | | 1.00 | 1.00 | 1.00 | 1.00 |
| trusted decoder (BP, then the slow clean-up step; not built in hardware) | | 0.04% (0.03 to 0.05) | | | | | |
| one batch of one-fault retries | 1 | 0.06% (0.04 to 0.08) | 1.0 | 1.06 | 1.6 | 1.03 | 1.6 |
| one batch of one-fault retries | 3 | 0.04% (0.03 to 0.06) | 1.0 | 1.06 | 2.1 | 1.03 | 1.6 |
| one batch of one-fault retries | 7 | 0.04% (0.03 to 0.05) | 1.0 | | | 1.03 | 2.0 |
| one batch of one-fault retries | 14 | 0.04% (0.03 to 0.05) | 1.0 | | | 1.03 | 2.9 |
| table of 50 one-fault retries | 1 | 0.04% (0.03 to 0.05) | 1.3 | 1.07 | 30.4 | 1.04 | 30.4 |
| table of 50 one-fault retries | 3 | 0.04% (0.03 to 0.05) | 1.0 | 1.06 | 18.6 | 1.03 | 11.0 |
| table of 50 one-fault retries | 7 | 0.04% (0.03 to 0.05) | 1.0 | | | 1.03 | 9.0 |
| table of 50 one-fault retries | 14 | 0.04% (0.03 to 0.05) | 1.0 | | | 1.03 | 8.4 |
| table of 100 retries (1 to 10 faults) | 1 | 0.04% (0.03 to 0.06) | 1.5 | 1.07 | 59.8 | 1.04 | 59.7 |
| table of 100 retries (1 to 10 faults) | 3 | 0.05% (0.03 to 0.07) | 1.1 | 1.07 | 36.2 | 1.03 | 21.0 |
| table of 100 retries (1 to 10 faults) | 7 | 0.05% (0.03 to 0.07) | 1.0 | | | 1.03 | 16.0 |
| table of 100 retries (1 to 10 faults) | 14 | 0.04% (0.03 to 0.06) | 1.0 | | | 1.03 | 15.8 |

### 144-qubit code, published order, error rate 0.003

6,000 runs (144-qubit code, 12 rounds, X and Z experiments). BP alone needs 35.3 passes on average and is stuck in 11.70% of the runs (the same runs as in the retry study: identical counts).

| Rule | Retries side by side | Wrong answers (95% interval) | Batches per stuck run | Average time, SpacemiT X60 | Worst case, SpacemiT X60 | Average time, SpacemiT A100 | Worst case, SpacemiT A100 |
|---|---|---|---|---|---|---|---|
| BP alone (decoder without retries) | | 11.70% (10.91 to 12.54) | | 1.00 | 1.00 | 1.00 | 1.00 |
| trusted decoder (BP, then the slow clean-up step; not built in hardware) | | 0.30% (0.19 to 0.47) | | | | | |
| one batch of one-fault retries | 1 | 6.47% (5.87 to 7.12) | 1.0 | 1.21 | 1.7 | 1.16 | 1.6 |
| one batch of one-fault retries | 3 | 4.23% (3.75 to 4.77) | 1.0 | | | 1.22 | 2.0 |
| one batch of one-fault retries | 7 | 2.93% (2.54 to 3.39) | 1.0 | | | 1.35 | 2.9 |
| table of 50 one-fault retries | 1 | 1.25% (1.00 to 1.56) | 10.1 | 2.93 | 30.8 | 2.86 | 30.3 |
| table of 50 one-fault retries | 3 | 1.25% (1.00 to 1.56) | 3.8 | | | 2.11 | 18.0 |
| table of 50 one-fault retries | 7 | 1.25% (1.00 to 1.56) | 2.1 | | | 2.00 | 15.8 |
| table of 100 retries (1 to 10 faults) | 1 | 0.45% (0.31 to 0.65) | 9.2 | 2.75 | 60.5 | 2.69 | 59.6 |
| table of 100 retries (1 to 10 faults) | 3 | 0.45% (0.31 to 0.65) | 3.6 | | | 2.00 | 35.0 |
| table of 100 retries (1 to 10 faults) | 7 | 0.45% (0.31 to 0.65) | 2.0 | | | 1.83 | 28.8 |

### 144-qubit code, published order, error rate 0.004

3,000 runs (144-qubit code, 12 rounds, X and Z experiments). BP alone needs 59.9 passes on average and is stuck in 35.50% of the runs (the same runs as in the retry study: identical counts).

| Rule | Retries side by side | Wrong answers (95% interval) | Batches per stuck run | Average time, SpacemiT X60 | Worst case, SpacemiT X60 | Average time, SpacemiT A100 | Worst case, SpacemiT A100 |
|---|---|---|---|---|---|---|---|
| BP alone (decoder without retries) | | 35.50% (33.81 to 37.23) | | 1.00 | 1.00 | 1.00 | 1.00 |
| trusted decoder (BP, then the slow clean-up step; not built in hardware) | | 2.57% (2.06 to 3.20) | | | | | |
| one batch of one-fault retries | 1 | 26.17% (24.62 to 27.77) | 1.0 | 1.37 | 1.7 | 1.33 | 1.6 |
| one batch of one-fault retries | 3 | 20.37% (18.96 to 21.85) | 1.0 | | | 1.49 | 2.0 |
| one batch of one-fault retries | 7 | 17.47% (16.15 to 18.87) | 1.0 | | | 1.84 | 2.9 |
| table of 50 one-fault retries | 1 | 10.70% (9.64 to 11.86) | 20.0 | 7.99 | 30.8 | 7.85 | 30.3 |
| table of 50 one-fault retries | 3 | 10.70% (9.64 to 11.86) | 7.1 | | | 5.03 | 18.0 |
| table of 50 one-fault retries | 7 | 10.70% (9.64 to 11.86) | 3.6 | | | 4.58 | 15.8 |
| table of 100 retries (1 to 10 faults) | 1 | 4.97% (4.25 to 5.80) | 22.2 | 8.73 | 60.5 | 8.59 | 59.6 |
| table of 100 retries (1 to 10 faults) | 3 | 4.97% (4.25 to 5.80) | 7.9 | | | 5.43 | 35.0 |
| table of 100 retries (1 to 10 faults) | 7 | 4.97% (4.25 to 5.80) | 3.8 | | | 4.67 | 28.8 |

### 144-qubit code, smaller-puzzle order, error rate 0.003

6,000 runs (144-qubit code, 12 rounds, X and Z experiments). BP alone needs 31.9 passes on average and is stuck in 13.57% of the runs (the same runs as in the retry study: identical counts).

| Rule | Retries side by side | Wrong answers (95% interval) | Batches per stuck run | Average time, SpacemiT X60 | Worst case, SpacemiT X60 | Average time, SpacemiT A100 | Worst case, SpacemiT A100 |
|---|---|---|---|---|---|---|---|
| BP alone (decoder without retries) | | 13.57% (12.72 to 14.46) | | 1.00 | 1.00 | 1.00 | 1.00 |
| trusted decoder (BP, then the slow clean-up step; not built in hardware) | | 0.30% (0.19 to 0.47) | | | | | |
| one batch of one-fault retries | 1 | 6.85% (6.24 to 7.52) | 1.0 | 1.24 | 1.7 | 1.19 | 1.6 |
| one batch of one-fault retries | 3 | 4.43% (3.94 to 4.98) | 1.0 | | | 1.25 | 2.0 |
| one batch of one-fault retries | 7 | 3.18% (2.77 to 3.66) | 1.0 | | | 1.39 | 2.9 |
| table of 50 one-fault retries | 1 | 1.47% (1.19 to 1.80) | 9.2 | 3.23 | 30.8 | 3.16 | 30.3 |
| table of 50 one-fault retries | 3 | 1.47% (1.19 to 1.80) | 3.6 | | | 2.28 | 18.0 |
| table of 50 one-fault retries | 7 | 1.47% (1.19 to 1.80) | 2.0 | | | 2.14 | 15.8 |
| table of 100 retries (1 to 10 faults) | 1 | 0.43% (0.30 to 0.63) | 7.4 | 2.76 | 60.5 | 2.69 | 59.7 |
| table of 100 retries (1 to 10 faults) | 3 | 0.45% (0.31 to 0.65) | 3.0 | | | 1.99 | 34.9 |
| table of 100 retries (1 to 10 faults) | 7 | 0.43% (0.30 to 0.63) | 1.7 | | | 1.82 | 28.7 |

### 144-qubit code, smaller-puzzle order, error rate 0.004

3,000 runs (144-qubit code, 12 rounds, X and Z experiments). BP alone needs 55.7 passes on average and is stuck in 35.37% of the runs (the same runs as in the retry study: identical counts).

| Rule | Retries side by side | Wrong answers (95% interval) | Batches per stuck run | Average time, SpacemiT X60 | Worst case, SpacemiT X60 | Average time, SpacemiT A100 | Worst case, SpacemiT A100 |
|---|---|---|---|---|---|---|---|
| BP alone (decoder without retries) | | 35.37% (33.68 to 37.10) | | 1.00 | 1.00 | 1.00 | 1.00 |
| trusted decoder (BP, then the slow clean-up step; not built in hardware) | | 2.83% (2.30 to 3.49) | | | | | |
| one batch of one-fault retries | 1 | 25.57% (24.04 to 27.16) | 1.0 | 1.39 | 1.7 | 1.34 | 1.6 |
| one batch of one-fault retries | 3 | 20.73% (19.32 to 22.22) | 1.0 | | | 1.52 | 2.0 |
| one batch of one-fault retries | 7 | 17.17% (15.86 to 18.56) | 1.0 | | | 1.86 | 2.9 |
| table of 50 one-fault retries | 1 | 11.30% (10.22 to 12.48) | 20.6 | 8.68 | 30.8 | 8.54 | 30.3 |
| table of 50 one-fault retries | 3 | 11.30% (10.22 to 12.48) | 7.3 | | | 5.41 | 18.0 |
| table of 50 one-fault retries | 7 | 11.30% (10.22 to 12.48) | 3.6 | | | 4.88 | 15.8 |
| table of 100 retries (1 to 10 faults) | 1 | 4.77% (4.06 to 5.59) | 21.7 | 9.05 | 60.5 | 8.90 | 59.7 |
| table of 100 retries (1 to 10 faults) | 3 | 4.77% (4.06 to 5.59) | 7.7 | | | 5.57 | 34.9 |
| table of 100 retries (1 to 10 faults) | 7 | 4.77% (4.06 to 5.59) | 3.7 | | | 4.74 | 28.7 |

An empty time cell means that number of retries does not fit side by side in that processor's registers.
"One batch" with 1 retry side by side is a single retry.

## The two gate orders, with retries

The project's question is whether a gate order with a smaller puzzle makes decoding cheaper. The time estimate answered it
for BP alone. The same comparison with retries, for the 144-qubit code: estimated cycles of an average decode
(first run, ranking and retries together), and wrong answers, for both gate orders.

| Error rate | Processor | Rule | Retries side by side | Wrong answers, published order | Wrong answers, smaller puzzle | Average decode, published order (cycles) | Average decode, smaller puzzle (cycles) | Smaller puzzle / published |
|---|---|---|---|---|---|---|---|---|
| 0.003 | SpacemiT X60 | BP alone (decoder without retries) | | 11.70% | 13.57% | 4,810,279 | 4,118,815 | 0.86 |
| 0.003 | SpacemiT X60 | one batch of one-fault retries | 1 | 6.47% | 6.85% | 5,817,185 | 5,106,275 | 0.88 |
| 0.003 | SpacemiT X60 | table of 50 one-fault retries | 1 | 1.25% | 1.47% | 14,096,036 | 13,300,611 | 0.94 |
| 0.003 | SpacemiT X60 | table of 100 retries (1 to 10 faults) | 1 | 0.45% | 0.43% | 13,248,791 | 11,380,557 | 0.86 |
| 0.003 | SpacemiT A100 | BP alone (decoder without retries) | | 11.70% | 13.57% | 2,674,434 | 2,279,587 | 0.85 |
| 0.003 | SpacemiT A100 | one batch of one-fault retries | 7 | 2.93% | 3.18% | 3,607,846 | 3,171,526 | 0.88 |
| 0.003 | SpacemiT A100 | table of 50 one-fault retries | 7 | 1.25% | 1.47% | 5,359,406 | 4,878,206 | 0.91 |
| 0.003 | SpacemiT A100 | table of 100 retries (1 to 10 faults) | 7 | 0.45% | 0.43% | 4,883,449 | 4,148,197 | 0.85 |
| 0.004 | SpacemiT X60 | BP alone (decoder without retries) | | 35.50% | 35.37% | 8,084,577 | 7,126,037 | 0.88 |
| 0.004 | SpacemiT X60 | one batch of one-fault retries | 1 | 26.17% | 25.57% | 11,109,810 | 9,931,702 | 0.89 |
| 0.004 | SpacemiT X60 | table of 50 one-fault retries | 1 | 10.70% | 11.30% | 64,580,895 | 61,872,737 | 0.96 |
| 0.004 | SpacemiT X60 | table of 100 retries (1 to 10 faults) | 1 | 4.97% | 4.77% | 70,616,043 | 64,491,690 | 0.91 |
| 0.004 | SpacemiT A100 | BP alone (decoder without retries) | | 35.50% | 35.37% | 4,498,509 | 3,947,612 | 0.88 |
| 0.004 | SpacemiT A100 | one batch of one-fault retries | 7 | 17.47% | 17.17% | 8,298,971 | 7,360,652 | 0.89 |
| 0.004 | SpacemiT A100 | table of 50 one-fault retries | 7 | 10.70% | 11.30% | 20,601,420 | 19,247,118 | 0.93 |
| 0.004 | SpacemiT A100 | table of 100 retries (1 to 10 faults) | 7 | 4.97% | 4.77% | 20,998,565 | 18,730,389 | 0.89 |

In these runs the smaller-puzzle order keeps its time advantage when retries are added, and its wrong
answers are level with the published order's. That second part needs care: the wrong-answer columns come from
few runs per order (6,000 at error rate 0.003 and 3,000 at error rate 0.004), and the intervals in the tables above are wide.
The gate-order grading measured with many more runs that this order fails about 30% more often with the trusted decoder; these
runs are too few to show or to rule out a difference of that size with retries.

## Memory

| Puzzle | Vector length (bits) | Retries side by side | Read-only tables (bytes) | Messages, totals, counters (bytes) |
|---|---|---|---|---|
| 72-qubit code, published order | 256 | 1 | 4,253 | 14,724 |
| 72-qubit code, published order | 256 | 3 | 4,416 | 39,708 |
| 72-qubit code, published order | 1024 | 1 | 4,253 | 14,724 |
| 72-qubit code, published order | 1024 | 3 | 4,416 | 39,708 |
| 72-qubit code, published order | 1024 | 7 | 4,850 | 89,676 |
| 72-qubit code, published order | 1024 | 14 | 5,946 | 177,120 |
| 144-qubit code, published order | 256 | 1 | 7,429 | 57,960 |
| 144-qubit code, published order | 1024 | 1 | 7,429 | 57,960 |
| 144-qubit code, published order | 1024 | 3 | 7,753 | 156,312 |
| 144-qubit code, published order | 1024 | 7 | 8,617 | 353,016 |
| 144-qubit code, smaller-puzzle order | 256 | 1 | 7,151 | 56,232 |
| 144-qubit code, smaller-puzzle order | 1024 | 1 | 7,151 | 56,232 |
| 144-qubit code, smaller-puzzle order | 1024 | 3 | 7,475 | 151,128 |
| 144-qubit code, smaller-puzzle order | 1024 | 7 | 8,339 | 340,920 |

The tables include the table of 100 retries. The working memory grows with the number of retries side by side,
because every retry has its own messages.

## What this does and does not show

- **Checked:** the RISC-V decoder follows the Python rules exactly on every test case, at four vector lengths, in
  two simulators. The instruction counts are exact.
- **Estimated, not measured:** time. The prices are per-instruction measurements from real processors, added up;
  nothing was run on a board. In particular the estimate does not see memory, and a pass walks through all of the
  working memory: side by side, 14 retries of the 72-qubit code need 12 times and 7 retries of the 144-qubit code need 6 times the working memory of one retry.
  `riscv/board_timing.sh` runs the same decoder with a clock instead of the instruction counter, for a real board;
  `scripts/board_compare.py` puts its output next to this estimate.
- **The retries start afresh:** every retry begins with empty messages. Starting a retry from the stuck decoder's
  messages is a possible variant; it was not tried.
- **Ranking is plain code** (not vectorised): 0.5 to 1.0 of a pass's time, once per stuck decode.
- The table of 100 retries was drawn once with a fixed seed. Another seed gives another table and slightly
  different numbers.
- A retry that names a candidate the stuck decoder does not have is skipped, so a decode with few candidates
  runs fewer retries.

Generated by `scripts/retries_riscv.py`.
