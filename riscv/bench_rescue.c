/* Runs the retry decoder with rescue stages on the test cases stored in rescue_data.h and checks every result
 * against the Python reference (das/rescue.py, decode_as_chip).
 *
 *   bench_rescue <end|early|both> <group> <blocks> [count|time|plain [tests [repeats]]]
 *
 *   end      a rescue stage after the whole table of retries has failed
 *   early    short rescue stages after the first run and after each of the first batches of retries
 *   both     the two together
 *   group    register group of the retries and chains: 1, 2 or 4
 *   blocks   retries (chains) side by side; 0 = as many as fit
 *   count    read the processor's instruction counter (Spike with pk) and print how the decode's instructions
 *            divide up, and one letter per counter read (to cut up an instruction log)
 *   time     on a real processor: read a clock instead and print how the decode's nanoseconds divide up
 *   tests    run only these test cases, e.g. 0,3,7 (all = every test case)
 *   repeats  run the test cases this many times (for timing)
 *
 * The table of retries is the one the header names (RS_TABLE). Prints one line of key=value pairs.
 */
#include <stdio.h>
#include <stdlib.h>
#include <string.h>

#include "rescue.h"
#include "rescue_data.h"

#if defined(__riscv_vector)
#include <riscv_vector.h>
#endif

static uint32_t guess_hash(const uint8_t *guess, int n) {
    uint32_t value = 0x811C9DC5u;
    for (int i = 0; i < n; i++) value = (value ^ guess[i]) * 0x01000193u;
    return value;
}

static const char *const SECTION[RT_SECTIONS] = {
    "outside", "first_setup", "first_check", "first_fault", "first_guess", "rank", "spread",
    "batch_setup", "batch_check", "batch_fault", "finish",
    "keep_first", "keep_batch", "left_lone", "left_batch", "lone_setup", "lone_check", "lone_fault",
    "chains_setup", "chains_check", "chains_fault", "widen", "seen", "rescue_finish",
};

