"""Synthetic evidence only. No training, model loading or collection."""
from dataclasses import asdict
import json

import numpy as np
import pytest

pytest.importorskip("torch")
from battlemind.adapter import snapshot_request
from battlemind.labels import snapshot_hash
from diagnostics.value_transfer import positions, summarize


def test_balanced_calibration_and_empty_bins():
    records = [("g1", "a", "original", "one", True)] * 9 + [
        ("g1", "b", "original", "one", False),
        ("g2", "a", "qualification", "two", False),
        ("g2", "b", "qualification", "two", False)]
    preds = {"constant":np.full(12, .5)}
    report = summarize(records, preds)
    both = report["overall"]["both"]
    assert both["observed"] == pytest.approx(.25)  # One decisive game and one draw
    assert both["constant"]["brier"] == pytest.approx(.25)
    assert both["constant"]["log_loss"] == pytest.approx(np.log(2))
    assert report["overall"]["a"]["observed"] == pytest.approx(.5)
    assert report["by_pack"]["qualification"]["both"]["observed"] == 0
    assert report["by_agent"]["one"]["b"]["observed"] == 0
    bins = both["constant"]["bins"]
    assert len(bins) == 5 and bins[0]["observed"] is None and bins[2]["games"] == 2
    with pytest.raises(ValueError, match="Invalid value prediction"):
        summarize(records, {"bad":np.full(12, np.nan)})
    with pytest.raises(ValueError, match="both observers"):
        summarize(records[:-1], {"constant":np.full(11, .5)})


def test_positions_skip_caps_and_quarantined_draws(tmp_path, turn_request, tracker):
    raw = asdict(snapshot_request(turn_request, 1, tracker)[0])
    cell = "0-pack-foe-arm"
    path = tmp_path/cell
    path.mkdir()
    audit = dict(ok=True, competition=dict(excluded_clause_turn_mismatch=[1], verified_terminals=1))
    (tmp_path/f"{cell}.json").write_text(json.dumps(dict(audit=audit)))
    frozen = dict(configs={cell:dict(agent_a="arm",agent_b="foe",battles=3)})
    games = [dict(key=f"run:{i}",cycle=0,pack="pack",agent="arm",opponent="foe",engine=f"h{i}",result=res)
             for i,res in enumerate(("draw","clause_mismatch","truncated"))]
    battles = [dict(match=i,status="completed" if i<2 else "truncated",winner="draw" if i<2 else None,
                    decisions=2,engine_record={"sha256":f"h{i}"}) for i in range(3)]
    rows = [dict(match=i,player=side,decision_id=f"{i}:{side}",snapshot_sha256=snapshot_hash(raw),
                 observation=raw) for i in range(3) for side in "ab"]
    (path/"battles.jsonl").write_text("\n".join(map(json.dumps,battles)))
    (path/"decisions.jsonl").write_text("\n".join(map(json.dumps,rows)))
    args = (tmp_path, frozen, games, {cell+"/run.json":"run"})
    records, x = positions(*args)
    assert x.shape == (2,40)
    assert records == [("run:0",side,"pack","arm",False) for side in "ab"]
    rows[0]["snapshot_sha256"] = "changed"
    (path/"decisions.jsonl").write_text("\n".join(map(json.dumps,rows)))
    with pytest.raises(ValueError, match="changed observation"):
        positions(*args)
