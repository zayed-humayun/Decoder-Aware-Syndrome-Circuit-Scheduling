# A rescue stage for the runs that no retry solves

The chip decoder gives up on a run when BP is stuck and no retry fits. Each of those failed runs still ends with a guess that explains almost all detectors. The rescue stage decodes, with the same BP, only what such a guess leaves unexplained; if that fits, the two together are an answer. It is Rescue A (residual decoding) of the BP-SF Rescue project (github.com/zayed-humayun/bpsf-rescue), rebuilt on this project's whole-number decoder (`das/rescue.py`).

- **Chains:** one per failed run (the first run and every retry of the table), each up to 3 leftover runs of up to 100 passes.
- **Three rules for choosing the answer:**
    - *first answer*: stop at the first chain that fits;
    - *best of the round*: let all chains finish the round, stop after the first round with an answer, keep the most likely answer of that round;
    - *thorough*: run every chain to its end and keep the most likely answer of all (the headline rule of BP-SF Rescue).
- **Control ("more retries instead"):** the same unsolved runs get 5 more retries for every chain (a chain may run 300 passes, a retry 60), so the control may do as much work as the thorough rule. The most likely of its answers is kept.
- **Setting:** the runs of the time-limit study (p = 0.003, every gate order as it would be run). Failures = wrong or no answer, without a time limit.
- **Time:** rescue passes are priced as retry passes of the same puzzle. The stage built for RISC-V costs 85% to 100% of that on the decodes logged (`results/rescue_riscv.md`).

## In short

- **72-qubit code, published order, waiting errors at full strength, 100,000 runs:**
    - Failures: 1625 without rescue, 1548 with the first answer, 1536 with the best of the round, 1533 with the thorough rule.
    - Of 224 unsolved runs, 224 get an answer (132 of them wrong). A failed run's guess leaves a median of 17 of 252 detectors unexplained.
    - Control: more retries instead of rescue leave 1532 failures (211 of the 224 unsolved runs get an answer, 118 wrong), for 1,138 batch passes per unsolved run against 1,098 for the thorough rule.
    - Cost on the SpacemiT A100: an unsolved run takes 5.44 ms more with the first answer, 24.0 ms with the best of the round and 61.1 ms with the thorough rule. The average decode goes from 374 µs to 386 µs, 428 µs and 510 µs.
    - Rescue is a slow lane: a run saved by the first answer ends after a median of 16.5 ms. With the limits of the time-limit study (500 µs and 5.00 ms per decode) it saves nothing: 1870 runs late or wrong at the roomy limit with or without rescue.
    - Memory: the chip would have to keep the guess of every failed run and what it leaves unexplained, about 15 KB (51 failed runs of 2,232 faults and 252 detectors, one bit each).
- **144-qubit code, published order, waiting errors at full strength, 20,000 runs:**
    - Failures: 68 without rescue, 25 with the first answer, 22 with the best of the round, 20 with the thorough rule.
    - Of 62 unsolved runs, 55 get an answer (7 of them wrong). A failed run's guess leaves a median of 20 of 936 detectors unexplained.
    - Control: more retries instead of rescue leave 33 failures (38 of the 62 unsolved runs get an answer, 3 wrong), for 4,380 batch passes per unsolved run against 4,332 for the thorough rule.
    - Cost on the SpacemiT A100: an unsolved run takes 148.9 ms more with the first answer, 248.4 ms with the best of the round and 476.5 ms with the thorough rule. The average decode goes from 2.22 ms to 2.68 ms, 2.99 ms and 3.70 ms.
    - Rescue is a slow lane: a run saved by the first answer ends after a median of 141.8 ms. With the limits of the time-limit study (1.00 ms and 10.0 ms per decode) it saves nothing: 482 runs late or wrong at the roomy limit with or without rescue.
    - Memory: the chip would have to keep the guess of every failed run and what it leaves unexplained, about 120 KB (101 failed runs of 8,784 faults and 936 detectors, one bit each).

## Main table: SpacemiT A100

