"""Only synthetic and retained evidence. No live tests."""
import importlib.util
import json

import pytest

pytest.importorskip("torch")

from battlemind.comparison import BUDGET, check_partition, inputs, schedule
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
    (tmp_path/"requests.jsonl").write_text("{}\n{}\n")
    (module.OUT/"battles.jsonl").write_text('{"status":"truncated","winner":null}\n')
    module.reconcile(tmp_path, entry)
    assert (entry["requested"],entry["never_started"],entry["caps"],entry["missing"]) == (2,286,1,1)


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


def test_unsupported_terminal_is_never_a_draw(tmp_path):
    config = dict(teams=["l","r"], battles=1)
    battle = dict(status="completed", match=0, team_indices={"a":0,"b":1}, challenger="a",
                  decisions=1,player_roles={"a":"p1","b":"p2"},battle_tags=["room"],
                  engine_record={"path":"end.json"}, winner="draw", invalid_actions=0,turns=1)
    end = dict(endType="normal",roomid="room",turns=2,log=[CLAUSE,"|tie"])
    args = tmp_path, config, [battle], [], [{"match":0}]
    (tmp_path/"end.json").write_text(json.dumps(end))
    with pytest.raises(ValueError,match="terminal_identity"):
        audit_schedule(*args)
    result = audit_schedule(*args, quarantine_clauses=True)
    assert result["verified_terminals"] == 0 and result["excluded_clause_turn_mismatch"] == [0]
    end["roomid"] = "elsewhere"
    (tmp_path/"end.json").write_text(json.dumps(end))
    with pytest.raises(ValueError):
        audit_schedule(*args, quarantine_clauses=True)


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
