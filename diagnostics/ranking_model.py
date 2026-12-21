"""Pairwise preference distillation using exactly the Phase 7D action encoder."""
from collections import Counter
from copy import deepcopy
from math import isfinite
from pathlib import Path

import torch
from torch.nn import functional as F

from battlemind.acceptance import strict_json
from battlemind.environment import sha256
from . import qvalue_model as q

TEMPERATURE = .10


def pair_loss(pred, target, tactics, mask):
    """Soft RankNet over the two or three real alternatives in each position."""
    if (pred.ndim != 2 or pred.shape[1] != 3 or mask.shape != pred.shape
            or mask.dtype != torch.bool or not mask[:, :2].all()
            or any(t.shape != pred.shape or not torch.isfinite(t).all()
                   for t in (pred, target, tactics))):
        raise ValueError("Malformed preference batch")
    i, j = (0, 0, 1), (1, 2, 2)
    valid = mask[:, i] & mask[:, j]

    def margins(scores):
        return (scores[:, i]-scores[:, j])/TEMPERATURE

    teacher = tactics + (4*(target-target[:, :1])).clamp(-.6, .6)
    student = tactics + 4*(pred-pred[:, :1])
    loss = F.binary_cross_entropy_with_logits(margins(student), margins(teacher).sigmoid(), reduction="none")
    return loss.masked_fill(~valid, 0).sum(1)/valid.sum(1)


def batch(rows):
    x, y, mask, weight = q.batch(rows)
    tactics = torch.zeros_like(y)
    for i, row in enumerate(rows):
        if len(row["tactics"]) != len(row["actions"]) or len(set(row["actions"])) != len(row["actions"]):
            raise ValueError("Misaligned preference scores")
        tactics[i, :len(row["actions"])] = torch.tensor(row["tactics"])
    return x, y, tactics, mask, weight


def fit(train, validation, guard):
    torch.manual_seed(q.SEED)
    net = q.Network()
    initial = deepcopy(net.state_dict())
    optimizer = torch.optim.AdamW(net.parameters(), lr=.002, weight_decay=.001)
    x, y, t, m, w = batch(train)
    vx, vy, vt, vm, vw = batch(validation)
    history, best, steps = [], float("inf"), 0
    for epoch in range(1, 25):
        guard()
        net.train()
        total = 0.
        for idx in torch.randperm(len(x)).split(64):
            optimizer.zero_grad(set_to_none=True)
            loss = (pair_loss(net(x[idx]), y[idx], t[idx], m[idx])*w[idx]).mean()
            if not torch.isfinite(loss):
                raise ValueError("Nonfinite preference loss")
            loss.backward()
            torch.nn.utils.clip_grad_norm_(net.parameters(), 1., error_if_nonfinite=True)
            optimizer.step()
            steps += 1
            total += loss.item()*len(idx)
        net.eval()
        with torch.no_grad():
            score = (pair_loss(net(vx), vy, vt, vm)*vw).mean().item()
        if not isfinite(score):
            raise ValueError("Nonfinite validation")
        history.append(dict(epoch=epoch, train=total/len(x), validation=score))
        if score < best:
            best, selected, params = score, epoch, deepcopy(net.state_dict())
    delta = sum((params[k]-v).square().sum().item() for k, v in initial.items())**.5
    if not 0 < delta < float("inf"):
        raise ValueError("No finite parameter change")
    net.load_state_dict(params)
    counts = {}
    for key, rows in (("fit", train), ("validation", validation)):
        sizes = Counter(len(r["actions"]) for r in rows)
        counts[key] = dict(games=len({r["game"] for r in rows}), positions=len(rows),
                           pairs=sizes[2]+3*sizes[3], three_way=sizes[3])
    return net.requires_grad_(False).eval(), dict(history=history, selected=selected, steps=steps,
        delta_l2=delta, parameters=sum(p.numel() for p in net.parameters()), data=counts)


def schema():
    return dict(version="gen1-pairwise-1", temperature=TEMPERATURE, base=q.schema(),
                source=sha256(Path(__file__)))


def checkpoint(net, provenance):
    return dict(schema=schema(), training=provenance,
                weights={k: v.tolist() for k, v in net.state_dict().items()})


def load(path, digest, provenance):
    if sha256(path) != digest:
        raise ValueError("Changed ranking checkpoint")
    record = strict_json(path.read_text("ascii"))
    net = q.Network()
    if (not isinstance(record, dict) or set(record) != {"schema", "training", "weights"}
            or record["schema"] != schema() or record["training"] != provenance
            or not isinstance(record["weights"], dict) or record["weights"].keys() != net.state_dict().keys()):
        raise ValueError("Incompatible ranking checkpoint")
    state = {}
    for key, ref in net.state_dict().items():
        values = record["weights"][key]
        if (not isinstance(values, list) or len(values) != ref.shape[0]
                or ref.ndim == 2 and any(not isinstance(row, list) or len(row) != ref.shape[1] for row in values)
                or any(type(v) is not float for row in values for v in (row if ref.ndim == 2 else [row]))):
            raise ValueError("Invalid ranking weight")
        state[key] = torch.tensor(values, dtype=ref.dtype)
        if not torch.isfinite(state[key]).all():
            raise ValueError("Nonfinite ranking weight")
    net.load_state_dict(state, strict=True)
    return net.requires_grad_(False).eval()
