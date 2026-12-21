"""Recreate 8C scores and paired uncertainty using the de-identified schedule."""
from itertools import product
import json
from pathlib import Path

import numpy as np

from .live_results import results, POINTS

PUBLIC = Path(__file__).resolve().parents[1]/"docs/phase8cd"
ARMS = ("neural-tactical", "search-7d")
PACKS = ("dev1", "transfer")
FOES = ("tempo", "pivot", "finisher", "relay")


def report(rows):
    keys = [(r["agent"], r["pack"], r["opponent"], r["match"]) for r in rows]
    if (len(rows) != 384 or set(keys) != set(product(ARMS, PACKS, FOES, range(24)))
            or any(type(r["match"]) is not int or r["result"] not in (*POINTS, "truncated", "clause_mismatch")
                   for r in rows)):
        raise ValueError("Missing, repeated or invalid outcome")
    scores = dict(zip(keys, (r["result"] for r in rows)))
    w = np.random.default_rng(8301).multinomial(6, [1/6]*6, size=(10000, 2))
    draws = {}

    def contrast(name, packs, foes):
        by_arm = {a: results([scores[a, p, f, i] for p, f, i in product(packs, foes, range(24))]) for a in ARMS}
        delta = np.zeros((2, 6, 2))
        for p, f, i in product(packs, foes, range(24)):
            base, learned = (scores[a, p, f, i] for a in ARMS)
            if base in POINTS and learned in POINTS:
                delta[PACKS.index(p), i//4] += (POINTS[learned]-POINTS[base], 1)
        diff, n = delta.sum((0, 1))
        left, right = [by_arm[a]["bounds"] for a in ARMS]
        bounds = [right[0]-left[1], right[1]-left[0]]
        ci = None
        if np.count_nonzero(delta[:, :, 1]) == len(packs)*6:
            raw = np.einsum("ijk,jkl->il", w, delta)
            draws[name] = raw[:, 0]/raw[:, 1]
            ci = np.percentile(draws[name], [2.5, 97.5]).tolist()
        return dict(arms=by_arm, matched=int(n), delta=diff/n if n else None, interval=ci, bounds=bounds)

    groups = {p+"_"+k: contrast(p+"_"+k, [p], foes) for p in PACKS
              for k, foes in (("familiar", FOES[:2]), ("new", FOES[2:]))}
    shifts = {}
    for k, a, b in (("opponents", "dev1_new", "dev1_familiar"),
                    ("teams", "transfer_familiar", "dev1_familiar"),
                    ("both", "transfer_new", "dev1_familiar")):
        if a in draws and b in draws:
            shifts[k] = dict(change=groups[a]["delta"]-groups[b]["delta"],
                             interval=np.percentile(draws[a]-draws[b], [2.5, 97.5]).tolist())
    test = groups["transfer_new"]
    return dict(groups=groups, shifts=shifts, overall=contrast("all", PACKS, FOES),
                opponents={f: contrast(f, PACKS, [f]) for f in FOES},
                promising=bool(test["interval"] and test["delta"] >= .05 and test["interval"][0] > 0
                               and test["bounds"][0] > 0))


if __name__ == "__main__":
    print(json.dumps(report(json.loads((PUBLIC/"schedule.json").read_bytes())), indent=2, allow_nan=False))