Failures per 1,000 runs without a time limit (count in brackets). The word compares the order with the published one under the same rule. Times are the average decode over all runs.

**72-qubit code, waiting errors at full strength**

| gate order | runs | unsolved | no rescue | first answer | best of the round | thorough | more retries instead | average decode: none / first / round / thorough |
|---|---|---|---|---|---|---|---|---|
| published | 100,000 | 224 | 16.25 (1625) | 15.48 (1548) | 15.36 (1536) | 15.33 (1533) | 15.32 (1532) | 374 µs / 386 µs / 428 µs / 510 µs |
| smaller puzzle | 100,000 | 180 | 16.22 (1622) level | 15.57 (1557) level | 15.44 (1544) level | 15.45 (1545) level | 15.44 (1544) | 304 µs / 312 µs / 345 µs / 405 µs |
| repaired | 100,000 | 342 | 17.98 (1798) cannot tell | 16.73 (1673) cannot tell | 16.49 (1649) cannot tell | 16.50 (1650) cannot tell | 16.46 (1646) | 387 µs / 407 µs / 465 µs / 583 µs |

**72-qubit code, waiting errors at one tenth**

| gate order | runs | unsolved | no rescue | first answer | best of the round | thorough | more retries instead | average decode: none / first / round / thorough |
|---|---|---|---|---|---|---|---|---|
| published | 100,000 | 54 | 5.10 (510) | 4.82 (482) | 4.75 (475) | 4.75 (475) | 4.73 (473) | 229 µs / 231 µs / 241 µs / 261 µs |
| smaller puzzle | 100,000 | 54 | 5.18 (518) cannot tell | 4.92 (492) cannot tell | 4.83 (483) cannot tell | 4.86 (486) cannot tell | 4.82 (482) | 197 µs / 199 µs / 209 µs / 226 µs |
| repaired | 100,000 | 39 | 4.72 (472) cannot tell | 4.54 (454) cannot tell | 4.53 (453) cannot tell | 4.52 (452) cannot tell | 4.49 (449) | 174 µs / 176 µs / 183 µs / 197 µs |

**72-qubit code, no waiting errors**

| gate order | runs | unsolved | no rescue | first answer | best of the round | thorough | more retries instead | average decode: none / first / round / thorough |
|---|---|---|---|---|---|---|---|---|
| published | 100,000 | 49 | 4.42 (442) | 4.19 (419) | 4.17 (417) | 4.15 (415) | 4.16 (416) | 216 µs / 219 µs / 228 µs / 246 µs |
| smaller puzzle | 100,000 | 39 | 4.61 (461) cannot tell | 4.45 (445) cannot tell | 4.44 (444) cannot tell | 4.46 (446) cannot tell | 4.41 (441) | 184 µs / 186 µs / 192 µs / 206 µs |
| repaired | 100,000 | 30 | 3.90 (390) cannot tell | 3.76 (376) cannot tell | 3.79 (379) cannot tell | 3.77 (377) cannot tell | 3.76 (376) | 162 µs / 164 µs / 169 µs / 179 µs |

**144-qubit code, waiting errors at full strength**

| gate order | runs | unsolved | no rescue | first answer | best of the round | thorough | more retries instead | average decode: none / first / round / thorough |
|---|---|---|---|---|---|---|---|---|
| published | 20,000 | 62 | 3.40 (68) | 1.25 (25) | 1.10 (22) | 1.00 (20) | 1.65 (33) | 2.22 ms / 2.68 ms / 2.99 ms / 3.70 ms |
| smaller puzzle | 20,000 | 70 | 4.50 (90) cannot tell | 1.70 (34) cannot tell | 1.60 (32) cannot tell | 1.70 (34) cannot tell | 2.40 (48) | 2.02 ms / 2.36 ms / 2.73 ms / 3.56 ms |
| repaired | 20,000 | 130 | 7.20 (144) more | 2.35 (47) cannot tell | 2.20 (44) cannot tell | 2.25 (45) cannot tell | 3.65 (73) | 2.77 ms / 3.60 ms / 4.26 ms / 5.68 ms |

