/* The retry decoder with rescue stages (see rescue.h for what a stage does, das/rescue.py for the reference).
 *
 * This file compiles minsum_retry.c again and adds the stages around its parts: the BP passes, the ranking
 * and the batches of retries are exactly those of the retry decoder.
 *
 * What is kept, and where
 * -----------------------
 * After a run or a batch without an answer, the sign of every total is written out as one bit per lane
 * (a few instructions per fault class). Nothing else is done at that point, so a decode that a later retry
 * solves pays almost nothing for the stage.
 *
 * A rescue stage then needs, for each kept guess, the detectors it leaves unexplained. One sweep over the
 * detectors gives them for all blocks of a batch at once: the kept bits take the place of the totals, and no
 * messages are involved. The leftovers are kept as bits too, in the lanes of the batch they came from.
 *
 * Chains run side by side in the lanes the retries use. The chains of a batch may come from different batches
 * of retries and from other blocks than they run in (the first run's guess comes first, so every retry's
 * chain sits one block further on than the retry did). A leftover moves from block to block by one slide.
 *
 * A stage with a single chain made from the first run's guess runs in the first run's lanes: it costs what a
 * first run costs.
 */
#define RT_RESCUE
#include "minsum_retry.c"

#if defined(__riscv_vector)
#include "rescue.h"

/* Where a chain's leftover is kept: in the first run's lanes or in the lanes of a batch. */
typedef struct {
    uint8_t wide;   /* 0: the first run's lanes, 1: the batch's lanes */
    uint8_t block;
    uint16_t place; /* which kept leftover */
} rs_home;

struct rs_decoder {
    rt_decoder *d;
    const rs_policy *policy;
    size_t most_chains, most_batches, most_chain_batches;
    size_t guess_bytes, left_bytes;           /* of one batch: fault classes (row classes) x mask bytes */
    size_t lone_guess_bytes, lone_left_bytes; /* the same in the first run's lanes */
    /* kept guesses, as bits */
    uint8_t *lone_guess;  /* the first run's */
    uint8_t *lone_extra;  /* rounds - 1: the guesses of a lone chain's leftover runs */
    uint8_t *kept;        /* batches of retries: their guesses */
    uint8_t *extra;       /* (rounds - 1) x batches of chains: the guesses of their leftover runs */
    /* kept leftovers, as bits */
    uint8_t *lone_left;   /* rounds: [0] of the first run's guess, [q] of a lone chain after q leftover runs */
    uint8_t *left;        /* [0] the first run's, widened; [1 + b] of the retries of batch b; then (rounds - 1) x batches of chains */
    uint8_t *ready;       /* per batch of retries: its leftovers have been worked out */
    int lone_ready, widened;
    /* working space */
    int8_t *bytes;        /* fault classes x batch lanes: guesses as bytes, to be rotated */
    uint8_t *puzzle;      /* row classes x batch lanes: what the chains of a batch have to explain */
    uint8_t *answer;      /* one guess */
    rs_home *home;        /* rounds x chains: home[q][c] = the leftover chain c starts its (q+1)-th run from */
    uint16_t *alive;      /* 2 x chains: the chains of this round, and of the next */
    uint16_t *trial_of;   /* per chain: the retry (number in the table) whose guess it starts from */
    int chains, retry_batches;
    const uint8_t *syndrome;
};

#define LM m1
#define LMW m2
#define BN 8
#include "minsum_rescue_kernel.inc"
#define LM m2
#define LMW m4
#define BN 4
#include "minsum_rescue_kernel.inc"
#define LM m4
#define LMW m8
#define BN 2
#include "minsum_rescue_kernel.inc"

static void to_bytes(const rt_layout *lay, const uint8_t *bits, int rows, int8_t *bytes) {
    if (lay->group == 1) rs_bytes_m1(lay, bits, rows, bytes);
    else if (lay->group == 2) rs_bytes_m2(lay, bits, rows, bytes);
    else rs_bytes_m4(lay, bits, rows, bytes);
}

