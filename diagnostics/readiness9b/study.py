"""Read-only preparation by default. The run subcommand is a new single-use allocation."""
import argparse
import asyncio
from contextlib import closing
from dataclasses import asdict
from datetime import datetime, timezone
import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys
from time import monotonic
from unittest.mock import patch

import psutil

from ..competitive_budget import ROOT, digest, reconcile, stop, write
from ..counterplay import budget
from ..reports import strategy as history
from ..strategy import live as previous
from . import probe
from .server import PORT, Room, ensure_closed, validate

OUT = ROOT/"runs/strategy-9b1-1"
PLAN = ROOT/"docs/PHASE-9B1-EXPERIMENT.md"
PREFIX = previous.OUT/"9b/panel"
QUALIFIED = "61afb1e131ffe2e4eb40ef49346d4e334a94ee46d27b23ee5c615777f11b0232"
PUBLIC = "bcadba71857e97a92695f68bf61dca374cdb1ea8d99806fd260f4cbd05d9c67f"
GAMES, SECONDS, REPORT = budget.LIMITS["9b"]
BLOCKS = GAMES//24
read = budget.read


def code():
    extra = [PLAN, history.PUBLIC, Path(history.__file__), previous.OUT/"ledger.json",
             probe.HOME/"ledger.json", *Path(__file__).parent.glob("*.py")]
    return {**previous.code(), **{p.relative_to(ROOT).as_posix():digest(p) for p in extra}}


def ready():
    previous.ready()
    if (digest(probe.HOME/"ledger.json")!=QUALIFIED or digest(history.PUBLIC)!=PUBLIC
            or digest(previous.OUT/"ledger.json")!=history.LEDGER
            or budget.LIMITS["9b"]!=(6144,12600,300) or budget.SHUTDOWN!=30):
        raise ValueError("Changed evidence or limits")
    probe.verify()
    history.interrupted(read(history.PUBLIC))
    if previous.code()!=read(previous.OUT/"ledger.json")["phases"]["9b"]["source"]:
        raise ValueError("Changed historical strategy source")


def schedule(phase):
    from ..counterplay.panel import schedule as original
    if phase!="9b" or digest(PREFIX/"freeze.json")!=read(history.PUBLIC)["hashes"]["freeze"]:
        raise ValueError("Expected original 9B freeze")
    cells = original(phase)
    if json.loads(json.dumps([asdict(c) for c in cells]))!=read(PREFIX/"freeze.json")["schedule"]:
        raise ValueError("Changed 9B schedule")
    return cells


def identities():
    """Only two identity fields leave the closed panel. Never reuse its outcomes."""
    from battlemind.comparison import inventory
    from battlemind.labels import read_jsonl
    manifest = inventory(PREFIX)
    if hashlib.sha256(json.dumps(manifest,sort_keys=True).encode()).hexdigest()!=read(history.PUBLIC)["hashes"]["post_stop_panel"]:
        raise ValueError("Changed 9B prefix")
    rows = []
    for i in range(32):
        name = f"cell{i:03d}"
        identity = manifest[name+"/run.json"]
        for b in read_jsonl(PREFIX/name/"battles.jsonl"):
            rows.append(dict(key=f"{identity}:{b['match']}",engine=b["engine_record"]["sha256"]))
    return rows


def prior_games(archives):
    from battlemind.comparison import check_partition
    prior = previous.prior_games(archives)
    prefix = identities()
    if len(prefix)!=768 or any(not r["engine"] for r in prefix):
        raise ValueError("Incomplete 9B index")
    check_partition(prefix,prior)
    return prior+prefix


