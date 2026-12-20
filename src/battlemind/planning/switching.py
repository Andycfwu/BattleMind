"""Observer-only binary forecast with frozen conditional reply rankings."""
from dataclasses import dataclass
from pathlib import Path

import torch
from torch import nn

from ..acceptance import strict_json
from ..damage import estimate
from ..environment import ROOT, sha256
from ..schema import DecisionSnapshot
from .adaptive import INVENTORY
from .models import FEATURES, REPLIES, active_pair, validate
from .sequence import Replies, TOKENS, WIDTH, schema as previous_schema, tokens

CONFIG = ROOT / "configs/phase7.json"
EXTRA = (
    "opening", "first_ten", "recent_entry", "earlier_switch", "switch_support",
    "move_support", "ambiguous_support", "missing_support", "cannot_act_support",
    "replacement_support", "last_switch", "last_attack", "last_heal", "last_setup",
    "seen_bench", "ready_bench", "unseen_only", "known_only", "unknown_bench",
    "own_revealed", "attack_shown", "shown_pressure", "shown_ko", "known_relief",
)
VARIANTS = ("state", "public")


def context(obs: DecisionSnapshot) -> tuple[float, ...]:
    """What has happened publicly, including our own exposure to the other player."""
    validate(obs)
    if obs.request_kind != "move" or not (pair := active_pair(obs)):
        raise ValueError("Switch forecast needs two living actives and a move request")
    own, foe = pair
    earlier = tuple(e for e in obs.public_history if e.turn < obs.turn)
    window = [TOKENS[i] for i in tokens(obs)]
    switches = sum(t in REPLIES[:2] for t in window)
    moves = sum(t in REPLIES[2:] for t in window)
    entered = any(0 < e.turn and obs.turn - e.turn <= 2 and e.kind in ("switch", "drag")
                  and e.actor == f"opponent:{foe.slot}" for e in earlier)
    bench = [p for p in obs.opponent_revealed if not p.active and p.health.current > 0]
    ready = [p for p in bench if p.status not in ("slp", "frz", None)]
    revealed = sorted({e.values[0] for e in earlier if e.kind == "move" and e.values
                       and e.actor == f"own:{own.slot}" and e.values[0] in own.moves})

    def pressure(target):
        # Same neutral approximation as Phase 5. A missing profile has its own flag.
        hits = [d for mid in revealed
                if (d := estimate(own.species, target.species, mid, target.health))]
        return (min(1., max((h.expected_hp for h in hits), default=0.)),
                max((h.ko_low or 0. for h in hits), default=0.), bool(hits))

    threat, ko, supported = pressure(foe)
    safest = min((pressure(p)[0] for p in ready), default=threat)
    return (
        obs.turn == 1, obs.turn <= 10, entered, switches > 0, switches / WIDTH,
        moves / WIDTH, window.count("ambiguous") / WIDTH, window.count("unannounced") / WIDTH,
        window.count("cannot-act") / WIDTH, window.count("replacement") / WIDTH,
        window[-1] in REPLIES[:2], window[-1] == "attack", window[-1] == "heal", window[-1] == "setup",
        len(bench) / 5, len(ready) / 5, not bench and bool(obs.opponent_unseen),
        bool(bench) and obs.opponent_unseen == 0, obs.opponent_unseen is None,
        min(len(revealed), 4) / 4, supported, threat, ko, max(0., threat - safest),
    )


def factor(p: torch.Tensor, switch: torch.Tensor) -> torch.Tensor:
    """Replace branch mass only. Keep relative odds between replies within each branch."""
    if (p.ndim != 2 or p.shape[1] != len(REPLIES) or switch.shape != (len(p),)
            or not p.is_floating_point() or not switch.is_floating_point()
            or not torch.isfinite(p).all() or not torch.isfinite(switch).all()
            or (p < 0).any() or not torch.allclose(p.sum(1), torch.ones_like(p[:, 0]))
            or (switch <= 0).any() or (switch >= 1).any()):
        raise ValueError("Invalid probability inputs")
    first, rest = p[:, :2], p[:, 2:]
    a, b = first.sum(1), rest.sum(1)
    if (a <= 0).any() or (b <= 0).any():
        raise ValueError("Missing conditional reply mass")
    q = torch.cat([first / a[:, None] * switch[:, None],
                   rest / b[:, None] * (1 - switch[:, None])], dim=1)
    if not torch.isfinite(q).all() or not torch.allclose(q.sum(1), torch.ones_like(q[:, 0])):
        raise ValueError("Invalid joint reply probabilities")
    return q


