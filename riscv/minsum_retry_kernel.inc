/* BP passes for several puzzles side by side, for one register size.
 * Included several times by minsum_retry.c with:
 *   LM   register group for 8-bit lanes   (m1, m2 or m4)
 *   LMW  register group for 16-bit lanes  (m2, m4 or m8)
 *   BN   mask type number                 (8, 4 or 2)
 *
 * The arithmetic of a pass is that of minsum_pattern_kernel.inc. What is new:
 *   - the lanes hold `blocks` puzzles at once (lane = grid position x blocks + block);
 *   - the test "does the guess fit" is made for every block on its own;
 *   - optionally, every fault counts how often its guess changed (first BP run only).
 */
#define PASTE2_(a, b) a##b
#define PASTE2(a, b) PASTE2_(a, b)
#define PASTE3_(a, b, c) a##b##c
#define PASTE3(a, b, c) PASTE3_(a, b, c)

#define V8 PASTE3(vint8, LM, _t)
#define VU8 PASTE3(vuint8, LM, _t)
#define V16 PASTE3(vint16, LMW, _t)
#define VB PASTE3(vbool, BN, _t)
#define SETVL PASTE2(__riscv_vsetvl_e8, LM)
#define LOAD8 PASTE2(__riscv_vle8_v_i8, LM)
#define LOADU8 PASTE2(__riscv_vle8_v_u8, LM)
#define LOAD16 PASTE2(__riscv_vle16_v_i16, LMW)
#define LOAD16_STRIDED PASTE2(__riscv_vlse16_v_i16, LMW)
#define SPLAT8 PASTE2(__riscv_vmv_v_x_i8, LM)
#define SPLATU8 PASTE2(__riscv_vmv_v_x_u8, LM)
#define SPLAT16 PASTE2(__riscv_vmv_v_x_i16, LMW)
#define MASK_CLEAR PASTE2(__riscv_vmclr_m_b, BN)
#define LOAD_MASK PASTE2(__riscv_vlm_v_b, BN)

static size_t PASTE2(rt_fit_, LM)(void) { return PASTE2(__riscv_vsetvlmax_e8, LM)(); }

#ifndef MS_TORUS
/* Rotation of the wide grid with standard slides (see minsum_pattern_kernel.inc for the idea).
 * The lane counts of every shift are worked out once, when the decoder is made (rt_step). */
#define RT_ROTATE(NAME, TYPE, ELEMENT, LOAD)                                                             \
    static inline TYPE NAME(const ELEMENT *source, const rt_step *s, const uint8_t *masks, size_t vl) { \
        const size_t rows = s->rows, down = s->down;                                                     \
        if (!down) {                                                                                     \
            if (!rows) return LOAD(source, vl);                                                          \
            __asm__("" : "+r"(source));                                                                  \
            const TYPE in = LOAD(source, vl);                                                            \
            return __riscv_vslideup(__riscv_vslidedown(in, rows, vl), in, vl - rows, vl);                \
        }                                                                                                \
        const VB wraps = LOAD_MASK(masks + s->mask, vl);                                                 \
        if (!rows) {                                                                                     \
            __asm__("" : "+r"(source));                                                                  \
            const TYPE in = LOAD(source, vl);                                                            \
            return __riscv_vslideup_mu(wraps, __riscv_vslidedown(in, down, vl), in, s->up, vl);          \
        }                                                                                                \
        __asm__("" : "+r"(source));                                                                      \
        const TYPE in = LOAD(source, vl);                                                                \
        const TYPE turned = __riscv_vslideup(__riscv_vslidedown(in, rows, vl), in, vl - rows, vl);       \
        return __riscv_vslideup_mu(wraps, __riscv_vslidedown(turned, down, vl), turned, s->up, vl);      \
    }
RT_ROTATE(PASTE2(rt_rotate8_, LM), V8, int8_t, LOAD8)
RT_ROTATE(PASTE2(rt_rotate16_, LM), V16, int16_t, LOAD16)
#undef RT_ROTATE
#endif