static void signs(const rt_decoder *d, const rt_layout *lay, uint8_t *bits) {
    if (lay->group == 1) rs_signs_m1(d, lay, bits);
    else if (lay->group == 2) rs_signs_m2(d, lay, bits);
    else rs_signs_m4(d, lay, bits);
}

/* What the guesses kept at `guesses` (bits) leave unexplained of `puzzle`. */
static void leftover(rs_decoder *r, const rt_layout *lay, const uint8_t *guesses, const uint8_t *puzzle, uint8_t *left) {
    const rt_decoder *d = r->d;
    to_bytes(lay, guesses, d->p->col_classes, r->bytes);
    if (lay->group == 1) rs_left_m1(d, lay, r->bytes, puzzle, left);
    else if (lay->group == 2) rs_left_m2(d, lay, r->bytes, puzzle, left);
    else rs_left_m4(d, lay, r->bytes, puzzle, left);
}

static int differ(const rs_decoder *r, const rt_layout *lay, const uint8_t *a, size_t block_a, const uint8_t *b, size_t block_b) {
    const int rows = r->d->p->row_classes;
    const size_t lanes = (size_t)r->d->p->lanes;
    if (lay->group == 1) return rs_differ_m1(lay, rows, lanes, a, block_a, b, block_b);
    if (lay->group == 2) return rs_differ_m2(lay, rows, lanes, a, block_a, b, block_b);
    return rs_differ_m4(lay, rows, lanes, a, block_a, b, block_b);
}

static void compose(const rt_decoder *d, size_t active, const uint8_t *const *from, const uint8_t *at, uint8_t *puzzle) {
    if (d->batch.group == 1) rs_compose_m1(d, active, from, at, puzzle);
    else if (d->batch.group == 2) rs_compose_m2(d, active, from, at, puzzle);
    else rs_compose_m4(d, active, from, at, puzzle);
}

static void widen(const rt_decoder *d, const uint8_t *lone, uint8_t *wide) {
    if (d->batch.group == 1) rs_widen_m1(d, lone, wide);
    else if (d->batch.group == 2) rs_widen_m2(d, lone, wide);
    else rs_widen_m4(d, lone, wide);
}

static void copy_bytes(uint8_t *to, const uint8_t *from, size_t bytes) {
    while (bytes) {
        const size_t vl = __riscv_vsetvl_e8m8(bytes);
        __riscv_vse8(to, __riscv_vle8_v_u8m8(from, vl), vl);
        to += vl;
        from += vl;
        bytes -= vl;
    }
}

/* guess = guess + extra, fault by fault (both hold 0 or 1; 1 + 1 = 0). */
static void add_bytes(uint8_t *guess, const uint8_t *extra, size_t bytes) {
    while (bytes) {
        const size_t vl = __riscv_vsetvl_e8m8(bytes);
        const vuint8m8_t sum = __riscv_vadd(__riscv_vle8_v_u8m8(guess, vl), __riscv_vle8_v_u8m8(extra, vl), vl);
        __riscv_vse8(guess, __riscv_vand(sum, 1, vl), vl);
        guess += vl;
        extra += vl;
        bytes -= vl;
    }
}

/* Add to a guess (one byte per fault) the guess kept as bits for block `block` of a layout. Kept guesses
 * have few faults, so this walks the bits that are set. */
static void add_bits(uint8_t *guess, const uint8_t *bits, const rt_layout *lay, size_t block, const ms_puzzle *p) {
    const size_t n = (size_t)p->lanes, blocks = lay->blocks;
    for (int c = 0; c < p->col_classes; c++, bits += lay->mask_bytes)
        for (size_t byte = 0; byte < lay->mask_bytes; byte++) {
            unsigned set = bits[byte];
            while (set) {
                const size_t lane = byte * 8 + (size_t)__builtin_ctz(set);
                set &= set - 1;
                if (lane < lay->lanes && lane % blocks == block) guess[(size_t)c * n + lane / blocks] ^= 1;
            }
        }
}

