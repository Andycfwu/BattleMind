"""Single-use, separately reserved phases. A closed gate is a terminal state."""
import argparse
from datetime import datetime, timezone
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
from time import monotonic

import psutil

from ..competitive_budget import ROOT, digest, reconcile, stop, write

HERE = Path(__file__).resolve().parent
PLAN = ROOT/"docs/PHASE-8F-9C-PLAN.md"
OUT = ROOT/"runs/counterplay-9-1"
# starts, wall seconds, end-of-collection reporting reserve
LIMITS = {"8f":(0,600,0), "9a":(192,900,120), "9b":(6144,12600,300), "9c":(3456,7500,300)}
PRIOR = "5ef50e0e53803c15ebd35f15b8c8ae423186b0c22941f83c4ce95620b9c91eb5"
SHUTDOWN = 30


def read(p):
    return json.loads(p.read_bytes())


def code():
    paths = [PLAN, *HERE.glob("*.py"), *(HERE/"reserved").glob("*.txt"),
             *(ROOT/"diagnostics").glob("*.py"), *(ROOT/"diagnostics/transfer_teams").glob("*.txt"),
             ROOT/"requirements-events.lock", ROOT/"requirements-value.lock"]
    return {p.relative_to(ROOT).as_posix():digest(p) for p in sorted(paths)}


def save(entry, root=OUT):
    tmp = root/"next.json"
    write(tmp, entry)
    tmp.replace(root/"ledger.json")


def initialize(root=OUT):
    if tuple(map(sum,zip(*LIMITS.values())))[:2] != (9792,21600):
        raise ValueError("Budget mismatch")
    root.mkdir(exist_ok=False)
    (root/PLAN.name).write_bytes(PLAN.read_bytes())
    phases = {k:dict(state="reserved", reserved=n, requested=0, never_started=n, limit=t,
                     reserve_report=r, reserve_shutdown=SHUTDOWN, seconds=0)
              for k,(n,t,r) in LIMITS.items()}
    save(dict(version=1, state="ready", phases=phases, specification=digest(PLAN),
              prior=PRIOR, max_games=9792, max_seconds=21600),root)


def admit(entry, phase, sources):
    if entry["max_games"] != 9792 or entry["max_seconds"] != 21600:
        raise ValueError("Changed ceiling")
    if entry["state"] != "ready" or entry["phases"][phase]["state"] != "reserved":
        raise RuntimeError("Single use only. Gate closed, running or consumed.")
    for key, (n,t,r) in LIMITS.items():
        row = entry["phases"][key]
        if (row["reserved"],row["limit"],row["reserve_report"],row["reserve_shutdown"]) != (n,t,r,SHUTDOWN):
            raise ValueError("Changed budgets")
        if list(LIMITS).index(key) >= list(LIMITS).index(phase):
            if row["state"]!="reserved" or row["requested"] or row["seconds"]:
                raise RuntimeError("Future partition consumed")
            continue
        if row["state"] != "passed":
            raise RuntimeError("Prior decision gate closed")
        if any(sources.get(k)!=v for k,v in row["source"].items()):
            raise ValueError("Previously frozen code changed")
    if phase in ("9b","9c") and sources != entry["phases"]["9a"]["source"]:
        raise ValueError("Live implementation changed")


def guard(used, limit, end, reserve):
    if not 0 <= used < limit or monotonic()+reserve >= end:
        raise TimeoutError("Insufficient collection reserve")


def storage(remaining):
    # 8E used 1.36 MiB/game. Allow 2 MiB per future game plus a 4 GiB floor.
    if shutil.disk_usage(OUT).free < (4<<30)+(remaining<<21):
        raise RuntimeError("Insufficient local storage")


def check_worker(phase):
    from ..live_budget import launched_by
    folder = OUT/phase
    frozen = read(folder/"entry.json")
    if not launched_by(int(os.environ.get("BM_TRIAL_PARENT",-1))):
        raise RuntimeError("Use the counterplay supervisor")
    if (frozen != read(OUT/"ledger.json") or frozen["phases"][phase]["state"]!="running"
            or frozen["phases"][phase]["source"] != code() or digest(PLAN)!=frozen["specification"]):
        raise RuntimeError("Invalid phase freeze")
    return float(os.environ["BM_TRIAL_START"]) + LIMITS[phase][1] - SHUTDOWN


