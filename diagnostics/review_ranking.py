"""Read-only replay of Phase 7E predictions and measurements. No simulator or fit."""
from dataclasses import replace
import json
import math

import torch

from battlemind.competitive import Agent, load_models
from battlemind.environment import ROOT, sha256
from battlemind.planning import adaptive
from battlemind.planning.switching import RootReplies, load as switch_head
from battlemind.schema import snapshot_from_dict
from . import qvalue_model as q, ranking_model as rank
from .phase7_budget import OUT, read
from .qvalue_data import archives, inputs
from .qvalue_probe import rerank
from .ranking_data import PRIOR, evaluation, freeze, prepare
from .ranking_results import ARMS, aggregate, checks, metrics, report, summarize

RUN = ROOT/"runs/ranking-7e-1"


@torch.inference_mode()
def review():
    torch.set_num_threads(1)
    pins = freeze()
    hashes = read(RUN/"complete.json")["hashes"]
    if read(RUN/"freeze.json") != pins or any(sha256(RUN/f) != h for f, h in hashes.items()):
        raise ValueError("Modified inputs or outputs")
    log = read(RUN/"training.json")
    net = rank.load(RUN/"rank.json", hashes["rank.json"], hashes["training.json"])
    baseline = q.load(PRIOR/"q.json", pins["hashes"]["q.json"], pins["hashes"]["training.json"])
    models, _ = load_models(["plan-adaptive"])
    head = switch_head(OUT/"learn", read(PRIOR/"freeze.json")["prior"]["checkpoint_inventory"])["public"]
    folders, assignment, panel = archives()
    data, used = prepare(folders, assignment, models, head, lambda: None)
    x, y, t, mask, weight = rank.batch(data["validation"])
    score = (rank.pair_loss(net(x), y, t, mask)*weight).mean().item()
    best = min(log["history"], key=lambda r: r["validation"])
    if (log["selected"] != best["epoch"] or not math.isclose(score, best["validation"], abs_tol=1e-8)
            or log["freeze"] != hashes["freeze.json"]):
        raise ValueError("Changed validation or selection")
    rows = list(map(json.loads, (RUN/"decisions.jsonl").read_bytes().splitlines()))
    reconstructed = 0
    for (game, row, digest), record in zip(evaluation(panel, used), rows, strict=True):
        if ((game, row["decision_id"], digest) != (record["game"], record["decision_id"], record["content"])
                or len(set(record["nodes"].values())) != 1 or max(record["nodes"].values()) > 15):
            raise ValueError("Changed identity or budget")
        if record["budget"] in ("deep", "direct"):
            if len(set(record["choices"].values())) != 1:
                raise ValueError("Intervention on protected route")
            continue
        obs = snapshot_from_dict(row["observation"])
        tactical = Agent("neural-tactical", models).act(obs).scores
        pred, signal = adaptive.forecasts(obs, replace(models, responses=RootReplies(models.responses, head, obs)))
        actions = record["actions"]
        z = inputs(obs, actions, pred["adaptive"][0].tolist(), signal.entropy, models)
        base = record["arms"]["sampled"]["utility"]
        corrections = {"sampled": base, "half": {k: v/2 for k, v in base.items()}}
        for arm, model in (("qvalue", baseline), ("ranking", net)):
            output = model(torch.tensor(z, dtype=torch.float32)).tolist()
            if output != record["outputs"][arm]:
                raise ValueError("Changed network output")
            corrections[arm] = {a: (base[a]+(v-output[0]))/2
                                for a, v in zip(actions[1:], output[1:], strict=True)}
        for arm in ARMS:
            inferred = rerank(tactical, corrections[arm])
            if (inferred != record["arms"][arm] or inferred["choice"] != record["choices"][arm]
                    or metrics(inferred["scores"], record["reference"], actions) != record["metrics"][arm]):
                raise ValueError("Choice or metric mismatch")
        reconstructed += 1
    tables = dict(all=aggregate(rows), close=aggregate([r for r in rows if r.get("close")]))
    result = read(RUN/"summary.json")
    if (json.loads(json.dumps(tables)) != read(RUN/"blocks.json")
            or any(result[k] != v for k, v in summarize(rows).items())
            or checks(result, report(tables["all"])) != result["checks"]):
        raise ValueError("Aggregates changed")
    return dict(requests=len(rows), one_turn=reconstructed, epoch=best["epoch"],
                validation_loss=score, checks=result["checks"])


if __name__ == "__main__":
    print(json.dumps(review(), allow_nan=False))
