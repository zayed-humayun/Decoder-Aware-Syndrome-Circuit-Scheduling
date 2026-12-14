"""Figure: What the rescue stage buys, by code size and by time limit.

Reads results/rescue_early/early.json (scripts/rescue_early.py report), results/rescue_study/rescue.json
(scripts/rescue_study.py report) and results/rescue_288/larger.json (scripts/rescue_288.py report); writes
results/rescue_study.png.

Left: failures per 10,000 runs without a time limit, the decoder as built against the decoder with the rescue stage at the
end (first answer), for the three codes, IBM's published gate order; and, once scripts/compare_bposd.py has made
results/compare_bposd/osd.json, BP+OSD on the same runs as a yardstick; and, once scripts/compare_relay.py has made
results/compare_relay/relay.json, IBM's Relay-BP (its stricter setting) as a second one.
Right: failures per 10,000 runs at a few time limits on the 144-qubit code, as built against rescue started early.
The words are plain on purpose: the figure heads the README and is meant for readers outside the field.

Usage:
    python scripts/rescue_plot.py
"""
import json
import os

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402

ROOT = os.environ.get("DAS_ROOT") or os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
RESULTS = os.path.join(ROOT, "results")
INK, MUTED, GRID, SURFACE = "#1f2328", "#6b7280", "#e5e7eb", "#ffffff"
AS_BUILT, AT_THE_END, EARLY = "#257de0", "#f47230", "#00b894"  # the project's fixed series colours, in order
REFERENCE = "#aab1bc"  # BP+OSD, the standard heavy decoder: a neutral grey, it is the yardstick and not one of the project's decoders
REFERENCE_2 = "#4b5563"  # Relay-BP, IBM's decoder made of message passing only: the second yardstick, a darker grey
ORDER = "published"
CODES = (("bb72", "72-qubit"), ("bb144", "144-qubit"), ("bb288", "288-qubit"))
END_RULE = "as built, rescue at the end (the rescue study)"
EARLY_RULE = "chosen"


def style(ax) -> None:
    for side in ("top", "right"):
        ax.spines[side].set_visible(False)
    for side in ("left", "bottom"):
        ax.spines[side].set_color(GRID)
    ax.tick_params(colors=MUTED, labelsize=9, length=0, which="both")
    ax.set_axisbelow(True)


def load() -> dict:
    """Failure counts of every code as {code: {"runs", "fail": {decoder: {limit: count}}}} for the published order."""
    with open(os.path.join(RESULTS, "rescue_early", "early.json")) as handle:
        early = json.load(handle)
    with open(os.path.join(RESULTS, "rescue_288", "larger.json")) as handle:
        larger = json.load(handle)
    tables = {code: early["codes"][code][ORDER] for code in ("bb72", "bb144")}
    tables["bb288"] = larger["table"]
    out = {}
    for code, table in tables.items():
        chosen = table["chosen"]
        decoders = table["decoders"]
        out[code] = {"runs": table["runs"], "limits": table["budgets_ms"],
                     "fail": {"as built": decoders["as built"]["fail"], "at the end": decoders[END_RULE]["fail"],
                              "early": decoders[chosen]["fail"]}}
    path = os.path.join(RESULTS, "compare_bposd", "osd.json")  # scripts/compare_bposd.py report: BP+OSD on the same runs
    if os.path.exists(path):
        with open(path) as handle:
            for entry in json.load(handle)["conditions"]:
                if entry["order"] == ORDER and entry["max_iter"] == 1000 and entry["runs"] == out[entry["code"]]["runs"]:
                    out[entry["code"]]["fail"]["bposd"] = {"inf": entry["bposd"]["fail"]}
    path = os.path.join(RESULTS, "compare_relay", "relay.json")  # scripts/compare_relay.py report: Relay-BP on the same runs
    if os.path.exists(path):
        with open(path) as handle:
            for entry in json.load(handle)["conditions"]:
                if entry["order"] == ORDER and entry["p"] == 0.003 and entry["runs"] == out[entry["code"]]["runs"]:
                    out[entry["code"]]["fail"]["relay"] = {"inf": entry["relay"]["5"]["fail"]}
    return out


def per_10000(count: int, runs: int) -> float:
    return 10000.0 * count / runs


def fewer(before: float, after: float) -> str:
    """How much smaller `after` is than `before`, in plain words."""
    if before <= 0:
        return ""
    if after == 0:
        return "all fixed"
    return f"{100 * (1 - after / before):.0f}% fewer"


