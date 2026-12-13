# Phase 7, part 2: letting PropHunt search on the 72-qubit code

Part 1 (`archive/phase7_part1_prophunt_circuits/phase7_prophunt.md`) scored the circuits PropHunt shipped for its own codes. Here PropHunt itself
is run on this project's 72-qubit code, starting from two gate orders of Phase 3: the **published order** and the
**smaller-puzzle order**, which gives the decoder 5.6% fewer connections but is fooled by 5 faults instead of 6.
The question: can a search repair the cheaper order, and what does the repair cost the decoder?

Two searches:

- **PropHunt as published** (github.com/jviszlai/PropHunt, its own files imported unchanged). It looks for small sets
  of gate faults that fool the circuit, then changes single checks: the order in which one check touches its
  qubits, or which of two checks touches a shared qubit first. Among the changes that work it takes the one with
  the fewest gate layers. It does not look at the decoder. It also works on fooling sets of exactly 6 faults,
  the code's own limit, so it keeps changing a circuit that cannot get better by this measure.
- **Decoder-aware variant**, written for this project on top of PropHunt's error model, error search and test.
  Every change is made to all 36 checks of a type at once, so the circuit keeps the code's repeating pattern, which
  the pattern-aware vector decoder of Phases 4 to 6 needs. The moves: one step for the X checks and one for the Z
  checks (two layers swapped, or a gate moved to another layer, also into one extra layer), and PropHunt's own two
  kinds of change made to all checks. A change passes if PropHunt's test says it removes at least one of the
  smallest fooling sets found; among those it takes the one that removes most of them, then the smallest
  decoding puzzle, then the fewest layers. It stops when repeated searches find no fooling set below 6 faults.

One difference from PropHunt's own set-up: its MaxSAT questions go to a solver from the python-sat package
(linear search, 20 s per question, best answer so far) instead of the separate program loandra, which was
not built here. PropHunt gives loandra 180 s. Both searches are random; a repeat finds different circuits.

## What the searches did

### PropHunt as published, from the smaller-puzzle order

200 error searches per iteration (PropHunt commit 4b04cd0f42).

| Iteration | Smallest fooling set seen | Fooling sets worked on | Changes made | Gate layers after | Minutes |
|---|---|---|---|---|---|
| 1 | 5 | 3 | 3 | 9 | 4 |
| 2 | 5 | 6 | 5 | 9 | 6 |
| 3 | 5 | 2 | 2 | 9 | 4 |
| 4 | 5 | 1 | 1 | 9 | 5 |
| 5 | 5 | 3 | 3 | 9 | 5 |
| 6 | 5 | 1 | 1 | 9 | 5 |
| 7 | 5 | 7 | 7 | 9 | 7 |
| 8 | 5 | 4 | 3 | 9 | 7 |
| 9 | 6 | 1 | 0 | 9 | 4 |
| 10 | 5 | 1 | 1 | 9 | 5 |

26 changes in 10 iterations, from 7 to 9 gate layers; stopped at the iteration limit.

### PropHunt as published, from the published order

200 error searches per iteration (PropHunt commit 4b04cd0f42).

| Iteration | Smallest fooling set seen | Fooling sets worked on | Changes made | Gate layers after | Minutes |
|---|---|---|---|---|---|
| 1 | 6 | 9 | 1 | 8 | 9 |
| 2 | 6 | 6 | 2 | 8 | 8 |
| 3 | 6 | 9 | 2 | 8 | 10 |
| 4 | 6 | 5 | 1 | 8 | 9 |

6 changes in 4 iterations, from 7 to 8 gate layers; stopped at the iteration limit.

### Decoder-aware variant, from the smaller-puzzle order

200 error searches per iteration (PropHunt commit 4b04cd0f42).

| Iteration | Fooling sets found (faults: how many) | Changes tried | Passed PropHunt's test | Change taken | Gate layers after | Connections after |
|---|---|---|---|---|---|---|
| 1 | 5: 4, 6: 2, 7: 6, 8: 4, 9: 3, 10: 4 (in 200 searches) | 25 | 16 | X checks: layer 0 swapped with layer 2; Z checks: layer 4 swapped with layer 6 (removes 4 of 4) | 7 | 7344 |
| 2 | 6: 5, 7: 14, 8: 13, 9: 8, 10: 4, 11: 4 (in 600 searches) |  | | none: nothing below 6 faults left | | |

Start: 7 layers, 7344 connections. Last order: X checks `(3, 0, None, 1, 5, 2, 4)`, Z checks `(1, 5, 2, 4, None, 3, 0)` (one entry per gate layer: which neighbour, None = rest).

### Decoder-aware variant, from the published order

200 error searches per iteration (PropHunt commit 4b04cd0f42).

