"""Phase 3C. Offline public-event prediction and frozen menu sensitivity only."""
import argparse
from collections import Counter
import json
from pathlib import Path
import time

import numpy as np
import torch

from .public_events import Context, DIGEST, REV, SIZE, URL, sample
from .environment import ROOT, sha256

CONTROL = "eb46e75ca3f57ed03dc04d8e989883d29a7351fe68e6804f851493add7f19b4c"


def fetch(path):
    from urllib.request import Request, urlopen

    with urlopen(Request(URL, headers={"Range": f"bytes=0-{SIZE-1}"}), timeout=30) as r:
        if r.status != 206 or r.headers["Content-Range"] != f"bytes 0-{SIZE-1}/1259848040":
            raise ValueError("Expected only the pinned prefix")
        data = r.read(SIZE+1)
    from hashlib import sha256 as digest
    if digest(data).hexdigest() != DIGEST:
        raise ValueError("Prefix mismatch")
    with path.open("xb") as handle:
        handle.write(data)


class Prior:
    def __init__(self, train):
        self.events = ["unknown"] + sorted({t for game in train for _, t in game})
        self.species = ["unknown"] + sorted({s for game in train for c, _ in game
                                             for s in (c.actor, c.defender)})
        self.ids = {s: i for i, s in enumerate(self.species)}
        self.tokens = {t: i for i, t in enumerate(self.events)}
        n, k = len(self.ids), len(self.tokens)
        counts = torch.full((n, k), .1, dtype=torch.float64)
        for game in train:
            for c, t in game:
                counts[self.ids[c.actor], self.tokens[t]] += 1
        self.base = counts.log()
        self.foe = torch.zeros_like(counts)
        self.pair = counts.new_zeros((n, n, k))

    def batch(self, games):
        rows = [(self.ids.get(c.actor, 0), self.ids.get(c.defender, 0),
                 self.tokens.get(t, 0), i) for i, game in enumerate(games) for c, t in game]
        return torch.tensor(rows).T

    def logits(self, a, b, learned):
        x = self.base[a]
        return x + self.foe[b] + self.pair[a, b] if learned else x

    def losses(self, data, learned):
        a, b, y, game = data
        logp = self.logits(a, b, learned).log_softmax(1)
        loss = -logp.gather(1, y[:, None]).flatten()
        sizes = torch.bincount(game)
        means = loss.new_zeros(len(sizes)).scatter_add(0, game, loss) / sizes
        return means, logp.argmax(1), loss

    def fit(self, train, valid):
        params = [self.foe.requires_grad_(), self.pair.requires_grad_()]
        opt = torch.optim.Adam(params, lr=.1)
        curve = []
        for _ in range(20):
            opt.zero_grad()
            objective = self.losses(train, True)[0].mean() + .0001 * sum(x.square().sum() for x in params)
            objective.backward()
            opt.step()
            with torch.no_grad():
                val = self.losses(valid, True)[0].mean().item()
                if not np.isfinite(val):
                    raise ValueError("Nonfinite validation")
                if not curve or val < min(curve):
                    best = [p.clone() for p in params]
                curve.append(val)
        self.foe, self.pair = best
        return curve

    def adjust(self, ctx, menu, base, learned, weight=.25):
        if not weight or not self.ids.get(ctx.actor) or not self.ids.get(ctx.defender) or any(
                not self.tokens.get(t) for t in menu):
            return base
        logits = self.logits(self.ids[ctx.actor], self.ids[ctx.defender], learned)
        prior = logits.softmax(0).numpy()[[self.tokens[t] for t in menu]]
        adjusted = base * np.maximum(prior, .0001)**weight
        return adjusted / adjusted.sum()


def evaluate(model, games):
    data = model.batch(games)
    switch = torch.tensor([t.startswith("switch:") for game in games for _, t in game])
    result = dict(games=len(games), events=len(switch), switches=int(switch.sum()),
                  unknown=int((data[2] == 0).sum()))
    losses = []
    for learned, key in enumerate(("frequency", "learned")):
        means, pred, loss = model.losses(data, learned)
        losses.append(means.numpy())
        result[key] = dict(nll=means.mean().item(), top1=float((pred == data[2]).double().mean()),
                           switch_nll=loss[switch].mean().item())
    delta = losses[1] - losses[0]
    boot = np.random.default_rng(42).choice(delta, (1000, len(delta))).mean(1)
    result["paired_delta_95"] = np.quantile(boot, [.025, .975]).tolist()
    return result


