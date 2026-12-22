"""Portable throughput gate tests. No private weights, torch or games."""
import pytest

from diagnostics.reports.throughput import PUBLIC, read, summarize


def test_cost_gate_matches_published_measurements():
    data = read(PUBLIC)
    r = summarize(data)
    assert r["maximum"] == 12270/(1.2*256)
    assert r["live"]["verified"] == r["live"]["a"]+r["live"]["b"]
    assert r["offline"]["base"]["audit"] > r["offline"]["fast"]["audit"]
    assert r["gates"]["time"] == (sum(c["seconds"] for c in data["blocks"])/8<=r["maximum"])
    data["gates"]["time"] = not r["gates"]["time"]
    with pytest.raises(ValueError):
        summarize(data)


@pytest.mark.parametrize("field", ["verified","terminals","hits","audit","seconds"])
def test_corrupt_cost_or_coverage_fails_closed(field):
    data = read(PUBLIC)
    data["blocks"][0][field] = -1
    with pytest.raises(ValueError):
        summarize(data)
