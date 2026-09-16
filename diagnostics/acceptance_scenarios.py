"""Single-use, transport-level synthetic probes. Never imported by a learner."""
import time
STARTED = time.monotonic()
import argparse
import asyncio
from collections import Counter
from dataclasses import asdict
import json
import logging
import os
from pathlib import Path
import sys
import uuid

if __package__ in (None, ''):
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import psutil
from poke_env.ps_client import PSClient, AccountConfiguration, ServerConfiguration
from poke_env.teambuilder import Teambuilder
from battlemind import environment
from battlemind.environment import ROOT, LocalServer, executable, sha256
from battlemind.acceptance import ClientRecorder, read_chain, validate_acceptance, digest
from battlemind.acceptance_build import recording_environment, verify_build, verify_recording_runtime
from battlemind.adapter import PublicTracker, snapshot_request, resolve_action
from battlemind.labels import snapshot_hash
from battlemind.reinforce import load_checkpoint, ReinforceAgent, distribution
from battlemind.schema import snapshot_from_dict
from diagnostics.acceptance_preflight import DeadlineIO, supervise, verify_inventory
from diagnostics.acceptance_readiness import resolve_modules, listeners, save

SPEC = ROOT/'configs/acceptance-normalization-scenarios.json'
DOC = ROOT/'docs/ACCEPTANCE-NORMALIZATION-SCENARIOS.md'
SETUP = ROOT/'diagnostics/acceptance_scenario_setup.cjs'
CASES = ('wrap','clamp','fight','struggle','stale','replace_cancel')


def validate_spec(spec):
    if (spec['schema'] != 'bm-normalization-spec-1' or spec['maximum_instances'] != 12
        or spec['maximum_seconds'] != 300 or spec['phases'] != {'preflight':60,'collection':200,'audit':25,'cleanup':15}
        or spec['concurrency'] != 1 or spec['port'] != 8000 or spec['turn_limit'] != 2
        or spec['instance_seconds'] != 16 or spec['instance_cleanup_reserve'] != 4
        or tuple(c['name'] for c in spec['cases']) != CASES or spec['historical_scan']):
        raise ValueError('Not the authorized frozen scenario allocation')


