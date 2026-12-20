"""Phase 5 single-use job supervisor. Run with the pinned PowerShell environment."""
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

if __package__:
    from .competitive_budget import ROOT, digest, reconcile, size, stop, write
else:
    from competitive_budget import ROOT, digest, reconcile, size, stop, write

PLAN = ROOT / "configs/phase5.json"
SPEC = json.loads(PLAN.read_bytes())
OUT = ROOT / SPEC["directory"]
CAP = SPEC["limits"]


def save(data):
    temp = OUT / "next.json"
    write(temp, data)
    temp.replace(OUT / "ledger.json")


def initialize():
    phases = SPEC["phases"]
    if (sum(e["games"] for e in phases.values()) != CAP["games"]
            or sum(e["seconds"] for e in phases.values()) != CAP["seconds"]
            or CAP["concurrency"] != 1):
        raise ValueError("Invalid reserves")
    OUT.mkdir(exist_ok=False)
    (OUT / "jobs").mkdir()
    (OUT / PLAN.name).write_bytes(PLAN.read_bytes())
    save(dict(version=SPEC["version"], plan=digest(PLAN), supervisor=digest(Path(__file__)),
              phases={k:dict(planned=p["games"], reserved=p["games"], requested=0,
                             never_started=p["games"], completed=0, elapsed=0.,
                             remaining_seconds=p["seconds"]) for k, p in phases.items()},
              jobs={}, remaining_games=CAP["games"], remaining_seconds=CAP["seconds"]))


@contextmanager
def exclusive():
    lock = OUT / "supervisor.lock"
    with lock.open("x") as f:
        f.write(str(os.getpid()))
    try:
        yield
    finally:
        lock.unlink()


def command(data, phase, name, limit, args):
    key = phase + "-" + name
    if (not name.replace("-", "").isalnum() or key in data["jobs"]
            or any(j["state"] == "running" for j in data["jobs"].values())):
        raise ValueError("Consumed, invalid or interrupted job")
    entry = data["phases"][phase]
    if limit < 40 or limit > entry["remaining_seconds"] or limit > data["remaining_seconds"]:
        raise ValueError("Deadline exceeds reservation")
    if name == "collect":
        if args or not entry["planned"] or entry["requested"] or (OUT / phase).exists():
            raise ValueError("Invalid or consumed collection")
        for prior, stage in data["phases"].items():
            if prior == phase:
                break
            if stage["reserved"] and (data["jobs"].get(prior+"-collect",{}).get("state") != "ok"
                                      or stage["requested"] != stage["reserved"] or stage["missing"]):
                raise ValueError(f"Prior collection incomplete: {prior}")
        return ["-m", "diagnostics.phase5_collect", phase]
    if name == "train":
        if phase != "learn" or args or data["jobs"].get("fit-collect",{}).get("state") != "ok":
            raise ValueError("Unqualified training job")
        return ["-m", "diagnostics.phase5_fit"]
    if phase != "checks" or not args or args[:1] != ["-m"] or args[1:2] not in (
            ["pytest"], ["diagnostics.phase5_verify"], ["diagnostics.phase5_report"],
            ["diagnostics.phase5_probe"], ["diagnostics.phase5_quality"]):
        raise ValueError("Unsupported offline job")
    return args


def supervise(phase, name, limit, args):
    start = time.monotonic()
    data = json.loads((OUT/"ledger.json").read_bytes())
    if (data["plan"] != digest(PLAN) or data["plan"] != digest(OUT/PLAN.name)
            or data["supervisor"] != digest(Path(__file__))):
        raise ValueError("Frozen budget or supervisor changed")
    args = command(data, phase, name, limit, args)
    key = phase + "-" + name
    log = OUT/"jobs"/(key+".txt")
    entry = data["phases"][phase]
    job = data["jobs"][key] = dict(command=args, limit=limit, state="running", phase=phase)
    save(data)
    deadline = start + limit - CAP["shutdown"]
    proc, cpu, peak = None, {}, 0
    try:
        def resources():
            if size(OUT) >= CAP["bytes"] - (256 << 20) or shutil.disk_usage(OUT).free < 4 << 30:
                raise RuntimeError("Generated storage guard")
        resources()
        if deadline <= time.monotonic():
            raise TimeoutError("Insufficient time")
        env = dict(os.environ, BM_PLAN_DEADLINE=str(deadline), BM_PLAN_JOB=key)
        with log.open("x", encoding="utf8") as stream:
            proc = subprocess.Popen([sys.executable, "-B", *args], env=env, cwd=ROOT,
                                    stdout=stream, stderr=subprocess.STDOUT)
            parent = psutil.Process(proc.pid)
            last_size = start
            while proc.poll() is None:
                now = time.monotonic()
                if now >= deadline:
                    raise TimeoutError("Stopped with cleanup reserve")
                if now - last_size > 20:
                    resources()
                    last_size = now
                try:
                    rss = 0
                    for child in [parent] + parent.children(recursive=True):
                        cpu[child.pid, child.create_time()] = sum(child.cpu_times()[:2])
                        rss += child.memory_info().rss
                    peak = max(peak, rss)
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
        job.update(state="failed", error=repr(exc))
        raise
    finally:
        error = None
        try:
            if proc is not None and proc.poll() is None:
                stop(proc)
            if name == "collect":
                reconcile(OUT/phase, entry)
                if job["state"] == "ok" and (entry["requested"] != entry["reserved"] or
                        entry["missing"] or entry["unaudited_completed"]):
                    raise ValueError("Incomplete collection")
        except Exception as exc:
            job.update(state="failed", accounting_error=repr(exc))
            error = exc
        used = size(OUT)
        elapsed = time.monotonic() - start
        job.update(seconds=elapsed, sampled_cpu_seconds=sum(cpu.values()), peak_tree_rss=peak,
                   overrun=max(0., elapsed-limit), log_sha256=digest(log) if log.exists() else None)
        entry["elapsed"] += elapsed
        entry["remaining_seconds"] -= elapsed
        data.update(remaining_games=CAP["games"]-sum(p["requested"] for p in data["phases"].values()),
                    remaining_seconds=data["remaining_seconds"]-elapsed, generated_bytes=used)
        save(data)
        print(key, job, entry)
        if error and "error" not in job:
            raise error


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("phase", choices=["init", *SPEC["phases"]])
    parser.add_argument("name", nargs="?")
    parser.add_argument("seconds", nargs="?", type=int)
    parser.add_argument("args", nargs=argparse.REMAINDER)
    opts = parser.parse_args()
    if opts.phase == "init":
        initialize()
    else:
        with exclusive():
            supervise(opts.phase, opts.name, opts.seconds, opts.args)
