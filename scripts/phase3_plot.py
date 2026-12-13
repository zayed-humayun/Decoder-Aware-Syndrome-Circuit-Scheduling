"""Phase 3 figure: decoder work against accuracy for every family of gate orders.

Reads results/phase3_study.json (made by scripts/phase3_study.py) and writes
results/phase3_tradeoff.png: one panel per code and error rate given.

Usage:
    python scripts/phase3_plot.py bb72:0.003 bb144:0.004

Needs matplotlib.
"""
import os
import sys
import textwrap

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.join(ROOT, "scripts"))
from das import PUBLISHED_SX, PUBLISHED_SZ, get_code  # noqa: E402
from phase3_study import STUDY_PATH, load, order_key, pooled  # noqa: E402

# Colours and inks (validated two-colour set: blue and orange; shape repeats the colour)
BLUE, ORANGE = "#257de0", "#f47230"
INK, INK_2, GRID, AXIS = "#191919", "#666666", "#e7e7e7", "#c2c2c2"


def panel(ax, name: str, p: float, study: dict) -> tuple[float, float]:
    code = get_code(name)
    block = study[name]
    reference = pooled(block[order_key((PUBLISHED_SX, PUBLISHED_SZ))].get("runs", []), p)
    reference_work = reference["connections"] * reference["mean_iterations_cap_100"]
    standard_size = reference["connections"]
    points = []
    for key, record in block.items():
        data = pooled(record.get("runs", []), p)
        if not data:
            continue
        work = data["connections"] * data["mean_iterations_cap_100"] / reference_work
        points.append({
            "work": work, "rate": data["rate"] * 1000, "low": data["low"] * 1000, "high": data["high"] * 1000,
            "small": data["connections"] < standard_size, "fooled": record.get("distance", {}).get("bound"),
            "published": key == order_key((PUBLISHED_SX, PUBLISHED_SZ)),
        })

    for small, colour, marker, label in ((False, BLUE, "o", "Standard-size puzzle"), (True, ORANGE, "s", "Smaller puzzle")):
        chosen = [q for q in points if q["small"] == small]
        if not chosen:
            continue
        ax.errorbar(
            [q["work"] for q in chosen], [q["rate"] for q in chosen],
            yerr=[[q["rate"] - q["low"] for q in chosen], [q["high"] - q["rate"] for q in chosen]],
            fmt="none", ecolor=colour, elinewidth=1, alpha=0.55, zorder=2,
        )
        ax.scatter(
            [q["work"] for q in chosen], [q["rate"] for q in chosen], s=46, marker=marker, color=colour,
            edgecolors="white", linewidths=1.5, zorder=3, label=label,
        )

    # Direct labels: the published order, one per group of smaller-puzzle orders, one for the standard ones.
    published = next(q for q in points if q["published"])
    ax.annotate(
        "Published order", (published["work"], published["rate"]), xytext=(0, -34), textcoords="offset points",
        fontsize=9, color=INK, ha="center", va="top",
        arrowprops={"arrowstyle": "-", "color": AXIS, "linewidth": 0.8, "shrinkB": 5},
    )
    span = max(q["high"] for q in points)
    small = sorted((q for q in points if q["small"] and q["fooled"] is not None), key=lambda q: (q["fooled"], q["rate"]))
    clusters: list[list] = []
    for q in small:
        if clusters and clusters[-1][0]["fooled"] == q["fooled"] and q["rate"] - clusters[-1][-1]["rate"] < 0.12 * span:
            clusters[-1].append(q)
        else:
            clusters.append([q])
    clusters.sort(key=lambda members: sum(m["rate"] for m in members) / len(members))
    if clusters:
        # labels sit in one column left of the points, each joined to its group by a thin line
        column = min(q["work"] for q in small) - 0.035
        label_y = None
        for members in clusters:
            centre = sum(m["rate"] for m in members) / len(members)
            label_y = centre if label_y is None else max(centre, label_y + 0.085 * span)
            anchor = min(members, key=lambda m: m["work"])
            ax.annotate(
                f"fooled by {members[0]['fooled']} faults", (anchor["work"], anchor["rate"]), xytext=(column, label_y),
                fontsize=9, color=INK, ha="right", va="center",
                arrowprops={"arrowstyle": "-", "color": AXIS, "linewidth": 0.8, "shrinkA": 2, "shrinkB": 5},
            )
    standard = [q for q in points if not q["small"] and q["fooled"] is not None]
    if standard:
        fooled = " or ".join(str(f) for f in sorted({q["fooled"] for q in standard}))
        ax.annotate(
            f"fooled by {fooled} faults",
            (sum(q["work"] for q in standard) / len(standard), max(q["high"] for q in standard)),
            xytext=(0, 7), textcoords="offset points", fontsize=9, color=INK, ha="center", va="bottom",
        )

    ax.set_title(f"{code}, error rate {p}", fontsize=10.5, color=INK, loc="left", pad=8)
    ax.set_xlabel("Decoder work per run (published order = 1)", fontsize=9, color=INK_2)
    ax.set_ylabel("Failures per 1,000 rounds", fontsize=9, color=INK_2)
    ax.grid(True, color=GRID, linewidth=0.8, zorder=0)
    ax.set_axisbelow(True)
    for side in ("top", "right"):
        ax.spines[side].set_visible(False)
    for side in ("left", "bottom"):
        ax.spines[side].set_color(AXIS)
    ax.tick_params(colors=INK_2, labelsize=8.5, length=0)
    ax.set_ylim(0, 1.12 * span)
    return min(q["work"] for q in points), max(q["work"] for q in points)


def main() -> None:
    requests = [a.split(":") for a in sys.argv[1:]] or [["bb72", "0.003"]]
    study = load(STUDY_PATH)
    width, height = 5.6 * len(requests), 5.0
    figure, axes = plt.subplots(1, len(requests), figsize=(width, height), squeeze=False)
    ranges = [panel(ax, name, float(p), study) for ax, (name, p) in zip(axes[0], requests)]
    low, high = min(r[0] for r in ranges), max(r[1] for r in ranges)
    for ax in axes[0]:  # one work scale for every panel, with room on the left for the labels
        ax.set_xlim(low - 0.5 * (high - low) - 0.02, high + 0.16 * (high - low) + 0.02)
    handles, labels = axes[0][0].get_legend_handles_labels()
    figure.suptitle(
        "Gate orders that give the decoder less work are easier to fool",
        x=0.012, y=1 - 0.08 / height, ha="left", va="top", fontsize=12, color=INK, fontweight="bold",
    )
    note = (
        "Each point is one gate order of the same length as the published one. "
        "Decoder work = connections x average BP passes. Bars: 95% intervals."
    )
    note = "\n".join(textwrap.wrap(note, int(width * 17)))
    lines = note.count("\n") + 1
    figure.text(0.012, 1 - 0.40 / height, note, ha="left", va="top", fontsize=8.5, color=INK_2, linespacing=1.35)
    legend_top = 1 - (0.46 + 0.17 * lines) / height
    figure.legend(
        handles, labels, loc="upper left", bbox_to_anchor=(0.004, legend_top), ncol=2, frameon=False,
        fontsize=9, labelcolor=INK_2, handletextpad=0.3, columnspacing=1.6,
    )
    figure.subplots_adjust(
        left=0.62 / width, right=1 - 0.2 / width, bottom=0.6 / height,
        top=legend_top - 0.78 / height, wspace=0.2,
    )
    out = os.path.join(ROOT, "results", "phase3_tradeoff.png")
    figure.savefig(out, dpi=200, facecolor="white")
    print("wrote", out)


if __name__ == "__main__":
    main()
