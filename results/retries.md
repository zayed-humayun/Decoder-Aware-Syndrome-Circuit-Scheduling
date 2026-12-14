# Retries instead of the slow clean-up step

Idea from Wang, Li and Mueller (BP-SF: HPCA 2026 and arXiv 2610.13879); the implementation here is my own
(`das/retry.py`), built on the project's whole-number decoder. It is not the authors' code and does not use
their exact settings.

- **BP alone**: the whole-number decoder of the RISC-V decoder study, at most 100 passes. Stuck counts as a failure.
- **Retries**: when BP is stuck, the 50 faults whose guess flipped most often are the candidates.
  Each retry assumes a few of them happened and runs BP again for at most 60 passes. Two ways of
  choosing what to assume: *one fault each* (retry k assumes the k-th candidate), or *1 to 10 faults* (random
  sets of candidates, the sizes taking turns). Unless stated otherwise the first retry to fit wins, so that
  retries can run side by side and stop together.
- **Trusted decoder**: BP (1,000 passes) followed by the slow clean-up step (OSD), as in the decoder scoring.
- **BP, 1,000 passes**: BP alone, simply allowed to run ten times longer.

Every decoder sees the same simulated runs. Failure rates are per run (X and Z experiments added together),
with 95% intervals in brackets. All retry policies are judged on the same runs, so picking the best one
afterwards flatters it a little.

## 72-qubit code, 6 rounds, error rate 0.003

Runs: published order 24,000, smaller puzzle order 24,000.

Wrong answers:

| Decoder | published order | smaller puzzle order |
|---|---|---|
| BP alone | 5.58% (5.30 to 5.88) | 5.28% (5.00 to 5.57) |
| BP, 1,000 passes | 3.00% (2.80 to 3.23) | 3.22% (3.00 to 3.45) |
| BP + 1 retry, one assumed fault | 3.42% (3.19 to 3.65) | 3.20% (2.98 to 3.43) |
| BP + 3 retries, one assumed fault each | 2.55% (2.36 to 2.76) | 2.49% (2.30 to 2.69) |
| BP + 7 retries, one assumed fault each | 2.16% (1.99 to 2.35) | 2.18% (2.01 to 2.38) |
| BP + 10 retries, one assumed fault each | 2.00% (1.83 to 2.18) | 1.98% (1.81 to 2.17) |
| BP + 14 retries, one assumed fault each | 1.88% (1.71 to 2.05) | 1.89% (1.73 to 2.07) |
| BP + 20 retries, one assumed fault each | 1.82% (1.66 to 2.00) | 1.84% (1.68 to 2.02) |
| BP + 50 retries, one assumed fault each | 1.68% (1.53 to 1.85) | 1.78% (1.62 to 1.95) |
| BP + 10 retries, 1 to 10 assumed faults | 2.52% (2.33 to 2.73) | 2.47% (2.28 to 2.67) |
| BP + 50 retries, 1 to 10 assumed faults | 2.15% (1.97 to 2.34) | 2.23% (2.05 to 2.42) |
| BP + 100 retries, 1 to 10 assumed faults | 2.17% (1.99 to 2.36) | 2.23% (2.05 to 2.42) |
| BP + 14 retries, one assumed fault each, most likely fit wins | 1.84% (1.68 to 2.02) | 1.82% (1.66 to 2.00) |
| BP + 50 retries, one assumed fault each, most likely fit wins | 1.50% (1.36 to 1.67) | 1.58% (1.43 to 1.75) |
| BP + 100 retries, 1 to 10 assumed faults, most likely fit wins | 1.51% (1.37 to 1.67) | 1.57% (1.42 to 1.74) |
| Trusted decoder (BP + OSD) | 1.79% (1.63 to 1.96) | 1.83% (1.67 to 2.01) |

How often retries are needed, and what they cost (passes are BP passes over the whole puzzle):

