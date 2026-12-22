"""Capture detached requests only from a strict replay of the closed 9A.1 pilot."""
from dataclasses import asdict
import json
from pathlib import Path
from time import monotonic
from unittest.mock import patch

import torch

from battlemind import competitive, runner
from battlemind.comparison import inventory, source_manifest
from battlemind.labels import read_jsonl
from battlemind.planning import bridge
from ..counterplay.panel import schedule
from ..counterplay.player import registered
from ..throughput.live import ROOT, OUT, digest, read, ready, write, code

PANEL = OUT/"9a/panel"
DATA = ROOT/"runs/sim-capture-9a2-1"
LEDGER = "714fb3d144d9df6f0d76b7e59f1637c23b2abd254b516907f6907e050643a3b9"


def verify():
    ready()
    entry = read(OUT/"ledger.json")["phases"]["9a"]
    cells = schedule("9a")
    freeze = read(PANEL/"freeze.json")
    if (digest(OUT/"ledger.json")!=LEDGER or entry["source"]!=code()
            or digest(PANEL.parent/"report.json")!=entry["report"]
            or digest(PANEL/"hashes.json")!=read(PANEL.parent/"report.json")["inventory"]
            or inventory(PANEL)!=read(PANEL/"hashes.json") or source_manifest()!=freeze["source"]
            or json.loads(json.dumps([asdict(c) for c in cells]))!=freeze["schedule"]):
        raise ValueError("Changed 9A.1 pilot")
    return cells


def capture():
    start = monotonic()
    torch.set_num_threads(1)
    torch.use_deterministic_algorithms(True)
    cells = verify()
    DATA.mkdir(exist_ok=False)
    call = bridge.Pipe.call
    blocks = []
    for cell in cells:
        cfg = cell.config
        folder = PANEL/cell.name
        target = DATA/(cell.name+".jsonl")
        stats = dict(count=0,nodes=0,root=0,expand=0,seconds=0.)
        def record(pipe, op, **kw):
            if monotonic()-start>300:
                raise TimeoutError("Capture expired")
            before = monotonic()
            result = call(pipe,op,**kw)
            if op!="ready":
                stats["seconds"] += monotonic()-before
                stats[op] += 1
                stats["nodes"] += len(result)
                stream.write(json.dumps([dict(op=op,**kw),result],allow_nan=False,separators=(",",":"))+"\n")
            return result

        with registered(cfg), patch.object(bridge.Pipe,"call",record), target.open("x",encoding="utf8") as stream:
            names = dict(a=cfg.agent_a,b=cfg.agent_b)
            models,meta = competitive.load_models(names.values())
            if meta!=read(folder/"run.json")["neural"]:
                raise ValueError("Model drift")
            stats["count"] = competitive.replay(read_jsonl(folder/"decisions.jsonl"),names,models)
        print(cell.name,stats,flush=True)
        blocks.append(dict(**stats,name=target.name,sha=digest(target)))
    verify()
    if [sum(b[k] for b in blocks) for k in ("count","nodes")]!=[6471,17719]:
        raise ValueError("Incomplete capture")
    write(DATA/"manifest.json",dict(blocks=blocks,ledger=LEDGER,source=digest(Path(__file__)),seconds=monotonic()-start))


if __name__=="__main__":
    capture()
