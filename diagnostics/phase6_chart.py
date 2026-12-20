"""Render the two predeclared contrasts and their controls from portable block summaries."""
import argparse
from html import escape
from math import ceil, log10
from pathlib import Path

from .phase6_results import ADAPT,CAL,TACTIC,TREE,ROOT,decode,forecast_report,report


def scale(rows):
    maximum = max(abs(x) for _,_,lo,hi in rows for x in (lo,hi))
    v = max(maximum,1e-3)
    unit = 10**int(ceil(log10(v))-1)
    return ceil(v/unit)*unit


def chart(games,forecasts):
    """Within-group intervals. The panels use different units and independent scales."""
    parts = [
        '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 1120 846" role="img" aria-labelledby="title description">',
        '<title id="title">BattleMind · Phase 6 matched comparisons</title>',
        '<desc id="description">Differences in reply log loss and draw-adjusted game score. '
        'A smaller reply loss and larger game score favor the first model. Points show estimates. '
        'Lines show 95% bootstrap intervals grouped by team and side blocks.</desc>',
        '<rect width="1120" height="846" rx="18" fill="#10191c"/>',
        '<g font-family="Segoe UI,Arial,sans-serif" font-variant-numeric="tabular-nums">',
    ]
    pale,mint,muted,grid,gold = "#edf4f2","#a4ecc4","#b4c6cc","#334a50","#ffd497"

    def text(x,y,s,size=18,weight=400,color=pale,anchor="start"):
        parts.append(f'<text x="{x}" y="{y}" fill="{color}" font-size="{size}" font-weight="{weight}" '
                     f'text-anchor="{anchor}">{escape(s)}</text>')

    def line(x1,y1,x2,y2,color=grid,width=1):
        parts.append(f'<path d="M{x1:g},{y1:g} L{x2:g},{y2:g}" stroke="{color}" '
                     f'stroke-width="{width}" stroke-linecap="round"/>')

    def plot(y,title,description,rows,digits):
        limit = scale(rows)
        pos = lambda x: 530+206*x/limit
        def show(n):
            return f"{n:+.{digits}f}".replace("-","−") if abs(n)>=.5*10**(-digits) else "0"
        text(42,y,title,23,650)
        text(42,y+28,description,16,400,muted)
        text(1078,y+28,"Difference   [95% interval]",16,500,muted,"end")
        parts.append(f'<rect x="28" y="{y+48}" width="1064" height="42" rx="7" fill="#203635"/>')
        for t in (-1,-.5,0,.5,1):
            x = pos(t*limit)
            line(x,y+47,x,y+266,grid if t else "#94abb4",1 if t else 1.5)
            text(x,y+288,show(t*limit),14,400,muted,"middle")
        for i,(label,d,lo,hi) in enumerate(rows):
            row = y+69+44*i
            color = mint if i==0 else "#a9c6d7"
            text(42,row+6,label,17,600 if i==0 else 400,mint if i==0 else pale)
            line(pos(lo),row,pos(hi),row,color,3)
            for x in (pos(lo),pos(hi)):
                line(x,row-6,x,row+6,color,2)
            parts.append(f'<circle cx="{pos(d):.3f}" cy="{row}" r="6" fill="{color}" stroke="#10191c" stroke-width="2"/>')
            text(820,row+6,show(d),17,650,mint if i==0 else pale,"end")
            text(1078,row+6,f"[{show(lo)}, {show(hi)}]",17,400,muted,"end")

    text(42,41,"BATTLEMIND   /   GEN 1 OU   /   PHASE 06",15,700,mint)
    text(42,83,"Predicting replies and winning games",32,700)
    text(1078,80,"Primary comparison in green",16,500,mint,"end")
    line(42,106,1078,106)
    models = []
    for label,key in [("Adaptive − Phase 5","adaptive-original"),("Adaptive − calibrated","adaptive-calibrated"),
                      ("GRU − state only","gru-state"),("GRU − blank history","gru-blank"),
                      ("Calibrated − Phase 5","calibrated-original")]:
        m = forecasts["differences"][key]["log_loss"]
        models.append((label,m["estimate"],*m["interval_95"]))
    plot(147,"01   Reply log loss   /   Lower favors the first model",
         f'{forecasts["rows"]:,} eligible examples · {forecasts["games"]:,} games against two reserved bots',models,4)
    battles = []
    for label,first,second,subset in [
            ("Adaptive − tree",ADAPT,TREE,"overall"),("     Familiar opponents",ADAPT,TREE,"familiar"),
            ("     Reserved opponents",ADAPT,TREE,"reserved"),("Adaptive − tactics",ADAPT,TACTIC,"overall"),
            ("Adaptive − calibrated tree",ADAPT,CAL,"overall")]:
        m = games["differences"][first+" minus "+second][subset]
        battles.append((label,*(100*v for v in (m["delta"],*m["interval_95"]))))
    n = sum(g["requested"] for g in games["final"].values())
    plot(498,"02   Battle score   /   Higher favors the first player",
         f'{n:,} final slots · Equal weight per team pack and opponent · Percentage points',battles,2)
    line(42,813,1078,813)
    text(42,835,"Paired four-game blocks   /   Half credit for draws   /   Engine randomness unmatched   /   Local panel only",15,500,gold)
    return "\n".join(parts+["</g>","</svg>",""])


def draw(folder):
    with (folder/"blocks.csv").open(encoding="ascii",newline="") as f:
        groups = decode(f)
    with (folder/"forecasts.csv").open(encoding="ascii",newline="") as f:
        estimates = forecast_report(f,groups["final"])
    return chart(report(groups),estimates)


if __name__=="__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--folder",type=Path,default=ROOT/"docs/phase6")
    p.add_argument("--output",type=Path,required=True)
    args = p.parse_args()
    svg = draw(args.folder)
    with args.output.open("x",encoding="utf8",newline="\n") as f:
        f.write(svg)
