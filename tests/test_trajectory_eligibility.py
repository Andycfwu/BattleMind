"""Offline contract tests. Retained bytes are copied; no server or optimization."""
from copy import deepcopy
from dataclasses import asdict, replace
import json
from pathlib import Path
import shutil

import pytest

from battlemind import reinforce_training as training
from battlemind.acceptance import digest
from battlemind.environment import ROOT, sha256
from battlemind.reinforce import load_checkpoint, ReinforceAgent
from battlemind.schema import snapshot_from_dict
from battlemind.trajectory_eligibility import (AcceptanceEvidence, assess_episode, read, rows,
    natural_reward, normalization_category, dry_run_report, replay_rows, PROVENANCE)

RETAINED = ROOT / 'runs/acceptance-instrumented-only-1'


@pytest.fixture
def sample(tmp_path):
    if not RETAINED.exists():
        pytest.skip('Retained private acceptance evidence is not distributed in source-only clones')
    source = RETAINED / 'instrumented'; run = tmp_path / 'run'; run.mkdir()
    for name in ('run.json', 'reinforce-a.json'):
        shutil.copyfile(source / name, run / name)
    for name in ('decisions.jsonl', 'battles.jsonl', 'events.jsonl', 'privileged/labels.jsonl'):
        target = run / name; target.parent.mkdir(exist_ok=True)
        selected = [r for r in rows(source / name) if r.get('match', 0) == 0]
        # Label IDs carry match in their decision identity; the legacy builder uses only m0 rows.
        target.write_text(''.join(json.dumps(r) + '\n' for r in selected))
    battle = rows(run / 'battles.jsonl')[0]
    for name in ('privileged/attempts/000-a.jsonl', 'privileged/attempts/000-b.jsonl', battle['engine_record']['path']):
        target = run / name; target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(source / name, target)
    evidence = tmp_path / 'evidence'; evidence.mkdir()
    room = battle['battle_tags'][0]
    for name in ('session.json', '000-a.client.jsonl', '000-b.client.jsonl', f'{room}.room.jsonl', f'{room}.sim.jsonl'):
        shutil.copyfile(RETAINED / 'privileged/acceptance' / name, evidence / name)
    manifest = tmp_path / 'build.json'; shutil.copyfile(RETAINED / 'inputs/acceptance-build.json', manifest)
    return run, load_checkpoint(run / 'reinforce-a.json'), AcceptanceEvidence(evidence, manifest)


def assess(sample):
    run, cp, evidence = sample
    battle = rows(run / 'battles.jsonl')[0]
    return assess_episode(run, read(run / 'run.json'), cp, battle,
        [r for r in rows(run / 'decisions.jsonl') if r['player'] == 'a'], rows(run / 'events.jsonl'), evidence)


@pytest.mark.parametrize('sampled,choice,branch,category', [
    ('move:psychic', 'move psychic', None, 'exact_move'),
    ('switch:6', 'switch 2', None, 'switch'),
    ('move:thunderbolt', 'move wrap', 'locked_move', 'locked_wrap'),
    ('move:surf', 'move clamp', 'locked_move', 'locked_clamp'),
    ('engine:recharge', 'move recharge', 'locked_move', 'locked_recharge'),
    ('move:rockslide', 'move fight', 'gen1_fight', 'gen1_fight'),
    ('engine:struggle', 'move struggle', 'no_enabled_moves', 'no_enabled_moves'),
    ('engine:fight', 'move fight', None, 'exact_engine'),
])
def test_supported_mappings(sampled, choice, branch, category):
    assert normalization_category(dict(sampled_id=sampled, accepted_choice=choice, normalization=branch)) == category


@pytest.mark.parametrize('choice,branch', [('move surf', 'locked_move'), ('move wrap', None), ('move fight', 'future')])
def test_unsupported_mappings(choice, branch):
    with pytest.raises(ValueError, match='Unsupported'):
        normalization_category(dict(sampled_id='move:psychic', accepted_choice=choice, normalization=branch))


def test_retained_exact_episode_and_legacy_default(sample):
    run, cp, ev = sample
    verdict = assess(sample)
    assert verdict.status == 'accepted' and verdict.decision_linkage and verdict.natural_outcome
    assert not verdict.training_suitable
    _, a = training.trajectories(run, cp, 'training')
    _, b = training.trajectories(run, cp, 'training', eligibility_rule='legacy-v1')
    assert a == b and len(a) == 1 and a[0]['reward'] == 1 and 'eligibility' not in a[0]
    with pytest.raises(ValueError, match='Unknown'):
        training.trajectories(run, cp, 'training', eligibility_rule='acceptance-v2')


