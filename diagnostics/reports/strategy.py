"""Phase 9B. Read-only evidence for the stopped 9B allocation."""
import argparse
from collections import Counter
import json

from .counterplay import ROOT, digest, read

PUBLIC = ROOT/"docs/phase9b.json"
LEDGER = "d23b9be183bc068638ad52a85a3986e938838184c37bbc296df07af7b5f2a7f7"


def interrupted(data):
    """Validate only the 32 completed fit cells. A missing gate has no truth value."""
    if (data["version"]!="strategy-9b-stopped-1" or data["hashes"]["ledger"]!=LEDGER
            or data["state"]!="failed" or data["fit"] is not None or data["passed"] is not None
            or data["dispatch"]!=dict(fit=768,select=0,test=0,outside=0)):
        raise ValueError("Not the stopped allocation")
    blocks = data["cells"]
    if len(blocks)!=32:
        raise ValueError("Missing audited cells")
    counts = Counter()
    for i,b in enumerate(blocks):
        if (b["cell"]!=f"cell{i:03d}" or b["pack"]!=f"fit{1+i//4%4}"
                or b["foe"]!=("tempo","pivot","finisher","relay")[i%4]
                or b["wins"]+b["losses"]+b["draws"]!=24
                or b["keep"]+b["take"]+b["no_hit"]!=24
                or not 0<=b["usable"]<=b["keep"]+b["take"]<=24
                or not 0<=b["keep_usable"]<=b["keep"]
                or not 0<=b["usable"]-b["keep_usable"]<=b["take"]
                or not 0<=b["unknown_games"]<=b["unknown_labels"]
                or b["keep"]+b["take"]-b["usable"]>b["unknown_games"]):
            raise ValueError("Invalid prefix")
        for k,v in b.items():
            if k not in ("cell","pack","foe"):
                if type(v) is not int or v<0:
                    raise ValueError("Invalid count")
                counts[k]+=v
    for k in ("draws","unknown_labels"):
        if counts[k]!=data["resources"][k]:
            raise ValueError("Ledger discrepancy")
    return dict(state="failed",requested=768,never_started=5376,totals=counts,learned=None)


