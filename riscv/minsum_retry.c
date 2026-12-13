/* BP with retries: several retries side by side in the vector registers.
 *
 * The first BP run is the pattern-aware decoder of minsum_pattern.c (one edge
 * class per vector operation, N lanes) with one addition: every fault counts
 * how often its guess changed. If that run gets stuck, the faults that changed
 * most are ranked and retries from a fixed table are run (see retry.h).
 *
 * Retries side by side
 * --------------------
 * A register group that holds B x N lanes runs B retries at once. The lanes
 * are interleaved: lane = grid position x B + block. The N grid positions
 * are an l-by-m grid, row by row, so the B x N lanes form a grid of l rows and
 * m x B columns in which every block keeps its own column inside each of the m
 * column groups. A shift of the code's grid by (a, b) is then one rotation
 * of the wide grid by (a, b x B), the same for all blocks, so one rotation
 * (two to four slides, or the custom instruction) serves all B retries. No
 * retry reads another's lanes.
 *
 * All retries of a batch stop together at the first pass at which one of
 * them fits. minsum_retry_torus.c compiles this file again with the custom
 * "torus rotate" instruction in place of the slides, and minsum_rescue.c
 * compiles it again to add the rescue stage.
 */
#if defined(__riscv_vector)
#include <riscv_vector.h>
#include <stdlib.h>
#include <string.h>

#include "minsum.h"
#include "retry.h"

#if defined(MS_TORUS)
#include "torus.h"
#define RT_KIND rt_torus_kind
#define RT_KIND_NAME "retry-torus"
#elif defined(RT_RESCUE) /* minsum_rescue.c compiles this file again and adds the rescue stage */
#define RT_KIND rt_rescue_base_kind
#define RT_KIND_NAME "retry-slide"
#else
#define RT_KIND rt_slide_kind
#define RT_KIND_NAME "retry-slide"
#endif

/* One rotation of the wide grid as slides: lanes to move for the row part, and for the column part the
 * lanes to move down, the lanes to move up (for the columns that wrap round) and where their mask is. */
typedef struct {
    uint16_t rows, down, up, mask;
} rt_step;

/* How `blocks` puzzles share the lanes of a register group. */
typedef struct {
    size_t blocks, lanes; /* lanes = puzzle lanes x blocks */
    int group;            /* register group of the 8-bit lanes: 1, 2 or 4 */
    size_t mask_bytes;
    rt_step *step;       /* per shift */
    uint32_t *torus;     /* per shift: operand of the custom instruction on the wide grid */
    uint8_t *wrap;       /* per column step b: mask of the lanes whose column wraps round */
    uint8_t *block_mask; /* per block: mask of its lanes */
} rt_layout;

typedef struct {
    int passes;
    int fit; /* lowest block that fits, or -1 */
} rt_run;

/* What is needed to find the detectors of a fault through one edge class. */
typedef struct {
    uint32_t row; /* row class x wide lanes */
    uint8_t a, b; /* detector position = fault position + (a, b) on the grid */
} rt_edge;

typedef struct {
    uint16_t fault_class;
    uint8_t i, j; /* grid position of the fault's lane */
} rt_candidate;

struct rt_decoder {
    const ms_puzzle *p;
    const rt_plan *plan;
    rt_layout first, batch;
    int8_t *message;   /* edge classes x batch lanes */
    int16_t *total;    /* fault classes x batch lanes */
    uint8_t *flips;    /* fault classes x puzzle lanes: changes of each fault's guess in the first run */
    uint8_t *wide;     /* row classes x batch lanes: the detectors every block has to explain */
    uint8_t *spread;   /* batch lanes: the puzzle lane of each wide lane */
    uint16_t *col_ptr; /* fault classes + 1: edge classes of each fault class */
    uint16_t *col_edge;
    rt_edge *edge;
    unsigned grid_rows, grid_columns;
    uint16_t found[RT_MAX_CANDIDATES]; /* the ranked candidates, as fault numbers */
    rt_candidate candidate[RT_MAX_CANDIDATES];
    int batch_trial[RT_MAX_BLOCKS]; /* the retry in each block */
    uint8_t **changed;              /* detectors changed for the current batch */
    size_t changes;
};

#define LM m1
#define LMW m2
#define BN 8
#include "minsum_retry_kernel.inc"
#define LM m2
#define LMW m4
#define BN 4
#include "minsum_retry_kernel.inc"
#define LM m4
#define LMW m8
#define BN 2
#include "minsum_retry_kernel.inc"

static size_t lanes_of_group(int group) {
    return group == 1 ? rt_fit_m1() : group == 2 ? rt_fit_m2() : group == 4 ? rt_fit_m4() : 0;
}

