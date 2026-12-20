"""Portable Phase 7C statistics require neither private logs nor a running engine."""
from hashlib import sha256
import json

import pytest

from diagnostics.weighted_results import RELEASE, report


def test_offline_block_export_and_budget():
    path = RELEASE.with_name("summary.json")
    assert sha256(RELEASE.read_bytes()).hexdigest() == "e5d4ca09ec1d40f32370e1aa934de222fd735e71345309435fbabfae07d82bae"
    assert sha256(path.read_bytes()).hexdigest() == "6e48669cdfae93803ce169e04faa17d2898bd2907fe6643ab3d532e2958d7f0a"
    summary = json.loads(path.read_bytes())
    paired = report(json.loads(RELEASE.read_bytes()))
    for key, value in paired.items():
        if isinstance(value, dict):
            for name, number in value.items():
                assert number == pytest.approx(summary["comparison"][key][name], abs=1e-12)
        else:
            assert value == summary["comparison"][key]
    assert sum(summary["routes"].values()) == summary["requests"] == 1440
    assert summary["worker_closed"] and summary["sampled"]["nodes"] == summary["weighted"]["nodes"] == 3622
    assert paired["positions"] == summary["routes"]["light"] + summary["routes"]["broad"]
    assert paired["paired95"]["mse"][0] > 0
    assert paired["paired95"]["agreement"][0] < 0 < paired["paired95"]["agreement"][1]
    assert summary["slices"]["absent"]["changed"] == 0
    rare = summary["slices"]["rare"]
    assert rare["weighted"]["switch_present"] == rare["requests"] > rare["sampled"]["switch_present"]
