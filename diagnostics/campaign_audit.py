"""Read-only cross-phase checks and descriptive fixed-panel sensitivity."""
import argparse
from collections import Counter, defaultdict
from dataclasses import asdict
import json
from math import isclose
from pathlib import Path
from statistics import mean

from battlemind.comparison import BUDGET, HOME, PLAN, ensure_closed, inputs, schedule, sources, write
from battlemind.comparison_stats import SCORE
from battlemind.environment import ROOT, sha256
from battlemind.labels import read_jsonl
from battlemind.runner import policy_seed, scheduled_match

if __package__:
    from diagnostics.value_transfer import evidence, phase_records, read
else:
    from value_transfer import evidence, phase_records, read

INDEXES = {
    "action-phase3a-1/inputs.json": ("b24512a37a3799cb062250d2174f6f75730feacf5477afbd21609d5c84010498",144),
    "value-phase2-1/inputs.json": ("92df4a9b07feed9388147aeec3e500ed32b5e0fe93d287bbe3959ef631769be5",432),
    "phase3d1-live-1/hashes.json": ("066ebe33ce5983842312477fece65c1e0606e91660cba1fc8310b9a29238f48f",12),
}
PHASES = ("3e","4a","4b","4c","final")


def older() -> tuple[set,set]:
    runs,engines = set(),set()
    for name,(expected,count) in INDEXES.items():
        file = ROOT/"runs"/name
        if sha256(file) != expected:
            raise ValueError("Earlier index changed")
        records = read(file)
        runs.update(v for k,v in records.items() if k.endswith("run.json"))
        raw = {v for k,v in records.items() if k.endswith(".log.json")}
        if len(raw)!=count:
            raise ValueError("Incomplete earlier index")
        engines.update(raw)
    return runs,engines


