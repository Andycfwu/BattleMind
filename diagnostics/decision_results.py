"""Reproduce the Phase 7F gate using portable block statistics and NumPy."""
from itertools import product
import json
from pathlib import Path

import numpy as np

from .ranking_results import ARMS, METRICS

PUBLIC = Path(__file__).resolve().parents[1]/"docs/phase7f"
AXES = dict(pack=("original", "qualification"), pair=range(6), cycle=range(5),
            generator=("neural-3b", "neural-belief"), opponent=("gen1-heuristic", "learned-score"))
ORDER = list(product(*AXES.values()))


def aggregate(rows):
    blocks = {k: [0, np.zeros((4, 3)), 0, np.zeros((4, 3))] for k in ORDER}
    seen, used, slots = set(), set(), {}
    for r in rows:
        key = tuple(r[k] for k in AXES)
        slot = (*key, r["slot"])
        if (key not in blocks or r["slot"] not in range(4) or slots.setdefault(slot, r["game"]) != r["game"]
                or r["content"] in used or not (r["main"] or r["close"])):
            raise ValueError("Invalid or duplicate observation")
        used.add(r["content"])
        for i, cohort in ((0, "main"), (2, "close")):
            if r[cohort]:
                tag = r["game"], cohort
                if tag in seen:
                    raise ValueError("Repeated game in cohort")
                seen.add(tag)
                blocks[key][i] += 1
                blocks[key][i+1] += [[r["metrics"][a][m] for m in METRICS] for a in ARMS]
    return [[list(k), n, x.tolist(), nc, xc.tolist()] for k, (n, x, nc, xc) in blocks.items()]


def means(n, x):
    if not n.sum():
        return dict(games=0)
    return dict(games=int(n.sum()), means={a: dict(zip(METRICS, row.tolist(), strict=True))
                for a, row in zip(ARMS, x.sum(0)/n.sum(), strict=True)})


def report(blocks, index):
    if [tuple(row[0]) for row in blocks] != ORDER:
        raise ValueError("Missing or reordered blocks")
    n = np.array([r[index] for r in blocks])
    x = np.array([r[index+1] for r in blocks], float)
    if (n.dtype.kind != "i" or np.any((n < 0) | (n > 4)) or not n.sum()
            or x.shape != (240, 4, 3) or not np.isfinite(x).all() or (x < 0).any()
            or (x[n == 0] != 0).any() or (x[:, :, 1:] > n[:, None, None]).any()):
        raise ValueError("Invalid block totals")
    result = means(n, x)
    result["pairs"] = int(np.count_nonzero(n.reshape(12, -1).sum(1)))
    result["differences"] = {a: {m: result["means"]["ranking"][m]-result["means"][a][m]
                                for m in METRICS} for a in ARMS[:-1]}
    for axis in ("pack", "generator", "opponent"):
        labels = np.array([key[list(AXES).index(axis)] for key in ORDER])
        result[axis] = {k: means(n[labels == k], x[labels == k]) for k in AXES[axis]}

    for level, size in (("pair95", 6), ("cycle95", 30)):
        # Each sampled cluster gets one multiplicity across all its arms, games and schedules.
        rng = np.random.default_rng(7611)
        weights = rng.multinomial(size, np.full(size, 1/size), (5000, 2)).reshape(5000, -1)
        mass = weights @ n.reshape(2*size, -1).sum(1)
        if np.any(mass <= 0):
            raise ValueError("Insufficient cluster support")
        intervals = {}
        for i, arm in enumerate(ARMS[:-1]):
            delta = (x[:, -1]-x[:, i]).reshape(2*size, -1, 3).sum(1)
            samples = (weights @ delta)/mass[:, None]
            limits = np.percentile(samples, [2.5, 97.5], axis=0).T
            intervals[arm] = dict(zip(METRICS, limits.tolist(), strict=True))
        result[level] = intervals
    return result


def checks(main, close, summary):
    return dict(support=main["games"] >= 600 and close["games"] >= 120 and main["pairs"] == close["pairs"] == 12,
                integrity=summary["verified"],
                equal_nodes=set(summary["nodes"]) == set(ARMS) and len(set(summary["nodes"].values())) == 1,
                latency=summary["all_ms"]["ranking"][1] <= 1.2*summary["all_ms"]["sampled"][1],
                agreement=all(d["agreement"] >= 0 for d in main["differences"].values()),
                close_regret=all(d["regret"] <= 0 for d in close["differences"].values()),
                **{"beats_"+arm: main["pair95"][arm]["regret"][1] < 0 for arm in ARMS[:-1]})


def analyze(blocks, summary):
    main, close = report(blocks, 1), report(blocks, 3)
    status = checks(main, close, summary)
    warnings = [f"{name}/{arm}" for name, cohort in (("main", main), ("close", close))
                for arm in ARMS[:-1] if cohort["pair95"][arm]["regret"][0] > 0]
    return dict(main=main, close=close, checks=status, regressions=warnings, advance=all(status.values()))


if __name__ == "__main__":
    inputs = json.loads((PUBLIC/"blocks.json").read_bytes())
    stats = json.loads((PUBLIC/"summary.json").read_bytes())
    print(json.dumps(analyze(inputs, stats), indent=2, allow_nan=False))
