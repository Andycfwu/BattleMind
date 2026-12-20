"""Offline tactical replay of verified challenger snapshots, no client or fitting."""
from collections import Counter
import argparse
import json
from pathlib import Path

from battlemind.comparison import HOME, inventory, write
from battlemind.decision_audit import review
from battlemind.environment import sha256, source_manifest
from battlemind.labels import read_jsonl


def analyze(phase: str) -> dict:
    path = HOME/phase
    hashes = json.loads((path/"hashes.json").read_bytes())
    if inventory(path) != hashes:
        raise ValueError("Changed phase evidence")
    configs = json.loads((path/"freeze.json").read_bytes())["configs"]
    out, examples = {}, {}
    for name, config in configs.items():
        rows = [d for d in read_jsonl(path/name/"decisions.jsonl") if d["player"]=="a"]
        report = review(rows)
        arm = config["agent_a"]
        out.setdefault(arm,Counter()).update(report["counts"])
        examples[name] = report["examples"]
    return dict(phase=phase, inventory=sha256(path/"hashes.json"), code=source_manifest(),
                script=sha256(Path(__file__)), arms=out, examples=examples)


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--phase",required=True)
    parser.add_argument("--output",type=Path,required=True)
    args = parser.parse_args()
    data = analyze(args.phase)
    write(args.output,data)
    for name, counts in data["arms"].items():
        print(name,dict(counts))
