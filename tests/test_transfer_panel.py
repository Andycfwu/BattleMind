from itertools import product

import pytest

from diagnostics.transfer_results import report, ARMS, FOES, PACKS


def slots():
    return [dict(agent=a, pack=p, opponent=f, match=i, result="a" if a == ARMS[1] else "draw")
            for a, p, f, i in product(ARMS, PACKS, FOES, range(24))]


def test_crossed_slots_and_paired_draws():
    data = slots()
    for r in data:
        if r["match"] < 12 and r["agent"] == ARMS[1]:
            r["result"] = "b"
    stats = report(data)
    assert len(stats["groups"]) == 4
    assert stats["groups"]["transfer_new"]["matched"] == 48
    assert stats["shifts"]["opponents"]["interval"] == [0, 0]
    assert stats["groups"]["transfer_new"]["interval"][0] < 0
    assert stats["shifts"]["teams"]["interval"][1] > 0
    assert not stats["promising"]


def test_caps_and_invalid_schedule():
    data = slots()
    data[-1]["result"] = "truncated"
    test = report(data)["groups"]["transfer_new"]
    assert test["matched"] == 47 and test["arms"]["search-7d"]["wins"] == 47
    assert test["bounds"][0] == pytest.approx(47/48-.5)
    for invalid in (data[:-1], [data[0], *data[:-1]], [*data[1:], dict(data[0], result="timeout")]):
        with pytest.raises(ValueError):
            report(invalid)


def test_frozen_adapter_and_limits(monkeypatch):
    pytest.importorskip("torch")
    pytest.importorskip("orjson")
    from battlemind import runner, competitive
    from diagnostics import transfer_collect as job
    from diagnostics.transfer_panel import registered, schedule
    prior = runner.RESERVED, runner.NEURAL_NAMES, competitive.Agent, competitive.load_models
    with registered():
        cells = list(schedule())
        assert {(p, f, c.agent_a) for _, p, f, c in cells} == set(product(PACKS, FOES, ARMS))
        assert sum(c.battles for _, _, _, c in cells) == job.GAMES == 384
        for _, _, f, c in cells:
            assert c.concurrency == 1 and c.port == 8000 and c.seed == 8300
            with pytest.raises(TypeError):
                runner.make_policy(f, 0).choose({})
    assert prior == (runner.RESERVED, runner.NEURAL_NAMES, competitive.Agent, competitive.load_models)
    monkeypatch.setattr(job, "monotonic", lambda: 100)
    job.guard(383, 176, 75)
    for n, end in [(384, 300), (383, 175)]:
        with pytest.raises(RuntimeError):
            job.guard(n, end, 75)


def test_public_report_rebuild_and_game_alignment():
    from diagnostics.transfer_results import PUBLIC
    import hashlib
    import json
    def read(name):
        return json.loads((PUBLIC/name).read_bytes())

    for name, value in read("sources.json")["exports"].items():
        assert hashlib.sha256((PUBLIC/name).read_bytes()).hexdigest() == value
    rebuilt = report(read("schedule.json"))
    metrics = read("metrics.json")
    assert all(metrics[k] == v for k, v in rebuilt.items())
    for study in ("8B", "8C"):
        rows = read(study+"-games.json")
        totals = read(study+".json")["outcomes"]["all"]
        assert len(rows) == totals["games"]
        for key in ("wave_added", "late", "changed", "passed_finish", "decisions"):
            assert sum(x[key] for x in rows) == totals[key]
        assert all(x["same_half"] <= x["statused"] for x in rows if "statused" in x)