| | published order | smaller puzzle order |
|---|---|---|
| Runs where BP is stuck (retries needed) | 4.98% | 4.54% |
| BP passes per run, before any retry | 15.5 | 12.7 |
| Still stuck after 3 retries, one assumed fault each | 1.567% | 1.325% |
| Passes until a retry wins, 3 retries, one assumed fault each | 30.0 | 27.7 |
| Retry passes added per run (all retries counted), 3 retries, one assumed fault each | 4.5 | 3.8 |
| Still stuck after 10 retries, one assumed fault each | 0.842% | 0.658% |
| Passes until a retry wins, 10 retries, one assumed fault each | 20.7 | 18.6 |
| Retry passes added per run (all retries counted), 10 retries, one assumed fault each | 10.3 | 8.4 |
| Still stuck after 50 retries, one assumed fault each | 0.233% | 0.204% |
| Passes until a retry wins, 50 retries, one assumed fault each | 12.0 | 10.7 |
| Retry passes added per run (all retries counted), 50 retries, one assumed fault each | 29.6 | 23.5 |
| Still stuck after 100 retries, 1 to 10 assumed faults | 0.050% | 0.042% |
| Passes until a retry wins, 100 retries, 1 to 10 assumed faults | 6.0 | 4.9 |
| Retry passes added per run (all retries counted), 100 retries, 1 to 10 assumed faults | 29.8 | 22.3 |
| Share of all retries that fit | 28% | 34% |
| Of the retries that fit, share that is right | 78% | 77% |
| Wrong with the trusted decoder / of those, also wrong with 50 one-fault retries | 429 / 175 | 440 / 171 |

## 72-qubit code, 6 rounds, error rate 0.001

Runs: published order 80,000, smaller puzzle order 80,000.

Wrong answers:

| Decoder | published order | smaller puzzle order |
|---|---|---|
| BP alone | 0.18% (0.15 to 0.21) | 0.14% (0.12 to 0.17) |
| BP, 1,000 passes | 0.07% (0.05 to 0.09) | 0.04% (0.03 to 0.06) |
| BP + 1 retry, one assumed fault | 0.06% (0.04 to 0.08) | 0.05% (0.03 to 0.06) |
| BP + 3 retries, one assumed fault each | 0.04% (0.03 to 0.06) | 0.03% (0.02 to 0.04) |
| BP + 7 retries, one assumed fault each | 0.04% (0.03 to 0.05) | 0.03% (0.02 to 0.04) |
| BP + 10 retries, one assumed fault each | 0.04% (0.03 to 0.05) | 0.03% (0.02 to 0.04) |
| BP + 14 retries, one assumed fault each | 0.04% (0.03 to 0.05) | 0.03% (0.02 to 0.04) |
| BP + 20 retries, one assumed fault each | 0.04% (0.03 to 0.05) | 0.03% (0.02 to 0.04) |
| BP + 50 retries, one assumed fault each | 0.04% (0.03 to 0.05) | 0.03% (0.02 to 0.04) |
| BP + 10 retries, 1 to 10 assumed faults | 0.05% (0.03 to 0.07) | 0.04% (0.03 to 0.05) |
| BP + 50 retries, 1 to 10 assumed faults | 0.04% (0.03 to 0.06) | 0.03% (0.02 to 0.04) |
| BP + 100 retries, 1 to 10 assumed faults | 0.04% (0.03 to 0.05) | 0.03% (0.02 to 0.04) |
| BP + 14 retries, one assumed fault each, most likely fit wins | 0.04% (0.03 to 0.05) | 0.03% (0.02 to 0.04) |
| BP + 50 retries, one assumed fault each, most likely fit wins | 0.04% (0.02 to 0.05) | 0.03% (0.02 to 0.04) |
| BP + 100 retries, 1 to 10 assumed faults, most likely fit wins | 0.04% (0.03 to 0.05) | 0.03% (0.02 to 0.04) |
| Trusted decoder (BP + OSD) | 0.04% (0.03 to 0.05) | 0.03% (0.02 to 0.05) |

How often retries are needed, and what they cost (passes are BP passes over the whole puzzle):

