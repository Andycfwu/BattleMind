"""Adaptive compute and paired downside costs on detached, observer-sampled hypotheses."""
from collections import Counter
from dataclasses import dataclass
from math import isfinite
from time import monotonic

import torch

from ..guided import normalize
from ..schema import DecisionSnapshot
from .bridge import worker
from .models import REPLIES, features, validate
from .panel import EXTENDED
from .search import Trace, evaluate, tree
from .sequence import base_logits, load as load_responses, tokens
from .worlds import gate, sample

INVENTORY = "4d531b6fc251a04b159cb1e67fe9b621e1fee02c7c1c3d42a43216e3a4c690f8"
LIMIT = 2.


def load():
    return load_responses(INVENTORY),dict(version="uncertainty-1",inventory=INVENTORY,
        seconds=LIMIT,maximum_transitions=15,training=False)


@dataclass(frozen=True,slots=True)
class Signal:
    support: int
    blend: float
    disagreement: float
    entropy: float
    original_switch: float
    calibrated_switch: float
    gru_switch: float


@dataclass(frozen=True,slots=True)
class Decision:
    chosen_action: str
    route: str
    base: dict[str,float]
    probabilities: dict[str,float]
    scores: dict[str,float]
    planning: Trace
    signal: Signal | None
    downside: dict[str,float]
    tactical_scores: dict[str,float]
    unpenalized: str
    budget: str


def forecasts(obs,models):
    x = torch.tensor([features(obs)],dtype=torch.float32)
    z = base_logits(models.forecasts.reply,x)
    p,d = models.responses.predict(z,x,torch.tensor([tokens(obs)]))
    signal = Signal(int(d["support"][0]),float(d["blend"][0]),float(d["disagreement"][0]),
                    float(d["entropy"][0]),float(z.softmax(-1)[0,:2].sum()),
                    float(p["calibrated"][0,:2].sum()),float(p["gru"][0,:2].sum()))
    return p,signal


def allocate(scores,signal):
    """Spend more on close decisions. Very diffuse forecasts discourage extra depth."""
    ordered = sorted(scores.values(),reverse=True)
    gap = ordered[0]-ordered[1]
    if gap<=.06 and signal.entropy<.60 and signal.disagreement<.06:
        return "deep",3,True
    if gap<=.25 or signal.entropy>=.48 or signal.disagreement>=.04:
        return "broad",3,False
    return "light",2,False


def compare_worlds(actions,values,scores,penalty):
    """Downside is relative to the tactical choice in the same sampled world."""
    width = len(actions)
    if (len(values)%width or not values or any(not 0<=v<=1 for v in values)
            or not 0<=penalty<=.5 or len(set(actions))!=width or not set(actions)<=scores.keys()):
        raise ValueError("Incomplete or invalid world matrix")
    before = values[0::width]
    means,risks = {},{}
    adjusted = dict(scores)
    unpenalized = dict(scores)
    for i,a in enumerate(actions):
        outcomes = values[i::width]
        means[a] = sum(outcomes)/len(before)
        risks[a] = sum(max(0.,b-v) for b,v in zip(before,outcomes,strict=True))/len(before)
        delta = means[a]-means[actions[0]]
        unpenalized[a] += max(-.60,min(.60,4*delta))
        adjusted[a] += max(-.60,min(.60,4*(delta-penalty*risks[a])))
    return means,risks,adjusted,max(unpenalized,key=unpenalized.get)


def guard(deadline):
    if monotonic()>=deadline:
        raise TimeoutError("Phase 6 search deadline exceeded")


@torch.inference_mode()
def decide(obs: DecisionSnapshot,tactical,name,models,*,ablation=None):
    """Ablation names are offline-only controls. The live registry always passes None."""
    deadline = monotonic()+LIMIT
    validate(obs)
    if (name not in EXTENDED or models.responses is None or models.forecasts is None
            or ablation not in (None,"fixed","no-risk","base-mixture")):
        raise ValueError("Unavailable response policy or diagnostic")
    scores,top = tactical.scores,tactical.chosen_action
    reason = gate(obs,models.beliefs,scores)
    if reason:
        trace = Trace(reason,top,{},{},{},{},{},[],0,0,0)
        return Decision(top,name,tactical.base,tactical.probabilities,scores,trace,None,{},scores,top,"direct")

    pred,signal = forecasts(obs,models)
    adaptive = name=="plan-adaptive"
    use_gru = adaptive and ablation!="base-mixture"
    replies = pred["adaptive" if use_gru else "calibrated"][0].tolist()
    actions = sorted(scores,key=scores.get,reverse=True)[:3]
    budget,count,deep = ("full",3,True)
    if adaptive and ablation!="fixed":
        budget,count,deep = allocate(scores,signal)
        if len(actions)==3 and scores[top]-scores[actions[2]]>.25:
            actions.pop()
    penalty = .10+.25*signal.entropy if adaptive and ablation!="no-risk" else 0.
    worlds = sample(obs,models.beliefs,replies,count)
    guard(deadline)
    results = worker().call("root",worlds=worlds,actions=actions,menu=list(scores),keep=deep)
    if len(results)!=count*len(actions):
        raise ValueError("Missing root outcome")
    positions,values = evaluate(obs,results,models)
    first = {a:sum(values[i::len(actions)])/count for i,a in enumerate(actions)}
    extra,terminals,switches,visits = [],0,0,{a:count for a in actions}
    if deep:
        guard(deadline)
        extra,terminals,switches,visits = tree(obs,actions,tactical,results,models,positions,values)
    guard(deadline)
    backed,risks,adjusted,neutral = compare_worlds(actions,values,scores,penalty)
    trace = Trace(None,top,dict(zip(REPLIES,replies,strict=True)),dict(Counter(w["reply"] for w in worlds)),
                  first,backed,visits,extra,len(results)+len(extra),
                  terminals+sum(t["score"] is not None for t in results),switches+sum(t["replacements"] for t in results))
    if trace.nodes>15 or not all(isfinite(q) for q in adjusted.values()):
        raise ValueError("Invalid Phase 6 search result")
    return Decision(max(adjusted,key=adjusted.get),name,tactical.base,normalize(adjusted),adjusted,
                    trace,signal,risks,scores,neutral,budget)
