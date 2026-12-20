"""Independent, read-only evidence and arithmetic checks. No simulation or policy updates."""
from collections import Counter,defaultdict
from dataclasses import asdict
from math import isclose
import json

import numpy as np
import orjson

from battlemind.comparison import check_partition,ensure_closed,inputs,inventory
from battlemind.comparison_stats import metrics,summarize
from battlemind.environment import sha256
from battlemind.labels import read_jsonl
from battlemind.planning.display import frame,validate_frame
from battlemind.planning.panel import EXTENDED
from battlemind.runner import scheduled_match,policy_seed
from .campaign_audit import check_dispatch,older
from .competitive_budget import reconcile
from .phase5_verify import check_trace
from .phase6_balance import (CLOSURE,DEST,HOME,ORIGINAL,PREFIX,QUALIFIED,amendments,
                             split,stopped,unchanged)
from .phase6_budget import CAP,OUT,SPEC,read
from .phase6_collect import DIRECT,prior_games,qualify,schedule,sources
from .phase6_verify import membership


def check_extended(row):
    """Recompute risk-adjusted rankings and visit accounting from recorded diagnostics."""
    v = row["policy_evaluation"]
    t = v["planning"]
    adaptive = v["route"]=="plan-adaptive"
    menu = [a["id"] for a in row["observation"]["legal_actions"]]
    top = t["tactical"]
    direct = v["tactical_scores"]
    if (list(v["base"])!=menu or list(v["probabilities"])!=menu or row["chosen_action"]!=v["chosen_action"]
            or row["legal_mapping"][row["chosen_action"]]!=row["command"] or top not in menu):
        raise ValueError("Wrong recorded legal menu")
    if adaptive:
        validate_frame(frame(row))
    if t["gate"] is not None:
        if (v["budget"]!="direct" or v["signal"] is not None or top!=v["chosen_action"]
                or v["scores"]!=direct or v["downside"] or any(t[k] for k in
                ("visits","replies","nodes","sampled","expansion","backed","first","terminals","replacements"))):
            raise ValueError("Altered direct path")
        return
    if list(direct)!=menu or not 2<=len(menu)<=9 or max(direct,key=direct.get)!=top:
        raise ValueError("Wrong tactical leader")
    signal = v["signal"]
    spread,entropy,n = signal["disagreement"],signal["entropy"],signal["support"]
    if (not 0<=n<=12 or not 0<=spread<=1 or not 0<=entropy<=1
            or not isclose(signal["blend"],n/(n+3)*max(0,1-4*spread),abs_tol=1e-6)):
        raise ValueError("Invalid uncertainty signal")
    w = signal["blend"] if adaptive else 0.
    switch = w*signal["gru_switch"]+(1-w)*signal["calibrated_switch"]
    if not isclose(t["replies"]["known-switch"]+t["replies"]["new-switch"],switch,abs_tol=1e-6):
        raise ValueError("Different root switch forecast")
    names = sorted(menu,key=direct.get,reverse=True)[:3]
    gap = direct[top]-direct[names[1]]
    budget = "full"
    if adaptive:
        budget = ("deep" if gap<=.06 and entropy<.60 and spread<.06 else "broad" if
                  gap<=.25 or entropy>=.48 or spread>=.04 else "light")
        if len(names)==3 and direct[top]-direct[names[2]]>.25:
            names.pop()
    worlds = 2 if budget=="light" else 3
    if (budget!=v["budget"] or list(t["first"])!=names or list(t["backed"])!=names
            or list(v["downside"])!=names or sum(t["sampled"].values())!=worlds
            or worlds*len(names)+len(t["expansion"])!=t["nodes"] or t["nodes"]>15
            or budget not in ("full","deep") and t["expansion"]):
        raise ValueError("Changed branching budget")
    counts = Counter({a:worlds for a in names})
    seen,waves = set(),Counter()
    backup = t["first"].copy()
    for edge in t["expansion"]:
        i,a = edge["index"],edge["root"]
        if (i in seen or not 0<=i<worlds*len(names) or a!=names[i%len(names)]
                or edge["wave"] not in (0,1) or not 0<=edge["before"]<=1 or not 0<=edge["after"]<=1):
            raise ValueError("Invalid expansion")
        seen.add(i)
        counts[a] += 1
        waves[edge["wave"]] += 1
        backup[a] += .65*(edge["after"]-edge["before"])/worlds
    if counts!=t["visits"] or max(waves.values(),default=0)>3 or v["downside"][top]!=0:
        raise ValueError("Inconsistent visits or reference risk")
    scores,raw = direct.copy(),direct.copy()
    for a,q in t["backed"].items():
        if not isclose(q,backup[a],abs_tol=1e-12) or not 0<=q<=1:
            raise ValueError("Conflicting leaf backup")
        diff = q-t["backed"][top]
        penalty = (.10+.25*entropy)*v["downside"][a] if adaptive else 0.
        scores[a] += max(-.60,min(.60,4*(diff-penalty)))
        raw[a] += max(-.60,min(.60,4*diff))
    if (scores!=v["scores"] or max(scores,key=scores.get)!=v["chosen_action"]
            or max(raw,key=raw.get)!=v["unpenalized"]):
        raise ValueError("Changed winning action or risk calculation")


