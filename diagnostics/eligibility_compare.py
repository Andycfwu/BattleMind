"""Single-use controlled eligibility learning experiment; no historical recovery."""
import time
ENTRY = time.monotonic()
import argparse
import asyncio
from collections import Counter
from contextlib import contextmanager
from dataclasses import asdict, dataclass
import json
import os
from pathlib import Path
import shutil
import sys

if __package__ in (None, ''):
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import psutil
from battlemind import runner
from battlemind.acceptance import read_chain, validate_acceptance
from battlemind.acceptance_build import recording_environment, verify_build
from battlemind.actor_step import controlled_update
from battlemind.adapter import resolve_action
from battlemind.adaptation_experiment import artifacts
from battlemind.dataset import load_predictor
from battlemind.environment import ROOT, LocalServer, inspect_server, executable, sha256
from battlemind.labels import read_jsonl, label_summary
from battlemind.learned_policy import load_checkpoint as load_v5
from battlemind.policies import make_policy
from battlemind.reinforce import Parameters, load_checkpoint, save_checkpoint
from battlemind.reinforce_training import audit_run, trajectories
from battlemind.reinforce_experiment import selection_score
from battlemind.reporting import JsonlWriter, known_gen1_warning, summarize
from battlemind.schema import snapshot_from_dict
from battlemind.trajectory_eligibility import AcceptanceEvidence, PROVENANCE, natural_reward, BUILD, BUILD_MANIFEST
from diagnostics.acceptance_live_verify import recorded_factories, save
from diagnostics.acceptance_preflight import DeadlineIO, required_inputs, supervise
from diagnostics.acceptance_readiness import operational_preflight, listeners
from diagnostics.eligibility_verify import clean_environment

SPEC = ROOT/'configs/eligibility-comparison.json'
INPUTS = ROOT/'configs/eligibility-comparison-inputs.json'
OUTPUT = ROOT/'runs/eligibility-comparison-1'
REPLACEMENT_OUTPUT = ROOT/'runs/eligibility-comparison-replacement-1'
DERIVED = ROOT/'.local/pokemon-showdown-acceptance-v2-r5'
ARMS = ('legacy', 'acceptance')
PHASES = ('preflight', 'training', 'selection', 'final', 'reporting')
SECONDS = dict(preflight=100, training=1250, selection=500, final=1250, reporting=360)
GAMES = dict(training=864, selection=360, final=864)


def read(path): return json.loads(path.read_text())


def specification_paths(root):
    # Each named attempt owns a fresh specification/manifest; workers resolve the
    # same pair from their output path. This is not an arbitrary-output or resume API.
    if root.resolve() == OUTPUT.resolve():
        return SPEC, INPUTS
    if root.resolve() == REPLACEMENT_OUTPUT.resolve():
        return (ROOT/'configs/eligibility-comparison-replacement.json',
                ROOT/'configs/eligibility-comparison-replacement-inputs.json')
    raise ValueError('Single fixed fresh experiment only')


def schedule(c):
    plan=[]
    for batch in range(1,7):
        for arm in ARMS if batch%2 else ARMS[::-1]:
            for j,opp in enumerate(c['training_panel']):
                plan.append(dict(phase='training',arm=arm,batch=batch,candidate=f'{arm}-c{batch-1}',
                    opponent=opp,games=24,offset=0,seed=c['seed']+100*batch+j,name=f'{arm}-b{batch}-vs-{opp}'))
    for candidate in (0,3,6):
        for arm in ARMS if candidate!=3 else ARMS[::-1]:
            for j,opp in enumerate(c['selection_panel']):
                plan.append(dict(phase='selection',arm=arm,candidate=f'{arm}-c{candidate}',opponent=opp,
                    games=20,offset=c['selection_offsets'][j],seed=c['seed']+5000+j,name=f'{arm}-c{candidate}-vs-{opp}'))
    final=('initial',*ARMS)
    for repeat in range(2):
        for j,opp in enumerate(c['final_panel']):
            offset=(repeat+j)%3
            for arm in final[offset:]+final[:offset]:
                plan.append(dict(phase='final',arm=arm,candidate=arm,opponent=opp,games=24,offset=0,
                    seed=c['seed']+10000+100*repeat+j,name=f'{arm}-r{repeat}-vs-{opp}'))
    return plan


