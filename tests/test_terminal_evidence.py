"""Offline retained-record/mutation checks; never collect or optimize."""
import ast
from dataclasses import FrozenInstanceError
import json
import shutil

import pytest

from battlemind.environment import ROOT
from battlemind.reinforce import load_checkpoint
from battlemind.trajectory_eligibility import (
    AcceptanceEvidence, BUILD, assess_episode, natural_reward, read, rows,
)
from diagnostics import eligibility_compare as exp

SOURCE = ROOT / 'runs/eligibility-comparison-replacement-1/training/legacy-b4-vs-v2'
CONTRACT = 'public-terminal-v2'


@pytest.fixture
def retained():
    if not SOURCE.exists():
        pytest.skip('Retained private inputs required; not a source-only replay')
    battle = rows(SOURCE / 'battles.jsonl')[2]
    end = read(SOURCE / battle['engine_record']['path'])
    events = [e for e in rows(SOURCE / 'events.jsonl') if e.get('match') == 2]
    return battle, end, events


@pytest.fixture(autouse=True)
def no_live_or_optimizer(monkeypatch):
    from battlemind import reinforce_training, reinforce, actor_step
    def forbidden(*a, **kw):
        pytest.fail('Terminal repair attempted collection or optimization')
    for module, names in [(exp, ('LocalServer', 'collect_cell', 'batch_update', 'run_worker')),
                          (exp.runner, ('play_match',)),
                          (reinforce_training, ('update', 'gradients')),
                          (actor_step, ('controlled_update',)),
                          (reinforce, ('save_checkpoint',))]:
        for name in names:
            monkeypatch.setattr(module, name, forbidden)


def validate(records):
    from battlemind.terminal_evidence import validate_terminal
    return validate_terminal(*records, contract=CONTRACT, engine_build=BUILD)


def test_historical_rejection_unchanged(retained):
    with pytest.raises(ValueError, match='^terminal_identity_mismatch$'):
        natural_reward(*retained)
    frozen = ROOT / 'runs/eligibility-comparison-replacement-1/source-snapshot/src/battlemind/trajectory_eligibility.py'
    current = ROOT / 'src/battlemind/trajectory_eligibility.py'
    def function(path):
        return next(ast.dump(n, include_attributes=False) for n in ast.parse(path.read_text()).body
                    if isinstance(n, ast.FunctionDef) and n.name == 'natural_reward')
    assert function(frozen) == function(current)


def test_retained_clause_terminal_diagnostic(retained):
    result = validate(retained)
    assert result.contract == CONTRACT and result.reward == 0
    assert result.public_turn == 32 and result.internal_turn == 33
    assert result.termination_reason == 'gen1_no_progress_endless_battle_clause'
    assert result.battle_id == 'battle-gen1ou-3' and result.outcome == 'draw'
    assert result.clause_log_index < result.terminal_log_index
    with pytest.raises(FrozenInstanceError):
        result.public_turn = 33


@pytest.mark.parametrize('winner,reward', [('a', 1.), ('b', -1.), ('draw', 0.)])
def test_ordinary_natural_results(retained, winner, reward):
    b, end, events = retained
    b['winner'] = winner
    expected = {'a': {'a':'win','b':'loss'}, 'b': {'a':'loss','b':'win'}, 'draw': {'a':'draw','b':'draw'}}[winner]
    b['terminal_results'] = expected
    for e in events:
        if e['kind'] == 'terminal': e['result'] = expected[e['player']]
    end['turns'] = b['turns']
    end['winner'] = '' if winner == 'draw' else end[b['player_roles'][winner]]
    end['log'] = [l for l in end['log'] if l != '|tie' and not l.startswith('|-message|This battle cannot progress.')]
    end['log'].append('|tie' if winner == 'draw' else '|win|' + end['winner'])
    assert validate((b, end, events)).reward == reward