| | published order | smaller puzzle order |
|---|---|---|
| Runs where BP is stuck (retries needed) | 0.15% | 0.12% |
| BP passes per run, before any retry | 3.1 | 2.1 |
| Still stuck after 3 retries, one assumed fault each | 0.004% | 0.004% |
| Passes until a retry wins, 3 retries, one assumed fault each | 5.9 | 5.6 |
| Retry passes added per run (all retries counted), 3 retries, one assumed fault each | 0.0 | 0.0 |
| Still stuck after 10 retries, one assumed fault each | 0.000% | 0.001% |
| Passes until a retry wins, 10 retries, one assumed fault each | 3.7 | 3.3 |
| Retry passes added per run (all retries counted), 10 retries, one assumed fault each | 0.1 | 0.0 |
| Still stuck after 50 retries, one assumed fault each | 0.000% | 0.000% |
| Passes until a retry wins, 50 retries, one assumed fault each | 2.9 | 1.8 |
| Retry passes added per run (all retries counted), 50 retries, one assumed fault each | 0.2 | 0.1 |
| Still stuck after 100 retries, 1 to 10 assumed faults | 0.000% | 0.000% |
| Passes until a retry wins, 100 retries, 1 to 10 assumed faults | 1.4 | 1.3 |
| Retry passes added per run (all retries counted), 100 retries, 1 to 10 assumed faults | 0.2 | 0.2 |
| Share of all retries that fit | 64% | 70% |
| Of the retries that fit, share that is right | 93% | 94% |
| Wrong with the trusted decoder / of those, also wrong with 50 one-fault retries | 29 / 5 | 26 / 2 |

## 144-qubit code, 12 rounds, error rate 0.004

Runs: published order 3,000, smaller puzzle order 3,000.

Wrong answers:

| Decoder | published order | smaller puzzle order |
|---|---|---|
| BP alone | 35.50% (33.81 to 37.23) | 35.37% (33.68 to 37.10) |
| BP, 1,000 passes | 16.10% (14.83 to 17.46) | 19.43% (18.06 to 20.89) |
| BP + 1 retry, one assumed fault | 26.10% (24.56 to 27.70) | 25.60% (24.07 to 27.19) |
| BP + 3 retries, one assumed fault each | 20.33% (18.93 to 21.81) | 20.73% (19.32 to 22.22) |
| BP + 7 retries, one assumed fault each | 17.40% (16.09 to 18.80) | 17.20% (15.89 to 18.59) |
| BP + 10 retries, one assumed fault each | 15.83% (14.57 to 17.18) | 16.07% (14.80 to 17.42) |
| BP + 14 retries, one assumed fault each | 14.40% (13.19 to 15.70) | 14.77% (13.54 to 16.08) |
| BP + 20 retries, one assumed fault each | 13.33% (12.16 to 14.60) | 13.67% (12.48 to 14.94) |
| BP + 50 retries, one assumed fault each | 10.70% (9.64 to 11.86) | 11.40% (10.31 to 12.59) |
| BP + 10 retries, 1 to 10 assumed faults | 11.70% (10.60 to 12.90) | 12.20% (11.08 to 13.42) |
| BP + 50 retries, 1 to 10 assumed faults | 5.60% (4.83 to 6.48) | 6.53% (5.70 to 7.47) |
| BP + 100 retries, 1 to 10 assumed faults | 4.40% (3.72 to 5.19) | 5.03% (4.31 to 5.87) |
| BP + 14 retries, one assumed fault each, most likely fit wins | 14.40% (13.19 to 15.70) | 14.77% (13.54 to 16.08) |
| BP + 50 retries, one assumed fault each, most likely fit wins | 10.70% (9.64 to 11.86) | 11.33% (10.25 to 12.52) |
| BP + 100 retries, 1 to 10 assumed faults, most likely fit wins | 4.43% (3.75 to 5.23) | 5.00% (4.28 to 5.84) |
| Trusted decoder (BP + OSD) | 2.57% (2.06 to 3.20) | 2.83% (2.30 to 3.49) |

