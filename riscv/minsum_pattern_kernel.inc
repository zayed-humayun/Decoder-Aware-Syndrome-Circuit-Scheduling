/* One pass of the pattern-aware decoder for one register size.
 * Included several times by minsum_pattern.c with:
 *   LM   register group for 8-bit lanes   (m1, m2 or m4)
 *   LMW  register group for 16-bit lanes  (m2, m4 or m8)
 *   BN   mask type number                 (8, 4 or 2)
 */
#define PASTE2_(a, b) a##b
#define PASTE2(a, b) PASTE2_(a, b)
#define PASTE3_(a, b, c) a##b##c
#define PASTE3(a, b, c) PASTE3_(a, b, c)

#define V8 PASTE3(vint8, LM, _t)
#define V16 PASTE3(vint16, LMW, _t)
#define VU16 PASTE3(vuint16, LMW, _t)
#define VB PASTE3(vbool, BN, _t)
#define SETVL PASTE2(__riscv_vsetvl_e8, LM)
#define LOAD8 PASTE2(__riscv_vle8_v_i8, LM)
#define LOADU8 PASTE2(__riscv_vle8_v_u8, LM)
#define LOAD16 PASTE2(__riscv_vle16_v_i16, LMW)
#define LOADU16 PASTE2(__riscv_vle16_v_u16, LMW)
#define SPLAT8 PASTE2(__riscv_vmv_v_x_i8, LM)
#define SPLAT16 PASTE2(__riscv_vmv_v_x_i16, LMW)
#define MASK_CLEAR PASTE2(__riscv_vmclr_m_b, BN)

static size_t PASTE2(lanes_fit_, LM)(void) { return PASTE2(__riscv_vsetvlmax_e8, LM)(); }

#ifdef MS_SLIDE
/* The same lane re-ordering with standard instructions only: a rotation of the rows is two slides,
 * a rotation inside every row is two more, the second one under a mask of the lanes that wrap round.
 * `word` is the shift as torus.h packs it; masks[b] marks the lanes whose column is >= m - b.
 *
 * A slide cannot write over its own input, so the result changes register with every rotation. Each of
 * the four cases therefore loads the lanes itself (the empty assembly lines stop the compiler from
 * merging the loads), which lets every case finish in the same register without an extra copy. */
#define SLIDE_ROTATE(NAME, TYPE, ELEMENT, LOAD)                                                          \
    static inline TYPE NAME(const ELEMENT *source, uint32_t word, const uint8_t *masks, size_t mask_bytes, size_t vl) { \
        const size_t a = word & 255, b = (word >> 8) & 255, m = word >> 24;                              \
        if (!b) {                                                                                        \
            if (!a) return LOAD(source, vl);                                                             \
            __asm__("" : "+r"(source));                                                                  \
            const TYPE in = LOAD(source, vl);                                                            \
            return __riscv_vslideup(__riscv_vslidedown(in, a * m, vl), in, vl - a * m, vl);              \
        }                                                                                                \
        const VB wraps = PASTE2(__riscv_vlm_v_b, BN)(masks + b * mask_bytes, vl);                        \
        if (!a) {                                                                                        \
            __asm__("" : "+r"(source));                                                                  \
            const TYPE in = LOAD(source, vl);                                                            \
            return __riscv_vslideup_mu(wraps, __riscv_vslidedown(in, b, vl), in, m - b, vl);             \
        }                                                                                                \
        __asm__("" : "+r"(source));                                                                      \
        const TYPE in = LOAD(source, vl);                                                                \
        const TYPE rows = __riscv_vslideup(__riscv_vslidedown(in, a * m, vl), in, vl - a * m, vl);       \
        return __riscv_vslideup_mu(wraps, __riscv_vslidedown(rows, b, vl), rows, m - b, vl);             \
    }
SLIDE_ROTATE(PASTE2(slide_rotate8_, LM), V8, int8_t, LOAD8)
SLIDE_ROTATE(PASTE2(slide_rotate16_, LM), V16, int16_t, LOAD16)
#undef SLIDE_ROTATE
#endif

