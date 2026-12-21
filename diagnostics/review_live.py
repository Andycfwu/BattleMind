"""Read-only closing check and mechanism analysis of the consumed Phase 8 experiment."""
from collections import Counter
import json
from statistics import mean

import numpy as np

from .competitive_budget import digest, reconcile
from .live_budget import OUT, PANEL, STARTUP, FAILED, PLAN, code
from .live_results import ARMS, report
from .phase7_budget import read


def review():
    ledger = read(OUT/"ledger.json")
    if (ledger["state"] != "ok" or ledger["code"] != code() or digest(STARTUP) != FAILED
            or digest(OUT/PLAN.name) != digest(PLAN) or ledger["inventory"] != digest(PANEL/"hashes.json")):
        raise ValueError("No verified complete study")
    actual = {p.relative_to(PANEL).as_posix(): digest(p) for p in PANEL.rglob("*")
              if p.is_file() and p != PANEL/"hashes.json"}
    if actual != read(PANEL/"hashes.json"):
        raise ValueError("Panel files changed")
    rebuilt = dict(ledger)
    reconcile(PANEL, rebuilt)
    if ledger != rebuilt or not read(PANEL/"closure.json")["cleanup"]:
        raise ValueError("Budget or closure mismatch")
    results = read(PANEL/"metrics.json")
    rows = read(PANEL/"schedule.json")
    if any(results[k] != v for k, v in report(rows).items()):
        raise ValueError("Analysis mismatch")
    data = {arm: Counter() for arm in ARMS}
    latencies = {arm: [] for arm in ARMS}
    totals = Counter()
    effects, changed_choices, thunder_wave = Counter(), Counter(), Counter()
    raw = []
    by_game = []
    for cell, config in read(PANEL/"freeze.json")["configs"].items():
        p = PANEL/cell
        evidence = read(PANEL/(cell+".json"))
        if (read(p/"run.json")["config"] != config or not evidence["audit"]["ok"]
                or "now listening on 127.0.0.1:8000" not in (p/"server.log").read_text()):
            raise ValueError("Configuration, binding or cell audit mismatch")
        arm = config["agent_a"]
        data[arm].update(evidence["search"])
        totals["warnings"] += evidence["summary"]["client_warning_records"]
        totals["invalid"] += evidence["summary"]["invalid_action_incidents"]
        totals["opponent_decisions"] += evidence["reference_decisions"]
        counts = Counter()
        with (p/"privileged/labels.jsonl").open("rb") as labels:
            announcements = {r["decision_id"]: r["execution"]["status"] for r in map(json.loads, labels)}
        with (p/"decisions.jsonl").open("rb") as f:
            for row in map(json.loads, f):
                if row["player"] == "a":
                    latencies[arm].append(row["policy_ns"]/1e6)
                    d = row["policy_evaluation"]
                    if arm == ARMS[2] and d["chosen_action"] != d["half_choice"]:
                        counts[row["match"]] += 1
                        changed_choices[d["chosen_action"]] += 1
                        if d["chosen_action"] == "move:thunderwave":
                            thunder_wave[announcements[row["decision_id"]]] += 1
                        before, after = (d[k].split(":")[0] for k in ("half_choice", "chosen_action"))
                        effects[before+" to "+after] += 1
        roles = set()
        quarantine = evidence["audit"]["competition"]["excluded_clause_turn_mismatch"]
        with (p/"battles.jsonl").open("rb") as f:
            for b in map(json.loads, f):
                i = b["match"]
                role = b["player_roles"]["a"]
                roles.add((i//4, b["team_indices"]["a"], role))
                totals[role] += 1
                if arm == ARMS[2]:
                    by_game.append(counts[i])
                totals["attempts"] += b["labels"]["attempts"]
                totals["unknown"] += b["labels"]["unknown_intended_choices"]
                result = "clause_mismatch" if i in quarantine else b["winner"] or b["status"]
                raw.append(dict(agent=arm, pack=cell.split("-")[1], opponent=config["agent_b"],
                                match=i, result=result, turns=b["turns"]))
        if len(roles) != 24:
            raise ValueError("Unbalanced slots")
    if raw != rows or data != results["decisions"] or sum(effects.values()) != data[ARMS[2]]["vs_half"]:
        raise ValueError("Changed game or intervention summary")
    for arm in ARMS:
        if not np.allclose(np.percentile(latencies[arm], [50, 95, 99]), results["latency_ms"][arm]):
            raise ValueError("Latency mismatch")
    turns = {arm: mean(r["turns"] for r in rows if r["agent"] == arm and r["result"] in ("a","b","draw"))
             for arm in ARMS}
    return dict(attempts_and_roles=totals, changes=effects, games_with_changes=sum(bool(n) for n in by_game),
                changed_choices=changed_choices, thunder_wave=thunder_wave,
                completed_mean_turns=turns, ledger=digest(OUT/"ledger.json"), inventory=ledger["inventory"])


if __name__ == "__main__":
    print(json.dumps(review(), indent=2))
