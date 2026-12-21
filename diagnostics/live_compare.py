"""Phase 8A/B collection worker. Start only via diagnostics.live_budget."""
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
from .live_budget import OUT, PANEL, PLAN, GAMES, code, launched_by
from .live_parity import parity, inputs
from .live_results import ARMS, PACKS, FOES, report
from .live_search import VALUE, METHODS, registered
from .phase5_collect import verify_other
from .phase6_collect import schedule
from .phase7_budget import OUT as PREVIOUS, read
from .phase7_data import prior_index, preflight


def cells():
    spec = dict(agents=ARMS[::-1], packs=PACKS, opponents=FOES, cycles=1, seed=8100)
    rows = list(schedule(spec))
    if len({name for name, *_ in rows}) != 12 or sum(r[-1].battles for r in rows) != GAMES:
        raise ValueError("Invalid Phase 8 schedule")
    return rows


def guard(count, end, reserve):
    if count >= GAMES or monotonic()+reserve >= end:
        raise RuntimeError("No remaining dispatch allowance")


def inspect_cell(path, config, block):
    stats = Counter()
    for row in read_jsonl(path/"decisions.jsonl"):
        if row["player"] != "a":
            continue
        stats["requests"] += 1
        if config.agent_a not in METHODS:
            continue
        d = row["policy_evaluation"]
        if (d["method"] != config.agent_a or d["planning"]["nodes"] > 15 or row["policy_ns"] >= 2_000_000_000
                or bool(d["action_values"]) != (config.agent_a == VALUE and d["budget"] in ("light", "broad"))):
            raise ValueError("Incorrect scoring method, model output or latency")
        stats[d["budget"]] += 1
        stats["nodes"] += d["planning"]["nodes"]
        stats["vs_tactical"] += d["planning"]["tactical"] != row["chosen_action"]
        stats["vs_half"] += d["half_choice"] != row["chosen_action"]
        stats["q_calls"] += bool(d["action_values"])
    if stats["requests"] != sum(len(g["ns"]) for g in block):
        raise ValueError("Missing inference records")
    return stats


def summary(games, counters, warnings):
    rows = [{k: g[k] for k in ("agent", "pack", "opponent", "match", "result", "turns")} for g in games]
    result = report(rows)
    timings = {}
    for arm in ARMS:
        ns = [n for g in games if g["agent"] == arm for n in g["ns"]]
        timings[arm] = np.percentile(np.array(ns)/1e6, [50, 95, 99]).tolist()
    recommend = (all(v["clears"] for k, v in result["contrasts"].items() if k.startswith(VALUE))
                 and all(v["scored"]/v["requested"] >= .99 for v in result["overall"].values())
                 and timings[VALUE][1] < 25)
    return rows, dict(**result, decisions=counters, latency_ms=timings, known_warnings=warnings,
                      confirm=bool(recommend), excluded_terminals=sum(g["result"] == "clause_mismatch" for g in games))


async def collect():
    start = monotonic()
    entry = read(OUT/"ledger.json")
    if (not launched_by(int(os.environ.get("BM_LIVE_PARENT", -1))) or entry["state"] != "running"
            or entry["code"] != code() or entry["reserved"] != GAMES or entry["requested"]
            or sha256(OUT/PLAN.name) != sha256(PLAN)):
        raise RuntimeError("Use the fresh Phase 8 supervisor")
    end = float(os.environ["BM_LIVE_END"])-90
    PANEL.mkdir(exist_ok=False)
    games, requested, warnings = [], 0, 0
    counters = {arm: Counter() for arm in ARMS}
    try:
        ensure_closed(8000)
        proof = parity(min(start+300, end))
        print("Parity", proof)
        fixed, vocab = preflight()
        prior = prior_index()+read(PREVIOUS/"panel/games.json")
        runs, engines = older()
        source = source_manifest()
        with registered():
            plan = cells()
            configs = {k: asdict(c) for k, _, _, c in plan}
            paths = sorted({ROOT/p for _, _, _, cfg in plan for p in cfg.teams})
            if len(paths) != 8:
                raise ValueError("Expected two team packs")
            env = inspect_server(ROOT/plan[0][-1].showdown, paths, 8000)
            write(PANEL/"freeze.json", dict(configs=configs, parity=proof, environment=env, source=source,
                                          controls=fixed, previous=len(prior), code=code()))
            with (PANEL/"requests.jsonl").open("x", encoding="ascii") as stream:
                for name, pack, cycle, cfg in plan:
                    guard(requested, end, 150)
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
                    group, proof = verify_cell(path, cfg, source, vocab, pack, cycle)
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
