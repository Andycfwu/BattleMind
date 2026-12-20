"""Read-only, identical-observation evaluation after both final schedule shards close."""
from collections import Counter,defaultdict
import csv

import numpy as np
import torch

from battlemind.comparison_stats import SCORE
from battlemind.environment import sha256
from battlemind.planning.adaptive import load
from battlemind.planning.models import REPLIES,features
from battlemind.planning.search import load as base_models
from battlemind.planning.sequence import base_logits,tokens
from battlemind.schema import snapshot_from_dict
from .phase5_data import target,weights
from .phase5_scores import proper
from .phase6_data import cell,journal,tensor
from .phase6_results import FORECAST_FIELDS,MEASURES,MIX,forecast_report

SEARCH_MODELS = {"plan-tree":"original","plan-calibrated":"calibrated","plan-adaptive":"adaptive"}


def bins(confidence,target,w):
    """Equal width, weighted reliability. Empty bins have no invented rates."""
    if (confidence.shape!=w.shape or target.shape!=w.shape or not np.isfinite(target).all()
            or not np.logical_and(target>=0,target<=1).all()
            or not np.isfinite(confidence).all() or not (0<=confidence).all() or not (confidence<=1).all()
            or not np.isclose(w.sum(),1) or (w<=0).any()):
        raise ValueError("Invalid reliability inputs")
    k = np.minimum((confidence*10).astype(int),9)
    support = []
    ece = 0.
    for i in range(10):
        idx = k==i
        mass = float(w[idx].sum())
        if not mass:
            continue
        predicted = float(np.average(confidence[idx],weights=w[idx]))
        observed = float(np.average(target[idx],weights=w[idx]))
        ece += abs(predicted-observed)*mass
        support.append(dict(bin=i,n=int(idx.sum()),mass=mass,predicted=predicted,observed=observed))
    return dict(ece=ece,bins=support)


