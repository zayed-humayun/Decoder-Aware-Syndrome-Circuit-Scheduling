"""Figure for Phase 10: what the rescue stage buys, by code size and by time limit.

Reads results/phase10_early/early.json (scripts/phase10_early.py report), results/phase10_rescue/rescue.json
(scripts/phase10_rescue.py report) and results/phase10_larger/larger.json (scripts/phase10_larger.py report); writes
results/phase10_rescue.png.

Left: failures per 10,000 runs without a time limit, the decoder as built against the decoder with the rescue stage at the
end (first answer), for the three codes, IBM's published gate order; and, once scripts/phase10_osd.py has made
results/phase10_osd/osd.json, BP+OSD on the same runs as a yardstick; and, once scripts/phase10_relay.py has made
results/phase10_relay/relay.json, IBM's Relay-BP (its stricter setting) as a second one.
Right: failures per 10,000 runs against the time limit on the 144-qubit code, as built against rescue started early.

Usage:
    python scripts/phase10_plot.py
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
CODES = (("bb72", "72 qubits"), ("bb144", "144 qubits"), ("bb288", "288 qubits"))
END_RULE = "as built, rescue at the end (Phase 10)"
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
    with open(os.path.join(RESULTS, "phase10_early", "early.json")) as handle:
        early = json.load(handle)
    with open(os.path.join(RESULTS, "phase10_larger", "larger.json")) as handle:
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
    path = os.path.join(RESULTS, "phase10_osd", "osd.json")  # scripts/phase10_osd.py report: BP+OSD on the same runs
    if os.path.exists(path):
        with open(path) as handle:
            for entry in json.load(handle)["conditions"]:
                if entry["order"] == ORDER and entry["max_iter"] == 1000 and entry["runs"] == out[entry["code"]]["runs"]:
                    out[entry["code"]]["fail"]["bposd"] = {"inf": entry["bposd"]["fail"]}
    path = os.path.join(RESULTS, "phase10_relay", "relay.json")  # scripts/phase10_relay.py report: Relay-BP on the same runs
    if os.path.exists(path):
        with open(path) as handle:
            for entry in json.load(handle)["conditions"]:
                if entry["order"] == ORDER and entry["p"] == 0.003 and entry["runs"] == out[entry["code"]]["runs"]:
                    out[entry["code"]]["fail"]["relay"] = {"inf": entry["relay"]["5"]["fail"]}
    return out


def per_10000(count: int, runs: int) -> float:
    return 10000.0 * count / runs


def by_code(ax, data: dict) -> None:
    series = [("as built", AS_BUILT, "chip decoder as built"), ("at the end", AT_THE_END, "chip decoder with the rescue stage")]
    if all("bposd" in data[code]["fail"] for code, _ in CODES):
        series.insert(0, ("bposd", REFERENCE, "BP+OSD (the standard heavy decoder)"))
    if all("relay" in data[code]["fail"] for code, _ in CODES):
        series.insert(len(series) - 2, ("relay", REFERENCE_2, "Relay-BP, best of 5 (IBM, message passing only)"))
    width, gap = 0.8 / len(series) - 0.03, 0.03
    for place, (code, words) in enumerate(CODES):
        runs = data[code]["runs"]
        for number, (key, colour, _) in enumerate(series):
            shift = (number - (len(series) - 1) / 2) * (width + gap)
            value = per_10000(data[code]["fail"][key]["inf"], runs)
            ax.bar(place + shift, value, width=width, color=colour, linewidth=0)
            ax.text(place + shift, value + 3, f"{value:.0f}", ha="center", va="bottom", fontsize=9 if len(series) > 3 else 10, color=INK)
    ax.set_xticks(range(len(CODES)))
    ax.set_xticklabels([f"{words}\n{data[code]['runs']:,} runs" for code, words in CODES], fontsize=9.5, color=INK)
    ax.set_ylabel("failures per 10,000 runs (no time limit)", fontsize=9.5, color=MUTED)
    ax.set_ylim(0, 290 if len(series) > 3 else 215)  # four legend lines need the room above the tallest bars
    ax.set_yticks(range(0, 201, 25))
    ax.grid(True, axis="y", color=GRID, linewidth=0.8)
    ax.set_title("Rescue helps more as the code grows", fontsize=12, color=INK, loc="left", pad=22)
    ax.text(0.0, 1.02, "wrong or missing answers, IBM's gate order, error rate 0.003", transform=ax.transAxes, fontsize=9, color=MUTED)
    handles = [plt.Rectangle((0, 0), 1, 1, color=colour) for _, colour, _ in series]
    legend = ax.legend(handles, [words for _, _, words in series], frameon=False, fontsize=9.5, loc="upper right")
    for text in legend.get_texts():
        text.set_color(INK)


def by_limit(ax, data: dict) -> None:
    code = "bb144"
    runs = data[code]["runs"]
    limits = [limit for limit in data[code]["limits"] if limit != "inf"]
    xs = [float(limit) for limit in limits]
    ends = {}
    for key, colour, words in (("as built", AS_BUILT, "chip decoder as built"), ("early", EARLY, "rescue started early")):
        ys = [per_10000(data[code]["fail"][key][limit], runs) for limit in limits]
        ax.plot(xs, ys, color=colour, linewidth=2, marker="o", markersize=6, markeredgecolor=SURFACE, markeredgewidth=1.5)
        ends[key] = (ys[-1], words, per_10000(data[code]["fail"][key]["inf"], runs))
    for key, (y, words, unlimited) in ends.items():
        above = key == "as built"  # the two lines end close together: one label goes above its end, the other below
        ax.text(xs[-1] * 1.12, y * (0.97 if above else 1.03), f"{words}\n(no limit: {unlimited:.0f})", fontsize=9.5, color=INK,
                va="bottom" if above else "top", ha="left", linespacing=1.25)
    ax.set_xscale("log")
    ax.set_yscale("log")
    ax.set_xticks(xs)
    ax.set_xticklabels([f"{x:g}" for x in xs])
    ax.set_yticks([20, 50, 100, 200, 500, 1000])
    ax.set_yticklabels(["20", "50", "100", "200", "500", "1,000"])
    ax.minorticks_off()
    ax.set_xlim(xs[0] * 0.85, xs[-1] * 3.6)
    ax.set_ylim(12, 1200)
    ax.set_xlabel("time limit for one decode (ms, estimated on the SpacemiT A100)", fontsize=9.5, color=MUTED)
    ax.set_ylabel("failures per 10,000 runs", fontsize=9.5, color=MUTED)
    ax.grid(True, color=GRID, linewidth=0.8)
    ax.set_title("Started early, rescue also helps under a time limit", fontsize=12, color=INK, loc="left", pad=22)
    ax.text(0.0, 1.02, "144-qubit code: wrong, missing or late answers", transform=ax.transAxes, fontsize=9, color=MUTED)


def main() -> None:
    data = load()
    figure, (left, right) = plt.subplots(1, 2, figsize=(12.5, 4.6), gridspec_kw={"width_ratios": [1, 1.25]})
    figure.patch.set_facecolor(SURFACE)
    for ax in (left, right):
        ax.set_facecolor(SURFACE)
        style(ax)
    by_code(left, data)
    by_limit(right, data)
    figure.tight_layout(w_pad=3.0)
    path = os.path.join(RESULTS, "phase10_rescue.png")
    figure.savefig(path, dpi=200, facecolor=SURFACE)
    print(f"wrote {os.path.relpath(path, ROOT)}")


if __name__ == "__main__":
    main()
