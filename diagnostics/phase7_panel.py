"""Fresh frozen tactical observer panel. These games only supply decision snapshots."""
import asyncio
from dataclasses import asdict
import json
import os
import time

from battlemind.comparison import check_partition, ensure_closed, inventory, verify_cell, write
from battlemind.comparison_stats import summarize
from battlemind.environment import ROOT, inspect_server, sha256, source_manifest
from battlemind.labels import read_jsonl
from battlemind.planning.switching import load
from battlemind.runner import run
from .campaign_audit import check_dispatch, older
from .phase5_collect import verify_other
from .phase6_collect import schedule
from .phase7_budget import CAP, OUT, SPEC, authorized, read
from .phase7_data import preflight, prior_index, sources


def check_inputs(ledger):
    fixed, vocab = preflight()
    folder = OUT / "learn"
    digest = ledger["jobs"]["learn"]["inventory"]
    load(folder, digest)
    freeze = read(folder / "freeze.json")
    if freeze["controls"] != fixed or freeze["source"] != sources() or freeze["frozen"] != ledger["frozen"]:
        raise ValueError("Changed pre-collection inputs")
    return fixed, vocab, digest


def guard(requested, maximum, latest, reserve):
    if requested >= maximum or time.monotonic() + reserve >= latest:
        raise RuntimeError("Insufficient slots or time for another dispatch")


async def collect():
    start = time.monotonic()
    ledger = authorized("panel")
    folder = OUT / "panel"
    folder.mkdir(exist_ok=False)
    spec = SPEC["phases"]["panel"]
    latest = float(os.environ["BM_SWITCH_DEADLINE"]) - CAP["report"]
    games, requested = [], 0
    try:
        ensure_closed(8000)
        cells = list(schedule(spec))
        configs = {k: asdict(c) for k, _, _, c in cells}
        if len(configs) != len(cells) or len(cells) * 24 != ledger["phases"]["panel"]["reserved"]:
            raise ValueError("Wrong panel allocation")
        fixed, vocab, trained = check_inputs(ledger)
        code = sources()
        prior = prior_index()
        old_runs, old_engines = older()
        paths = sorted({ROOT / p for _, _, _, cfg in cells for p in cfg.teams})
        if len(paths) != 12:
            raise ValueError("Expected three development packs")
        proof = inspect_server(ROOT / cells[0][-1].showdown, paths, 8000)
        source = source_manifest()
        write(folder / "freeze.json", dict(controls=fixed, training=trained, frozen=ledger["frozen"],
              configs=configs, previous_games=len(prior), source=code, environment=proof))
        with (folder / "requests.jsonl").open("x", encoding="utf8") as stream:
            for name, pack, cycle, config in cells:
                guard(requested, spec["games"], latest, 150)
                path = folder / name
                offset = requested

                def request(index):
                    nonlocal requested
                    guard(requested, spec["games"], latest, config.timeout + 15)
                    if index not in range(24) or requested != offset + index:
                        raise ValueError("Unexpected dispatch order")
                    event = dict(cell=name, match=index, elapsed=time.monotonic() - start)
                    stream.write(json.dumps(event) + "\n")
                    stream.flush()
                    requested += 1

                try:
                    await run(config, path, start_server=True, on_request=request)
                finally:
                    ensure_closed(config.port)
                block, report = verify_cell(path, config, source, vocab, pack, cycle)
                reference = report["reference_decisions"] = verify_other(path, config)
                if config.agent_b == "learned-score" and reference != report["audit"]["prediction_decisions"]:
                    raise ValueError("Missing V5 decision")
                if (len(block) != 24 or requested != offset + len(block)
                        or any(g["key"].split(":")[0] in old_runs or g["engine"] in old_engines for g in block)):
                    raise ValueError("Duplicate or missing games")
                games.extend(block)
                check_partition(games, prior)
                write(folder / (name + ".json"), report)
                print("Audited", name, len(games), "games")
        check_dispatch(configs, read_jsonl(folder / "requests.jsonl"))
        if (code != sources() or check_inputs(ledger)[0] != fixed
                or sha256(OUT / "learn/hashes.json") != trained):
            raise ValueError("Changed collection freeze")
        ensure_closed(8000)
        write(folder / "games.json", games)
        write(folder / "metrics.json", dict(observer=summarize(games),
              by_opponent={k: summarize([g for g in games if g["opponent"] == k]) for k in spec["opponents"]},
              excluded_terminals=sum(g["result"] == "clause_mismatch" for g in games)))
        write(folder / "closure.json", dict(status="audited", requested=requested, cleanup=True,
              previous_games=len(prior), elapsed_before_hashing=time.monotonic() - start))
    except BaseException as exc:
        write(folder / "failure.json", dict(requested=requested, audited=len(games), error=repr(exc)))
        raise
    finally:
        hashes = inventory(folder)
        write(folder / "hashes.json", hashes)
        if hashes != inventory(folder):
            raise ValueError("Changed panel files")


if __name__ == "__main__":
    asyncio.run(collect())
