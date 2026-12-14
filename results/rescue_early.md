# The rescue stage started early

Made by `scripts/rescue_early.py report`. All numbers: p = 0.003, waiting errors at full strength, SpacemiT A100,
the X and the Z experiment together. A *failure* is a run whose answer is wrong, missing, or later than the time limit.
Times are estimates: a rescue try is priced as a retry of the same puzzle. The stage built for RISC-V costs 85% to 100% of
that on the decodes logged (`results/rescue_riscv.md`).

## In short

- **144-qubit code: starting the rescue stage early gives fewer failures at every time limit from 10 ms up, on all three gate orders.** At 20 ms: 226, 230, 380 failures as built, 139, 147, 237 with early rescue (published, smaller puzzle, repaired order). At 50 ms: 107, 123, 205 against 62, 74, 122.
- It is also faster on average: 2.22, 2.02, 2.77 ms as built, 2.00, 1.79, 2.40 ms with early rescue.
- The cheapest part does most of it. When the first run is stuck, one plain run on what its guess leaves unexplained answers 1,456 of 2,406 stuck runs within two tries of 30 passes (1 wrong; published order). The same 60 passes spent on letting the first run go on answer 628.
- With no time limit, rescue at the end alone (the rescue study) stays the most accurate: 25, 34, 47 failures, against 28, 42, 55 for early rescue and rescue at the end together.
- **72-qubit code: early rescue makes things worse** from 3 ms up (no limit: 1625, 1622, 1798 failures as built, 1841, 1867, 2071 with early rescue). On this small code a rescue answer is often the wrong one: 565 of 2,491 for the plain run after the first run (published order).
- So early rescue is a setting for the larger code, not a free gain. Whether it keeps helping on a still larger code is not tested here.

## The idea

In the rescue study the rescue stage waits until the whole table of retries has failed, so it is slow and changes nothing
under a time limit. Here it starts at once. *Rescue* means: take the guess of a failed run, work out which detectors
it leaves unexplained, and run the same decoder on just those.

The design that is tested (fixed after looking at the published order of the 144-qubit code only, before the other
orders and the 72-qubit code were tabulated):

1. First run (100 passes, as built). If it is stuck: one plain run on what its guess leaves unexplained, at most
   30 passes, 2 tries in a row. This costs a third of a batch of retries per pass.
2. Then the retries as built, a batch at a time. After each of the first 3 batches that fails: the same rescue for
   that batch's guesses, side by side.
3. The first answer wins. If there is none, the rest of the table follows.

## 144-qubit code

**Published gate order** (20,000 runs, 2,406 stuck after the first run). Failures by time limit:

| decoder | 5 ms | 10 ms | 15 ms | 20 ms | 30 ms | 50 ms | 75 ms | 100 ms | 150 ms | no limit | average time |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| as built (the time-limit study) | 1661 | 482 | 293 | 226 | 152 | 107 | 81 | 68 | 68 | 68 | 2.22 ms |
| rescue started early | 1147 | 443 | 216 | 139 | 94 | 62 | 58 | 53 | 49 | 49 | 2.00 ms |
| rescue at the end only (the rescue study) | 1661 | 482 | 293 | 226 | 152 | 107 | 81 | 68 | 44 | 25 | 2.68 ms |
| early and at the end | 1147 | 443 | 216 | 139 | 94 | 62 | 58 | 53 | 48 | 28 | 2.40 ms |

Run by run against the decoder as built (sign test, p < 0.01): early rescue is better at 5 ms, 10 ms, 15 ms, 20 ms, 30 ms, 50 ms, 75 ms, 150 ms, no limit.

**Smaller puzzle gate order** (20,000 runs, 2,792 stuck after the first run). Failures by time limit:

| decoder | 5 ms | 10 ms | 15 ms | 20 ms | 30 ms | 50 ms | 75 ms | 100 ms | 150 ms | no limit | average time |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| as built (the time-limit study) | 1289 | 508 | 297 | 230 | 166 | 123 | 99 | 90 | 90 | 90 | 2.02 ms |
| rescue started early | 1285 | 430 | 219 | 147 | 104 | 74 | 70 | 66 | 65 | 65 | 1.79 ms |
| rescue at the end only (the rescue study) | 1289 | 508 | 297 | 230 | 166 | 123 | 99 | 83 | 57 | 34 | 2.36 ms |
| early and at the end | 1285 | 430 | 219 | 147 | 104 | 74 | 70 | 66 | 62 | 42 | 2.06 ms |

