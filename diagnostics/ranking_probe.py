"""Phase 7E. Single CPU fit followed by four cost-matched offline decisions per request."""
import argparse
from dataclasses import asdict, replace
import json
from pathlib import Path
from time import monotonic

import torch

from battlemind.adapter import resolve_action
from battlemind.competitive import Agent, load_models
from battlemind.environment import sha256
from battlemind.planning.bridge import local_worker
from battlemind.planning.models import active_pair
from battlemind.planning.switching import load as switch_head
from battlemind.schema import snapshot_from_dict
from . import qvalue_model as q, ranking_model as rank
from .phase7_budget import OUT, read
from .qvalue_data import archives
from .qvalue_probe import combine, decide, rerank
from .ranking_data import PRIOR, evaluation, freeze, prepare
from .ranking_results import ARMS, aggregate, checks, metrics, report, summarize
from .weighted_probe import reference, utility, write


def act(obs, models, head, net, half=False):
    d, choice, values = decide(obs, models, head, net)
    if half and d.budget in ("light", "broad"):
        u = utility(d.planning.backed, d.downside, .1+.25*d.signal.entropy)
        choice = rerank(d.tactical_scores, {k: .5*v for k, v in u.items()})["choice"]
    return d, choice, values


def verify_traces(traces, anchor):
    base = traces["sampled"]
    if (set(traces) != set(ARMS) or any(t != base for t in traces.values())
            or base.tactical_scores != anchor.scores or base.planning.tactical != anchor.chosen_action):
        raise ValueError("Different simulations, tactics or candidate sets")
    return base


def compare(i, row, models, head, networks, deadline):
    obs = snapshot_from_dict(row["observation"])
    anchor = Agent("neural-tactical", models).act(obs)
    if asdict(anchor) != row["policy_evaluation"] or anchor.chosen_action != row["chosen_action"]:
        raise ValueError("Tactical replay mismatch")
    ms, nodes, choices, traces, outputs = {}, {}, {}, {}, {}
    repeats = 0
    offset = i % len(ARMS)
    for arm in ARMS[offset:]+ARMS[:offset]:
        args = models, head, networks[arm], arm == "half"
        start = monotonic()
        result = act(obs, *args)
        ms[arm] = (monotonic()-start)*1000
        traces[arm], choices[arm], outputs[arm] = result
        nodes[arm] = traces[arm].planning.nodes
        if ms[arm] >= 2000 or nodes[arm] > 15:
            raise TimeoutError("Planner limit exceeded")
        resolve_action(choices[arm], obs, row["legal_mapping"])
        if i % 31 == 0:
            if act(replace(obs, request_id=obs.request_id+10000), *args) != result:
                raise ValueError("Request ID affected decision")
            repeats += nodes[arm]
    d = verify_traces(traces, anchor)
    base = dict(turn=obs.turn, budget=d.budget, choices=choices, ms=ms, nodes=nodes, repeat_nodes=repeats)
    if d.budget in ("deep", "direct"):
        if len(set(choices.values())) != 1 or any(v is not None for v in outputs.values()):
            raise ValueError("Unexpected protected-route intervention")
        return base
    sampled, _, hybrid = combine(d, outputs["qvalue"])
    _, _, ranked = combine(d, outputs["ranking"])
    corrections = dict(sampled=sampled, half={a: .5*v for a, v in sampled.items()},
                       qvalue=hybrid, ranking=ranked)
    arms = {k: rerank(d.tactical_scores, v) for k, v in corrections.items()}
    if d.scores != arms["sampled"]["scores"] or any(choices[k] != arms[k]["choice"] for k in arms):
        raise ValueError("Failed to reproduce decisions")
    actions = list(d.planning.backed)
    ref = reference(obs, models, d, deadline)
    marks = {k: metrics(v["scores"], ref, actions) for k, v in arms.items()}
    return dict(**base, actions=actions, active=[p.species for p in active_pair(obs)], outputs=outputs,
                tactical=d.tactical_scores, sampled=d.planning.sampled, arms=arms, reference=ref, metrics=marks,
                close=d.tactical_scores[actions[0]]-d.tactical_scores[actions[1]] <= .10)


def run(folder):
    start = monotonic()
    folder.mkdir(exist_ok=False)

    def guard():
        if monotonic() >= start+840:
            raise TimeoutError("Reached reporting reserve")

    torch.set_num_threads(1)
    torch.use_deterministic_algorithms(True)
    try:
        pins = freeze()
        write(folder/"freeze.json", pins)
        folders, assignment, panel = archives()
        models, _ = load_models(["plan-adaptive"])
        head = switch_head(OUT/"learn", read(PRIOR/"freeze.json")["prior"]["checkpoint_inventory"])["public"]
        hashes = pins["hashes"]
        prior = q.load(PRIOR/"q.json", hashes["q.json"], hashes["training.json"])
        old = q.checkpoint(prior, hashes["training.json"])
        data, used = prepare(folders, assignment, models, head, guard)
        ready = monotonic()
        net, log = rank.fit(data["fit"], data["validation"], guard)
        write(folder/"training.json", dict(**log, freeze=sha256(folder/"freeze.json")))
        training = sha256(folder/"training.json")
        path = folder/"rank.json"
        trained = rank.checkpoint(net, training)
        write(path, trained)
        digest = sha256(path)
        locked = rank.load(path, digest, training)
        if trained != rank.checkpoint(locked, training):
            raise ValueError("Round-trip failure")
        print("Frozen epoch", log["selected"], digest, flush=True)
        frozen = monotonic()
        networks = dict(sampled=None, half=None, qvalue=prior, ranking=locked)
        rows = []
        guard()
        with local_worker() as pipe, (folder/"decisions.jsonl").open("x", encoding="ascii") as f:
            for i, (game, row, content) in enumerate(evaluation(panel, used)):
                guard()
                if i >= 1440:
                    raise ValueError("Evaluation allocation exceeded")
                g = panel[game]
                item = compare(i, row, models, head, networks, start+840)
                item.update(game=game, decision_id=row["decision_id"], content=content,
                            block=(g["pack"], g["opponent"], g["match"]//4))
                f.write(json.dumps(item, allow_nan=False)+"\n")
                rows.append(item)
                if len(rows) % 360 == 0:
                    print(len(rows), "requests", flush=True)
        if (pipe.process.poll() != 0 or freeze() != pins or sha256(path) != digest
                or rank.checkpoint(locked, training) != trained or q.checkpoint(prior, hashes["training.json"]) != old):
            raise ValueError("Worker, inputs or parameters changed")
        tables = dict(all=aggregate(rows), close=aggregate([r for r in rows if r.get("close")]))
        primary = report(tables["all"])
        result = dict(**summarize(rows), verified=True, comparison=primary, close=report(tables["close"]),
                      checkpoint=digest, preparation_s=ready-start, fit_and_freeze_s=frozen-ready,
                      evaluation_and_checks_s=monotonic()-frozen)
        result["checks"] = checks(result, primary)
        write(folder/"blocks.json", tables)
        write(folder/"summary.json", result)
        inventory = {p.name: sha256(p) for p in sorted(folder.iterdir())}
        if monotonic()-start >= 900:
            raise TimeoutError("Reporting overrun")
        write(folder/"complete.json", dict(seconds=monotonic()-start, hashes=inventory))
        print(json.dumps(result["checks"]))
    except Exception as exc:
        write(folder/"stop.json", dict(seconds=monotonic()-start, error=repr(exc)))
        raise


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, required=True)
    run(parser.parse_args().output)