**144-qubit code, waiting errors at one tenth**

| gate order | runs | unsolved | no rescue | first answer | best of the round | thorough | more retries instead | average decode: none / first / round / thorough |
|---|---|---|---|---|---|---|---|---|
| published | 20,000 | 9 | 0.45 (9) | 0.00 (0) | 0.00 (0) | 0.00 (0) | 0.00 (0) | 1.18 ms / 1.21 ms / 1.27 ms / 1.39 ms |
| smaller puzzle | 20,000 | 21 | 1.15 (23) cannot tell | 0.25 (5) cannot tell | 0.25 (5) cannot tell | 0.30 (6) cannot tell | 0.40 (8) | 1.17 ms / 1.27 ms / 1.38 ms / 1.63 ms |
| repaired | 20,000 | 20 | 1.15 (23) cannot tell | 0.30 (6) cannot tell | 0.30 (6) cannot tell | 0.25 (5) cannot tell | 0.35 (7) | 1.00 ms / 1.06 ms / 1.18 ms / 1.43 ms |

**144-qubit code, no waiting errors**

| gate order | runs | unsolved | no rescue | first answer | best of the round | thorough | more retries instead | average decode: none / first / round / thorough |
|---|---|---|---|---|---|---|---|---|
| published | 20,000 | 16 | 0.80 (16) | 0.10 (2) | 0.05 (1) | 0.10 (2) | 0.10 (2) | 1.15 ms / 1.20 ms / 1.31 ms / 1.53 ms |
| smaller puzzle | 20,000 | 12 | 0.85 (17) cannot tell | 0.30 (6) cannot tell | 0.30 (6) cannot tell | 0.30 (6) cannot tell | 0.55 (11) | 1.07 ms / 1.15 ms / 1.20 ms / 1.33 ms |
| repaired | 20,000 | 12 | 0.70 (14) cannot tell | 0.20 (4) cannot tell | 0.15 (3) cannot tell | 0.20 (4) cannot tell | 0.35 (7) | 879 µs / 927 µs / 996 µs / 1.14 ms |

With the tight and the roomy time limit of the time-limit study, no count in these tables changes with rescue (checked for every row): an unsolved run has used more than the limit before rescue starts.

## Second processor: SpacemiT X60

Failures per 1,000 runs without a time limit (count in brackets). The word compares the order with the published one under the same rule. Times are the average decode over all runs.

**72-qubit code, waiting errors at full strength**

| gate order | runs | unsolved | no rescue | first answer | best of the round | thorough | more retries instead | average decode: none / first / round / thorough |
|---|---|---|---|---|---|---|---|---|
| published | 100,000 | 224 | 15.99 (1599) | 15.20 (1520) | 15.10 (1510) | 15.07 (1507) | 15.06 (1506) | 658 µs / 705 µs / 831 µs / 1.09 ms |
| smaller puzzle | 100,000 | 180 | 16.03 (1603) level | 15.40 (1540) level | 15.25 (1525) level | 15.26 (1526) level | 15.25 (1525) | 547 µs / 580 µs / 678 µs / 864 µs |
| repaired | 100,000 | 342 | 17.41 (1741) cannot tell | 16.17 (1617) cannot tell | 15.92 (1592) cannot tell | 15.93 (1593) cannot tell | 15.89 (1589) | 738 µs / 814 µs / 991 µs / 1.36 ms |

**72-qubit code, waiting errors at one tenth**

| gate order | runs | unsolved | no rescue | first answer | best of the round | thorough | more retries instead | average decode: none / first / round / thorough |
|---|---|---|---|---|---|---|---|---|
| published | 100,000 | 54 | 4.98 (498) | 4.72 (472) | 4.63 (463) | 4.63 (463) | 4.61 (461) | 363 µs / 371 µs / 402 µs / 463 µs |
| smaller puzzle | 100,000 | 54 | 5.19 (519) cannot tell | 4.92 (492) cannot tell | 4.84 (484) cannot tell | 4.87 (487) cannot tell | 4.83 (483) | 316 µs / 327 µs / 357 µs / 410 µs |
| repaired | 100,000 | 39 | 4.63 (463) cannot tell | 4.47 (447) cannot tell | 4.44 (444) cannot tell | 4.43 (443) cannot tell | 4.40 (440) | 278 µs / 285 µs / 306 µs / 350 µs |

