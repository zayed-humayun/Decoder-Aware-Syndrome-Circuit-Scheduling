# Phase 10, part 5: the chip decoder with rescue against Relay-BP, on the same runs

Made by `scripts/phase10_relay.py report`. Relay-BP (Müller et al., IBM, 2025) is the strongest published decoder made of BP only.
It is run from IBM's public package `relay-bp` with that package's settings for circuits: a first leg of 80 passes with
memory strength 0.1, then legs of 60 passes with strengths drawn from -0.24 to 0.66, exact numbers. *Relay-BP-1* stops at
its first answer; *Relay-BP-5* goes on to its fifth and keeps the most likely. Both decode exactly the runs of Phase 9 and of the
288-qubit experiment (same seeds). Waiting errors at full strength, IBM's published gate order, no time limit. A *failure* is a wrong
or missing answer.

## In short

- **72-qubit code, error rate 0.003, 100,000 runs:** Relay-BP-1 fails on 1,848 (0 without an answer), Relay-BP-5 on 1,552; the chip decoder as built on 1,625, with rescue at the end on 1,548; BP+OSD on 1,792. Run by run, only the chip decoder with rescue fails on 461 runs and only Relay-BP-5 on 465 (p = 0.921: cannot tell apart).
- **144-qubit code, error rate 0.003, 20,000 runs:** Relay-BP-1 fails on 17 (2 without an answer), Relay-BP-5 on 11; the chip decoder as built on 68, with rescue at the end on 25; BP+OSD on 50. Run by run, only the chip decoder with rescue fails on 19 runs and only Relay-BP-5 on 5 (p = 0.007: Relay-BP fails less).
- **288-qubit code, error rate 0.003, 8,000 runs:** Relay-BP-1 fails on 0 (0 without an answer), Relay-BP-5 on 0; the chip decoder as built on 46, with rescue at the end on 0; BP+OSD on 1. Run by run, only the chip decoder with rescue fails on 0 runs and only Relay-BP-5 on 0 (p = 1.000: cannot tell apart).
- **144-qubit code, error rate 0.004, 4,000 runs:** Relay-BP-1 fails on 30 (5 without an answer), Relay-BP-5 on 22; the chip decoder as built on 198, with rescue at the end on 54; BP+OSD on 102. Run by run, only the chip decoder with rescue fails on 36 runs and only Relay-BP-5 on 4 (p < 0.001: Relay-BP fails less).

## Failures

| code | error rate | runs | BP+OSD | chip decoder as built | with rescue (first answer) | with rescue (thorough) | Relay-BP-1 | Relay-BP-5 |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| 72-qubit code | 0.003 | 100,000 | 1,792 | 1,625 | 1,548 | 1,533 | 1,848 | 1,552 |
| 144-qubit code | 0.003 | 20,000 | 50 | 68 | 25 | 20 | 17 | 11 |
| 288-qubit code | 0.003 | 8,000 | 1 | 46 | 0 | 0 | 0 | 0 |
| 144-qubit code | 0.004 | 4,000 | 102 | 198 | 54 | 50 | 30 | 22 |

## Run by run

Runs on which only one of the two decoders fails (sign test).

