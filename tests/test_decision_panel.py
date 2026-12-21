"""7F selection, paired sampling and promotion rules. No worker or games."""
from collections import Counter
from copy import deepcopy
import json

import pytest

from diagnostics.decision_results import ARMS, AXES, ORDER, aggregate, analyze, report


def test_main_is_fixed_before_supplement_and_no_reuse():
    pytest.importorskip("torch")
    pytest.importorskip("orjson")
    from diagnostics.decision_panel import select

    def row(turn, request):
        return {"observation": {"request_id": request, "turn": turn}}

    used, counts = set(), Counter()
    rows = [row(i, i) for i in range(1, 6)]
    # First bypassed, second main, third a near-duplicate of main, fourth exactly close.
    rows[2] = row(2, 33)
    margins = {1: None, 2: .21, 4: .1, 5: .01}

    def draw():
        return [item for _, item in select(rows, used, lambda r: margins[r["observation"]["turn"]], counts)]

    a, b = draw()
    assert a["main"] and not a["close"] and a["gap"] == .21
    assert b["close"] and not b["main"] and counts == {"duplicate": 1, "bypassed": 1}
    c, = draw()
    assert c["main"] and c["close"] and c["gap"] == .01
    assert draw() == []


def make_rows():
    for i, key in enumerate(ORDER):
        for j in range(3):
            metrics = {a: dict(regret=.2 if a != "ranking" else .1, agreement=.5, pair_accuracy=.5)
                       for a in ARMS}
            yield dict(zip(AXES, key), slot=j, game=f"{i}/{j}", content=f"{i}/{j}", metrics=metrics,
                       main=True, close=j == 0)


def test_regressions_and_compute_gates():
    rows = list(make_rows())
    stats = dict(verified=True, nodes=dict.fromkeys(ARMS, 5000), all_ms={a: [1, 10, 11] for a in ARMS})
    passed = analyze(aggregate(rows), stats)
    assert passed["advance"] and passed["main"]["games"] == 720 and passed["close"]["games"] == 240
    assert passed["main"]["pair95"]["half"]["regret"] == pytest.approx([-.1, -.1])
    for row in rows:
        row["metrics"]["half"]["regret"] = .05
    stats["nodes"]["ranking"] += 1
    stats["all_ms"]["ranking"][1] = 12.1
    failed = analyze(aggregate(rows), stats)
    assert not failed["advance"] and not failed["checks"]["beats_half"]
    assert not failed["checks"]["latency"] and not failed["checks"]["equal_nodes"]
    assert failed["regressions"] == ["main/half", "close/half"]


def test_cluster_sampling_keeps_shared_matchups_together():
    rows = list(make_rows())
    for r in rows:
        r["metrics"]["ranking"]["regret"] = .4 if r["pair"] < 3 else 0
    summary = report(aggregate(rows), 1)
    wide = summary["pair95"]["qvalue"]["regret"]
    narrow = summary["cycle95"]["qvalue"]["regret"]
    assert wide[0] < narrow[0] < 0 < narrow[1] < wide[1]
    assert summary["differences"]["qvalue"]["regret"] == pytest.approx(0)


def test_partial_and_corrupt_inputs_rejected():
    row = next(make_rows())
    with pytest.raises(ValueError, match="duplicate"):
        aggregate([row, row])
    with pytest.raises(ValueError, match="Repeated game"):
        aggregate([row, dict(row, content="extra")])
    blocks = aggregate(make_rows())
    with pytest.raises(ValueError, match="Missing"):
        report(blocks[:-1], 1)
    for bad in [float("nan"), -1, 5]:
        invalid = deepcopy(blocks)
        invalid[0][2][0][1] = bad
        with pytest.raises(ValueError, match="Invalid"):
            report(invalid, 1)


def test_no_overwrite(tmp_path):
    pytest.importorskip("torch")
    pytest.importorskip("orjson")
    from diagnostics.decision_panel import run

    (tmp_path/"complete.json").write_text(json.dumps({"done": True}))
    with pytest.raises(FileExistsError):
        run(tmp_path)
    assert json.loads((tmp_path/"complete.json").read_bytes()) == {"done": True}
    assert len(list(tmp_path.iterdir())) == 1
