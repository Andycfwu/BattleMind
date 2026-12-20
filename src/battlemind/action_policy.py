"""Offline neural choice scorer. Only frozen observer inputs enter the model."""
from pathlib import Path

import numpy as np
import torch
from torch import nn

from .action_features import category, encode_menu
from .environment import sha256
from .heuristic import Gen1HeuristicAgent, hp_fraction
from .schema import DecisionSnapshot
from .trajectory_eligibility import read

VERSION = "action-net-1"
VARIANTS = ("full", "no_identity", "no_history")
STATUS = ("slp", "frz", "par", "brn", "psn", "tox", "healthy", "unknown")
EVENTS = ("move", "switch", "-damage")


def party(obs):
    return (*obs.own_team, *obs.opponent_revealed)


def vocabulary(observations, actions):
    mons = {key for obs in observations for p in party(obs)
            for key in ("species:" + p.species, *("move:" + mid for mid in p.moves))}
    return {"entity": sorted(mons), "action": list(actions)}


class Encoder:
    def __init__(self, vocab):
        self.entity = {s: i for i, s in enumerate(vocab["entity"])}
        self.action = {s: i for i, s in enumerate(vocab["action"])}

    def __call__(self, obs: DecisionSnapshot):
        menu = encode_menu(obs)
        if len(menu) > 9 or len(obs.own_team) > 6 or len(obs.opponent_revealed) > 6:
            raise ValueError("Unexpected Gen 1 dimensions")
        if any(e.turn > obs.turn or (obs.request_kind == "move" and e.turn == obs.turn)
               for e in obs.public_history):
            raise ValueError("Future event")
        # Six own and six revealed positions. Padding contributes zero after encoding.
        mons = np.zeros((12, len(self.entity)+17), np.float32)
        groups = np.zeros((4,12), np.float32)
        slots = {}
        for i,p in enumerate(party(obs)):
            own = i < len(obs.own_team)
            if not own and (p.moves_complete or p.hidden_moves is not None):
                raise ValueError("Private opponent data")
            if own:
                slots[p.slot] = i
            groups[(0 if own else 2) + int(not p.active), i] = 1 if p.active else 1/6
            for name in ("species:" + p.species, *("move:" + m for m in p.moves)):
                if name in self.entity:
                    mons[i,self.entity[name]] = 1
            hp = hp_fraction(p)
            status = p.status if p.status in STATUS else "unknown"
            mons[i,len(self.entity):] = [
                hp or 0, hp is None, p.health.precision == "exact", p.moves_complete,
                p.active, p.health.current == 0, *(status == s for s in STATUS),
                *(dict(p.boosts).get(k,0)/6 for k in ("atk","spa","spe"))]
        actions = np.zeros((9,len(self.action)),np.float32)
        targets = np.zeros((9,12),np.float32)
        for j,(a,raw) in enumerate(zip(menu,obs.legal_actions,strict=True)):
            for k,v in a.values:
                if k in self.action:
                    actions[j,self.action[k]] = v
            if raw.kind == "switch":
                targets[j,slots[raw.team_slot]] = 1
        context = np.zeros(16,np.float32)
        context[:4] = [min(obs.turn,100)/100, obs.trapped, (obs.opponent_unseen or 0)/6,
                       obs.opponent_unseen is None]
        for e in obs.public_history:
            age = obs.turn - e.turn
            if e.turn and age in (1,2) and e.kind in EVENTS and e.actor:
                context[4+(age-1)*6+3*int(e.actor.startswith("opponent:"))+EVENTS.index(e.kind)] += 1
        return mons, groups, actions, targets, context, np.arange(9)<len(menu)


def pack(encoded):
    return tuple(torch.from_numpy(np.stack(col)) for col in zip(*encoded,strict=True))


class ActionNet(nn.Module):
    def __init__(self, vocab, variant):
        super().__init__()
        if variant not in VARIANTS:
            raise ValueError("Unknown variant")
        self.mons = nn.Sequential(nn.Linear(len(vocab["entity"])+17,32), nn.ReLU())
        self.options = nn.Sequential(nn.Linear(len(vocab["action"]),80), nn.ReLU())
        self.score = nn.Sequential(nn.Linear(32*5+80+16,160), nn.ReLU(),
                                   nn.Linear(160,32), nn.ReLU(), nn.Linear(32,1))
        # Preserve dimensions and initialization across ablations.
        self.register_buffer("entity_mask", torch.tensor(
            [variant != "no_identity"] * len(vocab["entity"]) + [True]*17))
        self.register_buffer("context_mask", torch.tensor([True]*4 + [variant != "no_history"]*12))
        self.register_buffer("action_mask", torch.tensor([
            not ((variant == "no_identity" and k.startswith(("move:", "switch:", "engine:")))
                 or (variant == "no_history" and k == "switch_recent")) for k in vocab["action"]]))

    def forward(self, mons, groups, actions, targets, context, legal):
        h = self.mons(mons * self.entity_mask)
        state = torch.cat(((groups @ h).flatten(1), context*self.context_mask),1)
        x = torch.cat((state[:,None,:].expand(-1,9,-1), targets @ h,
                       self.options(actions * self.action_mask)),2)
        scores = self.score(x).squeeze(-1)
        if not scores.isfinite().all() or not legal.any(1).all():
            raise ValueError("Invalid legal logits")
        return scores.masked_fill(~legal, -torch.inf)


def restore(path, digest):
    if sha256(path) != digest:
        raise ValueError("Model digest mismatch")
    d = read(path)
    if d["version"] != VERSION or d["source"] != sha256(Path(__file__)):
        raise ValueError("Incompatible neural policy")
    for key in ("entity","action"):
        names = d["vocab"][key]
        if not names or names != sorted(set(names)) or not all(isinstance(s,str) for s in names):
            raise ValueError("Invalid vocabulary")
    net = ActionNet(d["vocab"], d["variant"])
    if set(d["weights"]) != set(dict(net.named_parameters())):
        raise ValueError("Unexpected weights")
    with torch.no_grad():
        for name, p in net.named_parameters():
            value = torch.tensor(d["weights"][name])
            if value.dtype != p.dtype or value.shape != p.shape or not value.isfinite().all():
                raise ValueError("Invalid neural parameter")
            p.copy_(value)
    return d["vocab"], net.eval().requires_grad_(False)


@torch.inference_mode()
def distribution(obs: DecisionSnapshot, encoder, nets):
    group = category(obs)
    if group != "ordinary":
        menu = encode_menu(obs)
        chosen = menu[0].id if group == "singleton" else Gen1HeuristicAgent().choose(obs)
        return ("only" if group == "singleton" else "v2"), np.array([float(a.id == chosen) for a in menu])
    batch = pack([encoder(obs)])
    p = torch.stack([net(*batch).double().softmax(1) for net in nets]).mean(0)
    return "neural", p[0,:len(obs.legal_actions)].numpy()
