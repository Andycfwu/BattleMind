"""Bounded CPU comparison against the frozen Phase 3A action model."""
import argparse
from copy import deepcopy
from pathlib import Path
import time

import numpy as np
import torch
from torch.nn import functional as F

from . import action_baselines as base, action_policy as policy
from .action_data import load_development
from .environment import ROOT, sha256
from .labels import snapshot_hash
from .schema import snapshot_from_dict
from .trajectory_eligibility import read, rows

REFERENCE = "5ea420d47967bd0a2258c62916be664e1c18419efef3deac2cd390d55ab1edbb"
SEEDS = (42,43,44)


def aligned(examples):
    """Recover snapshots by battle, decision and digest. Only development runs."""
    index = {}
    for path in (ROOT/"runs/v4-development").glob("*/decisions.jsonl"):
        run = sha256(path.parent/"run.json")
        for row in rows(path):
            key = (f"{run}:{row['match']}",row["decision_id"],snapshot_hash(row["observation"]))
            if key in index:
                raise ValueError("Duplicate observation")
            index[key] = snapshot_from_dict(row["observation"])
    return [index.pop((e.key,e.decision,e.digest)) for e in examples]


def probabilities(net, data):
    with torch.no_grad():
        return net(*data).double().softmax(1).numpy()


def fit(train, valid, batch, check, vocab, variant, seed):
    torch.manual_seed(seed)
    net = policy.ActionNet(vocab, variant)
    opt = torch.optim.AdamW(net.parameters(), lr=.003, weight_decay=.01)
    curve = []
    best = float("inf")
    n = len(batch.items)
    for epoch in range(1,21):
        for idx in torch.randperm(n).split(256):
            opt.zero_grad()
            logits = net(*(x[idx] for x in train))
            ce = F.cross_entropy(logits,batch.y[idx],reduction="none")
            loss = (ce * batch.w[idx] * n).mean()
            loss.backward()
            torch.nn.utils.clip_grad_norm_(net.parameters(), 1., error_if_nonfinite=True)
            opt.step()
        with torch.no_grad():
            score = (F.cross_entropy(net(*valid).double(),check.y,reduction="none") @ check.w).item()
        curve.append(score)
        if score < best:
            best, selected, frozen = score, epoch, deepcopy(net)
    return frozen.eval(), curve, selected


def compare(path, start):
    torch.set_num_threads(1)
    reference = ROOT/"runs/action-phase3a-1"
    if sha256(reference/"hashes.json") != REFERENCE:
        raise ValueError("Changed baseline")
    linear = base.restore(reference/"model.json",read(reference/"hashes.json")["artifacts"]["model.json"])
    examples, _, _, _ = load_development()
    ordinary = [r for r in examples if r.group == "ordinary"]
    train_rows, check_rows = ([r for r in ordinary if r.partition == part]
                              for part in (base.FIT,base.CHECK))
    if {r.key for r in train_rows} & {r.key for r in check_rows}:
        raise ValueError("Overlapping games")
    observations = aligned(train_rows+check_rows)
    train_obs, check_obs = observations[:len(train_rows)], observations[len(train_rows):]
    vocab = policy.vocabulary(train_obs, linear["vocabulary"])
    encoder = policy.Encoder(vocab)
    def encode(observations):
        return policy.pack([encoder(obs) for obs in observations])
    train, valid = encode(train_obs), encode(check_obs)
    # Only evaluation needs the dense Phase 3A matrix.
    batch = base.Menus(train_rows, [])
    check = base.Menus(check_rows,vocab["action"])
    ref = base.predict(check,linear)["linear"]
    metrics, losses = base.metrics(check,ref)
    if abs(metrics["overall"]["nll"]-.28277582554512676)>1e-10:
        raise ValueError("Reference loss changed")
    report = dict(linear=metrics, reference=REFERENCE, variants={}, torch=torch.__version__)
    source = sha256(Path(policy.__file__))
    full = []
    for variant in policy.VARIANTS:
        predictions, runs = [], []
        for seed in SEEDS:
            if time.monotonic()-start > 550:
                raise TimeoutError("Training budget reached")
            net, curve, epoch = fit(train,valid,batch,check,vocab,variant,seed)
            file = path/f"{variant}-{seed}.json"
            base.save(file, dict(version=policy.VERSION, source=source, vocab=vocab, variant=variant,
                                 seed=seed, epoch=epoch, reference=REFERENCE,
                                 weights={k:v.tolist() for k,v in net.named_parameters()}))
            names, frozen = policy.restore(file,sha256(file))
            p = probabilities(frozen,valid)
            if names != vocab or not np.array_equal(p, probabilities(net,valid)) or np.any(p[~valid[-1].numpy()]):
                raise ValueError("Neural replay or mask failed")
            pred = p[:,:ref.shape[1]]
            predictions.append(pred)
            result, _ = base.metrics(check,pred)
            runs.append(dict(seed=seed, epoch=epoch, validation_curve=curve, metrics=result))
            if variant == "full":
                full.append(frozen)
            print(variant,seed,epoch,result["overall"],flush=True)
        average = np.mean(predictions,axis=0)
        summary, nll = base.metrics(check,average)
        report["variants"][variant] = dict(runs=runs, ensemble=summary,
            minus_linear=base.paired(check,nll-losses))
        if variant == "full":
            expected = average
    # In-process, one position at a time, including construction and masking.
    for obs in check_obs[:20]:
        policy.distribution(obs,encoder,full)
    ms = []
    for i,obs in enumerate(check_obs):
        before = time.perf_counter()
        route, p = policy.distribution(obs,encoder,full)
        ms.append(1000*(time.perf_counter()-before))
        if route!="neural" or not np.allclose(p,expected[i,:len(p)],atol=1e-5,rtol=0):
            raise ValueError("Single-position parity failure")
    report.update(cpu_ms=dict(zip(("p50","p95","p99"),np.percentile(ms,[50,95,99]).tolist())),
                  parameters_each=sum(t.numel() for t in full[0].parameters()),
                  elapsed_seconds=time.monotonic()-start)
    base.save(path/"report.json",report)
    base.save(path/"hashes.json",dict(source={str(p.relative_to(ROOT)):sha256(p) for p in
        [Path(__file__),Path(policy.__file__),ROOT/"docs/ACTION-NEURAL-PLAN.md",
         *[ROOT/k for k in read(reference/"hashes.json")["source"]]]},
        artifacts={p.name:sha256(p) for p in path.iterdir()}))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output",type=Path,required=True)
    args = parser.parse_args()
    args.output.mkdir(parents=True,exist_ok=False)
    compare(args.output,time.monotonic())
