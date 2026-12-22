"""Paired full audits on the retained pilot. No server, dispatch or fitting."""
import argparse
from contextlib import nullcontext
from dataclasses import asdict
import json
from pathlib import Path
from time import monotonic
from unittest.mock import patch

import numpy as np
import torch

from battlemind.comparison import inventory, source_manifest
from ..counterplay import evidence
from ..counterplay.budget import LIMITS, ROOT, digest, read, write
from ..counterplay.panel import schedule
from ..counterplay.player import Player, registered
from ..phase7_data import preflight
from ..reports.counterplay_cost import checked, LEDGER, PANEL
from .fast import closed_journal, inference

HERE = Path(__file__).parent
TARGET = min((t-r-30)/(n/24*1.2) for k,(n,t,r) in LIMITS.items() if k in ("9b","9c"))


def verify():
    cells = schedule("9a")
    source = source_manifest()
    if (checked() != json.loads(json.dumps([asdict(c) for c in cells]))
            or inventory(PANEL) != read(PANEL/"hashes.json")
            or source != read(PANEL/"freeze.json")["source"]):
        raise ValueError("Pilot input drift")
    return cells, source


def measure(cell, source, vocab, fast):
    folder = PANEL/cell.name
    receipt = read(PANEL/(cell.name+".json"))
    receipt.pop("seconds")
    timings = []
    original = Player.act

    def timed(self, obs):
        start = monotonic()
        result = original(self, obs)
        timings.append(monotonic()-start)
        return result

    start = monotonic()
    with registered(cell.config), patch.object(Player,"act",timed):
        with inference() if fast else nullcontext(), closed_journal(folder) if fast else nullcontext():
            rows, proof = evidence.audit(folder,cell,source,vocab)
    elapsed = monotonic()-start
    if (proof != receipt or len(timings)!=proof["audit"]["neural_decisions"]
            or rows != [r for r in read(PANEL/"games.json") if r["pack"]==cell.pack and r["foe"]==cell.config.agent_b]):
        raise ValueError("Changed replay or audit")
    return dict(audit=elapsed, policy=sum(timings), count=len(timings), other=proof["other"],
                hits=sum(bool(r["trial"]) for r in rows)), timings


def estimate(blocks, p95):
    # Use only the measured paired savings. Charge the entire non-policy change
    # to audit, plus a second actor setup for the live pass.
    delta = sum(b["base"]["audit"]-b["fast"]["audit"] for b in blocks)
    policy = sum(b["base"]["policy"]-b["fast"]["policy"] for b in blocks)
    baseline = sum(b["original"] for b in blocks)
    projected = (baseline-delta-policy)/len(blocks)
    return dict(audit_saved=delta, policy_saved=policy, projected_without_setup=projected,
                faster=delta>0 and policy>0, p95_ms=p95, target=TARGET)


def run(output):
    output.mkdir(exist_ok=False)
    start = monotonic()
    torch.set_num_threads(1)
    torch.use_deterministic_algorithms(True)
    cells, source = verify()
    _,vocab = preflight()
    old = read(PANEL.parent/"report.json")["summary"]["cell_seconds"]
    blocks, latency = [], {"base":[], "fast":[]}
    for i,cell in enumerate(cells):
        row = dict(cell=cell.name,original=old[i])
        for fast in (bool(i%2),not i%2):
            if monotonic()-start>540:
                raise TimeoutError("Offline profiling limit")
            name = "fast" if fast else "base"
            row[name], times = measure(cell,source,vocab,fast)
            latency[name].extend(times)
            print(cell.name,name,row[name],flush=True)
        write(output/(cell.name+".json"),row)
        blocks.append(row)
    verify()
    for name in latency:
        if tuple(sum(b[name][k] for b in blocks) for k in ("count","other","hits"))!=(5944,6073,173):
            raise ValueError("Incomplete trace coverage")
    result = estimate(blocks,{k:float(np.percentile(v,95)*1000) for k,v in latency.items()})
    result.update(blocks=blocks,ledger=LEDGER,seconds=monotonic()-start,
                  sources={p.name:digest(p) for p in (HERE/"fast.py",Path(__file__))})
    write(output/"profile.json",result)
    print(estimate(blocks,result["p95_ms"]))


if __name__=="__main__":
    cli=argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--output",type=Path,required=True)
    run(cli.parse_args().output)
