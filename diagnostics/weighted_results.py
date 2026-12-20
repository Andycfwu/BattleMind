"""Reproduce Phase 7C paired comparisons using NumPy and aggregate blocks only."""
from collections import defaultdict
import json
from pathlib import Path

import numpy as np

from .phase7_results import ORDER, row_weights

ARMS = ("sampled", "weighted")
METRICS = ("mse", "bias", "agreement", "regret")
RELEASE = Path(__file__).resolve().parents[1] / "docs/phase7c/blocks.json"


def blocks(rows):
    """Average positions within games, then keep sums within four-game blocks."""
    groups = defaultdict(lambda: defaultdict(list))
    for r in rows:
        if "metrics" in r:
            groups[tuple(r["block"])][r["game"]].append(
                [[r["metrics"][a][m] for m in METRICS] for a in ARMS])
    if groups.keys() - set(ORDER):
        raise ValueError("Unknown pair")
    out = []
    for key in ORDER:
        games = groups[key]
        total = np.zeros((2, len(METRICS)))
        for rows_in_game in games.values():
            total += np.mean(rows_in_game, axis=0)
        out.append(dict(block=key, games=len(games), positions=sum(map(len, games.values())),
                        sums=total.tolist()))
    return out


def report(data):
    if [tuple(d["block"]) for d in data] != ORDER:
        raise ValueError("Unexpected block ordering")
    n = np.array([d["games"] for d in data])
    p = np.array([d["positions"] for d in data])
    x = np.array([d["sums"] for d in data], dtype=float)
    if (n.dtype.kind != "i" or p.dtype.kind != "i" or not n.sum() or np.any((n < 0) | (n > 4))
            or np.any((p < n) | (p > 4*n)) or x.shape != (len(ORDER), 2, len(METRICS))
            or not np.isfinite(x).all() or np.any(x[n == 0]) or (x[:, :, (0, 2, 3)] < 0).any()
            or (x[:, :, 2] > n[:, None]).any()):
        raise ValueError("Invalid weighted block")
    means = x.sum(0)/n.sum()
    result = dict(positions=int(p.sum()), games=int(n.sum()), blocks=int((n > 0).sum()))
    for i, arm in enumerate(ARMS):
        result[arm] = dict(zip(METRICS, means[i].tolist(), strict=True))
    result["difference"] = dict(zip(METRICS, (means[1]-means[0]).tolist(), strict=True))
    for sync, key in ((False, "paired95"), (True, "synchronized95")):
        weights = row_weights(np.random.default_rng(7314), 5000, sync)
        mass = weights @ n
        if np.any(mass <= 0):
            raise ValueError("No represented games")
        draws = (weights @ (x[:, 1]-x[:, 0])) / mass[:, None]
        limits = np.percentile(draws, [2.5, 97.5], axis=0).T
        result[key] = dict(zip(METRICS, limits.tolist(), strict=True))
    return result


if __name__ == "__main__":
    print(json.dumps(report(json.loads(RELEASE.read_bytes())), indent=2, allow_nan=False))
