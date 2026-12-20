import asyncio
from dataclasses import asdict, replace
import json

import pytest
from poke_env import AccountConfiguration

pytest.importorskip("torch")
from battlemind.adapter import snapshot_request
from battlemind.competitive import NAMES, audit_schedule, checked, event_net, load_models, replay
from battlemind.environment import ROOT
from battlemind.event_scale import DATA
from battlemind.qualify import cells, metamon
from battlemind.reporting import JsonlWriter
from battlemind.runner import LocalPlayer, MatchState, RunConfig, make_policy, scheduled_match


@pytest.fixture(scope="module")
def models():
    if not (ROOT/"runs/action-phase3c2-1/hashes.json").exists():
        pytest.skip("Requires original local noncommercial artifacts")
    return load_models(NAMES)[0]


@pytest.mark.parametrize("name", NAMES)
def test_request_dispatch_and_offline_replay(name, models, tmp_path, tracker, battle, turn_request):
    async def exercise():
        decisions = JsonlWriter(tmp_path/"decisions.jsonl")
        events = JsonlWriter(tmp_path/"events.jsonl")
        state = MatchState(0, 20, decisions, events)
        player = LocalPlayer(policy_name=name, checkpoint=models, seed=1, state=state, side="a",
                             account_configuration=AccountConfiguration("offline",None),
                             start_listening=False, loop=asyncio.get_running_loop())
        tag = battle.battle_tag
        battle.turn = tracker.turn
        player._battles[tag] = battle
        player.trackers[tag] = tracker
        sent = []

        async def capture(command, room):
            sent.append((command, room))

        player.ps_client.send_message = capture
        await player._handle_battle_message([[">"+tag],["","request",json.dumps(turn_request)],
                                              ["","move","p2a: secret-nickname","Surf","p1a: AliasA"]])
        assert not state.reason
        await player._handle_battle_request(battle)
        await player._handle_battle_message([[">"+tag],["","error","[Invalid choice] rejected"]])
        assert state.reason == "crash" and state.invalid_actions == 1
        decisions.close()
        events.close()
        row = json.loads((tmp_path/"decisions.jsonl").read_text())
        assert row["observation"]["opponent_revealed"][0]["moves"] == []
        assert sent == [(row["legal_mapping"][row["chosen_action"]],tag)]
        assert replay([row],{"a":name},models) == 1
        row["policy_evaluation"]["probabilities"][row["chosen_action"]] = -1
        with pytest.raises(ValueError,match="replay"):
            replay([row],{"a":name},models)

    asyncio.run(exercise())


def test_reset_abstention_and_order(models,turn_request,tracker):
    obs,_ = snapshot_request(turn_request,1,tracker)
    a = make_policy("neural-history",42,checkpoint=models)
    b = make_policy("neural-history",42,checkpoint=models)
    first = a.act(obs)
    assert first.route == "neural-history"
    assert a.act(replace(obs,turn=3)).route == "missing-previous"
    assert b.act(obs) == first
    with pytest.raises(ValueError,match="out-of-order"):
        a.act(obs)
    fallback = make_policy("neural-history",42,checkpoint=replace(models,events={}))
    decision = fallback.act(obs)
    assert decision.route == "unsupported-menu" and decision.base == decision.probabilities
    with pytest.raises(ValueError,match="frozen"):
        b.act(asdict(obs))


def test_artifact_validation(tmp_path):
    p = tmp_path/"model"
    p.write_text("{}")
    with pytest.raises(ValueError,match="hash"):
        checked(p,"0"*64)
    with pytest.raises(ValueError,match="parameters"):
        event_net(dict(version="public-event-2", history=True, source="src",
                       data=DATA,
                       species={"start":1},events={"move:surf":1},
                       weights={"offset":[float("inf")]}),"src")


def test_balanced_cells_and_unsupported_native():
    config = RunConfig(**json.loads((ROOT/"configs/competitive.json").read_text()))
    plans = list(cells(config))
    assert len(plans)==6
    assert set(p.agent_a for p in plans)==set(NAMES)
    assert len({(p.teams[0],p.seed,p.timeout,p.battles) for p in plans})==1
    slots = [(teams["a"],teams["b"],side) for teams,side in
             (scheduled_match(i,4) for i in range(24))]
    assert len(set(slots)) == 24
    assert not metamon()["admitted"]
    with pytest.raises(ValueError):
        replace(config,agent_b="EmeraldKaizo").validate()
    with pytest.raises(ValueError):
        list(cells(replace(config,battles=23)))


def test_incomplete_and_swapped_accounting(tmp_path):
    config = dict(battles=1, teams=["x","y"])
    cap = dict(match=0,status="truncated",winner=None,team_indices={"a":0,"b":1},challenger="a")
    assert audit_schedule(tmp_path,config,[cap],[],[])["verified_terminals"] == 0
    for bad in (dict(cap,winner="b"),dict(cap,challenger="b")):
        with pytest.raises(ValueError):
            audit_schedule(tmp_path,config,[bad],[],[])
