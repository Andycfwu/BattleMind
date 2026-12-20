from dataclasses import asdict, replace
import json

import pytest

from battlemind.action_data import Example, check_split, public_events, validate_row
from battlemind.action_features import encode_menu, category
from battlemind.adapter import snapshot_request
from battlemind.labels import snapshot_hash
from battlemind.schema import PublicEvent


@pytest.fixture
def example(turn_request, tracker):
    obs, mapping = snapshot_request(turn_request, 1, tracker)
    data = json.loads(json.dumps(asdict(obs)))
    row = dict(match=0, player="a", decision_id="m0:a:r7", observation=data,
               snapshot_sha256=snapshot_hash(data), chosen_action="move:psychic",
               command=mapping["move:psychic"], legal_mapping=mapping)
    label = dict(match=0, player="a", decision_id="m0:a:r7", request_id=7,
                 snapshot_sha256=row["snapshot_sha256"], commit_status="verified")
    return row, label, data["public_history"].copy()


def test_no_future_or_metadata(example):
    row, label, history = example
    menu = encode_menu(validate_row(row, label, history))
    suffix = [dict(turn=1, actor="opponent:1", kind="move", values=["surf"])]
    altered = dict(row, winner="b", opponent_team="hidden", action_scores=[123], policy="other",
                   chosen_action="move:recover", command=row["legal_mapping"]["move:recover"])
    assert encode_menu(validate_row(altered, label, history + suffix)) == menu
    with pytest.raises(ValueError):
        encode_menu(altered)
    row["observation"]["public_history"] += suffix
    label["snapshot_sha256"] = row["snapshot_sha256"] = snapshot_hash(row["observation"])
    with pytest.raises(ValueError, match="prefix"):
        validate_row(row, label, history + suffix)


def test_backfilled_opponent_move_rejected(example):
    row, label, history = example
    row["observation"]["opponent_revealed"][0]["moves"] = ["surf"]
    row["snapshot_sha256"] = label["snapshot_sha256"] = snapshot_hash(row["observation"])
    with pytest.raises(ValueError, match="reveal"):
        validate_row(row, label, history)


@pytest.mark.parametrize("change", [dict(request_id=8), dict(match=1), dict(player="b"),
                                     dict(snapshot_sha256="other"), dict(commit_status="unknown")])
def test_mismatched_target(example, change):
    row, label, history = example
    with pytest.raises(ValueError):
        validate_row(row, dict(label, **change), history)


def test_stale_unchosen_mapping(example):
    row, label, history = example
    row["legal_mapping"]["move:recover"] = "/choose move 2|6"
    with pytest.raises(ValueError, match="Stale"):
        validate_row(row, label, history)


def test_battle_keys():
    splits = {str(i): "development_fit" if i < 108 else "development_check" for i in range(144)}
    check_split(splits, list(splits))
    for keys in ([*splits, "0"], list(splits)[1:], [*list(splits)[1:], "new"]):
        with pytest.raises(ValueError):
            check_split(splits, keys)


def test_slot_and_menu_invariance_unknowns(example):
    obs = validate_row(*example)
    menus = encode_menu(obs)
    modified = replace(obs, request_id=777, own_team=obs.own_team[::-1],
                       legal_actions=obs.legal_actions[::-1])
    assert encode_menu(modified) == menus[::-1]
    reserve = replace(obs.own_team[1], slot=3)
    modified = replace(obs, own_team=(obs.own_team[0], reserve),
                       legal_actions=(*obs.legal_actions[:2], replace(obs.legal_actions[2], team_slot=3, id="switch:3")))
    assert encode_menu(modified)[-1].values == menus[-1].values
    missing = replace(obs, opponent_revealed=())
    assert dict(encode_menu(missing)[0].values)["matchup_unknown"] == 1
    with pytest.raises(ValueError, match="duplicate"):
        encode_menu(replace(obs, legal_actions=obs.legal_actions * 2))


def test_engine_and_forced(turn_request, tracker):
    turn_request["active"][0]["moves"] = [{"move":"Fight"}]
    obs, _ = snapshot_request(turn_request, 1, tracker)
    assert category(obs) == "engine"
    assert [a.token for a in encode_menu(obs)] == ["engine:fight", "switch:tauros"]
    turn_request["forceSwitch"] = [True]
    turn_request["side"]["pokemon"].append(dict(turn_request["side"]["pokemon"][1],
                                                 ident="p1: C", details="Jynx"))
    obs, _ = snapshot_request(turn_request, 1, tracker)
    assert category(obs) == "forced"
    assert [a.id for a in encode_menu(obs)] == ["switch:2", "switch:3"]
    assert category(replace(obs, legal_actions=obs.legal_actions[:1])) == "singleton"


