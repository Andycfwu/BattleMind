"""Phase 7D. Supervised one-turn action values, with the tactical action as anchor."""
from collections import Counter
from copy import deepcopy
import math
from pathlib import Path

import torch
from torch import nn

from battlemind.acceptance import strict_json
from battlemind.action_features import category
from battlemind.environment import sha256
from battlemind.heuristic import hp_fraction
from battlemind.planning.models import FEATURES, REPLIES, features, response
from battlemind.schema import DecisionSnapshot
from battlemind.tactics import candidates

ACTION = ("utility", "reliability", "damage", "no_damage_estimate", "hit", "critical", "finish",
          "finish_unknown", "threat", "threat_unknown", "incoming_ko", "incoming_ko_unknown",
          "healing", "healing_unknown", "faster", "slower", "unknown_order", "switch", "reserve_hp",
          "reserve_unknown", "reserve_disabled", "sleep", "paralysis", "trapping", "hyperbeam",
          *REPLIES[2:])
COLUMNS = (*FEATURES, *("reply_"+k for k in REPLIES), "state_value", "entropy",
           *("anchor_"+k for k in ACTION), *("candidate_"+k for k in ACTION), "is_anchor")
SEED = 7413


def describe(action, tactic, party):
    d = tactic.damage
    target = party[action.team_slot] if action.kind == "switch" else None
    reserve = hp_fraction(target) if target else None
    family = response(action.move_id) if action.kind == "move" else None
    return (tactic.utility, tactic.reliability, min(d.expected_hp, 1.) if d else 0., d is None,
            d.hit if d else 0., d.critical if d else 0., (d.ko_low or 0.) if d else 0.,
            not d or d.ko_low is None, tactic.incoming or 0., tactic.incoming is None,
            tactic.incoming_ko or 0., tactic.incoming_ko is None, tactic.healing or 0.,
            tactic.healing is None, tactic.order == "faster_if_neutral", tactic.order == "slower_if_neutral",
            tactic.order == "unknown", bool(target), reserve or 0., reserve is None,
            bool(target and target.status in ("frz", "slp")), tactic.effect == "sleep",
            tactic.effect == "paralyze", action.move_id in ("wrap", "clamp"), action.move_id == "hyperbeam",
            *(family == k for k in REPLIES[2:]))


def encode(obs: DecisionSnapshot, actions, replies, entropy, value):
    state = features(obs)
    if (category(obs) != "ordinary" or len(actions) not in (2, 3) or len(set(actions)) != len(actions)
            or len(replies) != len(REPLIES) or not all(0 <= x <= 1 for x in replies)
            or not math.isclose(sum(replies), 1., abs_tol=1e-6)
            or not 0 <= value <= 1 or not 0 <= entropy <= 1.000001):
        raise ValueError("Invalid one-turn context")
    party = {m.slot: m for m in obs.own_team}
    tactics = {t.action: t for t in candidates(obs)}
    menu = {a.id: a for a in obs.legal_actions}
    if len(menu) != len(obs.legal_actions) or not set(actions) <= menu.keys() & tactics.keys():
        raise ValueError("Missing or illegal candidate")
    desc = [describe(menu[a], tactics[a], party) for a in actions]
    rows = [(*state, *replies, value, entropy, *desc[0], *x, i == 0) for i, x in enumerate(desc)]
    if any(len(row) != len(COLUMNS) or not all(map(math.isfinite, row)) for row in rows):
        raise ValueError("Malformed action-value input")
    return rows


class Network(nn.Module):
    def __init__(self):
        super().__init__()
        self.net = nn.Sequential(nn.Linear(len(COLUMNS), 64), nn.SiLU(),
                                 nn.Linear(64, 32), nn.SiLU(), nn.Linear(32, 1))

    def forward(self, x):
        return x[..., COLUMNS.index("state_value")] + self.net(x).squeeze(-1)


def losses(q, target, mask):
    """Each position contributes equally regardless of its number of alternatives."""
    if (mask.shape != q.shape or q.shape != target.shape or not mask[:, :2].all()
            or not torch.isfinite(q).all() or not torch.isfinite(target).all()):
        raise ValueError("Invalid action labels or prediction")
    error = (q-target)*mask
    absolute = error.square().sum(1)/mask.sum(1)
    relative = ((error[:, 1:]-error[:, :1]).square()*mask[:, 1:]).sum(1)/(mask.sum(1)-1)
    return relative + .25*absolute


