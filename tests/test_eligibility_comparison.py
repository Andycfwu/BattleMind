"""Offline only: routing, schedule, outcome updates and single-use accounting."""
from copy import deepcopy
from dataclasses import asdict
import json
from pathlib import Path
import shutil
import pytest

from battlemind.environment import ROOT, sha256
from battlemind.reinforce import Checkpoint, Parameters, load_checkpoint
from battlemind.reinforce_training import update, gradients
from battlemind.runner import scheduled_match
from diagnostics import eligibility_compare as exp
from tests.test_reinforce import episode


@pytest.fixture
def config():return exp.read(exp.SPEC)


def test_equal_controlled_arms_and_fixed_opponents(config):
    exp.validate_spec(config);plan=exp.schedule(config)
    assert sum(e['games'] for e in plan)==2088
    for phase in ('training','selection'):
        arms=[]
        for arm in exp.ARMS:
            entries=[e for e in plan if e['phase']==phase and e['arm']==arm]
            arms.append([{k:(v.replace(arm,'ARM') if k in ('candidate','name') else v) for k,v in e.items() if k!='arm'} for e in entries])
        assert arms[0]==arms[1]
    assert {e['opponent'] for e in plan if e['phase']=='training'}=={'v2','v5','historical-c6'}
    assert config['actor_multiplier']==1 and config['actor_lr']==30 and config['value_lr']==.1
    assert [sum(e['games'] for e in plan if e['phase']=='final' and e['arm']==a) for a in ('initial',*exp.ARMS)]==[288]*3


def test_complete_blocks_and_selection_coverage(config):
    appearances={i:0 for i in range(4)}
    for e in exp.schedule(config):
        assert e['games']%4==0 and e['offset']%4==0
        for i in range(0,e['games'],4):
            block=[scheduled_match(e['offset']+i+j,4) for j in range(4)]
            assert len({(r['a'],r['b'],c) for r,c in block})==4
            if e['phase']=='selection' and e['arm']=='legacy' and e['candidate']=='legacy-c0':
                for team in block[0][0].values():appearances[team]+=1
    assert appearances=={0:8,1:8,2:7,3:7}


def test_six_updates_identical_math_and_empty_skip(turn_request,tracker):
    from battlemind.adapter import snapshot_request
    obs=snapshot_request(turn_request,1,tracker)[0]
    parent=Checkpoint(Parameters.initial(),'0'*64);eps=[episode(obs,1)]
    before=asdict(parent);actual,metrics=exp.batch_update(parent,eps)
    expected,old=update(parent,eps,30,.1)
    assert actual==expected and all(metrics[k]==v for k,v in old.items())
    unchanged,skipped=exp.batch_update(parent,[])
    assert unchanged==parent.parameters and skipped==dict(skipped=True,reason='no_eligible_episodes',episodes=0)
    assert asdict(parent)==before


@pytest.mark.parametrize('phase',['selection','final','diagnostic_verification','synthetic_probe'])
def test_nontraining_provenance_rejected(tmp_path,phase):
    cp=Checkpoint(Parameters.initial(),'0'*64)
    (tmp_path/'run.json').write_text(json.dumps(dict(trajectory_provenance=dict(phase=phase,purpose='on_policy_rollout',arm='legacy',experiment='eligibility-comparison-1',checkpoint_sha256=cp.sha256))))
    with pytest.raises(ValueError,match='Nontraining'):
        exp.dual_trajectories(tmp_path,tmp_path,cp,'legacy')


def test_actual_eligibility_routing_retained_copies(tmp_path):
    source=ROOT/'runs/trajectory-eligibility-verification-1/instrumented'
    if not source.exists():pytest.skip('Retained private inputs required')
    # Only a metadata copy is changed. Evidence/decisions are copied, not rewritten.
    run=tmp_path/'training';shutil.copytree(source,run)
    private=run/'privileged/acceptance';shutil.copytree(source.parent/'privileged/acceptance',private)
    (tmp_path/'inputs').mkdir();shutil.copyfile(source.parent/'inputs/acceptance-build.json',tmp_path/'inputs/acceptance-build.json')
    meta=exp.read(run/'run.json');cp=load_checkpoint(run/'reinforce-a.json')
    for arm,count in [('legacy',22),('acceptance',24)]:
        meta['trajectory_provenance'].update(phase='training',purpose='on_policy_rollout',arm=arm,experiment='eligibility-comparison-1')
        (run/'run.json').write_text(json.dumps(meta))
        eps,targets=exp.dual_trajectories(tmp_path,run,cp,arm)
        assert len(eps)==count and all(e.phase=='training' for e in eps)
        assert sum(t['reward'] is not None for t in targets['legacy'])==22
        assert sum(t['reward'] is not None for t in targets['acceptance'])==24
        with pytest.raises(ValueError):exp.dual_trajectories(tmp_path,run,cp,'acceptance' if arm=='legacy' else 'legacy')


def test_ledger_request_budget_and_stops(tmp_path,config):
    clock=[0.];l=exp.Ledger.create(tmp_path,config,clock=lambda:clock[0])
    with pytest.raises(ValueError):l.begin('training')
    l.begin('preflight');clock[0]=1;l.finish('preflight',True);l.begin('training');l.reserve(0)
    assert l.data['phases']['training']['reserved']==24 and l.data['phases']['training']['requested']==0
    l.request(0,0)
    with pytest.raises(ValueError):l.request(0,0)
    assert l.data['phases']['final']['requested']==0
    clock[0]=l.deadline('training')-65
    with pytest.raises(ValueError):l.request(0,1)
    l.finish('training',False,'budget');before=deepcopy(l.data['phases']['training']);clock[0]+=20
    l.finish('training',False,'again');assert l.data['phases']['training']==before
    l.close('partial');closed=(tmp_path/'ledger.json').read_bytes();clock[0]+=20;l.close('again')
    assert (tmp_path/'ledger.json').read_bytes()==closed
    with pytest.raises(FileExistsError):exp.Ledger.create(tmp_path,config)


def test_evaluation_rejects_optimizer_and_keeps_checkpoint(turn_request,tracker):
    from battlemind.adapter import snapshot_request
    obs=snapshot_request(turn_request,1,tracker)[0];cp=Checkpoint(Parameters.initial(),'0'*64)
    with pytest.raises(ValueError,match='Only compatible'):
        exp.batch_update(cp,[episode(obs,phase='final')])
    assert cp.parameters==Parameters.initial()


def test_selection_tie_earliest_separate_c0(tmp_path):
    cells=[]
    for arm in exp.ARMS:
        for n in (0,3,6):
            p=exp.candidate(tmp_path,f'{arm}-c{n}');p.parent.mkdir(parents=True,exist_ok=True)
            if not p.exists():p.write_text('fixed')
            for j in range(3):
                path=tmp_path/f'{arm}-{n}-{j}';path.mkdir()
                (path/'battles.jsonl').write_text(''.join(json.dumps(dict(match=i,status='completed',winner='draw'))+'\n' for i in range(20)))
                cells.append(dict(phase='selection',candidate=f'{arm}-c{n}',path=path.name,state='recorded',requested=20))
    assert {a:c['identity'] for a,c in exp.choose(tmp_path,cells)['choices'].items()}==dict(legacy='legacy-c0',acceptance='acceptance-c0')
