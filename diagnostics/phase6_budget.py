"""Single-use reservations for Phase 6. The worker always runs in a supervised process."""
import argparse
from contextlib import contextmanager
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import time

import psutil

from .competitive_budget import ROOT, digest, reconcile, size, stop, write

PLAN = ROOT / "configs/phase6.json"
DOC = ROOT / "docs/PHASE-6-PLAN.md"
SPEC = json.loads(PLAN.read_bytes())
OUT = ROOT / SPEC["directory"]
CAP = SPEC["limits"]
JOBS = {"development": ("collect",), "learn": ("train",), "final": ("collect",),
        "checks": ("qualification", "report")}
MODULE = {"collect":"collect", "train":"fit", "qualification":"verify", "report":"report"}


def read(path):
    return json.loads(path.read_bytes())


def save(data):
    temp = OUT/"next.json"
    write(temp, data)
    temp.replace(OUT/"ledger.json")


def plan_hashes():
    return {p.name:digest(p) for p in (PLAN, DOC, Path(__file__), ROOT/"diagnostics/competitive_budget.py")}


def initialize():
    phases = SPEC["phases"]
    for p in phases.values():
        if p["games"] and p["games"] != 24*p["cycles"]*len(p["agents"])*len(p["opponents"])*len(p["packs"]):
            raise ValueError("Inconsistent schedule")
    if (sum(p["games"] for p in phases.values()) != CAP["games"]
            or sum(p["seconds"] for p in phases.values()) != CAP["seconds"] or CAP["concurrency"] != 1):
        raise ValueError("Invalid reserves")
    OUT.mkdir(exist_ok=False)
    (OUT/"jobs").mkdir()
    for path in (PLAN,DOC):
        shutil.copyfile(path, OUT/path.name)
    save(dict(version=SPEC["version"], frozen=plan_hashes(),
              phases={k:dict(planned=p["games"], reserved=p["games"], requested=0,
                             never_started=p["games"], completed=0, elapsed=0.,
                             remaining_seconds=p["seconds"]) for k,p in phases.items()},
              jobs={}, remaining_games=CAP["games"], remaining_seconds=CAP["seconds"]))


@contextmanager
def exclusive():
    lock = OUT/"supervisor.lock"
    with lock.open("x") as f:
        f.write(str(os.getpid()))
    try:
        yield
    finally:
        lock.unlink()


def checked():
    data = read(OUT/"ledger.json")
    if data["frozen"] != plan_hashes() or any(digest(OUT/p.name) != digest(p) for p in (DOC,PLAN)):
        raise ValueError("Changed Phase 6 budget or supervisor")
    return data


def authorized(key):
    data = checked()
    if (os.getenv("BM_PLAN_JOB") != key or not (OUT/"supervisor.lock").exists()
            or data["jobs"][key]["state"] != "running"):
        raise ValueError("Use the Phase 6 supervisor")
    return data


def command(data, phase, name, limit):
    order = ("development-collect","learn-train","checks-qualification","final-collect","checks-report")
    key = phase+"-"+name
    if (name not in JOBS[phase] or list(data["jobs"]) != list(order[:order.index(key)])
            or any(j["state"] != "ok" for j in data["jobs"].values())
            or (OUT/phase).exists() and name != "report"):
        raise ValueError("Consumed, interrupted or out-of-order job")
    if limit < 60 or limit > min(data["phases"][phase]["remaining_seconds"],data["remaining_seconds"]):
        raise ValueError("Deadline exceeds reservation")
    if name == "report" and not (OUT/"checks/qualified.json").is_file():
        raise ValueError("Missing qualification")
    return ["-m","diagnostics.phase6_"+MODULE[name]] + ([phase] if name=="collect" else [])


def storage():
    if size(OUT) >= CAP["bytes"] - (256 << 20) or shutil.disk_usage(OUT).free < 4 << 30:
        raise RuntimeError("Generated storage guard")


def supervise(phase, name, limit):
    start = time.monotonic()
    data = checked()
    args = command(data,phase,name,limit)
    key = phase+"-"+name
    log = OUT/"jobs"/(key+".txt")
    entry = data["phases"][phase]
    job = data["jobs"][key] = dict(command=args, limit=limit, state="running", phase=phase)
    save(data)
    deadline = start+limit-CAP["shutdown"]
    proc, cpu, peak = None, {}, 0
    try:
        storage()
        env = dict(os.environ, BM_PLAN_DEADLINE=str(deadline), BM_PLAN_JOB=key)
        with log.open("x",encoding="utf8") as stream:
            proc = subprocess.Popen([sys.executable,"-B","-u",*args],env=env,cwd=ROOT,
                                    stdout=stream, stderr=subprocess.STDOUT)
            parent = psutil.Process(proc.pid)
            last_size = start
            while proc.poll() is None:
                now = time.monotonic()
                if now >= deadline:
                    raise TimeoutError("Stopped with cleanup reserve")
                if now-last_size > 20:
                    storage()
                    last_size = now
                try:
                    rss = 0
                    for child in [parent]+parent.children(recursive=True):
                        cpu[child.pid,child.create_time()] = sum(child.cpu_times()[:2])
                        rss += child.memory_info().rss
                    peak = max(peak,rss)
                except psutil.NoSuchProcess:
                    pass
                try:
                    proc.wait(timeout=.5)
                except subprocess.TimeoutExpired:
                    pass
        if proc.returncode:
            raise RuntimeError(f"Exit {proc.returncode}, see {log}")
        job["state"] = "ok"
    except BaseException as exc:
        job.update(state="failed",error=repr(exc))
        raise
    finally:
        try:
            if proc is not None and proc.poll() is None:
                stop(proc)
            if name == "collect":
                reconcile(OUT/phase,entry)
                if job["state"] == "ok" and (entry["requested"] != entry["reserved"] or entry["missing"]
                        or entry["unaudited_completed"] or entry["scored"]+entry["caps"]+
                        entry["quarantined"] != entry["reserved"]):
                    raise ValueError("Incomplete collection")
        except Exception as exc:
            job.update(state="failed",accounting_error=repr(exc))
            raise
        finally:
            used = size(OUT)
            elapsed = time.monotonic()-start
            job.update(seconds=elapsed,sampled_cpu_seconds=sum(cpu.values()),peak_tree_rss=peak,
                       overrun=max(0.,elapsed-limit),log_sha256=digest(log) if log.exists() else None)
            if elapsed > limit:
                job.update(state="failed",error="budget overrun")
            entry["elapsed"] += elapsed
            entry["remaining_seconds"] -= elapsed
            data.update(remaining_games=CAP["games"]-sum(p["requested"] for p in data["phases"].values()),
                        remaining_seconds=data["remaining_seconds"]-elapsed,generated_bytes=used)
            save(data)
            print(key,job,entry)
    if job["state"] != "ok":
        raise RuntimeError("Budget failure")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("phase",choices=["init",*JOBS])
    parser.add_argument("name",nargs="?")
    parser.add_argument("seconds",nargs="?",type=int)
    opts = parser.parse_args()
    if opts.phase == "init":
        initialize()
    else:
        with exclusive():
            supervise(opts.phase,opts.name,opts.seconds)