static rs_decoder *rs_create(const ms_puzzle *p, const rt_plan *plan, const rs_policy *policy, int group, int blocks) {
    if (policy->early_rounds > RS_MAX_ROUNDS || policy->final_rounds > RS_MAX_ROUNDS) return NULL;
    rt_decoder *d = create(p, plan, group, blocks);
    if (!d) return NULL;
    rs_decoder *r = calloc(1, sizeof *r);
    r->d = d;
    r->policy = policy;
    const size_t side = d->batch.blocks;
    r->most_chains = 1 + (size_t)plan->trials;
    r->most_batches = ((size_t)plan->trials + side - 1) / side;
    r->most_chain_batches = (r->most_chains + side - 1) / side;
    r->guess_bytes = (size_t)p->col_classes * d->batch.mask_bytes;
    r->left_bytes = (size_t)p->row_classes * d->batch.mask_bytes;
    r->lone_guess_bytes = (size_t)p->col_classes * d->first.mask_bytes;
    r->lone_left_bytes = (size_t)p->row_classes * d->first.mask_bytes;
    r->lone_guess = malloc(r->lone_guess_bytes);
    r->lone_extra = malloc((RS_MAX_ROUNDS - 1) * r->lone_guess_bytes);
    r->kept = malloc(r->most_batches * r->guess_bytes);
    r->extra = malloc((RS_MAX_ROUNDS - 1) * r->most_chain_batches * r->guess_bytes);
    r->lone_left = malloc(RS_MAX_ROUNDS * r->lone_left_bytes);
    r->left = malloc((1 + r->most_batches + (RS_MAX_ROUNDS - 1) * r->most_chain_batches) * r->left_bytes);
    r->ready = malloc(r->most_batches);
    r->bytes = malloc((size_t)p->col_classes * d->batch.lanes);
    r->puzzle = malloc((size_t)p->row_classes * d->batch.lanes);
    r->answer = malloc((size_t)p->cols);
    r->home = malloc(RS_MAX_ROUNDS * r->most_chains * sizeof(rs_home));
    r->alive = malloc(2 * r->most_chains * sizeof(uint16_t));
    r->trial_of = malloc(r->most_chains * sizeof(uint16_t));
    return r;
}

/* The first run's leftover, in its own lanes (worked out when a stage first asks for it). */
static void lone_leftover(rs_decoder *r) {
    if (r->lone_ready) return;
    r->lone_ready = 1;
    rt_enter(RT_LEFT_LONE);
    leftover(r, &r->d->first, r->lone_guess, r->syndrome, r->lone_left);
}

/* The leftovers of the retries of batch `batch`. The bits kept are the retries' own guesses: the faults each
 * retry assumed are added first, so that from here on they are guesses for the original puzzle. */
static void batch_leftovers(rs_decoder *r, size_t batch) {
    if (r->ready[batch]) return;
    r->ready[batch] = 1;
    rt_enter(RT_LEFT_BATCH);
    rt_decoder *d = r->d;
    const rt_plan *plan = d->plan;
    const size_t side = d->batch.blocks, n = (size_t)d->p->lanes;
    uint8_t *kept = r->kept + batch * r->guess_bytes;
    for (size_t block = 0; block < side && 1 + batch * side + block < (size_t)r->chains; block++) {
        const int trial = r->trial_of[1 + batch * side + block];
        for (int i = plan->trial_ptr[trial]; i < plan->trial_ptr[trial + 1]; i++) {
            const size_t fault = d->found[plan->rank[i]];
            const size_t lane = fault % n * side + block;
            kept[fault / n * d->batch.mask_bytes + lane / 8] ^= (uint8_t)(1u << (lane % 8));
        }
    }
    leftover(r, &d->batch, kept, d->wide, r->left + (1 + batch) * r->left_bytes);
}

