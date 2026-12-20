"""Phase 5 game worker. Runs only inside the budget supervisor."""
import asyncio
from collections import Counter
from contextlib import nullcontext
from dataclasses import asdict, replace
from itertools import combinations
import json
import os
from pathlib import Path
import sys
import time

from battlemind.adapter import resolve_action
from battlemind.comparison import (HOME, check_partition, ensure_closed, inputs, inventory,
                                   verify_cell, write)
from battlemind.comparison_stats import metrics, summarize
from battlemind.environment import ROOT, inspect_server, sha256, source_manifest
from battlemind.labels import read_jsonl
from battlemind.planning import SEARCH
from battlemind.qualify import fingerprints, metamon
from battlemind.runner import RunConfig, make_policy, policy_seed, run, scheduled_match
from battlemind.schema import snapshot_from_dict
from .campaign_audit import older, check_dispatch
from .phase5_budget import CAP, OUT, PLAN, SPEC

DIRECT = ["neural-3b","neural-tactical","neural-belief"]


def read(path):
    return json.loads(path.read_bytes())


def authorized(job):
    ledger = read(OUT/"ledger.json")
    if (os.getenv("BM_PLAN_JOB") != job or not (OUT/"supervisor.lock").exists()
            or ledger["jobs"][job]["state"] != "running" or ledger["plan"] != sha256(PLAN)
            or ledger["plan"] != sha256(OUT/PLAN.name)
            or ledger["supervisor"] != sha256(ROOT/"diagnostics/phase5_budget.py")):
        raise ValueError("Use the single-use Phase 5 supervisor")
    return ledger


def packs():
    return {"original":read(ROOT/"configs/milestone2.json")["teams"],
            "qualification":read(ROOT/"configs/competitive.json")["teams"],
            **{f"{part}{i}":[f"configs/teams/phase5/{part}{i}-{n}.txt" for n in range(1,5)]
               for part, size in (("fit",4),("dev",3),("test",3)) for i in range(1,size+1)}}


def team_partition(pack):
    return "test" if pack.startswith("test") else "dev" if pack.startswith("dev") else "fit"


def overlap(records):
    if len(records) != 48 or len({tuple(r["roster"]) for r in records}) != len(records):
        raise ValueError("Repeated or missing roster")
    result = {}
    for a,b in combinations(("fit","dev","test"),2):
        x,y = ([r for r in records if r["partition"] == p] for p in (a,b))
        shared = Counter(len(set(i["sets"]) & set(j["sets"])) for i in x for j in y)
        if max(shared) >= 5:
            raise ValueError("Cross-partition near copy")
        left,right = ({m for r in seq for m in r["roster"]} for seq in (x,y))
        training = {s for i in x for s in i["sets"]}
        result[a+"-"+b] = dict(set_overlap_histogram={str(k):v for k,v in shared.items()},
            shared_set_slots=sum(s in training for j in y for s in j["sets"]),
            total_slots=len(y)*6, new_species=sorted(right-left))
    return result


def qualify():
    files = [(k, ROOT/f) for k,rows in packs().items() for f in rows]
    paths = [p for _,p in files]
    engine = ROOT/".local/pokemon-showdown"
    env = inspect_server(engine,paths,8000)
    records = fingerprints(paths,engine)["teams"]
    for (pack, path), row in zip(files, records, strict=True):
        row.update(pack=pack,partition=team_partition(pack),sha256=sha256(path))
    return dict(environment=env, records=records, overlap=overlap(records), metamon=metamon())


def previous():
    games = []
    for name,digest in SPEC["prior"].items():
        root = HOME/name
        if sha256(root if name.endswith(".json") else root/"hashes.json") != digest:
            raise ValueError("Changed prior evidence")
        if not name.endswith(".json") and name != "4b":
            if sha256(root/"games.json") != read(root/"hashes.json")["games.json"]:
                raise ValueError("Changed prior game index")
            games.extend(read(root/"games.json"))
    if len(games) != 2784:
        raise ValueError("Wrong historical game count")
    check_partition(games, [])
    return games


def schedule(spec):
    base = RunConfig(**read(ROOT/"configs/competitive.json"))
    if (base.format,base.concurrency,base.battles,base.port,base.run_timeout,base.timeout,base.turn_cap,
        base.showdown) != ("gen1ou",1,24,8000,600,60,300,".local/pokemon-showdown"):
        raise ValueError("Changed Phase 5 settings")
    table = packs()
    for cycle in range(spec["cycles"]):
        for i, pack in enumerate(spec["packs"]):
            for j, foe in enumerate(spec["opponents"]):
                is_v5 = foe == "learned-score"
                for agent in spec["agents"][::(-1)**(cycle+i+j)]:
                    cfg = replace(base, teams=tuple(table[pack]), agent_a=agent, agent_b=foe,
                        seed=spec["seed"]+cycle, predictor="models/v4-supervised.json" if is_v5 else None,
                        checkpoint_b="runs/v5-acceptance/selected.json" if is_v5 else None)
                    cfg.validate()
                    yield f"{cycle}-{pack}-{foe}-{agent}", pack, cycle, cfg


