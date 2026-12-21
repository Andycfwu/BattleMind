"""Independent, frozen Phase 7F decision benchmark. No fitting or battle collection."""
import argparse
from collections import Counter
from dataclasses import asdict
import json
from pathlib import Path
from time import monotonic

import orjson
import torch

from battlemind.adapter import resolve_action
from battlemind.comparison import HOME, BUDGET, check_partition, inventory, schedule
from battlemind.competitive import Agent, load_models
from battlemind.environment import ROOT, sha256
from battlemind.planning import adaptive, worlds
from battlemind.planning.bridge import local_worker
from battlemind.planning.switching import load as switch_head
from battlemind.runner import scheduled_match
from battlemind.schema import snapshot_from_dict
from . import qvalue_model as q, ranking_model as rank
from .decision_results import aggregate, analyze
from .phase5_budget import OUT as FIVE
from .phase7_budget import OUT, read
from .qvalue_data import content, ranked
from .ranking_data import PRIOR, freeze
from .ranking_probe import compare
from .ranking_results import summarize
from .weighted_probe import write

ARCHIVE = HOME/"final"
RANK = PRIOR.parent/"ranking-7e-1"
PINS = {
    ARCHIVE/"hashes.json": "67616136e0c5424af140e6234b1da989c1840601a93803ecc39cb3cb7cc3948a",
    FIVE/"learn/partitions.json": "2e37fc79ecbc654c9c2d6f9430fd9ba037d89e5cc6f52075364a2b062947d5b5",
    OUT/"learn/partitions.json": "d80721e9f67917e14369d4b26f9b0890e54024d242f34b14ffcc6292cf0c18bd",
    RANK/"complete.json": "a652b31dd2116c4f7fc658388c8820432201636d2618cd532c6aa1af7a8fc4f5",
}


def verify():
    if any(sha256(p) != h for p, h in PINS.items()) or inventory(ARCHIVE) != read(ARCHIVE/"hashes.json"):
        raise ValueError("Changed archive or manifest")
    hashes = read(RANK/"complete.json")["hashes"]
    if any(sha256(RANK/f) != h for f, h in hashes.items()) or read(RANK/"freeze.json") != freeze():
        raise ValueError("Changed comparison inputs")
    paths = [*PINS, ROOT/"docs/PHASE-7F-PLAN.md", Path(__file__), Path(__file__).with_name("decision_results.py")]
    return {p.resolve().relative_to(ROOT).as_posix(): sha256(p) for p in paths}


