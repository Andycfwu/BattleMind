"""Compare neutral damage profiles with pinned Gen 1 Showdown, without playing games."""

import argparse
from collections import Counter
import hashlib
import json
from pathlib import Path
import time

from poke_env.data import GenData

from battlemind.damage import profile
from battlemind.environment import ROOT, command, executable, inspect_server, sha256


ORACLE = ROOT / "diagnostics/tactical_oracle.cjs"
CONFIGS = [ROOT / "configs" / name for name in ("milestone2.json", "competitive.json")]
IMPORT_SETS = """
const {Teams, toID} = require('./dist/sim/index.js');
const texts = JSON.parse(require('node:fs').readFileSync(0, 'utf8'));
console.log(JSON.stringify(texts.map(text => Teams.import(text).map(p =>
  [toID(p.species), p.moves.map(m => toID(m))]))));
"""


def fixture_rows(showdown: Path, teams: list[Path]) -> list[tuple[str, str, str]]:
    # Preserve actual move membership per species. Testing the union of moves
    # against every attacker would include impossible movesets.
    texts = [p.read_text(encoding="utf-8") for p in teams]
    sets = json.loads(command([executable("node"), "-e", IMPORT_SETS], showdown, json.dumps(texts)))
    if len(sets) != 8 or any(len(team) != 6 for team in sets):
        raise ValueError("Expected eight validated teams of six")
    pairs = set()
    for team in sets:
        for species, moves in team:
            if not species or not all(moves) or len(set(moves)) != 4:
                raise ValueError(f"Incomplete fixture set for {species}")
            pairs.update((species, move) for move in moves)
    targets = sorted({s for s, _ in pairs})
    return [(s, t, m) for s, m in sorted(pairs) for t in targets]


def check(report: dict) -> None:
    original, qualification = [json.loads(path.read_text()) for path in CONFIGS]
    showdown = (ROOT / original["showdown"]).resolve()
    if (ROOT / qualification["showdown"]).resolve() != showdown:
        raise ValueError("Fixtures use different engines")
    if any(cfg["format"] != "gen1ou" for cfg in (original, qualification)):
        raise ValueError("Expected Gen 1 OU fixtures")
    teams = [ROOT / team for cfg in (original, qualification) for team in cfg["teams"]]
    if len(set(teams)) != 8:
        raise ValueError("Expected eight distinct team files")
    checked = inspect_server(showdown, teams, original["port"])
    files = [*CONFIGS, *teams, ROOT / "configs/versions.json", ROOT / "scripts/inspect-server.cjs",
             ROOT / "src/battlemind/environment.py", ROOT / "src/battlemind/damage.py",
             Path(__file__).resolve(), ORACLE]
    report["versions"] = checked["versions"]
    report["sha256"] = {p.relative_to(ROOT).as_posix(): sha256(p) for p in files}
    report["engine_sha256"] = {name: sha256(showdown / name) for name in (
        "dist/sim/index.js", "dist/sim/battle.js", "dist/sim/pokemon.js",
        "dist/data/mods/gen1/scripts.js", "dist/data/mods/gen1/moves.js",
    )}
    rows = fixture_rows(showdown, teams)
    per_move = Counter(m for _, _, m in rows)
    report.update(rows=len(rows), source_move_pairs=len({(s, m) for s, _, m in rows}),
                  targets=len({t for _, t, _ in rows}), rows_by_move=dict(sorted(per_move.items())),
                  status_rows=sum(n for m, n in per_move.items()
                                  if GenData.from_gen(1).moves[m]["category"] == "Status"))
    request = json.dumps(rows)
    report["oracle_request_sha256"] = hashlib.sha256(request.encode()).hexdigest()
    raw = command([executable("node"), str(ORACLE), str(showdown)], ROOT, request)
    report["oracle_response_sha256"] = hashlib.sha256(raw.encode()).hexdigest()
    for row, expected in zip(rows, json.loads(raw), strict=True):
        if tuple(expected[k] for k in ("source", "target", "move")) != row:
            raise ValueError(f"Oracle response out of order at {row}")
        if any(len(expected[k]) != 39 for k in ("normal", "critical")):
            raise ValueError(f"Bad oracle roll count at {row}")
        try:
            result = profile(*row)
            differences = {}
            for key in ("normal", "critical", "source_hp", "target_hp", "crit_n", "accuracy_n"):
                actual = getattr(result, key)
                if key in ("normal", "critical"):
                    actual = list(actual)
                if actual != expected[key] or type(actual) is not type(expected[key]):
                    differences[key] = {"showdown": expected[key], "profile": actual}
        except Exception as exc:
            raise ValueError(f"Profile failed at {row}: {exc}") from exc
        if differences:
            report["mismatches"].append({"source": row[0], "target": row[1], "move": row[2],
                                         "differences": differences})
        report["compared"] += 1
    report["ok"] = not report["mismatches"]


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, required=True, help="Fresh JSON report file")
    output = parser.parse_args().output
    output.parent.mkdir(parents=True, exist_ok=True)
    start = time.monotonic()
    report = {"schema": "tactical-oracle-v1", "ok": False, "games": 0,
              "scope": "neutral level 100, maximum spreads, per-hit rolls 217..255, "
                       "null accuracy for pre-accuracy immunity",
              "compared": 0, "mismatches": []}
    with output.open("x", encoding="utf-8") as handle:
        try:
            check(report)
        except Exception as exc:
            report["error"] = f"{type(exc).__name__}: {exc}"
            raise
        finally:
            report["elapsed_seconds"] = time.monotonic() - start
            report["mismatch_count"] = len(report["mismatches"])
            json.dump(report, handle, indent=2, allow_nan=False)
            handle.write("\n")
    print(f"{report['compared']} compared, {report['mismatch_count']} mismatches, {output}")
    return 0 if report["ok"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
