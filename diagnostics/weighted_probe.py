"""Fixed-budget offline comparison. The independent reference runs after both choices."""
from collections import Counter, defaultdict
from dataclasses import asdict, replace
import hashlib
import json
import random
from time import monotonic

import numpy as np
import orjson
import torch

from battlemind.adapter import resolve_action
from battlemind.competitive import Agent, load_models
from battlemind.environment import ROOT, sha256
from battlemind.labels import snapshot_hash
from battlemind.planning import adaptive, worlds
from battlemind.planning.bridge import local_worker, worker
from battlemind.planning.models import REPLIES, active_pair
from battlemind.planning.search import evaluate
from battlemind.planning.switching import load
from battlemind.schema import snapshot_from_dict
from .phase7_budget import OUT, checked, output_digest, read
from .phase7_panel import check_inputs
from .phase7_replay import plan
from .switch_review import LEDGER
from .weighted_results import ARMS, METRICS, blocks, report
from .weighted_search import categorical, search

PLAN = ROOT / "docs/PHASE-7C-PLAN.md"
SIZE = 48


def write(path, data):
    with path.open("x", encoding="ascii") as f:
        json.dump(data, f, allow_nan=False, indent=2)


def verify():
    ledger = checked()
    if sha256(OUT/"ledger.json") != LEDGER or ledger["remaining_games"]:
        raise ValueError("Phase 7 ledger changed")
    for stage, job in ledger["jobs"].items():
        if job["state"] != "ok" or job["inventory"] != output_digest(OUT/stage):
            raise ValueError("Phase 7 evidence changed")
    _, _, inventory = check_inputs(ledger)
    files = [PLAN, *(ROOT/"diagnostics"/f"{name}.py" for name in
                     ("weighted_probe", "weighted_results", "weighted_search", "switch_review"))]
    return dict(ledger=LEDGER, checkpoint_inventory=inventory,
                hashes={p.relative_to(ROOT).as_posix(): sha256(p) for p in files})


def select(rows, run, excluded):
    """Subject to disjoint request IDs, hash sample without looking at state or outcome."""
    groups = defaultdict(list)
    for r in rows:
        key = f'{run}:{r["match"]}'
        if r["player"] == "a" and (key, r["decision_id"]) not in excluded:
            tag = f'7311:{key}:{r["decision_id"]}'
            groups[key].append((hashlib.sha256(tag.encode()).digest(), r))
    for key in sorted(groups):
        for _, row in sorted(groups[key], key=lambda t: t[0])[:4]:
            yield key, row


