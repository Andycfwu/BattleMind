"""Offline prerequisite for Phase 8. Re-run the live policies on frozen 7F and 7E requests."""
from collections import Counter

import json
from time import monotonic

import orjson
import torch

from battlemind import competitive, runner
from battlemind.adapter import resolve_action
from battlemind.environment import ROOT, sha256
from battlemind.labels import snapshot_hash
from battlemind.planning.bridge import local_worker
from battlemind.schema import snapshot_from_dict
from .decision_panel import OUT, RANK, read, verify
from .live_search import HALF, VALUE, TRAINING, registered, q
from .qvalue_data import content

PANEL = ROOT/"runs/validation-7f-1"
MANIFEST = "ecc24e833297f20151989dfacc4e7b92da68f3b93f574839ab41393b836905e4"


def examples():
    with (PANEL/"requests.jsonl").open("rb") as requests, (PANEL/"decisions.jsonl").open("rb") as decisions:
        yield from zip(map(orjson.loads, requests), map(orjson.loads, decisions), strict=True)
    # Also cover every protected route in 7E, which the 7F screen omitted.
    with (RANK/"decisions.jsonl").open("rb") as f:
        pending = {(r["game"], r["decision_id"]): r for r in map(orjson.loads, f)
                   if r["budget"] in ("deep", "direct")}
    for path in sorted((OUT/"panel").glob("*/decisions.jsonl")):
        run = sha256(path.with_name("run.json"))
        with path.open("rb") as f:
            for row in map(orjson.loads, f):
                item = pending.pop((f'{run}:{row["match"]}', row["decision_id"]), None)
                if item:
                    yield row, item
    if pending:
        raise ValueError("Missing protected requests")


def inputs():
    if sha256(PANEL/"complete.json") != MANIFEST:
        raise ValueError("Changed 7F inventory")
    if (any(sha256(PANEL/k) != v for k, v in read(PANEL/"complete.json")["hashes"].items())
            or verify() != read(PANEL/"freeze.json")["pins"]):
        raise ValueError("Changed 7F evidence")


def parity(deadline):
    torch.use_deterministic_algorithms(True)
    start = monotonic()
    inputs()
    counts = Counter()
    with registered(), local_worker() as pipe:
        agents = {}
        for method in (VALUE, HALF):
            bundle, _ = competitive.load_models([method, "tempo"])
            agents[method] = runner.make_policy(method, 8100, checkpoint=bundle)
        net = agents[VALUE].bundle.net
        frozen = q.checkpoint(net, TRAINING)
        for row, item in examples():
            if monotonic() >= deadline:
                raise TimeoutError("Parity deadline")
            raw = row["observation"]
            if (row["player"] != "a" or content(raw) != item["content"]
                    or snapshot_hash(raw) != row["snapshot_sha256"] or row["decision_id"] != item["decision_id"]):
                raise ValueError("Substituted parity input")
            obs = snapshot_from_dict(raw)
            decisions = []
            for method, key in ((VALUE, "qvalue"), (HALF, "half")):
                d = agents[method].act(obs)
                resolve_action(d.chosen_action, obs, row["legal_mapping"])
                if (d.chosen_action != item["choices"][key] or d.budget != item["budget"]
                        or d.planning.nodes != item["nodes"][key]
                        or d.half_choice != item["choices"]["half"]):
                    raise ValueError("Failed choice or budget parity")
                if "arms" in item and (d.scores != item["arms"][key]["scores"]
                        or method == VALUE and list(d.action_values.values()) != item["outputs"][key]):
                    raise ValueError("Failed one-turn score parity")
                decisions.append(d)
            a, b = decisions
            if a.planning != b.planning or a.signal != b.signal or a.tactical_scores != b.tactical_scores:
                raise ValueError("Search trace mismatch")
            counts[d.budget] += 1
    if (counts != dict(light=401, broad=1005, deep=67, direct=830)
            or q.checkpoint(net, TRAINING) != frozen or pipe.process.poll() != 0):
        raise ValueError("Parity coverage, model or cleanup failure")
    return dict(routes=counts, actions=sum(counts.values())*2, seconds=monotonic()-start, manifest=MANIFEST)


if __name__ == "__main__":
    print(json.dumps(parity(monotonic()+300)))