def validate_spec(c):
    if c['schema']!='eligibility-comparison-spec-1' or c['games']!=GAMES or c['seconds']!=SECONDS:
        raise ValueError('Unapproved experiment allocations')
    expected=dict(maximum_games=2088,maximum_seconds=3600,offline_reserve_seconds=120,cleanup_seconds=20,
        actor_multiplier=1,actor_lr=30.0,value_lr=.1,updates=6,candidates=[0,3,6],
        concurrency=1,host='127.0.0.1',turn_cap=300,timeout=60,run_timeout=300,
        training_panel=['v2','v5','historical-c6'],selection_panel=['v2','v5','historical-c6'],
        final_panel=['random','max','v2','v5','historical-c0','historical-c6'],
        selection_offsets=[0,8,20],
        eligibility={'legacy':'legacy-v1','acceptance':'acceptance-v1'},resume=False,retries=False,synthetic_setup=False)
    if any(c.get(k)!=v for k,v in expected.items()): raise ValueError('Scientific configuration changed')
    if c['teams']!=read(ROOT/'configs/milestone2.json')['teams']: raise ValueError('Team pool changed')
    if Counter({p:sum(e['games'] for e in schedule(c) if e['phase']==p) for p in GAMES})!=GAMES:
        raise ValueError('Schedule allocation mismatch')


class Ledger:
    def __init__(self,root,clock=time.monotonic):
        self.root=root;self.clock=clock;self.data=read(root/'ledger.json')
    @classmethod
    def create(cls,root,c,clock=time.monotonic,started=None):
        now=clock() if started is None else started
        save(root/'ledger.json',dict(schema='eligibility-comparison-ledger-1',state='running',started=now,
            maximum_seconds=3600,offline_reserve_seconds=120,cleanup_seconds=20,
            all_allocations_reserved_before_training=True,
            phases={p:dict(state='reserved',maximum_seconds=SECONDS[p],planned=GAMES.get(p,0),reserved=0,requested=0) for p in PHASES},
            cells=[dict(**e,path=f"{e['phase']}/{e['name']}",state='planned',reserved=0,requested=0) for e in schedule(c)],failure=None))
        return cls(root,clock)
    def reload(self): self.data=read(self.root/'ledger.json')
    def write(self):
        target=self.root/'ledger.pending';target.write_text(json.dumps(self.data,indent=2,allow_nan=False));target.replace(self.root/'ledger.json')
    def begin(self,phase):
        p=self.data['phases'][phase]
        if self.data['state']!='running' or p['state']!='reserved': raise ValueError('Consumed ledger/phase')
        if phase!='reporting' and any(self.data['phases'][q]['state']!='finished' for q in PHASES[:PHASES.index(phase)]):
            raise ValueError('Earlier phase has not passed')
        p.update(state='running',start=self.clock());self.write()
    def deadline(self,phase):
        p=self.data['phases'][phase]
        future=sum(SECONDS[q] for q in PHASES[PHASES.index(phase)+1:])+20
        return min(p['start']+p['maximum_seconds'],self.data['started']+3480-future)
    def finish(self,phase,ok,reason=None):
        p=self.data['phases'][phase]
        if p['state']!='running': return
        now=self.clock();over=max(0,now-self.deadline(phase))
        complete=phase not in GAMES or p['requested']==p['planned']
        p.update(state='finished' if ok and not over and complete else 'stopped',stop=now,
            seconds=now-p['start'],overrun_seconds=over,reason=reason)
        self.write()
    def reserve(self,index):
        r=self.data['cells'][index];p=self.data['phases'][r['phase']]
        if self.data['state']!='running' or p['state']!='running' or r['state']!='planned' or self.clock()+90>self.deadline(r['phase']):
            raise ValueError('Cell reservation exhausted or repeated')
        if p['reserved']+r['games']>p['planned']: raise ValueError('Game budget exhausted')
        r.update(state='reserved',reserved=r['games']);p['reserved']+=r['games'];self.write()
    def request(self,index,match):
        r=self.data['cells'][index];p=self.data['phases'][r['phase']]
        if self.data['state']!='running' or p['state']!='running' or r['state'] not in ('reserved','running') or match!=r['requested'] or match>=r['games'] or self.clock()+66>self.deadline(r['phase']):
            raise ValueError('Actual request guard exhausted/repeated')
        r.update(state='running',requested=match+1);p['requested']+=1;self.write()
    def close(self,failure):
        if self.data['state']!='running': return
        for phase in PHASES:self.finish(phase,False,'interrupted')
        now=self.clock();elapsed=now-self.data['started']
        failure=failure or (None if all(p['state']=='finished' for p in self.data['phases'].values()) else 'Incomplete phases')
        if elapsed+120>3600:failure=failure or 'Aggregate allocation exceeded'
        self.data.update(state='stopped' if failure else 'finished',failure=failure,stop=now,
            process_seconds=elapsed,charged_seconds=elapsed+120,overrun_seconds=max(0,elapsed+120-3600));self.write()


