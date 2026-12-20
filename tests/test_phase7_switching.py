from copy import deepcopy
from dataclasses import FrozenInstanceError, replace
from math import nan

import pytest

torch = pytest.importorskip("torch")
pytest.importorskip("orjson")

from battlemind.adapter import snapshot_request
from battlemind.planning.models import FEATURES, features
from battlemind.planning.switching import EXTRA, VARIANTS, Head, build, context, factor, inputs, restore, schema
from battlemind.schema import PublicEvent, snapshot_from_dict
from diagnostics.phase7_fit import binary, calibrate, loss


def test_separate_probability_preserves_both_conditional_rankings():
    p = torch.tensor([[.12, .08, .30, .10, .04, .08, .08, .20]]).double()
    q = factor(p, torch.tensor([.05]).double())
    torch.testing.assert_close(q[0, :2], torch.tensor([.03, .02]).double())
    torch.testing.assert_close(q[0, 2:] / .95, p[0, 2:] / .80)
    torch.testing.assert_close(factor(p, p[:, :2].sum(1)), p)
    assert torch.isclose(q.sum(), torch.tensor(1.).double())


@pytest.mark.parametrize("value", [nan, -1., 0., 1., 1.1, float("inf")])
def test_bad_mass_has_no_fallback(value):
    with pytest.raises(ValueError):
        factor(torch.full((1, 8), .125), torch.tensor([value]))
    with pytest.raises(ValueError):
        factor(torch.tensor([[0., 0., 1., 0., 0., 0., 0., 0.]]), torch.tensor([.04]))


def test_features_follow_public_cutoff_and_switch_kind(tracker, turn_request):
    obs, _ = snapshot_request(turn_request, 1, tracker)
    assert len(context(obs)) == len(EXTRA)
    assert dict(zip(EXTRA, context(obs)))["unseen_only"]
    with pytest.raises(FrozenInstanceError):
        obs.turn = 3

    def e(t, kind, actor, *values):
        return PublicEvent(t, kind, actor, values)

    events = (e(1, "move", "own:1", "psychic"), e(1, "switch", "opponent:2", "tauros", "100/100"),
              e(2, "faint", "opponent:2"), e(2, "switch", "opponent:1", "starmie", "100/100"),
              e(3, "cant", "opponent:1", "par"), e(4, "move", "opponent:1", "wrap"))
    later = replace(obs, turn=6, public_history=obs.public_history + events)
    x = dict(zip(EXTRA, context(later), strict=True))
    assert x["switch_support"] == x["replacement_support"] == x["cannot_act_support"] == 1/12
    assert x["ambiguous_support"] == 2/12 and x["attack_shown"] and x["shown_pressure"] > 0
    assert x["move_support"] == 0
    assert context(later) == context(replace(later, request_id=999,
        public_history=later.public_history + (e(6, "move", "opponent:1", "recover"),)))
    with pytest.raises(ValueError, match="Future"):
        context(replace(later, turn=3))
    with pytest.raises(ValueError, match="move request"):
        context(replace(later, request_kind="forced_switch"))


def test_unknown_attributes_and_fit_control(tracker, turn_request):
    obs, _ = snapshot_request(turn_request, 1, tracker)
    hidden = replace(obs.opponent_revealed[0], hidden_moves=("blizzard",))
    with pytest.raises(ValueError, match="opponent"):
        context(replace(obs, opponent_revealed=(hidden,)))
    other = replace(obs, opponent_unseen=None)
    assert dict(zip(EXTRA, context(other)))["unknown_bench"]
    assert not dict(zip(EXTRA, context(other)))["unseen_only"]
    z = torch.tensor([features(obs)], dtype=torch.float32)
    extra = torch.tensor([context(obs)], dtype=torch.float32)
    assert torch.equal(inputs(z, extra, "state"), inputs(z, extra * 0, "state"))
    assert not torch.equal(inputs(z, extra, "public"), inputs(z, extra * 0, "public"))
    with pytest.raises(ValueError):
        inputs(z * nan, extra, "state")


def record():
    nets = tuple(build().requires_grad_(False).eval() for _ in range(3))
    values = [{k: v.tolist() for k, v in m.state_dict().items()} for m in nets]
    return nets, dict(schema=schema(), seeds=[71, 72, 73], freeze="frozen",
                      models={name: dict(temperature=1., bias=0., weights=deepcopy(values)) for name in VARIANTS})


def test_strict_roundtrip_and_corruptions():
    nets, d = record()
    head = restore(d, "frozen")["public"]
    x, extra = torch.randn(5, len(FEATURES)), torch.rand(5, len(EXTRA))
    p = Head("public", nets, 1., 0.).predict(x, extra)
    assert torch.equal(head.predict(x, extra), p) and ((p > 0) & (p < 1)).all()
    assert all(not v.requires_grad for n in head.nets for v in n.parameters())
    with pytest.raises(ValueError):
        restore(d, "other")
    for k, v in (("bias", True), ("temperature", .012), ("weights", [])):
        bad = deepcopy(d)
        bad["models"]["public"][k] = v
        with pytest.raises(ValueError):
            restore(bad, "frozen")
    for value in (False, float("inf"), nan, 3, [3.0]):
        bad = deepcopy(d)
        bad["models"]["public"]["weights"][0]["0.weight"][0][0] = value
        with pytest.raises(ValueError):
            restore(bad, "frozen")
    d["schema"]["extra"].pop()
    with pytest.raises(ValueError):
        restore(d, "frozen")


def test_calibration_and_unverified_labels_are_separate():
    y = torch.tensor([1., 0.])
    w = torch.tensor([.5, .5], dtype=torch.float64)
    assert calibrate(torch.zeros(2), y, w)[:2] == (1., 0.)
    assert loss(torch.zeros(2), y, w) == pytest.approx(.693147, abs=1e-6)
    with pytest.raises(ValueError, match="nonfinite"):
        loss(y * nan, y, w)
    with pytest.raises(ValueError, match="target"):
        binary(type("Unverified", (), {"y": torch.tensor([-1])}))


def test_nonfinite_logit_aborts():
    net = build().eval().requires_grad_(False)
    net[-1].bias.fill_(nan)
    with pytest.raises(ValueError, match="Nonfinite"):
        Head("public", (net,), 1., 0.).predict(torch.zeros(1, len(FEATURES)), torch.zeros(1, len(EXTRA)))


def test_historical_cap_was_outside_search():
    from battlemind.environment import sha256
    from battlemind.planning.worlds import gate
    from diagnostics.phase6_budget import OUT
    import orjson

    path = OUT / "balance/untouched/0-reserve3-gen1-heuristic-plan-adaptive/decisions.jsonl"
    if not path.exists():
        pytest.skip("Retained Phase 6 cap required")
    assert sha256(path) == "a82f3b657357fb66012bdba1058a3afcc916f57552d0701fa1372e7fd73da912"
    with path.open("rb") as f:
        rows = [r for r in map(orjson.loads, f) if r["match"] == 11 and r["player"] == "a"]
    assert [r["observation"]["turn"] for r in rows[-60:]] == list(range(241, 301))
    for r in rows[-60:]:
        obs = snapshot_from_dict(r["observation"])
        info = r["policy_evaluation"]
        assert gate(obs, None, info["tactical_scores"]) == info["planning"]["gate"] == "stages-or-volatile"
        assert not info["planning"]["nodes"] and r["chosen_action"] == info["planning"]["tactical"]
