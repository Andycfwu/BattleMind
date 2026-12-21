"""Recompute 8E from public aggregates without model files or battle clients."""
from hashlib import sha256
import json
from xml.etree import ElementTree

import numpy as np
import pytest

from diagnostics.endgame_results import PUBLIC, advance, portable, METHODS
from diagnostics.reports.plot_endgame import chart


def test_export_and_paired_statistics():
    for name,checksum in json.loads((PUBLIC/"hashes.json").read_bytes()).items():
        assert sha256((PUBLIC/name).read_bytes()).hexdigest()==checksum
    evidence = json.loads((PUBLIC/"summary.json").read_bytes())
    data = json.loads((PUBLIC/"blocks.json").read_bytes())
    assert advance(evidence["development"]) == data["advanced"] == evidence["gate"]["advanced"]
    assert evidence["ledger"]["requested"] == len(data["schedule"]) == evidence["gate"]["slots"]
    assert evidence["ledger"]["state"]=="ok"
    for name, result in portable(data).items():
        assert result == evidence["results"][name]

    for group,blocks in data["blocks"].items():
        actual = evidence["results"]["control"][group]
        assert sum(b["games"] for b in blocks)==actual["games"]
        assert sum(b["positions"] for b in blocks)==actual["positions"]
        support = [r for r in blocks if r["games"]]
        for m in METHODS:
            for metric in ("mean", "bias", "log_loss", "brier"):
                aggregate = np.average([b[m][metric] for b in support], weights=[b["games"] for b in support])
                assert aggregate==pytest.approx(actual[m][metric],abs=1e-12)
            assert evidence["calibration"][group][m]["delta"]==pytest.approx(actual[m]["bias"])
    rendered = chart(evidence)
    ElementTree.fromstring(rendered)
    assert rendered.encode() == (PUBLIC/"calibration.svg").read_bytes()


def test_study_integrity_and_control_totals():
    evidence = json.loads((PUBLIC/"summary.json").read_bytes())
    panel = evidence["results"]
    assert evidence["gate"]["checkpoint"]=="0b71949eca41814354b026cc43c57f1b8b13e94db1aa11983d7dddf50ff30077"
    assert evidence["spec"]==sha256((PUBLIC.parent/"PHASE-8E-PLAN.md").read_bytes()).hexdigest()
    for name, h in evidence["sources"].items():
        assert sha256((PUBLIC.parents[1]/name).read_bytes()).hexdigest()==h
    assert sum(f["test_games"] for f in evidence["folds"].values())==evidence["counts"]["games"]
    assert evidence["ledger"]["scored"] == sum(x["scored"] for x in panel["scores"].values())
    for k,v in evidence["breakdown"].items():
        for arm, totals in panel["scores"].items():
            for metric in ("requested","scored","wins","losses","draws","caps","quarantined"):
                assert sum(cell[arm][metric] for cell in v.values()) == totals[metric]
    for group in ("late","impaired","lead"):
        s = panel["control"][group]
        counts = evidence["by_arm"]["search-7d"]
        assert counts[group+"_games"]==s["games"]
        assert counts[group+"_score"] == pytest.approx(s["games"]*s["score"])
    if evidence["gate"]["advanced"]:
        for k in ("requests","nodes"):
            assert panel["decisions"]["shadow"][k]==panel["decisions"]["search-7d"][k]
