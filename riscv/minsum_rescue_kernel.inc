/* The rescue stage: the pieces that work on one register size.
 * Included several times by minsum_rescue.c, like minsum_retry_kernel.inc, with LM, LMW and BN.
 *
 * Kept guesses and leftovers are stored as one bit per lane (a mask register written to memory): lane =
 * grid position x blocks + block, as in the retry decoder. Only instructions with a measured price are
 * used (data/rvv_timings.json), so that the stage can be priced like the rest of the decoder.
 */
#define PASTE2_(a, b) a##b
#define PASTE2(a, b) PASTE2_(a, b)
#define PASTE3_(a, b, c) a##b##c
#define PASTE3(a, b, c) PASTE3_(a, b, c)

#define V8 PASTE3(vint8, LM, _t)
#define VU8 PASTE3(vuint8, LM, _t)
#define VB PASTE3(vbool, BN, _t)
#define SETVL PASTE2(__riscv_vsetvl_e8, LM)
#define LOADU8 PASTE2(__riscv_vle8_v_u8, LM)
#define LOAD16 PASTE2(__riscv_vle16_v_i16, LMW)
#define SPLAT8 PASTE2(__riscv_vmv_v_x_i8, LM)
#define LOAD_MASK PASTE2(__riscv_vlm_v_b, BN)

/* One bit per lane -> one byte per lane (1 or 0), for `rows` rows of the layout's lanes. */
static void PASTE2(rs_bytes_, LM)(const rt_layout *lay, const uint8_t *bits, int rows, int8_t *bytes) {
    const size_t n = lay->lanes, vl = SETVL(n);
    const V8 zero = SPLAT8(0, vl);
    for (int row = 0; row < rows; row++)
        __riscv_vse8(bytes + (size_t)row * n, __riscv_vmerge(zero, 1, LOAD_MASK(bits + (size_t)row * lay->mask_bytes, vl), vl), vl);
}

/* The guess of every block as one bit per lane: 1 where the fault's total is negative. */
static void PASTE2(rs_signs_, LM)(const rt_decoder *d, const rt_layout *lay, uint8_t *bits) {
    const size_t n = lay->lanes, vl = SETVL(n);
    for (int c = 0; c < d->p->col_classes; c++)
        __riscv_vsm(bits + (size_t)c * lay->mask_bytes, __riscv_vmslt(LOAD16(d->total + (size_t)c * n, vl), 0, vl), vl);
}

/* What guesses leave unexplained, one bit per detector lane: one sweep over the detectors.
 * guesses: fault classes x lanes bytes (1: the fault is in the guess). puzzle: row classes x lanes bytes,
 * the detectors the guesses had to explain. A detector is left if an odd number of its faults are guessed
 * and it did not fire, or an even number and it did. */
static void PASTE2(rs_left_, LM)(const rt_decoder *d, const rt_layout *lay, const int8_t *guesses, const uint8_t *puzzle, uint8_t *left) {
    const ms_puzzle *p = d->p;
    const size_t n = lay->lanes, vl = SETVL(n);
    for (int row = 0; row < p->row_classes; row++) {
        VB odd = __riscv_vmsne(LOADU8(puzzle + (size_t)row * n, vl), 0, vl);
        for (int k = p->pc_row_ptr[row]; k < p->pc_row_ptr[row + 1]; k++) {
            const V8 guessed = PASTE2(rt_rotate8_, LM)(guesses + (size_t)p->pc_col_class[k] * n, lay->step + p->pc_shift[k], lay->wrap, vl);
            odd = __riscv_vmxor(odd, __riscv_vmsne(guessed, 0, vl), vl);
        }
        __riscv_vsm(left + (size_t)row * lay->mask_bytes, odd, vl);
    }
}

/* 1 if two kept leftovers differ: block `block_a` of `a` against block `block_b` of `b` (bits, the same layout).
 * block_lanes: the lanes of one block. */
