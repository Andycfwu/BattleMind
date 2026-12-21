"""Render both 7F paired comparisons offline from published aggregates."""
from html import escape
import json


from .decision_results import ARMS, PUBLIC, analyze


def chart(results):
    parts = [
        '<svg xmlns="http://www.w3.org/2000/svg" width="880" height="493" viewBox="0 0 880 493" role="img">',
        '<title>7E ranker minus each control in reference regret, paired 95% intervals</title>',
        '<rect width="880" height="493" rx="18" fill="#102032"/>',
        '<g font-family="Segoe UI, sans-serif" fill="#f6f9ff">',
    ]

    def text(x, y, s, size=15, color="#f6f9ff", align="start"):
        parts.append(f'<text x="{x}" y="{y}" font-size="{size}" fill="{color}" '
                     f'text-anchor="{align}">{escape(s)}</text>')

    def line(x1, y1, x2, y2, color, width=1):
        parts.append(f'<line x1="{x1}" x2="{x2}" y1="{y1}" y2="{y2}" stroke="{color}" stroke-width="{width}"/>')

    text(28, 38, "Does ranking reduce the cost of a wrong choice?", 24)
    text(28, 66, "Difference in reference regret  ·  7E minus control  ·  95% team-pair intervals", 16, "#c1d1e2")
    limit = max(abs(v) for part in ("main", "close") for a in ARMS[:-1]
                for v in results[part]["pair95"][a]["regret"])
    scale = 235 / max(.000001, limit)

    def x(v):
        return round(465+scale*v, 2)

    line(465, 110, 465, 435, "#8497ad")
    text(230, 100, "← Favors ranking", 14, "#60e1c2")
    text(465, 100, "0", 14, "#e0e9fa", "middle")
    text(700, 100, "Favors control →", 14, "#ffb59f", "end")
    text(831, 100, "Difference", 14, "#c1d1e2", "end")
    for name, label, start in [("main", "Main", 134), ("close", "Close calls", 300)]:
        cohort = results[name]
        text(28, start, f'{label}  ·  {cohort["games"]} games', 17)
        for i, (a, title) in enumerate(zip(ARMS, ("Original search", "Half adjustment", "7D action value"))):
            y = start+33+41*i
            lo, hi = cohort["pair95"][a]["regret"]
            delta = cohort["differences"][a]["regret"]
            c = "#60e1c2" if hi < 0 else "#ffb59f" if lo > 0 else "#c1d1e2"
            text(38, y+5, title)
            line(x(lo), y, x(hi), y, c, 3)
            for edge in (lo, hi):
                line(x(edge), y-6, x(edge), y+6, c, 2)
            parts.append(f'<circle cx="{x(delta)}" cy="{y}" r="6" fill="{c}" stroke="#102032"/>')
            text(831, y+5, f"{delta:+.5f}", 16, c, "end")
    text(28, 468, "Intervals crossing zero leave the direction uncertain. Scores come from simulated alternatives.", 14, "#c1d1e2")
    return "\n".join([*parts, "</g></svg>", ""])


if __name__ == "__main__":
    data = analyze(*(json.loads((PUBLIC/f).read_bytes()) for f in ("blocks.json", "summary.json")))
    print(chart(data), end="")
