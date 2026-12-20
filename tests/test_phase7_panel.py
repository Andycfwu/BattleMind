from collections import Counter
from copy import deepcopy
from dataclasses import asdict
from types import SimpleNamespace

import pytest

torch = pytest.importorskip("torch")
pytest.importorskip("orjson")

from battlemind.adapter import snapshot_request
from battlemind.labels import snapshot_hash
from battlemind.planning.switching import RootReplies, build, Head
from diagnostics import phase7_budget as budget
from diagnostics.phase6_collect import schedule
from diagnostics.phase7_data import joined
from diagnostics.phase7_panel import guard
from diagnostics.phase7_replay import select
from diagnostics.phase7_results import PANEL


def test_only_complete_fresh_blocks_reserved(tmp_path, monkeypatch):
    budget.validate(budget.SPEC)
    cells = list(schedule(PANEL))
    assert len(cells) == 15
    assert {(c.battles, c.turn_cap, c.timeout, c.run_timeout, c.concurrency, c.port)
            for _, _, _, c in cells} == {(24, 300, 60, 600, 1, 8000)}
    assert len({p for _, _, _, c in cells for p in c.teams}) == 12
    assert not set(PANEL["opponents"]) & {"pressure", "counter"}
    path = tmp_path / "initial"
    monkeypatch.setattr(budget, "OUT", path)
    budget.initialize()
    ledger = budget.checked()
    assert ledger["phases"]["panel"]["never_started"] == 360 and ledger["remaining_seconds"] == 2700
    budget.permitted(ledger, "learn")
    with pytest.raises(ValueError):
        budget.permitted(ledger, "panel")
    with pytest.raises(FileExistsError):
        budget.initialize()
    with pytest.raises(ValueError):
        budget.authorized("learn")
    ledger["jobs"]["learn"] = {"state": "failed"}
    for key in budget.JOBS:
        with pytest.raises(ValueError):
            budget.permitted(ledger, key)
    assert budget.checked()["jobs"] == {}


def test_reservations_and_deadlines(monkeypatch):
    from diagnostics import phase7_panel
    monkeypatch.setattr(phase7_panel, "time", SimpleNamespace(monotonic=lambda: 100))
    guard(359, 360, 180, 75)
    for slot, deadline in ((360, 400), (359, 175)):
        with pytest.raises(RuntimeError):
            guard(slot, 360, deadline, 75)
    for key in ("concurrency", "games", "seconds"):
        cfg = deepcopy(budget.SPEC)
        cfg["limits"][key] += 1
        with pytest.raises(ValueError):
            budget.validate(cfg)


@pytest.mark.parametrize("code", [0, 2])
def test_single_use_supervisor_seals_worker_before_advancing(tmp_path, monkeypatch, code):
    monkeypatch.setattr(budget, "OUT", tmp_path / "fixture")
    budget.initialize()

    def worker(cmd, env, **kwargs):
        assert env["BM_SWITCH_JOB"] == "learn"
        assert budget.checked()["jobs"]["learn"]["state"] == "running"
        path = budget.OUT / "learn"
        path.mkdir()
        budget.write(path / "proof.json", {"test": True})
        budget.write(path / "hashes.json", {"proof.json": budget.digest(path / "proof.json")})
        return SimpleNamespace(pid=1, poll=lambda: code, returncode=code)

    monkeypatch.setattr(budget.subprocess, "Popen", worker)
    monkeypatch.setattr(budget.psutil, "Process", lambda _: None)
    monkeypatch.setattr(budget, "storage", lambda: None)
    if code:
        with pytest.raises(RuntimeError, match="Exit 2"):
            budget.supervise("learn")
    else:
        budget.supervise("learn")
    sealed = budget.checked()
    assert sealed["jobs"]["learn"]["state"] == ("ok" if not code else "failed")
    assert sealed["remaining_games"] == 360 and sealed["phases"]["panel"]["requested"] == 0
    with pytest.raises(ValueError):
        budget.supervise("learn")
    assert budget.checked() == sealed
    if not code:
        budget.permitted(sealed, "panel")
        assert sealed["jobs"]["learn"]["inventory"] == budget.output_digest(budget.OUT / "learn")
    else:
        with pytest.raises(ValueError):
            budget.permitted(sealed, "panel")


