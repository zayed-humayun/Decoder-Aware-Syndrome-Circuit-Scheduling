# The 288-qubit code

Made by `scripts/rescue_288.py report`. The [[288,12,18]] code, IBM's published gate order, p = 0.003, waiting errors at
full strength, 18 rounds, the X and the Z experiment together (8,000 runs). The decoder is the chip decoder with the
settings of the 144-qubit code (first run of 100 passes, table of 100 retries of 60 passes, 7 side by side), run in Python.
A *failure* is a run whose answer is wrong or missing (or, in the last table, later than the time limit).

## In short

- Without rescue the decoder fails on 46 of 8,000 runs. In 46 of them it has no answer at all (no retry fits); its answers are wrong in 0.
- With the rescue stage at the end: 0 failures (first answer), 0 (best of the round), 0 (thorough).
- The same work spent on more retries instead: 18 failures. Run by run, only rescue is right on 18 unsolved runs and only more retries on 0 (p < 0.001).
- Rescue answers are wrong on 0 of the 46 unsolved runs it answers.

Against the smaller codes (published gate order, no time limit, failures per 10,000 runs):

| code | runs | as built | rescue at the end (first answer) | rescue started early | early and at the end |
|---|---:|---:|---:|---:|---:|
| 144-qubit code | 20,000 | 34 | 12 | 24 | 14 |
| 72-qubit code | 100,000 | 162 | 155 | 184 | 184 |
| 288-qubit code | 8,000 | 58 | 0 | 10 | 0 |

## Early rescue and time limits (times are a second-hand estimate)

Of 2,388 runs that are stuck after the first run, one plain run on what the first run's guess leaves unexplained answers 1,184 at its first try and 1,665 within two (0 of them wrong). Letting the first run go on instead answers 427 within 30 more passes and 681 within 60 more.

Failures by time limit:

| decoder | 15 ms | 30 ms | 45 ms | 60 ms | 90 ms | 150 ms | 225 ms | 300 ms | 450 ms | no limit | average time |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| as built (the time-limit study) | 2266 | 465 | 292 | 204 | 126 | 90 | 57 | 47 | 46 | 46 | 13.63 ms |
| rescue started early | 901 | 350 | 82 | 38 | 19 | 9 | 8 | 8 | 8 | 8 | 9.45 ms |
| rescue at the end only (the rescue study) | 2266 | 465 | 292 | 204 | 126 | 90 | 57 | 47 | 9 | 0 | 14.23 ms |
| early and at the end | 901 | 350 | 82 | 38 | 19 | 9 | 8 | 8 | 8 | 0 | 9.76 ms |

## What was checked, and limits

- The scripts of the time-limit and rescue studies did the work, with their own checks: the unsolved and the stuck runs are simulated again
  from their seeds and must match the record; every rescue answer must explain all detectors of its run.
- No RISC-V build exists for this code. Times are the stage prices of the 144-qubit code on the SpacemiT A100 multiplied by
  the ratio of connections (91,584 here), with 7 retries side by side as there. They are rough.
- The decoder's settings were not tuned for this code, and the early design is the one fixed on the 144-qubit code.
- One noise level, one gate order, 8,000 runs. No failure in 8,000 runs does not mean none ever: it only says the true rate is very likely below 4 per 10,000 runs.