def candidate(root,identity):
    if identity in ('initial','historical-c0','legacy-c0','acceptance-c0'): return root/'inputs/initial.json'
    if identity=='historical-c6':return root/'inputs/historical-c6.json'
    if identity in ARMS:return root/f'selected/{identity}.json'
    arm,number=identity.split('-c')
    if arm not in ARMS or int(number) not in range(1,7):raise ValueError('Unknown candidate')
    return root/f'checkpoints/{arm}/c{number}.json'


def opponent(root,name):
    if name=='v5':return 'learned-score',root/'inputs/v5.json'
    if name in ('random','max','v2'):return {'random':'random','max':'max-base-power','v2':'gen1-heuristic'}[name],None
    return 'reinforce',candidate(root,name)


def frozen(root,io):
    f=read(root/'freeze.json')
    for name,h in f['source'].items():
        if io.hash(ROOT/name)!=h:raise ValueError('Source changed: '+name)
    for name,h in f['inputs'].items():
        if io.hash(root/name)!=h:raise ValueError('Frozen input changed: '+name)
    return f


def preflight(root,io):
    spec,manifest=specification_paths(root)
    clean_environment();c=read(spec);validate_spec(c)
    inputs=required_inputs(manifest,io); models={}
    for key in ('initial','historical_c6'):
        r=c[key];p=ROOT/r['path']
        models[key]=load_checkpoint(p)
        if io.hash(p)!=r['sha256']:raise ValueError('Required original checkpoint changed')
    if models['initial'].parameters!=Parameters.initial():raise ValueError('Wrong initialization')
    artifacts();io.check('strict model validation')
    original=inspect_server(ROOT/'.local/pokemon-showdown',[ROOT/t for t in c['teams']],8000)
    env=recording_environment(DERIVED,root/'privileged/readiness-acceptance',io=io)
    operational_preflight(DERIVED,env,root/'readiness',io)
    payload=dict(format='gen1ou',teams=[dict(path=str(ROOT/t),text=io.read_text(ROOT/t)) for t in c['teams']])
    parsed=json.loads(io.command([executable('node'),str(ROOT/'scripts/inspect-server.cjs')],DERIVED,json.dumps(payload)))
    if parsed!=original['validation']:raise ValueError('Derived rules differ')
    for src,dst in ((ROOT/c['initial']['path'],'inputs/initial.json'),(ROOT/c['historical_c6']['path'],'inputs/historical-c6.json'),
        (ROOT/'models/v4-supervised.json','inputs/predictor.json'),(ROOT/'runs/v5-acceptance/selected.json','inputs/v5.json'),
        (DERIVED/'acceptance-build.json','inputs/acceptance-build.json'),(spec,'specification.json'),(ROOT/c['document'],'specification.md')):
        io.copy(src,root/dst)
    source={name:inputs[name] for name in read(manifest)['project_files']}
    for name,h in source.items():
        io.copy(ROOT/name,root/'source-snapshot'/name)
        if io.hash(root/'source-snapshot'/name)!=h:raise ValueError('Freeze copy mismatch')
    save(root/'required-inputs.json',inputs)
    historical=[]
    for name in ('reinforce-main','actor-step-acceptance'):
        historical+=list(read(ROOT/'runs'/name/'ledger.json')['battle_partitions'])
    for name in ('acceptance-instrumented-only-1','trajectory-eligibility-verification-1'):
        p=ROOT/'runs'/name/'instrumented';h=io.hash(p/'run.json')
        historical += [f"{h}:{b['match']}" for b in read_jsonl(p/'battles.jsonl')]
    save(root/'historical-identities.json',historical)
    freeze=dict(schema='eligibility-comparison-freeze-1',configuration=c,source=source,schedule=schedule(c),
        inputs={p.relative_to(root).as_posix():io.hash(p) for p in [*list((root/'inputs').glob('*')),root/'specification.json',root/'specification.md',root/'required-inputs.json',root/'historical-identities.json']})
    save(root/'freeze.json',freeze)
    save(root/'preflight.json',dict(ok=True,original=original,required_files=len(inputs),full_archive_scan=False,
        historical_identity_count=len(historical),initial_sha256=models['initial'].sha256,synthetic_setup=False))
    io.check('sealed preflight')


