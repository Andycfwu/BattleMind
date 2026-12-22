"""Offline lifecycle checks. No servers or games."""
import asyncio
from types import SimpleNamespace
from unittest.mock import Mock

import pytest

pytest.importorskip("torch")
from diagnostics.readiness9b import probe, server


@pytest.fixture
def fake(monkeypatch,tmp_path):
    proc = Mock(pid=321)
    proc.poll.return_value = None
    monkeypatch.setattr(server, "ensure_closed", Mock())
    monkeypatch.setattr(server, "owned", Mock(return_value=True))
    monkeypatch.setattr(server, "process_env", dict)
    monkeypatch.setattr(server, "executable", lambda _: "node")
    monkeypatch.setattr(server.subprocess, "Popen", Mock(return_value=proc))
    async def shutdown(room,*args):
        proc.poll.return_value = 1
    monkeypatch.setattr(server.LocalServer, "__aexit__", shutdown)
    state = SimpleNamespace(calls=0,hang=None,fail=None,code=1000,transport=Mock())

    async def step(key):
        if state.hang==key:
            await asyncio.Future()
        if state.fail==key:
            raise OSError("injected failure")

    async def connect(url,**kw):
        state.calls+=1
        assert url=="ws://127.0.0.1:8000/showdown/websocket"
        assert kw==dict(proxy=None,open_timeout=None,close_timeout=None)
        await step("open")
        async def recv():
            await step("challenge")
            return "|challstr|0|"+"a"*256 if state.fail!="marker" else "|updateuser|guest"
        async def close():
            await step("close")
        return SimpleNamespace(recv=recv,close=close,transport=state.transport,close_code=state.code)
    monkeypatch.setattr(server,"Direct",connect)
    return server.Room(tmp_path,8000,tmp_path/"server.log"),state


async def lifecycle(room):
    async with room:
        await room.confirm(8000)


def test_slow_handshake_uses_remaining_startup_time(fake,monkeypatch):
    room,state = fake
    clock = [0.]
    monkeypatch.setattr(server,"monotonic",lambda:clock[0])
    connect = server.Direct
    async def slow(*args,**kwargs):
        ws = await connect(*args,**kwargs)
        recv = ws.recv
        async def delayed():
            clock[0]+=6.
            return await recv()
        ws.recv = delayed
        return ws
    monkeypatch.setattr(server,"Direct",slow)
    asyncio.run(lifecycle(room))
    record = probe.read(room.log_path.with_name("startup.json"))
    server.validate(record)
    assert state.calls==2 and clock[0]==12 and room.log.closed
    assert "a"*256 not in str(record)
    record["trace"].pop()
    with pytest.raises(ValueError):
        server.validate(record)


@pytest.mark.parametrize("stage",["open","challenge","close"])
def test_deadline_records_stage_and_cleans_up(fake,monkeypatch,stage):
    room,state = fake
    state.hang=stage
    monkeypatch.setattr(server,"STARTUP",.08)
    with pytest.raises(RuntimeError,match=f"server.{stage} failed .*TimeoutError"):
        asyncio.run(lifecycle(room))
    assert state.calls==1 and not room.confirmed and room.log.closed
    assert room.trace[-1]["stage"]=="cleanup" and room.process.poll() is not None
    if stage!="open":
        state.transport.abort.assert_called_once()


def test_runner_check_has_no_second_budget(fake,monkeypatch):
    room,state = fake
    clock = [0.]
    monkeypatch.setattr(server,"monotonic",lambda:clock[0])
    async def late():
        async with room:
            clock[0]=21
            await room.confirm(8000)
    with pytest.raises(RuntimeError,match="runner.open"):
        asyncio.run(late())
    assert not room.confirmed


@pytest.mark.parametrize("case",["marker","close","owner","exit"])
def test_refuse_bad_startup(fake,monkeypatch,case):
    room,state = fake
    if case=="marker":
        state.fail="marker"
    elif case=="close":
        state.code=1006
    elif case=="owner":
        server.owned.side_effect=RuntimeError("wrong owner")
    else:
        server.owned.return_value=False
        server.subprocess.Popen.return_value.poll.return_value=1
    with pytest.raises(RuntimeError):
        asyncio.run(lifecycle(room))
    assert state.calls==int(case in ("marker","close"))
    assert room.log.closed and not room.confirmed


def test_probe_single_use_and_stops_before_any_player(fake,monkeypatch,tmp_path):
    _,state = fake
    state.fail="challenge"
    monkeypatch.setattr(probe,"HOME",tmp_path/"qualification")
    monkeypatch.setattr(probe,"runtime",dict)
    monkeypatch.setattr(probe,"ensure_closed",Mock())
    with pytest.raises(RuntimeError,match="challenge"):
        asyncio.run(probe.probe())
    before = probe.read(probe.HOME/"ledger.json")
    assert before["started"]==1 and before["passed"]==before["games"]==0
    assert before["state"]=="failed" and before["closed"]
    with pytest.raises(FileExistsError):
        asyncio.run(probe.probe())
    assert probe.read(probe.HOME/"ledger.json")==before


