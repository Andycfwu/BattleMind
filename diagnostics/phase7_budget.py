"""Single-use Phase 7 development jobs. No job can launch an older campaign."""
import argparse
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import time

import psutil

from .competitive_budget import ROOT, digest, reconcile, size, stop, write

PLAN = ROOT / "configs/phase7.json"
DOC = ROOT / "docs/PHASE-7-PLAN.md"
SPEC = json.loads(PLAN.read_bytes())
OUT = ROOT / SPEC["directory"]
CAP = SPEC["limits"]
JOBS = {"learn": "phase7_fit", "panel": "phase7_panel", "review": "phase7_review"}


def read(path):
    return json.loads(path.read_bytes())


def frozen():
    return {p.name: digest(p) for p in (PLAN, DOC, Path(__file__), ROOT / "diagnostics/competitive_budget.py")}


def save(ledger):
    path = OUT / "next.json"
    write(path, ledger)
    path.replace(OUT / "ledger.json")


def validate(spec):
    phases, cap = spec["phases"], spec["limits"]
    panel = phases["panel"]
    if (list(phases) != list(JOBS) or cap["concurrency"] != 1
            or sum(v["seconds"] for v in phases.values()) != cap["seconds"] or cap["seconds"] != 2700
            or panel["games"] != cap["games"] or cap["games"] != 360
            or any(phases[p]["games"] for p in ("learn", "review"))
            or panel["agents"] != ["neural-tactical"] or panel["cycles"] != 1
            or 24 * len(set(panel["packs"])) * len(set(panel["opponents"])) != panel["games"]
            or any(len(panel[k]) != len(set(panel[k])) for k in ("packs", "opponents"))
            or cap["shutdown"] < 30 or cap["report"] < 90
            or panel["seconds"] <= cap["shutdown"] + cap["report"] + 150):
        raise ValueError("Invalid Phase 7 reservation")


def initialize():
    validate(SPEC)
    OUT.mkdir(exist_ok=False)
    (OUT / "jobs").mkdir()
    for path in (PLAN, DOC):
        shutil.copyfile(path, OUT / path.name)
    save(dict(version=SPEC["version"], frozen=frozen(), jobs={},
              remaining_games=CAP["games"], remaining_seconds=CAP["seconds"],
              phases={p: dict(planned=v["games"], reserved=v["games"], requested=0,
                              completed=0, never_started=v["games"], seconds=v["seconds"])
                      for p, v in SPEC["phases"].items()}))


def checked():
    ledger = read(OUT / "ledger.json")
    if (ledger["frozen"] != frozen() or any(digest(OUT / p.name) != digest(p) for p in (PLAN, DOC))
            or ledger["version"] != SPEC["version"]):
        raise ValueError("Phase 7 plan changed")
    return ledger


def output_digest(path):
    hashes = read(path / "hashes.json")
    actual = {f.relative_to(path).as_posix(): digest(f) for f in path.rglob("*")
              if f.is_file() and f != path / "hashes.json"}
    if not actual or actual != hashes:
        raise ValueError("Invalid worker output inventory")
    return digest(path / "hashes.json")


def authorized(name):
    ledger = checked()
    if (os.environ.get("BM_SWITCH_JOB") != name or not (OUT / "supervisor.lock").exists()
            or ledger["jobs"][name]["state"] != "running"):
        raise ValueError("Start this job with diagnostics.phase7_budget")
    for key, job in ledger["jobs"].items():
        if key != name and output_digest(OUT / key) != job["inventory"]:
            raise ValueError("Changed earlier job")
    return ledger


def permitted(ledger, name):
    done = list(JOBS)[:list(JOBS).index(name)]
    if list(ledger["jobs"]) != done or any(ledger["jobs"][p]["state"] != "ok" for p in done):
        raise ValueError("Out of order, interrupted or consumed job")
    entry = ledger["phases"][name]
    if (entry["seconds"] != SPEC["phases"][name]["seconds"] or entry["seconds"] > ledger["remaining_seconds"]
            or entry["reserved"] != SPEC["phases"][name]["games"] or entry["requested"]
            or entry["reserved"] > ledger["remaining_games"]):
        raise ValueError("Budget mismatch")


def storage():
    if size(OUT) >= CAP["bytes"] - (128 << 20) or shutil.disk_usage(OUT).free < (4 << 30):
        raise RuntimeError("Disk allocation exceeded")


def supervise(name):
    start = time.monotonic()
    ledger = checked()
    permitted(ledger, name)
    path, log = OUT / name, OUT / "jobs" / (name + ".txt")
    if path.exists() or log.exists():
        raise FileExistsError("Phase 7 requires fresh outputs")
    entry = ledger["phases"][name]
    limit = entry["seconds"]
    deadline = start + limit - CAP["shutdown"]
    job = ledger["jobs"][name] = dict(state="running", module=JOBS[name])
    save(ledger)
    proc, cpu, peak = None, {}, 0
    try:
        storage()
        env = dict(os.environ, BM_SWITCH_JOB=name, BM_SWITCH_DEADLINE=str(deadline))
        with log.open("x", encoding="utf8") as f:
            proc = subprocess.Popen([sys.executable, "-B", "-u", "-m", "diagnostics." + JOBS[name]],
                                    cwd=ROOT, env=env, stdout=f, stderr=subprocess.STDOUT)
            parent = psutil.Process(proc.pid)
            last = start
            while proc.poll() is None:
                now = time.monotonic()
                if now >= deadline:
                    raise TimeoutError("Phase 7 stopping with shutdown allowance")
                if now - last >= 15:
                    storage()
                    last = now
                try:
                    rss = 0
                    for child in [parent, *parent.children(recursive=True)]:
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
        if checked() != ledger:
            raise ValueError("Worker changed budget accounting")
        job.update(state="ok", inventory=output_digest(path))
    except BaseException as exc:
        job.update(state="failed", error=repr(exc))
        raise
    finally:
        try:
            if proc is not None and proc.poll() is None:
                stop(proc)
            if name == "panel":
                reconcile(path, entry)
                if job["state"] == "ok" and (entry["requested"] != entry["reserved"] or entry["missing"]
                        or entry["unaudited_completed"] or entry["scored"] + entry["caps"]
                        + entry["quarantined"] != entry["reserved"]):
                    raise ValueError("Incomplete panel")
            if size(OUT) > CAP["bytes"]:
                raise ValueError("Output too large")
        except BaseException as exc:
            job.update(state="failed", accounting_error=repr(exc))
            raise
        finally:
            used = size(OUT)
            elapsed = time.monotonic() - start
            job.update(elapsed=elapsed, peak_tree_rss=peak, sampled_cpu_seconds=sum(cpu.values()),
                       overrun=max(0., elapsed - limit), log_sha256=digest(log) if log.exists() else None)
            if elapsed > limit:
                job.update(state="failed", error="Deadline overrun")
            ledger.update(remaining_games=CAP["games"] - sum(p["requested"] for p in ledger["phases"].values()),
                          remaining_seconds=ledger["remaining_seconds"] - elapsed, generated_bytes=used)
            save(ledger)
            print(name, job, entry)
    if job["state"] != "ok":
        raise RuntimeError("Failed Phase 7 job")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("job", choices=["init", *JOBS])
    name = parser.parse_args().job
    if name == "init":
        initialize()
        return
    lock = OUT / "supervisor.lock"
    with lock.open("x", encoding="ascii") as f:
        f.write(str(os.getpid()))
    try:
        supervise(name)
    finally:
        lock.unlink()


if __name__ == "__main__":
    main()