static void clear_bytes(void *at, size_t bytes) {
    uint8_t *to = at;
    const vuint8m8_t zero = __riscv_vmv_v_x_u8m8(0, __riscv_vsetvlmax_e8m8());
    while (bytes) {
        const size_t vl = __riscv_vsetvl_e8m8(bytes);
        __riscv_vse8(to, zero, vl);
        to += vl;
        bytes -= vl;
    }
}

static void run(rt_decoder *d, const rt_layout *lay, size_t active, const uint8_t *syndrome, int max_passes,
                uint8_t *flips, int section, rt_run *out) {
    if (lay->group == 1) rt_run_m1(d, lay, active, syndrome, max_passes, flips, section, out);
    else if (lay->group == 2) rt_run_m2(d, lay, active, syndrome, max_passes, flips, section, out);
    else rt_run_m4(d, lay, active, syndrome, max_passes, flips, section, out);
}

/* The guess is always written N lanes at a time, so with the first run's register group. */
static void write_guess(const rt_decoder *d, const rt_layout *lay, size_t block, uint8_t *guess) {
    if (d->first.group == 1) rt_guess_m1(d, lay, block, guess);
    else if (d->first.group == 2) rt_guess_m2(d, lay, block, guess);
    else rt_guess_m4(d, lay, block, guess);
}

static void spread(rt_decoder *d, const uint8_t *syndrome) {
    if (d->batch.group == 1) rt_spread_m1(d, syndrome);
    else if (d->batch.group == 2) rt_spread_m2(d, syndrome);
    else rt_spread_m4(d, syndrome);
}

static void make_layout(rt_layout *lay, const ms_puzzle *p, size_t blocks, int group) {
    const size_t l = (p->pc_torus[0] >> 16) & 255, m = p->pc_torus[0] >> 24;
    lay->blocks = blocks;
    lay->lanes = (size_t)p->lanes * blocks;
    lay->group = group;
    lay->mask_bytes = (lay->lanes + 7) / 8;
    lay->step = malloc((size_t)p->shifts * sizeof(rt_step));
    lay->torus = malloc((size_t)p->shifts * sizeof(uint32_t));
    for (int s = 0; s < p->shifts; s++) {
        const size_t a = p->pc_torus[s] & 255, b = (p->pc_torus[s] >> 8) & 255;
        lay->step[s].rows = (uint16_t)(a * m * blocks);
        lay->step[s].down = (uint16_t)(b * blocks);
        lay->step[s].up = (uint16_t)((m - b) * blocks);
        lay->step[s].mask = (uint16_t)(b * lay->mask_bytes);
        lay->torus[s] = (uint32_t)(a | (b * blocks) << 8 | l << 16 | (m * blocks) << 24);
    }
    lay->wrap = calloc(m * lay->mask_bytes, 1);
    for (size_t b = 1; b < m; b++)
        for (size_t lane = 0; lane < lay->lanes; lane++)
            if (lane / blocks % m >= m - b) lay->wrap[b * lay->mask_bytes + lane / 8] |= (uint8_t)(1u << (lane % 8));
    lay->block_mask = calloc(blocks * lay->mask_bytes, 1);
    for (size_t lane = 0; lane < lay->lanes; lane++)
        lay->block_mask[lane % blocks * lay->mask_bytes + lane / 8] |= (uint8_t)(1u << (lane % 8));
}

