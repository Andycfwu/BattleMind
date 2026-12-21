"""Read-only audit of Phase 7D. No training, battle, or simulator call."""
from itertools import combinations
import json
import math

import torch

from battlemind.environment import ROOT, sha256
from .phase7_budget import read
from .qvalue_model import batch, load, losses
from .qvalue_probe import freeze, rerank, summary
from .qvalue_results import aggregate, checks, paired

RUN = ROOT/"runs/qvalue-7d-1"


@torch.inference_mode()
def review():
    torch.set_num_threads(1)
    hashes = read(RUN/"complete.json")["hashes"]
    if (any(sha256(RUN/name) != h for name, h in hashes.items())
            or read(RUN/"freeze.json") != freeze()):
        raise ValueError("Changed inputs or outputs")
    log = read(RUN/"training.json")
    rows = list(map(json.loads, (RUN/"decisions.jsonl").read_bytes().splitlines()))
    groups = [read(RUN/"fit.json"), read(RUN/"validation.json"), rows]
    for a, b in combinations(groups, 2):
        for key in ("content", "game"):
            if {r[key] for r in a} & {r[key] for r in b}:
                raise ValueError("Partition overlap")
    if any(len({r["content"] for r in part}) != len(part) for part in groups):
        raise ValueError("Repeated content")
    net = load(RUN/"q.json", hashes["q.json"], hashes["training.json"])
    x, y, mask, weights = batch(groups[1])
    score = (losses(net(x), y, mask)*weights).mean().item()
    best = min(log["history"], key=lambda e: e["validation"])
    if (log["selected"] != best["epoch"] or not math.isclose(score, best["validation"], abs_tol=1e-8)
            or log["freeze"] != hashes["freeze.json"]):
        raise ValueError("Checkpoint selection mismatch")
    for r in rows:
        if r["nodes"]["sampled"] != r["nodes"]["hybrid"] or max(r["nodes"].values()) > 15:
            raise ValueError("Unbalanced simulation work")
        if "metrics" not in r:
            if r["budget"] not in ("direct", "deep") or len(set(r["choices"].values())) != 1:
                raise ValueError("Changed protected route")
            continue
        q = r["q"]
        for key, val in zip(r["actions"][1:], q[1:], strict=True):
            expected = (val-q[0]+r["arms"]["sampled"]["utility"][key])/2
            if r["arms"]["hybrid"]["utility"][key] != expected:
                raise ValueError("Changed treatment")
        ref = r["reference"]
        for arm, record in r["arms"].items():
            if record != rerank(r["arms"]["tactical"]["scores"], record["utility"]):
                raise ValueError("Action reconstruction failed")
            if (record["choice"] != r["choices"][arm] or r["metrics"][arm]["regret"] !=
                    max(ref["scores"].values())-ref["scores"][record["choice"]]):
                raise ValueError("Incorrect reference comparison")
    result = read(RUN/"summary.json")
    table = aggregate(rows)
    if (json.loads(json.dumps(table)) != read(RUN/"blocks.json")
            or any(result[k] != v for k, v in summary(rows).items())
            or checks(result, paired(table)) != result["checks"]):
        raise ValueError("Inconsistent aggregates")
    print(json.dumps(dict(verified=True, validation_loss=score, epoch=log["selected"],
                          partitions=list(map(len, groups)), checks=result["checks"])))


if __name__ == "__main__":
    review()
