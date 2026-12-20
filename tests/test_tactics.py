"""Neutral lookups and policy routing. The detached Showdown comparison is separate."""
from dataclasses import asdict, replace
import json
import math

import pytest
pytest.importorskip("torch")

from battlemind.adapter import snapshot_request
from battlemind.competitive import Agent, load_models, replay
from battlemind.damage import distribution, estimate, hp_bounds, profile
from battlemind.environment import ROOT
from battlemind.guided import normalize
from battlemind.schema import Health, LegalAction, PublicEvent
from battlemind.tactics import candidates, recovery, order


@pytest.fixture
def obs(turn_request, tracker):
    return snapshot_request(turn_request,1,tracker)[0]


@pytest.fixture(scope="module")
def models():
    if not (ROOT/"runs/action-phase3b-1/hashes.json").exists():
        pytest.skip("Local neural artifacts not present")
    return load_models(["neural-tactical"])[0]


@pytest.mark.parametrize("maximum",[313,353,703])
@pytest.mark.parametrize("den",[48,100])
def test_visible_hp_inversion(maximum,den):
    groups = {}
    for hp in range(1,maximum+1):
        if den == 100:
            display = min(99,math.ceil(100*hp/maximum)) if hp < maximum else 100
        else:
            display = max(1,48*hp//maximum)
        groups.setdefault(display,[]).append(hp)
    for code, values in groups.items():
        assert hp_bounds(Health(code,den,"public_scale"), maximum) == (min(values),max(values))
    assert hp_bounds(Health(12,None,"public_scale"),maximum) is None


def test_profile_exceptions_and_thresholds():
    p = profile("victreebel","rhydon","razorleaf")
    assert p.crit_n == 255 and p.accuracy_n == 242 and p.stab and p.effectiveness == 4
    p = profile("starmie","rhydon","thunderbolt")
    assert p.accuracy_n is None and set(p.normal) == {0}
    assert profile("chansey","rhydon","thunderwave").accuracy_n is None
    assert profile("dragonite","gengar","wrap").accuracy_n == 216
    assert profile("alakazam","gengar","seismictoss").normal == (100,)*39
    for hp in (99,100,101):
        d = estimate("alakazam","gengar","seismictoss",Health(hp,323,"exact"))
        assert d.ko_low == d.ko_high == (255/256 if hp <= 100 else 0)
    unknown = estimate("alakazam","gengar","seismictoss",Health(10,None,"public_scale"))
    assert unknown.ko_low is None and unknown.ko_high is None
    assert profile("alakazam","tauros","counter") is None
    assert estimate("jolteon","gengar","nonexistent",Health(100,100,"public_scale")) is None
    assert profile("fake","tauros","psychic") is None


def test_multihit_distribution_and_hp_threshold():
    for mid, maximum in (("doublekick",2),("pinmissile",5)):
        dist = distribution("jolteon","chansey",mid)
        p = profile("jolteon","chansey",mid)
        assert sum(q for _,q in dist) == pytest.approx(1.)
        assert dist[-1][0] == maximum*p.critical[-1]
        assert dist[0][0] == 2*p.normal[0]
    d = estimate("alakazam","chansey","seismictoss",Health(15,100,"public_scale"))
    assert d.ko_low == 0 and d.ko_high == 255/256


def test_uncertainty_immunity_and_recovery(obs):
    user, reserve = obs.own_team
    assert recovery("recover", user) == 0.
    assert recovery("recover", replace(user, health=Health(58,313,"exact"))) == 0.
    assert recovery("recover", replace(user, health=Health(20,313,"exact"))) == 156/313
    foe = replace(obs.opponent_revealed[0], moves=("surf",))
    assert order(user,replace(foe,status="par")) == "unknown"
    assert candidates(obs)[0].incoming is None
    updated = replace(obs, opponent_revealed=(foe,), public_history=(*obs.public_history,
        PublicEvent(1,"-start","opponent:1",("substitute",))))
    attack = candidates(updated)[0]
    assert attack.incoming > 0 and attack.reliability == .45
    assert candidates(replace(obs,maybe_locked=True)) == ()
    assert normalize({"a":0,"b":0}) == {"a":.5,"b":.5}
    with pytest.raises(ValueError, match="nonfinite"):
        normalize({"a":float("nan")})


def test_legal_routing_and_replay(obs, models):
    agent = Agent("neural-tactical",models)
    before = asdict(obs)
    result = agent.act(obs)
    assert before == asdict(obs) and result.route == "neural-tactical"
    assert list(result.scores) == [a.id for a in obs.legal_actions]
    assert sum(result.probabilities.values()) == pytest.approx(1.)
    row = dict(observation=before,match=1,player="a",chosen_action=result.chosen_action,
               policy_evaluation=json.loads(json.dumps(asdict(result))),
               command="test|7",legal_mapping={a.id:"test|7" for a in obs.legal_actions})
    assert replay([row],{"a":"neural-tactical"},models) == 1
    row["policy_evaluation"]["tactical_scores"][result.chosen_action] += 1
    with pytest.raises(ValueError,match="replay"):
        replay([row],{"a":"neural-tactical"},models)


def test_fight_forced_and_sole_action(obs, models):
    active, reserve = obs.own_team
    switch = obs.legal_actions[-1]
    menu = (LegalAction("engine:fight","engine","fight"),switch)
    disabled = replace(obs,own_team=(replace(active,status="frz"),reserve),legal_actions=menu)
    def pick(x):
        return Agent("neural-tactical",models).act(x)
    assert pick(disabled).chosen_action == switch.id
    assert pick(replace(disabled,legal_actions=menu[:1])).chosen_action == "engine:fight"
    forced = replace(obs,request_kind="forced_switch",
        own_team=(replace(active,status="fnt",health=Health(0,None,"fainted")),reserve,
                  replace(reserve,slot=3,species="snorlax")),
        legal_actions=(switch,LegalAction("switch:3","switch",team_slot=3)))
    assert pick(forced).chosen_action in {"switch:2","switch:3"}
    assert pick(replace(obs,maybe_locked=True)).route == "v2"


def test_hidden_moves_do_not_enter_tactics(obs, models):
    first = Agent("neural-tactical",models).act(obs)
    foe = obs.opponent_revealed[0]
    invalid = replace(obs, opponent_revealed=(replace(foe,hidden_moves=("blizzard",)),))
    with pytest.raises(ValueError,match="hidden"):
        Agent("neural-tactical",models).act(invalid)
    assert Agent("neural-tactical",models).act(obs) == first


def test_finishing_metric_uses_same_menu(obs, models):
    from battlemind.decision_audit import review
    weak = replace(obs.opponent_revealed[0],health=Health(1,100,"public_scale"))
    obs = replace(obs,opponent_revealed=(weak,))
    actual = Agent("neural-tactical",models).act(obs)
    row = dict(observation=asdict(obs),decision_id="test",chosen_action=actual.chosen_action,
               policy_evaluation=asdict(actual))
    counts = review([row])["counts"]
    assert counts["finish_available"] == 1 and counts["live_passed_finish"] == 0
    row["policy_evaluation"]["tactics"]["move:psychic"]["utility"] = -1
    with pytest.raises(ValueError,match="evidence"):
        review([row])
