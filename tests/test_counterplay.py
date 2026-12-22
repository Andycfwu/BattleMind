"""CPU-only intervention and statistical checks. No servers, recorded panels or policy training."""
from dataclasses import replace
from random import Random
from types import SimpleNamespace

import numpy as np
import pytest

pytest.importorskip("torch")
from battlemind.adapter import snapshot_request
from battlemind.schema import LegalAction
from diagnostics.counterplay import budget
from diagnostics.counterplay.contracts import MAIN, OUTSIDE, NAMES, assign, offer, propose
from diagnostics.counterplay.model import contrast, fit, interval, restore, select, weights


@pytest.fixture
def case(turn_request, tracker):
    obs, _ = snapshot_request(turn_request, 1, tracker)
    obs = replace(obs, legal_actions=(*obs.legal_actions, LegalAction("move:thunderwave","move","thunderwave")))
    a, b, c, d = (k.id for k in obs.legal_actions)
    trace = dict(method="search-7d", budget="light", chosen_action=a,
                 tactical_scores={a:.5,b:.1,c:-1.,d:-.1}, base={a:.5,b:.3,c:.1,d:.1},
                 planning=dict(tactical=a,backed={a:.5,b:.5},gate=None),
                 signal=dict(entropy=.6),downside={a:0.,b:0.},
                 action_values={a:0.,b:.125},scores={a:.5,b:.35,c:-1.,d:-.1})
    return obs, trace


def test_only_predecision_observer_and_rejected_challenger(case):
    obs, d = case
    pair = offer(obs,d,MAIN)
    assert pair.correction==.25 and pair.alternatives==("move:recover",)
    forecast = SimpleNamespace(predict=lambda _: [.75])
    p = propose(obs,d,pair,Random(513),forecast)
    assert len(p.x)==len(NAMES) and p.proposal_probability==1
    assert assign(p,.499999)==p.alternative and assign(p,.5)==p.keep
    assert p==propose(replace(obs,request_id=600),d,pair,Random(513),forecast)
    foe = replace(obs.opponent_revealed[0],hidden_moves=("surf",))
    with pytest.raises(ValueError):
        offer(replace(obs,opponent_revealed=(foe,)),d,MAIN)
    for change in (dict(chosen_action="move:recover"),dict(scores={}),dict(method="other")):
        with pytest.raises(ValueError):
            offer(obs,{**d,**change},MAIN)
    for k in ("maybe_locked","maybe_disabled","trapped"):
        with pytest.raises(ValueError):
            offer(replace(obs,**{k:True}),d,MAIN)


def test_outside_action_support_and_passthrough(case):
    obs, d = case
    pair = offer(obs,d,OUTSIDE)
    for seed,index in [(1,0),(2,1)]:
        p = propose(obs,d,pair,Random(seed),SimpleNamespace(predict=lambda _: [.25]))
        assert p.alternative==pair.alternatives[index]
        assert not p.x and p.proposal_probability==.5 and p.alternative not in d["action_values"]
    for route in ("deep","direct"):
        assert offer(obs,dict(d,budget=route),MAIN) is None
    assert offer(replace(obs,request_kind="forced_switch"),dict(d,budget="direct"),OUTSIDE) is None


@pytest.mark.parametrize("m",[.03,.5,.91])
def test_enumerated_randomized_advantage(m):
    # Alternative can harm or help. Enumerate both assignments and both binary outcomes.
    for a,b in [(.8,.2),(.25,.65),(.4,.4)]:
        exact = sum(.5*(p*contrast(z,1,m)+(1-p)*contrast(z,0,m)) for z,p in enumerate((a,b)))
        assert exact==pytest.approx(b-a)
    with pytest.raises(ValueError):
        contrast(1,np.nan,.5)


def test_synthetic_linear_advantage_and_safe_artifact(tmp_path):
    x = np.zeros((100,len(NAMES)))
    x[:,0]=np.tile([-1,1],50)
    r = fit(x,.4*x[:,0])
    assert r.beta[0]==pytest.approx(.4/1.05)
    assert select(np.zeros(3),np.ones(3))[0]==.08
    p = tmp_path/"x.json"
    budget.write(p,r.checkpoint("fixture"))
    h = budget.digest(p)
    assert restore(p,h,"fixture")==r
    with pytest.raises(ValueError):
        restore(p,h,"other")
    with pytest.raises(ValueError):
        r.predict([float("inf")]*len(NAMES))
    p.write_text('{"x":NaN}')
    for key in (h,budget.digest(p)):
        with pytest.raises(ValueError):
            restore(p,key,"fixture")


def test_cluster_weights_and_fixed_budget(tmp_path):
    w=weights(2,917,200)
    assert (w.reshape(-1,2,6).sum(-1)==6).all()
    assert interval([[1,4]]*12,w)["interval"]==[.25,.25]
    root=tmp_path/"fresh"
    budget.initialize(root)
    data=budget.read(root/"ledger.json")
    assert sum(v["reserved"] for v in data["phases"].values())==9792
    assert sum(v["limit"] for v in data["phases"].values())==21600
    with pytest.raises(FileExistsError):
        budget.initialize(root)
    with pytest.raises(RuntimeError):
        budget.admit(data,"9a",{})
    with pytest.raises(TimeoutError):
        budget.guard(24,24,float("inf"),75)
    with pytest.raises(TimeoutError):
        budget.guard(0,24,0,75)
