# Phase 3 results: every same-length gate order, graded

The 936 working gate orders fall into a few families of look-alike puzzles for each code (`results/phase3_orders.md`). One or two orders of each family are graded here. A gate order is written as the neighbour used in each of the 7 layers, `-` meaning the checks rest.

- **Fooled by**: the smallest number of faults found that changes the stored information without
  setting off any detector (an upper bound on the circuit distance). Larger is better.
- **Work per run**: connections x average BP passes (BP stopped at 100 passes), relative to the
  published order. Smaller is better.
- **Failures per round**: with the trusted decoder, 95% interval in brackets. Smaller is better.


## [[72,12,6]]: 11 families

How few faults fool one order of each family:

| Family | Orders in family | Puzzle size | Gate order (X checks / Z checks) | Fooled by | Search (rounds, trials per experiment, experiments) |
|---|---|---|---|---|---|
| 1 | 24 | smaller | -031524 / 152403- | 5 | 6, 300, XZ |
| 1 | 24 | smaller | -032415 / 241503- | 5 | 6, 300, XZ |
| 2 | 12 | smaller | -041325 / 250413- | 3 | 6, 300, XZ |
| 2 | 12 | smaller | -042513 / 042513- | 3 | 6, 300, XZ |
| 3 | 12 | smaller | -041523 / 052413- | 5 | 6, 300, XZ |
| 3 | 12 | smaller | -042315 / 240513- | 5 | 6, 300, XZ |
| 4 | 12 | smaller | -031425 / 251403- | 3 | 6, 300, XZ |
| 4 | 12 | smaller | -052413 / 041523- | 3 | 6, 300, XZ |
| 5 | 12 | smaller | -032514 / 142503- | 4 | 6, 300, XZ |
| 5 | 12 | smaller | -051324 / 150423- | 4 | 6, 300, XZ |
| 6 | 144 | standard | -034512 / 451023- | 6 | 6, 300, XZ |
| 6 | 144 | standard | -143502 / 350124- (published) | 6 | 6, 300, XZ |
| 7 | 144 | standard | -034512 / 450213- | 6 | 6, 300, XZ |
| 7 | 144 | standard | -034512 / 540213- | 6 | 6, 300, XZ |
| 8 | 144 | standard | -034512 / 451203- | 6 | 6, 300, XZ |
| 8 | 144 | standard | -034512 / 541203- | 6 | 6, 300, XZ |
| 9 | 144 | standard | -034512 / 452013- | 6 | 6, 300, XZ |
| 9 | 144 | standard | -034512 / 542013- | 6 | 6, 300, XZ |
| 10 | 144 | standard | -034512 / 450123- | 6 | 6, 300, XZ |
| 10 | 144 | standard | -034512 / 540123- | 6 | 6, 300, XZ |
| 11 | 144 | standard | -034512 / 452103- | 6 | 6, 300, XZ |
| 11 | 144 | standard | -034512 / 542103- | 6 | 6, 300, XZ |

Decoder effort and accuracy at error rate 0.001, 6 rounds:

| Family | Gate order (X checks / Z checks) | Fooled by | Connections | To store | Heaviest row | BP passes | Work per run | Failures per round | Runs | Failures |
|---|---|---|---|---|---|---|---|---|---|---|
| 1 | -031524 / 152403- | 5 | 7344 | 204 | 33 | 2.2 | 0.63 | 7.68e-05 (6.32e-05 to 9.34e-05) | 868,250 | 200 |
| 3 | -041523 / 052413- | 5 | 7344 | 204 | 33 | 2.2 | 0.63 | 8.49e-05 (6.98e-05 to 1.03e-04) | 786,000 | 200 |
| 6 | -143502 / 350124- (published) | 6 | 7776 | 216 | 35 | 3.2 | 1.00 | 8.81e-05 (7.25e-05 to 1.07e-04) | 756,750 | 200 |

Decoder effort and accuracy at error rate 0.003, 6 rounds:

