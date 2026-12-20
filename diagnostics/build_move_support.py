"""Validate a public species × move support table with the official Gen 1 OU validator."""
import argparse
import json
from pathlib import Path

from battlemind.environment import ROOT, command, executable, inspect_server, sha256


def build(output: Path) -> None:
    if output.exists():
        raise FileExistsError(output)
    script = ROOT/"diagnostics/move_support.cjs"
    game = ROOT/".local/pokemon-showdown"
    check = inspect_server(game, [], 8000)
    result = json.loads(command([executable("node"),str(script),str(game)], ROOT))
    if (result["version"] != "gen1ou-single-move-support-1" or len(result["moves"]) != 148
            or "psychic" not in result["moves"]["alakazam"] or "earthquake" in result["moves"]["alakazam"]
            or "transform" in result["moves"].get("ditto",[])):
        raise ValueError("Invalid public support")
    result.update(versions=check["versions"], source=sha256(script),
                  validator=sha256(game/"dist/sim/team-validator.js"))
    with output.open("x",encoding="utf8") as stream:
        json.dump(result,stream,sort_keys=True,allow_nan=False)
    print(sha256(output), len(result["moves"]), sum(map(len,result["moves"].values())))


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--output",required=True,type=Path)
    build(parser.parse_args().output)