/* BP passes on all blocks of a layout, until one of the first `active` blocks fits or the pass limit.
 * syndrome: row classes x lanes bytes. flips: fault classes x lanes counters, or NULL.
 * The caller has cleared the messages. section: RT_FIRST_CHECK or RT_BATCH_CHECK. */
static void PASTE2(rt_run_, LM)(rt_decoder *d, const rt_layout *lay, size_t active, const uint8_t *syndrome,
                                int max_passes, uint8_t *flips, int section, rt_run *out) {
    const ms_puzzle *p = d->p;
    const size_t n = lay->lanes;
    const size_t vl = SETVL(n); /* every block of every lane position in one register group */
    int8_t *message = d->message;
    int16_t *total = d->total;
    for (int c = 0; c < p->col_classes; c++) {
        /* Copy the starting confidence into every lane from a register. Left alone, the compiler reads it
         * from memory with a "stride 0" load, which the measured processors run one lane at a time. */
        long start = p->pc_llr[c];
        __asm__("" : "+r"(start));
        __riscv_vse16(total + (size_t)c * n, SPLAT16((int16_t)start, vl), vl);
    }

    for (int number = 1;; number++) {
        const size_t shift = number < 7 ? (size_t)number : 7;
        rt_enter(section);
        VB bad = MASK_CLEAR(vl); /* lanes with a detector that the guess does not explain */
        for (int row = 0; row < p->row_classes; row++) {
            const int first = p->pc_row_ptr[row], end = p->pc_row_ptr[row + 1];
            const VB observed = __riscv_vmsne(LOADU8(syndrome + (size_t)row * n, vl), 0, vl);
            VB sign = observed, parity = MASK_CLEAR(vl);
            V8 min1 = SPLAT8(MS_LIMIT, vl), min2 = min1;
            for (int k = first; k < end; k++) {
#if defined(MS_TORUS)
                V16 t = PASTE2(torus_rotate_i16, LMW)(LOAD16(total + (size_t)p->pc_col_class[k] * n, vl),
                                                      lay->torus[p->pc_shift[k]], vl);
#else
                V16 t = PASTE2(rt_rotate16_, LM)(total + (size_t)p->pc_col_class[k] * n, lay->step + p->pc_shift[k],
                                                 lay->wrap, vl);
#endif
                parity = __riscv_vmxor(parity, __riscv_vmslt(t, 0, vl), vl);
                V8 v = __riscv_vnclip(__riscv_vwsub_wv(t, LOAD8(message + (size_t)k * n, vl), vl), 0, __RISCV_VXRM_RDN, vl);
                v = __riscv_vmax(v, -MS_LIMIT, vl);
                __riscv_vse8(message + (size_t)k * n, v, vl);
                sign = __riscv_vmxor(sign, __riscv_vmslt(v, 0, vl), vl);
                V8 a = __riscv_vmax(v, __riscv_vrsub(v, 0, vl), vl);
                min2 = __riscv_vmin(min2, __riscv_vmax(min1, a, vl), vl);
                min1 = __riscv_vmin(min1, a, vl);
            }
            bad = __riscv_vmor(bad, __riscv_vmxor(parity, observed, vl), vl);
            for (int k = first; k < end; k++) {
                V8 v = LOAD8(message + (size_t)k * n, vl);
                VB negative = __riscv_vmslt(v, 0, vl);
                V8 a = __riscv_vmax(v, __riscv_vrsub(v, 0, vl), vl);
                V8 out8 = __riscv_vmerge(min1, min2, __riscv_vmseq(a, min1, vl), vl);
                out8 = __riscv_vsub(out8, __riscv_vsra(out8, shift, vl), vl);
                out8 = __riscv_vrsub_mu(__riscv_vmxor(sign, negative, vl), out8, out8, 0, vl);
                __riscv_vse8(message + (size_t)k * n, out8, vl);
            }
        }
        /* which block fits: none of its lanes is marked */
        long fit = -1;
        if (lay->blocks == 1) {
            if (!__riscv_vcpop(bad, vl)) fit = 0;
        } else {
            const uint8_t *mask = lay->block_mask;
            for (size_t block = 0; block < active; block++, mask += lay->mask_bytes)
                if (!__riscv_vcpop(__riscv_vmand(bad, LOAD_MASK(mask, vl), vl), vl)) {
                    fit = (long)block;
                    break;
                }
        }
        if (fit >= 0 || number > max_passes) {
            out->passes = number - 1;
            out->fit = (int)fit;
            return;
        }
        rt_enter(section + 1);
        for (int c = 0; c < p->col_classes; c++) {
            long start = p->pc_llr[c];
            __asm__("" : "+r"(start)); /* as above */
            V16 sum = SPLAT16((int16_t)start, vl);
            for (int i = d->col_ptr[c]; i < d->col_ptr[c + 1]; i++) {
                const int k = d->col_edge[i];
#if defined(MS_TORUS)
                V8 back = PASTE2(torus_rotate_i8, LM)(LOAD8(message + (size_t)k * n, vl),
                                                      lay->torus[p->pc_inverse[p->pc_shift[k]]], vl);
#else
                V8 back = PASTE2(rt_rotate8_, LM)(message + (size_t)k * n, lay->step + p->pc_inverse[p->pc_shift[k]],
                                                  lay->wrap, vl);
#endif
                sum = __riscv_vwadd_wv(sum, back, vl);
            }
            if (flips) { /* one more for every fault whose guess just changed */
                const VB changed = __riscv_vmxor(__riscv_vmslt(LOAD16(total + (size_t)c * n, vl), 0, vl),
                                                 __riscv_vmslt(sum, 0, vl), vl);
                const VU8 count = LOADU8(flips + (size_t)c * n, vl);
                __riscv_vse8(flips + (size_t)c * n, __riscv_vadd_mu(changed, count, count, 1, vl), vl);
            }
            __riscv_vse16(total + (size_t)c * n, sum, vl);
        }
    }
}

