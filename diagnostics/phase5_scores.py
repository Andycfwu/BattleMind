"""Proper scores with equal game weight and paired whole-schedule-block uncertainty."""
from collections import Counter

import numpy as np

from battlemind.planning.models import REPLIES


def bins(confidence, correct, w):
    result = []
    n = np.minimum(np.floor(confidence*5).astype(int),4)
    for i in range(5):
        ids = n == i
        if ids.any():
            result.append(dict(bin=i, n=int(ids.sum()), mass=float(w[ids].sum()),
                forecast=float(np.average(confidence[ids],weights=w[ids])),
                observed=float(np.average(correct[ids],weights=w[ids]))))
    return result


def proper(prob, y):
    if (not np.isfinite(prob).all() or prob.shape[0] != len(y) or not np.all((0<=prob)&(prob<=1))):
        raise ValueError("Malformed forecasts")
    if prob.ndim == 1:
        p = np.clip(prob.astype(float),1e-7,1-1e-7)
        return np.c_[-y*np.log(p)-(1-y)*np.log1p(-p), (p-y)**2]
    if prob.shape[1] != len(REPLIES) or not np.allclose(prob.sum(1),1):
        raise ValueError("Malformed reply distributions")
    return np.c_[-np.log(np.maximum(1e-7,prob[np.arange(len(y)),y].astype(float))),
                 ((prob-np.eye(len(REPLIES))[y])**2).sum(1)]


def summarize(batch, predictions, primary):
    y, w = batch.y.numpy(), batch.w.numpy()
    block_ids = batch.blocks()
    blocks = {k:i for i,k in enumerate(sorted(set(block_ids)))}
    indices = np.array([blocks[k] for k in block_ids])
    counts = np.bincount(indices,weights=w)
    rng = np.random.default_rng(5200)
    draws = rng.integers(len(counts),size=(2000,len(counts)))
    den = counts[draws].sum(1)
    losses = {k:proper(p,y) for k,p in predictions.items()}
    results = {}
    for name,q in predictions.items():
        avg = np.average(losses[name],axis=0,weights=w)
        report = dict(log_loss=float(avg[0]),brier=float(avg[1]))
        if q.ndim > 1:
            best = q.argmax(1)
            correct = best == y
            switch = np.asarray(y < 2,dtype=float)
            switch_mass = np.minimum(1.,q[:,:2].sum(1))
            report.update(top1=float(w @ correct),bins=bins(q.max(1),correct,w),
                          switch_prevalence=float(w @ switch),
                          switch_brier=float(w @ (switch_mass-switch)**2),
                          switch_bins=bins(switch_mass,switch,w))
        else:
            report["bins"] = bins(q,y,w)
        if name != primary:
            for j,key in enumerate(("log_loss","brier")):
                diff = losses[primary][:,j] - losses[name][:,j]
                num = np.bincount(indices,weights=w*diff)
                report[primary+"_minus_this_"+key] = dict(delta=float(w @ diff),
                    interval_95=np.percentile(num[draws].sum(1)/den,[2.5,97.5]).tolist())
        results[name] = report
    return dict(rows=len(y),games=len({k for k,s in batch.keys}),blocks=len(blocks),
                classes=Counter(str(v) for v in y.tolist()),models=results)
