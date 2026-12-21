"""Read-only Phase 7F audit. Recompute both neural corrections without a simulator."""
from dataclasses import replace
import json

import torch

from battlemind.adapter import resolve_action
from battlemind.competitive import Agent, load_models
from battlemind.environment import ROOT, sha256
from battlemind.labels import snapshot_hash
from battlemind.planning import adaptive
from battlemind.planning.switching import RootReplies, load as switch_head
from battlemind.schema import snapshot_from_dict
from . import qvalue_model as q, ranking_model as rank
from .decision_panel import OUT, PRIOR, RANK, read, verify
from .decision_results import ARMS, aggregate, analyze
from .qvalue_data import content, inputs
from .qvalue_probe import rerank
from .ranking_results import metrics, summarize

RUN = ROOT/"runs/validation-7f-1"


def audit_row(request, item, row, models, head, nets):
    obs = snapshot_from_dict(request["observation"])
    if (any(row[k] != v for k, v in item.items()) or request["decision_id"] != item["decision_id"]
            or snapshot_hash(request["observation"]) != item["snapshot"]
            or content(request["observation"]) != item["content"]):
        raise ValueError("Request or selection changed")
    scores = Agent("neural-tactical", models).act(obs).scores
    order = sorted(scores, key=scores.get, reverse=True)
    gap = scores[order[0]]-scores[order[1]]
    pred, signal = adaptive.forecasts(obs, replace(models, responses=RootReplies(models.responses, head, obs)))
    route, count, deep = adaptive.allocate(scores, signal)
    actions = order[:3] if len(order) >= 3 and scores[order[0]]-scores[order[2]] <= .25 else order[:2]
    if (gap != item["gap"] or item["close"] != (gap <= .1) or deep or route != row["budget"]
            or actions != row["actions"] or scores != row["tactical"]
            or row["nodes"] != dict.fromkeys(ARMS, len(actions)*count)):
        raise ValueError("Changed compute or candidate set")
    features = inputs(obs, actions, pred["adaptive"][0].tolist(), signal.entropy, models)
    base = row["arms"]["sampled"]["utility"]
    corrections = dict(sampled=base, half={k: v/2 for k, v in base.items()})
    for name, net in nets.items():
        output = net(torch.tensor(features, dtype=torch.float32)).tolist()
        if output != row["outputs"][name]:
            raise ValueError("Network replay mismatch")
        corrections[name] = {k: (base[k]+(v-output[0]))/2
                             for k, v in zip(actions[1:], output[1:], strict=True)}
    ref = row["reference"]
    expected = rerank(scores, ref["utility"])
    if ref["scores"] != expected["scores"] or ref["choice"] != expected["choice"] or ref["nodes"] != 48*len(actions):
        raise ValueError("Reference correction mismatch")
    for arm in ARMS:
        choice = rerank(scores, corrections[arm])
        resolve_action(choice["choice"], obs, request["legal_mapping"])
        if (choice != row["arms"][arm] or row["choices"][arm] != choice["choice"]
                or metrics(choice["scores"], ref, actions) != row["metrics"][arm]):
            raise ValueError("Action or metric mismatch")


@torch.inference_mode()
def review():
    hashes = read(RUN/"complete.json")["hashes"]
    freeze = read(RUN/"freeze.json")
    if any(sha256(RUN/f) != h for f, h in hashes.items()) or freeze["pins"] != verify():
        raise ValueError("Input or output inventory mismatch")
    models, info = load_models(["plan-adaptive", "neural-belief"])
    head = switch_head(OUT/"learn", read(PRIOR/"freeze.json")["prior"]["checkpoint_inventory"])["public"]
    nets = dict(qvalue=q.load(PRIOR/"q.json", freeze["q"], sha256(PRIOR/"training.json")),
                ranking=rank.load(RANK/"rank.json", freeze["rank"], sha256(RANK/"training.json")))
    panel, summary = read(RUN/"panel.json"), read(RUN/"summary.json")
    if (info != freeze["models"] or panel["inputs"] != hashes["requests.jsonl"]
            or summary["panel"] != hashes["panel.json"] or panel["counts"] != summary["inventory"]):
        raise ValueError("Panel or model metadata changed")
    rows = []
    with (RUN/"requests.jsonl").open("rb") as requests, (RUN/"decisions.jsonl").open("rb") as decisions:
        for request, item, row in zip(map(json.loads, requests), panel["items"], map(json.loads, decisions), strict=True):
            audit_row(request, item, row, models, head, nets)
            rows.append(row)
    blocks = aggregate(rows)
    expected = dict(**summarize(rows), **analyze(blocks, summary))
    if blocks != read(RUN/"blocks.json") or any(v != summary[k] for k, v in expected.items()):
        raise ValueError("Portable results changed")
    return dict(positions=len(rows), choices=4*len(rows), checks=summary["checks"])


if __name__ == "__main__":
    print(json.dumps(review(), allow_nan=False))
