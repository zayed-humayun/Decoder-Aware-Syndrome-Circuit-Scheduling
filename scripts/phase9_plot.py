"""Figure for Phase 9: share of runs late or wrong against the decoder's time budget, three gate orders, two codes.

Reads results/phase9_link/link.json (scripts/phase9_report.py), writes results/phase9_link.png.

Usage:
    python scripts/phase9_plot.py [--arm "as run"] [--idle 1] [--chip spacemit_a100]
"""
import argparse
import json
import math
import os

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402
import numpy as np  # noqa: E402

ROOT = os.environ.get("DAS_ROOT") or os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
OUT = os.environ.get("LINK_OUT") or os.path.join(ROOT, "results", "phase9_link")
INK, MUTED, GRID, SURFACE = "#1f2328", "#6b7280", "#e5e7eb", "#ffffff"
SERIES = {"published": ("#257de0", "published (IBM's)"), "smaller puzzle": ("#f47230", "smaller puzzle"), "repaired": ("#00b894", "repaired")}
CODE_WORDS = {"bb72": "72-qubit code (6 rounds per decode)", "bb144": "144-qubit code (12 rounds per decode)"}
ROUNDS = {"bb72": 6, "bb144": 12}
Z95 = 1.96


def style(ax) -> None:
    for side in ("top", "right"):
        ax.spines[side].set_visible(False)
    for side in ("left", "bottom"):
        ax.spines[side].set_color(GRID)
    ax.tick_params(colors=MUTED, labelsize=9, length=0, which="both")
    ax.grid(True, color=GRID, linewidth=0.8, which="major")
    ax.set_axisbelow(True)


def plain(value: float, _=None) -> str:
    return f"{value:g}"


def percent(value: float, _=None) -> str:
    return f"{100 * value:g}%"


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--arm", default="as run")
    parser.add_argument("--idle", default="1")
    parser.add_argument("--chip", default="spacemit_a100")
    parser.add_argument("--out", default=os.environ.get("LINK_PICTURE") or os.path.join(ROOT, "results", "phase9_link.png"))
    args = parser.parse_args()
    with open(os.path.join(OUT, "link.json")) as handle:
        data = json.load(handle)
    grid = np.array(data["settings"]["grid_microseconds_per_round"])
    chip = data["settings"]["chips"][args.chip]
    codes = [code for code in ROUNDS if f"{args.chip}|{code}|{args.arm}|{args.idle}" in data["tables"]]
    fig, axes = plt.subplots(2, len(codes), figsize=(5.7 * len(codes), 6.6), dpi=200, sharex="col", gridspec_kw={"height_ratios": [1.55, 1]}, squeeze=False)
    for column, code in enumerate(codes):
        found = data["tables"][f"{args.chip}|{code}|{args.arm}|{args.idle}"]["orders"]
        top, low = axes[0][column], axes[1][column]
        anchors = [a / ROUNDS[code] for a in data["settings"]["budgets_microseconds_per_decode"][args.chip][code]]
        base = found["published"]
        floor = min(min(entry["curve"]) for entry in found.values())
        for order, (colour, label) in SERIES.items():
            if order not in found:
                continue
            entry = found[order]
            share = np.array(entry["curve"])
            top.plot(grid, share, color=colour, linewidth=2, label=label, zorder=3)
            if order == "published":
                continue
            # failures of this order divided by those of the published order, with a 95% band
            fails, base_fails = share * entry["runs"], np.array(base["curve"]) * base["runs"]
            ok = (fails >= 1) & (base_fails >= 1)
            ratio = np.where(ok, (fails / entry["runs"]) / np.where(ok, base_fails / base["runs"], 1), np.nan)
            spread = Z95 * np.sqrt(np.clip(1 / np.maximum(fails, 1) - 1 / entry["runs"] + 1 / np.maximum(base_fails, 1) - 1 / base["runs"], 0, None))
            low.fill_between(grid, ratio * np.exp(-spread), ratio * np.exp(spread), color=colour, alpha=0.16, linewidth=0, zorder=2)
            low.plot(grid, ratio, color=colour, linewidth=2, zorder=3)
        for ax in (top, low):
            style(ax)
            ax.set_xscale("log")
            for anchor, word in zip(anchors, ("tight", "roomy")):
                ax.axvline(anchor, color=MUTED, linewidth=0.9, linestyle=(0, (2, 3)), zorder=1)
                if ax is top:
                    ax.annotate(word, (anchor, 1), xycoords=("data", "axes fraction"), xytext=(0, 3), textcoords="offset points", ha="center", va="bottom", fontsize=8.5, color=MUTED)
        top.set_yscale("log")
        top.set_ylim(10 ** math.floor(math.log10(max(floor, 1e-5))), 1.0)
        top.yaxis.set_major_formatter(matplotlib.ticker.FuncFormatter(percent))
        top.set_title(CODE_WORDS[code], loc="left", fontsize=11, color=INK, pad=18)
        low.axhline(1, color=SERIES["published"][0], linewidth=1.4, zorder=2)
        low.set_ylim(0.5, 2.0)
        low.yaxis.set_major_locator(matplotlib.ticker.MultipleLocator(0.25))
        low.yaxis.set_major_formatter(matplotlib.ticker.FuncFormatter(lambda v, _: f"{v:g}×"))
        low.set_xlim(grid[0], grid[-1])
        low.xaxis.set_major_formatter(matplotlib.ticker.FuncFormatter(plain))
        low.set_xlabel("time the decoder gets, microseconds per round of checks", fontsize=9.5, color=MUTED)
        if column == 0:
            top.set_ylabel("runs late or wrong", fontsize=9.5, color=MUTED)
            low.set_ylabel("failures compared with\nthe published order", fontsize=9.5, color=MUTED)
            top.legend(loc="upper right", frameon=False, fontsize=9, labelcolor=INK, handlelength=1.6)
            low.annotate("below 1× = fewer failures than IBM's order", (0.98, 0.05), xycoords="axes fraction", ha="right", fontsize=8.5, color=MUTED)
    idle_words = {"1": "waiting errors at full strength", "0.1": "waiting errors at one tenth", "0": "no waiting errors"}[args.idle]
    fig.suptitle(f"Which gate order fails least when the chip decoder has only so much time?   {chip['name']} (estimated times), {idle_words}",
                 x=0.012, ha="left", fontsize=11.5, color=INK)
    fig.tight_layout(rect=(0, 0, 1, 0.965))
    fig.savefig(args.out, facecolor=SURFACE)
    print(args.out)


if __name__ == "__main__":
    main()
