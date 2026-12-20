"""Public event tokens and frozen, residual opponent-response models for Phase 6."""
from dataclasses import dataclass
from math import log
from pathlib import Path

import torch
from torch import nn
from torch.nn import functional as F

from ..acceptance import strict_json
from ..environment import ROOT, sha256
from ..opponent_memory import UNCERTAIN_MOVES, public_switches
from ..schema import DecisionSnapshot
from .models import FEATURES, REPLIES, response, schema as base_schema, validate
from .search import FORECAST_HASH

WIDTH = 12
# Values 1 to 8 cover public event proxies for the eight classes. Zero is left padding.
TOKENS = ("pad",*REPLIES,"replacement","cannot-act","ambiguous","unannounced")
PLAN = ROOT/"configs/phase6.json"
FOLDER = ROOT/"runs/uncertainty-6-1/learn"


def tokens(obs: DecisionSnapshot) -> tuple[int,...]:
    """At most one symbol for each earlier turn. No event is a private choice label."""
    validate(obs)
    history = obs.public_history
    if any(a.turn>b.turn for a,b in zip(history,history[1:])):
        raise ValueError("Reversed public history")
    first = max(1,obs.turn-WIDTH)
    turns = [[] for _ in range(obs.turn-first)]
    switches = public_switches(history)
    revealed = set()
    uncertain = set()
    for i,e in enumerate(history):
        if e.turn >= obs.turn:
            break
        if e.kind=="move" and e.values and e.values[0] in UNCERTAIN_MOVES:
            uncertain.update((e.turn,e.turn+1,e.turn+2))
        if not (e.actor or "").startswith("opponent:"):
            continue
        if e.kind in ("switch","drag"):
            meaning = switches[i]
            symbol = "known-switch" if e.actor in revealed else "new-switch"
            revealed.add(e.actor)
            if meaning!="voluntary_public_switch":
                symbol = "replacement" if meaning=="forced_replacement" else "ambiguous"
        elif e.kind=="cant":
            symbol = "cannot-act"
        elif e.kind=="move":
            try:
                symbol = response(e.values[0]) if e.values else "ambiguous"
            except KeyError:
                symbol = "ambiguous"
        else:
            continue
        if e.turn>=first:
            turns[e.turn-first].append(symbol)
    out = []
    for t,events in enumerate(turns,first):
        # Includes a move followed by faint and replacement in the same public turn.
        symbol = ("ambiguous" if t in uncertain or len(events)>1 else
                  events[0] if events else "unannounced")
        out.append(TOKENS.index(symbol))
    return (0,)*(WIDTH-len(out))+tuple(out)


class Correction(nn.Module):
    """Capped additive logit correction to the frozen ensemble. No recurrent state between calls."""
    def __init__(self, history):
        super().__init__()
        self.history = history
        if history:
            self.rnn = nn.GRU(len(TOKENS),16,batch_first=True)
        self.head = nn.Sequential(nn.Linear(len(FEATURES)+(16 if history else 0),32),
                                  nn.SiLU(),nn.Linear(32,len(REPLIES)))
        nn.init.zeros_(self.head[-1].weight)
        nn.init.zeros_(self.head[-1].bias)

    def forward(self,x,h):
        if self.history:
            events = F.one_hot(h,num_classes=len(TOKENS)).float()
            _,last = self.rnn(events)
            x = torch.cat([x,last[0]],dim=1)
        return 2*torch.tanh(self.head(x)/2)


def base_logits(reply,x):
    out = torch.stack([net(x) for net in reply.models]).mean(0)/reply.temperature
    if not torch.isfinite(out).all():
        raise ValueError("Nonfinite base logits")
    return out


def adjust(z, calibration):
    temp,offset = calibration
    corrected = z/temp
    corrected[...,:2] += offset
    return corrected


def supports(h):
    return ((h>0) & (h<=len(REPLIES))).sum(1)


def entropy(q):
    return -(q*q.clamp_min(1e-12).log()).sum(-1)


