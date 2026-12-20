"""Phase 7C. Offline one-turn search, stratified by switch versus move."""
from collections import Counter
from dataclasses import dataclass, replace
from math import fsum, isclose, isfinite
import random
from time import monotonic

import torch

from battlemind.competitive import Agent
from battlemind.guided import normalize
from battlemind.planning import adaptive, worlds
from battlemind.planning.bridge import worker
from battlemind.planning.models import REPLIES
from battlemind.planning.search import Trace, evaluate
from battlemind.planning.switching import RootReplies
from battlemind.schema import DecisionSnapshot


@dataclass(frozen=True)
class Draw:
    index: int
    reply: str
    weight: float


def categorical(items, u):
    """Inverse CDF on positive masses. A boundary belongs to the next interval."""
    support = [(key, p) for key, p in items if p > 0]
    if not support or not 0 <= u < 1:
        raise ValueError("Empty support or invalid draw")
    threshold = u * fsum(p for _, p in support)
    total = 0.
    for key, p in support:
        total += p
        if threshold < total:
            return key
    return support[-1][0]  # rounding at the upper endpoint


def branches(menus, offset, within):
    """Integrate over uniform worlds and their *different* masked reply laws."""
    n = len(menus)
    if n not in (2, 3) or not 0 <= offset < 1 or not 0 <= within < 1:
        raise ValueError("Unsupported root size or offsets")
    for menu in menus:
        if (not all(key.startswith(("switch:", "move:")) and 0 <= p <= 1
                    for key, p in menu.items()) or not isclose(fsum(menu.values()), 1.)):
            raise ValueError("Invalid masked menu")
    groups = [[[(a, p) for a, p in menu.items() if a.startswith(prefix)] for menu in menus]
              for prefix in ("switch:", "move:")]
    masses = [[fsum(p for _, p in options) for options in group] for group in groups]
    switch, move = (fsum(row) / n for row in masses)
    if not switch or not move:
        return ()  # preserve the original draws if a branch is impossible
    k = 2 if n == 3 and switch > move else 1
    result = []
    for j in range(n):
        branch, size, slot = (0, k, j) if j < k else (1, n-k, j-k)
        # Each rotated offset is marginally uniform. Equal masses visit each world once.
        index = categorical(enumerate(masses[branch]), (offset + j/n) % 1)
        reply = categorical(groups[branch][index], (within + slot/size) % 1)
        result.append(Draw(index, reply, (switch, move)[branch] / size))
    return tuple(result)


def compare(actions, values, scores, penalty, weights):
    """Keep the paired downside inside the expectation, before tactical clipping."""
    if (not weights or not all(0 < w <= 1 for w in weights) or not isclose(fsum(weights), 1.)
            or len(values) != len(actions)*len(weights) or len(set(actions)) != len(actions)
            or len(actions) < 2 or not set(actions) <= scores.keys() or not 0 <= penalty <= .5
            or not all(0 <= v <= 1 for v in values) or not all(map(isfinite, scores.values()))):
        raise ValueError("Invalid weighted comparison")
    means, risks = {}, {}
    adjusted, neutral = dict(scores), dict(scores)
    anchor = values[::len(actions)]
    for i, action in enumerate(actions):
        pairs = list(zip(weights, anchor, values[i::len(actions)], strict=True))
        means[action] = fsum(w*v for w, _, v in pairs)
        risks[action] = fsum(w*max(0., b-v) for w, b, v in pairs)
        delta = means[action] - means[actions[0]]
        neutral[action] += max(-.6, min(.6, 4*delta))
        adjusted[action] += max(-.6, min(.6, 4*(delta-penalty*risks[action])))
    return means, risks, adjusted, max(neutral, key=neutral.get)


@torch.inference_mode()
def search(obs: DecisionSnapshot, models, head):
    """The policy sees only the observer and frozen models. Draws are offline diagnostics."""
    deadline = monotonic() + adaptive.LIMIT
    models = replace(models, responses=RootReplies(models.responses, head, obs))
    tactical = Agent("neural-tactical", models).act(obs)
    scores, top = tactical.scores, tactical.chosen_action
    if worlds.gate(obs, models.beliefs, scores):
        return adaptive.decide(obs, tactical, "plan-adaptive", models), ()
    pred, signal = adaptive.forecasts(obs, models)
    budget, count, deep = adaptive.allocate(scores, signal)
    if deep:
        # Changing root outcomes could change which second-ply edges even exist.
        return adaptive.decide(obs, tactical, "plan-adaptive", models), ()

    actions = sorted(scores, key=scores.get, reverse=True)[:3]
    if len(actions) == 3 and scores[top]-scores[actions[2]] > .25:
        actions.pop()
    replies = pred["adaptive"][0].tolist()
    pool = worlds.sample(obs, models.beliefs, replies, count)
    menus = [worlds.reply_options(obs, w["foe"], replies) for w in pool]
    rng = random.Random(worlds.seed(obs) ^ 7312)
    draws = branches(menus, rng.random(), rng.random())
    single_branch = not draws
    if single_branch:
        draws = tuple(Draw(i, w["reply"], 1/count) for i, w in enumerate(pool))
    rows = [dict(pool[d.index], reply=d.reply) for d in draws]
    adaptive.guard(deadline)
    results = worker().call("root", worlds=rows, actions=actions, menu=list(scores), keep=False)
    _, values = evaluate(obs, results, models)
    penalty = .10 + .25*signal.entropy
    if single_branch:
        means, risks, adjusted, neutral = adaptive.compare_worlds(actions, values, scores, penalty)
    else:
        means, risks, adjusted, neutral = compare(actions, values, scores, penalty, [d.weight for d in draws])
    trace = Trace(None, top, dict(zip(REPLIES, replies, strict=True)), dict(Counter(d.reply for d in draws)),
                  means, means, dict.fromkeys(actions, count), [], len(results),
                  sum(t["score"] is not None for t in results), sum(t["replacements"] for t in results))
    adaptive.guard(deadline)
    return adaptive.Decision(max(adjusted, key=adjusted.get), "plan-adaptive", tactical.base,
                             normalize(adjusted), adjusted, trace, signal, risks, scores, neutral, budget), draws
