"""Render Phase 7 from the released aggregate tables. No game or model access."""
import argparse
from html import escape
import json
from math import ceil
from pathlib import Path

from .phase7_results import PANEL, PUBLIC, report

NAMES = {"tempo": "Tempo", "pivot": "Pivot", "gen1-heuristic": "Gen 1 heuristic",
         "learned-score": "V5 learned score", "switch-moderate": "Moderate switch"}


def chart(scores, probe):
    section = scores["overall"]
    rows = scores["by_reference"]
    max_rate = max(max(r["observed"], *(r["models"][m]["predicted_switch"] for m in ("adaptive", "public")))
                   for r in rows.values())
    limit = max(.05, ceil(max_rate / .05) * .05)
    paper, muted, grid, blue, green, gold = "#edf4f2", "#b4c6cc", "#334a50", "#8fbffd", "#a4ecc4", "#ffd497"
    out = [
        '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 1100 806" role="img" aria-labelledby="title desc">',
        '<title id="title">BattleMind · Switch probability and planning</title>',
        '<desc id="desc">Observed and predicted voluntary switch rates by opponent, '
        'paired differences in switch Brier score and replay action changes.</desc>',
        '<rect width="1100" height="806" rx="18" fill="#10191c"/>',
        '<g font-family="Segoe UI,Arial,sans-serif" font-variant-numeric="tabular-nums">',
    ]

    def label(x, y, value, size=17, color=paper, anchor="start", weight=400):
        out.append(f'<text x="{x}" y="{y}" text-anchor="{anchor}" fill="{color}" '
                   f'font-size="{size}" font-weight="{weight}">{escape(value)}</text>')

    def line(x, y, x2, y2, color=grid, width=1):
        out.append(f'<path d="M{x:.2f} {y:.2f} L{x2:.2f} {y2:.2f}" stroke="{color}" '
                   f'stroke-width="{width}" stroke-linecap="round"/>')

    def dot(x, y, color, radius=5):
        out.append(f'<circle cx="{x:.2f}" cy="{y:.2f}" r="{radius}" fill="{color}"/>')

    label(42, 42, "BATTLEMIND   /   GEN 1 OU   /   PHASE 07", 15, green, weight=700)
    label(42, 84, "When does the opponent switch?", 33, weight=700)
    label(1058, 81, f'{section["rows"]:,} eligible decisions · {section["games"]} games',
          17, muted, "end")
    line(42, 108, 1058, 108)
    label(42, 148, "Voluntary switch rates", 23, weight=650)
    label(42, 176, "Each game has equal weight. Both forecasts use the same eligible decisions.", 16, muted)
    series = [(778, "Observed", gold), (913, "Phase 6", blue), (1040, "Phase 7", green)]
    for x, text, color in series:
        label(x, 213, text, 16, color, "end", 600)
    for i in range(5):
        x = 243 + 410 * i / 4
        line(x, 229, x, 468)
        label(x, 213, f'{100 * limit * i / 4:g}%', 14, muted, "middle")
    for j, name in enumerate(PANEL["opponents"]):
        r = rows[name]
        y = 250 + 49 * j
        label(42, y + 6, NAMES[name], 18, weight=550)
        values = [r["observed"], *(r["models"][m]["predicted_switch"] for m in ("adaptive", "public"))]
        for k, ((col, _, color), v) in enumerate(zip(series, values, strict=True)):
            x = 243 + v / limit * 410
            yy = y + (k - 1) * 11
            line(243, yy, x, yy, color, 2)
            dot(x, yy, color, 4)
            label(col, y + 6, f"{v:.2%}", 18, color, "end", 600)
    line(42, 482, 1058, 482)
    label(42, 523, "Switch Brier score", 23, weight=650)
    label(42, 551, "Lower favors Phase 7. Paired team blocks.", 16, muted)
    label(1058, 551, "Difference   [95% interval]", 16, muted, "end")
    metrics = [("frequency", "Fit frequency"), ("adaptive", "Phase 6 blend"), ("state", "State only")]
    comparisons = [scores["public_minus"][k]["switch_brier"] for k, _ in metrics]
    radius = max(abs(x) for d in comparisons for x in d["interval_95"]) or .01
    mid = 455
    line(mid, 573, mid, 708, muted, 1.5)
    label(mid, 567, "0", 13, muted, "middle")
    for i, ((_, caption), d) in enumerate(zip(metrics, comparisons, strict=True)):
        y = 590 + i * 49
        lo, hi = d["interval_95"]
        point = d["estimate"]
        color = green if hi < 0 else gold
        label(42, y+6, caption, 18)
        line(mid + 199 * lo / radius, y, mid + 199 * hi / radius, y, color, 4)
        dot(mid + 199 * point / radius, y, color, 7)
        label(1058, y+6, f"{point:+.5f}   [{lo:+.5f}, {hi:+.5f}]", 18, color, "end", 600)
    line(42, 728, 1058, 728)
    label(42, 768, f'{probe["changes"]:,} of {probe["requests"]:,} replayed choices changed', 21, green, weight=650)
    label(1058, 768, "Replay measures decisions. Battle impact remains untested.", 16, muted, "end")
    return "\n".join([*out, "</g></svg>", ""])


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, required=True)
    target = parser.parse_args().output
    probe = json.loads((PUBLIC / "replay.json").read_bytes())
    with (PUBLIC / "blocks.csv").open(encoding="ascii", newline="") as f:
        scores = report(f, probe)
    with target.open("x", encoding="utf8", newline="\n") as f:
        f.write(chart(scores, probe))


if __name__ == "__main__":
    main()
