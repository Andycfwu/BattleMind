"""Observer-only inputs, split by archived game, and synthetic paired Q labels."""
from collections import Counter, defaultdict
from dataclasses import replace
import hashlib
import random

import orjson
import torch

from battlemind.adapter import resolve_action
from battlemind.competitive import Agent
from battlemind.environment import sha256
from battlemind.labels import snapshot_hash
from battlemind.planning import adaptive, worlds
from battlemind.planning.bridge import worker
from battlemind.planning.models import features
from battlemind.planning.search import evaluate
from battlemind.planning.switching import RootReplies
from battlemind.schema import snapshot_from_dict
from .phase6_data import verified
from .phase7_budget import OUT, read
from .phase7_data import PREVIOUS
from .qvalue_model import encode
from .weighted_review import RUN
from .weighted_search import categorical

PHASES = ("fit", "anchors", "selection", "development")


def archives():
    prior = read(PREVIOUS/"learn/freeze.json")
    assignment = read(OUT/"learn/partitions.json")
    folders = []
    ids = set()
    for name in PHASES:
        path, hashes = verified(name)
        if sha256(path/"hashes.json") != prior["inputs"][name]["inventory"]:
            raise ValueError("Unpinned development input")
        for cell in read(path/"freeze.json")["configs"]:
            run = hashes[cell+"/run.json"]
            folders.append((path/cell, run))
            for i in range(24):
                key = f"{run}:{i}"
                if key in ids:
                    raise ValueError("Repeated game")
                ids.add(key)
    panel = {g["key"]: g for g in read(OUT/"panel/games.json")}
    if (ids != assignment.keys() or ids & panel.keys() or len(panel) != 360
            or Counter(assignment.values()) != dict(fit=863, validation=168, calibration=168, excluded=1)):
        raise ValueError("Missing or overlapping partitions")
    return folders, assignment, panel


def content(observation):
    return snapshot_hash({**observation, "request_id": 0})


def ranked(rows, run, allowed):
    groups = defaultdict(list)
    seen = set()
    for r in rows:
        key = f'{run}:{r["match"]}'
        if r["player"] != "a" or key not in allowed:
            continue
        uid = r["decision_id"]
        if (uid in seen or snapshot_hash(r["observation"]) != r["snapshot_sha256"]
                or uid != f'm{r["match"]}:a:r{r["observation"]["request_id"]}'):
            raise ValueError("Repeated or corrupt input")
        seen.add(uid)
        rank = hashlib.sha256(f"7411:{key}:{uid}".encode()).digest()
        groups[key].append((rank, r))
    for key, group in sorted(groups.items()):
        yield key, [r for _, r in sorted(group, key=lambda item: item[0])]


def panel_rows(panel, used):
    old = set()
    for path in (OUT/"review/actions.jsonl", RUN/"decisions.jsonl"):
        with path.open("rb") as f:
            old.update((r["game"], r["decision_id"]) for r in map(orjson.loads, f))
    paths = sorted((OUT/"panel").glob("*/decisions.jsonl"))

    def cells():
        for path in paths:
            run = sha256(path.with_name("run.json"))
            with path.open("rb") as f:
                yield from ranked(map(orjson.loads, f), run, panel)

    # First collect prior content hashes across the entire panel, one cell in RAM.
    removed, games = set(), set()
    for key, rows in cells():
        games.add(key)
        for row in rows:
            uid = key, row["decision_id"]
            if uid in old:
                removed.add(uid)
                used.add(content(row["observation"]))
    if len(old) != 4320 or removed != old or games != panel.keys():
        raise ValueError("Incomplete prior replay exclusions")
    for key, rows in cells():
        count = 0
        for row in rows:
            digest = content(row["observation"])
            if digest in used:
                continue
            used.add(digest)
            yield key, row, digest
            count += 1
            if count == 4:
                break


def inputs(obs, actions, replies, entropy, models):
    x = torch.tensor([features(obs)], dtype=torch.float32)
    value = float(models.forecasts.value.predict(x)[0])
    return encode(obs, actions, replies, entropy, value)


def targets(actions, values, scores, penalty):
    means, risks, _, _ = adaptive.compare_worlds(actions, values, scores, penalty)
    return [means[a]-penalty*risks[a] for a in actions]


@torch.inference_mode()
def teach(obs, models, head, guard):
    tactical = Agent("neural-tactical", models).act(obs)
    scores = tactical.scores
    if worlds.gate(obs, models.beliefs, scores):
        return None
    wrapped = replace(models, responses=RootReplies(models.responses, head, obs))
    pred, signal = adaptive.forecasts(obs, wrapped)
    budget, _, deep = adaptive.allocate(scores, signal)
    if deep:
        return None
    actions = sorted(scores, key=scores.get, reverse=True)[:3]
    if len(actions) == 3 and scores[actions[0]]-scores[actions[2]] > .25:
        actions.pop()
    replies = pred["adaptive"][0].tolist()
    x = inputs(obs, actions, replies, signal.entropy, models)
    rng = random.Random(worlds.seed(obs) ^ 7412)
    values = []
    for _ in range(3):
        guard()
        batch = []
        for _ in range(4):
            own, foe = (worlds.party(obs, models.beliefs, rng, side) for side in (True, False))
            reply = categorical(worlds.reply_options(obs, foe, replies).items(), rng.random())
            batch.append(dict(own=own, foe=foe, reply=reply, turn=obs.turn,
                              seed=[rng.randrange(65536) for _ in range(4)]))
        results = worker().call("root", worlds=batch, actions=actions, menu=list(scores), keep=False)
        if len(results) != 4*len(actions):
            raise ValueError("Missing teacher transition")
        values.extend(evaluate(obs, results, models)[1])
    y = targets(actions, values, scores, .10+.25*signal.entropy)
    return dict(x=x, y=y, actions=actions, nodes=len(values), budget=budget)


def development(folders, assignment, used, models, head, guard):
    data = {}
    for part in ("fit", "validation"):
        allowed = {key for key, split in assignment.items() if split == part}
        rows = []
        for folder, run in folders:
            guard()
            if not any(f"{run}:{i}" in allowed for i in range(24)):
                continue
            with (folder/"decisions.jsonl").open("rb") as f:
                for key, group in ranked(map(orjson.loads, f), run, allowed):
                    count = 0
                    for row in group:
                        digest = content(row["observation"])
                        if digest in used:
                            continue
                        obs = snapshot_from_dict(row["observation"])
                        sample = teach(obs, models, head, guard)
                        if sample is None:
                            continue
                        for action in sample["actions"]:
                            resolve_action(action, obs, row["legal_mapping"])
                        used.add(digest)
                        rows.append(dict(**sample, game=key, decision_id=row["decision_id"], content=digest))
                        if len(rows) % 400 == 0:
                            print(part, len(rows), "teacher positions", flush=True)
                        count += 1
                        if count == 2:
                            break
        data[part] = rows
        print(part, len(rows), "in", len({r["game"] for r in rows}), "games", flush=True)
    return data
