"""One 24-game, 420-second functional eligibility check; zero policy updates."""
import time
ENTRY = time.monotonic()
import argparse
import asyncio
from collections import Counter
import json
import os
from pathlib import Path
import sys

if __package__ in (None, ''):
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from battlemind.environment import ROOT, inspect_server, executable
from battlemind.acceptance_build import recording_environment, verify_build
from battlemind.adaptation_experiment import artifacts
from battlemind.reinforce import load_checkpoint
from battlemind.trajectory_eligibility import AcceptanceEvidence, dry_run_report, PROVENANCE, BUILD
from diagnostics import acceptance_live_verify as live
from diagnostics.acceptance_instrumented_only import Budget, ALLOCATIONS, DERIVED
from diagnostics.acceptance_preflight import DeadlineIO, required_inputs, supervise
from diagnostics.acceptance_readiness import operational_preflight, listeners

SPEC = ROOT / 'configs/trajectory-eligibility-verification.json'
INPUTS = ROOT / 'configs/trajectory-eligibility-inputs.json'
OUTPUT = ROOT / 'runs/trajectory-eligibility-verification-1'
save = live.save


def clean_environment():
    forbidden = [k for k in os.environ if k == 'NODE_OPTIONS' or k.startswith(('BATTLEMIND_SCENARIO', 'BM_SCENARIO'))]
    if forbidden:
        raise ValueError('Synthetic/preload environment forbidden: ' + ','.join(forbidden))


def validate_spec(spec):
    expected = dict(maximum_games=24, maximum_wall_seconds=420, phase_seconds=ALLOCATIONS,
        cleanup_seconds=20, concurrency=1, host='127.0.0.1', turn_cap=300,
        game_timeout_seconds=60, policy_seed=260911, format='gen1ou',
        training_updates=False, synthetic_setup=False, retries=False, resume=False,
        borrow_allocations=False, policies=['reinforce-original-c0', 'random'],
        output=OUTPUT.relative_to(ROOT).as_posix(), instrumented_build_id=BUILD,
        rule='acceptance-v1', dry_run=True)
    if any(spec.get(k) != v for k, v in expected.items()):
        raise ValueError('Unauthorized verification settings')
    previous = json.loads((ROOT / 'configs/acceptance-instrumented-only.json').read_text())
    for key in ('teams', 'checkpoint', 'checkpoint_sha256', 'derived'):
        if spec[key] != previous[key]:
            raise ValueError('Changed verification input: ' + key)
    from battlemind.runner import scheduled_match
    expected_schedule = [dict(match=i, team_indices=scheduled_match(i, 4)[0], challenger=scheduled_match(i, 4)[1]) for i in range(24)]
    if spec['schedule'] != expected_schedule:
        raise ValueError('Changed balanced schedule')


def preflight(root, io):
    clean_environment()
    spec = json.loads(io.read_text(SPEC)); validate_spec(spec)
    io.copy(SPEC, root / 'specification.json')
    checked = required_inputs(INPUTS, io)
    (root / 'inputs').mkdir()
    io.copy(ROOT / spec['checkpoint'], root / 'inputs/initial.json')
    if load_checkpoint(root / 'inputs/initial.json').sha256 != spec['checkpoint_sha256']:
        raise ValueError('Wrong frozen learner')
    artifacts(); io.check('strict V4/V5/c0 loaders')
    original = inspect_server(ROOT / '.local/pokemon-showdown', [ROOT / p for p in spec['teams']], 8000)
    env = recording_environment(DERIVED, root / 'privileged/acceptance', io=io)
    payload = dict(format='gen1ou', teams=[dict(path=str(ROOT / p), text=io.read_text(ROOT / p)) for p in spec['teams']])
    validation = json.loads(io.command([executable('node'), str(ROOT / 'scripts/inspect-server.cjs')], DERIVED, json.dumps(payload)))
    if validation != original['validation']:
        raise ValueError('Official/derived rule validation differs')
    operational_preflight(DERIVED, env, root / 'readiness', io)
    io.copy(DERIVED / 'acceptance-build.json', root / 'inputs/acceptance-build.json')
    manifest = json.loads(io.read_text(INPUTS))
    source = {name: checked[name] for name in manifest['project_files']}
    for name, hashed in source.items():
        io.copy(ROOT / name, root / 'source-snapshot' / name)
        if io.hash(root / 'source-snapshot' / name) != hashed:
            raise ValueError('Source changed while freezing')
    save(root / 'required-inputs.json', checked)
    save(root / 'privileged/worker-environment.json', {k:v for k,v in env.items() if k.startswith('BATTLEMIND_ACCEPTANCE_')})
    save(root / 'freeze.json', dict(schema='bm-eligibility-verification-freeze-1', source=source,
        specification_sha256=io.hash(root / 'specification.json'), checkpoint_sha256=spec['checkpoint_sha256'],
        required_inputs_sha256=io.hash(root / 'required-inputs.json'),
        derived_build_manifest_sha256=io.hash(root / 'inputs/acceptance-build.json'), teams=original['teams']))
    save(root / 'preflight.json', dict(passed=True, original=original, inputs=len(checked),
        synthetic_setup=False, full_historical_archive_scan=False, training_updates=0))
    io.check('seal preflight')


