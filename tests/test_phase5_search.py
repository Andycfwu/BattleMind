"""Offline search properties, including the real detached worker when available."""
from dataclasses import asdict, replace
import json
import math

import pytest

torch = pytest.importorskip("torch")
from battlemind.adapter import snapshot_request
from battlemind.competitive import Agent, load_models, replay
from battlemind.environment import ROOT, command, executable
from battlemind.planning import SEARCH
from battlemind.planning.bridge import local_worker, project, worker
from battlemind.planning.models import MODEL_DIR, REPLIES, features
from battlemind.planning.search import prioritize
from battlemind.planning.worlds import gate, reply_options, sample, seed
from battlemind.schema import LegalAction, PublicEvent, snapshot_from_dict
from diagnostics.phase5_collect import schedule, SPEC, DIRECT


@pytest.fixture(scope="module")
def models():
    if not (MODEL_DIR/"hashes.json").is_file():
        pytest.skip("Local Phase 5 JSON bundle required")
    return load_models(SEARCH)[0]


@pytest.fixture(scope="module")
def recorded(models):
    path = MODEL_DIR.parent/"fit/0-fit1-gen1-heuristic-neural-tactical/decisions.jsonl"
    with path.open("rb") as f:
        row = json.loads(next(f))
    return snapshot_from_dict(row["observation"]),row


@pytest.fixture
def detached():
    if command([executable("node"),"--version"]) != "v24.19.0":
        pytest.skip("Load scripts/env.ps1 to exercise the detached engine")
    with local_worker() as connection:
        yield connection
    assert connection.process.poll()==0
    with pytest.raises(RuntimeError):
        worker()


def test_new_schedules_and_no_hidden_selection_panel():
    for name in ("selection","transfer","final"):
        spec = SPEC["phases"][name]
        arms = spec["agents"] if name=="selection" else DIRECT+["plan-expect"]
        cells = list(schedule({**spec,"agents":arms}))
        assert len(cells)*24 == spec["games"]
        assert len({k for k,*_ in cells}) == len(cells)
        assert all(cfg.agent_b not in ("tempo","pivot") for _,_,_,cfg in cells) == (name=="selection")
        assert all(pack.startswith("test") for _,pack,*_ in cells) == (name=="final")


def test_puct_prefers_value_but_explores_prior():
    actions = ["left","right"]
    prior = {"left":.2,"right":.8}
    available = {"left":[0],"right":[1]}
    assert prioritize(actions,prior,[.9,.1],available.copy(),dict(left=1,right=1)) == ("left",0)
    assert prioritize(actions,prior,[.4,.4],available.copy(),dict(left=1,right=1)) == ("right",1)


def test_stable_worlds_preserve_observed_slots_and_masks(models,recorded):
    obs,_ = recorded
    p = [1/len(REPLIES)]*len(REPLIES)
    q = sample(obs,models.beliefs,p,5)
    renamed = replace(obs,request_id=93834)
    assert sample(renamed,models.beliefs,p,5) == q and seed(renamed)==seed(obs)
    for w in q:
        assert len({m["species"] for m in w["foe"]}) == 6
        assert all(len(set(m["moves"])) == 4 for m in w["foe"])
        assert w["foe"][0]["species"] == obs.opponent_revealed[0].species
    with pytest.raises(ValueError):
        sample(obs,models.beliefs,[math.nan]*8,5)


def test_reply_weights_mask_absent_classes_and_never_read_candidate(turn_request,tracker):
    obs,_ = snapshot_request(turn_request,1,tracker)
    party = [dict(moves=["surf","psychic","recover"]),dict(slot=2),dict(slot=3)]
    # Half of the probability on a known switch has no legal representative here.
    forecast = [.5,.2,.2,0.,.1,0.,0.,0.]
    probs = reply_options(obs,party,forecast)
    assert sum(probs.values()) == pytest.approx(1.)
    assert probs["switch:2"] == probs["switch:3"] == pytest.approx(.2)
    assert probs["move:recover"] == pytest.approx(.2)
    assert probs["move:surf"] + probs["move:psychic"] == pytest.approx(.4)
    assert reply_options(replace(obs,legal_actions=obs.legal_actions[:1]),party,forecast)==probs
    flat = reply_options(obs,party,forecast,flat=True)
    assert flat["switch:2"]+flat["switch:3"] == pytest.approx(1/3)
    assert flat["move:recover"] == pytest.approx(1/3)


