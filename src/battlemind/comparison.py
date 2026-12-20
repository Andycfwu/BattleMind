"""One fixed, preallocated Gen 1 benchmark. Run via diagnostics/competitive_budget.py."""
import argparse
import asyncio
from collections import Counter
from dataclasses import asdict, replace
import json
import os
from pathlib import Path
import time

import psutil

from .battle_patterns import analyze_match
from .comparison_stats import metrics, summarize
from .competitive import GUIDED, load_models
from .dataset import load_predictor
from .environment import ROOT, inspect_server, sha256, source_manifest
from .labels import read_jsonl
from .learned_policy import load_checkpoint
from .prediction_report import audit_predictions
from .runner import RunConfig, run

PLAN = ROOT/"configs/competitive-research.json"
BUDGET = json.loads(PLAN.read_bytes())
HOME = ROOT/BUDGET["directory"]


def write(path: Path, data) -> None:
    with path.open("x", encoding="utf8") as stream:
        json.dump(data, stream, allow_nan=False, indent=2)


def schedule(spec: dict):
    base = RunConfig(**json.loads((ROOT/"configs/competitive.json").read_bytes()))
    if (base.format,base.concurrency,base.battles,base.port,base.run_timeout,base.timeout,base.turn_cap) != (
            "gen1ou",1,24,8000,600,60,300):
        raise ValueError("Changed comparison settings")
    for cycle in range(spec["cycles"]):
        for pack, path in BUDGET["teams"].items():
            teams = tuple(json.loads((ROOT/path).read_bytes())["teams"])
            if len(set(teams)) != 4 or len(teams) != 4:
                raise ValueError("Expected four different teams")
            for opponent in BUDGET["opponents"]:
                v5 = opponent == "learned-score"
                for arm in spec["agents"][::(-1)**cycle]:
                    config = replace(base, teams=teams, agent_a=arm, agent_b=opponent,
                        seed=spec["seed"]+cycle, predictor="models/v4-supervised.json" if v5 else None,
                        checkpoint_b="runs/v5-acceptance/selected.json" if v5 else None)
                    config.validate()
                    yield f"{cycle}-{pack}-{opponent}-{arm}", pack, cycle, config


def ensure_closed(port: int) -> None:
    for connection in psutil.net_connections(kind="tcp"):
        if connection.status == psutil.CONN_LISTEN and connection.laddr.port == port:
            raise RuntimeError(f"Listener on {port}")


def inputs(spec: dict) -> tuple[dict, set[str]]:
    references = BUDGET["references"]
    if any(sha256(ROOT/p) != h for p,h in references.items()):
        raise ValueError("Frozen reference changed")
    _, bundle = load_predictor(ROOT/"models/v4-supervised.json")
    load_checkpoint(ROOT/"runs/v5-acceptance/selected.json", bundle)
    models, provenance = load_models(spec["agents"])
    if set(GUIDED).intersection(spec["agents"]):
        oracle = json.loads((HOME/"oracle1.json").read_bytes())
        if (sha256(HOME/"oracle1.json") != "52e6f86700cc3d6806ed013fa743a0691ae6039ceaa2419e60cc8ce9ea9a8838"
                or not oracle["ok"] or oracle["compared"] != 1264
                or any(sha256(ROOT/p) != h for p,h in oracle["sha256"].items())
                or any(sha256(ROOT/".local/pokemon-showdown"/p) != h
                       for p,h in oracle["engine_sha256"].items())):
            raise ValueError("Incompatible neutral profile verification")
        provenance["oracle_sha256"] = sha256(HOME/"oracle1.json")
    if set(GUIDED[2:]).intersection(spec["agents"]):
        from .move_belief import CATALOG
        extra = HOME/"oracle-hidden.json"
        proof = json.loads(extra.read_bytes())
        catalog = json.loads((HOME/"move-support.json").read_bytes())
        fit = json.loads((HOME/"moves-fit.json").read_bytes())["source"]
        if (sha256(extra) != "77716047796a327850d16ca507111d03ee1a6789963f825056c353be6508e9a7"
                or proof["catalog"] != CATALOG or proof["profile"] != sha256(ROOT/"src/battlemind/damage.py")
                or proof["verifier"] != sha256(ROOT/"diagnostics/check_hidden_tactics.py")
                or proof["oracle"] != sha256(ROOT/"diagnostics/tactical_oracle.cjs")
                or catalog["source"] != sha256(ROOT/"diagnostics/move_support.cjs")
                or catalog["validator"] != sha256(ROOT/".local/pokemon-showdown/dist/sim/team-validator.js")
                or fit["extractor"] != sha256(ROOT/"diagnostics/prepare_move_beliefs.py")
                or fit["archive_parser"] != sha256(ROOT/"src/battlemind/event_archive.py")
                or fit["public_parser"] != sha256(ROOT/"src/battlemind/public_events.py")):
            raise ValueError("Incompatible hidden attack evidence")
        provenance["hidden_checks_sha256"] = sha256(extra)
    return dict(provenance=provenance, references=references), set(models.encoder.entity)