def test_balanced_chance_sample_is_label_blind():
    rows = [dict(match=i, player=s, decision_id=f"{i}:{s}:{t}") for i in range(3)
            for t in range(21) for s in "ab"]
    games = {f"run:{i}": dict(result=result) for i, result in enumerate(("a", "b", "truncated"))}
    sample = list(select(rows, "run", games))
    assert len(sample) == 16 and all(row["player"] == "a" for _, row in sample)
    games["run:0"]["result"] = "draw"
    assert list(select(reversed(rows), "run", games)) == sample


def paired(tracker, turn_request):
    obs, mapping = snapshot_request(turn_request, 1, tracker)
    rows, labels = {}, {}
    for i, side in enumerate("ab"):
        uid = f"m0:{side}:r7"
        data = asdict(obs)
        data["own_team"][1]["species"] = "tauros" if side == "a" else "alakazam"
        digest = snapshot_hash(data)
        action = "move:psychic" if i == 0 else "switch:2"
        rows[uid] = dict(decision_id=uid, match=0, player=side, observation=data, snapshot_sha256=digest,
                         chosen_action=action, command=mapping[action], legal_mapping=mapping)
        labels[uid] = dict(decision_id=uid, observer_decision_id=f"m0:{'ba'[i]}:r7", match=0,
                           player=side, request_id=7, turn=1, snapshot_sha256=digest, request_kind="move",
                           match_status="completed", engine_input_index=i+10, commit_status="verified",
                           genuine_switch_move_choice=True, intended_kind="voluntary_switch" if i else "move_choice",
                           committed_engine_choice="switch 2" if i else "move psychic")
    for label in labels.values():
        label["observer_snapshot_sha256"] = rows[label["observer_decision_id"]]["snapshot_sha256"]
    return rows, labels, {"run:0": dict(result="a", opponent="metadata")}


def test_hidden_info_changes_offline_label_only(tracker, turn_request):
    rows, labels, games = paired(tracker, turn_request)
    def one():
        return next(joined(rows, labels, "run", games, Counter(), observer="a"))
    a = one()
    rows["m0:b:r7"]["observation"]["own_team"][1]["species"] = "starmie"
    digest = snapshot_hash(rows["m0:b:r7"]["observation"])
    rows["m0:b:r7"]["snapshot_sha256"] = labels["m0:b:r7"]["snapshot_sha256"] = digest
    labels["m0:a:r7"]["observer_snapshot_sha256"] = digest
    games["run:0"].update(opponent="renamed", result="b")
    b = one()
    assert a.y == 1 and b.y == 0 and a.opponent != b.opponent
    assert (a.state, a.public, a.history) == (b.state, b.public, b.history)
    labels["m0:b:r7"]["engine_input_index"] += 1
    with pytest.raises(ValueError, match="Misaligned"):
        one()


def test_missing_or_unknown_commitments_and_incomplete_games(tracker, turn_request):
    for key, value, why in (("commit_status", "unknown", "unverified_or_unpaired"),
                            ("genuine_switch_move_choice", False, "voluntary_switch_not_genuine"),
                            ("outcome", "truncated", "excluded_terminal")):
        rows, labels, games = paired(tracker, turn_request)
        if key == "outcome":
            games["run:0"]["result"] = value
        else:
            labels["m0:b:r7"][key] = value
        counts = Counter()
        assert not list(joined(rows, labels, "run", games, counts, observer="a"))
        assert counts == {why: 1}
    rows, labels, games = paired(tracker, turn_request)
    labels.pop("m0:b:r7")
    with pytest.raises(ValueError, match="Missing"):
        list(joined(rows, labels, "run", games, Counter()))


def test_same_compute_and_conditional_ranking(tracker, turn_request):
    from battlemind.planning.models import features
    from battlemind.planning.sequence import tokens
    obs, _ = snapshot_request(turn_request, 1, tracker)
    x, h = torch.tensor([features(obs)]), torch.tensor([tokens(obs)])
    untouched = {"adaptive": torch.full((1, 8), .125), "calibrated": object()}
    signal = object()
    previous = SimpleNamespace(predict=lambda z, x, h: (untouched, signal))
    net = build().requires_grad_(False)
    for param in net.parameters():
        param.zero_()
    updated, status = RootReplies(previous, Head("public", (net,), 1., 0.), obs).predict(None, x, h)
    assert status is signal and updated["calibrated"] is untouched["calibrated"]
    assert updated["adaptive"][0, :2].sum() == .50 and untouched["adaptive"][0, :2].sum() == .25
    assert torch.allclose(updated["adaptive"][0, 2:], torch.full((6,), 1/12))
