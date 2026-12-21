"""Phase 8C/D collection worker. Start only via diagnostics.transfer_budget."""
import asyncio
from collections import Counter
from dataclasses import asdict
import json
import os
from time import monotonic

import numpy as np

from battlemind.comparison import check_partition, ensure_closed, inventory, verify_cell
from battlemind.environment import ROOT, inspect_server, sha256, source_manifest
from battlemind.labels import read_jsonl
from battlemind.runner import run
from .campaign_audit import older, check_dispatch
from .competitive_budget import write
from .transfer_budget import OUT, PANEL, PLAN, GAMES, code
from .live_budget import launched_by, PANEL as OLD
from .live_parity import parity, inputs
from .transfer_results import report, ARMS, FOES, PACKS
from .live_compare import inspect_cell
from .transfer_panel import registered, schedule, teams
from .review_live import review
from battlemind.qualify import fingerprints
from .phase5_collect import verify_other
from .phase6_collect import packs
from .phase7_budget import OUT as PREVIOUS, read
from .phase7_data import prior_index, preflight


def qualify():
    engine = ROOT/".local/pokemon-showdown"
    old = [ROOT/x for team in packs().values() for x in team]
    new = [ROOT/x for x in teams()["transfer"]]
    if len(old) != 60 or len(new) != 4:
        raise ValueError("Incomplete roster comparison")
    all_teams = fingerprints(old+new, engine)["teams"]
    overlap = [max(len(set(x["roster"]) & set(y["roster"])) for y in all_teams[:60]) for x in all_teams[60:]]
    if len({tuple(x["roster"]) for x in all_teams}) != 64 or max(overlap) > 4:
        raise ValueError("Roster overlap")
    return dict(max_species=overlap, rosters=all_teams[60:], old=60)


def guard(count, end, reserve):
    if count >= GAMES or monotonic()+reserve >= end:
        raise RuntimeError("No remaining dispatch allowance")


def summary(games, counters, warnings):
    rows = [{k: g[k] for k in ("agent", "pack", "opponent", "match", "result", "turns")} for g in games]
    result = report(rows)
    timings = {}
    for arm in ARMS:
        ns = [n for g in games if g["agent"] == arm for n in g["ns"]]
        timings[arm] = np.percentile(np.array(ns)/1e6, [50, 95, 99]).tolist()
    return rows, dict(**result, decisions=counters, latency_ms=timings, known_warnings=warnings,
                      excluded_terminals=sum(g["result"] == "clause_mismatch" for g in games))


async def collect():
    start = monotonic()
    entry = read(OUT/"ledger.json")
    if (not launched_by(int(os.environ.get("BM_TRANSFER_PARENT", -1))) or entry["state"] != "running"
            or entry["code"] != code() or entry["reserved"] != GAMES or entry["requested"]
            or sha256(OUT/PLAN.name) != sha256(PLAN)):
        raise RuntimeError("Use the fresh Phase 8 supervisor")
    end = float(os.environ["BM_TRANSFER_END"])-90
    PANEL.mkdir(exist_ok=False)
    games, requested, warnings = [], 0, 0
    counters = {arm: Counter() for arm in ARMS}
    try:
        ensure_closed(8000)
        proof = parity(min(start+300, end))
        print("Parity", proof)
        fixed, vocab = preflight()
        review()
        roster = qualify()
        prior = prior_index()+read(PREVIOUS/"panel/games.json")+read(OLD/"games.json")
        runs, engines = older()
        source = source_manifest()
        with registered():
            plan = list(schedule())
            if (len(plan)*24 != GAMES or {(c.agent_a, k, f) for _, k, f, c in plan}
                    != {(a, p, f) for a in ARMS for p in PACKS for f in FOES}):
                raise ValueError('Schedule mismatch')
            configs = {k: asdict(c) for k, _, _, c in plan}
            paths = sorted({ROOT/p for _, _, _, cfg in plan for p in cfg.teams})
            if len(paths) != 8 or len(configs) != 16:
                raise ValueError("Expected two team packs")
            env = inspect_server(ROOT/plan[0][-1].showdown, paths, 8000)
            write(PANEL/"freeze.json", dict(configs=configs, roster=roster, parity=proof, environment=env, source=source,
                                          controls=fixed, previous=len(prior), code=code()))
            with (PANEL/"requests.jsonl").open("x", encoding="ascii") as stream:
                for name, pack, foe, cfg in plan:
                    guard(requested, end, 150)
                    if entry["code"] != code():
                        raise ValueError("Changed transfer code or roster")
                    path = PANEL/name
                    offset = requested

                    def dispatch(index):
                        nonlocal requested
                        guard(requested, end, cfg.timeout+15)
                        if index not in range(24) or requested != offset+index:
                            raise ValueError("Dispatch mismatch")
                        stream.write(json.dumps(dict(cell=name, match=index, elapsed=monotonic()-start))+"\n")
                        stream.flush()
                        requested += 1

                    print("Starting", name)
                    try:
                        await run(cfg, path, start_server=True, on_request=dispatch)
                    finally:
                        ensure_closed(cfg.port)
                    group, proof = verify_cell(path, cfg, source, vocab, pack, 0)
                    proof["reference_decisions"] = verify_other(path, cfg)
                    if (len(group) != 24 or requested != offset+24
                            or any(g["key"].split(":")[0] in runs or g["engine"] in engines for g in group)):
                        raise ValueError("Missing or historical battle")
                    games.extend(group)
                    check_partition(games, prior)
                    proof["search"] = inspect_cell(path, cfg, group)
                    counters[cfg.agent_a].update(proof["search"])
                    warnings += proof["summary"]["known_gen1_annotation_warnings"]
                    write(PANEL/(name+".json"), proof)
                    print("Audited", name, requested, "games")
        check_dispatch(configs, read_jsonl(PANEL/"requests.jsonl"))
        ensure_closed(8000)
        inputs()
        if code() != entry["code"] or source != source_manifest() or preflight()[0] != fixed:
            raise ValueError("Changed evaluation inputs")
        rows, result = summary(games, counters, warnings)
        write(PANEL/"games.json", games)
        write(PANEL/"schedule.json", rows)
        write(PANEL/"metrics.json", result)
        write(PANEL/"closure.json", dict(status="audited", requested=requested, cleanup=True,
                                         elapsed_before_hashing=monotonic()-start))
        hashes = inventory(PANEL)
        write(PANEL/"hashes.json", hashes)
        if hashes != inventory(PANEL):
            raise ValueError("Changed output files")
    except BaseException as exc:
        write(PANEL/"failure.json", dict(requested=requested, error=repr(exc)))
        raise


if __name__ == "__main__":
    asyncio.run(collect())
