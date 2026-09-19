"""One bounded functional smoke; isolated outputs, never a full comparison."""
import time
ENTRY = time.monotonic()
import argparse
import asyncio
from collections import Counter
from dataclasses import asdict
import json
from pathlib import Path
import sys

if __package__ in (None, ''):
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import numpy as np
from battlemind import environment
from battlemind.environment import ROOT, sha256
from battlemind.terminal_evidence import PUBLIC_V2, validate_terminal
from battlemind.trajectory_eligibility import acceptance_trajectories, read, rows, BUILD
from diagnostics import eligibility_compare as base
from diagnostics.acceptance_launch import scenario_environment, scenario_readiness
from diagnostics.acceptance_preflight import DeadlineIO, required_inputs, supervise

SPEC = ROOT/'configs/eligibility-terminal-smoke.json'
MANIFEST = ROOT/'configs/eligibility-terminal-smoke-inputs.json'
OUTPUT = ROOT/'runs/eligibility-terminal-smoke-1'
EXPERIMENT = 'eligibility-terminal-smoke-1'
SECONDS = dict(offline=20, preflight=90, training=150, selection=120, final=120,
               diagnostic=30, reporting=50, cleanup=20)
PHASES = tuple(SECONDS)
GAMES = dict(training=24, selection=8, final=12, diagnostic=1)
save = base.save


def validate_spec(c):
    original = read(base.SPEC)
    equal = ('initial','historical_c6','teams','actor_multiplier','actor_lr','value_lr',
             'concurrency','host','turn_cap','timeout','run_timeout','training_panel','eligibility')
    if any(c[k] != original[k] for k in equal): raise ValueError('Original scientific settings changed')
    expected = dict(schema='eligibility-terminal-smoke-spec-1', experiment=EXPERIMENT,
        maximum_games=48, planned_games=45, maximum_seconds=600, seconds=SECONDS, games=GAMES,
        terminal_contract=PUBLIC_V2, seed=319000, selection_opponent='v2', final_opponent='v2',
        training_offsets=[0,4,8], selection_match_indices=[0,2], selection_offset=12, final_offset=12,
        selection_rule='most completed, mean completed R, earliest c0/c1',
        fixture='configs/fixtures/terminal-smoke-alakazam.txt', setup='diagnostics/terminal_smoke_setup.cjs',
        diagnostic_timeout=10, diagnostic_turn_cap=2, resume=False, retries=False)
    if any(c.get(k) != v for k,v in expected.items()): raise ValueError('Smoke specification differs')


def schedule(c):
    plan=[]
    for arm in base.ARMS:
        for j,opp in enumerate(c['training_panel']):
            plan.append(dict(phase='training',arm=arm,candidate=f'{arm}-c0',opponent=opp,
                games=4,offset=c['training_offsets'][j],seed=c['seed']+j,name=f'{arm}-vs-{opp}'))
    for n in (0,1):
        for arm in base.ARMS if n==0 else base.ARMS[::-1]:
            plan.append(dict(phase='selection',arm=arm,candidate=f'{arm}-c{n}',opponent=c['selection_opponent'],
                games=2,offset=c['selection_offset'],seed=c['seed']+100,name=f'{arm}-c{n}'))
    for arm in ('initial',*base.ARMS):
        plan.append(dict(phase='final',arm=arm,candidate=arm,opponent=c['final_opponent'],
            games=4,offset=c['final_offset'],seed=c['seed']+200,name=arm))
    plan.append(dict(phase='diagnostic',arm='synthetic',candidate='initial',opponent='initial',
        games=1,offset=0,seed=c['seed']+300,name='endless-clause'))
    return [dict(**r,path=f"{r['phase']}/{r['name']}",state='planned',reserved=0,requested=0) for r in plan]


