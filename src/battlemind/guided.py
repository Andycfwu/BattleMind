"""Composable, frozen legal-menu reranker. No policy receives offline evidence."""
from dataclasses import dataclass
from math import isfinite

import numpy as np

from .schema import DecisionSnapshot
from .tactics import Tactic, candidates, rerank
from .projection import Projection, project
from .move_belief import Risk, risk


@dataclass(frozen=True)
class GuidedDecision:
    chosen_action: str
    route: str
    base: dict[str,float]
    probabilities: dict[str,float]
    tactics: dict[str,Tactic]
    tactical_scores: dict[str,float]
    scores: dict[str,float]


@dataclass(frozen=True)
class ValueDecision(GuidedDecision):
    projection: Projection | None


@dataclass(frozen=True)
class BeliefDecision(ValueDecision):
    value_scores: dict[str,float]
    belief: Risk | None


def normalize(scores: dict[str,float]) -> dict[str,float]:
    """Relative preference weights for inspection. Choices use the first maximum."""
    if not scores or not all(isfinite(x) for x in scores.values()):
        raise ValueError("Empty or nonfinite action scores")
    logits = np.asarray(list(scores.values()),dtype=np.float64)
    mass = np.exp((logits-logits.max())/.25)
    return dict(zip(scores,map(float,mass/mass.sum()),strict=True))


def decide(obs: DecisionSnapshot, base, name: str, models) -> GuidedDecision:
    options = candidates(obs)
    if not options:
        return GuidedDecision(base.chosen_action,base.route,base.base,base.probabilities,{}, {}, {})
    scores = rerank(options,base.base)
    if list(scores) != list(base.base):
        raise ValueError("Changed legal action order")
    final = scores
    if name != "neural-tactical":
        if models.guidance is None:
            raise ValueError("Missing frozen value guidance")
        projection = project(obs,options,models.guidance)
        if projection:
            final = {k:v+projection.adjustment[k] for k,v in scores.items()}
        if name in ("neural-frequency","neural-belief"):
            if models.beliefs is None:
                raise ValueError("Missing frozen public move counts")
            mode = "frequency" if name == "neural-frequency" else "conditional"
            belief = risk(obs,options,models.beliefs,mode,projection.switch_proxy) if projection else None
            adjusted = {k:v+belief.adjustment[k] for k,v in final.items()} if belief else final
            return BeliefDecision(max(adjusted,key=adjusted.get),name,base.base,normalize(adjusted),
                                  {t.action:t for t in options},scores,adjusted,projection,final,belief)
        return ValueDecision(max(final,key=final.get),name,base.base,normalize(final),
                             {t.action:t for t in options},scores,final,projection)
    weights = normalize(final)
    return GuidedDecision(max(final,key=final.get),name,base.base,weights,
                          {t.action:t for t in options},scores,final)
