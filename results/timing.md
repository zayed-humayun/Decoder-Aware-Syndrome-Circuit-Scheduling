# A custom instruction for the lane shuffle, and a time estimate

The RISC-V decoder study ended with a count of instructions and a warning: a count is not time. The pattern-aware decoder
replaces memory lookups by a re-ordering of lanes inside registers (`vrgather`), and on real processors
that instruction is expensive. This study does three things:

1. it prices every instruction with published measurements from real RISC-V processors, to turn the counts
   into an estimate of time;
2. it adds a decoder that does the lane re-ordering with ordinary slide instructions;
3. it adds a new instruction that does the re-ordering in one step, puts it in the Spike simulator, and
   runs the decoder with it.

## The new instruction

The lanes of a bivariate bicycle code form a grid of `l` rows and `m` columns that wraps round on both
sides (a torus): 12 x 6 = 72 lanes for the 144-qubit code. Every re-ordering the decoder needs is a
rotation of that grid: all rows move by `a`, and all columns by `b`.

```
vtrot.vx vd, vs2, rs1        ("vector torus rotate")

    x[rs1] = a | b << 8 | l << 16 | m << 24
    vd[i*m + j] = vs2[((i + a) mod l)*m + ((j + b) mod m)]      for lanes below l*m
    vd[k]       = vs2[k]                                        for the other lanes below vl
```

- Lane size and register group come from the vector settings in force, like any vector instruction.
- Illegal if `vd` and `vs2` are the same register, if `l` or `m` is 0, or if `l*m` lanes do not fit.
- Encoding: the `custom-0` major opcode (0x0B), funct3 = 4, funct7 = 1. In assembly:
  `.insn r 0x0b, 0x4, 0x01, vd, rs1, vs2`.
- Simulator: `riscv/spike_ext/torus_ext.cc`, a Spike add-on loaded with
  `--extlib=libtorus.so --extension=torus`. Spike itself is not changed.
- From C: `riscv/torus.h`.

For the 144-qubit code the general permute needs a table of 72 lane numbers for each of the 19 shifts.
The new instruction needs one 4-byte number per shift.

## Does it work

- The instruction on its own (`riscv/torus_test.c`): every rotation of five grids, 8-bit and 16-bit lanes, compared with plain C. Correct at 4 of 4 vector lengths (128, 256, 512, 1024 bits).
- The decoders under Spike, every test case compared with the Python reference (same guess, same number of passes): 42 of 42 runs exactly right. 6 more combinations cannot run because the lanes do not fit in vectors that short.

## Instructions and tables


### 72-qubit code, published order

36 lanes, 216 edge classes, 13 shifts.

| Decoder | Tables (bytes) | Instructions per pass, 128 bits | Instructions per pass, 256 bits | Instructions per pass, 512 bits | Instructions per pass, 1024 bits |
|---|---|---|---|---|---|
| ordinary vector (memory lookups) | 44,424 | 31,472 | 15,748 | 7,886 | 3,984 |
| pattern-aware, general lane permute (`vrgather`) | 2,295 | 19,915 | 16,842 | 16,842 | 16,842 |
| pattern-aware, standard slides | 1,441 | 22,459 | 22,433 | 22,512 | 22,512 |
| pattern-aware, custom instruction | 1,411 | 17,058 | 17,058 | 17,058 | 17,058 |

### 144-qubit code, published order

72 lanes, 426 edge classes, 19 shifts.

| Decoder | Tables (bytes) | Instructions per pass, 128 bits | Instructions per pass, 256 bits | Instructions per pass, 512 bits | Instructions per pass, 1024 bits |
|---|---|---|---|---|---|
| ordinary vector (memory lookups) | 170,928 | 117,890 | 59,716 | 29,900 | 15,692 |
| pattern-aware, general lane permute (`vrgather`) | 5,403 | lanes do not fit | 39,217 | 33,162 | 33,162 |
| pattern-aware, standard slides | 2,797 | lanes do not fit | 44,305 | 44,267 | 44,448 |
| pattern-aware, custom instruction | 2,743 | lanes do not fit | 33,588 | 33,588 | 33,588 |

### 144-qubit code, smaller-puzzle order

72 lanes, 402 edge classes, 21 shifts.

| Decoder | Tables (bytes) | Instructions per pass, 128 bits | Instructions per pass, 256 bits | Instructions per pass, 512 bits | Instructions per pass, 1024 bits |
|---|---|---|---|---|---|
| ordinary vector (memory lookups) | 149,616 | 109,209 | 55,331 | 27,704 | 14,553 |
| pattern-aware, general lane permute (`vrgather`) | 5,573 | lanes do not fit | 37,249 | 31,530 | 31,530 |
| pattern-aware, standard slides | 2,687 | lanes do not fit | 42,133 | 42,083 | 42,240 |
| pattern-aware, custom instruction | 2,633 | lanes do not fit | 31,932 | 31,932 | 31,932 |

