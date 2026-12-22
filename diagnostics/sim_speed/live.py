"""One fresh 9A.2 qualification. No training or access to held reservations."""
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
from ..throughput import live as prior
from ..competitive_budget import ROOT, digest, reconcile, stop, write

OUT = ROOT/"runs/sim-speed-9a2-1"
PLAN = ROOT/"docs/PHASE-9A2-PLAN.md"

PROFILE = ROOT/"runs/sim-profile-9a2-1/profile.json"
PARITY = ROOT/"runs/sim-parity-9a2-1/parity.json"
PIN = "051870f57487005c2a15cb0ab70d60fe1ea7de90d2fc6adf7a12a4b7c32b05ea"
HERE = Path(__file__).parent
read = budget.read


def code():
    paths = [PLAN,PROFILE,PARITY,HERE/"timing.cjs",*HERE.glob("*.py")]
    return {**prior.code(), **{p.relative_to(ROOT).as_posix():digest(p) for p in paths}}


def ready():
    prior.ready()
    result = read(PARITY)
    if (digest(PARITY)!=PIN or not result["passed"] or digest(PROFILE)!=result["profile"]
            or digest(HERE/"parity.py")!=result["source"]
            or any(digest(HERE/k)!=v for k,v in read(PROFILE)["source"].items())):
        raise ValueError("Simulation parity gate failed")


def check_worker(phase):
    if phase != "9a":
        raise ValueError("Only qualification is authorized")
    with patch.multiple(budget, OUT=OUT, PLAN=PLAN, code=code):
        return budget.check_worker(phase)


async def worker():
    from battlemind import runner
    from ..counterplay import collect
    from ..throughput.fast import closed_journal, inference
    from ..throughput.profile import verify, PANEL
    from ..counterplay import player
    from . import capture, session
    from ..throughput.server import PilotServer

    ready()
    check_worker("9a")
    write(OUT/"9a/started.json",dict(pid=os.getpid()))
    verify()
    capture.verify()
    previous = read(PANEL/"games.json")+read(capture.PANEL/"games.json")
    live, review = session.Session(), session.Session()
    archived, original_run, audit = collect.archives, runner.run, collect.audit

    def archive(phase):
        old = archived(phase)
        collect.check_partition(previous,old)
        return old+previous

    async def play(*args,**kwargs):
        if live.blocks!=review.blocks:
            raise RuntimeError("Missing independent audit")
        with live.block(last=live.blocks==7), inference(), patch.object(runner,"LocalServer",PilotServer):
            return await original_run(*args,**kwargs)

    def replay(folder,*args):
        if live.blocks!=review.blocks+1:
            raise RuntimeError("Unexpected audit")
        with review.block(last=review.blocks==7), closed_journal(folder), patch.object(player,"replay_choices",session.replay):
            return audit(folder,*args)

    # Only the pilot path is reachable. Keep the old schedule, guards and analysis.
    with patch.multiple(collect, OUT=OUT,code=code,archives=archive,audit=replay), patch.object(runner,"run",play):
        with closing(live), closing(review), patch.object(collect,"check_worker",check_worker):
            await collect.run("9a")
    if live.blocks!=8 or review.blocks!=8 or live.pipe is review.pipe:
        raise ValueError("Incomplete simulation streams")
    write(OUT/"9a/workers.json", {name:dict(blocks=s.blocks,exit=s.pipe.process.poll(),messages=s.pipe.counter)
          for name,s in (("play",live),("audit",review))})
    verify()
    capture.verify()


def supervise():
    start = monotonic()
    ready()
    OUT.mkdir(exist_ok=False)
    path = OUT/"9a"
    path.mkdir()
    (OUT/PLAN.name).write_bytes(PLAN.read_bytes())
    row = dict(state="running",reserved=192,requested=0,never_started=192,limit=900,
               reserve_report=120,reserve_shutdown=30,source=code(),utc=datetime.now(timezone.utc).isoformat())
    entry = dict(version="9a.2",state="running",phases={"9a":row},specification=digest(PLAN),
                 max_games=192,max_seconds=900)
    budget.save(entry,OUT)
    write(path/"entry.json",entry)
    proc, cpu, peak, state = None, {}, 0, "failed"
    try:
        budget.storage(192)
        with (path/"worker.log").open("x",encoding="utf8") as log:
            env = dict(os.environ,BM_TRIAL_PARENT=str(os.getpid()),BM_TRIAL_START=str(start))
            proc = subprocess.Popen([sys.executable,"-B","-u","-m","diagnostics.sim_speed.live","worker"],
                                    cwd=ROOT,env=env,stdout=log,stderr=subprocess.STDOUT)
            parent = psutil.Process(proc.pid)
            last = start
            while proc.poll() is None:
                if monotonic()-start>=870:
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
        if proc.returncode or monotonic()-start>=870:
            raise RuntimeError("Qualification failed or expired. See worker.log")
        if read(OUT/"ledger.json")!=entry or code()!=row["source"] or digest(OUT/PLAN.name)!=entry["specification"]:
            raise ValueError("Changed freeze")
        result = read(path/"report.json")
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
            if state!="failed" and (row["requested"]!=192 or row["scored"]+row["caps"]+row["quarantined"]!=192):
                raise ValueError("Incomplete schedule")
        except BaseException as exc:
            state = "failed"
            row["closure_error"] = repr(exc)
            raise
        finally:
            seconds = monotonic()-start
            if seconds>900:
                state = "failed"
            row.update(state=state,seconds=seconds,overrun=max(0,seconds-900),cpu_sample=sum(cpu.values()),peak_rss=peak)
            entry["state"] = state
            budget.save(entry,OUT)
            print(state,row["requested"],seconds)
    if state=="failed":
        raise RuntimeError("Qualification closure failed")


if __name__=="__main__":
    if sys.argv[1:]==["worker"]:
        asyncio.run(worker())
    elif sys.argv[1:]==["qualify"]:
        supervise()
    else:
        raise SystemExit("Expected qualify")
