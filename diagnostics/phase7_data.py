"""Verified offline population for Phase 7. The encoder only sees a frozen observer."""
from collections import Counter, defaultdict
from dataclasses import dataclass

import torch

from battlemind.adapter import resolve_action
from battlemind.comparison import check_partition, inputs
from battlemind.comparison_stats import SCORE
from battlemind.environment import ROOT, sha256, source_manifest
from battlemind.labels import snapshot_hash
from battlemind.planning.models import active_pair, features
from battlemind.planning.sequence import tokens
from battlemind.planning.switching import context
from battlemind.schema import snapshot_from_dict
from .phase5_data import target, weights
from .phase6_budget import OUT as PREVIOUS
from .phase6_collect import prior_games
from .phase6_data import journal, partition, verified
from .phase6_verify import membership
from .phase7_budget import DOC, SPEC, read


def sources():
    extra = [DOC, *sorted((ROOT / "diagnostics").glob("phase7_*.py"))]
    extra += [ROOT / "diagnostics" / (f + ".py") for f in (
        "competitive_budget", "campaign_audit", "phase5_collect", "phase5_data", "phase5_scores",
        "phase6_budget", "phase6_collect", "phase6_data", "phase6_fit", "phase6_verify", "phase6_quality")]
    extra += [ROOT / "requirements-events.lock", ROOT / "requirements-value.lock"]
    return {**source_manifest(), **{p.relative_to(ROOT).as_posix(): sha256(p) for p in extra}}


def preflight():
    for path, expected in SPEC["previous"].items():
        if sha256(PREVIOUS / path) != expected:
            raise ValueError(f"Changed prior input {path}")
    # Use the post-repair source manifest which includes the compact tactical audit fix.
    prior = read(PREVIOUS / "balance/untouched/freeze.json")
    for path, h in prior["source"].items():
        if sha256(ROOT / path) != h:
            raise ValueError(f"Changed previous source {path}")
    proof = read(PREVIOUS / "checks/qualified.json")
    pinned, vocab = inputs(dict(agents=["neural-tactical", "neural-belief", "plan-adaptive"]))
    if not proof["ok"] or proof["models"] != pinned or pinned != prior["inputs"]:
        raise ValueError("Changed Phase 6 baselines")
    return pinned, vocab


def prior_index():
    history = prior_games()
    for phase, n in (("development", 288), ("balance/untouched", 3456)):
        folder = PREVIOUS / phase
        if (sha256(folder / "hashes.json") != SPEC["previous"][phase + "/hashes.json"]
                or sha256(folder / "games.json") != read(folder / "hashes.json")["games.json"]):
            raise ValueError("Changed Phase 6 game index")
        rows = read(folder / "games.json")
        if len(rows) != n:
            raise ValueError("Missing Phase 6 identities")
        check_partition(rows, history)
        history.extend(rows)
    return history


@dataclass(frozen=True)
class Sample:
    game: str
    side: str
    uid: str
    snapshot: str
    turn: int
    opponent: str
    state: tuple
    public: tuple
    history: tuple
    y: int


@dataclass
class Batch:
    rows: list[Sample]
    x: torch.Tensor
    extra: torch.Tensor
    h: torch.Tensor
    y: torch.Tensor
    w: torch.Tensor

    @classmethod
    def make(cls, rows):
        if not rows or len({(s.game, s.uid) for s in rows}) != len(rows):
            raise ValueError("Empty or duplicate decision population")
        return cls(rows, torch.tensor([r.state for r in rows], dtype=torch.float32),
                   torch.tensor([r.public for r in rows], dtype=torch.float32),
                   torch.tensor([r.history for r in rows], dtype=torch.long),
                   torch.tensor([r.y for r in rows]), torch.from_numpy(weights([(s.game, s.side) for s in rows])))


def joined(rows, labels, run, games, counts, *, observer=None):
    """Unchanged intended-choice target. Privileged facts enter only the offline join."""
    if rows.keys() != labels.keys():
        raise ValueError("Missing decisions or labels")
    for uid, row in rows.items():
        side = row["player"]
        if observer and side != observer:
            continue
        key = f'{run}:{row["match"]}'
        game = games[key]
        if game["result"] not in SCORE:
            counts["excluded_terminal"] += 1
            continue
        obs = snapshot_from_dict(row["observation"])
        own = labels[uid]
        if (uid != row["decision_id"] or own["decision_id"] != uid
                or uid != f'm{row["match"]}:{side}:r{obs.request_id}'
                or snapshot_hash(row["observation"]) != row["snapshot_sha256"]
                or row["snapshot_sha256"] != own["snapshot_sha256"]
                or side not in ("a", "b") or side != own["player"] or own["match"] != row["match"]
                or own["request_id"] != obs.request_id or own["turn"] != obs.turn
                or own["request_kind"] != obs.request_kind
                or resolve_action(row["chosen_action"], obs, row["legal_mapping"]) != row["command"]):
            raise ValueError("Mismatched request, snapshot or command")
        if obs.request_kind != "move" or not active_pair(obs):
            counts["forced_or_missing_active"] += 1
            continue
        state, extra, history = features(obs), context(obs), tokens(obs)
        link = own["observer_decision_id"]
        if link is not None and link not in labels:
            raise ValueError("Missing linked label")
        y, reason = target(own, labels.get(link), rows.get(link), obs)
        counts[reason] += 1
        if y is not None:
            yield Sample(key, side, uid, own["snapshot_sha256"], obs.turn,
                         game["opponent" if side == "a" else "agent"], state, extra, history, y)


def cell(path, run, games, counts, *, observer=None):
    if sha256(path / "run.json") != run:
        raise ValueError("Unexpected cell identity")
    return joined(journal(path / "decisions.jsonl"), journal(path / "privileged/labels.jsonl"),
                  run, games, counts, observer=observer)


def development():
    reference = read(PREVIOUS / "learn/freeze.json")
    if membership() != reference["games"]:
        raise ValueError("Changed development split")
    assignment = read(PREVIOUS / "learn/partitions.json")
    groups, seen = defaultdict(list), set()
    for phase in ("fit", "anchors", "selection", "development"):
        path, hashes = verified(phase)
        if reference["inputs"][phase]["inventory"] != sha256(path / "hashes.json"):
            raise ValueError("Changed development evidence")
        counts = Counter()
        games = {g["key"]: g for g in read(path / "games.json")}
        for name in read(path / "freeze.json")["configs"]:
            run = hashes[name + "/run.json"]
            for i in range(24):
                key = f"{run}:{i}"
                label = partition(phase, key) if games[key]["result"] in SCORE else "excluded"
                if key in seen or assignment[key] != label:
                    raise ValueError("Duplicate or contaminated partition")
                seen.add(key)
            for sample in cell(path / name, run, games, counts):
                groups[assignment[sample.game]].append(sample)
        if counts != reference["inputs"][phase]["counts"]:
            raise ValueError("Changed paired population")
        print(phase, counts)
    if seen != set(assignment) or {k: len(v) for k, v in groups.items()} != reference["rows"]:
        raise ValueError("Missing examples")
    return {part: Batch.make(v) for part, v in groups.items()}, assignment
