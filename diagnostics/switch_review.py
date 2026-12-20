"""Post-hoc attribution of Phase 7 errors. Never fits, simulates, or changes a gate."""
from collections import Counter, defaultdict
import json
from pathlib import Path

import numpy as np
import orjson

from battlemind.comparison import check_partition
from battlemind.environment import sha256
from battlemind.labels import snapshot_hash
from battlemind.move_belief import load
from battlemind.planning.worlds import gate
from battlemind.schema import snapshot_from_dict
from .phase7_budget import OUT, checked, output_digest, read
from .phase7_data import prior_index, sources
from .phase7_results import report

LEDGER = "da5881e38c8a5cafebf8496bb2cb3546eeaccf5bdede4f796ae8cbe03d153fd5"


def index(path: Path):
    rows = {}
    with path.open("rb") as f:
        for row in map(orjson.loads, f):
            key = row["game"], row["decision_id"]
            if key in rows:
                raise ValueError("Duplicate diagnostic decision")
            rows[key] = row
    return rows


def movement(actions):
    changed = [r for r in actions if r["adaptive"]["choice"] != r["public"]["choice"]]
    counts = Counter()
    for x in actions:
        a, b = x["adaptive"], x["public"]
        if x["gate"] is not None and a != b:
            raise ValueError("Gated choice changed")
        different = {k: a[k] != b[k] for k in ("replies", "sampled", "scores", "choice")}

        def switches(d):
            return sum(n for k, n in d["sampled"].items() if k.startswith("switch:"))

        branch = switches(a) != switches(b)
        counts.update({k: int(v) for k, v in different.items()})
        counts.update(changed_switch_count=int(branch), same_histogram_new_scores=int(
            not different["sampled"] and different["scores"]), same_switch_count_new_choice=int(
            not branch and different["choice"]))
    kind = Counter((x["adaptive"]["choice"].split(":")[0] + "_to_" +
                    x["public"]["choice"].split(":")[0]) for x in changed)
    return dict(**counts, kinds=kind, games=len({x["game"] for x in changed}))


def attribution(records, labels, replay):
    """Decompose the aggregate loss with the original weights and also reweight within slices."""
    denominators = Counter(game for game, _ in labels)
    total = len(denominators)
    groups, counts, seen = defaultdict(list), Counter(), set()
    for key, routing, digest in records:
        if key in seen:
            raise ValueError("Repeated source key")
        seen.add(key)
        if key in replay and (replay[key]["gate"] != routing or replay[key]["snapshot_sha256"] != digest):
            raise ValueError("Changed replay gate or snapshot")
        counts[routing or "search"] += 1
        if key not in labels:
            continue
        row = labels[key]
        if digest != row["snapshot_sha256"]:
            raise ValueError("Forecast identity mismatch")
        target = int(row["target"] in ("known-switch", "new-switch"))
        values = [(row[k]["switch"] - target)**2 for k in ("prior", "forecast")]
        obs = (key[0], target, *values)
        for group in ("all", "direct" if routing else "search"):
            groups[group].append(obs)
        if routing:
            groups["direct/" + routing].append(obs)
    if not labels.keys() <= seen or not replay.keys() <= seen:
        raise ValueError("Missing source decisions")

    def aggregate(rows):
        games = Counter(v[0] for v in rows)
        y, old, new = np.array([r[1:] for r in rows]).T
        original = np.array([1 / total / denominators[r[0]] for r in rows])
        local = np.array([1 / len(games) / games[r[0]] for r in rows])
        return dict(rows=len(rows), games=len(games), switches=int(y.sum()), mass=float(original.sum()),
                    old=float(local @ old), new=float(local @ new),
                    contribution=float(original @ (new - old)))

    return dict(total_requests=len(seen), gates=counts,
                scores={k: aggregate(rows) for k, rows in groups.items()})


def records():
    table = load()
    for path in sorted((OUT / "panel").glob("*/decisions.jsonl")):
        run = sha256(path.with_name("run.json"))
        with path.open("rb") as f:
            for row in map(orjson.loads, f):
                if row["player"] != "a":
                    continue
                digest = snapshot_hash(row["observation"])
                if digest != row["snapshot_sha256"]:
                    raise ValueError("Snapshot changed")
                obs = snapshot_from_dict(row["observation"])
                reason = gate(obs, table, row["policy_evaluation"]["scores"])
                yield (f'{run}:{row["match"]}', row["decision_id"]), reason, digest


def analyze():
    ledger = checked()
    if (sha256(OUT / "ledger.json") != LEDGER or ledger["remaining_games"]
            or read(OUT / "learn/freeze.json")["source"] != sources()):
        raise ValueError("Changed Phase 7 source or budget")
    for stage, job in ledger["jobs"].items():
        if (job["state"] != "ok" or job["log_sha256"] != sha256(OUT / "jobs" / (stage + ".txt"))
                or job["inventory"] != output_digest(OUT / stage)):
            raise ValueError("Changed job evidence")
    check_partition(read(OUT / "panel/games.json"), prior_index())
    folder = OUT / "review"
    replay, labels = index(folder / "actions.jsonl"), index(folder / "forecasts.jsonl")
    effect = movement(list(replay.values()))
    trace = attribution(records(), labels, replay)
    probe = read(folder / "replay.json")
    with (folder / "blocks.csv").open(encoding="ascii", newline="") as f:
        summary = report(f, probe)
    delta = summary["public_minus"]["adaptive"]["switch_brier"]["estimate"]
    scores = trace["scores"]
    if (len(replay) != probe["requests"] or effect["choice"] != probe["changes"]
            or effect["sampled"] != probe["sample_histogram_changes"]
            or len(labels) != summary["overall"]["rows"]
            or abs(scores["all"]["contribution"] - delta) > 1e-10
            or abs(scores["search"]["contribution"] + scores["direct"]["contribution"] - delta) > 1e-10):
        raise ValueError("Attribution does not reconcile with frozen comparison")
    return dict(post_hoc=True, ledger=LEDGER, movement=effect, **trace)


if __name__ == "__main__":
    print(json.dumps(analyze(), allow_nan=False, indent=2))
