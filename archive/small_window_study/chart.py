"""Picture: amount of two-round error a circuit makes (x) against the extra errors a 2-round window causes (y), one panel per code.
usage: chart.py <out.png> <table.json:title> [<table.json:title>]"""
import json, sys
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
from scipy.stats import spearmanr

INK, INK2, GRID, SURFACE = "#191919", "#666666", "#e6e6e6", "#ffffff"
SERIES = {7: ("#257de0", "o", "7-step circuits"), 8: ("#f47230", "D", "8-step circuits")}
NAMES = {"IBM": "IBM's circuit", "Proxima-8": "Proxima-8", "repaired": "repaired"}
PLACE = {"IBM": (4, -13, "left"), "Proxima-8": (-10, 0, "right"), "repaired": (10, 2, "left")}
panels = [a.split(":", 1) for a in sys.argv[2:]]
fig, axes = plt.subplots(1, len(panels), figsize=(5.6 * len(panels), 4.7), dpi=200)
axes = [axes] if len(panels) == 1 else list(axes)
for ax, (path, title) in zip(axes, panels):
    table = json.load(open(path))
    ibm = next(t for t in table if t["order"] == "IBM")["mass_two"]
    xs = lambda sub: [t["mass_two"] / ibm for t in sub]
    ys = lambda sub: [1e3 * t["x2"] for t in sub]
    for layers, (colour, marker, label) in SERIES.items():
        sub = [t for t in table if t["layers"] == layers]
        ax.scatter(xs(sub), ys(sub), s=62, marker=marker, color=colour, edgecolors=SURFACE, linewidths=1.6, label=label, zorder=3)
    for t in table:
        if t["order"] in NAMES:
            dx, dy, ha = PLACE[t["order"]]
            ax.annotate(NAMES[t["order"]], (t["mass_two"] / ibm, 1e3 * t["x2"]), xytext=(dx, dy), textcoords="offset points",
                        ha=ha, va="center", fontsize=9, color=INK2)
    rho = spearmanr(xs(table), ys(table)).statistic
    ax.set_title(title, loc="left", fontsize=11, color=INK, pad=10)
    ax.text(1.0, 1.035, f"{len(table)} circuits, rank match {rho:.2f}", transform=ax.transAxes, ha="right", va="bottom", fontsize=9, color=INK2)
    ax.set_xlabel("amount of spill: two-round errors per round (IBM's circuit = 1)", fontsize=9.5, color=INK2)
    ax.grid(True, color=GRID, linewidth=0.8); ax.set_axisbelow(True)
    for side in ("top", "right", "left", "bottom"): ax.spines[side].set_visible(False)
    ax.tick_params(colors=INK2, length=0, labelsize=9)
    ax.set_xlim(0.9, 1.75); ax.set_ylim(0, 1.12 * max(ys(table)))
    ax.axhline(0, color="#bdbdbd", linewidth=1)
    ax.xaxis.set_major_locator(matplotlib.ticker.MultipleLocator(0.2))
    ax.xaxis.set_major_formatter(matplotlib.ticker.FuncFormatter(lambda v, _: f"{v:.1f}"))
axes[0].set_ylabel("extra wrong answers per 1,000 rounds\nwhen the decoder sees only 2 rounds", fontsize=9.5, color=INK2)
axes[0].legend(loc="upper left", bbox_to_anchor=(0.0, 1.0), frameon=False, fontsize=9, labelcolor=INK2, handletextpad=0.3)
fig.tight_layout(rect=(0, 0, 1, 0.9))
fig.suptitle("More two-round errors in the circuit, bigger loss from a small window", x=0.012, y=0.975, ha="left", fontsize=13.5, color=INK, fontweight="bold")
fig.savefig(sys.argv[1], facecolor=SURFACE)
