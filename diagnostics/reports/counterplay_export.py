"""Verify local, hash-pinned development evidence. Export aggregate statistics only."""
from collections import Counter, defaultdict
from dataclasses import asdict
from pathlib import Path
import json

import numpy as np
from battlemind import competitive, runner
from battlemind.action_features import category
from battlemind.comparison import check_partition, inventory, source_manifest
from battlemind.comparison_stats import SCORE
from battlemind.labels import audit_labels, read_jsonl, snapshot_hash
from battlemind.planning.models import features
from battlemind.planning.sequence import tokens
from battlemind.planning.switching import context
from battlemind.schema import snapshot_from_dict
from ..campaign_audit import check_dispatch
from ..competitive_budget import reconcile
from ..counterplay.budget import write
from ..counterplay.collect import archives
from ..counterplay.evidence import check_assignment
from ..counterplay.panel import schedule
from ..counterplay.player import registered
from .counterplay import PUBLIC, ROOT, WIDTH, digest, read, recompute
from .counterplay_cost import LEDGER, OUT, PANEL, checked

OLD = ROOT/"runs/endgame-8e-1/panel"
MEASUREMENTS = {
    "wrapper": ("counterplay-9-review-1/overhead.json","cost",
                "2e2ff2441a9ef5baa44cac933201df31531cdc4b1fa49277d918275edaf7f7a7"),
    "replay": ("counterplay-9-profile-1/profile.json","profile",
               "1598848dd7749c1ce7d5061bf7eb6de13afac021eaee68a291d32bdc65f9a281"),
}


def checks():
    layout = checked()
    ledger = read(OUT/"ledger.json")
    trial = ledger["phases"]["9a"]
    fresh = trial.copy()
    reconcile(PANEL,fresh)
    freeze = read(PANEL/"freeze.json")
    earlier = read(OUT/"8f/report.json")
    if (ledger["state"]!="held" or trial!=fresh or trial["state"]!="held" or not trial["cleanup"]
            or not earlier["passed"] or digest(OUT/"8f/report.json")!=ledger["phases"]["8f"]["report"]
            or digest(OLD/"hashes.json")!=earlier["inputs"]["endgame-8e-1"]
            or digest(OLD.parent/"ledger.json")!=ledger["prior"]
            or inventory(PANEL)!=read(PANEL/"hashes.json") or freeze["source"]!=source_manifest()
            or freeze["model"] is not None or freeze["contract"]!="legacy-terminal-v1"
            or json.loads(json.dumps([asdict(c) for c in schedule("9a")]))!=layout
            or any(ledger["phases"][p]["requested"] or (OUT/p).exists() for p in ("9b","9c"))):
        raise ValueError("Campaign integrity failure")
    for phase in ("8f","9a"):
        entry=read(OUT/phase/"entry.json")
        if (entry["phases"][phase]["source"]!=ledger["phases"][phase]["source"]
                or entry["specification"]!=ledger["specification"]):
            raise ValueError("Changed entry")
    check_dispatch({c["name"]:c["config"] for c in layout},read_jsonl(PANEL/"requests.jsonl"))
    prior = archives("9a")
    games = read(PANEL/"games.json")
    if len(games)!=192 or freeze["prior"]!=len(prior):
        raise ValueError("Missing game index")
    check_partition(games,prior)
    profiles = {}
    for name,(run,script,expected) in MEASUREMENTS.items():
        path = ROOT/"runs"/run
        info = read(path)
        if (digest(path)!=expected or info["ledger"]!=LEDGER or
                info["script"]!=digest(Path(__file__).with_name("counterplay_"+script+".py"))):
            raise ValueError("Changed after-action timing evidence")
        profiles[name] = dict(info,artifact=expected)
    return ledger,earlier,games,profiles


def routes(folder, cache=None, rows=None, encoder=None):
    """Measure potential duplicates, without memoizing or changing inference."""
    totals = defaultdict(Counter)
    index = {}
    root_seed = read(folder/"run.json")["config"]["seed"] if cache is not None else None
    for row in read_jsonl(folder/"decisions.jsonl"):
        if row["player"]!="a":
            continue
        trace = row["policy_evaluation"]
        kind = trace["budget"]
        t = totals[kind]
        t.update(n=1,nodes=trace["planning"]["nodes"],ns=row["policy_ns"])
        if cache is None:
            continue
        obs = snapshot_from_dict(row["observation"])
        fingerprint = snapshot_hash(dict(row["observation"],request_id=0))
        cache["position"].append((fingerprint,row["policy_ns"]))
        if category(obs)=="ordinary":
            # Full ordered input, including legal mask, observer features and targets.
            cache["prior"].append((tuple(x.tobytes() for x in encoder(obs)),0))
        if kind!="direct":
            cache["reply"].append(((features(obs),tokens(obs),context(obs)),0))
        match = row["match"]
        trial = trace.get("trial")
        if trial:
            seed = runner.policy_seed(root_seed,match,"a")
            check_assignment(trial,row,seed,True)
            g = rows[match]
            if (match in index or g["content"]!=fingerprint or g["decision"]!=row["decision_id"]
                    or g["trial"]!=trial or g["turn"]!=obs.turn):
                raise ValueError("Assignment changed")
            index[match] = trial
    if rows is not None and index!={g["match"]:g["trial"] for g in rows if g["trial"]}:
        raise ValueError("Missing assignment")
    return {k:dict(v) for k,v in totals.items()}


def duplicates(records):
    seen, repeated_ns = set(), 0
    for key,ns in records:
        if key in seen:
            repeated_ns+=ns
        seen.add(key)
    result = dict(records=len(records),repeated=len(records)-len(seen))
    if repeated_ns:
        result["repeated_policy_seconds"] = repeated_ns/1e9
    return result