class Ledger:
    def __init__(self, root, clock=time.monotonic):
        self.root=root; self.clock=clock; self.data=read(root/'ledger.json')
    @classmethod
    def create(cls, root, c, clock=time.monotonic, started=None):
        save(root/'ledger.json',dict(schema='eligibility-terminal-smoke-ledger-1',state='running',
            started=clock() if started is None else started,maximum_seconds=600,maximum_games=48,
            planned_games=45,unallocated_diagnostic_capacity=3,all_allocations_reserved=True,
            phases={p:dict(state='reserved',maximum_seconds=s,planned=GAMES.get(p,0),reserved=0,requested=0) for p,s in SECONDS.items()},
            cells=schedule(c),failure=None))
        return cls(root,clock)
    def reload(self): self.data=read(self.root/'ledger.json')
    def write(self):
        p=self.root/'ledger.pending';p.write_text(json.dumps(self.data,indent=2,allow_nan=False));p.replace(self.root/'ledger.json')
    def begin(self, phase):
        p=self.data['phases'][phase]
        if self.data['state']!='running' or p['state']!='reserved':raise ValueError('Consumed phase/ledger')
        if phase not in ('reporting','cleanup') and any(self.data['phases'][q]['state']!='finished' for q in PHASES[:PHASES.index(phase)]):
            raise ValueError('Earlier phase failed')
        start=self.clock();future=sum(SECONDS[q] for q in PHASES[PHASES.index(phase)+1:])
        p.update(state='running',start=start,deadline=min(start+SECONDS[phase],self.data['started']+600-future));self.write()
        if self.clock()>=p['deadline']:raise TimeoutError('No phase allocation remains')
    def deadline(self, phase):return self.data['phases'][phase]['deadline']
    def finish(self, phase, ok, reason=None):
        p=self.data['phases'][phase]
        if p['state']!='running':return
        now=self.clock();over=max(0,now-p['deadline']);complete=p['requested']==p['planned']
        p.update(state='finished' if ok and complete and not over else 'stopped',stop=now,seconds=now-p['start'],overrun_seconds=over,reason=reason);self.write()
    def reserve(self,index):
        r=self.data['cells'][index];p=self.data['phases'][r['phase']]
        guard=24 if r['phase']=='diagnostic' else 90
        if self.data['state']!='running' or p['state']!='running' or r['state']!='planned' or self.clock()+guard>p['deadline']-3:raise ValueError('Cell reservation unavailable')
        if p['reserved']+r['games']>p['planned']:raise ValueError('Reservation exceeds allocation')
        r.update(state='reserved',reserved=r['games']);p['reserved']+=r['games'];self.write()
    def request(self,index,match):
        r=self.data['cells'][index];p=self.data['phases'][r['phase']]
        guard=20 if r['phase']=='diagnostic' else 66
        if self.data['state']!='running' or p['state']!='running' or r['state'] not in ('reserved','running') or match!=r['requested'] or match>=r['games'] or self.clock()+guard>p['deadline']-3:raise ValueError('Request unavailable or repeated')
        r.update(state='running',requested=match+1);p['requested']+=1;self.write()
    def close(self,failure):
        if self.data['state']!='running':return
        for p in PHASES:self.finish(p,False,'interrupted')
        now=self.clock();elapsed=now-self.data['started']
        failure=failure or (None if all(p['state']=='finished' for p in self.data['phases'].values()) else 'Incomplete phases')
        if elapsed>600:failure=failure or 'Aggregate budget exceeded'
        self.data.update(state='stopped' if failure else 'finished',failure=failure,stop=now,
            seconds=elapsed,overrun_seconds=max(0,elapsed-600));self.write()


