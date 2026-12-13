/* Plain C decoder: one connection at a time. See minsum.h and das/minsum.py. */
#include <stdlib.h>
#include <string.h>

#include "minsum.h"

int ms_count_instructions = 0;

struct ms_decoder {
    const ms_puzzle *p;
    int8_t *message; /* one per connection */
    int16_t *total;  /* one per fault */
};

static ms_decoder *create(const ms_puzzle *p) {
    ms_decoder *d = malloc(sizeof *d);
    d->p = p;
    d->message = malloc((size_t)p->edges);
    d->total = malloc((size_t)p->cols * sizeof(int16_t));
    return d;
}

static void decode(ms_decoder *d, const uint8_t *syndrome, int max_passes, uint8_t *guess, ms_result *result) {
    const ms_puzzle *p = d->p;
    int8_t *message = d->message;
    int16_t *total = d->total;
    memset(message, 0, (size_t)p->edges);
    memcpy(total, p->llr, (size_t)p->cols * sizeof(int16_t));
    result->count_check = result->count_fault = 0;

    for (int number = 1;; number++) {
        const int shift = number < 7 ? number : 7;
        int unsatisfied = 0;
        uint64_t t0 = ms_instret();
        /* detectors to faults (and: does the current guess fit?) */
        for (int i = 0; i < p->rows; i++) {
            const uint32_t first = p->row_ptr[i], end = p->row_ptr[i + 1];
            int min1 = MS_LIMIT, min2 = MS_LIMIT, sign = syndrome[i], parity = 0;
            for (uint32_t e = first; e < end; e++) {
                int t = total[p->col[e]];
                parity ^= (t < 0);
                int v = t - message[e];
                if (v > MS_LIMIT) v = MS_LIMIT;
                if (v < -MS_LIMIT) v = -MS_LIMIT;
                message[e] = (int8_t)v;
                int a = v < 0 ? -v : v;
                sign ^= (v < 0);
                if (a < min1) {
                    min2 = min1;
                    min1 = a;
                } else if (a < min2) {
                    min2 = a;
                }
            }
            unsatisfied += (parity != syndrome[i]);
            for (uint32_t e = first; e < end; e++) {
                int v = message[e];
                int a = v < 0 ? -v : v;
                int out = (a == min1) ? min2 : min1;
                out -= out >> shift;
                message[e] = (int8_t)((sign ^ (v < 0)) ? -out : out);
            }
        }
        uint64_t t1 = ms_instret();
        result->count_check += t1 - t0;
        if (unsatisfied == 0 || number > max_passes) {
            result->passes = number - 1;
            result->converged = (unsatisfied == 0);
            break;
        }
        /* faults add up what they received */
        memcpy(total, p->llr, (size_t)p->cols * sizeof(int16_t));
        for (int e = 0; e < p->edges; e++) total[p->col[e]] += message[e];
        result->count_fault += ms_instret() - t1;
    }
    for (int j = 0; j < p->cols; j++) guess[j] = total[j] < 0;
}

static size_t table_bytes(const ms_decoder *d) {
    return (size_t)(d->p->rows + 1) * sizeof(uint32_t) + (size_t)d->p->edges * sizeof(uint16_t);
}

static size_t state_bytes(const ms_decoder *d) {
    return (size_t)d->p->edges + (size_t)d->p->cols * sizeof(int16_t);
}

const ms_kind ms_scalar_kind = {"scalar", create, decode, table_bytes, state_bytes};