def local(model):
    from .action_data import load_development
    from .action_fit import aligned
    from .action_policy import Encoder, distribution, restore

    root = ROOT / "runs/action-phase3b-1"
    if sha256(root/"hashes.json") != CONTROL:
        raise ValueError("Phase 3B manifest mismatch")
    meta = json.loads((root/"hashes.json").read_text())
    for path, digest in meta["source"].items():
        if sha256(ROOT/path) != digest:
            raise ValueError(f"Changed Phase 3B source {path}")
    nets = []
    for seed in (42, 43, 44):
        name = f"full-{seed}.json"
        vocab, net = restore(root/name, meta["artifacts"][name])
        nets.append(net)
    encoder = Encoder(vocab)
    examples = [e for e in load_development()[0] if e.group == "ordinary"
                and e.partition == "development_check"]
    counts, latency = Counter(), []
    for e, obs in zip(examples, aligned(examples), strict=True):
        _, base = distribution(obs, encoder, nets)
        ctx = Context(next(p.species for p in obs.own_team if p.active),
                      next(p.species for p in obs.opponent_revealed if p.active))
        tokens = [c.token for c in e.candidates]
        counts["menus"] += 1
        for token in tokens:
            kind = token.split(":")[0]
            counts[kind] += 1
            counts[kind+"_mapped"] += int(token in model.tokens)
        for learned, key in enumerate(("frequency", "learned")):
            start = time.perf_counter_ns()
            p = model.adjust(ctx, tokens, base, learned)
            if learned:
                latency.append((time.perf_counter_ns()-start)/1e6)
                counts["covered"] += int(p is not base)
            if p.argmax() != base.argmax():
                counts[key+"_changes"] += 1
                counts[key+"_switch_delta"] += (int(tokens[p.argmax()].startswith("switch:"))
                                                - int(tokens[base.argmax()].startswith("switch:")))
    return dict(counts, adjustment_ms_p95=float(np.percentile(latency, 95)))


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--prefix", type=Path, required=True)
    parser.add_argument("--fetch", action="store_true")
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    args.output.mkdir(parents=True, exist_ok=False)
    start = time.monotonic()
    torch.set_num_threads(1)
    if args.fetch:
        fetch(args.prefix)
    games, counts = sample(args.prefix)
    splits = {p: [rows for part, rows in games.values() if part == p]
              for p in ("fit", "validation", "check")}
    if min(map(len, splits.values())) < 20:
        raise ValueError("Too few distinct games")
    model = Prior(splits["fit"])
    curve = model.fit(model.batch(splits["fit"]), model.batch(splits["validation"]))
    report = dict(revision=REV, prefix_sha256=DIGEST, control=CONTROL, counts=counts,
                  partitions={k: p for k, (p, _) in games.items()},
                  fit_games=len(splits["fit"]), fit_examples=sum(map(len, splits["fit"])),
                  curve=curve, epoch=curve.index(min(curve))+1,
                  validation=evaluate(model, splits["validation"]),
                  check=evaluate(model, splits["check"]), local=local(model))
    weights = dict(version="public-pilot-1", events=model.events, species=model.species,
                   base=model.base.tolist(), foe=model.foe.tolist(), pair=model.pair.tolist())
    def write(name, obj):
        (args.output/name).write_text(json.dumps(obj, allow_nan=False, indent=2), encoding="utf8")
    write("prior.json", weights)
    report["seconds"] = time.monotonic()-start
    write("report.json", report)
    files = [args.output/"prior.json", args.output/"report.json", Path(__file__),
             Path(__file__).with_name("public_events.py"), ROOT/"docs/HUMAN-PILOT-PLAN.md",
             ROOT/"requirements-events.lock"]
    write("hashes.json", {p.name: sha256(p) for p in files})
    print({k:v for k,v in report.items() if k not in ("partitions", "curve")})


if __name__ == "__main__":
    main()
