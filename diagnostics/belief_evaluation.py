"""Read-only Phase 4C evaluation. Only species and the current public reveals reach infer."""
import argparse
from collections import Counter, defaultdict
from functools import lru_cache
from itertools import combinations, groupby
from math import comb, isclose, isfinite, log
import os
from pathlib import Path
import time

import numpy as np
import orjson
from poke_env.data import to_id_str

from battlemind.comparison import BUDGET, HOME, write
from battlemind.comparison_stats import SCORE
from battlemind.environment import ROOT, sha256
from battlemind.labels import read_jsonl, snapshot_hash

if __package__:
    from diagnostics.value_transfer import phase_records, read
else:
    from value_transfer import phase_records, read

HASH_CHECK = "c172b799ef555d68da8695ee787209d7338cf634d48428776685efc432f6a58a"
MODES = ("global", "frequency", "conditional")
METRICS = ("log_loss", "brier", "top1", "top3", "top5")
WAITS = {"fight", "recharge", "struggle"}


def deadline():
    if time.monotonic() >= float(os.environ.get("BM_COMPARE_DEADLINE", "inf")):
        raise TimeoutError("Belief evaluation deadline")


def score(posterior, hidden: frozenset[str]) -> tuple:
    p = posterior.probabilities
    if (not hidden or "?" in hidden or "?" not in p or not isclose(sum(p.values()), 1, abs_tol=1e-8)
            or any(not isfinite(v) or not 0 <= v <= 1 for v in p.values())):
        raise ValueError("Invalid hidden target or belief probabilities")
    ranked = sorted(p.keys() - {"?"}, key=lambda m: (-p[m], m))
    if not ranked or p[ranked[0]] > 1/len(hidden) + 1e-8:
        raise ValueError("Invalid marginal probability for distinct hidden slots")
    truth = [p.get(m, 0.) for m in sorted(hidden)]
    n = len(hidden)
    return (-sum(log(max(x, 1e-12)) for x in truth)/n,
            1 + sum(x*x for x in p.values()) - 2*sum(truth)/n,
            *(len(hidden.intersection(ranked[:k]))/n for k in (1,3,5)),
            posterior.support, int(posterior.support == 0), p["?"], p[ranked[0]])


class Evaluation:
    def __init__(self, table, predictor=None):
        if predictor is None:
            from battlemind.move_belief import infer
            predictor = infer
        self.table = table
        self.observed = {s: set().union(*(moves for moves, _ in rows)) for s, rows in table.sets.items()}
        self.groups = defaultdict(list)
        self.census = Counter()
        # The cache key deliberately excludes labels, battle identity and source pack.
        self.predict = lru_cache(maxsize=4096)(
            lambda actor, reveals: tuple(predictor(table, actor, reveals, mode) for mode in MODES))

    def add(self, actor, reveals, truth, groups, n=1, weight=1.):
        predictions = self.predict(actor, tuple(sorted(reveals)))
        if (len(truth) != 4 or len(set(reveals)) != len(reveals)
                or not set(reveals) <= truth or len(reveals) >= 4):
            raise ValueError("Inconsistent hidden target")
        hidden = truth.difference(reveals)
        unseen = len(hidden - self.observed.get(actor, set()))/len(hidden)
        unsupported = len(hidden.difference(self.table.support.get(actor, ())))/len(hidden)
        scores = None
        if all(p is not None for p in predictions):
            if any(set(reveals).intersection(p.probabilities) for p in predictions):
                raise ValueError("Revealed move still in support")
            scores = tuple(score(p, hidden) for p in predictions)
        elif any(p is not None for p in predictions):
            raise ValueError("Inconsistent comparator coverage")
        row = (n, n*weight, unseen, unsupported, scores)
        for group in ("overall", f"reveal/{len(reveals)}", *groups):
            self.groups[group].append(row)

    def masks(self, actor, moves, groups, n=1):
        self.census["slots"] += n
        for r in range(4):
            for subset in combinations(sorted(moves), r):
                self.add(actor, subset, moves, groups, n, 1/(4*comb(4, r)))

    def report(self):
        return dict(census=dict(self.census),
                    groups={k: summarize(v) for k,v in self.groups.items() if not k.startswith("team/")})


def summarize(rows):
    eligible = sum(row[0] for row in rows)
    matched = [r for r in rows if r[-1] is not None]
    scored = sum(row[0] for row in matched)
    result = dict(eligible=eligible, scored=scored, abstentions=eligible-scored, coverage=scored/eligible,
                  unseen_target=sum(r[1]*r[2] for r in rows)/sum(r[1] for r in rows),
                  unsupported_target=sum(r[1]*r[3] for r in rows)/sum(r[1] for r in rows))
    if not matched:
        return result
    n, w = (np.array([r[i] for r in matched]) for i in (0, 1))
    for i, mode in enumerate(MODES):
        values = np.array([r[4][i] for r in matched])
        means = np.average(values[:, :-1], axis=0, weights=w)
        stats = dict(zip((*METRICS, "mean_support", "zero_support", "unknown_mass"), means.tolist(), strict=True))
        bins = np.minimum(4, (5*values[:, -1]).astype(int))
        calibration = []
        for j in range(5):
            mask = bins == j
            def average(k):
                return float(np.average(values[mask, k], weights=w[mask])) if mask.any() else None
            calibration.append(dict(lower=j/5, n=int(n[mask].sum()), mass=float(w[mask].sum()/w.sum()),
                                    predicted=average(-1), observed=average(2)))
        result[mode] = dict(**stats, calibration=calibration)
    result["conditional_minus_frequency"] = {m:result["conditional"][m]-result["frequency"][m] for m in METRICS}
    return result


