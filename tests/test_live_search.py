"""Offline Phase 8 checks. Never dispatch a game."""
from itertools import product
from types import SimpleNamespace

import pytest

from diagnostics.live_results import ARMS, FOES, PACKS, report


def test_venv_child_recognizes_only_expected_supervisor():
    import os
    import subprocess
    import sys
    code = ("from diagnostics.live_budget import launched_by; "
            f"assert launched_by({os.getpid()}) and not launched_by(-1)")
    subprocess.run([sys.executable, "-B", "-c", code], timeout=15, check=True)


def rows():
    return [dict(agent=arm, pack=p, opponent=f, match=i, result="draw")
            for arm, p, f, i in product(ARMS, PACKS, FOES, range(24))]


def test_paired_bounds_and_caps():
    data = rows()
    data[0]["result"] = "truncated"
    data[96]["result"] = "clause_mismatch"
    data[-1]["result"] = "a"
    result = report(data)
    pair = result["contrasts"]["search-7d minus search-half"]
    assert pair["matched"] == 95 and pair["difference"] == pytest.approx(.5/95)
    assert pair["missing_bounds"] == pytest.approx([0, 1/96])
    assert not pair["clears"]
    assert result["overall"]["neural-tactical"]["draws"] == 95
    assert result["overall"]["search-half"]["scored"] == 95
    assert result["overall"]["search-7d"]["wins"] == 1


def test_missing_and_duplicate_slots():
    data = rows()
    for bad in (data[:-1], data+[data[0]], [dict(data[0], result="crash"), *data[1:]]):
        with pytest.raises(ValueError):
            report(bad)


def test_synchronized_matchups():
    data = rows()
    for row in data:
        if row["agent"] == "search-7d":
            row["result"] = "a" if row["match"] < 12 else "b"
    pair = report(data)["contrasts"]["search-7d minus search-half"]
    assert pair["difference"] == 0
    assert pair["interval"] == pytest.approx([-.25, .25])


def test_registration_schedule_and_guard(monkeypatch):
    pytest.importorskip("torch")
    pytest.importorskip("orjson")
    from battlemind import competitive, runner
    from diagnostics import live_compare as live
    from diagnostics.live_search import registered
    old = competitive.Agent, competitive.load_models, runner.NEURAL_NAMES
    with pytest.raises(RuntimeError, match="Nested"), registered():
        frozen = live.cells()
        assert len(frozen) == 12 and sum(cfg.battles for _, _, _, cfg in frozen) == 288
        assert frozen[0][-1].agent_a == "search-7d"
        for _, _, _, cfg in frozen:
            assert (cfg.seed, cfg.port, cfg.timeout, cfg.concurrency) == (8100, 8000, 60, 1)
        with pytest.raises(ValueError):
            competitive.load_models(["search-7d", "search-half"])
        with registered():
            pytest.fail()
    assert old == (competitive.Agent, competitive.load_models, runner.NEURAL_NAMES)
    monkeypatch.setattr(live, "monotonic", lambda: 100)
    live.guard(287, 176, 75)
    for n, end in [(288, 176), (287, 175)]:
        with pytest.raises(RuntimeError):
            live.guard(n, end, 75)


def test_one_turn_and_protected_scoring():
    pytest.importorskip("torch")
    pytest.importorskip("orjson")
    from diagnostics.live_search import HALF, VALUE, correct
    d = SimpleNamespace(chosen_action="b", budget="light", route="plan-adaptive",
                        planning=SimpleNamespace(tactical="a", backed={"a": .2, "b": .3}),
                        signal=SimpleNamespace(entropy=0.), downside={"b": 0.},
                        tactical_scores={"a": .4, "b": .1}, base={}, scores={"a": .4, "b": .5},
                        probabilities={}, unpenalized="b")
    assert correct(d, HALF, None).chosen_action == "a"
    choice = correct(d, VALUE, [.2, .3])
    assert choice.chosen_action == "b" and choice.half_choice == "a"
    for values in (None, [.2], [float("nan"), .1]):
        with pytest.raises(ValueError):
            correct(d, VALUE, values)
    for d.budget in ("direct", "deep"):
        assert correct(d, VALUE, None).chosen_action == "b"
        with pytest.raises(ValueError):
            correct(d, VALUE, [.2, .3])
        assert correct(d, HALF, None).scores == d.scores