def test_common_random_worlds_hold_chance_fixed_across_ablation(models,recorded):
    obs,_ = recorded
    freq = [.001,.001,.993,.001,.001,.001,.001,.001]
    a,b = [sample(obs,models.beliefs,freq,5,flat) for flat in (True,False)]
    assert [w["seed"] for w in a] == [w["seed"] for w in b]
    for x,y in zip(a,b,strict=True):
        assert x["own"]==y["own"] and x["foe"]==y["foe"]


def test_tree_stops_at_forced_menu_and_preserves_tactical_replacement(models,recorded):
    obs,_ = recorded
    forced = replace(obs,request_kind="forced_switch",
                     legal_actions=tuple(a for a in obs.legal_actions if a.kind=="switch"))
    assert len(forced.legal_actions)>1
    with pytest.raises(RuntimeError):
        worker()
    for name in SEARCH:
        decision = Agent(name,models).act(forced)
        assert decision.planning.gate=="forced" and decision.planning.nodes==0
        assert decision.chosen_action == Agent("neural-tactical",models).act(forced).chosen_action


def test_two_hidden_worlds_same_observer_leaf(models,recorded,detached):
    obs,_ = recorded
    q = sample(obs,models.beliefs,[.125]*8,2)
    # Change a never-revealed bench moveset and hold both simultaneous choices fixed.
    a = q[0]
    action = "move:"+a["foe"][0]["moves"][0]
    a["reply"] = action
    b = json.loads(json.dumps(a))
    b["foe"][1]["moves"] = b["foe"][1]["moves"][:1]
    assert a != b
    args = dict(worlds=[a,b],menu=[x.id for x in obs.legal_actions],actions=["move:recover"],keep=False)
    left,right = detached.call("root",**args)
    assert left == right
    leaf = project(obs,left)
    assert leaf == project(obs,right)
    assert features(leaf) == features(project(obs,right))
    assert all(not m.moves_complete and m.hidden_moves is None and m.health.precision != "exact"
               for m in leaf.opponent_revealed)
    assert set(left["request"]) == {"side","active"} and left["request"]["side"]["id"] == "p1"
    with pytest.raises(ValueError,match="Non-observer"):
        project(obs,{**left,"lines":["|split|p2",*left["lines"]]})
    with pytest.raises(ValueError,match="Detached|Illegal|Error"):
        detached.call("root",**{**args,"actions":["move:earthquake"]})


@pytest.mark.parametrize("name", SEARCH)
def test_real_transitions_replay_and_private_metadata_ignored(name,recorded,models,detached):
    obs,row = recorded
    result = Agent(name,models).act(obs)
    t = result.planning
    assert t.tactical == row["chosen_action"]
    assert not t.gate and sum(t.visits.values()) == t.nodes <= 15
    assert all(0 <= z <= 1 for z in t.backed.values())
    assert bool(t.expansion) == (name == "plan-tree")
    assert len(t.first) == 3 and result.chosen_action in t.first
    evidence = {**row, "policy_evaluation":asdict(result),"chosen_action":result.chosen_action,
                "command":row["legal_mapping"][result.chosen_action]}
    for value in ("secret","other"):
        evidence.update(other_choice=value,opponent=value,seed=value,winner=value)
        assert replay([evidence],{"a":name},models)==1
    evidence["policy_evaluation"]["planning"]["nodes"] = 777
    with pytest.raises(ValueError,match="replay"):
        replay([evidence],{"a":name},models)


def test_special_requests_never_need_simulation(turn_request,tracker,models):
    o,_ = snapshot_request(turn_request,1,tracker)
    lock = PublicEvent(1,"move","opponent:1",("clamp",))
    for obs,group in (
        (replace(o,legal_actions=(o.legal_actions[-1],)), "singleton"),
        (replace(o,maybe_locked=True), "uncertain"),
        (replace(o,turn=2,public_history=o.public_history+(lock,)), "possible-lock"),
        (replace(o,legal_actions=(LegalAction("engine:fight","engine","fight"),o.legal_actions[-1])), "engine"),
        (replace(o,request_kind="forced_switch",legal_actions=(o.legal_actions[-1],)), "singleton")):
        a = Agent("plan-tree",models).act(obs)
        assert a.planning.gate == group and not a.planning.nodes
        assert a.chosen_action == Agent("neural-tactical",models).act(obs).chosen_action
    with pytest.raises(ValueError):
        gate(replace(o,opponent_revealed=(replace(o.opponent_revealed[0],moves_complete=True),)),
             models.beliefs,{"x":1,"y":1})
