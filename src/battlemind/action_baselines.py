"""Offline, menu-conditional imitation baselines. No live policy registration."""
import argparse
from collections import Counter, defaultdict
from dataclasses import asdict
import json
import math
from pathlib import Path
import time

import numpy as np
import psutil
import torch

from .action_data import CENSUS, INVENTORY, load_development
from .action_features import VERSION, encode_menu
from .environment import ROOT, sha256
from .trajectory_eligibility import read
from .value_phase2 import features as value_features

GRID = (.01, .001, .0001)
FIT, CHECK = "development_fit", "development_check"


def weights(items):
    """Each represented game has equal weight, divided over sides then choices."""
    sides = Counter((r.key, r.side) for r in items)
    games = Counter(key for key, _ in sides)
    return np.array([1 / len(games) / games[r.key] / sides[r.key, r.side] for r in items])


def controls(fit):
    if not fit or any(r.partition != FIT or r.group != "ordinary" for r in fit):
        raise ValueError("Only ordinary fit rows may supply controls")
    vocab = sorted({k for r in fit for a in r.candidates for k, _ in a.values})
    available = Counter(a.token for r in fit for a in r.candidates)
    chosen = Counter(r.candidates[r.target].token for r in fit)
    rates = {k: (chosen[k] + 1) / (n + 2) for k, n in available.items()}
    return vocab, rates


class Menus:
    """Pack only legal alternatives. A sentinel logit masks all padding."""
    def __init__(self, items, vocab):
        self.items = items
        self.w = torch.from_numpy(weights(items))
        self.y = torch.tensor([r.target for r in items])
        self.sizes = np.array([len(r.candidates) for r in items])
        self.mask = torch.arange(int(self.sizes.max()))[None, :] < torch.tensor(self.sizes)[:, None]
        self.index = torch.full(self.mask.shape, int(self.sizes.sum()), dtype=torch.long)
        self.index[self.mask] = torch.arange(int(self.sizes.sum()))
        columns = {key: i for i, key in enumerate(vocab)}
        x = np.zeros((int(self.sizes.sum()), len(columns)), dtype=np.float64)
        for i, a in enumerate(a for r in items for a in r.candidates):
            for key, value in a.values:
                if key in columns:
                    x[i, columns[key]] = value
        self.x = torch.from_numpy(x)

    def padded(self, scores):
        if not torch.isfinite(scores).all():
            raise ValueError("Nonfinite legal score")
        return torch.cat((scores, scores.new_full((1,), -torch.inf)))[self.index]

    def nll(self, coef):
        logits = self.padded(self.x @ coef)
        return self.w @ torch.nn.functional.cross_entropy(logits, self.y, reduction="none")

    def predictions(self, scores):
        probs = self.padded(scores).softmax(1)
        if (not probs.isfinite().all() or probs[~self.mask].any()
                or (probs[self.mask] <= 0).any() or not torch.allclose(probs.sum(1), torch.ones_like(self.w))):
            raise ValueError("Invalid probability distribution")
        return probs.numpy()


def fit_linear(train, valid):
    if (any(r.partition != FIT or r.group != "ordinary" for r in train.items)
            or any(r.partition != CHECK or r.group != "ordinary" for r in valid.items)
            or {r.key for r in train.items} & {r.key for r in valid.items}):
        raise ValueError("Contaminated partition")
    models = []
    for penalty in GRID:
        coef = torch.zeros(train.x.shape[1], dtype=torch.float64, requires_grad=True)
        optimizer = torch.optim.LBFGS([coef], max_iter=150, line_search_fn="strong_wolfe",
                                      tolerance_change=1e-12, tolerance_grad=1e-9)

        def closure():
            optimizer.zero_grad()
            loss = train.nll(coef) + penalty / 2 * coef.square().sum()
            loss.backward()
            return loss

        optimizer.step(closure)
        closure()
        grad = coef.grad.abs().max().item()
        if not math.isfinite(grad) or grad > 1e-5:
            raise ValueError("Conditional logit did not converge")
        with torch.no_grad():
            models.append(dict(l2=penalty, iterations=optimizer.state[coef]["n_iter"],
                               max_gradient=grad, fit=train.nll(coef).item(),
                               check=valid.nll(coef).item(), coefficients=coef.tolist()))
    return min(models, key=lambda m: m["check"]), models


