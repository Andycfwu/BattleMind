"""Verified V4 development examples. Privileged data remains in this offline module."""
from collections import Counter, defaultdict
from dataclasses import dataclass
import re

from .action_features import Candidate, category, encode_menu
from .adapter import resolve_action
from .dataset import load_predictor
from .environment import ROOT, sha256
from .heuristic import hp_fraction
from .labels import audit_labels, snapshot_hash
from .policies import make_policy
from .schema import snapshot_from_dict
from .trajectory_eligibility import contained, natural_reward, read, rows

INVENTORY = "56faeade69712b6d450430ed0c961b459adc50f06291d67687ebd7e5d42b45e6"
CENSUS = {"development_fit": dict(ordinary=5694, forced=792, engine=206, singleton=491),
          "development_check": dict(ordinary=1966, forced=257, engine=64, singleton=129)}


@dataclass(frozen=True)
class Example:
    key: str
    decision: str
    side: str
    partition: str
    policy: str
    turn: int
    group: str
    digest: str
    candidates: tuple[Candidate, ...]
    target: int


def check_split(splits, keys):
    if (len(keys) != len(set(keys)) or set(keys) != set(splits)
            or Counter(splits.values()) != {"development_fit": 108, "development_check": 36}):
        raise ValueError("Duplicate, missing or cross-partition battle")


def validate_row(row, label, history):
    obs = snapshot_from_dict(row["observation"])
    did = f"m{row['match']}:{row['player']}:r{obs.request_id}"
    if (row["decision_id"] != did or label["decision_id"] != did
            or label["commit_status"] != "verified" or label["match"] != row["match"]
            or label["player"] != row["player"] or label["request_id"] != obs.request_id
            or label["snapshot_sha256"] != row["snapshot_sha256"]
            or snapshot_hash(row["observation"]) != row["snapshot_sha256"]):
        raise ValueError("Unverified choice or broken decision join")
    prefix = row["observation"]["public_history"]
    if (prefix != history[:len(prefix)] or any(e.turn > obs.turn for e in obs.public_history)
            or (obs.request_kind == "move" and any(e.turn == obs.turn for e in obs.public_history))):
        raise ValueError("History prefix violation")
    for mon in obs.opponent_revealed:
        seen = [e for e in obs.public_history if e.actor == f"opponent:{mon.slot}"]
        if (not any(e.kind in ("switch", "drag") and e.values[0] == mon.species for e in seen)
                or set(mon.moves) != {e.values[0] for e in seen if e.kind == "move"}
                or mon.moves_complete or mon.hidden_moves is not None):
            raise ValueError("Unsupported opponent reveal")
    mapping = row["legal_mapping"]
    if (set(mapping) != {a.id for a in obs.legal_actions} or len(set(mapping.values())) != len(mapping)
            or resolve_action(row["chosen_action"], obs, mapping) != row["command"]):
        raise ValueError("Inconsistent legal mapping")
    for action in obs.legal_actions:
        command = resolve_action(action.id, obs, mapping)
        pattern = "switch [1-6]" if action.kind == "switch" else "move [1-4]"
        if not re.fullmatch(r"/choose " + pattern + r"\|" + str(obs.request_id), command):
            raise ValueError("Unexpected command")
    return obs


def public_events(history):
    """Extract only public announcements, indexed by turn, side and replacement stage.

    One observer's allowlisted history suffices. Drop slots, HP, names of players,
    private requests and all effects except faint. Never search later turns.
    """
    found = defaultdict(list)
    fainted = set()
    for e in history:
        turn = e["turn"]
        if turn == 0 or not e["actor"]:
            continue
        side = e["actor"].split(":")[0]
        if e["kind"] == "faint":
            fainted.add((turn, side))
        elif e["kind"] in ("switch", "move"):
            forced = e["kind"] == "switch" and (turn, side) in fainted
            kind = "forced" if forced else e["kind"]
            found[turn, side, forced].append(kind + ":" + e["values"][0])
    return {key: values[0] if len(values) == 1 else "ambiguous" for key, values in found.items()}


