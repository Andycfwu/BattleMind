"""Phase 3E diagnostics use one observer's predecision records and its own labels."""
from dataclasses import asdict, replace
import json

import pytest

from battlemind.adapter import snapshot_request
from battlemind.battle_patterns import analyze_match
from battlemind.labels import snapshot_hash
from battlemind.schema import Health, LegalAction, PublicEvent

VOCAB = {"species:alakazam", "species:starmie", "species:tauros", "move:psychic", "move:recover"}


@pytest.fixture
def obs(turn_request, tracker):
    return snapshot_request(turn_request, 1, tracker)[0]


def record(obs, chosen, status="move_announced", *, verified=True, events=()):
    raw = json.loads(json.dumps(asdict(obs)))
    identity = dict(match=2, player="a", decision_id=f"m2:a:r{obs.request_id}",
                    snapshot_sha256=snapshot_hash(raw))
    probabilities = {a.id: float(a.id == chosen) for a in obs.legal_actions}
    policy = dict(chosen_action=chosen, route="neural", probabilities=probabilities, base=probabilities)
    row = dict(**identity, observation=raw, chosen_action=chosen, policy_evaluation=policy)
    label = dict(**identity, request_id=obs.request_id, turn=obs.turn,
                 genuine_switch_move_choice=verified and obs.request_kind == "move",
                 commit_status="verified" if verified else "unknown",
                 execution=dict(status=status, events=events))
    return row, label


def analyze(*records):
    rows, labels = zip(*records, strict=True)
    return analyze_match(list(rows), list(reversed(labels)), VOCAB)


def test_neural_confidence_disagreement_unknown_identity_and_stages(obs):
    late = replace(obs, turn=26, opponent_revealed=(replace(obs.opponent_revealed[0], species="jynx"),))
    row, label = record(late, "move:recover")
    row["policy_evaluation"].update(base={"move:psychic": .6, "move:recover": .3, "switch:2": .1},
        probabilities={"move:psychic": .35, "move:recover": .4, "switch:2": .25})
    label["committed_engine_choice"] = "private-should-never-appear"
    report = analyze((row, label))
    c = report["counts"]
    assert c["late_games"] == c["late_decisions"] == c["endgame_games"] == c["decisions"] == 1
    assert c["low_confidence"] == c["multi_choice"] == c["v2_disagreement"] == c["changed_vs_base"] == 1
    assert c["route_neural"] == c["ordinary_moves"] == c["unfamiliar_species"] == c["heal_at_full"] == 1
    assert "unfamiliar_move" not in c
    assert report["examples"]["heal_at_full"]["decision_id"] == row["decision_id"]
    text = json.dumps(report, allow_nan=False)
    assert "private" not in text and "AliasA" not in text and "secret-nickname" not in text
    c = analyze_match([row], [label], VOCAB - {"move:recover"})["counts"]
    assert c["unfamiliar_move"] == c["chose_unfamiliar_move"] == 1


def test_healing_and_finishing_flags_are_conditional(obs):
    user, reserve = obs.own_team
    foe = replace(obs.opponent_revealed[0], health=Health(19, 100, "public_scale"))
    low = replace(obs, own_team=(replace(user, health=Health(70, 313, "exact")), reserve),
                  opponent_revealed=(foe,))
    c = analyze(record(low, "move:psychic"))["counts"]
    assert c["healing_passed_low_hp"] == 1 and "low_foe_hp_passed_attack" not in c
    flags = analyze(record(low, "switch:2", "switch_observed"))["examples"]
    assert flags["low_foe_hp_passed_attack"]["displayed_hp"] == [19, 100]
    assert "hypothesis" in flags["low_foe_hp_passed_attack"]["interpretation"]
    bug = replace(low, own_team=(replace(user, health=Health(58, 313, "exact")), reserve))
    assert "healing_passed_low_hp" not in analyze(record(bug, "move:psychic"))["counts"]
    assert analyze(record(bug, "move:recover"))["counts"]["heal_recovery_bug"] == 1


