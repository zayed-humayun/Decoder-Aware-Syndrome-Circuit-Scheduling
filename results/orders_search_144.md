# A better gate order for the 144-qubit code

Made by `scripts/orders_search_144.py report`. Error rate 0.003, the chip decoder as built (first run of up to 100 passes, then
the 'mixed' table of 100 retries, 7 side by side), decode times on the SpacemiT A100 (1024-bit vectors, 2.1 GHz) from
each order's own prices (`scripts/stage_prices.py`). A *failure* is a wrong or missing answer. *Fooled by N faults*: the
smallest set of faults found that the decoder cannot tell from no error (an upper bound, 4 rounds).

## In short

- **Searched:** 36 orders one layer-step away from two starting orders (the smaller-puzzle order and the order repaired on the 72-qubit code). 35 of them keep the smaller puzzle (9,936 connections against IBM's 10,512, 5.5% fewer); they and the two starting orders were tested for how easily they are fooled.
- **Found:** `-514230/305142-`, one step from the smaller-puzzle order. Its checks rest only at the ends of the round, as in IBM's order, so it runs in IBM's 8-step layout. The runner-up of that kind, `-251403/031425-`, is very likely a mirror image of it (same puzzle size and loop counts, and the same numbers of stuck runs and failures), so it is not counted as a second result.
- **As accurate as IBM's:** over two batches of 20,000 runs each, IBM's order fails on 144 of 40,000, the new one on 155 (ratio 1.08 (0.86 to 1.35): cannot tell apart).
- **Faster:** mean decode 2.25 ms against 1.90 ms (15% faster, 95% range 11% to 19%); the time limit that keeps failures at 5% is 14% shorter (6.24 ms against 5.37 ms). Each pass is a little cheaper (smaller puzzle) and the first run needs fewer passes.
- **At error rate 0.004 it fails less often than IBM's:** 3.98% of 20,000 runs against 4.95% of 4,000 (ratio 0.80 (0.69 to 0.94)), and decodes 23% faster on average.
- **Orders that rest in the middle of the round lose:** the two best of those on the fooling test fail on 158 and 135 of 20,000 runs against IBM's 68, because a resting check qubit collects waiting errors.
- **Fooling, closer look (6,000 tries per experiment):** both are fooled by 10 faults at the least; the new order turns up a set of 10 or 11 faults more often (52 against 12 of 12,000 tries), so at lower error rates than tested here it may fall behind.

## 1. The screen

Each candidate changes one CNOT layer of the X checks and one of the Z checks (a move or a swap of layers) and keeps
every check of a type alike, so the decoder's pattern is kept. All were built in the common layout (CNOT layers, then
one measure step), which allows a rest anywhere. *Tries finding 12 or fewer*: share of 1,200 tries (600 per experiment)
that found a fooling set of 12 faults or fewer.

| order (X / Z) | from | checks rest | fooled by | tries finding 12 or fewer | connections |
|---|---|---|---:|---:|---:|
| `-143502/350124-` | IBM (published), its own layout | ends only | 11 | 1.2% | 10,512 |
| `-143502/350124-` | IBM (published), common layout | ends only | 11 | 1.2% | 10,512 |
| `-051423/051423-` | smaller puzzle (the time-limit study) | ends only | 9 | 8.8% | 9,936 |
| `40-1523/0524-31` | repaired on bb72 | mid-round | 11 | 0.6% | 9,936 |
| `30-1425/2514-30` | repaired on bb72 | mid-round | 11 | 0.8% | 9,936 |
| `30-2514/1425-30` | repaired on bb72 | mid-round | 11 | 1.2% | 9,936 |
| `-514230/305142-` | smaller puzzle | ends only | 11 | 1.4% | 9,936 |
| `30-5214/15423-0` | repaired on bb72 | mid-round | 10 | 1.4% | 9,936 |
| `40-5123/05423-1` | smaller puzzle | mid-round | 11 | 1.5% | 9,936 |
| `30-2514/1524-30` | repaired on bb72 | mid-round | 11 | 1.5% | 9,936 |
| `30-5124/14523-0` | repaired on bb72 | mid-round | 11 | 1.7% | 9,936 |
| `-251403/031425-` | smaller puzzle | ends only | 11 | 1.8% | 9,936 |
| `304152-/-524130` | repaired on bb72 | ends only | 10 | 1.8% | 9,936 |

Shown: the 8 best of the 37 tested, then the next that rest only at the ends. Taken further: the two best that rest mid-round (`40-1523/0524-31`, `30-1425/2514-30`) and the two best that rest only at the ends, run in IBM's own layout.

## 2. The chip decoder, first batch

20,000 runs each (10,000 per experiment), waiting errors at full strength, seed 0 (the runs of the time-limit study for the first three).