@dataclass(frozen=True,slots=True)
class Replies:
    state: tuple
    gru: tuple
    scales: dict
    frequency: tuple

    @torch.inference_mode()
    def predict(self,z,x,h,*,diagnostics=False):
        if (not torch.isfinite(z).all() or not torch.isfinite(x).all()
                or h.shape!=(len(x),WIDTH) or z.shape!=(len(x),len(REPLIES))
                or h.min()<0 or h.max()>=len(TOKENS)):
            raise ValueError("Invalid correction input")
        base = adjust(z,self.scales["base"]).softmax(-1)
        logits = torch.stack([z+net(x,h) for net in self.gru])
        calibrated = adjust(logits,self.scales["gru"])
        gru = calibrated.mean(0).softmax(-1)
        q = calibrated.softmax(-1)
        # Average member total variation to their arithmetic mean. A proxy for disagreement.
        spread = .5*(q-q.mean(0)).abs().sum(-1).mean(0)
        n = supports(h)
        blend = (n/(n+3)) * (1-4*spread).clamp(0,1)
        mixture = torch.lerp(base,gru,blend[:,None])
        pred = {"calibrated":base,"gru":gru,"adaptive":mixture}
        if diagnostics:
            freq = torch.tensor(self.frequency,dtype=x.dtype).expand_as(z)
            counts = F.one_hot(h,num_classes=len(TOKENS)).sum(1)[:,1:1+len(REPLIES)]
            pred.update(original=z.softmax(-1),frequency=freq,
                        counts=(counts+6*freq)/(n+6)[:,None])
            for name,models,sequence in (("state",self.state,h),("blank",self.gru,torch.zeros_like(h))):
                scores = torch.stack([z+net(x,sequence) for net in models]).mean(0)
                pred[name] = adjust(scores,self.scales["gru" if name=="blank" else name]).softmax(-1)
        if not all(torch.isfinite(p).all() and torch.allclose(p.sum(-1),torch.ones_like(blend))
                   and (p>=0).all() for p in pred.values()):
            raise ValueError("Invalid reply mass")
        return pred,dict(support=n,disagreement=spread,blend=blend,entropy=entropy(mixture)/log(len(REPLIES)))


def schema():
    files = [Path(__file__),ROOT/"src/battlemind/opponent_memory.py",PLAN]
    return dict(version="response-residual-1",base=base_schema(),frozen_forecasts=FORECAST_HASH,
                width=WIDTH,tokens=list(TOKENS),source={p.name:sha256(p) for p in files})


def restore(record,freeze):
    setup = strict_json(PLAN.read_text("utf8"))["learning"]
    if (set(record)!={"schema","freeze","scales","weights","seeds","frequency"} or record["schema"]!=schema()
            or record["freeze"]!=freeze or record["seeds"]!=setup["seeds"]
            or set(record["weights"])!={"state","gru"} or set(record["scales"])!={"base","state","gru"}):
        raise ValueError("Incompatible response checkpoint")
    freq = record["frequency"]
    if (len(freq)!=len(REPLIES) or not all(type(p) is float and 0<p<1 for p in freq)
            or abs(sum(freq)-1)>1e-7):
        raise ValueError("Malformed prior")
    scales = {}
    for name,(t,b) in record["scales"].items():
        if (type(t) is not float or t not in setup["temperatures"]
                or type(b) is not float or b not in setup["switch_bias"]):
            raise ValueError("Invalid calibration")
        scales[name] = (t,b)
    nets = {}
    for mode,states in record["weights"].items():
        if len(states)!=len(record["seeds"]):
            raise ValueError("Incomplete ensemble")
        group = []
        for state in states:
            net = Correction(mode=="gru")
            expected = net.state_dict()
            if state.keys()!=expected.keys():
                raise ValueError("Wrong parameters")
            weights = {}
            for k,values in state.items():
                if not isinstance(values,list) or any(type(p) is not float for row in values
                                                       for p in (row if isinstance(row,list) else [row])):
                    raise ValueError("Invalid parameter type")
                a = torch.tensor(values,dtype=torch.float32)
                if a.shape!=expected[k].shape or not torch.isfinite(a).all():
                    raise ValueError("Invalid response parameters")
                weights[k] = a
            net.load_state_dict(weights,strict=True)
            group.append(net.eval().requires_grad_(False))
        nets[mode] = tuple(group)
    return Replies(**nets,scales=scales,frequency=tuple(freq))


def load(expected,folder=FOLDER):
    if sha256(folder/"hashes.json")!=expected:
        raise ValueError("Wrong Phase 6 manifest")
    inventory = strict_json((folder/"hashes.json").read_text("utf8"))
    def get(name):
        if sha256(folder/name)!=inventory[name]:
            raise ValueError("Changed response artifact")
        return strict_json((folder/name).read_text("utf8"))
    frozen = get("freeze.json")
    if frozen["schema"]!=schema():
        raise ValueError("Wrong response schema")
    return restore(get("responses.json"),inventory["freeze.json"])
