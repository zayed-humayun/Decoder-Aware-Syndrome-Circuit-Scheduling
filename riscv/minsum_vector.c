/* Ordinary vector decoder: many detectors (or faults) at a time.
 *
 * The puzzle is stored "slot by slot": slot k holds the k-th connection of
 * every detector, so one vector holds the same slot of many detectors. Reading
 * the faults' totals needs an indexed load from memory (a "gather") for every
 * vector, in both halves of a pass. Short detectors are padded with a dummy
 * connection that never changes the result.
 */
#if defined(__riscv_vector)
#include <riscv_vector.h>
#include <stdlib.h>
#include <string.h>

#include "minsum.h"

#define DUMMY_TOTAL 16000 /* a very confident "did not happen" */

struct ms_decoder {
    const ms_puzzle *p;
    int width, col_width;
    uint16_t *row_offset; /* width x rows: byte offset of the fault's total */
    uint16_t *col_index;  /* col_width x cols: where the fault's messages are */
    int8_t *message;      /* width x rows, plus one zero byte for padding */
    int16_t *total;       /* cols, plus the dummy */
    size_t tables, state;
};

static ms_decoder *create(const ms_puzzle *p) {
    const size_t rows = (size_t)p->rows, cols = (size_t)p->cols;
    const size_t width = (size_t)p->max_row, col_width = (size_t)p->max_col;
    if (width * rows + 1 > 65535 || (cols + 1) * 2 > 65535) return NULL; /* 16-bit indices */
    ms_decoder *d = malloc(sizeof *d);
    d->p = p;
    d->width = (int)width;
    d->col_width = (int)col_width;
    d->row_offset = malloc(width * rows * sizeof(uint16_t));
    d->col_index = malloc(col_width * cols * sizeof(uint16_t));
    d->message = malloc(width * rows + 1);
    d->total = malloc((cols + 1) * sizeof(int16_t));
    int *filled = calloc(cols, sizeof(int));
    for (size_t k = 0; k < width; k++)
        for (size_t r = 0; r < rows; r++) d->row_offset[k * rows + r] = (uint16_t)(cols * 2);
    for (size_t s = 0; s < col_width; s++)
        for (size_t j = 0; j < cols; j++) d->col_index[s * cols + j] = (uint16_t)(width * rows);
    for (size_t r = 0; r < rows; r++) {
        for (uint32_t e = p->row_ptr[r]; e < p->row_ptr[r + 1]; e++) {
            const size_t k = e - p->row_ptr[r], j = p->col[e];
            d->row_offset[k * rows + r] = (uint16_t)(j * 2);
            d->col_index[(size_t)filled[j]++ * cols + j] = (uint16_t)(k * rows + r);
        }
    }
    free(filled);
    d->tables = width * rows * sizeof(uint16_t) + col_width * cols * sizeof(uint16_t);
    d->state = width * rows + 1 + (cols + 1) * sizeof(int16_t);
    return d;
}

