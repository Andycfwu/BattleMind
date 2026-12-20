"""Compact residual event classifier. No private menus at training time."""
from collections import Counter
from copy import deepcopy

import numpy as np
import torch
from torch import nn
from torch.nn import functional as F


class Vocabulary:
    def __init__(self, games):
        self.support = Counter()
        self.event_counts = Counter()
        for game in games:
            for actor, defender, _, _, _, token in game:
                self.support.update((actor, defender))
                self.event_counts[token] += 1
        self.ids = {name: i+2 for i, name in enumerate(sorted(self.support))}
        self.ids["start"] = 1
        self.events = {name: i+1 for i, name in enumerate(sorted(self.event_counts))}

    def encode(self, row):
        return [*(self.ids.get(s, 0) for s in row[:4]), row[4]]

    def covered(self, actor, defender, menu, minimum=1):
        return (min(self.support[actor], self.support[defender]) >= minimum
                and all(self.event_counts[t] >= minimum for t in menu))


class Batch:
    def __init__(self, games, vocab):
        self.games = len(games)
        self.x = torch.tensor([vocab.encode(r) for g in games for r in g])
        self.y = torch.tensor([vocab.events.get(r[-1], 0) for g in games for r in g])
        self.switch = torch.tensor([r[-1].startswith("switch:") for g in games for r in g])
        sizes = torch.tensor(list(map(len, games)))
        self.group = torch.arange(self.games).repeat_interleave(sizes)
        self.weights = 1. / sizes[self.group].double()


def priors(batch, vocab):
    n, k = len(vocab.ids)+1, len(vocab.events)+1
    pair = torch.zeros(n, n, k)
    pair.index_put_((batch.x[:,0], batch.x[:,1], batch.y),
                    torch.ones_like(batch.y, dtype=torch.float), accumulate=True)
    counts = pair.sum(1) + .1
    freq = counts / counts.sum(1, keepdim=True)
    shrink = pair + 20 * freq[:,None,:]
    return freq, shrink / shrink.sum(2, keepdim=True)


class EventNet(nn.Module):
    def __init__(self, freq, history):
        super().__init__()
        self.history = history
        self.register_buffer("offset", freq.log())
        self.embed = nn.Embedding(len(freq), 16, padding_idx=0)
        self.head = nn.Sequential(nn.Linear(65 if history else 32, 64), nn.ReLU(),
                                  nn.Linear(64, freq.size(1)))

    def forward(self, x):
        h = self.embed(x[:, :4 if self.history else 2]).flatten(1)
        if self.history:
            h = torch.cat((h, x[:, 4:5] / 60.), dim=1)
        return self.offset[x[:,0]] + self.head(h)


@torch.no_grad()
def predict(net, x):
    return torch.cat([net(block).softmax(1) for block in x.split(4096)])


def metrics(batch, p):
    if (not p.isfinite().all() or (p < 0).any()
            or not torch.allclose(p.sum(1), torch.ones(len(p)), atol=1e-5)):
        raise ValueError("Invalid probabilities")
    loss = -p.gather(1, batch.y[:,None]).flatten().double().log()
    if not loss.isfinite().all():
        raise ValueError("Nonfinite loss")
    games = torch.zeros(batch.games, dtype=torch.double).scatter_add_(
        0, batch.group, loss * batch.weights)
    return dict(nll=games.mean().item(), switch_nll=loss[batch.switch].mean().item(),
                top1=(p.argmax(1) == batch.y).double().mean().item()), games.numpy()


def fit(train, validation, freq, history, seed):
    torch.manual_seed(seed)
    net = EventNet(freq, history)
    opt = torch.optim.AdamW(net.parameters(), lr=.003)
    curve = []
    for _ in range(10):
        for i in torch.randperm(len(train.y)).split(2048):
            opt.zero_grad()
            loss = F.cross_entropy(net(train.x[i]), train.y[i], reduction="none")
            (loss * train.weights[i] * (len(train.y)/train.games)).mean().backward()
            nn.utils.clip_grad_norm_(net.parameters(), 1., error_if_nonfinite=True)
            opt.step()
        score = metrics(validation, predict(net, validation.x))[0]["nll"]
        if not curve or score < min(curve):
            best = deepcopy(net).eval().requires_grad_(False)
        curve.append(score)
    return best, dict(seed=seed, epoch=1+curve.index(min(curve)), nll=curve)


def interval(delta):
    samples = np.random.default_rng(42).choice(delta, (1000, len(delta))).mean(1)
    return [float(delta.mean()), *np.quantile(samples, [.025, .975]).tolist()]
