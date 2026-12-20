"""Supervised, offline Phase 6 closeout. No dispatch, server, optimizer or model writes."""
import json
import time

from battlemind.comparison import ensure_closed,inventory,write
from battlemind.environment import ROOT,sha256
from .phase6_balance import DEST,HOME,PREFIX,required
from .phase6_budget import OUT,read
from .phase6_chart import draw
from .phase6_collect import sources
from .phase6_quality import quality
from .phase6_results import ADAPT,TACTIC,TREE,decode,export,headline,report
from .phase6_review import audit
from .phase6_spotlight import project,save


def evidence_hashes():
    sources_for_report = ["diagnostics/phase6_"+f+".py" for f in
                          ("report","quality","results","review","spotlight","balance","chart")]
    sources_for_report += ["diagnostics/phase5_"+f+".py" for f in ("report","scores","verify")]
    sources_for_report += ["src/battlemind/viewer/"+f for f in
                           ("app.css","app.js","boot.js","index.html","analysis.js")]
    sources_for_report += ["docs/phase6/spotlight.json","docs/phase6/spotlight.sha256",
                           "requirements-api.lock","diagnostics/phase6_viewer.cjs"]
    files = [ROOT/f for f in sources_for_report]+[OUT/"ledger.json",OUT/"checks/qualified.json"]
    for directory in (OUT/"development",OUT/"learn",PREFIX,DEST):
        files.extend(directory/name for name in ("hashes.json","freeze.json"))
    return {**sources("final"),**{f.relative_to(ROOT).as_posix():sha256(f) for f in files}}


def portable(groups,folder,metrics):
    """Use the exact same evaluator as a clean checkout and check the conversion."""
    path = folder/"blocks.csv"
    export(groups,path)
    with path.open(encoding="ascii",newline="") as f:
        stats = report(decode(f))
    if stats["primary"]!=metrics["primary"]:
        raise ValueError("Changed primary comparison")
    for k,d in stats["differences"].items():
        if metrics["differences"][k]!=d["overall"]:
            raise ValueError("Aggregate schedule cannot reproduce matched contrast")
    for key,r in stats["final"].items():
        original = metrics["agents"][key]
        if (r["scored"]!=original["completed"] or any(r[k]!=original[k] for k in
                ("wins","losses","draws","requested","score"))):
            raise ValueError("Changed outcome accounting")
    return stats


def gates(stats,metrics,checks):
    a = stats["differences"][ADAPT+" minus "+TREE]["overall"]
    b = stats["differences"][ADAPT+" minus "+TACTIC]["overall"]
    performance = metrics["agents"][ADAPT]
    conditions = dict(tree=a.get("positive_gate",False),tactical=b.get("positive_gate",False),
                      five_points=b.get("estimate_at_least_five_points",False),
                      legal=checks["counts"]["invalid"]==0,
                      latency=performance["policy_ms"]["p95"]<20)
    return dict(conditions=conditions,promote=all(conditions.values()))


def reconcile_counts(evidence,result):
    counts = evidence["counts"]
    q = result["counts"]
    if (sum(q.values())!=counts["decisions"] or q["paired"]!=result["reply"]["both"]["rows"]
            or result["value"]["games"]!=counts["scored"]
            or result["value"]["rows"]!=counts["decisions"]-q.get("excluded_terminal",0)
                                      -q.get("forced_or_missing_active",0)):
        raise ValueError("Coverage mismatch")
    for name,detail in evidence["search"].items():
        searched = result["search"][name]
        if (searched["requests"]!=detail["counts"]["searched"]
                or sum(searched["coverage"].values())!=searched["requests"]
                or searched["coverage"]["paired"]!=searched["all"]["rows"]):
            raise ValueError("Missing search traces")


def engineering(evidence,metrics):
    """Small public artifact. Keep private per-request examples and paths out."""
    fit = read(OUT/"learn/freeze.json")
    training = read(OUT/"learn/training.json")
    models = {key:{k:v for k,v in training[key].items() if k in ("history","parameters")}
              for key in ("state","gru")}
    qualification = read(OUT/"checks/qualified.json")
    phases = evidence["phases"]
    timings = {}
    for name,model in metrics["agents"].items():
        decision_count = model["counts"]["decisions"]
        detail = phases["final"]["search"].get(name)
        item = dict(decisions=decision_count,policy_ms=model["policy_ms"],
                    policy_seconds=model["inference_seconds"],
                    decisions_per_policy_second=decision_count/model["inference_seconds"])
        if detail is not None:
            if decision_count!=detail["counts"]["decisions"]:
                raise ValueError("Unreconciled timing population")
            item["search"] = {k:detail[k] for k in ("counts","changes","gates","budgets","ms")}
        timings[name] = item
    return dict(version="phase6-measurements-1",games=fit["games"],rows=fit["rows"],
                controls=models,calibration=read(OUT/"learn/responses.json")["scales"],
                development=qualification["comparison"],agents=timings,
                coverage={k:dict(counts=v["counts"],reasons=v["reasons"]) for k,v in phases.items()})


def release_json(path,data):
    """Write portable summaries with stable line endings and no absolute run paths."""
    with path.open("x",encoding="utf8",newline="\n") as out:
        json.dump(data,out,allow_nan=False,indent=2)
        out.write("\n")


def main():
    ledger = required("checks")
    folder = HOME/"report"
    folder.mkdir(exist_ok=False)
    freeze = evidence_hashes()
    write(folder/"freeze.json",freeze)
    start = time.monotonic()
    evidence,groups,folders,manifest = audit(ledger)
    write(folder/"audit.json",evidence)
    metrics = read(DEST/"metrics.json")
    stats = portable(groups,folder,metrics)
    final = evidence["phases"]["final"]
    stats["decision"] = gates(stats,metrics,final)
    write(folder/"summary.json",stats)
    headline(stats)
    print("Assessment",stats["decision"])
    data,info = project(DEST,read(PREFIX/"freeze.json")["configs"])
    info["sha256"] = save(folder,data)
    if (info["sha256"]!=freeze["docs/phase6/spotlight.json"]
            or info["sha256"]!=(ROOT/"docs/phase6/spotlight.sha256").read_text().strip()):
        raise ValueError("Public replay differs from audited projection")
    write(folder/"example.json",info)
    print("Recorded example",info,flush=True)
    result = quality(groups["final"],folders,manifest,folder/"forecasts.csv")
    reconcile_counts(final,result)
    release_json(folder/"quality.json",result)
    release_json(folder/"engineering.json",engineering(evidence,metrics))
    with (folder/"comparisons.svg").open("x",encoding="utf8",newline="\n") as out:
        out.write(draw(folder))
    print("Reserved forecast contrast",result["reply"]["reserved"]["differences"]["adaptive-original"])
    if evidence_hashes()!=freeze or ledger!=required("checks"):
        raise ValueError("Source, evidence or allocation changed")
    for path in (OUT/"learn",OUT/"development",PREFIX,DEST):
        if inventory(path)!=read(path/"hashes.json"):
            raise ValueError(f"Changed inputs at {path.name}")
    ensure_closed(8000)
    write(folder/"closure.json",dict(ok=True,wall_before_hashes=time.monotonic()-start,
          cleanup=True,unchanged=True,requested=0))
    write(folder/"hashes.json",inventory(folder))
    if inventory(folder)!=read(folder/"hashes.json"):
        raise ValueError("Changed report")
    print("Audit complete",sha256(folder/"hashes.json"))


if __name__=="__main__":
    main()