| code | error rate | first decoder | second decoder | only the first fails | only the second fails | both fail | |
|---|---:|---|---|---:|---:|---:|---|
| 72-qubit code | 0.003 | chip decoder as built (first try and retries) | Relay-BP-1 | 460 | 683 | 1,165 | p < 0.001: the chip decoder fails less |
| 72-qubit code | 0.003 | chip decoder with rescue at the end (first answer) | Relay-BP-1 | 406 | 706 | 1,142 | p < 0.001: the chip decoder fails less |
| 72-qubit code | 0.003 | chip decoder with rescue at the end (thorough) | Relay-BP-1 | 399 | 714 | 1,134 | p < 0.001: the chip decoder fails less |
| 72-qubit code | 0.003 | BP+OSD | Relay-BP-1 | 536 | 592 | 1,256 | p = 0.101: cannot tell apart |
| 72-qubit code | 0.003 | chip decoder as built (first try and retries) | Relay-BP-5 | 519 | 446 | 1,106 | p = 0.020: Relay-BP fails less |
| 72-qubit code | 0.003 | chip decoder with rescue at the end (first answer) | Relay-BP-5 | 461 | 465 | 1,087 | p = 0.921: cannot tell apart |
| 72-qubit code | 0.003 | chip decoder with rescue at the end (thorough) | Relay-BP-5 | 452 | 471 | 1,081 | p = 0.554: cannot tell apart |
| 72-qubit code | 0.003 | BP+OSD | Relay-BP-5 | 644 | 404 | 1,148 | p < 0.001: Relay-BP fails less |
| 144-qubit code | 0.003 | chip decoder as built (first try and retries) | Relay-BP-1 | 55 | 4 | 13 | p < 0.001: Relay-BP fails less |
| 144-qubit code | 0.003 | chip decoder with rescue at the end (first answer) | Relay-BP-1 | 17 | 9 | 8 | p = 0.169: cannot tell apart |
| 144-qubit code | 0.003 | chip decoder with rescue at the end (thorough) | Relay-BP-1 | 13 | 10 | 7 | p = 0.678: cannot tell apart |
| 144-qubit code | 0.003 | BP+OSD | Relay-BP-1 | 42 | 9 | 8 | p < 0.001: Relay-BP fails less |
| 144-qubit code | 0.003 | chip decoder as built (first try and retries) | Relay-BP-5 | 59 | 2 | 9 | p < 0.001: Relay-BP fails less |
| 144-qubit code | 0.003 | chip decoder with rescue at the end (first answer) | Relay-BP-5 | 19 | 5 | 6 | p = 0.007: Relay-BP fails less |
| 144-qubit code | 0.003 | chip decoder with rescue at the end (thorough) | Relay-BP-5 | 15 | 6 | 5 | p = 0.078: cannot tell apart |
| 144-qubit code | 0.003 | BP+OSD | Relay-BP-5 | 46 | 7 | 4 | p < 0.001: Relay-BP fails less |
| 288-qubit code | 0.003 | chip decoder as built (first try and retries) | Relay-BP-1 | 46 | 0 | 0 | p < 0.001: Relay-BP fails less |
| 288-qubit code | 0.003 | chip decoder with rescue at the end (first answer) | Relay-BP-1 | 0 | 0 | 0 | p = 1.000: cannot tell apart |
| 288-qubit code | 0.003 | chip decoder with rescue at the end (thorough) | Relay-BP-1 | 0 | 0 | 0 | p = 1.000: cannot tell apart |
| 288-qubit code | 0.003 | BP+OSD | Relay-BP-1 | 1 | 0 | 0 | p = 1.000: cannot tell apart |
| 288-qubit code | 0.003 | chip decoder as built (first try and retries) | Relay-BP-5 | 46 | 0 | 0 | p < 0.001: Relay-BP fails less |
| 288-qubit code | 0.003 | chip decoder with rescue at the end (first answer) | Relay-BP-5 | 0 | 0 | 0 | p = 1.000: cannot tell apart |
| 288-qubit code | 0.003 | chip decoder with rescue at the end (thorough) | Relay-BP-5 | 0 | 0 | 0 | p = 1.000: cannot tell apart |
| 288-qubit code | 0.003 | BP+OSD | Relay-BP-5 | 1 | 0 | 0 | p = 1.000: cannot tell apart |
| 144-qubit code | 0.004 | chip decoder as built (first try and retries) | Relay-BP-1 | 173 | 5 | 25 | p < 0.001: Relay-BP fails less |
| 144-qubit code | 0.004 | chip decoder with rescue at the end (first answer) | Relay-BP-1 | 35 | 11 | 19 | p < 0.001: Relay-BP fails less |
| 144-qubit code | 0.004 | chip decoder with rescue at the end (thorough) | Relay-BP-1 | 31 | 11 | 19 | p = 0.003: Relay-BP fails less |
| 144-qubit code | 0.004 | BP+OSD | Relay-BP-1 | 86 | 14 | 16 | p < 0.001: Relay-BP fails less |
| 144-qubit code | 0.004 | chip decoder as built (first try and retries) | Relay-BP-5 | 177 | 1 | 21 | p < 0.001: Relay-BP fails less |
| 144-qubit code | 0.004 | chip decoder with rescue at the end (first answer) | Relay-BP-5 | 36 | 4 | 18 | p < 0.001: Relay-BP fails less |
| 144-qubit code | 0.004 | chip decoder with rescue at the end (thorough) | Relay-BP-5 | 32 | 4 | 18 | p < 0.001: Relay-BP fails less |
| 144-qubit code | 0.004 | BP+OSD | Relay-BP-5 | 86 | 6 | 16 | p < 0.001: Relay-BP fails less |

