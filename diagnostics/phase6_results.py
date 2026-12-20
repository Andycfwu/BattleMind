"""Portable matched-block reproduction. Requires NumPy and the source tree, no game assets."""
import argparse
from collections import defaultdict
import csv
import json
from pathlib import Path

import numpy as np

from battlemind.comparison_stats import compare
from .phase5_report import FIELDS,DECODE,ROOT,blocks,pair_clusters,record,sensitivity

PLAN = json.loads((ROOT/"configs/phase6.json").read_bytes())
ADAPT = "plan-adaptive"
TREE = "plan-tree"
CAL = "plan-calibrated"
TACTIC = "neural-tactical"
MIX = ("frequency","counts","original","calibrated","state","blank","gru","adaptive")
MEASURES = ("log_loss","brier","switch_brier")
FORECAST_FIELDS = ("agent","pack","opponent","cycle","pair","games","rows","switches",
                   *(m+"_"+q for m in MIX for q in MEASURES))


def forecast_schedule(games):
    # Count only verified terminal outcomes. Genuine move-versus-switch support is a further filter.
    completed = defaultdict(int)
    for r in games:
        if r["opponent"] in ("pressure","counter"):
            key = r["agent"],r["pack"],r["opponent"],r["cycle"],r["match"]//4
            completed[key] += int(r["result"] in ("a","b","draw"))
    return completed


def forecast_report(stream,games,*,draws=2000,seed=6200):
    """Recover game-weighted means and paired block intervals from per-block sums."""
    reader = csv.reader(stream)
    if tuple(next(reader,()))!=FORECAST_FIELDS:
        raise ValueError("Unexpected forecast columns")
    schedule = dict(forecast_schedule(games))
    terms,weight = [],[]
    examples,switches = 0,0
    for a,p,o,c,b,n,t,s,*numbers in reader:
        key = a,p,o,int(c),int(b)
        n,t,s = int(n),int(t),int(s)
        values = np.asarray(numbers,dtype=float)
        if (not 0<=n<=schedule.pop(key,-1) or not 0<=s<=t or not n<=t or bool(n)!=bool(t)
                or values.size!=len(MIX)*len(MEASURES) or not np.isfinite(values).all()
                or np.any(values<0) or np.any(values.reshape(-1,3)>n*np.array([17.,2.,1.])+1e-9)):
            raise ValueError("Invalid forecast blocks")
        if n:
            weight.append(n)
            terms.append(values.reshape(len(MIX),len(MEASURES)))
        examples += t
        switches += s
    if schedule or not terms:
        raise ValueError("Missing forecast coverage")
    matrix = np.array(terms)
    totals = np.array(weight)
    mean = matrix.sum(0)/totals.sum()
    models = {k:dict(zip(MEASURES,row.tolist(),strict=True)) for k,row in zip(MIX,mean,strict=True)}
    # File order preserves the sorted run-hash and pair order used by the private audit.
    ids = np.random.default_rng(seed).integers(len(terms),size=(draws,len(terms)))
    den = totals[ids].sum(1)
    estimates = {}
    for left,right in (("adaptive","original"),("adaptive","frequency"),("gru","state"),
                       ("adaptive","calibrated"),("gru","blank"),("calibrated","original")):
        diff = matrix[:,MIX.index(left)]-matrix[:,MIX.index(right)]
        dist = diff[ids].sum(1)/den[:,None]
        estimates[left+"-"+right] = {name:dict(estimate=models[left][name]-models[right][name],
            interval_95=np.percentile(dist[:,i],[2.5,97.5]).tolist()) for i,name in enumerate(MEASURES)}
    return dict(models=models,blocks=len(terms),games=int(totals.sum()),rows=examples,
                switches=switches,differences=estimates)


def check_schedule(groups,plan):
    phases = {k:v for k,v in plan["phases"].items() if v["games"]}
    if set(groups)!=set(phases):
        raise ValueError("Missing or extra phases")
    for phase,s in phases.items():
        expected = {(a,p,r,c,m) for a in s["agents"] for p in s["packs"] for r in s["opponents"]
                    for c in range(s["cycles"]) for m in range(24)}
        observed = [(r["agent"],r["pack"],r["opponent"],r["cycle"],r["match"]) for r in groups[phase]]
        if len(observed)!=s["games"] or len(expected)!=len(observed) or set(observed)!=expected:
            raise ValueError("Unbalanced schedule")


