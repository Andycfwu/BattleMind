"""Supervised single-use live phases. See docs/PHASE-8F-9C-PLAN.md."""
import asyncio
from collections import Counter
from dataclasses import asdict
import json
import os
import sys
from time import monotonic

import numpy as np
import torch

from battlemind import runner
from battlemind.comparison import ensure_closed, check_partition, inventory, source_manifest
from battlemind.labels import read_jsonl
from ..campaign_audit import older, check_dispatch
from ..competitive_budget import ROOT, digest, write
from ..endgame_data import PANELS
from ..live_parity import inputs
from ..phase7_data import prior_index, preflight
from .analysis import final, learning, pilot, results, train
from .budget import check_worker, code, guard, LIMITS, OUT, read
from .evidence import audit
from .feasibility import INPUTS
from .model import restore
from .panel import ARMS, qualify, schedule
from .player import registered


def archives(phase):
    """Only prior identity indexes enter disjointness checks. Never use results for fitting."""
    pool = prior_index()
    for name,h in {**{k:v[1] for k,v in PANELS.items()},**INPUTS}.items():
        p = ROOT/"runs"/name/"panel"
        if digest(p/"hashes.json")!=h or digest(p/"games.json")!=read(p/"hashes.json")["games.json"]:
            raise ValueError("Prior identity index changed")
        records = read(p/"games.json")
        check_partition(records,pool)
        pool.extend(records)
    if len(pool)!=11544:
        raise ValueError("Incomplete prior panel")
    for other in ("9a","9b","9c"):
        if other==phase:
            break
        root = OUT/other
        inventory_file = root/"panel/hashes.json"
        if (digest(inventory_file)!=read(root/"report.json")["inventory"]
                or digest(root/"panel/games.json")!=read(inventory_file)["games.json"]):
            raise ValueError("Previous phase changed")
        records = read(root/"panel/games.json")
        check_partition(records,pool)
        pool.extend(records)
    return pool


def allow(cfg, used, limit, deadline, stream, cell, start, initial):
    def request(index):
        nonlocal used
        guard(used,limit,deadline,cfg.timeout+15)
        if index not in range(24) or index+initial!=used:
            raise ValueError("Duplicate or skipped dispatch")
        stream.write(json.dumps(dict(match=index,cell=cell,elapsed=monotonic()-start))+"\n")
        stream.flush()
        used += 1
    return request


def snapshot_model(path, rows):
    """Provenance covers training and threshold selection. Never pass test outcomes to fit."""
    manifest = path/"development.json"
    write(manifest,rows)
    source = dict(development=digest(manifest), freeze=digest(path/"freeze.json"),
                  entry=digest(path.parent/"entry.json"))
    learn = train(rows,path/"ridge.json",source)
    write(path/"selected.json",learn)
    return learn


def checked_rule(path,learn):
    if (digest(path/"development.json")!=learn["provenance"]["development"]
            or digest(path/"freeze.json")!=learn["provenance"]["freeze"]
            or digest(path.parent/"entry.json")!=learn["provenance"]["entry"]
            or json.loads(json.dumps(learn))!=read(path/"selected.json")):
        raise ValueError("Changed training provenance")
    return restore(path/"ridge.json",learn["checkpoint"],learn["provenance"])


def summarize(rows, seconds, latency):
    by = {}
    for key in ("split","arm","pack","foe","side"):
        by[key] = {v:results([r for r in rows if r[key]==v]) for v in sorted({r[key] for r in rows})}
    return dict(by=by,cell_seconds=seconds,latency_ms=latency,decisions=sum(r["decisions"] for r in rows),
                unknown=sum(r["unknown"] for r in rows),exclusions=dict(Counter(
                    r["exclusion"] for r in rows if r["exclusion"])), scored=results(rows))


def protected(entry, path, source):
    if (read(OUT/"ledger.json")!=entry or read(path/"entry.json")!=entry
            or code()!=entry["phases"][path.name]["source"] or source!=source_manifest()):
        raise ValueError("Changed science or settings")