def supervise(phase):
    start = monotonic()
    if phase == "8f":
        initialize()
    path = OUT/phase
    entry = read(OUT/"ledger.json")
    sources = code()
    admit(entry,phase,sources)
    if (digest(OUT/PLAN.name)!=entry["specification"] or digest(PLAN)!=entry["specification"]
            or digest(ROOT/"runs/endgame-8e-1/ledger.json")!=PRIOR):
        raise ValueError("Previous evidence or plan changed")
    for k,v in entry["phases"].items():
        if v["state"]=="passed" and digest(OUT/k/"report.json")!=v["report"]:
            raise ValueError("Earlier decision report changed")
    path.mkdir(exist_ok=False)
    row = entry["phases"][phase]
    row.update(state="running", source=sources, utc=datetime.now(timezone.utc).isoformat())
    entry["state"]="running"
    save(entry)
    write(path/"entry.json",entry)
    end = start+row["limit"]-SHUTDOWN
    cpu, peak, proc = {}, 0, None
    row_state = "failed"
    try:
        storage(sum(v["reserved"] for v in entry["phases"].values() if v["state"]!="passed"))
        module = "feasibility" if phase=="8f" else "collect"
        with (path/"worker.log").open("x", encoding="utf8") as log:
            env = dict(os.environ, BM_TRIAL_PARENT=str(os.getpid()),BM_TRIAL_START=str(start))
            proc = subprocess.Popen([sys.executable,"-B","-u","-m","diagnostics.counterplay."+module,phase],
                                    cwd=ROOT,env=env,stdout=log,stderr=subprocess.STDOUT)
            parent = psutil.Process(proc.pid)
            last = start
            while proc.poll() is None:
                if monotonic()>=end:
                    raise TimeoutError("Shutdown reserve reached")
                if monotonic()-last>20:
                    storage(0)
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
        if proc.returncode:
            raise RuntimeError(f"Worker exited {proc.returncode}, see {path}/worker.log")
        if read(OUT/"ledger.json")!=entry or code()!=sources or monotonic()>=end:
            raise ValueError("Source, ledger or time failure")
        result = read(path/"report.json")
        if result["phase"]!=phase or type(result["passed"]) is not bool:
            raise ValueError("Missing gate")
        row.update(report=digest(path/"report.json"))
        row_state = "passed" if result["passed"] else "held"
    except BaseException as exc:
        row["error"] = repr(exc)
        raise
    finally:
        try:
            if proc and proc.poll() is None:
                stop(proc)
            if phase!="8f":
                reconcile(path/"panel",row)
                from battlemind.comparison import ensure_closed
                ensure_closed(8000)
                if row_state!="failed" and (row["requested"]!=row["reserved"] or
                        row["scored"]+row["quarantined"]+row["caps"]!=row["requested"]):
                    raise ValueError("Incomplete dispatch")
            row["cleanup"] = True
        except BaseException as exc:
            row_state = "failed"
            row["closure_error"] = repr(exc)
            raise
        finally:
            elapsed = monotonic()-start
            if elapsed > row["limit"]:
                row_state = "failed"
            row.update(state=row_state, seconds=elapsed, overrun=max(0,elapsed-row["limit"]),
                       cpu_sample=sum(cpu.values()), peak_rss=peak)
            entry["state"] = ("complete" if phase=="9c" else "ready") if row_state=="passed" else row_state
            entry["spent"] = {k:sum(v[k] for v in entry["phases"].values()) for k in ("requested","seconds")}
            save(entry)
            print(phase,row_state,row["requested"],"requested",round(elapsed,2),"s")
    if row_state=="failed":
        raise RuntimeError("Failure during closure")


if __name__=="__main__":
    cli = argparse.ArgumentParser()
    cli.add_argument("phase",choices=LIMITS)
    supervise(cli.parse_args().phase)
