"""Aggregate-only checks, independent of local neural dependencies."""
import pytest

from diagnostics.reports.sim_speed import PUBLIC, read, summarize


def test_paired_simulation_cost_and_gate():
    data = read(PUBLIC)
    r = summarize(data)
    assert r["timing"]["warm"] < r["timing"]["fresh"]
    assert r["gate"]["maximum"]==12270/(1.2*256)
    assert r["gate"]["gates"]["time"] == (r["counts"]["seconds"]/8 <= r["gate"]["maximum"])
    data["gates"]["time"] = not data["gates"]["time"]
    with pytest.raises(ValueError):
        summarize(data)


@pytest.mark.parametrize("key",["verified","terminals","seconds","audit","a","roles"])
def test_missing_coverage(key):
    data = read(PUBLIC)
    data["cells"][4][key] = 0
    with pytest.raises(ValueError):
        summarize(data)


def test_stale_continuation_or_worker_failure():
    data = read(PUBLIC)
    data["simulation"][2]["nodes"] -= 1
    with pytest.raises(ValueError):
        summarize(data)
    data = read(PUBLIC)
    data["workers"]["play"]["exit"] = 1
    with pytest.raises(ValueError):
        summarize(data)
