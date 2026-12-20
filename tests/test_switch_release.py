"""The public report uses only NumPy. Full joined examples remain local."""
from hashlib import sha256
import json
import xml.etree.ElementTree as ET

import numpy as np
import pytest

from diagnostics.phase7_results import PUBLIC, report
from diagnostics.switch_chart import chart

HASHES = {
    "blocks.csv": "f8a18d870177655725fab95ddaf5624c50f51a0412f370f00490523e1fad89c4",
    "replay.json": "93afba06df940e1fa12b3d275bbd423b32e3e040a8c8876ebf526eee77e647d0",
    "breakdown.json": "329d855e4ca4d0e1be5362ed2cf0abe70e2e159239de41675e4602f3e3a43182",
    "attribution.json": "fa678bd87756268571aae03727cbcae122ac997d2977dae5450c846dcb33fdd7",
    "switches.svg": "7e4218b1b7f16ad79ee8a501a7d0f9f529bb9d56ff0208b09e62fc304d76a802",
}


def released():
    return {k: json.loads((PUBLIC / k).read_bytes()) for k in HASHES if k.endswith(".json")}


def test_release_recomputes_without_archive_or_weights():
    for k, h in HASHES.items():
        assert sha256((PUBLIC / k).read_bytes()).hexdigest() == h
    data = released()
    probe = data["replay.json"]
    with (PUBLIC / "blocks.csv").open(newline="", encoding="ascii") as f:
        results = report(f, probe)
    overall = results["overall"]
    assert (overall["games"], overall["rows"], overall["switches"]) == (360, 9361, 475)
    assert not results["decision"]["ready"]
    assert {k for k, v in results["decision"]["checks"].items() if not v} == {"action_count", "action_rate"}
    assert (probe["requests"], probe["searched"], probe["changes"]) == (2880, 1205, 18)
    for m in ("public", "adaptive", "state", "calibrated", "frequency", "fixed_branch"):
        for name, v in overall["models"][m].items():
            assert v == pytest.approx(data["breakdown.json"]["all"]["models"][m][name], abs=1e-10)
    for method in ("public_minus", "synchronized"):
        delta = results[method]["adaptive"]
        assert all(delta[k]["interval_95"][1] < 0 for k in ("switch_brier", "log_loss"))
        # Within-branch odds are fixed, so binary and joint loss deltas must agree.
        assert delta["log_loss"]["estimate"] == pytest.approx(delta["switch_log_loss"]["estimate"], abs=1e-7)
    svg = chart(results, probe)
    assert svg.encode("utf8") == (PUBLIC / "switches.svg").read_bytes()
    assert ET.fromstring(svg).get("role") == "img"


def test_disjoint_slices_and_action_bottleneck():
    data = released()
    breakdown = data["breakdown.json"]
    movement = data["attribution.json"]["movement"]
    for k in ("alternatives", "exposure", "turn", "prior_public_switch", "reference"):
        for n in ("rows", "switches"):
            assert sum(q[n] for q in breakdown[k].values() if q) == breakdown["all"][n]
    assert movement["choice"] == sum(movement["kinds"].values()) == 18
    assert (movement["replies"], movement["sampled"], movement["scores"]) == (1205, 190, 151)
    assert movement["changed_switch_count"] == 93 and movement["same_switch_count_new_choice"] == 8
    a = data["attribution.json"]["scores"]
    assert a["direct"]["mass"] + a["search"]["mass"] == pytest.approx(1.)
    assert a["direct"]["contribution"] + a["search"]["contribution"] == pytest.approx(
        a["all"]["new"] - a["all"]["old"])


def test_offline_attribution_rejects_misalignment():
    pytest.importorskip("orjson")
    pytest.importorskip("torch")
    from diagnostics.switch_review import attribution
    rows = [(("a", "first"), "engine", "x"), (("a", "second"), None, "y"),
            (("b", "third"), None, "z")]
    d = {k: dict(snapshot_sha256=h, target="attack", prior={"switch": .5}, forecast={"switch": .1})
         for k, _, h in rows}
    result = attribution(rows, d, {})["scores"]
    assert result["all"]["contribution"] == pytest.approx(-.24)
    assert result["direct"]["mass"] == .25
    assert result["search"]["contribution"] == pytest.approx(-.18)
    with pytest.raises(ValueError, match="gate"):
        attribution(rows, d, {("a", "first"): {"gate": None}})
    with pytest.raises(ValueError, match="Missing"):
        attribution(rows[:-1], d, {})
    with pytest.raises(ValueError, match="Repeated"):
        attribution(rows + rows[:1], d, {})


def test_retained_forecast_reloads_and_recovers_first_changed_position():
    pytest.importorskip("orjson")
    torch = pytest.importorskip("torch")
    from battlemind.competitive import load_models
    from battlemind.planning.models import REPLIES
    from battlemind.planning.adaptive import forecasts
    from battlemind.planning.switching import RootReplies, load
    from battlemind.schema import snapshot_from_dict
    from battlemind.labels import snapshot_hash
    from dataclasses import replace
    from diagnostics.phase7_budget import OUT, read

    if not (OUT / "learn/hashes.json").is_file():
        pytest.skip("Requires the retained Phase 7 weights and panel")
    folder = OUT / "learn"
    digest = "4d59121824f22c4003ae96de6a55d2ff749dcb86d6ee7b84917041547ff7db88"
    heads = load(folder, digest)
    with pytest.raises(ValueError):
        load(folder, "wrong")
    original, _ = load_models(["plan-adaptive"])
    first = read(OUT / "review/first-change.json")
    path = OUT / "panel/0-dev1-tempo-neural-tactical/decisions.jsonl"
    with path.open("rb") as f:
        row = next(r for r in map(json.loads, f) if r["decision_id"] == first["decision_id"])
    assert first["snapshot_sha256"] == snapshot_hash(row["observation"])
    obs = snapshot_from_dict(row["observation"])
    update = replace(original, responses=RootReplies(original.responses, heads["public"], obs))
    with torch.inference_mode():
        old, prior = forecasts(obs, original)
        new, current = forecasts(obs, update)
    assert prior == current
    for p, name in ((old, "adaptive"), (new, "public")):
        assert p["adaptive"][0].tolist() == [first[name]["replies"][m] for m in REPLIES]
    assert float(old["adaptive"][0, :2].sum()) == pytest.approx(.31802236)
    assert float(new["adaptive"][0, :2].sum()) == pytest.approx(.17252262)
    assert np.allclose(old["adaptive"][0, 2:] / old["adaptive"][0, 2:].sum(),
                       new["adaptive"][0, 2:] / new["adaptive"][0, 2:].sum())
