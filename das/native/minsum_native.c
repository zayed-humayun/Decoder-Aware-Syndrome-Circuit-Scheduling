/* The whole-number min-sum decoder of das/minsum.py in plain C, for this
 * computer (not RISC-V). It exists only to make the Python studies fast; it
 * must give exactly the same guess, the same number of passes and the same
 * flip counts as das/minsum.py (tests/test_retries_search_windows.py compares them).
 *
 * Built on demand by das/native.py:  cc -O2 -shared -fPIC minsum_native.c
 */
#include <stdint.h>
#include <string.h>

/* Returns the number of passes used; *converged is 1 if the guess fits the
 * syndrome. flips may be NULL; otherwise flips[f] counts how often the guess
 * for fault f changed from one pass to the next (the caller zeroes it).
 * total (cols entries) and message (row_ptr[rows] entries) are work space. */
int das_minsum_decode(int rows, int cols, const int32_t *row_ptr, const int32_t *col,
                      const int16_t *llr, const uint8_t *syndrome, int max_passes, int limit,
                      uint8_t *guess, int32_t *flips, int32_t *converged,
                      int32_t *total, int32_t *message) {
    const int edges = row_ptr[rows];
    for (int c = 0; c < cols; c++) {
        total[c] = llr[c];
        guess[c] = llr[c] < 0;
    }
    memset(message, 0, (size_t)edges * sizeof(int32_t));
    for (int number = 1;; number++) {
        int fits = 1;
        for (int r = 0; r < rows && fits; r++) {
            int parity = 0;
            for (int e = row_ptr[r]; e < row_ptr[r + 1]; e++) parity ^= total[col[e]] < 0;
            fits = parity == (syndrome[r] & 1);
        }
        if (fits || number > max_passes) {
            *converged = fits;
            return number - 1;
        }
        const int shift = number < 7 ? number : 7;
        /* detectors to faults */
        for (int r = 0; r < rows; r++) {
            int smallest = limit + 1, second = limit, ties = 0, parity = syndrome[r] & 1;
            for (int e = row_ptr[r]; e < row_ptr[r + 1]; e++) {
                int value = total[col[e]] - message[e];
                if (value > limit) value = limit;
                if (value < -limit) value = -limit;
                message[e] = value;
                const int size = value < 0 ? -value : value;
                parity ^= value < 0;
                if (size < smallest) {
                    if (smallest <= limit) second = smallest;
                    smallest = size;
                    ties = 1;
                } else if (size == smallest) {
                    ties++;
                } else if (size < second) {
                    second = size;
                }
            }
            if (ties >= 2) second = smallest;
            for (int e = row_ptr[r]; e < row_ptr[r + 1]; e++) {
                const int value = message[e];
                const int size = value < 0 ? -value : value;
                int out = size == smallest ? second : smallest;
                out -= out >> shift;
                message[e] = (parity ^ (value < 0)) ? -out : out;
            }
        }
        /* faults add up */
        for (int c = 0; c < cols; c++) total[c] = llr[c];
        for (int e = 0; e < edges; e++) total[col[e]] += message[e];
        for (int c = 0; c < cols; c++) {
            const uint8_t now = total[c] < 0;
            if (flips) flips[c] += now != guess[c];
            guess[c] = now;
        }
    }
}
