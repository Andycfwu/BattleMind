"""Loopback startup qualification. No player or battle entry point."""
import asyncio
import json
from pathlib import Path
from time import monotonic

from battlemind.environment import ROOT, inspect_server, sha256
from ..counterplay.budget import read, save
from .server import PORT, STARTUP, Room, ensure_closed, validate

HOME = ROOT/"runs/readiness-9b1-1"
PLAN = ROOT/"docs/PHASE-9B1-READINESS.md"
ENGINE = ROOT/".local/pokemon-showdown"
COUNT, LIMIT, RESERVE = 48,180,15


def pins():
    paths = [PLAN, Path(__file__), Path(__file__).with_name("server.py"),
             ROOT/"diagnostics/throughput/server.py", ROOT/"diagnostics/counterplay/budget.py",
             ROOT/"src/battlemind/environment.py", ROOT/"src/battlemind/comparison.py",
             ROOT/"configs/showdown.config.js", ROOT/"requirements.lock", ROOT/"configs/versions.json",
             ROOT/"scripts/inspect-server.cjs", ROOT/"scripts/env.ps1", ENGINE/"config/config.js",
             ENGINE/"dist/server/sockets.js", ENGINE/"dist/server/users.js", ENGINE/"pokemon-showdown"]
    return {p.relative_to(ROOT).as_posix():sha256(p) for p in paths}


def runtime():
    teams = read(ROOT/"configs/competitive.json")["teams"]
    return inspect_server(ENGINE,[ROOT/p for p in teams],PORT)["versions"]


def audit(folder, count):
    traces = []
    hashes = {}
    for i in range(count):
        path = folder/f"start{i:03d}"
        record = read(path/"startup.json")
        validate(record)
        if "CRASH:" in (path/"server.log").read_text(encoding="utf8"):
            raise ValueError("Server crash")
        traces.append(record["trace"])
        for name in ("startup.json","server.log"):
            hashes[f"{path.name}/{name}"] = sha256(path/name)
    if len(list(folder.glob("start*")))!=count or any(folder.rglob("*.jsonl")):
        raise ValueError("Unexpected startup or journal")
    durations = [sum(s["seconds"] for s in t[:-1]) for t in traces]
    return dict(hashes=hashes,mean=sum(durations)/count,maximum=max(durations),
                p95=sorted(durations)[(95*count-1)//100])


def verify():
    record = read(HOME/"ledger.json")
    if (record["state"]!="passed" or record["started"]!=COUNT or record["passed"]!=COUNT
            or record["games"]!=0 or record["seconds"]>LIMIT or not record["closed"]
            or record["source"]!=pins() or record["versions"]!=runtime()
            or record["result"]!=audit(HOME,COUNT)):
        raise ValueError("Readiness evidence changed or incomplete")


async def probe():
    start = monotonic()
    HOME.mkdir(exist_ok=False)
    ledger = dict(state="running",started=0,passed=0,games=0,limit=LIMIT,closed=False,
                  source=pins(),planned=COUNT)
    save(ledger,HOME)
    try:
        ledger["versions"] = runtime()
        for i in range(COUNT):
            if monotonic()-start+STARTUP+RESERVE>=LIMIT:
                raise TimeoutError("Insufficient startup reserve")
            ledger["started"] += 1
            save(ledger,HOME)
            path = HOME/f"start{i:03d}"
            async with Room(ENGINE,PORT,path/"server.log") as room:
                await room.confirm(PORT)
            if room.process.poll() is None:
                raise RuntimeError("Process survived cleanup")
            validate(read(path/"startup.json"))
            ledger["passed"] += 1
            if (i+1)%8==0:
                print(i+1,"verified",round(monotonic()-start,2),"s")
        ledger["result"] = audit(HOME,COUNT)
        if ledger["source"]!=pins() or monotonic()-start>=LIMIT-RESERVE:
            raise RuntimeError("Inputs or budget changed")
        ledger["state"]="passed"
    except BaseException as exc:
        ledger.update(state="failed",error=repr(exc))
        raise
    finally:
        try:
            ensure_closed(PORT)
            ledger["closed"]=True
        finally:
            ledger["seconds"]=monotonic()-start
            if not ledger["closed"] or ledger["seconds"]>LIMIT:
                ledger["state"]="failed"
            save(ledger,HOME)
    if ledger["state"]!="passed":
        raise RuntimeError("Readiness failed")
    print(json.dumps({k:v for k,v in ledger["result"].items() if k!="hashes"}))


if __name__=="__main__":
    asyncio.run(probe())
