"""Single-use value calibration, conditional paired play and frozen validation."""
import asyncio
from collections import Counter
from dataclasses import asdict
import json
import os
from time import monotonic

import numpy as np
import torch

from battlemind import competitive, runner
from battlemind.adapter import resolve_action
from battlemind.comparison import check_partition, ensure_closed, inventory, verify_cell
from battlemind.environment import ROOT, inspect_server, sha256, source_manifest
from battlemind.labels import read_jsonl
from battlemind.planning.bridge import local_worker
from battlemind.planning.search import FORECAST_HASH
from battlemind.schema import snapshot_from_dict
from .campaign_audit import older, check_dispatch
from .competitive_budget import write
from .endgame_budget import OUT, PANEL, PLAN, ARM, code, guard
from .endgame_data import PANELS, Batch, history
from .endgame_model import header, load
from .endgame_policy import registered, schedule
from .endgame_results import BASE, NEW, advance, portable
from .live_budget import launched_by
from .live_parity import inputs
from .phase5_collect import verify_other
from .phase7_budget import read
from .phase7_data import preflight

LEARN = OUT/"learn"
CHECKPOINT = LEARN/"calibration.json"


def learn(forecast, end):
    LEARN.mkdir(exist_ok=False)
    panels = [ROOT/"runs"/d/"panel" for d in PANELS]
    data, counts = Batch.make([(p,read(p/"games.json")) for p in panels],forecast,end)
    write(LEARN/"inputs.json", dict(panels=PANELS, counts=counts, forecast=FORECAST_HASH,
                                     manifest=sha256(OUT/"ledger.json")))
    training = sha256(LEARN/"inputs.json")
    pred, folds = data.crossfit()
    metrics = data.metrics(pred)
    enabled = advance(metrics)
    write(LEARN/"development.json", dict(folds=folds, metrics=metrics))
    models = data.fit(slice(None))
    write(CHECKPOINT, dict(**header(training), parameters={k:m.beta for k,m in models.items()}))
    digest = sha256(CHECKPOINT)
    restored = load(CHECKPOINT,digest,training)
    if any(not np.array_equal(m.predict(data.matrix), restored[k].predict(data.matrix))
           for k,m in models.items()):
        raise ValueError("Checkpoint drift")
    hashes = inventory(LEARN)
    write(LEARN/"hashes.json", hashes)
    gate = dict(advanced=enabled, slots=ARM*(1+enabled), training=training, checkpoint=digest,
                inventory=sha256(LEARN/"hashes.json"))
    if monotonic() >= end:
        raise TimeoutError("Fit deadline")
    write(OUT/"gate.json", gate)
    print("Frozen gate", gate)
    return data.fingerprint, gate


def frozen(entry, gate):
    if (code()!=entry["code"] or read(OUT/"gate.json")!=gate
            or sha256(LEARN/"hashes.json")!=gate["inventory"] or inventory(LEARN)!=read(LEARN/"hashes.json")
            or advance(read(LEARN/"development.json")["metrics"]) != gate["advanced"]
            or sha256(CHECKPOINT)!=gate["checkpoint"] or read(OUT/"ledger.json")!=entry):
        raise ValueError("Inputs changed since freeze")


def compare(folder, challenger, end):
    """Replay the alternative on control snapshots. No additional live requests."""
    stats = Counter()
    for row in read_jsonl(folder/"decisions.jsonl"):
        if row["player"]!="a":
            continue
        if monotonic()>=end:
            raise TimeoutError("Shadow deadline")
        obs = snapshot_from_dict(row["observation"])
        d = challenger.act(obs)
        old = row["policy_evaluation"]
        resolve_action(d.chosen_action, obs, row["legal_mapping"])
        if (old["budget"]!=d.budget or old["tactical_scores"]!=d.tactical_scores
                or old["action_values"]!=d.action_values or old["planning"]["nodes"]!=d.planning.nodes
                or old["planning"]["sampled"]!=d.planning.sampled or old["planning"]["replies"]!=d.planning.replies
                or (d.budget=="direct" and row["chosen_action"]!=d.chosen_action)):
            raise ValueError("Non-leaf intervention")
        stats["requests"] += 1
        stats["nodes"] += d.planning.nodes
        if row["chosen_action"]!=d.chosen_action:
            stats["changed"] += 1
            stats[d.budget] += 1
            stats[row["chosen_action"].split(":")[0]+"_to_"+d.chosen_action.split(":")[0]] += 1
    return stats


def report(games, gate, forecast, seen, counts, warnings, end):
    arms = [BASE, NEW] if gate["advanced"] else [BASE]
    data, coverage = Batch.make([(PANEL,games)],forecast,end)
    models = load(CHECKPOINT,gate["checkpoint"], gate["training"])
    mask = np.isin(data.game,[g["key"] for g in games if g["agent"]==BASE])
    base = Batch(**{k:v[mask] for k,v in vars(data).items()})
    metrics = base.metrics({k:m.predict(base.matrix) for k,m in models.items()},seen)
    latency = {a:np.percentile([n/1e6 for g in games if g["agent"]==a for n in g["ns"]],
                               [50,95,99]).tolist() for a in arms}
    rows = [dict(arm=g["agent"],pack=g["pack"],foe=g["opponent"],i=g["match"],result=g["result"])
            for g in games]
    blocks = dict(advanced=gate["advanced"],schedule=rows,blocks=metrics.pop("blocks"))
    out = dict(**portable(blocks), coverage=coverage, control=metrics, latency_ms=latency, decisions=counts,
               warnings=warnings, excluded_terminals=sum(g["result"]=="clause_mismatch" for g in games))
    write(PANEL/"blocks.json", blocks)
    write(PANEL/"metrics.json", out)