def test_real_runner_preserves_startup_error_before_dispatch(fake,tmp_path,monkeypatch):
    from battlemind import runner
    from diagnostics.readiness9b import study
    _,state = fake
    state.fail="challenge"
    monkeypatch.setattr(runner,"inspect_server",lambda *_:{})
    monkeypatch.setattr(runner,"play_match",Mock(side_effect=AssertionError("entered game")))
    original = runner.healthcheck
    calls = []
    folder = tmp_path/"cell032"
    with pytest.raises(RuntimeError,match="cell032 run error: RuntimeError: server.challenge"):
        asyncio.run(study.checked_run(runner.run,runner.RunConfig(battles=24),folder,
                                      start_server=True,on_request=calls.append))
    assert not calls and not runner.play_match.called and runner.healthcheck is original
    assert probe.read(folder/"summary.json")["not_started"]==24
    assert not probe.read(folder/"startup.json")["confirmed"]


def test_server_and_runner_pair(fake, tmp_path):
    from battlemind import runner
    from diagnostics.readiness9b import study
    calls=[]
    async def driver(cfg,folder,**options):
        with pytest.raises(RuntimeError, match="before both"):
            options["on_request"](0)
        async with runner.LocalServer(study.ROOT/cfg.showdown,cfg.port,folder/"server.log"):
            await runner.healthcheck(cfg.port)
            options["on_request"](0)
        (folder/"events.jsonl").write_text("")
    asyncio.run(study.checked_run(driver,runner.RunConfig(),tmp_path/"stub",on_request=calls.append))
    assert calls==[0] and fake[1].calls==2


def test_history_rejects_either_identity_overlap(monkeypatch):
    from diagnostics.readiness9b import study
    prefix = [dict(key=str(i),engine=f"e{i}") for i in range(768)]
    monkeypatch.setattr(study,"identities",lambda:prefix)
    for row in (dict(key="10",engine="other"),dict(key="other",engine="e3")):
        monkeypatch.setattr(study.previous,"prior_games",lambda _: [row])
        with pytest.raises(ValueError,match="Overlapping"):
            study.prior_games(None)


def test_fresh_study_freeze_and_only_9b(tmp_path,monkeypatch):
    import os
    from diagnostics.readiness9b import study
    monkeypatch.setattr(study,"OUT",tmp_path)
    with pytest.raises(FileExistsError):
        study.supervise()
    with pytest.raises(ValueError):
        study.check_worker("9c")
    for mod,key in [(study.previous,"LEDGER"),(study.previous.qualification,"PROFILE"),
                    (study.previous.qualification,"PARITY"),(study.previous.qualification.prior,"PROFILE")]:
        monkeypatch.setattr(mod,key,study.PLAN)
    # Supply a tracked stand-in instead of requiring private ignored ledgers.
    monkeypatch.setattr(study.previous,"OUT",study.ROOT)
    monkeypatch.setattr(probe,"HOME",study.ROOT)
    digest = study.digest
    change = [False]
    def simulated_digest(path):
        if path==study.ROOT/"ledger.json":
            return "changed" if change[0] else "initial"
        return digest(path)
    monkeypatch.setattr(study,"digest",simulated_digest)
    monkeypatch.setenv("BM_TRIAL_PARENT",str(os.getppid()))
    monkeypatch.setenv("BM_TRIAL_START","15")
    (tmp_path/"9b").mkdir()
    entry=dict(specification=study.digest(study.PLAN),phases={"9b":dict(source=study.code(),state="running")})
    study.write(tmp_path/"9b/entry.json",entry)
    study.write(tmp_path/"ledger.json",entry)
    assert study.check_worker("9b")==12585
    change[0]=True
    with pytest.raises(RuntimeError,match="freeze"):
        study.check_worker("9b")


def test_conditional_recommendation_must_beat_both_constants():
    from diagnostics.counterplay import analysis as stats
    support = {k:dict(eligible=True,follow_up=True) for k in ("fit","select","test")}
    # Balanced synthetic actions. In half the states, overriding is harmful.
    rows = [dict(pack="sample",pair=i//40,score=float((i%2)==((i//2)%2)),
                 trial=dict(z=i%2,x=[(i//2)%2],baseline=.5,correction=.05)) for i in range(240)]
    conditional = SimpleNamespace(threshold=0.,predict=lambda x:x[0])
    always = SimpleNamespace(threshold=0.,predict=lambda x:1)
    result = stats.evaluate(rows,conditional)
    assert all(stats.gate(result,support).values())
    assert result["over_take"]["estimate"]["delta"]==.5
    assert not stats.gate(stats.evaluate(rows,always),support)["over_take"]
    for r in rows:
        r["score"]=float(r["trial"]["z"])
    gate = stats.gate(stats.evaluate(rows,conditional),support)
    assert gate["over_keep"] and not gate["over_take"]


def test_public_readiness_evidence_and_study_sources():
    from diagnostics.readiness9b import study
    data=probe.read(study.ROOT/"docs/phase9b1.json")
    assert data["readiness_sha256"]==study.QUALIFIED
    assert data["started"]==data["passed"]==len(data["seconds"])==48
    assert data["closed"] and data["games"]==0 and data["elapsed"]<data["limit"]
    assert data["readiness_plan"]==study.digest(probe.PLAN)
    assert data["experiment_plan"]==study.digest(study.PLAN)
    for key,module in (("room",server),("study",study),("probe",probe)):
        assert data[key]==study.digest(study.Path(module.__file__))
    for row in data["seconds"]:
        steps=[dict(stage=name,seconds=value,error=None)
               for name,value in zip(data["stages"],row,strict=True)]
        server.validate(dict(trace=steps,confirmed=True,pid=1))