@contextmanager
def child_environment(env):
    keys={k:v for k,v in env.items() if k.startswith('BATTLEMIND_ACCEPTANCE_')}
    before={k:os.environ.get(k) for k in keys};os.environ.update(keys)
    try:yield
    finally:
        for k,v in before.items():
            if v is None:os.environ.pop(k,None)
            else:os.environ[k]=v


def evidence_for(root,path):return AcceptanceEvidence(path/'privileged/acceptance',root/'inputs/acceptance-build.json')


def replay_game(path,row,config,counts,models,private,*,terminal_contract='legacy-terminal-v1'):
    from battlemind.terminal_evidence import LEGACY, check_contract, validate_terminal
    check_contract(terminal_contract)
    room=row['battle_tags'][0];session=read(private/'session.json');index=row['match'];count=0
    for side in ('a','b'):
        policy=make_policy(getattr(config,'agent_'+side),runner.policy_seed(config.seed,index,side),counts,models.get(side))
        journal=read_jsonl(path/f'privileged/attempts/{index:03d}-{side}.jsonl')
        chain=read_chain(private/f'{index:03d}-{side}.client.jsonl',session['session'],session['build'],'client')
        if journal!=[e['decision'] for e in chain if e['kind']=='attempt']:raise ValueError('Own journal/acceptance mismatch')
        for record in journal:
            obs=snapshot_from_dict(record['observation'])
            if getattr(config,'agent_'+side)=='reinforce':
                result=policy.act(obs);selected=result.chosen_action
                if json.loads(json.dumps(asdict(result)))!=record['policy_evaluation']:raise ValueError('Policy sampling replay mismatch')
            else:selected=policy.choose(obs)
            if selected!=record['chosen_action'] or resolve_action(selected,obs,record['legal_mapping'])!=record['command']:raise ValueError('Policy/command mismatch')
            count+=1
    report=validate_acceptance([private/f'{index:03d}-{s}.client.jsonl' for s in ('a','b')],private/f'{room}.room.jsonl',private/f'{room}.sim.jsonl',
        session=session['session'],build=session['build'],engine_record=path/row['engine_record']['path'],engine_sha256=row['engine_record']['sha256'])
    if report['integrity']!='valid' or len(report['attempts'])!=count:raise ValueError('Recording integrity failure: '+str(report.get('reason')))
    events=[e for e in read_jsonl(path/'events.jsonl') if e.get('match')==index]
    if terminal_contract != LEGACY:
        events += [e for e in read_jsonl(path/'events.jsonl') if 'match' not in e]
    if row['status'] not in ('completed','truncated') or row['invalid_actions']:raise ValueError('Blocking outcome')
    if any(e['kind']=='client_log' and not known_gen1_warning(e) for e in events):raise ValueError('Unexpected warning/error')
    if row['status']=='completed':
        if terminal_contract == LEGACY:
            natural_reward(row,read(path/row['engine_record']['path']),events)
        else:
            # Shared post-battle gate, independent of the comparison arm. The
            # historical collector never opts in; a future spec must do so.
            if session['build'] != BUILD or session['build_manifest_sha256'] != BUILD_MANIFEST:
                raise ValueError('Unsupported terminal engine identity')
            report['terminal_evidence']=asdict(validate_terminal(row,read(path/row['engine_record']['path']),events,
                contract=terminal_contract,engine_build=session['build']))
        if any(a['status']!='committed' for a in report['attempts']):raise ValueError('Uncommitted completed decision')
    save(path/f'privileged/{index:03d}-acceptance-report.json',report)
    result=dict(match=index,replayed_decisions=count,integrity='valid',status_counts=report['counts'])
    if terminal_contract != LEGACY:
        result['terminal_evidence']=report.get('terminal_evidence')
    return result


