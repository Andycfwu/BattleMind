"""Produce one finished analysis example, in schedule order and blind to which player won."""
from collections import Counter
import json

from battlemind.environment import ROOT,sha256
from battlemind.labels import read_jsonl
from battlemind.planning.display import ID, VERSION, frame, index
from battlemind.viewer_records import historical_replay

FOES = {"gen1-heuristic":"V2 heuristic","learned-score":"V5 learned score",
        "pressure":"Pressure","counter":"Counter"}


def supported(replay,files):
    species = {line.split("|")[3].split(",")[0].lower() for line in replay["lines"]
               if line.startswith(("|switch|","|drag|"))}
    return bool(species) and all(f"sprites/{d}/{s}.png" in files for s in species for d in ("gen1","gen1-back"))


def save(folder,data):
    """Write stable UTF-8 bytes, including a single trailing LF, with no replacement."""
    index(data)
    file = folder/"spotlight.json"
    with file.open("x",encoding="utf8",newline="\n") as f:
        json.dump(data,f,allow_nan=False,ensure_ascii=False,indent=2)
        f.write("\n")
    digest = sha256(file)
    with (folder/"spotlight.sha256").open("x",encoding="ascii",newline="\n") as f:
        f.write(digest+"\n")
    return digest


def project(folder,schedule):
    files = json.loads((ROOT/"configs/viewer-assets.json").read_bytes())["files"]
    reasons = Counter()
    for name,config in schedule.items():
        if config["agent_a"]!="plan-adaptive":
            continue
        path = folder/name
        audit = json.loads((folder/(name+".json")).read_bytes())["audit"]
        if not audit["ok"]:
            raise ValueError("Unverified replay source")
        failed = set(audit["competition"]["excluded_clause_turn_mismatch"])
        foe = FOES[config["agent_b"]]
        for battle in read_jsonl(path/"battles.jsonl"):
            i = battle["match"]
            if i in failed or battle["status"]!="completed":
                reasons["unscored"] += 1
                continue
            choices = read_jsonl(path/f"privileged/attempts/{i:03d}-a.jsonl")
            frames = [frame(r) for r in choices]
            if not any(d["direct"]!=d["choice"] for d in frames):
                reasons["unchanged"] += 1
                continue
            try:
                replay = historical_replay(path,i,ID,
                    f"Adaptive search vs {foe} · player A on side {battle['player_roles']['a'][1]}")
            except ValueError as exc:
                # Unalignable public perspectives cannot be animated. Do not interpolate.
                if str(exc) not in ("Public perspective lengths differ; do not guess alignment",
                                    "Public event chronology differs","Ambiguous observer projection"):
                    raise
                reasons["unalignable"] += 1
                continue
            if not supported(replay,files):
                reasons["sprites"] += 1
                continue
            replay["detail"] = "The panel shows intended choices. The animation shows public announcements."
            replay["limitations"] = [
                "This public projection omits some effect details. A selected action may never execute.",
                "A different choice in this replay cannot establish a different outcome."]
            provenance = replay.pop("provenance")
            replay["provenance"] = {}
            data = dict(version=VERSION,replay=replay,frames=frames)
            index(data)
            return data,dict(cell=name,match=i,skips=reasons,decisions=len(frames),source=provenance,
                             changes=sum(d["direct"]!=d["choice"] for d in frames))
    raise ValueError(f"No compatible illustration in this panel: {reasons}")
