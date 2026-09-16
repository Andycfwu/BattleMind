"""Offline checks of the new allocation/preparation boundary; no server starts."""
import json
import time
from pathlib import Path

import pytest

from battlemind.environment import sha256
from diagnostics import acceptance_scenarios_launch as s
from diagnostics.acceptance_preflight import DeadlineIO


def spec():return json.loads(s.SPEC.read_text())


def test_cases_and_fixtures_are_identical_to_ev_repaired_plan():
    current=spec();s.validate_spec(current)
    prior=json.loads((s.ROOT/'configs/acceptance-normalization-replacement.json').read_text())
    assert current['cases']==prior['cases']
    assert current['phases']==prior['phases']
    assert ' ' in str(s.SETUP) and s.PREPARATION in s.SETUP.parents


@pytest.mark.parametrize('field,value',[('maximum_startups',3),('maximum_seconds',121),('order',['instrumented','original'])])
def test_preparation_limits_are_fixed(field,value):
    current=spec();current['preparation'][field]=value
    with pytest.raises(ValueError,match='Preparation'):s.validate_spec(current)


def fixture(tmp_path,monkeypatch):
    monkeypatch.setattr(s,'PREPARATION',tmp_path);monkeypatch.setattr(s,'ROOT',tmp_path)
    path=tmp_path/'input.cjs';path.write_text('unchanged')
    report={'failure':None,'started_probes':['original','instrumented'],
        'completed_probes':['original','instrumented'],'remaining_listeners':[],'elapsed_seconds':12}
    (tmp_path/'report.json').write_text(json.dumps(report))
    (tmp_path/'offline-freeze.json').write_text(json.dumps({'files':{'input.cjs':sha256(path)}}))
    return path,report


def test_fresh_complete_preparation_passes_without_starting_servers(tmp_path,monkeypatch):
    fixture(tmp_path,monkeypatch)
    monkeypatch.setattr(s,'scenario_readiness',lambda *a,**k:pytest.fail('No new preparation startup'))
    assert s.verified_preparation(DeadlineIO(time.monotonic()+2))['files']


def test_stale_preparation_source_is_not_bypassed(tmp_path,monkeypatch):
    path,_=fixture(tmp_path,monkeypatch);path.write_text('changed')
    with pytest.raises(ValueError,match='stale'):s.verified_preparation(DeadlineIO(time.monotonic()+2))


@pytest.mark.parametrize('field,value',[('failure','failed'),('completed_probes',['original']),
    ('remaining_listeners',[{'host':'127.0.0.1'}]),('elapsed_seconds',121)])
def test_failed_or_partial_preparation_is_ineligible(tmp_path,monkeypatch,field,value):
    _,report=fixture(tmp_path,monkeypatch);report[field]=value
    (tmp_path/'report.json').write_text(json.dumps(report))
    with pytest.raises(ValueError,match='preparation required'):s.verified_preparation(DeadlineIO(time.monotonic()+2))


def test_no_live_request_before_success_or_after_consumed_slot(tmp_path):
    now=[0.];ledger=s.Ledger(tmp_path,spec(),clock=lambda:now[0])
    with pytest.raises(ValueError):ledger.begin('collection')
    ledger.begin('preflight');ledger.finish('preflight');ledger.begin('collection')
    ledger.request('wrap','original')
    with pytest.raises(ValueError):ledger.request('wrap','original')
    assert ledger.data['requested']==1
    now[0]=141;ledger.finish('collection','deadline')
    before=(tmp_path/'ledger.json').read_bytes();now[0]=200;ledger.finish('collection')
    assert (tmp_path/'ledger.json').read_bytes()==before
    assert ledger.data['phases']['collection']['overrun_seconds']==1