@pytest.mark.parametrize('defect', [
    'room', 'duplicate_room', 'roles', 'end_winner', 'client_result', 'missing_client',
    'wrong_match', 'public_turn', 'internal_minus_one', 'internal_plus_two', 'same_turn_clause',
    'no_turn', 'turn_gap', 'turn_after_clause', 'missing_clause', 'duplicate_clause',
    'missing_tie', 'duplicate_tie', 'post_terminal_action', 'clause_intervening_action',
    'forfeit', 'forced_end', 'cap', 'detail', 'invalid_action', 'disconnect', 'global_failure',
    'admin_input', 'wrong_format', 'wrong_gen', 'bad_initialization', 'engine_cap',
])
def test_unsupported_or_conflicting_evidence_rejected(retained, defect):
    b, end, events = retained
    clause = '|-message|This battle cannot progress. Endless Battle Clause activated!'
    if defect == 'room': end['roomid'] += '-wrong'
    elif defect == 'duplicate_room': b['battle_tags'] *= 2
    elif defect == 'roles': b['player_roles']['a'] = b['player_roles']['b']
    elif defect == 'end_winner': end['winner'] = end['p1']
    elif defect == 'client_result': events[-1]['result'] = 'win'
    elif defect == 'missing_client': events.pop()
    elif defect == 'wrong_match': events[-1]['match'] += 1
    elif defect == 'public_turn': b['turns'] += 1
    elif defect == 'internal_minus_one': end['turns'] = b['turns'] - 1
    elif defect == 'internal_plus_two': end['turns'] = b['turns'] + 2
    elif defect == 'same_turn_clause': end['turns'] = b['turns']
    elif defect == 'no_turn': end['log'] = [l for l in end['log'] if not l.startswith('|turn|')]
    elif defect == 'turn_gap': end['log'].remove('|turn|10')
    elif defect == 'turn_after_clause': end['log'].insert(-2, '|turn|33')
    elif defect == 'missing_clause': end['log'].remove(clause)
    elif defect == 'duplicate_clause': end['log'].insert(-2, clause)
    elif defect == 'missing_tie': end['log'].remove('|tie')
    elif defect == 'duplicate_tie': end['log'].append('|tie')
    elif defect == 'post_terminal_action': end['log'].append('|move|p1a: Test|Splash|p2a: Test')
    elif defect == 'clause_intervening_action': end['log'].insert(-2, '|move|p1a: Test|Splash|p2a: Test')
    elif defect == 'forfeit': end['endType'] = 'forfeit'
    elif defect == 'forced_end': end['endType'] = 'forced'
    elif defect == 'cap': b['status'] = 'truncated'
    elif defect == 'detail': b['detail'] = 'cleanup'
    elif defect == 'invalid_action': b['invalid_actions'] = 1
    elif defect == 'disconnect': events.append(dict(match=2, kind='disconnect'))
    elif defect == 'global_failure': events.append(dict(kind='experiment_failure', message='failure'))
    elif defect == 'admin_input': end['inputLog'].append('>forcetie')
    elif defect == 'wrong_format': end['format'] = 'gen2ou'
    elif defect == 'wrong_gen': end['log'][end['log'].index('|gen|1')] = '|gen|2'
    elif defect == 'bad_initialization': end['inputLog'][0] = '>start {"formatid":"gen2ou"}'
    elif defect == 'engine_cap': end['log'].insert(-2, '|message|It is turn 1000. You have hit the turn limit!')
    with pytest.raises((ValueError, KeyError)):
        validate((b, end, events))


def test_explicit_version_and_build_required(retained):
    from battlemind.terminal_evidence import validate_terminal
    with pytest.raises(ValueError, match='terminal_identity_mismatch'):
        validate_terminal(*retained)  # Historical default.
    with pytest.raises(ValueError, match='contract'):
        validate_terminal(*retained, contract='future')
    with pytest.raises(ValueError, match='build'):
        validate_terminal(*retained, contract=CONTRACT, engine_build='wrong')


@pytest.fixture
def copied(tmp_path, retained):
    run = tmp_path / 'cell'
    shutil.copytree(SOURCE, run)
    # Only this newly generated report is absent in the retained failing match.
    assert not (run / 'privileged/002-acceptance-report.json').exists()
    meta = read(run / 'run.json')
    return run, exp.runner.RunConfig(**meta['config']), load_checkpoint(run / 'reinforce-a.json')