def test_dry_run_cannot_call_optimizer_or_mutate(sample, monkeypatch):
    run, cp, ev = sample; before = asdict(cp); bytes_before = (run / 'reinforce-a.json').read_bytes()
    def forbidden(*args, **kwargs):
        pytest.fail('Dry-run attempted optimizer/model serialization')
    monkeypatch.setattr(training, 'update', forbidden)
    optimizer_guard = training.gradients
    monkeypatch.setattr(training, 'gradients', forbidden)
    import battlemind.reinforce as model
    monkeypatch.setattr(model, 'save_checkpoint', forbidden)
    result = dry_run_report(run, cp, ev)
    assert result['acceptance_eligible'] == 1 and result['actual_training_episodes'] == 0
    episodes, _ = training.trajectories(run, cp, 'training', eligibility_rule='acceptance-v1', acceptance=ev, dry_run=True)
    assert episodes[0].phase == 'diagnostic_dry_run'
    with pytest.raises(ValueError, match='Only compatible'):
        optimizer_guard(cp.parameters, episodes, cp.sha256)
    with pytest.raises(ValueError):
        episodes[0].steps[0].probabilities[0] = 0
    assert asdict(cp) == before and (run / 'reinforce-a.json').read_bytes() == bytes_before


@pytest.mark.parametrize('phase', ['evaluation', 'selection', 'synthetic_probe', 'diagnostic_verification'])
def test_nontraining_provenance_cannot_enter_training(sample, phase):
    run, cp, ev = sample; meta = read(run / 'run.json')
    meta['trajectory_provenance'] = dict(schema=PROVENANCE, checkpoint_sha256=cp.sha256,
        frozen_rollout=True, specification_sha256='a'*64, synthetic_setup=False, phase=phase, purpose='verification')
    (run / 'run.json').write_text(json.dumps(meta))
    with pytest.raises(ValueError, match='provenance'):
        training.trajectories(run, cp, 'training', eligibility_rule='acceptance-v1', acceptance=ev)
    assert assess(sample).status == 'accepted' and not assess(sample).training_suitable


def test_explicit_future_training_option_constructs_only(sample):
    run, cp, ev = sample; meta = read(run / 'run.json')
    # A temporary provenance fixture, never a relabeling of the retained input.
    meta['trajectory_provenance'] = dict(schema=PROVENANCE, checkpoint_sha256=cp.sha256,
        frozen_rollout=True, specification_sha256='a'*64, synthetic_setup=False, phase='training', purpose='on_policy_rollout')
    (run / 'run.json').write_text(json.dumps(meta))
    episodes, targets = training.trajectories(run, cp, 'training', eligibility_rule='acceptance-v1', acceptance=ev)
    assert len(episodes) == 1 and targets[0]['eligibility']['training_suitable']


def test_legacy_unknown_preserved_and_new_rule_independent(sample):
    run, cp, ev = sample
    labels = rows(run / 'privileged/labels.jsonl')
    for label in labels:
        label['intended_kind'] = 'unknown'
    (run / 'privileged/labels.jsonl').write_text(''.join(json.dumps(r)+'\n' for r in labels))
    result = dry_run_report(run, cp, ev)
    assert result['legacy_eligible'] == 0 and result['additional'] == 1
    assert result['legacy_targets'][0]['exclusion'] == 'unknown_commitment_episode'
    assert all(l['intended_kind'] == 'unknown' for l in rows(run / 'privileged/labels.jsonl'))


def rechain(path, modify):
    events = [json.loads(json.loads(line)['body']) for line in path.read_text().splitlines()]
    modify(events)
    prev = '0'*64; output = []
    for i, event in enumerate(events, 1):
        body = json.dumps(event, separators=(',', ':')); hashed = digest(prev+'\n'+body)
        output.append(json.dumps(dict(seq=i, prev=prev, body=body, hash=hashed))); prev = hashed
    path.write_text('\n'.join(output)+'\n')


@pytest.mark.parametrize('defect', ['missing', 'corrupt', 'wrong_request', 'wrong_attempt', 'missing_commit',
                                   'rejected', 'replaced', 'cancelled', 'stale', 'disconnect'])
def test_evidence_failure_excludes_entire_episode(sample, defect):
    run, cp, ev = sample; battle = rows(run / 'battles.jsonl')[0]
    sim = ev.directory / (battle['battle_tags'][0]+'.sim.jsonl')
    client = ev.directory / '000-a.client.jsonl'
    if defect == 'missing': sim.unlink()
    elif defect == 'corrupt': sim.write_text('corrupted\n')
    elif defect in ('wrong_request', 'wrong_attempt', 'stale', 'disconnect'):
        def mutate(events):
            event = next(e for e in events if e['kind'] == 'attempt')
            if defect == 'wrong_request': event['rqid'] += 100
            elif defect == 'wrong_attempt': event['attempt'] += 'bad'
            elif defect == 'stale': events.insert(-1, deepcopy(event))
            else: events.insert(-1, deepcopy(next(e for e in events if e['kind']=='connection')))
        rechain(client, mutate)
    else:
        def mutate(events):
            event = next(e for e in events if e['kind'] == 'committed')
            if defect == 'missing_commit': events.remove(event)
            else: event['kind'] = defect
        rechain(sim, mutate)
    verdict = assess(sample)
    assert verdict.status == 'excluded' and not verdict.decision_linkage
    episodes, targets = training.trajectories(run, cp, 'diagnostic', eligibility_rule='acceptance-v1', acceptance=ev, dry_run=True)
    assert not episodes and targets[0]['reward'] is None


