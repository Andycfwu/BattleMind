"""Synthetic scoring and chronology only. No retained records are required."""
from collections import Counter
from copy import deepcopy
import json
from math import log
from types import SimpleNamespace

import pytest

pytest.importorskip("torch")
pytest.importorskip("orjson")
from diagnostics import belief_evaluation as evaluation

LABELS = frozenset({"icebeam", "recover", "surf", "thunderbolt"})
TABLE = SimpleNamespace(sets={"starmie": ((frozenset({"icebeam","recover"}), 2),)},
                        support={"starmie": tuple(LABELS)})


def uniform(table, actor, reveals, mode):
    names = set(table.support[actor]).difference(reveals)
    p = {m: .99/len(names) for m in names}
    return SimpleNamespace(probabilities={**p, "?": .01}, support=3)


def test_exact_fractional_labels_brier_calibration_and_ties():
    p = SimpleNamespace(probabilities={"z": .4, "?": .1, "a": .4, "b": .1}, support=0)
    scores = evaluation.score(p, frozenset({"a","b"}))
    assert scores[:5] == pytest.approx((-(log(.4)+log(.1))/2, 1+.34-.5, .5, 1., 1.))
    report = evaluation.summarize([(7, 7., 0., 0., (scores,)*3)])
    assert report["scored"] == 7
    result = report["conditional"]
    assert result["zero_support"] == 1 and result["unknown_mass"] == pytest.approx(.1)
    assert result["calibration"][2] == pytest.approx(dict(lower=.4, n=7, mass=1., predicted=.4, observed=.5))
    assert result["calibration"][0]["observed"] is None
    assert evaluation.score(p, frozenset({"missing"}))[0] == pytest.approx(-log(1e-12))


@pytest.mark.parametrize("mass", [.55, float("nan"), float("inf"), -1])
def test_reject_incompatible_marginal(mass):
    p = SimpleNamespace(probabilities={"a":mass, "?":1-mass}, support=3)
    with pytest.raises(ValueError):
        evaluation.score(p, frozenset({"a","b"}))


def test_masks_weight_reveal_count_equally_and_cluster_by_team():
    ev = evaluation.Evaluation(TABLE, uniform)
    for i in range(8):
        for _ in range(6):
            ev.masks("starmie", LABELS, [f"team/{i}"])
    report = ev.report()["groups"]
    assert report["overall"]["eligible"] == 720
    assert report["overall"]["unseen_target"] == pytest.approx(.5)
    assert report["overall"]["global"]["top1"] == pytest.approx((1/4+1/3+1/2+1)/4)
    assert [report[f"reveal/{r}"]["scored"] for r in range(4)] == [48, 192, 288, 192]
    assert not any(name.startswith("team/") for name in report)
    interval = evaluation.bootstrap(ev.groups, 100, 123)
    assert interval["clusters"] == 8
    assert all(bounds == [0.,0.] for bounds in interval["conditional_minus_frequency_95"].values())


def test_truth_only_affects_scoring_and_shared_abstention():
    calls = []

    def spy(table, actor, reveals, mode):
        calls.append((actor, reveals, mode))
        return uniform(table, actor, reveals, mode) if reveals else None

    ev = evaluation.Evaluation(TABLE, spy)
    ev.add("starmie", ("surf",), LABELS, [])
    ev.add("starmie", ("surf",), LABELS - {"icebeam"} | {"private"}, [])
    ev.add("starmie", (), LABELS, [])
    assert calls == [("starmie", seen, mode) for seen in (("surf",), ()) for mode in evaluation.MODES]
    result = ev.report()
    assert "private" not in str(result)
    assert result["groups"]["overall"]["abstentions"] == 1
    assert result["groups"]["reveal/1"]["unsupported_target"] == pytest.approx(1/6)
    assert "frequency" not in result["groups"]["reveal/0"]


def examples():
    first = dict(turn=1, request_id=1, request_kind="move",
                 public_history=[dict(kind="switch",actor="opponent:1",turn=0,values=["starmie"])],
                 opponent_revealed=[dict(slot=1, species="starmie", moves=[], moves_complete=False,
                                        hidden_moves=None, health=dict(current=100), active=True)])
    second = deepcopy(first)
    second.update(turn=2, request_id=2)
    second["opponent_revealed"][0]["moves"] = ["surf"]
    second["public_history"].append(dict(kind="move",actor="opponent:1",turn=1,values=["surf"]))
    return first, second


