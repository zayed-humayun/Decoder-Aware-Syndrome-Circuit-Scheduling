/* Whole-number min-sum decoder for RISC-V: shared definitions.
 *
 * The arithmetic is defined by das/minsum.py (the Python reference). The
 * decoders in this folder must give exactly the same guess and the same number
 * of passes as that reference:
 *
 *   minsum_scalar.c    plain C, one connection at a time
 *   minsum_vector.c    RISC-V vectors, many detectors at a time (indexed loads)
 *   minsum_pattern.c   RISC-V vectors, one edge class at a time (uses the
 *                      puzzle's repeating pattern; no indexed loads from memory)
 *   minsum_slide.c     the same, with up to four standard slide instructions in
 *                      place of the general lane permute
 *   minsum_torus.c     the same, with the custom "torus rotate" instruction in
 *                      place of the general lane permute (needs a processor
 *                      or simulator that has the instruction)
 */
#ifndef MINSUM_H
#define MINSUM_H

#include <stddef.h>
#include <stdint.h>

#define MS_LIMIT 127 /* messages stay within -127..127 */

typedef struct {
    /* the whole puzzle, detector by detector */
    int rows, cols, edges, max_row, max_col;
    const uint32_t *row_ptr; /* rows + 1 entries */
    const uint16_t *col;     /* fault of each connection */
    const int16_t *llr;      /* starting confidence of each fault */
    /* the same puzzle as a small table (see das/pattern.py) */
    int lanes, row_classes, col_classes, edge_classes, shifts;
    const uint16_t *pc_row_ptr;     /* row_classes + 1: edge classes of each row class */
    const uint16_t *pc_col_class;   /* fault class of each edge class */
    const uint8_t *pc_shift;        /* shift number of each edge class */
    const uint8_t *pc_inverse;      /* shift number of the opposite shift */
    const uint16_t *pc_shift_table; /* shifts x lanes: where each lane comes from */
    const int16_t *pc_llr;          /* starting confidence of each fault class */
    const uint32_t *pc_torus;       /* per shift: the operand of the torus rotate instruction (torus.h) */
} ms_puzzle;

typedef struct {
    int passes;    /* passes used */
    int converged; /* 1 if the guess fits the observed detectors */
    /* instructions spent in the two halves of the passes (0 unless counting is on) */
    uint64_t count_check, count_fault;
} ms_result;

/* Set to 1 to read the processor's instruction counter around each half pass.
 * Only do this where the counter can be read (Spike with pk); elsewhere leave 0. */
extern int ms_count_instructions;

static inline uint64_t ms_instret(void) {
#if defined(__riscv)
    if (ms_count_instructions) {
        uint64_t value;
        __asm__ volatile("rdinstret %0" : "=r"(value));
        return value;
    }
#endif
    return 0;
}

typedef struct ms_decoder ms_decoder;
typedef struct {
    const char *name;
    ms_decoder *(*create)(const ms_puzzle *puzzle); /* NULL if this processor cannot run it */
    void (*decode)(ms_decoder *decoder, const uint8_t *syndrome, int max_passes, uint8_t *guess, ms_result *result);
    size_t (*table_bytes)(const ms_decoder *decoder); /* read-only tables describing the connections */
    size_t (*state_bytes)(const ms_decoder *decoder); /* messages and totals */
} ms_kind;

extern const ms_kind ms_scalar_kind;
#if defined(__riscv_vector)
extern const ms_kind ms_vector_kind;
extern const ms_kind ms_pattern_kind;
extern const ms_kind ms_slide_kind;
extern const ms_kind ms_torus_kind;
#endif

#endif
