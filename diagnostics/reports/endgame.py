"""Verify the consumed Phase 8E run and export only public aggregate evidence."""
from collections import Counter
import json
from pathlib import Path

import numpy as np

from battlemind.comparison import ensure_closed, inventory
from battlemind.environment import ROOT, sha256
from battlemind.labels import read_jsonl
from ..competitive_budget import reconcile
from ..endgame_budget import OUT, PANEL, PLAN
from ..endgame_results import BASE, NEW, PUBLIC, advance, portable, METHODS, resample, interval
from ..live_results import results
from ..phase7_budget import read


def calibration(data):
    """Signed prediction minus observed score with the same paired block draws."""
    weights = resample()
    return {key:{name:interval(np.array([
                [r[name]["bias"]*r["games"] if r["games"] else 0, r["games"]] for r in rows
            ]).reshape(2,6,2), weights) for name in METHODS} for key,rows in data["blocks"].items()}


def conversions(path, eligible):
    """Secondary analysis only. Define each cohort once per game, before observing its outcome."""
    from ..live_results import POINTS
    seen = {i:set() for i in eligible}
    for row in read_jsonl(path/"decisions.jsonl"):
        if row["player"]!="a" or row["match"] not in seen:
            continue
        o = row["observation"]
        if o["request_kind"]!="move":
            continue
        own, foe = [[x for x in side if x["health"]["current"]>0]
                    for side in (o["own_team"],o["opponent_revealed"])]
        if not all(any(x["active"] for x in side) for side in (own,foe)):
            continue
        markers = seen[row["match"]]
        other = len(foe)+o["opponent_unseen"]
        if min(len(own), other)<=2:
            markers.add("late")
        if len(own)-other>=2:
            markers.add("lead")
            if any(x["status"] in ("frz","slp") or x["health"]["current"]*4<x["health"]["maximum"]
                   for x in own):
                markers.add("impaired")
    sums = Counter()
    for i, markers in seen.items():
        for k in markers:
            sums[k+"_games"]+=1
            sums[k+"_score"]+=POINTS[eligible[i]]
    return sums


