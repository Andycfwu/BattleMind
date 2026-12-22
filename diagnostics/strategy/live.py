"""Fresh Phase 9B allocation. Preserve all qualification ledgers."""
import asyncio
from contextlib import closing
from datetime import datetime, timezone
import os
from pathlib import Path
import subprocess
import sys
from time import monotonic
from unittest.mock import patch

import psutil

from ..counterplay import budget
from ..sim_speed import live as qualification
from ..competitive_budget import ROOT, digest, reconcile, stop, write

OUT = ROOT/"runs/strategy-9b-1"
PLAN = ROOT/"docs/PHASE-9B-PLAN.md"
LEDGER = qualification.OUT/"ledger.json"
PIN = "2fa77142d17331ecacd4c27b1f3e220e93cd97c29c5b636f108174e5cc0e9df1"
HERE = Path(__file__).parent
read = budget.read
GAMES, SECONDS, REPORT = budget.LIMITS["9b"]
BLOCKS = GAMES//24


def code():
    paths = [PLAN, LEDGER, *HERE.glob("*.py"), ROOT/"docs/phase9a2.json",
             *(ROOT/"diagnostics/reports").glob("counterplay*.py"),
             ROOT/"diagnostics/reports/sim_speed.py"]
    return {**qualification.code(), **{p.relative_to(ROOT).as_posix():digest(p) for p in paths}}


def ready():
    qualification.ready()
    if (digest(LEDGER)!=PIN or read(LEDGER)["state"]!="passed" or
            budget.LIMITS["9b"]!=(6144,12600,300) or budget.SHUTDOWN!=30):
        raise ValueError("Phase 9B qualification or budget changed")


def verify():
    from ..reports.sim_speed import export, PUBLIC, summarize
    ready()
    evidence = export()
    if evidence!=read(PUBLIC) or not summarize(evidence)["gate"]["passed"]:
        raise ValueError("Qualification cannot be reproduced")


def prior_games(archives):
    from battlemind.comparison import check_partition
    from ..throughput.profile import PANEL
    from ..sim_speed import capture

    # Stop the old index before its pilot lookup. All three pilots now have
    # independent roots, and none supplies rewards or features.
    pool = archives("9a")
    for panel in (PANEL, capture.PANEL, qualification.OUT/"9a/panel"):
        games = read(panel/"games.json")
        check_partition(games,pool)
        pool.extend(games)
    if len(pool)!=12120:
        raise ValueError("Incomplete identity history")
    return pool


def check_worker(phase):
    if phase != "9b":
        raise ValueError("Only 9B is authorized")
    with patch.multiple(budget, OUT=OUT, PLAN=PLAN, code=code):
        return budget.check_worker(phase)


async def worker():
    from battlemind import runner
    from ..counterplay import collect
    from ..throughput.fast import closed_journal, inference
    from ..counterplay import player
    from ..sim_speed import session
    from ..throughput.server import PilotServer

    check_worker("9b")
    write(OUT/"9b/started.json",dict(pid=os.getpid()))
    verify()
    live, review = session.Session(), session.Session()
    archived, original_run, audit = collect.archives, runner.run, collect.audit

    def archive(phase):
        if phase!="9b":
            raise ValueError("Wrong partition")
        return prior_games(archived)

    async def play(*args,**kwargs):
        if live.blocks!=review.blocks:
            raise RuntimeError("Missing independent audit")
        with live.block(last=live.blocks==BLOCKS-1), inference(), patch.object(runner,"LocalServer",PilotServer):
            return await original_run(*args,**kwargs)

    def replay(folder,*args):
        if live.blocks!=review.blocks+1:
            raise RuntimeError("Unexpected audit")
        with review.block(last=review.blocks==BLOCKS-1), closed_journal(folder), patch.object(player,"replay_choices",session.replay):
            return audit(folder,*args)

    # Keep the original collection, fit, model seal, guards and analysis.
    with patch.multiple(collect, OUT=OUT,code=code,archives=archive,audit=replay), patch.object(runner,"run",play):
        with closing(live), closing(review), patch.object(collect,"check_worker",check_worker):
            await collect.run("9b")
    if live.blocks!=BLOCKS or review.blocks!=BLOCKS or live.pipe is review.pipe:
        raise ValueError("Incomplete simulation streams")
    write(OUT/"9b/workers.json", {name:dict(blocks=s.blocks,exit=s.pipe.process.poll(),messages=s.pipe.counter)
          for name,s in (("play",live),("audit",review))})
    verify()



def supervise():
    start = monotonic()
    ready()
    OUT.mkdir(exist_ok=False)
    path = OUT/"9b"
    path.mkdir()
    (OUT/PLAN.name).write_bytes(PLAN.read_bytes())
    row = dict(state="running",reserved=GAMES,requested=0,never_started=GAMES,limit=SECONDS,
               reserve_report=REPORT,reserve_shutdown=30,source=code(),utc=datetime.now(timezone.utc).isoformat())
    entry = dict(version="9b.1",state="running",phases={"9b":row},specification=digest(PLAN),
                 max_games=GAMES,max_seconds=SECONDS)
    budget.save(entry,OUT)
    write(path/"entry.json",entry)
    proc, cpu, peak, state = None, {}, 0, "failed"
    try:
        budget.storage(GAMES)
        with (path/"worker.log").open("x",encoding="utf8") as log:
            env = dict(os.environ,BM_TRIAL_PARENT=str(os.getpid()),BM_TRIAL_START=str(start))
            proc = subprocess.Popen([sys.executable,"-B","-u","-m","diagnostics.strategy.live","worker"],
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
            raise RuntimeError("9B failed or expired. See worker.log")
        if read(OUT/"ledger.json")!=entry or code()!=row["source"] or digest(OUT/PLAN.name)!=entry["specification"]:
            raise ValueError("Changed freeze")
        result = read(path/"report.json")
        streams = read(path/"workers.json")
        if (result["phase"]!="9b" or type(result["passed"]) is not bool or
                streams["play"]!=streams["audit"] or streams["play"]["exit"]!=0 or
                streams["play"]["blocks"]!=BLOCKS):
            raise ValueError("Incomplete report or divergent simulation streams")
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
            from battlemind.comparison import ensure_closed
            ensure_closed(8000)
            row["cleanup"] = True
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
    if sys.argv[1:]==["worker"]:
        asyncio.run(worker())
    elif sys.argv[1:]==["run"]:
        supervise()
    else:
        raise SystemExit("Expected run")
