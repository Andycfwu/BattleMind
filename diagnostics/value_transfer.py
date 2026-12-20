"""Read-only calibration on completed comparison games, never projected states."""
import argparse
from collections import Counter
import json
from pathlib import Path

import numpy as np
import torch

from battlemind.comparison import BUDGET, HOME, PLAN, inventory, write
from battlemind.comparison_stats import SCORE, metrics
from battlemind.environment import ROOT, sha256
from battlemind.labels import read_jsonl, snapshot_hash
from battlemind.schema import snapshot_from_dict
from battlemind.value_data import weights
from battlemind.value_phase2 import VERSION, features, mask_for, probabilities, restore

MODEL = ROOT/"runs/value-phase2-1"
FREEZE = "5d23c7b1958f8f3e71a270b63c5e1acfecca86e29aad56b31c44506a1f8625ec"


def read(path):
    return json.loads(path.read_bytes())


def evidence(phase):
    return HOME/("4b-balance" if phase=="4b" else phase)


def phase_records(phase):
    path = evidence(phase)
    ledger = read(HOME/"ledger.json")
    digests = read(path/"hashes.json")
    if (inventory(path) != digests
            or phase == "3e" and sha256(path/"hashes.json") !=
            "2196a3d48e4f76d17d12cf58553b7569407bfa86289503750d8d5636c91ab1c9"):
        raise ValueError("Comparison inventory changed")
    frozen, closed = read(path/"freeze.json"), read(path/"closure.json")
    games = read(path/"games.json")
    if (ledger["plan"] != sha256(PLAN) or ledger["plan"] != sha256(HOME/PLAN.name)
            or frozen["budget"] != BUDGET or frozen["phase"] != phase
            or ledger["jobs"]["4b-balance" if phase=="4b" else phase+"-collect"]["state"] != "ok"
            or closed["status"] != "audited" or not closed["cleanup"]
            or closed["requested"] != len(games) or ledger["phases"][phase]["requested"] != len(games)
            or metrics(games, BUDGET["phases"][phase], BUDGET["bootstrap"]) != read(path/"metrics.json")):
        raise ValueError("Expected a closed comparison with reproducible metrics")
    if any(g["result"] not in (*SCORE, "truncated", "clause_mismatch") for g in games):
        raise ValueError("Unexpected failure in audited phase")
    if phase == "4b":
        from battlemind.balance_4b import check_original, INVENTORY
        check_original(HOME/"4b",inventory)
        if frozen["prior_inventory"] != INVENTORY:
            raise ValueError("Wrong prior inventory")
        before = read(HOME/"4b"/"hashes.json")
        digests.update({k:v for k,v in before.items() if "/" in k})
    return frozen, games, digests


def load_values(frozen, games):
    files = ("freeze.json", "full.json", "material_only.json", "partitions.json", "inputs.json", "report.json")
    hashes = {file:sha256(MODEL/file) for file in files}
    freeze = read(MODEL/"freeze.json")
    if (hashes["freeze.json"] != FREEZE or hashes["full.json"] != BUDGET["references"]["runs/value-phase2-1/full.json"]
            or any(hashes[f] != freeze[f] for f in ("full.json", "material_only.json"))):
        raise ValueError("Changed Phase 2 checkpoint or freeze")
    source = read(MODEL/"report.json")["source"]
    for name in ("value_data.py", "value_network.py", "value_phase2.py", "VALUE-PHASE2-PLAN.md"):
        key = ("src/battlemind/" if name.endswith(".py") else "docs/") + name
        if (sha256(ROOT/key) != source[name]
                or name.endswith(".py") and frozen["source"][key] != source[name]):
            raise ValueError(f"Incompatible Phase 2 source {name}")
    # Phase 2 indexed absolute Windows paths. Only archived digests are used,
    # never the old paths or the private log payloads.
    older = read(MODEL/"partitions.json")
    inputs = read(MODEL/"inputs.json")
    runs = {h for p,h in inputs.items() if p.endswith("run.json")}
    engines = {h for p,h in inputs.items() if p.endswith(".log.json")}
    if (Counter(older.values()) != dict(development_fit=72, development_check=24, evaluation=288, excluded=48)
            or runs != {k.split(":")[0] for k in older} or len(engines) != len(older)
            or any(g["key"] in older or g["engine"] in engines for g in games)):
        raise ValueError("Invalid or overlapping Phase 2 battle identities")
    models = {name:restore(MODEL/f"{name}.json", name) for name in ("full", "material_only")}
    return models, dict(version=VERSION, hashes=hashes, source=source, disjoint_historical_games=len(older))