/* Where chain `chain` starts from: the leftover of its kept guess. */
static rs_home origin(const rs_decoder *r, size_t chain) {
    const size_t side = r->d->batch.blocks;
    rs_home home = {0, 0, 0};
    if (chain == 0) {
        home.wide = (uint8_t)r->widened;
    } else {
        home.wide = 1;
        home.place = (uint16_t)(1 + (chain - 1) / side);
        home.block = (uint8_t)((chain - 1) % side);
    }
    return home;
}

/* The kept leftovers and guesses of the batches of chains: round q (1, 2, ...), batch i of that round. */
static size_t chain_batch(const rs_decoder *r, size_t q, size_t i) { return (q - 1) * r->most_chain_batches + i; }

/* One rescue stage on the kept guesses first .. first + count - 1. Returns 1 if a chain fits (the answer is written). */
static int stage(rs_decoder *r, int number, size_t first, size_t count, int passes, int rounds, uint8_t *guess, rs_result *result) {
    rt_decoder *d = r->d;
    const ms_puzzle *p = d->p;
    const size_t side = d->batch.blocks, most = r->most_chains;
    uint16_t *alive = r->alive, *next = r->alive + most;
    size_t living = count;
    rt_run done;
    for (size_t i = 0; i < count; i++) {
        alive[i] = (uint16_t)(first + i);
        r->home[first + i] = origin(r, first + i);
    }
    for (size_t q = 0; q < (size_t)rounds && living; q++) {
        rs_home *home = r->home + q * most, *later = home + most;
        size_t following = 0;
        for (size_t start = 0, i = 0; start < living; start += side, i++) {
            const size_t active = living - start < side ? living - start : side;
            const uint16_t *chain = alive + start;
            const int lone = active == 1 && chain[0] == 0 && !home[0].wide;
            const rt_layout *lay = lone ? &d->first : &d->batch;
            if (lone) {
                lone_leftover(r);
                rt_enter(RT_LONE_SETUP);
                to_bytes(lay, r->lone_left + home[0].place * r->lone_left_bytes, p->row_classes, (int8_t *)r->puzzle);
            } else {
                const uint8_t *from[RT_MAX_BLOCKS];
                uint8_t at[RT_MAX_BLOCKS];
                for (size_t k = 0; k < active; k++) {
                    rs_home *mine = home + chain[k];
                    if (!mine->wide) { /* the first run's guess joins a batch: its leftover moves to the batch's lanes */
                        lone_leftover(r);
                        rt_enter(RT_WIDEN);
                        widen(d, r->lone_left, r->left);
                        r->widened = 1;
                        *mine = origin(r, 0);
                    } else if (q == 0 && chain[k] > 0) {
                        batch_leftovers(r, mine->place - 1u);
                    }
                    from[k] = r->left + mine->place * r->left_bytes;
                    at[k] = mine->block;
                }
                rt_enter(RT_CHAINS_SETUP);
                compose(d, active, from, at, r->puzzle);
            }
            clear_bytes(d->message, (size_t)p->edge_classes * lay->lanes);
            run(d, lay, active, r->puzzle, passes, NULL, lone ? RT_LONE_CHECK : RT_CHAINS_CHECK, &done);
            if (lone) {
                result->lone_batches++;
                result->lone_passes += done.passes;
            } else {
                result->wide_batches++;
                result->wide_passes += done.passes;
            }
            if (done.fit >= 0) { /* the kept guess, the guesses of the chain's earlier runs and this run's guess: the answer */
                rt_enter(RT_RESCUE_FINISH);
                const size_t winner = chain[done.fit];
                write_guess(d, lay, (size_t)done.fit, r->answer);
                for (size_t earlier = 1; earlier <= q; earlier++) {
                    const rs_home *was = r->home + earlier * most + winner;
                    if (was->wide) add_bits(r->answer, r->extra + (was->place - 1 - r->most_batches) * r->guess_bytes, &d->batch, was->block, p);
                    else add_bits(r->answer, r->lone_extra + (was->place - 1u) * r->lone_guess_bytes, &d->first, 0, p);
                }
                if (winner == 0) {
                    add_bytes(guess, r->answer, (size_t)p->cols); /* guess still holds the first run's */
                } else {
                    add_bits(r->answer, r->kept + (winner - 1) / side * r->guess_bytes, &d->batch, (winner - 1) % side, p);
                    copy_bytes(guess, r->answer, (size_t)p->cols);
                }
                result->retry.converged = 1;
                result->stage = number;
                result->chain = (int)winner;
                result->round = (int)q + 1;
                return 1;
            }
            if (q + 1 == (size_t)rounds) continue;
            /* no answer: keep this run's guesses and what is left now; a chain that has had its new leftover before stops */
            if (lone) {
                rt_enter(RT_KEEP_FIRST);
                signs(d, lay, r->lone_extra + q * r->lone_guess_bytes);
                rt_enter(RT_LEFT_LONE);
                uint8_t *now = r->lone_left + (q + 1) * r->lone_left_bytes;
                leftover(r, lay, r->lone_extra + q * r->lone_guess_bytes, r->puzzle, now);
                rt_enter(RT_SEEN);
                int seen = 0;
                for (size_t earlier = 0; earlier <= q && !seen; earlier++)
                    seen = !differ(r, lay, now, 0, r->lone_left + earlier * r->lone_left_bytes, 0);
                if (!seen) {
                    later[0].wide = 0;
                    later[0].block = 0;
                    later[0].place = (uint16_t)(q + 1);
                    next[following++] = 0;
                }
            } else {
                const size_t place = 1 + r->most_batches + chain_batch(r, q + 1, i);
                uint8_t *kept = r->extra + chain_batch(r, q + 1, i) * r->guess_bytes, *now = r->left + place * r->left_bytes;
                rt_enter(RT_KEEP_BATCH);
                signs(d, lay, kept);
                rt_enter(RT_LEFT_BATCH);
                leftover(r, lay, kept, r->puzzle, now);
                rt_enter(RT_SEEN);
                for (size_t k = 0; k < active; k++) {
                    int seen = 0;
                    for (size_t earlier = 0; earlier <= q && !seen; earlier++) {
                        const rs_home *was = r->home + earlier * most + chain[k];
                        seen = !differ(r, lay, now, k, r->left + was->place * r->left_bytes, was->block);
                    }
                    if (!seen) {
                        later[chain[k]].wide = 1;
                        later[chain[k]].block = (uint8_t)k;
                        later[chain[k]].place = (uint16_t)place;
                        next[following++] = chain[k];
                    }
                }
            }
        }
        uint16_t *swap = alive;
        alive = next;
        next = swap;
        living = following;
    }
    return 0;
}

