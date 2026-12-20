"""Phase 6 reporting addendum. Complete only the previously unrequested cells, once."""
import asyncio
from dataclasses import asdict
import json
import os
import subprocess
import sys
import time

import psutil

from battlemind.comparison import check_partition,ensure_closed,inputs,inventory,verify_cell,write
from battlemind.comparison_stats import metrics
from battlemind.environment import ROOT,sha256,source_manifest
from battlemind.labels import read_jsonl
from battlemind.planning.bridge import local_worker
from battlemind.runner import run
from .campaign_audit import check_dispatch,older
from .competitive_budget import reconcile,size,stop
from .phase6_budget import CAP,OUT,SPEC,checked,read,storage
from .phase6_collect import prior_games,qualify,schedule,sources,verify_other
from .phase6_verify import membership

SPLIT = 5
PREFIX = OUT/"final"
HOME = OUT/"balance"
DEST = HOME/"untouched"
FINAL = SPEC["phases"]["final"]
ORIGINAL = "907b6679bd8fc79ba44e4e7fe73b1d7805b1ea2a96b955dbd19ef7c57e57124e"
CLOSURE = "a5ff16ad9153ca1d2a6c9fda0adc980667fe2acd52269e3112646f59c6b2c8fb"
QUALIFIED = "b93948e6bd559e2b65573bc04abd4adbb60c33c42e7c89c7023de13844ad0fd7"
AUDIT = "src/battlemind/decision_audit.py"
OLD = "8cb104bcd77b8986a02a9ebe084744331dcac8d1135b1cf83059da76fdb32190"
NEW = "e1a082c8d854b70b4d5eb5cf9308f4753e2505c30c2f9846c66c7a0d264453c8"


def amendments():
    return {f:sha256(ROOT/f) for f in ("diagnostics/phase6_balance.py","docs/PHASE-6-REPORT-REPAIR.md",
                                        "tests/test_phase6_audit.py",AUDIT)}


def unchanged(frozen,current):
    if frozen.get(AUDIT)!=OLD or current!={**frozen,AUDIT:NEW}:
        raise ValueError("Changes beyond the specific offline report")


def stopped():
    data = checked()
    entry = data["phases"]["final"]
    if (sha256(OUT/"ledger.json")!=ORIGINAL or sha256(PREFIX/"hashes.json")!=CLOSURE
            or sha256(OUT/"checks/qualified.json")!=QUALIFIED or data["jobs"]["final-collect"]["state"]!="failed"
            or read(PREFIX/"failure.json")!=dict(error="KeyError('tactics')",requested=120,audited=96)
            or sha256(OUT/"jobs/final-collect.txt")!=data["jobs"]["final-collect"]["log_sha256"]
            or (entry["requested"],entry["completed"],entry["scored"],entry["never_started"])!=(120,120,96,3336)
            or data["remaining_games"]!=3336 or (OUT/"supervisor.lock").exists()):
        raise ValueError("Unexpected stopped ledger")
    return data


def split(cells,requests):
    expected = {k:asdict(c) for k,_,_,c in cells[:SPLIT]}
    check_dispatch(expected,requests)
    if (len(cells)!=144 or len(requests)!=120 or len(set(k for k,*_ in cells))!=144
            or any(r["cell"] in {k for k,*_ in cells[SPLIT:]} for r in requests)):
        raise ValueError("Wrong schedule boundary")
    return cells[:SPLIT],cells[SPLIT:]


def validate():
    data = stopped()
    ensure_closed(8000)
    if inventory(PREFIX)!=read(PREFIX/"hashes.json"):
        raise ValueError("Changed first five cells")
    frozen = read(PREFIX/"freeze.json")
    proof = read(OUT/"checks/qualified.json")
    unchanged(frozen["source"],sources("final"))
    models,vocab = inputs(FINAL)
    if (frozen["inputs"]!=models or proof["models"]!=models or frozen["source"]!=proof["sources"]
            or frozen["proof"]!=proof["proof"] or proof["proof"]!=qualify() or not proof["ok"]
            or frozen["spec"]!=FINAL or frozen["budget"]!=SPEC or membership()!=proof["membership"]):
        raise ValueError("Qualification, runtime or model mismatch")
    cells = list(schedule(FINAL))
    if json.loads(json.dumps({k:asdict(c) for k,_,_,c in cells}))!=frozen["configs"]:
        raise ValueError("Changed final schedule")
    calls = read_jsonl(PREFIX/"requests.jsonl")
    prefix,tail = split(cells,calls)
    if {p.name for p in PREFIX.iterdir() if p.is_dir()}!={k for k,*_ in prefix}:
        raise ValueError("Unexpected original output directories")
    check = data["phases"]["final"].copy()
    reconcile(PREFIX,check)
    if check!=data["phases"]["final"]:
        raise ValueError("Changed request accounting")
    return prefix,tail,calls,frozen,vocab


