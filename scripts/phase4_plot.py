"""Phase 4 figure: instructions per BP pass against vector length, for the three decoders.

Reads results/phase4.json (made by scripts/phase4_run.py) and writes results/phase4_vector_length.png.

Usage:
    python scripts/phase4_plot.py [puzzle key, default bb144]

Needs matplotlib.
"""
import json
import os
import sys

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "scripts"))
from phase4_run import RESULTS_JSON, per_pass  # noqa: E402

# Colours and inks (validated two-colour set: blue and orange; shape repeats the colour)
BLUE, ORANGE = "#257de0", "#f47230"
INK, INK_2, GRID, AXIS = "#191919", "#666666", "#e7e7e7", "#c2c2c2"


def main() -> None:
    key = sys.argv[1] if len(sys.argv) > 1 else "bb144"
    with open(RESULTS_JSON) as handle:
        block = json.load(handle)[key]
    tests = block["puzzle"]["tests"]
    series = {"scalar": [], "vector": [], "pattern": []}
    for result in block["spike"]:
        numbers = per_pass(result, tests)
        if numbers:
            series[result["decoder"]].append((result["vector_bits"], numbers["pass"]))
    plain = series["scalar"][0][1]

    fig, ax = plt.subplots(figsize=(7.2, 4.6))
    bits = sorted({b for b, _ in series["vector"]})
    ax.axhline(plain, color=INK_2, linewidth=1.5, linestyle=(0, (4, 3)), zorder=2)
    ax.text(bits[0], plain * 1.13, f"Plain C, no vectors: {plain:,.0f}", color=INK_2, fontsize=9.5, va="bottom")
    labels = {
        "vector": ("Ordinary vector decoder\n(looks values up in memory)", BLUE, "o"),
        "pattern": ("Pattern-aware decoder\n(no memory lookups)", ORANGE, "s"),
    }
    for name, (label, colour, marker) in labels.items():
        points = sorted(series[name])
        xs, ys = [b for b, _ in points], [v for _, v in points]
        ax.plot(xs, ys, color=colour, linewidth=2, marker=marker, markersize=8, markeredgecolor="white",
                markeredgewidth=1.5, zorder=3)
        other = dict(series["pattern" if name == "vector" else "vector"])
        for x, y in points:
            above = y >= other.get(x, 0)  # the higher of the two points carries its number above
            ax.annotate(f"{y:,.0f}", (x, y), textcoords="offset points", xytext=(0, 9 if above else -15),
                        ha="center", fontsize=8.5, color=INK_2)
        ax.annotate(label, (xs[-1], ys[-1]), textcoords="offset points", xytext=(24, 0), va="center",
                    fontsize=9.5, color=INK)
    missing = [b for b in bits if b not in dict(series["pattern"])]
    if missing:
        first = min(dict(series["pattern"]))
        ax.annotate(f"needs {first} bits or more", (first, dict(series["pattern"])[first]), textcoords="offset points",
                    xytext=(-12, -4), ha="right", va="center", fontsize=8.5, color=INK_2)

    ax.set_xscale("log", base=2)
    ax.set_yscale("log")
    ax.set_xticks(bits)
    ax.set_xticklabels([str(b) for b in bits])
    ax.minorticks_off()
    ax.set_xlim(bits[0] / 1.25, bits[-1] * 1.25)
    ax.set_ylim(min(v for _, v in series["vector"]) / 1.8, plain * 2.2)
    ax.set_xlabel("Vector length (bits)", color=INK, fontsize=10)
    ax.set_ylabel("Instructions per BP pass", color=INK, fontsize=10)
    ax.grid(axis="y", color=GRID, linewidth=1, zorder=0)
    ax.set_axisbelow(True)
    for side in ("top", "right"):
        ax.spines[side].set_visible(False)
    for side in ("left", "bottom"):
        ax.spines[side].set_color(AXIS)
    ax.tick_params(colors=INK_2, labelsize=9)
    info = block["puzzle"]
    fig.suptitle("Instructions the decoder runs per pass, by vector length", x=0.02, ha="left", fontsize=12.5,
                 color=INK, fontweight="bold")
    ax.set_title(f"{block['label']} ({info['edges']:,} connections). Counts of instructions, not time.",
                 loc="left", fontsize=9, color=INK_2, pad=10)
    fig.subplots_adjust(left=0.11, right=0.70, top=0.84, bottom=0.12)
    out = os.path.join(ROOT, "results", "phase4_vector_length.png")
    fig.savefig(out, dpi=200, facecolor="white")
    print("wrote", out)


if __name__ == "__main__":
    main()
