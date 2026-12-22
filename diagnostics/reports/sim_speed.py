"""Portable Phase 9A.2 qualification and paired simulator results."""
import argparse
import json

from .counterplay import ROOT, PACKS, FOES, gate, read, digest

PUBLIC = ROOT/"docs/phase9a2.json"


def summarize(data):
    games, sim = data["cells"], data["simulation"]
    order = [(p,f) for p in PACKS for f in FOES]
    if (data["version"]!="sim-speed-1" or [(g["pack"],g["foe"]) for g in games]!=order
            or [s["name"] for s in sim]!=[f"cell{i:03}.jsonl" for i in range(8)]
            or data["parity"]["counts"]!=[6471,6603,169] or not data["parity"]["passed"]
            or sum(s["nodes"] for s in sim)!=17719 or sum(data["results"].values())!=192):
        raise ValueError("Incomplete comparison")
    for g in games:
        if (any(type(g[k]) is not int or g[k]<0 for k in ("a","b","nodes","turns","take","hits","switches"))
                or not g["a"] or not g["b"] or g["verified"]!=g["a"]+g["b"] or g["terminals"]!=24 or g["games"]!=24
                or g["warnings"] or g["invalid"] or g["roles"]!=[12,12]
                or not 0<=g["take"]<=g["hits"]<=24 or not 0<=g["switches"]<=g["hits"]
                or not 0<g["policy_seconds"]<=g["match_seconds"]<=g["run_and_close"]
                or not 0<g["audit"]<=g["seconds"]-g["run_and_close"]):
            raise ValueError("Unverified cell")
    sums = {k:sum(g[k] for g in games) for k in ("hits","take","switches","verified","a","b",
            "nodes","turns","policy_seconds","run_and_close","audit","seconds","match_seconds")}
    live = gate(sums["hits"],sums["take"],sums["switches"],data["latency_ms"][1],[g["seconds"] for g in games])
    live.pop("reduction")  # The historical report expressed a shortfall relative to observed time.
    live["headroom_seconds"] = live["maximum"] - live["mean_seconds"]
    if live["gates"]!=data["gates"]:
        raise ValueError("Gate changed")
    if any(w["exit"]!=0 or w["blocks"]!=8 or w["messages"]<=9 for w in data["workers"].values()) or (
            set(data["workers"])!={"audit","play"} or data["workers"]["audit"]!=data["workers"]["play"]):
        raise ValueError("Incomplete or divergent worker streams")
    if data["stage"]["nodes"]!=sum(s["nodes"] for s in sim):
        raise ValueError("Unequal simulator coverage")
    totals = {}
    for arm in ("fresh","warm"):
        if any(not 0<s[arm]["calls"]+s[arm]["setup"]<=s[arm]["total"]<100 for s in sim):
            raise ValueError("Invalid simulator timing")
        totals[arm] = sum(s[arm]["total"] for s in sim)
    return dict(timing=totals,reduction_fraction=1-totals["warm"]/totals["fresh"],counts=sums,gate=live)


def export():
    from battlemind.comparison import inventory,check_partition
    from battlemind.labels import read_jsonl
    from ..campaign_audit import check_dispatch
    from ..competitive_budget import reconcile
    from ..sim_speed import live, capture, profile
    from ..throughput.profile import verify, PANEL
    from .counterplay_export import runtime, routes

    live.ready()
    cells,source = verify()
    capture.verify()
    path = live.OUT/"9a"
    panel = path/"panel"
    ledger = read(live.OUT/"ledger.json")
    entry = ledger["phases"]["9a"]
    report = read(path/"report.json")
    fresh = entry.copy()
    reconcile(panel,fresh)
    freeze = read(panel/"freeze.json")
    if (ledger["state"]!=entry["state"] or (entry["state"]=="passed")!=report["passed"]
            or entry!=fresh or entry["state"] not in ("passed","held") or entry["scored"]!=192
            or not entry["cleanup"] or entry["source"]!=live.code() or ledger["specification"]!=digest(live.PLAN)
            or entry["report"]!=digest(path/"report.json") or entry["workers"]!=digest(path/"workers.json")
            or report["inventory"]!=digest(panel/"hashes.json") or inventory(panel)!=read(panel/"hashes.json")
            or report["prior"]!=11928 or entry["requested"]!=192 or report["warnings"]
            or freeze["source"]!=source or freeze["schedule"]!=read(PANEL/"freeze.json")["schedule"]
            or freeze["model"] is not None or report["fit"] is not None):
        raise ValueError("Changed qualification")
    check_dispatch({c["name"]:c["config"] for c in freeze["schedule"]},read_jsonl(panel/"requests.jsonl"))
    records = read(panel/"games.json")
    check_partition(records,read(PANEL/"games.json")+read(capture.PANEL/"games.json"))
    for b in profile.inputs():
        if digest(profile.DATA/b["name"])!=b["sha"]:
            raise ValueError("Changed capture")
    blocks = []
    for i,c in enumerate(cells):
        folder = panel/c.name
        proof = read(panel/(c.name+".json"))
        s,a = proof["summary"],proof["audit"]
        comp = a["competition"]
        group = records[24*i:24*i+24]
        identity = digest(folder/"run.json")
        if len(group)!=24 or any(r["key"]!=f"{identity}:{j}" or r["exclusion"] for j,r in enumerate(group)):
            raise ValueError("Unverified game index")
        trials = [r["trial"] for r in group if r["trial"]]
        blocks.append(dict(pack=c.pack,foe=c.config.agent_b,**runtime(folder,proof,proof["seconds"]),
            seconds=report["summary"]["cell_seconds"][i],verified=s["labels"]["verified_intended_choices"],
            a=a["neural_decisions"],b=proof["other"],terminals=comp["verified_terminals"],
            roles=[comp["observed_a_roles"][k] for k in ("p1","p2")],warnings=s["client_warning_records"],
            invalid=s["invalid_action_incidents"],nodes=sum(t["nodes"] for t in routes(folder).values()),
            hits=len(trials),take=sum(t["z"] for t in trials),
            switches=sum(t["alternative"].startswith("switch:") for t in trials)))
    sim = read(live.PROFILE)
    return dict(version="sim-speed-1",cells=blocks,simulation=sim["blocks"],stage=sim["stage"],
                parity=read(live.PARITY),workers=read(path/"workers.json"),gates=report["gates"],
                latency_ms=report["summary"]["latency_ms"]["random-disagreement"],
                results=report["summary"]["scored"]["outcomes"],
                resources={k:entry[k] for k in ("seconds","cpu_sample","peak_rss","overrun")},
                hashes=dict(plan=digest(live.PLAN),ledger=digest(live.OUT/"ledger.json"),report=entry["report"],
                            inventory=report["inventory"],parity=live.PIN,profile=digest(live.PROFILE),capture=profile.PIN))


if __name__=="__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    mode = cli.add_mutually_exclusive_group()
    mode.add_argument("--verify-local",action="store_true")
    mode.add_argument("--export",action="store_true")
    args = cli.parse_args()
    data = export() if args.export else read(PUBLIC)
    result = summarize(data)
    if args.verify_local and export()!=data:
        raise ValueError("Local evidence differs from release")
    if args.export:
        with PUBLIC.open("x",encoding="utf8",newline="\n") as stream:
            json.dump(data,stream,indent=2,allow_nan=False)
            stream.write("\n")
    print(json.dumps(result,indent=2))