def preflight(root,io):
    base.clean_environment();c=read(SPEC);validate_spec(c)
    inputs=required_inputs(MANIFEST,io)
    for key in ('initial','historical_c6'):
        cp=base.load_checkpoint(ROOT/c[key]['path'])
        if cp.sha256!=c[key]['sha256']:raise ValueError('Required checkpoint differs')
    if base.load_checkpoint(ROOT/c['initial']['path']).parameters!=base.Parameters.initial():raise ValueError('Wrong initial parameters')
    base.artifacts();io.check('model compatibility')
    all_teams=[ROOT/t for t in c['teams']]+[ROOT/c['fixture']]
    original=base.inspect_server(ROOT/'.local/pokemon-showdown',all_teams,8000)
    payload=dict(format='gen1ou',teams=[dict(path=str(t),text=io.read_text(t)) for t in all_teams])
    checked=json.loads(io.command([base.executable('node'),str(ROOT/'scripts/inspect-server.cjs')],base.DERIVED,json.dumps(payload)))
    if checked!=original['validation']:raise ValueError('Derived team/rule validation differs')
    env=base.recording_environment(base.DERIVED,root/'privileged/readiness-recording',io=io)
    base.operational_preflight(base.DERIVED,env,root/'normal-readiness',io)
    for src,dest in [(SPEC,'specification.json'),(ROOT/c['document'],'specification.md'),
        (ROOT/c['initial']['path'],'inputs/initial.json'),(ROOT/c['historical_c6']['path'],'inputs/historical-c6.json'),
        (ROOT/'models/v4-supervised.json','inputs/predictor.json'),(ROOT/'runs/v5-acceptance/selected.json','inputs/v5.json'),
        (base.DERIVED/'acceptance-build.json','inputs/acceptance-build.json'),
        (ROOT/c['setup'],'preload with spaces/terminal setup.cjs')]:io.copy(src,root/dest)
    setup=root/'preload with spaces/terminal setup.cjs'
    # Zero-battle setup construction on the official engine; no choices committed.
    io.command([base.executable('node'),str(ROOT/'diagnostics/terminal_smoke_setup_check.cjs'),
        str(ROOT/'.local/pokemon-showdown'),str(ROOT/c['fixture']),str(setup),str(root/'offline-setup')],ROOT,max_seconds=8)
    launch=scenario_environment(env,setup,base.DERIVED,root/'privileged/readiness-setup.json','terminal_clause')
    scenario_readiness(setup,base.DERIVED,launch,root/'scenario-readiness',io)
    if (root/'privileged/readiness-setup.json').exists():raise ValueError('Readiness unexpectedly created a battle')
    source={n:inputs[n] for n in read(MANIFEST)['project_files']}
    for n,h in source.items():
        io.copy(ROOT/n,root/'source-snapshot'/n)
        if io.hash(root/'source-snapshot'/n)!=h:raise ValueError('Source freeze copy differs')
    save(root/'required-inputs.json',inputs)
    historical=list(read(ROOT/'runs/eligibility-comparison-replacement-1/historical-identities.json'))
    historical+=list(read(ROOT/'runs/eligibility-comparison-replacement-review-1/battle-partitions.json'))
    save(root/'historical-identities.json',historical)
    frozen_files=[*list((root/'inputs').glob('*')),root/'specification.json',root/'specification.md',
                  root/'required-inputs.json',root/'historical-identities.json',setup]
    save(root/'freeze.json',dict(schema='eligibility-terminal-smoke-freeze-1',configuration=c,source=source,
        inputs={p.relative_to(root).as_posix():io.hash(p) for p in frozen_files},schedule=schedule(c)))
    save(root/'preflight.json',dict(ok=True,original=original,required_files=len(inputs),startups=2,
        full_archive_scan=False,synthetic_setup_reserved_for_diagnostic=True))