def sensitivity(games: list[dict], pair: list[str]) -> dict:
    """Delete one team pair within a pack across both opponents and all cycles."""
    cells = defaultdict(list)
    for g in games:
        if g["agent"] in pair:
            key = (g["pack"],g["match"]//4)
            cells[key].append(g)
    estimates = {}
    for removed in sorted(cells):
        strata = defaultdict(list)
        for key,rows in cells.items():
            if key != removed:
                for g in rows:
                    if g["result"] in SCORE:
                        strata[(g["opponent"],g["pack"],g["agent"])].append(SCORE[g["result"]])
        groups = sorted({(op,pack) for op,pack,_ in strata})
        if len(groups) != 4 or any(not strata[(op,pack,arm)] for op,pack in groups for arm in pair):
            raise ValueError("Unsupported sensitivity stratum")
        estimates[f"{removed[0]}/{removed[1]}"] = mean(
            mean(strata[op,pack,pair[0]])-mean(strata[op,pack,pair[1]]) for op,pack in groups)
    return estimates


def check_dispatch(configs: dict, calls: list[dict]) -> None:
    expected = [(name,i) for name,c in configs.items() for i in range(c["battles"])]
    if [(r["cell"],r["match"]) for r in calls] != expected or len(set(expected)) != len(calls):
        raise ValueError("Duplicate, missing or out-of-order dispatch")


def check_phase(phase: str, entry: dict, runs: set, engines: set, prior: int) -> dict:
    frozen,games,digests = phase_records(phase)
    path = evidence(phase)
    spec = BUDGET["phases"][phase]
    plan = {k:asdict(c) for k,_,_,c in schedule(spec)}
    if frozen["configs"] != json.loads(json.dumps(plan)) or frozen["prior_games"] != prior:
        raise ValueError("Incomplete plan or changed game partition")
    calls = read_jsonl(path/"requests.jsonl")
    before = {}
    if phase=="4b":
        old = HOME/"4b"
        calls = read_jsonl(old/"requests.jsonl")+calls
        before = read(old/"freeze.json")
    check_dispatch(frozen["configs"],calls)
    counts = Counter(requested=len(calls))
    remaining = {g["key"]:g for g in games}
    for name,cfg in frozen["configs"].items():
        base = path/name
        version = frozen
        if phase=="4b" and not base.exists():
            base,version = HOME/"4b"/name,before
        run = digests[name+"/run.json"]
        meta = read(base/"run.json")
        source = {k:v for k,v in version["source"].items() if not k.startswith(("docs/","diagnostics/"))}
        if (run in runs or meta["code_sha256"] != source or meta["config"] != cfg
                or meta["environment"]["versions"] != version["environment"]["versions"]
                or meta["neural"]["updates"] is not False):
            raise ValueError(f"Conflicting run identity or configuration in {phase}/{name}")
        runs.add(run)
        rows = read_jsonl(base/"battles.jsonl")
        cell = read(path/f"{name}.json")
        audit = cell["audit"]
        skip = audit["competition"].get("excluded_clause_turn_mismatch",[])
        counts.update(neural=audit["neural_decisions"], scored=audit["competition"]["verified_terminals"],
                      decisions=audit["decisions"], quarantined=len(skip),
                      unknown_labels=cell["summary"]["labels"]["unknown_intended_choices"],
                      warnings=cell["summary"]["client_warning_records"])
        if (len(rows)!=24 or len(skip)!=len(set(skip)) or not audit["ok"]
                or cell["summary"] != read(base/"summary.json")
                or sum(r["decisions"] for r in rows)!=audit["labels"] or audit["decisions"]!=audit["labels"]):
            raise ValueError("Contradictory cell evidence")
        seats = set()
        for i,b in enumerate(rows):
            row = remaining.pop(f"{run}:{i}")
            key = b["engine_record"]["sha256"]
            expected = "clause_mismatch" if i in skip else b["winner"] or b["status"]
            if (key in engines or key!=row["engine"] or b["match"]!=i or b["invalid_actions"]
                    or b.get("cleanup_failed") or row["result"]!=expected or row["match"]!=i
                    or b["policy_seeds"]!={s:policy_seed(cfg["seed"],i,s) for s in "ab"}
                    or (b["team_indices"],b["challenger"])!=scheduled_match(i,4)
                    or set(b["player_roles"].values())!={"p1","p2"}
                    or name!=f'{row["cycle"]}-{row["pack"]}-{row["opponent"]}-{row["agent"]}'):
                raise ValueError("Changed battle, duplicate identity or schedule")
            seats.add((i//4,b["team_indices"]["a"],b["player_roles"]["a"]))
            engines.add(key)
            counts["completed"] += b["status"]=="completed"
            counts["caps"] += b["status"]=="truncated"
            counts["draws"] += b["winner"]=="draw"
        if len(seats)!=24:
            raise ValueError("Incomplete team/seat block")
    if (remaining or len(games)!=len(calls) or counts["scored"]+counts["caps"]+counts["quarantined"]!=len(calls)
            or any(counts[k]!=entry[k] for k in ("requested","completed","draws","caps","unknown_labels"))
            or entry["excluded"]!=len(calls)-counts["scored"]):
        raise ValueError("Ledger mismatch")
    estimates = sensitivity(games,spec["primary"])
    return dict(counts=dict(counts),cells=len(plan), inventory=sha256(path/"hashes.json"),
                freeze=sha256(path/"freeze.json"), metrics=digests["metrics.json"],
                drop_one_pair=estimates, range=[min(estimates.values()),max(estimates.values())])


def assess(final: bool, output: Path) -> None:
    if output.exists() or output.resolve().parent != HOME.resolve():
        raise ValueError("New campaign root output required")
    ensure_closed(8000)
    ledger = read(HOME/"ledger.json")
    if ledger["plan"]!=sha256(PLAN) or sha256(HOME/PLAN.name)!=sha256(PLAN):
        raise ValueError("Changed global plan")
    runs, engines = older()
    prior = len(engines)
    phases, count = {}, 0
    for phase in PHASES if final else PHASES[:-1]:
        report = check_phase(phase,ledger["phases"][phase],runs,engines,count)
        phases[phase] = report
        count += report["counts"]["requested"]
        print(phase,report["counts"],report["range"],flush=True)
    if count != sum(v["requested"] for v in ledger["phases"].values()) or len(engines)!=prior+count:
        raise ValueError("Unscheduled game or overlapping evidence")
    if ledger["remaining_games"]+count!=BUDGET["limits"]["games"]:
        raise ValueError("Allocation mismatch")
    development = read(HOME/"4c"/"freeze.json")
    checked,_ = inputs(BUDGET["phases"]["final"])
    final_sources = sources("final")
    for key,digest in development["source"].items():
        if key != "docs/COMPETITIVE-4C-PLAN.md" and final_sources.get(key) != digest:
            raise ValueError(f"Final source changed since 4C: {key}")
    if checked != development["inputs"]:
        raise ValueError("Changed integrated policy provenance")
    final_counts = ledger["phases"]["final"]
    if final:
        frozen = read(HOME/"final"/"freeze.json")
        if (frozen["source"] != final_sources or frozen["inputs"] != checked
                or frozen["environment"] != development["environment"]):
            raise ValueError("Changed final freeze")
    elif (final_counts["reserved"] != 960 or final_counts["requested"] != 0
          or (HOME/"final").exists() or "final-collect" in ledger["jobs"]):
        raise ValueError("Final allocation is not intact")
    for name,j in ledger["jobs"].items():
        if j["state"] == "running":
            continue
        if j["overrun"] or j["log_sha256"]!=sha256(HOME/"jobs"/(name+".txt")):
            raise ValueError("Deadline or job log mismatch")
    for name,p in ledger["phases"].items():
        seconds=sum(j["seconds"] for j in ledger["jobs"].values() if j["phase"]==name and j["state"]!="running")
        if not isclose(p["elapsed"],seconds) or not isclose(p["remaining_seconds"]+seconds,BUDGET["phases"][name]["seconds"]):
            raise ValueError("Phase time discrepancy")
    write(output,dict(version="campaign-reconciliation-1", prior_unique_engine_records=prior,
                      script=sha256(Path(__file__)), historical_indexes=INDEXES, requested=count,
                      final_sources=final_sources, final_inputs=checked,
                      scope="All closed phase inventories. Timings exclude this running job and later jobs.",
                      phases=phases, clean_port=True))
    print("Verified",count,"distinct requests.",sha256(output))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--final",action="store_true")
    parser.add_argument("--output",type=Path,required=True)
    options = parser.parse_args()
    assess(options.final,options.output)
