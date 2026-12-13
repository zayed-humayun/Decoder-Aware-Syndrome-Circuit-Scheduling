"""Figure for Phases 6 and 8: retries (two codes) and decoding windows.

Reads results/phase6_retries.json and results/phase8_windows.json, writes results/phase6_8_retries_windows.png.

Usage:
    python scripts/phase6_8_plot.py
"""
import os
import sys

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.join(ROOT, "scripts"))
import phase6_retries as retries  # noqa: E402
import phase8_windows as windows  # noqa: E402
from das import get_code, wilson_interval  # noqa: E402

BLUE, ORANGE, INK, MUTED, GRID = "#257de0", "#f47230", "#1f2328", "#6b7280", "#e5e7eb"
OUT = os.path.join(ROOT, "results", "phase6_8_retries_windows.png")
ORDER = "published"


def style(ax) -> None:
    for side in ("top", "right"):
        ax.spines[side].set_visible(False)
    for side in ("left", "bottom"):
        ax.spines[side].set_color(GRID)
    ax.tick_params(colors=MUTED, labelsize=9, length=0)
    ax.grid(True, color=GRID, linewidth=0.8)
    ax.set_axisbelow(True)


def retry_panel(ax, data: dict, code: str, p: float, title: str) -> None:
    counts = retries.pooled(data, code, ORDER, p)
    shots = counts["shots"]

    def point(failures):
        low, high = wilson_interval(failures, shots)
        return 100 * failures / shots, 100 * low, 100 * high

    series = (
        ("each retry assumes one fault", BLUE, [(b, f"one_{b}") for b in (1, 3, 7, 10, 14, 20, 50)]),
        ("each retry assumes 1 to 10 faults", ORANGE, [(b, f"mixed_{b}") for b in (10, 50, 100)]),
    )
    for label, colour, points in series:
        xs = [b for b, _ in points]
        values = [point(retries.failures_with(counts, key)) for _, key in points]
        ax.plot(xs, [v[0] for v in values], color=colour, linewidth=2, marker="o", markersize=6, markeredgecolor="white",
                markeredgewidth=1.2, label=label, zorder=3)
        ax.vlines(xs, [v[1] for v in values], [v[2] for v in values], color=colour, linewidth=1, alpha=0.5, zorder=2)
    alone = point(counts["bp_stuck"] + counts["bp_wrong"])
    trusted = point(counts["trusted_failures"])
    ax.axhspan(trusted[1], trusted[2], color=MUTED, alpha=0.12, linewidth=0)
    ax.axhline(trusted[0], color=MUTED, linewidth=1.5, linestyle=(0, (4, 3)))
    ax.axhline(alone[0], color=MUTED, linewidth=1.5, linestyle=(0, (1, 2)))
    ax.text(1, alone[0] * 1.06, f"BP alone: {alone[0]:.1f}%", color=INK, fontsize=9, va="bottom", ha="left")
    ax.text(1, trusted[0] * 0.92, f"trusted decoder (BP + clean-up): {trusted[0]:.1f}%", color=INK, fontsize=9, va="top", ha="left")
    ax.set_xscale("log")
    ax.set_yscale("log")
    ax.set_xticks([1, 3, 10, 30, 100])
    ax.set_xticklabels(["1", "3", "10", "30", "100"])
    ticks = [t for t in (0.2, 0.5, 1, 2, 5, 10, 20) if trusted[1] * 0.5 <= t <= alone[0] * 1.6]
    ax.set_yticks(ticks)
    ax.set_yticklabels([f"{t:g}%" for t in ticks])
    ax.minorticks_off()
    ax.set_ylim(trusted[1] * 0.55, alone[0] * 1.7)
    ax.set_xlim(0.8, 130)
    ax.set_xlabel("retries when BP is stuck", color=MUTED, fontsize=9)
    ax.set_title(title, color=INK, fontsize=11, loc="left", pad=10)
    style(ax)