| order | layout | failures | against IBM | first-run passes | mean decode | limit for 5% | limit for 1% |
|---|---|---:|---:|---:|---:|---:|---:|
| IBM (published) | native | 68 | 1.00 (0.71 to 1.40) | 35.5 | 2.22 ms | 6.23 ms | 22.10 ms |
| smaller puzzle (the time-limit study) | native | 90 | 1.32 (0.97 to 1.81) | 32.4 | 2.02 ms | 5.62 ms | 24.37 ms |
| repaired on bb72 (the time-limit study) | common | 144 | 2.12 (1.59 to 2.82) | 37.8 | 2.77 ms | 7.15 ms | 50.86 ms |
| searched 1 (40-1523/0524-31) | common | 158 | 2.32 (1.75 to 3.09) | 38.0 | 2.85 ms | 7.07 ms | 58.98 ms |
| searched 2 (30-1425/2514-30) | common | 135 | 1.99 (1.48 to 2.66) | 37.4 | 2.71 ms | 6.75 ms | 45.11 ms |
| searched 3 (-514230/305142-) | native | 68 | 1.00 (0.71 to 1.40) | 31.1 | 1.82 ms | 5.27 ms | 17.28 ms |
| searched 4 (-251403/031425-) | native | 68 | 1.00 (0.71 to 1.40) | 31.2 | 1.91 ms | 5.37 ms | 20.99 ms |

*Limit for 5%*: the shortest time limit at which at most 5% of runs are late or wrong.

## 3. Checks on the best order

IBM's order against `-514230/305142-`. Ranges: 95%, failures from the usual interval on the ratio, times from
400 resamples of the runs.

| test | runs (each) | IBM fails | new fails | ratio | mean decode, new / IBM | limit for 5%, new / IBM |
|---|---:|---:|---:|---:|---:|---:|
| first batch (seed 0) | 20,000 | 68 | 68 | 1.00 (0.71 to 1.40) | 0.82 (0.77 to 0.87) | 0.84 (0.81 to 0.88) |
| second batch (seed 1) | 20,000 | 76 | 87 | 1.14 (0.84 to 1.56) | 0.87 (0.81 to 0.94) | 0.85 (0.83 to 0.89) |
| both batches | 40,000 | 144 | 155 | 1.08 (0.86 to 1.35) | 0.85 (0.81 to 0.88) | 0.86 (0.83 to 0.88) |
| weak waiting errors (x0.1) | 20,000 | 9 | 14 | 1.56 (0.67 to 3.59) | 0.90 (0.86 to 0.96) | 0.91 (0.89 to 0.93) |
| error rate 0.004 | 4,000 / 20,000 | 198 | 796 | 0.80 (0.69 to 0.94) | 0.77 (0.71 to 0.84) | - (too close to the failures without a limit) |

The runs at error rate 0.004 and with weak waiting errors for IBM's order are those of the time-limit study (same seed; 4,000 runs
at 0.004). At 0.004 both orders fail on 4% to 5% of runs even without a time limit, so no limit for 5% is given.

### Fooling, closer look

6,000 tries per experiment (12,000 in all), 4 rounds, seed 0. Sets found, by number of faults:

| order | fooled by | 10 | 11 | 12 | tries finding 12 or fewer |
|---|---:|---:|---:|---:|---:|
| IBM (published) | 10 | 1 | 11 | 106 | 1.0% |
| `-514230/305142-` | 10 | 5 | 47 | 115 | 1.4% |

## 4. Price per pass on the chip

From Spike logs of each order's own puzzle (`scripts/stage_prices.py`), SpacemiT A100, X experiment. Every exported
puzzle was checked bit for bit against the Python reference in QEMU (0 mismatches).

| order | first-run pass | pass of a batch of retries |
|---|---:|---:|
| IBM (published) | 35.8 µs | 108.2 µs |
| searched 1 (`40-1523/0524-31`) | 34.1 µs | 102.9 µs |
| searched 2 (`30-1425/2514-30`) | 33.1 µs | 99.4 µs |
| searched 3 (`-514230/305142-`) | 34.1 µs | 102.7 µs |
| searched 4 (`-251403/031425-`) | 34.1 µs | 102.9 µs |

Command line, e.g.: `python scripts/stage_prices.py --code bb144 --sx=-514230 --sz=305142- --layout native --p 0.003 --w 1 --bits 1024 --workers 1 --basis X --out results/orders_search_144/pricing/searched-3_X`

## Limits

- One code (144 qubits), one error rate for the main test, the chip decoder as built; the rescue stage of the rescue study was not run on the new order.
- The new order is as accurate as IBM's within the measurement (two batches); a difference of up to about a third either way cannot be ruled out.
- The search was small: one layer-step around two starting orders, all checks of a type alike. Fooling numbers are upper bounds.
- At lower error rates the larger number of 10- and 11-fault fooling sets may make the new order fail more often than IBM's; not measured.
- Times are from the simulated chip (Spike prices), not a real board.
