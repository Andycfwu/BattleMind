"""Zero-game qualification and balanced cell plans. Never calls the battle runner."""
import argparse
import asyncio
from collections import Counter
from dataclasses import asdict, replace
import importlib.metadata as metadata
import importlib
import json
from pathlib import Path
import socket
import time

import numpy as np

from .action_data import load_development
from .action_fit import aligned
from .adapter import resolve_action
from .competitive import NAMES, load_models
from .dataset import load_predictor
from .environment import ROOT, LocalServer, healthcheck, inspect_server, sha256, source_manifest, command, executable
from .labels import snapshot_hash
from .learned_policy import load_checkpoint
from .runner import RunConfig, make_policy, scheduled_match


def metamon():
    # The pinned basic.py and kaizo.py use these exact import paths.
    tests = {"GymLeader": ("poke_env.environment", "Battle"),
             "EmeraldKaizo": ("poke_env.environment.battle", "Battle")}
    results = {}
    for name,(module,symbol) in tests.items():
        try:
            getattr(importlib.import_module(module), symbol)
        except (ImportError, AttributeError) as error:
            results[name] = str(error)
        else:
            results[name] = "import available, native transport still unqualified"
    return dict(revision="0a00a759c9a4382a2877088d828302ec294a05a5",
                gymnasium=metadata.version("gymnasium"), required=">=0.26,<=0.29.1",
                poke_env=metadata.version("poke-env"), probes=results, admitted=False)


def cells(config):
    if len(set(config.teams)) != 4 or len(config.teams) != 4 or config.battles != 24:
        raise ValueError("Require four distinct teams and 24 slots")
    for arm in NAMES:
        for opponent in ("gen1-heuristic","learned-score"):
            learned = opponent == "learned-score"
            cell = replace(config, agent_a=arm, agent_b=opponent,
                           predictor="models/v4-supervised.json" if learned else None,
                           checkpoint_b="runs/v5-acceptance/selected.json" if learned else None)
            cell.validate()
            yield cell


def fingerprints(files, showdown):
    """Canonicalize with the pinned engine, ignoring order only for overlap checks."""
    script = """
    const {Teams, toID} = require('./dist/sim/index.js');
    const teams = JSON.parse(require('fs').readFileSync(0,'utf8'));
    console.log(JSON.stringify(teams.map(text => {
        const team = Teams.import(text);
        return {packed: Teams.pack(team), sets: team.map(s => ({
            ...s, species: toID(s.species), moves: s.moves.map(toID).sort()
        }))};
    })));
    """
    raw = command([executable("node"),"-e",script],showdown,json.dumps([p.read_text() for p in files]))
    records = []
    for team in json.loads(raw):
        sets = [snapshot_hash(s) for s in team["sets"]]
        if len(sets) != 6 or len(set(sets)) != 6:
            raise ValueError("Expected six distinct sets")
        records.append(dict(packed=snapshot_hash(team["packed"]), sets=sets,
                            unordered=snapshot_hash(sorted(sets)),
                            lead=snapshot_hash([sets[0],*sorted(sets[1:])]),
                            roster=sorted(s["species"] for s in team["sets"])))
    if len({r["unordered"] for r in records}) != len(files):
        raise ValueError("Repeated normalized team")
    overlap = [[len(set(a["sets"]) & set(b["sets"])) for a in records[:4]] for b in records[4:]]
    return dict(teams=records, shared_sets_vs_original=overlap)