def export():
    """Audit the exact closed prefix offline without invoking fitting or a simulator."""
    from dataclasses import asdict
    from battlemind.comparison import check_partition, inventory, source_manifest
    from battlemind.competitive import audit_schedule
    from battlemind.labels import audit_labels, read_jsonl
    from battlemind.runner import policy_seed
    from ..campaign_audit import check_dispatch
    from ..competitive_budget import reconcile
    from ..counterplay import collect
    from ..counterplay.evidence import eligibility, check_assignment
    from ..strategy import live

    live.verify()
    path = live.OUT/"9b"
    panel = path/"panel"
    ledger = read(live.OUT/"ledger.json")
    row = ledger["phases"]["9b"]
    entry = read(path/"entry.json")
    checked = row.copy()
    reconcile(panel,checked)
    if (digest(live.OUT/"ledger.json")!=LEDGER or row!=checked or not row["cleanup"]
            or any(row.get(k)!=v for k,v in entry["phases"]["9b"].items()
                   if k not in ("requested","never_started","state"))
            or row["source"]!=live.code() or ledger["specification"]!=digest(live.PLAN)
            or digest(live.OUT/live.PLAN.name)!=ledger["specification"]
            or any((panel/name).exists() for name in ("development.json","ridge.json","selected.json",
                                                      "games.json","hashes.json")) or (path/"report.json").exists()):
        raise ValueError("Changed run")
    freeze = read(panel/"freeze.json")
    cells = collect.schedule("9b")
    if (freeze["source"]!=source_manifest() or freeze["prior"]!=12120
            or freeze["schedule"]!=json.loads(json.dumps([asdict(c) for c in cells]))):
        raise ValueError("Schedule changed")
    check_dispatch({c["name"]:c["config"] for c in freeze["schedule"][:32]},read_jsonl(panel/"requests.jsonl"))
    stopped = panel/"cell032"
    if (read_jsonl(stopped/"events.jsonl")!=[dict(kind="run_error",message="TimeoutError: ")]
            or read_jsonl(stopped/"decisions.jsonl") or read(stopped/"summary.json")["not_started"]!=24
            or any(b["status"]!="not_started" for b in read_jsonl(stopped/"battles.jsonl"))
            or sorted(p.name for p in panel.iterdir() if p.is_dir())!=[c.name for c in cells[:33]]):
        raise ValueError("Unexpected dispatch after stop")
    identities,blocks = [],[]
    for i,c in enumerate(cells[:32]):
        folder = panel/c.name
        receipt = read(panel/(c.name+".json"))
        proof = receipt["audit"]
        cfg = freeze["schedule"][i]["config"]
        meta = read(folder/"run.json")
        battles = read_jsonl(folder/"battles.jsonl")
        moves = read_jsonl(folder/"decisions.jsonl")
        comp = audit_schedule(folder,cfg,battles,read_jsonl(folder/"events.jsonl"),moves,quarantine_clauses=True)
        labels = audit_labels(folder)
        if (meta["config"]!=cfg or meta["code_sha256"]!=freeze["source"] or comp!=proof["competition"]
                or not labels.items()<=proof.items() or comp["observed_a_roles"]!={"p1":12,"p2":12}
                or comp["verified_terminals"]!=24 or read(folder/"summary.json")!=receipt["summary"]
                or len(moves)!=proof["neural_decisions"]+receipt["other"]):
            raise ValueError("Inconsistent receipt")
        trials = {}
        for m in moves:
            t = m["policy_evaluation"].get("trial") if m["player"]=="a" else None
            if t:
                j = m["match"]
                if j in trials or m["player"]!="a" or t["kind"]!="disagreement":
                    raise ValueError("Wrong intervention")
                check_assignment(t,m,policy_seed(cfg["seed"],j,"a"),True)
                trials[j] = t
        identity = digest(folder/"run.json")
        totals = dict.fromkeys(("wins","losses","draws","keep","take","no_hit","usable","keep_usable",
                                "unknown_games","unknown_labels","switches"),0)
        for b in battles:
            j = b["match"]
            identities.append(dict(key=f"{identity}:{j}",engine=b["engine_record"]["sha256"]))
            score,reason = eligibility(dict(result=b["winner"]),b)
            totals[{"a":"wins","b":"losses","draw":"draws"}[b["winner"]]]+=1
            totals["unknown_games"]+=int(reason=="uncertain_commitment")
            totals["unknown_labels"]+=b["labels"]["unknown_intended_choices"]
            if j in trials:
                take = trials[j]["z"]
                totals["take" if take else "keep"]+=1
                totals["switches"]+=int(trials[j]["alternative"].startswith("switch:"))
                totals["usable"]+=int(score is not None)
                totals["keep_usable"]+=int(score is not None and not take)
            else:
                totals["no_hit"]+=1
        s = receipt["summary"]
        blocks.append(dict(cell=c.name,pack=c.pack,foe=cfg["agent_b"],**totals,
                           a=proof["neural_decisions"],b=receipt["other"],
                           invalid=s["invalid_action_incidents"],warnings=s["client_warning_records"]))
    check_partition(identities,live.prior_games(collect.archives))
    # A post-stop digest only. Collection never reached the final inventory.
    import hashlib
    current = hashlib.sha256(json.dumps(inventory(panel),sort_keys=True).encode()).hexdigest()
    return dict(version="strategy-9b-stopped-1",state=ledger["state"],fit=None,passed=None,
                dispatch=dict(fit=len(identities),select=0,test=0,outside=0),cells=blocks,
                resources={k:v for k,v in row.items() if k not in ("source","error","utc")},
                hashes=dict(ledger=LEDGER,plan=ledger["specification"],post_stop_panel=current,
                            freeze=digest(panel/"freeze.json"),log=digest(path/"worker.log"),
                            requests=digest(panel/"requests.jsonl"),qualification=live.PIN))


if __name__=="__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    modes = parser.add_mutually_exclusive_group()
    modes.add_argument("--verify-local",action="store_true")
    modes.add_argument("--export",action="store_true")
    args = parser.parse_args()
    data = export() if args.export else read(PUBLIC)
    result = interrupted(data)
    if args.verify_local and json.loads(json.dumps(export()))!=data:
        raise ValueError("Local evidence differs from release")
    if args.export:
        with PUBLIC.open("x",encoding="utf8",newline="\n") as stream:
            json.dump(data,stream,indent=2,allow_nan=False)
            stream.write("\n")
    print(json.dumps(result,indent=2))
