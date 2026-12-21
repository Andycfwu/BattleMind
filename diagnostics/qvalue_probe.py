"""One offline fit followed by a frozen, equal-simulation action-value comparison."""
import argparse
from collections import Counter
from dataclasses import asdict, replace
import json
import math
from pathlib import Path
from time import monotonic

import numpy as np
import torch

from battlemind.adapter import resolve_action
from battlemind.competitive import Agent, load_models
from battlemind.environment import ROOT, sha256
from battlemind.planning.bridge import local_worker
from battlemind.planning.models import REPLIES, active_pair
from battlemind.planning.switching import load as switch_head
from battlemind.schema import snapshot_from_dict
from . import qvalue_model as model
from .phase7_budget import OUT
from .phase7_replay import plan
from .qvalue_data import archives, development, inputs, panel_rows
from .qvalue_results import aggregate, paired, checks
from .weighted_probe import reference, utility, verify, write
from .weighted_review import RUN


def freeze():
    files = [ROOT/"docs/PHASE-7D-PLAN.md", *sorted((ROOT/"diagnostics").glob("qvalue_*.py"))]
    control = verify()
    if (sha256(RUN/"decisions.jsonl") != "8ed10cfa79c731daae0d4b3774b382606c8537c0563b43dab65b266e5d61ce46"
            or sha256(RUN/"freeze.json") != "727108222885a82590e574dbb87357e57527c82ece14d70419033e3617318679"
            or json.loads((RUN/"freeze.json").read_bytes()) != control):
        raise ValueError("Changed baseline or previous records")
    return dict(prior=control, schema=model.schema(),
                code={p.relative_to(ROOT).as_posix(): sha256(p) for p in files})


def rerank(scores, advantages):
    if any(a not in scores or not math.isfinite(v) for a, v in advantages.items()):
        raise ValueError("Invalid action-value correction")
    result = {a: s + max(-.6, min(.6, 4*advantages.get(a, 0.))) for a, s in scores.items()}
    if not all(map(math.isfinite, result.values())):
        raise ValueError("Nonfinite score")
    return dict(choice=max(result, key=result.get), scores=result, utility=advantages)


def combine(decision, q):
    trace = decision.planning
    actions = list(trace.backed)
    if (decision.budget not in ("light", "broad") or len(actions) != len(q)
            or actions[0] != trace.tactical or not all(map(math.isfinite, q))):
        raise ValueError("Mismatched one-turn candidates")
    sampled = utility(trace.backed, decision.downside, .1+.25*decision.signal.entropy)
    net = {a: val-q[0] for a, val in zip(actions[1:], q[1:], strict=True)}
    return sampled, net, {a: .5*(net[a]+v) for a, v in sampled.items()}


@torch.inference_mode()
def decide(obs, models, head, net):
    """Same planner invocation in both arms. No label, identity or reference input."""
    d = plan(obs, models, head)
    if net is None or d.budget in ("direct", "deep"):
        return d, d.chosen_action, None
    if net.training or any(p.requires_grad for p in net.parameters()):
        raise ValueError("Expected frozen action values")
    actions = list(d.planning.backed)
    p = [d.planning.replies[k] for k in REPLIES]
    x = inputs(obs, actions, p, d.signal.entropy, models)
    q = net(torch.tensor(x, dtype=torch.float32)).tolist()
    _, _, hybrid = combine(d, q)
    return d, rerank(d.tactical_scores, hybrid)["choice"], q


def evaluate_pair(i, row, models, head, net, deadline):
    obs = snapshot_from_dict(row["observation"])
    anchor = Agent("neural-tactical", models).act(obs)
    if asdict(anchor) != row["policy_evaluation"] or anchor.chosen_action != row["chosen_action"]:
        raise ValueError("Failed tactical replay")
    traces, ms, nodes, choices = {}, {}, {}, {}
    repeat_nodes = 0
    for arm in ("sampled", "hybrid")[::(-1)**i]:
        network = net if arm == "hybrid" else None
        start = monotonic()
        result = decide(obs, models, head, network)
        ms[arm] = (monotonic()-start)*1000
        d, choice, prediction = result
        if arm == "hybrid":
            q = prediction
        traces[arm], choices[arm], nodes[arm] = d, choice, d.planning.nodes
        if ms[arm] >= 2000 or nodes[arm] > 15:
            raise TimeoutError("Decision limit exceeded")
        if i % 31 == 0:
            if decide(replace(obs, request_id=obs.request_id+10000), models, head, network) != result:
                raise ValueError("Replay depends on identity")
            repeat_nodes += nodes[arm]
        resolve_action(choice, obs, row["legal_mapping"])
    if (traces["sampled"] != traces["hybrid"] or d.tactical_scores != anchor.scores
            or d.planning.tactical != anchor.chosen_action):
        raise ValueError("Changed underlying search")
    base = dict(turn=obs.turn, budget=d.budget, choices=choices, ms=ms, nodes=nodes, repeat_nodes=repeat_nodes)
    if q is None:
        if d.budget not in ("deep", "direct") or choices["hybrid"] != d.chosen_action:
            raise ValueError("Changed protected route")
        return base

    sampled, learned, hybrid = combine(d, q)
    corrections = dict(sampled=sampled, hybrid=hybrid, network=learned,
                       half={a: .5*v for a, v in sampled.items()}, tactical=dict.fromkeys(sampled, 0.))
    arms = {k: rerank(d.tactical_scores, v) for k, v in corrections.items()}
    if arms["sampled"]["scores"] != d.scores or any(choices[k] != arms[k]["choice"] for k in choices):
        raise ValueError("Failed to reproduce both decisions")
    for k, arm in arms.items():
        choices[k] = arm["choice"]
        resolve_action(choices[k], obs, row["legal_mapping"])
    ref = reference(obs, models, d, deadline)
    metrics = {}
    for k, arm in arms.items():
        errors = [v-ref["utility"][a] for a, v in arm["utility"].items()]
        metrics[k] = dict(mse=sum(x*x for x in errors)/len(errors), bias=sum(errors)/len(errors),
                          agreement=choices[k] == ref["choice"],
                          regret=max(ref["scores"].values())-ref["scores"][choices[k]])
    return dict(**base, actions=list(d.planning.backed), q=q, sampled=d.planning.sampled,
                active=[p.species for p in active_pair(obs)], arms=arms, reference=ref, metrics=metrics)


