"""Generate the development score comparison from the portable Phase 8 schedule."""
import json
from .live_results import ARMS, PUBLIC, report

LABELS = dict(zip(ARMS, ("Tactical", "Half search", "Learned 7D"), strict=True))


def chart(rows):
    stats = report(rows)
    svg = ['<svg xmlns="http://www.w3.org/2000/svg" width="870" height="530" viewBox="0 0 870 530" role="img">',
           '<title>Phase 8 live scores and paired differences in percentage points</title>',
           '<rect width="870" height="530" rx="18" fill="#102032"/>',
           '<g font-family="Segoe UI, sans-serif" fill="#f6f9ff">']

    def text(x, y, s, size=16, color="#f6f9ff", align="start"):
        svg.append(f'<text x="{x}" y="{y}" font-size="{size}" fill="{color}" text-anchor="{align}">{s}</text>')

    def line(x, y, x2, y2, color="#889db4", w=1):
        svg.append(f'<line x1="{x}" y1="{y}" x2="{x2}" y2="{y2}" stroke="{color}" stroke-width="{w}"/>')

    text(30, 42, "Does learned search win more battles?", 25)
    text(30, 71, "Development panel  ·  288 scheduled games  ·  A win scores 1 and a draw scores ½", 16, "#bcd0e5")
    for x, label in ((460, "Overall"), (640, "Tempo"), (790, "Pivot")):
        text(x, 108, label, 15, "#bcd0e5", "middle")
    for i, arm in enumerate(ARMS):
        y = 139+37*i
        color = "#65e3c4" if i == 2 else "#b3cce9"
        text(30, y, LABELS[arm], 17, color)
        svg.append(f'<rect x="170" y="{y-14}" width="228" height="14" rx="5" fill="#283f57"/>')
        score = stats["overall"][arm]["score"]
        svg.append(f'<rect x="170" y="{y-14}" width="{228*score:.2f}" height="14" rx="5" fill="{color}"/>')
        text(460, y, f"{score:.1%}", 16, color, "middle")
        for x, foe in ((640, "tempo"), (790, "pivot")):
            text(x, y, f'{stats["breakdown"][arm][foe]["score"]:.1%}', 16, color, "middle")
    line(30, 244, 840, 244, "#405369")
    text(30, 278, "Score difference in percentage points", 19)
    text(30, 304, "Paired 95% team-pair intervals  ·  Crossing zero leaves the direction uncertain", 15, "#bcd0e5")
    bands = stats["contrasts"]
    scale = max(abs(v) for pair in bands.values() for v in pair["interval"])

    def locate(value):
        return round(424+166*value/max(scale, .0001), 2)

    line(424, 340, 424, 475)
    text(424, 336, "0", 14, "#bcd0e5", "middle")
    for i, (label, pair) in enumerate(bands.items()):
        a, b = label.split(" minus ")
        y = 364+46*i
        lo, hi = pair["interval"]
        delta = pair["difference"]
        color = "#65e3c4" if lo > 0 else "#ffb59f" if hi < 0 else "#b3cce9"
        text(30, y+5, LABELS[a]+" − "+LABELS[b])
        line(locate(lo), y, locate(hi), y, color, 3)
        for end in (lo, hi):
            line(locate(end), y-6, locate(end), y+6, color, 2)
        svg.append(f'<circle cx="{locate(delta)}" cy="{y}" r="6" fill="{color}" stroke="#102032"/>')
        text(836, y+5, f"{delta*100:+.1f}   [{lo*100:+.1f}, {hi*100:+.1f}]", 16, color, "end")
    text(30, 504, "Familiar Gen 1 OU teams and opponents. Engine randomness differs between games.", 14, "#bcd0e5")
    return "\n".join([*svg, "</g></svg>", ""])


if __name__ == "__main__":
    print(chart(json.loads((PUBLIC/"schedule.json").read_bytes())), end="")