How often retries are needed, and what they cost (passes are BP passes over the whole puzzle):

| | published order | smaller puzzle order |
|---|---|---|
| Runs where BP is stuck (retries needed) | 35.50% | 35.37% |
| BP passes per run, before any retry | 59.9 | 55.7 |
| Still stuck after 3 retries, one assumed fault each | 20.333% | 20.733% |
| Passes until a retry wins, 3 retries, one assumed fault each | 48.1 | 46.9 |
| Retry passes added per run (all retries counted), 3 retries, one assumed fault each | 51.2 | 49.8 |
| Still stuck after 10 retries, one assumed fault each | 15.833% | 16.067% |
| Passes until a retry wins, 10 retries, one assumed fault each | 43.8 | 41.6 |
| Retry passes added per run (all retries counted), 10 retries, one assumed fault each | 155.4 | 147.2 |
| Still stuck after 50 retries, one assumed fault each | 10.667% | 11.300% |
| Passes until a retry wins, 50 retries, one assumed fault each | 38.2 | 35.0 |
| Retry passes added per run (all retries counted), 50 retries, one assumed fault each | 678.6 | 619.0 |
| Still stuck after 100 retries, 1 to 10 assumed faults | 4.333% | 4.667% |
| Passes until a retry wins, 100 retries, 1 to 10 assumed faults | 21.9 | 19.4 |
| Retry passes added per run (all retries counted), 100 retries, 1 to 10 assumed faults | 777.9 | 686.1 |
| Share of all retries that fit | 18% | 17% |
| Of the retries that fit, share that is right | 100% | 100% |
| Wrong with the trusted decoder / of those, also wrong with 50 one-fault retries | 77 / 60 | 85 / 69 |

## 144-qubit code, 12 rounds, error rate 0.003

Runs: published order 6,000, smaller puzzle order 6,000.

Wrong answers:

| Decoder | published order | smaller puzzle order |
|---|---|---|
| BP alone | 11.70% (10.91 to 12.54) | 13.57% (12.72 to 14.46) |
| BP, 1,000 passes | 4.13% (3.66 to 4.67) | 5.85% (5.28 to 6.47) |
| BP + 1 retry, one assumed fault | 6.45% (5.86 to 7.10) | 6.87% (6.25 to 7.53) |
| BP + 3 retries, one assumed fault each | 4.27% (3.78 to 4.81) | 4.45% (3.96 to 5.00) |
| BP + 7 retries, one assumed fault each | 2.93% (2.54 to 3.39) | 3.18% (2.77 to 3.66) |
| BP + 10 retries, one assumed fault each | 2.57% (2.20 to 3.00) | 2.77% (2.38 to 3.21) |
| BP + 14 retries, one assumed fault each | 2.30% (1.95 to 2.71) | 2.38% (2.03 to 2.80) |
| BP + 20 retries, one assumed fault each | 1.97% (1.64 to 2.35) | 2.05% (1.72 to 2.44) |
| BP + 50 retries, one assumed fault each | 1.27% (1.01 to 1.58) | 1.47% (1.19 to 1.80) |
| BP + 10 retries, 1 to 10 assumed faults | 1.63% (1.34 to 1.99) | 1.92% (1.60 to 2.30) |
| BP + 50 retries, 1 to 10 assumed faults | 0.48% (0.34 to 0.69) | 0.68% (0.50 to 0.93) |
| BP + 100 retries, 1 to 10 assumed faults | 0.35% (0.23 to 0.53) | 0.50% (0.35 to 0.71) |
| BP + 14 retries, one assumed fault each, most likely fit wins | 2.30% (1.95 to 2.71) | 2.38% (2.03 to 2.80) |
| BP + 50 retries, one assumed fault each, most likely fit wins | 1.27% (1.01 to 1.58) | 1.47% (1.19 to 1.80) |
| BP + 100 retries, 1 to 10 assumed faults, most likely fit wins | 0.35% (0.23 to 0.53) | 0.52% (0.36 to 0.73) |
| Trusted decoder (BP + OSD) | 0.30% (0.19 to 0.47) | 0.30% (0.19 to 0.47) |

