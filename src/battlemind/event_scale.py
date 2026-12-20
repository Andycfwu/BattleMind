"""Offline scale experiment. The check partition is scored after model selection."""
import argparse
from collections import Counter
import json
from pathlib import Path
import time

import numpy as np
import orjson
import torch

from .environment import ROOT, sha256
from .event_archive import HASH, PILOT
from .event_net import Batch, EventNet, Vocabulary, fit, interval, metrics, predict, priors
from .event_pilot import CONTROL

DATA = "20e0e561eff2a32c2d64cfccc46d5714068f00b4654c3650e762d54bef4ce08c"


def load(path):
    manifest = orjson.loads((path/"manifest.json").read_bytes())
    if (manifest["prefix"] != HASH or manifest["pilot"] != PILOT
            or manifest["data"] != DATA or sha256(path/"events.jsonl") != DATA):
        raise ValueError("Unexpected dataset")
    seen = set(orjson.loads((ROOT/"runs/action-phase3c-1/report.json").read_bytes())["partitions"])
    games = {p: [] for p in ("fit", "validation", "check")}
    with (path/"events.jsonl").open("rb") as handle:
        for line in handle:
            digest, part, rows = orjson.loads(line)
            if digest in seen or not rows:
                raise ValueError("Overlapping or empty replay")
            seen.add(digest)
            games[part].append(rows)
    if {p: len(g) for p, g in games.items()} != manifest["games"]:
        raise ValueError("Split counts changed")
    return games


def active(obs):
    return (next(p.species for p in obs.own_team if p.active),
            next(p.species for p in obs.opponent_revealed if p.active))


def rerank(base, menu, prior, vocab):
    weights = prior[[vocab.events[t] for t in menu]]
    x = base * np.maximum(weights, .0001)**.25
    return x / x.sum()


@torch.inference_mode()
def local(vocab, networks, freq, shrink):
    from .action_data import load_development
    from .action_fit import aligned
    from .action_policy import Encoder, restore, distribution

    root = ROOT/"runs/action-phase3b-1"
    if sha256(root/"hashes.json") != CONTROL:
        raise ValueError("Changed reference")
    meta = orjson.loads((root/"hashes.json").read_bytes())
    if any(sha256(ROOT/p) != h for p,h in meta["source"].items()):
        raise ValueError("Changed Phase 3B source")
    nets = []
    for seed in (42,43,44):
        name = f"full-{seed}.json"
        features, net = restore(root/name, meta["artifacts"][name])
        nets.append(net)
    encoder = Encoder(features)
    items = [e for e in load_development()[0] if e.partition == "development_check"]
    previous, missing, counts, latency = {}, Counter(), Counter(), []
    for item, obs in zip(items, aligned(items), strict=True):
        if obs.request_kind != "move":
            continue
        pair = active(obs)
        key = item.key, item.side
        prev = ("start","start") if obs.turn == 1 else previous.get((*key, obs.turn-1))
        previous[*key, obs.turn] = pair
        if item.group != "ordinary":
            continue
        counts["menus"] += 1
        tokens = [c.token for c in item.candidates]
        for t in tokens:
            if not vocab.event_counts[t]:
                missing[t] += 1
        if not vocab.covered(*pair, tokens):
            continue
        counts["covered"] += 1
        if prev is None:
            counts["no_previous"] += 1
            continue
        counts["applied"] += 1
        counts["support10"] += int(vocab.covered(*pair, tokens, minimum=10))
        _, base = distribution(obs, encoder, nets)
        start = time.perf_counter_ns()
        x = torch.tensor([vocab.encode((*pair, *prev, min(obs.turn-1,60)))])
        p = torch.stack([net(x).softmax(1)[0] for net in networks]).mean(0).numpy()
        updated = rerank(base, tokens, p, vocab)
        latency.append((time.perf_counter_ns()-start)/1e6)
        a,b = x[0,:2]
        for name, q in (("history", updated), ("frequency", rerank(base,tokens,freq[a].numpy(),vocab)),
                        ("shrink", rerank(base,tokens,shrink[a,b].numpy(),vocab))):
            counts[name+"_changed"] += int(q.argmax() != base.argmax())
            counts[name+"_net_switch"] += (int(tokens[q.argmax()].startswith("switch:"))
                                         - int(tokens[base.argmax()].startswith("switch:")))
    if counts["menus"] != 1966:
        raise ValueError("Unexpected local menu census")
    return dict(counts, missing=missing, p95_ms=float(np.percentile(latency,95)))


