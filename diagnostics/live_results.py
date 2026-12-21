"""Portable Phase 8B matched-schedule analysis. No models or engine needed."""
from collections import Counter
from itertools import product
import json
from pathlib import Path

import numpy as np

ARMS = ("neural-tactical", "search-half", "search-7d")
PACKS = ("dev1", "dev2")
FOES = ("tempo", "pivot")
POINTS = {"a": 1., "b": 0., "draw": .5}
PUBLIC = Path(__file__).resolve().parents[1]/"docs/phase8"


def index(rows):
    table = {}
    for r in rows:
        key = r["agent"], r["pack"], r["opponent"], r["match"]
        if (key in table or type(r["match"]) is not int or
                r["result"] not in (*POINTS, "truncated", "clause_mismatch")):
            raise ValueError("Duplicate slot or invalid outcome")
        table[key] = r["result"]
    if table.keys() != set(product(ARMS, PACKS, FOES, range(24))):
        raise ValueError("Missing or unexpected schedule slots")
    return table


def results(values):
    counts = Counter(values)
    n = sum(counts[k] for k in POINTS)
    total = counts["a"] + counts["draw"]/2
    return dict(requested=len(values), scored=n, wins=counts["a"], losses=counts["b"], draws=counts["draw"],
                caps=counts["truncated"], quarantined=counts["clause_mismatch"],
                score=total/n if n else None, win_rate=counts["a"]/n if n else None,
                bounds=[total/len(values), (total+len(values)-n)/len(values)])


def compare(data, a, b):
    # Each pack has six unordered pair clusters. Keep all four slots and both opponents together.
    delta = np.zeros((2, 6, 2))
    for j, pack in enumerate(PACKS):
        for foe, i in product(FOES, range(24)):
            x, y = (data[(arm, pack, foe, i)] for arm in (a, b))
            if x in POINTS and y in POINTS:
                delta[j, i//4] += (POINTS[x]-POINTS[y], 1)
    points, n = delta.sum((0, 1))
    out = dict(matched=int(n), difference=points/n if n else None, interval=None)
    if (delta[:, :, 1] == 0).any():
        return out
    draws = np.random.default_rng(8101).integers(0, 6, size=(10000, 2, 6))
    sums = delta[np.arange(2)[:, None], draws].sum((1, 2))
    out["interval"] = np.percentile(sums[:, 0]/sums[:, 1], [2.5, 97.5]).tolist()
    return out


def report(rows):
    data = index(rows)
    overall, slices, comparisons = {}, {}, {}
    for arm in ARMS:
        overall[arm] = results([v for k, v in data.items() if k[0] == arm])
        slices[arm] = {t: results([v for k, v in data.items() if k[0] == arm and t in k[1:3]])
                       for t in (*PACKS, *FOES)}
    for a, b in ((ARMS[2], ARMS[1]), (ARMS[2], ARMS[0]), (ARMS[1], ARMS[0])):
        pair = compare(data, a, b)
        lo, hi = overall[a]["bounds"], overall[b]["bounds"]
        pair["missing_bounds"] = [lo[0]-hi[1], lo[1]-hi[0]]
        pair["clears"] = bool(pair["interval"] and pair["interval"][0] > 0
                              and pair["difference"] >= .05 and pair["missing_bounds"][0] > 0)
        comparisons[f"{a} minus {b}"] = pair
    return dict(overall=overall, breakdown=slices, contrasts=comparisons)


if __name__ == "__main__":
    print(json.dumps(report(json.loads((PUBLIC/"schedule.json").read_bytes())), indent=2, allow_nan=False))
