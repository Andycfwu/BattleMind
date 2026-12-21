"""Dedicated 8E single-use supervisor. There is no resume path."""
import json
import os
import shutil
import subprocess
import sys
from time import monotonic

import psutil

from .competitive_budget import ROOT, digest, reconcile, size, stop, write

PLAN = ROOT/"docs/PHASE-8E-PLAN.md"
OUT = ROOT/"runs/endgame-8e-1"
PANEL = OUT/"panel"
HISTORY = ROOT/"runs/transfer-8cd-1/ledger.json"
PREVIOUS = "812d04d30c7bea4a99acdabd5002eeb144fe6b4974c6b653ae96b56ca6d312e0"
SECONDS = 1500
ARM = 192


def code():
    d = ROOT/"diagnostics"
    files = [PLAN, *d.glob("*.py"), *(d/"transfer_teams").glob("*.txt")]
    return {p.relative_to(ROOT).as_posix():digest(p) for p in sorted(files)}


def save(entry):
    tmp = OUT/"next.json"
    write(tmp, entry)
    tmp.replace(OUT/"ledger.json")


def guard(count, slots, end, reserve):
    if slots not in (ARM,2*ARM) or not 0 <= count < slots or monotonic()+reserve >= end:
        raise RuntimeError("No remaining 8E dispatch allocation")


def storage():
    if size(OUT) > 3<<30 or shutil.disk_usage(OUT).free < 4<<30:
        raise RuntimeError("Insufficient storage")


def supervise():
    start = monotonic()
    if digest(HISTORY) != PREVIOUS:
        raise ValueError("Changed 8C ledger")
    OUT.mkdir(exist_ok=False)
    entry = dict(version="8e-1", state="running", prior=PREVIOUS, planned=2*ARM, reserved=2*ARM,
                 requested=0, never_started=2*ARM, limit=SECONDS, fit=300, collect=1020,
                 report=150, shutdown=30, code=code())
    (OUT/PLAN.name).write_bytes(PLAN.read_bytes())
    save(entry)
    cpu, peak, proc = {}, 0, None
    try:
        storage()
        with (OUT/"worker.log").open("x", encoding="utf8") as log:
            env = dict(os.environ, BM_ENDGAME_PARENT=str(os.getpid()), BM_ENDGAME_START=str(start))
            proc = subprocess.Popen([sys.executable, "-B", "-u", "-m", "diagnostics.endgame_run"],
                                    cwd=ROOT, env=env, stdout=log, stderr=subprocess.STDOUT)
            parent = psutil.Process(proc.pid)
            last = start
            while proc.poll() is None:
                if monotonic() >= start+SECONDS-30:
                    raise TimeoutError("Reached shutdown reserve")
                if monotonic()-last > 15:
                    storage()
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
                    proc.wait(timeout=.5)
                except subprocess.TimeoutExpired:
                    pass
        if proc.returncode:
            raise RuntimeError("See worker.log for failure")
        if json.loads((OUT/"ledger.json").read_bytes()) != entry or code()!=entry["code"]:
            raise ValueError("Changed freeze")
        entry.update(inventory=digest(PANEL/"hashes.json"), state="ok")
    except BaseException as exc:
        entry.update(state="failed", error=repr(exc))
        raise
    finally:
        try:
            if proc is not None and proc.poll() is None:
                stop(proc)
            reconcile(PANEL, entry)
            if (OUT/"gate.json").exists():
                gate = json.loads((OUT/"gate.json").read_bytes())
                entry.update(gate=digest(OUT/"gate.json"), advanced=gate["advanced"],
                             scheduled=gate["slots"], conditional_unused=2*ARM-gate["slots"])
            if entry["state"] == "ok" and (entry["requested"] != entry["scheduled"]
                    or entry["scored"]+entry["quarantined"]+entry["caps"] != entry["scheduled"]):
                raise ValueError("Incomplete schedule")
            storage()
        except BaseException as exc:
            entry.update(state="failed", accounting_error=repr(exc))
            raise
        finally:
            seconds = monotonic()-start
            entry.update(seconds=seconds, sampled_cpu=sum(cpu.values()), peak_tree_rss=peak,
                         bytes_before_close=size(OUT), overrun=max(0, seconds-SECONDS))
            if seconds > SECONDS:
                entry.update(state="failed", error="Time overrun")
            save(entry)
            print(entry["state"], entry["requested"], "requests in", round(seconds,2), "seconds")
    if entry["state"] != "ok":
        raise RuntimeError("Stopped")


if __name__ == "__main__":
    supervise()
