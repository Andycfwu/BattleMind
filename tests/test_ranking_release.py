"""Portable evidence for the four Phase 7E methods."""
import hashlib
import json

import pytest

from diagnostics.ranking_results import ARMS, PUBLIC, checks, report


def test_portable_evidence():
    files = {}
    for name, expected in {
        "blocks": "d53789814f162adbad237b5644f62306c05647b20c085a1c6982e0530b1061c0",
        "summary": "17d1d3c6f82acfe9c596effa9853da08ce665fcb3869db96dcc1dea9399165e3",
        "training": "46a721c4a9b80e3ca465628f5f55f70d7e66f148d2e57b4208c0afbb695f6e2d",
    }.items():
        raw = (PUBLIC/(name+".json")).read_bytes()
        assert hashlib.sha256(raw).hexdigest() == expected
        files[name] = json.loads(raw)
    s, log = files["summary"], files["training"]
    assert log["selected"] == min(log["history"], key=lambda r: r["validation"])["epoch"]
    assert s["nodes"] == dict.fromkeys(ARMS, 3520)
    for group, name in (("all", "comparison"), ("close", "close")):
        computed = report(files["blocks"][group])
        for arm in ARMS:
            assert computed["means"][arm] == pytest.approx(s[name]["means"][arm])
        for k in ("paired95", "synchronized95"):
            for control in ARMS[:-1]:
                for metric, interval in computed[k][control].items():
                    assert interval == pytest.approx(s[name][k][control][metric], abs=1e-12)
    main = report(files["blocks"]["all"])
    assert checks(s, main) == s["checks"]
    assert s["checks"]["regret"] == dict(sampled=True, half=False, qvalue=False)
    assert s["matches"]["ranking"]-s["matches"]["qvalue"] == 1
    with pytest.raises(ValueError):
        report(files["blocks"]["all"][1:])
