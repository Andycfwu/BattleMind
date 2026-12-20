"""Phase 4B. Bounded one-step feature projections. No cloned battle or future menu."""
from dataclasses import dataclass
import json
from math import isfinite

import numpy as np
import torch

from .action_features import category
from .damage import distribution, hp_bounds, assumed_hp
from .dataset import load_predictor
from .environment import ROOT, sha256
from .heuristic import hp_fraction, species_types, effectiveness
from .learned_policy import PREDICTOR_SHA256
from .schema import DecisionSnapshot, PokemonView
from .supervised import LogisticModel
from .tactics import Tactic, DISABLED
from .value_phase2 import FEATURES, features, probabilities, restore

VERSION = "stay-projection-1"
VALUE_SHA256 = "eccbd2a9e3bb98a4e6ec2fc6d98e340044ede9c49f12934f4385ff4a7b67f1ea"
FREEZE_SHA256 = "5d23c7b1958f8f3e71a270b63c5e1acfecca86e29aad56b31c44506a1f8625ec"
INDEX = {name:i for i,name in enumerate(FEATURES)}


@dataclass(frozen=True, slots=True)
class Guidance:
    nets: tuple
    logistic: LogisticModel


@dataclass(frozen=True, slots=True)
class Projection:
    current: float
    switch_proxy: float
    # One delta and one uncertainty penalty per candidate. Unsupported branches contribute zero.
    stay_delta: dict[str,float]
    spread: dict[str,float]
    supported_mass: dict[str,float]
    adjustment: dict[str,float]


def load() -> Guidance:
    root = ROOT/"runs/value-phase2-1"
    predictor = ROOT/"models/v4-supervised.json"
    if (sha256(root/"freeze.json") != FREEZE_SHA256 or sha256(root/"full.json") != VALUE_SHA256
            or json.loads((root/"freeze.json").read_bytes())["full.json"] != VALUE_SHA256
            or sha256(predictor) != PREDICTOR_SHA256):
        raise ValueError("Frozen guidance inputs changed")
    return Guidance(tuple(restore(root/"full.json")), load_predictor(predictor)[1].logistic)


def switch_proxy(obs: DecisionSnapshot, logistic: LogisticModel) -> float:
    if obs.opponent_unseen == 0 and not any(not p.active and p.health.current for p in obs.opponent_revealed):
        return 0.
    p = logistic.predict(obs)
    if not isfinite(p) or not 0 <= p <= 1:
        raise ValueError("Invalid switch probability")
    return p


def _set_hp(x: np.ndarray, side: str, hp: float, mon: PokemonView) -> None:
    """Update only HP-dependent coordinates on a private copy of a feature vector."""
    prev = float(x[INDEX[side+"active_hp"]])
    x[INDEX[side+"hp_sum"]] = max(0., x[INDEX[side+"hp_sum"]]+(hp-prev)/6)
    x[INDEX[side+"active_hp"]] = hp
    if hp <= 0 < prev:
        x[INDEX[side+"alive_seen"]] -= 1/6
        x[INDEX[side+"fainted"]] += 1/6
        if mon.status in DISABLED:
            x[INDEX[side+"disabled"]] -= 1/6
        # Represent a known fainted active. The new opponent is unknown.
        for key in ("attack","special","speed"):
            x[INDEX[side+key]] = 0
        x[INDEX[side+"active_status"]] = 1


def _switch(x: np.ndarray, mon: PokemonView, foe: PokemonView) -> None:
    # Total visible team HP stays fixed. This changes only which member is active.
    x[INDEX["own_active_hp"]] = hp_fraction(mon)
    x[INDEX["own_active_status"]] = mon.status not in ("healthy",None)
    for key in ("attack","special","speed"):
        x[INDEX["own_"+key]] = 0.
    own, enemy = species_types(mon.species), species_types(foe.species)
    for key, source, target in (("own_type_pressure",own,enemy),("foe_type_pressure",enemy,own)):
        x[INDEX[key]] = max(effectiveness(t,target) for t in source)/4


