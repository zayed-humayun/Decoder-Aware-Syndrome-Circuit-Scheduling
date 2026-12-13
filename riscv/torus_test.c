/* Checks the torus rotate instruction against plain C, for every shift of two grids.
 * Run under Spike with the extension:  spike --extlib=libtorus.so --extension=torus ... pk torus_test */
#include <stdio.h>
#include <string.h>

#include "torus.h"

static int8_t in8[256], out8[256];
static int16_t in16[256], out16[256];

static int check(unsigned l, unsigned m) {
    const size_t n = l * m;
    int bad = 0, tried = 0;
    if (__riscv_vsetvlmax_e16m8() < n) return -1; /* the grid does not fit */
    for (size_t p = 0; p < n; p++) {
        in8[p] = (int8_t)(p * 7 + 3);
        in16[p] = (int16_t)(p * 301 + 11);
    }
    for (unsigned a = 0; a < l; a++) {
        for (unsigned b = 0; b < m; b++) {
            const unsigned long step = torus_step(a, b, l, m);
            memset(out8, 0, sizeof out8);
            memset(out16, 0, sizeof out16);
            if (__riscv_vsetvlmax_e8m1() >= n)
                __riscv_vse8_v_i8m1(out8, torus_rotate_i8m1(__riscv_vle8_v_i8m1(in8, n), step, n), n);
            else if (__riscv_vsetvlmax_e8m2() >= n)
                __riscv_vse8_v_i8m2(out8, torus_rotate_i8m2(__riscv_vle8_v_i8m2(in8, n), step, n), n);
            else
                __riscv_vse8_v_i8m4(out8, torus_rotate_i8m4(__riscv_vle8_v_i8m4(in8, n), step, n), n);
            if (__riscv_vsetvlmax_e16m2() >= n)
                __riscv_vse16_v_i16m2(out16, torus_rotate_i16m2(__riscv_vle16_v_i16m2(in16, n), step, n), n);
            else if (__riscv_vsetvlmax_e16m4() >= n)
                __riscv_vse16_v_i16m4(out16, torus_rotate_i16m4(__riscv_vle16_v_i16m4(in16, n), step, n), n);
            else
                __riscv_vse16_v_i16m8(out16, torus_rotate_i16m8(__riscv_vle16_v_i16m8(in16, n), step, n), n);
            for (size_t p = 0; p < n; p++) {
                const size_t from = ((p / m + a) % l) * m + (p % m + b) % m;
                bad += out8[p] != in8[from];
                bad += out16[p] != in16[from];
            }
            tried++;
        }
    }
    printf("grid=%ux%u shifts=%d wrong_lanes=%d\n", l, m, tried, bad);
    return bad;
}

int main(void) {
    int bad = 0, ran = 0;
    const unsigned grids[][2] = {{6, 6}, {12, 6}, {9, 6}, {15, 3}, {5, 1}};
    for (size_t g = 0; g < sizeof grids / sizeof grids[0]; g++) {
        const int result = check(grids[g][0], grids[g][1]);
        if (result < 0) {
            printf("grid=%ux%u skipped: vectors too short\n", grids[g][0], grids[g][1]);
            continue;
        }
        bad += result;
        ran++;
    }
    printf("status=%s grids=%d\n", bad ? "wrong" : "ok", ran);
    return bad != 0;
}
