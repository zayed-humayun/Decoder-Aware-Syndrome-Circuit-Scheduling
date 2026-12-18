# Decoder-Aware Syndrome Circuit Scheduling

**A simple, fast error decoder for quantum computers, written for small RISC-V vector chips, made accurate by a
"rescue" step, plus a better gate order that makes it faster.**

![How many mistakes the rescue step removes](results/rescue_study.png)

## The idea in 30 seconds

- Qubits make mistakes. A quantum computer has to find and undo them all the time.
- It does this with *check* measurements. When something goes wrong, some checks *raise an alarm*.
- A normal computer program, the **decoder**, looks at the alarms and works out which mistakes happened.
- The decoder has to be **right** (a wrong answer destroys the stored data) and **fast** (new alarms arrive every round).
- The usual accurate decoder (**BP+OSD**) ends with a heavy maths step (solving a big system of equations). That step
  is slow and hard to put on a small chip.
- **This project** builds a decoder that only repeats one simple step, using small whole numbers (8-bit). Then:
  1. It makes the decoder more accurate with **retries** and a **rescue** step.
  2. It finds a **gate order** (the order of operations in the check circuit) that makes the decoder's job smaller.
  3. It writes the whole decoder for **RISC-V vector chips** and measures how fast it is.

## Words used in this README

| Word | Meaning |
|---|---|
| **Code** | A way of storing a few qubits safely inside many physical qubits. Used here: IBM's codes with 72, 144 and 288 data qubits. Each stores 12 qubits. |
| **Check** | A small circuit that compares a few data qubits. Each check touches 6 data qubits. |
| **Alarm** | A check result that changed from the round before. Alarms mean a mistake happened nearby. |
| **Decoder** | The program that reads the alarms and says which mistakes happened. |
| **Run** | One simulated test: random mistakes are put into the circuit for several rounds of checks (6 rounds on the 72-qubit code, 12 on the 144, 18 on the 288), then the decoder tries to explain the alarms. |
| **Error rate** | How often each operation goes wrong. Here 0.003 (3 in 1,000) for every gate, measurement, reset and waiting qubit, unless said otherwise. |
| **Mistake / failure** | The decoder's answer is wrong, missing, or (when there is a time limit) too late. |
| **Pass** | One step of the decoder: every possible mistake and every alarm swap numbers that say how likely each mistake is. |
| **Stuck** | After all its passes, the decoder's guess still does not explain every alarm. |
| **Puzzle size** | How many links there are between possible mistakes and alarms. A smaller puzzle means less work per pass. |
| **Fooled by N faults** | The smallest number of mistakes that can corrupt the data without raising any alarm. Bigger is safer. |
| **Gate order** | The order in which each check does its 6 gates. It changes the puzzle the decoder gets. |
| **BP+OSD** | The standard accurate decoder. It uses a heavy maths step at the end. |
| **Relay-BP** | IBM's newest decoder (2025). Like ours, it uses no heavy maths step. |

## How the decoder works

The decoder has three stages. Most runs finish in stage 1.

| Stage | When it runs | What it does |
|---|---|---|
| **1. First try** | Every run | Up to 100 passes of *min-sum belief propagation*. Every number is an 8-bit whole number (from -127 to 127), which a small chip handles easily. It stops as soon as its guess explains every alarm. |
| **2. Retries** | When stage 1 is stuck (about 1 run in 8 on the 144-qubit code) | Take the mistakes the decoder was least sure about, assume one or a few of them happened, and decode again (up to 60 passes). A fixed list holds 100 such retries of 1 to 10 assumed mistakes (on the 72-qubit code: 50 retries of 1 mistake each). The chip runs several at the same time: 7 on the 144-qubit code. The first retry that explains every alarm is the answer. |
| **3. Rescue** | When every retry failed | Each failed attempt still has a guess that explains almost every alarm. On the 144-qubit code a failed guess usually leaves only about 20 of 936 alarms unexplained. Rescue decodes just those leftover alarms again (up to 3 times). If that works, the failed guess plus the fix explain everything, and that is the answer. Rescue stops at the first fix that works. Trying every fix and keeping the most likely one makes slightly fewer mistakes but takes 3 to 11 times longer, so the results below use the first fix. |