def test_two_verified_switches_but_no_repetition_after_forced_or_unknown(obs):
    first = record(obs, "switch:2", "switch_observed")
    user, reserve = obs.own_team
    second = replace(obs, turn=2, request_id=8,
        own_team=(replace(user, active=False), replace(reserve, active=True)),
        legal_actions=(LegalAction("move:bodyslam", "move", "bodyslam", base_power=85),
                       LegalAction("switch:1", "switch", team_slot=1)))
    following = record(second, "switch:1", "switch_observed")
    c = analyze(first, following)["counts"]
    assert c["ordinary_switches"] == 2 and c["repeated_switches"] == 1
    forced = replace(second, request_kind="forced_switch", legal_actions=second.legal_actions[1:])
    c = analyze(first, record(forced, "switch:1", "switch_observed"))["counts"]
    assert c["forced_replacements"] == c["ordinary_switches"] == c["multi_choice"] == 1
    assert "repeated_switches" not in c
    c = analyze(first, record(second, "switch:1", "unknown", verified=False))["counts"]
    assert c["unknown_commitment"] == 1 and "repeated_switches" not in c


def test_status_prevention_requires_public_reason_and_viable_switch(obs):
    user, reserve = obs.own_team
    frozen = replace(obs, own_team=(replace(user, status="frz"), reserve),
        legal_actions=(LegalAction("engine:fight", "engine", "fight"), obs.legal_actions[-1]))
    blocked = record(frozen, "engine:fight", "prevented_or_engine_wait",
                     events=[dict(kind="cant", actor="own:1", values=["frz"])])
    c = analyze(blocked)["counts"]
    assert c["engine_choices"] == c["stayed_disabled"] == c["status_prevented"] == 1
    alone = replace(frozen, own_team=(frozen.own_team[0], replace(reserve, status="slp")))
    c = analyze(record(alone, "engine:fight", "prevented_or_engine_wait",
                       events=[dict(kind="cant", actor="own:1", values=["recharge"])]))["counts"]
    assert "stayed_disabled" not in c and "status_prevented" not in c


def test_verified_public_windows_do_not_fill_unknown_or_last_decision(obs):
    move = PublicEvent(1, "move", "own:1", ("psychic",))
    second = replace(obs, turn=2, request_id=8, public_history=obs.public_history + (move,))
    third = replace(obs, turn=3, request_id=9, public_history=second.public_history + (replace(move, turn=2),))
    first = record(obs, "move:psychic")
    middle = record(second, "move:psychic")
    c = analyze(first, middle, record(third, "move:psychic"))["counts"]
    assert c["attack_no_damage"] == c["announced_attack_windows"] == 2
    assert c["repeated_no_damage"] == 1
    assert "repeated_no_damage" not in analyze(first, middle)["counts"]
    damaged = replace(third, public_history=third.public_history +
                      (PublicEvent(2, "-damage", "opponent:1", ("92/100",)),))
    assert "repeated_no_damage" not in analyze(first, middle, record(damaged, "move:psychic"))["counts"]
    unknown = record(second, "move:psychic", "unknown", verified=False)
    c = analyze(first, unknown, record(third, "move:psychic", "unknown", verified=False))["counts"]
    assert c["attack_no_damage"] == 1 and "repeated_no_damage" not in c


def test_faint_seen_before_forced_replacement_is_not_an_avoidable_ko_claim(obs):
    user, reserve = obs.own_team
    forced = replace(obs, request_id=8, request_kind="forced_switch", legal_actions=obs.legal_actions[-1:],
        own_team=(replace(user, status="fnt", health=Health(0, None, "fainted")), reserve),
        public_history=obs.public_history + (PublicEvent(1, "faint", "own:1", ()),))
    result = analyze(record(obs, "move:psychic", "not_announced"), record(forced, "switch:2", "switch_observed"))
    assert result["counts"]["faint_with_switch"] == 1
    assert "unknown" in result["examples"]["faint_with_switch"]["interpretation"]
    assert "attack_no_damage" not in result["counts"]


def test_reject_misjoins_and_missing_history(obs):
    row, label = record(obs, "move:psychic")
    with pytest.raises(ValueError, match="Mismatched"):
        analyze((row, {**label, "player": "b"}))
    with pytest.raises(ValueError, match="unique"):
        analyze_match([row], [], VOCAB)
    with pytest.raises(ValueError, match="histories"):
        analyze((row, label), record(replace(obs, turn=2, request_id=8, public_history=()), "move:recover"))