def by_code(ax, data: dict) -> None:
    series = [("as built", AS_BUILT, "Our decoder"), ("at the end", AT_THE_END, "Our decoder + rescue")]
    if all("bposd" in data[code]["fail"] for code, _ in CODES):
        series.insert(0, ("bposd", REFERENCE, "Standard decoder (BP+OSD)"))
    if all("relay" in data[code]["fail"] for code, _ in CODES):
        series.insert(len(series) - 2, ("relay", REFERENCE_2, "IBM's decoder (Relay-BP)"))
    width, gap = 0.8 / len(series) - 0.03, 0.03
    for place, (code, words) in enumerate(CODES):
        runs = data[code]["runs"]
        tops = []
        for number, (key, colour, _) in enumerate(series):
            shift = (number - (len(series) - 1) / 2) * (width + gap)
            value = per_10000(data[code]["fail"][key]["inf"], runs)
            tops.append(value)
            ax.bar(place + shift, value, width=width, color=colour, linewidth=0)
            ax.text(place + shift, value + 3, f"{value:.0f}", ha="center", va="bottom", fontsize=9.5, color=INK)
        before = per_10000(data[code]["fail"]["as built"]["inf"], runs)
        after = per_10000(data[code]["fail"]["at the end"]["inf"], runs)
        ax.text(place, max(tops) + 22, f"rescue: {fewer(before, after)}", ha="center", va="bottom", fontsize=10,
                color=INK, fontweight="bold")
    ax.set_xticks(range(len(CODES)))
    ax.set_xticklabels([f"{words} code\n{data[code]['runs']:,} tests" for code, words in CODES], fontsize=10, color=INK)
    ax.set_ylabel("mistakes per 10,000 tests", fontsize=10, color=MUTED)
    ax.set_ylim(0, 300 if len(series) > 3 else 230)  # room above the tallest bars for the legend
    ax.set_yticks(range(0, 201, 50))
    ax.grid(True, axis="y", color=GRID, linewidth=0.8)
    ax.set_title("Rescue fixes most of the mistakes left on bigger codes", fontsize=13, color=INK, loc="left", pad=24)
    ax.text(0.0, 1.025, "Mistakes with no time limit. Lower is better.", transform=ax.transAxes, fontsize=10, color=MUTED)
    handles = [plt.Rectangle((0, 0), 1, 1, color=colour) for _, colour, _ in series]
    legend = ax.legend(handles, [words for _, _, words in series], frameon=False, fontsize=10, loc="upper right")
    for text in legend.get_texts():
        text.set_color(INK)


def by_limit(ax, data: dict) -> None:
    """Grouped bars at a few time limits (a linear scale anyone can read), 144-qubit code."""
    code = "bb144"
    runs = data[code]["runs"]
    limits = [limit for limit in ("10", "20", "50", "inf") if limit in data[code]["fail"]["as built"]]
    series = (("as built", AS_BUILT, "Our decoder"), ("early", EARLY, "Our decoder + rescue started early"))
    width = 0.36
    for place, limit in enumerate(limits):
        values = [per_10000(data[code]["fail"][key][limit], runs) for key, _, _ in series]
        for number, ((key, colour, _), value) in enumerate(zip(series, values)):
            shift = (number - 0.5) * (width + 0.04)
            ax.bar(place + shift, value, width=width, color=colour, linewidth=0)
            ax.text(place + shift, value + 3, f"{value:.0f}", ha="center", va="bottom", fontsize=9.5, color=INK)
        ax.text(place, max(values) + 22, fewer(*values), ha="center", va="bottom", fontsize=10, color=INK, fontweight="bold")
    ax.set_xticks(range(len(limits)))
    ax.set_xticklabels([("no limit" if limit == "inf" else f"{float(limit):g} ms") for limit in limits], fontsize=10, color=INK)
    ax.set_xlabel("time allowed for one decode (estimated for a SpacemiT A100 RISC-V chip)", fontsize=10, color=MUTED)
    ax.set_ylabel("mistakes per 10,000 tests", fontsize=10, color=MUTED)
    tallest = max(per_10000(data[code]["fail"]["as built"][limit], runs) for limit in limits)
    ax.set_ylim(0, tallest * 1.45)
    ax.grid(True, axis="y", color=GRID, linewidth=0.8)
    ax.set_title("When time is short, starting rescue early helps", fontsize=13, color=INK, loc="left", pad=24)
    ax.text(0.0, 1.025, "144-qubit code. A late answer counts as a mistake. Lower is better.", transform=ax.transAxes, fontsize=10, color=MUTED)
    handles = [plt.Rectangle((0, 0), 1, 1, color=colour) for _, colour, _ in series]
    legend = ax.legend(handles, [words for _, _, words in series], frameon=False, fontsize=10, loc="upper right")
    for text in legend.get_texts():
        text.set_color(INK)


def main() -> None:
    data = load()
    figure, (left, right) = plt.subplots(1, 2, figsize=(13, 5), gridspec_kw={"width_ratios": [1.2, 1]})
    figure.patch.set_facecolor(SURFACE)
    for ax in (left, right):
        ax.set_facecolor(SURFACE)
        style(ax)
    by_code(left, data)
    by_limit(right, data)
    figure.tight_layout(w_pad=3.0)
    path = os.path.join(RESULTS, "rescue_study.png")
    figure.savefig(path, dpi=200, facecolor=SURFACE)
    print(f"wrote {os.path.relpath(path, ROOT)}")


if __name__ == "__main__":
    main()