class Review:
    def __init__(self):
        self.counts = Counter()
        self.budgets = Counter()
        self.gates = Counter()
        self.times = defaultdict(list)
        self.changed = Counter()
        self.example = None

    def add(self,row,name,cell):
        d = row["policy_evaluation"]
        if d["route"]!=name:
            raise ValueError("Wrong review population")
        if name=="plan-tree":
            check_trace(row,name)
        else:
            check_extended(row)
        self.counts["decisions"] += 1
        trace = d["planning"]
        cost = row["policy_ns"]/1e6
        if trace["gate"]:
            self.gates[trace["gate"]] += 1
            self.times["gated"].append(cost)
            return
        self.times["searched"].append(cost)
        self.budgets[d.get("budget","tree")] += 1
        self.counts.update(searched=1,transitions=trace["nodes"],expanded=len(trace["expansion"]),
                           simulated_terminals=trace["terminals"],replacements=trace["replacements"])
        before,chosen = trace["tactical"],d["chosen_action"]
        if name=="plan-adaptive":
            self.counts["risk_changed"] += int(d["unpenalized"]!=chosen)
            self.counts["risk_positive"] += int(any(v>0 for v in d["downside"].values()))
            self.counts["with_history"] += int(d["signal"]["blend"]>0)
        if before!=chosen:
            self.counts["changes"] += 1
            self.changed[before.split(":")[0]+"-to-"+chosen.split(":")[0]] += 1
            if self.example is None:
                self.example = dict(cell=cell,match=row["match"],decision=row["decision_id"],
                    turn=row["observation"]["turn"],snapshot=row["snapshot_sha256"],choice=chosen,
                    direct=before,trace=trace,signal=d.get("signal"))

    def finish(self):
        if (self.counts["decisions"]!=sum(self.gates.values())+self.counts["searched"]
                or sum(self.budgets.values())!=self.counts["searched"]):
            raise ValueError("Incomplete trace counts")
        return dict(counts=self.counts,changes=self.changed,gates=self.gates,budgets=self.budgets,
                    ms={k:np.percentile(v,[50,95,99]).tolist() for k,v in self.times.items()},
                    first_change=self.example)


def accounting(current):
    old = stopped()
    ensure_closed(8000)
    if current["previous"]!=ORIGINAL or current["amendments"]!=amendments() or current["remaining_games"]:
        raise ValueError("Unexpected job lineage")
    jobs = [(OUT/"jobs"/(k+".txt"),j) for k,j in old["jobs"].items()]
    jobs.extend((HOME/(k+".txt"),j) for k,j in current["jobs"].items())
    for file,j in jobs:
        if j["state"]=="running" and file==HOME/"checks.txt":
            continue
        if (j["log_sha256"]!=sha256(file) or j["overrun"]
                or j["state"]!=("failed" if file.name=="final-collect.txt" else "ok")):
            raise ValueError("Job integrity, stop or deadline")
    used = sum(j.get("seconds",0.) for _,j in jobs)
    if (not isclose(current["remaining_seconds"]+used,CAP["seconds"])
            or not isclose(sum(e["elapsed"] for e in current["phases"].values()),used)
            or any(not isclose(e["elapsed"]+e["remaining_seconds"],SPEC["phases"][k]["seconds"])
                   for k,e in current["phases"].items())):
        raise ValueError("Invalid consumption accounting")
    for phase in ("development","final"):
        check = current["phases"][phase].copy()
        reconcile(DEST if phase=="final" else OUT/phase,check,prior=PREFIX if phase=="final" else None)
        if (check!=current["phases"][phase] or check["missing"] or check["unaudited_completed"]
                or check["requested"]!=check["reserved"] or check["never_started"]):
            raise ValueError("Decision count discrepancy")
    return used