/* The next batch of retries, as the retry decoder runs it. Returns 1 if a retry fits (the answer is written),
 * 0 if none does (their guesses are kept), -1 if the table has no more retries that can run. */
static int retry_batch(rs_decoder *r, int *trial, int found, uint8_t *guess, rs_result *out) {
    rt_decoder *d = r->d;
    const ms_puzzle *p = d->p;
    const rt_plan *plan = d->plan;
    const size_t blocks = d->batch.blocks;
    rt_result *result = &out->retry;
    rt_run done;
    rt_enter(RT_BATCH_SETUP);
    size_t active = 0;
    d->changes = 0;
    for (; *trial < plan->trials && active < blocks; (*trial)++)
        if (plan->max_rank[*trial] < found) {
            d->batch_trial[active] = *trial;
            assume(d, *trial, active++);
        }
    if (!active) return -1;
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
        return 1;
    }
    rt_enter(RT_BATCH_SETUP);
    for (size_t i = 0; i < d->changes; i++) *d->changed[i] ^= 1; /* back to the observed detectors */
    rt_enter(RT_KEEP_BATCH);
    signs(d, &d->batch, r->kept + (size_t)r->retry_batches++ * r->guess_bytes);
    for (size_t k = 0; k < active; k++) r->trial_of[r->chains++] = (uint16_t)d->batch_trial[k];
    return 0;
}

