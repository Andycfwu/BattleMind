"""Offline tests for the targeted harness: no server/engine construction or games."""
from dataclasses import FrozenInstanceError, asdict
import json
from pathlib import Path

import pytest

from diagnostics import acceptance_scenarios as probe
from battlemind.adapter import PublicTracker, snapshot_request, resolve_action
from battlemind.acceptance import ClientRecorder, read_chain, validate_decision
from battlemind.labels import snapshot_hash
from battlemind.reinforce import load_checkpoint, ReinforceAgent


@pytest.fixture
def spec():return json.loads(probe.SPEC.read_text())


def test_ledger_reserves_twelve_without_requesting_and_rejects_start(tmp_path,spec):
    b=probe.Ledger(tmp_path,spec,clock=lambda:0.)
    assert (b.data['planned'],b.data['reserved'],b.data['requested'])==(12,12,0)
    with pytest.raises(ValueError,match='preflight'):b.begin('collection')
    assert b.data['requested']==0


def test_expiration_and_repeated_stop_are_immutable(tmp_path,spec):
    now=[0.];b=probe.Ledger(tmp_path,spec,clock=lambda:now[0])
    b.begin('preflight');now[0]=61;b.finish('preflight','expired')
    before=(tmp_path/'ledger.json').read_bytes()
    now[0]=100;b.finish('preflight')
    assert before==(tmp_path/'ledger.json').read_bytes()
    assert b.data['phases']['preflight']['elapsed_seconds']==61
    assert b.data['phases']['preflight']['overrun_seconds']==1
    with pytest.raises(ValueError):b.begin('collection')
    assert b.data['requested']==0


def test_complete_schedule_no_retry_and_reserves_audit_cleanup(tmp_path,spec):
    now=[0.];b=probe.Ledger(tmp_path,spec,clock=lambda:now[0])
    b.begin('preflight');now[0]=12;b.finish('preflight');end=b.begin('collection')
    assert end==212
    for n,name in enumerate(probe.CASES):
        for engine in ('original','instrumented'):
            b.request(name,engine);now[0]+=1
    with pytest.raises(TimeoutError):b.request('wrap','original')
    b.finish('collection');assert b.begin('audit')==49
    assert b.data['requested']==12


def test_partial_schedule_guard_does_not_spend_slot(tmp_path,spec):
    now=[0.];b=probe.Ledger(tmp_path,spec,clock=lambda:now[0])
    b.begin('preflight');b.finish('preflight');b.begin('collection')
    with pytest.raises(ValueError):b.request('clamp','original')
    assert b.data['requested']==0
    now[0]=181
    with pytest.raises(TimeoutError):b.request('wrap','original')
    assert b.data['requested']==0


@pytest.mark.parametrize('key,value',[('maximum_instances',13),('maximum_seconds',301),('concurrency',2),('turn_limit',3),('historical_scan',True)])
def test_fixed_limits_reject_drift(spec,key,value):
    spec[key]=value
    with pytest.raises(ValueError):probe.validate_spec(spec)


def request_fixture(name):
    names={'wrap':('Dragonite',['thunderbolt','wrap'],'Chansey'),
        'clamp':('Cloyster',['surf','clamp'],'Chansey'),
        'fight':('Rhydon',['rockslide','rest'],'Dragonite'),
        'struggle':('Alakazam',['struggle'],'Chansey')}
    species,moves,opponent=names[name]
    ownmoves=['psychic','recover'] if name=='struggle' else moves
    req={'rqid':1,'active':[{'moves':[{'id':m,'move':m,'pp':8,'maxpp':8,'target':'normal','disabled':False} for m in moves],
        **({'maybeLocked':True} if name!='struggle' else {})}],
        'side':{'id':'p1','pokemon':[{'ident':f'p1: {species}','details':species,'condition':'323/323',
            'active':True,'moves':ownmoves,'stats':{'atk':777}}]}}
    tracker=PublicTracker();tracker.role='p1'
    tracker.feed(['','switch',f'p2a: {opponent}',opponent,'100/100'])
    return req,tracker


