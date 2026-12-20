"""Only synthetic and retained evidence. No live tests."""
import asyncio
from dataclasses import asdict
import importlib.util
import json
import logging
from types import SimpleNamespace

import pytest

pytest.importorskip("torch")

from battlemind.comparison import BUDGET, check_partition, inputs, schedule, verify_cell
from battlemind.battle_patterns import analyze_match
from battlemind.comparison_stats import compare, summarize
from battlemind.competitive import audit_schedule
from battlemind.environment import ROOT
from battlemind.labels import read_jsonl
from battlemind.runner import scheduled_match
from battlemind.terminal_evidence import CLAUSE


def _budget():
    spec = importlib.util.spec_from_file_location("budget",ROOT/"diagnostics/competitive_budget.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_reservation_and_accounting(tmp_path):
    module = _budget()
    module.OUT = tmp_path/"campaign"
    module.initialize()
    with pytest.raises(FileExistsError):
        module.initialize()
    ledger = json.loads((module.OUT/"ledger.json").read_bytes())
    assert ledger["remaining_seconds"] == 21600
    assert ledger["phases"]["final"]["reserved"] == 960
    assert ledger["phases"]["3e"]["requested"] == 0
    with pytest.raises(ValueError, match="allocation"):
        module.supervise("3e","collect",2401,[])
    assert ledger == json.loads((module.OUT/"ledger.json").read_bytes())
    entry = ledger["phases"]["3e"]
    (tmp_path/"requests.jsonl").write_text('{"cell":"campaign","match":0}\n{"cell":"campaign","match":1}\n')
    (module.OUT/"battles.jsonl").write_text('{"match":0,"status":"truncated","winner":null}\n')
    module.reconcile(tmp_path, entry)
    assert (entry["requested"],entry["never_started"],entry["caps"],entry["missing"]) == (2,286,1,1)


def test_dispatch_failure_cannot_be_a_requested_crash_or_fill_another_cell(tmp_path):
    module = _budget()
    entry = {"reserved": 3}
    cell = tmp_path/"second"
    cell.mkdir()
    (cell/"battles.jsonl").write_text('{"match":0,"status":"crash","winner":null}\n'
                                   '{"match":1,"status":"not_started","winner":null}\n')
    module.reconcile(tmp_path, entry)
    assert entry["pre_dispatch_failures"] == 1 and entry["never_started"] == 3
    assert entry["crashes"] == entry["requested"] == entry["missing"] == 0
    requests = tmp_path/"requests.jsonl"
    requests.write_text('{"cell":"first","match":0}\n')
    module.reconcile(tmp_path, entry)
    assert entry["missing"] == entry["requested"] == entry["pre_dispatch_failures"] == 1
    assert entry["crashes"] == 0
    requests.write_text('{"cell":"second","match":0}\n')
    module.reconcile(tmp_path, entry)
    assert entry["crashes"] == 1 and entry["missing"] == entry["pre_dispatch_failures"] == 0
    requests.write_text(requests.read_text()*2)
    with pytest.raises(ValueError, match="Duplicate"):
        module.reconcile(tmp_path, entry)


def test_ledger_distinguishes_quarantine_and_unaudited_terminals_even_on_partial_run(tmp_path):
    module = _budget()
    entry = {"reserved": 4}
    (tmp_path/"requests.jsonl").write_text('{"cell":"first","match":0}\n{"cell":"first","match":1}\n'
                                           '{"cell":"second","match":0}\n')
    for name, count in (("first",2), ("second",1)):
        (tmp_path/name).mkdir()
        rows = [json.dumps(dict(match=i,status="completed",winner="draw")) for i in range(count)]
        (tmp_path/name/"battles.jsonl").write_text("\n".join(rows))

    def audit(name, excluded):
        competition = dict(verified_terminals=1, excluded_clause_turn_mismatch=excluded)
        (tmp_path/f"{name}.json").write_text(json.dumps(dict(audit=dict(competition=competition))))

    audit("first",[1])
    module.reconcile(tmp_path, entry)
    assert entry["completed"] == entry["draws"] == 3
    assert entry["scored"] == entry["scored_draws"] == entry["unaudited_completed"] == 1
    assert entry["quarantined"] == 1 and entry["excluded"] == 2
    audit("second",[])
    (tmp_path/"metrics.json").write_text('{"excluded_terminals":1}')
    module.reconcile(tmp_path, entry)
    assert entry["scored"] == entry["scored_draws"] == 2
    assert entry["quarantined"] == entry["excluded"] == 1
    (tmp_path/"metrics.json").write_text('{"excluded_terminals":0}')
    with pytest.raises(ValueError, match="terminal audit"):
        module.reconcile(tmp_path, entry)


def test_balanced_schedule():
    configs = list(schedule(BUDGET["phases"]["3e"]))
    assert len(configs) == 12
    for _,_,_,cfg in configs:
        assert cfg.concurrency == 1 and cfg.seed == 3026
        for i in range(0,cfg.battles,4):
            seats = {(scheduled_match(i+j,4)[0]["a"],scheduled_match(i+j,4)[1]) for j in range(4)}
            assert len(seats) == 4
    assert sum(v["games"] for v in BUDGET["phases"].values()) == 2784


def group(results):
    return [dict(result=r, opponent="x", pack="p", cycle=0, match=i, turns=2,
                 counts={"ordinary":100*i}, ns=[500000]) for i,r in enumerate(results)]


def test_paired_blocks_keep_draws_and_caps_separate():
    wins = group(["a","draw","truncated","a"]*6)
    losses = group(["b","b","a","b"]*6)
    summary = summarize(wins)
    assert summary["bounds"] == [.625,.875]
    assert summary["win_rate"] == 2/3
    assert summary["mean_completed_turns"] == 2
    report = compare(wins,losses,200,5)
    assert report["matched_blocks"] == 6
    assert report["interval_95"] == pytest.approx([2.5/3-.25]*2)
    assert report["missing_bounds"] == [.375,.625]
    assert not report["positive_gate"]
    with pytest.raises(ValueError):
        compare(wins[1:],losses,200,5)
    with pytest.raises(ValueError):
        compare(wins + wins,losses,200,5)


def test_overlap_and_independent_engine_hash():
    with pytest.raises(ValueError,match="engine"):
        check_partition([dict(key="w:0",engine="same")],[dict(key="x:0",engine="same")])
    check_partition([dict(key="w:0",engine=None)],[dict(key="x:0",engine=None)])


def clause_records(tmp_path):
    config = dict(teams=["l","r"], battles=1)
    battle = dict(status="completed", match=0, team_indices={"a":0,"b":1}, challenger="a",
                  decisions=1,player_roles={"a":"p1","b":"p2"},battle_tags=["room"],
                  terminal_results={"a":"draw","b":"draw"},
                  engine_record={"path":"end.json"}, winner="draw", invalid_actions=0,turns=1)
    end = dict(endType="normal",roomid="room",turns=2,format="gen1ou",winner="",p1="left",p2="right",
               log=["|turn|1",CLAUSE,"|","|tie"],
               inputLog=['>start {"formatid":"gen1ou"}','>player p1 {"name":"left"}',
                         '>player p2 {"name":"right"}',">p1 move recover"])
    events = [dict(match=0,kind="terminal",player=p,result="draw",turn=1) for p in "ab"]
    return (tmp_path, config, [battle], events, [{"match":0}]), end


def test_unsupported_terminal_is_never_a_draw(tmp_path):
    args, end = clause_records(tmp_path)
    (tmp_path/"end.json").write_text(json.dumps(end))
    with pytest.raises(ValueError,match="terminal_identity"):
        audit_schedule(*args)
    result = audit_schedule(*args, quarantine_clauses=True)
    assert result["verified_terminals"] == 0 and result["excluded_clause_turn_mismatch"] == [0]
    end["roomid"] = "elsewhere"
    (tmp_path/"end.json").write_text(json.dumps(end))
    with pytest.raises(ValueError):
        audit_schedule(*args, quarantine_clauses=True)


@pytest.mark.parametrize("defect", ["missing_client","winner","admin","same_turn","duplicate","wrong_order",
                                    "no_inputs","conflicting_client","unexpected_event","wrong_player",
                                    "alternate_clause","wrong_format"])
def test_quarantine_cannot_hide_unrelated_terminal_errors(tmp_path, defect):
    args, end = clause_records(tmp_path)
    events = args[3]
    if defect == "missing_client":
        events.pop()
    elif defect == "winner":
        end["winner"] = "left"
    elif defect == "admin":
        end["inputLog"].append(">forcetie")
    elif defect == "same_turn":
        end["turns"] = 1
    elif defect == "duplicate":
        end["log"].append(CLAUSE)
    elif defect == "wrong_order":
        end["log"] = ["|turn|1","|tie",CLAUSE]
    elif defect == "no_inputs":
        del end["inputLog"]
    elif defect == "conflicting_client":
        events[0]["result"] = "loss"
    elif defect == "wrong_player":
        end["p1"] = "other"
    elif defect == "wrong_format":
        end["inputLog"][0] = '>start {"formatid":"gen2ou"}'
    elif defect == "alternate_clause":
        end["log"].insert(1, "|-message|Conflicting Endless Battle Clause")
    else:
        events.append(dict(match=0, kind="cleanup_error"))
    (tmp_path/"end.json").write_text(json.dumps(end))
    with pytest.raises(ValueError):
        audit_schedule(*args, quarantine_clauses=True)


@pytest.mark.parametrize("kind", ["run_error","server_error","adapter_exception","cleanup_error","client_log"])
def test_cell_rejects_unscoped_or_capped_failure_even_when_summary_is_clean(tmp_path, kind):
    config = next(schedule(BUDGET["phases"]["3e"]))[-1]
    meta = dict(config=asdict(config), code_sha256={}, environment=dict(teams=[]))
    summary = dict(invalid_action_incidents=0, unexpected_client_warning_records=0,
                   server_crash_reports=0, completed=23, truncated=1)
    event = {"kind":kind}
    if kind != "run_error":
        event.update(match=23, player="a")
    for file, data in (("run.json",meta), ("summary.json",summary), ("events.jsonl",event)):
        (tmp_path/file).write_text(json.dumps(data))
    with pytest.raises(ValueError, match="Unexpected comparison event"):
        verify_cell(tmp_path,config,{},set(),"original",0)


def test_capped_cleanup_failure_preserves_cap_and_stops_dispatch(tmp_path, monkeypatch):
    from battlemind import runner

    class OfflinePlayer:
        def __init__(self, side, state, **kwargs):
            self.side, self.state = side, state
            self.logger = logging.Logger(side)
            self.trackers = {}
            self.username = side
            self.battles = {"test": SimpleNamespace(finished=False, battle_tag="test")}
            self.ps_client = SimpleNamespace(send_message=self.failed_cleanup,
                _listening_coroutine=SimpleNamespace(cancel=lambda: None), _active_tasks=[])

        async def battle_against(self, other, n_battles):
            self.state.fail("truncated", "synthetic cap")

        async def failed_cleanup(self, *args):
            raise TimeoutError("synthetic forfeit timeout")

    async def offline(_):
        pass

    async def no_engine(*args):
        return None, None, "synthetic cap"

    monkeypatch.setattr(runner, "LocalPlayer", OfflinePlayer)
    monkeypatch.setattr(runner, "inspect_server", lambda *args: {})
    monkeypatch.setattr(runner, "healthcheck", offline)
    monkeypatch.setattr(runner, "engine_record", no_engine)
    dispatched = []
    path = tmp_path/"record"
    asyncio.run(runner.run(runner.RunConfig(battles=2), path, on_request=dispatched.append))
    assert dispatched == [0]
    battles = read_jsonl(path/"battles.jsonl")
    assert [b["status"] for b in battles] == ["truncated", "not_started"]
    assert battles[0]["winner"] is None and battles[0]["cleanup_failed"]
    assert [e["kind"] for e in read_jsonl(path/"events.jsonl")] == ["cleanup_error"]*2


def test_prior_smoke_diagnostics():
    path = ROOT/"runs/phase3d1-live-1"
    if not path.exists():
        pytest.skip("Local smoke not bundled")
    _, vocab = inputs(BUDGET["phases"]["3e"])
    totals = []
    for name in BUDGET["phases"]["3e"]["agents"]:
        rows = read_jsonl(path/name/"decisions.jsonl")
        labels = read_jsonl(path/name/"privileged/labels.jsonl")
        def own(records,i):
            return [r for r in records if r["match"] == i and r["player"] == "a"]
        totals.append(sum(analyze_match(own(rows,i),own(labels,i),vocab)["counts"].get("changed_vs_base",0)
                          for i in range(4)))
    assert totals == [0,2,4]
