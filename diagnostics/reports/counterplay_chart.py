"""Render a deterministic, dependency-light SVG from the portable release."""
import sys
from html import escape
from pathlib import Path

from .counterplay import PUBLIC, portable, read


def chart():
    r = portable()
    data = read(PUBLIC/"summary.json")
    cells = read(PUBLIC/"blocks.json")["cells"]
    out = ['<svg xmlns="http://www.w3.org/2000/svg" width="1040" height="668" viewBox="0 0 1040 668" role="img">',
           '<title>BattleMind randomized pilot and runtime gate</title>',
           '<desc>All three score intervals cross zero. Average audited block cost exceeds the predeclared ceiling.</desc>',
           '<rect width="1040" height="668" rx="12" fill="#101d30"/>',
           '<g font-family="Segoe UI,Arial,sans-serif">']
    warm, cool, pale, gray = "#ffc379", "#76e3d0", "#f3f7ff", "#b1c5dd"
    def label(x,y,s,size=15,color=gray,align="start",weight=400):
        out.append(f'<text x="{x}" y="{y}" font-size="{size}" font-weight="{weight}" '
                   f'fill="{color}" text-anchor="{align}">{escape(s)}</text>')

    def line(x1,y1,x2,y2,color="#334763",width=1):
        out.append(f'<path d="M{x1:g} {y1:g} L{x2:g} {y2:g}" stroke="{color}" stroke-width="{width}"/>')

    label(36,43,"Can one different action improve the final score?",26,pale,weight=600)
    label(36,73,f"192 pilot games   /   {r['hits']} coin flips   /   {r['take']} challengers played   /   12 team-pair groups",17)
    label(36,114,"CHALLENGER MINUS KEEP   ·   PERCENTAGE POINTS",15,cool,weight=600)
    label(1000,114,"Estimate and descriptive 95% interval",14,gray,"end")
    def pos(points):
        return 310 + (points+10)*10.6
    for tick in (-10,0,10,20,30):
        line(pos(tick),137,pos(tick),268,pale if tick==0 else "#344967")
        label(pos(tick),291,str(tick) if tick<=0 else f"+{tick}",14,pale if tick==0 else gray,"middle")
    for i,(key,name) in enumerate([("raw_triggered","Raw · triggered games"),
                                   ("forecast_centered","Frozen forecast · all games"),
                                   ("half_centered","Fixed 0.5 · all games")]):
        d=r["effects"][key]
        v=d["delta"]*100
        lo,hi=[p*100 for p in d["interval"]]
        y=156+45*i
        label(36,y+6,name,17,pale)
        line(pos(lo),y,pos(hi),y,cool,3)
        for p in (lo,hi):
            line(pos(p),y-6,pos(p),y+6,cool,2)
        out.append(f'<circle cx="{pos(v):.3f}" cy="{y}" r="6.5" fill="{cool}"/>')
        label(1000,y+6,f"{v:+.2f}   [{lo:+.2f}, {hi:+.2f}]",16,pale,"end")
    label(36,324,"All three intervals include zero. A pilot win does not tell us what the other choice would have done.",16)
    line(36,350,1004,350)
    label(36,387,"TIME PER AUDITED BLOCK   ·   SECONDS",15,warm,weight=600)
    label(36,428,f"{r['mean_seconds']:.2f} s observed",22,pale,weight=600)
    label(36,458,f"{r['maximum']:.2f} s maximum",19,warm)
    label(36,499,"24 games per block",16)
    label(36,525,"20% headroom required",16)
    label(36,551,f"Need {r['reduction']:.1%} less time",16)
    def y(t):
        return 563-2.65*t
    for i,c in enumerate(cells):
        k=f"cell{i:03d}"
        x=350+i*83
        z=c["seconds"]
        split=data["timing"]["durations"][k]["pilot"]["run_and_close"]
        for a,b,color in [(0,split,"#62a3f4"),(split,z,"#a68fef")]:
            out.append(f'<rect x="{x-25}" y="{y(b):.3f}" width="50" height="{y(a)-y(b):.3f}" fill="{color}"/>')
        label(x,min(y(z)-9,y(r["maximum"])-10),f"{z:.1f}",14,pale,"middle")
        label(x,586,c["foe"].title(),14,gray,"middle")
    line(310,563,985,563)
    out.append(f'<path d="M310 {y(r["maximum"]):.3f} H985" stroke="{warm}" stroke-width="2" stroke-dasharray="5 4"/>')
    for i,pack in enumerate(["Dev 2","Transfer"]):
        label(475+332*i,612,pack,15,pale,"middle",600)
    label(36,644,"9B and 9C held",17,warm,weight=600)
    label(326,644,"■  Runner and cleanup",15,"#8cbdff")
    label(572,644,"■  Audit and receipt",15,"#c0aefe")
    label(985,644,"– –  Mean limit",15,warm,"end")
    return "\n".join(out+["</g>","</svg>",""])


if __name__=="__main__":
    target = Path(sys.argv[1])
    with target.open("x",encoding="utf8",newline="\n") as f:
        f.write(chart())
