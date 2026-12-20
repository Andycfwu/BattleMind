"""Read-only review of frozen inputs. Writes only the Phase 7 review directory."""
from collections import Counter
from dataclasses import asdict
import json

import numpy as np
import torch

from battlemind.comparison import check_partition, ensure_closed, inventory, write
from battlemind.comparison_stats import SCORE
from battlemind.competitive import load_models
from battlemind.labels import read_jsonl
from battlemind.planning.switching import load
from .campaign_audit import check_dispatch
from .phase6_collect import schedule
from .phase7_budget import OUT, authorized, output_digest, read
from .phase7_data import Batch, cell, prior_index, sources
from .phase7_panel import check_inputs
from .phase7_quality import audit_evidence, distributions, evidence, export, slices, verify_export
from .phase7_replay import probe
from .phase7_results import PANEL, population


def check_panel(ledger):
    folder = OUT / "panel"
    meta = read(folder / "freeze.json")
    fixed, _, trained = check_inputs(ledger)
    if (meta["source"] != sources() or meta["controls"] != fixed or meta["training"] != trained
            or meta["frozen"] != ledger["frozen"] or read(folder / "closure.json")["status"] != "audited"):
        raise ValueError("Panel freeze changed")
    expected = {k: asdict(c) for k, _, _, c in schedule(PANEL)}
    if json.loads(json.dumps(expected)) != meta["configs"]:
        raise ValueError("Unexpected panel configuration")
    check_dispatch(expected, read_jsonl(folder / "requests.jsonl"))
    listed = read(folder / "games.json")
    prior = prior_index()
    check_partition(listed, prior)
    games = {g["key"]: g for g in listed}
    if (len(games) != PANEL["games"] or len(listed) != len(games) or meta["previous_games"] != len(prior)
            or set(games) & set(read(OUT / "learn/partitions.json"))):
        raise ValueError("Incorrect or overlapping panel membership")
    hashes = read(folder / "hashes.json")
    folders, profile, rows = [], {}, []
    for name, pack, cycle, cfg in schedule(PANEL):
        run = hashes[name + "/run.json"]
        path = folder / name
        audit = read(folder / (name + ".json"))
        if not audit["audit"]["ok"] or audit["summary"]["invalid_action_incidents"]:
            raise ValueError("Missing audit or illegal action")
        for i in range(24):
            game = games[f"{run}:{i}"]
            if (game["pack"], game["cycle"], game["match"], game["agent"], game["opponent"]) != (
                    pack, cycle, i, cfg.agent_a, cfg.agent_b):
                raise ValueError("Wrong schedule assignment")
        counts = Counter()
        observed = list(cell(path, run, games, counts, observer="a"))
        if sum(counts.values()) != audit["audit"]["neural_decisions"]:
            raise ValueError("Missing decision coverage")
        rows.extend(observed)
        profile[name] = dict(counts=counts, warnings=audit["summary"]["known_gen1_annotation_warnings"],
                             style=cfg.agent_b, switches=sum(r.y < 2 for r in observed))
        folders.append((path, run))
    scored = sum(g["result"] in SCORE for g in listed)
    support = Counter(r.opponent for r in rows if r.y < 2)
    ok = population(scored, support)
    return games, folders, rows, dict(cells=profile, support=support, scored=scored, criteria=ok)


def review():
    ledger = authorized("review")
    torch.set_num_threads(1)
    torch.use_deterministic_algorithms(True)
    folder = OUT / "review"
    folder.mkdir(exist_ok=False)
    ensure_closed(8000)
    games, folders, rows, diagnostics = check_panel(ledger)
    write(folder / "support.json", diagnostics)
    if all(diagnostics["criteria"].values()):
        models, _ = load_models(["plan-adaptive"])
        heads = load(OUT / "learn", ledger["jobs"]["learn"]["inventory"])
        data = Batch.make(rows)
        p = distributions(data, models, heads)
        path = folder / "forecasts.jsonl"
        evidence(path, data, p)
        # Cold reload both sets of weights before reconstructing every prediction.
        again, _ = load_models(["plan-adaptive"])
        reloaded = load(OUT / "learn", ledger["jobs"]["learn"]["inventory"])
        q = distributions(data, again, reloaded)
        if any(not np.array_equal(p[m], q[m]) for m in p):
            raise ValueError("Unstable inference across checkpoint reload")
        audit_evidence(path, data, q)
        scores = slices(data, p)
        write(folder / "breakdown.json", scores)
        export(folder / "blocks.csv", list(games.values()), data, p)
        print("Verified", len(data.rows), "identical snapshot forecasts. Checking action changes.")
        saved = {(row.game, row.uid): {k: p[k][i] for k in ("adaptive", "public")}
                 for i, row in enumerate(data.rows)}
        replay, example = probe(folders, games, models, heads["public"], folder / "actions.jsonl", saved)
        write(folder / "replay.json", replay)
        if example:
            write(folder / "first-change.json", example)
        report = verify_export(folder, replay, scores)
        print("Replay", replay, "recommendation", report["decision"])
    else:
        print("Insufficient reference diversity or terminal coverage. No comparisons.", diagnostics)
    ensure_closed(8000)
    for job in ("learn", "panel"):
        if output_digest(OUT / job) != ledger["jobs"][job]["inventory"]:
            raise ValueError("Inputs changed during review")
    check_inputs(ledger)
    write(folder / "audit.json", dict(source=sources(), cleanup=True,
          forecasts_reproduced=len(rows) if all(diagnostics["criteria"].values()) else 0,
          frozen_inputs={k: ledger["jobs"][k]["inventory"] for k in ("learn", "panel")}))
    write(folder / "hashes.json", inventory(folder))


if __name__ == "__main__":
    review()
