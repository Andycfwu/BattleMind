"""Local results and portable reproduction from aggregate four-game blocks.

The --blocks mode needs only NumPy and the BattleMind source tree. It has no
battle, model, validation target, network, or ledger dependency.
"""
import argparse
from collections import Counter, defaultdict
import csv
from hashlib import sha256
import json
from math import ceil, log10
from pathlib import Path
from statistics import mean

import numpy as np

from battlemind.comparison_stats import SCORE, compare

FIELDS = ("phase","agent","pack","opponent","cycle","pair","results")
LETTERS = {"a":"W","b":"L","draw":"D","truncated":"C","clause_mismatch":"Q"}
DECODE = {v:k for k,v in LETTERS.items()}
BASE, TACTIC, COMBO = "neural-3b","neural-tactical","neural-belief"
FINALISTS = ("plan-expect","plan-tree")
PANEL = ("gen1-heuristic","learned-score","tempo","pivot")
ROOT = Path(__file__).resolve().parents[1]


def blocks(groups):
    """Pack outcomes in scheduler order. No roster names, model data or private logs."""
    packed = defaultdict(dict)
    for phase,games in groups.items():
        for g in games:
            pair,slot = divmod(g["match"],4)
            k = phase,g["agent"],g["pack"],g["opponent"],g["cycle"],pair
            if slot in packed[k] or g["result"] not in LETTERS:
                raise ValueError("Duplicate or unsupported game")
            packed[k][slot] = LETTERS[g["result"]]
    for k,group in sorted(packed.items()):
        if set(group) != set(range(4)):
            raise ValueError("Partial block")
        yield (*k,"".join(group[i] for i in range(4)))


def decode(stream, plan):
    reader = csv.reader(stream)
    if tuple(next(reader,())) != FIELDS:
        raise ValueError("Unexpected block format")
    groups = defaultdict(list)
    for phase,agent,pack,opponent,cycle,pair,results in reader:
        if len(results)!=4 or set(results)-set(DECODE):
            raise ValueError("Invalid results")
        for slot,result in enumerate(results):
            groups[phase].append(dict(agent=agent,pack=pack,opponent=opponent,
                cycle=int(cycle),match=4*int(pair)+slot,result=DECODE[result]))
    check_schedule(groups, plan)
    return groups


def check_schedule(groups, plan):
    phases = {k:v for k,v in plan["phases"].items() if v["games"]}
    if set(groups) != set(phases):
        raise ValueError("Missing phase or extraneous schedule")
    selected, = {row["agent"] for row in groups["final"] if row["agent"] in FINALISTS}
    for phase,spec in phases.items():
        expected = {(a if a!="selected" else selected,p,r,c,m) for a in spec["agents"]
                    for p in spec["packs"] for r in spec["opponents"]
                    for c in range(spec["cycles"]) for m in range(24)}
        observed = [(r["agent"],r["pack"],r["opponent"],r["cycle"],r["match"])
                    for r in groups[phase]]
        if len(observed)!=spec["games"] or len(observed)!=len(expected) or set(observed)!=expected:
            raise ValueError(f"Unbalanced {phase} schedule")
    return selected


def record(rows):
    n = len(rows)
    counts = Counter(r["result"] for r in rows)
    w,l,d = (counts[k] for k in ("a","b","draw"))
    complete = w+l+d
    pts = w+.5*d
    return dict(requested=n,scored=complete,wins=w,losses=l,draws=d,
                caps=counts["truncated"],quarantined=counts["clause_mismatch"],
                score=pts/complete if complete else None)


def score_gap(rows, a, b):
    """Stratified score with no imputation and no empty supported cell."""
    cells = defaultdict(list)
    for r in rows:
        if r["agent"] in (a,b):
            cells[r["pack"], r["opponent"], r["agent"]].append(r)
    strata = sorted({k[:2] for k in cells})
    values = []
    for p,o in strata:
        x,y = (record(cells[p,o,arm])["score"] for arm in (a,b))
        if x is None or y is None:
            raise ValueError("Empty arm or stratum")
        values.append(x-y)
    return mean(values)


