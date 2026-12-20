"""Public position and response forecasts shared by supervised fitting and search."""
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path

import numpy as np
from poke_env.data import GenData
import torch
from torch import nn

from ..acceptance import strict_json
from ..damage import estimate, stats
from ..environment import ROOT, sha256
from ..heuristic import effectiveness, hp_fraction, species_types
from ..schema import DecisionSnapshot, PokemonView

VERSION = "planning-forecasts-1"
MODEL_DIR = ROOT/"runs/planning-5-1/learn"
REPLIES = ("known-switch","new-switch","attack","trade","heal","status","setup","other")
MATERIAL = ("alive","hp","unknown_hp","unseen")
DETAIL = ("frozen","asleep","paralyzed","wounded","disabled_hp","active_hp","hp_missing",
          "active_frz","active_slp","active_par","active_other_status","recover_shown",
          "attack","defense","special","speed","attack_stage","special_stage","speed_stage",
          "type_pressure","damage","knockout","no_profile","moves_known")
FEATURES = tuple(prefix+name for prefix in ("own_","foe_") for name in MATERIAL+DETAIL) + (
    "turn","unseen_unknown","speed_edge","own_recent_switch","foe_recent_switch")
MATERIAL_INDEX = tuple(i for i,key in enumerate(FEATURES) if key.split("_",1)[-1] in MATERIAL)
TARGETS = {"value":1,"reply":len(REPLIES),"material":1,"linear":1,"linear_reply":len(REPLIES)}
TEMPERATURES = (.75,.875,1.,1.125,1.25,1.5)


def response(mid: str) -> str:
    move = GenData.from_gen(1).moves[mid]
    if mid in ("explosion","selfdestruct"):
        return "trade"
    if mid in ("recover","softboiled","rest"):
        return "heal"
    if move.get("basePower"):
        return "attack"
    if move.get("status") in ("slp","par"):
        return "status"
    if mid in ("swordsdance","amnesia","substitute","agility","reflect","lightscreen"):
        return "setup"
    return "other"


def validate(obs: DecisionSnapshot) -> None:
    if not isinstance(obs,DecisionSnapshot) or (obs.format,obs.schema_version) != ("gen1ou","1.1"):
        raise TypeError("Expected frozen Gen 1 observation")
    if any(p.hidden_moves is not None or p.moves_complete or p.health.precision == "exact"
           or p.effective_stats is not None for p in obs.opponent_revealed):
        raise ValueError("Unsupported opponent data")
    if obs.public_history and obs.public_history[-1].turn > obs.turn:
        raise ValueError("Future history")


def active_pair(obs):
    active = tuple(next((p for p in team if p.active and p.health.current),None)
                   for team in (obs.own_team,obs.opponent_revealed))
    return active if all(active) else None


@lru_cache(maxsize=8192)
def _traits(species, target):
    info = stats(species)
    if not info or not stats(target):
        raise ValueError("Unknown Gen 1 species")
    pressure = max(effectiveness(t,species_types(target)) for t in species_types(species))
    return (*(info[s]/160 for s in ("atk","def","spa","spe")), pressure/4)


def _side(team, p: PokemonView, target: PokemonView, unseen):
    # Sum observed health and retain a separate count of unobserved slots.
    alive = [m for m in team if m.health.current]
    hp = [hp_fraction(m) for m in alive]
    stages = dict(p.boosts)
    atk, defense, spa, spe, pressure = _traits(p.species,target.species)
    damage = [x for mid in p.moves if (x := estimate(p.species,target.species,mid,target.health))]
    return (len(alive)/6, sum(x or 0 for x in hp)/6, hp.count(None)/6, unseen/6,
            *(sum(m.status == s for m in alive)/6 for s in ("frz","slp","par")),
            sum(x is not None and x < .25 for x in hp)/6,
            sum(x or 0 for m,x in zip(alive,hp) if m.status in ("frz","slp"))/6,
            hp_fraction(p) or 0., p.health.maximum is None,
            *(p.status == s for s in ("frz","slp","par")),
            p.status not in ("healthy","frz","slp","par",None),
            bool({"recover","softboiled","rest"}.intersection(p.moves)),
            atk,defense,spa,spe, *(stages.get(s,0)/6 for s in ("atk","spa","spe")),
            pressure,min(1.,max((x.expected_hp for x in damage),default=0.)),
            max((x.ko_low or 0. for x in damage),default=0.),not damage, min(len(p.moves),4)/4)


