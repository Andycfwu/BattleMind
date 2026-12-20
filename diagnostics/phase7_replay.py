"""Frozen offline intervention on a preselected sample. Never dispatches a live action."""
from collections import Counter, defaultdict
from dataclasses import asdict, replace
import hashlib
import json
from time import perf_counter_ns

import numpy as np
import orjson
import torch

from battlemind.adapter import resolve_action
from battlemind.competitive import Agent
from battlemind.labels import snapshot_hash
from battlemind.planning.bridge import local_worker
from battlemind.planning.models import REPLIES, features
from battlemind.planning.switching import RootReplies, context, factor
from battlemind.comparison_stats import SCORE
from battlemind.schema import snapshot_from_dict
from .phase7_budget import SPEC

PROBE = SPEC["probe"]


def select(rows, run, games):
    """A deterministic reservoir of requests per scored game, with no label filter."""
    groups = defaultdict(list)
    for row in rows:
        key = f'{run}:{row["match"]}'
        if row["player"] == "a" and games[key]["result"] in SCORE:
            tag = f'{PROBE["seed"]}:{key}:{row["decision_id"]}'
            groups[key].append((hashlib.sha256(tag.encode()).digest(), row))
    for game, candidates in sorted(groups.items()):
        for _, row in sorted(candidates, key=lambda item: item[0])[:PROBE["per_game"]]:
            yield game, row


def requests(folders, games):
    for path, run in folders:
        with (path / "decisions.jsonl").open("rb") as f:
            yield from select(map(orjson.loads, f), run, games)


def plan(obs, models, head=None):
    if head is not None:
        models = replace(models, responses=RootReplies(models.responses, head, obs))
    return Agent("plan-adaptive", models).act(obs)


def validate_pair(obs, head, anchor, old, new, mapping):
    for action in (old, new):
        resolve_action(action.chosen_action, obs, mapping)
        if (list(action.probabilities) != [a.id for a in obs.legal_actions] or action.planning.nodes > 15
                or action.planning.tactical != anchor.chosen_action or action.tactical_scores != anchor.scores):
            raise ValueError("Unmatched tactical scores or changed menu")
    if (old.budget != new.budget or old.signal != new.signal or old.planning.gate != new.planning.gate
            or old.base != new.base):
        raise ValueError("Changed compute policy or input")
    if old.planning.gate:
        if old != new or old.chosen_action != anchor.chosen_action:
            raise ValueError("Changed bypassed action")
        return
    p = torch.tensor([[old.planning.replies[k] for k in REPLIES]])
    q = torch.tensor([[new.planning.replies[k] for k in REPLIES]])
    x = torch.tensor([features(obs)], dtype=torch.float32)
    extra = torch.tensor([context(obs)], dtype=torch.float32)
    if not torch.equal(factor(p, head.predict(x, extra)), q):
        raise ValueError("Changed joint distribution")


@torch.inference_mode()
def probe(folders, games, models, head, output, saved):
    times = defaultdict(list)
    by_reference = defaultdict(lambda: Counter(requests=0, changes=0, searched=0))
    counts, gates, coverage = Counter(), Counter(), Counter()
    seen, example = set(), None
    with local_worker() as pipe, output.open("x", encoding="ascii") as f:
        for i, (key, row) in enumerate(requests(folders, games)):
            obs = snapshot_from_dict(row["observation"])
            identity = key, row["decision_id"]
            if identity in seen or snapshot_hash(row["observation"]) != row["snapshot_sha256"]:
                raise ValueError("Duplicate or substituted replay input")
            seen.add(identity)
            coverage[key] += 1
            anchor = Agent("neural-tactical", models).act(obs)
            if asdict(anchor) != row["policy_evaluation"] or anchor.chosen_action != row["chosen_action"]:
                raise ValueError("Cannot reproduce recorded tactical decision")
            actions = {}
            for method, model in (("adaptive", None), ("public", head))[::(-1)**i]:
                start = perf_counter_ns()
                actions[method] = plan(obs, models, model)
                times[method].append((perf_counter_ns() - start) / 1e6)
                if i % PROBE["repeat_every"] == 0:
                    duplicate = plan(replace(obs, request_id=obs.request_id + 10000), models, model)
                    if duplicate != actions[method]:
                        raise ValueError("Nondeterminism or dependence on request identity")
                    counts["repeats"] += 1
            old, new = actions["adaptive"], actions["public"]
            validate_pair(obs, head, anchor, old, new, row["legal_mapping"])
            changed = int(old.chosen_action != new.chosen_action)
            searched = int(not old.planning.gate)
            sampled = int(old.planning.sampled != new.planning.sampled)
            gates[old.planning.gate or "searched"] += 1
            foe = games[key]["opponent"]
            for counter in (counts, by_reference[foe]):
                counter.update(requests=1, searched=searched, changes=changed, sample_histogram_changes=sampled,
                               old_nodes=old.planning.nodes, new_nodes=new.planning.nodes)
            if searched and identity in saved:
                for m in actions:
                    q = [actions[m].planning.replies[k] for k in REPLIES]
                    if not np.allclose(q, saved[identity][m], rtol=0, atol=1e-5):
                        raise ValueError("Batched predictions differ from single-request forecast")
                counts["matched_forecasts"] += 1
            record = dict(game=key, decision_id=row["decision_id"], snapshot_sha256=row["snapshot_sha256"],
                          turn=obs.turn, tactical=anchor.chosen_action, gate=old.planning.gate, budget=old.budget,
                          timing_ms={k: v[-1] for k, v in times.items()},
                          **{k: dict(choice=v.chosen_action, replies=v.planning.replies,
                                    sampled=v.planning.sampled, scores=v.scores, nodes=v.planning.nodes)
                             for k, v in actions.items()})
            if changed and example is None:
                example = record
            f.write(json.dumps(record, allow_nan=False, separators=(",", ":")) + "\n")
    expected = {k: min(PROBE["per_game"], len(g["ns"])) for k, g in games.items() if g["result"] in SCORE}
    if (coverage != expected or pipe.process.poll() != 0 or not counts["matched_forecasts"]
            or not counts["searched"] or counts["searched"] != gates["searched"]):
        raise ValueError("Missing replay coverage or failed worker cleanup")
    summary = dict(**counts, gates=gates, games=len(coverage), by_reference=by_reference,
                   ms={k: dict(zip(("p50", "p95", "p99"), np.percentile(v, [50, 95, 99]).tolist(), strict=True))
                       for k, v in times.items()}, worker_closed=True)
    return summary, example
