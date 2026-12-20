"""Budgeted development and reserved-roster collection with independent policy replay."""
import asyncio
from collections import Counter
from contextlib import nullcontext
from dataclasses import asdict, replace
import json
import os
import sys
import time

from battlemind.comparison import check_partition, ensure_closed, inputs, inventory, verify_cell, write
from battlemind.comparison_stats import metrics, summarize
from battlemind.environment import ROOT, inspect_server, sha256, source_manifest
from battlemind.labels import read_jsonl
from battlemind.qualify import fingerprints
from battlemind.runner import RunConfig, run
from .campaign_audit import check_dispatch, older
from .phase5_collect import OUT as ARCHIVE, packs as old_packs, previous, verify_other
from .phase6_budget import CAP, OUT, SPEC, authorized, read

DIRECT = ["neural-3b","neural-tactical","neural-belief","plan-tree"]


def packs():
    return {**old_packs(),**{f"reserve{i}":[f"configs/teams/phase6/reserve{i}-{j}.txt" for j in range(1,5)]
                            for i in range(1,4)}}


def qualify():
    files = [(k,ROOT/f) for k,rows in packs().items() for f in rows]
    paths = [p for _,p in files]
    engine = ROOT/".local/pokemon-showdown"
    env = inspect_server(engine,paths,8000)
    records = fingerprints(paths,engine)["teams"]
    for (pack,path),row in zip(files,records,strict=True):
        row.update(pack=pack,sha256=sha256(path))
    if len(records)!=60 or len({tuple(r["roster"]) for r in records})!=60:
        raise ValueError("Missing or repeated roster")
    overlap = {}
    for key in ("roster","sets"):
        shared = Counter(len(set(i[key]) & set(j[key])) for i in records[:48] for j in records[48:])
        if max(shared) >= 5:
            raise ValueError("Cross-partition near copy")
        overlap[key] = {str(k):v for k,v in shared.items()}
    return dict(environment=env, records=records, overlap=overlap)


def prior_games():
    games = previous()
    for phase,h in SPEC["prior"].items():
        if sha256(ARCHIVE/phase if phase=="ledger.json" else ARCHIVE/phase/"hashes.json") != h:
            raise ValueError("Changed Phase 5 evidence")
        if phase not in ("ledger.json","learn"):
            root = ARCHIVE/phase
            if sha256(root/"games.json") != read(root/"hashes.json")["games.json"]:
                raise ValueError("Changed Phase 5 index")
            games.extend(read(root/"games.json"))
    if len(games)!=6384:
        raise ValueError("Missing historical games")
    check_partition(games,[])
    return games


def schedule(spec):
    base = RunConfig(**read(ROOT/"configs/competitive.json"))
    if (base.format,base.concurrency,base.battles,base.port,base.run_timeout,base.timeout,base.turn_cap,
        base.showdown) != ("gen1ou",1,24,8000,600,60,300,".local/pokemon-showdown"):
        raise ValueError("Changed comparison settings")
    table = packs()
    for cycle in range(spec["cycles"]):
        for i,pack in enumerate(spec["packs"]):
            for j,foe in enumerate(spec["opponents"]):
                v5 = foe == "learned-score"
                for agent in spec["agents"][::(-1)**(cycle+i+j)]:
                    cfg = replace(base,teams=tuple(table[pack]),agent_a=agent,agent_b=foe,
                        seed=spec["seed"]+cycle,predictor="models/v4-supervised.json" if v5 else None,
                        checkpoint_b="runs/v5-acceptance/selected.json" if v5 else None)
                    cfg.validate()
                    yield f"{cycle}-{pack}-{foe}-{agent}",pack,cycle,cfg


def sources(phase):
    files = ["docs/PHASE-6-PLAN.md","requirements-events.lock","requirements-value.lock",
             "diagnostics/competitive_budget.py","diagnostics/phase5_collect.py",
             "diagnostics/phase6_collect.py","diagnostics/phase6_budget.py","diagnostics/campaign_audit.py"]
    if phase == "final":
        files += ["diagnostics/phase6_"+f+".py" for f in ("data","fit","verify")]
        files += ["diagnostics/phase5_data.py","docs/PHASE-6-METHOD.md"]
    return {**source_manifest(),**{f:sha256(ROOT/f) for f in files}}