def dual(root,path,parent,arm):
    meta=read(path/'run.json');p=meta['trajectory_provenance']
    if (p['phase']!='training' or p['purpose']!='on_policy_rollout' or p['arm']!=arm or
        p['experiment']!=EXPERIMENT or p['checkpoint_sha256']!=parent.sha256 or meta['terminal_contract']!=PUBLIC_V2):
        raise ValueError('Nontraining/cross-arm/stale/incorrect-contract input')
    # A shared terminal gate precedes either eligibility interpretation.
    events=rows(path/'events.jsonl')
    for b in rows(path/'battles.jsonl'):
        if b['status']=='completed':
            end=path/b['engine_record']['path']
            if sha256(end)!=b['engine_record']['sha256']:raise ValueError('End record changed')
            validate_terminal(b,read(end),[e for e in events if e.get('match')==b['match'] or 'match' not in e],contract=PUBLIC_V2,engine_build=BUILD)
    old,ot=base.trajectories(path,parent,'training')
    new,nt=acceptance_trajectories(path,parent,'training',base.evidence_for(root,path),terminal_contract=PUBLIC_V2)
    return old if arm=='legacy' else new,dict(legacy=ot,acceptance=nt)


def choose(root,cells):
    choices={};scores={}
    for arm in base.ARMS:
        for n in (0,1):
            selected=[r for r in cells if r['phase']=='selection' and r['candidate']==f'{arm}-c{n}']
            if len(selected)!=1 or selected[0]['state']!='recorded' or selected[0]['requested']!=2:raise ValueError('Selection incomplete')
            scores[f'{arm}-c{n}']=list(base.selection_score(rows(root/selected[0]['path']/'battles.jsonl')))
        n=max((0,1),key=lambda n:(*scores[f'{arm}-c{n}'],-n))
        key=f'{arm}-c{n}';choices[arm]=dict(identity=key,sha256=sha256(base.candidate(root,key)))
    return dict(choices=choices,scores=scores,rule='most completed, mean completed R, earliest c0/c1')


async def collection(root,phase,io):
    l=Ledger(root);c=base.frozen(root,io)['configuration']
    for arm in base.ARMS if phase=='training' else (None,):
        entries=[(i,e) for i,e in enumerate(l.data['cells']) if e['phase']==phase and (arm is None or e['arm']==arm)]
        parent=base.load_checkpoint(base.candidate(root,f'{arm}-c0')) if arm else None
        episodes=[];paths=[]
        if arm:save(root/f'batches/{arm}-manifest.json',dict(parent_sha256=parent.sha256,schedule=[e for _,e in entries],terminal_contract=PUBLIC_V2))
        for index,entry in entries:
            l.reload()
            context=base.CollectionContext(l,EXPERIMENT,PUBLIC_V2,
                tuple(c['selection_match_indices']) if phase=='selection' else None)
            path=await base.collect_cell(root,index,io,context=context)
            if arm:
                admitted,targets=dual(root,path,parent,arm);episodes+=admitted;paths.append(entry['path'])
                save(path/'eligibility.json',targets);io.check('dual eligibility')
        if arm:
            if not episodes:raise ValueError('Smoke batch has no eligible trajectories')
            parameters,metrics=base.batch_update(parent,episodes);io.check('smoke update')
            if not np.isfinite(metrics['actor_delta_l2']) or metrics['actor_delta_l2']<=0:raise ValueError('No finite actor change')
            child=base.save_checkpoint(base.candidate(root,f'{arm}-c1'),parameters,
                dict(experiment=EXPERIMENT,smoke_only=True,arm=arm,parent_sha256=parent.sha256,run_paths=paths,terminal_contract=PUBLIC_V2))
            save(root/f'batches/{arm}-update.json',dict(parent_sha256=parent.sha256,checkpoint_sha256=child.sha256,
                run_paths=paths,metrics=metrics,eligibility=c['eligibility'][arm]))
            print(f'{arm}: one smoke update, {len(episodes)} eligible episodes',flush=True)
    l.reload()
    if phase=='selection':
        selected=choose(root,l.data['cells']);save(root/'selection.json',selected)
        for arm,record in selected['choices'].items():io.copy(base.candidate(root,record['identity']),root/f'selected/{arm}.json')
        save(root/'final-freeze.json',dict(selection_sha256=io.hash(root/'selection.json'),
            checkpoints={a:io.hash(base.candidate(root,a)) for a in ('initial',*base.ARMS)}))
    base.frozen(root,io)


