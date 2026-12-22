"""Read-only analysis of prior 7D observer decisions and synthetic design tests."""
from collections import Counter
from random import Random
from time import monotonic, perf_counter_ns

import numpy as np
import torch

from battlemind.adapter import resolve_action
from battlemind.comparison_stats import SCORE
from battlemind.competitive import audit_schedule
from battlemind.labels import audit_labels, read_jsonl, snapshot_hash
from battlemind.planning.search import load
from battlemind.schema import snapshot_from_dict
from ..competitive_budget import ROOT, digest, write
from ..endgame_data import PANELS
from ..live_search import HEAD, WEIGHTS
from .budget import OUT, check_worker, read
from .contracts import MAIN, OUTSIDE, offer, propose
from .power import run

INPUTS = {k:v[1] for k,v in PANELS.items() if k!="switch-7-1"}
INPUTS["endgame-8e-1"]="4a0523388615f574942d0c8cf5e361fa14df02f05e793120f01697a7ae42da20"


def observed(end):
    torch.set_num_threads(1)
    forecast = load()[0].value
    rng = Random(8620)
    records, times, trace = [], [], Counter()
    for source,h in INPUTS.items():
        panel = ROOT/"runs"/source/"panel"
        if digest(panel/"hashes.json") != h:
            raise ValueError("Archive changed")
        hashes = read(panel/"hashes.json")
        for k,v in hashes.items():
            if k.split("/")[0].endswith("-search-7d") or k in ("games.json","closure.json"):
                if digest(panel/k)!=v:
                    raise ValueError("Invalid archived file")
        games = {g["key"]:g for g in read(panel/"games.json") if g["agent"]=="search-7d"}
        for f in sorted(panel.glob("*-search-7d")):
            if monotonic()>=end:
                raise TimeoutError("History deadline")
            run = digest(f/"run.json")
            meta = read(f/"run.json")
            if meta["neural"]["search"] != dict(method="search-7d",version=1,switch=HEAD,weights=WEIGHTS,updates=False):
                raise ValueError("Archived model changed")
            audit_labels(f)
            rows = read_jsonl(f/"decisions.jsonl")
            battles = read_jsonl(f/"battles.jsonl")
            audit_schedule(f,meta["config"],battles,read_jsonl(f/"events.jsonl"),rows)
            for game in battles:
                i = game["match"]
                g = games.pop(f"{run}:{i}")
                if g["result"]!=game["winner"] or g["engine"]!=game["engine_record"]["sha256"]:
                    raise ValueError("Mismatched terminal")
                hits = {}
                last = 0
                for row in rows:
                    if row["match"]!=i or row["player"]!="a":
                        continue
                    obs = snapshot_from_dict(row["observation"])
                    d = row["policy_evaluation"]
                    if (obs.request_id<=last or d["chosen_action"]!=row["chosen_action"] or
                            resolve_action(d["chosen_action"],obs,row["legal_mapping"])!=row["command"]):
                        raise ValueError("Substituted choice")
                    last = obs.request_id
                    trace[source+"_decisions"]+=1
                    for kind in (MAIN,OUTSIDE):
                        start = perf_counter_ns()
                        pair = offer(obs,d,kind)
                        if pair:
                            trace[source+"_"+kind]+=1
                            if kind not in hits:
                                p = propose(obs,d,pair,rng,forecast)
                                times.append((perf_counter_ns()-start)/1e6)
                                for a in pair.alternatives:
                                    resolve_action(a,obs,row["legal_mapping"])
                                target = p.alternative
                                if target.startswith("switch:"):
                                    slot = int(target.split(":")[1])
                                    target = "switch:"+next(t.species for t in obs.own_team if t.slot==slot)
                                hits[kind] = dict(turn=obs.turn, token=target, base=p.baseline,
                                                  count=p.count, strength=p.correction,
                                                  snapshot=snapshot_hash(dict(row["observation"],request_id=0)))
                records.append(dict(source=source,pack=g["pack"],opponent=g["opponent"],
                                    role=game["player_roles"]["a"],pair=i//4,score=SCORE[g["result"]],**hits))
        if games:
            raise ValueError("Missing historical cell")
    return records,times,trace


def coverage(records,kind):
    hits = [r for r in records if kind in r]
    counts = {}
    for field in ("opponent","pack","source","role","pair"):
        totals = Counter(r[field] for r in records)
        by = Counter(r[field] for r in hits)
        counts[field] = {str(k):[by[k],v] for k,v in totals.items()}
    tokens = Counter(r[kind]["token"] for r in hits)
    if not hits:
        raise ValueError("No trigger support")
    y = np.array([r["score"] for r in hits])
    m = np.array([r[kind]["base"] for r in hits])
    return dict(total=len(records), hits=len(hits), rate=len(hits)/len(records), groups=counts,
                by_pair={f"{pack}-{i}":sum(r["pack"]==pack and r["pair"]==i for r in hits)
                         for pack in counts["pack"] for i in range(6)},
                tokens=tokens, distinct=len(tokens), switches=sum(v for k,v in tokens.items() if k.startswith("switch:")),
                distinct_snapshots=len(set(r[kind]["snapshot"] for r in hits)),
                candidates=Counter(r[kind]["count"] for r in hits),
                turn_quartiles=np.percentile([r[kind]["turn"] for r in hits],[25,50,75]).tolist(),
                outcome_variance=float(y.var()), centered_second_moment=float(np.mean((y-m)**2)),
                mean_score=float(y.mean()), strong=sum((r[kind]["strength"] or 0)>=.10 for r in hits))


def feasibility(end):
    records,times,counts = observed(end)
    main, outside = [coverage(records,k) for k in (MAIN,OUTSIDE)]
    if (len(records)!=480 or counts["endgame-8e-1_disagreement"]!=550
            or counts["endgame-8e-1_decisions"]!=6232 or main["groups"]["source"]["endgame-8e-1"]!=[167,192]):
        raise ValueError("Historical discrepancy")
    if monotonic()>=end:
        raise TimeoutError("No synthetic budget")
    synthetic = run(main["rate"])
    latency = np.percentile(times,[50,95,99]).tolist()
    rate = read(ROOT/"runs/endgame-8e-1/panel/closure.json")["collection"]/384
    estimate = 9792*rate*1.25+1200
    gates = dict(primary=main["rate"]>=.70, outside=outside["rate"]>=.60,
                 support=min(a/b for a,b in main["groups"]["opponent"].values())>=.5,
                 diversity=0<main["switches"]<main["hits"] and main["distinct"]>=10,
                 time=estimate<=21600,latency=latency[1]<5, design=synthetic["passed"])
    return dict(phase="8f", passed=all(gates.values()), inputs=INPUTS, counts=counts,
                disagreement=main, outside=outside, first_proposal_ms=latency,
                synthetic=synthetic, seconds_estimate=estimate, gates=gates)


if __name__=="__main__":
    result = feasibility(check_worker("8f"))
    write(OUT/"8f/report.json",result)
    print(result["gates"])
