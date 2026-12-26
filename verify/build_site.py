"""Compile the static replay. Run from the BattleMind root after scripts/env.ps1."""
import argparse
from hashlib import sha256
import json
from pathlib import Path
import subprocess
import sys

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
sys.path[:0] = [str(ROOT), str(ROOT / "src"), str(HERE)]
import build
from battlemind.planning.display import index


def record():
    game = json.loads(build.source("phase6/spotlight.json"))
    turns, highlight = build.replay(game)
    build.decision(highlight)
    decisions = index(game)
    raw = subprocess.run(
        ["node", str(HERE / "showdown.cjs")], cwd=ROOT, check=True,
        input=json.dumps(game["replay"]["lines"]), text=True, stdout=subprocess.PIPE,
    )
    cues = iter(json.loads(raw.stdout))
    for n, turn in enumerate(turns, 1):
        opening = next(cues)
        build.require(opening["turn"] == n and opening["kind"] == "turn", "Misaligned turn")
        for actual, expected in zip(opening["sides"], turn["opening"], strict=True):
            build.require(dict(actual, status=build.STATUS.get(actual["status"], "")) == expected,
                          f"Showdown disagrees with public opening {n}")
        turn["opening"] = opening["sides"]
        turn["choices"] = [{key: f[key] for key in
                            ("choice", "direct", "ms", "nodes", "budget", "gate", "replies", "ranking")}
                           for f in decisions[n]]
        events = []
        for side, message in turn["events"]:
            cue = next(cues)
            build.require(cue.pop("turn") == n and cue["kind"] != "turn", "Misaligned event")
            events.append(dict(cue, side=side, message=message))
        turn["events"] = events
        if len(turn["choices"]) == 2:
            replacements = [i for i, e in enumerate(events) if e["side"] == 0 and e["kind"] == "switch"]
            build.require(len(replacements) == 1 and events[replacements[0]-1]["kind"] == "faint",
                          "Check replacement timing")
            turn["replacement"] = replacements[0]
    build.require(next(cues, None) is None and events[-1]["kind"] == "win", "Trailing events")
    rows, summary = build.benchmarks()
    return dict(turns=turns, rows=rows, speed=summary["speed"], interval=summary["primary"])


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--check", action="store_true")
    args = parser.parse_args()
    text = json.dumps(record(), separators=(",", ":"), ensure_ascii=False, allow_nan=False)
    content = "const recording = " + text.replace("<", r"\u003c") + ";\n"
    target = HERE / "site" / "record.js"
    if args.check:
        build.require(target.read_bytes() == content.encode(), "Stale recording")
    else:
        target.parent.mkdir(exist_ok=True)
        target.write_bytes(content.encode())
    print(target.name, sha256(content.encode()).hexdigest())


if __name__ == "__main__":
    main()
