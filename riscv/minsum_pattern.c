/* Pattern-aware vector decoder: one edge class at a time.
 *
 * The puzzle is N shifted copies of a small piece (N = lanes, 72 for the
 * 144-qubit code). Totals are stored per fault class and messages per edge
 * class, N lanes each, so one vector operation handles one edge class for all
 * N copies at once. The only thing that differs between edge classes is a
 * fixed re-ordering of the lanes (a shift on the code's torus), done inside
 * the processor with a register permute. Nothing is looked up in memory by
 * index, and the description of the connections shrinks to a few kilobytes.
 *
 * All N lanes must fit in one register group, so the register group size
 * (LMUL) is chosen from the processor's vector length when the decoder is
 * created. The 16-bit totals need twice the group of the 8-bit messages.
 */
#if defined(__riscv_vector)
#include <riscv_vector.h>
#include <stdlib.h>
#include <string.h>

#include "minsum.h"

/* Two more decoders are made from this file by compiling it again:
 *   minsum_torus.c sets MS_TORUS: the lane re-ordering is one custom instruction;
 *   minsum_slide.c sets MS_SLIDE: the lane re-ordering is up to four standard slide instructions.
 * Neither needs the lane tables. */
#if defined(MS_TORUS)
#include "torus.h"
#define MS_KIND ms_torus_kind
#define MS_KIND_NAME "torus"
#define MS_GROUP ms_torus_group
#elif defined(MS_SLIDE)
#define MS_KIND ms_slide_kind
#define MS_KIND_NAME "slide"
#define MS_GROUP ms_slide_group
#else
#define MS_KIND ms_pattern_kind
#define MS_KIND_NAME "pattern"
#define MS_GROUP ms_pattern_group
#endif

struct ms_decoder {
    const ms_puzzle *p;
    int8_t *message;   /* edge_classes x lanes, in detector-lane order */
    int16_t *total;    /* col_classes x lanes */
    uint16_t *col_ptr; /* col_classes + 1: edge classes of each fault class */
    uint16_t *col_edge;
    int group; /* register group used for the 8-bit lanes: 1, 2 or 4 */
    uint8_t *column_mask; /* slides only: for each column step b, the lanes whose column wraps round */
    size_t mask_bytes;
};

#define LM m1
#define LMW m2
#define BN 8
#include "minsum_pattern_kernel.inc"
#define LM m2
#define LMW m4
#define BN 4
#include "minsum_pattern_kernel.inc"
#define LM m4
#define LMW m8
#define BN 2
#include "minsum_pattern_kernel.inc"

static ms_decoder *create(const ms_puzzle *p) {
    const size_t n = (size_t)p->lanes;
    int group = 0;
    if (lanes_fit_m1() >= n) group = 1;
    else if (lanes_fit_m2() >= n) group = 2;
    else if (lanes_fit_m4() >= n) group = 4;
    if (!group) return NULL; /* vectors too short for this code */
    ms_decoder *d = malloc(sizeof *d);
    d->p = p;
    d->group = group;
    d->message = malloc((size_t)p->edge_classes * n);
    d->total = malloc((size_t)p->col_classes * n * sizeof(int16_t));
    d->col_ptr = calloc((size_t)p->col_classes + 1, sizeof(uint16_t));
    d->col_edge = malloc((size_t)p->edge_classes * sizeof(uint16_t));
    for (int k = 0; k < p->edge_classes; k++) d->col_ptr[p->pc_col_class[k] + 1]++;
    for (int c = 0; c < p->col_classes; c++) d->col_ptr[c + 1] += d->col_ptr[c];
    uint16_t *next = malloc((size_t)p->col_classes * sizeof(uint16_t));
    memcpy(next, d->col_ptr, (size_t)p->col_classes * sizeof(uint16_t));
    for (int k = 0; k < p->edge_classes; k++) d->col_edge[next[p->pc_col_class[k]]++] = (uint16_t)k;
    free(next);
    d->column_mask = NULL;
    d->mask_bytes = (n + 7) / 8;
#ifdef MS_SLIDE
    const size_t columns = p->pc_torus[0] >> 24;
    d->column_mask = calloc(columns * d->mask_bytes, 1);
    for (size_t b = 1; b < columns; b++)
        for (size_t lane = 0; lane < n; lane++)
            if (lane % columns >= columns - b) d->column_mask[b * d->mask_bytes + lane / 8] |= (uint8_t)(1u << (lane % 8));
#endif
    return d;
}

static void decode(ms_decoder *d, const uint8_t *syndrome, int max_passes, uint8_t *guess, ms_result *result) {
    if (d->group == 1) decode_m1(d, syndrome, max_passes, guess, result);
    else if (d->group == 2) decode_m2(d, syndrome, max_passes, guess, result);
    else decode_m4(d, syndrome, max_passes, guess, result);
}

static size_t table_bytes(const ms_decoder *d) {
    const ms_puzzle *p = d->p;
    return (size_t)(p->row_classes + 1) * 2 + (size_t)p->edge_classes * (2 + 1) /* fault class, shift */
#if defined(MS_TORUS)
           + (size_t)p->shifts * (1 + 4)                                         /* opposite shift, instruction operand */
#elif defined(MS_SLIDE)
           + (size_t)p->shifts * (1 + 4) + (size_t)(p->pc_torus[0] >> 24) * d->mask_bytes /* and the wrap masks */
#else
           + (size_t)p->shifts * (1 + (size_t)p->lanes * 2)                      /* opposite shift, lane table */
#endif
           + (size_t)(p->col_classes + 1) * 2 + (size_t)p->edge_classes * 2      /* edge classes of each fault class */
           + (size_t)p->col_classes * 2;                                         /* starting confidences */
}

static size_t state_bytes(const ms_decoder *d) {
    return (size_t)d->p->edge_classes * (size_t)d->p->lanes + (size_t)d->p->col_classes * (size_t)d->p->lanes * 2;
}

int MS_GROUP(const ms_decoder *d) { return d->group; }

const ms_kind MS_KIND = {MS_KIND_NAME, create, decode, table_bytes, state_bytes};
#endif
