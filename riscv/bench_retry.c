/* Runs a retry decoder on the test cases stored in retry_data.h and checks every result against the
 * Python reference (das/retry.py).
 *
 *   bench_retry <slide|torus> <one|mixed|single> <group> <blocks> [count|time|plain [tests [repeats]]]
 *
 *   one      the table of 50 retries that assume one fault each
 *   mixed    the table of 100 retries that assume 1 to 10 faults
 *   single   one batch of one-fault retries and no more
 *   group    register group of the retries: 1, 2 or 4
 *   blocks   retries side by side; 0 = as many as fit
 *   count    read the processor's instruction counter (Spike with pk) and print how the decode's
 *            instructions divide up, and one letter per counter read (to cut up an instruction log)
 *   time     on a real processor: read a clock instead and print how the decode's nanoseconds divide up
 *   tests    run only these test cases, e.g. 0,3,7 (all = every test case)
 *   repeats  run the test cases this many times (for timing)
 *
 * Prints one line of key=value pairs.
 */
#include <stdio.h>
#include <stdlib.h>
#include <string.h>

#include "retry.h"
#include "retry_data.h"

#if defined(__riscv_vector)
#include <riscv_vector.h>
#endif

static uint32_t guess_hash(const uint8_t *guess, int n) {
    uint32_t value = 0x811C9DC5u;
    for (int i = 0; i < n; i++) value = (value ^ guess[i]) * 0x01000193u;
    return value;
}

static const char *const SECTION[RT_FINISH + 1] = {
    "outside", "first_setup", "first_check", "first_fault", "first_guess", "rank", "spread",
    "batch_setup", "batch_check", "batch_fault", "finish",
};

int main(int argc, char **argv) {
    if (argc < 5) {
        printf("usage: bench_retry <slide|torus> <one|mixed|single> <group> <blocks> [count|time|plain [tests [repeats]]]\n");
        return 2;
    }
    const rt_kind *kind = NULL;
#if defined(__riscv_vector)
    if (!strcmp(argv[1], "slide")) kind = &rt_slide_kind;
    if (!strcmp(argv[1], "torus")) kind = &rt_torus_kind; /* needs the custom instruction */
#endif
    const int which = !strcmp(argv[2], "mixed") ? 1 : !strcmp(argv[2], "single") ? 2 : 0;
    const int group = atoi(argv[3]), wanted = atoi(argv[4]);
    if (!kind) {
        printf("kind=%s status=not_built\n", argv[1]);
        return 2;
    }
    rt_plan plan = RT_PLANS[which == 1];
    rt_decoder *decoder = kind->create(&PUZZLE, &plan, group, wanted);
    if (!decoder) {
        printf("kind=%s status=vectors_too_short group=%d blocks=%d\n", kind->name, group, wanted);
        return 3;
    }
    const int blocks = kind->blocks(decoder);
    if (blocks > RT_BLOCK_OPTIONS) {
        printf("kind=%s status=no_reference group=%d blocks=%d\n", kind->name, group, blocks);
        return 3;
    }
    if (which == 2) plan.trials = blocks; /* one batch: the decoder reads the table's length at each decode */
    const int counting = argc > 5 && !strcmp(argv[5], "count");
    const int timing = argc > 5 && !strcmp(argv[5], "time");
    const int repeats = argc > 7 && atoi(argv[7]) > 0 ? atoi(argv[7]) : 1;
    int chosen[RT_TEST_COUNT], tests = 0;
    if (argc > 6 && strcmp(argv[6], "all")) {
        for (const char *at = argv[6]; *at && tests < RT_TEST_COUNT;) {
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
        rt_trace_room = 1u << 20;
        rt_trace = malloc(rt_trace_room + 1);
    }

    uint8_t *syndrome = malloc((size_t)PUZZLE.rows);
    uint8_t *guess = malloc((size_t)PUZZLE.cols);
    long mismatches = 0, stuck = 0, rescued = 0, first_passes = 0, batches = 0, batch_passes = 0, trials = 0, candidates = 0;
    rt_counting = counting ? 1 : timing ? 2 : 0;
    if (rt_counting == 2) rt_last = rt_clock();
    rt_enter(RT_OUTSIDE);
    for (int c = 0; c < tests * repeats; c++) {
        const int t = chosen[c % tests];
        for (int i = 0; i < PUZZLE.rows; i++) syndrome[i] = (rt_syndrome[t][i >> 3] >> (i & 7)) & 1;
        rt_result result;
        kind->decode(decoder, syndrome, guess, &result);
        first_passes += result.first_passes;
        stuck += !result.first_converged;
        rescued += result.winner >= 0;
        batches += result.batches;
        batch_passes += result.batch_passes;
        trials += result.trials;
        candidates += result.candidates;
        const int b = blocks - 1;
        if (result.first_passes != rt_first_passes[t] || result.first_converged != rt_first_converged[t] ||
            result.candidates != rt_candidates[t] ||
            (!result.first_converged && result.candidate_hash != rt_candidate_hash[t]) ||
            result.winner != rt_winner[which][b][t] || result.batches != rt_batches[which][b][t] ||
            result.batch_passes != rt_batch_passes[which][b][t] ||
            guess_hash(guess, PUZZLE.cols) != rt_guess_hash[which][b][t])
            mismatches++;
    }
    rt_enter(RT_OUTSIDE);
    rt_counting = 0;

    int lanes8 = 0;
#if defined(__riscv_vector)
    lanes8 = (int)__riscv_vsetvlmax_e8m1();
#endif
    printf("kind=%s status=ok puzzle=%s plan=%s tests=%d repeats=%d mismatches=%ld stuck=%ld rescued=%ld "
           "first_passes=%ld candidates=%ld trials=%ld batches=%ld batch_passes=%ld "
           "table_bytes=%zu state_bytes=%zu vector_bits=%d first_group=%d group=%d blocks=%d",
           kind->name, PUZZLE_NAME, argv[2], tests, repeats, mismatches, stuck, rescued, first_passes, candidates, trials,
           batches, batch_passes, kind->table_bytes(decoder), kind->state_bytes(decoder), lanes8 * 8,
           kind->first_group(decoder), group, blocks);
    if (counting || timing) {
        printf(" unit=%s", counting ? "instructions" : "nanoseconds");
        for (int s = 1; s <= RT_FINISH; s++) printf(" %s=%llu", SECTION[s], (unsigned long long)rt_count[s]);
    }
    if (counting) {
        rt_trace[rt_trace_length] = 0;
        printf(" trace_full=%d trace=%s", rt_trace_length >= rt_trace_room, rt_trace);
    }
    printf("\n");
    return mismatches ? 1 : 0;
}
