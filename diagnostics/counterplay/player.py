"""Dedicated sequential runner scope. One intervention per player instance."""
from contextlib import contextmanager
from dataclasses import asdict, dataclass, fields
from random import Random
from time import monotonic

import torch

from battlemind import competitive, runner
from battlemind.adapter import resolve_action
from battlemind.planning import panel
from battlemind.planning.bridge import local_worker
from battlemind.schema import DecisionSnapshot, snapshot_from_dict
from ..live_search import LiveSearch, SearchDecision, VALUE
from ..transfer_panel import FOES, registered as reference_scope
from .contracts import MAIN, offer, propose, assign
from .panel import ARMS, NOVEL, TRIAL, Reserved

ACTIVE = (*TRIAL.values(), ARMS[0])


@dataclass(frozen=True, slots=True)
class Intervention(SearchDecision):
    reference_action: str
    reference_preferences: dict
    trial: dict | None


class Player:
    """A proposal and its action coin come from a dedicated RNG, independent of the teacher."""
    def __init__(self, teacher, kind, seed, rule=None):
        self.teacher, self.kind, self.rng = teacher, kind, Random(seed)
        self.rule = rule
        self.version = "one-decision-v1"
        self.used = False
        self.last = -1

    @torch.inference_mode()
    def act(self, obs: DecisionSnapshot):
        start = monotonic()
        if obs.request_id <= self.last:
            raise ValueError("Duplicate or reversed policy request")
        self.last = obs.request_id
        ref = self.teacher.act(obs)
        action = ref.chosen_action
        trial = None
        pair = None if self.used else offer(obs,asdict(ref),self.kind)
        if pair:
            p = propose(obs,asdict(ref),pair,self.rng,self.teacher.bundle.models.forecasts.value)
            if self.rule is None:
                draw = self.rng.random()
                action = assign(p,draw)
                estimate, prob = None, .5
            else:
                draw = None
                estimate = float(self.rule.predict(p.x))
                prob = float(estimate > self.rule.threshold)
                action = p.alternative if prob else p.keep
            trial = dict(asdict(p),x=list(p.x),coin=draw,p_alternative=prob,
                         z=int(action==p.alternative),prediction=estimate)
            self.used = True
        distribution = {a.id:float(a.id==action) for a in obs.legal_actions}
        if trial and self.rule is None:
            distribution[p.keep] = distribution[p.alternative] = .5
        if distribution.get(action,0)<=0 or sum(distribution.values())!=1 or monotonic()-start>=2:
            raise ValueError("Distribution, deadline or legality error")
        return Intervention(**vars_from(ref),chosen_action=action, probabilities=distribution,
                            reference_action=ref.chosen_action,reference_preferences=ref.probabilities,
                            trial=trial)


def vars_from(ref):
    # Preserve the actual planner trace, with policy probabilities stored separately.
    return {f.name:getattr(ref,f.name) for f in fields(ref)
            if f.name not in ("probabilities","chosen_action")}


def replay_choices(rows, models, make, cfg):
    """Recreate a player per game from the precommitted seed, never from logged draws."""
    agents, count = {}, 0
    with local_worker() as pipe:
        for row in rows:
            if row["player"]!="a":
                continue
            i = row["match"]
            if i not in agents:
                agents[i] = make(cfg.agent_a, runner.policy_seed(cfg.seed,i,"a"), checkpoint=models)
            obs = snapshot_from_dict(row["observation"])
            record = agents[i].act(obs)
            if (record.chosen_action!=row["chosen_action"] or asdict(record)!=row["policy_evaluation"]
                    or resolve_action(record.chosen_action,obs,row["legal_mapping"])!=row["command"]):
                raise ValueError("Trial replay mismatch")
            count += 1
    if pipe.process.poll()!=0:
        raise RuntimeError("Replay simulator cleanup failure")
    return count


@contextmanager
def registered(cfg, frozen=None):
    """Extend Phase 8 registration for one cell, including seeded replay. No hook changes."""
    if (cfg.agent_a not in (*ACTIVE,*ARMS[1:]) or cfg.agent_b not in (*FOES,*NOVEL)
            or (cfg.agent_a==ARMS[0]) != (frozen is not None)):
        raise ValueError("Inconsistent player configuration")
    with reference_scope():
        names, extended, rivals = runner.NEURAL_NAMES, runner.EXTENDED, runner.RESERVED
        make0, build0, replay0, rival0 = runner.make_policy, competitive.load_models, competitive.replay, panel.Rival

        def build(requested):
            req = tuple(requested)
            if req!=(cfg.agent_a,cfg.agent_b):
                raise ValueError("Unexpected cell pairing")
            if req[0]==ARMS[2]:
                return build0(req)
            # The frozen 7D factory loads no opponent model. New rivals do not enter its inputs.
            bundle, meta = build0((VALUE,req[1] if req[1] in FOES else FOES[0]))
            if req[0] in ACTIVE:
                meta["trial"] = dict(method=cfg.agent_a, seed=cfg.seed, version=1, updates=False,
                                     rule=frozen[1] if frozen else None, reference=VALUE)
                meta["tie"] = "reference ties in legal order, trial uses recorded conditional probabilities"
            return bundle,meta

        def make(name,seed,counts=None,checkpoint=None):
            if name not in ACTIVE:
                return make0(name,seed,counts,checkpoint)
            if name!=cfg.agent_a:
                raise ValueError("Unexpected trial arm")
            teacher = LiveSearch(VALUE,checkpoint)
            kind = next((k for k,v in TRIAL.items() if v==name),MAIN)
            return Player(teacher,kind,seed,frozen[0] if frozen else None)

        def replay(rows, sides, models):
            if sides!={"a":cfg.agent_a,"b":cfg.agent_b}:
                raise ValueError("Unexpected replay sides")
            if cfg.agent_a in ACTIVE:
                return replay_choices(rows,models,make,cfg)
            return replay0(rows,sides,models)

        try:
            runner.NEURAL_NAMES = names+ACTIVE
            runner.EXTENDED = extended+ACTIVE
            runner.RESERVED = rivals+NOVEL
            panel.Rival = lambda name: Reserved(name) if name in NOVEL else rival0(name)
            runner.make_policy, competitive.load_models, competitive.replay = make,build,replay
            cfg.validate()
            yield
        finally:
            runner.NEURAL_NAMES, runner.EXTENDED, runner.RESERVED = names,extended,rivals
            runner.make_policy, competitive.load_models, competitive.replay = make0,build0,replay0
            panel.Rival = rival0
