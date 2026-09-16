"""Offline replacement checks. TeamValidator uses data only; no server/game runs."""
import asyncio
import concurrent.futures
from dataclasses import asdict
import json
from pathlib import Path
import time

import pytest

from diagnostics import acceptance_scenarios_replacement as s
from diagnostics.acceptance_preflight import DeadlineIO
from battlemind.adapter import PublicTracker,snapshot_request
from battlemind.reinforce import load_checkpoint,ReinforceAgent


def spec():return json.loads(s.SPEC.read_text())


def test_every_fixture_has_explicit_project_evs_and_unchanged_targets():
    value=spec();s.validate_spec(value)
    assert len(value['cases'])==6
    assert all(c[k].count(s.EV_LINE)==1 for c in value['cases'] for k in ('subject_team','other_team'))
    value['cases'][-1]['other_team']=value['cases'][-1]['other_team'].replace(s.EV_LINE+'\n','')
    with pytest.raises(ValueError,match='EVs'):s.validate_spec(value)


def test_official_validator_rejects_omitted_evs_and_checks_all_fixtures(tmp_path):
    original=json.loads((s.ROOT/'configs/acceptance-normalization-scenarios.json').read_text())
    target=tmp_path/'all-errors.json'
    with pytest.raises(ValueError,match='exactly 0 EVs'):
        s.validate_teams(original,target,DeadlineIO(time.monotonic()+12))
    result=json.loads(target.read_text())
    assert set(result)=={'original','instrumented'}
    assert all(len(v['teams'])==12 for v in result.values())
    assert all(t['errors'] and '0 EVs' in t['errors'][0] for v in result.values() for t in v['teams'])


def test_all_repaired_teams_pass_official_validator(tmp_path):
    result=s.validate_teams(spec(),tmp_path/'valid.json',DeadlineIO(time.monotonic()+12))
    assert all(len(v['teams'])==12 and all(not t['errors'] for t in v['teams']) for v in result.values())


def test_later_bad_fixture_is_not_hidden_by_first_success(tmp_path):
    value=spec();value['cases'][-1]['other_team']=value['cases'][-1]['other_team'].replace(s.EV_LINE+'\n','')
    with pytest.raises(ValueError,match='replace_cancel/other_team'):
        s.validate_teams(value,tmp_path/'last.json',DeadlineIO(time.monotonic()+12))
    data=json.loads((tmp_path/'last.json').read_text())
    assert all(not v['teams'][0]['errors'] and v['teams'][-1]['errors'] for v in data.values())


def test_listener_concurrent_future_is_awaited_without_error():
    async def check():
        future=concurrent.futures.Future()
        asyncio.get_running_loop().call_soon(future.set_result,None)
        # This is the exact type returned by pinned run_coroutine_threadsafe.
        await s.finish_listener(future)
        assert future.done()
    asyncio.run(check())


def test_old_direct_future_wait_trigger_is_reproduced():
    async def check():
        future=concurrent.futures.Future();future.set_result(None)
        with pytest.raises(TypeError):await asyncio.wait_for(future,1)
    asyncio.run(check())


def test_waits_for_valid_end_flush_and_exact_room(tmp_path):
    async def check():
        other=tmp_path/'other.log.json';other.write_text('{"roomid":"wrong","inputLog":[]}')
        wanted=tmp_path/'wanted.log.json';wanted.write_text('{')
        asyncio.get_running_loop().call_later(.03,lambda:wanted.write_text('{"roomid":"battle-gen1ou-test","inputLog":[]}'))
        assert await s.wait_end_record(tmp_path,'battle-gen1ou-test')==wanted
    asyncio.run(check())


def test_failed_preflight_keeps_every_scenario_unrequested(tmp_path):
    now=[0.];b=s.Ledger(tmp_path,spec(),clock=lambda:now[0])
    b.begin('preflight');now[0]=81;b.finish('preflight','expired')
    before=(tmp_path/'ledger.json').read_bytes();now[0]=100;b.finish('preflight')
    assert before==(tmp_path/'ledger.json').read_bytes()
    assert b.data['phases']['preflight']['overrun_seconds']==1
    with pytest.raises(ValueError,match='preflight'):b.begin('collection')
    assert b.data['requested']==0 and b.data['reserved']==12


