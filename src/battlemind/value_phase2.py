"""Offline grouped evaluation and retrained feature ablations."""
import argparse
from collections import Counter
from copy import deepcopy
import json
from pathlib import Path
import time

import numpy as np
import torch
from torch import nn

from .heuristic import effectiveness, species_types
from .value_data import NAMES, encode, load_partition, weights
from .value_network import ROOT, evaluate, loss, save, sha256, tensors

VERSION = 'gen1-value-ensemble-2'
SEEDS = (42, 43, 44)
FEATURES = NAMES + ('own_type_pressure', 'foe_type_pressure', 'unknown_matchup') + tuple(
    side + '_' + event for side in ('own', 'opponent') for event in ('move', 'switch', 'damage'))
GROUPS = {
    'material': (0,1,2,3,12,13,14,15,24,25),
    'status': (4,8,16,20),
    'active': (5,6,7,9,10,11,17,18,19,21,22,23),
    'context': tuple(range(26,31)),
    'matchup': (31,32,33),
    'history': tuple(range(34,40)),
}


def features(obs):
    base = encode(obs)
    own, foe = [next((species_types(m.species) for m in team if m.active), ())
                for team in (obs.own_team, obs.opponent_revealed)]
    # Type pressure is potential STAB effectiveness, never knowledge of hidden moves.
    matchup = [max(effectiveness(t,b) for t in a)/4 for a,b in ((own,foe),(foe,own))] if own and foe else [0,0]
    recent = Counter((e.actor.split(':')[0], e.kind) for e in obs.public_history
                     if e.actor and max(1, obs.turn-2) <= e.turn < obs.turn)
    history = [min(recent[s,k],4)/4 for s in ('own','opponent') for k in ('move','switch','-damage')]
    return np.array([*base,*matchup,not (own and foe),*history], dtype=np.float32)


def network():
    return nn.Sequential(nn.Linear(len(FEATURES),32), nn.ReLU(), nn.Linear(32,16),
                         nn.ReLU(), nn.Linear(16,1))


def mask_for(name):
    mask = torch.ones(len(FEATURES))
    if name == 'original':
        mask[len(NAMES):] = 0
    elif name == 'material_only':
        mask.zero_()
        mask[list(GROUPS['material'])] = 1
    elif name != 'full':
        mask[list(GROUPS[name.removeprefix('without_')])] = 0
    return mask


def train_net(train, valid, name, seed):
    torch.manual_seed(seed)
    net = network()
    opt = torch.optim.AdamW(net.parameters(), lr=.01, weight_decay=.01)
    mask = mask_for(name)
    train, valid = [(x*mask,y,w) for x,y,w in (train,valid)]
    best = float('inf')
    for epoch in range(1,121):
        opt.zero_grad()
        loss(net,train).backward()
        opt.step()
        with torch.no_grad():
            score = loss(net,valid).item()
            if score < best:
                state, best, selected = deepcopy(net.state_dict()), score, epoch
    return dict(seed=seed, epoch=selected, validation=best,
                weights={k:v.tolist() for k,v in state.items()})


def linear(train, valid):
    x,y,w = (a.double() for a in train)
    mean = w @ x
    scale = (w @ (x-mean).square()).sqrt().clamp_min(1e-6)
    train = ((x-mean)/scale,y,w)
    valid = ((valid[0].double()-mean)/scale,valid[1].double(),valid[2].double())
    candidates = []
    for penalty in (.0001,.001,.01,.1):
        net = nn.Linear(len(FEATURES),1).double()
        nn.init.zeros_(net.weight)
        nn.init.zeros_(net.bias)
        opt = torch.optim.LBFGS(net.parameters(), max_iter=150, line_search_fn='strong_wolfe',
                                tolerance_grad=1e-9, tolerance_change=1e-12)
        def closure():
            opt.zero_grad()
            objective = loss(net,train) + penalty/2 * net.weight.square().sum()
            objective.backward()
            return objective
        opt.step(closure)
        closure()
        grad = max(p.grad.abs().max().item() for p in net.parameters())
        if not np.isfinite(grad) or grad > 1e-5:
            raise ValueError('Linear fit did not converge')
        candidates.append(dict(penalty=penalty, max_gradient=grad, validation=loss(net,valid).item(),
                               coef=net.weight.flatten().tolist(), bias=net.bias.item()))
    return dict(mean=mean.tolist(), scale=scale.tolist(), candidates=candidates,
                selected=min(range(len(candidates)), key=lambda i:candidates[i]['validation']))


