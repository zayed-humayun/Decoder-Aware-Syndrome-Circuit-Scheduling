"""Phase 5: a simple time estimate for the RISC-V decoders.

Every instruction a decoder executes in one BP pass is given a price in processor cycles, taken from
published per-instruction measurements on real RISC-V processors (data/rvv_timings.json, copied from
https://github.com/camel-cdr/rvv-bench-results by scripts/phase5_timings.py). The estimate for a pass is
the sum of the prices.

What this is: a first-order estimate. Each price is the instruction's measured throughput when it runs in
a tight loop on its own, so the sum ignores cache misses, branch mispredictions and the way neighbouring
instructions overlap or wait for each other. It is not a cycle-accurate simulation.

Prices that are not measured directly, and the rule used instead:

  plain instruction        the processor's measured cost of an `add` (a second estimate uses 1 cycle)
  vsetvli                  the same as a plain instruction
  whole-register load,     the unit-stride load or store of the same number of registers
  store (vl4re8.v, ...)
  memory lookup            per lane, from the source's 4-bit lookup-table loop (load, mask, indexed load,
  (vluxei16.v)             store): the loop's measured cycles minus the other instructions, divided by
                           the lanes. The tables have no row for indexed loads, so this is the least
                           certain price; 16-bit lanes are assumed to cost the same as 8-bit lanes
  torus rotate (vtrot.vx)  the instruction exists on no processor. It is priced like the standard slide
                           instructions, which do the same kind of work (move every lane by a run-time
                           amount): "one slide" = one vslidedown.vx, "two slides" = one vslidedown.vx
                           plus one vslideup.vx, at the same lane size and register group
"""
import json
import os
import re

KINDS = ("plain", "load/store", "memory lookup", "lane shuffle", "arithmetic")
ROTATE_PRICES = {"one slide": ("vslidedown.vx",), "two slides": ("vslidedown.vx", "vslideup.vx")}
DATA = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "data", "rvv_timings.json")
_MEMORY = re.compile(r"v(?:le|se|lse|sse)(\d+)\.v")
_WHOLE_LOAD = re.compile(r"vl(\d)re(\d+)\.v")
_WHOLE_STORE = re.compile(r"vs(\d)r\.v")
_WHOLE_COPY = re.compile(r"vmv(\d)r\.v")


def load_timings(path: str = DATA) -> dict:
    with open(path) as handle:
        return json.load(handle)


def column(sew: int, lmul: float) -> str:
    """The timing tables' name for a lane size and register group, e.g. e8m4 or e16mf2."""
    return f"e{sew}mf{round(1 / lmul)}" if lmul < 1 else f"e{sew}m{round(lmul)}"


def _cells(chip: dict, name: str, masked: bool) -> dict | None:
    for row, cells in chip["rows"].items():
        if row.split()[0] == name and row.endswith("v0.t") == masked:
            return cells
    return None


def _measured(chip: dict, name: str, masked: bool, sew: int, lmul: float) -> float | None:
    cells = _cells(chip, name, masked)
    if cells is None and name[-1:] in ("x", "i"):  # the tables may hold only the other operand form
        cells = _cells(chip, name[:-1] + ("i" if name[-1] == "x" else "x"), masked)
    if cells is None:
        return None
    value = cells.get(column(sew, lmul))
    if value is None:
        memory = _MEMORY.fullmatch(name)
        if memory:  # a load or store of lanes wider or narrower than the lane size in force
            width = int(memory.group(1))
            value = cells.get(column(width, lmul * width / sew))
    return value


def plain_price(chip: dict) -> float:
    """Cycles for one ordinary instruction: the processor's measured `add`."""
    return _cells(chip, "add", False)["e8m1"]


def lookup_price_per_lane(chip: dict, plain: float | None = None) -> float:
    """Cycles per lane of an indexed load, from the source's lookup-table loop at register group 1."""
    plain = plain_price(chip) if plain is None else plain
    lanes = chip["vector_bits"] // 8
    loop = lanes / chip["lookup_loop_bytes_per_cycle"]["m1"]
    others = sum(_measured(chip, name, False, 8, 1.0) for name in ("vle8.v", "vand.vi", "vse8.v")) + 4 * plain
    return max(loop - others, 0.0) / lanes


def instruction_price(chip: dict, name: str, masked: bool, sew: int, lmul: float, rotate: str = "two slides",
                      plain: float | None = None) -> float | None:
    """Cycles for one instruction, or None if there is no price (memory lookups are priced per lane instead)."""
    if not name.startswith("v") or name.startswith("vset"):
        return plain_price(chip) if plain is None else plain
    if name == "vtrot.vx":
        parts = [_measured(chip, part, False, sew, lmul) for part in ROTATE_PRICES[rotate]]
        return None if None in parts else sum(parts)
    whole = _WHOLE_LOAD.fullmatch(name)
    if whole:
        return _measured(chip, f"vle{whole.group(2)}.v", False, int(whole.group(2)), float(whole.group(1)))
    whole = _WHOLE_STORE.fullmatch(name)
    if whole:
        return _measured(chip, "vse8.v", False, 8, float(whole.group(1)))
    whole = _WHOLE_COPY.fullmatch(name)
    if whole:
        value = _measured(chip, name, False, sew, lmul)
        return value if value is not None else _measured(chip, name, False, 8, float(whole.group(1)))
    return _measured(chip, name, masked, sew, lmul)


