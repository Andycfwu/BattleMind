"""Offline, whole-block splits and observer-to-commitment joins. No live imports of this file."""
from collections import Counter, defaultdict
from dataclasses import dataclass
from hashlib import sha256 as digest
import json
from pathlib import Path

import numpy as np
import orjson
import torch

from battlemind.adapter import resolve_action
from battlemind.comparison import HOME, check_partition, inventory
from battlemind.comparison_stats import SCORE
from battlemind.environment import sha256
from battlemind.labels import snapshot_hash
from battlemind.planning.models import REPLIES, FEATURES, active_pair, features, response
from battlemind.schema import snapshot_from_dict
from .phase5_collect import OUT, SPEC, read
from .value_transfer import phase_records, evidence

FIT_HASH = "d9e70ccf7be930a4d85ac653fda0de5f0e8e0b5af37769cfdd85d8af5c371e43"


def split(key):
    run, game = key.split(":")
    cfg = SPEC["learning"]
    value = int(digest(f'{cfg["seed"]}:{run}:{int(game)//4}'.encode()).hexdigest(),16)
    return "validation" if value % cfg["validation_modulus"] == 0 else "fit"


def target(observer, chooser, chosen, obs):
    if not chooser or chooser["commit_status"] != "verified" or observer["commit_status"] != "verified":
        return None, "unverified_or_unpaired"
    if (chooser["observer_decision_id"] != observer["decision_id"]
            or observer["observer_decision_id"] != chooser["decision_id"]
            or chooser["observer_snapshot_sha256"] != observer["snapshot_sha256"]
            or observer["observer_snapshot_sha256"] != chooser["snapshot_sha256"]
            or chooser["turn"] != obs.turn or observer["turn"] != obs.turn
            or chooser["match"] != observer["match"] or observer["player"] == chooser["player"]
            or min(chooser["engine_input_index"],observer["engine_input_index"]) < 0
            or abs(chooser["engine_input_index"]-observer["engine_input_index"]) != 1
            or chooser["match_status"] != "completed" or observer["match_status"] != "completed"
            or chosen["decision_id"] != chooser["decision_id"]
            or chosen["snapshot_sha256"] != chooser["snapshot_sha256"]):
        raise ValueError("Misaligned paired commitment")
    if chooser["genuine_switch_move_choice"] is not True:
        return None, chooser["intended_kind"]+"_not_genuine"
    if chooser["intended_kind"] == "move_choice":
        mid = chosen["chosen_action"].removeprefix("move:")
        if chooser["committed_engine_choice"] != "move "+mid:
            raise ValueError("Conflicting move label")
        label = response(mid)
    elif chooser["intended_kind"] == "voluntary_switch":
        # Offline label only. Never expose a slot or a hidden species to the encoder.
        slot = int(chosen["chosen_action"].removeprefix("switch:"))
        if chooser["committed_engine_choice"] != chosen["command"].removeprefix("/choose ").split("|")[0]:
            raise ValueError("Conflicting switch label")
        destination, = (p["species"] for p in chosen["observation"]["own_team"] if p["slot"] == slot)
        label = "known-switch" if destination in {p.species for p in obs.opponent_revealed} else "new-switch"
    else:
        raise ValueError("Invalid genuine label")
    return REPLIES.index(label), "paired"


def cell_rows(raw, run, games, counts):
    def journal(path):
        with (raw/path).open("rb") as f:
            rows = [orjson.loads(line) for line in f]
        d = {r["decision_id"]:r for r in rows}
        if len(d) != len(rows):
            raise ValueError("Duplicate decision ID")
        return d

    rows = journal("decisions.jsonl")
    labels = journal("privileged/labels.jsonl")
    if rows.keys() != labels.keys():
        raise ValueError("Broken evidence join")
    for key, d in rows.items():
        game = games[f'{run}:{d["match"]}']
        if game["result"] not in SCORE:
            counts["unscored_decisions"] += 1
            continue
        obs = snapshot_from_dict(d["observation"])
        own = labels[key]
        if (snapshot_hash(d["observation"]) != d["snapshot_sha256"]
                or d["snapshot_sha256"] != own["snapshot_sha256"] or d["player"] != own["player"]
                or own["match"] != d["match"] or own["request_id"] != obs.request_id
                or resolve_action(d["chosen_action"],obs,d["legal_mapping"]) != d["command"]):
            raise ValueError("Changed observation or menu")
        if obs.request_kind != "move" or not active_pair(obs):
            counts["forced_or_missing_active"] += 1
            continue
        x = features(obs)
        other = own["observer_decision_id"]
        y, reason = target(own,labels.get(other),rows.get(other),obs)
        counts[reason] += 1
        result = SCORE[game["result"]]
        yield game["key"], d["player"], x, result if d["player"] == "a" else 1-result, y


