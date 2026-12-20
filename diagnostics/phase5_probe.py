"""Offline engine differential and repeatable search qualification on fit snapshots."""
from collections import Counter
from dataclasses import asdict, replace
import json
from math import comb
import os
from pathlib import Path
import time

import numpy as np
import orjson

from battlemind.comparison import write, inputs
from battlemind.competitive import Agent, load_models
from battlemind.damage import assumed_hp
from battlemind.environment import ROOT, executable, command, sha256
from battlemind.labels import snapshot_hash
from battlemind.move_belief import load
from battlemind.planning import SEARCH
from battlemind.planning.bridge import ENGINE, WORKER, local_worker, engine_manifest
from battlemind.planning.worlds import POSSIBLE
from battlemind.schema import snapshot_from_dict
from .phase5_collect import OUT, DIRECT, read, authorized, sources
from .phase5_data import FIT_HASH


def scenarios():
    def mon(s,move,hp=None,slot=1,status="healthy",empty=False):
        return dict(species=s,moves=[move],slot=slot,hp=hp or assumed_hp(s),max=assumed_hp(s),rest=False,
                    status=status,sleep=1,empty=[move] if empty else [])
    def case(tag,first,second,move=None,seed=(1,2,3,4)):
        mid = "engine:struggle" if first[0]["empty"] else "move:"+first[0]["moves"][0]
        world = dict(own=first,foe=second,seed=seed,turn=1,reply="move:"+second[0]["moves"][0])
        return [tag,world,move or mid,[mid]+(["switch:2"] if len(first)>1 else [])]
    tauros, chansey = mon("tauros","bodyslam"), mon("chansey","icebeam")
    return [
        case("attack",[tauros],[chansey]),
        case("voluntary",[tauros,mon("gengar","psychic",slot=2)],[chansey],"switch:2"),
        case("status",[mon("alakazam","thunderwave")],[chansey]),
        case("paralyzed",[mon("starmie","surf",status="par")],[tauros]),
        case("recover",[mon("alakazam","recover",130)],[chansey]),
        case("replacement",[tauros],[mon("jynx","psychic",1),mon("chansey","icebeam",slot=2)]),
        case("win",[tauros],[mon("jynx","psychic",1)]),
        case("loss",[mon("jynx","psychic",1)],[tauros]),
        case("wrap",[mon("dragonite","wrap")],[chansey]),
        case("clamp",[mon("cloyster","clamp")],[chansey]),
        case("hyperbeam",[mon("tauros","hyperbeam")],[mon("snorlax","rest")]),
        case("struggle",[mon("tauros","bodyslam",empty=True)],[chansey]),
        case("sleep",[mon("snorlax","bodyslam")],[mon("jynx","lovelykiss")]),
    ]


def check_engine():
    path = ROOT/"diagnostics/phase5_oracle.cjs"
    sets = {p:sorted(set(a)&POSSIBLE) for p,a in load().support.items()}
    cases = scenarios()
    output = command([executable("node"),str(path),str(ENGINE)],ENGINE,json.dumps(dict(sets=sets,cases=cases)))
    res = json.loads(output)
    expected = sum(comb(len(a),4) for a in sets.values())
    if res["tested"] != expected or res["invalid"]:
        raise ValueError(f"Joint moveset validation failure: {len(res['invalid'])}, {res['invalid'][:3]}")
    cases = res["results"]
    if (cases["replacement"]["replacements"] != 1 or cases["loss"]["score"] != 0 or cases["win"]["score"] != 1
            or not any(line.startswith("|-status|") for line in cases["status"]["lines"])
            or not any(line.startswith("|-heal|") for line in cases["recover"]["lines"])
            or not any(line.startswith("|switch|p1") for line in cases["voluntary"]["lines"])
            or not any("Struggle" in line for line in cases["struggle"]["lines"])
            or not all(any("partiallytrapped" in line for line in cases[name]["lines"])
                       for name in ("wrap","clamp"))
            or cases["sleep"]["menu"] != ["fight"]
            or cases["hyperbeam"]["menu"] != ["recharge"]):
        raise ValueError(f"Unreached condition: {cases}")
    return dict(oracle=sha256(path),bridge=sha256(WORKER),engine=engine_manifest(),**res)


def validate_search(models):
    root = OUT/"fit"
    if sha256(root/"hashes.json") != FIT_HASH:
        raise ValueError("Wrong development evidence")
    hashes = read(root/"hashes.json")
    examples = []
    for path in sorted(root.glob("*/decisions.jsonl")):
        if sha256(path) != hashes[path.relative_to(root).as_posix()]:
            raise ValueError("Changed probe snapshots")
        sampled = set()
        for line in path.open("rb"):
            record = orjson.loads(line)
            bucket = record["match"], sum(record["observation"]["turn"] >= n for n in (4,12,24,40,70))
            if record["player"] != "a" or bucket in sampled:
                continue
            sampled.add(bucket)
            obs = snapshot_from_dict(record["observation"])
            examples.append((obs,record["chosen_action"]))
    measurements = {}
    for name in SEARCH:
        elapsed, counts, changed = [],Counter(),None
        for i,(obs,expected) in enumerate(examples):
            start = time.perf_counter()
            a = Agent(name,models).act(obs)
            elapsed.append((time.perf_counter()-start)*1000)
            trace = a.planning
            counts[trace.gate or "supported"] += 1
            counts["transitions"] += trace.nodes
            counts["expansions"] += len(trace.expansion)
            counts["replacements"] += trace.replacements
            if trace.tactical != expected or trace.nodes > 15 or a.chosen_action not in {k.id for k in obs.legal_actions}:
                raise ValueError("Search boundary failure")
            if i % 11 == 0:
                if a != Agent(name,models).act(replace(obs,request_id=obs.request_id+999)):
                    raise ValueError("Non-reproducible search")
                counts["identical_replays"] += 1
            if a.chosen_action != expected:
                counts["changed"] += 1
                if not changed:
                    changed = dict(snapshot=snapshot_hash(asdict(obs)), decision=asdict(a))
        print("Observed",name,dict(counts),flush=True)
        if not counts["supported"] or name == "plan-tree" and not counts["expansions"]:
            raise ValueError("Search route not exercised")
        measurements[name] = dict(totals=counts,decisions=len(elapsed),example=changed,
                                  p50_p95_p99_ms=np.percentile(elapsed,[50,95,99]).tolist())
    return measurements


if __name__ == "__main__":
    key = os.environ["BM_PLAN_JOB"]
    authorized(key)
    if not key.startswith("checks-"):
        raise ValueError("Expected an offline job")
    proof = check_engine()
    print("Detached transitions",len(proof["results"]),"validated sets",proof["tested"],flush=True)
    provenance = inputs(dict(agents=DIRECT+list(SEARCH)))[0]
    with local_worker():
        replay = validate_search(load_models(SEARCH)[0])
    write(OUT/(key+".json"),dict(replay=replay,proof=proof,source=sources(),
          probe=sha256(Path(__file__)),models=provenance))