Run by run against the decoder as built (sign test, p < 0.01): early rescue is better at 10 ms, 15 ms, 20 ms, 30 ms, 50 ms, 75 ms, 100 ms, 150 ms, no limit.

**Repaired gate order** (20,000 runs, 3,447 stuck after the first run). Failures by time limit:

| decoder | 5 ms | 10 ms | 15 ms | 20 ms | 30 ms | 50 ms | 75 ms | 100 ms | 150 ms | no limit | average time |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| as built (the time-limit study) | 1859 | 736 | 481 | 380 | 283 | 205 | 159 | 144 | 144 | 144 | 2.77 ms |
| rescue started early | 1617 | 655 | 338 | 237 | 164 | 122 | 106 | 97 | 96 | 96 | 2.40 ms |
| rescue at the end only (the rescue study) | 1859 | 736 | 481 | 380 | 283 | 205 | 159 | 127 | 83 | 47 | 3.60 ms |
| early and at the end | 1617 | 655 | 338 | 237 | 164 | 122 | 106 | 97 | 94 | 55 | 3.14 ms |

Run by run against the decoder as built (sign test, p < 0.01): early rescue is better at 5 ms, 10 ms, 15 ms, 20 ms, 30 ms, 50 ms, 75 ms, 100 ms, 150 ms, no limit.

Controls and details:

- Published: of 2,406 stuck runs, the plain run on what the first run leaves unexplained answers 1,068 at its first try and 1,456 within two (1 of them wrong). Letting the first run go on instead answers 399 within 30 more passes and 628 within 60 more (0 wrong). Shorter retries (20, 30 or 40 passes instead of 60, no rescue) beat the decoder as built at none of the limits.
- Smaller puzzle: of 2,792 stuck runs, the plain run on what the first run leaves unexplained answers 1,123 at its first try and 1,550 within two (7 of them wrong). Letting the first run go on instead answers 378 within 30 more passes and 611 within 60 more (0 wrong). Shorter retries (20, 30 or 40 passes instead of 60, no rescue) beat the decoder as built only at 10 ms (436 against 508), 15 ms (284 against 297), 20 ms (221 against 230), 50 ms (119 against 123).
- Repaired: of 3,447 stuck runs, the plain run on what the first run leaves unexplained answers 1,401 at its first try and 1,934 within two (3 of them wrong). Letting the first run go on instead answers 480 within 30 more passes and 756 within 60 more (0 wrong). Shorter retries (20, 30 or 40 passes instead of 60, no rescue) beat the decoder as built only at 10 ms (708 against 736), 15 ms (466 against 481), 20 ms (367 against 380), 50 ms (202 against 205).

## 72-qubit code

**Published gate order** (100,000 runs, 4,780 stuck after the first run). Failures by time limit:

| decoder | 0.5 ms | 1 ms | 2 ms | 3 ms | 5 ms | 7.5 ms | 10 ms | 15 ms | 20 ms | no limit | average time |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| as built (the time-limit study) | 15187 | 8201 | 5336 | 2424 | 1870 | 1725 | 1675 | 1626 | 1625 | 1625 | 0.37 ms |
| rescue started early | 15187 | 8201 | 4615 | 3409 | 2153 | 1896 | 1851 | 1844 | 1843 | 1841 | 0.37 ms |
| rescue at the end only (the rescue study) | 15187 | 8201 | 5336 | 2424 | 1870 | 1725 | 1675 | 1626 | 1574 | 1548 | 0.39 ms |
| early and at the end | 15187 | 8201 | 4615 | 3409 | 2153 | 1896 | 1851 | 1844 | 1843 | 1839 | 0.37 ms |

Run by run against the decoder as built (sign test, p < 0.01): early rescue is better at 2 ms; worse at 3 ms, 5 ms, 7.5 ms, 10 ms, 15 ms, 20 ms, no limit.

**Smaller puzzle gate order** (100,000 runs, 4,684 stuck after the first run). Failures by time limit:

