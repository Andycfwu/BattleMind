"""Same-snapshot forecasting, public slices and portable schedule aggregates."""
from collections import Counter, defaultdict
import csv
import json

import numpy as np
import torch

from battlemind.comparison import write
from battlemind.planning.models import REPLIES
from battlemind.planning.switching import EXTRA, factor
from .phase5_data import weights
from .phase5_scores import proper
from .phase6_quality import bins, evaluate, predict
from .phase7_results import FIELDS, METRICS, MODELS, ORDER, report


@torch.inference_mode()
def distributions(data, models, heads):
    old, _ = predict(data.x, data.h, models.forecasts, models.responses)
    p = {m: old[m] for m in ("frequency", "calibrated", "adaptive")}
    control = torch.from_numpy(p["adaptive"])
    freq = torch.from_numpy(p["frequency"][:, :2].sum(1))
    p["fixed_branch"] = factor(control, freq).numpy()
    for model, head in heads.items():
        p[model] = factor(control, head.predict(data.x, data.extra)).numpy()
    if set(p) != set(MODELS):
        raise ValueError("Missing control or forecast")
    return p


def conditional(q):
    return dict(switch=float(q[:2].sum()), if_switch=(q[:2] / q[:2].sum()).tolist(),
                if_move=(q[2:] / q[2:].sum()).tolist(), joint=q.tolist())


def evidence(path, data, p):
    with path.open("x", encoding="ascii") as f:
        for i, r in enumerate(data.rows):
            # Target and routing data never enter any of the models.
            info = dict(game=r.game, decision_id=r.uid, snapshot_sha256=r.snapshot, target=REPLIES[r.y],
                        prior=conditional(p["adaptive"][i].astype(float)),
                        forecast=conditional(p["public"][i].astype(float)))
            f.write(json.dumps(info, allow_nan=False, separators=(",", ":")) + "\n")


def audit_evidence(path, data, p):
    with path.open(encoding="ascii") as f:
        for i, (r, record) in enumerate(zip(data.rows, map(json.loads, f), strict=True)):
            if (record["game"], record["decision_id"], record["snapshot_sha256"], record["target"]) != (
                    r.game, r.uid, r.snapshot, REPLIES[r.y]):
                raise ValueError("Forecast identity mismatch")
            for k, name in (("prior", "adaptive"), ("forecast", "public")):
                d = record[k]
                s = d["switch"]
                rebuilt = np.r_[np.array(d["if_switch"]) * s, np.array(d["if_move"]) * (1-s)]
                if (d != conditional(p[name][i].astype(float)) or not 0 < s < 1
                        or not np.allclose(rebuilt, d["joint"], rtol=0, atol=1e-6)):
                    raise ValueError("Branch or joint probability mismatch")
            for group in ("if_switch", "if_move"):
                if not np.allclose(record["prior"][group], record["forecast"][group], rtol=0, atol=2e-7):
                    raise ValueError("Changed conditional ranking")


def slices(data, p):
    keys = [(r.game, r.side) for r in data.rows]
    y = data.y.numpy()
    t = np.array([r.turn for r in data.rows])
    opp = np.array([r.opponent for r in data.rows])

    def col(name):
        return data.extra[:, EXTRA.index(name)].numpy()

    def quality(mask):
        idx = np.flatnonzero(mask)
        if not len(idx):
            return None
        subset = [keys[i] for i in idx]
        w = weights(subset)
        result = evaluate(subset, y[idx], {m: q[idx] for m, q in p.items()})
        result["switches"] = int((y[idx] < 2).sum())
        for m, q in p.items():
            s = q[idx, :2].astype(float).sum(1)
            result["models"][m]["bins"] = bins(s, y[idx] < 2, w)["bins"]
        return result

    exposed = col("attack_shown") > 0
    seen = col("seen_bench") > 0
    switch = col("earlier_switch") > 0
    groups = {
        "turn": {"1": t == 1, "2-10": (t >= 2) & (t <= 10), "11-25": (t > 10) & (t <= 25), "26+": t > 25},
        "exposure": {"no_supported_attack": ~exposed, "below_quarter": exposed & (col("shown_pressure") < .25),
                     "quarter_or_more": exposed & (col("shown_pressure") >= .25)},
        "prior_public_switch": {"seen": switch, "none_observed": ~switch},
        "alternatives": {"unseen_only": ~seen & (col("unseen_only") > 0),
                         "known_relief": seen & (col("known_relief") > 0),
                         "known_no_relief": seen & (col("known_relief") == 0),
                         "unknown_or_none": ~seen & (col("unseen_only") == 0)},
        "reference": {m: opp == m for m in np.unique(opp)},
    }
    result = {"all": quality(t >= 0)}
    for key, group in groups.items():
        if not (np.stack(list(group.values())).sum(0) == 1).all():
            raise ValueError("Breakdown does not partition the supported examples")
        result[key] = {str(m): quality(mask) for m, mask in group.items()}
    return result


def export(path, games, data, p):
    y = data.y.numpy()
    rows = {}
    terminal = Counter()
    for g in games:
        key = g["pack"], g["opponent"], g["match"] // 4
        if g["result"] in ("a", "b", "draw"):
            terminal[key] += 1
        rows[g["key"]] = key
    values = []
    for m in MODELS:
        q = p[m].astype(float)
        s = q[:, :2].sum(1)
        binary = proper(s, (y < 2).astype(float))
        errors = proper(q, y)
        values.extend((binary[:, 1], binary[:, 0], errors[:, 0], errors[:, 1], q.argmax(1) == y, s))
    by_game = defaultdict(list)
    for i, row in enumerate(data.rows):
        if row.side != "a":
            raise ValueError("Wrong forecast observer")
        by_game[row.game].append(i)
    totals = {key: np.zeros(4 + len(METRICS) * len(MODELS)) for key in ORDER}
    matrix = np.column_stack(values)
    for game, idx in by_game.items():
        target = y[idx] < 2
        totals[rows[game]] += np.r_[1, len(idx), target.sum(), target.mean(), matrix[idx].mean(0)]
    with path.open("x", encoding="ascii", newline="") as f:
        writer = csv.writer(f, lineterminator="\n")
        writer.writerow(FIELDS)
        for key in ORDER:
            a = totals[key]
            writer.writerow((*key, terminal[key], *map(int, a[:3]), *a[3:].tolist()))


def verify_export(folder, probe, scores):
    with (folder / "blocks.csv").open(encoding="ascii", newline="") as f:
        results = report(f, probe)
    for key in ("all", *results["by_reference"]):
        portable = results["overall"] if key == "all" else results["by_reference"][key]
        local = scores["all"] if key == "all" else scores["reference"][key]
        if (any(portable[k] != local[k] for k in ("games", "rows", "switches"))
                or abs(portable["observed"] - local["switch_prevalence"]) > 1e-10):
            raise ValueError("Changed panel population")
        for name in MODELS:
            for metric in METRICS:
                if abs(portable["models"][name][metric] - local["models"][name][metric]) > 1e-10:
                    raise ValueError("Changed aggregated forecast score")
    write(folder / "results.json", results)
    return results