def cells():
    games = read(ARCHIVE/"games.json")
    check_partition(games, read(OUT/"panel/games.json"))
    index = {g["key"]: g for g in games}
    old = set(read(FIVE/"learn/partitions.json")) | set(read(OUT/"learn/partitions.json"))
    close, manifest = read(ARCHIVE/"closure.json"), read(ARCHIVE/"freeze.json")
    if (len(index) != 960 or index.keys() & old or manifest["budget"] != BUDGET
            or (close["status"], close["requested"], close["cleanup"]) != ("audited", 960, True)):
        raise ValueError("Archive size, partition or audit mismatch")
    for name, pack, cycle, cfg in schedule(BUDGET["phases"]["final"]):
        path = ARCHIVE/name
        run = sha256(path/"run.json")
        audit = read(ARCHIVE/(name+".json"))["audit"]
        config = json.loads(json.dumps(asdict(cfg)))
        if (config != manifest["configs"][name] or read(path/"run.json")["config"] != config
                or not audit["ok"] or audit["competition"]["verified_terminals"] != 24):
            raise ValueError("Cell settings or audit mismatch")
        group, roles = {}, set()
        with (path/"battles.jsonl").open("rb") as f:
            for i, b in enumerate(map(orjson.loads, f)):
                key = f"{run}:{i}"
                g = index.pop(key)
                if ((g["pack"], g["cycle"], g["agent"], g["opponent"]) != (pack, cycle, cfg.agent_a, cfg.agent_b)
                        or b["match"] != i or g["match"] != i or b["status"] != "completed"
                        or g["engine"] != b["engine_record"]["sha256"]
                        or scheduled_match(i, 4) != (b["team_indices"], b["challenger"])):
                    raise ValueError("Unexpected game identity or schedule")
                role = b["player_roles"]["a"]
                roles.add((i//4, b["team_indices"]["a"], role))
                group[key] = dict(pack=pack, pair=i//4, cycle=cycle, generator=cfg.agent_a,
                                  opponent=cfg.agent_b, seat=role, slot=i%4)
        if len(group) != 24 or len(roles) != 24:
            raise ValueError("Unbalanced schedule")
        yield path, run, group
    if index:
        raise ValueError("Incomplete archive scan")


def excluded():
    used = {x["content"] for part in ("fit", "validation") for x in read(PRIOR/(part+".json"))}
    for path in sorted((OUT/"panel").glob("*/decisions.jsonl")):
        with path.open("rb") as f:
            used.update(content(r["observation"]) for r in map(orjson.loads, f) if r["player"] == "a")
    return used


@torch.inference_mode()
def gap(row, models):
    obs = snapshot_from_dict(row["observation"])
    scores = Agent("neural-tactical", models).act(obs).scores
    if worlds.gate(obs, models.beliefs, scores):
        return None
    first, second = sorted(scores.values(), reverse=True)[:2]
    margin = first-second
    # Only this branch can be deep. The frozen switch head leaves the allocator signal intact.
    if margin <= .06 and adaptive.allocate(scores, adaptive.forecasts(obs, models)[1])[2]:
        return None
    return margin


def select(group, used, screen, counts):
    """Take at most one observation per game per cohort. Never replace the main draw."""
    main = True
    for row in group:
        digest = content(row["observation"])
        if digest in used:
            counts["duplicate"] += 1
            continue
        margin = screen(row)
        if margin is None:
            counts["bypassed"] += 1
            continue
        close = margin <= .1
        if main or close:
            used.add(digest)
            yield row, dict(main=main, close=close, gap=margin, content=digest)
            main = False
        if close:
            break


def prepare(folder, models, guard):
    used, counts, items = excluded(), Counter(), []
    with (folder/"requests.jsonl").open("xb") as stream:
        for path, run, games in cells():
            guard()
            with (path/"decisions.jsonl").open("rb") as f:
                groups = dict(ranked(map(orjson.loads, f), run, games))
            if groups.keys() != games.keys():
                raise ValueError("Game missing decisions")
            for key, rows in groups.items():
                guard()
                counts["games"] += 1
                counts["requests"] += len(rows)
                for row, tags in select(rows, used, lambda r: gap(r, models), counts):
                    items.append(dict(**tags, game=key, decision_id=row["decision_id"],
                                      snapshot=row["snapshot_sha256"], **games[key]))
                    stream.write(orjson.dumps(row, option=orjson.OPT_APPEND_NEWLINE))
    if counts["games"] != 960 or not 0 < len(items) <= 1920:
        raise ValueError("Panel allocation mismatch")
    write(folder/"panel.json", dict(counts=counts, items=items, inputs=sha256(folder/"requests.jsonl")))
    return sha256(folder/"panel.json")


def replay(i, item, row, models, head, nets, deadline):
    obs = snapshot_from_dict(row["observation"])
    historical = Agent(item["generator"], models).act(obs)
    if (row["decision_id"] != item["decision_id"] or content(row["observation"]) != item["content"]
            or row["snapshot_sha256"] != item["snapshot"] or asdict(historical) != row["policy_evaluation"]
            or historical.chosen_action != row["chosen_action"]
            or resolve_action(historical.chosen_action, obs, row["legal_mapping"]) != row["command"]):
        raise ValueError("Archived decision failed replay")
    # The 7E interface checks against a tactical anchor. This is a separate derived input.
    anchor = Agent("neural-tactical", models).act(obs)
    inputs = dict(observation=row["observation"], legal_mapping=row["legal_mapping"],
                  policy_evaluation=asdict(anchor), chosen_action=anchor.chosen_action)
    result = compare(i, inputs, models, head, nets, deadline)
    if result.get("close") != item["close"] or result["reference"]["nodes"] != 48*len(result["actions"]):
        raise ValueError("Changed eligibility or reference allocation")
    return {**item, **result}


def run(folder):
    start = monotonic()
    folder.mkdir(exist_ok=False)

    def guard():
        if monotonic() >= start+840:
            raise TimeoutError("Reached reporting reserve")

    try:
        torch.use_deterministic_algorithms(True)
        pins = verify()
        models, info = load_models(["plan-adaptive", "neural-belief"])
        head = switch_head(OUT/"learn", read(PRIOR/"freeze.json")["prior"]["checkpoint_inventory"])["public"]
        d, e = read(RANK/"freeze.json")["hashes"], read(RANK/"complete.json")["hashes"]
        qnet = q.load(PRIOR/"q.json", d["q.json"], d["training.json"])
        rnet = rank.load(RANK/"rank.json", e["rank.json"], e["training.json"])
        nets = dict(sampled=None, half=None, qvalue=qnet, ranking=rnet)

        def weights():
            return q.checkpoint(qnet, d["training.json"]), rank.checkpoint(rnet, e["training.json"])

        before = weights()
        write(folder/"freeze.json", dict(pins=pins, models=info, q=d["q.json"], rank=e["rank.json"]))
        digest = prepare(folder, models, guard)
        panel = read(folder/"panel.json")
        ready = monotonic()
        print(len(panel["items"]), "frozen positions", panel["counts"], flush=True)
        guard()
        rows = []
        with local_worker() as pipe, (folder/"requests.jsonl").open("rb") as f, (folder/"decisions.jsonl").open("xb") as out:
            for i, (item, row) in enumerate(zip(panel["items"], map(orjson.loads, f), strict=True)):
                guard()
                result = replay(i, item, row, models, head, nets, start+840)
                out.write(orjson.dumps(result, option=orjson.OPT_APPEND_NEWLINE))
                rows.append(result)
                if len(rows) % 250 == 0:
                    print(len(rows), "scored", flush=True)
        if (pipe.process.poll() != 0 or verify() != pins or weights() != before
                or digest != sha256(folder/"panel.json") or panel["inputs"] != sha256(folder/"requests.jsonl")):
            raise ValueError("Worker, parameters, inputs or panel changed")
        blocks = aggregate(rows)
        summary = dict(**summarize(rows), inventory=panel["counts"], panel=digest, verified=True,
                       preparation_s=ready-start, evaluation_and_checks_s=monotonic()-ready)
        summary.update(analyze(blocks, summary))
        write(folder/"blocks.json", blocks)
        write(folder/"summary.json", summary)
        hashes = {p.name: sha256(p) for p in sorted(folder.iterdir())}
        if monotonic()-start >= 900:
            raise TimeoutError("Reporting overrun")
        write(folder/"complete.json", dict(seconds=monotonic()-start, hashes=hashes))
        print(summary["checks"])
    except Exception as exc:
        write(folder/"stop.json", dict(seconds=monotonic()-start, error=repr(exc)))
        raise


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", required=True, type=Path)
    run(parser.parse_args().output)