def chosen_spec(phase):
    spec = SPEC["phases"][phase]
    if "selected" not in spec["agents"]:
        return spec
    lock = read(OUT/"choice.json")
    if lock != selection() or lock["selected"] not in SEARCH[1:]:
        raise ValueError("Changed selected policy")
    return {**spec, "agents":DIRECT+[lock["selected"]],"primary":[lock["selected"],"neural-tactical"]}


def selection():
    path = OUT/"selection"
    hashes = read(path/"hashes.json")
    if any(hashes[f] != sha256(path/f) for f in ("metrics.json","freeze.json","games.json")):
        raise ValueError("Changed development evidence")
    rows = read(path/"games.json")
    stats = metrics(rows, SPEC["phases"]["selection"], SPEC["bootstrap"])
    if stats != read(path/"metrics.json"):
        raise ValueError("Nonreproducible selection")
    options = {}
    for name in SEARCH[1:]:
        a = stats["agents"][name]
        eligible = a["completed"] >= .99*a["requested"] and a["policy_ms"]["p95"] <= 150
        if eligible:
            options[name] = a["bounds"][0]
    if not options:
        raise ValueError("No search policy cleared the selection safeguards")
    selected = max(options,key=options.get)
    return dict(selected=selected, points_per_slot=options, inventory=sha256(path/"hashes.json"),
                sources=read(path/"freeze.json")["source"])


def sources():
    files = ["diagnostics/phase5_collect.py","diagnostics/phase5_budget.py",
             "diagnostics/competitive_budget.py","diagnostics/campaign_audit.py","docs/PHASE-5-PLAN.md",
             "requirements-events.lock","requirements-value.lock","docs/PHASE-5-SEARCH.md",
             "docs/PHASE-5-LEARNING.md","diagnostics/phase5_probe.py","diagnostics/phase5_oracle.cjs"]
    return {**source_manifest(), **{f:sha256(ROOT/f) for f in files}}


def verify_other(path, config):
    """Replay independent policies from their own chronological requests only."""
    attempts = read_jsonl(path/"decisions.jsonl")
    opponents = {}
    for b in read_jsonl(path/"battles.jsonl"):
        idx = b["match"]
        expected = {s:policy_seed(config.seed,idx,s) for s in "ab"}
        if ((b["team_indices"],b["challenger"]) != scheduled_match(idx,4)
                or expected != b["policy_seeds"] or b.get("cleanup_failed")):
            raise ValueError("Seed, assignment or cleanup mismatch")
        if config.agent_b != "learned-score":
            opponents[idx] = make_policy(config.agent_b,expected["b"])
    count = 0
    for row in attempts:
        if row["player"] != "b":
            continue
        obs = snapshot_from_dict(row["observation"])
        if (resolve_action(row["chosen_action"], obs, row["legal_mapping"]) != row["command"]
                or opponents and opponents[row["match"]].choose(obs) != row["chosen_action"]):
            raise ValueError("Reference action mismatch")
        count += 1
    return count


def validate_prior(phase):
    prior = previous()
    for name, info in SPEC["phases"].items():
        if name == phase:
            break
        if info["games"]:
            path = OUT/name
            if sha256(path/"games.json") != read(path/"hashes.json")["games.json"]:
                raise ValueError("Earlier phase changed")
            group = read(path/"games.json")
            check_partition(group, prior)
            prior.extend(group)
    return prior


def handle(phase, spec):
    if not set(spec["agents"]).intersection(SEARCH):
        return nullcontext()
    from battlemind.planning.bridge import local_worker
    return local_worker()


def qualified_search(ledger, frozen, agents):
    from battlemind.planning.search import FORECAST_HASH
    from battlemind.planning.models import MODEL_DIR
    evidence = OUT/"checks-qualification.json"
    checked = read(evidence)
    if (ledger["jobs"]["checks-qualification"]["state"] != "ok"
            or ledger["jobs"]["learn-train"]["state"] != "ok"
            or sha256(MODEL_DIR/"hashes.json") != FORECAST_HASH
            or inventory(MODEL_DIR) != read(MODEL_DIR/"hashes.json")
            or checked["source"] != frozen
            or checked["models"] != inputs(dict(agents=DIRECT+list(SEARCH)))[0]
            or checked["proof"]["invalid"] or len(checked["proof"]["results"]) != 13
            or not all(checked["replay"][name]["totals"]["supported"] for name in SEARCH)
            or not checked["replay"]["plan-tree"]["totals"]["expansions"]):
        raise ValueError("Unqualified search")
    if any(sha256(ROOT/k) != h for k,h in read(MODEL_DIR/"freeze.json")["source"].items()
           if k not in {"src/battlemind/competitive.py","diagnostics/phase5_collect.py"}):
        raise ValueError("Changed training code")
    return sha256(evidence)