def inputs():
    with (OUT/"review/actions.jsonl").open("rb") as f:
        excluded = {(x["game"], x["decision_id"]) for x in map(orjson.loads, f)}
    games = {g["key"]: g for g in read(OUT/"panel/games.json")}
    if len(excluded) != 2880 or len(games) != 360:
        raise ValueError("Unexpected source population")
    seen = set()
    for path in sorted((OUT/"panel").glob("*/decisions.jsonl")):
        run = sha256(path.with_name("run.json"))
        with path.open("rb") as f:
            for key, row in select(map(orjson.loads, f), run, excluded):
                g = games[key]
                uid = key, row["decision_id"]
                if (uid in seen or uid in excluded or len(seen) >= 1440
                        or snapshot_hash(row["observation"]) != row["snapshot_sha256"]):
                    raise ValueError("Duplicate, overlapping or substituted decision")
                seen.add(uid)
                yield key, row, (g["pack"], g["opponent"], g["match"]//4)


def reference(obs, models, control, deadline):
    """IID world and conditional reply draws, independent of both root samples."""
    rng = random.Random(worlds.seed(obs) ^ 7313)
    actions = list(control.planning.backed)
    replies = [control.planning.replies[k] for k in REPLIES]
    scores = control.tactical_scores
    penalty = .10 + .25*control.signal.entropy
    values = []
    for _ in range(SIZE//4):
        adaptive.guard(deadline)
        batch = []
        for _ in range(4):
            own, foe = (worlds.party(obs, models.beliefs, rng, side) for side in (True, False))
            q = worlds.reply_options(obs, foe, replies)
            reply = categorical(q.items(), rng.random())
            batch.append(dict(own=own, foe=foe, reply=reply, turn=obs.turn,
                              seed=[rng.randrange(65536) for _ in range(4)]))
        results = worker().call("root", worlds=batch, actions=actions, menu=list(scores), keep=False)
        if len(results) != len(actions)*4:
            raise ValueError("Incomplete reference")
        values.extend(evaluate(obs, results, models)[1])
    means, risks, adjusted, _ = adaptive.compare_worlds(actions, values, scores, penalty)
    halves = [adaptive.compare_worlds(actions, part, scores, penalty)[2]
              for part in (values[:len(values)//2], values[len(values)//2:])]
    return dict(utility=utility(means, risks, penalty), scores=adjusted,
                choice=max(adjusted, key=adjusted.get), nodes=len(values),
                stable=max(halves[0], key=halves[0].get) == max(halves[1], key=halves[1].get))


def utility(means, risks, penalty):
    anchor = next(iter(means.values()))
    return {a: means[a]-anchor-penalty*risks[a] for a in list(means)[1:]}


def compare(obs, row, models, head, i, deadline):
    anchor = Agent("neural-tactical", models).act(obs)
    if asdict(anchor) != row["policy_evaluation"] or anchor.chosen_action != row["chosen_action"]:
        raise ValueError("Recorded observer policy failed replay")
    record = dict(turn=obs.turn, tactical=anchor.chosen_action, repeat_nodes=0)
    paired = {}
    for method in ARMS[::(-1)**i]:
        def call(position):
            if method == "sampled":
                return plan(position, models, head), ()
            return search(position, models, head)

        start = monotonic()
        decision, draws = call(obs)
        elapsed = monotonic()-start
        if elapsed >= adaptive.LIMIT:
            raise TimeoutError("Decision exceeded two seconds")
        trace = decision.planning
        resolve_action(decision.chosen_action, obs, row["legal_mapping"])
        if (list(decision.probabilities) != [a.id for a in obs.legal_actions] or trace.nodes > 15
                or trace.tactical != anchor.chosen_action or decision.tactical_scores != anchor.scores):
            raise ValueError("Changed tactical menu or budget")
        if i % 31 == 0:
            if call(replace(obs, request_id=obs.request_id+10000)) != (decision, draws):
                raise ValueError("Unstable replay or dependence on request ID")
            record["repeat_nodes"] += trace.nodes
        paired[method] = decision
        record[method] = dict(choice=decision.chosen_action, scores=decision.scores, nodes=trace.nodes,
                              sampled=trace.sampled, ms=elapsed*1000)
        if draws:
            record["draws"] = [asdict(d) for d in draws]

    a, b = (paired[k] for k in ARMS)
    ta, tb = a.planning, b.planning
    record.update(budget=a.budget, gate=ta.gate, changed=a.chosen_action != b.chosen_action)
    if (ta.gate != tb.gate or a.budget != b.budget or a.signal != b.signal or ta.nodes != tb.nodes
            or ta.replies != tb.replies or list(ta.backed) != list(tb.backed) or ta.visits != tb.visits):
        raise ValueError("Inconsistent forecast, candidate set or compute")
    if a.budget in ("direct", "deep"):
        if a != b:
            raise ValueError("Changed protected route")
        return record
    draws = record["draws"]
    mass = sum(d["weight"] for d in draws if d["reply"].startswith("switch:"))
    if not mass and a != b:
        raise ValueError("Changed move-only search")
    record.update(masked_switch=mass, raw_switch=sum(ta.replies[k] for k in REPLIES[:2]),
                  active=[p.species for p in active_pair(obs)], metrics={})
    ref = record["reference"] = reference(obs, models, a, deadline)
    for name, decision in paired.items():
        estimate = utility(decision.planning.backed, decision.downside, .10+.25*a.signal.entropy)
        errors = [v-ref["utility"][k] for k, v in estimate.items()]
        record[name]["utility"] = estimate
        record["metrics"][name] = dict(mse=sum(x*x for x in errors)/len(errors),
                                       bias=sum(errors)/len(errors), agreement=decision.chosen_action == ref["choice"],
                                       regret=max(ref["scores"].values())-ref["scores"][decision.chosen_action])
    return record


def summarize(rows):
    roots = [r for r in rows if "metrics" in r]
    result = dict(requests=len(rows), games=len({r["game"] for r in rows}), changed=sum(r["changed"] for r in rows),
                  routes=Counter(r["budget"] for r in rows), gates=Counter(r["gate"] for r in rows if r["gate"]),
                  repeats=2*((len(rows)+30)//31), repeat_nodes=sum(r["repeat_nodes"] for r in rows),
                  reference_nodes=sum(r["reference"]["nodes"] for r in roots),
                  reference_half_matches=sum(r["reference"]["stable"] for r in roots),
                  repeated_world=sum(len({d["index"] for d in r["draws"]}) < len(r["draws"]) for r in roots))
    for name in ARMS:
        result[name] = dict(nodes=sum(r[name]["nodes"] for r in rows),
                            correct=sum(r["metrics"][name]["agreement"] for r in roots),
                            ms={label: np.percentile([r[name]["ms"] for r in sample], [50, 95, 99]).tolist()
                                for label, sample in (("all", rows), ("one_turn", roots))})
    groups = defaultdict(list)
    for r in roots:
        p = r["masked_switch"]
        groups["absent" if p == 0 else "rare" if p < .10 else "other"].append(r)
        groups[r["budget"]].append(r)
    result["slices"] = {}
    for label, group in groups.items():
        summary = dict(requests=len(group), changed=sum(r["changed"] for r in group))
        for name in ARMS:
            summary[name] = dict(switch_present=sum(any(k.startswith("switch:") for k in r[name]["sampled"])
                                                    for r in group),
                                 **{m: float(np.mean([r["metrics"][name][m] for r in group])) for m in METRICS})
        result["slices"][label] = summary
    return result


@torch.inference_mode()
def run(folder):
    start = monotonic()
    deadline = start + 570
    folder.mkdir(exist_ok=False)
    count = 0
    try:
        torch.set_num_threads(1)
        torch.use_deterministic_algorithms(True)
        freeze = verify()
        write(folder/"freeze.json", freeze)
        models, _ = load_models(["plan-adaptive"])
        head = load(OUT/"learn", freeze["checkpoint_inventory"])["public"]
        rows = []
        with local_worker() as pipe, (folder/"decisions.jsonl").open("xb") as f:
            for i, (key, row, block) in enumerate(inputs()):
                adaptive.guard(deadline)
                obs = snapshot_from_dict(row["observation"])
                data = compare(obs, row, models, head, i, deadline)
                data.update(game=key, decision_id=row["decision_id"], block=block,
                            snapshot_sha256=row["snapshot_sha256"])
                f.write(json.dumps(data, allow_nan=False).encode("ascii")+b"\n")
                rows.append(data)
                count += 1
                if count % 240 == 0:
                    print(count, "offline requests checked", flush=True)
        if pipe.process.poll() != 0 or freeze != verify():
            raise ValueError("Failed cleanup or changed inputs")
        table = blocks(rows)
        write(folder/"blocks.json", table)
        summary = dict(**summarize(rows), comparison=report(table), worker_closed=True)
        write(folder/"summary.json", summary)
        hashes = {p.name: sha256(p) for p in sorted(folder.iterdir())}
        adaptive.guard(start+600)
    except Exception as exc:
        write(folder/"stop.json", dict(error=repr(exc), seconds=monotonic()-start, completed=count))
        raise
    write(folder/"complete.json", dict(seconds=monotonic()-start, hashes=hashes))
    print(json.dumps(summary["comparison"], indent=2))


if __name__ == "__main__":
    import argparse
    from pathlib import Path

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, required=True)
    run(parser.parse_args().output)