@dataclass(frozen=True)
class CollectionContext:
    ledger: object
    experiment: str
    terminal_contract: str
    match_indices: tuple[int, ...] | None = None


async def collect_cell(root,index,io,*,context=None):
    ledger=Ledger(root) if context is None else context.ledger
    entry=ledger.data['cells'][index];phase=entry['phase'];f=frozen(root,io);c=f['configuration']
    ledger.reserve(index);path=root/entry['path'];path.mkdir(parents=True,exist_ok=False)
    (path/'privileged/attempts').mkdir(parents=True)
    env=recording_environment(DERIVED,path/'privileged/acceptance',io=io)
    opp,opp_path=opponent(root,entry['opponent']);parent=candidate(root,entry['candidate'])
    models={};reinforce_meta={};v5_meta={};counts=None;predictor_meta=None
    if opp=='learned-score':
        io.copy(root/'inputs/predictor.json',path/'predictor.json');_,counts=load_predictor(path/'predictor.json')
        predictor_meta=dict(path='predictor.json',sha256=io.hash(path/'predictor.json'),evaluation_updates=False)
    for side,policy,src in (('a','reinforce',parent),('b',opp,opp_path)):
        if src is None:continue
        dest=path/f"{'reinforce' if policy=='reinforce' else 'checkpoint'}-{side}.json";io.copy(src,dest)
        if policy=='reinforce':models[side]=load_checkpoint(dest);mapping=reinforce_meta
        else:_,models[side]=load_v5(dest,counts);mapping=v5_meta
        mapping[side]=dict(path=dest.name,sha256=io.hash(dest),evaluation_updates=False)
    config=runner.RunConfig(agent_a='reinforce',agent_b=opp,battles=entry['games'],seed=entry['seed'],teams=tuple(c['teams']),
        showdown=str(DERIVED),checkpoint_a=str(parent),checkpoint_b=str(opp_path) if opp_path else None,
        predictor=str(root/'inputs/predictor.json') if counts else None,schedule_offset=entry['offset'],
        turn_cap=300,timeout=60,run_timeout=min(300,io.remaining('cell budget')-10))
    config.validate()
    metadata=dict(schema_version='2.0',config=asdict(config),code_sha256=f['source'],predictor=predictor_meta,
        reinforce_checkpoints=reinforce_meta,policy_checkpoints=v5_meta,
        policies={s:dict(name=getattr(config,'agent_'+s),version=make_policy(getattr(config,'agent_'+s),config.seed,counts,models.get(s)).version) for s in ('a','b')},
        trajectory_provenance=dict(schema=PROVENANCE,phase=phase,purpose='on_policy_rollout' if phase=='training' else 'frozen_evaluation',
            checkpoint_sha256=models['a'].sha256,specification_sha256=f['inputs']['specification.json'],frozen_rollout=True,synthetic_setup=False,
            experiment='eligibility-comparison-1',arm=entry['arm']),randomness=dict(simulator_seed=None,exact_replay_determinism=False))
    if context is not None:
        metadata['trajectory_provenance']['experiment']=context.experiment
        metadata['terminal_contract']=context.terminal_contract
    save(path/'run.json',metadata)
    before={str(p):io.hash(p) for p in [parent,*([opp_path] if opp_path else [])]}
    decisions,battles,events,labels=[JsonlWriter(path/n) for n in ('decisions.jsonl','battles.jsonl','events.jsonl','privileged/labels.jsonl')]
    auditlog=JsonlWriter(path/'match-audits.jsonl');outcomes=[];failure=None;owned=set();pid=None;stop=False
    started=time.monotonic();cpu=time.process_time();peak_python=peak_server=0;server_cpu=0.
    async def sample():
        nonlocal peak_python,peak_server,server_cpu
        while not stop:
            peak_python=max(peak_python,psutil.Process().memory_info().rss)
            if pid:
                try:
                    processes=[psutil.Process(pid),*psutil.Process(pid).children(recursive=True)]
                    owned.update(p.pid for p in processes);peak_server=max(peak_server,sum(p.memory_info().rss for p in processes))
                    server_cpu=max(server_cpu,sum(sum(p.cpu_times()[:2]) for p in processes))
                except psutil.NoSuchProcess:pass
            await asyncio.sleep(.1)
    sampler=asyncio.create_task(sample())
    try:
        with child_environment(env):
            async with LocalServer(DERIVED,8000,path/'server.log') as server:
                pid=server.process.pid;owned.add(pid)
                deadline=min(started+config.run_timeout,io.until)-6
                session=read(path/'privileged/acceptance/session.json')
                matches=range(entry['games']) if context is None or context.match_indices is None else context.match_indices
                if len(matches)!=entry['games'] or len(set(matches))!=len(matches):raise ValueError('Invalid explicit match schedule')
                for request_number,match in enumerate(matches):
                    io.check('next match')
                    if time.monotonic()+66>deadline:raise ValueError('Per-run conservative game reservation exhausted')
                    ledger.request(index,request_number)
                    with recorded_factories(path/'privileged/acceptance',session['session'],session['build']):
                        row=await runner.play_match(config,match,decisions,events,deadline,path,path/'privileged/engine',labels,counts,models)
                    outcomes.append(row);battles.write(row)
                    if context is None:
                        auditlog.write(replay_game(path,row,config,counts,models,path/'privileged/acceptance'))
                    else:
                        auditlog.write(replay_game(path,row,config,counts,models,path/'privileged/acceptance',
                            terminal_contract=context.terminal_contract))
                    if 'CRASH:' in (path/'server.log').read_text():raise ValueError('Server crash')
    except BaseException as exc:
        failure=f'{type(exc).__name__}: {exc}';events.write(dict(kind='experiment_failure',message=failure))
    finally:
        stop=True;await sampler
        for writer in (decisions,battles,events,labels,auditlog):writer.close()
    left=[p for p in owned if psutil.pid_exists(p)];listening=listeners(8000)
    if left or listening:failure=f'Cleanup failed: {left}, {listening}'
    resources=dict(wall_seconds=time.monotonic()-started,python_cpu_seconds=time.process_time()-cpu,
        python_peak_sampled_rss_bytes=peak_python,managed_server_peak_sampled_rss_bytes=peak_server,
        managed_server_cpu_seconds_last_sample=server_cpu,owned_pids=sorted(owned),remaining_pids=left,remaining_listeners=listening)
    save(path/'resources.json',resources)
    summary=summarize(outcomes,ledger.data['cells'][index]['requested']);summary.update(resources=resources,failure=failure,
        labels=label_summary(read_jsonl(path/'privileged/labels.jsonl')))
    warning_rows=[r for r in read_jsonl(path/'events.jsonl') if r['kind']=='client_log']
    summary.update(known_warnings=sum(known_gen1_warning(r) for r in warning_rows),unexpected_warnings=sum(not known_gen1_warning(r) for r in warning_rows))
    save(path/'summary.json',summary)
    if failure:raise ValueError(failure)
    audited=audit_run(path);save(path/'policy-label-audit.json',audited)
    if not audited['ok']:raise ValueError('Existing audit failed')
    for p,h in before.items():
        if io.hash(Path(p))!=h:raise ValueError('Frozen rollout/evaluation changed')
    save(path/'collection-hashes.json',{p.relative_to(path).as_posix():io.hash(p) for p in io.files(path)})
    ledger.data['cells'][index].update(state='recorded',run_id=io.hash(path/'run.json'),candidate_sha256=models['a'].sha256,
        opponent_sha256=io.hash(opp_path) if opp_path else None,replayed_decisions=sum(a['replayed_decisions'] for a in read_jsonl(path/'match-audits.jsonl')))
    ledger.write();io.check('cell completed')
    print(f"{phase} {entry['name']}: {summary['completed']}/{summary['requested']} completed, {summary['truncated']} caps",flush=True)
    return path


