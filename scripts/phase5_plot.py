"""Phase 5 figure: estimated cycles per BP pass for each decoder, on each measured processor.

Reads results/phase5.json (made by scripts/phase5_run.py) and writes results/phase5_time_estimate.png.

Usage:
    python scripts/phase5_plot.py [puzzle key, default bb144]

Needs matplotlib.
"""
import json
import os
import sys

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402
from matplotlib.patches import Patch  # noqa: E402

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
RESULTS_JSON = os.path.join(ROOT, "results", "phase5.json")

# Colours and inks (the same validated two-colour set as the other figures)
BLUE, ORANGE = "#257de0", "#f47230"
INK, INK_2, GRID, AXIS = "#191919", "#666666", "#e7e7e7", "#c2c2c2"
ROWS = (
    ("vector", None, "Ordinary vector decoder"),
    ("pattern", None, "Pattern-aware, general permute"),
    ("slide", None, "Pattern-aware, standard slides"),
    ("torus", "two slides", "Pattern-aware, new instruction\n(priced as two slides)"),
    ("torus", "one slide", "Pattern-aware, new instruction\n(priced as one slide)"),
)


def main() -> None:
    key = sys.argv[1] if len(sys.argv) > 1 else "bb144"
    with open(RESULTS_JSON) as handle:
        data = json.load(handle)
    block = data["puzzles"][key]
    chips = [c for c in data["chips"] if any(e["chip"] == c for e in block["estimates"])]

    fig, axes = plt.subplots(2, 2, figsize=(10.4, 6.6))
    for ax, chip_key in zip(axes.ravel(), chips):
        chip = data["chips"][chip_key]
        moving, rest, labels = [], [], []
        for decoder, rotate, label in ROWS:
            row = next(e for e in block["estimates"]
                       if e["chip"] == chip_key and e["decoder"] == decoder and e["rotate"] == rotate and e["plain"] == "measured")
            lanes = (row["cycles"]["memory lookup"] + row["cycles"]["lane shuffle"]) / 1000
            moving.append(lanes)
            rest.append(row["total"] / 1000 - lanes)
            labels.append(label)
        positions = list(range(len(ROWS)))[::-1]
        ax.barh(positions, rest, height=0.56, color=BLUE, edgecolor="white", linewidth=1.5, zorder=3)
        ax.barh(positions, moving, left=rest, height=0.56, color=ORANGE, edgecolor="white", linewidth=1.5, zorder=3)
        longest = max(a + b for a, b in zip(rest, moving))
        for y, a, b in zip(positions, rest, moving):
            ax.text(a + b + longest * 0.015, y, f"{a + b:,.0f}", va="center", ha="left", fontsize=9, color=INK)
        ax.set_yticks(positions)
        ax.set_yticklabels(labels if ax in axes[:, 0] else [], fontsize=9, color=INK)
        ax.set_xlim(0, longest * 1.14)
        ax.set_title(f"{chip['name']}  ({chip['vector_bits']}-bit vectors)", loc="left", fontsize=10, color=INK, fontweight="bold", pad=6)
        ax.grid(axis="x", color=GRID, linewidth=1, zorder=0)
        ax.set_axisbelow(True)
        for side in ("top", "right", "left"):
            ax.spines[side].set_visible(False)
        ax.spines["bottom"].set_color(AXIS)
        ax.tick_params(axis="x", colors=INK_2, labelsize=8.5)
        ax.tick_params(axis="y", length=0)
        if ax in axes[-1, :]:
            ax.set_xlabel("Thousand cycles per BP pass (estimate)", color=INK_2, fontsize=9)
    for ax in axes.ravel()[len(chips):]:
        ax.set_visible(False)

    info = block["puzzle"]
    fig.suptitle("Estimated time for one decoder pass, on four measured RISC-V processors", x=0.015, ha="left",
                 fontsize=12.5, color=INK, fontweight="bold", y=0.985)
    fig.text(0.015, 0.925, f"{block['label']} ({info['edges']:,} connections). Every executed instruction priced with its measured "
             "cycles on that processor;\nan estimate, not a cycle-accurate simulation. The new instruction's price is an assumption.",
             fontsize=9, color=INK_2, va="top")
    fig.legend(handles=[Patch(color=ORANGE, label="Fetching or re-ordering lanes (memory lookups, permutes, slides, the new instruction)"),
                        Patch(color=BLUE, label="Everything else")],
               loc="upper left", bbox_to_anchor=(0.012, 0.875), ncol=2, frameon=False, fontsize=9, labelcolor=INK,
               handlelength=1.2, columnspacing=1.8)
    fig.subplots_adjust(left=0.235, right=0.985, top=0.775, bottom=0.085, hspace=0.42, wspace=0.10)
    out = os.path.join(ROOT, "results", "phase5_time_estimate.png")
    fig.savefig(out, dpi=200, facecolor="white")
    print("wrote", out)


if __name__ == "__main__":
    main()