static rt_decoder *create(const ms_puzzle *p, const rt_plan *plan, int group, int blocks) {
    const size_t n = (size_t)p->lanes;
    const size_t columns = p->pc_torus[0] >> 24;
    int first = 0;
    if (rt_fit_m1() >= n) first = 1;
    else if (rt_fit_m2() >= n) first = 2;
    else if (rt_fit_m4() >= n) first = 4;
    const size_t most = lanes_of_group(group) / n; /* retries that fit side by side */
    if (!first || !most || plan->candidates > RT_MAX_CANDIDATES || plan->first_passes > 255) return NULL;
    if (blocks == 0) blocks = (int)(most < RT_MAX_BLOCKS ? most : RT_MAX_BLOCKS);
    if ((size_t)blocks > most || blocks > RT_MAX_BLOCKS || columns * (size_t)blocks > 255) return NULL;

    rt_decoder *d = calloc(1, sizeof *d);
    d->p = p;
    d->plan = plan;
    d->grid_rows = (p->pc_torus[0] >> 16) & 255;
    d->grid_columns = (unsigned)columns;
    make_layout(&d->first, p, 1, first);
    make_layout(&d->batch, p, (size_t)blocks, group);
    const size_t wide = d->batch.lanes;
    d->message = malloc((size_t)p->edge_classes * wide);
    d->total = malloc((size_t)p->col_classes * wide * sizeof(int16_t));
    d->flips = malloc((size_t)p->col_classes * n);
    d->wide = malloc((size_t)p->row_classes * wide);
    d->spread = malloc(wide);
    for (size_t lane = 0; lane < wide; lane++) d->spread[lane] = (uint8_t)(lane / (size_t)blocks);

    d->col_ptr = calloc((size_t)p->col_classes + 1, sizeof(uint16_t));
    d->col_edge = malloc((size_t)p->edge_classes * sizeof(uint16_t));
    for (int k = 0; k < p->edge_classes; k++) d->col_ptr[p->pc_col_class[k] + 1]++;
    for (int c = 0; c < p->col_classes; c++) d->col_ptr[c + 1] += d->col_ptr[c];
    uint16_t *next = malloc((size_t)p->col_classes * sizeof(uint16_t));
    memcpy(next, d->col_ptr, (size_t)p->col_classes * sizeof(uint16_t));
    for (int k = 0; k < p->edge_classes; k++) d->col_edge[next[p->pc_col_class[k]]++] = (uint16_t)k;
    free(next);

    /* Row lane p of edge class k meets fault lane p + shift, so a fault's detector sits at fault lane - shift. */
    d->edge = malloc((size_t)p->edge_classes * sizeof(rt_edge));
    int most_edges = 0, most_assumed = 0;
    for (int row = 0; row < p->row_classes; row++)
        for (int k = p->pc_row_ptr[row]; k < p->pc_row_ptr[row + 1]; k++) {
            const uint32_t back = p->pc_torus[p->pc_inverse[p->pc_shift[k]]];
            d->edge[k].row = (uint32_t)((size_t)row * wide);
            d->edge[k].a = (uint8_t)(back & 255);
            d->edge[k].b = (uint8_t)((back >> 8) & 255);
        }
    for (int c = 0; c < p->col_classes; c++)
        if (d->col_ptr[c + 1] - d->col_ptr[c] > most_edges) most_edges = d->col_ptr[c + 1] - d->col_ptr[c];
    for (int t = 0; t < plan->trials; t++)
        if (plan->trial_ptr[t + 1] - plan->trial_ptr[t] > most_assumed) most_assumed = plan->trial_ptr[t + 1] - plan->trial_ptr[t];
    d->changed = malloc((size_t)blocks * (size_t)most_assumed * (size_t)most_edges * sizeof(uint8_t *));
    return d;
}

/* The candidates: the faults whose guess changed most often, most changes first, ties by fault number,
 * never a fault that did not change. A counting sort: two walks over the counters. */
static int rank_candidates(rt_decoder *d) {
    const ms_puzzle *p = d->p;
    const size_t faults = (size_t)p->col_classes * (size_t)p->lanes;
    const uint32_t limit = (uint32_t)d->plan->candidates;
    uint32_t place[256];
    memset(place, 0, sizeof place);
    for (size_t j = 0; j < faults; j++) place[d->flips[j]]++;
    uint32_t above = 0; /* faults with more changes than the count being looked at */
    for (int count = 255; count >= 1; count--) {
        const uint32_t here = place[count];
        place[count] = above;
        above += here;
    }
    for (size_t j = 0; j < faults; j++) {
        const unsigned count = d->flips[j];
        if (!count) continue;
        const uint32_t rank = place[count]++;
        if (rank < limit) d->found[rank] = (uint16_t)j;
    }
    const int found = (int)(above < limit ? above : limit);
    for (int r = 0; r < found; r++) {
        const unsigned lane = d->found[r] % (unsigned)p->lanes;
        d->candidate[r].fault_class = (uint16_t)(d->found[r] / (unsigned)p->lanes);
        d->candidate[r].i = (uint8_t)(lane / d->grid_columns);
        d->candidate[r].j = (uint8_t)(lane % d->grid_columns);
    }
    return found;
}

/* Assume the faults of retry `trial` in block `block`: change the detectors they set off. */
static void assume(rt_decoder *d, int trial, size_t block) {
    const rt_plan *plan = d->plan;
    const size_t blocks = d->batch.blocks;
    for (int i = plan->trial_ptr[trial]; i < plan->trial_ptr[trial + 1]; i++) {
        const rt_candidate *fault = &d->candidate[plan->rank[i]];
        for (int e = d->col_ptr[fault->fault_class]; e < d->col_ptr[fault->fault_class + 1]; e++) {
            const rt_edge *edge = &d->edge[d->col_edge[e]];
            unsigned row = fault->i + edge->a, column = fault->j + edge->b;
            if (row >= d->grid_rows) row -= d->grid_rows;
            if (column >= d->grid_columns) column -= d->grid_columns;
            uint8_t *cell = d->wide + edge->row + (size_t)(row * d->grid_columns + column) * blocks + block;
            *cell ^= 1;
            d->changed[d->changes++] = cell;
        }
    }
}