def sources(phase: str) -> dict:
    files = ["diagnostics/competitive_budget.py", "docs/COMPETITIVE-RESEARCH.md"]
    if phase != "3e":
        files.append(f"docs/COMPETITIVE-{phase.upper()}-PLAN.md")
    if phase == "4b":
        files.append("docs/COMPETITIVE-4B-CLEANUP.md")
    if phase in ("4c","final"):
        files += ["diagnostics/"+name for name in ("build_move_support.py","move_support.cjs",
                  "prepare_move_beliefs.py","check_hidden_tactics.py","belief_evaluation.py",
                  "value_transfer.py","competition_summary.py")]
    return {**source_manifest(), **{f:sha256(ROOT/f) for f in files}}


def inventory(path: Path) -> dict:
    return {p.relative_to(path).as_posix():sha256(p) for p in path.rglob("*")
            if p.is_file() and p != path/"hashes.json"}


def verify_cell(path: Path, config: RunConfig, source: dict, vocab: set[str],
                pack: str, cycle: int, *, known_close=None) -> tuple[list,dict]:
    meta = json.loads((path/"run.json").read_bytes())
    if meta["config"] != json.loads(json.dumps(asdict(config))) or meta["code_sha256"] != source:
        raise ValueError("Changed settings")
    if any(sha256(Path(t["path"])) != t["sha256"] for t in meta["environment"]["teams"]):
        raise ValueError("Team hash mismatch")
    for ref, key in ((config.predictor,"predictor"), (config.checkpoint_b,"policy_checkpoints")):
        if ref:
            info = meta[key]["b"] if key == "policy_checkpoints" else meta[key]
            if BUDGET["references"][ref] != info["sha256"] or info["evaluation_updates"]:
                raise ValueError("Unexpected reference weights")
    summary = json.loads((path/"summary.json").read_bytes())
    if (summary["invalid_action_incidents"] or summary["unexpected_client_warning_records"]
            or summary["server_crash_reports"] or summary["completed"]+summary["truncated"] != config.battles):
        raise ValueError(f"Incomplete block or operational failure at {path.name}")
    # Match-scoped terminal checks alone miss shutdown failures, unscoped
    # events and exceptions on capped games.
    from .reporting import known_gen1_warning
    events = read_jsonl(path/"events.jsonl")
    for event in events:
        if known_close is not None and event["kind"] == "adapter_exception" and known_close(path,event):
            continue
        if (event["kind"] not in {"submitted", "terminal", "client_log"}
                or event.get("match") not in range(config.battles)
                or event.get("player") not in {"a", "b"}
                or event["kind"] == "client_log" and not known_gen1_warning(event)):
            raise ValueError(f"Unexpected comparison event: {event['kind']}")
    audit = audit_predictions(path, quarantine_clauses=True)
    excluded = audit["competition"]["excluded_clause_turn_mismatch"]
    rows = read_jsonl(path/"decisions.jsonl")
    labels = read_jsonl(path/"privileged/labels.jsonl")
    sent = Counter((e["match"],e["player"],e["request_id"]) for e in events if e["kind"]=="submitted")
    attempted = Counter((r["match"],r["player"],r["observation"]["request_id"]) for r in rows)
    if sent != attempted or len(sent) != len(rows):
        raise ValueError("Incomplete or duplicate submission")
    games, roles = [], set()
    identity = sha256(path/"run.json")
    for b in read_jsonl(path/"battles.jsonl"):
        i = b["match"]
        roles.add((i//4, b["team_indices"]["a"], b["player_roles"]["a"]))
        if set(b["player_roles"].values()) != {"p1","p2"}:
            raise ValueError("Missing side")
        for side in "ab":
            journal = read_jsonl(path/f"privileged/attempts/{i:03d}-{side}.jsonl")
            if not journal or journal != [r for r in rows if r["match"]==i and r["player"]==side]:
                raise ValueError("Journal mismatch")
        choices = [r for r in rows if r["match"]==i and r["player"]=="a"]
        own = [r for r in labels if r["match"]==i and r["player"]=="a"]
        result = "clause_mismatch" if i in excluded else b["winner"] or b["status"]
        games.append(dict(agent=config.agent_a, opponent=config.agent_b, pack=pack, cycle=cycle,
            match=i, key=f"{identity}:{i}", engine=(b["engine_record"] or {}).get("sha256"),
            result=result, turns=b["turns"], **analyze_match(choices, own, vocab),
            ns=[r["policy_ns"] for r in choices]))
    if len(roles) != config.battles or audit["neural_decisions"] != sum(len(g["ns"]) for g in games):
        raise ValueError("Role or decision mismatch")
    if (Counter(g["result"] for g in games) != Counter(a=summary["a_wins"], b=summary["b_wins"],
            draw=summary["draws"]-len(excluded), truncated=summary["truncated"], clause_mismatch=len(excluded))):
        raise ValueError("Terminal count mismatch")
    result = dict(audit=audit, score=summarize(games), summary=summary)
    from .decision_audit import review
    beliefs = None
    if config.agent_a in GUIDED[2:]:
        from .move_belief import load
        beliefs = load()
    result["review"] = review([r for r in rows if r["player"]=="a"],beliefs)
    return games, result


def check_partition(games: list[dict], prior: list[dict]) -> None:
    for field in ("key","engine"):
        ids = [g[field] for g in games if g[field] is not None]
        if len(ids) != len(set(ids)) or set(ids).intersection(g[field] for g in prior):
            raise ValueError(f"Overlapping {field} identity")


async def collect(phase: str, *, balance: bool = False) -> None:
    if balance and phase != "4b":
        raise ValueError("No other phase allows a development repair")
    job = phase+("-balance" if balance else "-collect")
    ledger = json.loads((HOME/"ledger.json").read_bytes())
    if (os.environ.get("BM_COMPARE_JOB") != job or ledger["jobs"][job]["state"] != "running"
            or ledger["plan"] != sha256(PLAN) or not (HOME/"supervisor.lock").exists()):
        raise ValueError("Use the single-use budget supervisor")
    spec = BUDGET["phases"][phase]
    output = HOME/("4b-balance" if balance else phase)
    output.mkdir(exist_ok=False)
    start = time.monotonic()
    deadline = float(os.environ["BM_COMPARE_DEADLINE"])
    latest = deadline - BUDGET["reserves"]["report_seconds"]
    configs = list(schedule(spec))
    if sum(c.battles for _,_,_,c in configs) != spec["games"] or spec["games"] != ledger["phases"][phase]["reserved"]:
        raise ValueError("Schedule and reservation differ")
    ensure_closed(8000)
    pinned, vocab = inputs(spec)
    all_teams = sorted({ROOT/t for _,_,_,c in configs for t in c.teams})
    environment = inspect_server(ROOT/configs[0][-1].showdown, all_teams, 8000)
    source = source_manifest()
    frozen = sources(phase)
    prior = []
    for p in HOME.glob("*/games.json"):
        if sha256(p) != json.loads((p.parent/"hashes.json").read_bytes())[p.name]:
            raise ValueError("Earlier phase game index changed")
        prior.extend(json.loads(p.read_bytes()))
    extra = {}
    if balance:
        from .balance_4b import recover, check_original, INVENTORY, STOPPED
        extra = dict(prior_inventory=INVENTORY, stopped_ledger=STOPPED, prior_requests=432)
    write(output/"freeze.json", dict(phase=phase, budget=BUDGET, inputs=pinned, source=frozen, **extra,
            environment=environment, configs={k:asdict(c) for k,_,_,c in configs}, prior_games=len(prior)))
    games, requested = [], 0
    try:
        if balance:
            games, configs = recover(HOME,configs,frozen,pinned,vocab,source,output)
            check_partition(games,prior)
            requested = len(games)
            if requested != ledger["phases"][phase]["requested"]:
                raise ValueError("Changed prior allocation")
        with (output/"requests.jsonl").open("x", encoding="utf8") as calls:
            for name, pack, cycle, config in configs:
                if time.monotonic()+150 > latest:
                    raise TimeoutError("Insufficient time to start a block")
                path = output/name
                offset = requested

                def request(index: int) -> None:
                    nonlocal requested
                    if (requested >= spec["games"] or requested != offset+index or
                            time.monotonic()+config.timeout+15 > latest):
                        raise RuntimeError("Game allocation or deadline")
                    calls.write(json.dumps(dict(cell=name, match=index, elapsed=time.monotonic()-start))+"\n")
                    calls.flush()
                    requested += 1

                try:
                    await run(config,path,start_server=True,on_request=request)
                finally:
                    ensure_closed(config.port)
                group, report = verify_cell(path, config, source, vocab, pack, cycle)
                if requested != offset+len(group):
                    raise ValueError("Request journal mismatch")
                games.extend(group)
                check_partition(games, prior)
                write(output/f"{name}.json", report)
                print("Audited", name, len(games), flush=True)
        if sources(phase) != frozen or inputs(spec)[0] != pinned:
            raise ValueError("Freeze mismatch")
        if balance:
            check_original(HOME/"4b", inventory)
        write(output/"games.json", games)
        write(output/"metrics.json", metrics(games, spec, BUDGET["bootstrap"]))
        write(output/"closure.json", dict(status="audited", requested=requested, cleanup=True,
              disjoint_with=len(prior), elapsed_before_hashes=time.monotonic()-start))
    except BaseException as error:
        write(output/"failure.json", dict(error=repr(error), requested=requested, audited=len(games)))
        raise
    finally:
        hashes = inventory(output)
        write(output/"hashes.json", hashes)
        if inventory(output) != hashes:
            raise ValueError("Artifact mismatch")
    print("Verified",len(hashes),"artifacts in",time.monotonic()-start,"seconds")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("phase", choices=["3e","4a","4b","4c","final"])
    parser.add_argument("--balance", action="store_true")
    args = parser.parse_args()
    asyncio.run(collect(args.phase,balance=args.balance))
