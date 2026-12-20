"""Independent reconciliation of the Phase 5 schedules, training partition and search evidence.

The per-cell replay already repeated every decision against its original input.
Here we check its file inventory, recompute the comparisons and verify tree arithmetic.
"""
from collections import Counter, defaultdict
from dataclasses import asdict
import json
from math import isclose, isfinite
from pathlib import Path

import numpy as np
import orjson

from battlemind.comparison import check_partition, ensure_closed, inputs, inventory, write
from battlemind.comparison_stats import metrics, summarize
from battlemind.environment import sha256
from battlemind.labels import read_jsonl
from battlemind.planning import SEARCH
from battlemind.planning.models import MODEL_DIR, REPLIES
from battlemind.planning.search import FORECAST_HASH
from battlemind.runner import policy_seed, scheduled_match
from .campaign_audit import check_dispatch, older
from .competitive_budget import reconcile
from .phase5_collect import (OUT, SPEC, DIRECT, authorized, chosen_spec, previous, qualify,
                             qualified_search, read, schedule, selection, sources)
from .phase5_data import split
from .phase5_report import check_schedule


def check_trace(d, name):
    """Verify the budget and back up a recorded trace without invoking the planner."""
    v = d["policy_evaluation"]
    t = v["planning"]
    chosen = d["chosen_action"]
    legal = [a["id"] for a in d["observation"]["legal_actions"]]
    base, scores, top = v["base"], v["scores"], t["tactical"]
    if (v["route"]!=name or v["chosen_action"]!=chosen or top not in legal or chosen not in legal
            or list(base)!=legal or list(v["probabilities"])!=legal
            or d["legal_mapping"][chosen]!=d["command"]):
        raise ValueError("Planning menu mismatch")
    if t["gate"]:
        if (top!=chosen or any(t[k] for k in ("first","backed","expansion","visits","nodes","replies",
                                              "sampled","terminals","replacements"))):
            raise ValueError("Changed gated decision")
        return None
    first, after, extra = t["first"],t["backed"],t["expansion"]
    arms = list(first)
    worlds = 3 if name=="plan-tree" else 5
    n = worlds*len(arms)
    q = t["replies"]
    if (not 2<=len(arms)<=3 or top!=arms[0] or set(arms)-set(legal) or list(scores)!=legal
            or list(after)!=arms or not all(0<=j<=1 for j in (*after.values(),*first.values()))
            or t["nodes"]!=n+len(extra) or t["nodes"]>15 or sum(t["sampled"].values())!=worlds
            or t["terminals"]>t["nodes"] or any(not isfinite(x) for x in scores.values())
            or name=="plan-flat" and q or name!="plan-flat" and
            (tuple(q)!=REPLIES or min(q.values())<0 or not isclose(sum(q.values()),1,abs_tol=1e-6))):
        raise ValueError("Invalid root or transition budget")
    seen, visits, waves = set(), Counter({a:worlds for a in arms}), Counter()
    backed = first.copy()
    for node in extra:
        i,root = node["index"],node["root"]
        if (name!="plan-tree" or not 0<=i<n or i in seen or arms[i%len(arms)]!=root
                or node["wave"] not in (0,1) or not 0<=node["before"]<=1 or not 0<=node["after"]<=1):
            raise ValueError("Invalid expansion")
        waves[node["wave"]] += 1
        visits[root] += 1
        seen.add(i)
        backed[root] += .65*(node["after"]-node["before"])/worlds
    if (visits!=t["visits"] or max(waves.values(),default=0)>3
            or any(not isclose(backed[k],after[k],abs_tol=1e-12) for k in arms)):
        raise ValueError("Conflicting backup")
    def bump(table,k):
        return max(-.6,min(.6,4*(table.get(k,table[top])-table[top])))
    direct = {k:scores[k]-bump(after,k) for k in legal}
    if (not isclose(direct[top],max(direct.values()),abs_tol=1e-12)
            or max(scores,key=scores.get)!=chosen):
        raise ValueError("Choice or direct leader mismatch")
    return direct, max(legal,key=lambda k:direct[k]+bump(first,k))