int main(int argc, char **argv) {
    if (argc < 4) {
        printf("usage: bench_rescue <end|early|both> <group> <blocks> [count|time|plain [tests [repeats]]]\n");
        return 2;
    }
    int which = -1;
    for (int i = 0; i < RS_POLICY_COUNT; i++)
        if (!strcmp(argv[1], RS_POLICIES[i].name)) which = i;
    const int group = atoi(argv[2]), wanted = atoi(argv[3]);
#if defined(__riscv_vector)
    const rs_kind *kind = &rs_slide_kind;
#else
    const rs_kind *kind = NULL;
#endif
    if (!kind || which < 0) {
        printf("policy=%s status=not_built\n", argv[1]);
        return 2;
    }
    const rt_plan plan = RT_PLANS[RS_TABLE];
    rs_decoder *decoder = kind->create(&PUZZLE, &plan, &RS_POLICIES[which], group, wanted);
    if (!decoder) {
        printf("kind=%s status=vectors_too_short group=%d blocks=%d\n", kind->name, group, wanted);
        return 3;
    }
    const int blocks = kind->blocks(decoder);
    if (blocks > RS_BLOCK_OPTIONS) {
        printf("kind=%s status=no_reference group=%d blocks=%d\n", kind->name, group, blocks);
        return 3;
    }
    const int counting = argc > 4 && !strcmp(argv[4], "count");
    const int timing = argc > 4 && !strcmp(argv[4], "time");
    const int repeats = argc > 6 && atoi(argv[6]) > 0 ? atoi(argv[6]) : 1;
    int chosen[RT_TEST_COUNT], tests = 0;
    if (argc > 5 && strcmp(argv[5], "all")) {
        for (const char *at = argv[5]; *at && tests < RT_TEST_COUNT;) {
            char *end;
            const long number = strtol(at, &end, 10);
            if (end == at) break;
            if (number >= 0 && number < RT_TEST_COUNT) chosen[tests++] = (int)number;
            at = *end == ',' ? end + 1 : end;
        }
    }
    if (!tests)
        for (; tests < RT_TEST_COUNT; tests++) chosen[tests] = tests;
    if (counting) {
        rt_trace_room = 1u << 22;
        rt_trace = malloc(rt_trace_room + 1);
    }

    uint8_t *syndrome = malloc((size_t)PUZZLE.rows);
    uint8_t *guess = malloc((size_t)PUZZLE.cols);
    long mismatches = 0, stuck = 0, by_retry = 0, by_rescue = 0, unsolved = 0, first_passes = 0, batches = 0, batch_passes = 0;
    long kept = 0, lone_batches = 0, lone_passes = 0, wide_batches = 0, wide_passes = 0;
    int first_wrong = -1;
    rt_counting = counting ? 1 : timing ? 2 : 0;
    if (rt_counting == 2) rt_last = rt_clock();
    rt_enter(RT_OUTSIDE);
    for (int c = 0; c < tests * repeats; c++) {
        const int t = chosen[c % tests];
        for (int i = 0; i < PUZZLE.rows; i++) syndrome[i] = (rt_syndrome[t][i >> 3] >> (i & 7)) & 1;
        rs_result result;
        kind->decode(decoder, syndrome, guess, &result);
        first_passes += result.retry.first_passes;
        stuck += !result.retry.first_converged;
        by_retry += result.retry.winner >= 0;
        by_rescue += result.stage >= 0;
        unsolved += !result.retry.converged;
        batches += result.retry.batches;
        batch_passes += result.retry.batch_passes;
        kept += result.kept;
        lone_batches += result.lone_batches;
        lone_passes += result.lone_passes;
        wide_batches += result.wide_batches;
        wide_passes += result.wide_passes;
        const int b = blocks - 1;
        if (result.retry.first_passes != rt_first_passes[t] || result.retry.first_converged != rt_first_converged[t] ||
            result.retry.candidates != rt_candidates[t] ||
            (!result.retry.first_converged && result.retry.candidate_hash != rt_candidate_hash[t]) ||
            result.retry.converged != rs_converged[which][b][t] || result.retry.winner != rs_winner[which][b][t] ||
            result.retry.batches != rs_batches[which][b][t] || result.retry.batch_passes != rs_batch_passes[which][b][t] ||
            result.kept != rs_kept[which][b][t] || result.stage != rs_stage[which][b][t] || result.chain != rs_chain[which][b][t] ||
            result.round != rs_round[which][b][t] || result.lone_batches != rs_lone_batches[which][b][t] ||
            result.lone_passes != rs_lone_passes[which][b][t] || result.wide_batches != rs_wide_batches[which][b][t] ||
            result.wide_passes != rs_wide_passes[which][b][t] || guess_hash(guess, PUZZLE.cols) != rs_guess_hash[which][b][t]) {
            if (first_wrong < 0) first_wrong = t;
            mismatches++;
        }
    }
    rt_enter(RT_OUTSIDE);
    rt_counting = 0;

    int lanes8 = 0;
#if defined(__riscv_vector)
    lanes8 = (int)__riscv_vsetvlmax_e8m1();
#endif
    printf("kind=%s status=ok puzzle=%s plan=%s policy=%s tests=%d repeats=%d mismatches=%ld first_wrong=%d stuck=%ld by_retry=%ld "
           "by_rescue=%ld unsolved=%ld first_passes=%ld batches=%ld batch_passes=%ld kept=%ld lone_batches=%ld lone_passes=%ld "
           "wide_batches=%ld wide_passes=%ld rescue_state_bytes=%zu vector_bits=%d first_group=%d group=%d blocks=%d",
           kind->name, PUZZLE_NAME, plan.name, argv[1], tests, repeats, mismatches, first_wrong, stuck, by_retry, by_rescue, unsolved,
           first_passes, batches, batch_passes, kept, lone_batches, lone_passes, wide_batches, wide_passes,
           kind->state_bytes(decoder), lanes8 * 8, kind->first_group(decoder), group, blocks);
    if (counting || timing) {
        printf(" unit=%s", counting ? "instructions" : "nanoseconds");
        for (int s = 1; s < RT_SECTIONS; s++) printf(" %s=%llu", SECTION[s], (unsigned long long)rt_count[s]);
    }
    if (counting) {
        rt_trace[rt_trace_length] = 0;
        printf(" trace_full=%d trace=%s", rt_trace_length >= rt_trace_room, rt_trace);
    }
    printf("\n");
    return mismatches ? 1 : 0;
}
