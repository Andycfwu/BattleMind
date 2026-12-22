"""Public replay and campaign locks. These tests never launch a runner."""
from copy import deepcopy
import json
from xml.etree import ElementTree

import pytest

from diagnostics.counterplay import budget
from diagnostics.reports.counterplay import PUBLIC, contrasts, gate, portable, read, recompute
from diagnostics.reports.counterplay_chart import chart


def test_figure_and_release_contain_only_aggregate_evidence():
    svg = chart()
    assert ElementTree.fromstring(svg).get("role")=="img"
    assert svg==(PUBLIC/"pilot.svg").read_text(encoding="utf8")
    for name in ("blocks.json","summary.json"):
        data=(PUBLIC/name).read_text(encoding="utf8")
        for private in ('"observation"', '"policy_evaluation"', '"public_history"', '"engine_record"',
                        '"decision_id"', '"command"', '"legal_mapping"', '"policy_seeds"', 'C:\\\\Users'):
            assert private not in data


def test_published_gate_and_contrasts_without_training():
    r = portable()
    assert (r["wld"],r["decisions"])==([119,72,1],12017)
    assert (r["take"],r["keep"],r["switches"],r["no_hit"])==(80,93,16,19)
    assert r["maximum"]==pytest.approx(39.94140625)
    assert r["reduction"]==pytest.approx(.075657205)
    assert [k for k,v in r["gates"].items() if not v]==["time"]
    assert not r["passed"]
    for row in r["projection"].values():
        assert row["raw"]<row["available"]<row["with_margin"]
    assert r["effects"]["raw_triggered"]["delta"]==pytest.approx(51/80-53.5/93)
    assert r["effects"]["half_centered"]["delta"]==pytest.approx(8/192)
    for name in ("raw_triggered","forecast_centered","half_centered"):
        low,high=r["effects"][name]["interval"]
        assert low<0<high


def test_signed_contrast_with_no_hit_and_shared_baseline():
    # 3 challenging wins vs 1 win keeping, four assignments per arm, eight no-hits.
    d=contrasts([[4,4,1,3,2,2,0]]*12)
    assert d["raw_triggered"]["delta"]==.5
    assert d["forecast_centered"]==d["half_centered"]==dict(delta=.25,interval=[.25,.25])
    with pytest.raises(ValueError):
        contrasts([[1,0,1,0,.5,0,0]]*12)


def test_rejects_survivor_only_aggregates_and_malformed_cells():
    data=read(PUBLIC/"blocks.json")
    for k,bad in (("verified",1),("usable",23),("invalid",1),("roles",[11,13]),
                  ("wld",[25,-1,0]),("seconds",float("nan")),("foe","invented")):
        altered=deepcopy(data)
        altered["cells"][0][k]=bad
        with pytest.raises(ValueError):
            recompute(altered)
    for column,value in [(0,5),(2,4.1),(4,-1),(6,6)]:
        altered=deepcopy(data)
        altered["cells"][0]["pairs"][0][column]=value
        with pytest.raises(ValueError):
            recompute(altered)


def test_modified_public_export_stops_even_when_counts_look_plausible(tmp_path):
    for key in ("blocks.json","summary.json","hashes.json"):
        (tmp_path/key).write_bytes((PUBLIC/key).read_bytes())
    b = read(tmp_path/"blocks.json")
    b["p95_ms"]=33.
    (tmp_path/"blocks.json").write_text(json.dumps(b))
    with pytest.raises(ValueError,match="Release changed"):
        portable(tmp_path)


def test_wall_margin_and_close_gate_are_binding(tmp_path):
    assert gate(173,80,16,49,[39.94]*8)["passed"]
    assert not gate(173,80,16,49,[39.95]*8)["passed"]
    assert not gate(173,80,16,50,[30.]*8)["passed"]
    root=tmp_path/"campaign"
    budget.initialize(root)
    state=budget.read(root/"ledger.json")
    phases=state["phases"]
    phases["8f"].update(state="passed",source={"experiment":"fixed"})
    phases["9a"].update(state="held",requested=192,never_started=0,source={"experiment":"fixed"})
    for status in ("held","ready"):
        state["state"]=status
        for phase in ("9a","9b","9c"):
            before=deepcopy(state)
            with pytest.raises(RuntimeError):
                budget.admit(state,phase,{"experiment":"fixed"})
            assert state==before
    phases["9a"]["state"]="passed"
    with pytest.raises(ValueError):
        budget.admit(state,"9b",{"experiment":"changed"})
    budget.admit(state,"9b",{"experiment":"fixed"})
    assert phases["9b"]["requested"]==phases["9c"]["requested"]==0
