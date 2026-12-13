/* BP with retries for RISC-V vectors: shared definitions.
 *
 * What the decoder does is defined by das/retry.py (decode_with_plan and
 * batched_pick, the Python reference):
 *
 *   1. Run the whole-number min-sum decoder (BP) and count, for every fault,
 *      how often its guess changed from one pass to the next.
 *   2. If BP got stuck, rank the faults that changed most (the candidates).
 *   3. Run retries from a fixed table (the plan). A retry assumes a few
 *      candidates happened and runs BP again on what is left. Several retries
 *      run side by side in the same vector registers, one batch after the other.
 *   4. A batch stops at the first pass at which one of its retries fits; that
 *      retry's guess, with the assumed faults added back, is the answer.
 *
 * minsum_retry.c         lanes re-ordered with standard slide instructions
 * minsum_retry_torus.c   lanes re-ordered with the custom "torus rotate" instruction
 */
#ifndef RETRY_H
#define RETRY_H

#include <stddef.h>
#include <stdint.h>

#include "minsum.h"

#define RT_MAX_CANDIDATES 64
#define RT_MAX_BLOCKS 32

/* The fixed table of retries. */
typedef struct {
    const char *name;
    int trials;                /* retries in the table */
    const uint16_t *trial_ptr; /* trials + 1: where each retry's candidates start in `rank` */
    const uint8_t *rank;       /* the candidates each retry assumes, by rank (0 = changed most) */
    const uint8_t *max_rank;   /* per retry: its largest rank (the retry is skipped if there is no such candidate) */
    int candidates;            /* how many candidates are ranked */
    int first_passes;          /* pass limit of the first BP run */
    int trial_passes;          /* pass limit of a retry */
} rt_plan;

/* Where the instructions of a decode go. */
enum {
    RT_OUTSIDE,     /* not in a decode */
    RT_FIRST_SETUP, /* clearing the messages and counters */
    RT_FIRST_CHECK, /* first BP run, detectors' half of a pass (and the test whether the guess fits) */
    RT_FIRST_FAULT, /* first BP run, faults' half of a pass (and the counting of changed guesses) */
    RT_FIRST_GUESS, /* writing out BP's own guess */
    RT_RANK,        /* ranking the candidates */
    RT_SPREAD,      /* copying the observed detectors into every block */
    RT_BATCH_SETUP, /* a batch's assumed faults: changing detectors, clearing messages, changing them back */
    RT_BATCH_CHECK, /* retries, detectors' half of a pass for all blocks (and the test of every block) */
    RT_BATCH_FAULT, /* retries, faults' half of a pass for all blocks */
    RT_FINISH,      /* writing out the winning retry's guess */
    /* the rescue stage (rescue.h, minsum_rescue.c); the retry decoders above never enter these */
    RT_KEEP_FIRST,    /* keeping a lone run's guess: one bit per fault */
    RT_KEEP_BATCH,    /* keeping the guesses of a batch: one bit per fault and block */
    RT_LEFT_LONE,     /* what a lone guess leaves unexplained: one sweep over the detectors */
    RT_LEFT_BATCH,    /* what the guesses of a batch leave unexplained: one sweep over the detectors for all blocks */
    RT_LONE_SETUP,    /* a lone chain: its leftover as the puzzle, clearing the messages */
    RT_LONE_CHECK,    /* a lone chain, detectors' half of a pass */
    RT_LONE_FAULT,    /* a lone chain, faults' half of a pass */
    RT_CHAINS_SETUP,  /* a batch of chains: their leftovers side by side as the puzzle, clearing the messages */
    RT_CHAINS_CHECK,  /* a batch of chains, detectors' half of a pass for all blocks */
    RT_CHAINS_FAULT,  /* a batch of chains, faults' half of a pass for all blocks */
    RT_WIDEN,         /* copying the first run's leftover into the lanes of a batch */
    RT_SEEN,          /* has a chain had this leftover before? */
    RT_RESCUE_FINISH, /* writing out the answer of the chain that fits */
    RT_SECTIONS
};

typedef struct {
    int first_passes;    /* passes of the first BP run */
    int first_converged; /* 1 if BP's own guess fits */
    int candidates;      /* candidates found (0 if BP solved the puzzle itself) */
    int trials;          /* retries started */
    int batches;         /* batches run */
    int batch_passes;    /* passes of all batches added up (one pass serves every block) */
    int winner;          /* number in the plan of the retry that fit, or -1 */
    int converged;       /* 1 if the final guess fits */
    uint32_t candidate_hash;
} rt_result;

/* Where a decode's work goes. rt_enter(section) reads a counter and books everything since the last call
 * under the section that was running. rt_counting chooses the counter:
 *   0  nothing is read
 *   1  the processor's instruction counter (Spike with pk)
 *   2  a clock, in nanoseconds (a real processor running Linux) */
extern int rt_counting;
extern int rt_section;
extern uint64_t rt_last;
extern uint64_t rt_count[RT_SECTIONS];
extern char *rt_trace; /* one letter per rt_enter call ('A' + section), so that an instruction log can be cut up */
extern size_t rt_trace_length, rt_trace_room;
uint64_t rt_clock(void);

static inline void rt_enter(int section) {
    if (rt_counting) {
        uint64_t now;
#if defined(__riscv)
        if (rt_counting == 1) __asm__ volatile("rdinstret %0" : "=r"(now));
        else
#endif
            now = rt_clock();
        rt_count[rt_section] += now - rt_last;
        rt_last = now;
        rt_section = section;
        if (rt_trace_length < rt_trace_room) rt_trace[rt_trace_length++] = (char)('A' + section);
    }
}

typedef struct rt_decoder rt_decoder;
typedef struct {
    const char *name;
    /* group: register group of the retries' 8-bit lanes (1, 2 or 4). blocks: retries side by side, 0 = as many
     * as fit. Returns NULL if this processor's vectors are too short for the request. */
    rt_decoder *(*create)(const ms_puzzle *puzzle, const rt_plan *plan, int group, int blocks);
    void (*decode)(rt_decoder *decoder, const uint8_t *syndrome, uint8_t *guess, rt_result *result);
    size_t (*table_bytes)(const rt_decoder *decoder);
    size_t (*state_bytes)(const rt_decoder *decoder);
    int (*blocks)(const rt_decoder *decoder);
    int (*first_group)(const rt_decoder *decoder);
} rt_kind;

#if defined(__riscv_vector)
extern const rt_kind rt_slide_kind;
extern const rt_kind rt_torus_kind;
#endif

#endif