| Iteration | Fooling sets found (faults: how many) | Changes tried | Passed PropHunt's test | Change taken | Gate layers after | Connections after |
|---|---|---|---|---|---|---|
| 1 | 6: 31, 7: 26, 8: 33, 9: 17, 10: 4, 11: 2, 12: 1 (in 600 searches) |  | | none: nothing below 6 faults left | | |

Start: 7 layers, 7776 connections. Last order: X checks `(1, None, 4, 3, 5, 0, 2)`, Z checks `(3, 5, 0, 1, 2, 4, None)` (one entry per gate layer: which neighbour, None = rest).

## The circuits, with this project's scores (error rate 0.003)

All circuits in one common layout: the gate layers, then one step that measures and prepares every check qubit
(the layout Phase 3 uses to compare circuits of different length; a resting qubit picks up an error as often
as a gate fails).
6 rounds, X and Z experiments, the trusted decoder.

- **Pattern kept**: share of the puzzle's connections that reappear when the puzzle is shifted along the code. The
  pattern-aware decoder of Phases 4 to 6 needs 100%.
- **Work**: connections x BP passes, with the published order as 1.
- **Fooled by**: the smallest set of faults found that fools the circuit, by this project's own search (Phase 3, all
  kinds of fault) and by PropHunt's search (gate faults only, more searches than during the run). Both are random
  searches, so a number is an upper bound, and 6 is the most this code allows.

| Start | Circuit | Gate layers | Pattern kept | Connections | BP passes | BP stuck | Work | Fooled by: this project's search | Fooled by: PropHunt's search | Failures per round (95% interval) | Runs |
|---|---|---|---|---|---|---|---|---|---|---|---|
| published order | the published layout, for reference (each check prepared and measured inside its rest, so no check qubit waits) | 7 | 100% | 7,776 | 15.28 | 4.9% | 0.97 | 6 (300 trials each for X and Z) |  | 5.77e-03 (5.43e-03 to 6.13e-03) | 120,000 |
| published order | start | 7 | 100% | 7,776 | 15.84 | 5.4% | 1.00 | 6 (300 trials each for X and Z) | 6 (600 searches) | 6.32e-03 (5.96e-03 to 6.70e-03) | 120,000 |
| smaller-puzzle order | start | 7 | 100% | 7,344 | 13.15 | 5.0% | 0.78 | 5 (300 trials each for X and Z) | 5 (200 searches) | 6.61e-03 (6.25e-03 to 7.00e-03) | 120,000 |
| smaller-puzzle order | after PropHunt as published (10 iterations) | 9 | 94% | 7,548 | 26.48 | 14.2% | 1.62 | 5 (300 trials each for X and Z) | 5 (300 searches) | 2.23e-02 (2.15e-02 to 2.31e-02) | 80,000 |
| published order | after PropHunt as published (4 iterations) | 8 | 97% | 7,776 | 20.23 | 8.5% | 1.28 | 6 (300 trials each for X and Z) | 6 (300 searches) | 1.20e-02 (1.14e-02 to 1.27e-02) | 80,000 |
| smaller-puzzle order | after the decoder-aware variant (1 change) | 7 | 100% | 7,344 | 15.20 | 6.0% | 0.91 | 6 (300 trials each for X and Z) | 6 (600 searches) | 6.85e-03 (6.48e-03 to 7.25e-03) | 120,000 |

## The same circuits when a waiting qubit's error is 0.1 times as likely as a gate's (error rate 0.003)

Between the two extremes: this project's model charges a waiting qubit as much as a gate, PropHunt's charges it
nothing. On real machines a waiting qubit usually fails less often than a two-qubit gate. Same layout, rounds
and decoder; work is relative to the published order, scored the same way.

| Start | Circuit | Gate layers | Pattern kept | Connections | BP passes | BP stuck | Work | Fooled by: this project's search | Fooled by: PropHunt's search | Failures per round (95% interval) | Runs |
|---|---|---|---|---|---|---|---|---|---|---|---|
| published order | start | 7 | 100% | 7,776 | 10.36 | 2.3% | 1.00 | not searched | 6 (600 searches) | 1.91e-03 (1.79e-03 to 2.04e-03) | 300,000 |
| smaller-puzzle order | start | 7 | 100% | 7,344 | 9.01 | 2.5% | 0.82 | not searched | 5 (200 searches) | 1.95e-03 (1.83e-03 to 2.09e-03) | 300,000 |
| smaller-puzzle order | after PropHunt as published (10 iterations) | 9 | 94% | 7,548 | 10.52 | 3.0% | 0.99 | not searched | 5 (300 searches) | 2.32e-03 (2.18e-03 to 2.46e-03) | 300,000 |
| published order | after PropHunt as published (4 iterations) | 8 | 97% | 7,776 | 10.80 | 2.6% | 1.04 | not searched | 6 (300 searches) | 2.05e-03 (1.92e-03 to 2.18e-03) | 300,000 |
| smaller-puzzle order | after the decoder-aware variant (1 change) | 7 | 100% | 7,344 | 8.24 | 2.2% | 0.75 | not searched | 6 (600 searches) | 1.65e-03 (1.54e-03 to 1.77e-03) | 300,000 |