def save(path, data):
    with path.open("x", encoding="utf8") as f:
        json.dump(data, f, indent=2, allow_nan=False)


def restore(path, digest):
    if sha256(path) != digest:
        raise ValueError("Changed checkpoint")
    data = read(path)
    vocab = data["vocabulary"]
    coef = data["coefficients"]
    rates = data["frequency"]
    if (data["schema"] != VERSION or data["inventory"] != INVENTORY
            or not vocab or not all(isinstance(k, str) for k in vocab)
            or vocab != sorted(set(vocab)) or len(coef) != len(vocab)
            or not all(type(x) is float and math.isfinite(x) for x in coef)
            or not rates or not all(type(v) is float and 0 < v < 1 for v in rates.values())
            or data["l2"] not in GRID):
        raise ValueError("Incompatible action checkpoint")
    return data


def predict(batch, model):
    coef = torch.tensor(model["coefficients"], dtype=torch.float64)
    freq = [math.log(model["frequency"].get(a.token, .5))
            for r in batch.items for a in r.candidates]
    scores = batch.x @ coef
    return {"uniform": batch.predictions(torch.zeros_like(scores)),
            "frequency": batch.predictions(torch.tensor(freq, dtype=torch.float64)),
            "linear": batch.predictions(scores)}


def metrics(batch, probs):
    y = batch.y.numpy()
    rank = np.argsort(-probs, axis=1, kind="stable")
    pred = rank[:, 0]
    idx = np.arange(len(y))
    nll = -np.log(probs[idx, y])
    hit = pred == y
    top3 = (rank[:, :3] == y[:, None]).any(1)
    switch = np.zeros_like(probs, dtype=bool)
    groups = defaultdict(list)
    for i, r in enumerate(batch.items):
        switch[i, :len(r.candidates)] = [a.token.startswith("switch:") for a in r.candidates]
        groups["policy/" + r.policy].append(i)
        groups["choice/" + r.candidates[r.target].token.split(":")[0]].append(i)
        groups["turn/" + ("early" if r.turn <= 10 else "middle" if r.turn <= 25 else "late")].append(i)
    confidence = probs.max(1)
    w = batch.w.numpy()
    def summary(indices):
        selected = [batch.items[i] for i in indices]
        sub = weights(selected)
        return dict(rows=len(selected), games=len({r.key for r in selected}),
                    sides=len({(r.key, r.side) for r in selected}),
                    nll=float(sub @ nll[indices]), top1=float(sub @ hit[indices]),
                    top3=float(sub @ top3[indices]))
    bins = []
    for j in range(10):
        b = np.minimum((confidence * 10).astype(int), 9) == j
        if b.any():
            bins.append(dict(lower=j/10, rows=int(b.sum()), weight=float(w[b].sum()),
                             confidence=float(np.average(confidence[b], weights=w[b])),
                             accuracy=float(np.average(hit[b], weights=w[b]))))
    actual = switch[idx, y]
    predicted = switch[idx, pred]
    return dict(overall=summary(idx), groups={k: summary(v) for k, v in groups.items()},
                top1_bins=bins, illegal_mass=float(probs[~batch.mask.numpy()].sum()),
                illegal_choices=int((pred >= batch.sizes).sum()),
                switch_brier=float(w @ ((probs * switch).sum(1) - actual)**2),
                confusion=dict(Counter(f"{'switch' if a else 'move'}/{'switch' if b else 'move'}"
                                       for a,b in zip(actual,predicted)))), nll


def paired(batch, diff):
    keys = [r.key for r in batch.items]
    _, inverse = np.unique(keys, return_inverse=True)
    w = batch.w.numpy()
    means = np.bincount(inverse, weights=w * diff) / np.bincount(inverse, weights=w)
    sample = np.random.default_rng(42).choice(means, (1000, len(means))).mean(1)
    return dict(delta=float(means.mean()), interval=np.quantile(sample, [.025,.975]).tolist())