## Does rescue help Relay-BP?

Where Relay-BP ends without an answer, the rescue chain of Phase 10 (up to 3 leftover runs of up to 100 passes, the chip's
whole-number BP) is run on the one guess Relay-BP is left with.

| code | error rate | Relay-BP | fails | of those: no answer | wrong answer | rescue answers | of those wrong | fails with rescue |
|---|---:|---|---:|---:|---:|---:|---:|---:|
| 72-qubit code | 0.003 | Relay-BP-1 | 1,848 | 0 | 1,848 | 0 | 0 | 1,848 |
| 72-qubit code | 0.003 | Relay-BP-5 | 1,552 | 0 | 1,552 | 0 | 0 | 1,552 |
| 144-qubit code | 0.003 | Relay-BP-1 | 17 | 2 | 15 | 0 | 0 | 17 |
| 144-qubit code | 0.003 | Relay-BP-5 | 11 | 2 | 9 | 0 | 0 | 11 |
| 288-qubit code | 0.003 | Relay-BP-1 | 0 | 0 | 0 | 0 | 0 | 0 |
| 288-qubit code | 0.003 | Relay-BP-5 | 0 | 0 | 0 | 0 | 0 | 0 |
| 144-qubit code | 0.004 | Relay-BP-1 | 30 | 5 | 25 | 0 | 0 | 30 |
| 144-qubit code | 0.004 | Relay-BP-5 | 22 | 5 | 17 | 0 | 0 | 22 |

## Work

BP passes Relay-BP runs one after the other (its legs cannot run side by side: each starts from the last). The time is an estimate
for the SpacemiT A100 that prices a Relay-BP pass as one pass of the chip's lone first try; Relay-BP was not built for the chip.

| code | error rate | Relay-BP | average passes | 99 of 100 runs within | 999 of 1,000 within | most | average time (estimate) | chip decoder as built | with rescue started early |
|---|---:|---|---:|---:|---:|---:|---:|---:|---:|
| 72-qubit code | 0.003 | Relay-BP-1 | 13 | 115 | 336 | 6,906 | 0.24 ms | 0.37 ms | 0.37 ms |
| 72-qubit code | 0.003 | Relay-BP-5 | 57 | 368 | 1026 | 15,320 | 1.04 ms | 0.37 ms | 0.37 ms |
| 144-qubit code | 0.003 | Relay-BP-1 | 36 | 318 | 2086 | 18,080 | 1.28 ms | 2.22 ms | 2.00 ms |
| 144-qubit code | 0.003 | Relay-BP-5 | 153 | 1095 | 12319 | 18,080 | 5.49 ms | 2.22 ms | 2.00 ms |
| 288-qubit code | 0.003 | Relay-BP-1 | 55 | 554 | 2346 | 10,627 | no price | 13.63 ms | 9.45 ms |
| 288-qubit code | 0.003 | Relay-BP-5 | 287 | 1779 | 9318 | 18,067 | no price | 13.63 ms | 9.45 ms |
| 144-qubit code | 0.004 | Relay-BP-1 | 180 | 3300 | 18080 | 18,080 | 6.44 ms | 10.08 ms | 7.66 ms |
| 144-qubit code | 0.004 | Relay-BP-5 | 594 | 13407 | 18080 | 18,080 | 21.27 ms | 10.08 ms | 7.66 ms |

## What was checked, and limits

- The runs are simulated again from their seeds; the chip decoder's first try must take the stored number of passes on every run,
  or the script stops. Every Relay-BP answer and every rescue answer is checked to explain all detectors of its run.
- Relay-BP runs in exact numbers with its package's settings; nothing was tuned for these circuits, for it or against it.
- Rescue on top of Relay-BP sees one guess only (the package returns the last one), not one per leg.
- Relay-BP's time on the chip is a rough estimate: its pass also updates a memory term, which the chip's pass does not have.
- The 288-qubit code has no chip prices of its own (see `results/phase10_larger.md`), so no time is given for it.
