# The chip decoder with rescue against BP+OSD, on the same runs

Made by `scripts/compare_bposd.py report`. BP+OSD is the standard accurate decoder for these codes and this project's trusted
decoder: min-sum BP in exact numbers, then, when BP is stuck, ordered statistics decoding (combination sweep of order 7),
which needs Gaussian elimination. It decodes here exactly the runs of the time-limit study and of the 288-qubit experiment (same seeds;
checked: the chip decoder's first try takes the stored number of passes on every run). Waiting errors at full
strength, no time limit. A *failure* is a wrong or missing answer. BP+OSD always gives an answer; the chip decoder may not.

## In short

- **72-qubit code, error rate 0.003, 100,000 runs:** BP+OSD fails on 1,792; the chip decoder as built on 1,625, with rescue at the end on 1,548. Run by run, only the chip decoder with rescue fails on 310 runs and only BP+OSD on 554 (p < 0.001: chip decoder fails less). BP+OSD needed its heavy step on 1,932 runs.
- **144-qubit code, error rate 0.003, 20,000 runs:** BP+OSD fails on 50; the chip decoder as built on 68, with rescue at the end on 25. Run by run, only the chip decoder with rescue fails on 13 runs and only BP+OSD on 38 (p < 0.001: chip decoder fails less). BP+OSD needed its heavy step on 785 runs.
- **288-qubit code, error rate 0.003, 8,000 runs:** BP+OSD fails on 1; the chip decoder as built on 46, with rescue at the end on 0. Run by run, only the chip decoder with rescue fails on 0 runs and only BP+OSD on 1 (p = 1.000: cannot tell apart). BP+OSD needed its heavy step on 700 runs.
- **144-qubit code, error rate 0.004, 4,000 runs:** BP+OSD fails on 102; the chip decoder as built on 198, with rescue at the end on 54. Run by run, only the chip decoder with rescue fails on 23 runs and only BP+OSD on 71 (p < 0.001: chip decoder fails less). BP+OSD needed its heavy step on 651 runs.
- **144-qubit code at error rate 0.003 again, BP+OSD with 10,000 BP passes (the published setting):** BP+OSD fails on 43; run by run, only the chip decoder with rescue fails on 13 runs and only BP+OSD on 31 (p = 0.010: chip decoder fails less).
- **How good is this BP+OSD?** In the decoder scoring (`results/decoder_validation.md`) it gave the published accuracy of the 144-qubit code at this
  error rate (1.00 times the published figure) and 1.24 times the published failures on the 72-qubit code. So the 72-qubit row is
  not a win over the published decoder; the 144-qubit row is a like-for-like comparison.

## Failures, IBM's published gate order (BP of BP+OSD: at most 1,000 passes)

| decoder | 72-qubit code, error rate 0.003 (100,000 runs) | 144-qubit code, error rate 0.003 (20,000 runs) | 288-qubit code, error rate 0.003 (8,000 runs) | 144-qubit code, error rate 0.004 (4,000 runs) |
|---|---:|---:|---:|---:|
| BP+OSD | 1,792 | 50 | 1 | 102 |
| chip decoder as built (first try and retries) | 1,625 | 68 | 46 | 198 |
| with rescue at the end (first answer) | 1,548 | 25 | 0 | 54 |
| with rescue at the end (thorough) | 1,533 | 20 | 0 | 50 |
| with rescue started early | 1,841 | 49 | 8 | 115 |
| with rescue started early and at the end | 1,839 | 28 | 0 | 57 |

## Run by run against BP+OSD

Runs on which only one of the two decoders fails (sign test). Both decode the same runs, so this is the fair comparison.

| code | error rate | gate order | BP passes of BP+OSD | chip decoder | only it fails | only BP+OSD fails | both fail | |
|---|---:|---|---:|---|---:|---:|---:|---|
| 72-qubit code | 0.003 | published | 1,000 | chip decoder as built (first try and retries) | 348 | 515 | 1,277 | p < 0.001: chip decoder fails less |
| 72-qubit code | 0.003 | published | 1,000 | with rescue at the end (first answer) | 310 | 554 | 1,238 | p < 0.001: chip decoder fails less |
| 72-qubit code | 0.003 | published | 1,000 | with rescue at the end (thorough) | 302 | 561 | 1,231 | p < 0.001: chip decoder fails less |
| 72-qubit code | 0.003 | published | 1,000 | with rescue started early | 541 | 492 | 1,300 | p = 0.135: cannot tell apart |
| 72-qubit code | 0.003 | published | 1,000 | with rescue started early and at the end | 541 | 494 | 1,298 | p = 0.153: cannot tell apart |
| 144-qubit code | 0.003 | published | 1,000 | chip decoder as built (first try and retries) | 46 | 28 | 22 | p = 0.047: BP+OSD fails less |
| 144-qubit code | 0.003 | published | 1,000 | with rescue at the end (first answer) | 13 | 38 | 12 | p < 0.001: chip decoder fails less |
| 144-qubit code | 0.003 | published | 1,000 | with rescue at the end (thorough) | 11 | 41 | 9 | p < 0.001: chip decoder fails less |
| 144-qubit code | 0.003 | published | 1,000 | with rescue started early | 28 | 29 | 21 | p = 1.000: cannot tell apart |
| 144-qubit code | 0.003 | published | 1,000 | with rescue started early and at the end | 13 | 35 | 15 | p = 0.002: chip decoder fails less |
| 144-qubit code | 0.003 | published | 10,000 | chip decoder as built (first try and retries) | 44 | 19 | 24 | p = 0.002: BP+OSD fails less |
| 144-qubit code | 0.003 | published | 10,000 | with rescue at the end (first answer) | 13 | 31 | 12 | p = 0.010: chip decoder fails less |
| 144-qubit code | 0.003 | published | 10,000 | with rescue at the end (thorough) | 10 | 33 | 10 | p < 0.001: chip decoder fails less |
| 144-qubit code | 0.003 | published | 10,000 | with rescue started early | 27 | 21 | 22 | p = 0.471: cannot tell apart |
| 144-qubit code | 0.003 | published | 10,000 | with rescue started early and at the end | 15 | 30 | 13 | p = 0.036: chip decoder fails less |
| 288-qubit code | 0.003 | published | 1,000 | chip decoder as built (first try and retries) | 46 | 1 | 0 | p < 0.001: BP+OSD fails less |
| 288-qubit code | 0.003 | published | 1,000 | with rescue at the end (first answer) | 0 | 1 | 0 | p = 1.000: cannot tell apart |
| 288-qubit code | 0.003 | published | 1,000 | with rescue at the end (thorough) | 0 | 1 | 0 | p = 1.000: cannot tell apart |
| 288-qubit code | 0.003 | published | 1,000 | with rescue started early | 8 | 1 | 0 | p = 0.039: BP+OSD fails less |
| 288-qubit code | 0.003 | published | 1,000 | with rescue started early and at the end | 0 | 1 | 0 | p = 1.000: cannot tell apart |
| 144-qubit code | 0.004 | published | 1,000 | chip decoder as built (first try and retries) | 130 | 34 | 68 | p < 0.001: BP+OSD fails less |
| 144-qubit code | 0.004 | published | 1,000 | with rescue at the end (first answer) | 23 | 71 | 31 | p < 0.001: chip decoder fails less |
| 144-qubit code | 0.004 | published | 1,000 | with rescue at the end (thorough) | 20 | 72 | 30 | p < 0.001: chip decoder fails less |
| 144-qubit code | 0.004 | published | 1,000 | with rescue started early | 56 | 43 | 59 | p = 0.228: cannot tell apart |
| 144-qubit code | 0.004 | published | 1,000 | with rescue started early and at the end | 24 | 69 | 33 | p < 0.001: chip decoder fails less |

## What BP+OSD spends

| code | error rate | gate order | BP passes allowed | runs | average BP passes | runs that need the heavy step | of those, wrong |
|---|---:|---|---:|---:|---:|---:|---:|
| 72-qubit code | 0.003 | published | 1,000 | 100,000 | 38 | 1,932 | 888 |
| 144-qubit code | 0.003 | published | 1,000 | 20,000 | 85 | 785 | 49 |
| 144-qubit code | 0.003 | published | 10,000 | 20,000 | 327 | 449 | 42 |
| 288-qubit code | 0.003 | published | 1,000 | 8,000 | 175 | 700 | 1 |
| 144-qubit code | 0.004 | published | 1,000 | 4,000 | 241 | 651 | 102 |

## What was checked, and limits

- Every run is simulated again from its seed; the chip decoder's first try must take the stored number of passes and fit or not
  as stored, on every run, or the script stops. Every BP+OSD answer is checked to explain all detectors of its run.
- The chip decoder's numbers are recomputed from the stored runs and must equal the time-limit study's ('as built') exactly.
- BP+OSD runs its BP in exact numbers with up to 1,000 passes (10,000 where the table says so); the chip decoder runs 8-bit
  whole numbers with 100 passes in its first try. BP+OSD's settings are the published ones (Bravyi et al.), not tuned further.
- No time is given for BP+OSD: it has no chip version here. The comparison is of accuracy only.
- The run counts of each code are those of the earlier studies.
