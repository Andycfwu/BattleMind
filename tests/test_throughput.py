"""Offline 9A.1 checks. No server, battles or optimizer."""
from types import SimpleNamespace
import os

import pytest

torch = pytest.importorskip("torch")
from battlemind import labels, action_policy, competitive
from diagnostics.throughput import live, fast, server, profile


def test_cache_identity_and_restore():
    a,b = [],[]
    fn = fast.one_input(lambda x: object())
    first = fn(a)
    assert fn(a) is first and fn(b) is not first and fn(a) is not first
    old = competitive.encode_menu
    with pytest.raises(ValueError):
        with fast.inference():
            assert competitive.encode_menu is action_policy.encode_menu
            competitive.encode_menu(None)
    assert old is competitive.encode_menu is action_policy.encode_menu


def test_journal_is_cell_local_and_detects_changed_bytes(tmp_path):
    p = tmp_path/"decisions.jsonl"
    p.write_bytes(b'{"decision":1}')
    other = tmp_path/"other.jsonl"
    other.write_bytes(b'{}')
    with fast.closed_journal(tmp_path):
        assert labels.read_jsonl(p) is fast.comparison.read_jsonl(p)
        assert labels.read_jsonl(other)==[{}]
        p.write_bytes(b'{"decision":2}')
        with pytest.raises(ValueError,match="journal changed"):
            labels.read_jsonl(p)
    assert labels.read_jsonl(p)==[{"decision":2}]


def test_mask_and_finite_checks():
    actor = action_policy.ActionNet({"entity":["e"],"action":["m"]},"full")
    with pytest.raises(ValueError):
        fast.frozen_actor(actor)
    actor.eval().requires_grad_(False)
    net = fast.frozen_actor(actor)
    args = [torch.ones(*shape) for shape in [(1,12,18),(1,4,12),(1,9,1),(1,9,12),(1,16)]]
    mask = torch.arange(9)[None,:]<4
    assert torch.equal(actor(*args,mask),net(*args,mask))
    assert net(*args,mask)[0,4:].isneginf().all()
    with pytest.raises(torch.jit.Error):
        net(*args,mask & False)
    args[0].fill_(float("nan"))
    with pytest.raises(torch.jit.Error):
        net(*args,mask)


def test_pid_and_loopback_required(monkeypatch):
    sockets = []
    monkeypatch.setattr(server.psutil,"net_connections",lambda kind:sockets)
    assert not server.owned(4,8000)
    addr = SimpleNamespace(port=8000,ip="127.0.0.1")
    sockets.append(SimpleNamespace(status="LISTEN",pid=4,laddr=addr))
    assert server.owned(4,8000)
    with pytest.raises(RuntimeError):
        server.owned(5,8000)
    addr.ip = "0.0.0.0"
    with pytest.raises(RuntimeError):
        server.owned(4,8000)


def test_worker_scope_and_unchanged_gate(monkeypatch,tmp_path):
    assert profile.TARGET==39.94140625
    monkeypatch.setattr(live,"OUT",tmp_path)
    monkeypatch.setenv("BM_TRIAL_PARENT",str(os.getppid()))
    monkeypatch.setenv("BM_TRIAL_START","100")
    monkeypatch.setattr(live,"PROFILE",live.HERE/"profile.py")
    entry = dict(specification=live.digest(live.PLAN),phases={"9a":dict(state="running",source=live.code())})
    (tmp_path/"9a").mkdir()
    live.write(tmp_path/"9a/entry.json",entry)
    live.write(tmp_path/"ledger.json",entry)
    assert live.check_worker("9a")==970
    with pytest.raises(ValueError):
        live.check_worker("9b")
    monkeypatch.setattr(live,"ready",lambda:None)
    with pytest.raises(FileExistsError):
        live.supervise()
