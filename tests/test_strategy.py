"""Offline checks only. Never dispatch a live experiment from a test."""
import os
from collections import Counter

import pytest

from diagnostics.strategy import live


def test_fresh_single_phase_and_limits(tmp_path, monkeypatch):
    monkeypatch.setattr(live,"OUT",tmp_path)
    monkeypatch.setattr(live,"ready",lambda:None)
    with pytest.raises(FileExistsError):
        live.supervise()
    for phase in ("9a","9c"):
        with pytest.raises(ValueError):
            live.check_worker(phase)
    assert (live.GAMES,live.BLOCKS,live.SECONDS-live.REPORT-live.budget.SHUTDOWN)==(6144,256,12270)


def test_guard_checks_full_worker_freeze(tmp_path,monkeypatch):
    monkeypatch.setattr(live,"OUT",tmp_path)
    for mod,attr in [(live,"LEDGER"),(live.qualification,"PROFILE"),(live.qualification,"PARITY"),
                     (live.qualification.prior,"PROFILE")]:
        monkeypatch.setattr(mod,attr,live.PLAN)
    monkeypatch.setenv("BM_TRIAL_PARENT",str(os.getppid()))
    monkeypatch.setenv("BM_TRIAL_START","5")
    entry = dict(specification=live.digest(live.PLAN),phases={"9b":dict(state="running",source=live.code())})
    (tmp_path/"9b").mkdir()
    live.write(tmp_path/"9b/entry.json",entry)
    live.write(tmp_path/"ledger.json",entry)
    assert live.check_worker("9b")==12575
    (tmp_path/"ledger.json").write_text("{}")
    with pytest.raises(RuntimeError):
        live.check_worker("9b")


def test_order_and_separation():
    pytest.importorskip("torch")
    from diagnostics.counterplay.panel import schedule
    cells=schedule("9b")
    assert Counter(c.split for c in cells)==dict(fit=128,select=32,test=64,outside=32)
    assert [c.split for c in cells]==sorted((c.split for c in cells),key=("fit","select","test","outside").index)
    assert all(c.config.agent_a=="random-disagreement" for c in cells[:224])
    assert all(c.config.agent_a=="random-outside" for c in cells[224:])
    assert [c.config.seed for c in cells]==list(range(920000,920256))
    assert not {t for c in cells[:160] for t in c.config.teams}.intersection(
        t for c in cells[160:224] for t in c.config.teams)


def test_stopped_run_cannot_be_presented_as_a_learning_result():
    from diagnostics.reports import strategy
    data = strategy.read(strategy.PUBLIC)
    report = strategy.interrupted(data)
    assert report["requested"]==768 and report["never_started"]==5376
    assert report["learned"] is None
    for edits in (dict(state="passed"),dict(passed=False),dict(fit={"samples":768}),
                  dict(cells=data["cells"][:-1])):
        with pytest.raises(ValueError):
            strategy.interrupted(dict(data,**edits))
    data["cells"][0]["take"]+=1
    with pytest.raises(ValueError):
        strategy.interrupted(data)
