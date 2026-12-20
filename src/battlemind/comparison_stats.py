"""Descriptive uncertainty for a fixed panel. Turns are never competitive replicates."""
from collections import Counter, defaultdict
from itertools import combinations
from statistics import mean

import numpy as np

from .reporting import wilson_interval

SCORE = {"a": 1., "b": 0., "draw": .5}


def summarize(games: list[dict]) -> dict:
    n = len(games)
    available = [r for r in games if r["result"] in SCORE]
    m = len(available)
    winners = Counter(r["result"] for r in games)
    points = winners["a"] + .5 * winners["draw"]
    stats, by_result = Counter(), defaultdict(Counter)
    for game in games:
        stats.update(game["counts"])
        by_result[game["result"]].update(game["counts"])
    lat = [t / 1e6 for game in games for t in game["ns"]]
    return dict(requested=n, completed=m, incomplete=n-m,
                wins=winners["a"], losses=winners["b"], draws=winners["draw"],
                win_rate=winners["a"]/m if m else None,
                wilson_95=wilson_interval(winners["a"], m), score=points/m if m else None,
                bounds=[points/n, (points+n-m)/n], statuses=dict(winners),
                mean_completed_turns=mean(r["turns"] for r in available) if m else None,
                counts=dict(stats), by_result={k:dict(v) for k,v in by_result.items()},
                policy_ms=dict(zip(("p50","p95","p99"), np.percentile(lat, [50,95,99]).tolist()))
                    if lat else None, inference_seconds=sum(lat)/1000,
                scores_per_inference_second=points/(sum(lat)/1000) if lat and sum(lat) else None)


def _blocks(games: list[dict]) -> dict:
    groups = defaultdict(dict)
    for g in games:
        key = g["opponent"], g["pack"], g["cycle"], g["match"]//4
        slot = g["match"] % 4
        if slot in groups[key]:
            raise ValueError("Duplicate game slot")
        groups[key][slot] = g["result"]
    out = {}
    for k, slots in groups.items():
        if len(slots) != 4:
            raise ValueError("A partial block cannot support a matched comparison")
        scores = [SCORE[r] for r in slots.values() if r in SCORE]
        out[k] = (sum(scores), len(scores))
    return out


def compare(first: list[dict], second: list[dict], draws: int, seed: int) -> dict:
    """Resample paired four-game blocks within each pack/opponent, including caps."""
    a, b = _blocks(first), _blocks(second)
    if not a or a.keys() != b.keys():
        raise ValueError("Unmatched schedules")
    strata = sorted({k[:2] for k in a})
    rng = np.random.default_rng(seed)
    samples, points, bounds, by_stratum = [], [], [], {}
    for stratum in strata:
        keys = sorted(k for k in a if k[:2] == stratum)
        totals = np.array([[*a[k], *b[k]] for k in keys])
        x, n, y, m = totals.sum(0)
        if min(n,m) == 0:
            return {"available":False, "reason":"empty completed stratum"}
        count = 4 * len(keys)
        diff = float(x/n-y/m)
        by_stratum["/".join(stratum)] = diff
        points.append(diff)
        bounds.append([(x-y-count+m)/count, (x+count-n-y)/count])
        indices = rng.integers(len(keys), size=(draws,len(keys)))
        xa, na, xb, nb = totals[indices].sum(1).T
        if np.any(na == 0) or np.any(nb == 0):
            return {"available":False, "reason":"empty resampled stratum"}
        samples.append(xa/na-xb/nb)
    lo, hi = np.percentile(np.mean(samples, axis=0), [2.5,97.5]).tolist()
    worst = np.mean(bounds, axis=0).tolist()
    delta = mean(points)
    complete = min(sum(n for _,n in x.values()) for x in (a,b))/len(first)
    return dict(available=True, delta=delta, strata=by_stratum, matched_blocks=len(a),
                interval_95=[lo,hi], missing_bounds=worst, minimum_completion=complete,
                positive_gate=bool(complete >= .99 and lo > 0 and worst[0] > 0),
                estimate_at_least_five_points=delta >= .05,
                interval_above_five_points=lo > .05)


def metrics(games: list[dict], spec: dict, bootstrap: dict) -> dict:
    if len(games) != spec["games"]:
        raise ValueError("Missing scheduled games")
    agents = spec["agents"]
    arms = {a:[g for g in games if g["agent"] == a] for a in agents}
    panel = {}
    for arm, rows in arms.items():
        panel[arm] = summarize(rows)
        for key in ("opponent","pack"):
            panel[arm][key] = {k:summarize([g for g in rows if g[key] == k])
                               for k in sorted({g[key] for g in rows})}
    primary = tuple(spec["primary"])
    pairs = [primary] + [(a,b) for b,a in combinations(agents,2) if {a,b} != set(primary)]
    differences = {f"{a} minus {b}":compare(arms[a], arms[b], **bootstrap) for a,b in pairs}
    return dict(version="balanced-competition-1", agents=panel, primary=" minus ".join(primary),
                differences=differences, bootstrap=bootstrap,
                excluded_terminals=sum(g["result"] == "clause_mismatch" for g in games),
                scope="Descriptive fixed panel. Equal strata. Paired schedule blocks, unmatched RNG.")
