# Windows decoded by the hardware's decoder alone

The window study (`results/windows.md`) decoded every window with BP and, when BP was stuck, the slow clean-up step
(OSD). The RISC-V decoder cannot run that step. Here every window is decoded with what the RISC-V retry decoder
does run: whole-number BP (at most 100 passes) and, when it is stuck, retries from a fixed table, several
side by side in the vector registers (at most 60 passes each). Nothing else. This joins the RISC-V decoders and the window study
into one decoder for a long experiment (`das/window.py`, `RetryWindowPlan`).

## What a window adds to one retry decode

A window's decisions about its oldest round become final; the rest of the window is decoded again after the
window moves. That gives a stuck window a choice the retry study did not have:

- **A retry must explain the whole window** (as in the retry study). If none does, BP's guess is used although it does not fit.
- **A guess that explains the oldest round is good enough.** The detectors of the oldest round are the only ones
  never looked at again, and only the decisions that become final touch them. So a guess can be wrong further on
  and still leave nothing behind. In the decoder this is the usual test "does the guess fit" restricted to the
  rows of the oldest round: one more mask, no new arithmetic. Two uses of it are tried:
  - *a retry must explain the whole window; if none does, a guess that explains the oldest round is taken* (BP's own first, else the first retry's in the order they ran);
  - *retries only if BP's guess leaves the oldest round unexplained*: if BP's own guess explains the oldest round, it is taken at once and no retry runs.

  Accepting a window on the part that becomes final is not new: windowed BP-SF decides this way (Wang, Zhao, Li
  and Mueller, arXiv 2610.13879, on a GPU, with 7 rounds becoming final at a time). Sodhani and Parhi (arXiv
  2611.34481) add an acceptance margin: the guess must explain one more round on each side. The rows that say
  "the oldest 2 rounds" or "the oldest 3 rounds" are that margin here, where one round becomes final at a time.
  New here: the rule on a whole-number vector decoder, compared run by run with the clean-up step, with its cost.

## How to read the tables

- The runs are the runs of the window study (same seeds), X and Z experiments added together.
- The trusted decoder and the hardware's decoder differ in more than the clean-up step: the first uses the decoder
  library's BP, the second whole-number BP with the settings of the retry study. A difference between a row and the
  reference is a difference between the two decoders as set up in this project.
- **The reference** is the window study's window of d rounds with the clean-up step. "Fails where it is right / right where
  it fails" counts the runs on which a policy and the reference disagree; the word after it says whether that
  split is further from even than chance allows (exact two-sided sign test, 5% level).
- **Time per round** is an estimate, with the window of d rounds and BP only as 1. It adds the first runs
  (connections x passes), the retries (connections x passes x the measured cost of a pass that serves B retries),
  and the stages that happen once per stuck window and once per batch, all from the instruction logs of the RISC-V retry
  decoder. Those were measured on one puzzle per code; using them for windows of other sizes assumes the cost per
  connection is the same. A batch of more retries than a processor's registers hold is left empty.
