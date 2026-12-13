/* The rescue stage for the retry decoder on RISC-V vectors: shared definitions.
 *
 * What the stage does is defined by das/rescue.py (decode_as_chip, the Python reference):
 *
 *   1. Every BP run that ends without an answer leaves a guess: the first run's, and one per retry of every
 *      batch in which no retry fits (with the retry's assumed faults added back). The decoder keeps them, one
 *      bit per fault.
 *   2. A rescue stage takes kept guesses. For each it works out which detectors the guess leaves unexplained
 *      (the leftover) and runs the same BP on just those: a chain. Chains run side by side like retries.
 *   3. If a chain's run fits, the kept guess plus that run's guess explains the original puzzle: the answer.
 *      If it does not, its guess is added to the kept one and the chain tries again on what is left now, for
 *      at most `rounds` runs. A chain that meets a leftover it has had before stops.
 *   4. A batch of chains stops at the first pass at which one of them fits; that chain wins.
 *
 * When stages run is the policy: early ones after the first run and after some batches of retries (short runs),
 * and a last one after the whole table (long runs).
 */
#ifndef RESCUE_H
#define RESCUE_H

#include "retry.h"

#define RS_MAX_ROUNDS 3

typedef struct {
    const char *name;
    int stages;                       /* early stages */
    const uint8_t *after;             /* per early stage: the batches of retries that have failed before it */
    int early_passes, early_rounds;   /* of an early stage: pass limit of a leftover run, leftover runs in a row */
    int final_passes, final_rounds;   /* of the stage after the whole table (final_rounds 0: no such stage) */
} rs_policy;

typedef struct {
    rt_result retry;  /* as the retry decoder reports it; converged also if a rescue stage finds the answer */
    int kept;         /* guesses kept: the first run's, and one per retry of every batch without an answer */
    int stage;        /* the stage that found the answer (early stages count from 0, the last one comes after), or -1 */
    int chain;        /* the kept guess whose chain found it: 0 = the first run's, k = the k-th retry's */
    int round;        /* in which of its leftover runs (1, 2, ...) */
    int lone_batches; /* leftover runs of the first run's guess on its own, in the first run's lanes */
    int lone_passes;
    int wide_batches; /* batches of chains side by side */
    int wide_passes;
} rs_result;

typedef struct rs_decoder rs_decoder;
typedef struct {
    const char *name;
    /* group, blocks: as for the retry decoder (retry.h). NULL if this processor's vectors are too short. */
    rs_decoder *(*create)(const ms_puzzle *puzzle, const rt_plan *plan, const rs_policy *policy, int group, int blocks);
    void (*decode)(rs_decoder *decoder, const uint8_t *syndrome, uint8_t *guess, rs_result *result);
    size_t (*state_bytes)(const rs_decoder *decoder); /* what the rescue stage adds to the retry decoder's state */
    int (*blocks)(const rs_decoder *decoder);
    int (*first_group)(const rs_decoder *decoder);
} rs_kind;

#if defined(__riscv_vector)
extern const rs_kind rs_slide_kind;
#endif

#endif