def replay_and_check(root,cell,source,vocab):
    name,pack,cycle,config = cell
    path = root/name
    rows,report = verify_cell(path,config,source,vocab,pack,cycle)
    report["reference_decisions"] = verify_other(path,config)
    if (config.agent_b=="learned-score" and report["reference_decisions"]!=report["audit"]["prediction_decisions"]
            or len(rows)!=24 or report["audit"]["neural_decisions"]+report["reference_decisions"]!=report["audit"]["labels"]):
        raise ValueError("Incomplete decision replay")
    return rows,report


def probe_report(models):
    from battlemind.competitive import Agent,load_models
    from battlemind.decision_audit import review
    from battlemind.schema import snapshot_from_dict
    from .phase6_verify import sample
    nets,_ = load_models(models)
    examples = []
    for row in sample():
        obs = snapshot_from_dict(row["observation"])
        d = Agent("plan-adaptive",nets).act(obs)
        examples.append(dict(row,policy_evaluation=asdict(d),chosen_action=d.chosen_action))
        if len(examples)==32:
            break
    report = review(examples)
    if not report["counts"]["supported"] or not any(r["policy_evaluation"]["planning"]["nodes"] for r in examples):
        raise ValueError("Adaptive report not exercised")
    return report["counts"]


def required(job):
    ledger = read(HOME/"ledger.json")
    if (os.getenv("BM_BALANCE_JOB")!=job or ledger["jobs"][job]["state"]!="running"
            or ledger["amendments"]!=amendments() or ledger["previous"]!=ORIGINAL):
        raise ValueError("Unauthorized worker")
    return ledger


async def collect():
    required("final")
    start = time.monotonic()
    latest = float(os.environ["BM_PLAN_DEADLINE"])-CAP["report"]
    DEST.mkdir()
    prefix,tail,calls,freeze,vocab = validate()
    old = {**source_manifest(),AUDIT:OLD}
    actual = source_manifest()
    prior = prior_games()+read(OUT/"development/games.json")
    runs,engines = older()
    requested,games = 0,[]
    try:
        with local_worker():
            # The original files remain read-only. All five reports go to fresh paths.
            for index,cell in enumerate(prefix):
                name = cell[0]
                rows,review = replay_and_check(PREFIX,cell,old,vocab)
                if index<SPLIT-1 and review!=read(PREFIX/(name+".json")):
                    raise ValueError("Non-reproducible historical review")
                write(DEST/(name+".json"),review)
                games.extend(rows)
            check_partition(games,prior)
            if any(g["key"].split(":")[0] in runs or g["engine"] in engines for g in games):
                raise ValueError("Overlapping prefix")
            audited = probe_report(FINAL["agents"])
            print("Verified first 120 slots and adaptive postgame reporting",audited["supported"])
            if inventory(PREFIX)!=read(PREFIX/"hashes.json") or sources("final")!={**freeze["source"],AUDIT:NEW}:
                raise ValueError("Altered prefix or source")
            write(DEST/"freeze.json",dict(original_ledger=ORIGINAL,original_inventory=CLOSURE,
                  qualification=QUALIFIED,source=sources("final"),amendments=amendments(),
                  inputs=freeze["inputs"],prefix=[k for k,*_ in prefix],untouched=[k for k,*_ in tail],
                  adaptive_report=audited))
            with (DEST/"requests.jsonl").open("x",encoding="utf8") as f:
                for cell in tail:
                    name,_,_,config = cell
                    offset = requested
                    if time.monotonic()+150>latest or len(games)!=120+offset:
                        raise TimeoutError("Cell allocation")
                    def request(index):
                        nonlocal requested
                        if (requested>=3336 or requested!=offset+index
                                or time.monotonic()+config.timeout+15>latest):
                            raise RuntimeError("Request or deadline allocation")
                        f.write(json.dumps(dict(cell=name,match=index,elapsed=time.monotonic()-start))+"\n")
                        f.flush()
                        requested += 1
                    try:
                        await run(config,DEST/name,start_server=True,on_request=request)
                    finally:
                        ensure_closed(8000)
                    rows,review = replay_and_check(DEST,cell,actual,vocab)
                    if requested!=offset+24 or any(g["key"].split(":")[0] in runs or
                            g["engine"] in engines for g in rows):
                        raise ValueError("Missing or overlapping game")
                    games.extend(rows)
                    check_partition(games,prior)
                    write(DEST/(name+".json"),review)
                    print("Audited",name,len(games))
        check_dispatch(freeze["configs"],calls+read_jsonl(DEST/"requests.jsonl"))
        ensure_closed(8000)
        unchanged(freeze["source"],sources("final"))
        if inputs(FINAL)[0]!=freeze["inputs"] or inventory(PREFIX)!=read(PREFIX/"hashes.json"):
            raise ValueError("Changed models or prefix")
        write(DEST/"games.json",games)
        write(DEST/"metrics.json",metrics(games,FINAL,SPEC["bootstrap"]))
        write(DEST/"closure.json",dict(status="audited",prefix_requested=120,additional=requested,
              requested=len(games),cleanup=True,disjoint_with=len(prior),elapsed_before_hashes=time.monotonic()-start))
    except BaseException as exc:
        write(DEST/"failure.json",dict(error=repr(exc),requested=requested,audited=len(games)))
        raise
    finally:
        write(DEST/"hashes.json",inventory(DEST))
        if inventory(DEST)!=read(DEST/"hashes.json"):
            raise ValueError("Changed artifacts")