def kind_of(name: str) -> str:
    if not name.startswith("v") or name.startswith("vset"):
        return "plain"
    base = name.partition(".")[0]
    if re.fullmatch(r"v[ls][uo]xei\d+", base):
        return "memory lookup"
    if base in ("vrgather", "vrgatherei16", "vtrot", "vslidedown", "vslideup"):
        return "lane shuffle"
    if base in ("vlm", "vsm") or _MEMORY.fullmatch(name) or _WHOLE_LOAD.fullmatch(name) or _WHOLE_STORE.fullmatch(name):
        return "load/store"
    return "arithmetic"


def cycles_per_pass(chip: dict, run: dict, lookup_lanes: dict | None = None, rotate: str = "two slides",
                    plain: float | None = None) -> dict:
    """Estimated cycles in one BP pass, by kind of instruction.

    run: a result of scripts/phase4_profile.profile (its "executed" lists, "passes" and "decodes").
    lookup_lanes: lanes one sweep loads from memory by index, {"check": ..., "fault": ...}.
    Returns {"cycles": {kind: cycles}, "total": cycles, "unpriced": {instruction: executions per pass}}.
    """
    sweeps = {"check": run["passes"] + run["decodes"], "fault": run["passes"]}  # a decode ends with one more check
    out = dict.fromkeys(KINDS, 0.0)
    unpriced: dict = {}
    per_lane = None
    for half, entries in run["executed"].items():
        for name, masked, sew, lmul, count in entries:
            what = kind_of(name)
            if what == "memory lookup":
                if lookup_lanes is None:
                    unpriced[name] = unpriced.get(name, 0.0) + count / sweeps[half]
                continue  # priced below, per lane
            price = instruction_price(chip, name, masked, sew, lmul, rotate, plain)
            if price is None:
                unpriced[f"{name} {column(sew, lmul)}"] = unpriced.get(f"{name} {column(sew, lmul)}", 0.0) + count / sweeps[half]
                continue
            out[what] += price * count / sweeps[half]
        if lookup_lanes and lookup_lanes.get(half) and any(kind_of(entry[0]) == "memory lookup" for entry in entries):
            per_lane = lookup_price_per_lane(chip, plain) if per_lane is None else per_lane
            out["memory lookup"] += per_lane * lookup_lanes[half]
    return {"cycles": out, "total": sum(out.values()), "unpriced": unpriced}


def _stand_in_price(chip: dict, name: str, masked: bool, sew: int, lmul: float) -> float | None:
    """A price for the few instructions the timing tables have no row or column for, from the nearest one they have.

    These are instructions the compiler chooses on its own in code that runs once per decode:
      vmerge.vim / vmerge.vxm          as vmerge.vvm
      vle32.v, vse32.v, vle64.v, ...   as the 8-bit load or store of the same number of registers
      vslide1down.vx                   as vslidedown.vx
      register groups below 1          as register group 1 (an upper bound)
      lane sizes without a column      as 8-bit lanes in the same register group (the same registers' worth of work)
    """
    whole = max(lmul, 1.0)
    if name in ("vmerge.vim", "vmerge.vxm"):
        return _measured(chip, "vmerge.vvm", False, sew, whole)
    memory = _MEMORY.fullmatch(name)
    if memory and name[1] in "ls" and name[2] == "e":
        width = int(memory.group(1))
        return _measured(chip, f"v{name[1]}e8.v", masked, 8, max(lmul * width / sew, 1.0))
    if name == "vslide1down.vx":
        name = "vslidedown.vx"
    for lanes, group in ((sew, whole), (8, whole)):
        price = instruction_price(chip, name, masked, lanes, group)
        if price is not None:
            return price
    return None


def cycles_of(chip: dict, entries: list, rotate: str = "two slides", plain: float | None = None) -> tuple[float, dict]:
    """Estimated cycles for a list of executed instructions [name, masked, lane bits, register group, count].

    For code without memory lookups (indexed loads have no price per instruction).
    Returns (cycles, {instruction without a price: executions}).
    """
    total = 0.0
    unpriced: dict = {}
    for name, masked, sew, lmul, count in entries:
        price = instruction_price(chip, name, masked, sew, lmul, rotate, plain)
        if price is None:
            price = _stand_in_price(chip, name, masked, sew, lmul)
        if price is None:
            label = f"{name} {column(sew, lmul)}" + (" masked" if masked else "")
            unpriced[label] = unpriced.get(label, 0) + count
            continue
        total += price * count
    return total, unpriced
