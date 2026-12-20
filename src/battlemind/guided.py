"""Composable, frozen legal-menu reranker. No policy receives offline evidence."""
from dataclasses import dataclass
from math import isfinite

import numpy as np

from .schema import DecisionSnapshot
from .tactics import Tactic, candidates, rerank


@dataclass(frozen=True)
class GuidedDecision:
    chosen_action: str
    route: str
    base: dict[str,float]
    probabilities: dict[str,float]
    tactics: dict[str,Tactic]
    tactical_scores: dict[str,float]
    scores: dict[str,float]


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
    weights = normalize(final)
    return GuidedDecision(max(final,key=final.get),name,base.base,weights,
                          {t.action:t for t in options},scores,final)