async def collect(phase):
    ledger = authorized(phase+"-collect")
    spec = chosen_spec(phase)
    output = OUT/phase
    output.mkdir(exist_ok=False)
    start = time.monotonic()
    latest = float(os.environ["BM_PLAN_DEADLINE"]) - CAP["report"]
    cells = list(schedule(spec))
    configs = {k:asdict(c) for k,_,_,c in cells}
    if (len(configs) != len(cells) or 24*len(cells) != spec["games"]
            or spec["games"] != ledger["phases"][phase]["reserved"]):
        raise ValueError("Schedule and reservation differ")
    ensure_closed(8000)
    proof = qualify()
    frozen = sources()
    source = source_manifest()
    if phase != "fit":
        original = read(OUT/"fit/freeze.json")
        if proof != original["proof"]:
            raise ValueError("Changed team, runtime or engine evidence")
        for key,h in original["source"].items():
            if (key.endswith("/references.py") or key in ("src/battlemind/heuristic.py",
                   "src/battlemind/tactics.py","src/battlemind/guided.py")) and frozen[key] != h:
                raise ValueError("Changed reference scoring")
    extra = {}
    if set(spec["agents"]).intersection(SEARCH):
        extra["qualification"] = qualified_search(ledger, frozen, spec["agents"])
    if phase in ("transfer","final"):
        if frozen != read(OUT/"choice.json")["sources"]:
            raise ValueError("Changed live code since selection")
        extra["selection"] = sha256(OUT/"choice.json")
    prior = validate_prior(phase)
    runs, engines = older()
    games, requested = [], 0
    try:
        with handle(phase,spec):
            pinned, vocab = inputs(dict(agents=list(set(DIRECT+spec["agents"]))))
            write(output/"freeze.json",dict(phase=phase, budget=SPEC, spec=spec, inputs=pinned, proof=proof,
                  source=frozen, configs=configs, prior_games=len(prior), **extra))
            with (output/"requests.jsonl").open("x",encoding="utf8") as calls:
                for name, pack, cycle, config in cells:
                    if time.monotonic()+150 > latest:
                        raise TimeoutError("Insufficient time to start a cell")
                    path = output/name
                    offset = requested

                    def request(index: int):
                        nonlocal requested
                        if (requested >= spec["games"] or requested != offset+index or
                                time.monotonic()+config.timeout+15 > latest):
                            raise RuntimeError("Game or deadline allocation")
                        calls.write(json.dumps(dict(cell=name,match=index,elapsed=time.monotonic()-start))+"\n")
                        calls.flush()
                        requested += 1

                    try:
                        await run(config,path,start_server=True,on_request=request)
                    finally:
                        ensure_closed(config.port)
                    group, report = verify_cell(path,config,source,vocab,pack,cycle)
                    report["reference_decisions"] = verify_other(path,config)
                    if (config.agent_b == "learned-score" and
                            report["reference_decisions"] != report["audit"]["prediction_decisions"]):
                        raise ValueError("Missing V5 decision")
                    if requested != offset+len(group) or any(g["key"].split(":")[0] in runs or
                            g["engine"] in engines for g in group):
                        raise ValueError("Old or missing game")
                    games.extend(group)
                    check_partition(games,prior)
                    write(output/f"{name}.json",report)
                    print("Audited",name,len(games),flush=True)
            if sources() != frozen or inputs(dict(agents=list(set(DIRECT+spec["agents"]))))[0] != pinned:
                raise ValueError("Freeze mismatch")
        check_dispatch(configs,read_jsonl(output/"requests.jsonl"))
        write(output/"games.json",games)
        result = (metrics(games,spec,SPEC["bootstrap"]) if "primary" in spec else
                  dict(agents={spec["agents"][0]:summarize(games)},
                       excluded_terminals=sum(g["result"] == "clause_mismatch" for g in games)))
        write(output/"metrics.json",result)
        write(output/"closure.json",dict(status="audited",requested=requested,cleanup=True,
              disjoint_with=len(prior),elapsed_before_hashes=time.monotonic()-start))
    except BaseException as error:
        write(output/"failure.json",dict(error=repr(error),requested=requested,audited=len(games)))
        raise
    finally:
        hashes = inventory(output)
        write(output/"hashes.json",hashes)
        if inventory(output) != hashes:
            raise ValueError("Artifact mismatch")
    if phase == "selection":
        write(OUT/"choice.json",selection())
    print("Verified",len(hashes),"artifacts in",time.monotonic()-start,"seconds")


if __name__ == "__main__":
    asyncio.run(collect(sys.argv[1]))