def restore(path, variant='full'):
    rec = json.loads(path.read_text())
    if (rec['schema'] != VERSION or rec['features'] != list(FEATURES) or rec['variant'] != variant
            or [v['seed'] for v in rec['models']] != list(SEEDS)):
        raise ValueError('Incompatible value ensemble')
    nets = []
    for item in rec['models']:
        net = network()
        state = {k:torch.tensor(v,dtype=torch.float32) for k,v in item['weights'].items()}
        if not all(torch.isfinite(v).all() for v in state.values()):
            raise ValueError('Nonfinite parameters')
        net.load_state_dict(state,strict=True)
        nets.append(net.eval().requires_grad_(False))
    return nets


@torch.inference_mode()
def probabilities(nets,x):
    p = torch.stack([net(x).flatten().sigmoid() for net in nets])
    if not p.isfinite().all():
        raise ValueError('Nonfinite prediction')
    return p.numpy()


def group_name(root):
    return {sha256(p):json.loads(p.read_text())['config']['agent_b'] for p in root.glob('*/run.json')}


def scores(records, predictions):
    # Reuse Phase 1 calibration, stage weights and paired whole-battle intervals.
    out = {}
    for name,p in predictions.items():
        result = evaluate(records,dict(linear=predictions['full'],neural=p))
        out[name] = dict(**result['neural'], delta_log_loss=result['neural_minus_linear_log_loss'],
                         delta_brier=result['neural_minus_linear_brier'])
    return out


def run(out):
    start = time.monotonic()
    out.mkdir(parents=True,exist_ok=False)
    torch.set_num_threads(1)
    torch.use_deterministic_algorithms(True)
    inputs = {}
    dev = ROOT/'runs/v4-development'
    partitions, games = load_partition(dev,'development',inputs,encoder=features)
    opponents = group_name(dev)
    for k in partitions:
        if opponents[k.split(':')[0]] == 'switch-active':
            partitions[k] = 'excluded'
    if Counter(partitions.values()) != dict(development_fit=72,development_check=24,excluded=48):
        raise ValueError('Development split changed')
    train,valid = [tensors([r for k in games if partitions[k]==part for r in games[k]])
                   for part in ('development_fit','development_check')]
    baseline = linear(train,valid)
    save(out/'linear.json',baseline)
    variants = ['full','material_only','original',*('without_'+k for k in GROUPS)]
    frozen = {}
    for name in variants:
        path = out/f'{name}.json'
        save(path,dict(schema=VERSION,features=FEATURES,variant=name,
                       models=[train_net(train,valid,name,s) for s in SEEDS]))
        frozen[name] = restore(path,name)
        print('Frozen',name,flush=True)
    hashes = {p.name:sha256(p) for p in out.glob('*.json')}
    save(out/'freeze.json',hashes)
    test = ROOT/'runs/v4-acceptance'
    splits, games = load_partition(test,'evaluation',inputs,encoder=features)
    opponents = group_name(test)
    if partitions.keys() & splits.keys() or Counter(splits.values()) != {'evaluation':288}:
        raise ValueError('Test partition changed')
    report = {}
    for target in ('switch-active','switch-moderate','gen1-heuristic'):
        rows = [r for k in games if opponents[k.split(':')[0]]==target for r in games[k]]
        if len({r[0] for r in rows}) != 96:
            raise ValueError('Opponent schedule changed')
        x,y,w = tensors(rows)
        fit = baseline['candidates'][baseline['selected']]
        z = (x.numpy()-np.array(baseline['mean']))/baseline['scale']
        preds = dict(linear=1/(1+np.exp(-(z@fit['coef']+fit['bias']))),
                     constant=np.full(len(rows),float(train[1]@train[2])))
        seed_losses = {}
        for name,nets in frozen.items():
            ps = probabilities(nets,x*mask_for(name))
            preds[name] = ps.mean(axis=0)
            seed_losses[name] = [float(weights(rows) @ -np.log(np.clip(np.where(y.numpy(),p,1-p),1e-7,1))) for p in ps]
        report[target] = dict(scores=scores(rows,preds),seed_log_loss=seed_losses)
        print(target,{k:round(v['metrics']['overall']['log_loss'],5) for k,v in report[target]['scores'].items()})
    if any(sha256(out/name)!=h for name,h in hashes.items()):
        raise ValueError('Frozen checkpoint changed')
    save(out/'inputs.json',inputs)
    save(out/'partitions.json',partitions|splits)
    save(out/'report.json',dict(results=report,seconds=time.monotonic()-start,torch=torch.__version__,
        train_rows=len(train[0]),validation_rows=len(valid[0]),features=FEATURES,groups=GROUPS,
        source={p.name:sha256(p) for p in [Path(__file__),Path(__file__).with_name('value_data.py'),
            Path(__file__).with_name('value_network.py'),ROOT/'docs/VALUE-PHASE2-PLAN.md']}))


if __name__ == '__main__':
    parser = argparse.ArgumentParser()
    parser.add_argument('--output',required=True,type=Path)
    run(parser.parse_args().output)
