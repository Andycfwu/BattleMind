"""Single-use allocation and resource accounting for Phase 8C/D."""
import json
import os
import shutil
import subprocess
import sys
from time import monotonic

import psutil

from .competitive_budget import ROOT, digest, reconcile, size, stop, write

HISTORY = ROOT/"runs/live-8ab-2/ledger.json"
PREVIOUS = "71154d1653df211cdda23eb90563f7a2d06feb52c22cba452e05ba12f3a44263"
OUT = ROOT/"runs/transfer-8cd-1"
PANEL = OUT/"panel"
PLAN = ROOT/"docs/PHASE-8CD-PLAN.md"
LIMIT = 1800
GAMES = 384
CAP = 4 << 30


def code():
    base = ROOT/"diagnostics"
    paths = [PLAN, *sorted(base.glob("transfer_*.py")), *sorted(base.glob("live_*.py")),
             *sorted((base/"transfer_teams").glob("*.txt")), base/"review_live.py"]
    return {p.relative_to(ROOT).as_posix(): digest(p) for p in paths}


def save(entry):
    path = OUT/"next.json"
    write(path, entry)
    path.replace(OUT/"ledger.json")


def storage():
    if size(OUT) > CAP or shutil.disk_usage(OUT).free < (4 << 30):
        raise RuntimeError("Insufficient storage")


def supervise():
    start = monotonic()
    if digest(HISTORY) != PREVIOUS or json.loads(HISTORY.read_bytes())["scored"] != 288:
        raise ValueError("Expected verified 8B ledger")
    OUT.mkdir(exist_ok=False)
    deadline = start+LIMIT-30
    entry = dict(version="8cd-1", prior=PREVIOUS, state="running", planned=GAMES, reserved=GAMES, requested=0,
                 never_started=GAMES, limit=LIMIT, shutdown=30, report=90, code=code())
    (OUT/PLAN.name).write_bytes(PLAN.read_bytes())
    save(entry)
    cpu, peak, proc = {}, 0, None
    try:
        storage()
        with (OUT/"worker.log").open("x", encoding="utf8") as log:
            env = dict(os.environ, BM_TRANSFER_PARENT=str(os.getpid()), BM_TRANSFER_END=str(deadline))
            proc = subprocess.Popen([sys.executable, "-B", "-u", "-m", "diagnostics.transfer_collect"],
                                    cwd=ROOT, env=env, stdout=log, stderr=subprocess.STDOUT)
            parent = psutil.Process(proc.pid)
            last = start
            while proc.poll() is None:
                if monotonic() >= deadline:
                    raise TimeoutError("Reached shutdown reserve")
                if monotonic()-last > 15:
                    storage()
                    last = monotonic()
                try:
                    rss = 0
                    for p in [parent, *parent.children(recursive=True)]:
                        cpu[p.pid, p.create_time()] = sum(p.cpu_times()[:2])
                        rss += p.memory_info().rss
                    peak = max(peak, rss)
                except psutil.NoSuchProcess:
                    pass
                try:
                    proc.wait(timeout=.5)
                except subprocess.TimeoutExpired:
                    pass
        if proc.returncode:
            raise RuntimeError("Worker stopped, see worker.log")
        if json.loads((OUT/"ledger.json").read_bytes()) != entry or code() != entry["code"]:
            raise ValueError("Changed freeze or ledger")
        entry.update(inventory=digest(PANEL/"hashes.json"), state="ok")
    except BaseException as exc:
        entry.update(state="failed", error=repr(exc))
        raise
    finally:
        try:
            if proc is not None and proc.poll() is None:
                stop(proc)
            reconcile(PANEL, entry)
            if entry["state"] == "ok" and (entry["requested"] != GAMES or
                    entry["scored"]+entry["quarantined"]+entry["caps"] != GAMES):
                raise ValueError("Incomplete allocation")
            storage()
        except BaseException as exc:
            entry.update(state="failed", accounting_error=repr(exc))
            raise
        finally:
            seconds = monotonic()-start
            entry.update(seconds=seconds, sampled_cpu=sum(cpu.values()), peak_tree_rss=peak,
                         bytes_before_close=size(OUT), overrun=max(0, seconds-LIMIT))
            if seconds > LIMIT:
                entry.update(state="failed", error="Time overrun")
            save(entry)
            print(entry)
    if entry["state"] != "ok":
        raise RuntimeError("Stopped")


if __name__ == "__main__":
    supervise()