def build():
    return nn.Sequential(nn.Linear(len(FEATURES) + len(EXTRA), 32), nn.SiLU(),
                         nn.Linear(32, 16), nn.SiLU(), nn.Linear(16, 1))


def inputs(x, extra, name):
    if (name not in VARIANTS or x.ndim != 2 or x.shape[1] != len(FEATURES)
            or extra.shape != (len(x), len(EXTRA)) or x.dtype != torch.float32
            or extra.dtype != torch.float32 or not torch.isfinite(x).all()
            or not torch.isfinite(extra).all() or (extra < 0).any() or (extra > 1).any()):
        raise ValueError("Invalid switch features")
    return torch.cat([x, extra if name == "public" else torch.zeros_like(extra)], dim=1)


@dataclass(frozen=True, slots=True)
class Head:
    name: str
    nets: tuple
    temperature: float
    bias: float

    @torch.inference_mode()
    def predict(self, x, extra):
        a = inputs(x, extra, self.name)
        z = torch.stack([m(a)[:, 0] for m in self.nets]).mean(0)
        if not torch.isfinite(z).all():
            raise ValueError("Nonfinite switch logit")
        return (z / self.temperature + self.bias).sigmoid().clamp(1e-6, 1 - 1e-6)


@dataclass(frozen=True, slots=True)
class RootReplies:
    """One-observation adapter. Keep the Phase 6 compute and downside signal fixed."""
    previous: Replies
    head: Head
    observation: DecisionSnapshot

    @torch.inference_mode()
    def predict(self, z, x, h):
        pred, signal = self.previous.predict(z, x, h)
        extra = torch.tensor([context(self.observation)], dtype=torch.float32)
        s = self.head.predict(x, extra)
        return {**pred, "adaptive": factor(pred["adaptive"], s)}, signal


def schema():
    return dict(version="switch-factor-1", state=list(FEATURES), extra=list(EXTRA),
                dimensions=[len(FEATURES) + len(EXTRA), 32, 16, 1], previous=previous_schema(),
                response_inventory=INVENTORY, source=sha256(Path(__file__)), plan=sha256(CONFIG))


def restore(record, freeze):
    cfg = strict_json(CONFIG.read_text("utf8"))["learning"]
    if (not isinstance(record, dict) or set(record) != {"schema", "freeze", "models", "seeds"}
            or record["freeze"] != freeze or not isinstance(record["models"], dict)
            or not isinstance(record["seeds"], list) or any(type(seed) is not int for seed in record["seeds"])
            or record["schema"] != schema() or record["seeds"] != cfg["seeds"]
            or set(record["models"]) != set(VARIANTS)):
        raise ValueError("Incompatible switch checkpoint")
    result = {}
    for name, item in record["models"].items():
        if (not isinstance(item, dict) or set(item) != {"temperature", "bias", "weights"}
                or type(item["temperature"]) is not float
                or item["temperature"] not in cfg["temperatures"] or type(item["bias"]) is not float
                or item["bias"] not in cfg["biases"] or not isinstance(item["weights"], list)
                or len(item["weights"]) != len(cfg["seeds"])):
            raise ValueError("Invalid switch calibration or seeds")
        nets = []
        for params in item["weights"]:
            model = build()
            expected = model.state_dict()
            if not isinstance(params, dict) or params.keys() != expected.keys():
                raise ValueError("Unexpected switch parameters")
            weights = {}
            for k, ref in expected.items():
                values = params[k]
                if (not isinstance(values, list) or len(values) != ref.shape[0]
                        or ref.ndim == 2 and any(not isinstance(r, list) or len(r) != ref.shape[1]
                                                 for r in values)
                        or any(type(v) is not float for row in values
                               for v in (row if ref.ndim == 2 else [row]))):
                    raise ValueError("Invalid switch weight type or dimensions")
                w = torch.tensor(values, dtype=torch.float32)
                if w.shape != ref.shape or not torch.isfinite(w).all():
                    raise ValueError("Invalid switch weights")
                weights[k] = w
            model.load_state_dict(weights, strict=True)
            nets.append(model.requires_grad_(False).eval())
        result[name] = Head(name, tuple(nets), item["temperature"], item["bias"])
    return result


def load(folder: Path, digest: str):
    def read(path, expected):
        if sha256(path) != expected:
            raise ValueError(f"Changed switch artifact {path.name}")
        return strict_json(path.read_text("utf8"))

    hashes = read(folder / "hashes.json", digest)
    frozen = read(folder / "freeze.json", hashes["freeze.json"])
    if frozen["schema"] != schema():
        raise ValueError("Wrong switch schema")
    return restore(read(folder / "switch.json", hashes["switch.json"]), hashes["freeze.json"])
