"""Budgeted sampled expectimax and a two-ply prior-guided Monte Carlo tree."""
from collections import Counter
from dataclasses import dataclass
from math import isfinite, sqrt

import torch

from ..action_features import category
from ..action_policy import pack
from ..guided import normalize
from ..schema import DecisionSnapshot
from ..tactics import candidates, rerank
from . import SEARCH
from .bridge import project, worker
from .models import Forecasts, REPLIES, features, validate
from .worlds import continuation, gate, sample

VERSION = "gen1-planner-1"
FORECAST_HASH = "6d792f2738bd38c181db83b107abb923b93f62c5b8be50ef395c94567cdcc416"
ENGINE_HASH = "1ad785423a9bc4744ef086fbdfb48f06960dff5e001dc463f7ba00e039dd7dc7"


def load():
    from ..labels import snapshot_hash
    from ..environment import sha256
    from .bridge import WORKER, engine_manifest
    from .models import MODEL_DIR, load_models
    if (snapshot_hash(engine_manifest()) != ENGINE_HASH or
            sha256(WORKER) != "baedf57d7fbf06ec75c3a2242b689f3a2f935775112ff3b95bfd39d182dae269"):
        raise ValueError("Changed detached engine")
    nets = load_models(MODEL_DIR, FORECAST_HASH)
    return Forecasts(nets["value"],nets["reply"]), dict(version=VERSION,forecasts=FORECAST_HASH,
           bridge=sha256(WORKER),engine=ENGINE_HASH,max_transitions=15,eval_updates=False)


@dataclass(frozen=True, slots=True)
class Trace:
    gate: str | None
    tactical: str
    replies: dict[str,float]
    sampled: dict[str,int]
    first: dict[str,float]
    backed: dict[str,float]
    visits: dict[str,int]
    expansion: list[dict]
    nodes: int
    terminals: int
    replacements: int


@dataclass(frozen=True, slots=True)
class Planned:
    chosen_action: str
    route: str
    base: dict[str,float]
    probabilities: dict[str,float]
    scores: dict[str,float]
    planning: Trace


def _batched(positions):
    x = torch.tensor([features(o) for o in positions],dtype=torch.float32)
    if not torch.isfinite(x).all():
        raise ValueError("Invalid planner features")
    return x


def evaluate(obs, results, models, prefixes=None):
    """Use no hidden world in leaf evaluation, including on the second ply."""
    positions = {}
    values = []
    for i,item in enumerate(results):
        value = item["score"]
        if value is None:
            leaf = project(obs,item,prefixes[i] if prefixes else ())
            positions[i] = leaf
        elif value not in (0.,.5,1.):
            raise ValueError("Unexpected terminal")
        values.append(value)
    if positions:
        forecasts = models.forecasts.value.predict(_batched(positions.values()))
        for i,v in zip(positions,forecasts,strict=True):
            values[i] = float(v)
    if not all(isfinite(v) and 0 <= v <= 1 for v in values):
        raise ValueError("Invalid leaf values")
    return positions,values


def followups(positions, models):
    """Group on observer information before policy inference, never on a sampled moveset."""
    unique = list(dict.fromkeys(positions))
    if not unique:
        return {}
    batch = pack([models.encoder(obs) for obs in unique])
    weights = torch.stack([net(*batch).double().softmax(1) for net in models.actors]).mean(0)
    forecast = models.forecasts.reply.predict(_batched(unique))
    edges = {}
    for obs,p,q in zip(unique,weights,forecast,strict=True):
        ids = [a.id for a in obs.legal_actions]
        scores = rerank(candidates(obs),dict(zip(ids,p.tolist()[:len(ids)],strict=True)))
        if not scores or category(obs) != "ordinary":
            raise ValueError("Unexpected continuation")
        edges[obs] = (max(scores,key=scores.get),continuation(obs,q))
    return edges


