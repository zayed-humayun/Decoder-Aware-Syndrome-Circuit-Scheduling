# Phase 4 results: the decoder on a RISC-V vector processor

Three decoders, same arithmetic (whole-number min-sum, `das/minsum.py`), same answers:

- **plain**: ordinary C, one connection at a time, built without vector instructions;
- **vector**: many detectors at a time; needs indexed loads from memory (gathers);
- **pattern**: one edge class of the repeating pattern at a time; lanes are re-ordered inside the
  processor, nothing is looked up in memory by index.

"Instructions per pass" is the processor's own instruction counter (Spike), divided by the BP passes run.
It is not time: a vector instruction does more work than a plain one, and an indexed load from memory
usually costs far more than other vector instructions. "Register group" is how many vector registers
one operation uses at once (LMUL).


## 72-qubit code, published order

252 detectors, 2232 faults, 7,776 connections; as a pattern: 36 lanes, 7 detector classes, 62 fault classes, 216 edge classes. 60 test cases, 737 BP passes in total.

Check under QEMU: 9 decoder and vector-length combinations ran, 9 gave exactly the reference answers on all 60 test cases.

| Decoder | Vector length (bits) | Register group | Instructions per pass | Detectors to faults | Faults add up | Fewer than plain | Connection tables (bytes) | Messages and totals (bytes) |
|---|---|---|---|---|---|---|---|---|
| plain | none |  | 479,743 | 397,850 | 81,893 |  | 16,564 | 12,240 |
| vector | 128 | 1 | 31,472 | 23,335 | 8,137 | 15x | 44,424 | 13,287 |
| pattern | 128 | 4 | 19,915 | 14,307 | 5,608 | 24x | 2,295 | 12,240 |
| vector | 256 | 1 | 15,748 | 11,671 | 4,077 | 30x | 44,424 | 13,287 |
| pattern | 256 | 2 | 16,842 | 11,234 | 5,608 | 28x | 2,295 | 12,240 |
| vector | 512 | 1 | 7,886 | 5,839 | 2,047 | 61x | 44,424 | 13,287 |
| pattern | 512 | 1 | 16,842 | 11,234 | 5,608 | 28x | 2,295 | 12,240 |
| vector | 1024 | 1 | 3,984 | 2,923 | 1,061 | 120x | 44,424 | 13,287 |
| pattern | 1024 | 1 | 16,842 | 11,234 | 5,608 | 28x | 2,295 | 12,240 |

Per pass, the vector decoder loads 22,212 values from memory by index; the pattern decoder loads none and instead re-orders 15,552 lanes inside registers.


## 144-qubit code, published order

936 detectors, 8784 faults, 30,672 connections; as a pattern: 72 lanes, 13 detector classes, 122 fault classes, 426 edge classes. 40 test cases, 2551 BP passes in total.

Check under QEMU: 8 decoder and vector-length combinations ran, 8 gave exactly the reference answers on all 40 test cases; 1 could not run (vectors_too_short).

| Decoder | Vector length (bits) | Register group | Instructions per pass | Detectors to faults | Faults add up | Fewer than plain | Connection tables (bytes) | Messages and totals (bytes) |
|---|---|---|---|---|---|---|---|---|
| plain | none |  | 1,883,977 | 1,569,212 | 314,765 |  | 65,092 | 48,240 |
| vector | 128 | 1 | 117,890 | 86,031 | 31,859 | 16x | 170,928 | 50,331 |
| pattern | 128 | | not run: vectors_too_short | | | | | |
| vector | 256 | 1 | 59,716 | 43,749 | 15,967 | 32x | 170,928 | 50,331 |
| pattern | 256 | 4 | 39,217 | 28,179 | 11,038 | 48x | 5,403 | 48,240 |
| vector | 512 | 1 | 29,900 | 21,879 | 8,021 | 63x | 170,928 | 50,331 |
| pattern | 512 | 2 | 33,162 | 22,124 | 11,038 | 57x | 5,403 | 48,240 |
| vector | 1024 | 1 | 15,692 | 11,673 | 4,019 | 120x | 170,928 | 50,331 |
| pattern | 1024 | 1 | 33,162 | 22,124 | 11,038 | 57x | 5,403 | 48,240 |