static int PASTE2(rs_differ_, LM)(const rt_layout *lay, int rows, size_t block_lanes, const uint8_t *a, size_t block_a,
                                  const uint8_t *b, size_t block_b) {
    const size_t n = lay->lanes, vl = SETVL(n), bytes = lay->mask_bytes;
    const VB mine = LOAD_MASK(lay->block_mask + block_a * bytes, vl);
    for (int row = 0; row < rows; row++) {
        const VB bits_a = LOAD_MASK(a + (size_t)row * bytes, vl), bits_b = LOAD_MASK(b + (size_t)row * bytes, vl);
        if (block_a == block_b) {
            if (__riscv_vcpop(__riscv_vmand(__riscv_vmxor(bits_a, bits_b, vl), mine, vl), vl)) return 1;
        } else { /* move b's block onto a's lanes first */
            const V8 zero = SPLAT8(0, vl);
            const V8 lanes_a = __riscv_vmerge(zero, 1, bits_a, vl);
            V8 lanes_b = __riscv_vmerge(zero, 1, bits_b, vl);
            lanes_b = block_b > block_a ? __riscv_vslidedown(lanes_b, block_b - block_a, vl)
                                        : __riscv_vslideup(zero, lanes_b, block_a - block_b, vl);
            if (__riscv_vcpop(__riscv_vmand(__riscv_vmseq(lanes_a, lanes_b, vl), mine, vl), vl) != block_lanes) return 1;
        }
    }
    return 0;
}

/* The puzzle of a batch of chains: block k has to explain the leftover kept in block at[k] of from[k]
 * (bits, in the batch's lanes). A leftover moves from block to block by one slide of its lanes. */
static void PASTE2(rs_compose_, LM)(const rt_decoder *d, size_t active, const uint8_t *const *from, const uint8_t *at, uint8_t *puzzle) {
    const rt_layout *lay = &d->batch;
    const size_t n = lay->lanes, vl = SETVL(n), bytes = lay->mask_bytes;
    const V8 zero = SPLAT8(0, vl);
    for (int row = 0; row < d->p->row_classes; row++) {
        V8 out = zero;
        for (size_t k = 0; k < active; k++) {
            const V8 lanes = __riscv_vmerge(zero, 1, LOAD_MASK(from[k] + (size_t)row * bytes, vl), vl);
            const VB mine = LOAD_MASK(lay->block_mask + k * bytes, vl);
            if (at[k] == k) out = __riscv_vmerge(out, lanes, mine, vl);
            else if (at[k] > k) out = __riscv_vslidedown_mu(mine, out, lanes, at[k] - k, vl);
            else out = __riscv_vslideup_mu(mine, out, lanes, k - at[k], vl);
        }
        __riscv_vse8((int8_t *)puzzle + (size_t)row * n, out, vl);
    }
}

/* A leftover kept in the first run's lanes, copied into every block of the batch's lanes (bits again). */
static void PASTE2(rs_widen_, LM)(const rt_decoder *d, const uint8_t *lone, uint8_t *wide) {
    const size_t n = (size_t)d->p->lanes, vl = SETVL(d->batch.lanes);
    const VU8 from = LOADU8(d->spread, vl);
    const V8 zero = SPLAT8(0, vl);
    for (int row = 0; row < d->p->row_classes; row++) {
        const V8 lanes = __riscv_vmerge(zero, 1, LOAD_MASK(lone + (size_t)row * d->first.mask_bytes, n), n);
        __riscv_vsm(wide + (size_t)row * d->batch.mask_bytes, __riscv_vmsne(__riscv_vrgather(lanes, from, vl), 0, vl), vl);
    }
}

#undef PASTE2_
#undef PASTE2
#undef PASTE3_
#undef PASTE3
#undef V8
#undef VU8
#undef VB
#undef SETVL
#undef LOADU8
#undef LOAD16
#undef SPLAT8
#undef LOAD_MASK
#undef LM
#undef LMW
#undef BN
