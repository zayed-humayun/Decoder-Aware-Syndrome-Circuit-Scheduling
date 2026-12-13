// Spike extension: the "torus rotate" vector instruction used by the pattern-aware decoder.
//
//   vtrot.vx vd, vs2, rs1
//
// The lanes of a vector are read as an l-by-m grid, row by row (lane p = i*m + j), and moved
// by (a, b) with wrap-around in both directions:
//
//   vd[i*m + j] = vs2[((i + a) mod l)*m + ((j + b) mod m)]        for lanes below l*m
//   vd[p]       = vs2[p]                                           for lanes from l*m up to vl
//
// x[rs1] packs the four numbers, 8 bits each: a | b << 8 | l << 16 | m << 24.
// Lanes are SEW bits wide; vl and the register group (LMUL) come from vtype as usual.
// vd and vs2 must be different register groups. l*m must fit in the register group.
//
// Encoding (custom-0 opcode): funct7 = 0000001, vs2, rs1, funct3 = 100, vd, opcode = 0001011.
// In assembly:  .insn r 0x0b, 0x4, 0x01, vd, rs1, vs2
//
// Build against an installed Spike (headers in <prefix>/include):
//   g++ -O2 -shared -fPIC -std=c++2a -I<prefix>/include -I<prefix>/include/riscv torus_ext.cc -o libtorus.so
// Use:
//   spike --extlib=./libtorus.so --extension=torus --isa=rv64gcv_zicntr_zvl256b pk program
#include <string>
#include <vector>

#include "disasm.h"
#include "encoding.h"
#include "extension.h"
#include "processor.h"
#include "trap.h"

static const insn_bits_t VTROT_MATCH = 0x0200400b;
static const insn_bits_t VTROT_MASK = 0xfe00707f;

template <typename T>
static void rotate(processor_t* p, reg_t vd, reg_t vs2, reg_t vl, reg_t l, reg_t m, reg_t a, reg_t b)
{
  const reg_t lanes = l * m;
  std::vector<T> out(vl);
  for (reg_t lane = 0; lane < vl; lane++) {
    reg_t from = lane;
    if (lane < lanes)
      from = ((lane / m + a) % l) * m + (lane % m + b) % m;
    out[lane] = p->VU.elt<T>(vs2, from);
  }
  for (reg_t lane = 0; lane < vl; lane++)
    p->VU.elt<T>(vd, lane, true) = out[lane];
}

static reg_t vtrot_vx(processor_t* p, insn_t insn, reg_t pc)
{
  state_t* state = p->get_state();
  auto require = [&](bool ok) { if (!ok) throw trap_illegal_instruction(insn.bits()); };

  require(p->any_vector_extensions() && state->sstatus->enabled(SSTATUS_VS));
  require(!p->VU.vill);
  require(p->VU.vstart->read() == 0);

  const reg_t vd = insn.rd(), vs2 = insn.rs2();
  const reg_t group = p->VU.vflmul >= 1 ? (reg_t)p->VU.vflmul : 1;
  require(vd % group == 0 && vs2 % group == 0 && vd != vs2);

  const reg_t packed = state->XPR[insn.rs1()];
  const reg_t l = (packed >> 16) & 0xff, m = (packed >> 24) & 0xff;
  require(l > 0 && m > 0 && l * m <= p->VU.vlmax);
  const reg_t a = (packed & 0xff) % l, b = ((packed >> 8) & 0xff) % m;
  const reg_t vl = p->VU.vl->read();

  state->log_reg_write[3] = {0, 0};
  state->sstatus->dirty(SSTATUS_VS);
  switch (p->VU.vsew) {
    case 8: rotate<uint8_t>(p, vd, vs2, vl, l, m, a, b); break;
    case 16: rotate<uint16_t>(p, vd, vs2, vl, l, m, a, b); break;
    case 32: rotate<uint32_t>(p, vd, vs2, vl, l, m, a, b); break;
    default: rotate<uint64_t>(p, vd, vs2, vl, l, m, a, b); break;
  }
  p->VU.vstart->write(0);
  return pc + 4;
}

struct : public arg_t {
  std::string to_string(insn_t insn) const override { return vr_name[insn.rd()]; }
} arg_vd;
struct : public arg_t {
  std::string to_string(insn_t insn) const override { return vr_name[insn.rs2()]; }
} arg_vs2;
struct : public arg_t {
  std::string to_string(insn_t insn) const override { return xpr_name[insn.rs1()]; }
} arg_rs1;

class torus_t : public extension_t
{
 public:
  const char* name() const override { return "torus"; }

  std::vector<insn_desc_t> get_instructions(const processor_t&) override {
    return {{VTROT_MATCH, VTROT_MASK, vtrot_vx, vtrot_vx, vtrot_vx, vtrot_vx, vtrot_vx, vtrot_vx, vtrot_vx, vtrot_vx}};
  }

  std::vector<disasm_insn_t*> get_disasms(const processor_t*) override {
    return {new disasm_insn_t("vtrot.vx", VTROT_MATCH, VTROT_MASK, {&arg_vd, &arg_vs2, &arg_rs1})};
  }
};

REGISTER_EXTENSION(torus, []() { static torus_t ext; return &ext; })