def dual_trajectories(root,path,parent,arm):
    meta=read(path/'run.json');p=meta.get('trajectory_provenance',{})
    if p.get('phase')!='training' or p.get('purpose')!='on_policy_rollout' or p.get('arm')!=arm or p.get('experiment')!='eligibility-comparison-1' or p.get('checkpoint_sha256')!=parent.sha256:
        raise ValueError('Nontraining/cross-arm/stale rollout prohibited')
    old,ot=trajectories(path,parent,'training')
    new,nt=trajectories(path,parent,'training',eligibility_rule='acceptance-v1',acceptance=evidence_for(root,path))
    return (old if arm=='legacy' else new),dict(legacy=ot,acceptance=nt)


def batch_update(parent,episodes):
    if not episodes:return parent.parameters,dict(skipped=True,reason='no_eligible_episodes',episodes=0)
    parameters,metrics=controlled_update(parent,episodes,1)
    return parameters,dict(skipped=False,**metrics)


def choose(root,cells):
    scores={};choices={}
    for arm in ARMS:
        for n in (0,3,6):
            group=[r for r in cells if r['phase']=='selection' and r['candidate']==f'{arm}-c{n}']
            if len(group)!=3 or any(r['state']!='recorded' or r['requested']!=20 for r in group):raise ValueError('Incomplete selection')
            scores[f'{arm}-c{n}']=selection_score([b for r in group for b in read_jsonl(root/r['path']/'battles.jsonl')])
        selected=max((0,3,6),key=lambda n:(*scores[f'{arm}-c{n}'],-n))
        identity=f'{arm}-c{selected}';choices[arm]=dict(identity=identity,sha256=sha256(candidate(root,identity)))
    return dict(scores=scores,choices=choices,rule='most completed, then completed mean R, then earliest c0/c3/c6')


