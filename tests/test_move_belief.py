"""Synthetic probabilities, untouched checkpoints and exact public-menu replay."""
from dataclasses import asdict, replace
import json
from math import isfinite, nan

import pytest

torch = pytest.importorskip("torch")

from battlemind import move_belief as belief
from battlemind.adapter import snapshot_request
from battlemind.competitive import Agent, load_models, replay
from battlemind.decision_audit import review
from battlemind.tactics import candidates


def fixture():
    table = dict(version="public-move-sets-1",partition="fit",sets={
        "starmie":[[["recover","surf"],80],[["psychic","thunderbolt"],80],
                   [["blizzard"],1],[["earthquake"],2]]})
    support = dict(version="gen1ou-single-move-support-1",
         moves={"starmie":sorted("blizzard recover surf psychic thunderbolt icebeam".split()),
                "chansey":["blizzard","icebeam","thunderbolt"]})
    return table,support


@pytest.fixture
def table():
    return belief.prepare(*fixture())


@pytest.fixture
def obs(turn_request,tracker):
    return snapshot_request(turn_request,1,tracker)[0]


def test_uniform_hidden_slot_cap_and_support(table):
    assert table.dropped == 2
    for n in range(4):
        names = ("blizzard","icebeam","psychic")[:n]
        p = belief.infer(table,"starmie",names,"frequency")
        assert sum(p.probabilities.values()) == pytest.approx(1.)
        assert p.probabilities["?"] >= .01-1e-12
        assert not set(names).intersection(p.probabilities)
        assert "earthquake" not in p.probabilities
        assert all(0 < q <= 1/(4-n)+1e-12 for m,q in p.probabilities.items() if m != "?")
        with pytest.raises(TypeError):
            p.probabilities["recover"] = 1
    assert belief.infer(table,"ditto",(),"global") is None
    assert belief.infer(table,"starmie",("earthquake",),"frequency") is None
    assert belief.infer(table,"starmie",("mimic",),"conditional") is None
    assert belief.infer(table,"starmie",(*names,"recover"),"conditional") is None
    assert belief.infer(table,"starmie",("struggle","fight","recharge"),"conditional") == belief.infer(
        table,"starmie",(),"frequency")


def test_inference_math_and_backoff(table):
    earlier = belief.infer(table,"starmie",(),"conditional")
    assert earlier == belief.infer(table,"starmie",(),"frequency")
    reveals = ("recover",)
    conditional = belief.infer(table,"starmie",reveals,"conditional")
    marginal = belief.infer(table,"starmie",reveals,"frequency")
    assert conditional.support == 80
    assert conditional.probabilities["surf"] == pytest.approx(1/3)
    assert conditional.probabilities["surf"] > marginal.probabilities["surf"]
    assert earlier == belief.infer(table,"starmie",(),"conditional")
    assert conditional == belief.infer(table,"starmie",("recover","recover"),"conditional")
    rare = belief.infer(table,"starmie",("surf","recover"),"conditional")
    assert rare.fallback == "frequency"
    assert rare.probabilities == belief.infer(table,"starmie",("recover","surf"),"frequency").probabilities
    assert belief.infer(table,"chansey",(),"conditional").fallback == "global"
    # With one hidden slot the cap does not bind. Verify shrinkage analytically.
    data, catalog = fixture()
    data["sets"]["starmie"] = [[["blizzard","icebeam","psychic","surf"],3],[["recover"],4]]
    modified = belief.prepare(data, catalog)
    hidden = ("blizzard","icebeam","psychic")
    p = belief.infer(modified,"starmie",hidden,"conditional")
    global_surf = 4/10
    species_surf = (3+20*global_surf)/27
    assert p.probabilities["surf"] == pytest.approx(.99*(3+20*species_surf)/23)


def test_no_check_fit_or_malformed_counts():
    d,c = fixture()
    d["partition"] = "check"
    with pytest.raises(ValueError, match="partition"):
        belief.prepare(d,c)
    d["partition"] = "fit"
    d["sets"]["starmie"][0][1] = True
    with pytest.raises(ValueError, match="record"):
        belief.prepare(d,c)


