# Phase 8: small and adaptive decoding windows

Idea from ADaPT (Oberoi, Viszlai, Chong, arXiv 2605.01149); the implementation is my own (`das/window.py`) and
uses a simpler trust signal than the paper.

- A long memory experiment is decoded one window of W rounds at a time; each step makes the decisions about the
  oldest round final and moves on by one round. The usual choice is W = d (the code distance).
- **Adaptive**: decode with a small window first; where that attempt is not trusted, decode the same place again
  with a bigger window. Two trust rules: BP solved the small window at all (within 100 passes), or BP solved it
  within 10 passes.
- Inside every window: BP, at most 100 passes, then the slow clean-up step (OSD) if BP is stuck.
- **Failures per round**: 95% interval in brackets, X and Z experiments added together. **Work per round**:
  connections x BP passes summed over all windows, divided by the number of rounds, with the window of d rounds
  as 1 (it is what the pattern-aware RISC-V decoder's time follows: its instructions per pass grow with the
  connections). A window in which no detector is left to explain needs no decoding and counts as 0 passes.
  **Second tries**: share of steps where the bigger window was used. **Clean-up**: share of window decodings
  where BP was stuck and OSD ran.
- **All at once** decodes the whole experiment in one piece. It cannot be done in real time and is only a reference.

## 72-qubit code, 30 rounds, error rate 0.003

Runs: published order 4,000, smaller puzzle order 4,000.

Published order:

| Window | Failures per round | Work per round | BP passes per window | Second tries | Clean-up |
|---|---|---|---|---|---|
| fixed 6 | 3.49e-03 (3.16e-03 to 3.85e-03) | 1.00 | 25.9 |  | 15.6% |
| fixed 4 | 3.67e-03 (3.34e-03 to 4.04e-03) | 0.59 | 21.8 |  | 13.6% |
| fixed 3 | 4.02e-03 (3.66e-03 to 4.40e-03) | 0.39 | 19.4 |  | 12.5% |
| fixed 2 | 6.47e-03 (6.01e-03 to 6.96e-03) | 0.21 | 16.1 |  | 10.7% |
| 2, then 3 if BP is stuck | 3.98e-03 (3.63e-03 to 4.36e-03) | 0.30 | 18.2 | 10.4% | 12.3% |
| 2, then 3 unless BP solved it within 10 passes | 4.03e-03 (3.67e-03 to 4.41e-03) | 0.36 | 19.3 | 20.3% | 12.7% |
| 2, then 6 if BP is stuck | 3.59e-03 (3.26e-03 to 3.95e-03) | 0.37 | 17.8 | 10.4% | 11.7% |
| 2, then 6 unless BP solved it within 10 passes | 3.51e-03 (3.18e-03 to 3.87e-03) | 0.49 | 19.0 | 20.2% | 12.1% |
| 3, then 6 if BP is stuck | 3.40e-03 (3.07e-03 to 3.75e-03) | 0.60 | 21.7 | 12.4% | 14.1% |
| 3, then 6 unless BP solved it within 10 passes | 3.45e-03 (3.13e-03 to 3.81e-03) | 0.78 | 23.1 | 26.6% | 14.4% |
| all at once (reference) | 3.83e-03 (3.49e-03 to 4.21e-03) | 0.38 | 48.2 |  | 24.8% |

Smaller puzzle order:

| Window | Failures per round | Work per round | BP passes per window | Second tries | Clean-up |
|---|---|---|---|---|---|
| fixed 6 | 3.61e-03 (3.27e-03 to 3.97e-03) | 1.00 | 24.0 |  | 16.2% |
| fixed 4 | 3.75e-03 (3.41e-03 to 4.12e-03) | 0.60 | 20.6 |  | 14.5% |
| fixed 3 | 4.28e-03 (3.91e-03 to 4.68e-03) | 0.41 | 18.6 |  | 13.5% |
| fixed 2 | 7.18e-03 (6.70e-03 to 7.70e-03) | 0.23 | 16.1 |  | 11.9% |
| 2, then 3 if BP is stuck | 4.27e-03 (3.91e-03 to 4.67e-03) | 0.32 | 18.1 | 11.5% | 13.4% |
| 2, then 3 unless BP solved it within 10 passes | 4.26e-03 (3.90e-03 to 4.66e-03) | 0.36 | 18.7 | 17.4% | 13.8% |
| 2, then 6 if BP is stuck | 3.70e-03 (3.36e-03 to 4.07e-03) | 0.39 | 17.4 | 11.4% | 12.6% |
| 2, then 6 unless BP solved it within 10 passes | 3.68e-03 (3.35e-03 to 4.05e-03) | 0.46 | 18.1 | 17.4% | 12.8% |
| 3, then 6 if BP is stuck | 3.57e-03 (3.24e-03 to 3.93e-03) | 0.62 | 20.7 | 13.4% | 14.9% |
| 3, then 6 unless BP solved it within 10 passes | 3.63e-03 (3.29e-03 to 3.99e-03) | 0.73 | 21.5 | 21.7% | 15.1% |
| all at once (reference) | 3.87e-03 (3.52e-03 to 4.25e-03) | 0.36 | 42.4 |  | 23.1% |

## 72-qubit code, 30 rounds, error rate 0.002

Runs: published order 4,000, smaller puzzle order 4,000.

Published order:

