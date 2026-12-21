"""Portable Phase 7F evidence. No private records or model dependencies."""
import hashlib
import json
import xml.etree.ElementTree as ET

import pytest

from diagnostics.decision_chart import chart
from diagnostics.decision_results import PUBLIC, ARMS, analyze


def test_released_benchmark():
    for filename, digest in {
        "summary.json": "ac4cb499a9fd412eb6ee9bd09d8ee22a51800256d8fd622bb4936ceb6fa0de3b",
        "blocks.json": "0f11af7a09c00a5ff3951b67bec804312c7671079abdfc97519debd1c2e372e3",
        "comparison.svg": "5a7f1adcd34205479e12a9db398859c94b3c769ba27faf257fbdb64857498e28",
    }.items():
        assert hashlib.sha256((PUBLIC/filename).read_bytes()).hexdigest() == digest
    summary = json.loads((PUBLIC/"summary.json").read_bytes())
    result = analyze(json.loads((PUBLIC/"blocks.json").read_bytes()), summary)
    assert result["checks"] == summary["checks"]
    assert [k for k, ok in result["checks"].items() if not ok] == ["agreement", "beats_qvalue"]
    assert not result["advance"] and result["regressions"] == []
    assert summary["nodes"] == dict.fromkeys(ARMS, 8558)
    assert summary["requests"] == 1406
    for name, size in (("main", 960), ("close", 535)):
        cohort = result[name]
        assert cohort["games"] == size and cohort["pairs"] == 12
        for a in ARMS:
            assert cohort["means"][a] == pytest.approx(summary[name]["means"][a])
        for key in ("pair95", "cycle95"):
            for a in ARMS[:-1]:
                for m, bounds in cohort[key][a].items():
                    assert bounds == pytest.approx(summary[name][key][a][m], abs=1e-12)
    assert chart(result) == (PUBLIC/"comparison.svg").read_text("utf8")
    ET.fromstring(chart(result))