Per pass, the vector decoder loads 85,464 values from memory by index; the pattern decoder loads none and instead re-orders 61,344 lanes inside registers.


## 144-qubit code, smaller-puzzle order

936 detectors, 8784 faults, 28,944 connections; as a pattern: 72 lanes, 13 detector classes, 122 fault classes, 402 edge classes. 40 test cases, 2450 BP passes in total.

Check under QEMU: 8 decoder and vector-length combinations ran, 8 gave exactly the reference answers on all 40 test cases; 1 could not run (vectors_too_short).

| Decoder | Vector length (bits) | Register group | Instructions per pass | Detectors to faults | Faults add up | Fewer than plain | Connection tables (bytes) | Messages and totals (bytes) |
|---|---|---|---|---|---|---|---|---|
| plain | none |  | 1,779,039 | 1,481,554 | 297,485 |  | 61,636 | 46,512 |
| vector | 128 | 1 | 109,209 | 81,193 | 28,016 | 16x | 149,616 | 48,459 |
| pattern | 128 | | not run: vectors_too_short | | | | | |
| vector | 256 | 1 | 55,331 | 41,289 | 14,042 | 32x | 149,616 | 48,459 |
| pattern | 256 | 4 | 37,249 | 26,619 | 10,630 | 48x | 5,573 | 46,512 |
| vector | 512 | 1 | 27,704 | 20,649 | 7,055 | 64x | 149,616 | 48,459 |
| pattern | 512 | 2 | 31,530 | 20,900 | 10,630 | 56x | 5,573 | 46,512 |
| vector | 1024 | 1 | 14,553 | 11,017 | 3,536 | 122x | 149,616 | 48,459 |
| pattern | 1024 | 1 | 31,530 | 20,900 | 10,630 | 56x | 5,573 | 46,512 |

Per pass, the vector decoder loads 74,808 values from memory by index; the pattern decoder loads none and instead re-orders 57,888 lanes inside registers.


## Published order against the smaller-puzzle order (144-qubit code)

Connections: 30,672 against 28,944 (0.944 of the published order's). BP passes on the 40 test cases: 2,551 against 2,450. The test cases are drawn separately for each order, so the pass counts here are a small sample; Phase 3 measured passes and failure rates on thousands of cases.

| Decoder | Vector length (bits) | Instructions per pass, published | Instructions per pass, smaller puzzle | Ratio | All test cases, published | All test cases, smaller puzzle | Ratio |
|---|---|---|---|---|---|---|---|
| plain | none | 1,883,977 | 1,779,039 | 0.944 | 4,868,794,294 | 4,417,907,129 | 0.907 |
| vector | 128 | 117,890 | 109,209 | 0.926 | 304,178,573 | 270,809,915 | 0.890 |
| vector | 256 | 59,716 | 55,331 | 0.927 | 154,085,419 | 137,212,655 | 0.890 |
| pattern | 256 | 39,217 | 37,249 | 0.950 | 101,169,727 | 92,324,810 | 0.913 |
| vector | 512 | 29,900 | 27,704 | 0.927 | 77,150,003 | 68,700,905 | 0.890 |
| pattern | 512 | 33,162 | 31,530 | 0.951 | 85,481,222 | 78,084,500 | 0.913 |
| vector | 1024 | 15,692 | 14,553 | 0.927 | 40,497,155 | 36,095,675 | 0.891 |
| pattern | 1024 | 33,162 | 31,530 | 0.951 | 85,481,222 | 78,084,500 | 0.913 |

Which kinds of instruction these are: `results/phase4_profile.md` (`scripts/phase4_profile.py`).

Generated by `scripts/phase4_run.py`.
