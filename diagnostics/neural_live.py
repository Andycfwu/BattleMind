"""Single-use Phase 3D.1. No training and no benchmark launcher."""
import asyncio
from collections import Counter
from dataclasses import asdict
import json
import socket
import time

from battlemind.competitive import NAMES, load_models
from battlemind.environment import ROOT, inspect_server, sha256, source_manifest
from battlemind.labels import read_jsonl
from battlemind.prediction_report import audit_predictions
from battlemind.runner import RunConfig, run

OUT = ROOT/"runs/phase3d1-live-1"
TEAMS = ("configs/teams/qual-v1-1.txt", "configs/teams/qual-v1-3.txt")


def write(path, obj):
    with path.open("x", encoding="utf8") as file:
        json.dump(obj, file, indent=2, allow_nan=False)


def ensure_closed(port):
    with socket.socket() as sock:
        sock.settimeout(2)
        if not sock.connect_ex(("127.0.0.1",port)):
            raise RuntimeError("Listener on smoke port")


def verify(path, summary, config, source):
    metadata = json.loads((path/"run.json").read_bytes())
    if metadata["config"] != json.loads(json.dumps(asdict(config))) or metadata["code_sha256"] != source:
        raise ValueError("Changed settings")
    audit = audit_predictions(path)
    rows = read_jsonl(path/"decisions.jsonl")
    battles = read_jsonl(path/"battles.jsonl")
    events = read_jsonl(path/"events.jsonl")
    sent = Counter((e["match"],e["player"],e["request_id"]) for e in events if e["kind"]=="submitted")
    attempted = Counter((r["match"],r["player"],r["observation"]["request_id"]) for r in rows)
    if sent != attempted or len(sent) != len(rows):
        raise ValueError("Submission coverage")
    routes = Counter()
    changed = []
    roles = set()
    for b in battles:
        i = b["match"]
        if b["status"] != "completed":
            raise ValueError(f"Incomplete slot {i}")
        roles.add((b["team_indices"]["a"],b["player_roles"]["a"]))
        for side in "ab":
            journal = read_jsonl(path/f"privileged/attempts/{i:03d}-{side}.jsonl")
            if not journal or journal != [r for r in rows if r["match"]==i and r["player"]==side]:
                raise ValueError("Journal mismatch")
        arm = [r for r in rows if r["match"]==i and r["player"]=="a"]
        expected = "neural" if config.agent_a=="neural-3b" else config.agent_a
        if not any(r["policy_evaluation"]["route"]==expected for r in arm):
            raise ValueError("Expected neural path not exercised")
        for r in arm:
            ev = r["policy_evaluation"]
            routes[ev["route"]] += 1
            base = max(ev["base"], key=ev["base"].get)
            if base != ev["chosen_action"]:
                changed.append(dict(id=r["decision_id"],base=base,chosen=ev["chosen_action"]))
    if (len(roles)!=4 or summary["completed"]!=4 or summary["invalid_action_incidents"]
            or summary["unexpected_client_warning_records"] or summary["server_crash_reports"]):
        raise ValueError("Incomplete role coverage or operational failure")
    return dict(audit=audit,routes=routes,changed=changed,submissions=len(sent),cleanup=True,
                outcomes={k:summary[k] for k in ("a_wins","b_wins","draws","labels","resources")})


async def main():
    start = time.monotonic()
    OUT.mkdir(exist_ok=False)
    result = {"planned":12,"blocks":{},"status":"failed"}
    try:
        configs = [RunConfig(agent_a=n,agent_b="gen1-heuristic",teams=TEAMS,battles=4,
                             seed=3026,run_timeout=120) for n in NAMES]
        for config in configs:
            config.validate()
        ensure_closed(config.port)
        _, provenance = load_models(NAMES)
        environment = inspect_server(ROOT/config.showdown,[ROOT/t for t in TEAMS],config.port)
        source = source_manifest()
        write(OUT/"freeze.json",dict(configs=[asdict(c) for c in configs],models=provenance,
              environment=environment,source=source,driver=sha256(ROOT/"diagnostics/neural_live.py"),
              plan=sha256(ROOT/"docs/NEURAL-LIVE-PLAN.md")))
        for config in configs:
            if time.monotonic()-start > 420:
                raise TimeoutError("Insufficient block and shutdown reserve")
            path = OUT/config.agent_a
            write(OUT/(path.name+"-reservation.json"),dict(slots=4,elapsed=time.monotonic()-start))
            try:
                summary = await run(config,path,start_server=True)
            finally:
                ensure_closed(config.port)
            report = verify(path,summary,config,source)
            result["blocks"][path.name] = report
            write(OUT/(path.name+"-audit.json"),report)
            print(path.name,report["routes"],report["changed"],flush=True)
        if source_manifest()!=source or time.monotonic()-start > 580:
            raise ValueError("Source changed or insufficient final reserve")
        result["status"]="passed"
    except BaseException as exc:
        result["error"]=repr(exc)
        raise
    finally:
        result["seconds_before_hashing"]=time.monotonic()-start
        write(OUT/"result.json",result)
        write(OUT/"hashes.json",{p.relative_to(OUT).as_posix():sha256(p)
                                 for p in OUT.rglob("*") if p.is_file()})
        print(result["status"],time.monotonic()-start,flush=True)


if __name__ == "__main__":
    asyncio.run(main())
