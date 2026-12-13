/* Runs one decoder on the test cases stored in puzzle_data.h and checks every
 * result against the Python reference.
 *
 *   bench <scalar|vector|pattern|slide|torus> [count]
 *
 * With "count" the processor's instruction counter is read (Spike with pk).
 * Prints one line of key=value pairs.
 */
#include <stdio.h>
#include <stdlib.h>
#include <string.h>

#include "minsum.h"
#include "puzzle_data.h"

#if defined(__riscv_vector)
#include <riscv_vector.h>
int ms_pattern_group(const ms_decoder *d);
int ms_slide_group(const ms_decoder *d);
int ms_torus_group(const ms_decoder *d);
#endif

static uint32_t guess_hash(const uint8_t *guess, int n) {
    uint32_t value = 0x811C9DC5u;
    for (int i = 0; i < n; i++) value = (value ^ guess[i]) * 0x01000193u;
    return value;
}

int main(int argc, char **argv) {
    const char *wanted = argc > 1 ? argv[1] : "scalar";
    const ms_kind *kind = NULL;
    if (!strcmp(wanted, "scalar")) kind = &ms_scalar_kind;
#if defined(__riscv_vector)
    if (!strcmp(wanted, "vector")) kind = &ms_vector_kind;
    if (!strcmp(wanted, "pattern")) kind = &ms_pattern_kind;
    if (!strcmp(wanted, "slide")) kind = &ms_slide_kind;
    if (!strcmp(wanted, "torus")) kind = &ms_torus_kind; /* needs the custom instruction */
#endif
    if (!kind) {
        printf("kind=%s status=not_built\n", wanted);
        return 2;
    }
    ms_count_instructions = argc > 2 && !strcmp(argv[2], "count");
    ms_decoder *decoder = kind->create(&PUZZLE);
    if (!decoder) {
        printf("kind=%s status=vectors_too_short\n", wanted);
        return 3;
    }
    uint8_t *syndrome = malloc((size_t)PUZZLE.rows);
    uint8_t *guess = malloc((size_t)PUZZLE.cols);
    long mismatches = 0, passes = 0, converged = 0;
    uint64_t check = 0, fault = 0, whole = 0;
    for (int t = 0; t < TEST_COUNT; t++) {
        for (int i = 0; i < PUZZLE.rows; i++) syndrome[i] = (test_syndrome[t][i >> 3] >> (i & 7)) & 1;
        ms_result result;
        uint64_t start = ms_instret();
        kind->decode(decoder, syndrome, TEST_MAX_PASSES, guess, &result);
        whole += ms_instret() - start;
        check += result.count_check;
        fault += result.count_fault;
        passes += result.passes;
        converged += result.converged;
        if (result.passes != test_passes[t] || result.converged != test_converged[t] ||
            guess_hash(guess, PUZZLE.cols) != test_hash[t])
            mismatches++;
    }
    int lanes8 = 0, group = 0;
#if defined(__riscv_vector)
    lanes8 = (int)__riscv_vsetvlmax_e8m1();
    if (kind == &ms_pattern_kind) group = ms_pattern_group(decoder);
    if (kind == &ms_slide_kind) group = ms_slide_group(decoder);
    if (kind == &ms_torus_kind) group = ms_torus_group(decoder);
    if (kind == &ms_vector_kind) group = 1;
#endif
    printf("kind=%s status=ok puzzle=%s tests=%d mismatches=%ld converged=%ld passes=%ld "
           "check_instructions=%llu fault_instructions=%llu decode_instructions=%llu "
           "table_bytes=%zu state_bytes=%zu vector_bits=%d register_group=%d\n",
           kind->name, PUZZLE_NAME, TEST_COUNT, mismatches, converged, passes, (unsigned long long)check,
           (unsigned long long)fault, (unsigned long long)whole, kind->table_bytes(decoder),
           kind->state_bytes(decoder), lanes8 * 8, group);
    return mismatches ? 1 : 0;
}