- **BP stuck**: share of window decodings BP did not solve. **Retries run / Retry fitted**: share where retries
  ran and where one explained the whole window. **Only the oldest round explained**: decisions made final from a
  guess that explains the oldest round but not the whole window. **Nothing accepted**: decisions made final from
  a guess that passed no test (BP's own).

## 72-qubit code, 30 rounds, error rate 0.003

Runs: published order 4,000, smaller puzzle order 4,000.

Published order:

| Window | When BP is stuck | Failures per round | Against the reference: fails where it is right / right where it fails | Time per round, SpacemiT A100 | Time per round, SpacemiT X60 | BP stuck | Retries run | Retry fitted | Only the oldest round explained | Nothing accepted |
|---|---|---|---|---|---|---|---|---|---|---|
| fixed 6 | **the clean-up step** (the reference) | 3.49e-03 (3.16e-03 to 3.85e-03) |  | not possible | not possible | 15.6% | | |  | |
| 2, then 6 if BP is stuck | **the clean-up step** (as in the window study) | 3.59e-03 (3.26e-03 to 3.95e-03) | 50 / 39: no clear difference | not possible | not possible | 11.7% | | |  | |
| fixed 6 | **the clean-up step** (clean-up only if BP's guess leaves the oldest round unexplained) | 3.51e-03 (3.18e-03 to 3.87e-03) | 6 / 4: no clear difference | not possible | not possible | 15.6% | | | 14.07% | |
| fixed 6 | nothing: BP's guess is used | 1.01e-02 (9.49e-03 to 1.07e-02) | 674 / 23: worse | 1.00 | 1.00 | 18.0% | 0.0% | 0.0% | 0.00% | 18.00% |
| fixed 6 | one batch of 3; a retry must explain the whole window | 5.58e-03 (5.16e-03 to 6.03e-03) | 290 / 70: worse | 1.16 | 1.30 | 16.8% | 16.8% | 9.9% | 0.00% | 6.92% |
| fixed 6 | one batch of 14; a retry must explain the whole window | 4.09e-03 (3.74e-03 to 4.48e-03) | 179 / 114: worse | 1.34 |  | 16.3% | 16.3% | 12.9% | 0.00% | 3.44% |
| fixed 6 | table of 50, 14 at a time; a retry must explain the whole window | 3.55e-03 (3.22e-03 to 3.91e-03) | 137 / 130: no clear difference | 1.75 |  | 16.1% | 16.1% | 14.2% | 0.00% | 1.96% |
| fixed 6 | table of 100, 14 at a time; a retry must explain the whole window | 4.09e-03 (3.74e-03 to 4.48e-03) | 171 / 106: worse | 1.74 |  | 15.9% | 15.9% | 15.1% | 0.00% | 0.87% |
| fixed 6 | table of 50, 14 at a time; a retry must explain the whole window; if none does, a guess that explains the oldest round is taken | 2.69e-03 (2.40e-03 to 3.00e-03) | 69 / 157: better | 1.65 |  | 15.9% | 15.9% | 14.3% | 1.49% | 0.09% |
| fixed 6 | one batch of 3; retries only if BP's guess leaves the oldest round unexplained | 4.34e-03 (3.97e-03 to 4.74e-03) | 184 / 93: worse | 0.99 | 1.02 | 16.6% | 2.3% | 0.8% | 14.73% | 1.08% |
| fixed 6 | one batch of 14; retries only if BP's guess leaves the oldest round unexplained | 2.97e-03 (2.68e-03 to 3.31e-03) | 87 / 143: better | 1.01 |  | 16.1% | 1.9% | 1.1% | 14.75% | 0.30% |
| fixed 6 | table of 50, 3 at a time; retries only if BP's guess leaves the oldest round unexplained | 2.65e-03 (2.37e-03 to 2.96e-03) | 66 / 158: better | 1.12 | 1.25 | 15.9% | 1.6% | 1.2% | 14.63% | 0.09% |
| fixed 6 | table of 50, 14 at a time; retries only if BP's guess leaves the oldest round unexplained | 2.74e-03 (2.45e-03 to 3.06e-03) | 71 / 153: better | 1.08 |  | 15.9% | 1.6% | 1.2% | 14.63% | 0.09% |
| fixed 6 | table of 100, 14 at a time; retries only if BP's guess leaves the oldest round unexplained | 3.63e-03 (3.29e-03 to 3.99e-03) | 135 / 120: no clear difference | 1.04 |  | 15.8% | 1.5% | 1.4% | 14.41% | 0.01% |
| 2, then 6 if BP is stuck | nothing: BP's guess is used | 8.69e-03 (8.14e-03 to 9.26e-03) | 562 / 39: worse | 0.43 | 0.43 | 14.6% | 0.0% | 0.0% | 0.00% | 3.83% |
| 2, then 6 if BP is stuck | table of 50, 14 at a time; a retry must explain the whole window | 3.40e-03 (3.07e-03 to 3.75e-03) | 136 / 146: no clear difference | 0.64 |  | 12.4% | 2.6% | 1.9% | 0.00% | 0.70% |
| 2, then 6 if BP is stuck | one batch of 3; retries only if BP's guess leaves the oldest round unexplained | 4.42e-03 (4.05e-03 to 4.83e-03) | 201 / 101: worse | 0.41 | 0.43 | 13.0% | 1.6% | 0.5% | 1.65% | 0.83% |
| 2, then 6 if BP is stuck | one batch of 14; retries only if BP's guess leaves the oldest round unexplained | 3.09e-03 (2.79e-03 to 3.43e-03) | 107 / 150: better | 0.42 |  | 12.4% | 1.2% | 0.7% | 1.64% | 0.26% |
| 2, then 6 if BP is stuck | table of 50, 3 at a time; retries only if BP's guess leaves the oldest round unexplained | 2.77e-03 (2.48e-03 to 3.09e-03) | 90 / 169: better | 0.50 | 0.61 | 12.1% | 1.0% | 0.8% | 1.58% | 0.07% |
| 2, then 6 if BP is stuck | table of 50, 14 at a time; retries only if BP's guess leaves the oldest round unexplained | 2.78e-03 (2.50e-03 to 3.11e-03) | 86 / 163: better | 0.46 |  | 12.1% | 1.0% | 0.7% | 1.58% | 0.07% |
| 2 with retries, then 6 if they fail | small window: one batch of 14; big window: table of 50, 14 at a time; retries only if BP's guess leaves the oldest round unexplained | 3.78e-03 (3.44e-03 to 4.16e-03) | 193 / 161: no clear difference | not estimated | not estimated | 11.3% | 11.2% | 10.2% | 0.17% | 0.07% |
| fixed 6 | table of 50, 14 at a time; retries only if BP's guess leaves the oldest 2 rounds unexplained | 2.66e-03 (2.38e-03 to 2.97e-03) | 69 / 160: better | 1.16 |  | 15.9% | 2.7% | 2.1% | 13.54% | 0.26% |
| fixed 6 | table of 50, 14 at a time; retries only if BP's guess leaves the oldest 3 rounds unexplained | 2.76e-03 (2.47e-03 to 3.08e-03) | 74 / 154: better | 1.26 |  | 15.9% | 4.1% | 3.2% | 12.29% | 0.43% |
| 2, then 6 if BP is stuck | table of 50, 14 at a time; retries only if BP's guess leaves the oldest 2 rounds unexplained | 2.77e-03 (2.48e-03 to 3.09e-03) | 86 / 165: better | 0.50 |  | 12.1% | 1.3% | 1.0% | 1.19% | 0.20% |

Smaller puzzle order:

| Window | When BP is stuck | Failures per round | Against the reference: fails where it is right / right where it fails | Time per round, SpacemiT A100 | Time per round, SpacemiT X60 | BP stuck | Retries run | Retry fitted | Only the oldest round explained | Nothing accepted |
|---|---|---|---|---|---|---|---|---|---|---|
| fixed 6 | **the clean-up step** (the reference) | 3.61e-03 (3.27e-03 to 3.97e-03) |  | not possible | not possible | 16.2% | | |  | |
| 2, then 6 if BP is stuck | **the clean-up step** (as in the window study) | 3.70e-03 (3.36e-03 to 4.07e-03) | 41 / 31: no clear difference | not possible | not possible | 12.6% | | |  | |
| fixed 6 | **the clean-up step** (clean-up only if BP's guess leaves the oldest round unexplained) | 3.62e-03 (3.28e-03 to 3.98e-03) | 8 / 7: no clear difference | not possible | not possible | 16.2% | | | 14.99% | |
| fixed 6 | nothing: BP's guess is used | 9.23e-03 (8.66e-03 to 9.82e-03) | 577 / 17: worse | 1.00 | 1.00 | 18.7% | 0.0% | 0.0% | 0.00% | 18.74% |
| fixed 6 | one batch of 3; a retry must explain the whole window | 5.43e-03 (5.01e-03 to 5.88e-03) | 248 / 56: worse | 1.17 | 1.31 | 17.6% | 17.6% | 10.6% | 0.00% | 7.05% |
| fixed 6 | one batch of 14; a retry must explain the whole window | 4.39e-03 (4.02e-03 to 4.80e-03) | 176 / 92: worse | 1.35 |  | 17.2% | 17.2% | 13.7% | 0.00% | 3.51% |
| fixed 6 | table of 50, 14 at a time; a retry must explain the whole window | 3.89e-03 (3.54e-03 to 4.26e-03) | 138 / 108: no clear difference | 1.78 |  | 17.0% | 17.0% | 15.0% | 0.00% | 2.05% |
| fixed 6 | table of 100, 14 at a time; a retry must explain the whole window | 4.24e-03 (3.88e-03 to 4.64e-03) | 154 / 86: worse | 1.74 |  | 16.8% | 16.8% | 15.9% | 0.00% | 0.91% |
| fixed 6 | table of 50, 14 at a time; a retry must explain the whole window; if none does, a guess that explains the oldest round is taken | 2.96e-03 (2.66e-03 to 3.29e-03) | 59 / 130: better | 1.64 |  | 16.7% | 16.7% | 15.1% | 1.51% | 0.04% |
| fixed 6 | one batch of 3; retries only if BP's guess leaves the oldest round unexplained | 4.36e-03 (3.99e-03 to 4.76e-03) | 150 / 70: worse | 0.99 | 1.01 | 17.3% | 2.1% | 0.7% | 15.71% | 0.93% |
| fixed 6 | one batch of 14; retries only if BP's guess leaves the oldest round unexplained | 3.36e-03 (3.04e-03 to 3.71e-03) | 78 / 105: no clear difference | 1.01 |  | 17.0% | 1.7% | 0.9% | 15.79% | 0.26% |
| fixed 6 | table of 50, 3 at a time; retries only if BP's guess leaves the oldest round unexplained | 3.06e-03 (2.75e-03 to 3.39e-03) | 65 / 125: better | 1.09 | 1.20 | 16.7% | 1.4% | 1.1% | 15.57% | 0.04% |
| fixed 6 | table of 50, 14 at a time; retries only if BP's guess leaves the oldest round unexplained | 3.03e-03 (2.73e-03 to 3.36e-03) | 64 / 127: better | 1.05 |  | 16.7% | 1.4% | 1.1% | 15.57% | 0.04% |
| fixed 6 | table of 100, 14 at a time; retries only if BP's guess leaves the oldest round unexplained | 3.92e-03 (3.58e-03 to 4.30e-03) | 120 / 86: worse | 1.01 |  | 16.7% | 1.4% | 1.3% | 15.37% | 0.00% |
| 2, then 6 if BP is stuck | nothing: BP's guess is used | 8.49e-03 (7.95e-03 to 9.06e-03) | 522 / 30: worse | 0.45 | 0.45 | 15.6% | 0.0% | 0.0% | 0.00% | 3.95% |
| 2, then 6 if BP is stuck | table of 50, 14 at a time; a retry must explain the whole window | 3.87e-03 (3.52e-03 to 4.25e-03) | 146 / 118: no clear difference | 0.66 |  | 13.4% | 2.7% | 2.0% | 0.00% | 0.68% |
| 2, then 6 if BP is stuck | one batch of 3; retries only if BP's guess leaves the oldest round unexplained | 4.37e-03 (4.00e-03 to 4.78e-03) | 167 / 85: worse | 0.42 | 0.44 | 13.9% | 1.4% | 0.5% | 1.82% | 0.67% |
| 2, then 6 if BP is stuck | one batch of 14; retries only if BP's guess leaves the oldest round unexplained | 3.48e-03 (3.15e-03 to 3.84e-03) | 103 / 117: no clear difference | 0.43 |  | 13.4% | 1.1% | 0.6% | 1.85% | 0.21% |
| 2, then 6 if BP is stuck | table of 50, 3 at a time; retries only if BP's guess leaves the oldest round unexplained | 3.22e-03 (2.91e-03 to 3.57e-03) | 93 / 135: better | 0.48 | 0.57 | 13.0% | 0.9% | 0.7% | 1.71% | 0.03% |
| 2, then 6 if BP is stuck | table of 50, 14 at a time; retries only if BP's guess leaves the oldest round unexplained | 3.17e-03 (2.86e-03 to 3.51e-03) | 89 / 137: better | 0.45 |  | 13.0% | 0.9% | 0.7% | 1.71% | 0.03% |
| 2 with retries, then 6 if they fail | small window: one batch of 14; big window: table of 50, 14 at a time; retries only if BP's guess leaves the oldest round unexplained | 4.84e-03 (4.45e-03 to 5.26e-03) | 270 / 139: worse | not estimated | not estimated | 12.4% | 12.3% | 11.3% | 0.15% | 0.04% |
| fixed 6 | table of 50, 14 at a time; retries only if BP's guess leaves the oldest 2 rounds unexplained | 3.01e-03 (2.71e-03 to 3.34e-03) | 62 / 127: better | 1.15 |  | 16.7% | 2.6% | 2.0% | 14.51% | 0.19% |
| fixed 6 | table of 50, 14 at a time; retries only if BP's guess leaves the oldest 3 rounds unexplained | 3.09e-03 (2.79e-03 to 3.43e-03) | 65 / 121: better | 1.26 |  | 16.7% | 4.0% | 3.1% | 13.28% | 0.34% |
| 2, then 6 if BP is stuck | table of 50, 14 at a time; retries only if BP's guess leaves the oldest 2 rounds unexplained | 3.18e-03 (2.87e-03 to 3.52e-03) | 87 / 134: better | 0.50 |  | 13.0% | 1.2% | 0.9% | 1.39% | 0.14% |

## 72-qubit code, 30 rounds, error rate 0.002

Runs: published order 4,000.

Published order:

| Window | When BP is stuck | Failures per round | Against the reference: fails where it is right / right where it fails | Time per round, SpacemiT A100 | Time per round, SpacemiT X60 | BP stuck | Retries run | Retry fitted | Only the oldest round explained | Nothing accepted |
|---|---|---|---|---|---|---|---|---|---|---|
| fixed 6 | **the clean-up step** (the reference) | 5.04e-04 (3.91e-04 to 6.48e-04) |  | not possible | not possible | 6.1% | | |  | |
| 2, then 6 if BP is stuck | **the clean-up step** (as in the window study) | 5.12e-04 (3.99e-04 to 6.58e-04) | 8 / 7: no clear difference | not possible | not possible | 4.8% | | |  | |
| fixed 6 | **the clean-up step** (clean-up only if BP's guess leaves the oldest round unexplained) | 5.04e-04 (3.91e-04 to 6.48e-04) | 1 / 1: no clear difference | not possible | not possible | 6.1% | | | 5.85% | |
| fixed 6 | nothing: BP's guess is used | 2.05e-03 (1.81e-03 to 2.33e-03) | 189 / 10: worse | 1.00 | 1.00 | 6.6% | 0.0% | 0.0% | 0.00% | 6.56% |
| fixed 6 | one batch of 3; a retry must explain the whole window | 8.18e-04 (6.70e-04 to 9.97e-04) | 53 / 16: worse | 1.08 | 1.14 | 6.3% | 6.3% | 4.8% | 0.00% | 1.41% |
| fixed 6 | one batch of 14; a retry must explain the whole window | 6.31e-04 (5.03e-04 to 7.90e-04) | 31 / 16: worse | 1.14 |  | 6.2% | 6.2% | 5.7% | 0.00% | 0.46% |
| fixed 6 | table of 50, 14 at a time; a retry must explain the whole window | 5.29e-04 (4.13e-04 to 6.77e-04) | 22 / 19: no clear difference | 1.23 |  | 6.2% | 6.2% | 6.0% | 0.00% | 0.20% |
| fixed 6 | table of 100, 14 at a time; a retry must explain the whole window | 6.65e-04 (5.33e-04 to 8.28e-04) | 41 / 22: worse | 1.19 |  | 6.1% | 6.1% | 6.1% | 0.00% | 0.07% |
| fixed 6 | table of 50, 14 at a time; a retry must explain the whole window; if none does, a guess that explains the oldest round is taken | 4.28e-04 (3.25e-04 to 5.62e-04) | 11 / 20: no clear difference | 1.21 |  | 6.1% | 6.1% | 6.0% | 0.16% | 0.00% |
| fixed 6 | one batch of 3; retries only if BP's guess leaves the oldest round unexplained | 6.31e-04 (5.03e-04 to 7.90e-04) | 34 / 19: no clear difference | 0.99 | 0.99 | 6.2% | 0.4% | 0.2% | 5.90% | 0.10% |
| fixed 6 | one batch of 14; retries only if BP's guess leaves the oldest round unexplained | 4.61e-04 (3.54e-04 to 6.00e-04) | 15 / 20: no clear difference | 0.99 |  | 6.2% | 0.3% | 0.3% | 5.91% | 0.02% |
| fixed 6 | table of 50, 3 at a time; retries only if BP's guess leaves the oldest round unexplained | 4.45e-04 (3.40e-04 to 5.81e-04) | 17 / 24: no clear difference | 0.99 | 1.01 | 6.1% | 0.3% | 0.3% | 5.86% | 0.00% |
| fixed 6 | table of 50, 14 at a time; retries only if BP's guess leaves the oldest round unexplained | 4.28e-04 (3.25e-04 to 5.62e-04) | 12 / 21: no clear difference | 0.99 |  | 6.1% | 0.3% | 0.3% | 5.86% | 0.00% |
| fixed 6 | table of 100, 14 at a time; retries only if BP's guess leaves the oldest round unexplained | 6.05e-04 (4.81e-04 to 7.62e-04) | 34 / 22: no clear difference | 0.98 |  | 6.1% | 0.3% | 0.3% | 5.85% | 0.00% |
| 2, then 6 if BP is stuck | nothing: BP's guess is used | 1.56e-03 (1.35e-03 to 1.80e-03) | 137 / 14: worse | 0.31 | 0.31 | 5.3% | 0.0% | 0.0% | 0.00% | 0.68% |
| 2, then 6 if BP is stuck | table of 50, 14 at a time; a retry must explain the whole window | 5.21e-04 (4.06e-04 to 6.67e-04) | 24 / 22: no clear difference | 0.33 |  | 4.8% | 0.4% | 0.4% | 0.00% | 0.05% |
| 2, then 6 if BP is stuck | one batch of 3; retries only if BP's guess leaves the oldest round unexplained | 6.39e-04 (5.11e-04 to 8.00e-04) | 37 / 21: worse | 0.30 | 0.30 | 4.9% | 0.2% | 0.1% | 0.28% | 0.09% |
| 2, then 6 if BP is stuck | one batch of 14; retries only if BP's guess leaves the oldest round unexplained | 4.95e-04 (3.84e-04 to 6.38e-04) | 20 / 21: no clear difference | 0.30 |  | 4.8% | 0.2% | 0.1% | 0.29% | 0.02% |
| 2, then 6 if BP is stuck | table of 50, 3 at a time; retries only if BP's guess leaves the oldest round unexplained | 4.45e-04 (3.40e-04 to 5.81e-04) | 20 / 27: no clear difference | 0.30 | 0.31 | 4.8% | 0.2% | 0.2% | 0.26% | 0.00% |
| 2, then 6 if BP is stuck | table of 50, 14 at a time; retries only if BP's guess leaves the oldest round unexplained | 4.53e-04 (3.47e-04 to 5.91e-04) | 17 / 23: no clear difference | 0.29 |  | 4.8% | 0.2% | 0.2% | 0.26% | 0.00% |
| 2 with retries, then 6 if they fail | small window: one batch of 14; big window: table of 50, 14 at a time; retries only if BP's guess leaves the oldest round unexplained | 6.14e-04 (4.88e-04 to 7.71e-04) | 38 / 25: no clear difference | not estimated | not estimated | 4.6% | 4.6% | 4.5% | 0.01% | 0.00% |
| fixed 6 | table of 50, 14 at a time; retries only if BP's guess leaves the oldest 2 rounds unexplained | 4.36e-04 (3.33e-04 to 5.72e-04) | 11 / 19: no clear difference | 1.01 |  | 6.1% | 0.5% | 0.5% | 5.66% | 0.01% |
| fixed 6 | table of 50, 14 at a time; retries only if BP's guess leaves the oldest 3 rounds unexplained | 4.28e-04 (3.25e-04 to 5.62e-04) | 10 / 19: no clear difference | 1.03 |  | 6.1% | 0.8% | 0.7% | 5.39% | 0.01% |
| 2, then 6 if BP is stuck | table of 50, 14 at a time; retries only if BP's guess leaves the oldest 2 rounds unexplained | 4.53e-04 (3.47e-04 to 5.91e-04) | 16 / 22: no clear difference | 0.30 |  | 4.8% | 0.2% | 0.2% | 0.21% | 0.01% |

## 144-qubit code, 36 rounds, error rate 0.003

Runs: published order 300.

Published order:

| Window | When BP is stuck | Failures per round | Against the reference: fails where it is right / right where it fails | Time per round, SpacemiT A100 | BP stuck | Retries run | Retry fitted | Only the oldest round explained | Nothing accepted |
|---|---|---|---|---|---|---|---|---|---|
| fixed 12 | **the clean-up step** (the reference) | 3.73e-04 (1.45e-04 to 9.54e-04) |  | not possible | 33.4% | | |  | |
| 4, then 12 if BP is stuck | **the clean-up step** (as in the window study) | 3.73e-04 (1.45e-04 to 9.54e-04) | 0 / 0: no clear difference | not possible | 27.0% | | |  | |
| fixed 12 | **the clean-up step** (clean-up only if BP's guess leaves the oldest round unexplained) | 3.73e-04 (1.45e-04 to 9.54e-04) | 0 / 0: no clear difference | not possible | 33.4% | | | 31.58% | |
| fixed 12 | nothing: BP's guess is used | 8.83e-03 (7.09e-03 to 1.09e-02) | 78 / 0: worse | 1.00 | 35.1% | 0.0% | 0.0% | 0.00% | 35.08% |
| fixed 12 | one batch of 3; a retry must explain the whole window | 4.29e-03 (3.18e-03 to 5.75e-03) | 39 / 0: worse | 1.44 | 33.8% | 33.8% | 15.9% | 0.00% | 17.85% |
| fixed 12 | one batch of 7; a retry must explain the whole window | 3.13e-03 (2.21e-03 to 4.40e-03) | 28 / 0: worse | 1.74 | 33.6% | 33.6% | 19.7% | 0.00% | 13.95% |
| fixed 12 | table of 50, 7 at a time; a retry must explain the whole window | 2.21e-03 (1.47e-03 to 3.31e-03) | 19 / 0: worse | 4.11 | 33.4% | 33.4% | 24.9% | 0.00% | 8.47% |
| fixed 12 | table of 100, 7 at a time; a retry must explain the whole window | 4.67e-04 (1.99e-04 to 1.09e-03) | 3 / 2: no clear difference | 3.41 | 32.8% | 32.8% | 30.7% | 0.00% | 2.14% |
| fixed 12 | table of 50, 7 at a time; a retry must explain the whole window; if none does, a guess that explains the oldest round is taken | 7.51e-04 (3.80e-04 to 1.47e-03) | 4 / 0: no clear difference | 3.97 | 33.0% | 33.0% | 25.1% | 7.68% | 0.28% |
| fixed 12 | one batch of 3; retries only if BP's guess leaves the oldest round unexplained | 2.82e-03 (1.96e-03 to 4.03e-03) | 25 / 0: worse | 1.02 | 33.4% | 2.8% | 0.9% | 31.14% | 1.31% |
| fixed 12 | one batch of 7; retries only if BP's guess leaves the oldest round unexplained | 1.42e-03 (8.61e-04 to 2.34e-03) | 12 / 1: worse | 1.04 | 33.2% | 2.5% | 1.2% | 31.41% | 0.64% |
| fixed 12 | table of 50, 3 at a time; retries only if BP's guess leaves the oldest round unexplained | 7.51e-04 (3.80e-04 to 1.47e-03) | 4 / 0: no clear difference | 1.31 | 33.0% | 2.3% | 1.4% | 31.35% | 0.28% |
| fixed 12 | table of 50, 7 at a time; retries only if BP's guess leaves the oldest round unexplained | 7.51e-04 (3.80e-04 to 1.47e-03) | 4 / 0: no clear difference | 1.27 | 33.0% | 2.3% | 1.4% | 31.35% | 0.28% |
| fixed 12 | table of 100, 7 at a time; retries only if BP's guess leaves the oldest round unexplained | 2.79e-04 (9.48e-05 to 8.17e-04) | 1 / 2: no clear difference | 1.12 | 32.8% | 1.9% | 1.8% | 30.97% | 0.03% |
| 4, then 12 if BP is stuck | nothing: BP's guess is used | 8.21e-03 (6.55e-03 to 1.02e-02) | 73 / 0: worse | 0.58 | 30.2% | 0.0% | 0.0% | 0.00% | 9.26% |
| 4, then 12 if BP is stuck | table of 50, 7 at a time; a retry must explain the whole window | 2.21e-03 (1.47e-03 to 3.31e-03) | 19 / 0: worse | 1.91 | 28.1% | 8.1% | 5.2% | 0.00% | 2.92% |
| 4, then 12 if BP is stuck | one batch of 3; retries only if BP's guess leaves the oldest round unexplained | 2.62e-03 (1.79e-03 to 3.79e-03) | 23 / 0: worse | 0.58 | 28.1% | 1.7% | 0.6% | 6.63% | 0.88% |
| 4, then 12 if BP is stuck | one batch of 7; retries only if BP's guess leaves the oldest round unexplained | 1.42e-03 (8.61e-04 to 2.34e-03) | 12 / 1: worse | 0.60 | 27.9% | 1.6% | 0.7% | 6.78% | 0.46% |
| 4, then 12 if BP is stuck | table of 50, 3 at a time; retries only if BP's guess leaves the oldest round unexplained | 7.51e-04 (3.80e-04 to 1.47e-03) | 4 / 0: no clear difference | 0.85 | 27.7% | 1.5% | 0.8% | 6.79% | 0.20% |
| 4, then 12 if BP is stuck | table of 50, 7 at a time; retries only if BP's guess leaves the oldest round unexplained | 7.51e-04 (3.80e-04 to 1.47e-03) | 4 / 0: no clear difference | 0.81 | 27.7% | 1.5% | 0.8% | 6.79% | 0.20% |
| 4 with retries, then 12 if they fail | small window: one batch of 7; big window: table of 50, 7 at a time; retries only if BP's guess leaves the oldest round unexplained | 7.51e-04 (3.80e-04 to 1.47e-03) | 4 / 0: no clear difference | not estimated | 26.1% | 23.9% | 16.7% | 2.56% | 0.21% |
| fixed 12 | table of 50, 7 at a time; retries only if BP's guess leaves the oldest 2 rounds unexplained | 8.46e-04 (4.44e-04 to 1.60e-03) | 6 / 1: no clear difference | 1.40 | 33.0% | 3.6% | 2.3% | 30.14% | 0.54% |
| fixed 12 | table of 50, 7 at a time; retries only if BP's guess leaves the oldest 3 rounds unexplained | 9.41e-04 (5.10e-04 to 1.73e-03) | 7 / 1: no clear difference | 1.55 | 32.9% | 4.7% | 3.0% | 29.29% | 0.67% |
| 4, then 12 if BP is stuck | table of 50, 7 at a time; retries only if BP's guess leaves the oldest 2 rounds unexplained | 8.46e-04 (4.44e-04 to 1.60e-03) | 6 / 1: no clear difference | 0.92 | 27.6% | 2.1% | 1.3% | 6.14% | 0.38% |

## Are these the runs of the window study?

Yes. In all 8 experiments the two policies of the window study that were decoded again here give exactly the
failure count and the BP work stored by the window study.
