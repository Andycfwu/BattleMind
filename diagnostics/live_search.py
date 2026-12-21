"""Opt-in Phase 8 policies, confined to a single sequential research process."""
from contextlib import contextmanager
from dataclasses import dataclass
from time import monotonic

import torch

from battlemind import competitive, runner
from battlemind.guided import normalize
from battlemind.planning.adaptive import Decision
from battlemind.planning.models import validate
from battlemind.planning.switching import load as load_head
from battlemind.schema import DecisionSnapshot
from . import qvalue_model as q
from .phase7_budget import OUT
from .qvalue_probe import combine, decide, rerank
from .ranking_data import PRIOR
from .weighted_probe import utility

HALF, VALUE = METHODS = ("search-half", "search-7d")
HEAD = "4d59121824f22c4003ae96de6a55d2ff749dcb86d6ee7b84917041547ff7db88"
WEIGHTS = "3c5c28c91c606de9bb3f7f27f088a298fccd88185a64629277f5a1fd98bc1679"
TRAINING = "6fa62c74e088ce9348973b02c1a3f5d42d4d6916881bfd2a7fa947c29466c614"


@dataclass(frozen=True, slots=True)
class Bundle:
    models: competitive.Models
    head: object
    net: object


@dataclass(frozen=True, slots=True)
class SearchDecision(Decision):
    method: str
    sampled_choice: str
    half_choice: str
    action_values: dict[str, float]


def correct(d, method, values):
    """Preserve direct and deep routes. Change only one-turn relative preferences."""
    if method not in METHODS or d.budget not in ("direct", "deep", "light", "broad"):
        raise ValueError("Unsupported correction")
    one_turn = d.budget in ("light", "broad")
    if (values is not None) != (method == VALUE and one_turn):
        raise ValueError("Unexpected or missing network output")
    scores, choice, half, estimates = d.scores, d.chosen_action, d.chosen_action, {}
    if one_turn:
        sampled = utility(d.planning.backed, d.downside, .10+.25*d.signal.entropy)
        target = rerank(d.tactical_scores, {k: v/2 for k, v in sampled.items()})
        half = target["choice"]
        if values is not None:
            _, _, blended = combine(d, values)
            target = rerank(d.tactical_scores, blended)
            estimates = dict(zip(d.planning.backed, values, strict=True))
        choice, scores = target["choice"], target["scores"]
    # route records the underlying allocator. method identifies the final scoring rule.
    return SearchDecision(choice, d.route, d.base, normalize(scores) if one_turn else d.probabilities,
                          scores, d.planning, d.signal, d.downside, d.tactical_scores, d.unpenalized,
                          d.budget, method, d.chosen_action, half, estimates)


class LiveSearch:
    def __init__(self, method, bundle):
        if method not in METHODS or not isinstance(bundle, Bundle) or (method == VALUE) != (bundle.net is not None):
            raise ValueError("Wrong Phase 8 bundle")
        self.method, self.bundle, self.version = method, bundle, method+"-v1"

    @torch.inference_mode()
    def act(self, obs: DecisionSnapshot) -> SearchDecision:
        start = monotonic()
        validate(obs)
        b = self.bundle
        d, choice, values = decide(obs, b.models, b.head, b.net)
        result = correct(d, self.method, values)
        if (result.chosen_action not in {a.id for a in obs.legal_actions}
                or self.method == VALUE and result.chosen_action != choice):
            raise ValueError("Invalid or inconsistent action")
        if d.planning.nodes > 15 or monotonic()-start >= 2:
            raise TimeoutError("Exceeded live search budget")
        return result


@contextmanager
def registered():
    """The frozen runner and its independent journal replay resolve the same two names.

    No files in the historical source manifests change. This scope is process-wide,
    so only the dedicated sequential worker may use it. Never use in a shared service.
    """
    old_agent, old_load = competitive.Agent, competitive.load_models
    if set(METHODS).intersection(runner.NEURAL_NAMES):
        raise RuntimeError("Nested search registration")
    old_names, old_runner, old_replay = runner.NEURAL_NAMES, runner.EXTENDED, competitive.EXTENDED

    def build(names):
        names = tuple(names)
        active = set(names).intersection(METHODS)
        if not active:
            return old_load(names)
        if len(active) != 1 or len(names) != 2 or names[0] not in active or names[1] not in ("tempo", "pivot"):
            raise ValueError("Unsupported research pairing")
        models, metadata = old_load(["plan-adaptive"])
        head = load_head(OUT/"learn", HEAD)["public"]
        net = q.load(PRIOR/"q.json", WEIGHTS, TRAINING) if names[0] == VALUE else None
        metadata["search"] = dict(method=names[0], version=1, switch=HEAD, updates=False,
                                  weights=WEIGHTS if net is not None else None)
        return Bundle(models, head, net), metadata

    def agent(name, models):
        return LiveSearch(name, models) if name in METHODS else old_agent(name, models)

    try:
        runner.NEURAL_NAMES = old_names + METHODS
        runner.EXTENDED, competitive.EXTENDED = old_runner + METHODS, old_replay + METHODS
        competitive.Agent, competitive.load_models = agent, build
        yield
    finally:
        competitive.Agent, competitive.load_models = old_agent, old_load
        runner.NEURAL_NAMES, runner.EXTENDED, competitive.EXTENDED = old_names, old_runner, old_replay
