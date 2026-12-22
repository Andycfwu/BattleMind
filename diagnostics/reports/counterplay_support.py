"""Describe which action differences appeared in the pilot. Never fit to these rows."""
from collections import Counter, defaultdict
import json

import numpy as np

from ..counterplay.budget import digest, read
from ..counterplay.contracts import NAMES
from .counterplay_cost import PANEL, checked


def support(rows):
    hits = [r for r in rows if r["trial"] is not None]
    t = [r["trial"] for r in hits]
    x = np.asarray([p["x"] for p in t],float)
    if (x.shape!=(len(hits),len(NAMES)) or not np.isfinite(x).all()
            or any(r["split"]!="pilot" or r["exclusion"] for r in rows)):
        raise ValueError("Expected verified single-decision pilot evidence")
    seen = defaultdict(set)
    by_type = Counter()
    for r in hits:
        p = r["trial"]
        seen[r["content"]].add(p["z"])
        by_type[p["keep"].split(":")[0]+" to "+p["alternative"].split(":")[0]]+=1
    support = dict(zip(NAMES,np.count_nonzero(x,axis=0).tolist(),strict=True))
    equal = [(a,b) for i,a in enumerate(NAMES) for j,b in enumerate(NAMES[:i])
             if support[a] and np.array_equal(x[:,i],x[:,j])]
    return dict(hits=len(hits), distinct=len(seen), both=sum(len(v)==2 for v in seen.values()),
                distinct_pairs=len({(p["keep"],p["alternative"]) for p in t}),
                types=by_type, turn_quartiles=np.percentile([r["turn"] for r in hits],[25,50,75]).tolist(),
                by_turn_10=sum(r["turn"]<=10 for r in hits),
                strongest=sum(p["correction"]>=.1 for p in t),
                centered_rank=int(np.linalg.matrix_rank(x-x.mean(0))), nonzero=support,
                identical_nonzero=equal)


def inspect():
    checked()
    if digest(PANEL/"games.json")!=read(PANEL/"hashes.json")["games.json"]:
        raise ValueError("Changed games")
    return support(read(PANEL/"games.json"))


if __name__=="__main__":
    print(json.dumps(inspect(),indent=2,allow_nan=False))