def validate_cell(raw,source,config,report,identity,expected,index,runs,engines):
    meta = read(raw/"run.json")
    audit = report["audit"]
    summary = report["summary"]
    count = Counter()
    reasons = Counter()
    if (identity in runs or meta["code_sha256"]!=source or meta["config"]!=config
            or meta["environment"]["endpoint"]!="ws://127.0.0.1:8000/showdown/websocket"
            or meta["neural"]["updates"] is not False or any(expected["provenance"].get(k)!=v
            for k,v in meta["neural"].items()) or audit["labels"]!=audit["decisions"] or not audit["ok"]
            or audit["decisions"]!=audit["neural_decisions"]+report["reference_decisions"]
            or summary["decisions"]!=audit["decisions"] or summary["invalid_action_incidents"]
            or summary["unexpected_client_warning_records"] or summary["server_crash_reports"]):
        raise ValueError("Unverified decisions or execution conditions")
    if config["agent_b"]=="learned-score":
        for record,f in ((meta["predictor"],config["predictor"]),
                         (meta["policy_checkpoints"]["b"],config["checkpoint_b"])):
            if record["sha256"]!=expected["references"][f] or record["evaluation_updates"] is not False:
                raise ValueError("Unfrozen opponent")
    runs.add(identity)
    battles = read_jsonl(raw/"battles.jsonl")
    seats = set()
    quarantines = audit["competition"]["excluded_clause_turn_mismatch"]
    for i,b in enumerate(battles):
        g = index.pop(f"{identity}:{i}")
        engine = (b["engine_record"] or {}).get("sha256")
        y = "clause_mismatch" if i in quarantines else b["winner"] or b["status"]
        if (engine in engines or b.get("cleanup_failed") or b["match"]!=i or b["invalid_actions"]
                or engine!=g["engine"] or y!=g["result"] or g["turns"]!=b["turns"]
                or not engine and b["status"]!="truncated" or g["match"]!=i
                or b["policy_seeds"]!={side:policy_seed(config["seed"],i,side) for side in "ab"}
                or (b["team_indices"],b["challenger"])!=scheduled_match(i,4)
                or set(b["player_roles"].values())!={"p1","p2"}):
            raise ValueError("Invalid game identity or assignment")
        if engine:
            engines.add(engine)
        seats.add((i//4,b["team_indices"]["a"],b["player_roles"]["a"]))
        label = b["labels"]
        reasons.update(label["unknown_reasons"])
        count.update(unknown_labels=label["unknown_intended_choices"],affected=int(label["unknown_intended_choices"]>0),
                     paired=label["paired_opponent_targets"],verified=label["verified_intended_choices"])
    if len(seats)!=24 or len(battles)!=24 or sum(b["decisions"] for b in battles)!=audit["decisions"]:
        raise ValueError("Incorrect assignment support")
    count.update(requested=24,scored=audit["competition"]["verified_terminals"],decisions=audit["decisions"],
                 neural=audit["neural_decisions"],references=report["reference_decisions"],
                 known_warnings=summary["known_gen1_annotation_warnings"],invalid=summary["invalid_action_incidents"])
    return count,reasons


def examine(phase,ledger,prior,runs,engines,proof):
    final = phase=="final"
    path = DEST if final else OUT/phase
    hashes = read(path/"hashes.json")
    if inventory(path)!=hashes:
        raise ValueError("Artifact mismatch")
    freeze = read((PREFIX if final else path)/"freeze.json")
    calls = read_jsonl(path/"requests.jsonl")
    spec = SPEC["phases"][phase]
    cells = list(schedule(spec))
    plan = json.loads(json.dumps({k:asdict(c) for k,_,_,c in cells}))
    expected = inputs(dict(agents=list(dict.fromkeys(DIRECT+spec["agents"]))))[0]
    if (freeze["configs"]!=plan or freeze["spec"]!=spec or freeze["proof"]!=proof
            or freeze["budget"]!=SPEC or freeze["inputs"]!=expected or freeze["prior_games"]!=len(prior)):
        raise ValueError("Changed freeze")
    closure = read(path/"closure.json")
    if (not closure["cleanup"] or closure["status"]!="audited" or closure["requested"]!=spec["games"]
            or closure["disjoint_with"]!=len(prior)):
        raise ValueError("Closure mismatch")
    prefix = set()
    if final:
        old = read(PREFIX/"hashes.json")
        supplement = read(path/"freeze.json")
        previous = read_jsonl(PREFIX/"requests.jsonl")
        start,rest = split(cells,previous)
        prefix = {k for k,*_ in start}
        calls = previous+calls
        unchanged(freeze["source"],sources(phase))
        if (inventory(PREFIX)!=old or supplement["original_inventory"]!=CLOSURE
                or supplement["qualification"]!=QUALIFIED or supplement["inputs"]!=expected
                or supplement["source"]!=sources(phase) or supplement["amendments"]!=amendments()
                or supplement["untouched"]!=[k for k,*_ in rest] or supplement["prefix"]!=[k for k,*_ in start]
                or closure["prefix_requested"]!=120 or closure["additional"]!=3336):
            raise ValueError("Changed balance addendum")
    check_dispatch(plan,calls)
    games = read(path/"games.json")
    check_partition(games,prior)
    idx = {r["key"]:r for r in games}
    counts,reasons = Counter(),Counter()
    reviews = defaultdict(Review)
    folders,identities = {},{}
    for name,pack,cycle,cfg in cells:
        original = name in prefix
        parent = PREFIX if original else path
        raw = parent/name
        folders[name] = parent
        identity = identities[name+"/run.json"] = (old if original else hashes)[name+"/run.json"]
        for i in range(24):
            g = idx[f"{identity}:{i}"]
            if (g["agent"],g["opponent"],g["pack"],g["cycle"])!=(cfg.agent_a,cfg.agent_b,pack,cycle):
                raise ValueError("Mislabeled assignment")
        cell = read(path/(name+".json"))
        if original or not final:
            source = {k:v for k,v in freeze["source"].items()
                      if not k.startswith(("diagnostics/","docs/","requirements-"))}
        else:
            source = {k:v for k,v in supplement["source"].items()
                      if not k.startswith(("diagnostics/","docs/","requirements-"))}
        tally,why = validate_cell(raw,source,plan[name],cell,identity,expected,idx,runs,engines)
        counts.update(tally)
        reasons.update(why)
        if cfg.agent_a in ("plan-tree",*EXTENDED):
            reviewer = reviews[cfg.agent_a]
            before = reviewer.counts["decisions"]
            with (raw/"decisions.jsonl").open("rb") as f:
                for row in map(orjson.loads,f):
                    if row["player"]=="a":
                        reviewer.add(row,cfg.agent_a,name)
            if reviewer.counts["decisions"]-before!=tally["neural"]:
                raise ValueError("Missing trace")
    entry = ledger["phases"][phase]
    stats = metrics(games,spec,SPEC["bootstrap"]) if final else dict(
        agents={spec["agents"][0]:summarize(games)},excluded_terminals=entry["quarantined"])
    if (idx or stats!=read(path/"metrics.json") or sum(reasons.values())!=counts["unknown_labels"]
            or any(entry[k]!=counts[k] for k in ("requested","scored","unknown_labels"))
            or counts["verified"]+counts["unknown_labels"]!=counts["decisions"]):
        raise ValueError("Phase metrics mismatch")
    return dict(files=len(hashes),sha256=sha256(path/"hashes.json"),counts=counts,reasons=reasons,
                search={k:r.finish() for k,r in reviews.items()}),games,folders,identities


def audit(ledger):
    used = accounting(ledger)
    splits = membership()
    prior = prior_games()
    proof = qualify()
    runs,engines = older()
    runs.update(g["key"].split(":")[0] for g in prior)
    engines.update(g["engine"] for g in prior if g["engine"])
    evidence,groups = {},{}
    for phase in ("development","final"):
        stage,games,folders,manifest = examine(phase,ledger,prior,runs,engines,proof)
        print("Reconciled",phase,stage["counts"],flush=True)
        evidence[phase] = stage
        groups[phase] = games
        prior.extend(games)
    return dict(elapsed_before_report=used,membership=splits,phases=evidence,prior=len(prior)-CAP["games"],
                same_assignments=True,overlap=0,cleanup=True),groups,folders,manifest
