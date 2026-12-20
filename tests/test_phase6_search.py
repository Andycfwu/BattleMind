from dataclasses import asdict,replace
from math import nan
from types import SimpleNamespace

import pytest

pytest.importorskip("torch")
pytest.importorskip("orjson")

from battlemind.adapter import snapshot_request
from battlemind.competitive import Agent,load_models
from battlemind.environment import command,executable
from battlemind.planning.adaptive import allocate,compare_worlds,guard
from battlemind.planning.bridge import local_worker
from battlemind.planning.display import frame,validate_frame
from battlemind.planning.panel import EXTENDED,RESERVED
from battlemind.runner import make_policy,scheduled_match
from battlemind.schema import LegalAction,snapshot_from_dict
from diagnostics import phase6_budget as budget
from diagnostics.phase6_collect import packs,schedule
from diagnostics.phase6_verify import sample


def test_schedules_and_consumption(tmp_path,monkeypatch):
    monkeypatch.setattr(budget,"OUT",tmp_path/"run")
    budget.initialize()
    with pytest.raises(FileExistsError):
        budget.initialize()
    ledger = budget.checked()
    assert len(packs())==15
    assert ledger["remaining_games"]==3744 and ledger["phases"]["final"]["reserved"]==3456
    assert sum(v["remaining_seconds"] for v in ledger["phases"].values())==21600
    for phase in ("development","final"):
        cfg = budget.SPEC["phases"][phase]
        cells = list(schedule(cfg))
        assert len(cells)*24==cfg["games"] and len({k for k,*_ in cells})==len(cells)
        assert all(p.startswith("reserve")== (phase=="final") and c.concurrency==1 and c.port==8000
                   for _,p,_,c in cells)
        assert set(RESERVED).issubset(cfg["opponents"]) == (phase=="final")
        assert len({(tuple(t.values()),s) for t,s in (scheduled_match(i,4) for i in range(24))})==24
    budget.command(ledger,"development","collect",1500)
    with pytest.raises(ValueError):
        budget.command(ledger,"development","collect",1501)
    with pytest.raises(ValueError):
        budget.command(ledger,"final","collect",500)
    ledger["jobs"]["development-collect"] = {"state":"failed"}
    with pytest.raises(ValueError):
        budget.command(ledger,"learn","train",150)
    assert budget.checked()["jobs"]=={}


@pytest.mark.parametrize("name",RESERVED)
def test_reference_observer_only(name,tracker,turn_request):
    obs,mapping = snapshot_request(turn_request,1,tracker)
    agent = make_policy(name,7)
    assert agent.choose(obs) in mapping
    assert agent.choose(obs)==agent.choose(replace(obs,request_id=61))
    assert agent.choose(replace(obs,request_kind="forced_switch",legal_actions=(obs.legal_actions[-1],)))=="switch:2"
    with pytest.raises(TypeError):
        agent.choose(turn_request)


def test_paired_downside_can_reverse_a_reckless_choice():
    # The alternative's mean advantage is .05, but its two worlds are wildly different.
    scores = {"m":.1,"s":0.,"unexpanded":-.1}
    mean,risk,adjusted,neutral = compare_worlds(["m","s"],[.40,.95,.50,.05],scores,.2)
    assert mean==pytest.approx(dict(m=.45,s=.5)) and risk==pytest.approx(dict(m=0.,s=.225))
    assert neutral=="s" and max(adjusted,key=adjusted.get)=="m"
    assert adjusted["unexpanded"]==scores["unexpanded"]
    _,_,result,_ = compare_worlds(["m","s"],[0.,1.],scores,.2)
    assert result["s"]==.60
    for x in ([],[.3],[0.,nan]):
        with pytest.raises(ValueError):
            compare_worlds(["m","s"],x,scores,.1)


def test_budgets_and_timeouts():
    signal = SimpleNamespace(entropy=.25,disagreement=.02)
    assert allocate(dict(a=.6,b=.55),signal)==("deep",3,True)
    assert allocate(dict(a=.6,b=.2),signal)==("light",2,False)
    signal.entropy = .9
    assert allocate(dict(a=.6,b=.55),signal)==("broad",3,False)
    with pytest.raises(TimeoutError):
        guard(0.)


@pytest.mark.parametrize("name",EXTENDED)
def test_live_policy_replay_on_retained_development_only(name):
    if not (budget.OUT/"learn/hashes.json").is_file():
        pytest.skip("Local training artifacts required")
    if command([executable("node"),"--version"])!="v24.19.0":
        pytest.skip("Load scripts/env.ps1")
    models = load_models([name])[0]
    with local_worker():
        for row in sample():
            obs = snapshot_from_dict(row["observation"])
            action = Agent(name,models).act(obs)
            if action.planning.nodes:
                break
        assert 4<=action.planning.nodes<=15 and action.chosen_action in row["legal_mapping"]
        assert action==Agent(name,models).act(replace(obs,request_id=999))
        if name=="plan-adaptive":
            d = frame(dict(row,policy_evaluation=asdict(action),chosen_action=action.chosen_action))
            validate_frame(d)
            for key in ("observation","command","engine","sampled","winner","legal_mapping","request_id"):
                assert key not in d
            with pytest.raises(ValueError):
                validate_frame(dict(d,observation={}))
            d["ranking"][0]["foe_moves"] = []
            with pytest.raises(ValueError):
                validate_frame(d)
    forced = replace(obs,request_kind="forced_switch",legal_actions=tuple(a for a in obs.legal_actions if a.kind=="switch"))
    engine = replace(obs,legal_actions=(LegalAction("engine:fight","engine","fight"),))
    for request in (engine,forced):
        d = Agent(name,models).act(request)
        assert d.planning.nodes==0 and d.signal is None
        assert d.chosen_action==Agent("neural-tactical",models).act(request).chosen_action
