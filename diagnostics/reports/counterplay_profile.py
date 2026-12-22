"""Offline timing of frozen decisions. No live server, reward targets or writes to pilot files."""
import argparse
from collections import Counter
from contextlib import ExitStack
from dataclasses import asdict
from functools import wraps
from pathlib import Path
from time import monotonic, perf_counter_ns
from unittest.mock import patch
import json

import torch

from battlemind import competitive, guided, runner
from battlemind.adapter import resolve_action
from battlemind.planning import adaptive, search
from battlemind.planning.bridge import local_worker
from battlemind.schema import snapshot_from_dict
from .. import qvalue_probe
from ..counterplay.panel import schedule
from ..counterplay.player import registered
from .counterplay_cost import LEDGER, PANEL, checked, digest, read, write


def profile():
    start = monotonic()
    torch.set_num_threads(1)
    torch.use_deterministic_algorithms(True)
    configs = schedule("9a")
    if json.loads(json.dumps([asdict(c) for c in configs]))!=checked():
        raise ValueError("Schedule drift")
    times, calls = Counter(), Counter()
    total_ns, count, assignments, nodes = 0, 0, 0, 0
    active = False

    def meter(fn, name):
        # No nested timing inside another measured call. Captures blocking time, too.
        @wraps(fn)
        def timed(*a, **kw):
            nonlocal active
            if active:
                return fn(*a,**kw)
            active = True
            before = perf_counter_ns()
            try:
                return fn(*a,**kw)
            finally:
                active = False
                times[name] += perf_counter_ns()-before
                calls[name] += 1
        return timed

    with local_worker() as pipe, ExitStack() as stack:
        for owner, attr, name in (
                (competitive,"distribution","action_prior"), (guided,"decide","tactics"),
                (adaptive,"forecasts","reply"), (adaptive,"sample","sample_worlds"),
                (adaptive,"evaluate","first_leaves"), (search,"evaluate","continuation_leaves"),
                (search,"followups","followups"), (pipe,"call","engine_roundtrip"),
                (qvalue_probe,"inputs","q_features")):
            stack.enter_context(patch.object(owner,attr,meter(getattr(owner,attr),name)))
        for cell in configs:
            cfg = cell.config
            with registered(cfg):
                players = {}
                models, meta = competitive.load_models([cfg.agent_a,cfg.agent_b])
                if meta!=read(PANEL/cell.name/"run.json")["neural"]:
                    raise ValueError("Model metadata changed")
                with (PANEL/cell.name/"decisions.jsonl").open(encoding="utf8") as stream:
                    for line in stream:
                        if monotonic()-start>180:
                            raise TimeoutError("Diagnostic replay deadline")
                        row = json.loads(line)
                        if row["player"]!="a":
                            continue
                        i = row["match"]
                        if i not in players:
                            seed = runner.policy_seed(cfg.seed,i,"a")
                            players[i] = runner.make_policy(cfg.agent_a,seed,checkpoint=models)
                        obs = snapshot_from_dict(row["observation"])
                        before = perf_counter_ns()
                        d = players[i].act(obs)
                        total_ns += perf_counter_ns()-before
                        if (asdict(d)!=row["policy_evaluation"] or d.chosen_action!=row["chosen_action"]
                                or resolve_action(d.chosen_action,obs,row["legal_mapping"])!=row["command"]):
                            raise ValueError("Profile changed an action or its explanation")
                        count += 1
                        assignments += int(d.trial is not None)
                        nodes += d.planning.nodes
            print("Replayed",count)
    if (pipe.process.poll()!=0 or not checked() or (count,assignments,nodes)!=(5944,173,15507)
            or sum(times.values())>total_ns):
        raise ValueError("Incomplete verified replay")
    times["remaining"] = total_ns-sum(times.values())
    return dict(ledger=LEDGER, script=digest(Path(__file__)), decisions=count, assignments=assignments,
                nodes=nodes, calls=dict(calls), policy_seconds=total_ns/1e9, wall_seconds=monotonic()-start,
                seconds={k:v/1e9 for k,v in times.items()})


if __name__=="__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output",type=Path,required=True)
    args = parser.parse_args()
    args.output.mkdir(exist_ok=False)
    result = profile()
    write(args.output/"profile.json",result)
    print(result)