def save(data):
    write(HOME/"next.json",data)
    (HOME/"next.json").replace(HOME/"ledger.json")


def supervise(phase):
    start = time.monotonic()
    original = stopped()
    if phase=="final":
        HOME.mkdir(exist_ok=False)
        data = dict(previous=ORIGINAL,amendments=amendments(),phases=original["phases"],jobs={},
                    remaining_games=3336,remaining_seconds=original["remaining_seconds"])
        save(data)
        limit = 13600
        cmd = ["-m","diagnostics.phase6_balance","worker"]
    else:
        data = read(HOME/"ledger.json")
        if (data["amendments"]!=amendments() or data["jobs"]["final"]["state"]!="ok"
                or "checks" in data["jobs"] or data["remaining_games"]):
            raise ValueError("Missing or consumed audits")
        limit = 3600
        cmd = ["-m","diagnostics.phase6_report"]
    if limit>min(data["remaining_seconds"],data["phases"][phase]["remaining_seconds"]):
        raise ValueError("Reservation exhausted")
    log = HOME/(phase+".txt")
    with log.open("x",encoding="utf8") as stream:
        deadline = start+limit-CAP["shutdown"]
        job = data["jobs"][phase] = dict(command=cmd,state="running",limit=limit)
        save(data)
        proc,cpu,peak = None,{},0
        try:
            storage()
            env = dict(os.environ,BM_PLAN_DEADLINE=str(deadline),BM_BALANCE_JOB=phase)
            proc = subprocess.Popen([sys.executable,"-B","-u",*cmd],cwd=ROOT,env=env,
                                    stdout=stream,stderr=subprocess.STDOUT)
            parent = psutil.Process(proc.pid)
            last = start
            while proc.poll() is None:
                now = time.monotonic()
                if now>=deadline:
                    raise TimeoutError("Cleanup margin")
                if now-last>30:
                    storage()
                    last = now
                try:
                    rss = 0
                    for child in [parent]+parent.children(recursive=True):
                        cpu[child.pid,child.create_time()] = sum(child.cpu_times()[:2])
                        rss += child.memory_info().rss
                    peak = max(peak,rss)
                except psutil.NoSuchProcess:
                    pass
                try:
                    proc.wait(timeout=.5)
                except subprocess.TimeoutExpired:
                    pass
            if proc.returncode:
                raise RuntimeError(f"See {log}")
            job["state"] = "ok"
        except BaseException as e:
            job.update(state="failed",error=repr(e))
            raise
        finally:
            try:
                if proc is not None and proc.poll() is None:
                    stop(proc)
                if phase=="final":
                    entry = data["phases"]["final"]
                    reconcile(DEST,entry,prior=PREFIX)
                    if job["state"]=="ok" and (entry["requested"]!=3456 or entry["missing"]
                            or entry["unaudited_completed"] or entry["scored"]+entry["caps"]+
                            entry["quarantined"]!=3456):
                        raise ValueError("Missing final evidence")
            except Exception as exc:
                job.update(state="failed",accounting_error=repr(exc))
                raise
            finally:
                used = size(OUT)
                elapsed = time.monotonic()-start
                job.update(seconds=elapsed,sampled_cpu_seconds=sum(cpu.values()),peak_tree_rss=peak,
                           overrun=max(0.,elapsed-limit),log_sha256=sha256(log))
                if elapsed>limit:
                    job["state"]="failed"
                data["phases"][phase]["elapsed"] += elapsed
                data["phases"][phase]["remaining_seconds"] -= elapsed
                data["remaining_games"] = 3456-data["phases"]["final"]["requested"]
                data["remaining_seconds"] -= elapsed
                data["generated_bytes"] = used
                save(data)
                print(job,data["phases"][phase])
    if job["state"]!="ok":
        raise RuntimeError("Incomplete job")


if __name__=="__main__":
    mode, = sys.argv[1:]
    if mode=="worker":
        asyncio.run(collect())
    elif mode in ("final","checks"):
        supervise(mode)
    else:
        raise ValueError("Unknown mode")