| Family | Gate order (X checks / Z checks) | Fooled by | Connections | To store | Heaviest row | BP passes | Work per run | Failures per round | Runs | Failures |
|---|---|---|---|---|---|---|---|---|---|---|
| 1 | -031524 / 152403- | 5 | 7344 | 204 | 33 | 12.2 | 0.75 | 6.12e-03 (5.55e-03 to 6.74e-03) | 44,000 | 802 |
| 1 | -032415 / 241503- | 5 | 7344 | 204 | 33 | 12.4 | 0.77 | 6.88e-03 (6.25e-03 to 7.59e-03) | 39,250 | 805 |
| 2 | -041325 / 250413- | 3 | 7344 | 204 | 33 | 12.8 | 0.79 | 1.23e-02 (1.12e-02 to 1.36e-02) | 22,250 | 813 |
| 2 | -042513 / 042513- | 3 | 7344 | 204 | 33 | 13.0 | 0.80 | 1.18e-02 (1.07e-02 to 1.30e-02) | 23,250 | 814 |
| 3 | -041523 / 052413- | 5 | 7344 | 204 | 33 | 12.5 | 0.77 | 6.31e-03 (5.72e-03 to 6.95e-03) | 42,750 | 804 |
| 3 | -042315 / 240513- | 5 | 7344 | 204 | 33 | 12.4 | 0.77 | 6.80e-03 (6.17e-03 to 7.49e-03) | 39,750 | 805 |
| 4 | -031425 / 251403- | 3 | 7344 | 204 | 33 | 12.5 | 0.77 | 8.72e-03 (7.91e-03 to 9.61e-03) | 31,000 | 804 |
| 4 | -052413 / 041523- | 3 | 7344 | 204 | 33 | 12.3 | 0.76 | 9.10e-03 (8.26e-03 to 1.00e-02) | 29,750 | 805 |
| 5 | -032514 / 142503- | 4 | 7344 | 204 | 33 | 12.6 | 0.78 | 8.05e-03 (7.30e-03 to 8.87e-03) | 33,500 | 802 |
| 5 | -051324 / 150423- | 4 | 7344 | 204 | 33 | 12.6 | 0.78 | 8.27e-03 (7.51e-03 to 9.12e-03) | 32,750 | 804 |
| 6 | -034512 / 451023- | 6 | 7776 | 216 | 35 | 15.1 | 0.99 | 5.96e-03 (5.41e-03 to 6.57e-03) | 45,250 | 804 |
| 6 | -143502 / 350124- (published) | 6 | 7776 | 216 | 35 | 15.3 | 1.00 | 5.64e-03 (5.11e-03 to 6.21e-03) | 48,000 | 807 |
| 7 | -034512 / 450213- | 6 | 7776 | 216 | 35 | 15.4 | 1.00 | 5.77e-03 (5.23e-03 to 6.36e-03) | 46,750 | 804 |
| 7 | -034512 / 540213- | 6 | 7776 | 216 | 35 | 15.2 | 0.99 | 5.99e-03 (5.43e-03 to 6.60e-03) | 45,000 | 803 |
| 8 | -034512 / 451203- | 6 | 7776 | 216 | 35 | 15.2 | 0.99 | 5.93e-03 (5.38e-03 to 6.54e-03) | 45,500 | 804 |
| 8 | -034512 / 541203- | 6 | 7776 | 216 | 35 | 15.0 | 0.98 | 5.81e-03 (5.27e-03 to 6.40e-03) | 46,500 | 803 |
| 9 | -034512 / 452013- | 6 | 7776 | 216 | 35 | 15.4 | 1.01 | 6.19e-03 (5.62e-03 to 6.83e-03) | 43,500 | 803 |
| 9 | -034512 / 542013- | 6 | 7776 | 216 | 35 | 15.4 | 1.00 | 6.15e-03 (5.58e-03 to 6.78e-03) | 43,750 | 802 |
| 10 | -034512 / 450123- | 6 | 7776 | 216 | 35 | 15.3 | 1.00 | 5.79e-03 (5.25e-03 to 6.38e-03) | 46,500 | 803 |
| 10 | -034512 / 540123- | 6 | 7776 | 216 | 35 | 15.2 | 1.00 | 5.51e-03 (4.99e-03 to 6.07e-03) | 48,750 | 801 |
| 11 | -034512 / 452103- | 6 | 7776 | 216 | 35 | 15.4 | 1.01 | 5.96e-03 (5.41e-03 to 6.57e-03) | 45,250 | 803 |
| 11 | -034512 / 542103- | 6 | 7776 | 216 | 35 | 15.4 | 1.01 | 5.95e-03 (5.40e-03 to 6.56e-03) | 45,250 | 803 |

Gate orders from a published tuning tool (Proxima, arXiv:2611.19715), all built in one common layout (the CNOT layers, then one step that measures and re-prepares every ancilla), so their numbers compare with each other. The IBM order in the IBM layout, from the tables above, is repeated for reference.


Error rate 0.001, 6 rounds:

