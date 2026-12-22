"""Offline 9A.2 lifecycle, stream isolation and cost screening."""
from types import SimpleNamespace
import os

import pytest

pytest.importorskip("torch")
from diagnostics.sim_speed import live, parity, session
from battlemind.planning import bridge


class Pipe:
    def __init__(self):
        self.process = SimpleNamespace(poll=lambda: self.exit)
        self.reader = SimpleNamespace(is_alive=lambda: self.exit is None)
        self.exit = None
        self.calls = []
        self.reset = []

    def call(self, op, **kw):
        self.calls.append((op,kw))
        if op=="ready":
            return dict(gen=1,node=bridge.json.loads((bridge.ROOT/"configs/versions.json").read_bytes())["node"],protocol=1)
        return self.reset

    def close(self):
        assert self.exit is None
        self.exit = 0


def test_isolation_reset_and_shutdown(monkeypatch):
    monkeypatch.setattr(bridge,"Pipe",Pipe)
    a,b = session.Session(),session.Session()
    for i in range(8):
        for current,other in ((a,b),(b,a)):
            with current.block(last=i==7) as pipe:
                with bridge.local_worker() as inner:
                    assert inner is pipe is bridge.worker()
                with pytest.raises(RuntimeError):
                    with other.block():
                        pytest.fail("overlap")
            assert bridge._CURRENT is None
            assert pipe.calls[-1]==("expand",dict(edges=[],more=False))
            assert (pipe.exit==0)==(i==7)
    assert a.pipe is not b.pipe
    assert a.blocks==b.blocks==8
    assert len(a.pipe.calls)==len(b.pipe.calls)==9
    with pytest.raises(RuntimeError):
        with a.block():
            pytest.fail("closed session")
    a.close()


@pytest.mark.parametrize("failure",["reset","request","worker"])
def test_conflict_fails_closed(monkeypatch,failure):
    monkeypatch.setattr(bridge,"Pipe",Pipe)
    s = session.Session()
    with pytest.raises((ValueError,RuntimeError)):
        with s.block() as pipe:
            if failure=="reset":
                pipe.reset = ["stale"]
            if failure=="request":
                raise ValueError("bad input")
        if failure=="worker":
            s.pipe.process.poll = lambda: 1 if s.pipe.exit is None else 0
            with s.block():
                pytest.fail("dead process")
    assert bridge._CURRENT is None and s.closed and s.pipe.exit==0


def test_prior_projection_and_lock(tmp_path,monkeypatch):
    assert parity.screening(328,22,16)==39.5
    monkeypatch.setattr(live,"OUT",tmp_path)
    monkeypatch.setattr(live,"ready",lambda:None)
    with pytest.raises(FileExistsError):
        live.supervise()
    with pytest.raises(ValueError):
        live.check_worker("9b")


def test_worker_provenance(tmp_path,monkeypatch):
    monkeypatch.setattr(live,"OUT",tmp_path)
    for m,k in [(live,"PARITY"),(live,"PROFILE"),(live.prior,"PROFILE")]:
        monkeypatch.setattr(m,k,live.PLAN)
    monkeypatch.setenv("BM_TRIAL_PARENT",str(os.getppid()))
    monkeypatch.setenv("BM_TRIAL_START","20")
    entry = dict(specification=live.digest(live.PLAN),phases={"9a":dict(state="running",source=live.code())})
    (tmp_path/"9a").mkdir()
    live.write(tmp_path/"9a/entry.json",entry)
    live.write(tmp_path/"ledger.json",entry)
    assert live.check_worker("9a")==890
