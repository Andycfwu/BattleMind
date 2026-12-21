import pytest

pytest.importorskip("torch")
pytest.importorskip("orjson")
from diagnostics.loss_patterns import TW, evidence, mechanism, rival, sample
from diagnostics.loss_review import quality


def test_paralysis_requires_verified_adjacent_event_same_turn_and_window():
    move = dict(turn=2, kind="move", actor="own:1", values=["thunderwave"])
    history = [move, dict(turn=2, kind="-status", actor="opponent:2", values=["par"])]
    label = dict(commit_status="verified", execution=dict(status="move_announced", events=[dict(move, index=0)]))
    assert evidence(label, history, 0, 2) == "announced_par"
    assert evidence(label, history, 0, 1) == "announced_no_confirmation"
    assert evidence(label, history, 1, 2) == "unknown"
    assert evidence(dict(label, commit_status="unknown"), history, 0, 2) == "unknown"
    for update in (dict(turn=3), dict(actor="own:2"), dict(values=["slp"])):
        assert evidence(label, [move, dict(history[1], **update)], 0, 2) == "announced_no_confirmation"


def test_rivals_are_paired_and_voluntary():
    lab = dict(commit_status="verified", genuine_switch_move_choice=True, observer_snapshot_sha256="abc",
               voluntary_switch_target=0)
    row, obs = dict(chosen_action=TW), dict(snapshot_sha256="abc")
    assert rival(row, lab, obs)["status"] == 1
    assert rival(row, lab, None)["skipped"] == 1
    assert rival(row, dict(lab, genuine_switch_move_choice=False), obs)["skipped"] == 1
    with pytest.raises(ValueError):
        rival(dict(chosen_action="switch:2"), lab, obs)


def test_wave_margin_can_flip_close_decision_only_with_learned_term():
    t = "move:surf"
    scores = {t: .5, TW: .25}
    d = dict(planning=dict(tactical=t, backed={t:.5, TW:.5625}), downside={TW:0.}, signal=dict(entropy=0.),
             tactical_scores=scores, action_values={t:.5, TW:.625}, scores={t:.5, TW:.625},
             half_choice=t, chosen_action=TW)
    h, u = mechanism(d)
    assert h[TW] < h[t] and u[TW] > u[t]
    with pytest.raises(ValueError):
        mechanism(dict(d, half_choice=TW))


def test_selection_is_deterministic_and_capped_per_study():
    pool = [dict(game=str(i//4), result="b", before="a", after="b", id=str(i)) for i in range(410)]
    pool.extend(dict(game=str(i//4), result="b" if i<8 else "a", before="a", after="a", id=f"x{i}")
                for i in range(12))
    picked = sample(pool)
    assert picked == sample(pool[::-1]) and len(picked) == 402
    assert {r["game"] for r in picked[400:]} == {"0","1"}


def test_reference_preference_does_not_imply_chosen_is_best():
    data = [dict(stable=True, reference="third", after="wave", regret_before=.5, regret_after=.2)]
    assert quality(data)["better"] == 1 and quality(data)["agrees"] == 0
    assert quality([]) == {"n":0}


def test_public_lead_ignores_same_turn_trades_and_terminal_faints():
    from diagnostics.review_endgames import trace
    events = [dict(turn=t, actor=actor, kind="faint") for t, actor in
              [(1, "own:1"), (1, "opponent:1"), (3, "opponent:2"), (6, "own:3"), (7, "opponent:4")]]
    assert trace(events) == dict(first_edge=1, peak=1, gap_by_five=1)
    assert trace(events[:3]) == dict(first_edge=None, peak=0, gap_by_five=None)