def replay(models):
    examples = [e for e in load_development()[0] if e.partition == "development_check"]
    snapshots = aligned(examples)
    rows = {}
    for name in NAMES:
        agents, routes, changes, times = {}, Counter(), 0, []
        for item, obs in zip(examples,snapshots,strict=True):
            key = item.key, item.side
            if key not in agents:
                agents[key] = make_policy(name, 42, checkpoint=models)
            start = time.perf_counter_ns()
            result = agents[key].act(obs)
            times.append((time.perf_counter_ns()-start)/1e6)
            routes[result.route] += 1
            changes += int(result.chosen_action != max(result.base, key=result.base.get))
            if set(result.probabilities) != {a.id for a in obs.legal_actions}:
                raise ValueError("Menu mismatch")
            rows.setdefault((item.key,item.decision), {})[name] = result.chosen_action
        expected = dict(zip(NAMES,(0,31,34)))
        if (len(times) != 2416 or changes != expected[name] or routes["only"] != 129
                or routes["v2"] != 321 or routes["neural" if name == NAMES[0] else name] != 1966):
            raise ValueError(f"Phase 3C.2 parity failure: {name}, {routes}, {changes}")
        yield name, dict(routes=routes, requests=len(times), changes=changes,
                         p95_ms=float(np.percentile(times,95)))
    # Check each counterfactual against its exact recorded request, never the historical outcome.
    from .labels import read_jsonl
    from .schema import snapshot_from_dict
    verified = 0
    for path in (ROOT/"runs/v4-development").glob("*/decisions.jsonl"):
        run = sha256(path.parent/"run.json")
        for row in read_jsonl(path):
            key = f"{run}:{row['match']}",row["decision_id"]
            if key in rows:
                obs = snapshot_from_dict(row["observation"])
                for choice in rows.pop(key).values():
                    resolve_action(choice, obs, row["legal_mapping"])
                    verified += 1
    if rows or verified != len(examples)*len(NAMES):
        raise ValueError("Incomplete command replay")


async def qualify(output, handshake):
    output.mkdir(exist_ok=False, parents=True)
    start = time.monotonic()
    base = RunConfig(**json.loads((ROOT/"configs/competitive.json").read_text()))
    original = json.loads((ROOT/"configs/milestone2.json").read_text())["teams"]
    files = [ROOT/p for p in original+list(base.teams)]
    diagnostics = inspect_server(ROOT/base.showdown,files,base.port)
    if len({sha256(p) for p in files}) != 8:
        raise ValueError("Repeated team")
    predictor, selected = ROOT/"models/v4-supervised.json", ROOT/"runs/v5-acceptance/selected.json"
    if (sha256(predictor) != "44a403e1771cf15f31987a08d31c7856900f04d3fc2eca2c957a23704f04a252"
            or sha256(selected) != "35c2071bf94364bd8812a196091ab06c0d7c1fa994a6e0a4003c23d2ac8bcd6e"):
        raise ValueError("Frozen reference changed")
    load_checkpoint(selected,load_predictor(predictor)[1])
    models, provenance = load_models(NAMES)
    support = []
    for team in diagnostics["validation"]["teams"]:
        species = set(team["species_types"])
        moves = set(team["moves"])
        support.append(dict(path=team["path"],
            unknown_actor_species=sorted(s for s in species if "species:"+s not in models.encoder.entity),
            unknown_actor_moves=sorted(m for m in moves if "move:"+m not in models.encoder.entity),
            unknown_prior_species=sorted(species-models.ids.keys()),
            unknown_events=sorted(({f"switch:{s}" for s in species}|{f"move:{m}" for m in moves})-models.events.keys())))
    report = dict(games_requested=0, environment=diagnostics, models=provenance, support=support,
                  fingerprints=fingerprints(files,ROOT/base.showdown),
                  references={p.name:sha256(p) for p in (predictor,selected)}, metamon=metamon(),
                  replay=dict(replay(models)), code=source_manifest(), handshake=None,
                  schedule=[scheduled_match(i,4) for i in range(24)])
    for pack,teams in (("original",original),("qualification",base.teams)):
        for cell in cells(replace(base,teams=tuple(teams))):
            file = output/f"{pack}-{cell.agent_a}-{cell.agent_b}.json"
            file.write_text(json.dumps(asdict(cell),indent=2))
    if handshake:
        async with LocalServer(ROOT/base.showdown,base.port,output/"server.log") as server:
            report["handshake"] = await healthcheck(base.port)
        with socket.socket() as sock:
            sock.settimeout(2)
            if server.process.poll() is None or sock.connect_ex(("127.0.0.1",base.port)) == 0:
                raise RuntimeError("Server cleanup failed")
        report["cleanup"] = True
    report["seconds"] = time.monotonic()-start
    (output/"qualification.json").write_text(json.dumps(report,indent=2,allow_nan=False))
    (output/"hashes.json").write_text(json.dumps({p.name:sha256(p) for p in output.iterdir()
                                                 if p.is_file()},indent=2))
    print(report["replay"], report["metamon"], report["handshake"])


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--output",required=True,type=Path)
    parser.add_argument("--handshake",action="store_true")
    args = parser.parse_args()
    asyncio.run(qualify(args.output,args.handshake))