def bootstrap(groups, draws, seed):
    # All masks of each slot travel together, with six slots per team.
    teams = [v for k,v in sorted(groups.items()) if k.startswith("team/")]
    if len(teams) != 8 or any(len(rows) != 90 for rows in teams):
        raise ValueError("Need complete eight-team static masks")
    weights = np.array([sum(r[1] for r in rows if r[4] is not None) for rows in teams])
    if not weights.all():
        return dict(clusters=8, reason="At least one team has no shared scored masks")
    changes = np.array([list(summarize(rows)["conditional_minus_frequency"].values()) for rows in teams])
    selected = np.random.default_rng(seed).integers(8, size=(draws, 8))
    means = (changes*weights[:,None])[selected].sum(1) / weights[selected].sum(1)[:,None]
    bounds = np.percentile(means, [2.5,97.5], axis=0).T
    return dict(clusters=8, draws=draws, seed=seed,
                conditional_minus_frequency_95=dict(zip(METRICS, bounds.tolist(), strict=True)))


def team(path: Path) -> dict:
    result = {}
    for block in path.read_text(encoding="utf8").strip().split("\n\n"):
        name, *lines = block.splitlines()
        moves = [to_id_str(line[2:]) for line in lines if line.startswith("- ")]
        if len(moves) != 4 or len(set(moves)) != 4:
            raise ValueError("Expected four distinct moves per local slot")
        result[to_id_str(name)] = frozenset(moves)
    if len(result) != 6:
        raise ValueError("Expected six distinct species")
    return result


def masks(table):
    local, human = Evaluation(table), Evaluation(table)
    original, hashes = set(), {}
    for pack in ("original", "qualification"):
        config = ROOT/BUDGET["teams"][pack]
        hashes[pack] = sha256(config)
        for i, file in enumerate(read(config)["teams"]):
            label = f"team/{pack}/{i}"
            hashes[label] = sha256(ROOT/file)
            for actor, moves in team(ROOT/file).items():
                tags = [pack, label]
                if pack == "original":
                    original.add((actor, moves))
                else:
                    tags.append("qualification_repeated" if (actor, moves) in original else "qualification_novel")
                local.masks(actor, moves, tags)
    path = HOME/"moves-check.json"
    if sha256(path) != HASH_CHECK:
        raise ValueError("Changed check records")
    data = read(path)
    if (data["version"] != "public-move-sets-1" or data["partition"] != "check"
            or data["coverage"]["games"] != 1086 or data["source"] != read(HOME/"moves-fit.json")["source"]):
        raise ValueError("Expected independent check aggregates")
    for actor, sets in data["sets"].items():
        deadline()
        for moves, n in sets:
            if len(moves) != 4:
                human.census["partial"] += n
            elif not set(moves) <= set(table.support.get(actor, ())):
                human.census["unsupported_full"] += n
            else:
                human.masks(actor, frozenset(moves), [], n)
    if human.census.total() != data["coverage"]["admitted"] or not human.census["slots"]:
        raise ValueError("Incomplete public check coverage")
    return dict(**local.report(), team_hashes=hashes, team_bootstrap=bootstrap(local.groups, **BUDGET["bootstrap"]),
                human=dict(**human.report(), check_sha256=HASH_CHECK, extraction=data["coverage"]))


def windows(observations, census):
    """First window per active species and reveal count. No labels cross this boundary."""
    history, last_request, last_turn, identities, used = [], -1, -1, {}, set()
    announced = defaultdict(set)
    for obs in observations:
        events = obs["public_history"]
        if obs["request_id"] <= last_request or obs["turn"] < last_turn or events[:len(history)] != history:
            raise ValueError("Out-of-order observation or history")
        last_request, last_turn = obs["request_id"], obs["turn"]
        for event in events[len(history):]:
            if event["turn"] > obs["turn"] or event["turn"] == obs["turn"] and obs["request_kind"] == "move":
                raise ValueError("Future public event")
            who = event["actor"] or ""
            if who.startswith("opponent:"):
                if event["kind"] in ("switch", "drag"):
                    species = event["values"][0]
                    if (identities.setdefault(who, species) != species
                            or len(set(identities.values())) != len(identities)):
                        raise ValueError("Ambiguous public identity")
                elif event["kind"] == "move":
                    if who not in identities:
                        raise ValueError("Move before public identity")
                    announced[who].add(event["values"][0])
        history = events
        active = []
        for mon in obs["opponent_revealed"]:
            who = f'opponent:{mon["slot"]}'
            if (mon["moves_complete"] or mon["hidden_moves"] is not None or identities.get(who) != mon["species"]
                    or set(mon["moves"]) != announced[who]):
                raise ValueError("Unsupported or nonpublic reveal")
            if mon["active"] and mon["health"]["current"] > 0:
                active.append(mon)
        census["snapshots"] += 1
        if not active:
            census["no_active"] += 1
            continue
        foe, = active
        seen = frozenset(foe["moves"]) - WAITS
        key = foe["species"], len(seen)
        if seen.intersection({"transform", "metronome", "mirrormove", "mimic"}):
            census["copy_risk"] += 1
        elif len(seen) > 4:
            raise ValueError("Too many distinct revealed moves")
        elif len(seen) == 4:
            census["all_revealed"] += 1
        elif key in used:
            census["repeated"] += 1
        else:
            used.add(key)
            yield foe["species"], seen


