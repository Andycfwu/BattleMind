"""No games or optimizer: real smoke phase orchestration with controlled substitutes."""
import asyncio
from copy import deepcopy
import json
import shutil
from types import SimpleNamespace
import pytest

from diagnostics import eligibility_smoke as smoke
from diagnostics import eligibility_compare as base
from diagnostics.acceptance_preflight import DeadlineIO
from battlemind.reinforce import Parameters


def test_frozen_scientific_settings_and_schedule():
    c=base.read(smoke.SPEC);smoke.validate_spec(c);plan=smoke.schedule(c)
    assert sum(e['games'] for e in plan)==45
    assert {p:sum(e['games'] for e in plan if e['phase']==p) for p in smoke.GAMES}==smoke.GAMES
    for arm in base.ARMS:
        assert [r['opponent'] for r in plan if r['phase']=='training' and r['arm']==arm]==['v2','v5','historical-c6']
    for e in plan:
        if e['phase']=='selection':
            pairs=[base.runner.scheduled_match(m+e['offset'],4) for m in c['selection_match_indices']]
            assert pairs[0][0]==pairs[1][0] and {p[1] for p in pairs}=={'a','b'}
        elif e['phase']!='diagnostic':
            assert len({(tuple(base.runner.scheduled_match(m+e['offset'],4)[0].values()),base.runner.scheduled_match(m+e['offset'],4)[1]) for m in range(4)})==4
    changed=deepcopy(c);changed['actor_multiplier']=10
    with pytest.raises(ValueError):smoke.validate_spec(changed)


@pytest.fixture
def controlled(tmp_path,monkeypatch):
    root=tmp_path/'smoke';monkeypatch.setattr(smoke,'OUTPUT',root);monkeypatch.setattr(smoke,'ENTRY',smoke.time.monotonic())
    calls=dict(collect=[],updates=[],phases=[])
    def forbidden(*a,**kw):raise AssertionError('Live/optimizer path in offline test')
    monkeypatch.setattr(base,'LocalServer',forbidden);monkeypatch.setattr(base.runner,'play_match',forbidden)
    monkeypatch.setattr(base,'controlled_update',forbidden);monkeypatch.setattr(smoke,'supervise',forbidden)
    monkeypatch.setattr(base,'listeners',lambda port:[])
    async def collect(root,index,io,*,context=None):
        assert context.experiment==smoke.EXPERIMENT and context.terminal_contract=='public-terminal-v2'
        l=context.ledger;entry=l.data['cells'][index];l.reserve(index)
        path=root/entry['path'];path.mkdir(parents=True)
        cp=base.load_checkpoint(base.candidate(root,entry['candidate']))
        records=[]
        for position,match in enumerate(context.match_indices or range(entry['games'])):
            l.request(index,position);records.append(dict(match=match,status='completed',winner='draw'))
        (path/'battles.jsonl').write_text(''.join(json.dumps(r)+'\n' for r in records))
        l.data['cells'][index].update(state='recorded',candidate_sha256=cp.sha256)
        l.write();calls['collect'].append((entry['phase'],entry['arm'],tuple(r['match'] for r in records)))
        return path
    def dual(root,path,parent,arm):
        assert path.parent.name=='training'
        return [SimpleNamespace(phase='training',arm=arm)],dict(legacy=[],acceptance=[])
    def update(parent,episodes):
        assert all(e.phase=='training' for e in episodes)
        calls['updates'].append(episodes[0].arm)
        actor=[list(r) for r in parent.parameters.actor];actor[0][0]=.001
        return Parameters(tuple(map(tuple,actor)),parent.parameters.value),dict(actor_delta_l2=.001,skipped=False)
    monkeypatch.setattr(base,'collect_cell',collect);monkeypatch.setattr(smoke,'dual',dual);monkeypatch.setattr(base,'batch_update',update)
    def worker(root,phase,l):
        calls['phases'].append(phase)
        if phase=='offline':
            for name in ('batches','checkpoints','selected'):(root/name).mkdir()
        elif phase=='preflight':
            (root/'inputs').mkdir();c=base.read(smoke.SPEC)
            shutil.copyfile(base.ROOT/c['initial']['path'],root/'inputs/initial.json')
            base.save(root/'freeze.json',dict(source={},inputs={},configuration=c))
        elif phase in ('training','selection','final'):
            asyncio.run(smoke.collection(root,phase,DeadlineIO(l.deadline(phase)-3)))
        elif phase=='diagnostic':
            i=len(l.data['cells'])-1;l.reserve(i);l.request(i,0);l.data['cells'][i]['state']='recorded';l.write()
        else:
            if not l.data.get('collection_failure'):
                assert smoke.choose(root,l.data['cells'])==base.read(root/'selection.json')
                for arm in ('initial',*base.ARMS):
                    assert base.sha256(base.candidate(root,arm))==base.read(root/'final-freeze.json')['checkpoints'][arm]
            base.save(root/'report.json',dict(test_fixture=True,collection_failure=l.data.get('collection_failure')))
    monkeypatch.setattr(smoke,'run_worker',worker)
    return root,calls,worker


