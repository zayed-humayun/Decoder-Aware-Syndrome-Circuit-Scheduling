/* Counting for the retry decoders (see rt_enter in retry.h). */
#include <time.h>

#include "retry.h"

int rt_counting = 0;
int rt_section = RT_OUTSIDE;
uint64_t rt_last = 0;
uint64_t rt_count[RT_SECTIONS];
char *rt_trace = 0;
size_t rt_trace_length = 0, rt_trace_room = 0;

uint64_t rt_clock(void) {
    struct timespec now;
    clock_gettime(CLOCK_MONOTONIC, &now);
    return (uint64_t)now.tv_sec * 1000000000u + (uint64_t)now.tv_nsec;
}