def reporting(root, io):
    budget = Budget(root); path = root / 'instrumented'; p = budget.stage('instrumented')
    result = dict(schema='bm-eligibility-verification-report-1', planned=24, reserved=24,
        requested=p['requested'], never_requested=24-p['requested'], training_updates=0,
        failure=budget.data.get('collection_failure'), functional_passed=False)
    if (path / 'battles.jsonl').exists():
        frozen = live.check_freeze(root, io)
        verify_build(DERIVED, io=io)
        for name, hashed in json.loads(io.read_text(root / 'required-inputs.json')).items():
            if io.hash(ROOT / name) != hashed:
                raise ValueError('Required input changed: ' + name)
        evidence = AcceptanceEvidence(root / 'privileged/acceptance', root / 'inputs/acceptance-build.json')
        before = {str(f): io.hash(f) for base in (path, evidence.directory) for f in io.files(base)}
        checkpoint = load_checkpoint(root / 'inputs/initial.json')
        comparison = dry_run_report(path, checkpoint, evidence)
        io.check('completed dry-run boundary')
        for name, hashed in before.items():
            if io.hash(Path(name)) != hashed:
                raise ValueError('Read-only dry-run modified input')
        if io.hash(root / 'inputs/initial.json') != frozen['checkpoint_sha256']:
            raise ValueError('Checkpoint bytes changed')
        save(root / 'eligibility-comparison.json', comparison)
        isolation = live.isolation_audit(root); io.check('public/private isolation audit')
        summary = json.loads(io.read_text(path / 'summary.json'))
        audits = live.read_jsonl(path / 'match-audits.jsonl')
        battle_rows = live.read_jsonl(path / 'battles.jsonl')
        spec = json.loads(io.read_text(root / 'specification.json'))
        if any(dict(match=r['match'],team_indices=r['team_indices'],challenger=r['challenger']) != spec['schedule'][r['match']] for r in battle_rows):
            raise ValueError('Schedule mismatch')
        if any(r['status']=='completed' and (not t['eligibility']['decision_linkage'] or not t['eligibility']['natural_outcome']) for r,t in zip(battle_rows,comparison['targets'])):
            raise ValueError('Completed game failed new eligibility contract')
        interpretations = []; learner = []
        for battle, audit in zip(battle_rows, audits):
            for attempt in audit.get('acceptance', {}).get('attempts', []):
                if attempt['side'] != battle['player_roles']['a']:
                    continue
                learner.append(attempt)
                if attempt['normalization'] is not None:
                    sampled = attempt['sampled_id'].split(':', 1)[1]
                    interpretations.append(dict(match=battle['match'], **attempt,
                        semantic_id_rewrite=attempt['accepted_choice'] != 'move '+sampled))
        result.update(summary=summary, comparison={k:v for k,v in comparison.items() if k not in ('targets','legacy_targets')},
            isolation=isolation, read_only_input_hashes=before, parameters_unchanged=True,
            known_warnings=sum(a['known_warnings'] for a in audits),
            unexpected_warnings=sum(len(a['unexpected_warnings']) for a in audits),
            linked_decisions=sum(a['replay']['decisions'] for a in audits),
            linked_learner_decisions=sum(a['replay']['a'] for a in audits),
            learner_attempt_statuses=dict(Counter(a['status'] for a in learner)),
            learner_normalizations=interpretations,
            learner_semantic_id_rewrites=sum(a['semantic_id_rewrite'] for a in interpretations),
            remaining_listeners=listeners(8000))
        result['functional_passed'] = bool(not result['failure'] and p['requested']==24
            and comparison['acceptance_eligible']>0 and isolation['status']=='passed'
            and not result['remaining_listeners'] and not summary['failure'])
    io.check('mandatory report')
    save(root / 'report.json', result)
    if p['requested'] and not result['functional_passed']:
        raise ValueError('Functional acceptance incomplete')


