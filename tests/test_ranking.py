import json
from types import SimpleNamespace

import pytest

torch = pytest.importorskip("torch")
pytest.importorskip("orjson")

from battlemind.environment import sha256
from diagnostics import ranking_model as rank
from diagnostics.ranking_data import validate_split
from diagnostics.ranking_probe import act, run, verify_traces
from diagnostics.ranking_results import ARMS, metrics


def loss(pred, target, scores, mask=(True, True, False)):
    return rank.pair_loss(pred, torch.tensor([target]), torch.tensor([scores]), torch.tensor([mask]))


def test_rank_gradient_and_padding():
    pred = torch.tensor([[0., 0., 12.]], requires_grad=True)
    value = loss(pred, [.5, .525, 88.], [0., 0., -20.])
    assert value.item() == pytest.approx(.69314718)
    value.backward()
    # Difference of two logits at zero. Target prefers the challenger by one logit.
    assert pred.grad[0].tolist() == pytest.approx([9.24234, -9.24234, 0.], abs=.0001)
    assert loss(torch.tensor([[0., .025, 0.]]), [.5, .525, 1.], [0., 0., 1.]) < value


def test_tactical_offset_can_reverse_preference_and_teacher_clips():
    # Begin with equal final scores. +.03 in leaf value still loses to a .30 tactical advantage.
    pred = torch.tensor([[0., .075, 0.]], requires_grad=True)
    loss(pred, [.3, .33, 1.], [.3, 0., 0.]).backward()
    assert pred.grad[0, 1] > 0
    assert torch.equal(loss(pred, [0., .5, 0.], [0., 0., 0.]), loss(pred, [0., 1., 0.], [0., 0., 0.]))


def test_three_way_comparison_and_shift_invariance():
    x = torch.tensor([[.125, .25, .375]])
    y, t = [.5, .375, .625], [.25, .125, .0625]
    a = loss(x, y, t, (True, True, True))
    b = loss(x[:, [0, 2, 1]]+1, [y[0], y[2], y[1]], [t[0], t[2], t[1]], (True, True, True))
    assert torch.allclose(a, b)
    expected = []
    for i, j in ((0, 1), (0, 2), (1, 2)):
        expected.append(loss(torch.tensor([[x[0,i], x[0,j], 0.]]), [y[i], y[j], 0.], [t[i], t[j], 0.]))
    # Pair 1 vs 2 uses the two anchor-relative clipped values, not a second pairwise clip.
    assert a.item() == pytest.approx((expected[0].item()+expected[1].item()+
        torch.nn.functional.binary_cross_entropy_with_logits(
            torch.tensor(-4.375), torch.tensor(-9.375).sigmoid()).item())/3)


def test_ties_and_failed_numerics():
    pred = torch.zeros(1, 3, requires_grad=True)
    loss(pred, [1., 1., 1.], [0., 0., 0.]).backward()
    assert pred.grad.abs().sum() == 0
    with pytest.raises(ValueError):
        loss(pred, [float("nan"), 1., 1.], [0., 0., 0.])
    with pytest.raises(ValueError):
        loss(pred, [1., 1., 1.], [0., 0., 0.], (True, False, False))


def test_split_blocks_leakage():
    row = dict(content="snapshot", game="g")
    assignment = {"g": "fit", "v": "validation"}
    assert validate_split({"fit": [row]}, assignment) == {"snapshot"}
    with pytest.raises(ValueError):
        validate_split({"fit": [row], "validation": [dict(row, game="v")]}, assignment)
    with pytest.raises(ValueError):
        validate_split({"validation": [row]}, assignment)


def test_strict_checkpoint_and_no_resume(tmp_path):
    net = rank.q.Network().requires_grad_(False).eval()
    path = tmp_path/"net.json"
    record = rank.checkpoint(net, "fit")
    path.write_text(json.dumps(record))
    loaded = rank.load(path, sha256(path), "fit")
    assert not loaded.training and all(not p.requires_grad for p in loaded.parameters())
    assert rank.checkpoint(loaded, "fit") == record
    with pytest.raises(ValueError):
        rank.load(path, sha256(path), "other")
    for bad in (True, 1e300, float("nan"), "broken"):
        record["weights"]["net.0.weight"][0][0] = bad
        path.write_text(json.dumps(record))
        with pytest.raises(ValueError):
            rank.load(path, sha256(path), "fit")
    path.write_text(json.dumps(rank.q.checkpoint(net, "fit")))
    with pytest.raises(ValueError):
        rank.load(path, sha256(path), "fit")
    with pytest.raises(FileExistsError):
        run(tmp_path)


@pytest.mark.parametrize("budget", ["direct", "deep"])
def test_protected_routes(monkeypatch, budget):
    d = SimpleNamespace(budget=budget, chosen_action="a")
    monkeypatch.setattr("diagnostics.ranking_probe.decide", lambda *a: (d, "a", None))
    assert act(None, None, None, None, True) == (d, "a", None)


def test_trace_change_fails_even_for_same_node_count():
    anchor = SimpleNamespace(chosen_action="a", scores={"a": 1})
    def trace(v):
        return SimpleNamespace(tactical_scores=anchor.scores, planning=SimpleNamespace(tactical="a", nodes=4, v=v))
    traces = {k: trace(.5) for k in ARMS}
    assert verify_traces(traces, anchor) == trace(.5)
    traces["ranking"] = trace(.6)
    with pytest.raises(ValueError):
        verify_traces(traces, anchor)


def test_metrics_distinguish_magnitude_order_and_tie():
    ref = dict(scores={"a": .8, "b": .9, "c": .7}, choice="b")
    result = metrics({"a": .5, "b": .5, "c": .4}, ref, ["a", "b", "c"])
    assert not result["agreement"] and result["regret"] == pytest.approx(.1)
    assert result["pair_accuracy"] == pytest.approx(2.5/3)
