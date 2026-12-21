"""Render a fixed-scale, two-panel reliability plot using portable 8E data."""
import json
from pathlib import Path

from ..endgame_results import PUBLIC, METHODS


def chart(summary):
    data = summary["results"]["control"]
    colors = ("#ffcc82","#a6bdf7","#67ead1")
    labels = ("Original", "Scalar", "Team-aware")
    svg = ['<svg xmlns="http://www.w3.org/2000/svg" width="940" height="550" viewBox="0 0 940 550" role="img">',
           '<title>Forecast calibration on fresh 7D positions</title>',
           '<desc>Each point is one forecast bin. The diagonal marks perfect calibration. '
           'Points below the line indicate overconfidence. Each game has equal weight within a panel.</desc>',
           '<rect width="940" height="550" rx="12" fill="#111e31"/>',
           '<g font-family="Segoe UI,Arial,sans-serif" fill="#f5f7fb">']

    def text(x,y,label,size=14,color="#b7cde7",align="start"):
        svg.append(f'<text x="{x}" y="{y}" text-anchor="{align}" fill="{color}" font-size="{size}">{label}</text>')

    text(32,39,"How often did the forecast match the final score?",24,"#ffffff")
    text(32,68,"Below the diagonal means the model was too optimistic. Each game has equal weight within a panel.",16)
    for i,(label,color) in enumerate(zip(labels,colors)):
        text(265+150*i,101,"●  "+label,16,color)
    for panel,(key,title) in enumerate((("late","Endgames"),("impaired","Impaired leads"))):
        frame = data[key]
        x0 = 92+panel*454
        text(x0+160,141,f'{title}  ·  {frame["games"]} games',17,"#ffffff","middle")
        for step in range(5):
            x,y = x0+80*step,481-80*step
            svg.append(f'<path d="M{x} 161 V481 M{x0} {y} h320" stroke="#314862" fill="none"/>')
            text(x,504,f"{step*25}%",13,align="middle")
            text(x0-9,y+5,f"{step*25}%",13,align="end")
        svg.append(f'<path d="M{x0} 481 l320 -320" stroke="#eef6ff" stroke-dasharray="6 5"/>')
        for name,color in zip(METHODS,colors):
            for b in frame[name]["bins"]:
                x,y = x0+320*b["predicted"],481-320*b["score"]
                n = b["games"]
                # Outline sparse bins to avoid implying high precision.
                fill = color if n>=15 else "#111e31"
                svg.append(f'<circle cx="{x:.2f}" cy="{y:.2f}" r="4.4" stroke="{color}" fill="{fill}" '
                           f'stroke-width="2"><title>{name}, {n} games, forecast {b["predicted"]:.1%}, '
                           f'observed {b["score"]:.1%}</title></circle>')
    svg.append('<text transform="translate(28 320) rotate(-90)" text-anchor="middle" fill="#b7cde7">Observed score</text>')
    text(470,533,"Predicted score   ·   20-point bins   ·   Hollow circles have fewer than 15 games",15,align="middle")
    return "\n".join(svg+["</g></svg>",""])


if __name__ == "__main__":
    import argparse
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output",type=Path)
    args = parser.parse_args()
    with args.output.open("x",encoding="utf8",newline="\n") as f:
        f.write(chart(json.loads((PUBLIC/"summary.json").read_bytes())))
