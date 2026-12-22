"""One prospectively chosen pair. No engine records or outcomes in this module."""
from dataclasses import dataclass
import math
from random import Random

import torch

from battlemind.action_features import category
from battlemind.heuristic import hp_fraction
from battlemind.planning.models import active_pair, features, validate
from battlemind.schema import DecisionSnapshot
from battlemind.tactics import candidates
from ..qvalue_model import ACTION, describe

MAIN, OUTSIDE = "disagreement", "outside"
ONE = ("light", "broad")
DIFF = ("damage", "no_damage_estimate", "hit", "finish", "finish_unknown", "threat",
        "threat_unknown", "healing", "switch", "reserve_hp", "reserve_disabled",
        "sleep", "paralysis", "trapping", "hyperbeam", "trade", "heal", "setup")
NAMES = ("tactical_delta", "q_delta", "sample_delta", "prior_delta", *DIFF,
         "switch_x_hp", "switch_x_entropy", "damage_x_late", "status_x_foe_hp",
         "finish_x_late", "switch_x_late")


@dataclass(frozen=True, slots=True)
class Pair:
    keep: str
    alternatives: tuple[str, ...]
    correction: float | None


@dataclass(frozen=True, slots=True)
class Proposal:
    kind: str
    keep: str
    alternative: str
    count: int
    proposal_draw: float
    proposal_probability: float
    correction: float | None
    baseline: float
    x: tuple[float, ...]


def offer(obs: DecisionSnapshot, decision: dict, kind: str) -> Pair | None:
    """Also used to screen archived 7D traces. Tie order is 7D shortlist order."""
    validate(obs)
    if kind not in (MAIN, OUTSIDE) or decision["method"] != "search-7d":
        raise ValueError("Unsupported intervention")
    menu = tuple(a.id for a in obs.legal_actions)
    keep = decision["chosen_action"]
    if keep not in menu or not menu or len(set(menu)) != len(menu):
        raise ValueError("Invalid menu or 7D action")
    if decision["budget"] in ("direct", "deep"):
        return None
    plan = decision["planning"]
    mean, q = plan["backed"], decision["action_values"]
    tactical = decision["tactical_scores"]
    base = plan["tactical"]
    if (decision["budget"] not in ONE or plan["gate"] is not None
            or category(obs) != "ordinary" or obs.trapped or not active_pair(obs)
            or len(mean) not in (2, 3) or tuple(q) != tuple(mean)
            or set(tactical) != set(menu) or not mean.keys() <= tactical.keys()
            or base != next(iter(mean)) or base != max(tactical, key=tactical.get)):
        raise ValueError("Unsupported or inconsistent one-turn trace")
    cost = .1 + .25 * decision["signal"]["entropy"]
    u = {k: 2 * ((mean[k] - mean[base] - cost * decision["downside"][k]) + (q[k] - q[base]))
         for k in tuple(mean)[1:]}
    scores = {k: v + max(-.6, min(.6, u.get(k, 0.))) for k, v in tactical.items()}
    if (not all(map(math.isfinite, (*scores.values(), *u.values())))
            or scores != decision["scores"] or max(scores, key=scores.get) != keep):
        raise ValueError("Cannot reproduce 7D ranking")
    if kind == OUTSIDE:
        options = tuple(a for a in menu if a not in mean)
        return Pair(keep, options, None) if len(menu) >= 4 and options else None
    best = max(u, key=u.get)
    if keep == base and u[best] > 0:
        return Pair(keep, (best,), u[best])
    return None


def vector(obs, decision, a, b):
    """Visible differences only. Avoid player, team, slot, move and species identifiers."""
    party = {p.slot: p for p in obs.own_team}
    menu = {m.id: m for m in obs.legal_actions}
    tactics = {t.action: t for t in candidates(obs)}
    own, foe = active_pair(obs)
    if a == b or hp_fraction(own) is None or hp_fraction(foe) is None:
        raise ValueError("Unsupported pair")
    sides = [describe(menu[k], tactics[k], party) for k in (a, b)]
    diff = dict(zip(ACTION, (float(y)-float(x) for x, y in zip(*sides, strict=True)), strict=True))
    def delta(d):
        return d[b] - d[a]
    entropy = decision["signal"]["entropy"]
    sample = delta(decision["planning"]["backed"]) - (.1+.25*entropy)*decision["downside"][b]
    late = min(sum(p.health.current > 0 for p in party.values()),
               sum(p.health.current > 0 for p in obs.opponent_revealed) + obs.opponent_unseen) <= 2
    switch = diff["switch"]
    x = (delta(decision["tactical_scores"]), delta(decision["action_values"]), sample,
         delta(decision["base"]), *(diff[k] for k in DIFF), switch * hp_fraction(own),
         switch * entropy, diff["damage"] * late, (diff["sleep"]+diff["paralysis"])*hp_fraction(foe),
         diff["finish"] * late, switch * late)
    if len(x) != len(NAMES) or not all(map(math.isfinite, x)):
        raise ValueError("Bad feature vector")
    return x


def propose(obs, d, pair, rng: Random, forecast) -> Proposal:
    draw = rng.random()
    n = len(pair.alternatives)
    b = pair.alternatives[int(draw*n)]
    kind = MAIN if pair.correction is not None else OUTSIDE
    x = vector(obs, d, pair.keep, b) if kind == MAIN else ()
    m = float(forecast.predict(torch.tensor([features(obs)], dtype=torch.float32))[0])
    if not 0 <= m <= 1:
        raise ValueError("Bad pre-action forecast")
    return Proposal(kind, pair.keep, b, n, draw, 1/n, pair.correction, m, x)


def assign(p: Proposal, draw: float) -> str:
    if not 0 <= draw < 1 or p.keep == p.alternative:
        raise ValueError("Bad assignment")
    return p.alternative if draw < .5 else p.keep
