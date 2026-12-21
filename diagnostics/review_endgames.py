"""Descriptive follow-up. Collapse public event streams to one row per completed 7D game."""
from collections import Counter, defaultdict
from itertools import groupby
import json
from pathlib import Path

from .live_budget import PANEL as OLD
from .loss_review import TARGET, check, digest, read, records, PANEL, VALUE, TW


def write(path, obj):
    with path.open("x", encoding="utf8", newline="\n") as f:
        json.dump(obj, f, indent=2, allow_nan=False)
        f.write("\n")


def trace(history):
    """Collapse trades on a common turn. Ignore all events on the terminal turn."""
    gap = 0
    first = fifth = None
    peak = 0
    last = history[-1]["turn"]
    for turn, events in groupby(history, key=lambda e:e["turn"]):
        if turn == last:
            break
        for e in events:
            if e["kind"] == "faint":
                side, _ = e["actor"].split(":")
                if side not in ("own", "opponent"):
                    raise ValueError("Ambiguous public faint")
                gap += 1 if side == "opponent" else -1
        if gap and first is None:
            first = 1 if gap > 0 else -1
        peak = max(peak, gap)
        if turn <= 5:
            fifth = gap
    return dict(first_edge=first, gap_by_five=fifth if last > 5 else None, peak=peak)


def repeat(row):
    if row["chosen_action"] != TW:
        return Counter()
    obs = row["observation"]
    active, = [p for p in obs["opponent_revealed"] if p["active"]]
    if active["status"] in ("healthy", None):
        return Counter()
    legal = obs["legal_actions"]
    return Counter(statused=1, same_half=int(row["policy_evaluation"]["half_choice"] == TW),
                   positive_power_available=int(any((m["base_power"] or 0)>0 for m in legal)))


def overview(panel):
    out = []
    for game in read(panel/"games.json"):
        if game["agent"] != VALUE:
            continue
        out.append({k:game[k] for k in ("pack", "opponent", "match", "result", "turns")})
    index = {(g["pack"], g["opponent"], g["match"]):g for g in out}
    if len(index) != len(out):
        raise ValueError("Duplicate game")
    for cell,cfg in read(panel/"freeze.json")["configs"].items():
        if cfg["agent_a"] != VALUE:
            continue
        folder = panel/cell
        pack = cell.removeprefix("0-").split("-")[0]
        counts = defaultdict(Counter)
        for row in records(folder/"decisions.jsonl"):
            if row["player"] == "a":
                counts[row["match"]].update(repeat(row))
        for i,c in counts.items():
            history = read(folder/f"privileged/{i:03d}-histories.json")["a"]
            game = index.pop((pack, cfg["agent_b"], i))
            if game["turns"] != history[-1]["turn"]:
                raise ValueError("Terminal event coverage")
            game.update(**trace(history), **c)
    if index:
        raise ValueError("Missing games")
    return out


def publish(destination):
    complete = read(TARGET/"complete.json")
    if (not complete["cleanup"] or check() != read(TARGET/"inputs.json")
            or any(digest(TARGET/p) != v for p,v in complete["hashes"].items())):
        raise ValueError("Review input drift")
    panels = {}
    for panel, study in ((OLD, "8B"), (PANEL, "8C")):
        rows = overview(panel)
        games = read(TARGET/(study+"-games.json"))
        for g,r in zip(games, rows, strict=True):
            if any(g[k] != r[k] for k in ("pack","opponent","match","turns","result")):
                raise ValueError("Game alignment")
            for key in ("changed", "late", "wave_added", "wave_chosen", "added_announced_par",
                        "finish", "passed_finish", "faint_with_switch", "decisions", "one_turn"):
                r[key] = g["counts"].get(key, 0)
        panels[study] = rows
    destination.mkdir(exist_ok=False)
    for k,v in panels.items():
        write(destination/(k+"-games.json"), v)
        write(destination/(k+".json"), read(TARGET/(k+".json")))
    for name in ("schedule","metrics"):
        write(destination/(name+".json"), read(PANEL/(name+".json")))
    write(destination/"sources.json", dict(**read(TARGET/"inputs.json"), review=digest(TARGET/"complete.json"),
                                           inventory=read(PANEL.parent/"ledger.json")["inventory"],
                                           publisher=digest(Path(__file__)),
                                           exports={p.name:digest(p) for p in destination.glob("*.json")}))


if __name__ == "__main__":
    from .transfer_results import PUBLIC
    publish(PUBLIC)
