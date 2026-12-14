#!/bin/sh
# Time the retry decoder on a real RISC-V processor that has the vector extension (Linux).
#
# 1. Build the test program for the puzzle you want. On a computer with clang and the RISC-V
#    cross libraries (the result is one static program that can be copied to the board):
#
#        python scripts/retries_export.py retry_data.h --code bb72 --p 0.003
#        clang --target=riscv64-linux-gnu -march=rv64gcv -O2 -static -I riscv -I . \
#            riscv/bench_retry.c riscv/minsum_retry.c riscv/retry_marks.c -o bench_retry
#
#    (minsum_retry_torus.c is left out: no real processor has the custom instruction.
#    On the board itself, "clang -march=rv64gcv -O2 ..." with the same files also works.)
#
# 2. On the board:      sh board_timing.sh ./bench_retry > measured.txt
#
# 3. Back on the computer, compare with the estimate:
#        python scripts/board_compare.py measured.txt --puzzle bb72 --chip spacemit_x60 --ghz 1.6
#
# Every run first checks all answers against the reference (mismatches=0), so this also tests the
# decoder on real hardware. Keep the board otherwise idle; pin the program to one core if you can
# (for example: taskset -c 0 sh board_timing.sh ./bench_retry).
program=${1:-./bench_retry}
repeats=${2:-20}
for rule in one mixed; do
    for group in 1 2 4; do
        for blocks in 1 0; do   # one retry at a time, then as many side by side as fit
            "$program" slide "$rule" "$group" "$blocks" time all "$repeats"
        done
    done
done