async def run(phase):
    end = check_worker(phase)
    limit,seconds,reserve = LIMITS[phase]
    deadline = end-reserve
    start = float(os.environ["BM_TRIAL_START"])
    path = OUT/phase
    panel = path/"panel"
    panel.mkdir()
    entry = read(path/"entry.json")
    torch.use_deterministic_algorithms(True)
    torch.set_num_threads(1)
    ensure_closed(8000)
    inputs()
    controls, vocab = preflight()
    source = source_manifest()
    prior = archives(phase)
    runs, engines = older()
    checked = qualify()
    cells = schedule(phase)
    configs = {c.name:asdict(c.config) for c in cells}
    for cell in cells:
        with registered(cell.config,(None,"pending") if cell.config.agent_a==ARMS[0] else None):
            cell.config.validate()
    learn = None
    if phase=="9c":
        learn = read(OUT/"9b/report.json")["fit"]
        checked_rule(OUT/"9b/panel",learn)
    write(panel/"freeze.json",dict(phase=phase,schedule=[asdict(c) for c in cells],source=source,
                                  controls=controls,qualified=checked,prior=len(prior),
                                  contract="legacy-terminal-v1",model=learn))
    freeze = digest(panel/"freeze.json")
    print("Preflight",round(monotonic()-start,2),"seconds",len(prior),"prior identities")
    times,rows,hashes = [],[],{}
    warnings = 0
    with (panel/"requests.jsonl").open("x",encoding="ascii") as log:
        for cell in cells:
            cfg = cell.config
            if digest(panel/"freeze.json")!=freeze:
                raise ValueError("Changed schedule")
            protected(entry,path,source)
            if phase=="9b" and cell.split=="test" and learn is None:
                if any(digest(panel/k)!=h for k,h in hashes.items() if "/" not in k):
                    raise ValueError("Altered fit/selection proof")
                learn = snapshot_model(panel,rows)
                checked_rule(panel,learn)
                print("Selection sealed before test",learn["checkpoint"])
            frozen = None
            if cfg.agent_a==ARMS[0]:
                frozen = (checked_rule(OUT/"9b/panel",learn),learn["checkpoint"])
            guard(len(rows),limit,deadline,150)
            folder = panel/cell.name
            print("Start",cell.name,cell.split,cell.pack,cfg.agent_b,cfg.agent_a)
            begin = monotonic()
            with registered(cfg,frozen):
                dispatch = allow(cfg,len(rows),limit,deadline,log,cell.name,start,len(rows))
                try:
                    await runner.run(cfg,folder,start_server=True,on_request=dispatch)
                finally:
                    ensure_closed(8000)
                collected = monotonic()
                calls = read_jsonl(panel/"requests.jsonl")
                check_dispatch(dict(list(configs.items())[:len(rows)//24+1]),calls)
                group,proof = audit(folder,cell,source,vocab)
            if any(g["key"].split(":")[0] in runs or g["engine"] in engines for g in group):
                raise ValueError("Historical engine or run collision")
            check_partition(group,prior+rows)
            rows.extend(group)
            warnings += proof["summary"]["known_gen1_annotation_warnings"]
            proof["seconds"] = dict(run_and_close=collected-begin, audit=monotonic()-collected)
            receipt = cell.name+".json"
            write(panel/receipt,proof)
            hashes[receipt] = digest(panel/receipt)
            hashes.update({cell.name+"/"+k:v for k,v in inventory(folder).items()})
            times.append(monotonic()-begin)
            print("Audited",len(rows),"games",round(times[-1],2),"s. Remaining",round(deadline-monotonic()))
    if monotonic()>=deadline or len(rows)!=limit:
        raise TimeoutError("Incomplete panel")
    check_dispatch(configs,read_jsonl(panel/"requests.jsonl"))
    check_partition(rows,prior)
    ensure_closed(8000)
    write(panel/"games.json",rows)
    latency = {a:np.percentile([t/1e6 for r in rows if r["arm"]==a for t in r["ns"]],
                               [50,95,99]).tolist() for a in sorted({r["arm"] for r in rows})}
    if phase=="9a":
        result = pilot(rows,sum(times),next(iter(latency.values()))[1])
    elif phase=="9b":
        result = learning(rows,checked_rule(panel,learn))
    else:
        checked_rule(OUT/"9b/panel",learn)
        result = final(rows)
    protected(entry,path,source)
    if preflight()[0]!=controls or qualify()!=checked or archives(phase)!=prior:
        raise ValueError("Changed inputs")
    files = inventory(panel)
    if not hashes.items()<=files.items() or files["freeze.json"]!=freeze:
        raise ValueError("Changed raw evidence")
    write(panel/"hashes.json",files)
    summary = summarize(rows,times,latency)
    write(path/"report.json",dict(**result,phase=phase,elapsed_before_close=monotonic()-start,
                                   fit=learn,summary=summary,warnings=warnings,prior=len(prior),
                                   inventory=digest(panel/"hashes.json")))
    print("Gate",result.get("gates"),result["passed"])
    if monotonic()>=end:
        raise TimeoutError("Report reserve consumed")


if __name__=="__main__":
    asyncio.run(run(sys.argv[1]))
