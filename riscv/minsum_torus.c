/* Pattern-aware vector decoder with the custom "torus rotate" instruction.
 *
 * Same decoder as minsum_pattern.c. The one difference: lanes are re-ordered
 * by one custom instruction (torus.h) in place of a general register permute
 * with a table of lane numbers. It only runs where that instruction exists
 * (Spike with riscv/spike_ext/torus_ext.cc).
 */
#define MS_TORUS 1
#include "minsum_pattern.c"
