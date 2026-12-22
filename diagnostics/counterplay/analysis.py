"""Post-audit one-decision inference. No label, engine or identity fields enter the model."""
from collections import Counter
from dataclasses import replace

import numpy as np

from .budget import LIMITS, digest, write
from .contracts import NAMES
from .model import contrast, fit, interval, restore, select, weights


def assignments(rows):
    hit = [r for r in rows if r["trial"]]
    good = [r for r in hit if r["score"] is not None]
    counts, rates = {}, []
    for z,arm in enumerate(("keep","take")):
        assigned = [r for r in hit if r["trial"]["z"]==z]
        usable = [r for r in assigned if r["score"] is not None]
        n = len(assigned)
        rates.append(len(usable)/n if n else 0.)
        counts[arm] = dict(assigned=n, usable=len(usable), rate=rates[-1],
                           results=Counter(r["result"] for r in usable),
                           score=float(np.mean([r["score"] for r in usable])) if usable else None,
                           baseline=float(np.mean([r["trial"]["baseline"] for r in assigned])) if n else None,
                           excluded=Counter(r["exclusion"] for r in assigned if r["score"] is None))
    return dict(n=len(rows),hits=len(hit),usable=len(good), no_hit=len(rows)-len(hit),
                fraction=len(hit)/len(rows), balance=counts["take"]["assigned"]/len(hit) if hit else None,
                switch_alternatives=sum(r["trial"]["alternative"].startswith("switch:") for r in hit),
                by_arm=counts, follow_up=min(rates)>=.95 and abs(rates[0]-rates[1])<=.05,
                eligible=len(good)/len(rows)>=.60, distinct=len({r["content"] for r in hit}))


def pilot(rows, seconds, p95):
    info = assignments(rows)
    projected = {k:seconds*1.2*n/192 for k,(n,t,r) in LIMITS.items() if k in ("9b","9c")}
    gates = dict(count=len(rows)==192, frequency=info["fraction"]>=.70,
                 balance=info["balance"] is not None and .35<=info["balance"]<=.65,
                 follow_up=info["follow_up"], diversity=0<info["switch_alternatives"]<info["hits"],
                 latency=p95<50, time=all(v<=LIMITS[k][1]-LIMITS[k][2]-30 for k,v in projected.items()))
    return dict(gates=gates, data=info, projected=projected, passed=all(gates.values()))


def usable(rows):
    return [r for r in rows if r["trial"] and r["score"] is not None]


def arrays(records):
    x = np.array([r["trial"]["x"] for r in records])
    y = contrast([r["trial"]["z"] for r in records], [r["score"] for r in records],
                 [r["trial"]["baseline"] for r in records])
    return x,y


def train(rows, path, source):
    if Counter(r["split"] for r in rows)!={"fit":3072,"select":768}:
        raise ValueError("Training partition")
    by = {k:[r for r in rows if r["split"]==k] for k in ("fit","select")}
    if (len({r["key"] for r in rows})!=len(rows) or
            {r["pack"] for r in by["fit"]} & {r["pack"] for r in by["select"]}):
        raise ValueError("Partition overlap")
    for group in by.values():
        info = assignments(group)
        if not info["eligible"] or not info["follow_up"]:
            raise ValueError("Inadequate development support")
    x,y = arrays(usable(by["fit"]))
    model = fit(x,y)
    xv,yv = arrays(usable(by["select"]))
    threshold, grid = select(model.predict(xv),yv)
    model = replace(model,threshold=threshold)
    write(path,model.checkpoint(source))
    h = digest(path)
    restored = restore(path,h,source)
    if restored!=model or not np.array_equal(model.predict(xv),restored.predict(xv)):
        raise ValueError("Inexact model reload")
    return dict(checkpoint=h, provenance=source, threshold=threshold, selection_per_hit=grid,
                fit=len(y), validation=len(yv), width=len(NAMES),
                coefficients=dict(zip(NAMES,model.beta)), intercept=model.intercept)


def effect(rows, indicator, seed):
    """Paired policy contrasts. Missing labels get no target. Bound the missing terms."""
    packs = sorted({r["pack"] for r in rows})
    blocks = np.zeros((6*len(packs),2))
    total = np.zeros(3)
    flat = 0.
    used = 0
    for r,h in zip(rows,indicator,strict=True):
        b = blocks[6*packs.index(r["pack"])+r["pair"]]
        p = r["trial"]
        if not p or not h:
            b[1] += 1
            continue
        factor = 2*(2*p["z"]-1)*float(h)
        m = p["baseline"]
        if r["score"] is None:
            lo,hi = sorted((-factor*m,factor*(1-m)))
            total[0]+=lo
            total[2]+=hi
            continue
        change = factor*(r["score"]-m)
        flat += factor*(r["score"]-.5)
        used += 1
        b += (change,1)
        total += change
    report = interval(blocks,weights(len(packs),seed)) if (blocks[:,1]>0).all() else None
    return dict(estimate=report, bounds=(total[[0,2]]/len(rows)).tolist(), supported=used,
                half_centered=flat/blocks[:,1].sum() if blocks[:,1].sum() else None,
                blocks=blocks.tolist())


