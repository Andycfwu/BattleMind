"""Opt-in post-match acceptance eligibility. Never imported by policy/feature code.

The CLI only constructs diagnostic trajectories, not an optimizer or checkpoint.
Trust scope: local recorded evidence with hashes, not hostile-writer attestation.
"""
from collections import Counter
from dataclasses import asdict, dataclass
import json
from pathlib import Path
from typing import TYPE_CHECKING

import numpy as np

from .acceptance import read_chain, strict_json, validate_acceptance
from .adapter import resolve_action
from .environment import sha256
from .labels import snapshot_hash
from .reinforce import ReinforceAgent, distribution, load_checkpoint
from .runner import policy_seed
from .reporting import known_gen1_warning
from .schema import snapshot_from_dict

if TYPE_CHECKING:
    from .terminal_evidence import TerminalEvidence

RULE = 'acceptance-v1'
SCHEMA = 'bm-trajectory-eligibility-1'
PROVENANCE = 'bm-rollout-provenance-1'
BUILD = 'b2b0a1b1bdc30749a38e3c6ae3beea27ea03387d75dda0afe4e7ba7051d1b19a'
BUILD_MANIFEST = '41ec777dc02811d55c8b8c3762d24e6e5ee41c488bc3077ad3d2b1fc69d1a813'


@dataclass(frozen=True)
class AcceptanceEvidence:
    directory: Path
    build_manifest: Path


@dataclass(frozen=True)
class EligibilityDecision:
    schema: str
    rule: str
    status: str
    reasons: tuple[str, ...]
    decision_linkage: bool
    natural_outcome: bool
    training_suitable: bool
    provenance_reason: str
    normalization_categories: tuple[str, ...]
    artifacts: tuple[tuple[str, str], ...]
    details: tuple[str, ...]


@dataclass(frozen=True)
class TerminalEligibilityDecision(EligibilityDecision):
    """Opt-in report extension; historical v1 JSON shape stays unchanged."""
    terminal_contract: str
    terminal_evidence: 'TerminalEvidence | None'


def read(path):
    return strict_json(path.read_text(encoding='utf-8'))


def rows(path):
    return [strict_json(line) for line in path.read_text(encoding='utf-8').splitlines() if line]


def contained(root, name):
    result = (root / name).resolve()
    if not result.is_relative_to(root.resolve()):
        raise ValueError('Artifact escapes recorded run')
    return result


def normalization_category(attempt):
    """Narrow supported mappings, after the full request-bound validator succeeds."""
    sampled = attempt['sampled_id']
    choice = attempt['accepted_choice']
    branch = attempt['normalization']
    if branch == 'locked_move' and choice in ('move wrap', 'move clamp', 'move recharge'):
        if sampled.startswith(('move:', 'engine:')):
            return 'locked_' + choice.split()[1]
    if branch == 'gen1_fight' and choice == 'move fight' and sampled.startswith(('move:', 'engine:')):
        return 'gen1_fight'
    if branch == 'no_enabled_moves' and choice == 'move struggle' and sampled == 'engine:struggle':
        return 'no_enabled_moves'
    if branch is None:
        if sampled.startswith('switch:') and choice.startswith('switch '):
            return 'switch'  # Exact own-slot/position mapping checked by validator.
        if sampled.startswith(('move:', 'engine:')) and choice == 'move ' + sampled.split(':')[1]:
            return 'exact_engine' if sampled.startswith('engine:') else 'exact_move'
    raise ValueError('Unsupported sampled-command normalization')


