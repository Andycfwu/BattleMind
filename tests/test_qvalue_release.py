"""Portable Phase 7D results can be checked without weights, PyTorch or Showdown."""
import hashlib
import json

import pytest

from diagnostics.qvalue_results import PUBLIC, checks, paired


def test_release_and_decision_criteria():
    expected = dict(blocks="a5d1e6914b2ed343a19ada0edbf28f3bc3461f38384c5da3ebf4c43fdaaf22b6",
                    summary="632714c0be55adbc7b3d7ccce072921686406894ae6edec8e72a9cad5b739082",
                    training="5c814f2f2316296a3f10d6a746b9404a32c4359c653fc757af10f1f7bc07eb35")
    files = {}
    for name, digest in expected.items():
        raw = (PUBLIC/(name+".json")).read_bytes()
        assert hashlib.sha256(raw).hexdigest() == digest
        files[name] = json.loads(raw)
    summary, training = files["summary"], files["training"]
    comparisons = paired(files["blocks"])
    assert checks(summary, comparisons) == summary["checks"]
    assert {k for k, v in summary["checks"].items() if not v} == {
        "agreement", "regret_vs_sampled", "regret_vs_half"}
    assert training["selected"] == min(training["history"], key=lambda r: r["validation"])["epoch"]
    assert training["data"] == summary["training"]
    for arm, comparison in comparisons.items():
        for key in ("difference", "control", "hybrid", "paired95", "synchronized95"):
            for metric, value in comparison[key].items():
                assert value == pytest.approx(summary["comparison"][arm][key][metric], abs=1e-12)
    main = comparisons["sampled"]
    assert main["positions"] == 508 and main["paired95"]["mse"][1] < 0
    assert main["paired95"]["regret"][0] < 0 < main["paired95"]["regret"][1]
    assert sum(summary["favored"].values()) == summary["changed"] == 37
    assert summary["nodes"] == {"hybrid": 3550, "sampled": 3550}