## The time estimate: how it is made

Each instruction a decoder executes in a pass is given a price in processor cycles, and the prices are added up.
The prices are measurements on real processors from [rvv-bench-results](https://github.com/camel-cdr/rvv-bench-results)
(commit e560185e3e, 2026-11-19): measured cycle averages when unrolling and looping over one instruction (an estimate of its throughput), at the full vector length, per lane size and register group.

| Processor | Vector length (bits) | What it is | Plain instruction (cycles) | Memory lookup (cycles per lane) |
|---|---|---|---|---|
| SpacemiT X60 | 256 | in-order core of the SpacemiT K1 (Banana Pi BPI-F3 board), 1.6 GHz | 0.62 | 1.29 |
| SpacemiT X100 | 256 | 4-wide out-of-order core of the SpacemiT K3, 2.4 GHz | 0.47 | 1.36 |
| Tenstorrent Ascalon X | 256 | wide out-of-order core with two 256-bit vector units | 0.36 | 0.37 |
| SpacemiT A100 | 1024 | 2-wide in-order core of the SpacemiT K3 with 1024-bit vectors, 2.1 GHz | 0.62 | 1.11 |

This is a first-order estimate, not a cycle-accurate simulation. What it leaves out and what it assumes:

- Each price is the instruction's throughput when it runs alone in a tight loop. Cache misses, branch
  mispredictions and waiting between neighbouring instructions are not modelled.
- A plain (non-vector) instruction and `vsetvli` are priced at the processor's measured `add`.
  The sensitivity table below repeats the estimate with 1 cycle each.
- The measurements have no row for indexed loads. The memory lookup is priced per lane from the same
  source's lookup-table loop (load, mask, indexed load, store) after subtracting the other instructions.
  It is the least certain price, and it only affects the ordinary vector decoder.
- The new instruction exists on no processor. It is priced like the standard slide instructions, which do
  the same kind of work (move every lane by an amount given at run time): once as **two slides** (one
  `vslidedown` plus one `vslideup`, the cautious price) and once as **one slide**.
- Processors are matched to runs by vector length: the 256-bit processors price the 256-bit run, the
  1024-bit processor prices the 1024-bit run.

## Estimated time per pass

Thousands of cycles for one BP pass. In brackets: compared with the ordinary vector decoder on the same processor.


### 72-qubit code, published order

| Decoder | SpacemiT X60 (256 bits) | SpacemiT X100 (256 bits) | Tenstorrent Ascalon X (256 bits) | SpacemiT A100 (1024 bits) |
|---|---|---|---|---|
| ordinary vector (memory lookups) | 50.3 (1.00x) | 47.3 (1.00x) | 15.4 (1.00x) | 31.1 (1.00x) |
| pattern-aware, general lane permute (`vrgather`) | 53.1 (1.06x) | 36.5 (0.77x) | 13.8 (0.90x) | 106.4 (3.42x) |
| pattern-aware, standard slides | 38.8 (0.77x) | 32.8 (0.69x) | 16.7 (1.08x) | 37.3 (1.20x) |
| pattern-aware, custom instruction, priced as two slides | 34.8 (0.69x) | 29.6 (0.62x) | 14.2 (0.92x) | 32.7 (1.05x) |
| pattern-aware, custom instruction, priced as one slide | 32.2 (0.64x) | 27.0 (0.57x) | 12.3 (0.80x) | 27.5 (0.88x) |

### 144-qubit code, published order

| Decoder | SpacemiT X60 (256 bits) | SpacemiT X100 (256 bits) | Tenstorrent Ascalon X (256 bits) | SpacemiT A100 (1024 bits) |
|---|---|---|---|---|
| ordinary vector (memory lookups) | 192.4 (1.00x) | 181.0 (1.00x) | 58.9 (1.00x) | 120.5 (1.00x) |
| pattern-aware, general lane permute (`vrgather`) | 291.2 (1.51x) | 188.9 (1.04x) | 58.5 (0.99x) | 209.8 (1.74x) |
| pattern-aware, standard slides | 133.3 (0.69x) | 116.8 (0.64x) | 64.0 (1.09x) | 74.2 (0.62x) |
| pattern-aware, custom instruction, priced as two slides | 122.8 (0.64x) | 107.7 (0.60x) | 55.7 (0.95x) | 64.4 (0.53x) |
| pattern-aware, custom instruction, priced as one slide | 112.5 (0.58x) | 97.5 (0.54x) | 43.2 (0.73x) | 54.2 (0.45x) |

### 144-qubit code, smaller-puzzle order

| Decoder | SpacemiT X60 (256 bits) | SpacemiT X100 (256 bits) | Tenstorrent Ascalon X (256 bits) | SpacemiT A100 (1024 bits) |
|---|---|---|---|---|
| ordinary vector (memory lookups) | 172.7 (1.00x) | 161.9 (1.00x) | 53.0 (1.00x) | 106.8 (1.00x) |
| pattern-aware, general lane permute (`vrgather`) | 275.2 (1.59x) | 178.5 (1.10x) | 55.4 (1.05x) | 198.2 (1.86x) |
| pattern-aware, standard slides | 126.1 (0.73x) | 110.3 (0.68x) | 60.2 (1.14x) | 69.9 (0.65x) |
| pattern-aware, custom instruction, priced as two slides | 116.2 (0.67x) | 102.0 (0.63x) | 52.7 (1.00x) | 61.0 (0.57x) |
| pattern-aware, custom instruction, priced as one slide | 106.6 (0.62x) | 92.3 (0.57x) | 40.9 (0.77x) | 51.4 (0.48x) |

## Where the time goes (144-qubit code, published order)

Thousands of cycles per pass, by kind of instruction.


**SpacemiT X60** (256 bits)

| Decoder | Plain and setup | Load/store | Memory lookup | Lane shuffle | Arithmetic | Total |
|---|---|---|---|---|---|---|
| ordinary vector (memory lookups) | 15.9 | 26.6 | 110.6 | 0.0 | 39.4 | 192.4 |
| pattern-aware, general lane permute (`vrgather`) | 14.6 | 49.6 | 0.0 | 163.8 | 63.3 | 291.2 |
| pattern-aware, standard slides | 18.3 | 29.0 | 0.0 | 24.9 | 61.0 | 133.3 |
| pattern-aware, custom instruction, priced as two slides | 12.7 | 28.1 | 0.0 | 21.3 | 60.7 | 122.8 |
| pattern-aware, custom instruction, priced as one slide | 12.7 | 28.1 | 0.0 | 11.1 | 60.7 | 112.5 |

**SpacemiT X100** (256 bits)

| Decoder | Plain and setup | Load/store | Memory lookup | Lane shuffle | Arithmetic | Total |
|---|---|---|---|---|---|---|
| ordinary vector (memory lookups) | 12.0 | 16.9 | 116.3 | 0.0 | 35.8 | 181.0 |
| pattern-aware, general lane permute (`vrgather`) | 11.0 | 42.4 | 0.0 | 81.8 | 53.7 | 188.9 |
| pattern-aware, standard slides | 13.9 | 25.5 | 0.0 | 24.9 | 52.5 | 116.8 |
| pattern-aware, custom instruction, priced as two slides | 9.6 | 24.5 | 0.0 | 21.3 | 52.4 | 107.7 |
| pattern-aware, custom instruction, priced as one slide | 9.6 | 24.5 | 0.0 | 11.1 | 52.4 | 97.5 |

**Tenstorrent Ascalon X** (256 bits)

| Decoder | Plain and setup | Load/store | Memory lookup | Lane shuffle | Arithmetic | Total |
|---|---|---|---|---|---|---|
| ordinary vector (memory lookups) | 9.2 | 3.9 | 31.3 | 0.0 | 14.4 | 58.9 |
| pattern-aware, general lane permute (`vrgather`) | 8.5 | 8.6 | 0.0 | 20.1 | 21.4 | 58.5 |
| pattern-aware, standard slides | 10.6 | 5.1 | 0.0 | 27.3 | 21.0 | 64.0 |
| pattern-aware, custom instruction, priced as two slides | 7.4 | 4.9 | 0.0 | 22.5 | 20.9 | 55.7 |
| pattern-aware, custom instruction, priced as one slide | 7.4 | 4.9 | 0.0 | 10.0 | 20.9 | 43.2 |

**SpacemiT A100** (1024 bits)

| Decoder | Plain and setup | Load/store | Memory lookup | Lane shuffle | Arithmetic | Total |
|---|---|---|---|---|---|---|
| ordinary vector (memory lookups) | 4.1 | 6.6 | 94.8 | 0.0 | 14.9 | 120.5 |
| pattern-aware, general lane permute (`vrgather`) | 11.9 | 11.7 | 0.0 | 163.8 | 22.4 | 209.8 |
| pattern-aware, standard slides | 18.4 | 8.5 | 0.0 | 24.9 | 22.4 | 74.2 |
| pattern-aware, custom instruction, priced as two slides | 12.7 | 8.1 | 0.0 | 21.3 | 22.4 | 64.4 |
| pattern-aware, custom instruction, priced as one slide | 12.7 | 8.1 | 0.0 | 11.1 | 22.4 | 54.2 |

## Sensitivity: plain instructions at 1 cycle each (144-qubit code, published order)

The same estimate with every plain instruction and `vsetvli` priced at 1 cycle. Thousands of cycles per pass; in brackets: compared with the ordinary vector decoder.

| Decoder | SpacemiT X60 | SpacemiT X100 | Tenstorrent Ascalon X | SpacemiT A100 |
|---|---|---|---|---|
| ordinary vector (memory lookups) | 198.1 (1.00x) | 189.0 (1.00x) | 68.4 (1.00x) | 122.0 (1.00x) |
| pattern-aware, general lane permute (`vrgather`) | 300.2 (1.52x) | 201.3 (1.07x) | 73.6 (1.08x) | 217.1 (1.78x) |
| pattern-aware, standard slides | 144.5 (0.73x) | 132.4 (0.70x) | 82.9 (1.21x) | 85.5 (0.70x) |
| pattern-aware, custom instruction, priced as two slides | 130.5 (0.66x) | 118.6 (0.63x) | 68.8 (1.01x) | 72.2 (0.59x) |
| pattern-aware, custom instruction, priced as one slide | 120.3 (0.61x) | 108.4 (0.57x) | 56.3 (0.82x) | 62.0 (0.51x) |

## The smaller-puzzle gate order under the time estimate

The gate-order grading found a gate order for the 144-qubit code with a smaller decoding puzzle (28,944 connections instead of 30,672) that fails more often. Estimated cycles per pass with that order, divided by the published order's:

| Decoder | SpacemiT X60 | SpacemiT X100 | Tenstorrent Ascalon X | SpacemiT A100 |
|---|---|---|---|---|
| ordinary vector (memory lookups) | 0.897 | 0.894 | 0.900 | 0.886 |
| pattern-aware, general lane permute (`vrgather`) | 0.945 | 0.945 | 0.946 | 0.945 |
| pattern-aware, standard slides | 0.946 | 0.944 | 0.941 | 0.942 |
| pattern-aware, custom instruction, priced as two slides | 0.947 | 0.946 | 0.946 | 0.947 |
| pattern-aware, custom instruction, priced as one slide | 0.947 | 0.947 | 0.947 | 0.947 |

So the smaller puzzle saves 5% to 6% of the estimated time per pass in the pattern-aware decoders and 10% to 11% in the ordinary vector decoder, close to what the instruction counts of the RISC-V decoder study said. It still fails about 30% more often, so the trade-off of the gate-order grading stands.


## What the new instruction would cost in hardware

No hardware was designed in this project, so this is an argument, not a measurement.

- A general permute (`vrgather`) lets every output lane pick any input lane: one N-way choice per lane, each
  with its own selector. That is why the in-order processors above need 64 to 256 cycles for it on a large
  register group.
- A slide moves all lanes by the same amount: a barrel shifter, log2(N) layers of two-way choices with one
  shared selector per layer. The same processors do it in 8 to 17 cycles.
- A torus rotate is two such shifters one after the other: one over the `l` rows and one over the `m` columns
  inside each row. That is log2(l) + log2(m) layers, about the same depth as a single slide, plus the logic
  that turns `l`, `m`, `a`, `b` into selectors. Because `l` and `m` are given at run time, the layers have to
  handle grids that are not powers of two, which a real design would have to work out.
- So "one slide" is the price if the instruction is built as its own unit, and "two slides" if it is built
  cheaply from the existing slide hardware.

## Limits

- The times are estimates from per-instruction measurements, not a cycle-accurate simulation and not a run on
  hardware. The planned cycle-accurate run on an open-source vector processor (Ara) was not done: it needs
  the instruction written as hardware, which is a project of its own.
- The new instruction's price is an assumption. Its correctness is tested; its speed is not measured.
- The instruction only helps codes whose lanes form such a grid (bivariate bicycle codes and relatives).
- The memory-lookup price is derived, not measured directly, and only one 1024-bit processor has data.
- The decoders use the compiler's code as it comes, with two small fixes described in the README. Hand-tuned
  assembly could change every row.
- Even the best estimate here is tens of microseconds per pass at these processors' clock speeds, so a
  full decode takes milliseconds. Real-time decoding for superconducting qubits needs about a microsecond
  per round. This study is about relative cost and where the time goes, not about meeting that budget.


Generated by `scripts/timing.py`.