def natural_reward(battle, end, events):
    """Require agreeing normal engine result and both player terminal records."""
    if battle['status'] != 'completed':
        raise ValueError('nonterminal_' + battle['status'])
    if battle.get('detail') or battle['invalid_actions'] or end.get('endType') != 'normal':
        raise ValueError('abnormal_or_cleanup_outcome')
    if battle['battle_tags'] != [end['roomid']] or battle['turns'] != end['turns']:
        raise ValueError('terminal_identity_mismatch')
    winner = battle['winner']
    expected = {'a': {'a': 'win', 'b': 'loss'}, 'b': {'a': 'loss', 'b': 'win'},
                'draw': {'a': 'draw', 'b': 'draw'}}[winner]
    if battle['terminal_results'] != expected:
        raise ValueError('conflicting_terminal_results')
    terminal = [e for e in events if e['kind'] == 'terminal']
    if len(terminal) != 2 or {e['player']: e['result'] for e in terminal} != expected:
        raise ValueError('missing_or_conflicting_terminal_events')
    if any(e['turn'] != battle['turns'] for e in terminal):
        raise ValueError('terminal_turn_mismatch')
    if any(e['kind'] not in ('terminal', 'submitted', 'client_log') or
           (e['kind'] == 'client_log' and not known_gen1_warning(e)) for e in events):
        raise ValueError('failure_disconnect_or_unexpected_event')
    public = [line for line in end['log'] if line.startswith('|win|') or line == '|tie']
    if winner == 'draw':
        if end.get('winner') not in ('', None) or public != ['|tie']:
            raise ValueError('engine_draw_mismatch')
    else:
        name = end[battle['player_roles'][winner]]
        if end['winner'] != name or public != ['|win|' + name]:
            raise ValueError('engine_winner_mismatch')
    # No admin-forced result or synthetic eval may be mistaken for a normal win.
    inputs = end['inputLog']
    if len(inputs) < 3 or not inputs[0].startswith('>start ') or not inputs[1].startswith('>player p1 ') or not inputs[2].startswith('>player p2 '):
        raise ValueError('unsupported_engine_initialization')
    if any(not line.startswith(('>p1 move ', '>p2 move ', '>p1 switch ', '>p2 switch ')) for line in inputs[3:]):
        raise ValueError('admin_or_unsupported_engine_input')
    return {'a': 1., 'b': -1., 'draw': 0.}[winner]


def replay_rows(records, checkpoint, seed):
    agent = ReinforceAgent(checkpoint, seed)
    ids = set()
    requests = set()
    for row in records:
        if row['decision_id'] in ids or row['observation']['request_id'] in requests:
            raise ValueError('Repeated learner decision/request')
        ids.add(row['decision_id']); requests.add(row['observation']['request_id'])
        if snapshot_hash(row['observation']) != row['snapshot_sha256']:
            raise ValueError('Frozen snapshot changed')
        obs = snapshot_from_dict(row['observation'])
        evaluated = json.loads(json.dumps(asdict(agent.act(obs)), allow_nan=False))
        if evaluated != row['policy_evaluation'] or evaluated['chosen_action'] != row['chosen_action']:
            raise ValueError('Policy identity/probability/value/draw/order mismatch')
        if resolve_action(row['chosen_action'], obs, row['legal_mapping']) != row['command']:
            raise ValueError('Sampled action resolution mismatch')
    if not records:
        raise ValueError('Missing learner trajectory')


def provenance(meta, checkpoint):
    p = meta.get('trajectory_provenance', {})
    if p.get('synthetic_setup') is not False:
        return False, 'missing_provenance_or_synthetic_setup'
    if (p.get('schema') != PROVENANCE or p.get('checkpoint_sha256') != checkpoint.sha256
            or p.get('frozen_rollout') is not True or not p.get('specification_sha256')):
        return False, 'invalid_rollout_provenance'
    if p.get('phase') != 'training' or p.get('purpose') != 'on_policy_rollout':
        return False, 'nontraining_' + str(p.get('phase'))
    return True, 'explicit_on_policy_training_rollout'