def sensitivity(rows,a,b):
    """Drop a pack or an unordered team pair across all opponents and cycles."""
    def omit(key):
        return {str(k):score_gap([r for r in rows if key(r)!=k],a,b)
                for k in sorted(set(map(key,rows)))}
    return dict(leave_pack_out=omit(lambda g:g["pack"]),
                leave_pair_out=omit(lambda g:(g["pack"],g["match"]//4)),
                by_cycle={i:score_gap([g for g in rows if g["cycle"]==i],a,b)
                          for i in sorted({g["cycle"] for g in rows})})


def pair_clusters(rows,a,b,bootstrap):
    """Sensitivity only. Resample six distinct pairs per pack jointly across cycles and foes."""
    totals = defaultdict(lambda: np.zeros((6,4),dtype=float))
    for r in rows:
        if r["agent"] not in (a,b) or r["result"] not in SCORE:
            continue
        z = totals[r["pack"],r["opponent"]][r["match"]//4]
        j = 0 if r["agent"]==a else 2
        z[j] += SCORE[r["result"]]
        z[j+1] += 1
    rng = np.random.default_rng(bootstrap["seed"])
    out = []
    for p in sorted({g["pack"] for g in rows}):
        i = rng.integers(6,size=(bootstrap["draws"],6))
        for o in sorted({g["opponent"] for g in rows}):
            x,n,y,m = totals[p,o][i].sum(1).T
            if min(n.min(),m.min())==0:
                return None
            out.append(x/n-y/m)
    return np.percentile(np.mean(out,axis=0),[2.5,97.5]).tolist()


def rating(rows):
    """Descriptive log odds against one balanced panel, relative to .5, no external Elo."""
    data = record(rows)
    if not data["scored"]:
        return None
    pts = data["wins"]+.5*data["draws"]
    return 400*log10((pts+.5)/(data["scored"]-pts+.5))


def results(groups, plan):
    selected = check_schedule(groups,plan)
    boot = plan["bootstrap"]
    data = dict(selected=selected, bootstrap=boot, phases={})
    for phase,games in groups.items():
        arms = {a:[g for g in games if g["agent"]==a] for a in sorted({g["agent"] for g in games})}
        table = {}
        for a,rows in arms.items():
            item = record(rows)
            for key in ("opponent","pack"):
                item[key] = {k:record([g for g in rows if g[key]==k]) for k in sorted({g[key] for g in rows})}
            if phase in ("final","transfer"):
                item["fixed_panel_log_odds_points"] = rating(rows)
            table[a] = item
        data["phases"][phase] = table
        if phase not in ("final","transfer"):
            continue
        comparisons = {}
        for a,b in ((selected,TACTIC),(COMBO,BASE),(COMBO,TACTIC),(TACTIC,BASE),(selected,COMBO)):
            def delta(panel):
                return compare(*([g for g in arms[k] if g["opponent"] in panel] for k in (a,b)),**boot)
            result = dict(overall=delta(PANEL),familiar_opponents=delta(PANEL[:2]),
                          reserved_opponents=delta(PANEL[2:]))
            if phase=="final":
                result.update(sensitivity(games,a,b))
                result["clustered_pairs_95"] = pair_clusters(games,a,b,boot)
            comparisons[a+" minus "+b] = result
        data[phase] = comparisons
    return data


def headline(report):
    selected = report["selected"]
    primary = report["final"][selected+" minus "+TACTIC]
    print("Held-out local panel. Score counts draws as half. C and Q are unscored.")
    for a,data in report["phases"]["final"].items():
        print(f"{a:>18}  {data['wins']}W {data['losses']}L {data['draws']}D  "
              f"{data['scored']}/{data['requested']} scored  {data['score']:.2%}")
    x = primary["overall"]
    lo,hi = x["interval_95"]
    print(f"{selected} minus {TACTIC}  {100*x['delta']:+.2f} pp, "
          f"paired 95% interval [{100*lo:+.2f}, {100*hi:+.2f}]")
    print("Fixed panel, three roster packs, unmatched engine randomness.")


def chart(report):
    """A static, accessible forest plot. All numbers come from the portable blocks."""
    choice = report["selected"]
    label = "Tree" if choice=="plan-tree" else "One-turn"
    panel = report["final"]
    primary = panel[choice+" minus "+TACTIC]
    rows = [(label+" vs tactics",primary["overall"]),
            ("  vs familiar bots",primary["familiar_opponents"]),
            ("  vs reserved bots",primary["reserved_opponents"]),
            ("Integrated vs tactics",panel[COMBO+" minus "+TACTIC]["overall"]),
            ("Tactics vs imitation",panel[TACTIC+" minus "+BASE]["overall"]),
            ("Integrated vs imitation",panel[COMBO+" minus "+BASE]["overall"])]
    limit = max(10,5*ceil(20*max(abs(x) for _,r in rows for x in r["interval_95"])))
    def pos(x):
        return 568+244*x*100/limit
    def text(x,y,s,size=18,weight=400,fill="#253754",anchor="start"):
        return (f'<text x="{x}" y="{y}" font-size="{size}" font-weight="{weight}" '
                f'fill="{fill}" text-anchor="{anchor}">{s}</text>')
    a = rows[0][1]
    lo,hi = a["interval_95"]
    elements = [
        '<svg xmlns="http://www.w3.org/2000/svg" width="1120" height="514" viewBox="0 0 1120 514" '
        'role="img" aria-labelledby="title description">',
        '<title id="title">BattleMind on held-out Gen 1 OU rosters</title>',
        f'<desc id="description">{label} minus tactics {100*a["delta"]:+.2f} percentage points. '
        f'95% block interval {100*lo:+.2f} to {100*hi:+.2f}. Positive favors the first player.</desc>',
        '<rect width="1120" height="514" fill="#f8fafc" rx="16"/>',
        '<g font-family="Segoe UI, Arial, sans-serif">',
        text(34,39,"BATTLEMIND    /    GEN 1 OU    /    12 HELD-OUT TEAMS",15,700,"#216465"),
        text(34,80,"How did the players compare on held-out teams?",29,700),
        text(34,110,"Percentage points, first player minus second. Dots are estimates. Lines show paired 95% intervals.",18),
        '<rect x="20" y="159" width="1080" height="44" rx="8" fill="#dff4ef"/>',
        text(34,147,"COMPARISON",14,700),text(1075,147,"GAP      [95% INTERVAL]",14,700,anchor="end")]
    step = 5 if limit<=15 else 10
    ticks = list(range(0,limit+1,step))
    for v in [-k for k in ticks[:0:-1]]+ticks:
        x = pos(v/100)
        elements.append(f'<path d="M{x:.2f} 156v284" stroke="{("#8294a7" if v==0 else "#dae3ea")}"/>')
        elements.append(text(round(x,2),147,str(v) if not v else f"{v:+d}",15,500,anchor="middle"))
    for j,(title,r) in enumerate(rows):
        y = 181+j*46+(12 if j>=3 else 0)
        lo,hi = r["interval_95"]
        mid = r["delta"]
        color = "#006e60" if j==0 else "#426382" if j<3 else "#454c9d"
        elements.extend([text(57 if j in (1,2) else 34,y+6,title.strip(),18,700 if not j else 500),
            f'<path d="M{pos(lo):.2f} {y}H{pos(hi):.2f}" stroke="{color}" stroke-width="4" stroke-linecap="round"/>',
            f'<circle cx="{pos(mid):.2f}" cy="{y}" r="7" fill="{color}" stroke="#fff" stroke-width="1.5"/>',
            text(1075,y+6,f"{100*mid:+.2f}   [{100*lo:+.2f}, {100*hi:+.2f}]",18,
                 700 if not j else 500,color,"end")])
    total = sum(r["requested"] for r in report["phases"]["final"].values())
    elements.extend(['<path d="M34 307h1040M34 451h1040" stroke="#ccd7e2"/>',
        text(34,478,f"{total:,} local games requested. A win earns 1 point and a draw earns 0.5. "
             "The first row is the primary test.",16),
        text(34,499,"Subgroups and other comparisons are descriptive. Unmatched simulator randomness.",15),
        "</g></svg>"])
    return "\n".join(elements)+"\n"


def export_chart(report, path):
    with path.open("x",encoding="utf8",newline="") as f:
        f.write(chart(report))


def run():
    from battlemind.comparison import write
    from battlemind.environment import sha256 as file_hash
    from .phase5_collect import authorized, read, OUT, SPEC, selection

    ledger = authorized("checks-report")
    if ledger["jobs"]["checks-verify"]["state"]!="ok" or ledger["jobs"]["checks-quality"]["state"]!="ok":
        raise ValueError("Audit and forecast evaluation required")
    checks = read(OUT/"checks-verify.json")
    if read(OUT/"choice.json") != selection():
        raise ValueError("Changed selection")
    groups = {}
    for phase,stats in checks["phases"].items():
        path = OUT/phase
        if file_hash(path/"hashes.json") != stats["inventory"]:
            raise ValueError("Changed campaign evidence")
        hashes = read(path/"hashes.json")
        if any(file_hash(path/f)!=hashes[f] for f in ("games.json","metrics.json")):
            raise ValueError("Changed scores")
        groups[phase] = read(path/"games.json")
    report = results(groups,SPEC)
    export = OUT/"blocks.csv"
    with export.open("x",encoding="ascii",newline="") as f:
        writer = csv.writer(f,lineterminator="\n")
        writer.writerow(FIELDS)
        writer.writerows(blocks(groups))
    with export.open(encoding="ascii",newline="") as f:
        if results(decode(f,SPEC),SPEC) != report:
            raise ValueError("Aggregate and journaled results disagree")
    for name in ("transfer","final"):
        raw = read(OUT/name/"metrics.json")
        for pair,info in report[name].items():
            if pair in raw["differences"] and info["overall"] != raw["differences"][pair]:
                raise ValueError("Inconsistent paired inference")
    figure = OUT/"scores.svg"
    export_chart(report,figure)
    report["sha256"] = {p.name:file_hash(p) for p in (Path(__file__),export,figure,OUT/"checks-verify.json",
        OUT/"checks-quality.json",OUT/"choice.json",OUT/"phase5.json")}
    write(OUT/"checks-report.json",report)
    headline(report)


if __name__=="__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--blocks",type=Path,help="Reproduce the comparison from the aggregate CSV alone")
    parser.add_argument("--chart",type=Path,help="Export a new score plot from --blocks")
    cli = parser.parse_args()
    if cli.blocks is None:
        if cli.chart:
            parser.error("--chart requires --blocks")
        run()
    else:
        plan = json.loads((ROOT/"configs/phase5.json").read_bytes())
        with cli.blocks.open(encoding="ascii",newline="") as stream:
            result = results(decode(stream,plan),plan)
        print("Input SHA-256 (LF)",sha256(cli.blocks.read_bytes().replace(b"\r\n",b"\n")).hexdigest())
        headline(result)
        if cli.chart:
            export_chart(result,cli.chart)