async def collection(root,phase,io):
    ledger=Ledger(root);f=frozen(root,io);c=f['configuration']
    if phase=='training':
        for batch in range(1,7):
            for arm in ARMS if batch%2 else ARMS[::-1]:
                parent=load_checkpoint(candidate(root,f'{arm}-c{batch-1}'));episodes=[];targets=[];paths=[]
                entries=[(i,e) for i,e in enumerate(ledger.data['cells']) if e['phase']==phase and e['arm']==arm and e['batch']==batch]
                save(root/f'batches/{arm}-b{batch}.json',dict(parent_sha256=parent.sha256,eligibility=c['eligibility'][arm],schedule=[e for _,e in entries]))
                for i,e in entries:
                    path=await collect_cell(root,i,io);admitted,diagnostic=dual_trajectories(root,path,parent,arm)
                    episodes+=admitted;targets.append(diagnostic);paths.append(e['path']);io.check('eligibility')
                    save(path/'eligibility.json',diagnostic)
                params,metrics=batch_update(parent,episodes);io.check('outcome update')
                target=candidate(root,f'{arm}-c{batch}');target.parent.mkdir(parents=True,exist_ok=True)
                child=save_checkpoint(target,params,dict(experiment='eligibility-comparison-1',arm=arm,batch=batch,
                    phase='training',eligibility=c['eligibility'][arm],parent_sha256=parent.sha256,run_paths=paths,
                    freeze_sha256=sha256(root/'freeze.json'),skipped=metrics['skipped']))
                save(root/f'batches/{arm}-update-{batch}.json',dict(arm=arm,batch=batch,run_paths=paths,
                    parent_sha256=parent.sha256,checkpoint_sha256=child.sha256,metrics=metrics))
                print(f"Update {arm} c{batch}: {len(episodes)}/72 eligible, skipped={metrics['skipped']}",flush=True)
    else:
        for i,e in enumerate(ledger.data['cells']):
            if e['phase']==phase:await collect_cell(root,i,io)
        if phase=='selection':
            ledger.reload();selected=choose(root,ledger.data['cells']);save(root/'selection.json',selected)
            for arm,record in selected['choices'].items():
                io.copy(candidate(root,record['identity']),root/f'selected/{arm}.json')
            save(root/'final-freeze.json',dict(selection_sha256=io.hash(root/'selection.json'),
                arms={arm:io.hash(candidate(root,arm)) for arm in ('initial',*ARMS)},panel=c['final_panel']))
    frozen(root,io)