def prepare():
    """Validate the exact future inputs. Never create a study ledger or load the worker."""
    from ..counterplay import collect
    if OUT.exists():
        raise FileExistsError(OUT)
    ready()
    previous.verify()
    ensure_closed(PORT)
    budget.storage(GAMES)
    collect.inputs()
    controls,_ = collect.preflight()
    cells = schedule("9b")
    for c in cells:
        with collect.registered(c.config):
            c.config.validate()
    frozen = read(PREFIX/"freeze.json")
    if (collect.source_manifest()!=frozen["source"]
            or json.loads(json.dumps(controls))!=frozen["controls"]
            or json.loads(json.dumps(collect.qualify()))!=frozen["qualified"]):
        raise ValueError("Changed experiment inputs")
    print(json.dumps(dict(plan=digest(PLAN),sources=len(code()),prior=len(prior_games(collect.archives)),
                          cells=len(cells),reserved=0,requested=0,fit=False)))


def check_worker(phase):
    if phase!="9b":
        raise ValueError("Only 9B is supported")
    with patch.multiple(budget, OUT=OUT, PLAN=PLAN, code=code):
        return budget.check_worker(phase)


async def checked_run(run, cfg, folder, **kwargs):
    """Scope both startup hooks to a single sequential cell."""
    from battlemind import runner
    from battlemind.labels import read_jsonl
    room = Room((ROOT/cfg.showdown).resolve(),cfg.port,folder/"server.log")
    dispatch = kwargs["on_request"]

    def require_ready(index):
        if room.process is None or not room.confirmed or room.process.poll() is not None:
            raise RuntimeError("Dispatch before both handshakes")
        dispatch(index)

    def create(engine,port,log):
        if (engine.resolve(),port,log.resolve())!=(room.showdown,PORT,room.log_path.resolve()):
            raise ValueError("Wrong server settings")
        return room

    kwargs["on_request"] = require_ready
    with patch.multiple(runner, LocalServer=create, healthcheck=room.confirm):
        summary = await run(cfg,folder,**kwargs)
    # runner.run turns startup exceptions into events and not_started rows.
    # Surface the reason before the collector checks the dispatch count.
    for event in read_jsonl(folder/"events.jsonl"):
        if event["kind"]=="run_error":
            raise RuntimeError(f"{folder.name} run error: {event['message']}")
    validate(read(folder/"startup.json"))
    return summary


async def worker():
    from battlemind import runner
    from ..counterplay import collect, player
    from ..throughput.fast import closed_journal, inference
    from ..sim_speed import session

    check_worker("9b")
    write(OUT/"9b/started.json",dict(pid=os.getpid()))
    ready()
    previous.verify()
    live,review = session.Session(),session.Session()
    archived,run,audit = collect.archives,runner.run,collect.audit

    def archive(phase):
        if phase!="9b":
            raise ValueError("Wrong partition")
        return prior_games(archived)

    async def play(cfg,folder,**kwargs):
        if live.blocks!=review.blocks:
            raise RuntimeError("Missing independent audit")
        with live.block(last=live.blocks==BLOCKS-1), inference():
            return await checked_run(run,cfg,folder,**kwargs)

    def replay(folder,*args):
        if live.blocks!=review.blocks+1:
            raise RuntimeError("Unexpected audit")
        with review.block(last=review.blocks==BLOCKS-1), closed_journal(folder), patch.object(player,"replay_choices",session.replay):
            return audit(folder,*args)

    with patch.multiple(collect, OUT=OUT,code=code,archives=archive,audit=replay,
                        check_worker=check_worker,schedule=schedule), patch.object(runner,"run",play):
        with closing(live),closing(review):
            await collect.run("9b")
    if live.blocks!=BLOCKS or review.blocks!=BLOCKS or live.pipe is review.pipe:
        raise ValueError("Incomplete simulation streams")
    write(OUT/"9b/workers.json", {name:dict(blocks=s.blocks,exit=s.pipe.process.poll(),messages=s.pipe.counter)
          for name,s in (("play",live),("audit",review))})
    previous.verify()
    ready()


