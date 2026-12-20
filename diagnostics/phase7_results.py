"""Read-only Phase 7 panel comparison from aggregate block sums. NumPy only."""
import argparse
import csv
from itertools import product
import json
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[1]
PLAN = json.loads((ROOT / "configs/phase7.json").read_bytes())
PANEL = PLAN["phases"]["panel"]
PUBLIC = ROOT / "docs/phase7"
MODELS = ("frequency", "calibrated", "adaptive", "fixed_branch", "state", "public")
METRICS = ("switch_brier", "switch_log_loss", "log_loss", "brier", "top1", "predicted_switch")
FIELDS = ("pack", "reference", "pair", "scored", "games", "rows", "switches", "rate_sum",
          *(m + "_" + q for m in MODELS for q in METRICS))
ORDER = list(product(PANEL["packs"], PANEL["opponents"], range(6)))


def load_blocks(stream):
    reader = csv.reader(stream)
    if tuple(next(reader, ())) != FIELDS:
        raise ValueError("Invalid panel columns")
    records = {}
    for pack, foe, pair, scored, games, rows, switches, prevalence, *nums in reader:
        key = pack, foe, int(pair)
        scored, games, rows, switches = map(int, (scored, games, rows, switches))
        values = np.array(nums, dtype=float).reshape(len(MODELS), len(METRICS))
        rate = float(prevalence)
        if (key in records or not 0 <= games <= scored <= 4 or not games <= rows
                or not 0 <= switches <= rows or bool(games) != bool(rows)
                or not 0 <= rate <= games + 1e-9 or bool(rate) != bool(switches)
                or (switches < rows and rate >= games)
                or not np.isfinite(values).all() or (values < 0).any()
                or (values > games * np.array([1, 17, 17, 2, 1, 1]) + 1e-9).any()):
            raise ValueError("Invalid forecast block")
        records[key] = [scored, games, rows, switches, rate, *values.ravel()]
    if records.keys() != set(ORDER):
        raise ValueError("Missing or extra team-pair blocks")
    return np.array([records[k] for k in ORDER], dtype=float)


def averages(blocks):
    scored, games, rows, switches, rate, *sums = blocks.sum(0)
    if not games:
        raise ValueError("No eligible games")
    matrix = np.reshape(sums, (len(MODELS), len(METRICS))) / games
    return dict(scored=int(scored), games=int(games), rows=int(rows), switches=int(switches),
                observed=float(rate / games),
                models={m: dict(zip(METRICS, map(float, v), strict=True))
                        for m, v in zip(MODELS, matrix, strict=True)})


def row_weights(rng, draws, sync):
    # One multiplicity per four-game block. Match these across all compared methods.
    groups = len(PANEL["packs"]) * (1 if sync else len(PANEL["opponents"]))
    counts = rng.multinomial(6, np.full(6, 1/6), size=(draws, groups))
    if sync:
        counts = np.repeat(counts, len(PANEL["opponents"]), axis=1)
    return counts.reshape(draws, -1)


def intervals(blocks, *, sync=False):
    opts = PLAN["bootstrap"]
    mult = row_weights(np.random.default_rng(opts["seed"]), opts["draws"], sync)
    mass = mult @ blocks[:, 1]
    if (mass <= 0).any():
        raise ValueError("Empty resampled panel")
    sums = blocks[:, 5:].reshape(len(blocks), len(MODELS), len(METRICS))
    delta = sums[:, -1:] - sums[:, :-1]
    draws = (mult @ delta.reshape(len(blocks), -1)) / mass[:, None]
    endpoints = np.percentile(draws, [2.5, 97.5], axis=0).reshape(2, len(MODELS)-1, -1)
    centers = delta.sum(0) / blocks[:, 1].sum()
    return {m: {k: dict(estimate=float(centers[i, j]), interval_95=endpoints[:, i, j].tolist())
                for j, k in enumerate(METRICS[:4])}
            for i, m in enumerate(MODELS[:-1])}


def population(scored, sources):
    cfg = PLAN["gate"]
    return dict(coverage=scored >= cfg["min_completed"] * PANEL["games"],
                diverse=sum(n >= cfg["min_switches"] for n in sources.values()) >= cfg["min_sources"])


def gate(interval, probe, support):
    cfg = PLAN["gate"]
    n, changed = probe["requests"], probe["changes"]
    counts = probe["by_reference"]
    if (set(counts) != set(PANEL["opponents"]) or type(n) is not int or type(changed) is not int
            or not 0 <= changed <= probe["searched"] <= n <= PANEL["games"] * PLAN["probe"]["per_game"]
            or n == 0 or sum(v["requests"] for v in counts.values()) != n
            or sum(v["changes"] for v in counts.values()) != changed
            or sum(v["searched"] for v in counts.values()) != probe["searched"]
            or any(not 0 <= v["changes"] <= v["searched"] <= v["requests"] for v in counts.values())):
        raise ValueError("Inconsistent replay support")
    checks = dict(**support,
        beats_frequency=interval["frequency"]["switch_brier"]["interval_95"][1] < 0,
        beats_adaptive=interval["adaptive"]["switch_brier"]["interval_95"][1] < 0,
        retained_joint=interval["adaptive"]["log_loss"]["interval_95"][1] <= cfg["max_log_loss_increase"],
        action_count=changed >= cfg["min_changes"], action_rate=changed / n >= cfg["min_change_rate"],
        changed_sources=sum(v["changes"] > 0 for v in counts.values()) >= cfg["min_changed_sources"])
    return dict(checks=checks, ready=all(checks.values()))


def report(stream, probe):
    blocks = load_blocks(stream)
    mask = np.array([k[1] for k in ORDER])
    by_reference = {m: averages(blocks[mask == m]) for m in PANEL["opponents"]}
    overall = averages(blocks)
    support = population(overall["scored"], {m: v["switches"] for m, v in by_reference.items()})
    if not all(support.values()):
        raise ValueError("Insufficient coverage or reference diversity")
    primary = intervals(blocks)
    return dict(overall=overall, by_reference=by_reference, public_minus=primary,
                synchronized=intervals(blocks, sync=True), decision=gate(primary, probe, support))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--directory", type=Path, default=PUBLIC)
    parser.add_argument("--json", action="store_true")
    opts = parser.parse_args()
    probe = json.loads((opts.directory / "replay.json").read_bytes())
    with (opts.directory / "blocks.csv").open(encoding="ascii", newline="") as f:
        result = report(f, probe)
    if opts.json:
        print(json.dumps(result, allow_nan=False, indent=2))
        return
    overall = result["overall"]
    print(f'{overall["games"]} represented games, {overall["rows"]} decisions, {overall["switches"]} switches')
    print(f'Observed switch rate, game weighted {overall["observed"]:.2%}')
    print("Model          switch Brier    switch rate    eight-way loss")
    for model, q in overall["models"].items():
        print(f'{model:14} {q["switch_brier"]:12.6f} {q["predicted_switch"]:14.2%} {q["log_loss"]:17.6f}')
    for control in ("frequency", "adaptive"):
        delta = result["public_minus"][control]["switch_brier"]
        lo, hi = delta["interval_95"]
        print(f'Brier difference vs {control} {delta["estimate"]:+.6f} [{lo:+.6f}, {hi:+.6f}]')
    print(f'Changed choices {probe["changes"]}/{probe["requests"]} on replay')
    print("Ready for a playing comparison" if result["decision"]["ready"] else "Hold the playing comparison")
    print("Failed criteria", [k for k, v in result["decision"]["checks"].items() if not v])


if __name__ == "__main__":
    main()
