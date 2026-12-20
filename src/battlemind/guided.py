"""Composable, frozen legal-menu reranker. No policy receives offline evidence."""
from dataclasses import dataclass
from math import isfinite

import numpy as np

from .schema import DecisionSnapshot
from .tactics import Tactic, candidates, rerank
from .projection import Projection, project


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
        return ValueDecision(max(final,key=final.get),name,base.base,normalize(final),
                             {t.action:t for t in options},scores,final,projection)
    weights = normalize(final)
    return GuidedDecision(max(final,key=final.get),name,base.base,weights,
                          {t.action:t for t in options},scores,final)