def test_threat_is_bounded_and_public_only(obs,table):
    initial = asdict(obs)
    options = candidates(obs)
    threat = belief.risk(obs,options,table,"conditional",0)
    assert all(-.45 <= c <= 0 and isfinite(c) for c in threat.adjustment.values())
    assert set(threat.adjustment) == {a.id for a in obs.legal_actions}
    assert len(set(threat.adjustment.values())) > 1
    assert not any(belief.risk(obs,options,table,"conditional",1.).adjustment.values())
    with pytest.raises(ValueError, match="probability"):
        belief.risk(obs,options,table,"conditional",nan)
    with pytest.raises(ValueError, match="menu"):
        belief.risk(obs,options[::-1],table,"conditional",0.)
    for bad in ({"hidden_moves":("surf",)}, {"moves_complete":True}):
        enriched = replace(obs,opponent_revealed=(replace(obs.opponent_revealed[0],**bad),))
        with pytest.raises(ValueError, match="private"):
            belief.risk(enriched,options,table,"conditional",0.)
    assert initial == asdict(obs)
    assert belief.risk(replace(obs,request_kind="forced_switch"),options,table,"conditional",0) is None
    sleeping = replace(obs,opponent_revealed=(replace(obs.opponent_revealed[0],status="slp"),))
    assert belief.risk(sleeping,candidates(sleeping),table,"conditional",0) is None
    assert threat == belief.risk(obs,candidates(obs),table,"conditional",0)


@pytest.fixture(scope="module")
def models():
    if not (belief.HOME/"moves-fit.json").exists():
        pytest.skip("Requires retained public fit aggregates")
    return load_models(["neural-belief"])[0]


def test_decisions_roundtrip_and_no_target_dependency(obs,models,monkeypatch):
    a = Agent("neural-belief",models).act(obs)
    f = Agent("neural-frequency",models).act(obs)
    v = Agent("neural-value",models).act(obs)
    assert a.belief.mode == "conditional" and f.belief.mode == "frequency"
    assert a.chosen_action in a.scores and a.scores == f.scores
    assert a.value_scores == v.scores and a.projection == v.projection
    assert all(a.scores[k] == v.scores[k]+a.belief.adjustment[k] for k in v.scores)
    assert sum(a.probabilities.values()) == pytest.approx(1.)
    record = dict(player="a",match=0,decision_id="example",chosen_action=a.chosen_action,
               policy_evaluation=json.loads(json.dumps(asdict(a))),observation=asdict(obs),
               command="move|7",legal_mapping={a.id:"move|7" for a in obs.legal_actions})
    other,meta = load_models(["neural-belief"])
    assert meta["updates"] is False and meta["fit_sha256"] == belief.FIT
    for alternate in ("actual", "changed"):
        record.update(target=alternate,team_file=alternate,engine=alternate,other_choice=alternate,winner=alternate)
        assert replay([record],{"a":"neural-belief"},other) == 1
    assert review([record],models.beliefs)["counts"]["belief_menus"] == 1
    record["policy_evaluation"]["belief"]["support"] += 1
    with pytest.raises(ValueError,match="replay"):
        replay([record],{"a":"neural-belief"},other)
    monkeypatch.setattr(belief,"FIT","0"*64)
    with pytest.raises(ValueError,match="mismatch"):
        belief.load()


def test_support_proof_and_retained_decision_replay(models):
    from battlemind.comparison import BUDGET, inputs
    from battlemind.schema import snapshot_from_dict
    proof,_ = inputs(BUDGET["phases"]["4c"])
    assert proof["provenance"]["support_sha256"] == belief.CATALOG
    root = belief.HOME/"4a/0-original-gen1-heuristic-neural-tactical"
    if not root.exists():
        pytest.skip("Requires retained 4A observations")
    changes = special = 0
    players = {}
    for line in (root/"decisions.jsonl").read_bytes().splitlines():
        row = json.loads(line)
        if row["player"] != "a":
            continue
        obs = snapshot_from_dict(row["observation"])
        decision = players.setdefault(row["match"],Agent("neural-belief",models)).act(obs)
        assert decision.chosen_action in {a.id for a in obs.legal_actions}
        if belief.category(obs) != "ordinary":
            special += 1
            assert decision.chosen_action == row["chosen_action"]
            assert getattr(decision,"belief",None) is None
        if getattr(decision,"belief",None):
            changes += decision.chosen_action != max(decision.value_scores,key=decision.value_scores.get)
    assert special and changes