def decode(stream,plan=PLAN):
    rows = csv.reader(stream)
    if tuple(next(rows,()))!=FIELDS:
        raise ValueError("Unexpected block format")
    games = defaultdict(list)
    for phase,a,p,r,c,b,values in rows:
        if len(values)!=4 or set(values)-set(DECODE):
            raise ValueError("Unknown outcomes")
        for j,v in enumerate(values):
            games[phase].append(dict(agent=a,pack=p,opponent=r,cycle=int(c),match=int(b)*4+j,result=DECODE[v]))
    check_schedule(games,plan)
    return dict(games)


def export(groups,path):
    check_schedule(groups,PLAN)
    with path.open("x",encoding="ascii",newline="") as f:
        writer = csv.writer(f,lineterminator="\n")
        writer.writerow(FIELDS)
        writer.writerows(blocks(groups))


def report(groups,plan=PLAN):
    check_schedule(groups,plan)
    games = groups["final"]
    boot = plan["bootstrap"]
    spec = plan["phases"]["final"]
    arms = {k:[g for g in games if g["agent"]==k] for k in spec["agents"]}
    results = {}
    for a,rows in arms.items():
        scores = record(rows)
        for col in ("opponent","pack"):
            scores[col] = {k:record([g for g in rows if g[col]==k]) for k in sorted({g[col] for g in rows})}
        results[a] = scores
    comparisons = {}
    for a,b in ((ADAPT,TREE),(ADAPT,TACTIC),(ADAPT,CAL),(CAL,TREE),(TREE,TACTIC),
                (ADAPT,"neural-3b"),(ADAPT,"neural-belief")):
        def difference(foes):
            return compare(*([g for g in arms[k] if g["opponent"] in foes] for k in (a,b)),**boot)
        foes = spec["opponents"]
        details = dict(overall=difference(foes),familiar=difference(foes[:2]),reserved=difference(foes[2:]))
        if b in (TREE,TACTIC) and a==ADAPT:
            details.update(sensitivity=sensitivity(games,a,b),pair_95=pair_clusters(games,a,b,boot))
        comparisons[f"{a} minus {b}"] = details
    return dict(final=results,development=record(groups["development"]),
                primary=" minus ".join(spec["primary"]),differences=comparisons)


def headline(stats):
    print("Final                      W / L / D    Scored    Capped    Quarantined   Score")
    for k,item in stats["final"].items():
        print(f'{k:<22} {item["wins"]:3}/{item["losses"]:3}/{item["draws"]:3} '
              f'{item["scored"]:9} {item["caps"]:9} {item["quarantined"]:13}    {item["score"]:.2%}')
    for k,d in stats["differences"].items():
        primary = "*" if k==stats["primary"] else " "
        x = d["overall"]
        low,high = x["interval_95"]
        print(f'{primary} {k:<40} {100*x["delta"]:+.2f} pp  [{100*low:+.2f}, {100*high:+.2f}]')
    print("* primary. Paired 95% block intervals, unmatched engine randomness. Other comparisons descriptive.")


def forecast_headline(stats):
    print(f"Reserved opponents, player A. {stats['rows']:,} replies in {stats['games']:,} games.")
    print("Model         Log loss      Brier     Switch Brier")
    for name,entry in stats["models"].items():
        print(f'{name:<12} {entry["log_loss"]:9.5f}  {entry["brier"]:9.5f}  {entry["switch_brier"]:13.5f}')
    result = stats["differences"]["adaptive-original"]["log_loss"]
    low,high = result["interval_95"]
    print(f'Adaptive minus original log loss {result["estimate"]:+.5f} [{low:+.5f}, {high:+.5f}]. Lower is better.')


if __name__=="__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--blocks",type=Path,default=ROOT/"docs/phase6/blocks.csv")
    p.add_argument("--forecasts",type=Path,help="Defaults to forecasts.csv next to the outcome blocks")
    args = p.parse_args()
    with args.blocks.open(encoding="ascii",newline="") as stream:
        groups = decode(stream)
    headline(report(groups))
    with (args.forecasts or args.blocks.with_name("forecasts.csv")).open(encoding="ascii",newline="") as stream:
        forecast_headline(forecast_report(stream,groups["final"]))