## The same circuits when a waiting qubit picks up no error (error rate 0.003)

PropHunt's own error model has faults on gates, preparations and measurements only, so a longer circuit costs it
nothing. The first table charges every resting qubit an error in every time step, which a circuit with more gate
layers pays more often, and which a check qubit that rests between its gates passes on to several data qubits.
Here the same circuits are scored without that charge, to separate what the changes to the gate order do from
what the waiting does. Same layout, rounds and decoder; work is again relative to the published order, scored
the same way.

| Start | Circuit | Gate layers | Pattern kept | Connections | BP passes | BP stuck | Work | Fooled by: this project's search | Fooled by: PropHunt's search | Failures per round (95% interval) | Runs |
|---|---|---|---|---|---|---|---|---|---|---|---|
| published order | start | 7 | 100% | 7,776 | 9.87 | 2.2% | 1.00 | 6 (300 trials each for X and Z) | 6 (600 searches) | 1.66e-03 (1.56e-03 to 1.76e-03) | 400,000 |
| smaller-puzzle order | start | 7 | 100% | 7,344 | 8.62 | 2.3% | 0.83 | 5 (300 trials each for X and Z) | 5 (200 searches) | 1.65e-03 (1.55e-03 to 1.76e-03) | 400,000 |
| smaller-puzzle order | after PropHunt as published (10 iterations) | 9 | 94% | 7,548 | 9.18 | 2.4% | 0.90 | 5 (300 trials each for X and Z) | 5 (300 searches) | 1.56e-03 (1.47e-03 to 1.67e-03) | 400,000 |
| published order | after PropHunt as published (4 iterations) | 8 | 97% | 7,776 | 9.84 | 2.2% | 1.00 | 6 (300 trials each for X and Z) | 6 (300 searches) | 1.58e-03 (1.48e-03 to 1.68e-03) | 400,000 |
| smaller-puzzle order | after the decoder-aware variant (1 change) | 7 | 100% | 7,344 | 7.54 | 1.8% | 0.72 | 6 (300 trials each for X and Z) | 6 (600 searches) | 1.47e-03 (1.37e-03 to 1.57e-03) | 400,000 |

## Waiting errors on the check qubits only (error rate 0.003)

To find out where a circuit pays for its waiting: the first table's errors, but only the waiting check qubits
pick one up. Same layout, rounds and decoder; work is relative to the published order, scored the same way.

| Start | Circuit | Gate layers | Pattern kept | Connections | BP passes | BP stuck | Work | Fooled by: this project's search | Fooled by: PropHunt's search | Failures per round (95% interval) | Runs |
|---|---|---|---|---|---|---|---|---|---|---|---|
| published order | start | 7 | 100% | 7,776 | 10.03 | 2.5% | 1.00 | not searched | 6 (600 searches) | 1.80e-03 (1.62e-03 to 2.01e-03) | 120,000 |
| smaller-puzzle order | start | 7 | 100% | 7,344 | 9.07 | 2.8% | 0.85 | not searched | 5 (200 searches) | 1.92e-03 (1.73e-03 to 2.13e-03) | 120,000 |
| smaller-puzzle order | after the decoder-aware variant (1 change) | 7 | 100% | 7,344 | 8.92 | 2.7% | 0.84 | not searched | 6 (600 searches) | 2.21e-03 (2.01e-03 to 2.44e-03) | 120,000 |

## Waiting errors on the data qubits only (error rate 0.003)

To find out where a circuit pays for its waiting: the first table's errors, but only the waiting data qubits
pick one up. Same layout, rounds and decoder; work is relative to the published order, scored the same way.

| Start | Circuit | Gate layers | Pattern kept | Connections | BP passes | BP stuck | Work | Fooled by: this project's search | Fooled by: PropHunt's search | Failures per round (95% interval) | Runs |
|---|---|---|---|---|---|---|---|---|---|---|---|
| published order | start | 7 | 100% | 7,776 | 15.29 | 4.7% | 1.00 | not searched | 6 (600 searches) | 5.95e-03 (5.61e-03 to 6.32e-03) | 120,000 |
| smaller-puzzle order | start | 7 | 100% | 7,344 | 12.36 | 4.3% | 0.76 | not searched | 5 (200 searches) | 6.15e-03 (5.80e-03 to 6.53e-03) | 120,000 |
| smaller-puzzle order | after the decoder-aware variant (1 change) | 7 | 100% | 7,344 | 13.00 | 4.4% | 0.80 | not searched | 6 (600 searches) | 4.67e-03 (4.36e-03 to 5.00e-03) | 120,000 |

