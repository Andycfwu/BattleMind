"""Offline development recovery and socket sequencing, without a real client."""
import asyncio
import json
import os
from types import SimpleNamespace

import pytest

pytest.importorskip("torch")

from battlemind.balance_4b import CELL, INVENTORY, STOPPED, post_cap_close, prefix
from battlemind.comparison import BUDGET, HOME, schedule
from battlemind.environment import sha256
from battlemind.labels import read_jsonl
from battlemind.runner import MatchState, close_players
from diagnostics.competitive_budget import reconcile


def test_late_failure_is_visible_even_after_cap():
    state = MatchState(0,300,None,None)
    state.fail("truncated","cap")
    state.fail("crash","leave failed")
    assert state.reason == "truncated" and state.after_cap_failure == "leave failed"


def test_sequential_cap_cleanup_awaits_both_terminal_tasks():
    async def scenario():
        calls = []
        state = SimpleNamespace(reason="truncated", results={})

        async def handler(side):
            state.results[side] = True
            await asyncio.sleep(.03)
            calls.append("leave")

        async def send(message, tag):
            calls.append((message, tag))
            for p in players:
                p.ps_client._active_tasks.add(asyncio.create_task(handler(p.side)))

        async def stop():
            calls.append("close")

        players = [SimpleNamespace(state=state, side=s,
            battles={"room":SimpleNamespace(battle_tag="room",finished=False)},
            ps_client=SimpleNamespace(send_message=send, stop_listening=stop, websocket=True,
                _listening_coroutine=SimpleNamespace(cancel=lambda:None),_active_tasks=set())) for s in "ab"]
        errors = []
        await close_players(players, cleanup_errors=errors)
        assert not errors
        assert calls == [("/forfeit","room"),"leave","leave","close","close"]

    asyncio.run(scenario())


def test_only_unspent_exact_prefix_can_be_dispatched():
    configs = list(schedule(BUDGET["phases"]["4b"]))
    requests = [dict(cell=name,match=i) for name,*_ in configs[:18] for i in range(24)]
    spent, remainder = prefix(configs, requests)
    assert len(spent) == 18 and len(remainder) == 6
    assert all(pack=="qualification" and cycle==1 and c.seed==4201 for _,pack,cycle,c in remainder)
    for bad in (requests[1:],requests[::-1],requests + requests[:1],requests[:-1]+requests[:1]):
        with pytest.raises(ValueError, match="prefix"):
            prefix(configs,bad)


def test_reconcile_both_dispatch_logs_without_replaying_prior(tmp_path):
    previous, new = tmp_path/"old",tmp_path/"new"
    new.mkdir()
    for root,cell,status in [(previous,"x","truncated"),(new,"y","completed")]:
        (root/cell).mkdir(parents=True)
        (root/"requests.jsonl").write_text(json.dumps(dict(cell=cell,match=0)))
        (root/cell/"battles.jsonl").write_text(json.dumps(dict(match=0,status=status,
                                                            winner="a" if status=="completed" else None)))
        report = dict(verified_terminals=int(status=="completed"), excluded_clause_turn_mismatch=[])
        (new/f"{cell}.json").write_text(json.dumps(dict(audit=dict(competition=report))))
    result = dict(reserved=2)
    reconcile(new,result,prior=previous)
    assert result["requested"] == 2 and result["scored"] == result["caps"] == 1
    assert result["never_started"] == 0 and result["excluded"] == 1
    (new/"requests.jsonl").write_bytes((previous/"requests.jsonl").read_bytes())
    with pytest.raises(ValueError, match="Duplicate"):
        reconcile(new,result,prior=previous)


def test_only_exact_retained_cap_close_is_identified(tmp_path):
    root = HOME/"4b"
    if not (HOME/"stopped-4b.json").exists():
        pytest.skip("Local failed development evidence not bundled")
    assert sha256(root/"hashes.json") == INVENTORY
    assert sha256(HOME/"stopped-4b.json") == STOPPED
    path = root/CELL
    events = read_jsonl(path/"events.jsonl")
    close, = (e for e in events if e["kind"]=="adapter_exception")
    assert post_cap_close(path,close)
    for key,val in (("match",0),("message","ConnectionClosedOK(0)"),("player","b")):
        assert not post_cap_close(path,{**close,key:val})
    (tmp_path/CELL).mkdir()
    (tmp_path/CELL/"events.jsonl").write_text(json.dumps(close))
    assert not post_cap_close(tmp_path/CELL,close)


def test_recheck_stopped_prefix_before_dispatch(tmp_path):
    from battlemind.balance_4b import recover
    from battlemind.comparison import inputs, sources
    from battlemind.environment import source_manifest
    if os.environ.get("BM_COMPARE_JOB") != "4b-recheck" or not (HOME/"stopped-4b.json").exists() or (HOME/"4b-balance").exists():
        pytest.skip("Pre-dispatch check needs stopped 4B inputs and original scientific sources")
    spec = BUDGET["phases"]["4b"]
    pinned,vocab = inputs(spec)
    games, left = recover(HOME,list(schedule(spec)),sources("4b"),pinned,vocab,source_manifest(),tmp_path)
    assert sum(g["result"] == "truncated" for g in games) == 1
    assert len(games) == 432 and len(left) == 6
