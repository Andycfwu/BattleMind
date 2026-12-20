"""Strict, one-way projection of finished own-player traces. No model loader or server."""
from collections import defaultdict
import math
import re

from poke_env.data import GenData

from ..viewer_records import validate_replay

VERSION = "postgame-search-1"
ID = "phase6"
CLASSES = ("known-switch","new-switch","attack","trade","heal","status","setup","other")
GATES = ("missing-state","possible-lock","disabled-response","stages-or-volatile","unsupported-condition",
         "unsupported-moves","unsupported-own-menu","clear-tactical-margin","singleton","forced","engine","uncertain")


def frame(row):
    """Project only player A's menu *after* a successful audit. Never export a sampled world."""
    d = row["policy_evaluation"]
    if row["player"]!="a" or d["route"]!="plan-adaptive" or d["chosen_action"]!=row["chosen_action"]:
        raise ValueError("Wrong trace or side")
    plan = d["planning"]
    scores = d["scores"]
    signal = d["signal"]
    return dict(turn=row["observation"]["turn"],choice=row["chosen_action"],direct=plan["tactical"],
                budget=d["budget"],gate=plan["gate"],nodes=plan["nodes"],ms=round(row["policy_ns"]/1e6,4),
                support=signal["support"] if signal else None,
                entropy=signal["entropy"] if signal else None,
                disagreement=signal["disagreement"] if signal else None,
                blend=signal["blend"] if signal else None,
                prior=signal["original_switch"] if signal else None,
                calibrated=signal["calibrated_switch"] if signal else None,
                gru=signal["gru_switch"] if signal else None,
                replies={k:plan["replies"][k] for k in CLASSES} if signal else {},
                ranking=[dict(action=k,before=d["tactical_scores"].get(k),score=scores.get(k),
                              value=plan["backed"].get(k),downside=d["downside"].get(k))
                         for k in d["base"]])


def number(x,low=0.,high=1.):
    if type(x) not in (float,int) or not math.isfinite(x) or not low<=x<=high:
        raise ValueError("Invalid display value")


def valid_action(a):
    if (not isinstance(a,str) or not (re.fullmatch(r"(switch:[1-6]|engine:(fight|struggle|recharge))",a)
            or a.startswith("move:") and a[5:] in GenData.from_gen(1).moves)):
        raise ValueError("Unexpected action identifier")


def validate_frame(d):
    if set(d)!={"turn","choice","direct","budget","gate","nodes","ms","support","entropy","disagreement",
                "blend","prior","calibrated","gru","replies","ranking"}:
        raise ValueError("Unrecognized display fields")
    if (type(d["turn"]) is not int or not 1<=d["turn"]<=300 or type(d["nodes"]) is not int
            or not 0<=d["nodes"]<=15 or not 1<=len(d["ranking"])<=9):
        raise ValueError("Invalid display limits")
    number(d["ms"],0,60000)
    ids = []
    for r in d["ranking"]:
        if set(r)!={"action","before","score","value","downside"}:
            raise ValueError("Invalid candidate")
        valid_action(r["action"])
        ids.append(r["action"])
        for key in ("before","score","value","downside"):
            if r[key] is not None:
                number(r[key],-100.,100.) if key in {"before","score"} else number(r[key])
    if len(ids)!=len(set(ids)) or d["choice"] not in ids or d["direct"] not in ids:
        raise ValueError("Bad display menu")
    signal = ("support","entropy","disagreement","blend","prior","calibrated","gru")
    if d["gate"] is not None:
        if (d["gate"] not in GATES or d["budget"]!="direct" or d["nodes"] or d["choice"]!=d["direct"]
                or any(d[k] is not None for k in signal) or d["replies"]!={}):
            raise ValueError("Invalid direct display")
    else:
        if (d["budget"] not in ("deep","light","broad") or d["nodes"]<4 or type(d["support"]) is not int
                or not 0<=d["support"]<=12 or set(d["replies"])!=set(CLASSES)):
            raise ValueError("Invalid search display")
        for p in [*(d[k] for k in signal[1:]),*d["replies"].values()]:
            number(p)
        if abs(sum(d["replies"].values())-1)>1e-6:
            raise ValueError("Invalid response distribution")


def index(data):
    if set(data)!={"version","replay","frames"} or data["version"]!=VERSION:
        raise ValueError("Invalid playback")
    replay = data["replay"]
    validate_replay(replay)
    if (replay["status"]!="completed" or replay["id"]!=ID or replay["explanations"]
            or not 1<=len(data["frames"])<=600):
        raise ValueError("Only completed public records supported")
    records = defaultdict(list)
    last = 0
    for d in data["frames"]:
        validate_frame(d)
        if d["turn"]<last:
            raise ValueError("Out of order")
        last = d["turn"]
        records[last].append(d)
    return dict(records)
