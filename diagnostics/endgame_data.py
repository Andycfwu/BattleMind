"""Phase 8E. Join terminal scores after encoding exactly one observer per game."""
from collections import Counter
from dataclasses import dataclass
from itertools import product
import json
from time import monotonic

import numpy as np
import torch

from battlemind.adapter import resolve_action
from battlemind.comparison import check_partition, inventory
from battlemind.comparison_stats import SCORE
from battlemind.environment import ROOT, sha256
from battlemind.labels import snapshot_hash
from battlemind.planning.models import active_pair, features
from battlemind.schema import snapshot_from_dict
from battlemind.tactics import revealed_threat
from .endgame_model import context, design, fit, WIDTHS
from .endgame_results import average, PACKS
from .phase6_data import journal
from .phase7_budget import read
from .phase7_data import prior_index
from .qvalue_data import content

PANELS = {
    "switch-7-1": (360, "3c23318f5ca91bef034a5d54a2b296347db28d64959fab6482e00d3a11a9c250"),
    "live-8ab-2": (288, "a869cdf9b722ac09a636328fafc91dcc4a868c0e8089d91597e8654d7d1a7b3c"),
    "transfer-8cd-1": (384, "b387ea4db7d055f0bbc01f82a9cdcc838110016706c070e61fe102ba96d0c18f"),
}


def history():
    earlier = prior_index()
    for stage, (n, expected) in PANELS.items():
        p = ROOT/"runs"/stage/"panel"
        if (sha256(p/"hashes.json") != expected or inventory(p) != read(p/"hashes.json")
                or not read(p/"closure.json")["cleanup"]):
            raise ValueError("Invalid development panel")
        records = read(p/"games.json")
        if len(records) != n or any(r["result"] not in SCORE for r in records):
            raise ValueError("Invalid development population")
        check_partition(records, earlier)
        earlier.extend(records)
    return earlier


def switching(obs, chosen, label, following):
    """Descriptive only. Compare incoming risk to net HP lost by the next own request."""
    if not chosen.startswith("switch:"):
        return "stay", None, None
    if (label["commit_status"] != "verified" or label["intended_kind"] != "voluntary_switch"
            or label["execution"]["status"] != "switch_observed"):
        return "uncertain", None, None
    slot = int(chosen.split(":")[1])
    member, = (p for p in obs.own_team if p.slot == slot)
    risk, _ = revealed_threat(active_pair(obs)[1], member)
    loss = None
    if following is not None and following.turn in (obs.turn, obs.turn+1):
        after, = (p for p in following.own_team if p.slot == slot)
        if member.species != after.species:
            raise ValueError("Changed switch slot")
        if member.health.maximum and (not after.health.current or after.health.maximum == member.health.maximum):
            loss = (member.health.current-after.health.current)/member.health.maximum
    return "switch", risk, loss


def examples(path, games, counts, deadline):
    manifest = read(path/"freeze.json")
    for cell, cfg in manifest["configs"].items():
        if monotonic() >= deadline:
            raise TimeoutError("Encoding deadline")
        folder = path/cell
        run = sha256(folder/"run.json")
        proof = read(path/(cell+".json"))["audit"]
        if not proof["ok"] or read(folder/"run.json")["config"] != cfg:
            raise ValueError("Invalid cell")
        quarantine = proof["competition"]["excluded_clause_turn_mismatch"]
        labels = journal(folder/"privileged/labels.jsonl")
        rows = journal(folder/"decisions.jsonl")
        if rows.keys() != labels.keys():
            raise ValueError("Missing journal evidence")
        for battle in map(json.loads, (folder/"battles.jsonl").read_bytes().splitlines()):
            i = battle["match"]
            key = f"{run}:{i}"
            g = games.pop(key)
            status = "clause_mismatch" if i in quarantine else battle["winner"] or battle["status"]
            if (status != g["result"] or g["engine"] != (battle["engine_record"] or {}).get("sha256")
                    or g["agent"] != cfg["agent_a"] or g["opponent"] != cfg["agent_b"]
                    or g["match"] != i or (status in SCORE and battle["status"] != "completed")):
                raise ValueError("Changed outcome or assignment")
            if status not in SCORE:
                counts["excluded_games"] += 1
                continue
            counts["games"] += 1
            mine = [r for r in rows.values() if r["match"] == i and r["player"]=="a"]
            if len(mine) != len(g["ns"]):
                raise ValueError("Missing decisions")
            for j, row in enumerate(mine):
                uid = row["decision_id"]
                raw = row["observation"]
                obs = snapshot_from_dict(raw)
                label = labels[uid]
                if (uid != f"m{i}:a:r{obs.request_id}" or label["request_id"] != obs.request_id
                        or not snapshot_hash(raw) == row["snapshot_sha256"] == label["snapshot_sha256"]
                        or label["match"] != i or label["player"] != "a" or label["turn"] != obs.turn
                        or resolve_action(row["chosen_action"],obs,row["legal_mapping"]) != row["command"]):
                    raise ValueError("Bad decision link")
                counts["decisions"] += 1
                if obs.request_kind != "move" or not active_pair(obs):
                    counts["forced_or_missing_active"] += 1
                    continue
                state = features(obs)
                following = snapshot_from_dict(mine[j+1]["observation"]) if j+1<len(mine) else None
                action, risk, loss = switching(obs, row["chosen_action"], label, following)
                counts["positions"] += 1
                yield key, g["pack"], i//4, content(raw), state, SCORE[status], action, risk, loss


