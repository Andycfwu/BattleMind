"""Phase 8D. Read-only panel checks and higher-budget comparisons on original snapshots."""
from collections import Counter, defaultdict
from dataclasses import asdict
from pathlib import Path
from statistics import mean
from time import monotonic

import orjson
import torch

from battlemind.comparison import ensure_closed, inventory
from battlemind.competitive import load_models
from battlemind.labels import snapshot_hash
from battlemind.planning.bridge import local_worker
from battlemind.schema import snapshot_from_dict
from .competitive_budget import digest, reconcile, write
from .live_budget import PANEL as OLD
from .live_parity import inputs
from .live_search import HEAD, VALUE, load_head
from .loss_patterns import TW, describe, evidence, rival, sample
from .phase7_budget import read, OUT as SWITCH
from .phase7_replay import plan
from .review_live import review
from .transfer_budget import PANEL, OUT, code
from .transfer_results import report
from .weighted_probe import reference, SIZE

TARGET = OUT.parent/"loss-review-8d-1"


def check():
    ensure_closed(8000)
    inputs()
    old = review()
    entry = read(OUT/"ledger.json")
    rebuilt = dict(entry)
    reconcile(PANEL, rebuilt)
    metrics = read(PANEL/"metrics.json")
    if (entry["state"] != "ok" or entry["code"] != code() or entry != rebuilt
            or entry["inventory"] != digest(PANEL/"hashes.json") or inventory(PANEL) != read(PANEL/"hashes.json")
            or not read(PANEL/"closure.json")["cleanup"]
            or any(metrics[k] != v for k, v in report(read(PANEL/"schedule.json")).items())):
        raise ValueError("Changed or incomplete 8C study")
    return dict(development=old["ledger"], transfer=digest(OUT/"ledger.json"),
                source={s.name: digest(s) for s in Path(__file__).parent.glob("loss_*.py")})


def records(path):
    with path.open("rb") as f:
        yield from map(orjson.loads, f)