def prioritize(actions, prior, values, available, visits):
    """Choose one root edge by PUCT. No knowledge of the unexpanded second outcome."""
    total = sum(visits.values())
    def score(a):
        i = actions.index(a)
        q = sum(values[i::len(actions)])/(len(values)//len(actions))
        return q + .38*prior[a]*sqrt(total)/(1+visits[a])
    arm = max((a for a in actions if available[a]),key=score)
    return arm,available[arm].pop(0)


def tree(obs, actions, tactical, results, models, positions, values):
    """Two waves of PUCT allocation, stratified chance samples and backed-up leaves."""
    width = len(actions)
    visits = {a:len(results)//width for a in actions}
    prior = normalize({a:tactical.scores[a] for a in actions})
    available = {a:[] for a in actions}
    for i,leaf in positions.items():
        # Stop expansion at forced/locked/unsupported requests and keep their leaf value.
        if category(leaf) == "ordinary" and candidates(leaf):
            available[actions[i%width]].append(i)
    traces, used, terminals, switches = [], {}, 0, 0
    for wave in range(2):
        chosen = []
        for _ in range(3):
            if not any(available.values()):
                break
            arm,index = prioritize(actions,prior,values,available,visits)
            visits[arm] += 1
            chosen.append(index)
        if not chosen:
            break
        used.update(followups([positions[i] for i in chosen if positions[i] not in used],models))
        edges = [dict(index=i,action=used[positions[i]][0],replies=used[positions[i]][1]) for i in chosen]
        children = worker().call("expand",edges=edges,more=wave==0)
        if len(children) != len(chosen):
            raise ValueError("Incomplete continuation")
        _, backed = evaluate(obs,children,models,[results[i]["lines"] for i in chosen])
        for edge,item,x in zip(edges,children,backed,strict=True):
            idx = edge["index"]
            traces.append(dict(index=idx,root=actions[idx%width],action=edge["action"],
                               before=values[idx],after=x,wave=wave))
            # Update the same sampled chance node once. Do not count it as a second world.
            values[idx] = .35*values[idx]+.65*x
            terminals += int(item["score"] is not None)
            switches += item["replacements"]
    return traces,terminals,switches,visits


@torch.inference_mode()
def decide(obs: DecisionSnapshot, tactical, name, models):
    validate(obs)
    if name not in SEARCH or models.forecasts is None or models.beliefs is None:
        raise ValueError("Missing planning models")
    scores = getattr(tactical,"scores",{})
    reason = gate(obs,models.beliefs,scores)
    top = tactical.chosen_action
    if reason:
        trace = Trace(reason,top,{},{},{},{},{},[],0,0,0)
        return Planned(top,name,tactical.base,tactical.probabilities,scores,trace)

    # Branch only among the top three direct options. Preserve the complete real menu.
    actions = sorted(scores,key=scores.get,reverse=True)[:3]
    deep = name == "plan-tree"
    p = models.forecasts.reply.predict(_batched([obs]))[0]
    flat = name == "plan-flat"
    worlds = sample(obs,models.beliefs,p,3 if deep else 5,flat)
    results = worker().call("root",worlds=worlds,actions=actions,menu=list(scores),keep=deep)
    if len(results) != len(worlds)*len(actions):
        raise ValueError("Incomplete branch matrix")
    positions,values = evaluate(obs,results,models)

    def mean():
        return {a:sum(values[i::len(actions)])/len(worlds) for i,a in enumerate(actions)}

    first = mean()
    extra, terminals, replacements, visits = [],0,0,{a:len(worlds) for a in actions}
    if deep:
        extra,terminals,replacements,visits = tree(obs,actions,tactical,results,models,positions,values)
    backed = mean()
    # Only compare evaluated candidates. Unexpanded moves retain their direct scores.
    adjusted = {a:v+max(-.60,min(.60,4.*(backed.get(a,backed[top])-backed[top])))
                for a,v in scores.items()}
    trace = Trace(None,top,{k:float(x) for k,x in zip(REPLIES,p,strict=True)} if not flat else {},
                  dict(Counter(w["reply"] for w in worlds)),first,backed,visits,extra,
                  len(results)+len(extra),terminals+sum(t["score"] is not None for t in results),
                  replacements+sum(t["replacements"] for t in results))
    return Planned(max(adjusted,key=adjusted.get),name,tactical.base,normalize(adjusted),adjusted,trace)
