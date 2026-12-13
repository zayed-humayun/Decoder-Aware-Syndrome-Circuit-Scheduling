# Lab notebook: Phases 0 to 8

> This is the project's old README, kept unchanged as a phase-by-phase record: what each phase does, every table, how
> to run each script, and the limits of each phase. It stops after Phase 8. The short story of the whole project,
> including Phases 9 and 10, is in the top-level `README.md`.
>
> Paths are written from the project's top folder. Since this was written, `pilot/`, `preview_phase3/`,
> `SUMMARY.md` and Phase 7, part 1 (`scripts/phase7_prophunt.py`, `results/phase7_prophunt.md`) have moved to
> `archive/` (see `archive/README.md`).

## Decoder-Aware Syndrome Circuit Scheduling

**Co-designing check circuits and vector decoder hardware for quantum LDPC codes.**

A quantum computer repeatedly runs a small circuit that checks for errors, and
a classical decoder works out where the errors are. The gates in that check
circuit can be ordered in many valid ways. This project asks: which gate order
makes the decoder's job cheapest, without correcting errors any worse? And
what does the whole decoder cost on a RISC-V vector processor, including the
cases where its fast part gets stuck?

## Status

| Phase | What | State |
|---|---|---|
| 0 | Setup and pilot experiment | done (see `pilot/`) |
| 1 | Check circuits and decoding puzzles | done |
| 2 | Scoring: decoder effort and accuracy | done |
| 3 | Every same-length gate order, graded; orders from a published tuning tool | done |
| 4 | The decoder on a RISC-V vector processor (simulated) | done |
| 5 | A custom instruction for the lane shuffle, and a time estimate | done |
| 6 | When the decoder gets stuck: retries instead of the slow clean-up step, measured in simulation and built for RISC-V with several retries side by side in the vector registers | done |
| 7 | Circuits tuned for accuracy by a published tool (PropHunt): what they cost the decoder; the tool, and a decoder-aware variant of it, searching on this project's own code | done |
| 8 | Long experiments: small and adaptive decoding windows, with the clean-up step and with the hardware's decoder alone | done |
| 9 | Write-up | |

Phases 6 to 8 build on published ideas: BP-SF (Wang, Li and Mueller),
PropHunt (Viszlai, Maurya, Tannu, Martonosi and Chong) and ADaPT (Oberoi,
Viszlai and Chong). The implementations are my own, not the authors' code,
with one exception: Phase 7, part 2 runs PropHunt's own code for its search.

## The answer so far, in short

The circuit and the puzzle it gives the decoder (Phases 1 to 3):

- **Gate order does change the decoder's work.** Among the 936 valid gate
  orders as short as the published one, 72 give a puzzle with 5.6% fewer
  connections, and BP needs fewer passes on them.
- **On the small code the saving is almost free; on the large code it is
  not.** Every one of those 72 orders is fooled by fewer faults than the
  published order. On the 72-qubit code the best of them save 23 to 37% of
  the decoder's work and fail about 15% more often at error rate 0.003, with
  no difference that could be measured at 0.001. On the 144-qubit code the
  best one saves 11 to 17% and fails about 30% more often (28% more at error
  rate 0.004, 32% more at 0.003).

The decoder on a RISC-V vector processor (Phases 4 and 5):

- **On a RISC-V vector processor** (simulated), a decoder with vector
  instructions runs 16 to 120 times fewer instructions per pass than plain C.
  A decoder laid out along the code's repeating pattern needs no memory
  lookups at all and 30 times smaller tables.
- **The saving carries over to the processor one-to-one:** the smaller puzzle
  costs 5 to 7% fewer instructions per pass, 9 to 11% per decoded case.
- **Counted in time, how the lanes are re-ordered decides everything.** With
  every instruction priced by measurements from four real RISC-V processors
  (an estimate, not a cycle-accurate simulation), on the 144-qubit code:
  - the pattern-aware decoder as first built, with the general permute
    instruction, is level with the ordinary vector decoder on two of the
    four and 1.5 to 1.7 times slower on the other two;
  - the same decoder with standard slide instructions is 1.4 to 1.6 times
    faster than the ordinary one on three processors and 9% slower on the
    fourth;
  - with a new "torus rotate" instruction, added to the simulator and giving
    exactly the same answers, it would be 1.6 to 2.2 times faster on those
    three and 1.1 to 1.4 times on the fourth, with tables half the size
    again. The instruction's speed is an assumption (priced like one or two
    slides); it was not built in hardware.

When the decoder gets stuck (Phase 6):

- **Retries can replace the slow clean-up step.** When BP is stuck, decode
  again with one doubtful fault assumed to have happened, and take the first
  retry that fits. This needs nothing but BP, so it suits the vector decoder.
  At error rate 0.003, wrong answers on the 72-qubit code: 5.6% with BP
  alone, 2.0% with 10 retries, 1.7% with 50, against 1.8% for the trusted
  decoder. On the 144-qubit code: 11.7% with BP alone, 2.6% with 10 retries,
  0.35% with 100 retries that assume up to 10 faults, against 0.30%. So the
  large code needs about ten times as many retries, and at error rate 0.004
  even 100 are not enough (4.4% against 2.6%).
- **On the processor, several retries run side by side in one set of vector
  registers, for the instructions of one.** A pass costs the same number of
  instructions for 14 retries as for a single one. All 248 simulator runs
  give exactly the answers of the Python version.
- **In time, wide registers are not free.** By the same estimate as Phase 5,
  a pass for 3 retries costs 1.8 to 2.0 times a pass for one on 256-bit
  processors. On a 1024-bit processor a pass costs 1.0, 1.7 and 3.2 times as
  much for 3, 7 and 14 retries.
- **Small code: as good as the trusted decoder for 20% more time.** 72-qubit
  code, error rate 0.003, 1024-bit processor: one batch of 14 retries leaves
  1.88% wrong answers (BP alone 5.58%, trusted decoder 1.79%), and no run
  takes more than 2.9 times BP alone's longest.
- **Large code: close, and costly in the worst case.** 144-qubit code, a
  table of 100 retries run 7 at a time: 0.45% wrong (BP alone 11.70%,
  trusted decoder 0.30%, intervals overlap) for 1.8 times the average decode
  time. A run in which no retry fits takes 29 times BP alone's longest.
- **The gate order still saves time when retries are added.** On the
  144-qubit code the smaller-puzzle order of Phase 3 takes 0.85 to 0.96 of
  the published order's decode time. The runs are too few to say whether it
  is less accurate with retries, so the Phase 3 result stands.

Other circuits and longer experiments (Phases 7 and 8):

- **Circuits tuned for accuracy by PropHunt do not cost the decoder more.**
  On PropHunt's own eight codes (not this project's), its improved circuits
  fail 1.7 to 3.3 times less often at error rate 0.003 and need 0.85 to 1.08
  times the BP work. They have 1.2 to 2.5 times as many gate layers.
