"""One bounded, CPU-only supervised fit. Zero games and no on-policy updates."""
from collections import Counter
import copy
from pathlib import Path
import time

import numpy as np
import torch
from torch.nn import functional as F

from battlemind.comparison import inventory, write
from battlemind.environment import ROOT, sha256
from battlemind.planning.models import (TARGETS, REPLIES, MATERIAL_INDEX, TEMPERATURES, build, schema,
                                        restore, Forecast, load_models)
from .phase5_collect import OUT, SPEC, authorized, previous, read
from .phase5_data import dataset
from .phase5_scores import summarize

SETTINGS = SPEC["learning"]


def errors(logits, y):
    if logits.shape[1] == 1:
        return F.binary_cross_entropy_with_logits(logits[:,0],y,reduction="none")
    return F.cross_entropy(logits,y,reduction="none")


def fit_one(name, seed, train, valid):
    torch.manual_seed(seed)
    net = build(name)
    opt = torch.optim.AdamW(net.parameters(),lr=SETTINGS["learning_rate"],
                            weight_decay=SETTINGS["weight_decay"])
    x, v = (b.x[:,MATERIAL_INDEX] if name == "material" else b.x for b in (train,valid))
    n = len(x)
    w = (train.w*n).float()
    best, history = float("inf"), []
    for epoch in range(1,SETTINGS["epochs"]+1):
        total = max_grad = 0.
        clipped = 0
        for ids in torch.randperm(n).split(SETTINGS["batch"]):
            opt.zero_grad(set_to_none=True)
            objective = (errors(net(x[ids]),train.y[ids]) * w[ids]).mean()
            if not torch.isfinite(objective):
                raise ValueError("Nonfinite train loss")
            objective.backward()
            norm = float(torch.nn.utils.clip_grad_norm_(net.parameters(),2.,error_if_nonfinite=True))
            clipped += norm > 2.
            max_grad = max(norm,max_grad)
            opt.step()
            total += objective.item()*len(ids)/n
        with torch.no_grad():
            loss = float(valid.w @ errors(net(v),valid.y).double())
            if not np.isfinite(loss):
                raise ValueError("Nonfinite validation loss")
            if loss < best:
                selected, best, state = epoch, loss, copy.deepcopy(net.state_dict())
        history.append(dict(epoch=epoch,train=total,validation=loss,clipped=clipped,peak_gradient=max_grad))
    net.load_state_dict(state)
    return net.eval().requires_grad_(False), dict(seed=seed,selected=selected,history=history)


def fit(name, train, valid, freeze):
    seeds = SETTINGS["seeds"] if name in ("value","reply") else SETTINGS["seeds"][:1]
    models, history = zip(*(fit_one(name,s,train,valid) for s in seeds))
    x = valid.x[:,MATERIAL_INDEX] if name == "material" else valid.x
    logits = torch.stack([m(x) for m in models]).mean(0)
    scores = {t:float(valid.w @ errors(logits/t,valid.y).double()) for t in TEMPERATURES}
    temp = min(scores,key=lambda t:(scores[t],abs(t-1),t))
    record = dict(kind=name,seeds=seeds,freeze=freeze,schema=schema(),temperature=temp,
                  weights=[{k:v.tolist() for k,v in m.state_dict().items()} for m in models])
    reference = Forecast(models,temp,name).predict(valid.x)
    if not np.array_equal(restore(record,name).predict(valid.x),reference):
        raise ValueError("In-memory model round trip failed")
    trace = dict(temperatures=scores,training=history,
                 params=sum(t.numel() for m in models for t in m.parameters()))
    return record, trace, reference


def quality(batches, part, models, base):
    result = {}
    for kind in ("value","reply"):
        batch = batches[part,kind]
        preds = {name:net.predict(batch.x) for name,net in models.items()
                 if (TARGETS[name] == 1) == (kind == "value")}
        preds["frequency"] = np.broadcast_to(base[kind],preds[kind].shape)
        result[kind] = summarize(batch,preds,kind)
    return result


def sources():
    files = ["diagnostics/phase5_"+p+".py" for p in ("budget","collect","data","fit","scores")]
    files += ["diagnostics/value_transfer.py","docs/PHASE-5-LEARNING.md","docs/PHASE-5-PLAN.md",
              "src/battlemind/labels.py","src/battlemind/adapter.py","src/battlemind/competitive.py"]
    return {f:sha256(ROOT/f) for f in files}


def train():
    start = time.monotonic()
    ledger = authorized("learn-train")
    path = OUT/"learn"
    path.mkdir(exist_ok=False)
    torch.set_num_threads(1)
    torch.use_deterministic_algorithms(True)
    previous()
    source = sources()
    batches, assignment, evidence = dataset()
    write(path/"partitions.json",assignment)
    validation = {k for k,v in assignment.items() if v=="validation"}
    if not validation or len(validation) == len(assignment):
        raise ValueError("Empty split")
    base = {}
    for kind in ("value","reply"):
        batch = batches["fit",kind]
        if kind == "value":
            base[kind] = float(batch.w @ batch.y.double())
        else:
            n = len(batch.y)
            counts = np.bincount(batch.y.numpy(),weights=batch.w.numpy()*n,minlength=len(REPLIES))
            base[kind] = ((counts+1)/(counts.sum()+len(counts))).tolist()
    freeze = dict(schema=schema(),plan=ledger["plan"],settings=SETTINGS,source=source,frequency=base,
                  evidence=evidence,partitions=sha256(path/"partitions.json"),games=Counter(assignment.values()))
    write(path/"freeze.json",freeze)
    trace, predictions, restored = {}, {}, {}
    for name, outputs in TARGETS.items():
        kind = "value" if outputs == 1 else "reply"
        record, trace[name], predictions[name] = fit(name,batches["fit",kind],batches["validation",kind],
                                                    sha256(path/"freeze.json"))
        write(path/(name+".json"),record)
        restored[name] = restore(read(path/(name+".json")),name)
        if not np.array_equal(restored[name].predict(batches["validation",kind].x),predictions[name]):
            raise ValueError("JSON prediction mismatch")
        print(name,trace[name]["params"],"parameters, temperature",record["temperature"],flush=True)
    result = quality(batches,"validation",restored,base)
    write(path/"validation.json",result)
    if source != sources():
        raise ValueError("Learning source changed")
    write(path/"trace.json",dict(models=trace,seconds_before_hash=time.monotonic()-start))
    hashes = inventory(path)
    write(path/"hashes.json",hashes)
    if inventory(path) != hashes:
        raise ValueError("Forecast hash mismatch")
    lock = sha256(path/"hashes.json")
    if quality(batches,"validation",load_models(path,lock,TARGETS),base) != result:
        raise ValueError("Non-reproducible validation")
    print("Frozen",lock,"games",freeze["games"],flush=True)


if __name__ == "__main__":
    train()