def features(obs: DecisionSnapshot) -> tuple[float,...]:
    validate(obs)
    pair = active_pair(obs)
    if not pair:
        raise ValueError("No two living actives")
    own,foe = pair
    recent = set()
    for e in reversed(obs.public_history):
        if e.turn < max(obs.turn-2,1):
            break
        if e.actor and e.kind in ("switch","drag"):
            recent.add(e.actor.split(":")[0])
    return (*_side(obs.own_team,own,foe,0), *_side(obs.opponent_revealed,foe,own,obs.opponent_unseen or 0),
            min(obs.turn,100)/100,obs.opponent_unseen is None,
            (stats(own.species)["spe"]-stats(foe.species)["spe"])/160,
            "own" in recent, "opponent" in recent)


def build(name):
    size = len(MATERIAL_INDEX if name == "material" else FEATURES)
    out = TARGETS[name]
    if name in ("material","linear","linear_reply"):
        return nn.Linear(size,out)
    return nn.Sequential(nn.Linear(size,64),nn.SiLU(),nn.Linear(64,32),nn.SiLU(),nn.Linear(32,out))


@dataclass(frozen=True, slots=True)
class Forecast:
    models: tuple
    temperature: float
    name: str

    @torch.inference_mode()
    def predict(self, x: torch.Tensor):
        if self.name == "material":
            x = x[:,MATERIAL_INDEX]
        logits = torch.stack([m(x) for m in self.models]).mean(0) / self.temperature
        if not torch.isfinite(logits).all():
            raise ValueError("Nonfinite forecast")
        return (logits.softmax(1) if logits.shape[1] > 1 else logits[:,0].sigmoid()).numpy()


@dataclass(frozen=True, slots=True)
class Forecasts:
    value: Forecast
    reply: Forecast


def schema():
    return dict(version=VERSION, inputs=list(FEATURES), replies=list(REPLIES),
                source={p:sha256(ROOT/p) for p in (
                    "src/battlemind/planning/models.py","src/battlemind/heuristic.py",
                    "src/battlemind/damage.py","src/battlemind/schema.py","configs/phase5.json")},
                torch=str(torch.__version__))


def restore(record, name):
    if (record["schema"] != schema() or record["kind"] != name or name not in TARGETS
            or type(record["temperature"]) is not float or record["temperature"] not in TEMPERATURES
            or record["seeds"] != ([51,52,53] if name in ("value","reply") else [51])
            or len(record["weights"]) != len(record["seeds"])):
        raise ValueError("Incompatible forecasting model")
    models = []
    for weights in record["weights"]:
        net = build(name)
        expected = net.state_dict()
        if weights.keys() != expected.keys():
            raise ValueError("Changed weight keys")
        params = {}
        for k,a in weights.items():
            # Check types before casting to prevent JSON booleans becoming valid weights.
            if not isinstance(a,list) or not all(type(b) is float for row in a
                                                  for b in (row if isinstance(row,list) else [row])):
                raise ValueError("Invalid parameter type")
            v = torch.tensor(a,dtype=torch.float32)
            if v.shape != expected[k].shape or not torch.isfinite(v).all():
                raise ValueError("Invalid parameter array")
            params[k] = v
        net.load_state_dict(params,strict=True)
        models.append(net.eval().requires_grad_(False))
    return Forecast(tuple(models),record["temperature"],name)


def load_models(folder: Path, expected: str, names=("value","reply")):
    lock = folder/"hashes.json"
    if sha256(lock) != expected:
        raise ValueError("Changed supervised inventory")
    inventory = strict_json(lock.read_text("utf8"))
    def read(file):
        if sha256(folder/file) != inventory[file]:
            raise ValueError("Changed supervised artifact")
        return strict_json((folder/file).read_text("utf8"))
    freeze = read("freeze.json")
    if freeze["schema"] != schema():
        raise ValueError("Changed forecasting inputs")
    out = {}
    for name in names:
        record = read(name+".json")
        if record["freeze"] != inventory["freeze.json"]:
            raise ValueError("Wrong run provenance")
        out[name] = restore(record,name)
    return out
