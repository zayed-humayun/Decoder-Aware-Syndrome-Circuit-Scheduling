# Decoder-aware syndrome circuit scheduling: one-page summary

**Question.** In a quantum LDPC code, the gates of the syndrome-measurement
circuit can be ordered in many valid ways. The order changes the decoding
problem (the detector error model). Is there an order that makes the decoder
cheaper without making error correction worse, and what does the whole
decoder, including the cases where BP does not converge, cost on a RISC-V
vector processor?

**What was built** (bivariate bicycle codes of Bravyi et al., circuit-level
noise; all code and results in this repository)

- Circuits, detector error models and scoring for any gate order, checked
  against the published numbers: the 144-qubit model is identical, column for
  column, to the published 936 x 8,784 matrix, and logical error rates agree
  with the paper's curves at low error rates.
- An exhaustive study of all 936 valid gate orders with the published depth:
  families of equivalent models, a circuit-distance upper bound for each
  family, and BP+OSD logical error rates.
- A fixed-point min-sum BP decoder in C for RISC-V: scalar, vectorised with
  gathers, and "pattern-aware" (one vector register group holds all
  translated copies of one edge class; a lane permutation replaces the
  gathers). The permutation is done in three ways: `vrgather`, standard
  slides, and a custom instruction `vtrot.vx` (a rotation on the code's
  l x m torus) implemented as a Spike extension. All versions are bit-exact
  against a reference on every test case, at vector lengths from 128 to 1024
  bits.
- A first-order cycle estimate: every executed instruction priced with
  published per-instruction measurements from four RISC-V processors
  (rvv-bench-results).
- A retry decoder for RISC-V that replaces the OSD step with more BP (after
  BP-SF): the pattern-aware decoder with a flip counter per fault, a ranking
  step, and B retries run in parallel inside one register group. The lanes
  of the B retries are interleaved, so every lane permutation is still one
  rotation, now of an l x (m B) torus. Bit-exact against a Python reference
  in 248 runs (QEMU and Spike, 128 to 1024 bits, B = 1 to 14).
- Scoring of circuits optimised for accuracy by a published tool (PropHunt's
  shipped circuits, read as data), and sliding-window decoding with a fixed
  or adaptive window (after ADaPT), both on this project's decoder.
- PropHunt's own search run on [[72,12,6]], and a decoder-aware variant of
  it built on PropHunt's error model, error search and ambiguity test: every
  change is applied to all checks of a type, so the detector error model
  keeps the code's translation symmetry, and among the changes that pass,
  the smallest model wins.

**Findings**

1. **Gate order changes decoder cost.** 72 of the 936 orders give a model
   with 5.6% fewer edges and lower maximum degree (33 instead of 35 per
   detector, 5 instead of 6 per fault), and BP converges in fewer iterations.
2. **The saving is not free, and it gets more expensive with code size.**
   Every such order has a smaller circuit-distance bound than the published
   one. [[72,12,6]]: about 25% less BP work for about 15% more logical
   failures at p = 0.003, and no measurable difference at p = 0.001.
   [[144,12,12]]: 11 to 17% less BP work for about 30% more failures (28% at
   p = 0.004, 32% at p = 0.003). The published order is the only family that
   reaches the bound 10 on the 144-qubit code
   (`results/phase3_tradeoff.png`).
3. **On RISC-V vectors the decoder needs 16 to 120 times fewer instructions
   per iteration than scalar C.** The pattern-aware version needs no gathers
   and 30 times smaller tables (5 kB instead of 171 kB for the 144-qubit
   code), for about 15% more vector work at 256 bits
   (`results/phase4_vector_length.png`).
4. **The circuit-level saving carries over one-to-one:** 5 to 7% fewer
   instructions per iteration, 9 to 11% per decode.
5. **In estimated cycles, the cost of the lane permutation decides which
   decoder wins** ([[144,12,12]], `results/phase5_time_estimate.png`). With
   `vrgather` the pattern-aware decoder is level with the gather decoder on
   two processors and 1.5 to 1.7 times slower on two (SpacemiT X60 and A100,
   where `vrgather` on a large register group costs up to 256 cycles). With
   standard slides it takes 31 to 38% fewer cycles than the gather decoder
   on three processors and 9% more on the fourth (Tenstorrent Ascalon X,
   which has fast gathers and permutes). The custom instruction, priced as
   one or two slides, saves a further 8 to 33% and halves the remaining
   tables (2.7 kB). The gate-order trade-off of finding 2 is unchanged in
   cycles.
