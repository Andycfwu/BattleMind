"""One centered randomized contrast, one regularized linear learner."""
from dataclasses import asdict, dataclass
from math import isfinite

import numpy as np

from battlemind.acceptance import strict_json
from battlemind.environment import sha256
from .contracts import NAMES

VERSION = "counterplay-ridge-v1"
RIDGE = .05
THRESHOLDS = (0., .04, .08)


def contrast(z, score, baseline):
    z, score, baseline = map(np.asarray, (z, score, baseline))
    if (not np.isin(z, (0,1)).all() or not np.isin(score, (0.,.5,1.)).all()
            or not ((0 <= baseline) & (baseline <= 1)).all()):
        raise ValueError("Invalid randomized outcome")
    return 2*(2*z.astype(float)-1)*(score-baseline)


@dataclass(frozen=True, slots=True)
class Rule:
    mean: tuple[float, ...]
    scale: tuple[float, ...]
    beta: tuple[float, ...]
    intercept: float
    threshold: float

    def __post_init__(self):
        for row in (self.mean, self.scale, self.beta):
            if type(row) is not tuple or len(row) != len(NAMES):
                raise ValueError("Model dimension")
        if (not all(type(k) is float and isfinite(k)
                    for k in (*self.mean,*self.scale,*self.beta,self.intercept,self.threshold))
                or min(self.scale) <= 0 or self.threshold not in THRESHOLDS):
            raise ValueError("Malformed parameters")

    def predict(self, x):
        a = np.asarray(x, dtype=float)
        if a.ndim not in (1, 2) or a.shape[-1] != len(NAMES) or not np.isfinite(a).all():
            raise ValueError("Bad input width or nonfinite value")
        out = ((a - self.mean)/self.scale) @ self.beta + self.intercept
        if not np.isfinite(out).all():
            raise ValueError("Nonfinite estimate")
        return out

    def checkpoint(self, provenance):
        return dict(schema=VERSION, columns=list(NAMES), ridge=RIDGE, provenance=provenance,
                    rule=asdict(self))


def restore(path, expected, provenance):
    if sha256(path) != expected:
        raise ValueError("Changed artifact")
    data = strict_json(path.read_text(encoding="utf8"))
    if (set(data) != {"schema","columns","ridge","provenance","rule"} or
            (data["schema"],data["columns"],data["ridge"],data["provenance"])
            != (VERSION,list(NAMES),RIDGE,provenance)):
        raise ValueError("Incompatible model")
    return Rule(**{k:tuple(v) if isinstance(v,list) else v for k,v in data["rule"].items()})


def fit(x, y):
    x, y = np.asarray(x, float), np.asarray(y, float)
    if (x.shape != (y.size, len(NAMES)) or y.ndim != 1 or not y.size
            or not np.isfinite(x).all() or not (np.abs(y) <= 2).all()):
        raise ValueError("Invalid training matrix")
    mu, sd = x.mean(0), x.std(0)
    sd[sd < 1e-8] = 1.
    design = (x-mu)/sd
    beta = np.linalg.solve(design.T @ design / len(y) + RIDGE*np.eye(len(mu)),
                           design.T @ (y-y.mean()) / len(y))
    return Rule(tuple(mu.tolist()), tuple(sd.tolist()), tuple(beta.tolist()), float(y.mean()), 0.)


def select(pred, y):
    pred, y = np.asarray(pred), np.asarray(y)
    if (not y.size or pred.shape != y.shape or not np.isfinite(pred).all()
            or not np.isfinite(y).all()):
        raise ValueError("Invalid validation rows")
    values = [(float(np.mean((pred > t)*y)), t) for t in THRESHOLDS]
    return max(values)[1], values


def weights(packs, seed, draws=10000):
    """Each pack has six unordered team pairs. Keep all games in each pair together."""
    rng = np.random.default_rng(seed)
    return rng.multinomial(6, [1/6]*6, size=(draws,packs)).reshape(draws,6*packs)


def interval(blocks, w):
    """Ratio of sums for possibly unequal coverage. For fixed schedules counts are equal."""
    b = np.asarray(blocks, float)
    if b.shape != (w.shape[1], 2) or not np.isfinite(b).all() or (b[:,1] < 0).any():
        raise ValueError("Invalid paired blocks")
    n = b[:,1].sum()
    s, d = (w @ b).T
    if not n or not (d > 0).all():
        raise ValueError("Insufficient block support")
    return dict(delta=float(b[:,0].sum()/n), interval=np.quantile(s/d,[.025,.975]).tolist(),
                games=int(n))
