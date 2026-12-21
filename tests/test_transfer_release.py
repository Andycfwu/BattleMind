"""Verify the public Phase 8 release without a server or local models."""
import hashlib
import json
from xml.etree import ElementTree

import pytest

from diagnostics.live_results import ARMS, PUBLIC, report
from diagnostics.plot_transfer import chart


def test_evidence():
    for filename, expected in {
        "schedule.json": "9a9375f6e5b2368bea9769aaad7c386167bb865e711ad900ae8a772a34848f46",
        "summary.json": "65eaa34ad32910bdd346d9327cea7daa8bc8f6990eeba49155896b76ca772ec1",
        "scores.svg": "2e29ad06df0891a93c073440a1f8281f4d48b6e7c44ba8cb1fa3f0865b814901",
    }.items():
        assert hashlib.sha256((PUBLIC/filename).read_bytes()).hexdigest() == expected
    rows = json.loads((PUBLIC/"schedule.json").read_bytes())
    stats = json.loads((PUBLIC/"summary.json").read_bytes())
    assert len(rows) == stats["ledger"]["scored"] == 288
    assert stats["parity"]["actions"] == 4606
    assert stats["audit"]["attempts_and_roles"]["attempts"] == 22092
    assert sum(stats["audit"]["changes"].values()) == stats["decisions"][ARMS[2]]["vs_half"] == 82
    assert not stats["confirm"]
    rebuilt = report(rows)
    assert rebuilt["overall"] == stats["overall"] and rebuilt["breakdown"] == stats["breakdown"]
    for key, comparison in rebuilt["contrasts"].items():
        assert comparison["matched"] == 96 and not comparison["clears"]
        for field in ("difference", "interval", "missing_bounds"):
            assert comparison[field] == pytest.approx(stats["contrasts"][key][field], abs=1e-12)
    assert chart(rows) == (PUBLIC/"scores.svg").read_text("utf8")
    ElementTree.fromstring(chart(rows))