static void PASTE2(decode_, LM)(ms_decoder *d, const uint8_t *syndrome, int max_passes, uint8_t *guess, ms_result *result) {
    const ms_puzzle *p = d->p;
    const size_t n = (size_t)p->lanes;
    const size_t vl = SETVL(n); /* all lanes of a class in one register group */
    int8_t *message = d->message;
    int16_t *total = d->total;
    memset(message, 0, (size_t)p->edge_classes * n);
    for (int c = 0; c < p->col_classes; c++) __riscv_vse16(total + (size_t)c * n, SPLAT16(p->pc_llr[c], vl), vl);
    result->count_check = result->count_fault = 0;

    for (int number = 1;; number++) {
        const size_t shift = number < 7 ? (size_t)number : 7;
        unsigned long unsatisfied = 0;
        uint64_t t0 = ms_instret();
        for (int row = 0; row < p->row_classes; row++) {
            const int first = p->pc_row_ptr[row], end = p->pc_row_ptr[row + 1];
            const VB observed = __riscv_vmsne(LOADU8(syndrome + (size_t)row * n, vl), 0, vl);
            VB sign = observed, parity = MASK_CLEAR(vl);
            V8 min1 = SPLAT8(MS_LIMIT, vl), min2 = min1;
            for (int k = first; k < end; k++) {
                /* the fault class's totals, moved so that lane p sits at detector lane p */
#if defined(MS_TORUS)
                V16 t = PASTE2(torus_rotate_i16, LMW)(LOAD16(total + (size_t)p->pc_col_class[k] * n, vl),
                                                      p->pc_torus[p->pc_shift[k]], vl);
#elif defined(MS_SLIDE)
                V16 t = PASTE2(slide_rotate16_, LM)(total + (size_t)p->pc_col_class[k] * n, p->pc_torus[p->pc_shift[k]],
                                                    d->column_mask, d->mask_bytes, vl);
#else
                VU16 from = LOADU16(p->pc_shift_table + (size_t)p->pc_shift[k] * n, vl);
                V16 t = __riscv_vrgather(LOAD16(total + (size_t)p->pc_col_class[k] * n, vl), from, vl);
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
            unsatisfied += __riscv_vcpop(__riscv_vmxor(parity, observed, vl), vl);
            for (int k = first; k < end; k++) {
                V8 v = LOAD8(message + (size_t)k * n, vl);
                VB negative = __riscv_vmslt(v, 0, vl);
                V8 a = __riscv_vmax(v, __riscv_vrsub(v, 0, vl), vl);
                V8 out = __riscv_vmerge(min1, min2, __riscv_vmseq(a, min1, vl), vl);
                out = __riscv_vsub(out, __riscv_vsra(out, shift, vl), vl);
                out = __riscv_vrsub_mu(__riscv_vmxor(sign, negative, vl), out, out, 0, vl);
                __riscv_vse8(message + (size_t)k * n, out, vl);
            }
        }
        uint64_t t1 = ms_instret();
        result->count_check += t1 - t0;
        if (unsatisfied == 0 || number > max_passes) {
            result->passes = number - 1;
            result->converged = (unsatisfied == 0);
            break;
        }
        for (int c = 0; c < p->col_classes; c++) {
            /* Copy the starting confidence into every lane from a register. Left alone, the compiler reads it
             * from memory with a "stride 0" load, which the measured processors run one lane at a time. */
            long start = p->pc_llr[c];
            __asm__("" : "+r"(start));
            V16 sum = SPLAT16((int16_t)start, vl);
            for (int i = d->col_ptr[c]; i < d->col_ptr[c + 1]; i++) {
                const int k = d->col_edge[i];
                /* the messages, moved back so that lane q sits at fault lane q */
#if defined(MS_TORUS)
                V8 back = PASTE2(torus_rotate_i8, LM)(LOAD8(message + (size_t)k * n, vl),
                                                      p->pc_torus[p->pc_inverse[p->pc_shift[k]]], vl);
                sum = __riscv_vwadd_wv(sum, back, vl);
#elif defined(MS_SLIDE)
                V8 back = PASTE2(slide_rotate8_, LM)(message + (size_t)k * n, p->pc_torus[p->pc_inverse[p->pc_shift[k]]],
                                                     d->column_mask, d->mask_bytes, vl);
                sum = __riscv_vwadd_wv(sum, back, vl);
#else
                VU16 from = LOADU16(p->pc_shift_table + (size_t)p->pc_inverse[p->pc_shift[k]] * n, vl);
                sum = __riscv_vwadd_wv(sum, __riscv_vrgatherei16(LOAD8(message + (size_t)k * n, vl), from, vl), vl);
#endif
            }
            __riscv_vse16(total + (size_t)c * n, sum, vl);
        }
        result->count_fault += ms_instret() - t1;
    }
    for (int j = 0; j < p->cols; j++) guess[j] = total[j] < 0;
}

#undef PASTE2_
#undef PASTE2
#undef PASTE3_
#undef PASTE3
#undef V8
#undef V16
#undef VU16
#undef VB
#undef SETVL
#undef LOAD8
#undef LOADU8
#undef LOAD16
#undef LOADU16
#undef SPLAT8
#undef SPLAT16
#undef MASK_CLEAR
#undef LM
#undef LMW
#undef BN