How often retries are needed, and what they cost (passes are BP passes over the whole puzzle):

| | published order | smaller puzzle order |
|---|---|---|
| Runs where BP is stuck (retries needed) | 11.70% | 13.57% |
| BP passes per run, before any retry | 35.3 | 31.9 |
| Still stuck after 3 retries, one assumed fault each | 4.267% | 4.433% |
| Passes until a retry wins, 3 retries, one assumed fault each | 37.1 | 32.9 |
| Retry passes added per run (all retries counted), 3 retries, one assumed fault each | 13.0 | 13.4 |
| Still stuck after 10 retries, one assumed fault each | 2.567% | 2.750% |
| Passes until a retry wins, 10 retries, one assumed fault each | 30.8 | 26.3 |
| Retry passes added per run (all retries counted), 10 retries, one assumed fault each | 36.0 | 35.7 |
| Still stuck after 50 retries, one assumed fault each | 1.267% | 1.433% |
| Passes until a retry wins, 50 retries, one assumed fault each | 24.6 | 20.6 |
| Retry passes added per run (all retries counted), 50 retries, one assumed fault each | 143.8 | 139.4 |
| Still stuck after 100 retries, 1 to 10 assumed faults | 0.350% | 0.417% |
| Passes until a retry wins, 100 retries, 1 to 10 assumed faults | 10.8 | 8.7 |
| Retry passes added per run (all retries counted), 100 retries, 1 to 10 assumed faults | 126.1 | 117.8 |
| Share of all retries that fit | 31% | 30% |
| Of the retries that fit, share that is right | 100% | 100% |
| Wrong with the trusted decoder / of those, also wrong with 50 one-fault retries | 18 / 9 | 18 / 13 |

## On the RISC-V decoder: retries side by side in one set of registers (the estimate made before building it)

**This decoder is built and checked for RISC-V in `results/retries_riscv.md`**, which also puts the built
decoder's numbers next to this estimate. The numbers below are the estimate as it was made before the decoder existed.

The pattern-aware decoder of the RISC-V decoder study keeps one puzzle in N vector lanes (N = 36 for the 72-qubit code, 72
for the 144-qubit code). The retries are independent puzzles of the same shape, so several can sit side by side
in the same registers and share every instruction. How many fit depends on the register group: a group of g
registers of V bits has g x V/8 lanes. A larger group holds more retries, but each instruction on it costs more
time, so this is not free. The table prices it with the time estimate: the instructions the slide
version executed, priced again with the larger register group (`das/cost.py`).

- **Price of a pass**: estimated time of one pass over all the side-by-side puzzles, with an ordinary pass (one
  puzzle, smallest group that fits) as 1.
- **Retry passes per unit of time**: retries x 1 / price. Above 1 means side by side beats one retry at a time.
- **Wrong answers** and **extra time**: from the simulation above, with exactly that many one-fault retries.
  Extra time is the average added to a run's decoding time (retries are only needed when BP is stuck).

Not in this estimate: the lane rotation has to work on every block of N lanes, and each block needs its own
test for "fits"; those few extra instructions are not in the price. The prices are measured at full register
length, as in the time estimate.

72-qubit code, 6 rounds, error rate 0.003:

| Processor | Register group | Retries side by side | Price of a pass | Retry passes per unit of time | Wrong answers, published order | Extra time, published order | Wrong answers, smaller puzzle order | Extra time, smaller puzzle order |
|---|---|---|---|---|---|---|---|---|
| any | | 0 (BP alone) | | | 5.58% (5.30 to 5.88) | none | 5.28% (5.00 to 5.57) | none |
| SpacemiT X60 (256 bits) | 2 | 1 | 1.00 | 1.00 | 3.42% (3.19 to 3.65) | +13% | 3.20% (2.98 to 3.43) | +13% |
| SpacemiT X60 (256 bits) | 4 | 3 | 1.73 | 1.74 | 2.55% (2.36 to 2.76) | +17% | 2.49% (2.30 to 2.69) | +17% |
| SpacemiT X100 (256 bits) | 2 | 1 | 1.00 | 1.00 | 3.42% (3.19 to 3.65) | +13% | 3.20% (2.98 to 3.43) | +13% |
| SpacemiT X100 (256 bits) | 4 | 3 | 1.79 | 1.67 | 2.55% (2.36 to 2.76) | +17% | 2.49% (2.30 to 2.69) | +18% |
| Tenstorrent Ascalon X (256 bits) | 2 | 1 | 1.00 | 1.00 | 3.42% (3.19 to 3.65) | +13% | 3.20% (2.98 to 3.43) | +13% |
| Tenstorrent Ascalon X (256 bits) | 4 | 3 | 1.92 | 1.56 | 2.55% (2.36 to 2.76) | +19% | 2.49% (2.30 to 2.69) | +19% |
| SpacemiT A100 (1024 bits) | 1 | 3 | 1.00 | 3.00 | 2.55% (2.36 to 2.76) | +10% | 2.49% (2.30 to 2.69) | +10% |
| SpacemiT A100 (1024 bits) | 2 | 7 | 1.68 | 4.16 | 2.16% (1.99 to 2.35) | +13% | 2.18% (2.01 to 2.38) | +13% |
| SpacemiT A100 (1024 bits) | 4 | 14 | 3.07 | 4.55 | 1.88% (1.71 to 2.05) | +18% | 1.89% (1.73 to 2.07) | +18% |
| (trusted decoder, for comparison) | | | | | 1.79% (1.63 to 1.96) |  | 1.83% (1.67 to 2.01) |  |

72-qubit code, 6 rounds, error rate 0.001:

| Processor | Register group | Retries side by side | Price of a pass | Retry passes per unit of time | Wrong answers, published order | Extra time, published order | Wrong answers, smaller puzzle order | Extra time, smaller puzzle order |
|---|---|---|---|---|---|---|---|---|
| any | | 0 (BP alone) | | | 0.18% (0.15 to 0.21) | none | 0.14% (0.12 to 0.17) | none |
| SpacemiT X60 (256 bits) | 2 | 1 | 1.00 | 1.00 | 0.06% (0.04 to 0.08) | +1% | 0.05% (0.03 to 0.06) | +1% |
| SpacemiT X60 (256 bits) | 4 | 3 | 1.73 | 1.74 | 0.04% (0.03 to 0.06) | +0% | 0.03% (0.02 to 0.04) | +1% |
| SpacemiT X100 (256 bits) | 2 | 1 | 1.00 | 1.00 | 0.06% (0.04 to 0.08) | +1% | 0.05% (0.03 to 0.06) | +1% |
| SpacemiT X100 (256 bits) | 4 | 3 | 1.79 | 1.67 | 0.04% (0.03 to 0.06) | +1% | 0.03% (0.02 to 0.04) | +1% |
| Tenstorrent Ascalon X (256 bits) | 2 | 1 | 1.00 | 1.00 | 0.06% (0.04 to 0.08) | +1% | 0.05% (0.03 to 0.06) | +1% |
| Tenstorrent Ascalon X (256 bits) | 4 | 3 | 1.92 | 1.56 | 0.04% (0.03 to 0.06) | +1% | 0.03% (0.02 to 0.04) | +1% |
| SpacemiT A100 (1024 bits) | 1 | 3 | 1.00 | 3.00 | 0.04% (0.03 to 0.06) | +0% | 0.03% (0.02 to 0.04) | +0% |
| SpacemiT A100 (1024 bits) | 2 | 7 | 1.68 | 4.16 | 0.04% (0.03 to 0.05) | +0% | 0.03% (0.02 to 0.04) | +0% |
| SpacemiT A100 (1024 bits) | 4 | 14 | 3.07 | 4.55 | 0.04% (0.03 to 0.05) | +1% | 0.03% (0.02 to 0.04) | +1% |
| (trusted decoder, for comparison) | | | | | 0.04% (0.03 to 0.05) |  | 0.03% (0.02 to 0.05) |  |