/* Copy the observed detectors into every block: wide lane L takes lane L / blocks. */
static void PASTE2(rt_spread_, LM)(rt_decoder *d, const uint8_t *syndrome) {
    const size_t n = (size_t)d->p->lanes, wide = d->batch.lanes;
    const size_t vl = SETVL(wide);
    const VU8 from = LOADU8(d->spread, vl);
    for (int row = 0; row < d->p->row_classes; row++) {
        const VU8 lanes = LOADU8(syndrome + (size_t)row * n, n);
        __riscv_vse8(d->wide + (size_t)row * wide, __riscv_vrgather(lanes, from, vl), vl);
    }
}

/* guess = 1 where the total of block `block` is negative. `lay` says how the totals are laid out. */
static void PASTE2(rt_guess_, LM)(const rt_decoder *d, const rt_layout *lay, size_t block, uint8_t *guess) {
    const size_t n = (size_t)d->p->lanes, wide = lay->lanes;
    const size_t vl = SETVL(n);
    const VU8 zero = SPLATU8(0, vl);
    for (int c = 0; c < d->p->col_classes; c++) {
        const int16_t *at = d->total + (size_t)c * wide + block;
        const V16 t = lay->blocks == 1 ? LOAD16(at, vl) : LOAD16_STRIDED(at, (ptrdiff_t)(lay->blocks * sizeof(int16_t)), vl);
        __riscv_vse8(guess + (size_t)c * n, __riscv_vmerge(zero, 1, __riscv_vmslt(t, 0, vl), vl), vl);
    }
}

#undef PASTE2_
#undef PASTE2
#undef PASTE3_
#undef PASTE3
#undef V8
#undef VU8
#undef V16
#undef VB
#undef SETVL
#undef LOAD8
#undef LOADU8
#undef LOAD16
#undef LOAD16_STRIDED
#undef SPLAT8
#undef SPLATU8
#undef SPLAT16
#undef MASK_CLEAR
#undef LOAD_MASK
#undef LM
#undef LMW
#undef BN
