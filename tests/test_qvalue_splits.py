"""Small fixtures verify the selection and measurement boundaries without an engine."""
import json
from types import SimpleNamespace

import pytest

pytest.importorskip("torch")
pytest.importorskip("orjson")

from battlemind.labels import snapshot_hash
from diagnostics import qvalue_data as data, qvalue_probe as probe


def row(request, turn):
    obs = dict(request_id=request, turn=turn)
    return dict(decision_id=f"m1:a:r{request}", match=1, player="a", observation=obs,
                snapshot_sha256=snapshot_hash(obs))


def test_ranking_uses_only_request_identity():
    rows = [row(i, i) for i in range(10)]
    def rank(items):
        [(game, examples)] = list(data.ranked(items, "h", {"h:1"}))
        assert game == "h:1"
        return [item["decision_id"] for item in examples]
    assert rank(rows) == rank([dict(r, winner="a", opponent="x") for r in reversed(rows)])
    with pytest.raises(ValueError):
        rank(rows + [rows[0]])
    with pytest.raises(ValueError):
        rank([dict(rows[0], snapshot_sha256="changed")])


def test_duplicate_content_across_partitions_never_reaches_validation(tmp_path, monkeypatch):
    folders = []
    split = {}
    for name in ("fit", "validation", "calibration", "excluded"):
        folder = tmp_path / name
        folder.mkdir()
        split[f"{name}:1"] = name
        folders.append((folder, name))
        ids = [row(1, 1), row(2, 2)] if name == "fit" else [row(3, 1), row(4, 3)]
        with (folder/"decisions.jsonl").open("w") as f:
            for r in ids:
                print(json.dumps(dict(r, legal_mapping={})), file=f)
    monkeypatch.setattr(data, "snapshot_from_dict", lambda x: x)
    monkeypatch.setattr(data, "teach", lambda *args: {"actions": []})
    parts = data.development(folders, split, set(), None, None, lambda: None)
    assert set(parts) == {"fit", "validation"}
    assert len(parts["fit"]) == 2 and len(parts["validation"]) == 1
    assert parts["validation"][0]["decision_id"] == "m1:a:r4"


def test_trainable_network_refused_during_evaluation(monkeypatch):
    monkeypatch.setattr(probe, "plan", lambda *args: SimpleNamespace(budget="light"))
    with pytest.raises(ValueError, match="frozen"):
        probe.decide(None, None, None, SimpleNamespace(training=True))