@pytest.mark.parametrize('defect', ['probability', 'nan', 'checkpoint', 'draw', 'order'])
def test_sampling_identity_failures(sample, defect):
    run, cp, _ = sample; records = rows(run / 'privileged/attempts/000-a.jsonl')
    pe = records[0]['policy_evaluation']
    if defect == 'probability': pe['probabilities'][0] += .01
    elif defect == 'nan': pe['probabilities'][0] = float('nan')
    elif defect == 'checkpoint': pe['checkpoint_sha256'] = '0'*64
    elif defect == 'draw': pe['draw'] = .9999
    else: pe['legal_ids'].reverse()
    from battlemind.runner import policy_seed
    with pytest.raises(ValueError): replay_rows(records, cp, policy_seed(260911, 0, 'a'))


@pytest.mark.parametrize('winner', ['a', 'b', 'draw'])
def test_natural_outcome_agreement(sample, winner):
    run, _, _ = sample; b = rows(run / 'battles.jsonl')[0]; end = read(run / b['engine_record']['path'])
    expected = {'a': {'a':'win','b':'loss'}, 'b': {'a':'loss','b':'win'}, 'draw': {'a':'draw','b':'draw'}}[winner]
    b.update(winner=winner, terminal_results=expected)
    events = [dict(kind='terminal', player=s, result=r, turn=b['turns']) for s, r in expected.items()]
    end['log'] = [l for l in end['log'] if not l.startswith('|win|')]
    end['winner'] = '' if winner == 'draw' else end[b['player_roles'][winner]]
    end['log'].append('|tie' if winner == 'draw' else '|win|'+end['winner'])
    assert natural_reward(b, end, events) == {'a':1, 'b':-1, 'draw':0}[winner]
    end['endType'] = 'forfeit'
    with pytest.raises(ValueError, match='cleanup'): natural_reward(b, end, events)


@pytest.mark.parametrize('status', ['truncated', 'timeout', 'crash', 'cancelled', 'not_started'])
def test_incomplete_never_rewarded(sample, status):
    run, cp, ev = sample; battle = rows(run / 'battles.jsonl')[0]
    battle['status'] = status; (run / 'battles.jsonl').write_text(json.dumps(battle)+'\n')
    result = dry_run_report(run, cp, ev)
    assert result['acceptance_eligible'] == 0 and result['natural_outcomes'] == 0


def test_private_corruption_affects_eligibility_not_policy(sample):
    run, cp, ev = sample; obs = snapshot_from_dict(rows(run / 'privileged/attempts/000-a.jsonl')[0]['observation'])
    before = ReinforceAgent(cp, 123).act(obs)
    assert assess(sample).status == 'accepted'
    (ev.directory / '000-a.client.jsonl').write_text('private corruption\n')
    assert assess(sample).status == 'excluded'
    assert ReinforceAgent(cp, 123).act(obs) == before


def test_wrong_checkpoint_and_missing_evidence(sample):
    run, cp, ev = sample
    assert assess((run, replace(cp, sha256='0'*64), ev)).status == 'excluded'
    verdict = assess((run, cp, None))
    assert not verdict.decision_linkage and verdict.natural_outcome
    assert 'Missing acceptance evidence' in verdict.details


def test_read_only_report_preserves_all_inputs(sample):
    run, cp, ev = sample
    before = {p: sha256(p) for p in run.parent.rglob('*') if p.is_file()}
    dry_run_report(run, cp, ev)
    assert before == {p: sha256(p) for p in before}


def test_unexpected_disconnect_and_cleanup_event_excludes(sample):
    run, cp, ev = sample
    with (run / 'events.jsonl').open('a') as out:
        out.write(json.dumps(dict(match=0, kind='disconnect_recovery'))+'\n')
    assert assess(sample).decision_linkage and not assess(sample).natural_outcome


def test_frozen_verification_spec_and_no_preload(monkeypatch):
    from diagnostics import eligibility_verify as live
    spec = read(live.SPEC); live.validate_spec(spec)
    changed = deepcopy(spec); changed['maximum_games'] += 1
    with pytest.raises(ValueError): live.validate_spec(changed)
    monkeypatch.setenv('NODE_OPTIONS', '--require injected.cjs')
    with pytest.raises(ValueError, match='forbidden'): live.clean_environment()


def test_failed_preflight_cannot_start_collection(tmp_path, monkeypatch):
    from diagnostics import eligibility_verify as live
    output = tmp_path / 'new'; monkeypatch.setattr(live, 'OUTPUT', output)
    phases = []
    def worker(root, name, budget):
        phases.append(name)
        if name == 'preflight': raise ValueError('Injected preflight failure')
        assert name == 'reporting'
    monkeypatch.setattr(live, 'run_worker', worker)
    assert not live.main(output)
    ledger = read(output / 'ledger.json')
    assert phases == ['preflight', 'reporting']
    assert ledger['phases']['instrumented']['requested'] == 0
    assert ledger['phases']['instrumented']['reserved'] == ledger['phases']['instrumented']['planned'] == 24
    before = (output / 'ledger.json').read_bytes()
    with pytest.raises(FileExistsError): live.main(output)
    assert (output / 'ledger.json').read_bytes() == before