def batch(rows):
    games = Counter(r["game"] for r in rows)
    if not rows:
        raise ValueError("Empty partition")
    x = torch.zeros(len(rows), 3, len(COLUMNS))
    y = torch.zeros(len(rows), 3)
    mask = torch.zeros_like(y, dtype=torch.bool)
    for i, r in enumerate(rows):
        n = len(r["actions"])
        if n not in (2, 3) or len(r["x"]) != n or len(r["y"]) != n:
            raise ValueError("Misaligned candidates")
        x[i, :n], y[i, :n], mask[i, :n] = torch.tensor(r["x"]), torch.tensor(r["y"]), True
    weights = torch.tensor([len(rows)/len(games)/games[r["game"]] for r in rows])
    return x, y, mask, weights


def fit(train, validation, guard):
    torch.manual_seed(SEED)
    model = Network()
    initial = deepcopy(model.state_dict())
    optimizer = torch.optim.AdamW(model.parameters(), lr=.002, weight_decay=.001)
    x, y, mask, weight = batch(train)
    vx, vy, vm, vw = batch(validation)
    history, best, steps = [], math.inf, 0
    for epoch in range(1, 25):
        guard()
        model.train()
        total = 0.
        for idx in torch.randperm(len(x)).split(64):
            optimizer.zero_grad(set_to_none=True)
            loss = (losses(model(x[idx]), y[idx], mask[idx])*weight[idx]).mean()
            if not torch.isfinite(loss):
                raise ValueError("Nonfinite loss")
            total += loss.item()*len(idx)
            loss.backward()
            nn.utils.clip_grad_norm_(model.parameters(), 1., error_if_nonfinite=True)
            optimizer.step()
            steps += 1
        model.eval()
        with torch.no_grad():
            score = (losses(model(vx), vy, vm)*vw).mean().item()
        if not math.isfinite(score):
            raise ValueError("Nonfinite validation")
        history.append(dict(epoch=epoch, train=total/len(x), validation=score))
        if score < best:
            best, selected, params = score, epoch, deepcopy(model.state_dict())
    change = sum((params[k]-v).square().sum().item() for k, v in initial.items())**.5
    if not 0 < change < math.inf:
        raise ValueError("No valid learning update")
    model.load_state_dict(params)
    return model.requires_grad_(False).eval(), dict(history=history, selected=selected, steps=steps,
        delta_l2=change, parameters=sum(p.numel() for p in model.parameters()))


def schema():
    return dict(version="gen1-one-turn-q-1", columns=list(COLUMNS), hidden=[64, 32],
                seed=SEED, source=sha256(Path(__file__)))


def checkpoint(model, freeze):
    return dict(schema=schema(), freeze=freeze, weights={k: v.tolist() for k, v in model.state_dict().items()})


def load(path, digest, freeze):
    if sha256(path) != digest:
        raise ValueError("Changed action-value checkpoint")
    record = strict_json(path.read_text("ascii"))
    model = Network()
    if (not isinstance(record, dict) or set(record) != {"schema", "freeze", "weights"}
            or record["schema"] != schema() or record["freeze"] != freeze
            or not isinstance(record["weights"], dict) or record["weights"].keys() != model.state_dict().keys()):
        raise ValueError("Incompatible checkpoint")
    state = {}
    for key, ref in model.state_dict().items():
        values = record["weights"][key]
        if (not isinstance(values, list) or len(values) != ref.shape[0]
                or ref.ndim == 2 and any(not isinstance(row, list) or len(row) != ref.shape[1] for row in values)
                or any(type(v) is not float for row in values for v in (row if ref.ndim == 2 else [row]))):
            raise ValueError("Invalid parameter shape or type")
        state[key] = torch.tensor(values, dtype=ref.dtype)
        if not torch.isfinite(state[key]).all():
            raise ValueError("Nonfinite parameter")
    model.load_state_dict(state, strict=True)
    return model.requires_grad_(False).eval()