def live(phase, table):
    frozen, games, digests = phase_records(phase)
    path, evaluation = HOME/phase, Evaluation(table)
    remaining = {g["key"]:g for g in games}
    engines = [g["engine"] for g in games if g["engine"]]
    if len(remaining) != len(games) or len(set(engines)) != len(engines):
        raise ValueError("Duplicate battle identity")
    for cell, cfg in frozen["configs"].items():
        deadline()
        run = digests[f"{cell}/run.json"]
        audit = read(path/f"{cell}.json")["audit"]
        excluded = set(audit["competition"]["excluded_clause_turn_mismatch"])
        battles = {b["match"]:b for b in read_jsonl(path/cell/"battles.jsonl")}
        if any(sha256(ROOT/t) != frozen["source"][t] for t in cfg["teams"]):
            raise ValueError("Changed team in comparison")
        teams = [team(ROOT/t) for t in cfg["teams"]]
        verified = 0
        if not audit["ok"] or len(battles) != cfg["battles"]:
            raise ValueError("Missing cell audit or battles")
        with (path/cell/"decisions.jsonl").open("rb") as stream:
            for i, rows in groupby(map(orjson.loads, stream), key=lambda d:d["match"]):
                b, g = battles.pop(i), remaining.pop(f"{run}:{i}")
                result = "clause_mismatch" if i in excluded else b["winner"] or b["status"]
                if (g["match"] != i or result != g["result"] or g["engine"] != (b["engine_record"] or {}).get("sha256")
                        or g["agent"] != cfg["agent_a"] or g["opponent"] != cfg["agent_b"]
                        or cell != f'{g["cycle"]}-{g["pack"]}-{g["opponent"]}-{g["agent"]}'):
                    raise ValueError("Incorrect game identity or terminal")
                if result not in SCORE:
                    evaluation.census[result] += 1
                    continue
                records = list(rows)
                if (b["status"] != "completed" or not g["engine"] or len(records) != b["decisions"]
                        or any(snapshot_hash(d["observation"]) != d["snapshot_sha256"] for d in records)):
                    raise ValueError("Changed decision or invalid completion")
                verified += 1
                observed = [d["observation"] for d in records if d["player"] == "a"]
                reference = next(d["observation"] for d in records if d["player"] == "b")
                truth = {m["species"]:frozenset(m["moves"]) for m in reference["own_team"] if m["moves_complete"]}
                if not observed or reference["turn"] != 1 or truth != teams[b["team_indices"]["b"]]:
                    raise ValueError("Missing or conflicting static labels")
                tags = [g["pack"], "agent/"+g["agent"], "opponent/"+g["opponent"]]
                for actor, reveals in windows(observed, evaluation.census):
                    evaluation.add(actor, reveals, truth[actor], tags)
        if battles or verified != audit["competition"]["verified_terminals"]:
            raise ValueError("Incomplete terminal coverage")
        evaluation.census["verified_games"] += verified
    if remaining or not evaluation.census["verified_games"]:
        raise ValueError("Missing scored games")
    return dict(**evaluation.report(), requested=len(games), phase_inventory=sha256(path/"hashes.json"))


def run(phase: str, output: Path):
    from battlemind.move_belief import load

    if output.exists() or any(output.resolve().is_relative_to((HOME/k).resolve())
                              for k in (*BUDGET["phases"],"4b-balance")):
        raise ValueError("Use a fresh output outside the frozen phase directories")
    deadline()
    table = load()
    report = masks(table) if phase == "masks" else live(phase, table)
    report.update(version="hidden-slot-assessment-1", phase=phase, evaluator=sha256(Path(__file__)),
                  support_sha256=sha256(HOME/"move-support.json"), rejected_fit_records=table.dropped,
                  posterior_sha256=sha256(ROOT/"src/battlemind/move_belief.py"),
                  fit=sha256(HOME/"moves-fit.json"), weighting="Equal sizes within slot on masks. First eligible window on actual games.",
                  target="Uniform hidden slot. Exact-name NLL floor 1e-12. Alphabetic tie break. No wildcard credit.")
    deadline()
    write(output, report)
    print(phase, sha256(output), report["groups"]["overall"].get("conditional_minus_frequency"))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--phase", choices=("masks","4a","4c","final"), required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    run(args.phase, args.output)