def assess_episode(path, meta, checkpoint, battle, records, events, evidence, *,
                   terminal_contract='legacy-terminal-v1'):
    from .terminal_evidence import LEGACY, check_contract, validate_terminal
    check_contract(terminal_contract)
    terminal_result = None
    reasons = []; details = []; hashes = {}; categories = []; linked = False; natural = False
    def identified(p):
        hashes[str(p.resolve())] = sha256(p)
        return p
    training, provenance_reason = provenance(meta, checkpoint)
    if terminal_contract != LEGACY and training and meta.get('terminal_contract') != terminal_contract:
        training, provenance_reason = False, 'terminal_contract_not_frozen'
    end = None
    try:
        for name in ('run.json', 'decisions.jsonl', 'battles.jsonl', 'events.jsonl'):
            identified(path / name)
        model = contained(path, meta['reinforce_checkpoints']['a']['path'])
        loaded = load_checkpoint(identified(model))
        if (loaded != checkpoint or meta['policies']['a']['name'] != 'reinforce' or
                meta['reinforce_checkpoints']['a']['sha256'] != checkpoint.sha256):
            raise ValueError('Wrong frozen rollout checkpoint')
        index = battle['match']
        if any(r['match'] != index or r['player'] != 'a' for r in records):
            raise ValueError('Cross-episode learner decision')
        replay_rows(records, checkpoint, policy_seed(meta['config']['seed'], index, 'a'))
        if records != rows(identified(path / f'privileged/attempts/{index:03d}-a.jsonl')):
            raise ValueError('Original own journal disagrees with merged decisions')
        if evidence is None:
            raise ValueError('Missing acceptance evidence')
        manifest = identified(evidence.build_manifest)
        if sha256(manifest) != BUILD_MANIFEST or read(manifest)['build_id'] != BUILD:
            raise ValueError('Unsupported recording build')
        session = read(identified(evidence.directory / 'session.json'))
        if session['build'] != BUILD or session['build_manifest_sha256'] != BUILD_MANIFEST:
            raise ValueError('Recording session/build mismatch')
        if len(battle['battle_tags']) != 1:
            raise ValueError('Ambiguous room')
        room = battle['battle_tags'][0]
        clients = [identified(evidence.directory / f'{index:03d}-{s}.client.jsonl') for s in ('a', 'b')]
        end_path = identified(contained(path, battle['engine_record']['path']))
        end = read(end_path)
        report = validate_acceptance(clients, identified(evidence.directory / f'{room}.room.jsonl'),
            identified(evidence.directory / f'{room}.sim.jsonl'), session=session['session'], build=BUILD,
            engine_record=end_path, engine_sha256=battle['engine_record']['sha256'])
        if report['integrity'] != 'valid':
            raise ValueError('Acceptance integrity: ' + report.get('reason', 'unknown'))
        # No search-ahead: exact committed indices must cover every engine input.
        if sorted(a['commit_index'] for a in report['attempts'] if a['status'] == 'committed') != list(range(3, len(end['inputLog']))):
            raise ValueError('Unexplained engine commitment gap')
        own = [a for a in report['attempts'] if a['side'] == battle['player_roles']['a']]
        if len(own) != len(records) or any(a['status'] != 'committed' for a in own):
            raise ValueError('Learner rejected/replaced/cancelled/retried/missing commitment')
        chain = read_chain(clients[0], session['session'], BUILD, 'client')
        attempted = [e for e in chain if e['kind'] == 'attempt']
        if [a['decision'] for a in attempted] != records or [a['attempt'] for a in attempted] != [a['attempt'] for a in own]:
            raise ValueError('Request/attempt/decision alignment mismatch')
        actionable = {e['rqid'] for e in chain if e['kind'] == 'request'
                      and not read_request_wait(e['raw'])}
        if actionable != {r['observation']['request_id'] for r in records}:
            raise ValueError('Unexplained actionable request gap')
        categories = [normalization_category(a) for a in own]
        linked = True
    except (ValueError, KeyError, TypeError, OSError, IndexError, AttributeError) as exc:
        reasons.append('decision_contract_unverified'); details.append(str(exc))
    try:
        end_path = identified(contained(path, battle['engine_record']['path']))
        if sha256(end_path) != battle['engine_record']['sha256']:
            raise ValueError('Official outcome hash mismatch')
        if end is None:
            end = read(end_path)
        if terminal_contract == LEGACY:
            natural_reward(battle, end, events)
        else:
            # Identity comes from the same supported manifest/session used for
            # acceptance. A terminal check alone never substitutes for linkage.
            if evidence is None or sha256(evidence.build_manifest) != BUILD_MANIFEST:
                raise ValueError('Missing supported terminal engine build')
            session = read(evidence.directory / 'session.json')
            if session['build_manifest_sha256'] != BUILD_MANIFEST:
                raise ValueError('Terminal engine manifest mismatch')
            terminal_result = validate_terminal(battle, end, events,
                contract=terminal_contract, engine_build=session['build'])
        if meta.get('trajectory_provenance', {}).get('synthetic_setup') is True:
            raise ValueError('synthetic_probe')
        natural = True
    except (ValueError, KeyError, TypeError, OSError, IndexError, AttributeError) as exc:
        reasons.append('natural_outcome_unverified'); details.append(str(exc))
    fields = (SCHEMA, RULE, 'excluded' if reasons else 'accepted', tuple(reasons), linked,
        natural, training and not reasons, provenance_reason, tuple(categories), tuple(sorted(hashes.items())), tuple(details))
    if terminal_contract != LEGACY:
        return TerminalEligibilityDecision('bm-trajectory-eligibility-2', *fields[1:],
            terminal_contract, terminal_result)
    return EligibilityDecision(*fields)


def read_request_wait(raw):
    req = strict_json(raw)
    return bool(req.get('wait') or req.get('teamPreview'))


