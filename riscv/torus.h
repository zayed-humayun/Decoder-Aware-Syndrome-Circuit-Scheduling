/* The "torus rotate" custom vector instruction (see riscv/spike_ext/torus_ext.cc).
 *
 *   vtrot.vx vd, vs2, rs1      vd[i*m + j] = vs2[((i + a) mod l)*m + ((j + b) mod m)]
 *
 * with x[rs1] = a | b << 8 | l << 16 | m << 24. It only runs on a processor
 * (or simulator) that has the instruction.
 */
#ifndef TORUS_H
#define TORUS_H
#if defined(__riscv_vector)
#include <riscv_vector.h>
#include <stdint.h>

static inline uint32_t torus_step(unsigned a, unsigned b, unsigned l, unsigned m) {
    return (uint32_t)(a | b << 8 | l << 16 | m << 24);
}

/* The compiler does not know which lane size the instruction needs, so each use sets it first.
 * The block is not marked volatile: it touches registers only, and the compiler may then keep
 * unrelated values in registers across it. */
#define TORUS_ROTATE(NAME, TYPE, WIDTH, GROUP)                                                      \
    static inline TYPE NAME(TYPE in, unsigned long step, size_t vl) {                               \
        TYPE out;                                                                                   \
        __asm__("vsetvli zero, %[vl], " #WIDTH ", " #GROUP ", ta, ma\n\t"                           \
                         ".insn r 0x0b, 0x4, 0x01, %[out], %[step], %[in]"                          \
                         : [out] "=&vr"(out)                                                        \
                         : [in] "vr"(in), [step] "r"(step), [vl] "r"(vl)                            \
                         : "vl", "vtype");                                                          \
        return out;                                                                                 \
    }

TORUS_ROTATE(torus_rotate_i8m1, vint8m1_t, e8, m1)
TORUS_ROTATE(torus_rotate_i8m2, vint8m2_t, e8, m2)
TORUS_ROTATE(torus_rotate_i8m4, vint8m4_t, e8, m4)
TORUS_ROTATE(torus_rotate_i16m2, vint16m2_t, e16, m2)
TORUS_ROTATE(torus_rotate_i16m4, vint16m4_t, e16, m4)
TORUS_ROTATE(torus_rotate_i16m8, vint16m8_t, e16, m8)

#endif
#endif
