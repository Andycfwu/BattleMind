"""NumPy-only, paired game-weighted estimates for the public Phase 8E blocks."""
from itertools import product
import json
from pathlib import Path

import numpy as np

from .live_results import POINTS, results

PUBLIC = Path(__file__).resolve().parents[1]/"docs/phase8e"
BASE, NEW = "search-7d", "search-8e"
PACKS = ("dev2", "transfer")
FOES = ("tempo", "pivot", "finisher", "relay")
METHODS = ("original", "scalar", "capacity")


def average(rows):
    """rows are predictions and targets for one slice. Each game's weights sum to 1."""
    unique, inv, counts = np.unique(rows["game"], return_inverse=True, return_counts=True)
    if not len(unique):
        return dict(games=0, positions=0)
    weight = 1./counts[inv]
    y = rows["score"]
    out = dict(games=len(unique), positions=len(y), score=float(np.average(y, weights=weight)))
    for k in METHODS:
        p = np.clip(rows[k], 1e-7, 1-1e-7)
        if not np.isfinite(p).all() or np.any(rows[k] != np.clip(rows[k], 0., 1.)):
            raise ValueError("Invalid forecast")
        loss = -y*np.log(p)-(1-y)*np.log1p(-p)
        bins = []
        for i in range(5):
            m = (p*5).astype(int)==i
            if m.any():
                bins.append(dict(bin=i, positions=int(m.sum()), games=len(set(inv[m])),
                                 predicted=float(np.average(p[m], weights=weight[m])),
                                 score=float(np.average(y[m], weights=weight[m]))))
        out[k] = dict(mean=float(np.average(p, weights=weight)), bias=float(np.average(p-y, weights=weight)),
                      log_loss=float(np.average(loss, weights=weight)),
                      brier=float(np.average((p-y)**2, weights=weight)), bins=bins)
    return out


def advance(metrics):
    late, overall = metrics["late"], metrics["all"]
    return (late["games"] >= 100
            and late["capacity"]["log_loss"] <= late["original"]["log_loss"]-.001
            and late["capacity"]["log_loss"] < late["scalar"]["log_loss"]
            and late["capacity"]["brier"] <= late["original"]["brier"]
            and overall["capacity"]["log_loss"] <= overall["original"]["log_loss"])


def resample():
    return np.random.default_rng(8501).multinomial(6, [1/6]*6, size=(10000, 2))


def interval(blocks, weights):
    total, count = blocks.sum(axis=(0,1))
    draws = np.einsum("ijk,jkl->il", weights, blocks)
    limits = None
    if (blocks[:,:,1] > 0).all():
        limits = np.percentile(draws[:,0]/draws[:,1], [2.5,97.5]).tolist()
    return dict(delta=float(total/count) if count else None, interval=limits, n=int(count))


def portable(data):
    rows = data["schedule"]
    arms = [BASE,NEW] if data["advanced"] else [BASE]
    slots = {(r["arm"],r["pack"],r["foe"],r["i"]):r["result"] for r in rows}
    if (set(slots) != set(product(arms, PACKS, FOES, range(24))) or len(slots) != len(rows)
            or any(v not in (*POINTS, "clause_mismatch", "truncated") for v in slots.values())):
        raise ValueError("Broken schedule")
    w = resample()
    findings = {}
    for name, records in data["blocks"].items():
        comparisons = {}
        if len(records)!=12 or [(b["pack"],b["pair"]) for b in records] != list(product(PACKS,range(6))):
            raise ValueError("Broken block layout")
        for metric, comparator in product(("log_loss", "brier", "bias"), METHODS[:2]):
            m = np.array([[(b["capacity"][metric]-b[comparator][metric])*b["games"] if b["games"] else 0,
                           b["games"]] for b in records]).reshape(2,6,2)
            comparisons[metric+"_vs_"+comparator] = interval(m,w)
        findings[name] = comparisons
    scores = {a: results([v for k,v in slots.items() if k[0]==a]) for a in arms}
    report = dict(forecasts=findings, scores=scores)
    if NEW in arms:
        blocks = np.zeros((2,6,2))
        for j,p in enumerate(PACKS):
            for f,i in product(FOES,range(24)):
                a,b = (slots[arm,p,f,i] for arm in arms)
                if a in POINTS and b in POINTS:
                    blocks[j,i//4] += (POINTS[b]-POINTS[a],1)
        comparison = interval(blocks,w)
        a,b = (scores[k]["bounds"] for k in arms)
        comparison["bounds"] = [b[0]-a[1], b[1]-a[0]]
        report["battle"] = comparison
    return report


if __name__ == "__main__":
    print(json.dumps(portable(json.loads((PUBLIC/"blocks.json").read_bytes())), indent=2, allow_nan=False))