def grouped_delta(keys,w,delta,draws=2000,seed=6200):
    """Keep every observation of both players within the same four-game block."""
    ids = [(k.split(":")[0],int(k.split(":")[1])//4) for k,_ in keys]
    blocks = {key:i for i,key in enumerate(sorted(set(ids)))}
    if (not ids or delta.shape!=(len(keys),) or not np.isfinite(delta).all() or w.shape!=delta.shape
            or not np.isclose(w.sum(),1) or (w<=0).any() or draws<1):
        raise ValueError("Invalid paired observations")
    group = np.asarray([blocks[k] for k in ids])
    n = np.bincount(group,weights=w)
    d = np.bincount(group,weights=w*delta)
    rng = np.random.default_rng(seed)
    indices = rng.integers(len(n),size=(draws,len(n)))
    samples = d[indices].sum(1)/n[indices].sum(1)
    return dict(estimate=float(w@delta),blocks=len(n),draws=draws,seed=seed,
                interval_95=np.percentile(samples,[2.5,97.5]).tolist())


def export_errors(keys,y,measurements,path,games):
    """Release sums of within-game means only. No private labels, IDs or lookup paths."""
    if any(side!="a" for _,side in keys):
        raise ValueError("Wrong forecast population")
    schedule = {}
    for r in games:
        if r["opponent"] in ("pressure","counter"):
            run,match = r["key"].split(":")
            p = int(match)//4
            tag = (r["agent"],r["pack"],r["opponent"],r["cycle"],p)
            if schedule.setdefault((run,p),tag)!=tag:
                raise ValueError("Duplicate forecast schedule key")
    ids = {k:i for i,k in enumerate(sorted(schedule))}
    counts = Counter(k for k,_ in keys)
    index = np.array([ids[(k.split(":")[0],int(k.split(":")[1])//4)] for k,_ in keys])
    w = np.array([1/counts[k] for k,_ in keys])
    def sums(values):
        return np.bincount(index,weights=values,minlength=len(ids))
    totals = np.column_stack([sums(w*measurements[r][m]) for r in MIX for m in MEASURES])
    n,rows,switches = sums(w),sums(None),sums(y<2)
    with path.open("x",encoding="ascii",newline="") as f:
        writer = csv.writer(f,lineterminator="\n")
        writer.writerow(FORECAST_FIELDS)
        for key,i in ids.items():
            writer.writerow((*schedule[key],round(n[i]),rows[i],int(switches[i]),*totals[i].tolist()))


def verify_export(path,games,expected):
    with path.open(encoding="ascii",newline="") as f:
        data = forecast_report(f,games)
    if (data["games"]!=expected["games"] or data["rows"]!=expected["rows"] or data["switches"]!=
            sum(expected["classes"].get(k,0) for k in REPLIES[:2])):
        raise ValueError("Different eligible population")
    def same(a,b):
        if not np.allclose(a,b,atol=1e-11,rtol=0):
            raise ValueError("Different aggregate forecast estimates")
    for name,values in data["models"].items():
        for key,v in values.items():
            same(v,expected["models"][name][key])
    for pair,values in data["differences"].items():
        for key,metrics in values.items():
            for stat,v in metrics.items():
                same(v,expected["differences"][pair][key][stat])


def evaluate(keys,y,pred,*,details=False,release=None):
    if (not keys or y.shape!=(len(keys),) or not np.issubdtype(y.dtype,np.integer)
            or (y<0).any() or (y>=len(REPLIES)).any()):
        raise ValueError("Unverified or unknown targets cannot be scored")
    w = weights(keys)
    true_switch = (y<2).astype(float)
    metrics,measurements = {},{}
    for name,p in pred.items():
        p = p.astype(float)
        raw = proper(p,y)
        # Reduce tiny single-precision accumulation error only for the sum of two classes.
        switch = p[:,:2].sum(1).clip(0.,1.)
        binary = proper(switch,true_switch)
        correct = p.argmax(1)==y
        chosen = bins(p.max(1),correct,w)
        reliability = bins(switch,true_switch,w)
        item = dict(log_loss=float(w@raw[:,0]),brier=float(w@raw[:,1]),top1=float(w@correct),
                    ece=chosen["ece"],predicted_switch=float(w@switch),switch_ece=reliability["ece"],
                    switch_log_loss=float(w@binary[:,0]),switch_brier=float(w@binary[:,1]))
        if details:
            item.update(confidence=chosen["bins"],switch_bins=reliability["bins"])
        metrics[name] = item
        measurements[name] = {"log_loss":raw[:,0],"brier":raw[:,1],"switch_brier":binary[:,1]}
    delta = {}
    if details:
        for left,right in (("adaptive","original"),("adaptive","calibrated"),("adaptive","frequency"),
                           ("gru","state"),("gru","blank"),("gru","adaptive"),("calibrated","original")):
            delta[left+"-"+right] = {key:grouped_delta(keys,w,a-measurements[right][key])
                                     for key,a in measurements[left].items()}
    result = dict(rows=len(y),games=len({k for k,_ in keys}),classes=dict(Counter(REPLIES[v] for v in y)),
                  switch_prevalence=float(w@true_switch),models=metrics,differences=delta)
    if release is not None:
        export_errors(keys,y,measurements,*release)
        verify_export(*release,result)
    return result


def position(rows,base):
    y,w = rows.value.numpy(),weights(rows.keys)
    p = base.value.predict(rows.x).astype(float)
    raw = proper(p,y)
    return dict(rows=len(y),games=len({k for k,_ in rows.keys}),
                log_loss=float(w@raw[:,0]),brier=float(w@raw[:,1]),**bins(p,y,w))


@torch.inference_mode()
def predict(x_all,h_all,base,corrections):
    parts = defaultdict(list)
    signals = defaultdict(list)
    for x,h in zip(x_all.split(2048),h_all.split(2048),strict=True):
        pred,extra = corrections.predict(base_logits(base.reply,x),x,h,diagnostics=True)
        for name,v in pred.items():
            parts[name].append(v.numpy())
        for name,v in extra.items():
            signals[name].append(v.numpy())
    return ({k:np.concatenate(a) for k,a in parts.items()},{k:np.concatenate(a) for k,a in signals.items()})


def summarize(rows,release=None):
    torch.set_num_threads(1)
    base,_ = base_models()
    corrections,_ = load()
    value = position(rows,base)
    dataset = rows.subset(rows.y.numpy()>=0)
    pred,signal = predict(dataset.x,dataset.history,base,corrections)
    a = np.asarray([p=="a" for _,p in dataset.keys])
    reserved = a & np.isin(dataset.opponents,["pressure","counter"])
    domains = {"reserved":reserved,"familiar":a & ~reserved,"all-a":a,"both":np.ones_like(a)}
    results = {}
    def subset(mask,details=False,export=None):
        where = np.flatnonzero(mask)
        if not len(where):
            return None
        keys = [dataset.keys[i] for i in where]
        report = evaluate(keys,dataset.y.numpy()[mask],{k:p[mask] for k,p in pred.items()},
                          details=details,release=export)
        w = weights(keys)
        report["signals"] = {k:float(w@v[mask]) for k,v in signal.items()}
        return report

    for key,idx in domains.items():
        results[key] = subset(idx,True,release if key=="reserved" else None)
    breakdown = {}
    for group,attr in (("opponents",dataset.opponents),("agents",dataset.agents)):
        breakdown[group] = {str(k):subset(a & (attr==k)) for k in sorted(set(attr))}
    breakdown["generated_reserved"] = {str(k):subset(reserved & (dataset.agents==k))
                                        for k in sorted(set(dataset.agents))}
    breakdown["reserved_turns"] = {key:subset(reserved & cond) for key,cond in (
        ("1",dataset.turns==1),("2-10",(dataset.turns>=2)&(dataset.turns<=10)),
        ("11-25",(dataset.turns>10)&(dataset.turns<=25)),("26+",dataset.turns>25))}
    for key in ("disagreement","entropy"):
        a1,a2 = np.quantile(signal[key][reserved],[1/3,2/3])
        vals = signal[key]
        breakdown[key] = dict(cuts=[float(a1),float(a2)],low=subset(reserved & (vals<=a1)),
                 middle=subset(reserved & (vals>a1) & (vals<=a2)),high=subset(reserved & (vals>a2)))
    return dict(value=value,reply=results,breakdown=breakdown)


def searched(rows,labels,records,digest):
    """Postgame only. The raw pre-mask forecast is logged even when no reply label exists."""
    for uid,row in rows.items():
        if row["player"]!="a":
            continue
        key = f'{digest}:{row["match"]}'
        game = records[key]
        policy = row["policy_evaluation"]
        trace = policy["planning"]
        if trace["gate"] is not None:
            continue
        obs = snapshot_from_dict(row["observation"])
        x,history = features(obs),tokens(obs)
        if game["result"] in SCORE:
            own = labels[uid]
            other = own["observer_decision_id"]
            y,reason = target(own,labels.get(other),rows.get(other),obs)
        else:
            y,reason = None,"excluded_terminal"
        yield ((key,"a"),x,history,-1 if y is None else y,game["opponent"],
               reason,[trace["replies"][k] for k in REPLIES])


def root_error(predicted,recorded):
    """Single-request and matrix-batched float32 kernels may differ in low bits."""
    saved = np.asarray(recorded)
    if saved.shape!=predicted.shape or not saved.size:
        raise ValueError("Missing root forecasts")
    error = float(np.max(np.abs(predicted-saved)))
    if not np.isfinite(error) or error>1e-5:
        raise ValueError("Wrong frozen forecast in search")
    return error


def search_coverage(samples):
    """Score the subset that actually triggered search separately from the primary population."""
    torch.set_num_threads(1)
    base,_ = base_models()
    corrections,_ = load()
    result = {}
    for route,model in SEARCH_MODELS.items():
        keys,x,h,labels,opponents,why,logs = zip(*samples[route])
        pred,_ = predict(torch.tensor(np.asarray(x,dtype=np.float32)),torch.tensor(h),base,corrections)
        y = np.asarray(labels)
        def report(mask):
            idx = np.flatnonzero(mask)
            if not len(idx):
                return None
            return evaluate([keys[i] for i in idx],y[mask],{n:v[mask] for n,v in pred.items()})
        result[route] = dict(requests=len(keys),coverage=Counter(why),
            max_abs_error=root_error(pred[model],logs),all=report(y>=0),
            reserved=report((y>=0)&np.isin(opponents,["counter","pressure"])))
    return result


def quality(games,folders,manifest,release):
    records = {r["key"]:r for r in games}
    seen,counts,items = set(),Counter(),[]
    samples = defaultdict(list)
    for name,where in folders.items():
        path = where/name
        digest = sha256(path/"run.json")
        if digest!=manifest[name+"/run.json"]:
            raise ValueError("Changed final membership")
        for row in cell(path,digest,records,counts):
            seen.add(row[0][0])
            items.append(row)
        route = records[digest+":0"]["agent"]
        if route in SEARCH_MODELS:
            samples[route].extend(searched(journal(path/"decisions.jsonl"),
                journal(path/"privileged/labels.jsonl"),records,digest))
    if seen!={k for k,g in records.items() if g["result"] in SCORE}:
        raise ValueError("Missing supervised position coverage")
    print("Held-out labels",counts,flush=True)
    batch = tensor(items)
    del items
    result = summarize(batch,(release,games))
    return dict(counts=counts,search=search_coverage(samples),**result)