@pytest.mark.parametrize('arm', ['legacy', 'acceptance'])
def test_real_post_battle_caller_opt_in_same_for_both_arms(copied, retained, arm):
    run, config, cp = copied
    meta = read(run / 'run.json'); meta['trajectory_provenance']['arm'] = arm
    (run / 'run.json').write_text(json.dumps(meta))  # Temporary metadata only.
    b, _, _ = retained
    with pytest.raises(ValueError, match='terminal_identity_mismatch'):
        exp.replay_game(run, b, config, None, {'a': cp}, run/'privileged/acceptance')
    assert not (run / 'privileged/002-acceptance-report.json').exists()
    with pytest.raises(ValueError, match='unscoped_failure'):
        exp.replay_game(run, b, config, None, {'a': cp}, run/'privileged/acceptance', terminal_contract=CONTRACT)
    # New temporary fixture representing the caller *before* it logged its own
    # historical exception. The consumed cell and its failure remain untouched.
    at_callback = [e for e in rows(run/'events.jsonl') if 'match' in e]
    (run/'events.jsonl').write_text(''.join(json.dumps(e)+'\n' for e in at_callback))
    result = exp.replay_game(run, b, config, None, {'a': cp}, run/'privileged/acceptance', terminal_contract=CONTRACT)
    assert result['replayed_decisions'] == 74 and result['integrity'] == 'valid'
    assert result['terminal_evidence']['reward'] == 0
    assert result['terminal_evidence']['contract'] == CONTRACT
    saved = read(run / 'privileged/002-acceptance-report.json')
    assert saved['terminal_evidence'] == result['terminal_evidence']


def test_full_episode_still_required_and_global_failure_not_recovered(copied, retained):
    from battlemind.trajectory_eligibility import acceptance_trajectories
    run, _, cp = copied; b, _, events = retained
    evidence = AcceptanceEvidence(run/'privileged/acceptance', SOURCE.parents[1]/'inputs/acceptance-build.json')
    own = [r for r in rows(run/'decisions.jsonl') if r['match'] == 2 and r['player'] == 'a']
    args = (run, read(run/'run.json'), cp, b, own, events, evidence)
    assert assess_episode(*args).status == 'excluded'
    result = assess_episode(*args, terminal_contract=CONTRACT)
    assert result.status == 'accepted' and result.decision_linkage and result.natural_outcome
    assert not result.training_suitable and result.provenance_reason == 'terminal_contract_not_frozen'
    # The retained cell still contains its blocking unscoped experiment_failure.
    episodes, targets = acceptance_trajectories(run, cp, 'diagnostic', evidence, dry_run=True, terminal_contract=CONTRACT)
    assert not episodes and all(t['reward'] is None for t in targets)
    with pytest.raises(ValueError, match='not frozen'):
        acceptance_trajectories(run, cp, 'training', evidence, terminal_contract=CONTRACT)
    for records in [own[:-1], own[1:]]:
        verdict = assess_episode(run, read(run/'run.json'), cp, b, records, events, evidence, terminal_contract=CONTRACT)
        assert verdict.natural_outcome and not verdict.decision_linkage and not verdict.training_suitable


@pytest.mark.parametrize('defect', ['sampling', 'snapshot', 'missing_acceptance', 'corrupt_commitment'])
def test_terminal_pass_cannot_supply_reward_without_decisions(copied, retained, defect):
    run, _, cp = copied; b, _, events = retained
    evidence = AcceptanceEvidence(run/'privileged/acceptance', SOURCE.parents[1]/'inputs/acceptance-build.json')
    own = [r for r in rows(run/'decisions.jsonl') if r['match'] == 2 and r['player'] == 'a']
    if defect == 'sampling': own[-1]['policy_evaluation']['draw'] = .999
    elif defect == 'snapshot': own[-1]['observation']['turn'] += 1
    elif defect == 'missing_acceptance': (evidence.directory/'002-a.client.jsonl').unlink()
    else: (evidence.directory/'battle-gen1ou-3.sim.jsonl').write_text('corrupt')
    verdict = assess_episode(run, read(run/'run.json'), cp, b, own, events, evidence, terminal_contract=CONTRACT)
    assert verdict.natural_outcome and not verdict.decision_linkage
    assert verdict.status == 'excluded' and not verdict.training_suitable


def test_terminal_code_is_post_battle_only():
    for name in ('reinforce.py', 'heuristic.py', 'schema.py', 'adapter.py', 'prediction.py',
                 'opponent_memory.py', 'memory_runtime.py', 'demo_server.py', 'demo_bundle.py'):
        path = ROOT/'src/battlemind'/name
        assert path.is_file(), name
        assert 'terminal_evidence' not in path.read_text(), name