def window_panel(ax, data: dict, code: str, p: float, title: str) -> None:
    total = windows.pooled(data, code, ORDER, p)
    d = get_code(code).published_distance
    rounds, shots = total["rounds"], total["shots"]
    base = total["policies"][f"fixed {d}"]["work"]

    def per_round(x):
        return 1000 * (1 - (1 - x) ** (1 / rounds))

    fixed, adaptive = [], []
    for name, counts in total["policies"].items():
        if name == "whole":
            continue
        low, high = wilson_interval(counts["failures"], shots)
        entry = (counts["work"] / base, per_round(counts["failures"] / shots), per_round(low), per_round(high), name)
        (fixed if name.startswith("fixed") else adaptive).append(entry)
    fixed.sort()
    ax.plot([e[0] for e in fixed], [e[1] for e in fixed], color=BLUE, linewidth=2, marker="o", markersize=7, markeredgecolor="white",
            markeredgewidth=1.2, label="fixed window", zorder=3)
    ax.scatter([e[0] for e in adaptive], [e[1] for e in adaptive], color=ORANGE, s=52, edgecolor="white", linewidth=1.2,
               label="small window first, bigger one when unsure", zorder=4)
    for group, colour in ((fixed, BLUE), (adaptive, ORANGE)):
        ax.vlines([e[0] for e in group], [e[2] for e in group], [e[3] for e in group], color=colour, linewidth=1, alpha=0.45, zorder=2)
    for x, y, _, _, name in fixed:
        last = x >= 0.99
        ax.annotate(f"{name.split()[1]} rounds", (x, y), textcoords="offset points", xytext=(-4, 10) if last else (7, 7),
                    ha="right" if last else "left", fontsize=9, color=INK)
    best = min((e for e in adaptive), key=lambda e: (e[1], e[0]))
    cheapest = min((e for e in adaptive if e[1] <= fixed[-1][3]), key=lambda e: e[0], default=best)
    small, big = cheapest[4].split(",")[0], cheapest[4].split("then ")[1].split()[0]
    ax.annotate(f"{small} rounds, then {big} if BP is stuck", (cheapest[0], cheapest[1]), textcoords="offset points", xytext=(-4, -46),
                fontsize=9, color=INK, ha="center", arrowprops={"arrowstyle": "-", "color": MUTED, "linewidth": 0.8, "shrinkB": 5})
    ax.set_xlim(0, 1.12)
    ax.set_ylim(0, max(e[3] for e in fixed + adaptive) * 1.08)
    ax.set_xlabel(f"decoder work per round (window of {d} rounds = 1)", color=MUTED, fontsize=9)
    ax.set_title(title, color=INK, fontsize=11, loc="left", pad=10)
    style(ax)


def main() -> None:
    retry_data, window_data = retries.load(), windows.load()
    figure, axes = plt.subplots(1, 3, figsize=(15.5, 5.2))
    retry_panel(axes[0], retry_data, "bb72", 0.003, "Retries, 72-qubit code: wrong answers")
    retry_panel(axes[1], retry_data, "bb144", 0.003, "Retries, 144-qubit code: wrong answers")
    window_panel(axes[2], window_data, "bb72", 0.003, "Windows, 72-qubit code: failures per 1,000 rounds")
    axes[0].legend(frameon=False, fontsize=9, loc="lower left", bbox_to_anchor=(0.0, 1.10), ncol=2, labelcolor=INK, borderaxespad=0)
    axes[2].legend(frameon=False, fontsize=9, loc="lower left", bbox_to_anchor=(0.0, 1.10), ncol=2, labelcolor=INK, borderaxespad=0)
    figure.text(0.012, 0.012, "Error rate 0.003, published gate order. Bars: 95% intervals. Lower is better in every panel.",
                color=MUTED, fontsize=9)
    figure.subplots_adjust(left=0.045, right=0.985, top=0.80, bottom=0.14, wspace=0.2)
    figure.savefig(OUT, dpi=160, facecolor="white")
    print(f"wrote {OUT}")


if __name__ == "__main__":
    main()