def score_public(counts, events, item, label, obs, winner):
    # Scoring only. The request stage selects a prediction, never creates one.
    side = "own" if item.side == "a" else "opponent"
    kind = label["intended_kind"]
    observed = events.get((item.turn, side, kind == "forced_replacement"), "abstain")
    expected = item.candidates[item.target].token
    if kind == "forced_replacement":
        expected = expected.replace("switch:", "forced:")
    result = "exact" if observed == expected else (
        observed if observed in ("abstain", "ambiguous") else "wrong")
    counts["recovery"][kind + "/" + result] += 1
    counts["confusion"][kind + "/" + observed.split(":")[0]] += 1
    if label["genuine_switch_move_choice"]:
        counts["genuine"][label["execution"]["status"]] += 1
        band = "early" if item.turn <= 10 else "middle" if item.turn <= 25 else "late"
        counts["genuine_by_turn"][band + "/" + result] += 1
        active = next(p for p in obs.own_team if p.active)
        hp = hp_fraction(active)
        hp_band = "unknown" if hp is None else "low" if hp <= 1/3 else "other"
        outcome = "draw" if winner == "draw" else "win" if item.side == winner else "loss"
        counts["genuine_by_hp"][hp_band + "/" + result] += 1
        counts["genuine_by_status"][str(active.status) + "/" + result] += 1
        counts["genuine_by_outcome"][outcome + "/" + result] += 1


def load_development():
    root = ROOT / "runs/v4-development"
    path = root / "artifact-hashes.json"
    if sha256(path) != INVENTORY:
        raise ValueError("Unexpected V4 development inventory")
    hashes = read(path)
    used = {"artifact-hashes.json": INVENTORY}

    def checked(name):
        path = contained(root, name)
        if sha256(path) != hashes[name]:
            raise ValueError(f"Evidence changed: {name}")
        used[name] = hashes[name]
        return path

    splits = read(checked("development-data/manifest.json"))["battle_partitions"]
    examples, keys = [], []
    counts = defaultdict(Counter)
    openings = []
    for name in sorted(n for n in hashes if n.endswith("/run.json")):
        run = checked(name).parent
        prefix = run.name + "/"
        config = read(run / "run.json")["config"]
        for rel in ("decisions.jsonl", "events.jsonl", "privileged/labels.jsonl", "predictor.json"):
            checked(prefix + rel)
        battles = rows(checked(prefix + "battles.jsonl"))
        if len(battles) != 24 or [b["match"] for b in battles] != list(range(24)):
            raise ValueError("Changed development schedule")
        for b in battles:
            checked(prefix + b["engine_record"]["path"])
            checked(prefix + f"privileged/{b['match']:03d}-histories.json")
        audit_labels(run)  # Rebuild from official inputLog in sequence, including observer joins.
        events = rows(run / "events.jsonl")
        decisions = defaultdict(list)
        for row in rows(run / "decisions.jsonl"):
            decisions[row["match"]].append(row)
        if set(decisions) != set(range(24)):
            raise ValueError("Unmatched decisions")
        labels = {r["decision_id"]: r for r in rows(run / "privileged/labels.jsonl")}
        _, predictor = load_predictor(run / "predictor.json")
        agents = {s: make_policy(config["agent_" + s], 0, predictor) for s in "ab"}
        for b in battles:
            match = b["match"]
            key = f"{hashes[name]}:{match}"
            keys.append(key)
            evidence = [e for e in events if e["match"] == match]
            natural_reward(b, read(run / b["engine_record"]["path"]), evidence)
            submitted = Counter((e["player"], e["request_id"]) for e in evidence if e["kind"] == "submitted")
            attempts = decisions[match]
            expected = Counter((r["player"], r["observation"]["request_id"]) for r in attempts)
            if expected != submitted or len(expected) != len(attempts) or len(attempts) != b["decisions"]:
                raise ValueError("Invalid submission coverage")
            histories = read(run / f"privileged/{match:03d}-histories.json")
            observed = public_events(histories["a"])
            for s in "ab":
                journal = checked(prefix + f"privileged/attempts/{match:03d}-{s}.jsonl")
                if rows(journal) != [r for r in attempts if r["player"] == s]:
                    raise ValueError("Journal mismatch")
            for row in attempts:
                side = row["player"]
                label = labels[row["decision_id"]]
                obs = validate_row(row, label, histories[side])
                menu = encode_menu(obs)
                target = [a.id for a in menu].index(row["chosen_action"])
                if agents[side].choose(obs) != row["chosen_action"]:
                    raise ValueError("Generating policy replay mismatch")
                item = Example(key, row["decision_id"], side, splits[key], config["agent_" + side],
                               obs.turn, category(obs), row["snapshot_sha256"], menu, target)
                examples.append(item)
                score_public(counts, observed, item, label, obs, b["winner"])
                if obs.turn == 1 and item.group == "ordinary" and item.partition == "development_fit":
                    openings.append(obs)
    check_split(splits, keys)
    census = {part: Counter(r.group for r in examples if r.partition == part) for part in CENSUS}
    if census != CENSUS:
        raise ValueError(f"Unexpected V4 census: {census}")
    return examples, counts, used, openings