def _strike(t: Tactic, user: PokemonView, foe: PokemonView, mid: str):
    # Conservative upper HP endpoint for KO; coalesce all surviving rolls at mean chip.
    d = t.damage
    maximum = assumed_hp(foe.species)
    bounds = hp_bounds(foe.health,maximum)
    if not d or d.ko_low is None or not bounds or d.maximum == 0:
        return
    mass = d.hit * t.reliability * (193/256 if user.status=="par" else 1.)
    lethal = d.ko_low*t.reliability*(193/256 if user.status=="par" else 1.)
    if lethal > 0:
        yield lethal, 0.
    if mass-lethal > 1e-8:
        remaining = sum((bounds[1]-damage)*p for damage,p in distribution(user.species,foe.species,mid)
                        if damage < bounds[1])
        yield mass-lethal, min(hp_fraction(foe),remaining*mass/(mass-lethal)/maximum)


def branches(obs: DecisionSnapshot, x: np.ndarray, t: Tactic):
    """Yield (mass, features) for a conservative, explicit stay branch only."""
    user, = (p for p in obs.own_team if p.active)
    foe, = (p for p in obs.opponent_revealed if p.active)
    action, = (a for a in obs.legal_actions if a.id == t.action)
    mid = action.move_id
    if hp_fraction(user) is None or hp_fraction(foe) is None:
        return
    if t.effect == "attack" and t.reliability == 1 and mid not in {"selfdestruct","explosion"}:
        for w,hp in _strike(t,user,foe,mid):
            y = x.copy()
            _set_hp(y,"foe_",hp,foe)
            # Reduced confidence in acting before a visible KO threat. No turn simulation.
            survival = 1.-(t.incoming_ko or 0.) if t.order == "slower_if_neutral" else 1.
            yield w*survival,y
    elif t.effect == "recover" and mid != "rest":
        y = x.copy()
        _set_hp(y,"own_",min(1.,hp_fraction(user)+t.healing),user)
        yield (193/256 if user.status=="par" else 1.),y
    elif t.effect == "switch":
        reserve, = (p for p in obs.own_team if p.slot == action.team_slot)
        hp = hp_fraction(reserve)
        if hp is None:
            return
        y = x.copy()
        _switch(y,reserve,foe)
        if t.incoming is not None and foe.status not in DISABLED:
            # A response stress case, not an estimate of the actual selected attack.
            yield .5,y
            stressed = y.copy()
            _set_hp(stressed,"own_",max(0.,hp-t.incoming),reserve)
            yield .5,stressed
        else:
            yield .5,y  # half-neutral shrinkage if response unsupported


@torch.inference_mode()
def project(obs: DecisionSnapshot, options: tuple[Tactic,...], model: Guidance) -> Projection | None:
    if category(obs) != "ordinary" or not options:
        return None
    p_switch = switch_proxy(obs,model.logistic)
    x = features(obs)
    states, weights = [x], {}
    for option in options:
        terms = []
        for w,y in branches(obs,x,option):
            if not isfinite(w) or not 0 <= w <= 1+1e-7:
                raise ValueError("Invalid projection weight")
            terms.append((len(states),w))
            states.append(y)
        weights[option.action] = terms
    batch = np.stack(states)
    if not np.isfinite(batch).all():
        raise ValueError("Nonfinite projected features")
    values = probabilities(model.nets,torch.from_numpy(batch)).astype(float)
    current = values[:,0]
    delta,spread,support,residual = {},{},{},{}
    for action, terms in weights.items():
        support[action] = sum(w for _,w in terms)
        if support[action] > 1+1e-7:
            raise ValueError("Invalid projected mass")
        change = sum((w*(values[:,j]-current) for j,w in terms), np.zeros_like(current))
        delta[action],spread[action] = float(change.mean()),float(change.std())
        # Unknown switch destination, misses and unsupported branches leave current value intact.
        raw = 2.*(1.-p_switch)*delta[action]/(1.+4.*spread[action])
        residual[action] = float(np.clip(raw,-.24,.24))
    return Projection(float(current.mean()),p_switch,delta,spread,support,residual)
