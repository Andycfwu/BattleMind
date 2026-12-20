"""One supervised CPU job. Only development examples can enter the optimizer."""
from collections import Counter
from copy import deepcopy
from itertools import product

import numpy as np
import torch
from torch.nn import functional as F

from battlemind.comparison import inventory, write
from battlemind.environment import sha256
from battlemind.planning.switching import Head, VARIANTS, build, inputs, load, schema
from .phase7_budget import OUT, SPEC, authorized
from .phase7_data import development, preflight, sources

CFG = SPEC["learning"]


def binary(rows):
    if rows.y.ndim != 1 or (rows.y < 0).any() or (rows.y >= 8).any():
        raise ValueError("Missing or malformed target")
    return (rows.y < 2).float()


def loss(z, y, w):
    if z.shape != y.shape or y.shape != w.shape or not torch.isfinite(z).all():
        raise ValueError("Malformed or nonfinite switch logits")
    score = float(w @ F.binary_cross_entropy_with_logits(z, y, reduction="none").double())
    if not np.isfinite(score):
        raise ValueError("Nonfinite weighted loss")
    return score


def calibrate(z, y, w):
    scores = []
    for t, b in product(CFG["temperatures"], CFG["biases"]):
        scores.append((loss(z / t + b, y, w), abs(t - 1), abs(b), t, b))
    _, _, _, t, b = min(scores)
    return t, b, [dict(temperature=u, bias=v, loss=s) for s, _, _, u, v in scores]


def train_one(seed, fit, valid, name):
    torch.manual_seed(seed)
    net = build()
    optimizer = torch.optim.AdamW(net.parameters(), lr=CFG["learning_rate"], weight_decay=CFG["weight_decay"])
    x, vx = (inputs(r.x, r.extra, name) for r in (fit, valid))
    y, vy = binary(fit), binary(valid)
    n = len(x)
    w = (n * fit.w).float()
    generator = torch.Generator().manual_seed(seed)
    best, trace = float("inf"), []
    for epoch in range(1, CFG["epochs"] + 1):
        total, peak, clipped, updates = 0., 0., 0, 0
        for i in torch.randperm(n, generator=generator).split(CFG["batch"]):
            optimizer.zero_grad(set_to_none=True)
            z = net(x[i])[:, 0]
            objective = (F.binary_cross_entropy_with_logits(z, y[i], reduction="none") * w[i]).mean()
            if not torch.isfinite(objective):
                raise ValueError("Nonfinite training loss")
            objective.backward()
            norm = float(torch.nn.utils.clip_grad_norm_(net.parameters(), CFG["norm"], error_if_nonfinite=True))
            peak = max(norm, peak)
            clipped += norm > CFG["norm"]
            optimizer.step()
            updates += 1
            total += objective.item() * len(i) / n
        with torch.no_grad():
            score = loss(net(vx)[:, 0], vy, valid.w)
        if score < best:
            best, selected, state = score, epoch, deepcopy(net.state_dict())
        trace.append(dict(epoch=epoch, fit=total, validation=score, peak=peak, clipped=clipped, updates=updates))
    net.load_state_dict(state)
    return net.requires_grad_(False).eval(), dict(seed=seed, selected=selected, epochs=trace)


def fit():
    ledger = authorized("learn")
    folder = OUT / "learn"
    folder.mkdir(exist_ok=False)
    torch.set_num_threads(1)
    torch.use_deterministic_algorithms(True)
    fixed, _ = preflight()
    code = sources()
    parts, assignment = development()
    write(folder / "partitions.json", assignment)
    population = {}
    for part, batch in parts.items():
        population[part] = dict(rows=len(batch.rows), switches=int(binary(batch).sum()),
                                games=len({s.game for s in batch.rows}),
                                opponents=Counter(s.opponent for s in batch.rows),
                                switch_sources=Counter(s.opponent for s in batch.rows if s.y < 2))
    write(folder / "freeze.json", dict(schema=schema(), frozen=ledger["frozen"], source=code,
          controls=fixed, previous=SPEC["previous"], settings=CFG, population=population,
          assignment=sha256(folder / "partitions.json")))
    freeze = sha256(folder / "freeze.json")
    print("Verified development population", population)
    cal = parts["calibration"]
    params, traces, expected = {}, {}, {}
    for name in VARIANTS:
        nets, logs = zip(*(train_one(s, parts["fit"], parts["validation"], name) for s in CFG["seeds"]))
        x = inputs(cal.x, cal.extra, name)
        logits = torch.stack([n(x)[:, 0] for n in nets]).mean(0)
        temperature, bias, grid = calibrate(logits, binary(cal), cal.w)
        expected[name] = Head(name, nets, temperature, bias).predict(cal.x, cal.extra)
        params[name] = dict(temperature=temperature, bias=bias,
                            weights=[{k: v.tolist() for k, v in n.state_dict().items()} for n in nets])
        traces[name] = dict(training=logs, grid=grid, parameters=sum(v.numel() for n in nets for v in n.parameters()))
        print(name, [r["selected"] for r in logs], "temperature", temperature, "bias", bias)
    write(folder / "switch.json", dict(schema=schema(), seeds=CFG["seeds"], freeze=freeze, models=params))
    write(folder / "training.json", traces)
    if sources() != code or preflight()[0] != fixed:
        raise ValueError("Changed learning source or controls")
    write(folder / "hashes.json", inventory(folder))
    restored = load(folder, sha256(folder / "hashes.json"))
    for name, head in restored.items():
        if not torch.equal(expected[name], head.predict(cal.x, cal.extra)):
            raise ValueError("Switch predictions changed across reload")
    print("Reload exact on", len(cal.rows), "calibration examples for each ensemble")


if __name__ == "__main__":
    fit()
