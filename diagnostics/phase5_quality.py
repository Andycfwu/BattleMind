"""After play only. Evaluate frozen supervised models and the searched subset."""
from collections import Counter
from pathlib import Path

import numpy as np
import orjson
import torch

from battlemind.comparison import inventory, write
from battlemind.comparison_stats import SCORE
from battlemind.environment import ROOT, sha256
from battlemind.planning.models import MODEL_DIR, REPLIES, TARGETS, features, load_models
from battlemind.planning.search import FORECAST_HASH
from battlemind.schema import snapshot_from_dict
from .phase5_collect import OUT, authorized, read
from .phase5_data import Batch, dataset, target, tensor, weights
from .phase5_fit import quality
from .phase5_report import PANEL
from .phase5_scores import summarize


def observers(batches, keep):
    group = {}
    for k,b in batches.items():
        ids = [i for i,(game,side) in enumerate(b.keys) if side=="a" and game in keep]
        if not ids:
            raise ValueError("Empty diagnostic subset")
        keys = [b.keys[i] for i in ids]
        group[k] = Batch(b.x[ids],b.y[ids],torch.from_numpy(weights(keys)),keys)
    return group


def frozen_hash():
    files = ["diagnostics/phase5_quality.py","diagnostics/phase5_report.py","docs/PHASE-5-ANALYSIS.md"]
    return {f:sha256(ROOT/f) for f in files}


def decisions(path, selected, games):
    """Rejoin on decision ID. The same game often has multiple decisions on a turn."""
    freeze, hashes = read(path/"freeze.json"),read(path/"hashes.json")
    for cell,cfg in freeze["configs"].items():
        if cfg["agent_a"]!=selected:
            continue
        run = hashes[cell+"/run.json"]
        def index(name):
            with (path/cell/name).open("rb") as stream:
                return {d["decision_id"]:d for d in map(orjson.loads,stream)}
        records, labels = index("decisions.jsonl"),index("privileged/labels.jsonl")
        for i,d in records.items():
            if d["player"]!="a":
                continue
            trace = d["policy_evaluation"]["planning"]
            if trace["gate"] is not None:
                continue
            key = f'{run}:{d["match"]}'
            g = games[key]
            if g["agent"]!=selected or g["opponent"]!=cfg["agent_b"]:
                raise ValueError("Changed cell identity")
            if g["result"] not in SCORE:
                yield None
                continue
            obs = snapshot_from_dict(d["observation"])
            own = labels[i]
            other = own["observer_decision_id"]
            index_y,reason = target(own,labels.get(other),records.get(other),obs)
            yield (key,features(obs),SCORE[g["result"]],index_y,reason,trace,d["chosen_action"])


def searched(path, selected, games, models, base, expected):
    positions, replies, backed, logged = [],[],[],[]
    reasons = Counter()
    for row in decisions(path,selected,games):
        if row is None:
            reasons["unscored_decisions"] += 1
            continue
        key,x,value,y,reason,t,choice = row
        reasons[reason] += 1
        positions.append((key,"a",x,value))
        backed.append(t["backed"][choice])
        logged.append([t["replies"][k] for k in REPLIES])
        if y is not None:
            replies.append((key,"a",x,y))
    if sum(reasons.values())!=expected or not positions or not replies:
        raise ValueError("Incomplete search joins")
    x,r = tensor(positions,False),tensor(replies,True)
    max_error = float(np.max(np.abs(models["reply"].predict(x.x)-np.asarray(logged))))
    # Float32 GEMV on one position can differ slightly from batched GEMM.
    if not np.isfinite(max_error) or max_error>1e-5:
        raise ValueError("Recorded root forecast mismatch")
    report = quality({("active","value"):x,("active","reply"):r},"active",models,base)
    observed = dict(value=np.asarray(backed),root=models["value"].predict(x.x))
    report.update(coverage=reasons, batched_reply_max_abs_error=max_error,
                  chosen_leaf_vs_root=summarize(x,observed,"value"))
    return report


@torch.inference_mode()
def evaluate():
    ledger = authorized("checks-quality")
    if ledger["jobs"]["checks-verify"]["state"]!="ok":
        raise ValueError("Missing final membership audit")
    torch.set_num_threads(1)
    source = frozen_hash()
    path = OUT/"final"
    audit = read(OUT/"checks-verify.json")
    selected = read(OUT/"choice.json")["selected"]
    if (audit["selection"]!=sha256(OUT/"choice.json")
            or audit["phases"]["final"]["inventory"]!=sha256(path/"hashes.json")
            or audit["training"]["inventory"]!=FORECAST_HASH
            or inventory(MODEL_DIR)!=read(MODEL_DIR/"hashes.json")):
        raise ValueError("Changed final or training evidence")
    models = load_models(MODEL_DIR,FORECAST_HASH,TARGETS)
    base = read(MODEL_DIR/"freeze.json")["frequency"]
    batches, assignment, evidence = dataset("final")
    games = {g["key"]:g for g in read(path/"games.json")}
    if assignment.keys()!=games.keys() or set(assignment).intersection(read(MODEL_DIR/"partitions.json")):
        raise ValueError("Final partition collision")
    groups = {"both_observers":quality(batches,"final",models,base)}
    for key,panel in (("vs_familiar",PANEL[:2]),("vs_reserved",PANEL[2:])):
        keep = {k for k,g in games.items() if g["opponent"] in panel}
        groups[key] = quality(observers(batches,keep),"final",models,base)
    n = audit["phases"]["final"]["search"][selected]["counts"]["searched"]
    groups["searched"] = searched(path,selected,games,models,base,n)
    if (source!=frozen_hash() or inventory(MODEL_DIR)!=read(MODEL_DIR/"hashes.json")
            or sha256(MODEL_DIR/"hashes.json")!=FORECAST_HASH):
        raise ValueError("Evaluation inputs changed")
    for k,group in groups.items():
        print(k,{kind:{m:round(s["log_loss"],6) for m,s in group[kind]["models"].items()}
                 for kind in ("value","reply")})
    write(OUT/"checks-quality.json",dict(version=1,forecasts=FORECAST_HASH,evidence=evidence,source=source,
              selected=selected,groups=groups,classes=REPLIES,updates=False))


if __name__=="__main__":
    evaluate()