- **A search that looks at the decoder repairs the cheaper gate order, and
  whether the repair pays depends on what waiting costs.** PropHunt's search,
  changed so that every change is made to all checks of a type and the
  smallest puzzle wins, turns the smaller-puzzle order of Phase 3 (fooled by
  5 faults) into one fooled by 6, like the published order, with one change.
  It keeps the smaller puzzle, the 7 gate layers and the repeating pattern.
  If a waiting qubit picks up no error (PropHunt's own assumption) it beats
  the published order on every count: 28% less decoder work and 11% fewer
  failures at error rate 0.003. If waiting errors are a tenth as likely as
  gate errors: 25% less work, 13% fewer failures. If they are as likely as
  gate errors (this project's model): 9% less work and 8% more failures,
  because its check qubits rest in the middle of the round, where an error
  spreads to data qubits. PropHunt as published, run with far less computing
  than its authors use, added gate layers and broke the repeating pattern
  without gaining accuracy on this code.
- **A small decoding window with a second try does the work of a big one.**
  In a long experiment on the 72-qubit code, decoding 2 rounds at a time and
  falling back to 6 rounds only where BP is stuck fails as often as always
  using 6 rounds (3.6e-3 against 3.5e-3 per round, inside each other's
  intervals) for 37% of the BP work.
- **The decoder the chip can run decodes a long experiment by itself, and
  here it fails less often than the trusted decoder.** Same experiment,
  every window decoded with whole-number BP and retries, no clean-up step:
  2.7e-3 failures per round against 3.5e-3 for the windows with the clean-up
  step, for 8% more time than BP alone. With the small window first, the
  whole decoder costs less than half a BP-only window of 6 rounds and fails
  as rarely (2.8e-3). The step that makes this cheap is published (windowed
  BP-SF): a window only has to get its oldest round right, and BP's guess
  does that in nine stuck windows out of ten, so retries run in 1.6% of the
  windows. On the 144-qubit code the same decoder costs 1.12 times BP alone;
  its accuracy there could not be ranked (3 failures in 300 runs against 4
  with the clean-up step and 82 with BP alone).

**All times are estimates.** Everything runs in simulators; instruction
counts are exact, times are priced from measurements on real processors. The
Phase 6 test program can measure real time on a RISC-V board; no board was
available, so that run has not been done.

## What Phase 8 does

A long experiment is decoded one window of a few rounds at a time, and the
usual window is as many rounds as the code distance. That decides how much
work the decoder of Phases 4 to 6 has per round. ADaPT (Oberoi, Viszlai and
Chong, arXiv 2605.01149) uses a small window first and a bigger one only
where the small one cannot be trusted. Phase 8 (`das/window.py`,
`scripts/phase8_windows.py`) measures accuracy and BP work for fixed and
adaptive windows on this project's decoder, with "BP solved it" as the sign
of trust. The implementation is my own, not the authors' code.

Part 2 (`scripts/phase8_retry_windows.py`) joins the phases: every window
is decoded with what the RISC-V decoder of Phase 6 runs (whole-number BP
and, when it is stuck, retries side by side in the vector registers) and
nothing else, on the same simulated runs as part 1. A window only has to
get its oldest round right, because the rest is decoded again. Accepting a
guess that explains the oldest round although it does not fit the whole
window is how windowed BP-SF decides (Wang, Zhao, Li and Mueller, arXiv
2610.13879); asking it to explain one or two more rounds is the acceptance
margin of Sodhani and Parhi (arXiv 2611.34481). Both are measured here.

## What Phase 7 does

Phase 3 asked what a cheaper circuit costs in accuracy. Phase 7 asks the
opposite: what does a more accurate circuit cost the decoder? PropHunt
(Viszlai, Maurya, Tannu, Martonosi and Chong, ASPLOS 2026) rewrites a check
circuit so that it fails less often, and does not look at the decoder's
work. Its repository ships the circuits before and after for eight codes.
They are read with a reader that accepts data only, rebuilt with PropHunt's
own rules, and given this project's scores (`das/prophunt.py`,
`scripts/phase7_prophunt.py`). None of PropHunt's code is run in this part.

Part 2 (`scripts/phase7_search.py`) lets a search loose on this project's
own 72-qubit code. It starts from the smaller-puzzle order of Phase 3, which
is cheaper for the decoder but fooled by 5 faults instead of 6, and asks
whether a search can repair it and what the repair costs the decoder. Two
searches are run:

- **PropHunt as published**, its own files imported unchanged. It changes
  one check at a time and takes the change with the fewest gate layers.
- **A decoder-aware variant**, written here on top of PropHunt's error
  model, error search and test. Every change is made to all 36 checks of a
  type at once, so the circuit keeps the code's repeating pattern, which
  the pattern-aware vector decoder of Phases 4 to 6 needs. Among the
  changes that pass PropHunt's test it takes the one with the smallest
  decoding puzzle.

One difference from PropHunt's own set-up: its MaxSAT questions go to a
solver from the python-sat package instead of the separate program loandra,
which was not built here.

Every circuit the searches end with gets this project's scores, and the
repairs the decoder-aware search could not tell apart are all scored. The
scores are taken three times: with a waiting qubit as likely to pick up an
error as a gate is to fail (this project's model), a tenth as likely, and
not at all (PropHunt's model). Two more runs put the waiting errors on the
check qubits only and on the data qubits only, to see where a circuit pays.

## What Phase 6 does

Phases 4 and 5 built only BP, the fast part of the decoder. When BP is
stuck, the trusted decoder calls a slow clean-up step (OSD) that does not
suit vector hardware. Phase 6 replaces it with something the vector decoder
can do. It has two parts.

**Part 1: do retries work?** (`das/retry.py`, `scripts/phase6_retries.py`,
simulation.) BP-SF (Wang, Li and Mueller, HPCA 2026) uses more BP instead of
the clean-up step: note which faults kept changing their mind during the
failed attempt, assume that one or a few of them did happen, and decode
again. The first retry that fits wins. Part 1 measures how many retries the
whole-number decoder of Phase 4 needs to match the trusted decoder, for both
gate orders, and estimates the cost of running several retries side by side
in one register group. The implementation is my own, not the authors' code.

**Part 2: the retry decoder on RISC-V** (`riscv/minsum_retry.c`). It is
checked, counted and priced like the decoders of Phases 4 and 5.

1. **The first run** is the pattern-aware decoder with standard slides, with
   one addition: every fault counts how often its guess changed from one pass
   to the next (one masked add per fault class and pass).
2. **If BP is stuck** after 100 passes, the 50 faults that changed most are
   ranked (plain C, a counting sort).
3. **Retries come from a fixed table** stored with the decoder. A retry
   assumes that a few of the ranked faults happened, changes the detectors
   those faults set off, and runs BP again for at most 60 passes. Two tables
   are built in: 50 retries that assume one fault each (202 bytes) and 100
   retries that assume 1 to 10 faults (852 bytes).
4. **Several retries run side by side in the same registers.** A register
   group with room for B x N lanes runs B retries at once (N = 36 lanes for
   the 72-qubit code, 72 for the 144-qubit code). The lanes are interleaved:
   lane = grid position x B + retry number. That turns the code's grid of l
   rows and m columns into a grid of l rows and m x B columns, and every lane
   re-ordering the decoder needs is still **one** rotation of that wider
   grid, the same for all B retries. So B retries cost the same number of
   instructions as one; only the registers are wider.
5. **The first retry that fits wins.** After every pass each retry's lanes
   are tested on their own (one mask per retry). If none fits within 60
   passes, the next batch of B retries starts.

Three rules are measured: **one batch** of B one-fault retries and no more
(bounded extra time), the whole **table of 50**, and the whole **table of
100**. There are two versions from the same source, as in Phase 5: standard
instructions only, and the custom `vtrot.vx` instruction (Spike only).

The rules are also written in Python (`das/retry.py`), and the RISC-V decoder
must agree with it on every test case: passes of the first run, the ranked
candidates, the number of batches, the passes of every batch, the winning
retry and the final guess.

The test program can also read a clock instead of the instruction counter,
so the same decoder can be timed on a real RISC-V board
(`riscv/board_timing.sh`). That was not run: there is no board here.

## What Phase 5 does

Phase 4 counted instructions. Phase 5 asks what they cost in time, and whether
a new instruction would help.

1. **Time estimate.** Every instruction a decoder executes in a pass gets a
   price in processor cycles, measured on real RISC-V processors and
   published in [rvv-bench-results](https://github.com/camel-cdr/rvv-bench-results);
   the prices are added up (`das/cost.py`, `data/rvv_timings.json`). Four
   processors with 256-bit or 1024-bit vectors are used.
2. **A decoder with standard slides** (`riscv/minsum_slide.c`). Every lane
   re-ordering the pattern-aware decoder needs is a rotation of a small grid
   that wraps round (12 x 6 lanes for the 144-qubit code). Up to four standard
   slide instructions do that, with no lane tables.
3. **A new instruction** `vtrot.vx` ("vector torus rotate") that does the
   rotation in one step. It is specified in `results/phase5.md`, added to the
   Spike simulator as an add-on (`riscv/spike_ext/torus_ext.cc`, Spike itself
   is unchanged), and used by a fourth decoder (`riscv/minsum_torus.c`).
4. **Checks.** The instruction is tested on its own, and all four vector
   decoders are run in Spike at four vector lengths and compared with the
   reference on every test case.

Two small changes to the C code came out of the time estimate and are in all
results: a number is copied into all lanes from a register (the compiler's
own choice, a "stride 0" load from memory, runs one lane at a time on the
measured processors), and the slide decoder loads its lanes separately in each
of its four cases so that the compiler adds no extra copies.

## What Phase 4 does

Phase 4 builds the cheap decoder (BP) for a RISC-V processor with vector
instructions and counts what it costs there.

1. **Whole-number decoder.** BP with 8-bit messages and no multiplications
   (`das/minsum.py`); this is the reference that every C version must match
   bit for bit.
2. **Pattern table.** Re-numbers the puzzle so that it is a small table of
   "edge classes", each used by every shifted copy of the code
   (`das/pattern.py`): 426 entries instead of 30,672 for the 144-qubit code.
3. **Three decoders in C** (`riscv/`), all with the same arithmetic:
   - **plain**: one connection at a time, no vector instructions;
   - **vector**: many detectors at a time; has to look values up in memory by
     index ("gather") in both halves of a pass;
   - **pattern**: one edge class at a time, all shifted copies side by side in
     one vector; lanes are re-ordered inside the processor and nothing is
     looked up in memory by index.
4. **Checks and counts.** Runs every decoder in two simulators: QEMU, at
   vector lengths of 128, 256, 512 and 1024 bits, to check the answers; Spike,
   to read the processor's instruction counter for each half of a pass.
5. **Where the work goes.** Sorts every executed instruction by kind
   (`scripts/phase4_profile.py`).

## What Phase 3 does

Phase 3 asks the project's main question on circuits as short as the
published one: does some gate order give the decoder less work without
losing accuracy?

1. **All orders.** Lists every gate order with the published circuit's length
   (one order shared by all X checks, one by all Z checks) and keeps the valid
   circuits. A fast rule replaces the slow simulator test.
2. **Families.** Groups the valid orders into families whose puzzles look
   alike, so only one or two orders per family need grading.
3. **Fooled by how few faults.** Searches for the smallest set of faults that
   changes the stored information without setting off any detector (an upper
   bound on the "circuit distance"). Larger is better.
4. **Grades.** Gives one or two orders of every family the two Phase 2
   scores: decoder effort and accuracy.
5. **Orders from a published tuning tool.** Builds the two gate orders that
   Proxima ([arXiv:2611.19715](https://arxiv.org/abs/2611.19715)) reports for
   these codes, one of them a layer longer, and grades them the same way.

## What Phase 2 does

Phase 2 gives every check circuit two scores, both measured by simulation.

1. **Decoder effort.** How much work the cheap decoder (belief propagation,
   "BP") has on the puzzles this circuit produces: the number of connections,
   how much of the repeating pattern is kept, how often BP solves the puzzle on
   its own, and how many passes it needs.
2. **Accuracy.** How often the stored information comes out wrong, per round
   of checks, when a trusted but slow decoder is used (BP, followed by the
   "OSD" clean-up step whenever BP gets stuck).

One simulated run gives both scores, because the trusted decoder starts with
exactly the BP that the cheap decoder would run.

The trusted decoder uses the settings of the published simulations (min-sum
BP, OSD "combination sweep" of order 7) with one change: BP is stopped after
1,000 passes instead of 10,000, to keep simulations fast.

## What Phase 1 does

1. **Codes.** Defines the bivariate bicycle codes of Bravyi et al.
   ([arXiv:2308.07915](https://arxiv.org/abs/2308.07915)) with 72, 90, 108, 144
   and 288 qubits, and computes their logical operators.
2. **Check circuits.** Builds two families of check circuit, with a realistic
   noise model in which every operation can fail:
   - the **published** depth-7 circuit from that paper;
   - a **sequential** family (all X checks, then all Z checks) that is valid
     for *any* gate order, either one order shared by all checks or a
     different order for each check.
3. **Decoding puzzles.** Turns each circuit into the matrix the decoder has to
   solve (rows = detectors, columns = distinct faults), with fault
   probabilities and logical observables.
4. **Pattern measurement.** Measures how much of the code's repeating pattern
   survives in the puzzle, and how many connections a pattern-aware decoder
   would need to store.

## What is verified

Phase 1:

- The five codes have the published numbers of logical qubits (12, 8, 8, 12, 12).
- The published circuit is a valid circuit for all five codes, in both bases.
- For the 144-qubit code with 12 rounds, the puzzle is **identical, column for
  column**, to the 936 x 8784 matrix in
  [ikerferand/QLDPC-Min-Sum-Decoder](https://github.com/ikerferand/QLDPC-Min-Sum-Decoder):
  8,784 faults, 30,672 connections, and 426 connections once the repeating
  pattern is used.

Phase 2, accuracy of the published circuit compared with the published
figures of Bravyi et al. (full table in `results/phase2_validation.md`):

| Code | Error rate | Our failures per round | Published curve | Ours / published |
|---|---|---|---|---|
| 72 qubits | 0.001 | 7.7e-5 | 9.3e-5 | 0.83 |
| 90 qubits | 0.002 | 1.54e-4 | 1.54e-4 | 1.00 |
| 108 qubits | 0.003 | 1.02e-3 | 8.6e-4 | 1.19 |
| 144 qubits | 0.003 | 3.86e-4 | 3.86e-4 | 1.00 |

- At the lowest error rate measured for each code (the table above), the
  published value lies inside our 95% interval.
- At higher error rates (0.003 to 0.007) our failure rate is 1.0 to 1.6 times
  the published curve, over 21 measured points in total.
- The break-even error rate (the paper's "pseudo-threshold") comes out at
  0.0052, 0.0054, 0.0054 and 0.0060 for the 72-, 90-, 108- and 144-qubit
  codes; the paper lists 0.0048, 0.0053, 0.0058 and 0.0065. All four are
  within 9%.
- Stopping BP at 1,000 passes instead of 10,000 costs a little accuracy at
  high error rates: on the same 12,000 runs of the 72-qubit code at 0.005,
  1,689 failures instead of 1,563 (about 7% fewer with the long limit). This
  explains part of the gap at high error rates, not all of it
  (`scripts/phase2_bp_limit_check.py`).

Phase 3:

- The fast rule for "is this gate order a valid circuit" picks exactly the
  936 orders that an earlier search found by building all 25,920 circuits in
  the simulator (72-qubit code).
- The search for small sets of faults that fool a circuit finds the values
  the paper lists for the published circuit: 6, 8 and 10 for the 72-, 108-
  and 144-qubit codes.

Phase 4:

- The plain, vector and pattern decoders give **exactly** the reference's
  answers (number of passes, solved or not, and the guess itself) on every
  test case: 60 cases of the 72-qubit code and 40 each for two gate orders of
  the 144-qubit code, at all four vector lengths.
- The pattern table rebuilds the full puzzle exactly.
- With 8-bit whole numbers BP is as good as with exact arithmetic
  (`results/phase4_quality.md`): it solves 94.6% against 95.0% of 4,000 cases
  on the 72-qubit code and 87.8% against 87.4% of 1,000 cases on the 144-qubit
  code, in the same number of passes. Even 5-bit messages are enough, as long
  as a fault's starting confidence keeps two steps per unit.

Phase 5:

- The new instruction gives the same result as plain C for every rotation of
  five grids, with 8-bit and 16-bit lanes, at all four vector lengths.
- The slide decoder and the torus decoder give **exactly** the reference's
  answers on every test case of all three puzzles at every vector length they
  fit in: 42 of 42 runs in Spike (with the ordinary and the first pattern
  decoder run again alongside).
- Every instruction the decoders execute has a price: the estimate reports
  instructions it cannot price, and there are none.

Phase 6:

- The fast copy of the whole-number decoder used for the simulations of
  Phases 6 to 8 (`das/native/minsum_native.c`, plain C for this computer)
  gives exactly the reference's guess, number of passes and count of mind
  changes on every case tried (40 of the 72-qubit code, 12 of the 144-qubit
  code, and an automated test).
- A retry that "fits" always explains the original measurements, not only
  the changed ones (automated test).
- The RISC-V retry decoder gives **exactly** the Python version's answers on
  every test case: passes of the first run, the ranked candidates, the
  number of batches, the passes of every batch, the winning retry and the
  final guess. 248 of 248 runs. QEMU: 116 runs, at 128 to 1024 bits for the
  72-qubit code and 256 to 1024 bits for the 144-qubit code, with every
  number of retries side by side from 1 to 14 (72 qubits) and 1 to 7 (144
  qubits) at 1024 bits. Spike: 66 runs with standard slides and 66 with the
  custom instruction. The test cases are 23 of the 72-qubit code (BP is
  stuck on 16) and 15 for each of two gate orders of the 144-qubit code
  (stuck on 10).
- The Python version of the hardware's rules, run on the simulated runs of
  part 1, gives part 1's numbers for BP alone exactly (the same stuck runs,
  wrong answers and passes) in all 16 experiments, so the accuracy numbers
  of the two parts can be compared run for run.
- Every instruction the logged decodes execute has a price on every
  processor; a few rare ones take the price of the nearest measured
  instruction (`das/cost.py`).
- The price of a pass estimated in part 1, before the decoder was built, is
  within 4% of the built decoder's price in all 21 cases.

Phase 7:

- PropHunt's circuits as rebuilt here give failure rates close to the ones
  stored in its repository: for the surface codes at error rate 0.003, four
  of six are within 12%. The two that are not are named in the limits. For
  the other codes mine are 0.55 to 0.90 of PropHunt's, which used a weaker
  decoder setting (30 BP passes).
- Part 2: PropHunt's own error search, run on this project's two gate
  orders, finds what Phase 3's search found: nothing smaller than 6 faults
  for the published order and sets of 5 faults for the smaller-puzzle
  order. Every circuit the searches stored is a working circuit, and each
  run's first circuit has the puzzle size of the order it starts from. A
  gate order survives being written as "who acts before whom" and packed
  into layers again, one-step changes that pass the commutation rule are
  working circuits and those that fail it are not, and the stand-in solver
  answers a small MaxSAT question correctly (automated tests).
- Part 2: the repaired order is fooled by nothing smaller than 6 faults in
  two independent searches (PropHunt's, gate faults only, 600 searches; this
  project's, all kinds of fault, 300 trials each for X and Z, with and
  without waiting errors). The waiting errors put on the check qubits only
  and on the data qubits only add up to all of them (432 + 864 = 1,296 in a
  6-round experiment).

Phase 8:

- One window over the whole experiment gives the ordinary decoder's answer,
  an adaptive window that never trusts its first try gives the big window's
  answer, and every fault is decided exactly once (automated tests).
- Part 2 decodes the runs of part 1: the two policies of part 1 that are
  decoded again give exactly the stored failure counts, BP passes and
  clean-up calls in all experiments (`results/phase8_retry_windows.md`,
  last section).
- With retries, one window over the whole experiment and BP only gives the
  hardware decoder's answer; retries run a batch at a time give the answer
  of the full retry record of Phase 6; only decisions that become final
  touch the oldest round's detectors; and a run leaves no detector
  unexplained unless some window had to give up (automated tests).
- Asking a guess to explain all six rounds of a window is the strict rule
  again, run for run (automated test).

A correction found during Phase 6. The decoder library
returns at once when a run has nothing to decode, and its pass counter then
still shows the run before. Phases 2 and 3 read that counter for every run.
`das/scoring.py` now counts such a run as 0 passes, and Phases 6 to 8 use
the corrected count. The effect on the stored Phase 2 and 3
tables, which were not produced again, was measured on 100,000 runs per
gate order (`scripts/pass_count_check.py`):

- 72-qubit code at error rate 0.001, where 4.4% of runs have nothing to
  decode: the average BP passes are about 4.5% lower than stored (3.09
  instead of 3.24 for the published order, 2.07 instead of 2.16 for the
  smaller-puzzle order). The work compared with the published order, which
  is what the conclusions use, does not change (0.63).
- 72-qubit code at 0.002 (0.2% of runs): 7.44 instead of 7.46 passes.
- At 0.003 and above, and for the larger codes, such runs practically do
  not occur (19 in 200,000 for the 72-qubit code at 0.003, none in 50,000
  for the 90-, 108- and 144-qubit codes at the error rates used), so
  nothing changes. Failure rates are not affected at any error rate.

94 automated tests cover all eight phases (3 of them need the RISC-V
simulator Spike and are skipped without it).

## Results so far

### Phase 8: small and adaptive decoding windows

![Retries on both codes, and window sizes on the 72-qubit code](results/phase6_8_retries_windows.png)

Full tables in `results/phase8_windows.md`; right panel of the figure.
72-qubit code,
published order, 30 rounds, error rate 0.003, 4,000 runs. Work is
connections x BP passes per round, with the 6-round window as 1.

| Window | Failures per round (95% interval) | Work per round | Second tries | Clean-up needed |
|---|---|---|---|---|
| always 6 rounds | 3.49e-3 (3.16e-3 to 3.85e-3) | 1.00 | | 15.6% |
| always 4 rounds | 3.67e-3 (3.34e-3 to 4.04e-3) | 0.59 | | 13.6% |
| always 3 rounds | 4.02e-3 (3.66e-3 to 4.40e-3) | 0.39 | | 12.5% |
| always 2 rounds | 6.47e-3 (6.01e-3 to 6.96e-3) | 0.21 | | 10.7% |
| 2 rounds, then 3 if BP is stuck | 3.98e-3 (3.63e-3 to 4.36e-3) | 0.30 | 10.4% | 12.3% |
| 2 rounds, then 6 if BP is stuck | 3.59e-3 (3.26e-3 to 3.95e-3) | 0.37 | 10.4% | 11.7% |
| 3 rounds, then 6 if BP is stuck | 3.40e-3 (3.07e-3 to 3.75e-3) | 0.60 | 12.4% | 14.1% |
| everything at once (not possible in real time) | 3.83e-3 (3.49e-3 to 4.21e-3) | 0.38 | | 24.8% |

- **A 2-round window alone is too small** (almost twice the failures), but
  it is enough nine times out of ten. Using the 6-round window only for the
  tenth gives the 6-round window's accuracy for 37% of its BP work.
- **A stricter rule for the second try buys nothing here.** Asking for a
  second try unless BP finished within 10 passes doubles the second tries
  (20.2%) and the failure rate does not move (3.51e-3 for work 0.49).
- **The gate order matters little here.** With the smaller-puzzle order the
  same windows cost 6 to 13% less BP work. Its failure rates are 2 to 7%
  higher for windows of 3 rounds or more, which 4,000 runs cannot tell
  apart, and 11% higher for the 2-round window.
- **"Clean-up needed" still counts in this table.** The work column is BP
  only, and every window where BP is stuck calls the slow clean-up step.
  Part 2 below removes that step.

At error rate 0.002 (same code, 4,000 runs, 60 to 125 failures per row)
the picture is the same: the 2-round window alone fails twice as often as
the 6-round window (1.06e-3 against 5.0e-4 per round), and with the 6-round
second try, needed in 4.6% of the steps, it fails as often (5.1e-4) for 29%
of the work.

On the 144-qubit code (36 rounds, error rate 0.003, 300 runs) only the
cost could be measured; with 3 to 6 failures per row the accuracy of the
windows cannot be told apart. BP is stuck in 24% of the 4-round windows, so
a second try is needed far more often than on the small code: 4 rounds with
a 12-round second try costs 54% of the work of always using 12 rounds, and
4 rounds with a 6-round second try costs 42%. The clean-up step is still
needed in a quarter to a third of all windows.

### Phase 8, part 2: the same windows, decoded by the hardware's decoder alone

Full tables in `results/phase8_retry_windows.md`. Same code and the same
4,000 runs as the table above (published order, 30 rounds, error rate
0.003). Every window is decoded with whole-number BP and, where the row
says so, retries; there is no clean-up step. Time is an estimate for a
1024-bit processor (SpacemiT A100), with a 6-round window and BP only as 1.
The last column counts runs on which a row and the first row disagree.

| Window | When BP is stuck | Failures per round (95% interval) | Time per round | Retries run in | Fails where the first row is right / right where it fails |
|---|---|---|---|---|---|
| always 6 rounds | **the clean-up step** (part 1, for comparison) | 3.49e-3 (3.16e-3 to 3.85e-3) | not possible on the chip | | |
| always 6 rounds | nothing: BP's guess is used | 1.01e-2 (9.5e-3 to 1.07e-2) | 1.00 | | 674 / 23 |
| always 6 rounds | 50 retries, 14 at a time; a retry must explain the whole window | 3.55e-3 (3.22e-3 to 3.91e-3) | 1.75 | 16.1% of windows | 137 / 130 |
| always 6 rounds | the same retries, but only if BP's guess leaves the oldest round unexplained | 2.74e-3 (2.45e-3 to 3.06e-3) | 1.08 | 1.6% | 71 / 153 |
| always 6 rounds | one batch of 14 retries, same rule | 2.97e-3 (2.68e-3 to 3.31e-3) | 1.01 | 1.9% | 87 / 143 |
| 2 rounds, then 6 if BP is stuck | nothing: BP's guess is used | 8.69e-3 (8.14e-3 to 9.26e-3) | 0.43 | | 562 / 39 |
| 2 rounds, then 6 if BP is stuck | 50 retries, 14 at a time, only if BP's guess leaves the oldest round unexplained | 2.78e-3 (2.50e-3 to 3.11e-3) | 0.46 | 1.0% | 86 / 163 |

- **The decoder the chip can run decodes a long experiment by itself.**
  With retries that must explain the whole window it fails as often as the
  windows with the clean-up step (3.55e-3 against 3.49e-3 per round), for
  1.75 times the time of BP alone.
- **A window only has to get its oldest round right.** When BP is stuck,
  its guess still explains the oldest round in nine cases out of ten
  (14.3 of 15.9% of the windows), and the oldest round is the only part
  that becomes final. Taking that guess and running retries only in the
  remaining 1.6% of the windows costs 8% more time than BP alone, and it
  fails less often than the windows with the clean-up step: 2.74e-3 against
  3.49e-3 per round, a split of 71 against 153 runs that chance does not
  explain (sign test). Accepting a window on its oldest part is how
  windowed BP-SF decides (Wang, Zhao, Li and Mueller, arXiv 2610.13879); it
  is not new here. New here is that it is measured on a whole-number vector
  decoder against the clean-up step on the same runs, with its cost.
- **With the adaptive window of part 1 on top, the whole decoder costs less
  than half a BP-only window of 6 rounds** (0.46) and still fails less often
  than the clean-up windows (2.78e-3).
- **Where the gain comes from was not separated.** The two decoders differ
  in more than the clean-up step: the trusted one uses the decoder
  library's BP, the hardware one whole-number BP with its own settings. So
  the claim is "fails less often than the trusted decoder as it is set up
  in this project", not "retries beat the clean-up step".
- **Bigger is not better for the retry table.** The table of 100 retries
  that assume up to 10 faults, which the 144-qubit code needed in Phase 6,
  is worse here than the table of 50 single faults (3.63e-3 with the
  oldest-round rule).
- **The clean-up step itself is needed ten times less often than part 1
  counted.** With the same rule (use BP's guess where it explains the
  oldest round), the trusted decoder calls the clean-up step in 1.5% of the
  windows instead of 15.6% and fails as often (3.51e-3; 10 of 4,000 runs
  differ).
- **Asking for more than the oldest round buys nothing here.** If the guess
  must also explain the next round, or the next two (the acceptance margin
  of Sodhani and Parhi), the failure rate does not move (2.66e-3 and
  2.76e-3 against 2.74e-3) and the time goes up by 7% and 17%.
- **The smaller-puzzle order** gives the same picture: 3.03e-3 against
  3.61e-3 for its own clean-up windows, at 1.05 times the time of BP alone.

At error rate 0.002 (published order, 4,000 runs, 51 to 60 failures per
row) the hardware decoder fails 4.3e-4 times per round against 5.0e-4 for
the windows with the clean-up step. The split is 12 runs against 21, which
chance can explain, so here it is as good, not better. It costs the time of
BP alone (retries run in 0.3% of the windows); with the adaptive window
4.5e-4 for 0.29 of that time.

On the 144-qubit code (36 rounds, error rate 0.003, a 12-round window, the
300 runs of part 1) too few runs fail to rank the decoders: 4 with the
clean-up step, 82 with BP alone, 8 with the table of 50 retries and 3 with
the table of 100 that Phase 6 needed for this code, both with the
oldest-round rule. What the run does show is the cost. BP is stuck in a
third of the windows (33%), its guess still explains the oldest round in
31 of those 33, and retries run in 2% of the windows. So the decoder with
the table of 100 costs 1.12 times BP alone; if a retry must explain the
whole window, the same table costs 3.4 times. With the small window first
(4 rounds, then 12) and the table of 50: 0.81.

### Phase 7: what circuits tuned for accuracy cost the decoder

Full tables in `results/phase7_prophunt.md`, which also has error rate
0.001. Error rate 0.003, PropHunt's codes and noise model, this
project's trusted decoder. Work is connections x BP passes, with the circuit
before improvement as 1.

| Code | Gate layers, before → after | Failures per round, before → after | BP stuck, before → after | Work, after |
|---|---|---|---|---|
| Surface code [[9,1,3]] | 8 → 11 | 4.00e-3 → 1.22e-3 | 0.2% → 0.2% | 1.08 |
| Surface code [[25,1,5]] | 8 → 15 | 9.10e-4 → 2.73e-4 | 1.7% → 1.8% | 1.05 |
| Surface code [[49,1,7]] | 9 → 20 | 2.77e-4 → 1.21e-4 | 5.2% → 4.9% | 1.00 |
| Surface code [[81,1,9]] | 8 → 13 | 1.88e-4 → 5.69e-5 | 12.2% → 11.0% | 0.99 |
| LP code [[39,3,3]] | 13 → 16 | 6.77e-3 → 3.89e-3 | 5.5% → 5.8% | 1.05 |
| RQT code [[60,2,6]] | 8 → 18 | 6.65e-4 → 3.21e-4 | 5.3% → 4.9% | 1.02 |
| RQT code [[54,11,4]] | 16 → 40 | 1.93e-2 → 1.13e-2 | 12.1% → 9.4% | 0.95 |
| RQT code [[108,18,4]] | 16 → 30 | 2.71e-2 → 9.94e-3 | 16.8% → 10.1% | 0.85 |

- **Better accuracy did not cost decoder work.** The improved circuits have
  0 to 13% more connections. On six codes BP needs about the same number
  of passes (between 7% fewer and 4% more). On the two codes where BP
  struggles most it needs 11% and 20% fewer passes and gets stuck clearly
  less often, so the work drops by 5% and 15% (13% and 28% at error rate
  0.001).
- **This is the opposite direction from Phase 3,** where the cheaper puzzle
  was the less accurate one. There, the circuit could not get longer;
  PropHunt's circuits are 1.2 to 2.5 times as long.
- **The longer circuit is not free on a real machine.** PropHunt's noise
  model has no errors on waiting qubits, so the extra gate layers cost
  nothing in these numbers.

### Phase 7, part 2: searching for a gate order on the 72-qubit code

Full tables in `results/phase7_search.md`. Error rate 0.003, 6 rounds, the
trusted decoder, all circuits in the common layout of Phase 3 (the gate
layers, then one step that measures and prepares every check qubit). Work is
connections x BP passes, with the published order under the same errors as
1. "Fooled by" is the smallest set of faults found that fools the circuit;
6 is the most this code allows.

| Circuit | Gate layers | Pattern kept | Connections | Fooled by | Waiting errors as likely as gate errors: work | failures per round | A tenth as likely: work | failures per round | None: work | failures per round |
|---|---|---|---|---|---|---|---|---|---|---|
| Published order | 7 | 100% | 7,776 | 6 | 1.00 | 6.32e-3 | 1.00 | 1.91e-3 | 1.00 | 1.66e-3 |
| Smaller-puzzle order (Phase 3) | 7 | 100% | 7,344 | 5 | 0.78 | 6.61e-3 | 0.82 | 1.95e-3 | 0.83 | 1.65e-3 |
| Smaller-puzzle order, repaired by the decoder-aware search (1 change) | 7 | 100% | 7,344 | 6 | 0.91 | 6.85e-3 | 0.75 | 1.65e-3 | 0.72 | 1.47e-3 |
| Smaller-puzzle order after PropHunt as published (10 iterations, 26 changes) | 9 | 94% | 7,548 | 5 | 1.62 | 2.23e-2 | 0.99 | 2.32e-3 | 0.90 | 1.56e-3 |
| Published order after PropHunt as published (4 iterations, 6 changes) | 8 | 97% | 7,776 | 6 | 1.28 | 1.20e-2 | 1.04 | 2.05e-3 | 1.00 | 1.58e-3 |

Runs per circuit: 80,000 to 120,000 with full waiting errors, 300,000 at a
tenth, 400,000 with none.

- **One change repairs the cheaper order.** The decoder-aware search found
  sets of 5 faults that fool the smaller-puzzle order, as Phase 3 had. Of 25
  changes tried, 16 passed PropHunt's test. It took "X checks: swap layers 0
  and 2; Z checks: swap layers 4 and 6", which gives X order
  `(3, 0, None, 1, 5, 2, 4)` and Z order `(1, 5, 2, 4, None, 3, 0)`. After
  it, 600 of PropHunt's error searches and 300 trials each of this project's
  own search for X and Z found nothing below 6 faults. The puzzle keeps its
  7,344 connections, the circuit its 7 gate layers and its pattern, so the
  pattern-aware vector decoder still fits. From the published order the
  search found nothing to repair and changed nothing.
- **When waiting is free, the repaired order is better than the published
  one on every count.** Without waiting errors BP needs 7.5 passes instead
  of 9.9, so the work is 0.72, and it fails 11% less often (1,757 failures
  against 1,983 in 400,000 runs each). With waiting errors a tenth as likely
  as gate errors: work 0.75, 13% fewer failures (1,484 against 1,715 in
  300,000 runs each). In both cases it also fails less often than the
  unrepaired order, at less work.
- **When waiting costs as much as a gate, the gain is gone.** With this
  project's full errors BP needs 15.2 passes, nearly as many as on the
  published order (15.8), so the work is 0.91 instead of the unrepaired
  order's 0.78. It fails 8% more often than the published order (2,450
  failures against 2,261 in 120,000 runs each) and no less often than the
  unrepaired one (2,365).
- **The reason is where its check qubits rest.** In the published and the
  smaller-puzzle order every check rests before its first gate or after its
  last one; in the repaired order the rest is between the gates, and a check
  qubit that picks up an error there passes it on to several data qubits.
  Waiting errors on the check qubits only raise the repaired order's
  failures by half (from 527 to 795 per 120,000 runs) and the published
  order's by a tenth (595 to 648). With waiting errors on the data qubits
  only, the repaired order still fails 21% less often than the published
  one (1,673 against 2,131). All three repairs that reach 6 move a rest
  inwards, and none of the eight other changes, which keep the rests at the
  ends, reaches 6. The further in the rest, the more passes BP needs with
  full waiting errors: 14.4 one layer in, 15.3 two layers in, against 13.1
  to 13.7 for the orders that rest at the ends.
- **PropHunt's test alone is not enough.** Eleven changes tied in the
  search's first step: each removed all the fooling sets it was shown, with
  the same puzzle size and layer count. Scored afterwards, three of them are
  true repairs (fooled by 6), two leave the order at 5, one drops it to 4
  and five to 3, and those five fail 1.4 to 2 times as often as the
  published order with full waiting errors (2 to 4 times as often with
  none). The test only looks at the fooling sets it is given, so each
  change has to be followed by a fresh search, which the search loop does.
  Among the three true repairs the one taken has the lowest failure rate
  without waiting errors (1.40e-3 per round against 1.80e-3 and 1.87e-3).
- **PropHunt as published did not help on this code, at the strength it was
  run with.** From the smaller-puzzle order it made 26 changes to single
  checks in 10 iterations and still met a set of 5 faults in the last one.
  Its circuit has 9 gate layers and keeps 94% of the pattern, which rules
  out the pattern-aware decoder. Under its own assumption (no waiting
  errors) it fails about as often as the order it started from (1,875
  failures against 1,976 in 400,000 runs, inside each other's intervals).
  With full waiting errors the two extra layers cost it dearly: 3.5 times
  the failures and twice the BP passes. From the published order, 6 changes
  in 4 iterations: one more layer, 97% of the pattern, no measurable gain
  without waiting errors (1,893 against 1,983) and 1.9 times the failures
  with them.
- **What this adds to Phase 3.** Among the gate orders whose checks rest at
  the ends, the smaller puzzle always came with a circuit that is easier to
  fool. Letting the rest move inwards gives a circuit with the smaller
  puzzle that is as hard to fool as the published one. Its price is not in
  the puzzle but in the waiting, so whether it is the better circuit depends
  on the machine: on how likely a waiting qubit is to pick up an error
  compared with a gate.

### Phase 6: retries when BP is stuck

**Part 1: do retries work?** Full tables in `results/phase6_retries.md`;
left and middle panels of the figure under Phase 8. Share of runs with a
wrong answer at error rate 0.003. Each run is one memory
experiment of d rounds; 24,000 runs per column for the 72-qubit code, 6,000
for the 144-qubit code. BP is the whole-number decoder of Phase 4 with 100
passes; a retry gets 60.

| Decoder | 72 qubits, published order | 72 qubits, smaller puzzle | 144 qubits, published order | 144 qubits, smaller puzzle |
|---|---|---|---|---|
| BP alone | 5.58% | 5.28% | 11.70% | 13.57% |
| BP alone, 1,000 passes | 3.00% | 3.22% | 4.13% | 5.85% |
| BP + 1 retry | 3.42% | 3.20% | 6.45% | 6.87% |
| BP + 3 retries | 2.55% | 2.49% | 4.27% | 4.45% |
| BP + 7 retries | 2.16% | 2.18% | 2.93% | 3.18% |
| BP + 10 retries | 2.00% | 1.98% | 2.57% | 2.77% |
| BP + 14 retries | 1.88% | 1.89% | 2.30% | 2.38% |
| BP + 20 retries | 1.82% | 1.84% | 1.97% | 2.05% |
| BP + 50 retries | 1.68% | 1.78% | 1.27% | 1.47% |
| BP + 100 retries, 1 to 10 assumed faults | 2.17% | 2.23% | 0.35% | 0.50% |
| trusted decoder (BP, then OSD) | 1.79% | 1.83% | 0.30% | 0.30% |

Rows "BP + N retries" assume one fault per retry: the N faults that changed
their mind most often, one each.

- **On the small code, 14 to 20 one-fault retries are as good as the
  clean-up step.** The trusted decoder's 95% interval is 1.63% to 1.96%.
- **On the large code, one assumed fault is not enough.** 50 one-fault
  retries still leave four times the trusted decoder's wrong answers. With
  retries that assume up to 10 faults at once, 100 of them come level
  (0.35%, interval 0.23% to 0.53%, against 0.30%).
- **The same wide retries hurt on the small code** (2.17% against 1.68%):
  a retry that assumes many faults and finishes quickly is often wrong
  there. Choosing among the retries that fit by how likely their assumption
  was, instead of taking the first, gives 1.50% with 50 one-fault retries
  (interval 1.36% to 1.67%), a little better than the trusted decoder on
  the same runs.
- **Retries are cheap in BP passes.** On the 72-qubit code a winning retry
  finishes after about 20 passes when 10 run side by side, compared with
  the 100 passes BP has already spent being stuck.
- **Gate order.** On the 72-qubit code the smaller-puzzle order of Phase 3
  gets BP stuck less often (4.5% of runs against 5.0%), so it needs retries
  about 9% less often, and with retries it is as accurate as the published
  order. On the 144-qubit code it is the other way round: BP is stuck in
  13.6% of runs against 11.7%.

Other error rates:

- **Lower error rate, small code: 3 retries are enough.** 72-qubit code at
  0.001 (80,000 runs per order): 0.18% wrong with BP alone, 0.04% with 3
  retries, 0.04% with the trusted decoder. Retries are needed in 0.15% of
  runs.
- **Higher error rate, large code: 100 retries are not enough.** 144-qubit
  code at 0.004 (3,000 runs per order): BP is stuck in 35% of runs, and 100
  retries with up to 10 assumed faults leave 4.4% wrong against 2.6% for
  the trusted decoder (5.0% against 2.8% with the smaller-puzzle order).

How many retries fit in one register group, and at what price. This is the
estimate made from the Phase 5 prices **before** the decoder was built; the
built decoder's own numbers are in part 2 below, and its price of a pass
is within 4% of this estimate:

| Code | Vector length | Register group | Retries side by side | Price of a pass | Wrong answers | Extra decoding time |
|---|---|---|---|---|---|---|
| 72 qubits | 256 bits | 2 | 1 | 1.00 | 3.42% | +13% |
| | 256 bits | 4 | 3 | 1.73 to 1.92 | 2.55% | +17 to +19% |
| | 1024 bits | 1 | 3 | 1.00 | 2.55% | +10% |
| | 1024 bits | 2 | 7 | 1.68 | 2.16% | +13% |
| | 1024 bits | 4 | 14 | 3.07 | 1.88% | +18% |
| 144 qubits | 256 bits | 4 | 1 | 1.00 | 6.45% | +15% |
| | 1024 bits | 2 | 3 | 1.68 | 4.27% | +21% |
| | 1024 bits | 4 | 7 | 3.08 | 2.93% | +33% |

Published order, error rate 0.003, slide decoder. "Price of a pass" is the
estimated time of one pass over all the side-by-side copies, with the
ordinary decoder's pass as 1; a larger register group holds more copies but
every instruction on it costs more. "Extra decoding time" is the average
over all runs, since retries are only needed when BP is stuck.

- **On the small code the lanes are there.** A 1024-bit processor could run
  14 retries in one register group and come within the trusted decoder's
  interval (1.88% against 1.79%) for about 18% more decoding time on
  average.
- **On the large code they are not.** One register group holds 7 retries at
  most, which leaves about ten times the trusted decoder's wrong answers.
  The 100 retries it needs would have to take turns or use several cores.

**Part 2: the retry decoder on RISC-V.** Full tables in
`results/phase6_riscv.md`.

**It gives the right answers.** 248 runs in two simulators (QEMU and Spike),
at vector lengths of 128 to 1024 bits, with 1 to 14 retries side by side,
for three puzzles: every test case agrees with the Python version in every
reported number. No run has a wrong answer.

**One pass serves 1 retry or 14 for the same number of instructions.**

| Code | Retries side by side | Instructions per pass, standard slides | Instructions per pass, custom instruction |
|---|---|---|---|
| 72 qubits | 1 | 20,849 | 17,122 |
| | 3 | 20,876 | 17,149 |
| | 7 | 20,832 | 17,184 |
| | 14 | 20,935 | 17,282 |
| 144 qubits | 1 | 41,069 | 33,640 |
| | 3 | 40,915 | 33,667 |
| | 7 | 41,026 | 33,779 |

1024-bit vectors, published gate order. The first run, with its change
counters, needs 4% fewer instructions per pass than the Phase 5 decoder
without them.

**In estimated time the gain is smaller, because wide register groups cost
more per instruction.**

| Code | Processor | Register group | Retries side by side | Time of a pass (one retry = 1) | Retry passes per unit of time |
|---|---|---|---|---|---|
| 72 qubits | SpacemiT X60 (256 bits) | 4 | 3 | 1.76 | 1.71 |
| | Tenstorrent Ascalon X (256 bits) | 4 | 3 | 1.96 | 1.53 |
| | SpacemiT A100 (1024 bits) | 1 | 3 | 1.00 | 3.00 |
| | SpacemiT A100 (1024 bits) | 2 | 7 | 1.70 | 4.11 |
| | SpacemiT A100 (1024 bits) | 4 | 14 | 3.15 | 4.45 |
| 144 qubits | SpacemiT A100 (1024 bits) | 2 | 3 | 1.70 | 1.76 |
| | SpacemiT A100 (1024 bits) | 4 | 7 | 3.15 | 2.22 |

Standard slides. On 256-bit processors the 144-qubit code has room for one
retry only. The estimate made in part 1, before the decoder existed, is
within 4% of these prices for every row.

**Wrong answers against decode time**, error rate 0.003, published gate
order. Time is the estimate for the whole decode (first run, ranking and
retries), with BP alone on the Phase 5 decoder as 1. "Worst case" is a run
in which nothing fits, against BP alone's worst case of 100 passes.

| Code | Processor | Decoder | Wrong answers | Average time | Worst case |
|---|---|---|---|---|---|
| 72 qubits | any | BP alone | 5.58% | 1.00 | 1.0 |
| | SpacemiT X60 (256 bits) | one batch of 3 retries | 2.55% | 1.21 | 2.1 |
| | SpacemiT X60 (256 bits) | table of 50, 3 at a time | 1.65% | 1.74 | 18.6 |
| | SpacemiT A100 (1024 bits) | one batch of 14 retries | 1.88% | 1.20 | 2.9 |
| | SpacemiT A100 (1024 bits) | table of 50, 14 at a time | 1.61% | 1.33 | 8.4 |
| | | trusted decoder (BP, then OSD; not in hardware) | 1.79% | | |
| 144 qubits | any | BP alone | 11.70% | 1.00 | 1.0 |
| | SpacemiT A100 (1024 bits) | one batch of 7 retries | 2.93% | 1.35 | 2.9 |
| | SpacemiT A100 (1024 bits) | table of 50, 7 at a time | 1.25% | 2.00 | 15.8 |
| | SpacemiT A100 (1024 bits) | table of 100 (1 to 10 faults), 7 at a time | 0.45% | 1.83 | 28.8 |
| | | trusted decoder (BP, then OSD; not in hardware) | 0.30% | | |

- **Small code: one batch is enough.** On a 1024-bit processor, 14 retries
  in one batch come inside the trusted decoder's interval (1.88% against
  1.79%, interval 1.63% to 1.96%) for 20% more decode time on average, and a
  run can never take more than 2.9 times BP alone's worst case. The whole
  table of 50 gives 1.61% for 33% more time on average.
- **Large code: the table of 100 comes close, at a price.** Seven at a time
  on a 1024-bit processor it leaves 0.45% wrong (interval 0.31% to 0.65%)
  against 0.30% (0.19% to 0.47%) for the trusted decoder, for 1.8 times BP
  alone's average decode time. The worst case is 29 times.
- **Higher error rate, large code: not enough.** At 0.004 the same table
  leaves 4.97% wrong against 2.57%, for 4.7 times the average time.
- **Lower error rate, small code: almost free.** At 0.001 one batch of 3
  retries gives 0.04% wrong, the same as the trusted decoder, for 3 to 6%
  more decode time on average.
- **The stages that happen once are small.** Ranking the candidates, copying
  the detectors, setting up a batch and writing out the winner together cost
  the time of one to two passes, in a decode that has already spent 100.
- **Memory.** Tables: 4 to 9 kB. Working memory grows with the retries side
  by side, because each has its own messages: 15 kB for one retry of the
  72-qubit code and 177 kB for 14; 58 kB for one retry of the 144-qubit code
  and 353 kB for 7.

**Gate order, with retries** (144-qubit code). The smaller-puzzle order of
Phase 3 keeps its time advantage when retries are added: an average decode
takes 0.85 to 0.96 of the published order's estimated time, depending on the
rule and the processor (0.85 to 0.88 for BP alone). With the table of 100
retries its wrong answers are level with the published order's in these
runs: 0.43% against 0.45% at error rate 0.003, 4.77% against 4.97% at 0.004.
That does not overturn Phase 3, which measured with many more runs that this
order fails about 30% more often with the trusted decoder: 6,000 and 3,000
runs per order are too few to show or rule out a difference of that size.

### Phase 5: time estimate and the new instruction

144-qubit code, published gate order. Estimated cycles for one BP pass, in
thousands; in brackets, compared with the ordinary vector decoder on the same
processor (`results/phase5.md` has the other puzzles, the split by kind of
instruction, and the instruction's specification).

| Decoder | SpacemiT X60 (256 bits) | SpacemiT X100 (256 bits) | Tenstorrent Ascalon X (256 bits) | SpacemiT A100 (1024 bits) | Tables (bytes) |
|---|---|---|---|---|---|
| ordinary vector (memory lookups) | 192 (1.00x) | 181 (1.00x) | 59 (1.00x) | 120 (1.00x) | 170,928 |
| pattern-aware, general permute | 291 (1.51x) | 189 (1.04x) | 59 (0.99x) | 210 (1.74x) | 5,403 |
| pattern-aware, standard slides | 133 (0.69x) | 117 (0.64x) | 64 (1.09x) | 74 (0.62x) | 2,797 |
| pattern-aware, new instruction priced as two slides | 123 (0.64x) | 108 (0.60x) | 56 (0.95x) | 64 (0.53x) | 2,743 |
| pattern-aware, new instruction priced as one slide | 113 (0.58x) | 98 (0.54x) | 43 (0.73x) | 54 (0.45x) | 2,743 |

![Estimated cycles per pass on four processors](results/phase5_time_estimate.png)

What this shows:

- **Instruction counts were misleading.** The general permute (`vrgather`)
  is one instruction, but on a large register group it takes 64 to 256 cycles
  on three of these processors. With it, the pattern-aware decoder of Phase 4
  is slower than the ordinary vector decoder on two processors and level on
  the other two.
- **The code's structure pays off once the re-ordering is cheap.** The
  re-ordering is never an arbitrary permutation, only a rotation of a grid,
  and slides do that in 8 to 17 cycles each on the same three processors.
  The slide decoder takes 31 to 38% less time than the ordinary vector
  decoder there.
- **The new instruction adds a smaller, further gain.** Compared with the
  slide decoder it saves 8 to 13% of the time if it costs as much as two
  slides, and 16 to 33% if it costs as much as one. It also removes the last
  per-shift tables.
- **On the fastest processor the picture is different.** The Ascalon X does
  memory lookups and general permutes quickly, so all versions are within
  about 10% of each other unless the new instruction is as cheap as one
  slide.
- **Small codes gain less from long vectors.** On the 72-qubit code (36
  lanes) the slide and new-instruction decoders lead by a similar margin at
  256 bits (0.57x to 0.77x on the two SpacemiT processors), but at 1024 bits
  the ordinary vector decoder is about as fast as they are (0.88x to 1.20x):
  36 lanes cannot fill such long vectors.
- **The gate-order trade-off is unchanged.** The smaller-puzzle order of
  Phase 3 saves 5 to 6% of the estimated time per pass in the pattern-aware
  decoders and 10 to 11% in the ordinary one, and still fails about 30% more
  often.

These are estimates from per-instruction measurements, not runs on hardware.
See the limits below.

### Phase 4: the decoder on a RISC-V vector processor

144-qubit code, published gate order, 12 rounds: 936 detectors, 8,784 faults,
30,672 connections. All numbers per BP pass (`results/phase4.md` has the
72-qubit code and the split into the two halves of a pass).

| Decoder | Vector length (bits) | Instructions per pass | Fewer than plain | Memory lookups per pass | Connection tables (bytes) |
|---|---|---|---|---|---|
| plain | none | 1,883,977 | | | 65,092 |
| vector | 128 | 117,890 | 16x | 85,464 | 170,928 |
| vector | 256 | 59,716 | 32x | 85,464 | 170,928 |
| vector | 512 | 29,900 | 63x | 85,464 | 170,928 |
| vector | 1024 | 15,692 | 120x | 85,464 | 170,928 |
| pattern | 128 | cannot run: 72 lanes do not fit | | | |
| pattern | 256 | 39,217 | 48x | 0 | 5,403 |
| pattern | 512 | 33,162 | 57x | 0 | 5,403 |
| pattern | 1024 | 33,162 | 57x | 0 | 5,403 |

![Instructions per pass against vector length](results/phase4_vector_length.png)

What this shows:

- **Vector instructions pay off.** 16 to 120 times fewer instructions than
  plain C, and the ordinary vector decoder halves its count every time the
  vector length doubles.
- **The pattern-aware decoder needs no memory lookups and 30 times smaller
  tables.** At 256 bits it also runs a third fewer instructions than the
  ordinary vector decoder. It does not get cheaper with longer vectors: one
  instruction already handles one whole edge class (72 lanes), and it needs at
  least 256-bit vectors for this code.
- **Counted as work, the two vector decoders are close.** Weighting every
  vector instruction by the registers its data fills, the pattern decoder
  does 53,000 "register operations" per pass at 256 bits and the ordinary one
  46,000 (`results/phase4_profile.md`). The 72 lanes of this code fill
  power-of-two registers badly.
- **Where the work goes.** In both vector decoders about 60% of the register
  operations are arithmetic on the connections, 26 to 34% are loads and
  stores, and 8 to 12% are the memory lookups (ordinary) or the lane
  re-ordering (pattern). The last kind is the one that is slow on real
  processors, and the one a custom instruction could replace (Phase 5).
- **The gate order's saving carries over.** The smaller-puzzle order of
  Phase 3 (5.6% fewer connections) costs 5 to 7% fewer instructions per pass
  in every decoder, and 9 to 11% fewer for a whole decode, because BP also
  needs fewer passes.

These are counts of instructions in a simulator, not time on a chip. Phase 5
turns them into an estimate of time.

### Phase 3: every same-length gate order, graded

The 936 valid orders fall into 11 families of look-alike puzzles on the
72-qubit code and 15 on the 144-qubit code. 864 orders give the standard
puzzle size; 72 give a puzzle with 5.6% fewer connections. "Fooled by" is the
smallest number of faults found that changes the stored information without
any detector noticing (larger is better). "Work" is connections x average BP
passes, with the published order as 1. Full tables: `results/phase3.md`.

| 144-qubit code, 12 rounds | Fooled by | Connections | Work | Failures per round at 0.004 (95% interval) | Failures per round at 0.003 |
|---|---|---|---|---|---|
| Published order | 10 | 30,672 | 1.00 | 3.79e-3 (3.38e-3 to 4.24e-3) | 4.28e-4 (3.58e-4 to 5.12e-4) |
| Best smaller-puzzle order (X: -051423, Z: 051423-) | 9 | 28,944 | 0.89 | 4.87e-3 (4.35e-3 to 5.45e-3) | 5.66e-4 (4.66e-4 to 6.88e-4) |
| Other smaller-puzzle families | 6 to 8 | 28,944 | | not graded | |
| Other standard-size families | 8 to 9 | 30,672 | | not graded | |

| 72-qubit code, 6 rounds | Orders | Fooled by | Work at 0.003 | Failures per round at 0.003 | Work at 0.001 | Failures per round at 0.001 |
|---|---|---|---|---|---|---|
| Standard-size families (published order: 5.64e-3 and 8.8e-5) | 864 | 6 | 0.98 to 1.01 | 5.5e-3 to 6.2e-3 | 1.00 | 8.8e-5 (7.3e-5 to 1.07e-4) |
| Best two smaller-puzzle families | 36 | 5 | 0.75 to 0.77 | 6.1e-3 to 6.9e-3 | 0.63 | 7.7e-5 and 8.5e-5 (6.3e-5 to 1.03e-4) |
| Other smaller-puzzle families | 36 | 3 to 4 | 0.76 to 0.80 | 8.1e-3 to 1.2e-2 | not graded | |

![Decoder work against accuracy for every family](results/phase3_tradeoff.png)

What this shows:

- **Small code: almost free.** On the 72-qubit code the two best
  smaller-puzzle families cut the decoder's work by about a quarter at error
  rate 0.003 and fail about 15% more often (four orders graded: 9 to 22%
  more than the published order, with about 800 failures each). At 0.001 the
  work is cut by 37% and no accuracy difference shows (about 200 failures
  each, so a difference under 25% would not show).
- **Large code: a real trade-off.** On the 144-qubit code the best
  smaller-puzzle order saves 11% of the decoder's work and fails 28% more
  often at error rate 0.004; at 0.003 it saves 17% and fails 32% more often
  (there the two intervals overlap a little). All other smaller-puzzle orders
  are fooled by only 6 to 8 faults there and were not graded further.
- **Every smaller-puzzle order is easier to fool** than the published one:
  5 faults or fewer against 6 on the 72-qubit code, 9 or fewer against 10 on
  the 144-qubit code.
- **The published order is special.** Its family is the only one on the
  144-qubit code that needs 10 faults to be fooled. Other orders with the
  same puzzle size and the same decoder work need only 8 or 9.

Gate orders from a published tuning tool (Proxima,
[arXiv:2611.19715](https://arxiv.org/abs/2611.19715)), graded in one common
layout so that a longer circuit can be compared (error rate 0.004 for the two
larger codes, 0.003 for the 72-qubit code):

| Circuit | 72-qubit code: fooled by / failures per round | 108-qubit code | 144-qubit code |
|---|---|---|---|
| IBM order, 7 layers | 6 / 6.6e-3 | 8 / 7.9e-3 | 11 (X experiment only) / 4.6e-3 |
| Proxima order, 7 layers | 6 / 6.9e-3 | 9 / 7.2e-3 | 11 (X only) / 5.2e-3 |
| Proxima order, 8 layers | 6 / 1.5e-2 | 10 / 2.9e-2 | 10 (X only) / 2.8e-2 |

- Proxima's 7-layer order behaves like IBM's: same puzzle size, same BP
  passes, failure rates within the measuring noise. (For the 144-qubit code
  only the X experiment was searched here; the full search of the IBM order
  found 10, in the Z experiment.)
- Proxima's 8-layer order gives the smaller puzzle too, but BP needs 30 to
  40% more passes on it and it fails 2 to 6 times more often at these error
  rates. Its paper reports fewer failures than IBM's order; that was not
  reproduced here. The gap narrows towards lower error rates (72-qubit
  code: 2.2 times at 0.003, 1.2 times at 0.001; 108-qubit code: 3.6 times at
  0.004, 3.1 times at 0.003), so the paper's result may hold at error rates
  lower than this machine can simulate. The noise model and decoder may also
  differ from the paper's. The comparison is unresolved.

### Phase 2: scores

144-qubit code, 12 rounds, every operation failing with probability 0.003
(both codes and all columns in `results/phase2.md`):

| Check circuit | Steps per round | Connections | Connections to store | BP solves it alone | Average BP passes | Failures per round (95% interval) |
|---|---|---|---|---|---|---|
| Published | 8 | 30,672 | 426 | 87% | 36 | 3.2e-4 (2.0e-4 to 5.3e-4) |
| Same length, other order A | 8 | 30,672 | 426 | 87% | 36 | 4.3e-4 (2.8e-4 to 6.6e-4) |
| X checks then Z checks, same order for all checks | 15 | 35,856 | 498 | 35% | 84 | 2.1e-2 (1.6e-2 to 2.6e-2) |
| X checks then Z checks, random order per check | 19 | 30,564 | 30,564 | 11% | 95 | 9.9e-2 (8.3e-2 to 1.2e-1) |

What this shows:

- **The scores separate circuits clearly.** The two longer circuits fail about
  60 and 300 times more often than the published one, and BP rarely finishes
  on them. Qubits wait longer in those circuits, and waiting causes errors.
- **The same-length orders are a tie.** Order A and the published order have
  the same puzzle size and the same BP effort, and their accuracy intervals
  overlap (31 and 41 failures in 16,000 runs each). On the 72-qubit code, with
  about 600 failures per circuit, the published order and two other orders
  give 5.9e-3, 6.3e-3 and 5.8e-3 failures per round.
- **Consequence for the project.** The "X checks then Z checks" family, where
  the pilot saw the number of connections change with the gate order, is not a
  useful place to look: it loses far too much accuracy. A useful saving has to
  be found among circuits as short as the published one, and the section above
  shows that such circuits exist.

### Phase 2 side result: which BP to build in hardware

Share of runs BP solves alone within 100 passes, published circuit, p = 0.003
(`results/phase2_bp_flavours.md`):

| Damping factor | 72-qubit code | 144-qubit code |
|---|---|---|
| fixed 0.625 | 66% | 19% |
| fixed 0.75 | 85% | 55% |
| fixed 0.875 | 93% | 79% |
| fixed 1.0 (no damping) | 95% | 88% |
| growing: 1/2, 3/4, 7/8, ... | 95% | 88% |

The common choice of 0.75 is a poor fit for these puzzles. No damping, or the
growing factor (which hardware can do with shifts), is clearly better. This
matters for the RISC-V decoder in Phase 4.

### Phase 1: puzzle sizes

144-qubit code, 12 rounds (full table for all codes in `results/phase1.md`):

| Check circuit | Steps per round | Faults | Connections | Pattern kept | Connections to store |
|---|---|---|---|---|---|
| Published | 8 | 8,784 | 30,672 | 100% | 426 |
| Sequential, same order for all checks | 15 | 8,784 | 35,856 | 100% | 498 |
| Sequential, random order per check | 19 | 8,784 | about 30,600 | 35-38% | about 30,600 |

- The number of distinct faults is the same for every circuit tried, but the
  number of connections changes with the gate order.
- When every check uses the same order, the whole puzzle is 72 shifted copies
  of a small piece. When each check uses its own order, most of that pattern is
  gone and a decoder must store about 70 times more.

## Install and run

```bash
pip install -r requirements.txt
```

```bash
python -m pytest -q
```

Phase 1 table (a few seconds):

```bash
python scripts/phase1_report.py
```

Phase 2 accuracy check against the published figures (about 45 minutes on 4
cores; `--quick` for a one-minute version):

```bash
python scripts/phase2_validate.py
```

Phase 2 scores for several circuits (about 15 minutes on 4 cores):

```bash
python scripts/phase2_score.py
```

Phase 2 side checks: the flavour of BP (about 3 minutes) and the effect of
stopping BP early (about 10 minutes):

```bash
python scripts/phase2_bp_flavours.py
```

```bash
python scripts/phase2_bp_limit_check.py
```

The Phase 2 and Phase 3 scripts need the `ldpc` package. If `pip install ldpc`
fails while building `sinter` (seen on Python 3.13), use Python 3.11 or 3.12.
Phase 1 works without it.

Phase 3. The families (about 6 minutes on 4 cores):

```bash
python scripts/phase3_orders.py
```

Grading: how few faults fool each family, then decoder effort and accuracy,
then the report and the figure. Each step stores its results, so they can be
run in any order and repeated with other error rates or families. The runs
behind `results/phase3.md` took about 3 hours on 4 cores in total.

```bash
python scripts/phase3_study.py distance bb72 --members 2
```

```bash
python scripts/phase3_study.py accuracy bb72 --p 0.003 --failures 400 --members 2
```

```bash
python scripts/phase3_tools.py accuracy bb72 --p 0.003
```

```bash
python scripts/phase3_study.py report
```

```bash
python scripts/phase3_plot.py bb72:0.003 bb144:0.004
```

Phase 4 needs a few more programs: clang with the RISC-V target, the RISC-V
C library, and the simulator QEMU. On Ubuntu 24.04:

```bash
sudo apt install clang gcc-riscv64-linux-gnu libc6-dev-riscv64-cross qemu-user
```

Counting instructions also needs the simulator
[Spike](https://github.com/riscv-software-src/riscv-isa-sim) and its small
kernel [pk](https://github.com/riscv-software-src/riscv-pk), both built from
source (Spike: `git submodule update --init`, then `../configure && make`,
which needs `device-tree-compiler`, `libboost-regex-dev` and
`libboost-system-dev`; pk: `../configure --host=riscv64-linux-gnu && make`).
Without them the script still builds and checks the decoders in QEMU.

Build the decoders, check them at four vector lengths, count
instructions (about 10 minutes):

```bash
python scripts/phase4_run.py --spike path/to/spike --pk path/to/pk
```

Where the instructions go (about 4 minutes), the whole-number decoder
against the exact one (about 30 minutes), and the figure:

```bash
python scripts/phase4_profile.py --spike path/to/spike --pk path/to/pk
```

```bash
python scripts/phase4_quality.py
```

```bash
python scripts/phase4_plot.py
```

Phase 5 also needs `g++` and Spike's headers, which `make install` puts next
to Spike (give Spike a `--prefix` when configuring it). The script builds the
simulator add-on for the new instruction, tests the instruction, checks the
four vector decoders, and writes the time estimate (about 6 minutes after
Phase 4 has built the decoders; without `--no-build` it builds them itself):

```bash
python scripts/phase5_run.py --no-build --spike path/to/prefix/bin/spike --pk path/to/pk
```

```bash
python scripts/phase5_plot.py
```

The Phase 5 tests that use Spike look for it in the environment variables
`SPIKE` and `PK`, and are skipped without them.

The processor timings in `data/rvv_timings.json` are a small extract of
[rvv-bench-results](https://github.com/camel-cdr/rvv-bench-results) by
camel-cdr and contributors (its README states the MIT licence). To rebuild
the extract from a clone of that repository:

```bash
python scripts/phase5_timings.py --clone path/to/rvv-bench-results
```

The simulations of Phases 6 to 8 need only Python, `ldpc` and a C compiler
(`cc`) for the fast copy of the whole-number decoder; without a compiler the
Python decoder is used and the runs take several times longer. Each `run`
adds to the stored results and `report` writes the tables. The runs behind
the results took about an hour and a half on 4 cores in total. The runs are
random, so repeating them gives numbers that agree within the intervals,
not the same digits.

Phase 6, part 1: retries in simulation (the 72-qubit run takes about 6
minutes, the 144-qubit run about 15):

```bash
python scripts/phase6_retries.py run --code bb72 --p 0.003 --shots 12000
```

```bash
python scripts/phase6_retries.py run --code bb144 --p 0.003 --shots 3000
```

```bash
python scripts/phase6_retries.py report
```

Phase 6, part 2: the retry decoder on RISC-V. It needs the programs of
Phases 4 and 5. First the rules in Python on the same simulated runs as part
1 (about 6 minutes for the 72-qubit code, about 25 for the 144-qubit code;
the chunk sizes are the ones part 1's stored runs used, so the runs are the
same ones):

```bash
python scripts/phase6_simulate.py run --code bb72 --p 0.003 --shots 12000
```

```bash
python scripts/phase6_simulate.py run --code bb72 --p 0.001 --shots 40000 --chunk 500
```

```bash
python scripts/phase6_simulate.py run --code bb144 --p 0.003 --shots 3000 --chunk 50
```

```bash
python scripts/phase6_simulate.py run --code bb144 --p 0.004 --shots 1500 --chunk 50
```

Then build the decoder for three puzzles, check it in QEMU and Spike, count
and price its instructions, and write `results/phase6_riscv.md` (about 50
minutes on 4 cores; `--only bb72` takes about 15):

```bash
python scripts/phase6_run.py run --spike path/to/prefix/bin/spike --pk path/to/pk
```

One puzzle with its test cases and the reference answers for the retry
decoder, and the test program by hand:

```bash
python scripts/phase6_export.py retry_data.h --code bb72 --p 0.003
```

```bash
clang --target=riscv64-linux-gnu -march=rv64gcv -O2 -static -I riscv -I . riscv/bench_retry.c riscv/minsum_retry.c riscv/minsum_retry_torus.c riscv/retry_marks.c -o bench_retry
```

```bash
qemu-riscv64 -cpu rv64,v=true,vlen=1024 ./bench_retry slide mixed 4 14
```

The arguments are the version (`slide` or `torus`), the rule (`single`,
`one` or `mixed`), the register group (1, 2 or 4) and the number of retries
side by side (0 = as many as fit).

**On a real RISC-V board** with the vector extension (not done here), the
same program measures time instead of instructions. `riscv/board_timing.sh`
has the steps; `scripts/phase6_board.py` puts what it prints next to the
estimate:

```bash
sh riscv/board_timing.sh ./bench_retry > measured.txt
```

```bash
python scripts/phase6_board.py measured.txt --puzzle bb72 --chip spacemit_x60 --ghz 1.6
```

Phase 7: PropHunt's circuits. `data/prophunt_schedules.json` already holds the first
and the last saved circuit of each of its eight codes, taken from
[PropHunt](https://github.com/jviszlai/PropHunt) (MIT licence, Copyright (c)
2025 Joshua Viszlai). The first command rebuilds that file from a clone and
is only needed to repeat the extraction; it reads PropHunt's saved files as
data and runs none of its code. Scoring both error rates takes about 20
minutes:

```bash
python scripts/phase7_prophunt.py extract --repo path/to/PropHunt
```

```bash
python scripts/phase7_prophunt.py run --p 0.003
```

```bash
python scripts/phase7_prophunt.py run --p 0.001 --shots 100000
```

```bash
python scripts/phase7_prophunt.py report
```

Phase 7, part 2: the searches on the 72-qubit code. The two search commands
run PropHunt's own code, so they need a clone of it and a few extra
packages; `judge` needs them too, `grade` and `report` do not. The searches
are random, so a repeat finds a different circuit. On four cores an
iteration takes 4 to 6 minutes:

```bash
git clone https://github.com/jviszlai/PropHunt
```

```bash
pip install z3-solver galois networkx parse python-sat cirq-core qldpc
```

```bash
PROPHUNT_DIR=PropHunt python scripts/phase7_search.py prophunt --start "smaller puzzle"
```

```bash
PROPHUNT_DIR=PropHunt python scripts/phase7_search.py symmetric --start "smaller puzzle"
```

```bash
PROPHUNT_DIR=PropHunt python scripts/phase7_search.py judge
```

```bash
python scripts/phase7_search.py grade --p 0.003
```

The same scores with waiting errors a tenth as likely as gate errors, with
none, and on the check qubits or the data qubits only; then every repair
the decoder-aware search could not tell apart, with and without waiting
errors:

```bash
python scripts/phase7_search.py grade --waiting 0.1 --trials 0
```

```bash
python scripts/phase7_search.py grade --gates-only
```

```bash
python scripts/phase7_search.py grade --waiting-on checks --trials 0
```

```bash
python scripts/phase7_search.py grade --waiting-on data --trials 0
```

```bash
python scripts/phase7_search.py candidates
```

```bash
python scripts/phase7_search.py candidates --gates-only
```

Phase 8: decoding windows (about 15 minutes for the first command, 15 for
the second), and the figure for Phases 6 and 8:

```bash
python scripts/phase8_windows.py run --code bb72 --p 0.003 --shots 2000
```

```bash
python scripts/phase8_windows.py run --code bb144 --p 0.003 --rounds 36 --shots 150 --orders published
```

```bash
python scripts/phase8_windows.py report
```

Phase 8, part 2: the same runs decoded by the hardware's decoder alone
(about 10 minutes per experiment on four cores; it needs part 1's results
to compare with):

```bash
python scripts/phase8_retry_windows.py run --code bb72 --p 0.003 --workers 4
```

```bash
python scripts/phase8_retry_windows.py report
```

```bash
python scripts/phase6_8_plot.py
```

One puzzle for the C decoders, with any gate order (`-` = the checks rest):

```bash
python scripts/phase4_export.py puzzle_data.h --code bb144 --sx -051423 --sz 051423- --p 0.004
```

To repeat the exact comparison with the published matrix, download
`936x8784/Hmatrixn144.h` from the repository above and run:

```bash
python scripts/compare_with_reference.py path/to/Hmatrixn144.h
```

## Using it from Python

```python
from das import (get_code, published_round, sequential_round, memory_circuit,
                 NoiseModel, DecodingPuzzle, pattern_report)

code = get_code("bb144")                       # the 144-qubit code
spec = published_round(code)                   # or sequential_round(code, order_x, order_z)
circuit = memory_circuit(code, spec, rounds=12, noise=NoiseModel.uniform(0.003), basis="X")

puzzle = DecodingPuzzle.from_circuit(circuit, code)
print(puzzle.stats())                          # faults, connections, row weights ...
print(pattern_report(puzzle.detector_supports(), code, puzzle.layers))

H = puzzle.check_matrix()                      # sparse matrix for a decoder
priors = puzzle.priors()                       # probability of each fault
```

Scoring a circuit (Phase 2):

```python
from das import score_circuit

score = score_circuit(code, spec, rounds=12, noise=NoiseModel.uniform(0.003),
                      shots=5000, max_failures=100, workers=4)
print(score.cost())        # connections, pattern kept, how often BP is enough, BP passes
print(score.accuracy())    # failures per round with a 95% interval
```

## Layout

| Path | Contents |
|---|---|
| `das/codes.py` | The codes and their logical operators |
| `das/circuits.py` | Check circuits, noise model (waiting errors can be put on data or check qubits alone), memory experiment |
| `das/puzzle.py` | Circuit to decoding puzzle, statistics, matrices |
| `das/symmetry.py` | Repeating-pattern measurement |
| `das/gf2.py` | Linear algebra modulo 2 |
| `das/scoring.py` | Simulate, decode, and score a circuit (decoder effort and accuracy) |
| `das/published.py` | Accuracy figures published for the standard circuit |
| `das/orders.py` | Every same-length gate order, the fast validity rule, puzzle "look" for grouping into families |
| `das/distance.py` | Search for the fewest faults that fool a circuit |
| `das/pattern.py` | The puzzle as a small table of edge classes (for the pattern-aware decoder) |
| `das/minsum.py` | Whole-number BP: the reference for the C decoders |
| `riscv/minsum_scalar.c` | Plain C decoder |
| `riscv/minsum_vector.c` | Ordinary vector decoder (RISC-V vector instructions, memory lookups) |
| `riscv/minsum_pattern.c`, `riscv/minsum_pattern_kernel.inc` | Pattern-aware vector decoder |
| `riscv/minsum_slide.c` | The same decoder with standard slides for the lane re-ordering |
| `riscv/minsum_torus.c`, `riscv/torus.h` | The same decoder with the new instruction |
| `riscv/spike_ext/torus_ext.cc`, `riscv/torus_test.c` | The new instruction as an add-on for the Spike simulator, and its test |
| `das/cost.py`, `data/rvv_timings.json` | Time estimate: prices for every instruction, from measurements on real processors |
| `das/retry.py` | Phase 6: retries when BP is stuck (after BP-SF by Wang, Li and Mueller); also the fixed retry tables and the batch rule that the RISC-V retry decoder must match |
| `riscv/minsum_retry.c`, `riscv/minsum_retry_kernel.inc`, `riscv/retry.h` | Phase 6: the retry decoder for RISC-V: first run with change counting, ranking, retries side by side in the registers |
| `riscv/minsum_retry_torus.c` | The same decoder with the new instruction |
| `riscv/bench_retry.c`, `riscv/retry_marks.c` | Its test program: checks every answer, counts instructions per stage, or measures time on a real board |
| `riscv/board_timing.sh`, `scripts/phase6_board.py` | Timing run for a real RISC-V board, and its comparison with the estimate (not run here) |
| `scripts/phase6_export.py`, `scripts/phase6_simulate.py`, `scripts/phase6_run.py`, `scripts/phase6_report.py` | Phase 6, part 2: test cases with reference answers; the hardware's rules on part 1's simulated runs; build, check, count and price; the report |
| `das/native.py`, `das/native/minsum_native.c` | A fast copy of the whole-number decoder for this computer, built on first use; same answers as `das/minsum.py` |
| `das/prophunt.py`, `data/prophunt_schedules.json` | Phase 7: safe reader for PropHunt's saved circuits, their gate layers and memory experiment; the first and last circuit of each of its codes |
| `scripts/phase7_search.py` | Phase 7, part 2: PropHunt's own search, and a variant that changes all checks of a type together and looks at the decoder's puzzle, run on the 72-qubit code; grading of the circuits found |
| `das/window.py` | Phase 8: decoding a long experiment one window at a time, fixed or adaptive (after ADaPT by Oberoi, Viszlai and Chong), with the clean-up step (`WindowPlan`) or with whole-number BP and retries only (`RetryWindowPlan`) |
| `riscv/bench.c`, `riscv/minsum.h` | Test program: runs a decoder on stored cases and checks every answer |
| `scripts/` | Report scripts for each phase and the comparison with the published matrix |
| `tests/` | Automated tests |
| `results/` | Generated results: `phase1.md`, `phase2.md`, `phase2_validation.md`, `phase2_bp_flavours.md`, `phase3_orders.md` (families), `phase3.md` (grades), `phase3_tradeoff.png`, `phase4.md` (instruction counts), `phase4_profile.md` (kinds of instruction), `phase4_quality.md` (whole numbers against exact), `phase4_vector_length.png`, `phase5.md` (the instruction and the time estimate), `phase5_time_estimate.png`, `phase6_retries.md` (retries in simulation), `phase6_riscv.md` (the retry decoder on RISC-V), `phase7_prophunt.md` (PropHunt's circuits), `phase7_search.md` (the searches on the 72-qubit code), `phase8_windows.md` (decoding windows), `phase8_retry_windows.md` (the same windows with the hardware's decoder alone), `phase6_8_retries_windows.png`, `pass_count_check.md` (effect of a counting correction on the Phase 2 and 3 tables) |
| `SUMMARY.md` | One-page summary of the results so far |
| `pilot/` | The two quick experiments that motivated the project |
| `preview_phase3/` | Quick experiments from before Phase 3, kept for the record; replaced by `das/orders.py` and `scripts/phase3_*.py` |

## Limits

Phase 1:

- Detectors cover one type of check at a time (X or Z), as in the published
  matrix. Decoding both types together is not built.
- Only memory experiments are built: store information, then read it out.
- "Random order per check" is a stand-in for circuits produced by real
  accuracy-tuning tools, which have not been tested yet.
- The pattern measurement looks at the code's own shifts only. A puzzle could
  keep a smaller pattern that this does not detect.

Phase 2:

- Our accuracy agrees with the published curve at low error rates and is up
  to 1.6 times higher at high error rates. The shorter BP limit explains about
  7% of that at one tested point; the rest is unexplained. Possible causes not
  yet separated: the published number is a fitted curve rather than raw data,
  and the experiment starts and ends differently from the paper's.
- The X and Z experiments are simulated separately and combined as if
  independent.
- Scores for the 144-qubit code rest on few failures (31 and 41 for the two
  short circuits), so their intervals are wide.
- "BP solves it alone" is measured with exact arithmetic and the growing
  damping factor. Phase 4 measured the same with small whole numbers and
  found no loss.
- Runs stop once enough failures are seen, which biases the failure rate
  slightly upward; with 60 or more failures the effect is small.
- The 288-qubit code has not been scored (too slow for this machine).

Phase 3:

- Only orders as long as the published circuit, with one order shared by all
  X checks and one by all Z checks, were listed. Longer circuits, or a
  different order for each check, are not covered, except for the two orders
  taken from Proxima's paper.
- "Fooled by" is the smallest set of faults that a search found. The true
  number can be smaller, never larger. For most families of the 144-qubit
  code only the X experiment was searched.
- The 144-qubit code was graded at error rates 0.003 and 0.004 only. Lower
  error rates, where a difference in "fooled by" matters most, need far more
  computer time than this machine has.
- One or two orders were graded per family, on the assumption that orders
  whose puzzles look alike behave alike. On the 72-qubit code the two graded
  orders of every family agree within their intervals (largest difference:
  12%, family 1).
- The BP passes in the stored Phase 3 tables for the 72-qubit code at error
  rate 0.001 are about 4.5% too high for every gate order (see "A correction
  found during Phase 6" above). The comparison between orders
  is not affected.
- No tuning tool was run on the codes of this project. PropHunt's own
  circuits for its own codes are scored in Phase 7; AlphaSyndrome
  was not looked at. The disagreement with Proxima's reported accuracy is
  not explained.

Phase 4:

- Instruction counts are not time. A memory lookup or a lane re-ordering is
  one instruction here but costs many cycles on real processors, and wide
  register groups cost more than narrow ones. Phase 5 estimates the time.
- Only the BP part of decoding is built. The clean-up step (OSD) that the
  trusted decoder uses when BP gets stuck is not. Phase 6 replaces it with
  retries, in simulation and on RISC-V.
- The pattern-aware decoder needs one whole class of lanes in one register
  group: 36 lanes for the 72-qubit code, 72 for the 144-qubit code, and 16
  bits per lane for the totals. So it needs at least 256-bit vectors for the
  144-qubit code, and it does not use longer vectors better.
- The ordinary vector decoder pads every fault to the largest number of
  connections a fault has (6; the average is 3.5). Grouping faults by that
  number would make its second half cheaper, so it is not the best possible
  baseline.
- All three decoders pass messages in the simplest order (all detectors,
  then all faults). Other orders that need fewer passes were not tried.
- Simulated vector lengths of 512 and 1024 bits are longer than most RISC-V
  chips offer today.

Phase 5:

- The times are estimates: each instruction is priced at its measured
  throughput when it runs alone in a loop, and the prices are added. Cache
  misses, branch mispredictions and instructions waiting for each other are
  not modelled. It is not a cycle-accurate simulation and not a run on
  hardware. The cycle-accurate run on an open-source vector processor that
  was planned as a stretch goal was not done; it needs the new instruction
  written as hardware.
- The new instruction's speed is an assumption (one or two slides). Its
  results are tested; no hardware was designed, so its cost in gates and its
  effect on the processor's clock are argued in `results/phase5.md`, not
  measured.
- The price of a memory lookup is not in the measurements directly. It is
  derived from the same source's lookup-table benchmark and is the least
  certain number; it only affects the ordinary vector decoder.
- Only one processor with 1024-bit vectors has measurements, and none with
  512-bit vectors has all the needed ones.
- The decoders are the compiler's code with the two small changes named
  above. Hand-written assembly could change every row.
- The new instruction only helps codes whose lanes form a grid that wraps
  round (bivariate bicycle codes and their relatives).
- Even the best estimate is tens of microseconds per pass, so milliseconds
  per decode. Real-time decoding for superconducting qubits needs about a
  microsecond per round. This is a study of relative cost, not a real-time
  decoder.

Phases 6 to 8:

- All three are my own implementations of published ideas, with my own
  settings. They are not the authors' code and do not reproduce the
  authors' numbers.
- Phase 6, retries: plain BP is used for every retry (the paper also has a BP with
  memory, not tried). The retry rules were compared on the same runs, so
  the best rule looks slightly better than it would on fresh runs. Only
  error rates of 0.001 to 0.004 were run.
- The retry decoder's times are estimates of the same kind as Phase 5's,
  and they do not see memory: with 14 retries side by side the working
  memory is 12 times that of one retry, and a pass walks through all of it.
  Nothing was run on a board.
- Its retries start with empty messages and come from one fixed table; the
  table of 100 was drawn once with a fixed seed. Ranking the candidates is
  plain C, not vector code. A run in which no retry of a whole table fits
  is 8 to 60 times as long as BP alone's longest run, depending on the table
  and on how many retries run side by side, so a real-time decoder would
  need a cap.
- Phase 7, part 1: PropHunt's circuits are for its codes, not the bivariate bicycle codes of
  this project. Its noise model has no
  errors on waiting qubits, so longer circuits cost nothing. Two of my
  failure rates are far from the ones stored in its repository: the
  [[49,1,7]] surface code before improvement (mine is 0.45 of theirs; the
  saved circuits and the stored rates of that code come from different
  runs) and the [[81,1,9]] surface code after improvement (mine is 2.9
  times theirs; they decode surface codes by matching, I use BP and OSD).
  How much of the repeating pattern these circuits keep was not measured.
- Phase 7, part 2: everything is on the 72-qubit code at error rate 0.003.
  PropHunt was run for 10 iterations from the smaller-puzzle order and 4
  from the published order, with 200 error searches each, on four cores,
  far less than its authors use, and with a different MaxSAT solver
  (python-sat, 20 s per question) because its own solver, loandra, was not
  built here. So "PropHunt as published" means its code and rules, not its
  full strength, and its result here says nothing about what it does with
  more computing. The searches are random and were run once. PropHunt's
  error model has gate faults only. "Fooled by 6" comes from random
  searches that found nothing smaller; it is not a proof. The decoder-aware
  variant chose among changes by the size of the puzzle; BP passes and
  failure rates were measured afterwards, not used during the search, and
  the change it took was the first of eleven it could not tell apart. All
  circuits of part 2 are compared in the common layout, where every check
  qubit is measured and prepared in one step after the last gate layer. The
  published circuit prepares and measures each check inside its rest, so
  that no check qubit waits; this was not built for an order whose checks
  rest in the middle of the round, like the repaired one. It would measure
  each check in the middle of what is now its gate sequence, which is a
  different circuit that needs its own test. How likely a waiting qubit is
  to pick up an error was tried at three values only (as likely as a gate
  error, a tenth, none). The repaired order was not run on the vector
  decoder, in windows or with retries.
- Phase 8, windows: the sign of trust is simply "BP solved it", which is simpler
  than ADaPT's. In part 1 the work column counts BP only; windows where BP
  is stuck still use the slow clean-up step. BP is stopped at 100 passes inside a
  window, so the "everything at once" reference is weaker than the trusted
  decoder of Phase 2. Accuracy was measured on the 72-qubit code only; the
  144-qubit run (300 runs) gives costs, not accuracy.
- Phase 8, part 2 (windows with the hardware's decoder alone): accuracy was
  measured on the 72-qubit code only; the 144-qubit run (300 runs) gives
  costs, not accuracy. The comparison is between two
  decoders as set up in this project (library BP with the clean-up step
  against whole-number BP with retries); which difference causes the lower
  failure rate was not separated. The times are estimates built from the
  instruction logs of Phase 6, which were taken on a 6-round puzzle; the
  windowed decoder itself was not built for RISC-V. One round becomes final
  per window; decoders in the literature make several rounds final at a
  time, which is cheaper per round and was not tried.