| decoder | 0.5 ms | 1 ms | 2 ms | 3 ms | 5 ms | 7.5 ms | 10 ms | 15 ms | 20 ms | no limit | average time |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| as built (the time-limit study) | 11610 | 7151 | 4207 | 2163 | 1867 | 1725 | 1660 | 1622 | 1622 | 1622 | 0.30 ms |
| rescue started early | 11610 | 7151 | 4221 | 3059 | 2098 | 1887 | 1872 | 1869 | 1867 | 1867 | 0.30 ms |
| rescue at the end only (the rescue study) | 11610 | 7151 | 4207 | 2163 | 1867 | 1725 | 1660 | 1593 | 1567 | 1557 | 0.31 ms |
| early and at the end | 11610 | 7151 | 4221 | 3059 | 2098 | 1887 | 1872 | 1869 | 1867 | 1866 | 0.30 ms |

Run by run against the decoder as built (sign test, p < 0.01): early rescue is better at none of the limits; worse at 3 ms, 5 ms, 7.5 ms, 10 ms, 15 ms, 20 ms, no limit.

**Repaired gate order** (100,000 runs, 6,077 stuck after the first run). Failures by time limit:

| decoder | 0.5 ms | 1 ms | 2 ms | 3 ms | 5 ms | 7.5 ms | 10 ms | 15 ms | 20 ms | no limit | average time |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| as built (the time-limit study) | 14423 | 8970 | 5565 | 2668 | 2178 | 1931 | 1850 | 1798 | 1798 | 1798 | 0.39 ms |
| rescue started early | 14423 | 8970 | 5105 | 3831 | 2457 | 2127 | 2092 | 2073 | 2071 | 2071 | 0.37 ms |
| rescue at the end only (the rescue study) | 14423 | 8970 | 5565 | 2668 | 2178 | 1931 | 1850 | 1743 | 1705 | 1673 | 0.41 ms |
| early and at the end | 14423 | 8970 | 5105 | 3831 | 2457 | 2127 | 2092 | 2073 | 2071 | 2069 | 0.37 ms |

Run by run against the decoder as built (sign test, p < 0.01): early rescue is better at 2 ms; worse at 3 ms, 5 ms, 7.5 ms, 10 ms, 15 ms, 20 ms, no limit.

Controls and details:

- Published: of 4,780 stuck runs, the plain run on what the first run leaves unexplained answers 1,701 at its first try and 2,491 within two (565 of them wrong). Letting the first run go on instead answers 658 within 30 more passes and 1,055 within 60 more (82 wrong). Shorter retries (20, 30 or 40 passes instead of 60, no rescue) beat the decoder as built at none of the limits.
- Smaller puzzle: of 4,684 stuck runs, the plain run on what the first run leaves unexplained answers 1,702 at its first try and 2,483 within two (658 of them wrong). Letting the first run go on instead answers 497 within 30 more passes and 816 within 60 more (69 wrong). Shorter retries (20, 30 or 40 passes instead of 60, no rescue) beat the decoder as built only at 5 ms (1832 against 1867), 7.5 ms (1706 against 1725).
- Repaired: of 6,077 stuck runs, the plain run on what the first run leaves unexplained answers 2,281 at its first try and 3,352 within two (734 of them wrong). Letting the first run go on instead answers 743 within 30 more passes and 1,163 within 60 more (78 wrong). Shorter retries (20, 30 or 40 passes instead of 60, no rescue) beat the decoder as built only at 5 ms (2125 against 2178).

## What was checked

- Every retry of the new runs was compared with the stored record of the time-limit study (passes and whether it fits): all equal.
- Every rescue answer was checked to explain all detectors of its run.
- The time model with no rescue stage gives exactly the times and answers of the time-limit study, and with rescue at the end only
  it gives the failures of the rescue study.
- `tests/test_rescue_early.py`: the time model against hand counts.

## Limits

- Times of the rescue stage are estimates, and only the A100's batch width was tried.
- The design was chosen on one gate order of the 144-qubit code; the other two orders are the test. 167 other designs were also
  tabulated (`results/rescue_early/early.json`, `best_after_the_fact`); the best of them at a given limit is a little better
  than the fixed design, but it was picked after seeing the results.
- One noise level, 20,000 and 100,000 runs: differences of a few failures mean nothing.
