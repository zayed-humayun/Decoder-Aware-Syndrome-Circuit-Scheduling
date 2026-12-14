# Effect of the pass-count correction on the stored numbers of the decoder scoring and the gate-order grading

The `ldpc` decoder returns at once when no detector fired, and its pass counter then still shows the previous
case. The decoder scoring and the gate-order grading read that counter for every run, so a run with nothing to decode was counted with the passes
of the run before it. `das/scoring.py` now counts such a run as 0 passes. This table decodes the same runs once and
counts both ways (72-qubit code, 6 rounds, 100,000 runs per row, X and Z experiments together; BP passes are
counted up to 100, as in the reports).

    python scripts/pass_count_check.py --code bb72 --p 0.001 0.002 0.003 --shots 50000

| Error rate | Gate order | Runs with nothing to decode | BP passes, as stored | BP passes, corrected | Work against the published order, as stored | corrected | BP stuck, as stored | corrected |
|---|---|---|---|---|---|---|---|---|
| 0.001 | published | 4.42% | 3.24 | 3.09 | 1.000 | 1.000 | 0.086% | 0.083% |
| 0.001 | smaller puzzle, family 1 | 4.41% | 2.16 | 2.07 | 0.631 | 0.633 | 0.100% | 0.096% |
| 0.001 | smaller puzzle, family 3 | 4.41% | 2.16 | 2.06 | 0.629 | 0.630 | 0.093% | 0.089% |
| 0.002 | published | 0.22% | 7.46 | 7.44 | 1.000 | 1.000 | 1.047% | 1.046% |
| 0.002 | smaller puzzle, family 1 | 0.22% | 5.58 | 5.57 | 0.707 | 0.707 | 1.040% | 1.039% |
| 0.002 | smaller puzzle, family 3 | 0.22% | 5.60 | 5.59 | 0.710 | 0.709 | 1.056% | 1.054% |
| 0.003 | published | 0.01% | 15.13 | 15.13 | 1.000 | 1.000 | 4.701% | 4.701% |
| 0.003 | smaller puzzle, family 1 | 0.01% | 12.28 | 12.28 | 0.767 | 0.767 | 4.277% | 4.277% |
| 0.003 | smaller puzzle, family 3 | 0.01% | 12.40 | 12.40 | 0.774 | 0.774 | 4.326% | 4.326% |

The stored tables of the decoder scoring and the gate-order grading were produced before the correction and were not produced again. Only the
72-qubit code at error rate 0.001 changes visibly: its average passes are about 4.5% lower than stored, for
every gate order alike, so the work compared with the published order stays at 0.63. Failure rates do not depend
on the counter.