def test_announcement_projection():
    def event(kind, value):
        return dict(turn=2, actor="opponent:1", kind=kind, values=[value, "private hp"])
    events = [event("move","surf"),event("faint",""),event("switch","jynx")]
    assert public_events(events) == {(2,"opponent",False): "move:surf", (2,"opponent",True): "forced:jynx"}
    assert not public_events([event("cant","slp")])
    assert public_events(events[:1]*2)[2,"opponent",False] == "ambiguous"
    assert public_events(events[2:])[2,"opponent",False] == "switch:jynx"


def test_snapshot_frozen_and_hidden_turn_suffix(example):
    obs = validate_row(*example)
    with pytest.raises(AttributeError):
        obs.turn = 100
    later = replace(obs, public_history=obs.public_history + (PublicEvent(3,"switch","own:2",()),))
    assert encode_menu(obs) == encode_menu(later)


def test_linear_no_check_leakage_or_padding(example, tmp_path):
    torch = pytest.importorskip("torch")
    from battlemind.action_baselines import (Menus, controls, fit_linear, weights, restore,
                                            INVENTORY, VERSION, sha256, save, run)
    torch.set_num_threads(1)
    item = Example("game", "id", "a", "development_fit", "private", 1, "ordinary",
                   "sha", encode_menu(validate_row(*example)), 0)
    other = replace(item, key="other", candidates=item.candidates[:2])
    fit = [item, other]
    assert weights([item,item,other]).tolist() == [.25,.25,.5]
    vocab, rates = controls(fit)
    assert rates["move:psychic"] == .75
    train = Menus(fit, vocab)
    unseen = replace(item.candidates[0], values=(("check-only", 99.),))
    check = replace(item, key="check", partition="development_check", candidates=(unseen, *item.candidates[1:]))
    with pytest.raises(ValueError):
        controls([*fit, check])
    valid = Menus([check], vocab)
    assert not valid.x[0].any()
    with pytest.raises(ValueError):
        fit_linear(train, Menus([replace(check, key="game")], vocab))
    best, models = fit_linear(train, valid)
    _, changed = fit_linear(train, Menus([replace(check,target=1)], vocab))
    assert [m["coefficients"] for m in models] == [m["coefficients"] for m in changed]
    prob = train.predictions(train.x @ torch.tensor(best["coefficients"], dtype=torch.float64))
    assert prob[1,2] == 0 and prob[1,0] > prob[1,1]
    path = tmp_path/"bad.json"
    save(path, dict(schema=VERSION, inventory=INVENTORY, vocabulary=vocab, coefficients=[],
                    frequency=rates, l2=.01))
    with pytest.raises(ValueError):
        restore(path,sha256(path))
    with pytest.raises(FileExistsError):
        run(tmp_path)


def test_menu_permutation_and_metadata_do_not_change_scores(example):
    pytest.importorskip("torch")
    import numpy as np
    from battlemind.action_baselines import Menus, controls, predict
    menu = encode_menu(validate_row(*example))
    row = Example("game", "decision", "a", "development_fit", "bot", 1,
                  "ordinary", "digest", menu, 0)
    vocab, rates = controls([row])
    other = replace(row, policy="different", key="other", side="b", decision="unknown",
                    digest="unseen", target=1, candidates=menu[::-1])
    model = dict(frequency=rates, coefficients=[i/10 for i in range(len(vocab))])
    for probs in predict(Menus([row, other], vocab), model).values():
        assert np.allclose(probs[0], probs[1, ::-1])


def test_recovery_never_uses_later_turn_as_replacement():
    events = public_events([dict(turn=1, actor="own:1", kind="cant", values=["par"]),
                            dict(turn=2, actor="own:1", kind="move", values=["psychic"])])
    assert (1, "own", False) not in events
    assert events[2, "own", False] == "move:psychic"


def test_retained_export_if_available():
    from pathlib import Path
    import runpy
    root = Path(__file__).resolve().parents[1]
    path = root / "runs/action-phase3a-1"
    if not path.exists():
        pytest.skip("Requires ignored local Phase 3A artifacts")
    audit = runpy.run_path(str(root / "diagnostics/action_replay.py"))["replay"](path)
    assert audit["battles"] == 144 and audit["decisions"] == 9599
    assert sum(audit["overlap"].values()) == 1966
