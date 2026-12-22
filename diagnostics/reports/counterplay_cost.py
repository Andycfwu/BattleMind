"""Time only the Phase 9A wrapper on pinned, already-computed 7D traces.

No search, servers, battle requests, optimizer or changes to the campaign.
"""
import argparse
import json
from collections import Counter, defaultdict
from dataclasses import asdict
from types import SimpleNamespace
from time import monotonic, perf_counter_ns
from pathlib import Path

import numpy as np
import torch

from battlemind.planning.adaptive import Signal
from battlemind.planning.search import Trace, load
from battlemind.runner import policy_seed
from battlemind.schema import snapshot_from_dict
from ..counterplay.budget import OUT, code, digest, read, write
from ..counterplay.contracts import MAIN
from ..counterplay.player import Player, SearchDecision

LEDGER = "08a53c369a201e51ce99cbf71732f8d89c62d1881cf7fec05f5d65264a98a39d"
PANEL = OUT/"9a/panel"


def checked():
    if digest(OUT/"ledger.json") != LEDGER:
        raise ValueError("Unexpected campaign")
    row = read(OUT/"ledger.json")["phases"]["9a"]
    if (code()!=row["source"] or digest(PANEL.parent/"report.json")!=row["report"]
            or digest(PANEL/"hashes.json")!=read(PANEL.parent/"report.json")["inventory"]):
        raise ValueError("Changed driver or report")
    hashes = read(PANEL/"hashes.json")
    schedule = read(PANEL/"freeze.json")["schedule"]
    if (len(schedule)!=8 or digest(PANEL/"freeze.json")!=hashes["freeze.json"] or
            any(digest(PANEL/c["name"]/"decisions.jsonl")!=hashes[c["name"]+"/decisions.jsonl"]
                for c in schedule)):
        raise ValueError("Changed trial input")
    return schedule


def original(record):
    data = dict(record)
    data["chosen_action"] = data.pop("reference_action")
    data["probabilities"] = data.pop("reference_preferences")
    data.pop("trial")
    data["planning"] = Trace(**data["planning"])
    if data["signal"] is not None:
        data["signal"] = Signal(**data["signal"])
    return SearchDecision(**data)


class Fixed:
    """Return the recorded 7D trace. Exclude reconstructing that trace from the timer."""
    def __init__(self, forecasts):
        self.bundle = SimpleNamespace(models=SimpleNamespace(forecasts=forecasts))

    def act(self, obs):
        return self.reference


def profile():
    start = monotonic()
    torch.set_num_threads(1)
    torch.use_deterministic_algorithms(True)
    schedule = checked()
    teacher = Fixed(load()[0])
    times, groups = defaultdict(list), Counter()
    for c in schedule:
        pilots = {}
        with (PANEL/c["name"]/"decisions.jsonl").open(encoding="utf8") as stream:
            for line in stream:
                if monotonic()-start>90:
                    raise TimeoutError("Offline wrapper timing stopped")
                row = json.loads(line)
                if row["player"]!="a":
                    continue
                match = row["match"]
                if match not in pilots:
                    seed = policy_seed(c["config"]["seed"],match,"a")
                    pilots[match] = Player(teacher,MAIN,seed)
                pilot = pilots[match]
                obs = snapshot_from_dict(row["observation"])
                teacher.reference = original(row["policy_evaluation"])
                used = pilot.used
                before = perf_counter_ns()
                decision = pilot.act(obs)
                elapsed = perf_counter_ns()-before
                if asdict(decision)!=row["policy_evaluation"]:
                    raise ValueError("Recorded trial not reproduced")
                part = "after" if used else "hit" if decision.trial else "screened"
                times[part].append(elapsed/1e6)
                groups[c["name"]] += elapsed/1e9
        if len(pilots)!=24:
            raise ValueError("Missing replay")
    if (sum(map(len,times.values()))!=5944 or len(times["hit"])!=173 or checked()!=schedule):
        raise ValueError("Incomplete replay")
    return dict(ledger=LEDGER, script=digest(Path(__file__)), seconds=monotonic()-start,
                wrapper_seconds=sum(groups.values()), cells=dict(groups),
                stages={k:dict(n=len(t),ms=np.percentile(t,[50,95,99]).tolist(),seconds=sum(t)/1000)
                        for k,t in times.items()})


if __name__=="__main__":
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output",type=Path,required=True)
    args=parser.parse_args()
    args.output.mkdir(exist_ok=False)
    metrics = profile()
    write(args.output/"overhead.json",metrics)
    print(metrics)