def decisions(rows, rule):
    return [int(r["trial"] is not None and rule.predict(r["trial"]["x"])>rule.threshold) for r in rows]


def evaluate(rows, rule):
    """Report the predeclared test, one constant policy and one simple rule on shared games."""
    take = decisions(rows,rule)
    simple = [int(bool(r["trial"]) and r["trial"]["correction"]>=.10) for r in rows]
    result = {}
    for name,h in (("over_keep",take),("over_take",[v-1 for v in take]),
                   ("over_simple",np.subtract(take,simple)), ("take_over_keep",[1]*len(rows)),
                   ("simple_over_keep",simple)):
        result[name] = effect(rows,h,9251)
    changes = [(r,v) for r,v in zip(rows,take,strict=True) if r["trial"] and r["score"] is not None]
    result["support"] = dict(override=sum(v for r,v in changes),keep=sum(1-v for r,v in changes),
                             matches=sum(r["trial"]["z"]==v for r,v in changes))
    return result


def gate(test, support):
    def clears(d):
        return bool(d["estimate"] and d["estimate"]["interval"][0]>0 and d["bounds"][0]>0)
    simple = test["over_simple"]["estimate"]
    return dict(coverage=all(support[k]["follow_up"] and support[k]["eligible"] for k in ("fit","select","test")),
                over_keep=clears(test["over_keep"]), over_take=clears(test["over_take"]),
                over_simple=bool(simple and simple["delta"]>0),
                decisions=min(test["support"]["keep"],test["support"]["override"])>=100)


def learning(rows, rule):
    groups = {k:[r for r in rows if r["split"]==k] for k in ("fit","select","test","outside")}
    if {k:len(v) for k,v in groups.items()} != dict(fit=3072,select=768,test=1536,outside=768):
        raise ValueError("Wrong learning schedule")
    support = {k:assignments(v) for k,v in groups.items()}
    test = evaluate(groups["test"],rule)
    gates = gate(test,support)
    seen, overlap, predictions = set(), {}, {}
    for k in ("fit","select","test","outside"):
        content = [r["content"] for r in groups[k] if r["trial"]]
        overlap[k] = sum(c in seen for c in content)
        seen.update(content)
        if k!="outside":
            x,y = arrays(usable(groups[k]))
            pred = rule.predict(x)
            predictions[k] = dict(percentiles=np.percentile(pred,[5,25,50,75,95]).tolist(),
                                  mean=float(y.mean()),sd=float(y.std()),mse=float(np.mean((pred-y)**2)),
                                  zero_mse=float(np.mean(y*y)), overrides=int((pred>rule.threshold).sum()))
    return dict(passed=all(gates.values()),gates=gates,support=support,test=test,
                predictions=predictions,position_repeats=overlap,
                outside=effect(groups["outside"],[1]*len(groups["outside"]),9252),
                pooled=effect(rows[:5376],[1]*5376,9253))


def results(rows):
    # A supported terminal and a training-quality sequence are separate findings.
    outcomes = Counter(g["result"] for g in rows)
    good = [g["score"] for g in rows if g["score"] is not None]
    return dict(requested=len(rows), completed=sum(outcomes[k] for k in ("a","b","draw")),
                outcomes=outcomes, usable=len(good),
                usable_outcomes=Counter(g["result"] for g in rows if g["score"] is not None),
                scored_point_rate=sum(good)/len(good) if good else None,
                bounds=[sum(good)/len(rows), (sum(good)+len(rows)-len(good))/len(rows)])


def final(rows):
    from .panel import ARMS, FINAL, NOVEL
    slots = {a:{(r["pack"],r["foe"],r["cycle"],r["match"]):r for r in rows if r["arm"]==a} for a in ARMS}
    first = slots[ARMS[0]]
    if len(rows)!=3456 or len(first)!=1152 or any(s.keys()!=first.keys() for s in slots.values()):
        raise ValueError("Broken final schedule")
    def compare(keys):
        groups = {a:results([s[k] for k in keys]) for a,s in slots.items()}
        comparisons = {}
        for arm in ARMS[1:]:
            blocks = np.zeros((24,2))
            for k in keys:
                a,b = first[k]["score"],slots[arm][k]["score"]
                if a is not None and b is not None:
                    blocks[6*FINAL.index(k[0])+k[3]//4] += (a-b,1)
            measured = interval(blocks,weights(4,9351)) if (blocks[:,1]>0).all() else None
            lo = groups[ARMS[0]]["bounds"][0]-groups[arm]["bounds"][1]
            comparisons[arm] = dict(paired=measured,worst=lo,blocks=blocks.tolist(),
                                    passed=bool(measured and measured["delta"]>=.05
                                                and measured["interval"][0]>0 and lo>0))
        return dict(arms=groups,comparisons=comparisons)
    total = compare(list(first))
    p95 = float(np.percentile([t/1e6 for r in first.values() for t in r["ns"]],95))
    total.update(novel=compare([k for k in first if k[1] in NOVEL]),
                 familiar=compare([k for k in first if k[1] not in NOVEL]),
                 passed=p95<50 and all(v["passed"] for v in total["comparisons"].values()),
                 changes=sum(r["trial"]["z"] for r in first.values() if r["trial"]))
    return total
