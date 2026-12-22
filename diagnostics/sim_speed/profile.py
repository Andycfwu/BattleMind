"""Offline equivalence and paired simulation time. Original per-cell worker versus warm."""
from contextlib import closing
from pathlib import Path
from time import monotonic
import json
import subprocess

from battlemind.environment import executable, process_env
from battlemind.labels import snapshot_hash
from battlemind.planning import bridge, search
from ..counterplay.budget import ROOT, digest, read, write
from .session import Session

HERE = Path(__file__).parent
DATA = ROOT/"runs/sim-capture-9a2-1"
OUT = ROOT/"runs/sim-profile-9a2-1"
PIN = "533622d6152a1f1207f036cab9fa70fe79de0c922867edcc21f6a270b2559470"


def inputs():
    if (digest(DATA/"manifest.json")!=PIN or snapshot_hash(bridge.engine_manifest())!=search.ENGINE_HASH
            or digest(bridge.WORKER)!="baedf57d7fbf06ec75c3a2242b689f3a2f935775112ff3b95bfd39d182dae269"):
        raise ValueError("Profile inputs changed")
    manifest = read(DATA/"manifest.json")
    if digest(HERE/"capture.py")!=manifest["source"]:
        raise ValueError("Capture source changed")
    return manifest["blocks"]


def compare():
    start = monotonic()
    blocks = inputs()
    OUT.mkdir(exist_ok=False)
    stage = subprocess.run([executable("node"),str(HERE/"timing.cjs")],cwd=ROOT,env=process_env(),
                           check=True,timeout=100,capture_output=True)
    times = []
    with closing(Session()) as warm:
        for i,b in enumerate(blocks):
            path = DATA/b["name"]
            if digest(path)!=b["sha"]:
                raise ValueError("Capture changed")
            requests = [json.loads(line) for line in path.read_bytes().splitlines()]
            row = dict(name=b["name"],nodes=b["nodes"],root=b["root"],expand=b["expand"])
            for fast in (bool(i%2),not i%2):
                t = monotonic()
                with warm.block(last=i==7) if fast else bridge.local_worker() as pipe:
                    setup = monotonic()-t
                    nodes = 0
                    for request,expected in requests:
                        if monotonic()-start>260:
                            raise TimeoutError("Offline timing expired")
                        result = pipe.call(**request)
                        if result!=expected:
                            raise ValueError("Changed observer result")
                        nodes += len(result)
                    calls = monotonic()-t-setup
                if nodes!=b["nodes"]:
                    raise ValueError("Missing nodes")
                row["warm" if fast else "fresh"] = dict(setup=setup,calls=calls,total=monotonic()-t)
            print(row,flush=True)
            times.append(row)
    totals = {k:sum(b[k]["total"] for b in times) for k in ("fresh","warm")}
    write(OUT/"profile.json",dict(blocks=times,stage=json.loads(stage.stdout),totals=totals,
          seconds=monotonic()-start,manifest=PIN,source={p.name:digest(p) for p in
          (Path(__file__),HERE/"timing.cjs",HERE/"session.py")}))
    print(totals)


if __name__=="__main__":
    compare()