def test_full_real_lifecycle_with_controlled_collection(controlled):
    root,calls,_=controlled
    assert smoke.main(root)
    assert calls['updates']==['legacy','acceptance']
    assert calls['phases']==list(smoke.PHASES[:-1])
    l=smoke.Ledger(root)
    assert {p:r['requested'] for p,r in l.data['phases'].items() if p in smoke.GAMES}==smoke.GAMES
    assert sum(n=='final' for n,_,_ in calls['collect'])==3
    assert all(matches==(0,2) for p,_,matches in calls['collect'] if p=='selection')
    before=(root/'ledger.json').read_bytes();l.close('again');l.finish('training',False,'again')
    assert (root/'ledger.json').read_bytes()==before
    with pytest.raises(FileExistsError):smoke.main(root)
    assert (root/'ledger.json').read_bytes()==before


@pytest.mark.parametrize('phase',['preflight','selection','final'])
def test_failure_stops_once_and_reports_never_requested(controlled,monkeypatch,phase):
    root,calls,worker=controlled
    def fail(root,p,l):
        if p==phase:raise ValueError('controlled failure')
        return worker(root,p,l)
    monkeypatch.setattr(smoke,'run_worker',fail)
    assert not smoke.main(root)
    l=smoke.Ledger(root)
    assert l.data['state']=='stopped' and base.read(root/'report.json')['collection_failure']
    assert l.data['phases'][phase]['requested']==0
    assert 'diagnostic' not in calls['phases']
    assert len(calls['updates'])==(0 if phase=='preflight' else 2)


def test_ledger_exhaustion_and_single_use(tmp_path):
    now=[0.];clock=lambda:now[0]
    l=smoke.Ledger.create(tmp_path,base.read(smoke.SPEC),clock=clock)
    with pytest.raises(ValueError):l.begin('training')
    l.begin('offline');now[0]=1;l.finish('offline',True)
    l.begin('preflight');now[0]=2;l.finish('preflight',True);l.begin('training');l.reserve(0)
    for i in range(4):l.request(0,i)
    with pytest.raises(ValueError):l.request(0,4)
    now[0]=l.deadline('training')-80
    with pytest.raises(ValueError):l.reserve(1)
    assert l.data['phases']['final']['requested']==0
    l.finish('training',False,'budget');l.close('budget');old=(tmp_path/'ledger.json').read_bytes()
    now[0]+=500;l.close('again');l.finish('training',False)
    assert (tmp_path/'ledger.json').read_bytes()==old


@pytest.mark.parametrize('phase',['selection','final','diagnostic'])
def test_evaluation_cannot_reach_eligibility_update(tmp_path,phase):
    base.save(tmp_path/'run.json',dict(terminal_contract='public-terminal-v2',trajectory_provenance=dict(phase=phase)))
    with pytest.raises(ValueError,match='Nontraining'):
        smoke.dual(tmp_path,tmp_path,None,'legacy')


def test_fixture_explicit_evs_and_separate_setup():
    c=base.read(smoke.SPEC);text=(base.ROOT/c['fixture']).read_text()
    assert 'EVs: 252 HP / 252 Atk / 252 Def / 252 SpA / 252 SpD / 252 Spe' in text
    assert c['fixture'] not in c['teams'] and c['games']['diagnostic']==1
    from diagnostics.acceptance_launch import scenario_environment
    e=scenario_environment({},base.ROOT/'a path with spaces.cjs',base.DERIVED,base.ROOT/'runs/private.json','terminal_clause')
    assert e['NODE_OPTIONS'].startswith('--require "') and '\\' not in e['NODE_OPTIONS']


def test_zero_request_partial_report_is_read_only(tmp_path):
    from diagnostics.eligibility_smoke_report import report_and_audit
    l=smoke.Ledger.create(tmp_path,base.read(smoke.SPEC))
    l.data['collection_failure']='preflight failed';l.write()
    before=(tmp_path/'ledger.json').read_bytes()
    report_and_audit(tmp_path,DeadlineIO(smoke.time.monotonic()+5))
    report=base.read(tmp_path/'report.json');verified=base.read(tmp_path/'verification.json')
    assert not report['functional_lifecycle_success'] and not report['targeted_terminal_coverage']
    assert verified['actual_updates']==verified['update_reconstructions']==verified['game_count']==0
    for phase,n in smoke.GAMES.items():
        assert report['phases'][phase]['requested']==report['phases'][phase]['reserved']==0
        assert report['phases'][phase]['never_requested']==n
        assert all(r['requested']==r['completed']==0 for r in report['phases'][phase]['arms'].values())
    assert (tmp_path/'ledger.json').read_bytes()==before