## Every repair that tied in the decoder-aware search's first step (error rate 0.003)

From the smaller-puzzle order, 11 changes removed all the fooling sets looked at and kept the smallest puzzle and
the fewest layers. The search took the first. Here all of them get the full score, with and without errors on
waiting qubits, so that the choice can be judged on the decoder's measured work and on the failure rate instead
of the puzzle's size alone. All have 7 gate layers, 7,344 connections and keep the pattern. Sorted by the smallest
fooling set found (this project's search, all kinds of fault), then by work. Work is relative to the published
order under the same errors.

| Change (to all checks of a type) | Taken by the search | Fooled by | BP passes | Work | Failures per round (95% interval) | Runs | No waiting errors: BP passes | Work | Failures per round (95% interval) | Runs |
|---|---|---|---|---|---|---|---|---|---|---|
| X checks: layer 4 moved to layer 0; Z checks: layer 2 moved to layer 6 |  | 6 | 14.42 | 0.86 | 7.48e-03 (7.01e-03 to 7.99e-03) | 80,000 | 7.76 | 0.74 | 1.87e-03 (1.64e-03 to 2.13e-03) | 80,000 |
| X checks: layer 0 swapped with layer 2; Z checks: layer 4 swapped with layer 6 | yes | 6 | 15.26 | 0.91 | 6.99e-03 (6.53e-03 to 7.48e-03) | 80,000 | 7.55 | 0.72 | 1.40e-03 (1.20e-03 to 1.63e-03) | 80,000 |
| X checks: layer 0 swapped with layer 4; Z checks: layer 2 swapped with layer 6 |  | 6 | 15.29 | 0.91 | 7.99e-03 (7.50e-03 to 8.51e-03) | 80,000 | 7.58 | 0.73 | 1.80e-03 (1.57e-03 to 2.06e-03) | 80,000 |
| X checks: layer 0 moved to layer 6; Z checks: layer 6 moved to layer 0 |  | 5 | 13.05 | 0.78 | 6.27e-03 (5.84e-03 to 6.74e-03) | 80,000 | 8.58 | 0.82 | 1.65e-03 (1.43e-03 to 1.89e-03) | 80,000 |
| X checks: layer 2 swapped with layer 6; Z checks: layer 0 swapped with layer 4 |  | 5 | 13.16 | 0.78 | 6.94e-03 (6.49e-03 to 7.43e-03) | 80,000 | 8.66 | 0.83 | 1.74e-03 (1.52e-03 to 1.99e-03) | 80,000 |
| X checks: layer 3 swapped with layer 5; Z checks: layer 1 swapped with layer 3 |  | 4 | 13.38 | 0.80 | 8.35e-03 (7.85e-03 to 8.88e-03) | 80,000 | 8.85 | 0.85 | 3.13e-03 (2.83e-03 to 3.46e-03) | 80,000 |
| X checks: layer 1 swapped with layer 5; Z checks: layer 1 swapped with layer 5 |  | 3 | 13.14 | 0.78 | 9.32e-03 (8.79e-03 to 9.89e-03) | 80,000 | 8.87 | 0.85 | 3.78e-03 (3.44e-03 to 4.14e-03) | 80,000 |
| X checks: layer 4 swapped with layer 6; Z checks: layer 0 swapped with layer 2 |  | 3 | 13.20 | 0.79 | 9.10e-03 (8.58e-03 to 9.66e-03) | 80,000 | 8.59 | 0.82 | 3.50e-03 (3.18e-03 to 3.85e-03) | 80,000 |
| X checks: layer 6 moved to layer 1; Z checks: layer 0 moved to layer 5 |  | 3 | 13.46 | 0.80 | 1.24e-02 (1.18e-02 to 1.31e-02) | 80,000 | 9.17 | 0.88 | 6.49e-03 (6.05e-03 to 6.96e-03) | 80,000 |
| X checks: layer 1 moved to layer 6; Z checks: layer 5 moved to layer 0 |  | 3 | 13.57 | 0.81 | 1.24e-02 (1.18e-02 to 1.30e-02) | 80,000 | 9.16 | 0.88 | 6.45e-03 (6.01e-03 to 6.92e-03) | 80,000 |
| X checks: layer 0 swapped with layer 6; Z checks: layer 0 swapped with layer 6 |  | 3 | 13.66 | 0.81 | 1.27e-02 (1.20e-02 to 1.33e-02) | 80,000 | 9.13 | 0.87 | 6.70e-03 (6.26e-03 to 7.18e-03) | 80,000 |