def test_first_public_window_only_and_forced_replacement_chronology():
    first, second = examples()
    third = deepcopy(second)
    third.update(request_id=3, request_kind="forced_switch")
    third["opponent_revealed"][0]["moves"].append("fight")
    third["public_history"].append(dict(kind="move",actor="opponent:1",turn=2,values=["fight"]))
    census = Counter()
    result = list(evaluation.windows([first,second,third],census))
    assert result == [("starmie",frozenset()), ("starmie",frozenset({"surf"}))]
    assert census == {"snapshots":3, "repeated":1}
    third["opponent_revealed"][0]["moves"].remove("surf")
    with pytest.raises(ValueError, match="nonpublic"):
        list(evaluation.windows([first,second,third],Counter()))


@pytest.mark.parametrize("mutation", ["private", "future", "out_of_order", "unannounced", "history"])
def test_chronology_and_privacy_guards(mutation):
    a, b = examples()
    if mutation == "private":
        b["opponent_revealed"][0]["hidden_moves"] = ["thunderbolt"]
    elif mutation == "future":
        b["public_history"][1]["turn"] = 2
    elif mutation == "out_of_order":
        b["request_id"] = 1
    elif mutation == "unannounced":
        b["opponent_revealed"][0]["moves"].append("recover")
    else:
        b["public_history"][0]["values"] = ["tauros"]
    with pytest.raises(ValueError):
        list(evaluation.windows([a,b],Counter()))


def test_completed_joins_use_only_public_a_inputs_and_skip_caps(tmp_path, monkeypatch):
    monkeypatch.setattr(evaluation, "HOME", tmp_path)
    runner = "0-original-v2-agent"
    path = tmp_path/"4c"
    (path/runner).mkdir(parents=True)
    audit = dict(ok=True, competition=dict(verified_terminals=1, excluded_clause_turn_mismatch=[]))
    (path/f"{runner}.json").write_text(json.dumps(dict(audit=audit)))
    (path/"hashes.json").write_text("{}")
    team = tmp_path/"team"
    team.write_text("synthetic fixture")
    monkeypatch.setattr(evaluation, "team", lambda _: {"starmie": LABELS})
    cfg = dict(agent_a="agent", agent_b="v2", teams=[str(team)], battles=2)
    frozen = dict(configs={runner:cfg}, source={str(team):evaluation.sha256(team)})
    games = [dict(match=i, key=f"run:{i}", engine="sha" if not i else None,
                  result="a" if not i else "truncated", agent="agent", opponent="v2", cycle=0, pack="original")
             for i in range(2)]
    monkeypatch.setattr(evaluation, "phase_records", lambda _: (frozen, games, {f"{runner}/run.json":"run"}))
    battles = [dict(match=0, winner="a", status="completed", decisions=3, team_indices={"b":0},
                    engine_record={"sha256":"sha"}),
               dict(match=1, winner=None, status="truncated", engine_record=None)]
    (path/runner/"battles.jsonl").write_text("\n".join(map(json.dumps, battles)))
    first, second = examples()
    truth = dict(turn=1, own_team=[dict(species="starmie", moves=sorted(LABELS), moves_complete=True)])
    rows = [dict(match=0, player=side, observation=obs, snapshot_sha256=evaluation.snapshot_hash(obs))
            for side, obs in (("a",first), ("b",truth), ("a",second))]
    rows.append(dict(match=1))
    (path/runner/"decisions.jsonl").write_text("\n".join(map(json.dumps, rows)))
    ev = evaluation.Evaluation(TABLE, uniform)
    monkeypatch.setattr(evaluation, "Evaluation", lambda _: ev)
    result = evaluation.live("4c", TABLE)
    assert result["census"] == dict(snapshots=2, verified_games=1, truncated=1)
    assert result["groups"]["agent/agent"]["scored"] == 2
    assert not any(m in str(result) for m in LABELS)
    games[0]["engine"] = "another"
    with pytest.raises(ValueError, match="identity"):
        evaluation.live("4c", TABLE)
