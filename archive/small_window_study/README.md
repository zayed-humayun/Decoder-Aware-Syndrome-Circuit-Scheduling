# Step 1: does the loss from a small window follow the circuit's two-round errors?

Question: if a decoder may only look at a few rounds at a time, is the damage set by how many of the
circuit's errors show up in two rounds ("spill")?

Setup: common round layout (`uniform_round`), uniform noise, sliding window that commits one round at a
time, belief propagation (at most 100 passes) plus clean-up in each window, compared on the same shots
with decoding the whole history. "Extra" = failure rate per round with the window minus the same with
the whole history.

| | small code (bb72) | larger code (bb144) |
|---|---|---|
| noise, rounds, runs per circuit | 0.3 %, 30, 2,000 (5 named circuits: 4,000) | 0.45 %, 16, 1,000 |
| circuits | 24 (18 with 7 steps, 6 with 8) | 11 (9 with 7 steps, 2 with 8) |
| rank match: amount of two-round error vs extra from a 2-round window | 0.97 (resampled 0.90 to 0.97) | 0.96 (resampled 0.89 to 0.99) |
| same, using the share of two-round errors instead of the amount | 0.88 | 0.84 |
| same, 3-round window, amount | 0.86 | 0.87 |
| extra per 1,000 rounds, 2-round window: IBM's circuit / worst circuit | 3.2 / 13.7 | 24.8 / 92.7 |

Other findings
- The amount of two-round error is the same multiple of IBM's on both codes for every circuit.
- Among 2,605 valid gate orders sampled (2,000 with 7 steps, 600 with 8), none makes less two-round
  error than IBM's order; 400 tie with it. The 7-step orders fall into 9 classes.
- Small code, 7-step circuits: whole-history failures do not follow spill (rank match -0.05).
  Larger code: they do rise with it (116 to 165 failures per 1,000 runs), so there the effect is not
  only a window effect.
- A 4-round window loses almost nothing on the small code (at most 10 %); on the larger code it still
  loses up to about 50 %.

Files: `pool.json` (all sampled orders with their measures), `testset.json` (the 24 circuits),
`win72.json`, `win72_named_4000.json`, `win144.json` (raw counts), `*_table.json` (rates),
`step1_few_rounds_rule.png` (picture). Scripts were run from a scratch folder; paths inside them
point at the project root.

Where IBM's two-round errors come from (`sources.py`, small code, one error source switched on at a time):
gates 68 %, measurement 12 %, reset 12 %, waiting check qubits 8 %, waiting data qubits 0 %.
Measurement and reset errors are two-round whatever the gate order, so a new round shape can only
work on the gate and waiting parts.