async def run():
    start = float(os.environ["BM_ENDGAME_START"])
    entry = read(OUT/"ledger.json")
    if (not launched_by(int(os.environ["BM_ENDGAME_PARENT"])) or entry["state"]!="running"
            or entry["code"]!=code() or entry["reserved"]!=2*ARM or entry["requested"]
            or sha256(PLAN)!=sha256(OUT/PLAN.name)):
        raise RuntimeError("Use the dedicated supervisor")
    torch.set_num_threads(1)
    torch.use_deterministic_algorithms(True)
    ensure_closed(8000)
    inputs()
    fixed,vocab = preflight()
    source = source_manifest()
    prior = history()
    runs, engines = older()
    forecast = competitive.load_models(["plan-adaptive"])[0].forecasts.value
    seen, gate = learn(forecast, start+300)
    begin = monotonic()
    if begin>=start+300:
        raise TimeoutError("No more offline time")
    end = begin+1020
    limit = gate["slots"]
    PANEL.mkdir(exist_ok=False)
    games, requested, warnings = [], 0, 0
    counts = {BASE:Counter()}
    if gate["advanced"]:
        counts.update({NEW:Counter(), "shadow":Counter()})
    with registered(CHECKPOINT, gate["checkpoint"], gate["training"], gate["advanced"]):
        cells = list(schedule(gate["advanced"]))
        configs = {name:asdict(cfg) for name,_,cfg in cells}
        paths = sorted({ROOT/p for _,_,cfg in cells for p in cfg.teams})
        if len(paths)!=8 or len(configs)*24!=limit or len(cells)!=len(configs):
            raise ValueError("Wrong panel")
        env = inspect_server(ROOT/cells[0][2].showdown, paths, 8000)
        write(PANEL/"freeze.json", dict(configs=configs, environment=env, controls=fixed, prior=len(prior),
                                          gate=gate, source=source, code=code()))
        shadow = None
        if gate["advanced"]:
            bundle,_ = competitive.load_models([NEW,"tempo"])
            shadow = runner.make_policy(NEW,8500,checkpoint=bundle)
        with (PANEL/"requests.jsonl").open("x", encoding="ascii") as log:
            for name,pack,cfg in cells:
                frozen(entry,gate)
                guard(requested,limit,end,150)
                offset = requested
                folder = PANEL/name

                def dispatch(index):
                    nonlocal requested
                    guard(requested,limit,end,cfg.timeout+15)
                    if index not in range(24) or requested!=offset+index:
                        raise ValueError("Dispatch mismatch")
                    log.write(json.dumps(dict(match=index,cell=name,elapsed=monotonic()-start))+"\n")
                    log.flush()
                    requested += 1

                print("Starting",name)
                try:
                    await runner.run(cfg,folder,start_server=True,on_request=dispatch)
                finally:
                    ensure_closed(cfg.port)
                group, proof = verify_cell(folder,cfg,source,vocab,pack,0)
                proof["reference_decisions"] = verify_other(folder,cfg)
                if (len(group)!=24 or requested!=offset+24 or
                        any(g["key"].split(":")[0] in runs or g["engine"] in engines for g in group)):
                    raise ValueError("Missing or historical battle")
                games.extend(group)
                check_partition(games,prior)
                info = read(folder/"run.json")["neural"]["search"]
                if (info["method"]!=cfg.agent_a or info["updates"]
                        or (cfg.agent_a==NEW and info["endgame"]!=gate["checkpoint"])):
                    raise ValueError("Wrong learner in play")
                stats = Counter()
                for row in read_jsonl(folder/"decisions.jsonl"):
                    if row["player"]=="a":
                        d = row["policy_evaluation"]
                        if (d["method"]!=cfg.agent_a or d["planning"]["nodes"]>15 or row["policy_ns"]>=2e9
                                or bool(d["action_values"])!=(d["budget"] in ("light","broad"))):
                            raise ValueError("Invalid planner trace")
                        stats["requests"]+=1
                        stats["nodes"]+=d["planning"]["nodes"]
                        stats[d["budget"]]+=1
                counts[cfg.agent_a].update(stats)
                if shadow and cfg.agent_a==BASE:
                    with local_worker() as pipe:
                        diff = compare(folder,shadow,end)
                    if pipe.process.poll()!=0 or diff["requests"]!=stats["requests"]:
                        raise ValueError("Incomplete shadow")
                    counts["shadow"].update(diff)
                warnings += proof["summary"]["known_gen1_annotation_warnings"]
                write(PANEL/(name+".json"), proof)
                print("Audited",name,requested)
    finish = monotonic()
    if finish>=end:
        raise TimeoutError("Collection deadline")
    check_dispatch(configs,read_jsonl(PANEL/"requests.jsonl"))
    ensure_closed(8000)
    write(PANEL/"games.json", games)
    report(games,gate,forecast,seen,counts,warnings,finish+150)
    frozen(entry,gate)
    inputs()
    if source_manifest()!=source or preflight()[0]!=fixed or history()!=prior:
        raise ValueError("Changed source, models or prior evidence")
    write(PANEL/"closure.json", dict(status="audited",requested=requested,cleanup=True,offline=begin-start,
                                      collection=finish-begin,report_before_hashing=monotonic()-finish))
    write(PANEL/"hashes.json", inventory(PANEL))
    if inventory(PANEL)!=read(PANEL/"hashes.json") or monotonic()>=finish+150:
        raise RuntimeError("Report integrity or time failure")


if __name__ == "__main__":
    asyncio.run(run())