def test_team_failure_precedes_any_readiness_or_server(tmp_path,monkeypatch):
    doc=tmp_path/'spec.md';doc.write_text('temporary preflight document')
    output=tmp_path/'out';output.mkdir()
    monkeypatch.setattr(s,'DOC',doc)
    def invalid(*args):raise ValueError('all fixture validation failed')
    def forbidden(*args,**kwargs):pytest.fail('server environment must not be reached')
    monkeypatch.setattr(s,'validate_teams',invalid)
    monkeypatch.setattr(s,'recording_environment',forbidden)
    monkeypatch.setattr(s,'LocalServer',forbidden)
    with pytest.raises(ValueError,match='all fixture'):s.preflight(output,DeadlineIO(time.monotonic()+3))


def test_case_accounting_does_not_count_unrequested_as_failures(tmp_path):
    ledger={'instances':[{'case':'wrap','engine':'original'}]}
    value=s.case_accounting(tmp_path,ledger)
    assert (value['planned'],value['reserved'],value['started'],value['failed'],value['unobserved'])==(12,12,1,1,11)
    assert value['passed']==value['probe_completed']==0


def test_budget_has_no_phase_borrowing_or_retries(tmp_path):
    now=[0.];b=s.Ledger(tmp_path,spec(),clock=lambda:now[0])
    assert b.begin('preflight')==80;now[0]=65;b.finish('preflight')
    assert b.begin('collection')==205
    b.request('wrap','original')
    with pytest.raises(ValueError):b.request('wrap','original')
    assert b.data['requested']==1
    now[0]=182
    with pytest.raises(TimeoutError,match='guard'):b.request('wrap','instrumented')
    b.finish('collection','guard');assert b.begin('audit')==247
    assert sum(p['maximum_seconds'] for p in b.data['phases'].values())==300


def test_instance_changed_source_fails_before_server_environment(tmp_path,monkeypatch):
    data={'critical_instance_inputs':{'instrumented':{'missing': '0'*64}},
        'specification_sha256':'0'*64,'checkpoint_sha256':'0'*64,'build_manifest_sha256':'0'*64}
    (tmp_path/'freeze.json').write_text(json.dumps(data));(tmp_path/'specification.json').write_text('{}')
    with pytest.raises(ValueError,match='specification changed'):
        s.instance_environment(tmp_path,tmp_path,'instrumented',DeadlineIO(time.monotonic()+2))
    assert not (tmp_path/'privileged/acceptance').exists()


@pytest.mark.parametrize('name',s.CASES)
def test_retained_offline_setup_evidence_covers_every_case(name):
    path=s.PREPARATION/f'offline-{name}-1/result.json'
    if not path.exists():pytest.skip('Optional retained engineering setup evidence absent')
    value=json.loads(path.read_text())
    assert value['passed'] and not value['live_transport_verified']
    assert value['committed_turns']==value['terminal_outcomes']==0
    assert value['turn']==1 and not value['opponent_choice_submitted']
    assert value['requests'][0]['side']['id']=='p1' and value['requests'][1]['side']['id']=='p2'
    if name=='replace_cancel':assert [v['operation'] for v in value['steps']]==['move 1','move 2','undo','move 1']


@pytest.mark.parametrize('name',s.CASES[:4])
def test_frozen_c0_samples_expected_id_on_engine_generated_menu(name):
    path=s.PREPARATION/f'offline-{name}-1/result.json'
    if not path.exists():pytest.skip('Optional retained engine fixture absent')
    # This is an offline projection of a synthetic first-turn request, not a
    # recorded live snapshot. Species/full initial public HP are known at start.
    value=json.loads(path.read_text());req=value['requests'][0];req['rqid']=1
    tracker=PublicTracker();tracker.role='p1'
    other=value['requests'][1]['side']['pokemon'][0]
    tracker.feed(['','switch',other['ident'].replace(':','a:',1),other['details'],'100/100'])
    obs,mapping=snapshot_request(req,1,tracker)
    cp=load_checkpoint(s.ROOT/spec()['checkpoint']);out=ReinforceAgent(cp,1).act(obs)
    c=next(c for c in spec()['cases'] if c['name']==name)
    assert out.chosen_action==c['sampled']
    assert asdict(out)==asdict(ReinforceAgent(cp,1).act(obs))
    assert all(p>0 for p in out.probabilities)
    assert obs.own_team[0].effective_stats is None
    assert 'partialtrappinglock' not in json.dumps(asdict(obs))


@pytest.mark.parametrize('key,value',[('maximum_instances',13),('maximum_seconds',301),('concurrency',2),('policy_seed',2)])
def test_changed_spec_is_rejected(key,value):
    data=spec();data[key]=value
    with pytest.raises(ValueError):s.validate_spec(data)
