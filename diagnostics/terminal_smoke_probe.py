"""One synthetic natural clause ending through the unchanged recorded runner."""
import asyncio
from dataclasses import asdict
import time
import psutil

from battlemind import environment
from battlemind.environment import ROOT, sha256
from battlemind.trajectory_eligibility import assess_episode
from diagnostics import eligibility_compare as base
from diagnostics.acceptance_launch import scenario_environment


async def run_probe(root,io):
    f=base.frozen(root,io);c=f['configuration'];path=root/'diagnostic/endless-clause'
    path.mkdir(parents=True,exist_ok=False);(path/'privileged/attempts').mkdir(parents=True)
    env=base.recording_environment(base.DERIVED,path/'privileged/acceptance',io=io)
    env=scenario_environment(env,root/'preload with spaces/terminal setup.cjs',base.DERIVED,
        path/'privileged/setup.json','terminal_clause')
    cp=base.load_checkpoint(root/'inputs/initial.json')
    for side in ('a','b'):io.copy(root/'inputs/initial.json',path/f'reinforce-{side}.json')
    config=base.runner.RunConfig(agent_a='reinforce',agent_b='reinforce',battles=1,seed=c['seed']+300,
        teams=(c['fixture'],c['fixture']),showdown=str(base.DERIVED),turn_cap=c['diagnostic_turn_cap'],
        timeout=c['diagnostic_timeout'],run_timeout=20,checkpoint_a=str(path/'reinforce-a.json'),checkpoint_b=str(path/'reinforce-b.json'))
    config.validate()
    meta=dict(schema_version='2.0',config=asdict(config),code_sha256=f['source'],terminal_contract=c['terminal_contract'],
        reinforce_checkpoints={s:dict(path=f'reinforce-{s}.json',sha256=cp.sha256,evaluation_updates=False) for s in ('a','b')},
        policies={s:dict(name='reinforce',version=base.make_policy('reinforce',1,None,cp).version) for s in ('a','b')},
        trajectory_provenance=dict(schema=base.PROVENANCE,phase='diagnostic',purpose='synthetic_terminal_verification',
            synthetic_setup=True,frozen_rollout=True,checkpoint_sha256=cp.sha256,experiment=c['experiment'],
            specification_sha256=f['inputs']['specification.json'],arm='synthetic'))
    base.save(path/'run.json',meta)
    writers=[base.JsonlWriter(path/n) for n in ('decisions.jsonl','battles.jsonl','events.jsonl','privileged/labels.jsonl')]
    decisions,battles,events,labels=writers
    original_env=environment.process_env;environment.process_env=lambda:dict(env)
    started=time.monotonic();cpu=time.process_time();failure=None;owned={};row=None
    try:
        async with asyncio.timeout(max(.001,min(20,io.remaining('diagnostic')-5))):
            async with base.LocalServer(base.DERIVED,8000,path/'server.log',path/'privileged/engine') as server:
                for p in [psutil.Process(server.process.pid),*psutil.Process(server.process.pid).children(recursive=True)]:owned[p.pid]=p.create_time()
                if any(x['host']!='127.0.0.1' for x in base.listeners(8000)):raise ValueError('Nonloopback listener')
                session=base.read(path/'privileged/acceptance/session.json')
                with base.recorded_factories(path/'privileged/acceptance',session['session'],session['build']):
                    row=await base.runner.play_match(config,0,decisions,events,min(io.until-5,time.monotonic()+15),
                        path,path/'privileged/engine',labels,None,{'a':cp,'b':cp})
                battles.write(row)
                if 'CRASH:' in (path/'server.log').read_text():raise ValueError('Diagnostic server crash')
    except BaseException as exc:
        failure=f'{type(exc).__name__}: {exc}'
        events.write(dict(kind='experiment_failure',message=failure))
    finally:
        environment.process_env=original_env
        for w in writers:w.close()
    remaining=[]
    for pid,created in owned.items():
        try:
            if psutil.Process(pid).create_time()==created:remaining.append(pid)
        except psutil.NoSuchProcess:pass
    left=base.listeners(8000)
    if remaining or left:failure=failure or 'Diagnostic cleanup incomplete'
    base.save(path/'lifecycle.json',dict(failure=failure,seconds=time.monotonic()-started,
        python_cpu_seconds=time.process_time()-cpu,python_rss=psutil.Process().memory_info().rss,
        remaining_pids=remaining,remaining_listeners=left,owned_processes=owned,training_reward=None,
        requested=1,natural_completed=int(row is not None and row['status']=='completed')))
    if failure:raise ValueError(failure)
    audit=base.replay_game(path,row,config,None,{'a':cp,'b':cp},path/'privileged/acceptance',terminal_contract=c['terminal_contract'])
    terminal=audit['terminal_evidence']
    coverage=(terminal is not None and terminal['termination_reason']=='gen1_no_progress_endless_battle_clause'
        and terminal['public_turn']==1 and terminal['internal_turn']==2 and terminal['outcome']=='draw')
    setup=base.read(path/'privileged/setup.json')
    if setup['statuses']!=['frz','frz'] or not setup['applied_before_first_request']:raise ValueError('Wrong diagnostic setup')
    own=[r for r in base.read_jsonl(path/'decisions.jsonl') if r['player']=='a']
    verdict=assess_episode(path,meta,cp,row,own,base.read_jsonl(path/'events.jsonl'),base.evidence_for(root,path),terminal_contract=c['terminal_contract'])
    if verdict.training_suitable or verdict.status!='excluded' or 'synthetic_probe' not in verdict.details:raise ValueError('Synthetic reward isolation failed')
    if not base.audit_run(path)['ok']:raise ValueError('Diagnostic original label audit failed')
    base.save(path/'audit.json',dict(coverage=coverage,policy_acceptance_audit=audit,eligibility=asdict(verdict),training_reward=None,
        run_id=sha256(path/'run.json'),scope='Synthetic transport/terminal evidence only; no training/performance data'))
    if not coverage:raise ValueError('Targeted terminal condition unobserved')
    io.check('diagnostic audited')
    return dict(run_id=sha256(path/'run.json'),coverage=coverage)