def worker(root,phase,until):
    clean_environment();l=Ledger(root)
    if l.data['state']!='running' or l.data['phases'][phase]['state']!='running' or until!=l.deadline(phase):raise ValueError('Unreserved worker')
    io=DeadlineIO(until)
    if phase=='preflight':
        # save() is deliberately exclusive and does not create parents. Prepare
        # this run-owned directory inside the guarded phase, before any server.
        io.check('create batch manifest directory')
        (root/'batches').mkdir(exist_ok=False)
        io.check('batch manifest directory created')
        preflight(root,io)
    elif phase=='reporting':
        from diagnostics.eligibility_compare_report import report_and_audit
        report_and_audit(root,io)
    else:asyncio.run(collection(root,phase,io))


def run_worker(root,phase,l):
    with (root/f'{phase}-console.txt').open('x') as log:
        supervise([sys.executable,'-B',str(Path(__file__).resolve()),'--worker',phase,'--output',str(root),'--until',str(l.deadline(phase))],
            DeadlineIO(l.deadline(phase)),log,record=lambda r:save(root/f'{phase}-process.json',r))


def main(root):
    spec,_=specification_paths(root)
    root.mkdir(parents=True,exist_ok=False);c=read(spec);validate_spec(c);l=Ledger.create(root,c,started=ENTRY);failure=None
    try:
        for phase in PHASES[:-1]:
            l.begin(phase);run_worker(root,phase,l);l.reload();l.finish(phase,True)
            if l.data['phases'][phase]['state']!='finished':raise ValueError('Phase incomplete')
    except BaseException as exc:
        failure=f'{type(exc).__name__}: {exc}';l.reload()
        for phase in PHASES[:-1]:l.finish(phase,False,failure)
    finally:
        l.data['collection_failure']=failure;l.data['collection_stop']=time.monotonic();l.write()
        try:
            l.begin('reporting');run_worker(root,'reporting',l);l.reload();l.finish('reporting',True)
        except BaseException as exc:
            failure=failure or f'Reporting: {type(exc).__name__}: {exc}';l.reload();l.finish('reporting',False,str(exc))
        if listeners(8000):failure=failure or 'Remaining listener after cleanup'
        l.close(failure)
        save(root/'closure.json',dict(ledger_sha256=sha256(root/'ledger.json'),remaining_listeners=listeners(8000),failure=l.data['failure']))
    print(json.dumps({k:v for k,v in l.data.items() if k not in ('cells',)},indent=2));return l.data['state']=='finished'


if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('--output',type=Path,default=OUTPUT)
    p.add_argument('--worker',choices=PHASES);p.add_argument('--until',type=float);p.add_argument('--report',action='store_true');a=p.parse_args()
    if a.report:
        print(json.dumps(dict(ledger=read(a.output/'ledger.json'),report=read(a.output/'report.json')),indent=2))
    elif a.worker:worker(a.output,a.worker,a.until)
    else:raise SystemExit(0 if main(a.output) else 1)