| Circuit | Gate order (X checks / Z checks) | Fooled by | Connections | Heaviest row | BP passes | Work per run (IBM order = 1) | Failures per round | Runs | Failures |
|---|---|---|---|---|---|---|---|---|---|
| IBM order, 7 layers | -143502 / 350124- | 6 | 7776 | 35 | 3.1 | 1.00 | 8.44e-05 (6.94e-05 to 1.03e-04) | 792,000 | 200 |
| Proxima order, 8 layers | 234-0-51 / 42-3-015 | 6 | 7344 | 33 | 2.9 | 0.89 | 1.03e-04 (8.49e-05 to 1.26e-04) | 647,500 | 200 |
| IBM order, IBM layout | -143502 / 350124- | 6 | 7776 | 35 | 3.2 | 1.05 | 8.81e-05 (7.25e-05 to 1.07e-04) | 756,750 | 200 |

Error rate 0.003, 6 rounds:

| Circuit | Gate order (X checks / Z checks) | Fooled by | Connections | Heaviest row | BP passes | Work per run (IBM order = 1) | Failures per round | Runs | Failures |
|---|---|---|---|---|---|---|---|---|---|
| IBM order, 7 layers | -143502 / 350124- | 6 | 7776 | 35 | 15.9 | 1.00 | 6.64e-03 (6.03e-03 to 7.32e-03) | 40,750 | 805 |
| Proxima order, 7 layers | 01435-2 / -501234 | 6 | 7776 | 35 | 15.9 | 1.00 | 6.85e-03 (6.21e-03 to 7.55e-03) | 40,750 | 804 |
| Proxima order, 8 layers | 234-0-51 / 42-3-015 | 6 | 7344 | 33 | 22.2 | 1.32 | 1.48e-02 (1.34e-02 to 1.63e-02) | 18,500 | 810 |
| IBM order, IBM layout | -143502 / 350124- | 6 | 7776 | 35 | 15.3 | 0.96 | 5.64e-03 (5.11e-03 to 6.21e-03) | 48,000 | 807 |

Search behind "fooled by" (rounds, trials per experiment, experiments): IBM order, 7 layers: 6, 300, XZ; Proxima order, 7 layers: 6, 300, XZ; Proxima order, 8 layers: 6, 300, XZ.

## [[144,12,12]]: 15 families

How few faults fool one order of each family:

| Family | Orders in family | Puzzle size | Gate order (X checks / Z checks) | Fooled by | Search (rounds, trials per experiment, experiments) |
|---|---|---|---|---|---|
| 1 | 32 | smaller | -031425 / 251403- | 6 | 4, 2,000, X |
| 2 | 12 | smaller | -051423 / 051423- | 9 | 4, 6,000, XZ |
| 3 | 6 | smaller | -052413 / 041523- | 6 | 4, 2,000, X |
| 4 | 6 | smaller | -130425 / 251304- | 6 | 4, 2,000, X |
| 5 | 4 | smaller | -051324 / 150423- | 8 | 4, 2,000, X |
| 6 | 4 | smaller | -032514 / 142503- | 8 | 4, 2,000, X |
| 7 | 4 | smaller | -041325 / 250413- | 6 | 4, 2,000, X |
| 8 | 2 | smaller | -042513 / 042513- | 6 | 4, 2,000, X |
| 9 | 2 | smaller | -132504 / 132504- | 6 | 4, 2,000, X |
| 10 | 144 | standard | -034512 / 452103- | 8 | 4, 2,000, X |
| 11 | 144 | standard | -034512 / 450123- | 9 | 4, 2,000, X |
| 12 | 144 | standard | -034512 / 450213- | 8 | 4, 2,000, X |
| 13 | 144 | standard | -034512 / 452013- | 8 | 4, 2,000, X |
| 14 | 144 | standard | -143502 / 350124- (published) | 10 | 4, 6,000, XZ |
| 15 | 144 | standard | -034512 / 451203- | 9 | 4, 2,000, X |

Decoder effort and accuracy at error rate 0.003, 12 rounds:

| Family | Gate order (X checks / Z checks) | Fooled by | Connections | To store | Heaviest row | BP passes | Work per run | Failures per round | Runs | Failures |
|---|---|---|---|---|---|---|---|---|---|---|
| 2 | -051423 / 051423- | 9 | 28944 | 402 | 33 | 31.2 | 0.83 | 5.66e-04 (4.66e-04 to 6.88e-04) | 59,250 | 201 |
| 14 | -143502 / 350124- (published) | 10 | 30672 | 426 | 35 | 35.5 | 1.00 | 4.28e-04 (3.58e-04 to 5.12e-04) | 93,750 | 240 |

Decoder effort and accuracy at error rate 0.004, 12 rounds:

| Family | Gate order (X checks / Z checks) | Fooled by | Connections | To store | Heaviest row | BP passes | Work per run | Failures per round | Runs | Failures |
|---|---|---|---|---|---|---|---|---|---|---|
| 2 | -051423 / 051423- | 9 | 28944 | 402 | 33 | 55.3 | 0.89 | 4.87e-03 (4.35e-03 to 5.45e-03) | 21,000 | 605 |
| 14 | -143502 / 350124- (published) | 10 | 30672 | 426 | 35 | 58.6 | 1.00 | 3.79e-03 (3.38e-03 to 4.24e-03) | 27,250 | 605 |

Gate orders from a published tuning tool (Proxima, arXiv:2611.19715), all built in one common layout (the CNOT layers, then one step that measures and re-prepares every ancilla), so their numbers compare with each other. The IBM order in the IBM layout, from the tables above, is repeated for reference.


Error rate 0.004, 12 rounds:

| Circuit | Gate order (X checks / Z checks) | Fooled by | Connections | Heaviest row | BP passes | Work per run (IBM order = 1) | Failures per round | Runs | Failures |
|---|---|---|---|---|---|---|---|---|---|
| IBM order, 7 layers | -143502 / 350124- | 11 | 30672 | 35 | 61.8 | 1.00 | 4.59e-03 (3.92e-03 to 5.37e-03) | 11,250 | 306 |
| Proxima order, 7 layers | 01435-2 / -501234 | 11 | 30672 | 35 | 62.7 | 1.01 | 5.18e-03 (4.43e-03 to 6.05e-03) | 10,750 | 314 |
| Proxima order, 8 layers | 234-0-51 / 42-3-015 | 10 | 28944 | 33 | 81.9 | 1.25 | 2.76e-02 (2.36e-02 to 3.22e-02) | 2,000 | 309 |
| IBM order, IBM layout | -143502 / 350124- | 10 | 30672 | 35 | 58.6 | 0.95 | 3.79e-03 (3.38e-03 to 4.24e-03) | 27,250 | 605 |

Search behind "fooled by" (rounds, trials per experiment, experiments): IBM order, 7 layers: 4, 3,000, X; Proxima order, 7 layers: 4, 3,000, X; Proxima order, 8 layers: 4, 3,000, X.

## [[108,8,10]]


Gate orders from a published tuning tool (Proxima, arXiv:2611.19715), all built in one common layout (the CNOT layers, then one step that measures and re-prepares every ancilla), so their numbers compare with each other. The IBM order in the IBM layout, from the tables above, is repeated for reference.


Error rate 0.003, 10 rounds:

| Circuit | Gate order (X checks / Z checks) | Fooled by | Connections | Heaviest row | BP passes | Work per run (IBM order = 1) | Failures per round | Runs | Failures |
|---|---|---|---|---|---|---|---|---|---|
| IBM order, 7 layers | -143502 / 350124- | 8 | 19224 | 35 | 29.6 | 1.00 | 1.14e-03 (9.39e-04 to 1.39e-03) | 35,250 | 200 |
| Proxima order, 8 layers | 234-0-51 / 42-3-015 | 10 | 18144 | 33 | 41.1 | 1.31 | 3.51e-03 (2.89e-03 to 4.26e-03) | 11,750 | 204 |

Error rate 0.004, 10 rounds:

| Circuit | Gate order (X checks / Z checks) | Fooled by | Connections | Heaviest row | BP passes | Work per run (IBM order = 1) | Failures per round | Runs | Failures |
|---|---|---|---|---|---|---|---|---|---|
| IBM order, 7 layers | -143502 / 350124- | 8 | 19224 | 35 | 51.5 | 1.00 | 7.85e-03 (6.71e-03 to 9.18e-03) | 8,000 | 308 |
| Proxima order, 8 layers | 234-0-51 / 42-3-015 | 10 | 18144 | 33 | 70.6 | 1.29 | 2.86e-02 (2.46e-02 to 3.31e-02) | 2,500 | 337 |
| Proxima order, 7 layers | 01435-2 / -501234 | 9 | 19224 | 35 | 50.7 | 0.99 | 7.23e-03 (6.19e-03 to 8.45e-03) | 9,500 | 315 |

Search behind "fooled by" (rounds, trials per experiment, experiments): IBM order, 7 layers: 4, 1,500, XZ; Proxima order, 8 layers: 4, 1,500, XZ; Proxima order, 7 layers: 4, 1,500, XZ.

Generated by `scripts/phase3_study.py report`.