def positions(directory, frozen, games, digests):
    remaining = {g["key"]:g for g in games}
    engines = [g["engine"] for g in games if g["engine"]]
    if len(remaining) != len(games) or len(set(engines)) != len(engines):
        raise ValueError("Repeated game")
    records, xs = [], []
    for cell, config in frozen["configs"].items():
        raw = directory/cell
        if directory.name == "4b-balance" and not raw.exists():
            raw = HOME/"4b"/cell
        run = digests[f"{cell}/run.json"]
        audit = read(directory/f"{cell}.json")["audit"]
        excluded = set(audit["competition"]["excluded_clause_turn_mismatch"])
        battles = read_jsonl(raw/"battles.jsonl")
        if not audit["ok"] or len(battles) != config["battles"]:
            raise ValueError("Missing cell audit or battle")
        outcomes = {}
        for b in battles:
            i = b["match"]
            g = remaining.pop(f"{run}:{i}")
            expected = "clause_mismatch" if i in excluded else b["winner"] or b["status"]
            if (g["result"] != expected or g["engine"] != (b["engine_record"] or {}).get("sha256")
                    or g["agent"] != config["agent_a"] or g["opponent"] != config["agent_b"]
                    or cell != f'{g["cycle"]}-{g["pack"]}-{g["opponent"]}-{g["agent"]}'):
                raise ValueError("Battle and game index disagree")
            if expected in SCORE:
                if b["status"] != "completed" or not g["engine"]:
                    raise ValueError("Missing normal terminal")
                outcomes[i] = g
        if len(outcomes) != audit["competition"]["verified_terminals"]:
            raise ValueError("Unverified outcomes")
        seen, counts = set(), Counter()
        with (raw/"decisions.jsonl").open("rb") as stream:
            for d in map(json.loads, stream):
                g = outcomes.get(d["match"])
                if g is None:
                    continue
                if d["decision_id"] in seen or snapshot_hash(d["observation"]) != d["snapshot_sha256"]:
                    raise ValueError("Repeated or changed observation")
                seen.add(d["decision_id"])
                counts[d["match"]] += 1
                xs.append(features(snapshot_from_dict(d["observation"])))
                records.append((g["key"], d["player"], g["pack"], g["agent"], d["player"] == g["result"]))
        if any(counts[b["match"]] != b["decisions"] for b in battles if b["match"] in outcomes):
            raise ValueError("Missing positions")
    if remaining or len({r[0] for r in records}) != sum(g["result"] in SCORE for g in games):
        raise ValueError("Incomplete battle coverage")
    if not records:
        raise ValueError("No audited complete games")
    return records, torch.from_numpy(np.stack(xs))


def calibration(y, pred, w, keys):
    if not np.isfinite(pred).all() or np.any((pred < 0) | (pred > 1)):
        raise ValueError("Invalid value prediction")
    p = np.clip(pred.astype(float), 1e-7, 1-1e-7)
    bins = []
    for i in range(5):
        mask = (p*5).astype(int) == i
        bins.append(dict(lower=i/5, rows=int(mask.sum()), games=len(set(keys[mask])),
                         mass=float(w[mask].sum()/w.sum()),
                         predicted=float(np.average(p[mask], weights=w[mask])) if mask.any() else None,
                         observed=float(np.average(y[mask], weights=w[mask])) if mask.any() else None))
    return dict(brier=float(np.average((p-y)**2, weights=w)),
                log_loss=float(np.average(-y*np.log(p)-(1-y)*np.log1p(-p), weights=w)),
                predicted=float(np.average(p, weights=w)), bins=bins)


def summarize(records, predictions):
    keys, side, pack, agent, won = map(np.asarray, zip(*records, strict=True))
    y, w = won.astype(float), weights(records)

    def panel(mask):
        result = {}
        for name, subset in (("both", mask), ("a", mask & (side=="a")), ("b", mask & (side=="b"))):
            result[name] = dict(rows=int(subset.sum()), games=len(set(keys[subset])),
                observed=float(np.average(y[subset], weights=w[subset])),
                **{k:calibration(y[subset], p[subset], w[subset], keys[subset]) for k,p in predictions.items()})
        return result

    return dict(overall=panel(np.ones(len(y), dtype=bool)),
                by_pack={k:panel(pack==k) for k in np.unique(pack).tolist()},
                by_agent={k:panel(agent==k) for k in np.unique(agent).tolist()})


def run(phase: str, output: Path):
    if output.exists():
        raise FileExistsError(output)
    if any(output.resolve().is_relative_to(p.resolve()) for p in (MODEL, evidence(phase), *(HOME/k for k in BUDGET["phases"]))):
        raise ValueError("Write outside frozen evidence directories")
    torch.set_num_threads(1)
    frozen, games, digests = phase_records(phase)
    models, provenance = load_values(frozen, games)
    records, x = positions(evidence(phase), frozen, games, digests)
    preds = {k:probabilities(nets, x*mask_for(k)).mean(0) for k,nets in models.items()}
    preds["constant"] = np.full(len(records), .5)
    outcomes = Counter(g["result"] for g in games)
    report = dict(version="real-position-transfer-1", phase=phase, script=sha256(Path(__file__)),
        phase_inventory=sha256(evidence(phase)/"hashes.json"), phase_metrics=digests["metrics.json"],
        model=provenance, requested=len(games), excluded=dict(caps=outcomes["truncated"],
        quarantined=outcomes["clause_mismatch"]), draws=outcomes["draw"],
        target="Observed outright win. Draws are non-wins on each side. Constant reference 0.5.",
        scope="Equal games, equal sides, equal decisions within side. Actual positions only. No causal action ranking.",
        **summarize(records, preds))
    write(output, report)
    for side, result in report["overall"].items():
        print(side, result["games"], result["rows"], "Brier / log loss",
              {k:(result[k]["brier"], result[k]["log_loss"]) for k in preds})
    print(output, sha256(output))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--phase", choices=("3e", "4a", "4b", "4c", "final"), required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    run(args.phase, args.output)