def summary(rows):
    roots = [r for r in rows if "metrics" in r]
    changed = [r for r in roots if r["choices"]["sampled"] != r["choices"]["hybrid"]]
    counts = Counter()
    for r in changed:
        winner = next((k for k in ("sampled", "hybrid") if r["metrics"][k]["agreement"]), "neither")
        counts[winner] += 1

    def latency(sample):
        return {arm: np.percentile([r["ms"][arm] for r in sample], [50, 95, 99]).tolist()
                for arm in ("sampled", "hybrid")}

    return dict(requests=len(rows), games=len({r["game"] for r in rows}),
                routes=Counter(r["budget"] for r in rows), changed=len(changed), favored=counts,
                differs_from_half=sum(r["choices"]["half"] != r["choices"]["hybrid"] for r in roots),
                reference_half_agree=sum(r["reference"]["stable"] for r in roots),
                nodes={k: sum(r["nodes"][k] for r in rows) for k in ("sampled", "hybrid")},
                repeat_calls=2*((len(rows)+30)//31), repeat_nodes=sum(r["repeat_nodes"] for r in rows),
                reference_nodes=sum(r["reference"]["nodes"] for r in roots),
                all_ms=latency(rows), one_turn_ms=latency(roots),
                matches={k: sum(r["metrics"][k]["agreement"] for r in roots) for k in roots[0]["metrics"]})


def run(folder):
    start = monotonic()
    folder.mkdir(exist_ok=False)

    def guard():
        if monotonic()-start >= 840:
            raise TimeoutError("Reached reporting reserve")

    torch.set_num_threads(1)
    torch.use_deterministic_algorithms(True)
    try:
        pins = freeze()
        folders, assignment, panel = archives()
        write(folder/"freeze.json", pins)
        models, _ = load_models(["plan-adaptive"])
        head = switch_head(OUT/"learn", pins["prior"]["checkpoint_inventory"])["public"]
        used = set()
        with local_worker() as pipe:
            data = development(folders, assignment, used, models, head, guard)
            stats = {}
            for part, examples in data.items():
                write(folder/(part+".json"), examples)
                stats[part] = dict(games=len({r["game"] for r in examples}), positions=len(examples),
                                   transitions=sum(r["nodes"] for r in examples),
                                   candidates=sum(len(r["actions"]) for r in examples),
                                   sha256=sha256(folder/(part+".json")))
            prepared = monotonic()
            net, log = model.fit(data["fit"], data["validation"], guard)
            write(folder/"training.json", dict(**log, data=stats, freeze=sha256(folder/"freeze.json")))
            provenance = sha256(folder/"training.json")
            path = folder/"q.json"
            trained = model.checkpoint(net, provenance)
            write(path, trained)
            digest = sha256(path)
            locked = model.load(path, digest, provenance)
            if trained != model.checkpoint(locked, provenance):
                raise ValueError("Checkpoint failed round trip")
            print("Frozen epoch", log["selected"], digest, flush=True)
            frozen = monotonic()
            rows = []
            with (folder/"decisions.jsonl").open("x", encoding="ascii") as f:
                for i, (key, row, content) in enumerate(panel_rows(panel, used)):
                    guard()
                    if i >= 1440:
                        raise ValueError("Excess requests")
                    g = panel[key]
                    item = evaluate_pair(i, row, models, head, locked, start+840)
                    item.update(game=key, decision_id=row["decision_id"], content=content,
                                block=(g["pack"], g["opponent"], g["match"]//4))
                    f.write(json.dumps(item, allow_nan=False)+"\n")
                    rows.append(item)
                    if len(rows) % 360 == 0:
                        print(len(rows), "paired requests", flush=True)
        if (pipe.process.poll() != 0 or freeze() != pins or sha256(path) != digest
                or model.checkpoint(locked, provenance) != trained):
            raise ValueError("Worker, source or checkpoint changed")
        table = aggregate(rows)
        comparison = paired(table)
        result = dict(**summary(rows), verified=True, comparison=comparison, training=stats, checkpoint=digest,
                      preparation_s=prepared-start, fit_and_freeze_s=frozen-prepared,
                      evaluation_and_checks_s=monotonic()-frozen)
        result["checks"] = checks(result, comparison)
        write(folder/"blocks.json", table)
        write(folder/"summary.json", result)
        hashes = {p.name: sha256(p) for p in sorted(folder.iterdir())}
        if monotonic()-start >= 900:
            raise TimeoutError("Reporting overrun")
        write(folder/"complete.json", dict(seconds=monotonic()-start, hashes=hashes))
        print(json.dumps(result["checks"]))
    except Exception as exc:
        write(folder/"stop.json", dict(seconds=monotonic()-start, error=repr(exc)))
        raise


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, required=True)
    run(parser.parse_args().output)
