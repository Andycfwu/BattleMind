"""One fresh 9A.1 qualification. No training or access to held reservations."""
import asyncio
from datetime import datetime, timezone
import os
from pathlib import Path
import subprocess
import sys
from time import monotonic
from unittest.mock import patch

import psutil

from ..counterplay import budget
from ..competitive_budget import ROOT, digest, reconcile, stop, write

OUT = ROOT/"runs/throughput-9a1-1"
PLAN = ROOT/"docs/PHASE-9A1-PLAN.md"
PROFILE = ROOT/"runs/throughput-profile-1/profile.json"
PIN = "8c173fe9d79e20f3719f2adb0ae7ae540cb7ea7bcb74c4ddfe0602674b33f58f"
HERE = Path(__file__).parent
read = budget.read
original_code = budget.code
ORIGINAL_PLAN = budget.PLAN


def code():
    return {**original_code(), **{p.relative_to(ROOT).as_posix():digest(p)
                               for p in [ORIGINAL_PLAN,PLAN,PROFILE,*HERE.glob("*.py")]}}


def ready():
    if digest(PROFILE)!=PIN or budget.LIMITS["9a"]!=(192,900,120) or budget.SHUTDOWN!=30:
        raise ValueError("Qualification limits or evidence changed")
    data = read(PROFILE)
    if (not data["faster"] or data["p95_ms"]["fast"]>=50
            or any(digest(HERE/k)!=v for k,v in data["sources"].items())):
        raise ValueError("Offline replay gate failed")


def check_worker(phase):
    if phase != "9a":
        raise ValueError("Only qualification is authorized")
    with patch.multiple(budget, OUT=OUT, PLAN=PLAN, code=code):
        return budget.check_worker(phase)


async def worker():
    from battlemind import runner
    from ..counterplay import collect
    from .fast import closed_journal, inference
    from .profile import verify, PANEL
    from .server import PilotServer

    ready()
    check_worker("9a")
    write(OUT/"9a/started.json",dict(pid=os.getpid()))
    verify()
    previous = read(PANEL/"games.json")
    archived, original_run, audit = collect.archives, runner.run, collect.audit

    def archive(phase):
        old = archived(phase)
        collect.check_partition(previous,old)
        return old+previous

    async def play(*args,**kwargs):
        with inference(), patch.object(runner,"LocalServer",PilotServer):
            return await original_run(*args,**kwargs)

    def replay(folder,*args):
        # Original, unscripted models with fresh feature work and a new simulation process.
        with closed_journal(folder):
            return audit(folder,*args)

    # Only the pilot path is reachable. Keep the old schedule, guards and analysis.
    with patch.multiple(collect, OUT=OUT,code=code,archives=archive,audit=replay), patch.object(runner,"run",play):
        with patch.object(collect,"check_worker",check_worker):
            await collect.run("9a")
    verify()


def supervise():
    start = monotonic()
    ready()
    OUT.mkdir(exist_ok=False)
    path = OUT/"9a"
    path.mkdir()
    (OUT/PLAN.name).write_bytes(PLAN.read_bytes())
    row = dict(state="running",reserved=192,requested=0,never_started=192,limit=900,
               reserve_report=120,reserve_shutdown=30,source=code(),utc=datetime.now(timezone.utc).isoformat())
    entry = dict(version="9a.1",state="running",phases={"9a":row},specification=digest(PLAN),
                 max_games=192,max_seconds=900)
    budget.save(entry,OUT)
    write(path/"entry.json",entry)
    proc, cpu, peak, state = None, {}, 0, "failed"
    try:
        budget.storage(192)
        with (path/"worker.log").open("x",encoding="utf8") as log:
            env = dict(os.environ,BM_TRIAL_PARENT=str(os.getpid()),BM_TRIAL_START=str(start))
            proc = subprocess.Popen([sys.executable,"-B","-u","-m","diagnostics.throughput.live","worker"],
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
