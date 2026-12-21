from dataclasses import replace
import json
from types import SimpleNamespace

import pytest

torch = pytest.importorskip("torch")
pytest.importorskip("orjson")

from battlemind.adapter import snapshot_request
from battlemind.environment import sha256
from battlemind.planning.models import REPLIES
from diagnostics import qvalue_model as model
from diagnostics.qvalue_data import content, targets
from diagnostics.qvalue_probe import combine, decide, rerank, run
from diagnostics.qvalue_results import aggregate, paired, CONTROLS
from diagnostics.phase7_results import ORDER


def test_observer_and_action_inputs(tracker, turn_request):
    obs, _ = snapshot_request(turn_request, 1, tracker)
    actions = [a.id for a in obs.legal_actions]
    def encode(o, ids=actions):
        return model.encode(o, ids, [.125]*len(REPLIES), .5, .4)
    rows = encode(obs)
    assert len(rows) == 3 and len(rows[0]) == len(model.COLUMNS)
    assert rows == encode(replace(obs, request_id=500))
    assert rows[0] != rows[1] != rows[2]
    assert encode(obs, actions[:2]) == rows[:2]
    assert dict(zip(model.COLUMNS, rows[2]))["candidate_switch"]
    for ids in ([actions[0]]*2, [actions[0], "move:blizzard"]):
        with pytest.raises(ValueError):
            encode(obs, ids)
    hidden = replace(obs.opponent_revealed[0], hidden_moves=("hypnosis",))
    with pytest.raises(ValueError):
        encode(replace(obs, opponent_revealed=(hidden,)))
    assert content({"turn": 1, "request_id": 7}) == content({"turn": 1, "request_id": 30})


def test_q_targets_preserve_paired_downside():
    values = [.9, .5, .5, .7]
    y = targets(["a", "b"], values, {"a": 0, "b": 0}, .25)
    assert y == pytest.approx([.7, .55])
    assert y[1]-y[0] == pytest.approx(-.15)


def test_loss_ignores_padded_candidates_and_keeps_absolute_calibration():
    q = torch.tensor([[.8, .4, 99.]], requires_grad=True)
    target = torch.tensor([[.8, .6, 0.]])
    loss = model.losses(q, target, torch.tensor([[True, True, False]]))
    assert loss.item() == pytest.approx(.04+.25*.02)
    loss.backward()
    assert q.grad.tolist()[0] == pytest.approx([.4, -.45, 0.])
    with pytest.raises(ValueError):
        model.losses(q*float("nan"), target, torch.ones_like(q, dtype=torch.bool))


def test_blend_before_clip_preserves_other_scores():
    trace = SimpleNamespace(backed={"a": .8, "b": .5}, tactical="a")
    d = SimpleNamespace(planning=trace, budget="light", signal=SimpleNamespace(entropy=.4),
                        downside={"a": 0., "b": .3})
    base, q, blend = combine(d, [.4, .7])
    assert base["b"] == pytest.approx(-.36)
    assert q["b"] == pytest.approx(.30)
    adjusted = rerank({"a": .3, "b": .25, "c": .1}, blend)
    assert adjusted["scores"] == pytest.approx({"a": .3, "b": .13, "c": .1})
    with pytest.raises(ValueError):
        combine(d, [0., float("nan")])
    with pytest.raises(ValueError):
        rerank({"a": 1.}, {"illegal": 0.})


@pytest.mark.parametrize("budget", ["direct", "deep"])
def test_no_network_on_protected_routes(monkeypatch, budget):
    d = SimpleNamespace(chosen_action="engine:fight", budget=budget)
    monkeypatch.setattr("diagnostics.qvalue_probe.plan", lambda *args: d)
    assert decide(None, None, None, object()) == (d, "engine:fight", None)


def test_round_trip_and_bad_checkpoints(tmp_path):
    path = tmp_path/"weights.json"
    net = model.Network().requires_grad_(False).eval()
    original = model.checkpoint(net, "fit")
    path.write_text(json.dumps(original))
    loaded = model.load(path, sha256(path), "fit")
    x = torch.rand(3, len(model.COLUMNS))
    assert torch.equal(loaded(x), net(x))
    assert not loaded.training and not any(p.requires_grad for p in loaded.parameters())
    for digest, provenance in [("other", "fit"), (sha256(path), "wrong")]:
        with pytest.raises(ValueError):
            model.load(path, digest, provenance)
    for bad in [float("nan"), True, "invalid", 1e300]:
        original["weights"]["net.0.weight"][0][0] = bad
        path.write_text(json.dumps(original))
        with pytest.raises(ValueError):
            model.load(path, sha256(path), "fit")


def test_paired_report_and_fresh_output(tmp_path):
    rows = []
    for b in ORDER:
        metrics = {arm: dict(regret=.1, mse=.1, bias=.1, agreement=0.) for arm in CONTROLS}
        metrics["hybrid"] = dict(regret=0., mse=0., bias=0., agreement=1.)
        rows.append(dict(game=str(b), block=b, metrics=metrics))
    table = aggregate(rows)
    assert paired(table)["half"]["paired95"]["regret"] == pytest.approx([-.1, -.1])
    table["half"][0]["games"] = 2
    with pytest.raises(ValueError):
        paired(table)
    with pytest.raises(FileExistsError):
        run(tmp_path)