def opening_example(observations):
    seen = {}
    for obs in observations:
        vector = value_features(obs).tobytes()
        menu = encode_menu(obs)
        active = next(p.species for p in obs.own_team if p.active)
        enemy = next(p.species for p in obs.opponent_revealed if p.active)
        description = dict(active=active, opponent=enemy, options=[a.token for a in menu])
        if vector in seen:
            previous = seen[vector]
            if previous["active"] != active and previous["options"] != description["options"]:
                return [previous, description]
        seen[vector] = description
    raise ValueError("No aliased opening found")


def write_dataset(out, examples):
    # Retain pointers to source observations rather than duplicating histories.
    with (out/"menus.jsonl").open("x") as inputs, (out/"targets.jsonl").open("x") as targets:
        for r in examples:
            identity = dict(battle=r.key, decision=r.decision)
            menu = dict(**identity, candidates=[asdict(a) for a in r.candidates])
            target = dict(**identity, partition=r.partition, policy=r.policy, side=r.side,
                          turn=r.turn, group=r.group, snapshot=r.digest, choice=r.candidates[r.target].id)
            for data, stream in ((menu, inputs), (target, targets)):
                print(json.dumps(data, separators=(",", ":"), allow_nan=False), file=stream)


def run(out: Path):
    start = time.monotonic()
    torch.set_num_threads(1)
    out.mkdir(parents=True, exist_ok=False)
    examples, public, inputs, openings = load_development()
    loaded = time.monotonic()
    write_dataset(out, examples)
    save(out/"inputs.json", inputs)
    fit, check = ([r for r in examples if r.partition == split and r.group == "ordinary"]
                  for split in (FIT, CHECK))
    vocab, rates = controls(fit)
    train, valid = Menus(fit, vocab), Menus(check, vocab)
    ready = time.monotonic()
    best, models = fit_linear(train, valid)
    trained = time.monotonic()
    model = dict(schema=VERSION, inventory=INVENTORY, vocabulary=vocab, frequency=rates,
                 l2=best["l2"], coefficients=best["coefficients"])
    path = out/"model.json"
    save(path, model)
    restored = restore(path, sha256(path))
    if restored != model:
        raise ValueError("Model round-trip mismatch")
    replay = Menus(check, restored["vocabulary"])
    if not torch.equal(valid.x @ torch.tensor(model["coefficients"], dtype=torch.float64),
                       replay.x @ torch.tensor(restored["coefficients"], dtype=torch.float64)):
        raise ValueError("Logit replay failed")
    before = time.perf_counter()
    predictions = predict(replay, restored)
    predict_ms = 1000 * (time.perf_counter() - before)
    results, losses = {}, {}
    for name, probs in predictions.items():
        results[name], losses[name] = metrics(valid, probs)
    report = dict(schema=VERSION, census=CENSUS, public=public, reference_matches=len(examples),
                  fit_games=len({r.key for r in fit}), check_games=len({r.key for r in check}),
                  opening_equal_value_features=opening_example(openings), features=len(vocab),
                  grid=[{k:v for k,v in m.items() if k != "coefficients"} for m in models],
                  selected_l2=model["l2"], check=results, identical_reloaded_logits=True,
                  linear_minus={k: paired(valid, losses["linear"]-losses[k]) for k in ("uniform","frequency")},
                  seconds=dict(verify_encode=loaded-start, export_pack=ready-loaded, fit_select=trained-ready,
                               total_before_report=time.monotonic()-start), packed_check_all_models_ms=predict_ms,
                  rss_bytes=psutil.Process().memory_info().rss, torch=torch.__version__, numpy=np.__version__)
    save(out/"report.json", report)
    sources = [ROOT/"docs/ACTION-BASELINES-PLAN.md", ROOT/"requirements.lock", ROOT/"requirements-value.lock"]
    sources.extend(Path(__file__).with_name(n+".py") for n in (
        "action_features", "action_data", "action_baselines", "value_phase2", "value_data", "policies",
        "anticipation", "opponents", "heuristic", "adapter", "labels", "schema", "trajectory_eligibility"))
    save(out/"hashes.json", dict(source={p.relative_to(ROOT).as_posix():sha256(p) for p in sources},
                                 artifacts={p.name:sha256(p) for p in sorted(out.iterdir())}))
    print({k:v["overall"] for k,v in results.items()})


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, required=True)
    run(parser.parse_args().output)