def worker(root, name, until):
    clean_environment(); budget = Budget(root)
    if budget.data['state']!='running' or budget.stage(name)['state']!='running' or until!=budget.deadline(name):
        raise ValueError('Missing/consumed worker reservation')
    if name == 'instrumented':
        live.Budget = Budget; live.DERIVED = DERIVED
        frozen = live.check_freeze(root, DeadlineIO(until))
        provenance = dict(schema=PROVENANCE, phase='diagnostic_verification', purpose='eligibility_boundary_check',
            checkpoint_sha256=frozen['checkpoint_sha256'], specification_sha256=frozen['specification_sha256'],
            frozen_rollout=True, synthetic_setup=False, training_updates=False)
        if not asyncio.run(live.collect_phase(root, name, trajectory_provenance=provenance)):
            raise ValueError('Collection incomplete')
    else:
        with (root / (name+'-io.jsonl')).open('x') as stream:
            def progress(row):
                stream.write(json.dumps(row)+'\n'); stream.flush()
            (preflight if name=='preflight' else reporting)(root, DeadlineIO(until, progress=progress))


def run_worker(root, name, budget):
    env = dict(os.environ)
    if name == 'instrumented':
        env.update(json.loads((root / 'privileged/worker-environment.json').read_text()))
    with (root / (name+'-console.txt')).open('x') as log:
        supervise([sys.executable, '-B', str(Path(__file__).resolve()), '--worker', name, '--output', str(root),
            '--until', str(budget.deadline(name))], DeadlineIO(budget.deadline(name)), log, env=env,
            record=lambda row: save(root / (name+'-process.json'), row))


def main(root):
    if root.resolve()!=OUTPUT.resolve():
        raise ValueError('One fixed fresh output only')
    root.mkdir(parents=True, exist_ok=False); budget=Budget.create(root, started=ENTRY); failure=None
    try:
        run_worker(root,'preflight',budget); budget.finish('preflight',True)
        if budget.stage('preflight')['state']!='finished': raise ValueError('Preflight deadline')
        budget.begin('instrumented'); run_worker(root,'instrumented',budget)
        budget.reload(); budget.finish('instrumented',True)
        if budget.stage('instrumented')['state']!='finished': raise ValueError('Collection deadline')
    except BaseException as exc:
        failure=f'{type(exc).__name__}: {exc}'; budget.reload()
        budget.finish('preflight',False,failure); budget.finish('instrumented',False,failure)
    finally:
        budget.stop_collection(failure)
        try:
            budget.begin('reporting'); run_worker(root,'reporting',budget); budget.finish('reporting',True)
        except BaseException as exc:
            failure=failure or f'Reporting: {type(exc).__name__}: {exc}'; budget.finish('reporting',False,str(exc))
        budget.close(failure)
        if not (root/'report.json').exists():
            save(root/'report.json', dict(failure=budget.data['reason'], functional_passed=False,
                requested=budget.stage('instrumented')['requested'], training_updates=0))
    print(json.dumps(budget.data,indent=2)); return budget.data['state']=='finished'


if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--output',type=Path,default=OUTPUT)
    parser.add_argument('--worker',choices=list(ALLOCATIONS)); parser.add_argument('--until',type=float)
    args=parser.parse_args()
    if args.worker:
        if args.until is None: parser.error('Missing deadline')
        worker(args.output,args.worker,args.until)
    else:
        raise SystemExit(0 if main(args.output) else 1)