**72-qubit code, no waiting errors**

| gate order | runs | unsolved | no rescue | first answer | best of the round | thorough | more retries instead | average decode: none / first / round / thorough |
|---|---|---|---|---|---|---|---|---|
| published | 100,000 | 49 | 4.37 (437) | 4.13 (413) | 4.12 (412) | 4.10 (410) | 4.11 (411) | 340 µs / 351 µs / 380 µs / 434 µs |
| smaller puzzle | 100,000 | 39 | 4.39 (439) cannot tell | 4.24 (424) cannot tell | 4.22 (422) cannot tell | 4.24 (424) cannot tell | 4.19 (419) | 292 µs / 299 µs / 319 µs / 362 µs |
| repaired | 100,000 | 30 | 3.90 (390) cannot tell | 3.77 (377) cannot tell | 3.79 (379) cannot tell | 3.77 (377) cannot tell | 3.76 (376) | 256 µs / 263 µs / 278 µs / 308 µs |

**144-qubit code, waiting errors at full strength**

| gate order | runs | unsolved | no rescue | first answer | best of the round | thorough | more retries instead | average decode: none / first / round / thorough |
|---|---|---|---|---|---|---|---|---|
| published | 20,000 | 62 | 3.45 (69) | 1.35 (27) | 1.15 (23) | 1.05 (21) | 1.70 (34) | 7.69 ms / 10.1 ms / 11.6 ms / 15.2 ms |
| smaller puzzle | 20,000 | 70 | 4.60 (92) cannot tell | 1.80 (36) cannot tell | 1.70 (34) cannot tell | 1.80 (36) cannot tell | 2.50 (50) | 7.36 ms / 9.19 ms / 10.9 ms / 15.1 ms |
| repaired | 20,000 | 130 | 7.25 (145) more | 2.40 (48) cannot tell | 2.25 (45) cannot tell | 2.30 (46) cannot tell | 3.70 (74) | 10.7 ms / 15.1 ms / 18.2 ms / 25.4 ms |

**144-qubit code, waiting errors at one tenth**

| gate order | runs | unsolved | no rescue | first answer | best of the round | thorough | more retries instead | average decode: none / first / round / thorough |
|---|---|---|---|---|---|---|---|---|
| published | 20,000 | 9 | 0.45 (9) | 0.00 (0) | 0.00 (0) | 0.00 (0) | 0.00 (0) | 3.43 ms / 3.55 ms / 3.83 ms / 4.43 ms |
| smaller puzzle | 20,000 | 21 | 1.15 (23) cannot tell | 0.25 (5) cannot tell | 0.25 (5) cannot tell | 0.30 (6) cannot tell | 0.40 (8) | 3.73 ms / 4.27 ms / 4.78 ms / 6.08 ms |
| repaired | 20,000 | 20 | 1.15 (23) cannot tell | 0.30 (6) cannot tell | 0.30 (6) cannot tell | 0.25 (5) cannot tell | 0.35 (7) | 3.12 ms / 3.46 ms / 4.04 ms / 5.29 ms |

**144-qubit code, no waiting errors**

| gate order | runs | unsolved | no rescue | first answer | best of the round | thorough | more retries instead | average decode: none / first / round / thorough |
|---|---|---|---|---|---|---|---|---|
| published | 20,000 | 16 | 0.80 (16) | 0.10 (2) | 0.05 (1) | 0.10 (2) | 0.10 (2) | 3.40 ms / 3.68 ms / 4.18 ms / 5.29 ms |
| smaller puzzle | 20,000 | 12 | 0.80 (16) cannot tell | 0.25 (5) cannot tell | 0.25 (5) cannot tell | 0.25 (5) cannot tell | 0.50 (10) | 3.30 ms / 3.74 ms / 4.00 ms / 4.66 ms |
| repaired | 20,000 | 12 | 0.75 (15) cannot tell | 0.25 (5) cannot tell | 0.20 (4) cannot tell | 0.25 (5) cannot tell | 0.40 (8) | 2.67 ms / 2.93 ms / 3.25 ms / 3.98 ms |