- **Where each stage comes from:** stage 1 is standard. Stage 2 follows BP-SF (Wang, Li and Mueller,
  arXiv:2507.00254), built again from scratch here. Stage 3 is the "Rescue A" idea from
  [bpsf-rescue](https://github.com/zayed-humayun/bpsf-rescue), rebuilt for this decoder.
- **Rescue can also start early:** right after stage 1 gets stuck, instead of waiting for all 100 retries to fail.
  This helps when there is a time limit (see Result 2).
- **Two copies of everything:** every stage is written twice, in Python (`das/retry.py`, `das/rescue.py`) and in C
  with RISC-V vector instructions (`riscv/`). The two give exactly the same answers, bit for bit.

## Results

### Result 1: rescue removes many of the decoder's mistakes, and more on bigger codes

Mistakes with no time limit, IBM's gate order. Every decoder decoded exactly the same runs. Fewer is better.

| Code | Runs | Our decoder (stages 1 and 2) | **Our decoder with rescue** | Same extra time spent on more retries instead | BP+OSD (heavy maths) | IBM's Relay-BP (best of 5) |
|---|---:|---:|---:|---:|---:|---:|
| 72 qubits | 100,000 | 1,625 | **1,548** | 1,532 | 1,792 | 1,552 |
| 144 qubits | 20,000 | 68 | **25** | 33 | 50 | 11 |
| 288 qubits | 8,000 | 46 | **0** | 18 | 1 | 0 |
| 144 qubits, error rate 0.004 | 4,000 | 198 | **54** | - | 102 | 22 |

What this shows:

- **Rescue cuts mistakes:** 68 down to 25 on the 144-qubit code, and 46 down to 0 on the 288-qubit code.
- **It beats simply doing more retries** on the bigger codes (25 against 33, and 0 against 18). On the 72-qubit
  code it does not (1,548 against 1,532). There, 224 runs got stuck. Rescue answered all 224, but only 77 answers
  were right and 147 were wrong.
- **It beats BP+OSD** on the 144-qubit code (25 against 50) and ties on the 288-qubit code (0 against 1).
  On the 72-qubit code our BP+OSD scored a bit worse than the published BP+OSD figure, so no win is claimed there.
- **IBM's Relay-BP is still better on the 144-qubit code** (11 against 25). It ties with ours on the 72- and
  288-qubit codes.
- **0 mistakes in 8,000 runs** does not mean the real rate is zero. It means it is very likely below 4 in 10,000.

Details: `results/rescue_study.md`, `results/rescue_288.md`, `results/compare_bposd.md`, `results/compare_relay.md`.

### Result 2: started early, rescue also helps when time is short

144-qubit code, IBM's gate order, 20,000 runs. A run counts as a mistake if it is wrong or not finished in time.
Times are estimates for the SpacemiT A100 RISC-V chip.

| Time allowed per decode | Our decoder | With rescue started early |
|---|---:|---:|
| 10 ms | 482 | 443 |
| 20 ms | 226 | 139 |
| 50 ms | 107 | 62 |
| No limit | 68 | 49 |

- The average decode also gets shorter: 2.22 ms becomes 2.00 ms.
- **Why it works:** right after stage 1 gets stuck, one rescue attempt solves 1,456 of the 2,406 stuck runs
  (1 of them wrongly). Giving stage 1 the same number of extra passes instead solves only 628.
- **It also works on the 288-qubit code:** with about 60 ms allowed, 204 mistakes become 38 out of 8,000.
- **It does not work on the 72-qubit code.** There, mistakes go up (1,625 to 1,841), because a quick rescue answer
  is wrong about 1 time in 4 on that small code.

Details: `results/rescue_early.md`.

### Result 3: a better gate order makes the decoder 15% faster with the same accuracy

Each check does one gate with each of its 6 neighbouring data qubits (numbered 0 to 5), one gate per step, over
7 steps. In one step it rests. The *gate order* says which neighbour comes at which step. All X checks use the
same order, and all Z checks use the same order.

| Step | 1 | 2 | 3 | 4 | 5 | 6 | 7 |
|---|---|---|---|---|---|---|---|
| IBM's order, X checks | rest | 1 | 4 | 3 | 5 | 0 | 2 |
| IBM's order, Z checks | 3 | 5 | 0 | 1 | 2 | 4 | rest |
| **New order, X checks** | rest | 5 | 1 | 4 | 2 | 3 | 0 |
| **New order, Z checks** | 3 | 0 | 5 | 1 | 4 | 2 | rest |

**How the new order was found:**
1. All 936 valid orders as short as IBM's were checked. Some give the decoder a 5.5% smaller puzzle (9,936 links
   against IBM's 10,512 on the 144-qubit code). But they are easier to fool than IBM's order, so they make more
   mistakes.
2. A search started from two such orders and tried every small change to them (moving or swapping one gate step).
   For each change, it checked whether the puzzle stayed small and whether the order was as hard to fool as IBM's.
3. The best one was tested with the full decoder on many runs.

**Results on the 144-qubit code** (decode times estimated for the SpacemiT A100):

| | IBM's order | New order |
|---|---:|---:|
| Puzzle size (links) | 10,512 | 9,936 (5.5% smaller) |
| Fooled by | 10 faults | 10 faults |
| Mistakes in 40,000 runs | 144 | 155 (too close to tell apart) |
| Average decode time | 2.25 ms | 1.90 ms (15% faster) |
| Time limit needed to keep mistakes at 5% | 6.24 ms | 5.37 ms (14% shorter) |
| Mistakes at error rate 0.004 | 4.95% (of 4,000 runs) | 3.98% (of 20,000 runs) |

- **Why it is faster:** each pass is cheaper (34 µs against 36 µs), and stage 1 needs fewer passes (31 against 35
  on average).
- **What does not work:** orders where checks rest in the middle of the round make about twice as many mistakes.
  A qubit that waits picks up extra errors.
- **Earlier finding:** with very little time (1 ms per decode on the 144-qubit code), even the plain smaller-puzzle
  order beats IBM's (34.9% of runs late or wrong, against 43.8%).

Details: `results/orders_search_144.md`, `results/time_limits.md`, `results/orders_search.md`, `results/orders_grade.md`.

### Result 4: the whole decoder runs on a RISC-V vector chip

- **Vector instructions help a lot.** One pass takes 16 to 120 times fewer instructions than plain C.
- **Using the code's repeating pattern** removes the need for lookup tables in memory, and makes the remaining
  tables 30 times smaller.
- **Retries run side by side.** One set of vector instructions runs several retries at once (14 on the 72-qubit
  code, 7 on the 144-qubit code).
- **Speed (estimated):** on the SpacemiT A100 (1024-bit vectors, 2.1 GHz), one decode of the 144-qubit code takes
  2.2 ms on average, and one pass takes about 36 µs.
- **Rescue is built for RISC-V too** (`riscv/minsum_rescue.c`). On 636 simulated decodes it gave exactly the Python
  answer every time. Its measured cost is 85% to 100% of what the time estimates assumed.
- **A new instruction idea:** a proposed "torus rotate" instruction would make the decoder 1.6 to 2.2 times faster on
  three of four chips tested. It exists only in the simulator, and its speed is a guess.

Details: `results/riscv_decoder.md`, `results/timing.md`, `results/retries_riscv.md`, `results/rescue_riscv.md`.

## What is new and what is not

- **Not new (other people's work used here):**
  - IBM's codes and check circuit (Bravyi et al., Nature 2024).
  - The retry method (BP-SF, arXiv:2507.00254).
  - Other decoders without a heavy maths step, such as IBM's Relay-BP (2025).
  - Related ideas: decoding what a failed attempt leaves over (arXiv:2004.11199); restarting BP after fixing some
    bits (arXiv:2312.10950, arXiv:2511.13281, arXiv:2610.16375); circuit tuning tools (PropHunt).
- **A small new twist:** BP-SF throws failed retries away. Rescue keeps each failed retry's guess and fixes what it
  leaves over. It is a cheap add-on to BP-SF, not a new decoder. A literature search found no paper doing this,
  but a search can miss papers that use other words.
- **Built here:**
  - The 8-bit decoder and its RISC-V vector versions, with all three stages.
  - The grading of all 936 gate orders.
  - The link between gate order and decode time, and the new faster gate order.
  - Fair tests of rescue against spending the same time on more retries, at three code sizes and with time limits.

## How the results were checked

- **119 automated tests** (`python -m pytest -q`). The RISC-V tests skip themselves when the compiler or simulator is
  missing.
- **Bit for bit:** the RISC-V decoders give exactly the Python decoder's answers on every stored case.
- **Repeatable:** every rescue experiment first reproduces the earlier mistake counts exactly.
- **Every rescue answer is checked:** it must explain all the alarms of its run.
- **Same runs for everyone:** BP+OSD and Relay-BP decoded exactly the stored runs. The script stops if a run does not
  match.
- **The new gate order was tested twice,** on two separate batches of 20,000 runs. Both batches show it is faster.

## Limits

- **All times are estimates.** Everything ran in simulators (QEMU and Spike). Instruction counts are exact; times use
  instruction costs measured on real chips. Nothing was timed on a real board.
- **Too slow for the fastest quantum computers.** About 180 µs per round of checks on the 144-qubit code;
  superconducting qubits need about 1 µs. It fits slower machines (trapped ions, neutral atoms), or serves as a
  design study.
- **Relay-BP is more accurate on the 144-qubit code** (11 against 25 mistakes). BP+OSD and Relay-BP were run with
  their published settings, not tuned further.
- **Not everything was built for RISC-V.** The RISC-V rescue stage was built only for IBM's gate order, on the 72- and
  144-qubit codes. The 288-qubit code has no RISC-V build; its times are the 144-qubit times scaled up.
- **Few settings for the larger tests.** Two error rates (0.003 and 0.004, the second on the 144-qubit code only),
  and only 8,000 runs for the 288-qubit code.
- **The new gate order has been tested on the 144-qubit code only,** and without rescue. It finds 10- and 11-fault
  sets that fool the decoder more often than IBM's order does (52 against 12 in 12,000 tries), so at lower error
  rates it may do worse. That has not been measured.

## How to run it

Install the Python packages, then run the tests:

```bash
pip install -r requirements.txt
```

```bash
python -m pytest -q
```

Simulate 20,000 runs of the 144-qubit code with IBM's gate order (about 8 minutes on 4 cores):

```bash
python scripts/time_limits.py run --code bb144 --layout native --orders published --shots 10000
```

Add the rescue stage, at the end and started early:

```bash
python scripts/rescue_study.py run --code bb144 --orders published
```

```bash
python scripts/rescue_early.py run --code bb144 --orders published
```

The 288-qubit code:

```bash
python scripts/rescue_288.py run --shots 4000
```

Compare with BP+OSD and with IBM's Relay-BP on the same runs:

```bash
python scripts/compare_bposd.py run --code bb144
```

```bash
python scripts/compare_relay.py run --code bb144
```

Test the new gate order (about 8 minutes per 20,000 runs), then write its report:

```bash
python scripts/orders_search_144.py run --orders "searched 3" --layout native --shots 10000
```

```bash
python scripts/orders_search_144.py report
```

The rescue stage on RISC-V: build and export the test cases, check them in QEMU, then time them in Spike. This needs
clang with the RISC-V target and QEMU; the last step also needs Spike.

```bash
python scripts/rescue_riscv.py export --code bb144
```

```bash
python scripts/rescue_riscv.py check --code bb144
```

```bash
python scripts/rescue_riscv.py price --code bb144 --bits 1024
```

Each script lists its commands at the top of the file, and has a `report` command that writes its tables to
`results/`. `python scripts/rescue_plot.py` draws the figure at the top.

## What is in each folder

| Folder | What it holds |
|---|---|
| `das/` | The Python library: the codes, check circuits, gate orders, the decoder (`minsum.py`), retries (`retry.py`), rescue (`rescue.py`) and time estimates (`cost.py`) |
| `riscv/` | The decoder in C with RISC-V vector instructions, its test programs, and the proposed new instruction for the Spike simulator |
| `scripts/` | The experiments and their helpers, named by topic (for example `rescue_study.py`); each experiment writes a report to `results/` |
| `results/` | The reports (`.md`, mostly named after the script that writes them), the figures, and the stored runs behind them |
| `tests/` | The automated tests |
| `data/` | Instruction costs measured on real RISC-V chips; circuits from PropHunt |
