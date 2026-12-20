from io import StringIO
import csv

import numpy as np
import pytest

from diagnostics.phase7_results import (FIELDS, METRICS, MODELS, ORDER, PANEL, averages, gate, intervals,
                                         load_blocks, population, report, row_weights)


def replay():
    return dict(requests=2500, changes=25, searched=1000,
                by_reference={k: dict(requests=500, searched=200, changes=5) for k in PANEL["opponents"]})


def fixture():
    rows = []
    for pack, ref, pair in ORDER:
        sums = []
        for name in MODELS:
            sums.extend([.1 if name == "public" else .2, .4, 3., 2., 2., .3])
        rows.append([pack, ref, pair, 4, 4, 80, 4, .2] + sums)
    return rows


def stream(rows):
    f = StringIO()
    csv.writer(f).writerows([FIELDS, *rows])
    f.seek(0)
    return f


def test_block_estimates_are_paired_and_game_weighted():
    rows = fixture()
    r = report(stream(rows), replay())
    assert r["overall"]["games"] == 360 and r["overall"]["switches"] == 360
    assert r["overall"]["models"]["public"]["switch_brier"] == pytest.approx(.025)
    assert r["public_minus"]["adaptive"]["switch_brier"]["interval_95"] == pytest.approx([-.025]*2)
    assert r["decision"]["ready"]
    # A much longer game adds decisions, without giving its stratum extra influence.
    rows[0][5] += 1100
    assert averages(load_blocks(stream(rows)))["observed"] == pytest.approx(.05)
    rows[0][3:8] = [3, 3, 70, 2, .1]
    assert averages(load_blocks(stream(rows)))["games"] == 359


def test_paired_resampling_respects_strata_and_shared_pairs():
    for sync in (False, True):
        weights = row_weights(np.random.default_rng(64), 64, sync).reshape(64, 3, 5, 6)
        assert (weights.sum(3) == 6).all()
        assert bool((weights[:, :, 0] == weights[:, :, 1]).all()) == sync
    blocks = load_blocks(stream(fixture()))
    blocks[0, -len(METRICS)] = .32
    base = intervals(blocks)
    assert base == intervals(blocks)
    assert base["adaptive"]["switch_brier"]["interval_95"][0] < base["adaptive"]["switch_brier"]["interval_95"][1]


def test_reject_duplicate_missing_nonfinite_or_overcounted_blocks():
    rows = fixture()
    for subset in (rows[:-1], rows + [rows[0]]):
        with pytest.raises(ValueError):
            load_blocks(stream(subset))
    for pos, value in ((3, 5), (6, 100), (-1, "nan"), (-2, -1), (-3, "inf")):
        rows = fixture()
        rows[0][pos] = value
        with pytest.raises(ValueError):
            load_blocks(stream(rows))


def test_no_promotion_if_only_a_forecast_win_or_one_reference():
    p = replay()
    p["changes"] = 20
    p["by_reference"][PANEL["opponents"][0]]["changes"] = 0
    result = report(stream(fixture()), p)
    assert not result["decision"]["ready"] and not result["decision"]["checks"]["action_rate"]
    assert not population(360, {"one": 700})["diverse"]
    assert not population(356, {"a": 30, "b": 30, "c": 30})["coverage"]
    deltas = result["public_minus"]
    deltas["adaptive"]["switch_brier"]["interval_95"][1] = 0.
    assert not gate(deltas, replay(), {"diverse": True, "coverage": True})["ready"]
    p["changes"] = 24
    with pytest.raises(ValueError):
        report(stream(fixture()), p)