6. **Retries can replace the OSD step, the part that does not suit vector
   hardware.** When BP does not converge, decoding again with one oscillating
   fault assumed flipped (BP-SF, Wang, Li and Mueller) needs only BP. At
   p = 0.003, fraction of shots decoded wrongly: [[72,12,6]] 5.6% with BP
   alone, 2.0% with 10 retries, 1.7% with 50, BP+OSD 1.8%; [[144,12,12]]
   11.7% with BP alone, 2.6% with 10 single-fault retries, 0.35% with 100
   retries of weight 1 to 10, BP+OSD 0.30%. At p = 0.004 on [[144,12,12]]
   100 retries are not enough (4.4% against 2.6%). A 1024-bit register
   group holds up to 14 parallel retries of the small code and 7 of the
   large one; findings 7 and 8 build that decoder
   (`results/phase6_8_retries_windows.png`).
7. **B parallel retries cost the instructions of one.** An iteration takes
   20.9k instructions for 1, 3, 7 or 14 retries of [[72,12,6]] and 41k for
   1, 3 or 7 retries of [[144,12,12]] (1024-bit vectors, slides); the only
   addition per retry is one mask AND and one population count for its
   convergence test.
   In estimated cycles the wider register group is not free: an iteration
   for 3 retries costs 1.76 to 1.96 times an iteration for one on the three
   256-bit processors, and on the 1024-bit SpacemiT A100 1.00, 1.70 and 3.15
   times for 3, 7 and 14 retries, i.e. 3.0 to 4.5 retry-iterations per unit
   of time. The estimate made before building was within 4%.
8. **Accuracy against decode time** (p = 0.003, estimated cycles relative
   to BP alone on the slide decoder, A100). [[72,12,6]]: one batch of 14
   single-fault retries gives 1.88% wrong shots (BP+OSD 1.79%, BP alone
   5.58%) for 1.20 times the mean decode time and at most 2.9 times the
   worst case. [[144,12,12]]: a fixed table of 100 retries of weight 1 to
   10, run 7 at a time, gives 0.45% (BP+OSD 0.30%, overlapping intervals;
   BP alone 11.7%) for 1.83 times the mean decode time; the worst case is
   29 times. At p = 0.004 the same table leaves 4.97% against 2.57%.
9. **The gate-order saving survives the retries.** On [[144,12,12]] the
   smaller-model order takes 0.85 to 0.96 of the published order's
   estimated mean decode time with retries (0.85 to 0.88 with BP alone).
   Its wrong-shot fractions agree with the published order's within the
   intervals (0.43% against 0.45% at p = 0.003 with the 100-retry table),
   but the samples (6,000 shots per order) are too small to resolve the
   30% difference of finding 2.
10. **PropHunt's accuracy-optimised circuits are not more expensive to
    decode.** On PropHunt's own eight codes (surface, LP and RQT codes, not
    bivariate bicycle codes) its final circuits have 1.7 to 3.3 times lower
    logical error rate at p = 0.003 with this project's decoder and 0.85 to
    1.08 times the BP work, at 1.2 to 2.5 times the circuit depth and with no
    idle noise in its model. This is the opposite direction from finding 2,
    where depth was fixed.
11. **An adaptive window needs 37% of the BP work of a full window.** In a
    30-round memory experiment on [[72,12,6]] at p = 0.003, a 2-round window
    that falls back to a 6-round window only where BP does not converge
    (after ADaPT, Oberoi, Viszlai and Chong) has the logical error rate of
    the 6-round window (3.6e-3 against 3.5e-3 per round, overlapping
    intervals); the fallback is used in 10% of the steps.
12. **Windows decoded by the vector decoder alone (integer min-sum plus
    parallel retries, no OSD) have a lower logical error rate than the
    BP+OSD windows of finding 11, at 1.08 times the cost of BP alone.** Same
    4,000 shots, [[72,12,6]], p = 0.003, 6-round window, one round committed
    per step. Retries that must satisfy the whole window: 3.55e-3 per round
    against 3.49e-3 for BP+OSD, at 1.75 times the estimated time of BP
    alone (A100, 1024-bit). Accepting a non-converged BP output whenever it
    satisfies the detectors of the committed round, as windowed BP-SF does
    (Wang, Zhao, Li and Mueller, arXiv 2610.13879), and running retries only
    otherwise (1.6% of the windows instead of 16%): 2.74e-3 at 1.08 times
    (paired: 71 shots worse, 153 better than BP+OSD, sign test p < 1e-6).
    With the adaptive 2-then-6 window on top: 2.78e-3 at 0.46 times. An
    acceptance margin of one or two further rounds (Sodhani and Parhi,
    arXiv 2611.34481) changes nothing here. The same acceptance rule cuts
    the OSD calls of the BP+OSD reference from 15.6% to 1.5% of the windows
    at an unchanged error rate. The two decoders differ in BP flavour as
    well as in post-processing, so the gain is not attributed to the
    retries. On [[144,12,12]] (12-round window, 300 shots) BP fails to
    converge in 33% of the windows but satisfies the committed round in
    all but 2%, so the decoder with the 100-retry table costs 1.12 times BP
    alone (3.4 times if a retry must satisfy the whole window); 3 shots
    fail against 4 with BP+OSD and 82 with BP alone, too few to rank.

