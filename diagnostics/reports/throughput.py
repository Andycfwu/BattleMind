"""9A.1 de-identified timing report. Default mode only reads published aggregates."""
import argparse
import json
from math import isfinite

from .counterplay import PACKS, FOES, ROOT, digest, gate, read

PUBLIC = ROOT/"docs/phase9a1.json"


def summarize(data):
    blocks = data["blocks"]
    if ([b["cell"] for b in blocks] != [f"cell{i:03}" for i in range(8)]
            or data["version"] != "throughput-1"):
        raise ValueError("Broken qualification schedule")
    if ([(b["pack"],b["foe"]) for b in blocks] != [(p,f) for p in PACKS for f in FOES]
            or sum(data["outcomes"].values()) != 192):
        raise ValueError("Incomplete roster or outcome coverage")
    for b in blocks:
        if (any(type(b[k]) is not int for k in ("a","b","hits","take","switches","verified"))
                or not all(isfinite(b[k]) and b[k]>0 for k in ("run_and_close","audit","seconds","a","b"))
                or b["base"]["count"] != b["fast"]["count"] or b["base"]["other"] != b["fast"]["other"]
                or b["base"]["hits"] != b["fast"]["hits"] or b["verified"] != b["a"]+b["b"]
                or b["terminals"] != 24 or b["invalid"] or b["warnings"]
                or b["run_and_close"]+b["audit"]>b["seconds"]
                or not 0<=b["take"]<=b["hits"]<=24 or not 0<=b["switches"]<=b["hits"]):
            raise ValueError("Unverified cell")
    def total(k):
        return sum(b[k] for b in blocks)
    decision = gate(total("hits"),total("take"),total("switches"),data["latency"][1],
                    [b["seconds"] for b in blocks])
    timings = {arm:{k:sum(b[arm][k] for b in blocks) for k in ("count","other","hits","policy","audit")}
               for arm in ("base","fast")}
    if (decision["gates"] != data["gates"] or any(
            (d["count"],d["other"],d["hits"])!=(5944,6073,173)
            or not 0<d["policy"]<d["audit"] for d in timings.values())):
        raise ValueError("Gate or retained coverage mismatch")
    return dict(offline=timings,live={k:total(k) for k in (
        "a","b","verified","hits","take","switches","turns","nodes","policy_seconds",
        "run_and_close","audit","match_seconds","seconds","python_cpu","server_cpu")},
        **decision)


def export():
    from battlemind.comparison import inventory, check_partition
    from battlemind.labels import read_jsonl
    from ..campaign_audit import check_dispatch
    from ..competitive_budget import reconcile
    from ..throughput.live import OUT, PROFILE, PLAN, ready, code
    from ..throughput.profile import PANEL, verify
    from .counterplay_export import runtime, routes

    ready()
    cells, source = verify()
    panel = OUT/"9a/panel"
    ledger = read(OUT/"ledger.json")
    entry = ledger["phases"]["9a"]
    report = read(panel.parent/"report.json")
    fresh = entry.copy()
    reconcile(panel,fresh)
    freeze = read(panel/"freeze.json")
    if (ledger["state"]!=entry["state"] or (entry["state"]=="passed")!=report["passed"]
            or entry!=fresh or entry["state"] not in ("passed","held") or entry["scored"]!=192
            or not entry["cleanup"] or entry["source"]!=code() or ledger["specification"]!=digest(PLAN)
            or entry["report"]!=digest(panel.parent/"report.json")
            or report["inventory"]!=digest(panel/"hashes.json") or inventory(panel)!=read(panel/"hashes.json")
            or report["prior"]!=11736 or entry["requested"]!=192 or report["warnings"]
            or freeze["source"]!=source or freeze["schedule"]!=read(PANEL/"freeze.json")["schedule"]
            or freeze["model"] is not None or report["fit"] is not None):
        raise ValueError("Qualification provenance mismatch")
    check_dispatch({c["name"]:c["config"] for c in freeze["schedule"]},read_jsonl(panel/"requests.jsonl"))
    games = read(panel/"games.json")
    check_partition(games,read(PANEL/"games.json"))
    profile = read(PROFILE)
    summary = report["summary"]
    blocks = []
    for i,c in enumerate(cells):
        proof = read(panel/(c.name+".json"))
        s = proof["summary"]
        audit = proof["audit"]
        folder = panel/c.name
        records = games[i*24:i*24+24]
        identity = digest(folder/"run.json")
        if (len(records)!=24 or any(g["key"]!=f"{identity}:{j}" or g["exclusion"]
                                   for j,g in enumerate(records))):
            raise ValueError("Missing or excluded game")
        if (audit["competition"]["observed_a_roles"]!={"p1":12,"p2":12}
                or audit["decisions"]!=audit["neural_decisions"]+proof["other"]
                or s["labels"]["unknown_intended_choices"]):
            raise ValueError("Role or choice coverage changed")
        trials = [g["trial"] for g in records if g["trial"]]
        stats = runtime(folder,proof,proof["seconds"])
        counts = routes(folder)
        blocks.append(dict(**profile["blocks"][i],**stats,pack=c.pack,foe=c.config.agent_b,
            a=audit["neural_decisions"],b=proof["other"],verified=s["labels"]["verified_intended_choices"],
            invalid=s["invalid_action_incidents"],warnings=s["client_warning_records"],
            terminals=audit["competition"]["verified_terminals"],nodes=sum(r["nodes"] for r in counts.values()),
            hits=len(trials),take=sum(t["z"] for t in trials),
            switches=sum(t["alternative"].startswith("switch:") for t in trials),
            seconds=summary["cell_seconds"][i]))
    return dict(version="throughput-1",outcomes=summary["scored"]["outcomes"],blocks=blocks,gates=report["gates"],
                latency=summary["latency_ms"]["random-disagreement"],profile_p95=profile["p95_ms"],
                resources={k:entry[k] for k in ("seconds","cpu_sample","peak_rss","overrun")},
                hashes=dict(ledger=digest(OUT/"ledger.json"),profile=digest(PROFILE),
                            report=entry["report"],inventory=report["inventory"],plan=digest(PLAN)))


if __name__=="__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    group = cli.add_mutually_exclusive_group()
    group.add_argument("--verify-local",action="store_true")
    group.add_argument("--export",action="store_true")
    args = cli.parse_args()
    data = export() if args.export else read(PUBLIC)
    result = summarize(data)
    if args.verify_local and export()!=data:
        raise ValueError("Local evidence differs from release")
    if args.export:
        with PUBLIC.open("x",encoding="utf8",newline="\n") as f:
            json.dump(data,f,indent=2,allow_nan=False)
            f.write("\n")
    print(json.dumps(result,indent=2))
