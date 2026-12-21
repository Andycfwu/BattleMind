"""Portable paired statistics for Phase 7D. Reuse the four-game 7C estimator."""
import json
from pathlib import Path

from .weighted_results import blocks, report

PUBLIC = Path(__file__).resolve().parents[1]/"docs/phase7d"
CONTROLS = ("sampled", "half", "network", "tactical")


def aggregate(rows):
    # Adapt the two columns expected by 7C. No mixing of the historical experiments.
    return {arm: blocks(dict(game=row["game"], block=row["block"],
                             metrics={"sampled": row["metrics"][arm], "weighted": row["metrics"]["hybrid"]})
                        for row in rows if "metrics" in row) for arm in CONTROLS}


def paired(table):
    if set(table) != set(CONTROLS):
        raise ValueError("Missing comparisons")
    primary = table["sampled"]
    if any([(r["block"], r["games"], r["positions"], r["sums"][1]) for r in rows] !=
           [(r["block"], r["games"], r["positions"], r["sums"][1]) for r in primary]
           for rows in table.values()):
        raise ValueError("Unpaired hybrid population")
    result = {}
    for arm in CONTROLS:
        r = report(table[arm])
        result[arm] = dict(control=r.pop("sampled"), hybrid=r.pop("weighted"), **r)
    return result


def checks(summary, comparison):
    main = comparison["sampled"]
    return dict(regret_vs_sampled=main["paired95"]["regret"][1] < 0,
                regret_vs_half=comparison["half"]["paired95"]["regret"][1] < 0,
                agreement=main["difference"]["agreement"] >= 0,
                transitions=summary["nodes"]["sampled"] == summary["nodes"]["hybrid"],
                latency=summary["one_turn_ms"]["hybrid"][1] <= 1.2*summary["one_turn_ms"]["sampled"][1],
                integrity=summary["verified"])


if __name__ == "__main__":
    data = paired(json.loads((PUBLIC/"blocks.json").read_bytes()))
    gates = checks(json.loads((PUBLIC/"summary.json").read_bytes()), data)
    print(json.dumps(dict(comparison=data, checks=gates), allow_nan=False, indent=2))
