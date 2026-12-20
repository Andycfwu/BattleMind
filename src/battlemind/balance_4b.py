"""One-off 4B development recovery. No general resume support."""
from dataclasses import asdict
import json

from .environment import sha256
from .labels import read_jsonl

INVENTORY = "c74de6b724a37833a20e5f39ed54cedefbca0209de0a45b472394fd3bfa083c4"
STOPPED = "1fed187b03730ea1d5e3181ac5ffef1444a331a68b58487b7b9c5d16c76b1a23"
CELL = "1-original-learned-score-neural-3b"
EVENTS = "7e6ba79012aa8faf92cb9e5f82fcf7c648572416835c76f15e8549c55d961a87"
OLD = {"src/battlemind/runner.py", "src/battlemind/comparison.py", "diagnostics/competitive_budget.py"}
NEW = {"src/battlemind/balance_4b.py", "docs/COMPETITIVE-4B-CLEANUP.md"}


def prefix(configs, requests):
    chunks = [[(name,i) for i in range(cfg.battles)] for name,_,_,cfg in configs]
    expected = sum(chunks[:18], [])
    actual = [(r["cell"],r["match"]) for r in requests]
    if (actual != expected or len(actual) != 432 or len(set(actual)) != 432
            or len(chunks) != 24 or len(set(sum(chunks, []))) != 576):
        raise ValueError("Expected exactly the original 432-slot dispatch prefix")
    return configs[:18], configs[18:]


def check_original(path, inventory):
    if (sha256(path/"hashes.json") != INVENTORY or sha256(path.parent/"stopped-4b.json") != STOPPED
            or inventory(path) != json.loads((path/"hashes.json").read_bytes())):
        raise ValueError("Changed stopped comparison")


def post_cap_close(path, event):
    # This pin identifies one exact historical sequence. Never ignore new exceptions.
    if (path.name != CELL or sha256(path/"events.jsonl") != EVENTS
            or event.get("match") != 16 or event.get("player") != "a"
            or event.get("kind") != "adapter_exception"
            or not event.get("message","").startswith("ConnectionClosedOK(")):
        return False
    b = read_jsonl(path/"battles.jsonl")[16]
    affected = [e for e in read_jsonl(path/"events.jsonl") if e.get("match") == 16]
    trace = {e["player"]:e["result"] for e in affected[-3:-1] if e["kind"] == "terminal"}
    record = b["engine_record"]
    end = json.loads((path/record["path"]).read_bytes())
    return (b["match"] == 16 and b["status"] == "truncated" and b["winner"] is None
            and b["turns"] == end["turns"] == 301 and b["detail"] == "Turn cap 300 reached"
            and not b.get("cleanup_failed") and end["endType"] == "forfeit"
            and b["battle_tags"] == [end["roomid"]] and affected[-1] == event
            and b["decisions"] == b["labels"]["verified_intended_choices"] == 608
            and trace == b["terminal_results"] == {"a":"loss","b":"win"})


def recover(home, configs, frozen, inputs, vocab, current, output):
    from .comparison import inventory, verify_cell, write
    path = home/"4b"
    check_original(path, inventory)
    old = json.loads((path/"freeze.json").read_bytes())
    changed = {k for k in old["source"].keys() | frozen.keys() if old["source"].get(k) != frozen.get(k)}
    prior, remaining = prefix(configs,read_jsonl(path/"requests.jsonl"))
    if (changed != OLD | NEW or old["inputs"] != inputs
            or old["configs"] != json.loads(json.dumps({k:asdict(c) for k,_,_,c in configs}))
            or {p.parent.name for p in path.glob("*/run.json")} != {p[0] for p in prior}):
        raise ValueError("Unexpected schedule, implementation or weight difference")
    original_source = {k:old["source"][k] for k in current if k not in NEW}
    games = []
    for name,pack,cycle,cfg in prior:
        group, report = verify_cell(path/name,cfg,original_source,vocab,pack,cycle,
                                    known_close=post_cap_close if name==CELL else None)
        first = path/f"{name}.json"
        if name != CELL and json.loads(first.read_bytes()) != report:
            raise ValueError("Earlier whole-cell audit changed")
        if name == CELL:
            if group[16]["result"] != "truncated" or report["audit"]["competition"]["verified_terminals"] != 23:
                raise ValueError("Capped game must remain excluded")
            report["cap_close"] = dict(match=16, excluded=True, events_sha256=EVENTS)
        write(output/f"{name}.json",report)
        games.extend(group)
        print("Reverified",name,len(games),flush=True)
    return games, remaining