def examples(path, freeze, games, hashes, counts):
    indexed = {r["key"]:r for r in games}
    if len(indexed) != len(games):
        raise ValueError("Repeated membership")
    seen = set()
    for name, cfg in freeze["configs"].items():
        raw = path/name
        if not raw.exists() and path.name == "4b-balance":
            raw = HOME/"4b"/name
        run = hashes[name+"/run.json"]
        audit = read(path/(name+".json"))["audit"]
        excluded = set(audit["competition"]["excluded_clause_turn_mismatch"])
        if not audit["ok"] or sha256(raw/"run.json") != run:
            raise ValueError("Missing or changed audit")
        batches = Counter()
        for b in map(json.loads,(raw/"battles.jsonl").read_bytes().splitlines()):
            i = b["match"]
            game = indexed[f"{run}:{i}"]
            outcome = "clause_mismatch" if i in excluded else b["winner"] or b["status"]
            if (game["key"] in seen or game["result"] != outcome or game["agent"] != cfg["agent_a"]
                    or game["opponent"] != cfg["agent_b"] or game["engine"] != (b["engine_record"] or {}).get("sha256")
                    or outcome in SCORE and (not game["engine"] or b["status"] != "completed")):
                raise ValueError("Changed game identity")
            seen.add(game["key"])
            batches["scored"] += int(outcome in SCORE)
        if batches["scored"] != audit["competition"]["verified_terminals"]:
            raise ValueError("Terminal disagreement")
        yield from cell_rows(raw,run,indexed,counts)
    if indexed.keys() != seen:
        raise ValueError("Missing games")


def phase_data(phase):
    if phase in SPEC["learning"]["old_development"]:
        return evidence(phase), *phase_records(phase)
    if phase not in ("fit","selection","transfer","final"):
        raise ValueError("No such supervised input")
    path = OUT/phase
    hashes = read(path/"hashes.json")
    if (phase == "fit" and sha256(path/"hashes.json") != FIT_HASH or inventory(path) != hashes
            or read(path/"closure.json")["status"] != "audited"
            or read(OUT/"ledger.json")["jobs"][phase+"-collect"]["state"] != "ok"):
        raise ValueError("Invalid new campaign evidence")
    return path,read(path/"freeze.json"),read(path/"games.json"),hashes


def weights(keys):
    counts = Counter(keys)
    sides = Counter(k for k,_ in counts)
    return np.asarray([1/len(sides)/sides[k]/counts[k,s] for k,s in keys],dtype=np.float64)


@dataclass
class Batch:
    x: torch.Tensor
    y: torch.Tensor
    w: torch.Tensor
    keys: list

    def blocks(self):
        return [(k.split(":")[0],int(k.split(":")[1])//4) for k,_ in self.keys]


def tensor(rows, reply):
    keys = [(k,s) for k,s,*_ in rows]
    x = np.asarray([v[2] for v in rows],dtype=np.float32)
    if x.shape != (len(rows),len(FEATURES)) or not np.isfinite(x).all():
        raise ValueError("Invalid supervised features")
    return Batch(torch.from_numpy(x),torch.tensor([v[3] for v in rows],dtype=torch.long if reply else torch.float32),
                 torch.from_numpy(weights(keys)),keys)


def dataset(evaluation=None):
    groups, assignment, summaries, prior = defaultdict(list), {}, {}, []
    if evaluation is not None and evaluation not in ("selection","transfer","final"):
        raise ValueError("Unknown evaluation partition")
    phases = [evaluation] if evaluation else [*SPEC["learning"]["old_development"],"fit"]
    for phase in phases:
        path, freeze, games, hashes = phase_data(phase)
        check_partition(games,prior)
        prior.extend(games)
        counts = Counter()
        for game in games:
            assignment[game["key"]] = ((evaluation or split(game["key"])) if game["result"] in SCORE
                                       else "excluded")
        for k,s,x,value,action in examples(path,freeze,games,hashes,counts):
            part = assignment[k]
            groups[part,"value"].append((k,s,x,value))
            if action is not None:
                groups[part,"reply"].append((k,s,x,action))
        summaries[phase] = dict(decisions=counts,inventory=sha256(path/"hashes.json"),
                                games=Counter(assignment[g["key"]] for g in games))
        print("Joined",phase,summaries[phase],flush=True)
    batches = {k:tensor(rows,k[1]=="reply") for k,rows in groups.items()}
    for part in ([evaluation] if evaluation else ["fit","validation"]):
        if {k for k,s in batches[part,"value"].keys} != {k for k,p in assignment.items() if p==part}:
            raise ValueError("Incomplete supervised game coverage")
    return batches,assignment,summaries
