"""Single-use supervisor for this local comparison. No training or live code on import."""
import argparse
from collections import Counter
from contextlib import contextmanager
import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys
import time

import psutil

ROOT = Path(__file__).resolve().parents[1]
PLAN = ROOT / "configs/competitive-research.json"
SPEC = json.loads(PLAN.read_bytes())
OUT = ROOT / SPEC["directory"]


def digest(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def write(path: Path, data: dict) -> None:
    with path.open("x", encoding="utf8") as file:
        json.dump(data, file, indent=2, allow_nan=False)


def save(data: dict) -> None:
    tmp = OUT / "next.json"
    write(tmp, data)
    tmp.replace(OUT / "ledger.json")


def size(path: Path) -> int:
    return sum(p.stat().st_size for p in path.rglob("*") if p.is_file())


def initialize() -> None:
    limits = SPEC["limits"]
    phases = SPEC["phases"]
    if (sum(v["seconds"] for v in phases.values()) != limits["seconds"] or
            sum(v["limit"] for v in phases.values()) != limits["games"] or
            any(p["games"] > p["limit"] for p in phases.values())):
        raise ValueError("Allocation mismatch")
    OUT.mkdir(exist_ok=False)
    (OUT / "jobs").mkdir()
    (OUT / PLAN.name).write_bytes(PLAN.read_bytes())
    save(dict(version=SPEC["version"], plan=digest(PLAN), gpu_seconds=0, external_data_bytes=0,
              phases={k:dict(planned=p["games"], reserved=p["games"], requested=0,
                             never_started=p["games"], completed=0, elapsed=0.,
                             remaining_seconds=p["seconds"], limit=p["limit"])
                      for k, p in phases.items()}, jobs={}, remaining_games=limits["games"],
              remaining_seconds=limits["seconds"]))


@contextmanager
def exclusive():
    lock = OUT / "supervisor.lock"
    with lock.open("x") as f:
        f.write(str(os.getpid()))
    try:
        yield
    finally:
        lock.unlink()


def stop(proc: subprocess.Popen) -> None:
    try:
        parent = psutil.Process(proc.pid)
        group = list(reversed(parent.children(recursive=True))) + [parent]
        for member in group:
            try:
                member.terminate()
            except psutil.NoSuchProcess:
                pass
        _, live = psutil.wait_procs(group, timeout=4)
        for member in live:
            member.kill()
        proc.wait(timeout=4)
    except psutil.NoSuchProcess:
        pass


def reconcile(directory: Path, entry: dict, *, prior: Path | None = None) -> None:
    directories = (directory,) if prior is None else (prior, directory)
    lines = [line for d in directories if (d/"requests.jsonl").exists()
             for line in (d/"requests.jsonl").read_text().splitlines()]
    entry.update(requested=len(lines), never_started=entry["reserved"]-len(lines))
    requests = {(r["cell"], r["match"]) for r in map(json.loads, lines)}
    if len(requests) != len(lines) or len(requests) > entry["reserved"]:
        raise ValueError("Duplicate or over-budget dispatch")
    rows, audited, quarantine = {}, set(), set()
    pre_dispatch = 0
    for path in (p for d in directories for p in d.glob("*/battles.jsonl")):
        cell = path.parent.name
        for row in map(json.loads, path.read_text().splitlines()):
            key = cell, row["match"]
            if row["status"] == "not_started":
                continue
            if key not in requests:
                # A setup or request-guard exception produces a runner crash row
                # before battle_against. It cannot satisfy a different dispatch.
                if row["status"] not in {"crash", "cancelled"} or row["winner"] is not None:
                    raise ValueError("Battle outcome without dispatch")
                pre_dispatch += 1
                continue
            if key in rows:
                raise ValueError("Repeated battle outcome")
            rows[key] = row
        # A later failure may prevent metrics.json even after verified cells.
        audit = directory / f"{cell}.json"
        if not audit.exists() and prior is not None:
            audit = prior / f"{cell}.json"
        if audit.is_file():
            result = json.loads(audit.read_bytes())["audit"]["competition"]
            excluded = {(cell, i) for i in result["excluded_clause_turn_mismatch"]}
            complete = {k for k,r in rows.items() if k[0] == cell and r["status"] == "completed"}
            if (not excluded <= complete or any(rows[k]["winner"] != "draw" for k in excluded)
                    or len(complete - excluded) != result["verified_terminals"]):
                raise ValueError("Cell terminal audit mismatch")
            audited.update(complete - excluded)
            quarantine.update(excluded)
    counts = Counter(r["status"] for r in rows.values())
    entry.update(completed=counts["completed"], draws=sum(r["winner"] == "draw" for r in rows.values()),
                 pre_dispatch_failures=pre_dispatch, quarantined=len(quarantine),
                 scored=len(audited), scored_draws=sum(rows[k]["winner"] == "draw" for k in audited),
                 unaudited_completed=counts["completed"]-len(audited)-len(quarantine),
                 caps=counts["truncated"], timeouts=counts["timeout"], crashes=counts["crash"],
                 cancellations=counts["cancelled"], missing=len(requests - rows.keys()),
                 excluded=len(requests)-len(audited),
                 unknown_labels=sum(r.get("labels", {}).get("unknown_intended_choices", 0) for r in rows.values()))
    if (directory/"metrics.json").is_file():
        report = json.loads((directory/"metrics.json").read_bytes())
        if report["excluded_terminals"] != len(quarantine) or entry["unaudited_completed"]:
            raise ValueError("Phase terminal audit mismatch")


def supervise(phase: str, name: str, limit: int, args: list[str]) -> None:
    start = time.monotonic()
    data = json.loads((OUT / "ledger.json").read_bytes())
    if data["plan"] != digest(PLAN) or data["plan"] != digest(OUT/PLAN.name):
        raise ValueError("Budget changed")
    entry = data["phases"][phase]
    key = phase + "-" + name
    if not name.replace("-", "").isalnum() or key in data["jobs"]:
        raise ValueError("Use a fresh, single-use job ID")
    if any(j["state"] == "running" for j in data["jobs"].values()):
        raise ValueError("Unclosed job, automatic resume prohibited")
    if limit < 40 or limit > entry["remaining_seconds"]:
        raise ValueError("Insufficient allocation")
    if name == "collect":
        if args or not entry["planned"] or (OUT/phase).exists():
            raise ValueError("Consumed or invalid phase")
        args = ["-m", "battlemind.comparison", phase]
    elif name == "balance":
        if (args or phase != "4b" or limit > 1200 or (OUT/"4b-balance").exists()
                or data["jobs"]["4b-collect"]["state"] != "failed"
                or entry["requested"] != 432 or entry["never_started"] != 144):
            raise ValueError("Only the six unrequested 4B cells are permitted")
        args = ["-m", "battlemind.comparison", "4b", "--balance"]
    elif not args:
        raise ValueError("Missing offline command")
    log = OUT / "jobs" / (key + ".txt")
    job = data["jobs"][key] = dict(command=args, limit=limit, state="running",
                                    supervisor=digest(Path(__file__)), phase=phase)
    if name == "balance":
        job["prior_counts"] = dict(entry)
    save(data)
    reserve = SPEC["reserves"]
    deadline = start + limit - reserve["shutdown_seconds"]
    cap = SPEC["limits"]["persistent_bytes"] - reserve["storage_bytes"]
    proc, cpu, peak = None, {}, 0
    try:
        previous_bytes = size(OUT)
        if previous_bytes >= cap or deadline <= time.monotonic():
            raise TimeoutError("Insufficient storage or time")
        env = dict(os.environ, BM_COMPARE_DEADLINE=str(deadline), BM_COMPARE_JOB=key)
        with log.open("x", encoding="utf8") as stream:
            proc = subprocess.Popen([sys.executable, "-B", *args], env=env, cwd=ROOT,
                                    stdout=stream, stderr=subprocess.STDOUT)
            parent = psutil.Process(proc.pid)
            last_size = start
            while proc.poll() is None:
                now = time.monotonic()
                if now >= deadline:
                    raise TimeoutError("Job deadline with cleanup reserve")
                if now-last_size > 15:
                    if size(OUT) >= cap:
                        raise RuntimeError("Generated storage guard")
                    last_size = now
                try:
                    rss = 0
                    for member in [parent] + parent.children(recursive=True):
                        cpu[(member.pid, member.create_time())] = sum(member.cpu_times()[:2])
                        rss += member.memory_info().rss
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
        if proc is not None and proc.poll() is None:
            stop(proc)
        accounting_error = None
        if name in ("collect","balance"):
            try:
                if name == "balance":
                    reconcile(OUT/"4b-balance", entry, prior=OUT/"4b")
                else:
                    reconcile(OUT/phase, entry)
            except Exception as exc:
                # Preserve the stopped job and its elapsed time even on torn journals.
                job.update(state="failed", accounting_error=repr(exc))
                accounting_error = exc
        used = size(OUT)
        elapsed = time.monotonic()-start
        job.update(seconds=elapsed, sampled_cpu_seconds=sum(cpu.values()), peak_tree_rss=peak,
                   overrun=max(0., elapsed-limit), log_sha256=digest(log) if log.exists() else None)
        entry["elapsed"] += elapsed
        entry["remaining_seconds"] -= elapsed
        data.update(remaining_games=SPEC["limits"]["games"]-sum(p["requested"] for p in data["phases"].values()),
                    remaining_seconds=data["remaining_seconds"]-elapsed, generated_bytes=used,
                    remaining_bytes=SPEC["limits"]["persistent_bytes"]-used)
        save(data)
        print(key, job, entry)
        if accounting_error is not None and "error" not in job:
            raise accounting_error


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("phase", choices=["init", *SPEC["phases"]])
    parser.add_argument("name", nargs="?")
    parser.add_argument("seconds", nargs="?", type=int)
    parser.add_argument("command", nargs=argparse.REMAINDER)
    opts = parser.parse_args()
    if opts.phase == "init":
        initialize()
    else:
        with exclusive():
            supervise(opts.phase, opts.name, opts.seconds, opts.command)


if __name__ == "__main__":
    main()