static void decode(ms_decoder *d, const uint8_t *syndrome, int max_passes, uint8_t *guess, ms_result *result) {
    const ms_puzzle *p = d->p;
    const size_t rows = (size_t)p->rows, cols = (size_t)p->cols;
    int8_t *message = d->message;
    int16_t *total = d->total;
    memset(message, 0, (size_t)d->width * rows + 1);
    memcpy(total, p->llr, cols * sizeof(int16_t));
    total[cols] = DUMMY_TOTAL;
    result->count_check = result->count_fault = 0;

    for (int number = 1;; number++) {
        const size_t shift = number < 7 ? (size_t)number : 7;
        unsigned long unsatisfied = 0;
        uint64_t t0 = ms_instret();
        for (size_t r = 0; r < rows;) {
            const size_t vl = __riscv_vsetvl_e8m1(rows - r);
            const vbool8_t observed = __riscv_vmsne_vx_u8m1_b8(__riscv_vle8_v_u8m1(syndrome + r, vl), 0, vl);
            vbool8_t sign = observed, parity = __riscv_vmclr_m_b8(vl);
            vint8m1_t min1 = __riscv_vmv_v_x_i8m1(MS_LIMIT, vl), min2 = min1;
            for (int k = 0; k < d->width; k++) {
                const size_t at = (size_t)k * rows + r;
                vuint16m2_t offset = __riscv_vle16_v_u16m2(d->row_offset + at, vl);
                vint16m2_t t = __riscv_vluxei16_v_i16m2(total, offset, vl); /* gather */
                parity = __riscv_vmxor_mm_b8(parity, __riscv_vmslt_vx_i16m2_b8(t, 0, vl), vl);
                vint16m2_t wide = __riscv_vwsub_wv_i16m2(t, __riscv_vle8_v_i8m1(message + at, vl), vl);
                vint8m1_t v = __riscv_vnclip_wx_i8m1(wide, 0, __RISCV_VXRM_RDN, vl);
                v = __riscv_vmax_vx_i8m1(v, -MS_LIMIT, vl);
                __riscv_vse8_v_i8m1(message + at, v, vl);
                sign = __riscv_vmxor_mm_b8(sign, __riscv_vmslt_vx_i8m1_b8(v, 0, vl), vl);
                vint8m1_t a = __riscv_vmax_vv_i8m1(v, __riscv_vrsub_vx_i8m1(v, 0, vl), vl);
                min2 = __riscv_vmin_vv_i8m1(min2, __riscv_vmax_vv_i8m1(min1, a, vl), vl);
                min1 = __riscv_vmin_vv_i8m1(min1, a, vl);
            }
            unsatisfied += __riscv_vcpop_m_b8(__riscv_vmxor_mm_b8(parity, observed, vl), vl);
            for (int k = 0; k < d->width; k++) {
                const size_t at = (size_t)k * rows + r;
                vint8m1_t v = __riscv_vle8_v_i8m1(message + at, vl);
                vbool8_t negative = __riscv_vmslt_vx_i8m1_b8(v, 0, vl);
                vint8m1_t a = __riscv_vmax_vv_i8m1(v, __riscv_vrsub_vx_i8m1(v, 0, vl), vl);
                vint8m1_t out = __riscv_vmerge_vvm_i8m1(min1, min2, __riscv_vmseq_vv_i8m1_b8(a, min1, vl), vl);
                out = __riscv_vsub_vv_i8m1(out, __riscv_vsra_vx_i8m1(out, shift, vl), vl);
                out = __riscv_vrsub_vx_i8m1_mu(__riscv_vmxor_mm_b8(sign, negative, vl), out, out, 0, vl);
                __riscv_vse8_v_i8m1(message + at, out, vl);
            }
            r += vl;
        }
        uint64_t t1 = ms_instret();
        result->count_check += t1 - t0;
        if (unsatisfied == 0 || number > max_passes) {
            result->passes = number - 1;
            result->converged = (unsatisfied == 0);
            break;
        }
        message[(size_t)d->width * rows] = 0; /* what padded slots of a fault read */
        for (size_t j = 0; j < cols;) {
            const size_t vl = __riscv_vsetvl_e8m1(cols - j);
            vint16m2_t sum = __riscv_vle16_v_i16m2(p->llr + j, vl);
            for (int s = 0; s < d->col_width; s++) {
                vuint16m2_t index = __riscv_vle16_v_u16m2(d->col_index + (size_t)s * cols + j, vl);
                sum = __riscv_vwadd_wv_i16m2(sum, __riscv_vluxei16_v_i8m1(message, index, vl), vl); /* gather */
            }
            __riscv_vse16_v_i16m2(total + j, sum, vl);
            j += vl;
        }
        result->count_fault += ms_instret() - t1;
    }
    for (size_t j = 0; j < cols; j++) guess[j] = total[j] < 0;
}

static size_t table_bytes(const ms_decoder *d) { return d->tables; }
static size_t state_bytes(const ms_decoder *d) { return d->state; }

const ms_kind ms_vector_kind = {"vector", create, decode, table_bytes, state_bytes};
#endif
