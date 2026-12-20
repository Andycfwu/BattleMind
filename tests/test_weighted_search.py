from collections import defaultdict
from copy import deepcopy

import pytest

pytest.importorskip("torch")
pytest.importorskip("orjson")

from battlemind.planning import adaptive
from diagnostics.weighted_probe import run, select
from diagnostics.weighted_results import ARMS, METRICS, ORDER, blocks, report
from diagnostics.weighted_search import branches, categorical, compare


def menu(s):
    return {"switch:2": s/4, "switch:3": 3*s/4, "move:a": 1-s}


@pytest.mark.parametrize("n,s,k", [(2, .01, 1), (3, .1, 1), (3, .5, 1), (3, .85, 2)])
def test_exact_budget_rare_branch_and_uniform_world_coverage(n, s, k):
    menus = [menu(s)]*n
    draws = branches(menus, .81, .11)
    assert sorted(d.index for d in draws) == list(range(n))
    switches = [d for d in draws if d.reply.startswith("switch:")]
    assert len(switches) == k
    assert sum(d.weight for d in switches) == pytest.approx(s)
    assert sum(d.weight for d in draws) == pytest.approx(1)
    assert branches(menus, .81, .11) == draws


def test_unequal_masked_support_integrates_original_world_action_measure():
    # A naive uniform choice of world within a branch gets these masses wrong.
    menus = [menu(.25), menu(.75)]
    actual = defaultdict(float)
    for i in range(4):
        for j in range(4):
            for d in branches(menus, (i+.5)/4, (j+.5)/4):
                actual[d.index, d.reply] += d.weight/16
    assert actual == pytest.approx({(i, a): p/2 for i, q in enumerate(menus) for a, p in q.items()})


def test_conditional_support_and_cdf_boundary():
    assert categorical([("absent", 0), ("a", .25), ("b", .75)], .25) == "b"
    assert branches([menu(0)]*3, .5, .5) == ()
    for draw in branches([menu(0), menu(1)], .36, .3):
        assert draw.reply.startswith("switch:") == (draw.index == 1)
    for bad in ({"move:a": float("nan")}, {"move:a": .8}, {"wrong": 1.}):
        with pytest.raises(ValueError):
            branches([menu(.3), bad], .2, .3)


def test_paired_downside_before_weighting_and_clip():
    actions, scores = ["a", "b"], {"a": .6, "b": .56, "outside": .4}
    values = [.8, .2, .4, .5]
    means, risks, adjusted, neutral = compare(actions, values, scores, .25, [.1, .9])
    assert means == pytest.approx({"a": .44, "b": .47})
    assert risks == pytest.approx({"a": 0, "b": .06})
    assert adjusted == pytest.approx({"a": .6, "b": .62, "outside": .4})
    assert neutral == "b"
    assert compare(actions, values, scores, .25, [.5, .5]) == adaptive.compare_worlds(
        actions, values, scores, .25)


@pytest.mark.parametrize("weights", [[.2, .3], [1.], [float("inf"), 0], [-.1, 1.1]])
def test_invalid_weights_fail_closed(weights):
    with pytest.raises(ValueError):
        compare(["a", "b"], [.2]*4, {"a": 0, "b": 0}, .2, weights)


def test_selection_excludes_old_probe_and_ignores_private_fields():
    rows = [dict(match=0, player=side, decision_id=str(i)) for i in range(6) for side in "ab"]
    excluded = {("run:0", "1"), ("run:0", "4")}
    def keys(records):
        return [(r["decision_id"], r["player"]) for _, r in select(records, "run", excluded)]
    ids = keys(rows)
    assert set(ids) == {(str(i), "a") for i in (0, 2, 3, 5)}
    assert ids == keys([dict(r, result="b", commitment="different") for r in reversed(rows)])


def test_paired_whole_block_report_weights_games_and_rejects_missing_data():
    rows = []
    for key in ORDER:
        for game, n in enumerate([4, 1]):
            metrics = {a: dict.fromkeys(METRICS, float(a == ARMS[0] and game == 0)) for a in ARMS}
            rows.extend([dict(block=key, game=game, metrics=metrics)]*n)
    data = blocks(rows)
    summary = report(data)
    assert summary["games"] == 180 and summary["positions"] == 450
    assert summary["paired95"]["mse"] == summary["synchronized95"]["mse"] == [-.5, -.5]
    with pytest.raises(ValueError):
        report(data[1:])
    bad = deepcopy(data)
    bad[0]["sums"][0][1] = float("nan")
    with pytest.raises(ValueError):
        report(bad)


def test_refuse_to_resume(tmp_path):
    with pytest.raises(FileExistsError):
        run(tmp_path)
    assert not list(tmp_path.iterdir())
