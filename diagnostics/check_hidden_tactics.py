"""Additional neutral engine checks for legally possible hidden attacks. No teams enter the belief estimator."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import time

from battlemind.damage import ATTACKS, profile
from battlemind.environment import ROOT, command, executable, inspect_server, sha256

if __package__:
    from diagnostics.check_tactical import CONFIGS, ORACLE, fixture_rows
else:
    from check_tactical import CONFIGS, ORACLE, fixture_rows


def verify(output: Path, catalog: Path) -> None:
    if output.exists():
        raise FileExistsError(output)
    dex = ROOT/".local/pokemon-showdown"
    teams = [ROOT/t for p in CONFIGS for t in json.loads(p.read_bytes())["teams"]]
    versions = inspect_server(dex, teams, 8000)["versions"]
    result = json.loads(catalog.read_bytes())
    if (versions != result["versions"] or sha256(dex/"dist/sim/team-validator.js") != result["validator"]
            or sha256(ROOT/"diagnostics/move_support.cjs") != result["source"]):
        raise ValueError("Changed learnability support")
    known = fixture_rows(dex,teams)
    species = sorted({s for s,_,_ in known})
    rows = [(s,t,m) for s in species for t in species for m in result["moves"][s] if m in ATTACKS]
    if len(species) != 16 or not rows or len(rows) != len(set(rows)):
        raise ValueError("Unexpected scenario coverage")
    entries = []
    for i in range(0,len(rows),500):
        if time.monotonic() >= float(os.environ["BM_COMPARE_DEADLINE"]):
            raise TimeoutError("Hidden tactical support audit")
        batch = rows[i:i+500]
        request = json.dumps(batch)
        raw = command([executable("node"),str(ORACLE),str(dex)],ROOT,request)
        for row, observed in zip(batch,json.loads(raw),strict=True):
            predicted = profile(*row)
            if tuple(observed[k] for k in ("source","target","move")) != row:
                raise ValueError("Misordered oracle")
            for k in ("normal","critical","source_hp","target_hp","crit_n","accuracy_n"):
                value = getattr(predicted,k)
                if observed[k] != (list(value) if isinstance(value,tuple) else value):
                    raise ValueError(f"Unsupported neutral calculation {row}, {k}")
        entries.append([hashlib.sha256(x.encode()).hexdigest() for x in (request,raw)])
    report = dict(version="neutral-hidden-1",games=0, rows=len(rows), species=len(species),
                  extra_profiles=len(set(rows)-set(known)), batches=entries, versions=versions,
                  catalog=sha256(catalog), oracle=sha256(ORACLE), verifier=sha256(Path(__file__)),
                  profile=sha256(ROOT/"src/battlemind/damage.py"))
    with output.open("x",encoding="utf8") as stream:
        json.dump(report,stream,allow_nan=False,indent=2)
    print(len(rows), "neutral attack profiles,", report["extra_profiles"],"additional,",sha256(output))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--catalog",type=Path,required=True)
    parser.add_argument("--output",type=Path,required=True)
    args = parser.parse_args()
    verify(args.output,args.catalog)
