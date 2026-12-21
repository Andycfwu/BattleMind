"""Recover tactical scores for the exact 7D distillation examples, without new rollouts."""
from dataclasses import replace

import orjson
import torch

from battlemind.competitive import Agent
from battlemind.environment import ROOT, sha256
from battlemind.planning import adaptive
from battlemind.planning.switching import RootReplies
from battlemind.schema import snapshot_from_dict
from .phase7_budget import read
from .qvalue_data import content, inputs, panel_rows
from .qvalue_probe import freeze as prior_freeze

PRIOR = ROOT/"runs/qvalue-7d-1"
MANIFEST = "60871a108533ff5e734ac0fe8b1bbb4a99f55a273010908922de39dbc1fff49c"


def freeze():
    if sha256(PRIOR/"complete.json") != MANIFEST:
        raise ValueError("Changed Phase 7D manifest")
    hashes = read(PRIOR/"complete.json")["hashes"]
    if any(sha256(PRIOR/f) != h for f, h in hashes.items()) or read(PRIOR/"freeze.json") != prior_freeze():
        raise ValueError("Changed development, models or baseline implementation")
    paths = [ROOT/"docs/PHASE-7E-PLAN.md", *sorted((ROOT/"diagnostics").glob("ranking_*.py"))]
    return dict(prior=MANIFEST, hashes=hashes, code={p.relative_to(ROOT).as_posix(): sha256(p) for p in paths})


def validate_split(splits, assignment):
    used = set()
    for name, rows in splits.items():
        for row in rows:
            if row["content"] in used or assignment.get(row["game"]) != name:
                raise ValueError("Duplicate state or crossed game boundary")
            used.add(row["content"])
    return used


@torch.inference_mode()
def prepare(folders, assignment, models, head, guard):
    splits = {part: read(PRIOR/(part+".json")) for part in ("fit", "validation")}
    used = validate_split(splits, assignment)
    pending = {(r["game"], r["decision_id"]): r for rows in splits.values() for r in rows}
    if len(pending) != len(used):
        raise ValueError("Duplicate training identity")
    for folder, run in folders:
        guard()
        with (folder/"decisions.jsonl").open("rb") as f:
            for record in map(orjson.loads, f):
                if record["player"] != "a":
                    continue
                key = f'{run}:{record["match"]}', record["decision_id"]
                if key not in pending:
                    continue
                row = pending.pop(key)
                obs = snapshot_from_dict(record["observation"])
                scores = Agent("neural-tactical", models).act(obs).scores
                top = sorted(scores, key=scores.get, reverse=True)[:3]
                if len(top) == 3 and scores[top[0]]-scores[top[2]] > .25:
                    top.pop()
                wrapped = replace(models, responses=RootReplies(models.responses, head, obs))
                pred, signal = adaptive.forecasts(obs, wrapped)
                features = inputs(obs, top, pred["adaptive"][0].tolist(), signal.entropy, models)
                if (content(record["observation"]) != row["content"] or top != row["actions"]
                        or adaptive.allocate(scores, signal)[0] != row["budget"]
                        or [list(x) for x in features] != row["x"]):
                    raise ValueError("Changed shortlist or observer features")
                row["tactics"] = [scores[a] for a in top]
    if pending:
        raise ValueError("Incomplete archived examples")
    return splits, used


def evaluation(panel, used):
    """The 7D selector already excludes all B/C content before taking four per game."""
    with (PRIOR/"decisions.jsonl").open("rb") as f:
        previous = {(r["game"], r["decision_id"]): r["content"] for r in map(orjson.loads, f)}
    if len(previous) != 1437 or used.intersection(previous.values()):
        raise ValueError("Changed Phase 7D exclusions")
    used.update(previous.values())
    for game, row, digest in panel_rows(panel, used):
        if (game, row["decision_id"]) in previous:
            raise ValueError("Repeated evaluation request")
        yield game, row, digest