@dataclass
class Batch:
    game: np.ndarray
    pack: np.ndarray
    pair: np.ndarray
    fingerprint: np.ndarray
    state: np.ndarray
    score: np.ndarray
    action: np.ndarray
    risk: np.ndarray
    loss: np.ndarray
    base: np.ndarray
    matrix: np.ndarray

    @classmethod
    def make(cls, panels, forecast, deadline):
        counts = Counter()
        rows = []
        for p, data in panels:
            games = {r["key"]: r for r in data}
            if len(games) != len(data):
                raise ValueError("Duplicate game")
            rows.extend(examples(p, games, counts, deadline))
            if games:
                raise ValueError("Missing games")
        keys, packs, pairs, identities, x, y, action, risk, loss = map(np.asarray,zip(*rows))
        if len(set(keys)) != counts["games"]:
            raise ValueError("Game without a value request")
        tensor = torch.tensor(x, dtype=torch.float32)
        base = forecast.predict(tensor).astype(float)
        x = tensor.numpy()
        return cls(keys, packs, pairs, identities, x, y, action, risk.astype(float), loss.astype(float),
                   base, design(x, base)), counts

    def fit(self, mask):
        return {k:fit(self.matrix[mask], self.score[mask], self.game[mask], k) for k in WIDTHS}

    def crossfit(self):
        """Hold out every game in the same team pack together, across studies and opponents."""
        if set(self.pack) != {"dev1","dev2","dev3","transfer"}:
            raise ValueError("Incomplete pack split")
        pred = {k:np.full(len(self.game), np.nan) for k in WIDTHS}
        folds = {}
        for pack in sorted(set(self.pack)):
            test = self.pack == pack
            train_keys = set(self.game[~test])
            if train_keys.intersection(self.game[test]):
                raise ValueError("Overlapping fit and holdout")
            for k, model in self.fit(~test).items():
                pred[k][test] = model.predict(self.matrix[test])
            folds[str(pack)] = dict(fit_games=len(train_keys), test_games=len(set(self.game[test])),
                                    repeated=int(np.isin(self.fingerprint[test],self.fingerprint[~test]).sum()))
        return pred, folds

    def metrics(self, pred, seen=None):
        rows = dict(score=self.score, game=self.game, original=self.base, **pred)
        c = context(self.state)
        lead = c["lead"] >= 2
        late, switch = c["late"], self.action=="switch"
        masks = dict(all=np.ones(len(self.game),dtype=bool), late=late, lead=lead,
                     impaired=lead & c["impaired"], healthy=lead & ~c["impaired"],
                     disabled=lead & c["disabled"], wounded=lead & c["hurt"],
                     paralyzed=lead & c["paralyzed"], late_threat=late & c["threat"],
                     late_switch=late & switch, late_stay=late & (self.action=="stay"),
                     late_impaired=late & lead & c["impaired"], switch=switch)
        for name in ("impaired","healthy","late"):
            mask = masks[name]
            idx = np.unique(self.game[mask], return_index=True)[1]
            first = np.zeros_like(mask)
            first[np.flatnonzero(mask)[idx]] = True
            masks["first_"+name] = first
        if seen is not None:
            fresh = ~np.isin(self.fingerprint,seen)
            masks.update(novel=fresh, late_novel=late & fresh)
        masks.update({str(k):late & (self.pack==k) for k in sorted(set(self.pack))})

        def evaluate(mask):
            return average({k:v[mask] for k,v in rows.items()})

        metrics = {k:evaluate(mask) for k,mask in masks.items()}
        if seen is not None:
            metrics["blocks"] = {k: [dict(pack=p,pair=i,**evaluate(masks[k] & (self.pack==p) & (self.pair==i)))
                                     for p,i in product(PACKS, range(6))]
                                 for k in ("late","all","impaired","first_impaired","late_novel")}
        common = switch & np.isfinite(self.risk) & np.isfinite(self.loss)
        metrics["switch_cost"] = dict(verified=int(switch.sum()), unknown=int((self.action=="uncertain").sum()),
                                      known_exposure=int(np.isfinite(self.risk).sum()),
                                      next_request=int(np.isfinite(self.loss).sum()), matched=int(common.sum()),
                                      mean_exposure=float(self.risk[common].mean()) if common.any() else None,
                                      mean_net_loss=float(self.loss[common].mean()) if common.any() else None)
        return metrics
