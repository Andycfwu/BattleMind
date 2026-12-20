"""Read-only cross-check and compact tables for each frozen comparison."""
from collections import Counter
import json
from pathlib import Path
import sys

from battlemind.comparison import BUDGET, HOME, inventory
from battlemind.comparison_stats import metrics
from battlemind.environment import sha256


def read(path: Path):
    return json.loads(path.read_bytes())


def assess(phase: str) -> None:
    directory = HOME/("4b-balance" if phase=="4b" else phase)
    if phase == "4b":
        from battlemind.balance_4b import check_original
        check_original(HOME/"4b",inventory)
    frozen = read(directory/"freeze.json")
    digest = read(directory/"hashes.json")
    if inventory(directory) != digest:
        raise ValueError("Phase inventory differs")
    games = read(directory/"games.json")
    cells = [read(directory/f"{k}.json") for k in frozen["configs"]]
    observed = read(directory/"metrics.json")
    if observed != metrics(games, BUDGET["phases"][phase], BUDGET["bootstrap"]):
        raise ValueError("Failed to reproduce metrics")
    ledger = read(HOME/"ledger.json")
    job = ledger["jobs"]["4b-balance" if phase=="4b" else phase+"-collect"]
    if ledger["phases"][phase]["requested"] != len(games) or job["state"] != "ok":
        raise ValueError("Collection not closed")
    print(phase, len(digest), "files", len(games), "requests", "metrics",digest["metrics.json"],
          "freeze",digest["freeze.json"],"inventory",sha256(directory/"hashes.json"))
    print("Totals", {key:sum(c["summary"][key] for c in cells) for key in
          ("invalid_action_incidents","truncated","timeout","cancelled","crash","decisions",
           "client_warning_records","unexpected_client_warning_records")})
    print("Verified decisions, unknown labels, verified terminals",
          sum(c["audit"]["neural_decisions"] for c in cells),
          sum(c["summary"]["labels"]["unknown_intended_choices"] for c in cells),
          sum(c["audit"]["competition"]["verified_terminals"] for c in cells))
    directories = [directory] + ([HOME/"4b"] if phase == "4b" else [])
    print("Game data MiB",round(sum(p.stat().st_size for d in directories
                                    for p in d.rglob("*") if p.is_file())/2**20,2))
    for name in ([phase+"-collect","4b-balance"] if phase=="4b" else [phase+"-collect"]):
        print(name, {k:ledger["jobs"][name][k] for k in ("state","seconds","sampled_cpu_seconds","peak_tree_rss")})
    for arm, panel in observed["agents"].items():
        print(arm, "W/L/D, score, Wilson CI, mean turns, ms")
        tactics = Counter()
        for config, cell in zip(frozen["configs"].values(), cells, strict=True):
            if config["agent_a"] == arm and "review" in cell:
                tactics.update(cell["review"]["counts"])
        if tactics:
            print("Menu diagnostics",dict(tactics))
        for label, group in [("total",panel), *panel["opponent"].items(), *panel["pack"].items()]:
            print(label, "/".join(str(group[k]) for k in ("wins","losses","draws")),
                *[round(x*100,2) for x in (group["score"],*group["wilson_95"])],
                round(group["mean_completed_turns"],2),
                *[round(t,3) for t in group["policy_ms"].values()])
        print(" ".join(f"{k}={v}" for k,v in panel["counts"].items()
              if not k.startswith(("early_","middle_","late_","endgame_","move_","execution_"))))
    for pair, r in observed["differences"].items():
        print(pair, [round(x*100,2) for x in (r["delta"], *r["interval_95"], *r["missing_bounds"])],
              "gate",r["positive_gate"])
    counts = Counter()
    for g in games:
        counts.update(g["counts"])
    print("Aggregate", {k:v for k,v in counts.items() if not k.startswith(
        ("early_", "middle_", "late_", "endgame_", "route_", "request_","move_","execution_"))})
    for k in ("early","middle","late","endgame"):
        print(k,[counts[f"{k}_{x}"] for x in ("games","decisions","ordinary","v2_disagreement",
              "stayed_disabled","low_foe_hp_attack_available","low_foe_hp_passed_attack")])
    for population in ("a","b","draw"):
        selected = [g for g in games if g["result"] == population]
        print(population,len(selected),"games with at least one", Counter(
            k for g in selected for k in g["examples"]))
    for pattern in ("stayed_disabled","low_foe_hp_passed_attack","heal_at_full","repeated_no_damage",
                    "healing_passed_low_hp","changed_vs_base","unfamiliar_species","faint_with_switch"):
        first = next((g for g in games if pattern in g["examples"] and g["result"] == "b"),None)
        if first:
            print(first["cycle"],first["pack"],first["opponent"],first["agent"],pattern,
                  first["examples"][pattern])


if __name__ == "__main__":
    assess(sys.argv[1])