@pytest.mark.parametrize('name',probe.CASES[:4])
def test_synthetic_request_c0_sampling_legal_and_immutable(name,spec,tmp_path):
    req,tracker=request_fixture(name);obs,mapping=snapshot_request(req,1,tracker)
    cp=load_checkpoint(probe.ROOT/spec['checkpoint']);agent=ReinforceAgent(cp,1)
    evaluation=asdict(agent.act(obs));expected=next(c['sampled'] for c in spec['cases'] if c['name']==name)
    assert evaluation['chosen_action']==expected
    assert asdict(ReinforceAgent(cp,1).act(obs))==evaluation
    data=asdict(obs);row={'observation':data,'snapshot_sha256':snapshot_hash(data),'legal_mapping':mapping,
        'chosen_action':evaluation['chosen_action'],'command':resolve_action(expected,obs,mapping),
        'policy_evaluation':evaluation}
    # Use serialization just like live journaling; tuple/list distinction is wire-only.
    row=json.loads(json.dumps(row));validate_decision(row,req,[1])
    with pytest.raises(FrozenInstanceError):obs.turn=9
    req['side']['pokemon'][0]['stats']['atk']=1
    req['opponent_private']={'moves':['explosion'],'rng':[99]}
    obs2,_=snapshot_request(req,1,tracker)
    assert obs==obs2
    client=ClientRecorder(tmp_path/'own.jsonl','1'*32,'2'*64)
    client.request('battle-gen1ou-fixture',json.dumps(req))
    client.decision(row,'battle-gen1ou-fixture','p1')
    aid,wire=client.begin_send(row['command'],'battle-gen1ou-fixture')
    client.send_result(aid,True);client.close()
    trace=read_chain(tmp_path/'own.jsonl','1'*32,'2'*64,'client')
    assert next(e for e in trace if e['kind']=='attempt')['sampled_probability']>0
    assert wire==row['command']+'|'+aid


def test_protocol_inputs_have_no_fake_probabilities(tmp_path):
    req,tracker=request_fixture('wrap');obs,mapping=snapshot_request(req,1,tracker)
    chosen=obs.legal_actions[0].id
    row={'record_kind':'protocol_test_input','excluded_from_training':True,'observation':asdict(obs),
        'snapshot_sha256':snapshot_hash(asdict(obs)),'legal_mapping':mapping,'chosen_action':chosen,
        'command':resolve_action(chosen,obs,mapping)}
    row=json.loads(json.dumps(row));client=ClientRecorder(tmp_path/'protocol.jsonl','1'*32,'2'*64)
    client.request('battle-gen1ou-fixture',json.dumps(req));client.decision(row,'battle-gen1ou-fixture','p1')
    aid,_=client.begin_send(row['command'],'battle-gen1ou-fixture');client.send_result(aid,True)
    cancel,_=client.begin_cancel('battle-gen1ou-fixture',1,'p1');client.send_result(cancel,True);client.close()
    trace=read_chain(tmp_path/'protocol.jsonl','1'*32,'2'*64,'client')
    attempt=next(e for e in trace if e['kind']=='attempt')
    assert attempt['sampled_probability'] is None and 'policy_evaluation' not in attempt['decision']


def test_no_production_hooks_are_replaced_by_setup():
    text=probe.SETUP.read_text()
    assert 'Battle.prototype.makeRequest = ' in text
    for forbidden in ('prototype.choose =','prototype.chooseMove =','prototype.commitChoices =',
        'prototype._writeLine =','battlemind-acceptance.js','Math.random =','forceRandomChance'):
        assert forbidden not in text
    assert "this.resetRNG([1, 2, 3, 4])" in text
    assert "flag:'wx'" in text and "++count !== 1" in text