static void rs_decode(rs_decoder *r, const uint8_t *syndrome, uint8_t *guess, rs_result *out) {
    rt_decoder *d = r->d;
    const ms_puzzle *p = d->p;
    const rt_plan *plan = d->plan;
    const rs_policy *policy = r->policy;
    const size_t n = (size_t)p->lanes, blocks = d->batch.blocks;
    rt_result *result = &out->retry;
    rt_run done;

    rt_enter(RT_FIRST_SETUP);
    clear_bytes(d->message, (size_t)p->edge_classes * n);
    clear_bytes(d->flips, (size_t)p->col_classes * n);
    run(d, &d->first, 1, syndrome, plan->first_passes, d->flips, RT_FIRST_CHECK, &done);
    rt_enter(RT_FIRST_GUESS);
    write_guess(d, &d->first, 0, guess);
    memset(out, 0, sizeof *out);
    result->first_passes = done.passes;
    result->first_converged = result->converged = done.fit >= 0;
    result->winner = -1;
    out->stage = out->chain = -1;
    if (done.fit >= 0) {
        rt_enter(RT_OUTSIDE);
        return;
    }

    rt_enter(RT_KEEP_FIRST);
    signs(d, &d->first, r->lone_guess);
    r->chains = 1;
    r->retry_batches = 0;
    r->lone_ready = r->widened = 0;
    r->syndrome = syndrome;
    memset(r->ready, 0, r->most_batches);

    rt_enter(RT_RANK);
    const int found = rank_candidates(d);
    result->candidates = found;
    result->candidate_hash = hash_candidates(d->found, found);
    rt_enter(RT_SPREAD);
    spread(d, syndrome);

    int trial = 0, more = 1, answered = 0;
    size_t tried = 0; /* kept guesses an early stage has tried */
    for (int s = 0; s < policy->stages && !answered; s++) {
        while (more && (size_t)r->retry_batches < policy->after[s] && !answered) {
            const int went = retry_batch(r, &trial, found, guess, out);
            answered = went > 0;
            more = went >= 0;
        }
        if (answered) break;
        size_t last = 1 + (size_t)r->retry_batches * blocks;
        if (last > (size_t)r->chains) last = (size_t)r->chains;
        if (last > tried) answered = stage(r, s, tried, last - tried, policy->early_passes, policy->early_rounds, guess, out);
        tried = 1 + (size_t)r->retry_batches * blocks;
    }
    while (more && !answered) {
        const int went = retry_batch(r, &trial, found, guess, out);
        answered = went > 0;
        more = went >= 0;
    }
    out->kept = r->chains;
    if (!answered && policy->final_rounds)
        stage(r, policy->stages, 0, (size_t)r->chains, policy->final_passes, policy->final_rounds, guess, out);
    rt_enter(RT_OUTSIDE);
}

static size_t rs_state_bytes(const rs_decoder *r) {
    const ms_puzzle *p = r->d->p;
    return r->lone_guess_bytes * RS_MAX_ROUNDS + r->lone_left_bytes * RS_MAX_ROUNDS                 /* a lone chain */
           + (r->most_batches + (RS_MAX_ROUNDS - 1) * r->most_chain_batches) * r->guess_bytes      /* kept guesses */
           + (1 + r->most_batches + (RS_MAX_ROUNDS - 1) * r->most_chain_batches) * r->left_bytes   /* kept leftovers */
           + r->most_batches                                                                        /* which are worked out */
           + (size_t)(p->col_classes + p->row_classes) * r->d->batch.lanes + (size_t)p->cols       /* working space */
           + r->most_chains * (RS_MAX_ROUNDS * sizeof(rs_home) + 3 * sizeof(uint16_t));             /* the chains */
}

static int rs_blocks(const rs_decoder *r) { return (int)r->d->batch.blocks; }
static int rs_first_group(const rs_decoder *r) { return r->d->first.group; }

const rs_kind rs_slide_kind = {"rescue-slide", rs_create, rs_decode, rs_state_bytes, rs_blocks, rs_first_group};
#endif
