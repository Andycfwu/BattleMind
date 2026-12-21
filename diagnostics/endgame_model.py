"""A small frozen correction to Phase 5 logits, trained only on observed game scores."""
from dataclasses import dataclass
from pathlib import Path
import math

import numpy as np
import torch

from battlemind.acceptance import strict_json
from battlemind.environment import sha256
from battlemind.planning.models import FEATURES
from battlemind.planning.search import FORECAST_HASH

VERSION = "endgame-logit-1"
TERMS = ("bias", "base_logit", "lead", "unseen", "hp", "awake_hp", "disabled", "frozen",
         "wounded", "paralyzed", "active_hp", "exposure", "late_logit", "late_lead",
         "late_awake_hp", "late_exposure", "lead_impaired", "deficit_foe_impaired")
WIDTHS = {"scalar": 2, "capacity": len(TERMS)}
INDEX = {k:i for i,k in enumerate(FEATURES)}


def context(x):
    if x.ndim != 2 or x.shape[1] != len(FEATURES) or not np.isfinite(x).all():
        raise ValueError("Malformed Phase 5 input")
    f = lambda k: x[:, INDEX[k]]
    count = lambda k: np.rint(6*f(k))
    own = count("own_alive")
    foe = count("foe_alive")+count("foe_unseen")
    if (np.any(f("unseen_unknown")) or np.any(f("foe_unknown_hp")) or np.any(f("own_unknown_hp"))
            or np.any(own < 1) or np.any(foe < 1) or np.any(own > 6) or np.any(foe > 6)):
        raise ValueError("Need supported health and team-size observations")
    lead = own-foe
    late = np.minimum(own, foe) <= 2
    disabled = count("own_frozen")+count("own_asleep")
    hurt = count("own_wounded")
    impaired = (disabled+hurt) > 0
    return dict(lead=lead, late=late, impaired=impaired, disabled=disabled>0, hurt=hurt>0,
                paralyzed=count("own_paralyzed")>0, threat=f("foe_knockout") >= .5)


def design(x, p):
    """Counts/HP sums are in team members. Unseen members only enter counts."""
    p = np.asarray(p, dtype=float)
    if p.shape != (len(x),) or not np.all((p >= 0) & (p <= 1)):
        raise ValueError("Bad base probabilities")
    c = context(x)
    z = np.clip(p, 1e-6, 1-1e-6)
    z = np.log(z/(1-z))
    diff = lambda k: x[:, INDEX["own_"+k]] - x[:, INDEX["foe_"+k]]
    hp = 6*diff("hp")
    ready = hp-6*diff("disabled_hp")
    lead, late = c["lead"], c["late"]
    danger = -diff("knockout")
    other = sum(x[:, INDEX["foe_"+k]] for k in ("frozen", "asleep", "wounded")) > 0
    return np.column_stack((np.ones_like(z), z, lead, 6*x[:, INDEX["foe_unseen"]], hp, ready,
                            6*(diff("frozen")+diff("asleep")), 6*diff("frozen"), 6*diff("wounded"),
                            6*diff("paralyzed"), diff("active_hp"), danger, late*z, late*lead,
                            late*ready, late*danger, (lead>=2) & c["impaired"], (lead<=-2) & other))


@dataclass(frozen=True, slots=True)
class Correction:
    kind: str
    beta: tuple[float, ...]

    def __post_init__(self):
        if (self.kind not in WIDTHS or type(self.beta) is not tuple or len(self.beta) != WIDTHS[self.kind]
                or any(type(v) is not float or not math.isfinite(v) or abs(v)>20 for v in self.beta)):
            raise ValueError("Invalid correction parameters")

    def predict(self, matrix):
        if matrix.ndim != 2 or matrix.shape[1] != len(TERMS) or not np.isfinite(matrix).all():
            raise ValueError("Invalid calibration input")
        eta = matrix[:, 1] + matrix[:, :len(self.beta)] @ self.beta
        if not np.isfinite(eta).all():
            raise ValueError("Nonfinite corrected log odds")
        return np.exp(-np.logaddexp(0., -eta))


@dataclass(frozen=True, slots=True)
class Leaves:
    base: object
    correction: Correction

    def predict(self, x):
        return self.correction.predict(design(x.numpy(), self.base.predict(x)))


def fit(matrix, targets, games, kind):
    """Offset logistic regression. Each whole battle contributes one unit before averaging."""
    if (matrix.shape != (len(targets), len(TERMS)) or not np.isfinite(matrix).all()
            or not len(targets) or len(games) != len(targets) or not np.isin(targets, [0.,.5,1.]).all()):
        raise ValueError("Invalid training examples")
    _, inv, counts = np.unique(games, return_inverse=True, return_counts=True)
    w = torch.tensor(1./(len(counts)*counts[inv]), dtype=torch.float64)
    y = torch.as_tensor(targets, dtype=torch.float64)
    x = torch.as_tensor(matrix[:, :WIDTHS[kind]], dtype=torch.float64)
    theta = torch.zeros(x.size(1), dtype=torch.float64, requires_grad=True)
    optimizer = torch.optim.LBFGS([theta], max_iter=80, line_search_fn="strong_wolfe",
                                  tolerance_change=1e-12)

    def closure():
        optimizer.zero_grad()
        losses = torch.nn.functional.binary_cross_entropy_with_logits(x[:, 1]+x@theta, y, reduction="none")
        objective = losses @ w + .005*theta.square().sum()
        objective.backward()
        if not torch.isfinite(objective) or not torch.isfinite(theta.grad).all():
            raise ValueError("Unstable value fit")
        return objective

    optimizer.step(closure)
    closure()
    if theta.grad.abs().max() > 1e-4:
        raise ValueError("Value fit did not converge")
    return Correction(kind, tuple(theta.detach().tolist()))


def header(training):
    return dict(version=VERSION, features=list(FEATURES), terms=list(TERMS), forecast=FORECAST_HASH,
                source=sha256(Path(__file__)), training=training)


def load(path, digest, training):
    if sha256(path) != digest:
        raise ValueError("Changed checkpoint")
    record = strict_json(path.read_text("utf8"))
    params = record.pop("parameters", {})
    if record != header(training) or set(params) != set(WIDTHS):
        raise ValueError("Incompatible calibration checkpoint")
    return {k:Correction(k, tuple(v)) for k,v in params.items()}