def scan(panel, study, deadline):
    games = {g["key"]: g for g in read(panel/"games.json")}
    patterns, rivals, pool, schedule = [], defaultdict(Counter), [], []
    totals = Counter()
    for cell, cfg in read(panel/"freeze.json")["configs"].items():
        path = panel/cell
        run = digest(path/"run.json")
        proof = read(panel/(cell+".json"))
        if (read(path/"run.json")["config"] != cfg or not proof["audit"]["ok"]
                or "now listening on 127.0.0.1:8000" not in (path/"server.log").read_text()):
            raise ValueError("Failed run audit")
        labels = {l["decision_id"]: l for l in records(path/"privileged/labels.jsonl")}
        rows = defaultdict(list)
        for row in records(path/"decisions.jsonl"):
            rows[row["match"]].append(row)
        roles = set()
        for battle in records(path/"battles.jsonl"):
            if monotonic() >= deadline:
                raise TimeoutError("Review deadline")
            i = battle["match"]
            roles.add((i//4, battle["team_indices"]["a"], battle["player_roles"]["a"]))
            game = games.pop(f"{run}:{i}")
            result = ("clause_mismatch" if i in proof["audit"]["competition"]["excluded_clause_turn_mismatch"]
                      else battle["winner"] or battle["status"])
            if result != game["result"] or game["agent"] != cfg["agent_a"] or game["opponent"] != cfg["agent_b"]:
                raise ValueError("Outcome mismatch")
            slot = {k: game[k] for k in ("agent", "pack", "opponent", "match", "result", "turns")}
            schedule.append(slot)
            totals["unknown"] += battle["labels"]["unknown_intended_choices"]
            totals["attempts"] += battle["labels"]["attempts"]
            mine = [r for r in rows[i] if r["player"] == "a"]
            by_id = {r["decision_id"]: r for r in mine}
            for r in rows[i]:
                if r["player"] == "b" and result in ("a", "b", "draw"):
                    lab = labels[r["decision_id"]]
                    rivals[game["opponent"]].update(rival(r, lab, by_id.get(lab["observer_decision_id"])))
            if game["agent"] != VALUE:
                continue
            history = read(path/f"privileged/{i:03d}-histories.json")["a"]
            counts = Counter()
            for j, r in enumerate(mine):
                raw = r["observation"]
                label = labels[r["decision_id"]]
                d = r["policy_evaluation"]
                if (not snapshot_hash(raw) == r["snapshot_sha256"] == label["snapshot_sha256"]
                        or r["chosen_action"] != d["chosen_action"] or label["match"] != i):
                    raise ValueError("Snapshot or action mismatch")
                ann = None
                if d["chosen_action"] == TW:
                    start = len(raw["public_history"])
                    stop = len(mine[j+1]["observation"]["public_history"]) if j+1 < len(mine) else len(history)
                    if history[:start] != raw["public_history"]:
                        raise ValueError("History mismatch")
                    ann = evidence(label, history, start, stop)
                flags, detail = describe(snapshot_from_dict(raw), d, j >= len(mine)-5, ann)
                counts.update(flags)
                if detail:
                    pool.append(dict(id=f"{study}:{cell}:"+r["decision_id"], game=f"{cell}:{i}",
                                     result=result, **detail))
            g = game["counts"]
            for k in ("ordinary", "healing_available_low_hp", "healing_passed_low_hp", "faint_with_switch"):
                counts[k] = g.get(k, 0)
            patterns.append(dict(**slot, counts=counts))
        if len(roles) != 24:
            raise ValueError("Bad side coverage")
    if schedule != read(panel/"schedule.json") or games:
        raise ValueError("Schedule mismatch")
    return patterns, rivals, totals, sample(pool)


@torch.inference_mode()
def compare(panel, study, selected, models, head, deadline):
    todo = {x["id"]: x for x in selected}
    for cell, cfg in read(panel/"freeze.json")["configs"].items():
        if cfg["agent_a"] != VALUE:
            continue
        for row in records(panel/cell/"decisions.jsonl"):
            key = f"{study}:{cell}:"+row["decision_id"]
            if key not in todo:
                continue
            item = todo.pop(key)
            obs = snapshot_from_dict(row["observation"])
            d = plan(obs, models, head)
            saved = row["policy_evaluation"]
            if (orjson.loads(orjson.dumps(asdict(d.planning))) != saved["planning"]
                    or d.tactical_scores != saved["tactical_scores"] or d.downside != saved["downside"]):
                raise ValueError("Search replay changed")
            ref = reference(obs, models, d, deadline)
            s = ref["scores"]
            if ref["nodes"] != SIZE*len(d.planning.backed):
                raise ValueError("Incomplete reference")
            best = max(s.values())
            item.update(stable=ref["stable"], nodes=ref["nodes"], reference=ref["choice"],
                        regret_before=best-s[item["before"]], regret_after=best-s[item["after"]])
    if todo:
        raise ValueError("Lost a reference root")


def quality(rows):
    if not rows:
        return {"n": 0}
    delta = [r["regret_before"]-r["regret_after"] for r in rows]
    return dict(n=len(rows), stable=sum(r["stable"] for r in rows), better=sum(x>0 for x in delta),
                worse=sum(x<0 for x in delta), equal=sum(x==0 for x in delta),
                mean_before=mean(r["regret_before"] for r in rows), mean_after=mean(r["regret_after"] for r in rows),
                agrees=sum(r["reference"] == r["after"] for r in rows))


def analyze(patterns, selected):
    out = {}
    for k in ("all", "a", "b", "draw", "truncated", "clause_mismatch"):
        games = [g["counts"] for g in patterns if k in ("all", g["result"])]
        if not games:
            continue
        counts = Counter(games=len(games))
        for g in games:
            counts.update(g)
            counts.update({"games_"+key: 1 for key in ("changed", "late", "wave_added", "passed_finish") if g[key]})
        out[k] = counts
    changed = [r for r in selected if r["before"] != r["after"]]
    groups = dict(changed=changed, wave=[r for r in changed if r["wave_added"]],
                  other=[r for r in changed if not r["wave_added"]],
                  changed_losses=[r for r in changed if r["result"] == "b"],
                  unchanged_losses=[r for r in selected if r["before"] == r["after"]])
    return dict(outcomes=out, reference={k:quality(v) for k,v in groups.items()},
                stable_only={k:quality([r for r in v if r["stable"]]) for k,v in groups.items()},
                nodes=sum(r["nodes"] for r in selected))


def main():
    start = monotonic()
    deadline = start+570
    TARGET.mkdir(exist_ok=False)
    torch.use_deterministic_algorithms(True)
    try:
        freeze = check()
        write(TARGET/"inputs.json", freeze)
        models, _ = load_models(["plan-adaptive"])
        head = load_head(SWITCH/"learn", HEAD)["public"]
        with local_worker() as pipe:
            for panel, study in ((OLD, "8B"), (PANEL, "8C")):
                patterns, rivals, totals, selected = scan(panel, study, deadline)
                print(study, len(patterns), "games,", len(selected), "reference roots")
                compare(panel, study, selected, models, head, deadline)
                write(TARGET/(study+"-games.json"), patterns)
                write(TARGET/(study+"-roots.json"), selected)
                write(TARGET/(study+".json"), dict(**analyze(patterns, selected), rivals=rivals, totals=totals))
        if pipe.process.poll() != 0 or monotonic() >= deadline or check() != freeze:
            raise ValueError("Worker, deadline or integrity failure")
        hashes = inventory(TARGET)
        if monotonic()-start >= 600:
            raise TimeoutError("Reporting deadline")
        write(TARGET/"complete.json", dict(seconds=monotonic()-start, hashes=hashes, cleanup=True))
    except BaseException as exc:
        write(TARGET/"failure.json", dict(seconds=monotonic()-start, error=repr(exc)))
        raise


if __name__ == "__main__":
    main()