144-qubit code, 12 rounds, error rate 0.004:

| Processor | Register group | Retries side by side | Price of a pass | Retry passes per unit of time | Wrong answers, published order | Extra time, published order | Wrong answers, smaller puzzle order | Extra time, smaller puzzle order |
|---|---|---|---|---|---|---|---|---|
| any | | 0 (BP alone) | | | 35.50% (33.81 to 37.23) | none | 35.37% (33.68 to 37.10) | none |
| SpacemiT X60 (256 bits) | 4 | 1 | 1.00 | 1.00 | 26.10% (24.56 to 27.70) | +31% | 25.60% (24.07 to 27.19) | +33% |
| SpacemiT X100 (256 bits) | 4 | 1 | 1.00 | 1.00 | 26.10% (24.56 to 27.70) | +31% | 25.60% (24.07 to 27.19) | +33% |
| Tenstorrent Ascalon X (256 bits) | 4 | 1 | 1.00 | 1.00 | 26.10% (24.56 to 27.70) | +31% | 25.60% (24.07 to 27.19) | +33% |
| SpacemiT A100 (1024 bits) | 1 | 1 | 1.00 | 1.00 | 26.10% (24.56 to 27.70) | +31% | 25.60% (24.07 to 27.19) | +33% |
| SpacemiT A100 (1024 bits) | 2 | 3 | 1.68 | 1.78 | 20.33% (18.93 to 21.81) | +48% | 20.73% (19.32 to 22.22) | +50% |
| SpacemiT A100 (1024 bits) | 4 | 7 | 3.08 | 2.27 | 17.40% (16.09 to 18.80) | +82% | 17.20% (15.89 to 18.59) | +84% |
| (trusted decoder, for comparison) | | | | | 2.57% (2.06 to 3.20) |  | 2.83% (2.30 to 3.49) |  |

144-qubit code, 12 rounds, error rate 0.003:

| Processor | Register group | Retries side by side | Price of a pass | Retry passes per unit of time | Wrong answers, published order | Extra time, published order | Wrong answers, smaller puzzle order | Extra time, smaller puzzle order |
|---|---|---|---|---|---|---|---|---|
| any | | 0 (BP alone) | | | 11.70% (10.91 to 12.54) | none | 13.57% (12.72 to 14.46) | none |
| SpacemiT X60 (256 bits) | 4 | 1 | 1.00 | 1.00 | 6.45% (5.86 to 7.10) | +15% | 6.87% (6.25 to 7.53) | +17% |
| SpacemiT X100 (256 bits) | 4 | 1 | 1.00 | 1.00 | 6.45% (5.86 to 7.10) | +15% | 6.87% (6.25 to 7.53) | +17% |
| Tenstorrent Ascalon X (256 bits) | 4 | 1 | 1.00 | 1.00 | 6.45% (5.86 to 7.10) | +15% | 6.87% (6.25 to 7.53) | +17% |
| SpacemiT A100 (1024 bits) | 1 | 1 | 1.00 | 1.00 | 6.45% (5.86 to 7.10) | +15% | 6.87% (6.25 to 7.53) | +17% |
| SpacemiT A100 (1024 bits) | 2 | 3 | 1.68 | 1.78 | 4.27% (3.78 to 4.81) | +21% | 4.45% (3.96 to 5.00) | +24% |
| SpacemiT A100 (1024 bits) | 4 | 7 | 3.08 | 2.27 | 2.93% (2.54 to 3.39) | +33% | 3.18% (2.77 to 3.66) | +37% |
| (trusted decoder, for comparison) | | | | | 0.30% (0.19 to 0.47) |  | 0.30% (0.19 to 0.47) |  |