| Window | Failures per round | Work per round | BP passes per window | Second tries | Clean-up |
|---|---|---|---|---|---|
| fixed 6 | 5.04e-04 (3.91e-04 to 6.48e-04) | 1.00 | 13.2 |  | 6.1% |
| fixed 4 | 6.39e-04 (5.11e-04 to 8.00e-04) | 0.59 | 11.2 |  | 5.6% |
| fixed 3 | 5.63e-04 (4.43e-04 to 7.15e-04) | 0.40 | 10.0 |  | 5.3% |
| fixed 2 | 1.06e-03 (8.88e-04 to 1.26e-03) | 0.21 | 8.3 |  | 4.6% |
| 2, then 3 if BP is stuck | 5.80e-04 (4.58e-04 to 7.34e-04) | 0.26 | 8.9 | 4.6% | 5.1% |
| 2, then 3 unless BP solved it within 10 passes | 5.80e-04 (4.58e-04 to 7.34e-04) | 0.31 | 9.7 | 10.3% | 5.3% |
| 2, then 6 if BP is stuck | 5.12e-04 (3.99e-04 to 6.58e-04) | 0.29 | 8.7 | 4.6% | 4.8% |
| 2, then 6 unless BP solved it within 10 passes | 5.21e-04 (4.06e-04 to 6.67e-04) | 0.39 | 9.4 | 10.2% | 4.9% |
| 3, then 6 if BP is stuck | 4.95e-04 (3.84e-04 to 6.38e-04) | 0.50 | 10.6 | 5.3% | 5.6% |
| 3, then 6 unless BP solved it within 10 passes | 5.04e-04 (3.91e-04 to 6.48e-04) | 0.66 | 11.7 | 13.7% | 5.8% |
| all at once (reference) | 5.88e-04 (4.66e-04 to 7.43e-04) | 0.39 | 25.0 |  | 6.0% |

Smaller puzzle order:

| Window | Failures per round | Work per round | BP passes per window | Second tries | Clean-up |
|---|---|---|---|---|---|
| fixed 6 | 5.38e-04 (4.21e-04 to 6.86e-04) | 1.00 | 11.6 |  | 6.6% |
| fixed 4 | 5.29e-04 (4.13e-04 to 6.77e-04) | 0.61 | 10.2 |  | 6.2% |
| fixed 3 | 6.56e-04 (5.26e-04 to 8.19e-04) | 0.42 | 9.3 |  | 5.9% |
| fixed 2 | 1.08e-03 (9.11e-04 to 1.29e-03) | 0.24 | 8.1 |  | 5.3% |
| 2, then 3 if BP is stuck | 6.65e-04 (5.33e-04 to 8.28e-04) | 0.29 | 8.9 | 5.2% | 5.8% |
| 2, then 3 unless BP solved it within 10 passes | 6.82e-04 (5.48e-04 to 8.47e-04) | 0.32 | 9.2 | 8.4% | 5.9% |
| 2, then 6 if BP is stuck | 5.97e-04 (4.73e-04 to 7.52e-04) | 0.32 | 8.6 | 5.2% | 5.4% |
| 2, then 6 unless BP solved it within 10 passes | 5.71e-04 (4.51e-04 to 7.24e-04) | 0.38 | 8.9 | 8.4% | 5.5% |
| 3, then 6 if BP is stuck | 5.21e-04 (4.06e-04 to 6.67e-04) | 0.53 | 10.0 | 5.8% | 6.2% |
| 3, then 6 unless BP solved it within 10 passes | 5.38e-04 (4.21e-04 to 6.86e-04) | 0.62 | 10.4 | 10.2% | 6.3% |
| all at once (reference) | 5.46e-04 (4.28e-04 to 6.96e-04) | 0.35 | 19.6 |  | 6.8% |

## 144-qubit code, 36 rounds, error rate 0.003

Runs: published order 300.

Published order:

| Window | Failures per round | Work per round | BP passes per window | Second tries | Clean-up |
|---|---|---|---|---|---|
| fixed 12 | 3.73e-04 (1.45e-04 to 9.54e-04) | 1.00 | 52.2 |  | 33.4% |
| fixed 8 | 2.79e-04 (9.48e-05 to 8.17e-04) | 0.65 | 45.0 |  | 29.0% |
| fixed 6 | 5.61e-04 (2.57e-04 to 1.22e-03) | 0.47 | 40.8 |  | 26.8% |
| fixed 4 | 4.67e-04 (1.99e-04 to 1.09e-03) | 0.28 | 35.6 |  | 24.0% |
| 4, then 6 if BP is stuck | 4.67e-04 (1.99e-04 to 1.09e-03) | 0.42 | 38.7 | 24.1% | 26.2% |
| 4, then 6 unless BP solved it within 10 passes | 5.61e-04 (2.57e-04 to 1.22e-03) | 0.57 | 40.1 | 53.5% | 26.5% |
| 4, then 12 if BP is stuck | 3.73e-04 (1.45e-04 to 9.54e-04) | 0.54 | 40.0 | 24.0% | 27.0% |
| 4, then 12 unless BP solved it within 10 passes | 3.73e-04 (1.45e-04 to 9.54e-04) | 0.83 | 42.9 | 53.0% | 28.3% |
| 6, then 12 if BP is stuck | 3.73e-04 (1.45e-04 to 9.54e-04) | 0.76 | 44.7 | 26.6% | 29.9% |
| 6, then 12 unless BP solved it within 10 passes | 3.73e-04 (1.45e-04 to 9.54e-04) | 1.11 | 47.1 | 63.8% | 30.7% |
| all at once (reference) | 2.79e-04 (9.48e-05 to 8.17e-04) | 0.15 | 64.0 |  | 35.0% |