def supervise():
    start = monotonic()
    if OUT.exists():
        raise FileExistsError(OUT)
    ready()
    OUT.mkdir(exist_ok=False)
    path = OUT/"9b"
    path.mkdir()
    (OUT/PLAN.name).write_bytes(PLAN.read_bytes())
    row = dict(state="running",reserved=GAMES,requested=0,never_started=GAMES,limit=SECONDS,
               reserve_report=REPORT,reserve_shutdown=30,source=code(),utc=datetime.now(timezone.utc).isoformat())
    entry = dict(version="strategy-9b1-v1",state="running",phases={"9b":row},specification=digest(PLAN),
                 max_games=GAMES,max_seconds=SECONDS)
    budget.save(entry,OUT)
    write(path/"entry.json",entry)
    proc, cpu, peak, state = None, {}, 0, "failed"
    try:
        budget.storage(GAMES)
        with (path/"worker.log").open("x",encoding="utf8") as log:
            env = dict(os.environ,BM_TRIAL_PARENT=str(os.getpid()),BM_TRIAL_START=str(start))
            proc = subprocess.Popen([sys.executable,"-B","-u","-m","diagnostics.readiness9b.study","worker"],
                                    cwd=ROOT,env=env,stdout=log,stderr=subprocess.STDOUT)
            parent = psutil.Process(proc.pid)
            last = start
            while proc.poll() is None:
                if monotonic()-start>=SECONDS-budget.SHUTDOWN:
                    raise TimeoutError("Shutdown reserve reached")
                if monotonic()-last>20:
                    budget.storage(0)
                    last = monotonic()
                try:
                    rss = 0
                    for p in [parent,*parent.children(recursive=True)]:
                        cpu[p.pid,p.create_time()] = sum(p.cpu_times()[:2])
                        rss += p.memory_info().rss
                    peak = max(peak,rss)
                except psutil.NoSuchProcess:
                    pass
                try:
                    proc.wait(timeout=1)
                except subprocess.TimeoutExpired:
                    pass
        if proc.returncode or monotonic()-start>=SECONDS-budget.SHUTDOWN:
            tail = (path/"worker.log").read_text(encoding="utf8",errors="replace").splitlines()
            raise RuntimeError(tail[-1] if tail else "9B worker failed without output")
        if read(OUT/"ledger.json")!=entry or code()!=row["source"] or digest(OUT/PLAN.name)!=entry["specification"]:
            raise ValueError("Changed freeze")
        result = read(path/"report.json")
        streams = read(path/"workers.json")
        if (result["phase"]!="9b" or type(result["passed"]) is not bool or
                streams["play"]!=streams["audit"] or streams["play"]["exit"]!=0 or
                streams["play"]["blocks"]!=BLOCKS):
            raise ValueError("Incomplete report or divergent simulation streams")
        if result["prior"]!=12888 or result["phase"]!="9b":
            raise ValueError("Wrong exclusion set")
        row["report"] = digest(path/"report.json")
        row["workers"] = digest(path/"workers.json")
        state = "passed" if result["passed"] else "held"
    except BaseException as exc:
        row["error"] = repr(exc)
        raise
    finally:
        try:
            if proc and proc.poll() is None:
                stop(proc)
            try:
                ensure_closed(PORT)
                row["cleanup"] = True
            finally:
                reconcile(path/"panel",row)
            if state!="failed" and (row["requested"]!=GAMES or row["scored"]+row["caps"]+row["quarantined"]!=GAMES):
                raise ValueError("Incomplete schedule")
        except BaseException as exc:
            state = "failed"
            row["closure_error"] = repr(exc)
            raise
        finally:
            seconds = monotonic()-start
            if seconds>SECONDS:
                state = "failed"
            row.update(state=state,seconds=seconds,overrun=max(0,seconds-SECONDS),cpu_sample=sum(cpu.values()),peak_rss=peak)
            entry["state"] = state
            budget.save(entry,OUT)
            print(state,row["requested"],seconds)
    if state=="failed":
        raise RuntimeError("9B closure failed")


if __name__=="__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("mode", choices=("prepare","run","worker"), nargs="?", default="prepare")
    mode = cli.parse_args().mode
    if mode=="worker":
        asyncio.run(worker())
    elif mode=="run":
        supervise()
    else:
        prepare()