With the tight and the roomy time limit of the time-limit study, no count in these tables changes with rescue (checked for every row): an unsolved run has used more than the limit before rescue starts.

## Rescue against more retries, and how many rounds are worth it

All gate orders together, waiting errors at full strength, SpacemiT A100. "Right" = unsolved runs that end with the right answer. Work = batch passes per unsolved run (a batch pass is one BP pass of all chains or retries that run side by side).

| code | unsolved runs | what is done with them | right | wrong answer | no answer | work | time per unsolved run |
|---|---|---|---|---|---|---|---|
| 72-qubit code | 746 | rescue, first answer | 267 | 476 | 3 | 100 | 5.40 ms |
| 72-qubit code | 746 | rescue, best of the round | 316 | 427 | 3 | 433 | 23.2 ms |
| 72-qubit code | 746 | rescue, thorough, 1 round | 303 | 388 | 55 | 399 | 21.4 ms |
| 72-qubit code | 746 | rescue, thorough, 2 rounds | 319 | 419 | 8 | 771 | 41.2 ms |
| 72-qubit code | 746 | rescue, thorough, 3 rounds | 317 | 426 | 3 | 1,088 | 58.2 ms |
| 72-qubit code | 746 | more retries instead, first that fits | 244 | 457 | 45 | 228 | 12.2 ms |
| 72-qubit code | 746 | more retries instead, most likely | 323 | 378 | 45 | 1,136 | 60.6 ms |
| 144-qubit code | 262 | rescue, first answer | 196 | 44 | 22 | 1,181 | 124.6 ms |
| 144-qubit code | 262 | rescue, best of the round | 204 | 36 | 22 | 2,156 | 226.5 ms |
| 144-qubit code | 262 | rescue, thorough, 1 round | 176 | 15 | 71 | 1,500 | 157.3 ms |
| 144-qubit code | 262 | rescue, thorough, 2 rounds | 192 | 25 | 45 | 2,940 | 308.3 ms |
| 144-qubit code | 262 | rescue, thorough, 3 rounds | 203 | 37 | 22 | 4,312 | 452.3 ms |
| 144-qubit code | 262 | more retries instead, first that fits | 146 | 8 | 108 | 2,529 | 264.7 ms |
| 144-qubit code | 262 | more retries instead, most likely | 148 | 6 | 108 | 4,380 | 458.3 ms |

Run by run (the same unsolved runs, thorough rescue against the most likely answer of more retries):

- 72-qubit code: only rescue is right on 97 runs, only more retries on 103 (no clear difference, p = 0.72).
- 144-qubit code: only rescue is right on 70 runs, only more retries on 15 (a difference this large would be very unlikely by chance, p < 0.001).

The thorough rule keeps the most likely answer, as BP-SF Rescue does. Keeping the answer with the fewest faults instead (all gate orders together, waiting errors at full strength): 72-qubit code: 4728 failures with the most likely answer, 4727 with the answer of fewest faults; 144-qubit code: 99 failures with the most likely answer, 101 with the answer of fewest faults.

## What was checked

- Every unsolved run is simulated again from its seed and must be unsolved again; every rescue answer and every answer of the control is checked to explain the puzzle exactly (the run stops otherwise).
- An independent recount, written from the definition alone (it keeps the answer with the fewest faults), agrees with this code on the 144-qubit code at full waiting strength: published order 62 unsolved runs, 55 with an answer, 48 right; smaller puzzle 70, 67 and 56.
- The stage was compared line by line with BP-SF Rescue. Deliberate differences: the chip's 8-bit BP and fixed retry tables instead of floating-point BP and random retries; no memo of repeated leftovers.
- `tests/test_rescue.py`: the chain on a small puzzle, the three rules, the report's counts against the rules, and a small simulation.
