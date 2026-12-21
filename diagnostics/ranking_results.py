"""Portable Phase 7E results. Only NumPy and the block totals are needed."""
from collections import Counter, defaultdict
from itertools import combinations
import json
from pathlib import Path

import numpy as np

from .phase7_results import ORDER, row_weights

PUBLIC = Path(__file__).resolve().parents[1]/"docs/phase7e"
ARMS = ("sampled", "half", "qvalue", "ranking")
METRICS = ("regret", "agreement", "pair_accuracy")


def metrics(scores, reference, actions):
    selected = max(scores, key=scores.get)
    concordance = []
    for a, b in combinations(actions, 2):
        sign = (scores[a]-scores[b])*(reference["scores"][a]-reference["scores"][b])
        concordance.append(.5 if sign == 0 else float(sign > 0))
    return dict(regret=max(reference["scores"].values())-reference["scores"][selected],
                agreement=selected == reference["choice"], pair_accuracy=sum(concordance)/len(concordance))


def aggregate(rows):
    groups = defaultdict(lambda: defaultdict(list))
    for row in rows:
        if "metrics" in row:
            groups[tuple(row["block"])][row["game"]].append(
                [[row["metrics"][a][m] for m in METRICS] for a in ARMS])
    if groups.keys() - set(ORDER):
        raise ValueError("Unexpected evaluation block")
    out = []
    for key in ORDER:
        games = groups[key]
        sums = np.zeros((len(ARMS), len(METRICS)))
        for positions in games.values():
            sums += np.mean(positions, axis=0)
        out.append(dict(block=key, games=len(games), positions=sum(map(len, games.values())), sums=sums.tolist()))
    return out


def report(data):
    if [tuple(r["block"]) for r in data] != ORDER:
        raise ValueError("Wrong block membership")
    n = np.array([r["games"] for r in data])
    p = np.array([r["positions"] for r in data])
    x = np.array([r["sums"] for r in data], dtype=float)
    if (n.dtype.kind != "i" or p.dtype.kind != "i" or not n.sum() or np.any((n < 0) | (n > 4))
            or np.any((p < n) | (p > 4*n)) or x.shape != (len(ORDER), len(ARMS), len(METRICS))
            or not np.isfinite(x).all() or np.any(x[n == 0]) or (x < 0).any()
            or (x[:, :, 1:] > n[:, None, None]).any()):
        raise ValueError("Invalid block totals")
    means = x.sum(0)/n.sum()
    result = dict(positions=int(p.sum()), games=int(n.sum()), blocks=int((n > 0).sum()))
    result["means"] = {k: dict(zip(METRICS, a.tolist(), strict=True)) for k, a in zip(ARMS, means, strict=True)}
    result["differences"] = {k: dict(zip(METRICS, (means[-1]-means[i]).tolist(), strict=True))
                             for i, k in enumerate(ARMS[:-1])}
    for sync, key in ((False, "paired95"), (True, "synchronized95")):
        weights = row_weights(np.random.default_rng(7314), 5000, sync)
        mass = weights @ n
        if np.any(mass <= 0):
            raise ValueError("Empty bootstrap")
        result[key] = {}
        for i, arm in enumerate(ARMS[:-1]):
            draws = (weights @ (x[:, -1]-x[:, i]))/mass[:, None]
            limits = np.percentile(draws, [2.5, 97.5], axis=0).T
            result[key][arm] = dict(zip(METRICS, limits.tolist(), strict=True))
    return result


def summarize(rows):
    roots = [r for r in rows if "metrics" in r]
    if not roots or any(len(set(r["nodes"].values())) != 1 for r in rows):
        raise ValueError("Missing comparisons or unequal compute")
    changed = {}
    for arm in ARMS[:-1]:
        altered = [r for r in roots if r["choices"][arm] != r["choices"]["ranking"]]
        favored = Counter(next((k for k in (arm, "ranking") if r["metrics"][k]["agreement"]), "neither")
                          for r in altered)
        changed[arm] = dict(changes=len(altered), favored=favored)

    def latency(sample):
        return {arm: np.percentile([r["ms"][arm] for r in sample], [50, 95, 99]).tolist() for arm in ARMS}

    return dict(requests=len(rows), games=len({r["game"] for r in rows}), changed=changed,
                routes=Counter(r["budget"] for r in rows), repeats=4*((len(rows)+30)//31),
                reference_half_agree=sum(r["reference"]["stable"] for r in roots),
                nodes={k: sum(r["nodes"][k] for r in rows) for k in ARMS},
                repeat_nodes=sum(r["repeat_nodes"] for r in rows),
                reference_nodes=sum(r["reference"]["nodes"] for r in roots),
                all_ms=latency(rows), one_turn_ms=latency(roots),
                matches={k: sum(r["metrics"][k]["agreement"] for r in roots) for k in ARMS})


def checks(summary, comparison):
    return dict(regret={k: comparison["paired95"][k]["regret"][1] < 0 for k in ARMS[:-1]},
                agreement=all(v["agreement"] >= 0 for v in comparison["differences"].values()),
                support=comparison["blocks"] >= 75 and comparison["games"] >= 200,
                transitions=len(set(summary["nodes"].values())) == 1,
                latency=summary["one_turn_ms"]["ranking"][1] <= 1.2*summary["one_turn_ms"]["sampled"][1],
                integrity=summary["verified"])


if __name__ == "__main__":
    results = json.loads((PUBLIC/"blocks.json").read_bytes())
    main = report(results["all"])
    summary = json.loads((PUBLIC/"summary.json").read_bytes())
    print(json.dumps(dict(overall=main, close=report(results["close"]), checks=checks(summary, main)),
                     allow_nan=False, indent=2))
