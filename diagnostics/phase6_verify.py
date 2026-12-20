"""Zero-game qualification and reconstruction of the sealed training membership."""
from collections import Counter,defaultdict
from dataclasses import asdict,replace
import time

import numpy as np
import orjson
import torch

from battlemind.adapter import resolve_action
from battlemind.comparison import inputs,inventory,write
from battlemind.comparison_stats import SCORE
from battlemind.competitive import Agent,load_models
from battlemind.environment import sha256
from battlemind.planning.adaptive import INVENTORY,decide
from battlemind.planning.bridge import local_worker
from battlemind.planning.display import frame,validate_frame
from battlemind.planning.panel import EXTENDED,RESERVED
from battlemind.runner import make_policy
from battlemind.schema import snapshot_from_dict
from .phase5_probe import check_engine
from .phase6_budget import OUT,SPEC,authorized,read
from .phase6_collect import ARCHIVE,prior_games,qualify,schedule,sources
from .phase6_data import partition
from .phase6_fit import sources as learning_sources


def membership():
    path = OUT/"learn"
    frozen = read(path/"freeze.json")
    development = OUT/"development"
    prior_games()
    if (sha256(path/"hashes.json")!=INVENTORY or inventory(path)!=read(path/"hashes.json")
            or frozen["source"]!=learning_sources() or frozen["settings"]!=SPEC["learning"]
            or frozen["partitions"]!=sha256(path/"partitions.json")
            or inventory(development)!=read(development/"hashes.json")):
        raise ValueError("Learning or development freeze changed")
    expected = {}
    for phase in [*SPEC["learning"]["archive"],"development"]:
        folder = development if phase=="development" else ARCHIVE/phase
        if (sha256(folder/"hashes.json")!=frozen["inputs"][phase]["inventory"]
                or sha256(folder/"games.json")!=read(folder/"hashes.json")["games.json"]):
            raise ValueError("Changed dataset inventory")
        for g in read(folder/"games.json"):
            if g["key"] in expected:
                raise ValueError("Repeated partition member")
            expected[g["key"]] = partition(phase,g["key"]) if g["result"] in SCORE else "excluded"
    forbidden = {g["key"] for part in ("final","transfer") for g in read(ARCHIVE/part/"games.json")}
    if (expected!=read(path/"partitions.json") or Counter(expected.values())!=frozen["games"]
            or len(expected)!=1200 or forbidden.intersection(expected)):
        raise ValueError("Broken membership")
    return Counter(expected.values())


def sample():
    for file in sorted((OUT/"development").glob("*/decisions.jsonl")):
        with file.open("rb") as f:
            rows = [r for r in map(orjson.loads,f) if r["player"]=="a" and r["match"]<4]
        for i in np.linspace(0,len(rows)-1,min(len(rows),64),dtype=int):
            yield rows[i]


@torch.inference_mode()
def probe(models):
    counts,cost,changed = defaultdict(Counter),defaultdict(list),Counter()
    profiles = Counter()
    refs = [make_policy(name,61) for name in RESERVED]
    with local_worker() as pipe:
        for index,row in enumerate(sample()):
            obs = snapshot_from_dict(row["observation"])
            base = Agent("neural-tactical",models).act(obs)
            if asdict(base)!=row["policy_evaluation"]:
                raise ValueError("Changed tactical anchor")
            for rival in refs:
                if rival.choose(obs) not in row["legal_mapping"]:
                    raise ValueError("Invalid reserved strategy")
            decisions = {}
            for name in ("plan-tree",*EXTENDED,"no-risk","fixed","base-mixture"):
                start = time.perf_counter_ns()
                if name.startswith("plan-"):
                    action = Agent(name,models).act(obs)
                    cost[name].append((time.perf_counter_ns()-start)/1e6)
                else:
                    action = decide(obs,base,"plan-adaptive",models,ablation=name)
                trace = action.planning
                counts[name].update(requests=1,nodes=trace.nodes,expansions=len(trace.expansion),
                    changed_vs_tactical=int(action.chosen_action!=base.chosen_action),searched=int(not trace.gate))
                resolve_action(action.chosen_action,obs,row["legal_mapping"])
                if (trace.nodes>15 or trace.tactical!=base.chosen_action
                        or list(action.probabilities)!=[a.id for a in obs.legal_actions]
                        or trace.gate and action.chosen_action!=base.chosen_action):
                    raise ValueError("Invalid gated choice or search")
                if name=="plan-adaptive":
                    profiles[action.budget] += 1
                    validate_frame(frame(dict(row,policy_evaluation=asdict(action),chosen_action=action.chosen_action)))
                if index%13==0 and name.startswith("plan-"):
                    repeat = Agent(name,models).act(replace(obs,request_id=obs.request_id+10000))
                    if repeat!=action:
                        raise ValueError("Request identifier leakage or nondeterministic inference")
                    counts[name]["renamed_checks"] += 1
                decisions[name] = action
            if decisions["plan-adaptive"].unpenalized!=decisions["no-risk"].chosen_action:
                raise ValueError("Downside ablation mismatch")
            for k,d in decisions.items():
                if k!="plan-adaptive":
                    changed[k] += int(d.chosen_action!=decisions["plan-adaptive"].chosen_action)
    if (pipe.process.poll()!=0 or not all(e["searched"] and e["nodes"] for e in counts.values())
            or not counts["plan-tree"]["expansions"]):
        raise ValueError("No observed search coverage or failed pipe cleanup")
    return dict(coverage=counts,budgets=profiles,changes_vs_adaptive=changed,
                ms={k:np.percentile(v,[50,95,99]).tolist() for k,v in cost.items()},
                decisions_per_second={k:1000*len(v)/sum(v) for k,v in cost.items()})


def verify():
    authorized("checks-qualification")
    output = OUT/"checks"
    output.mkdir(exist_ok=False)
    spec = SPEC["phases"]["final"]
    source = sources("final")
    members = membership()
    proof = qualify()
    if proof!=read(OUT/"development/freeze.json")["proof"]:
        raise ValueError("Changed teams, formats or engine")
    if 24*len(list(schedule(spec)))!=spec["games"]:
        raise ValueError("Invalid final schedule")
    pinned,_ = inputs(spec)
    models,_ = load_models(spec["agents"])
    print("Membership",members,"panel",proof["overlap"])
    oracle = check_engine()
    print("Movesets",oracle["tested"],"probes",len(oracle["results"]))
    comparison = probe(models)
    if source!=sources("final") or pinned!=inputs(spec)[0]:
        raise ValueError("Changed qualification source")
    write(output/"qualified.json",dict(ok=True,models=pinned,sources=source,proof=proof,oracle=oracle,
          comparison=comparison,development=sha256(OUT/"development/hashes.json"),training=INVENTORY,
          membership=members))
    print(comparison)


if __name__=="__main__":
    verify()