def acceptance_trajectories(path, checkpoint, phase, evidence, *, dry_run=False,
                            terminal_contract='legacy-terminal-v1'):
    from .reinforce_training import Episode, Step
    from .terminal_evidence import LEGACY, check_contract
    check_contract(terminal_contract)
    meta = read(path / 'run.json')
    if not dry_run and terminal_contract != LEGACY and meta.get('terminal_contract') != terminal_contract:
        raise ValueError('Terminal contract was not frozen in rollout metadata')
    suitable, reason = provenance(meta, checkpoint)
    if not dry_run and (phase != 'training' or not suitable):
        raise ValueError('Acceptance-backed training blocked by provenance: ' + reason)
    emitted_phase = 'diagnostic_dry_run' if dry_run else 'training'
    decisions = rows(path / 'decisions.jsonl'); events = rows(path / 'events.jsonl')
    battles = rows(path / 'battles.jsonl')
    if len({b['match'] for b in battles}) != len(battles):
        raise ValueError('Duplicate battle identity')
    if any(r['match'] not in {b['match'] for b in battles} for r in decisions):
        raise ValueError('Orphan decision')
    episodes = []; targets = []; run_hash = sha256(path / 'run.json')
    for battle in battles:
        own = [r for r in decisions if r['match'] == battle['match'] and r['player'] == 'a']
        own_events = [e for e in events if e.get('match') == battle['match'] or 'match' not in e]
        verdict = assess_episode(path, meta, checkpoint, battle, own, own_events, evidence,
                                 terminal_contract=terminal_contract)
        reward = {'a': 1., 'b': -1., 'draw': 0.}[battle['winner']] if verdict.status == 'accepted' else None
        key = f'{run_hash}:{battle["match"]}'
        targets.append({'battle_key': key, 'phase': emitted_phase, 'recorded_phase': meta.get('trajectory_provenance', {}).get('phase'),
            'checkpoint_sha256': checkpoint.sha256, 'reward': reward, 'exclusion': None if reward is not None else 'episode_contract_unverified',
            'decision_ids': [r['decision_id'] for r in own], 'decisions_sha256': sha256(path / 'decisions.jsonl'),
            'eligibility': asdict(verdict), 'dry_run': dry_run})
        if reward is None:
            continue
        steps = []
        for row in own:
            obs = snapshot_from_dict(row['observation'])
            p, v, logits, s, a = distribution(obs, checkpoint.parameters)
            index = [action.id for action in obs.legal_actions].index(row['chosen_action'])
            prior = logits - a @ np.asarray(checkpoint.parameters.actor).T @ s
            for array in (s, a, prior, p):
                array.setflags(write=False)
            steps.append(Step(s, a, prior, index, p, v))
        episodes.append(Episode(key, checkpoint.sha256, reward, tuple(steps), emitted_phase))
    return episodes, targets


def dry_run_report(path, checkpoint, evidence):
    """Read-only boundary exercise; no optimizer import/call or model serialization."""
    from .reinforce_training import trajectories
    before = asdict(checkpoint)
    legacy, old_targets = trajectories(path, checkpoint, 'diagnostic_dry_run')
    episodes, targets = trajectories(path, checkpoint, 'diagnostic_dry_run', eligibility_rule=RULE,
                                     acceptance=evidence, dry_run=True)
    if asdict(checkpoint) != before:
        raise ValueError('Frozen model changed')
    return {'schema': 'bm-eligibility-comparison-1', 'rule': RULE, 'legacy_eligible': len(legacy),
        'acceptance_eligible': len(episodes), 'additional': sum(a['reward'] is not None and b['reward'] is None for a, b in zip(targets, old_targets)),
        'decision_linkage_episodes': sum(t['eligibility']['decision_linkage'] for t in targets),
        'natural_outcomes': sum(t['eligibility']['natural_outcome'] for t in targets),
        'actual_training_episodes': 0, 'optimizer_calls': 0, 'parameters_unchanged': True,
        'constructed_steps': sum(len(e.steps) for e in episodes),
        'categories': dict(Counter(c for t in targets for c in t['eligibility']['normalization_categories'])),
        'legacy_targets': old_targets, 'targets': targets}


if __name__ == '__main__':
    import argparse
    parser = argparse.ArgumentParser(description='Read-only dry-run trajectory comparison; never trains.')
    parser.add_argument('--run', type=Path, required=True)
    parser.add_argument('--checkpoint', type=Path, required=True)
    parser.add_argument('--acceptance', type=Path)
    parser.add_argument('--build-manifest', type=Path)
    parser.add_argument('--output', type=Path, required=True)
    args = parser.parse_args()
    if bool(args.acceptance) != bool(args.build_manifest):
        parser.error('Both acceptance directory and build manifest are required together')
    args.output.mkdir(parents=True, exist_ok=False)
    evidence = AcceptanceEvidence(args.acceptance, args.build_manifest) if args.acceptance else None
    report = dry_run_report(args.run, load_checkpoint(args.checkpoint), evidence)
    (args.output / 'report.json').write_text(json.dumps(report, indent=2, allow_nan=False), encoding='utf-8')
    print(json.dumps({k: v for k, v in report.items() if k not in ('targets', 'legacy_targets')}, indent=2))