def confirm():
    ensure_closed(8000)
    entry = read(OUT/"ledger.json")
    gate = read(OUT/"gate.json")
    fit = OUT/"learn"
    original = dict(entry)
    reconcile(PANEL,original)
    if (original != entry or entry["state"]!="ok" or gate["slots"]!=entry["requested"]
            or gate["slots"]!=192*(1+gate["advanced"])
            or sha256(fit/"calibration.json")!=gate["checkpoint"]
            or sha256(fit/"inputs.json")!=gate["training"] or sha256(PLAN)!=sha256(OUT/PLAN.name)):
        raise ValueError("Training gate or ledger mismatch")
    if (entry["gate"]!=sha256(OUT/"gate.json") or entry["advanced"]!=gate["advanced"]
            or entry["scheduled"]!=entry["requested"] or entry["overrun"]):
        raise ValueError("Unreconciled reservations")
    for path, checksum in ((fit,gate["inventory"]), (PANEL,entry["inventory"])):
        if sha256(path/"hashes.json")!=checksum or inventory(path)!=read(path/"hashes.json"):
            raise ValueError("Invalid inventory")
    freeze = read(PANEL/"freeze.json")
    if (freeze["gate"]!=gate or entry["code"]!=freeze["code"]
            or any(sha256(ROOT/p)!=v for p,v in {**freeze["source"],**entry["code"]}.items())):
        raise ValueError("Changed experiment sources")
    for prior,(_,pin) in read(fit/"inputs.json")["panels"].items():
        if sha256(ROOT/"runs"/prior/"panel/hashes.json")!=pin:
            raise ValueError("Changed input manifest")
    data = read(PANEL/"blocks.json")
    development = read(fit/"development.json")
    metrics = read(PANEL/"metrics.json")
    if (gate["advanced"]!=advance(development["metrics"]) or gate["advanced"]!=data["advanced"]
            or any(v!=metrics[k] for k,v in portable(data).items())):
        raise ValueError("Inconsistent report")
    checks = Counter()
    by_arm = {}
    schedule = []
    for cell, cfg in freeze["configs"].items():
        path = PANEL/cell
        proof = read(PANEL/(cell+".json"))
        meta = read(path/"run.json")
        audit = proof["audit"]
        arm = cfg["agent_a"]
        model = meta["neural"]["search"]
        if (cfg!=meta["config"] or not audit["ok"] or model["updates"] or model["method"]!=arm
                or (arm==NEW and model["endgame"]!=gate["checkpoint"])
                or "now listening on 127.0.0.1:8000" not in (path/"server.log").read_text()):
            raise ValueError("Cell mismatch")
        comp = audit["competition"]
        for k in ("invalid_action_incidents","unexpected_client_warning_records","server_crash_reports",
                  "known_gen1_annotation_warnings","decisions"):
            checks[k] += proof["summary"][k]
        checks.update(comp["observed_a_roles"])
        by_arm.setdefault(arm,Counter())
        eligible = {b["match"]:b["winner"] for b in read_jsonl(path/"battles.jsonl")
                    if b["status"]=="completed" and b["match"] not in comp["excluded_clause_turn_mismatch"]}
        by_arm[arm].update(conversions(path,eligible))
        for b in read_jsonl(path/"battles.jsonl"):
            i = b["match"]
            result = ("clause_mismatch" if i in comp["excluded_clause_turn_mismatch"]
                      else b["winner"] or b["status"])
            schedule.append(dict(arm=arm,pack=cell.split("-")[0],foe=cfg["agent_b"],i=i,result=result))
            by_arm[arm].update(attempts=b["labels"]["attempts"], unknown=b["labels"]["unknown_intended_choices"])
    if (schedule!=data["schedule"] or sum(v["unknown"] for v in by_arm.values())!=entry["unknown_labels"]
            or checks["p1"]+checks["p2"]!=entry["scored"] or checks["known_gen1_annotation_warnings"]!=metrics["warnings"]
            or checks["unexpected_client_warning_records"] or checks["invalid_action_incidents"]
            or checks["server_crash_reports"] or not read(PANEL/"closure.json")["cleanup"]):
        raise ValueError("Operational check failed")
    for k in ("late","lead","impaired"):
        group = metrics["control"][k]
        if (group["games"]!=by_arm[BASE][k+"_games"]
                or not np.isclose(by_arm[BASE][k+"_score"],group["score"]*group["games"])):
            raise ValueError("Cohort reconstruction mismatch")
    if sum(a["attempts"] for a in by_arm.values())!=checks["decisions"]:
        raise ValueError("Missing attempt records")
    breakdown = {key: {name:{arm:results([r["result"] for r in schedule if r["arm"]==arm and r[key]==name])
                             for arm in (BASE,NEW) if arm in by_arm}
                       for name in sorted({r[key] for r in schedule})} for key in ("pack","foe")}
    return data, dict(ledger={k:v for k,v in entry.items() if k!="code"},checks=checks,by_arm=by_arm,
                      breakdown=breakdown,
                      calibration=calibration(data),
                      times=read(PANEL/"closure.json"), gate=gate, counts=read(fit/"inputs.json")["counts"],
                      folds=development["folds"], inputs=read(fit/"inputs.json")["panels"],
                      versions=freeze["environment"]["versions"], development=development["metrics"],
                      results=metrics, sources={p:sha256(ROOT/p) for p in entry["code"] if "endgame_" in p},
                      spec=sha256(PLAN), ledger_sha256=sha256(OUT/"ledger.json"))


def save(path, data):
    with path.open("x", encoding="utf8",newline="\n") as f:
        json.dump(data,f,indent=2,allow_nan=False)
        f.write("\n")


def export(destination):
    data,summary = confirm()
    destination.mkdir(exist_ok=False)
    # Bin detail is already reported at panel level. Keep only sufficient statistics per block.
    for group in data["blocks"].values():
        for row in group:
            for m in ("original","scalar","capacity"):
                if row["games"]:
                    row[m].pop("bins")
    if any(summary["results"][k]!=v for k,v in portable(data).items()):
        raise ValueError("Export changed metrics")
    save(destination/"blocks.json", data)
    save(destination/"summary.json", summary)
    save(destination/"hashes.json", {f.name:sha256(f) for f in destination.glob("*.json")})


if __name__ == "__main__":
    import argparse
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--export",type=Path)
    options = parser.parse_args()
    if options.export:
        if options.export.resolve() != PUBLIC.resolve():
            parser.error("Export only to the fresh docs/phase8e directory")
        export(options.export)
    else:
        _, private = confirm()
        if (private!=read(PUBLIC/"summary.json")
                or any(sha256(PUBLIC/k)!=v for k,v in read(PUBLIC/"hashes.json").items())
                or any(v!=private["results"][k] for k,v in portable(read(PUBLIC/"blocks.json")).items())):
            raise ValueError("Portable report drift")
        print("Verified",private["ledger_sha256"])