def block(rows):
    pair = np.zeros((6,WIDTH))
    for i,g in enumerate(rows):
        if g["match"]!=i or g["pair"]!=i//4 or g["score"]!=SCORE[g["result"]] or g["unknown"]:
            raise ValueError("Unverified game")
        if t:=g["trial"]:
            z = t["z"]
            v = pair[i//4]
            v[z]+=1
            v[2+z]+=g["score"]
            v[4+z]+=t["baseline"]
            v[6]+=t["alternative"].startswith("switch:")
    return pair.tolist()


def runtime(folder, proof, times):
    battles=read_jsonl(folder/"battles.jsonl")
    r=proof["summary"]["resources"]
    return dict(games=len(battles),turns=sum(b["turns"] for b in battles),
                match_seconds=sum(b["seconds"] for b in battles), run_seconds=r["wall_seconds"],
                policy_seconds=proof["score"]["inference_seconds"],
                python_cpu=r["python_cpu_seconds"], server_cpu=r["managed_server_cpu_seconds_last_sample"],
                **times)


def collect():
    ledger,earlier,games,profiles = checks()
    report = read(PANEL.parent/"report.json")
    historical_hashes = read(OLD/"hashes.json")
    cache = defaultdict(list)
    cells, budgets, durations = [], {}, {}
    for i,c in enumerate(schedule("9a")):
        name, foe = c.name,c.config.agent_b
        rows = games[24*i:24*(i+1)]
        folder = PANEL/name
        proof = read(PANEL/(name+".json"))
        audit = audit_labels(folder)
        meta = read(folder/"run.json")
        identity = digest(folder/"run.json")
        with registered(c.config):
            bundle, pins = competitive.load_models([c.config.agent_a,foe])
        if (meta["neural"]!=pins or pins["updates"] or pins["trial"]["updates"] or
                any((g["key"],g["pack"],g["foe"])!=(f"{identity}:{j}",c.pack,foe)
                    for j,g in enumerate(rows)) or not audit.items()<=proof["audit"].items()
                or proof["other"]+proof["audit"]["neural_decisions"]!=audit["decisions"]):
            raise ValueError("Pilot proof mismatch")
        battles = read_jsonl(folder/"battles.jsonl")
        roles = Counter(b["player_roles"]["a"] for b in battles)
        for g,b in zip(rows,battles,strict=True):
            if (g["result"]!=b["winner"] or g["engine"]!=b["engine_record"]["sha256"]
                    or (b["team_indices"],b["challenger"])!=runner.scheduled_match(b["match"],4)
                    or g["side"]!=b["player_roles"]["a"] or b["status"]!="completed"):
                raise ValueError("Role or terminal mismatch")
        budgets[name] = {"pilot":routes(folder,cache,rows,bundle.models.encoder)}
        counts = Counter(g["result"] for g in rows)
        s = proof["summary"]
        cells.append(dict(pack=c.pack,foe=foe,usable=sum(g["score"] is not None for g in rows),
                          wld=[counts[k] for k in ("a","b","draw")],roles=[roles["p1"],roles["p2"]],
                          invalid=s["invalid_action_incidents"], verified=s["labels"]["verified_intended_choices"],
                          decisions=audit["decisions"],pairs=block(rows),seconds=report["summary"]["cell_seconds"][i]))
        old = f"{c.pack}-{foe}-search-7d"
        for f in (old+".json",old+"/battles.jsonl",old+"/decisions.jsonl"):
            if digest(OLD/f)!=historical_hashes[f]:
                raise ValueError("Changed timing reference")
        budgets[name]["historical"] = routes(OLD/old)
        durations[name] = dict(pilot=runtime(folder,proof,proof["seconds"]),
                               historical=runtime(OLD/old,read(OLD/(old+".json")),{}))
    p95 = float(np.percentile([ns/1e6 for g in games for ns in g["ns"]],95))
    data = dict(version="counterplay-pilot-1",cells=cells,p95_ms=p95)
    pilot = recompute(data)
    if (pilot["gates"]!=report["gates"] or pilot["passed"] or pilot["hits"]!=report["data"]["hits"]
            or pilot["decisions"]!=report["summary"]["decisions"] or any(
                pilot["projection"][k]["with_margin"]!=v for k,v in report["projected"].items())):
        raise ValueError("Gate did not reproduce")
    results = {k:{f:v for f,v in row.items() if f!="source"} for k,row in ledger["phases"].items()}
    measured = dict(routes=budgets, durations=durations, reuse={k:duplicates(v) for k,v in cache.items()},
                    profiles=profiles)
    public = dict(plan=ledger["specification"],ledger=LEDGER,phases=results,spent=ledger["spent"],
                  inventory=report["inventory"],prior=report["prior"],feasibility=earlier,
                  pilot=pilot,assignments=report["data"],timing=measured,
                  latency=report["summary"]["latency_ms"],warnings=report["warnings"])
    if digest(OUT/"ledger.json")!=LEDGER or inventory(PANEL)!=read(PANEL/"hashes.json"):
        raise ValueError("Evidence changed during release")
    return data,public


if __name__=="__main__":
    import argparse
    cli=argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--export",action="store_true",required=True)
    cli.parse_args()
    if PUBLIC.exists():
        raise FileExistsError(PUBLIC)
    data,public = collect()
    PUBLIC.mkdir(exist_ok=False)
    write(PUBLIC/"blocks.json",data)
    write(PUBLIC/"summary.json",public)
    write(PUBLIC/"hashes.json",{k:digest(PUBLIC/k) for k in ("blocks.json","summary.json")})
    print(public["pilot"],public["timing"]["reuse"])
