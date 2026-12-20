from dataclasses import asdict, replace
import json
import math
from types import SimpleNamespace

import numpy as np
import pytest

torch = pytest.importorskip("torch")

from battlemind import projection
from battlemind.adapter import snapshot_request
from battlemind.competitive import Agent, load_models, replay
from battlemind.environment import ROOT
from battlemind.projection import INDEX, branches, project, switch_proxy
from battlemind.schema import Health, snapshot_from_dict
from battlemind.tactics import candidates
from battlemind.value_phase2 import features


@pytest.fixture
def obs(turn_request,tracker):
    return snapshot_request(turn_request,1,tracker)[0]


@pytest.fixture(scope="module")
def models():
    if not (ROOT/"runs/value-phase2-1/freeze.json").exists():
        pytest.skip("Need original local value and actor files")
    return load_models(["neural-value"])[0]


def test_nonlethal_ko_and_miss_mass(obs):
    x = features(obs)
    original = x.copy()
    attack = candidates(obs)[0]
    rows = list(branches(obs,x,attack))
    assert sum(w for w,_ in rows) == pytest.approx(255/256)
    assert len(rows) == 1 and 0 < rows[0][1][INDEX["foe_active_hp"]] < 1
    weak = replace(obs.opponent_revealed[0],health=Health(1,100,"public_scale"))
    near = replace(obs,opponent_revealed=(weak,))
    rows = list(branches(near,features(near),candidates(near)[0]))
    assert len(rows) == 1
    w,y = rows[0]
    assert w == pytest.approx(255/256)
    assert y[INDEX["foe_fainted"]] == pytest.approx(1/6)
    assert y[INDEX["foe_alive_seen"]] == pytest.approx(0,abs=1e-6)
    assert y[INDEX["foe_active_hp"]] == 0
    assert y[INDEX["unseen"]] == x[INDEX["unseen"]]
    assert np.array_equal(x,original)


def test_switch_only_changes_supported_features(obs):
    opponent = replace(obs.opponent_revealed[0],moves=("surf",))
    obs = replace(obs,opponent_revealed=(opponent,))
    x = features(obs)
    a = candidates(obs)[-1]
    [(w,first),(v,second)] = branches(obs,x,a)
    assert w == v == .5
    assert first[INDEX["own_hp_sum"]] == x[INDEX["own_hp_sum"]]
    assert second[INDEX["own_hp_sum"]] < x[INDEX["own_hp_sum"]]
    assert np.array_equal(x[24:31],second[24:31])
    assert np.array_equal(x[34:],second[34:])
    assert np.array_equal(x,features(obs))


def test_neutral_unsupported_and_unknown_switch_destinations(obs,models):
    options = candidates(obs)
    plan = project(obs,options,models.guidance)
    assert plan.adjustment["move:recover"] == plan.supported_mass["move:recover"] == 0
    all_switch = replace(models.guidance, logistic=SimpleNamespace(predict=lambda s:1.))
    assert not any(project(obs,options,all_switch).adjustment.values())
    assert switch_proxy(replace(obs,opponent_unseen=0),all_switch.logistic) == 0
    assert project(replace(obs,request_kind="forced_switch"),options,models.guidance) is None
    with pytest.raises(ValueError,match="probability"):
        switch_proxy(obs,SimpleNamespace(predict=lambda s:math.nan))


def test_round_trip_unchanged_weights_and_inputs(obs,models):
    before = asdict(obs)
    weights = [p.detach().clone() for n in models.guidance.nets for p in n.parameters()]
    record = Agent("neural-value",models).act(obs)
    assert record.route == "neural-value"
    assert all(math.isfinite(w) and abs(w) <= .24 for w in record.projection.adjustment.values())
    assert set(record.scores) == {a.id for a in obs.legal_actions}
    assert asdict(obs) == before
    assert all(torch.equal(x,y) and not y.requires_grad for x,y in zip(weights,
               (p for n in models.guidance.nets for p in n.parameters()),strict=True))
    row = dict(observation=before,match=0,player="a",chosen_action=record.chosen_action,
               policy_evaluation=json.loads(json.dumps(asdict(record))),
               command="test|7",legal_mapping={a.id:"test|7" for a in obs.legal_actions})
    fresh, provenance = load_models(["neural-value"])
    assert provenance["updates"] is False
    assert replay([row],{"a":"neural-value"},fresh) == 1
    with pytest.raises(ValueError,match="Missing"):
        Agent("neural-value",replace(models,guidance=None)).act(obs)
    invalid = replace(obs,opponent_revealed=(replace(obs.opponent_revealed[0],hidden_moves=("surf",)),))
    with pytest.raises(ValueError,match="hidden"):
        Agent("neural-value",models).act(invalid)


def test_hash_and_nan_fail_closed(obs,models,monkeypatch):
    monkeypatch.setattr(projection,"VALUE_SHA256","0"*64)
    with pytest.raises(ValueError,match="inputs"):
        projection.load()
    # Corrupt a detached copy only.
    from copy import deepcopy
    model = deepcopy(models.guidance)
    with torch.no_grad():
        next(model.nets[0].parameters()).fill_(float("nan"))
    with pytest.raises(ValueError,match="Nonfinite"):
        project(obs,candidates(obs),model)


def test_value_intervention_on_retained_visible_menus(models):
    root = ROOT/"runs/phase3d1-live-1"
    if not root.exists():
        pytest.skip("Historical local records not present")
    changes = supported = 0
    for arm in ("neural-3b","neural-count","neural-history"):
        agents = {}
        for line in (root/arm/"decisions.jsonl").read_text().splitlines():
            row = json.loads(line)
            if row["player"] != "a":
                continue
            obs = snapshot_from_dict(row["observation"])
            agent = agents.setdefault(row["match"],Agent("neural-value",models))
            result = agent.act(obs)
            if getattr(result,"projection",None):
                supported += 1
                changes += result.chosen_action != max(result.tactical_scores,key=result.tactical_scores.get)
    assert supported > 0 and changes > 0
