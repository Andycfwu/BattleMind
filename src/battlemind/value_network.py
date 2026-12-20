"""Small offline win-probability experiment. Requires requirements-value.lock."""
import argparse
from collections import Counter
from copy import deepcopy
import json
from pathlib import Path
import time

import numpy as np
import torch
from torch import nn

from .environment import ROOT, sha256
from .value_data import NAMES, encode, load_partition, weights

SEED = 42
VERSION = 'gen1-position-win-1'


def save(path, data):
    with path.open('x') as f:
        json.dump(data, f, indent=2, allow_nan=False)


def model(kind):
    n = len(NAMES)
    if kind == 'linear':
        return nn.Linear(n, 1)
    if kind == 'neural':
        return nn.Sequential(nn.Linear(n, 32), nn.ReLU(), nn.Linear(32, 16), nn.ReLU(), nn.Linear(16, 1))
    raise ValueError('Unknown architecture')


def restore(path):
    record = json.loads(path.read_text())
    if record['schema'] != VERSION or record['features'] != list(NAMES):
        raise ValueError('Incompatible features')
    net = model(record['kind'])
    state = {k: torch.tensor(v, dtype=torch.float32) for k, v in record['weights'].items()}
    if not all(torch.isfinite(v).all() for v in state.values()):
        raise ValueError('Nonfinite weights')
    net.load_state_dict(state, strict=True)
    return net.eval().requires_grad_(False)


@torch.no_grad()
def predict(net, snapshot):
    return torch.sigmoid(net(torch.from_numpy(encode(snapshot)))).item()


def tensors(records):
    return (torch.from_numpy(np.stack([r[3] for r in records])),
            torch.tensor([r[4] for r in records]), torch.tensor(weights(records), dtype=torch.float32))


def loss(net, data):
    x, y, w = data
    result = nn.functional.binary_cross_entropy_with_logits(net(x).flatten(), y, weight=w, reduction='sum')
    if not torch.isfinite(result):
        raise ValueError('Nonfinite objective')
    return result


def fit(kind, train, valid, out):
    torch.manual_seed(SEED)
    net = model(kind)
    optimizer = torch.optim.AdamW(net.parameters(), lr=.01, weight_decay=.01)
    history = []
    best = float('inf')
    for epoch in range(1, 121):
        optimizer.zero_grad()
        objective = loss(net, train)
        objective.backward()
        optimizer.step()
        with torch.no_grad():
            score = loss(net, valid).item()
            history.append([epoch, objective.item(), score])
            if score < best:
                best, selected, state = score, epoch, deepcopy(net.state_dict())
    net.load_state_dict(state)
    path = out/f'{kind}.json'
    save(path, dict(schema=VERSION, kind=kind, features=NAMES, epoch=selected, seed=SEED,
                    weights={k: v.tolist() for k, v in state.items()}))
    frozen = restore(path)
    if not torch.equal(net(valid[0]), frozen(valid[0])):
        raise ValueError('Reload mismatch')
    return frozen, dict(epoch=selected, validation_log_loss=best, sha256=sha256(path),
                        parameters=sum(p.numel() for p in net.parameters()), history=history)


def evaluate(records, predictions):
    keys, index = np.unique([r[0] for r in records], return_inverse=True)
    turn = np.array([r[2] for r in records])
    w = weights(records)
    y = np.array([r[4] for r in records])
    stages = {'overall': turn >= 0, 'early': turn <= 10, 'middle': (turn > 10) & (turn <= 25), 'late': turn > 25}
    report, per_game = {}, {}
    for name, p in predictions.items():
        if not np.isfinite(p).all() or np.any((p < 0) | (p > 1)):
            raise ValueError('Invalid probability')
        p = np.clip(p.astype(float), 1e-7, 1-1e-7)
        errors = dict(brier=(p-y)**2, log_loss=-y*np.log(p)-(1-y)*np.log1p(-p))
        per_game[name] = {k: np.bincount(index, weights=w*v)*len(keys) for k, v in errors.items()}
        metrics = {}
        for stage, mask in stages.items():
            if mask.any():
                metrics[stage] = dict(rows=int(mask.sum()), games=len(set(index[mask])),
                    **{k: np.average(v[mask], weights=w[mask]) for k, v in errors.items()})
        bins = []
        for i in range(5):
            mask = (p*5).astype(int) == i
            if mask.any():
                bins.append(dict(lower=i/5, rows=int(mask.sum()), games=len(set(index[mask])),
                                 predicted=np.average(p[mask], weights=w[mask]),
                                 observed=np.average(y[mask], weights=w[mask])))
        report[name] = dict(metrics=metrics, calibration=bins)
    draws = np.random.default_rng(SEED).integers(len(keys), size=(1000, len(keys)))
    for metric in ('log_loss', 'brier'):
        delta = per_game['neural'][metric] - per_game['linear'][metric]
        report['neural_minus_linear_'+metric] = dict(mean=delta.mean(),
            interval95=np.quantile(delta[draws].mean(axis=1), [.025, .975]).tolist())
    return report


def run(out):
    start = time.monotonic()
    out.mkdir(parents=True, exist_ok=False)
    torch.set_num_threads(1)
    torch.use_deterministic_algorithms(True)
    inventory = {}
    splits, dev = load_partition(ROOT/'runs/v4-development', 'development', inventory)
    if Counter(splits.values()) != {'development_fit': 108, 'development_check': 36}:
        raise ValueError('Unexpected development allocation')
    train, valid = [tensors([r for k in dev if splits[k] == part for r in dev[k]])
                    for part in ('development_fit', 'development_check')]
    models, training = {}, {}
    for kind in ('linear', 'neural'):
        models[kind], training[kind] = fit(kind, train, valid, out)
    save(out/'training.json', training)
    test_split, test = load_partition(ROOT/'runs/v4-acceptance', 'evaluation', inventory)
    if splits.keys() & test_split.keys() or Counter(test_split.values()) != {'evaluation': 288}:
        raise ValueError('Invalid evaluation partition')
    records = [r for game in test.values() for r in game]
    x, _, _ = tensors(records)
    predictions = {'constant': np.full(len(records), float(train[1] @ train[2]))}
    for kind, frozen in models.items():
        predictions[kind] = torch.sigmoid(frozen(x)).flatten().numpy()
    report = evaluate(records, predictions)
    save(out/'partitions.json', splits | test_split)
    save(out/'inputs.json', inventory)
    report['run'] = dict(schema=VERSION, torch=torch.__version__, numpy=np.__version__,
        seconds=time.monotonic()-start, rows=[len(train[0]), len(valid[0]), len(records)],
        games=[108, 36, 288], seed=SEED, hashes={p.name:sha256(p) for p in
        [*out.glob('*.json'),Path(__file__),Path(__file__).with_name('value_data.py'),
         ROOT/'requirements-value.lock',ROOT/'docs/ML-SYSTEMS-ROADMAP.md']})
    save(out/'report.json', report)
    print(json.dumps(report, indent=2))


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--output', required=True, type=Path)
    run(parser.parse_args().output)