static uint32_t hash_candidates(const uint16_t *found, int count) {
    uint32_t value = 0x811C9DC5u;
    for (int r = 0; r < count; r++) {
        value = (value ^ (found[r] & 255u)) * 0x01000193u;
        value = (value ^ (uint32_t)(found[r] >> 8)) * 0x01000193u;
    }
    return value;
}

static void decode(rt_decoder *d, const uint8_t *syndrome, uint8_t *guess, rt_result *result) {
    const ms_puzzle *p = d->p;
    const rt_plan *plan = d->plan;
    const size_t n = (size_t)p->lanes, blocks = d->batch.blocks;
    rt_run done;

    rt_enter(RT_FIRST_SETUP);
    clear_bytes(d->message, (size_t)p->edge_classes * n);
    clear_bytes(d->flips, (size_t)p->col_classes * n);
    run(d, &d->first, 1, syndrome, plan->first_passes, d->flips, RT_FIRST_CHECK, &done);
    rt_enter(RT_FIRST_GUESS);
    write_guess(d, &d->first, 0, guess);
    memset(result, 0, sizeof *result);
    result->first_passes = done.passes;
    result->first_converged = result->converged = done.fit >= 0;
    result->winner = -1;
    if (done.fit >= 0) {
        rt_enter(RT_OUTSIDE);
        return;
    }

    rt_enter(RT_RANK);
    const int found = rank_candidates(d);
    result->candidates = found;
    rt_enter(RT_SPREAD);
    spread(d, syndrome);
    for (int trial = 0; trial < plan->trials;) {
        rt_enter(RT_BATCH_SETUP);
        size_t active = 0;
        d->changes = 0;
        for (; trial < plan->trials && active < blocks; trial++)
            if (plan->max_rank[trial] < found) {
                d->batch_trial[active] = trial;
                assume(d, trial, active++);
            }
        if (!active) break;
        clear_bytes(d->message, (size_t)p->edge_classes * d->batch.lanes);
        run(d, &d->batch, active, d->wide, plan->trial_passes, NULL, RT_BATCH_CHECK, &done);
        result->trials += (int)active;
        result->batches++;
        result->batch_passes += done.passes;
        if (done.fit >= 0) {
            rt_enter(RT_FINISH);
            const int winner = d->batch_trial[done.fit];
            write_guess(d, &d->batch, (size_t)done.fit, guess);
            for (int i = plan->trial_ptr[winner]; i < plan->trial_ptr[winner + 1]; i++)
                guess[d->found[plan->rank[i]]] ^= 1; /* add the assumed faults back */
            result->winner = winner;
            result->converged = 1;
            break;
        }
        rt_enter(RT_BATCH_SETUP);
        for (size_t i = 0; i < d->changes; i++) *d->changed[i] ^= 1; /* back to the observed detectors */
    }
    result->candidate_hash = hash_candidates(d->found, found);
    rt_enter(RT_OUTSIDE);
}

static size_t layout_bytes(const ms_puzzle *p, const rt_layout *lay) {
#if defined(MS_TORUS)
    return (size_t)p->shifts * 4 + lay->blocks * lay->mask_bytes; /* instruction operands, block masks */
#else
    return (size_t)p->shifts * sizeof(rt_step) + (size_t)(p->pc_torus[0] >> 24) * lay->mask_bytes + lay->blocks * lay->mask_bytes;
#endif
}

static size_t table_bytes(const rt_decoder *d) {
    const ms_puzzle *p = d->p;
    const rt_plan *plan = d->plan;
    return (size_t)(p->row_classes + 1) * 2 + (size_t)p->edge_classes * (2 + 1) /* fault class, shift */
           + (size_t)p->shifts                                                   /* opposite shift */
           + layout_bytes(p, &d->first) + layout_bytes(p, &d->batch)
           + (size_t)(p->col_classes + 1) * 2 + (size_t)p->edge_classes * 2     /* edge classes of each fault class */
           + (size_t)p->col_classes * 2                                         /* starting confidences */
           + (size_t)p->edge_classes * sizeof(rt_edge) + d->batch.lanes         /* detectors of a fault; lane spreading */
           + (size_t)(plan->trials + 1) * 2 + plan->trial_ptr[plan->trials] + (size_t)plan->trials; /* the plan */
}

static size_t state_bytes(const rt_decoder *d) {
    const ms_puzzle *p = d->p;
    const size_t wide = d->batch.lanes;
    return (size_t)p->edge_classes * wide + (size_t)p->col_classes * wide * 2 /* messages, totals */
           + (size_t)p->col_classes * (size_t)p->lanes                        /* change counters */
           + (size_t)p->row_classes * wide;                                   /* detectors of every block */
}

static int blocks_of(const rt_decoder *d) { return (int)d->batch.blocks; }
static int first_group(const rt_decoder *d) { return d->first.group; }

const rt_kind RT_KIND = {RT_KIND_NAME, create, decode, table_bytes, state_bytes, blocks_of, first_group};
#endif