class Ledger:
    def __init__(self, root, spec, clock=time.monotonic, started=None):
        self.root, self.clock = root, clock
        self.data = {'schema':'bm-normalization-ledger-1', 'started':clock() if started is None else started,
            'maximum_seconds':300, 'planned':12, 'reserved':12, 'requested':0, 'finished_instances':0,
            'phases':{k:{'maximum_seconds':v, 'state':'reserved'} for k,v in spec['phases'].items()},
            'instances':[], 'failure':None, 'training_games':0, 'performance_games':0}
        self.write()

    def write(self):
        tmp=self.root/'ledger.tmp'
        tmp.write_text(json.dumps(self.data, indent=2, allow_nan=False), encoding='utf-8')
        tmp.replace(self.root/'ledger.json')

    def begin(self, phase):
        p=self.data['phases'][phase]
        if p['state'] != 'reserved':raise ValueError('No phase resume')
        if phase=='collection' and (self.data['failure'] or self.data['phases']['preflight']['state']!='complete'):
            raise ValueError('Successful preflight required before any scenario')
        reserve={'preflight':240,'collection':40,'audit':15,'cleanup':0}[phase]
        deadline=min(self.clock()+p['maximum_seconds'], self.data['started']+300-reserve)
        if deadline<=self.clock():raise TimeoutError('Phase allocation exhausted before startup')
        p.update(state='running', started=self.clock(), deadline=deadline); self.write()
        return deadline

    def finish(self, phase, error=None):
        p=self.data['phases'][phase]
        if p['state'] != 'running':return
        stopped=self.clock()
        p.update(state='stopped' if error else 'complete', stopped=stopped,
            elapsed_seconds=stopped-p['started'], overrun_seconds=max(0,stopped-p['deadline']))
        if error:self.data['failure']=self.data['failure'] or str(error)
        self.write()

    def request(self, name, engine):
        p=self.data['phases']['collection']
        if self.data['failure'] or p['state']!='running' or p['deadline']-self.clock()<20 or self.data['requested']>=12:
            raise TimeoutError('Scenario reservation guard: 16 seconds plus 4 seconds required')
        index=self.data['requested'];self.data['requested']+=1
        if (name,engine)!=(CASES[index//2],('original','instrumented')[index%2]):
            self.data['requested']-=1
            raise ValueError('No repeated/reordered scenario slots')
        self.data['instances'].append({'index':index,'case':name,'engine':engine,'requested_at':self.clock()})
        self.write();return index


def preflight(root, io):
    spec=json.loads(io.read_text(SPEC));validate_spec(spec)
    io.copy(SPEC,root/'specification.json');io.copy(DOC,root/'specification.md')
    runtime=json.loads(io.read_text(ROOT/'configs/acceptance-runtime-inputs.json'))
    checked=verify_inventory(ROOT,runtime,io)
    derived=ROOT/spec['derived'];build=verify_build(derived,io=io)
    verify_recording_runtime(build['versions'],io=io)
    if build['build_id']!=spec['build_id'] or io.hash(derived/'acceptance-build.json')!=spec['build_manifest_sha256']:
        raise ValueError('Instrumented engine identity differs')
    if io.command([executable('git'),'rev-parse','HEAD'],ROOT/'.local/pokemon-showdown')!=build['upstream_commit']:
        raise ValueError('Wrong official engine commit')
    if listeners(spec['port']):raise ValueError('Occupied port; no takeover')
    # Normal pinned validators are unchanged; no model is generated here.
    c0=load_checkpoint(ROOT/spec['checkpoint'])
    from battlemind.adaptation_experiment import artifacts
    artifacts()
    if c0.sha256!=spec['checkpoint_sha256']:raise ValueError('Wrong frozen policy')
    (root/'inputs').mkdir();io.copy(ROOT/spec['checkpoint'],root/'inputs/c0.json')
    payload={'format':'gen1ou','teams':[{'path':f'{c["name"]}/{s}', 'text':c[s]}
        for c in spec['cases'] for s in ('subject_team','other_team')]}
    validations={}
    for name,engine in (('original',ROOT/'.local/pokemon-showdown'),('instrumented',derived)):
        validations[name]=json.loads(io.command([executable('node'),str(ROOT/'scripts/inspect-server.cjs')],engine,json.dumps(payload)))
        if any(t['errors'] for t in validations[name]['teams']):raise ValueError('Illegal synthetic fixture team')
        resolve_modules(engine,io)
    if validations['original']!=validations['instrumented']:raise ValueError('Rule diagnostics differ')
    save(root/'team-validation.json',validations)
    # Exact experiment dependencies, not an archive-wide preservation scan.
    paths=[p for folder in ('src','diagnostics') for p in (ROOT/folder).rglob('*.py')]
    paths += [SETUP,SPEC,DOC,ROOT/'AGENTS.md',ROOT/'scripts/env.ps1',ROOT/'scripts/inspect-server.cjs',
        ROOT/'scripts/inspect-acceptance-runtime.cjs',ROOT/'configs/versions.json',ROOT/'configs/showdown.config.js',
        ROOT/'configs/showdown-pnpm-lock.yaml',ROOT/'configs/acceptance/battlemind-acceptance.ts',
        ROOT/'configs/acceptance-runtime-inputs.json',ROOT/'requirements.lock',ROOT/'tests/test_acceptance_scenarios.py',
        ROOT/'models/v4-supervised.json',ROOT/'runs/v5-acceptance/selected.json',ROOT/spec['checkpoint'],
        ROOT/'docs/TRAJECTORY-CONTRACT-AUDIT.md',ROOT/'docs/ACCEPTANCE-RECORDING.md',
        ROOT/'docs/ACCEPTANCE-INSTRUMENTED-ONLY.md',ROOT/'docs/ACCEPTANCE-INSTRUMENTED-ONLY-RESULTS.md',
        ROOT/'runs/trajectory-contract-audit-20260910/examples.json']
    for p in paths:
        name=p.relative_to(ROOT).as_posix();checked[name]=io.hash(p)
        if p.is_relative_to(ROOT/'src') or p.is_relative_to(ROOT/'diagnostics') or p in (SPEC,DOC):
            io.copy(p,root/'source-snapshot'/name)
    save(root/'required-inputs.json',checked)
    io.copy(derived/'acceptance-build.json',root/'inputs/acceptance-build.json')
    save(root/'freeze.json',{'schema':'bm-normalization-freeze-1','specification_sha256':io.hash(SPEC),
        'document_sha256':io.hash(DOC),'required_inputs_sha256':io.hash(root/'required-inputs.json'),
        'checkpoint_sha256':c0.sha256,'build_id':build['build_id'],'build_manifest_sha256':io.hash(derived/'acceptance-build.json'),
        'setup_sha256':io.hash(SETUP),'git_head':io.command([executable('git'),'rev-parse','HEAD'],ROOT),
        'git_changes':io.command([executable('git'),'status','--porcelain=v1'],ROOT),
        'scope':'explicit source, wrapper/engine inventory, required models and named historical references; no full archive scan'})


class ProbeClient:
    """Normal pinned PSClient, ordered own public projection and own recording only.

    The controller receives ready snapshots but never supplies data to the policy.
    There is no automatic request response or stock Player choice-error retry.
    """
    def __init__(self, path, session, build, checkpoint, protocol=False):
        self.path=path;self.protocol=protocol;self.tracker=PublicTracker()
        self.queue=asyncio.Queue();self.challenge=asyncio.Event();self.terminal=asyncio.Event()
        self.errors=[];self.failure=None;self.room=None;self.decisions=[];self.snapshots=[];self.seen=set()
        self.recorder=ClientRecorder(path.with_suffix('.client.jsonl'),session,build)
        self.messages=path.with_suffix('.messages.jsonl').open('x',encoding='utf-8')
        self.agent=ReinforceAgent(checkpoint,1)
        self.client=PSClient(AccountConfiguration('bms'+uuid.uuid4().hex[:14],None),
            on_battle_message=self.receive,on_challenge_request=self.challenged,
            server_configuration=ServerConfiguration('ws://127.0.0.1:8000/showdown/websocket','http://127.0.0.1:1/action.php?'),
            loop=asyncio.get_running_loop(),log_level=logging.WARNING,open_timeout=3)
        save(path.with_suffix('.routing.json'),{'own_username':self.client.username,
            'scope':'orchestration only; never a policy feature'})

    async def challenged(self, message):self.challenge.set()

    async def receive(self, messages):
        try:
            room=messages[0][0].lstrip('>');self.room=room
            for line in messages[1:]:
                self.messages.write(json.dumps({'room':room,'line':line})+'\n');self.messages.flush()
                if len(line)>3 and line[1]=='player' and line[3]==self.client.username:self.tracker.role=line[2]
                if len(line)>2 and line[1]=='request' and line[2]:
                    req=json.loads(line[2])
                    if req is None:continue
                    self.recorder.request(room,line[2])
                    if not req.get('wait') and req['rqid'] not in self.seen:
                        self.seen.add(req['rqid'])
                        obs,mapping=snapshot_request(req,self.tracker.turn,self.tracker)
                        if obs.turn>2:raise ValueError('Scenario turn limit exceeded')
                        self.snapshots.append({'observation':asdict(obs),'mapping':mapping,'raw':line[2]})
                        self.queue.put_nowait((obs,mapping))
                elif len(line)>1 and line[1] in ('error','bigerror'):
                    self.errors.append('|'.join(line[2:]))
                elif len(line)>1 and line[1] in ('win','tie'):self.terminal.set()
                else:self.tracker.feed(line)
        except BaseException as exc:
            self.failure=repr(exc);raise

    async def choose(self, captured, index=None):
        obs,mapping=captured
        evaluation=None if self.protocol else asdict(self.agent.act(obs))
        chosen=obs.legal_actions[index or 0].id if self.protocol else evaluation['chosen_action']
        command=resolve_action(chosen,obs,mapping);data=asdict(obs)
        row={'schema_version':'scenario-1','record_kind':'protocol_test_input' if self.protocol else 'policy_decision',
            'excluded_from_training':True,'decision_id':f'r{obs.request_id}-input{len(self.decisions)+1}',
            'observation':data,'snapshot_sha256':snapshot_hash(data),'legal_mapping':mapping,
            'chosen_action':chosen,'command':command,**({'policy_evaluation':evaluation} if evaluation else {})}
        self.recorder.decision(row,self.room,self.tracker.role)
        aid,wire=self.recorder.begin_send(command,self.room)
        self.decisions.append(row)
        try:await self.client.send_message(wire,self.room)
        except BaseException:self.recorder.send_result(aid,False);raise
        self.recorder.send_result(aid,True);return aid

    async def cancel(self,captured):
        obs,_=captured
        aid,wire=self.recorder.begin_cancel(self.room,obs.request_id,self.tracker.role)
        try:await self.client.send_message(wire,self.room)
        except BaseException:self.recorder.send_result(aid,False);raise
        self.recorder.send_result(aid,True)

    async def close(self):
        complete=False
        try:
            if hasattr(self.client,'websocket'):
                await asyncio.wait_for(self.client.stop_listening(),1)
                await asyncio.wait_for(self.client._listening_coroutine,1)
            await asyncio.gather(*list(self.client._active_tasks),return_exceptions=True)
            complete=True
        finally:
            self.recorder.close(complete);self.messages.close()
            save(self.path.with_suffix('.decisions.json'),self.decisions)
            save(self.path.with_suffix('.snapshots.json'),self.snapshots)


async def run_instance(root, index, io):
    spec=json.loads(io.read_text(root/'specification.json'))
    item=json.loads(io.read_text(root/'ledger.json'))['instances'][index]
    case=next(c for c in spec['cases'] if c['name']==item['case'])
    out=root/'instances'/f'{index:02d}-{item["case"]}-{item["engine"]}';out.mkdir(parents=True,exist_ok=False)
    private=out/'privileged';private.mkdir()
    engine=ROOT/(spec['derived'] if item['engine']=='instrumented' else '.local/pokemon-showdown')
    if item['engine']=='instrumented':
        env=recording_environment(engine,private/'acceptance',io=io)
        session=env['BATTLEMIND_ACCEPTANCE_SESSION'];build=env['BATTLEMIND_ACCEPTANCE_BUILD']
    else:
        env=environment.process_env();session=uuid.uuid4().hex;build=spec['build_id']
        for k in list(env):
            if k.startswith('BATTLEMIND_ACCEPTANCE_'):del env[k]
    env.update(NODE_OPTIONS=f'--require "{SETUP}"',BM_SCENARIO_ENGINE=str(engine),
        BM_SCENARIO_SETUP_LOG=str(private/'setup.json'),BM_SCENARIO_NAME=case['name'])
    checkpoint=load_checkpoint(root/'inputs/c0.json')
    save(out/'context.json',{'case':case,'engine':item['engine'],'session':session,'build':build,
        'checkpoint_sha256':checkpoint.sha256,'test_only':True,'terminal_reward':None})
    server=LocalServer(engine,8000,out/'server.log',private/'engine')
    clients=[];owned={};samples=[];started=time.monotonic();cpu=time.process_time();failure=None;ready=None;probe_done=False
    natural_terminal=False;forfeit_sent=False
    original_env=environment.process_env
    environment.process_env=lambda:dict(env)  # this isolated worker's owned server only
    async def sample():
        while True:
            if server.process:
                try:
                    p=psutil.Process(server.process.pid)
                    for child in [p,*p.children(recursive=True)]:
                        owned[child.pid]=child.create_time()
                        samples.append({'pid':child.pid,'rss':child.memory_info().rss,'cpu':sum(child.cpu_times()[:2])})
                except psutil.NoSuchProcess:pass
            await asyncio.sleep(.05)
    sampler=asyncio.create_task(sample())
    try:
        if listeners(8000):raise ValueError('Port occupied before instance')
        async with asyncio.timeout(max(.001,io.remaining('instance')-4)):
            await server.__aenter__()
            ready=time.monotonic()
            bound=listeners(8000)
            if not bound or any(x['host']!='127.0.0.1' for x in bound):raise ValueError('Nonlocal server binding')
            # The ordinary challstr healthcheck already passed in LocalServer.
            clients=[ProbeClient(private/f'{s}',session,build,checkpoint,case['kind']=='protocol_test') for s in ('subject','other')]
            a,b=clients
            await asyncio.gather(*(p.client.wait_for_login(wait_for=3) for p in clients))
            for p,text in zip(clients,(case['subject_team'],case['other_team'])):
                await p.client.set_team(Teambuilder.join_team(Teambuilder.parse_showdown_team(text)))
            await a.client.send_message(f'/challenge {b.client.username}, gen1ou')
            await b.challenge.wait()
            await b.client.send_message(f'/accept {a.client.username}')
            first=await a.queue.get();second=await b.queue.get()
            if a.room!=b.room:raise ValueError('Clients did not join same battle')
            if case['name']=='replace_cancel':
                await a.choose(first,0);await asyncio.sleep(.05)
                await a.choose(first,1);await asyncio.sleep(.05)
                await a.cancel(first);await asyncio.sleep(.05)
                await a.choose(first,0)
            else:await a.choose(first,0)
            await b.choose(second,0)
            # This is only a public barrier, never acceptance proof. Exact sealed
            # room/simulator/end-log joins below establish commitment separately.
            await a.queue.get();await b.queue.get()
            if case['name']=='stale':
                await a.choose(first,0)
                while not a.errors:await asyncio.sleep(.01)
            expected_errors=1 if case['name']=='stale' else 0
            if len(a.errors)+len(b.errors)!=expected_errors or any(p.failure for p in clients):
                raise ValueError(f'Unexpected client errors: {a.errors}, {b.errors}')
            if expected_errors and not any('too late' in e for e in a.errors):raise ValueError('Wrong stale rejection')
            probe_done=True
    except BaseException as exc:failure=f'{type(exc).__name__}: {exc}'
    finally:
        cleanup=time.monotonic()
        natural_terminal=bool(clients and clients[0].terminal.is_set())
        if natural_terminal:failure=failure or 'Unexpected natural terminal before scenario cleanup'
        try:
            async with asyncio.timeout(3):
                if clients and clients[0].room and not natural_terminal:
                    await clients[0].client.send_message('/forfeit',clients[0].room)
                    forfeit_sent=True
                    await asyncio.gather(*(p.terminal.wait() for p in clients))
                for p in clients:await p.close()
        except BaseException as exc:failure=failure or f'Client cleanup: {type(exc).__name__}: {exc}'
        try:await server.__aexit__(None,None,None)
        except BaseException as exc:failure=failure or f'Server cleanup: {exc}'
        environment.process_env=original_env
        sampler.cancel();await asyncio.gather(sampler,return_exceptions=True)
    remaining=[]
    for pid,creation in owned.items():
        try:
            if psutil.Process(pid).create_time()==creation:remaining.append(pid)
        except psutil.NoSuchProcess:pass
    left=listeners(8000)
    if remaining or left:failure=failure or f'Incomplete cleanup: {remaining}, {left}'
    result={'requested_instances':1,'probe_completed':probe_done,'natural_completed_battles':int(natural_terminal),
        'intentional_cleanup_forfeits':int(forfeit_sent),
        'reward':None,'failure':failure,'started':started,'elapsed_seconds':time.monotonic()-started,
        'startup_seconds':None if ready is None else ready-started,'cleanup_seconds':time.monotonic()-cleanup,
        'python_cpu_seconds':time.process_time()-cpu,'python_rss':psutil.Process().memory_info().rss,
        'server_samples':samples,'owned_processes':owned,'remaining_pids':remaining,'remaining_listeners':left,
        'room':clients[0].room if clients else None,'errors':[e for p in clients for e in p.errors],
        'client_failures':[p.failure for p in clients if p.failure]}
    save(out/'lifecycle.json',result)
    if failure:raise ValueError(failure)
    report=audit_instance(out,checkpoint)
    save(out/'audit.json',report)
    if not report['passed']:raise ValueError('Scenario assertions failed; retained as unverified: '+str(report))
    io.check('instance completed and audited')


def audit_instance(out, checkpoint):
    context=json.loads((out/'context.json').read_text());case=context['case'];private=out/'privileged'
    lifecycle=json.loads((out/'lifecycle.json').read_text());session=context['session'];build=context['build']
    ends=list((private/'engine').rglob('*.json'))
    if len(ends)!=1:raise ValueError(f'Expected one official end record, got {len(ends)}')
    end=ends[0];engine=json.loads(end.read_text());room=lifecycle['room']
    reproduced=0;decisions={};clients=[];public={};reconstructed={}
    for side in ('subject','other'):
        client=private/f'{side}.client.jsonl';clients.append(client)
        chain=read_chain(client,session,build,'client')
        agent=ReinforceAgent(checkpoint,1)
        decisions[side]=[e for e in chain if e['kind']=='attempt']
        for event in decisions[side]:
            row=event['decision'];obs=snapshot_from_dict(row['observation'])
            if 'policy_evaluation' in row:
                reproduced_value=json.loads(json.dumps(asdict(agent.act(obs))))
                if reproduced_value!=row['policy_evaluation']:raise ValueError('Frozen sampling did not reproduce')
                reproduced+=1
            if resolve_action(row['chosen_action'],obs,row['legal_mapping'])!=row['command']:raise ValueError('Command mapping changed')
        public[side]=[json.loads(l)['line'] for l in (private/f'{side}.messages.jsonl').read_text().splitlines()]
        reconstructed[side]=reconstruct_observer(private/side)
    commits=[{'index':i,'text':s} for i,s in enumerate(engine['inputLog']) if s.startswith(('>p1 move ', '>p2 move ', '>p1 switch ', '>p2 switch '))]
    sampled=decisions['subject'][0]['sampled_id'];expected=case.get('sampled')
    side=decisions['subject'][0]['side']
    canonical=next((c['text'].split(' ',1)[1] for c in commits if c['text'].startswith('>'+side+' ')),None)
    assertions={'two_exact_commit_entries':len(commits)==2,'cleanup_not_reward':lifecycle['reward'] is None,
        'sampling_reproduced':reproduced==(2 if case['kind']=='policy' else 0),
        'target_sample':expected is None or sampled==expected,
        'target_canonical':case.get('normalized',canonical)==canonical}
    acceptance=None;coverage=[];corruption=None
    if context['engine']=='instrumented':
        rp=private/'acceptance'/f'{room}.room.jsonl';sp=private/'acceptance'/f'{room}.sim.jsonl'
        acceptance=validate_acceptance(clients,rp,sp,session=session,build=build,engine_record=end,engine_sha256=sha256(end))
        assertions['exact_request_acceptance_commitment']=acceptance['integrity']=='valid'
        statuses=Counter(a['status'] for a in acceptance['attempts'])
        target=next((a for a in acceptance['attempts'] if a['attempt']==decisions['subject'][0]['attempt']),None)
        if case['kind']=='policy':
            assertions['normalization_branch']=bool(target and target['normalization']==case['branch'])
            assertions['both_committed']=statuses=={'committed':2}
        elif case['name']=='stale':assertions['stale_rejected_not_committed']=statuses=={'committed':2,'rejected':1}
        else:assertions['obsolete_choices_not_committed']=statuses=={'committed':2,'replaced':1,'cancelled':1,'cancellation_applied':1}
        # Missing and corrupted evidence are tested on disposable copies, never
        # on the collected files. A failing join cannot become a commitment.
        bad=private/'corrupt-simulator-copy.jsonl';bad.write_bytes(sp.read_bytes()[:-10])
        invalid=validate_acceptance(clients,rp,bad,session=session,build=build,engine_record=end,engine_sha256=sha256(end))
        missing=validate_acceptance(clients,rp,private/'absent.jsonl',session=session,build=build,engine_record=end,engine_sha256=sha256(end))
        corruption={'corrupt':invalid['integrity'],'missing':missing['integrity']}
        assertions['missing_corrupt_fail_closed']=invalid['integrity']==missing['integrity']=='invalid_or_incomplete'
        coverage=acceptance['attempts']
        baseline=observer_outputs(reconstructed,checkpoint)
        # These files are deliberately irrelevant to the observer-only function.
        bad.write_text('changed private acceptance and setup state')
        private_end=private/'corrupt-end-copy.json';private_end.write_text('{"inputLog":["private changed"],"winner":"changed"}')
        after=observer_outputs({s:reconstruct_observer(private/s) for s in ('subject','other')},checkpoint)
        assertions['private_mutation_isolation']=baseline==after
        corruption['observer_outputs_sha256']=snapshot_hash(baseline)
    # Own message/snapshot replay is the only input to the actor and critic. No
    # acceptance, end, fixture or protocol-test identity is part of this projection.
    assertions['no_private_fields']=all(not any(key in json.dumps(e['decision']['observation'])
        for key in ('BATTLEMIND','bm1-',str(SETUP),'partialtrappinglock','inputLog','checkpoint_sha256'))
        for events in decisions.values() for e in events)
    return {'passed':all(assertions.values()),'assertions':assertions,'case':case['name'],'engine':context['engine'],
        'replayed_policy_decisions':reproduced,'protocol_choice_inputs':sum(len(v) for v in decisions.values()) if case['kind']=='protocol_test' else 0,
        'sampled_id':sampled,'submitted':decisions['subject'][0]['command'],'canonical':canonical,
        'semantic_id_rewrite':canonical is not None and sampled.split(':',1)[1]!=canonical.removeprefix('move '),
        'commit_entries':commits,'acceptance':acceptance,'corruption':corruption,
        'public_execution':[line for line in public['subject'] if len(line)>1 and line[1] in ('move','cant','switch')],
        'end_sha256':sha256(end),'reward':None,'eligibility_changed':False,'coverage':coverage}


def reconstruct_observer(path):
    """Replay only that client's chronological messages, never the other journal.

    The own account is used solely to establish side routing at the player line.
    A snapshot is created immediately at each request, before reading later lines.
    """
    own=json.loads(path.with_suffix('.routing.json').read_text())['own_username']
    tracker=PublicTracker();seen=set();captured=[]
    for text in path.with_suffix('.messages.jsonl').read_text().splitlines():
        line=json.loads(text)['line']
        if len(line)>3 and line[1]=='player' and line[3]==own:tracker.role=line[2]
        if len(line)>2 and line[1]=='request' and line[2]:
            req=json.loads(line[2])
            if req and not req.get('wait') and req['rqid'] not in seen:
                seen.add(req['rqid']);obs,mapping=snapshot_request(req,tracker.turn,tracker)
                captured.append({'observation':asdict(obs),'mapping':mapping,'raw':line[2]})
        elif len(line)>1 and line[1] not in ('error','bigerror','win','tie'):tracker.feed(line)
    recorded=json.loads(path.with_suffix('.snapshots.json').read_text())
    if json.loads(json.dumps(captured))!=recorded:raise ValueError('Chronological request projection differs')
    return tuple(snapshot_from_dict(r['observation']) for r in recorded),tuple(tracker.history)


def observer_outputs(reconstructed,checkpoint):
    from battlemind.adaptation_experiment import artifacts
    from battlemind.opponent_memory import encounter_evidence
    from battlemind.viewer_records import public_line
    predictor,_=artifacts()
    result={}
    for side,(observations,history) in reconstructed.items():
        values=[]
        for obs in observations:
            p,value,logits,_,_=distribution(obs,checkpoint.parameters)
            values.append({'probabilities':p.tolist(),'value':value,'logits':logits.tolist(),
                'prediction':predictor.logistic.predict(obs)})
        result[side]={'actor_and_critic':values,
            'memory':encounter_evidence(observations,history,predictor,False)}
    # No viewer is launched and these own-player recordings are not published.
    # Its unchanged ingress rejects private requests; raw commands cannot be emitted.
    try:public_line('|request|{"private":"test"}')
    except ValueError:result['viewer_rejects_private_request']=True
    else:raise ValueError('Viewer accepted a private request')
    if public_line('>p1 move psychic') is not None:raise ValueError('Viewer accepted private input')
    return json.loads(json.dumps(result))


def audit_all(root,io):
    spec=json.loads(io.read_text(root/'specification.json'));frozen=json.loads(io.read_text(root/'freeze.json'))
    if io.hash(root/'required-inputs.json')!=frozen['required_inputs_sha256']:raise ValueError('Input manifest changed')
    hashes=json.loads(io.read_text(root/'required-inputs.json'))
    for name,expected in hashes.items():
        if io.hash(ROOT/name)!=expected:raise ValueError('Input changed during probes: '+name)
    build=verify_build(ROOT/spec['derived'],io=io)
    if build['build_id']!=frozen['build_id']:raise ValueError('Derived engine changed')
    pairs=[];audits=[]
    for n,case in enumerate(spec['cases']):
        paths=[root/'instances'/f'{n*2+i:02d}-{case["name"]}-{engine}'/'audit.json' for i,engine in enumerate(('original','instrumented'))]
        if not all(p.exists() for p in paths):
            pairs.append({'case':case['name'],'status':'unverified','reason':'one or both instances absent or failed'});continue
        left,right=[json.loads(io.read_text(p)) for p in paths];audits.extend([left,right])
        # Exact same controlled inputs, normal transport, real turn resolution.
        # Compare documented projections, never unmatched end winners or timestamps.
        keys=('sampled_id','submitted','canonical','commit_entries','public_execution')
        same={k:left[k]==right[k] for k in keys}
        pairs.append({'case':case['name'],'status':'passed' if all(same.values()) and left['passed'] and right['passed'] else 'failed',
            'same_controlled_projections':same,'semantic_id_rewrite':right['semantic_id_rewrite']})
    output_hashes={p.relative_to(root).as_posix():io.hash(p) for p in io.files(root)
        if p.name not in ('ledger.json','audit-console.txt','io.jsonl')}
    save(root/'artifact-hashes.json',output_hashes)
    save(root/'verification.json',{'pairs':pairs,'passed':len(pairs)==6 and all(p['status']=='passed' for p in pairs),
        'unchanged_inputs':len(hashes),'build_id':build['build_id'],
        'policy_decisions_replayed':sum(a['replayed_policy_decisions'] for a in audits),
        'instrumented_attempts':sum(len(a['coverage']) for a in audits),
        'equivalence_scope':'only frozen setup, emitted first requests, sampled choices, canonical input entries and listed public events; not whole-engine equivalence'})


def run_worker(root, kind, until, index=None):
    io=DeadlineIO(until)
    if kind=='preflight':preflight(root,io)
    elif kind=='instance':asyncio.run(run_instance(root,index,io))
    elif kind=='audit':audit_all(root,io)


def main(root):
    spec=json.loads(SPEC.read_text());validate_spec(spec)
    if root.resolve()!=ROOT/spec['output']:raise ValueError('Use the declared exclusive output directory')
    root.mkdir(parents=True,exist_ok=False)
    ledger=Ledger(root,spec,started=STARTED)
    workers=[]
    def worker(kind,deadline,index=None):
        args=[sys.executable,'-B',str(Path(__file__)), '--output',str(root),'--worker',kind,'--until',str(deadline)]
        if index is not None:args+=['--index',str(index)]
        name=kind if index is None else f'instance-{index:02d}'
        with (root/f'{name}-console.txt').open('x',encoding='utf-8') as log:
            supervise(args,DeadlineIO(deadline),log,record=lambda row:(workers.append(row),save(root/f'{name}-worker.json',row)))
    try:
        end=ledger.begin('preflight');worker('preflight',end);ledger.finish('preflight')
        end=ledger.begin('collection')
        for case in spec['cases']:
            for engine in ('original','instrumented'):
                index=ledger.request(case['name'],engine)
                worker('instance',min(end-4,time.monotonic()+spec['instance_seconds']),index)
                ledger.data['finished_instances']+=1;ledger.write()
        ledger.finish('collection')
    except BaseException as exc:
        error=f'{type(exc).__name__}: {exc}'
        for p in ('preflight','collection'):ledger.finish(p,error)
        ledger.data['failure']=ledger.data['failure'] or error;ledger.write()
    try:
        end=ledger.begin('audit')
        if (root/'freeze.json').exists():worker('audit',end-2)
        ledger.finish('audit')
    except BaseException as exc:ledger.finish('audit',f'{type(exc).__name__}: {exc}')
    ledger.begin('cleanup')
    remaining=listeners(8000)
    if remaining:ledger.data['failure']=ledger.data['failure'] or f'Listeners remain: {remaining}'
    ledger.finish('cleanup')
    ledger.data.update(stopped=time.monotonic(), elapsed_seconds=time.monotonic()-STARTED,
        never_started=12-ledger.data['requested'], remaining_listeners=remaining)
    ledger.write()
    verification=json.loads((root/'verification.json').read_text()) if (root/'verification.json').exists() else None
    passed=ledger.data['failure'] is None and ledger.data['finished_instances']==12 and verification and verification['passed']
    report={'schema':'bm-normalization-result-1','passed':bool(passed),'ledger':ledger.data,
        'verification':verification,'ledger_sha256':sha256(root/'ledger.json'),
        'restriction':'synthetic test probes only; zero training/performance games; historical exclusions unchanged'}
    save(root/'report.json',report)
    print(json.dumps({'passed':bool(passed),'requested':ledger.data['requested'],'finished':ledger.data['finished_instances'],
        'seconds':ledger.data['elapsed_seconds'],'failure':ledger.data['failure'],'output':str(root)}),flush=True)
    return 0 if passed else 1


if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--output',type=Path,required=True);parser.add_argument('--worker',choices=('preflight','instance','audit'))
    parser.add_argument('--until',type=float);parser.add_argument('--index',type=int)
    args=parser.parse_args()
    if args.worker:
        if args.until is None:raise ValueError('Worker deadline required')
        run_worker(args.output.resolve(),args.worker,args.until,args.index)
    else:sys.exit(main(args.output.resolve()))