async def diagnostic(root,io):
    from diagnostics.terminal_smoke_probe import run_probe
    l=Ledger(root);index=next(i for i,e in enumerate(l.data['cells']) if e['phase']=='diagnostic')
    l.reserve(index);l.request(index,0)
    result=await run_probe(root,io)
    l.reload();l.data['cells'][index].update(state='recorded',run_id=result['run_id'],coverage=result['coverage']);l.write()


def report(root,io):
    from diagnostics.eligibility_smoke_report import report_and_audit
    report_and_audit(root,io)


def worker(root,phase,until):
    l=Ledger(root)
    if l.data['state']!='running' or l.data['phases'][phase]['state']!='running' or until!=l.deadline(phase)-3:raise ValueError('Unreserved worker')
    io=DeadlineIO(until)
    if phase=='offline':
        for name in ('batches','checkpoints','selected'):(root/name).mkdir(exist_ok=False)
        command=[sys.executable,'-B','-m','pytest','-q','tests/test_eligibility_smoke.py','tests/test_terminal_evidence.py',
                 'tests/test_eligibility_startup.py','-m','not integration','--junitxml='+str(root/'offline.xml')]
        with (root/'tests-console.txt').open('x') as log:supervise(command,io,log)
    elif phase=='preflight':preflight(root,io)
    elif phase=='reporting':report(root,io)
    elif phase=='diagnostic':asyncio.run(diagnostic(root,io))
    else:asyncio.run(collection(root,phase,io))


def run_worker(root,phase,l):
    until=l.deadline(phase)-3
    with (root/f'{phase}-console.txt').open('x') as log:
        supervise([sys.executable,'-B',str(Path(__file__).resolve()),'--output',str(root),'--worker',phase,'--until',str(until)],
            DeadlineIO(until),log,record=lambda r:save(root/f'{phase}-process.json',r))


def main(root):
    if root.resolve()!=OUTPUT.resolve():raise ValueError('Only the one fresh authorized smoke output')
    c=read(SPEC);validate_spec(c);root.mkdir(parents=True,exist_ok=False)
    l=Ledger.create(root,c,started=ENTRY);failure=None
    try:
        for phase in PHASES[:-2]:
            l.begin(phase);run_worker(root,phase,l);l.reload();l.finish(phase,True)
            if l.data['phases'][phase]['state']!='finished':raise ValueError('Incomplete phase')
    except BaseException as exc:
        failure=f'{type(exc).__name__}: {exc}';l.reload()
        for p in PHASES:l.finish(p,False,failure)
    finally:
        l.data['collection_failure']=failure;l.write()
        try:
            l.begin('reporting');run_worker(root,'reporting',l);l.reload();l.finish('reporting',True)
        except BaseException as exc:
            failure=failure or f'Report: {type(exc).__name__}: {exc}';l.reload();l.finish('reporting',False,str(exc))
        left=[]
        try:
            l.begin('cleanup');left=base.listeners(8000)
            if left:failure=failure or 'Remaining server listeners'
        except BaseException as exc:failure=failure or f'Cleanup: {exc}'
        finally:l.finish('cleanup',not failure);l.close(failure)
        save(root/'closure.json',dict(ledger_sha256=sha256(root/'ledger.json'),remaining_listeners=left,
            failure=l.data['failure'],seconds=l.data['seconds'],overrun_seconds=l.data['overrun_seconds']))
    print(json.dumps(dict(state=l.data['state'],failure=l.data['failure'],seconds=l.data['seconds'],
        requested={p:r['requested'] for p,r in l.data['phases'].items()}),indent=2))
    return l.data['state']=='finished'


if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('--output',type=Path,default=OUTPUT)
    p.add_argument('--worker',choices=PHASES[:-1]);p.add_argument('--until',type=float);a=p.parse_args()
    if a.worker:worker(a.output,a.worker,a.until)
    else:raise SystemExit(0 if main(a.output) else 1)
