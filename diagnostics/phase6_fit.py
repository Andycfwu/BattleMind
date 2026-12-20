"""A single CPU fit of the Phase 6 reply corrections. No RL or value updates."""
from collections import Counter
import copy
from itertools import product

import numpy as np
import torch
from torch.nn import functional as F

from battlemind.comparison import inventory,write
from battlemind.environment import ROOT,sha256
from battlemind.planning.search import load as base_models
from battlemind.planning.sequence import (Correction,REPLIES,adjust,base_logits,load,restore,schema)
from .phase6_budget import OUT,SPEC,authorized,read
from .phase6_data import dataset

CFG = SPEC["learning"]


def sources():
    files = ["diagnostics/phase6_"+f+".py" for f in ("budget","collect","data","fit")]
    files += ["diagnostics/phase5_data.py","src/battlemind/adapter.py","src/battlemind/labels.py",
              "src/battlemind/planning/search.py","src/battlemind/planning/sequence.py",
              "requirements-value.lock","docs/PHASE-6-PLAN.md"]
    return {f:sha256(ROOT/f) for f in files}


def loss(pred,y,w):
    score = float(w @ F.cross_entropy(pred,y,reduction="none").double())
    if not np.isfinite(score):
        raise ValueError("Nonfinite validation or calibration loss")
    return score


def train_one(history,seed,fit,validation):
    torch.manual_seed(seed)
    model = Correction(history)
    optimizer = torch.optim.AdamW(model.parameters(),lr=CFG["learning_rate"],weight_decay=CFG["weight_decay"])
    rows,z = fit
    valid,v = validation
    n = len(rows.keys)
    w = (n*rows.weight()).float()
    vw = valid.weight()
    generator = torch.Generator().manual_seed(seed)
    best,trace = float("inf"),[]
    for epoch in range(1,CFG["epochs"]+1):
        total,peak,clipped = 0.,0.,0
        for i in torch.randperm(n,generator=generator).split(CFG["batch"]):
            optimizer.zero_grad(set_to_none=True)
            pred = z[i]+model(rows.x[i],rows.history[i])
            objective = (F.cross_entropy(pred,rows.y[i],reduction="none")*w[i]).mean()
            if not torch.isfinite(objective):
                raise ValueError("Nonfinite training loss")
            objective.backward()
            norm = float(torch.nn.utils.clip_grad_norm_(model.parameters(),1.,error_if_nonfinite=True))
            clipped += norm>1.
            peak = max(peak,norm)
            optimizer.step()
            total += objective.item()*len(i)/n
        with torch.no_grad():
            score = loss(v+model(valid.x,valid.history),valid.y,vw)
            if score < best:
                best,state,selected = score,copy.deepcopy(model.state_dict()),epoch
        trace.append(dict(epoch=epoch,fit=total,validation=score,clipped=clipped,peak_gradient=peak))
    model.load_state_dict(state)
    return model.eval().requires_grad_(False),dict(seed=seed,selected=selected,history=trace)


def calibrate(logits,y,w):
    candidates = []
    for t,b in product(CFG["temperatures"],CFG["switch_bias"]):
        score = loss(adjust(logits,(t,b)),y,w)
        candidates.append((score,abs(t-1),abs(b),t,b))
    _,_,_,t,b = min(candidates)
    return [t,b],[dict(loss=s,temperature=t,switch_bias=b) for s,_,_,t,b in candidates]


def train():
    ledger = authorized("learn-train")
    folder = OUT/"learn"
    folder.mkdir(exist_ok=False)
    torch.set_num_threads(1)
    torch.use_deterministic_algorithms(True)
    source = sources()
    base,meta = base_models()
    data,assignment,inputs = dataset()
    parts = {}
    for name in ("fit","validation","calibration"):
        group = data[name].subset(data[name].y.numpy()>=0)
        parts[name] = group,base_logits(base.reply,group.x)
    full = parts["fit"][0]
    mass = np.bincount(full.y.numpy(),weights=full.weight().numpy()*len(full.keys),minlength=len(REPLIES))
    freq = ((mass+1)/(mass.sum()+len(REPLIES))).tolist()
    write(folder/"partitions.json",assignment)
    freeze = dict(schema=schema(),plan=ledger["frozen"],settings=CFG,source=source,base=meta,
                  inputs=inputs,partitions=sha256(folder/"partitions.json"),games=Counter(assignment.values()),
                  rows={p:len(r.keys) for p,(r,_) in parts.items()})
    write(folder/"freeze.json",freeze)
    digest = sha256(folder/"freeze.json")
    models,scales,traces,states = {},{},{},{}
    cal,z = parts["calibration"]
    w = cal.weight()
    for name in ("base","state","gru"):
        logits = z
        stats = {}
        if name!="base":
            nets,history = zip(*(train_one(name=="gru",seed,parts["fit"],parts["validation"])
                                 for seed in CFG["seeds"]))
            models[name] = nets
            states[name] = [{k:v.tolist() for k,v in net.state_dict().items()} for net in nets]
            logits = torch.stack([z+net(cal.x,cal.history) for net in nets]).mean(0)
            stats.update(history=history,parameters=sum(t.numel() for net in nets for t in net.parameters()))
        scales[name],stats["grid"] = calibrate(logits,cal.y,w)
        traces[name] = stats
        print("Selected",name,scales[name],stats.get("parameters",0),"parameters")
    record = dict(schema=schema(),freeze=digest,seeds=CFG["seeds"],weights=states,scales=scales,frequency=freq)
    restored = restore(record,digest)
    for name,nets in models.items():
        for net,copy_net in zip(nets,getattr(restored,name),strict=True):
            if not torch.equal(net(cal.x,cal.history),copy_net(cal.x,cal.history)):
                raise ValueError("Invalid state round trip")
    write(folder/"responses.json",record)
    write(folder/"training.json",traces)
    before = restored.predict(z,cal.x,cal.history,diagnostics=True)[0]
    write(folder/"calibration.json",{k:float(-(w @ q[torch.arange(len(z)),cal.y].double().log()))
                                      for k,q in before.items()})
    if sources()!=source:
        raise ValueError("Training source drift")
    write(folder/"hashes.json",inventory(folder))
    digest = sha256(folder/"hashes.json")
    after = load(digest).predict(z,cal.x,cal.history,diagnostics=True)[0]
    if set(before)!=set(after) or not all(torch.equal(q,after[name]) for name,q in before.items()):
        raise ValueError("Disk checkpoint round trip failed")
    print("Verified",digest,freeze["rows"])


if __name__=="__main__":
    train()