def preflight(phase):
    ensure_closed(8000)
    proof = qualify()
    frozen = sources(phase)
    spec = SPEC["phases"][phase]
    prior = prior_games()
    names = list(dict.fromkeys(DIRECT+spec["agents"]))
    pinned,vocab = inputs(dict(agents=names))
    original = ARCHIVE/"final"
    if sha256(original/"freeze.json")!=read(original/"hashes.json")["freeze.json"]:
        raise ValueError("Phase 5 freeze changed")
    for key,h in read(original/"freeze.json")["source"].items():
        if key in ("src/battlemind/competitive.py","src/battlemind/runner.py"):
            continue
        if key.startswith(("src/","scripts/","configs/")) and frozen.get(key) != h:
            raise ValueError(f"Changed Phase 5 implementation or input: {key}")
    if phase=="final":
        qualified = read(OUT/"checks/qualified.json")
        data = OUT/"development"
        new = read(data/"games.json")
        if (qualified["sources"] != frozen or qualified["models"] != pinned
                or qualified["proof"] != proof or not qualified["ok"]
                or qualified["development"] != sha256(data/"hashes.json")
                or qualified["training"] != sha256(OUT/"learn/hashes.json")
                or inventory(data)!=read(data/"hashes.json")
                or inventory(OUT/"learn")!=read(OUT/"learn/hashes.json")):
            raise ValueError("Changed qualification or inputs")
        check_partition(new,prior)
        prior.extend(new)
    return dict(phase=phase,budget=SPEC,spec=spec,inputs=pinned,proof=proof,source=frozen,
                prior_games=len(prior)),vocab,prior,names


async def collect(phase):
    ledger = authorized(phase+"-collect")
    spec = SPEC["phases"][phase]
    output = OUT/phase
    output.mkdir(exist_ok=False)
    start = time.monotonic()
    latest = float(os.environ["BM_PLAN_DEADLINE"])-CAP["report"]
    requested,games = 0,[]
    try:
        cells = list(schedule(spec))
        configs = {k:asdict(c) for k,_,_,c in cells}
        if (len(configs)!=len(cells) or 24*len(cells)!=spec["games"]
                or spec["games"]!=ledger["phases"][phase]["reserved"]):
            raise ValueError("Schedule and reservation differ")
        frozen,vocab,prior,names = preflight(phase)
        source = source_manifest()
        runs,engines = older()
        from battlemind.planning.bridge import local_worker
        write(output/"freeze.json",dict(**frozen,configs=configs))
        with (local_worker() if phase=="final" else nullcontext()), (output/"requests.jsonl").open(
                "x",encoding="utf8") as calls:
            for name,pack,cycle,config in cells:
                if time.monotonic()+150 > latest:
                    raise TimeoutError("Insufficient time to start a cell")
                path = output/name
                offset = requested

                def request(index: int):
                    nonlocal requested
                    if (requested>=spec["games"] or requested!=offset+index or
                            time.monotonic()+config.timeout+15>latest):
                        raise RuntimeError("Game or deadline allocation")
                    calls.write(json.dumps(dict(cell=name,match=index,elapsed=time.monotonic()-start))+"\n")
                    calls.flush()
                    requested += 1

                try:
                    await run(config,path,start_server=True,on_request=request)
                finally:
                    ensure_closed(config.port)
                group,report = verify_cell(path,config,source,vocab,pack,cycle)
                report["reference_decisions"] = verify_other(path,config)
                if (config.agent_b=="learned-score" and
                        report["reference_decisions"]!=report["audit"]["prediction_decisions"]):
                    raise ValueError("Missing V5 decision")
                if requested!=offset+len(group) or any(g["key"].split(":")[0] in runs or
                        g["engine"] in engines for g in group):
                    raise ValueError("Old or missing game")
                games.extend(group)
                check_partition(games,prior)
                write(output/f"{name}.json",report)
                print("Audited",name,len(games))
        if sources(phase)!=frozen["source"] or inputs(dict(agents=names))[0]!=frozen["inputs"]:
            raise ValueError("Freeze mismatch")
        check_dispatch(configs,read_jsonl(output/"requests.jsonl"))
        ensure_closed(8000)
        write(output/"games.json",games)
        result = (metrics(games,spec,SPEC["bootstrap"]) if "primary" in spec else
                  dict(agents={spec["agents"][0]:summarize(games)},
                       excluded_terminals=sum(g["result"]=="clause_mismatch" for g in games)))
        write(output/"metrics.json",result)
        write(output/"closure.json",dict(status="audited",requested=requested,cleanup=True,
              disjoint_with=len(prior),elapsed_before_hashes=time.monotonic()-start))
    except BaseException as error:
        write(output/"failure.json",dict(error=repr(error),requested=requested,audited=len(games)))
        raise
    finally:
        hashes = inventory(output)
        write(output/"hashes.json",hashes)
        if inventory(output)!=hashes:
            raise ValueError("Artifact mismatch")
    print("Verified",len(hashes),"artifacts in",time.monotonic()-start,"seconds")


if __name__ == "__main__":
    asyncio.run(collect(sys.argv[1]))