13. **A decoder-aware search repairs the cheaper gate order; whether the
    repair pays depends on the idle error rate.** From the smaller-model
    order of finding 2 (circuit distance at most 5), the variant search
    finds, with one change (X checks: swap layers 0 and 2; Z checks: swap
    layers 4 and 6), an order for which neither PropHunt's search (600
    samples) nor this project's (300 trials per basis) finds a logical error
    below weight 6, the code distance. It keeps 7 CNOT layers, the smaller
    model (7,344 instead of 7,776 nonzeros) and the full symmetry. At
    p = 0.003, relative to the published order in the same layout:
    with no idle noise (PropHunt's model) 0.72 times the BP work and 11%
    lower logical error rate (1,757 against 1,983 failures in 400,000
    shots); with idle errors at p/10, 0.75 times the work and 13% lower
    (1,484 against 1,715 in 300,000); with idle errors at p (this project's
    model), 0.91 times the work and 8% higher (2,450 against 2,261 in
    120,000). The cause is located: in the repaired order the ancillas idle
    between their CNOTs, where an idle error propagates to data qubits.
    Idle noise on ancillas alone raises its failures by 51% and the
    published order's by 9%; with idle noise on data qubits alone it stays
    21% below the published order. Of the 11 candidate changes the search
    could not distinguish (all remove every ambiguous error they were
    tested against, same model size and depth), 3 reach distance 6, all by
    moving a rest inwards, and 5 lower the distance to 3 or less, so PropHunt's
    ambiguity test must be followed by a fresh search each time. PropHunt
    as published, with 200 samples per iteration and a substitute MaxSAT
    solver, did not help here: 26 single-check changes in 10 iterations
    give 9 layers, 94% of the symmetry and still weight-5 errors; its
    logical error rate is unchanged without idle noise and 3.5 times higher
    with it.

**Limits.** Cycle numbers are estimates from per-instruction throughput
measurements, not a cycle-accurate simulation; the custom instruction's cost
is assumed and no RTL was written. BP and the retries are in hardware terms,
the OSD step is not. Nothing was run on a board; the retry decoder's test
program can measure time on one (`riscv/board_timing.sh`). The retries start
from fresh messages and use one fixed table. The 144-qubit code was graded at
p = 0.003 and 0.004 only. Only orders shared by all checks of a type were
enumerated. Two gate orders from a published tuning tool (Proxima) were also
graded; its reported accuracy gain for the longer circuit was not reproduced
at these error rates.

Findings 6 to 12 use my own implementations of published ideas (BP-SF by
Wang, Li and Mueller; PropHunt's circuits; ADaPT by Oberoi, Viszlai and
Chong; core-only window acceptance as in windowed BP-SF), not the authors'
code; retry and window policies were compared on the same shots. Finding 13
runs PropHunt's own code (commit 4b04cd0f), with python-sat in place of its
MaxSAT solver loandra and far fewer samples and iterations than its
authors use, so it does not show what PropHunt can do at full strength. It
is one code, one error rate and one run of each random search; "distance
6" means that random searches found nothing smaller. All circuits of
finding 13 use one layout with a common measure-and-reset step; a layout
that measures each ancilla inside its rest, as the published circuit does,
was not built for the repaired order, and the repaired order was not run
on the vector decoder. Finding 11
counts BP work only and still uses OSD where BP fails; finding 12 removes
the OSD; its accuracy was measured on [[72,12,6]] only, its times are
estimated from the instruction logs of finding 7, and the windowed decoder
itself was not built for RISC-V.

**Next.** The retry decoder timed on a real RISC-V vector board, to replace
the estimate with a measurement; the custom instruction in RTL on an
open-source vector processor, for a cycle-accurate number and an area cost;
the decoder-aware search with the idle cost of a mid-round rest in its
score, on [[144,12,12]], and the repaired order in a layout where each
ancilla is measured inside its rest.
