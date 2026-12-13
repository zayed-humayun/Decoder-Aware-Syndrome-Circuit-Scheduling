"""Phase 5: copy the instruction timings the cost model needs out of a clone of rvv-bench-results.

Source: https://github.com/camel-cdr/rvv-bench-results (by camel-cdr and contributors).
Each processor's page has tables of "measured cycle averages when unrolling and looping over the given
instruction, which should estimate the instruction throughput", one row per instruction and one column
per lane size and register group. This script keeps the rows our decoders execute, for a few processors
with vectors of 256 bits or more, plus the speed of the source's 4-bit lookup-table loop that uses an
indexed load (the tables have no row for indexed loads).

The clone is only read as text. Usage:
    python scripts/phase5_timings.py --clone /path/to/rvv-bench-results
"""
import argparse
import json
import os
import re
import statistics
import subprocess

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
OUT = os.path.join(ROOT, "data", "rvv_timings.json")

CHIPS = {
    "spacemit_x60": {"name": "SpacemiT X60", "vector_bits": 256,
                     "about": "in-order core of the SpacemiT K1 (Banana Pi BPI-F3 board), 1.6 GHz"},
    "spacemit_x100": {"name": "SpacemiT X100", "vector_bits": 256,
                      "about": "4-wide out-of-order core of the SpacemiT K3, 2.4 GHz"},
    "tt_asc_x": {"name": "Tenstorrent Ascalon X", "vector_bits": 256,
                 "about": "wide out-of-order core with two 256-bit vector units"},
    "spacemit_a100": {"name": "SpacemiT A100", "vector_bits": 1024,
                      "about": "2-wide in-order core of the SpacemiT K3 with 1024-bit vectors, 2.1 GHz"},
}
# instructions the decoders execute (first word of a table row)
NEEDED = {
    "add", "mul", "vcpop.m", "vle8.v", "vle16.v", "vse8.v", "vse16.v", "vlse16.v", "vlm.v", "vsm.v",
    "vmax.vv", "vmax.vx", "vmin.vv", "vmerge.vvm", "vmseq.vv", "vmslt.vx", "vmsne.vi", "vmsne.vx", "vmv.v.x", "vmv.v.v",
    "vmv.v.i", "vmv1r.v", "vmv2r.v", "vmv4r.v", "vmv8r.v", "vmxor.mm", "vmclr.m", "vmnot.m", "vmand.mm", "vmor.mm",
    "vnclip.wi", "vnclip.wx", "vrgather.vv", "vrgatherei16.vv", "vrsub.vi", "vrsub.vx", "vsra.vx", "vsra.vi", "vsub.vv",
    "vadd.vv", "vand.vi", "vwadd.wv", "vwsub.wv", "vslidedown.vx", "vslideup.vx", "vslidedown.vi", "vslideup.vi",
    "vmv.s.x", "vmv.x.s", "vadd.vx", "vadd.vi", "vneg.v", "vmsgt.vx", "vmsle.vx", "vmsgt.vi", "vmsle.vi", "vmslt.vv",
}
TABLE = "tblMaa"  # full vector length, tail and masked-off lanes "agnostic"


def tables(text: str) -> dict:
    out = {}
    pattern = r'<table id="(tbl\w+)"[^>]*>\s*<thead><tr>(.*?)</tr></thead>\s*<tbody>(.*?)</tbody>'
    for found in re.finditer(pattern, text, re.S):
        columns = re.findall(r"<th>([^<]*)</th>", found.group(2))[1:]
        rows = {}
        for row in re.finditer(r"<tr><td>([^<]+)</td>(.*?)</tr>", found.group(3), re.S):
            values = re.findall(r"<td>([^<]*)</td>", row.group(2))
            rows[row.group(1).strip()] = dict(zip(columns, values))
        out[found.group(1)] = rows
    return out


def lookup_speed(text: str) -> dict:
    """Bytes per cycle of the LUT4 loop with an indexed load, per register group, for data that fits in the cache."""
    labels = json.loads(re.search(r"labels:\s*(\[.*?\])", text, re.S).group(1).replace(",]", "]"))
    data = json.loads(re.sub(r",\s*\]", "]", re.search(r"data:\s*(\[\s*\[.*?\]\s*,?\s*\])", text, re.S).group(1)))
    sizes = data[0]
    out = {}
    for group in ("m1", "m2", "m4", "m8"):
        name = f"rvv_vluxei8_{group}"
        if name not in labels:
            continue
        series = data[labels.index(name)]
        values = [v for size, v in zip(sizes, series) if 2000 <= size <= 16000 and v]
        if values:
            out[group] = round(statistics.median(values), 4)
    return out


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--clone", required=True, help="folder holding a clone of rvv-bench-results")
    args = parser.parse_args()
    commit = subprocess.run(["git", "-C", args.clone, "log", "-1", "--format=%H %cs"], capture_output=True, text=True).stdout.split()
    out = {
        "source": {
            "repository": "https://github.com/camel-cdr/rvv-bench-results",
            "commit": commit[0] if commit else "unknown",
            "commit_date": commit[1] if len(commit) > 1 else "unknown",
            "licence": "the repository's README says MIT",
            "what": "measured cycle averages when unrolling and looping over one instruction (an estimate of its "
                    "throughput), at the full vector length, per lane size and register group",
            "table": TABLE,
        },
        "chips": {},
    }
    for folder, about in CHIPS.items():
        with open(os.path.join(args.clone, folder, "index.html"), encoding="utf-8", errors="replace") as handle:
            rows = tables(handle.read()).get(TABLE, {})
        kept = {}
        for row, cells in rows.items():
            if row.split()[0] not in NEEDED:
                continue
            numbers = {}
            for column, value in cells.items():
                if column.startswith(("e8", "e16")) and value.strip():
                    try:
                        numbers[column] = float(value)
                    except ValueError:
                        pass
            if numbers:
                kept[row] = numbers
        speed = {}
        path = os.path.join(args.clone, folder, "LUT4.html")
        if os.path.exists(path):
            with open(path, encoding="utf-8", errors="replace") as handle:
                speed = lookup_speed(handle.read())
        out["chips"][folder] = {**about, "rows": kept, "lookup_loop_bytes_per_cycle": speed}
        print(f"{about['name']}: {len(kept)} rows, lookup loop {speed}")
    os.makedirs(os.path.dirname(OUT), exist_ok=True)
    with open(OUT, "w") as handle:
        json.dump(out, handle, indent=1)
    print("wrote", OUT)


if __name__ == "__main__":
    main()