def save_reload(path, net, vocab, validation):
    checkpoint = dict(version="public-event-2", source=sha256(Path(__file__).with_name("event_net.py")),
                      data=DATA, history=net.history, species=vocab.ids, events=vocab.events,
                      weights={k:v.tolist() for k,v in net.state_dict().items()})
    path.write_bytes(orjson.dumps(checkpoint))
    d = orjson.loads(path.read_bytes())
    if d != checkpoint:
        raise ValueError("Checkpoint round trip mismatch")
    restored = EventNet(torch.ones_like(net.offset), d["history"])
    restored.load_state_dict({k:torch.tensor(x) for k,x in d["weights"].items()}, strict=True)
    if not torch.equal(predict(restored, validation.x), predict(net, validation.x)):
        raise ValueError("Reload predictions changed")
    return restored.eval().requires_grad_(False)


def score(batch, freq, shrink, models):
    a,b = batch.x[:,:2].T
    out = dict(events=len(a), games=batch.games, unknown=int((batch.y==0).sum()),
               switches=int(batch.switch.sum()))
    losses = {}
    for name,p in (("frequency",freq[a]),("shrink",shrink[a,b])):
        out[name], losses[name] = metrics(batch,p)
    for name,nets in models.items():
        avg = 0
        seeds = []
        for net in nets:
            p = predict(net,batch.x)
            seeds.append(metrics(batch,p)[0]["nll"])
            avg = avg + p/len(nets)
        out[name], losses[name] = metrics(batch,avg)
        out[name]["seed_nll"] = seeds
    for key in ("shrink","current"):
        out["history_minus_"+key] = interval(losses["history"]-losses[key])
    return out


def run(path, out):
    out.mkdir(parents=True, exist_ok=False)
    start = time.monotonic()
    torch.set_num_threads(2)
    games = load(path)
    vocab = Vocabulary(games["fit"])
    train = Batch(games.pop("fit"),vocab)
    valid = Batch(games.pop("validation"),vocab)
    freq, shrink = priors(train,vocab)
    report = dict(data=DATA, control=CONTROL, torch=torch.__version__, fit=len(train.y),
                  classes=len(vocab.events)+1, species=len(vocab.support), curves={})
    models = {"current": [], "history": []}
    for name,nets in models.items():
        for seed in (42,43,44):
            net, curve = fit(train, valid, freq, name=="history", seed)
            filename = f"{name}-{seed}.json"
            nets.append(save_reload(out/filename,net,vocab,valid))
            report["curves"][filename] = curve
            print(name,seed,curve["epoch"],min(curve["nll"]),flush=True)
        report[name+"_parameters"] = sum(p.numel() for p in net.parameters())
    report["validation"] = score(valid,freq,shrink,models)
    report["check"] = score(Batch(games["check"],vocab),freq,shrink,models)
    report["local"] = local(vocab,models["history"],freq,shrink)
    report["seconds"] = time.monotonic()-start
    (out/"report.json").write_text(json.dumps(report,indent=2,allow_nan=False))
    files = [*out.glob("*.json"), path/"manifest.json", ROOT/"docs/HUMAN-SCALE-PLAN.md",
             *(Path(__file__).with_name(f"{n}.py") for n in
               ("event_scale","event_net","event_archive","public_events","event_pilot"))]
    (out/"hashes.json").write_text(json.dumps({p.name:sha256(p) for p in files},indent=2))
    print(report["check"], report["local"], report["seconds"])


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--dataset", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    run(args.dataset,args.output)
