"""Whole-block development split. Only this offline join ever receives paired labels."""
from collections import Counter, defaultdict
from dataclasses import dataclass
import hashlib

import numpy as np
import orjson
import torch

from battlemind.adapter import resolve_action
from battlemind.comparison import check_partition, inventory
from battlemind.comparison_stats import SCORE
from battlemind.environment import sha256
from battlemind.labels import snapshot_hash
from battlemind.planning.models import active_pair, features, FEATURES
from battlemind.planning.sequence import tokens, WIDTH
from battlemind.schema import snapshot_from_dict
from .phase5_data import target, weights
from .phase6_collect import ARCHIVE, prior_games
from .phase6_budget import OUT, SPEC, read


def partition(phase, key):
    """One held block per non-base cell for validation and a different one for calibration."""
    run,index = key.split(":")
    block = int(index)//4
    if not 0 <= int(index) < 24:
        raise ValueError("Missing schedule slot")
    if phase == "final":
        return "final"
    if phase == "fit":
        return "fit"
    if phase not in ("anchors","selection","development"):
        raise ValueError("Undeclared dataset")
    seed = SPEC["learning"]["seed"]
    rank = sorted(range(6),key=lambda i:hashlib.sha256(f"{seed}:{run}:{i}".encode()).digest())
    return "validation" if block==rank[0] else "calibration" if block==rank[1] else "fit"


@dataclass
class Rows:
    x: torch.Tensor
    history: torch.Tensor
    y: torch.Tensor
    value: torch.Tensor
    keys: list[tuple[str,str]]
    agents: np.ndarray
    opponents: np.ndarray
    turns: np.ndarray

    def subset(self, mask):
        i = np.flatnonzero(mask)
        if mask.shape != (len(self.keys),) or not len(i):
            raise ValueError("Empty or malformed slice")
        return Rows(self.x[i],self.history[i],self.y[i],self.value[i],[self.keys[j] for j in i],
                    self.agents[i],self.opponents[i],self.turns[i])

    def weight(self):
        return torch.from_numpy(weights(self.keys))


def tensor(items):
    key, x, history, label, value, agents, foes, turns = zip(*items)
    a = np.asarray(x,dtype=np.float32)
    b = np.asarray(history,dtype=np.int64)
    if (not np.isfinite(a).all() or a.shape!=(len(key),len(FEATURES)) or b.shape!=(len(key),WIDTH)):
        raise ValueError("Invalid supervised features")
    return Rows(torch.from_numpy(a),torch.from_numpy(b),torch.tensor(label),torch.tensor(value),
                list(key),np.asarray(agents),np.asarray(foes),np.asarray(turns))


def journal(file):
    items = {}
    with file.open("rb") as stream:
        for row in map(orjson.loads,stream):
            if row["decision_id"] in items:
                raise ValueError("Duplicate decision ID")
            items[row["decision_id"]] = row
    return items


def cell(raw, identity, games, counts):
    rows = journal(raw/"decisions.jsonl")
    labels = journal(raw/"privileged/labels.jsonl")
    if rows.keys()!=labels.keys():
        raise ValueError("Broken label coverage")
    for uid,row in rows.items():
        key = f'{identity}:{row["match"]}'
        game = games[key]
        if game["result"] not in SCORE:
            counts["excluded_terminal"] += 1
            continue
        obs = snapshot_from_dict(row["observation"])
        own = labels[uid]
        if (snapshot_hash(row["observation"])!=row["snapshot_sha256"]
                or row["snapshot_sha256"]!=own["snapshot_sha256"] or row["player"]!=own["player"]
                or own["match"]!=row["match"] or own["request_id"]!=obs.request_id
                or resolve_action(row["chosen_action"],obs,row["legal_mapping"])!=row["command"]):
            raise ValueError("Observation or request mismatch")
        if obs.request_kind!="move" or not active_pair(obs):
            counts["forced_or_missing_active"] += 1
            continue
        # Encode the original observer record before looking up a target.
        x, history = features(obs),tokens(obs)
        other = own["observer_decision_id"]
        y,reason = target(own,labels.get(other),rows.get(other),obs)
        counts[reason] += 1
        score = SCORE[game["result"]]
        yield ((key,row["player"]),x,history,-1 if y is None else y,
               score if row["player"]=="a" else 1-score,game["agent"],game["opponent"],obs.turn)


def verified(phase):
    root = (ARCHIVE if phase in SPEC["learning"]["archive"] else OUT)/phase
    hashes = read(root/"hashes.json")
    if (inventory(root)!=hashes or read(root/"closure.json")["status"]!="audited"
            or read(root.parent/"ledger.json")["jobs"][phase+"-collect"]["state"]!="ok"):
        raise ValueError("Unverified dataset")
    return root,hashes


def dataset(*, final=False):
    history = prior_games()
    groups, assignment, evidence = defaultdict(list),{},{}
    phases = ["final"] if final else [*SPEC["learning"]["archive"],"development"]
    used = []
    if final:
        history.extend(read(OUT/"development/games.json"))
    for phase in phases:
        raw,hashes = verified(phase)
        configs = read(raw/"freeze.json")["configs"]
        games = read(raw/"games.json")
        check_partition(games,used if raw.parent==ARCHIVE else history)
        used.extend(games)
        records = {g["key"]:g for g in games}
        if len(records)!=24*len(configs) or assignment.keys() & records.keys():
            raise ValueError("Missing cell or repeated membership")
        counts = Counter()
        for game in games:
            assignment[game["key"]] = (partition(phase,game["key"]) if game["result"] in SCORE else "excluded")
        seen = set()
        for name,cfg in configs.items():
            identity = hashes[name+"/run.json"]
            audit = read(raw/(name+".json"))["audit"]
            excluded = set(audit["competition"]["excluded_clause_turn_mismatch"])
            scored = 0
            with (raw/name/"battles.jsonl").open("rb") as f:
                for b in map(orjson.loads,f):
                    key = f'{identity}:{b["match"]}'
                    game = records[key]
                    outcome = "clause_mismatch" if b["match"] in excluded else b["winner"] or b["status"]
                    if (key in seen or game["result"]!=outcome or game["agent"]!=cfg["agent_a"]
                            or game["opponent"]!=cfg["agent_b"]
                            or game["engine"]!=(b["engine_record"] or {}).get("sha256")
                            or outcome in SCORE and (not game["engine"] or b["status"]!="completed")):
                        raise ValueError("Changed terminal identity")
                    seen.add(key)
                    scored += outcome in SCORE
            if not audit["ok"] or scored!=audit["competition"]["verified_terminals"]:
                raise ValueError("Changed terminal count")
            for item in cell(raw/name,identity,records,counts):
                groups[assignment[item[0][0]]].append(item)
        if seen!=records.keys():
            raise ValueError("Missing membership")
        evidence[phase] = dict(inventory=sha256(raw/"hashes.json"),counts=counts,
                               games=Counter(assignment[k] for k in records))
        print("Joined",phase,evidence[phase],flush=True)
    groups = {k:tensor(v) for k,v in groups.items()}
    for k,g in groups.items():
        if {j for j,_ in g.keys}!={j for j,part in assignment.items() if part==k}:
            raise ValueError("Missing observer rows")
    return groups,assignment,evidence