class SearchReview:
    def __init__(self):
        self.counts, self.gates, self.changes = Counter(), Counter(), Counter()
        self.costs, self.examples = [], []

    def inspect(self, row, name, cell):
        counts, trace = self.counts, row["policy_evaluation"]["planning"]
        counts["requests"] += 1
        result = check_trace(row,name)
        if result is None:
            self.gates[trace["gate"]] += 1
            return
        direct, first = result
        self.costs.append(row["policy_ns"]/1e6)
        for key in ("nodes","replacements","terminals"):
            counts[key] += trace[key]
        counts["expansions"] += len(trace["expansion"])
        counts["searched"] += 1
        start, winner = trace["tactical"],row["chosen_action"]
        counts["backup_changed_first_choice"] += int(first!=winner)
        if start!=winner:
            counts["changed"] += 1
            self.changes[start.split(":")[0]+"-to-"+winner.split(":")[0]] += 1
            if not self.examples:
                obs = row["observation"]
                def active(key):
                    mon, = (m for m in obs[key] if m["active"])
                    return [mon[k] for k in ("species","health","status")]
                self.examples.append(dict(cell=cell,match=row["match"],decision=row["decision_id"],
                    snapshot=row["snapshot_sha256"],turn=obs["turn"],own=active("own_team"),
                    opponent=active("opponent_revealed"),choice=winner,first_choice=first,
                    direct=direct,adjusted=row["policy_evaluation"]["scores"],trace=trace))

    def report(self):
        if self.counts["requests"]!=sum(self.gates.values())+len(self.costs) or not self.costs:
            raise ValueError("Missing search coverage")
        return dict(counts=self.counts,gates=self.gates,changes=self.changes,first_change=self.examples,
                    search_p50_p95_p99_ms=np.percentile(self.costs,[50,95,99]).tolist())


def check_training(groups, prior, ledger):
    freeze = read(MODEL_DIR/"freeze.json")
    assigns = read(MODEL_DIR/"partitions.json")
    expected = {}
    # The first 1,824 historical games precede the 960-game test. Only use these four phases.
    from battlemind.comparison import HOME
    from battlemind.comparison_stats import SCORE
    for phase in [*SPEC["learning"]["old_development"],"fit"]:
        folder = OUT/"fit" if phase=="fit" else HOME/("4b-balance" if phase=="4b" else phase)
        if (sha256(folder/"hashes.json")!=freeze["evidence"][phase]["inventory"]
                or sha256(folder/"games.json")!=read(folder/"hashes.json")["games.json"]):
            raise ValueError("Training membership index changed")
        rows = read(folder/"games.json")
        for g in rows:
            expected[g["key"]] = split(g["key"]) if g["result"] in SCORE else "excluded"
    forbidden = {g["key"] for phase,items in groups.items() if phase!="fit" for g in items}
    forbidden.update(g["key"] for g in prior[-960:])
    if (assigns!=expected or len(assigns)!=2016 or forbidden.intersection(expected)
            or freeze["settings"]!=SPEC["learning"] or freeze["plan"]!=ledger["plan"]
            or freeze["games"]!=Counter(assigns.values())
            or sha256(MODEL_DIR/"partitions.json")!=freeze["partitions"]):
        raise ValueError("Training partition disagreement")
    return dict(inventory=FORECAST_HASH,partitions=freeze["partitions"],games=freeze["games"],
                prohibited_matches=len(forbidden),overlap=0)


def check_ledger(ledger):
    total = 0.
    for key,job in ledger["jobs"].items():
        if job["state"]=="running":
            continue
        if job["overrun"] or job["log_sha256"]!=sha256(OUT/"jobs"/(key+".txt")):
            raise ValueError("Deadline or changed job evidence")
    for phase,entry in ledger["phases"].items():
        used = sum(j["seconds"] for j in ledger["jobs"].values() if j["phase"]==phase and j["state"]!="running")
        spec = SPEC["phases"][phase]
        if (not isclose(entry["elapsed"],used)
                or not isclose(used+entry["remaining_seconds"],spec["seconds"])
                or (entry["planned"],entry["reserved"],entry["requested"])!=(spec["games"],)*3):
            raise ValueError("Phase budget mismatch")
        total += used
    if (ledger["remaining_games"] or not isclose(total+ledger["remaining_seconds"],SPEC["limits"]["seconds"])
            or sum(g["requested"] for g in ledger["phases"].values())!=SPEC["limits"]["games"]):
        raise ValueError("Aggregate budget mismatch")


