"""Exercise the same post-cell report used by the competition runner."""
from copy import deepcopy
from dataclasses import asdict

import pytest

from battlemind.adapter import snapshot_request
from battlemind.decision_audit import review
from battlemind.tactics import candidates,rerank


def sample(tracker,turn_request):
    obs,_ = snapshot_request(turn_request,1,tracker)
    features = candidates(obs)
    base = {a.action:1/len(features) for a in features}
    scores = rerank(features,base)
    best = max(scores,key=scores.get)
    info = dict(route="plan-calibrated",base=base,tactical_scores=scores,planning={"tactical":best})
    return dict(observation=asdict(obs),policy_evaluation=info,chosen_action=best,decision_id="test"),features


@pytest.mark.parametrize("name",["plan-calibrated","plan-adaptive"])
def test_real_reranking_for_planners_without_tactics_table(tracker,turn_request,name):
    row,_ = sample(tracker,turn_request)
    d = row["policy_evaluation"]
    d["route"] = name
    saved = deepcopy(row)
    assert review([row])["counts"]["supported"]==1 and row==saved
    d["planning"]["tactical"] = "move:secret"
    with pytest.raises(ValueError):
        review([row])
    row = saved
    row["policy_evaluation"]["tactical_scores"][row["chosen_action"]] += .01
    with pytest.raises(ValueError):
        review([row])


def test_missing_legacy_feature_table_is_still_an_error(tracker,turn_request):
    row,features = sample(tracker,turn_request)
    d = row["policy_evaluation"]
    d["route"] = "neural-tactical"
    with pytest.raises(ValueError):
        review([row])
    d["tactics"] = {a.action:asdict(a) for a in features}
    assert review([row])["counts"]["supported"]==1
    d["tactics"][row["chosen_action"]]["utility"] += 1
    with pytest.raises(ValueError):
        review([row])


def test_report_addendum_only_allows_exact_prefix_and_offline_change():
    pytest.importorskip("torch")
    pytest.importorskip("orjson")
    from diagnostics.phase6_balance import AUDIT,OLD,NEW,FINAL,unchanged,split,schedule
    old = {AUDIT:OLD,"actor":"same"}
    new = {**old,AUDIT:NEW}
    unchanged(old,new)
    for modified in (old,{**new,"actor":"changed"},{**new,"another":"file"}):
        with pytest.raises(ValueError):
            unchanged(old,modified)
    cells = list(schedule(FINAL))
    calls = [dict(cell=name,match=i) for name,*_ in cells[:5] for i in range(24)]
    prefix,tail = split(cells,calls)
    assert prefix+tail==cells and len(tail)*24==3336
    assert not {r[0] for r in prefix}.intersection(r[0] for r in tail)
    for wrong in (calls[:-1],calls+[calls[0]],calls[::-1],calls[:-1]+calls[:1]):
        with pytest.raises(ValueError):
            split(cells,wrong)