def phase_check(phase, ledger, proof, prior, runs, engines, qualified):
    path = OUT/phase
    spec = chosen_spec(phase)
    if ledger["jobs"][phase+"-collect"]["state"]!="ok" or inventory(path)!=read(path/"hashes.json"):
        raise ValueError("Collection or inventory mismatch")
    frozen, games = read(path/"freeze.json"),read(path/"games.json")
    digest = read(path/"hashes.json")
    cells = list(schedule(spec))
    plan = json.loads(json.dumps({k:asdict(c) for k,_,_,c in cells}))
    closure = read(path/"closure.json")
    common = inputs(dict(agents=DIRECT+spec["agents"]))[0]
    if (frozen["budget"]!=SPEC or frozen["spec"]!=spec or frozen["phase"]!=phase
            or frozen["proof"]!=proof or frozen["configs"]!=plan or frozen["inputs"]!=common
            or closure["status"]!="audited" or closure["cleanup"] is not True
            or frozen["prior_games"]!=len(prior) or closure["disjoint_with"]!=len(prior)
            or closure["requested"]!=len(games) or len(games)!=spec["games"]):
        raise ValueError("Disagreeing collection contract")
    if phase in ("selection","transfer","final"):
        if (frozen["qualification"]!=qualified or frozen["source"]!=sources()
                or phase!="selection" and frozen["selection"]!=sha256(OUT/"choice.json")):
            raise ValueError("Changed conditions after selection freeze")
    early = {"src/battlemind/runner.py","src/battlemind/competitive.py","diagnostics/phase5_collect.py"}
    current = sources()
    if any(k not in early and current.get(k)!=v for k,v in frozen["source"].items()):
        raise ValueError("Changed pre-search source")
    check_partition(games,prior)
    check_dispatch(plan,read_jsonl(path/"requests.jsonl"))
    check = ledger["phases"][phase].copy()
    reconcile(path,check)
    if check!=ledger["phases"][phase] or check["missing"] or check["unaudited_completed"]:
        raise ValueError("Inconsistent budget entry")
    source = {k:v for k,v in frozen["source"].items()
              if not k.startswith(("diagnostics/","docs/","requirements-"))}
    counts, reasons = Counter(), Counter()
    reviews = defaultdict(SearchReview)
    index = {r["key"]:r for r in games}
    for name,pack,cycle,config in cells:
        raw, cfg = path/name, plan[name]
        run = digest[name+"/run.json"]
        meta, cell = read(raw/"run.json"), read(path/(name+".json"))
        audit, summary = cell["audit"],cell["summary"]
        agent, foe = cfg["agent_a"], cfg["agent_b"]
        if (run in runs or meta["config"]!=cfg or meta["code_sha256"]!=source
                or meta["environment"]["versions"]!=proof["environment"]["versions"]
                or meta["environment"]["endpoint"]!="ws://127.0.0.1:8000/showdown/websocket"
                or meta["neural"]["updates"] is not False
                or any(common["provenance"].get(k)!=v for k,v in meta["neural"].items())
                or ("planning" in meta["neural"])!=(agent in SEARCH)):
            raise ValueError("Model, source, runtime or identity mismatch")
        runs.add(run)
        if foe=="learned-score":
            for record,file in [(meta["predictor"],cfg["predictor"]),
                                (meta["policy_checkpoints"]["b"],cfg["checkpoint_b"])]:
                if record["sha256"]!=common["references"][file] or record["evaluation_updates"] is not False:
                    raise ValueError("Unfrozen panel policy")
        rows = read_jsonl(raw/"battles.jsonl")
        if (len(rows)!=24 or not audit["ok"] or audit["decisions"]!=audit["labels"]
                or audit["neural_decisions"]+cell["reference_decisions"]!=audit["decisions"]
                or sum(b["decisions"] for b in rows)!=audit["decisions"]
                or summary!=read(raw/"summary.json") or summary["unexpected_client_warning_records"]
                or summary["invalid_action_incidents"] or summary["server_crash_reports"]):
            raise ValueError("Cell, warning or decision mismatch")
        counts.update(requested=len(rows),scored=audit["competition"]["verified_terminals"],
                      decisions=audit["decisions"],neural=audit["neural_decisions"],
                      references=cell["reference_decisions"],warnings=summary["client_warning_records"])
        skip = audit["competition"]["excluded_clause_turn_mismatch"]
        seats = set()
        for i,b in enumerate(rows):
            game = index.pop(f"{run}:{i}")
            engine = (b["engine_record"] or {}).get("sha256")
            outcome = "clause_mismatch" if i in skip else b["winner"] or b["status"]
            if (engine in engines or engine!=game["engine"] or b["match"]!=i or b.get("cleanup_failed")
                    or b["invalid_actions"] or b["policy_seeds"]!={s:policy_seed(cfg["seed"],i,s) for s in "ab"}
                    or (b["team_indices"],b["challenger"])!=scheduled_match(i,4)
                    or (game["agent"],game["opponent"],game["pack"],game["cycle"],game["match"],
                        game["result"],game["turns"]) != (agent,foe,pack,cycle,i,outcome,b["turns"])
                    or set(b["player_roles"].values())!={"p1","p2"}):
                raise ValueError("Changed game evidence or duplicate record")
            if engine:
                engines.add(engine)
            elif b["status"]!="truncated":
                raise ValueError("Missing terminal record")
            seats.add((i//4,b["team_indices"]["a"],b["player_roles"]["a"]))
            label = b["labels"]
            reasons.update(label["unknown_reasons"])
            counts.update(unknown_labels=label["unknown_intended_choices"],
                          affected_games=int(label["unknown_intended_choices"]>0))
        if len(seats)!=24:
            raise ValueError("Unbalanced seats")
        if agent in SEARCH:
            review = reviews[agent]
            before = review.counts["requests"]
            with (raw/"decisions.jsonl").open("rb") as stream:
                for line in stream:
                    item = orjson.loads(line)
                    if item["player"]=="a":
                        review.inspect(item,agent,name)
            if review.counts["requests"]-before!=audit["neural_decisions"]:
                raise ValueError("Missing planning trace")
    recomputed = metrics(games,spec,SPEC["bootstrap"]) if "primary" in spec else dict(
        agents={spec["agents"][0]:summarize(games)},excluded_terminals=check["quarantined"])
    if (index or recomputed!=read(path/"metrics.json") or sum(reasons.values())!=counts["unknown_labels"]
            or any(check[k]!=counts[k] for k in ("scored","requested","unknown_labels"))):
        raise ValueError("Unreconciled phase")
    return games,dict(inventory=sha256(path/"hashes.json"), files=len(digest), counts=counts, unknown=reasons,
                      metrics=digest["metrics.json"],freeze=digest["freeze.json"],cells=len(plan),
                      search={k:v.report() for k,v in reviews.items()})


def audit():
    ledger = authorized("checks-verify")
    ensure_closed(8000)
    check_ledger(ledger)
    if read(OUT/"choice.json")!=selection():
        raise ValueError("Changed policy selection")
    proof = qualify()
    lock = qualified_search(ledger,sources(),SEARCH)
    prior, (runs, engines) = previous(), older()
    runs.update(g["key"].split(":")[0] for g in prior)
    engines.update(g["engine"] for g in prior if g["engine"])
    historical = len(engines)
    groups, stages = {}, {}
    pool = list(prior)
    for phase,spec in SPEC["phases"].items():
        if not spec["games"]:
            continue
        games,stats = phase_check(phase,ledger,proof,pool,runs,engines,lock)
        groups[phase], stages[phase] = games,stats
        pool.extend(games)
        print(phase,stats["counts"],stats["inventory"],flush=True)
    selected = check_schedule(groups,SPEC)
    if selected!=selection()["selected"]:
        raise ValueError("Incorrect final allocation")
    training = check_training(groups,prior,ledger)
    ensure_closed(8000)
    write(OUT/"checks-verify.json",dict(version=1,source=sha256(Path(__file__)),phases=stages,
        selection=sha256(OUT/"choice.json"),qualification=lock,prior_engine_records=historical,
        distinct_engine_records_added=len(engines)-historical,training=training,clean_port=True,
        scope="All campaign inventories and completed jobs through collection. Replay performed in each cell."))


if __name__=="__main__":
    audit()
