"""Read-only retained terminal replay; copies/outputs are diagnostic, never training.

Does not start a server, reserve games, construct a training batch or call updates.
Run with a fresh --output directory. Only the named failed cell/dependencies are read.
"""
import argparse
import ast
from dataclasses import asdict
import json
from pathlib import Path
import shutil
import sys
import time
from unittest.mock import patch

if __package__ in (None, ''):
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from battlemind.adaptation_experiment import artifacts
from battlemind.environment import ROOT, sha256
from battlemind.reinforce import load_checkpoint
from battlemind.terminal_evidence import PUBLIC_V2, UPSTREAM, BATTLE_SOURCE_SHA256, validate_terminal
from battlemind.trajectory_eligibility import (
    AcceptanceEvidence, BUILD, BUILD_MANIFEST, acceptance_trajectories, assess_episode,
    natural_reward, read, rows,
)
from diagnostics import eligibility_compare as exp

ATTEMPT = ROOT/'runs/eligibility-comparison-replacement-1'
CELL = ATTEMPT/'training/legacy-b4-vs-v2'


def save(path, data):
    with path.open('x', encoding='utf-8') as f:
        json.dump(data, f, indent=2, allow_nan=False)


def verify(output):
    started = time.monotonic()
    output.mkdir(parents=True, exist_ok=False)
    paths = [p for p in CELL.rglob('*') if p.is_file()]
    paths += [ATTEMPT/name for name in ('ledger.json', 'report.json', 'freeze.json',
                                      'closure.json', 'verification.json', 'training-console.txt',
                                      'inputs/acceptance-build.json',
                                      'source-snapshot/src/battlemind/trajectory_eligibility.py')]
    dependencies = [ROOT/'runs/reinforce-main/checkpoints/c0.json',
                    ROOT/'runs/reinforce-main/checkpoints/c6.json',
                    ROOT/'models/v4-supervised.json', ROOT/'runs/v5-acceptance/selected.json',
                    ROOT/'configs/v6-experiment.json', ROOT/'configs/reinforce-loader-compatibility.json']
    paths += dependencies
    engine_source = ROOT/'.local/pokemon-showdown/sim/battle.ts'
    paths.append(engine_source)
    before = {str(p.relative_to(ROOT).as_posix()):sha256(p) for p in sorted(set(paths))}
    save(output/'before-hashes.json', before)
    try:
        assert sha256(engine_source) == BATTLE_SOURCE_SHA256
        build = read(ATTEMPT/'inputs/acceptance-build.json')
        assert sha256(ATTEMPT/'inputs/acceptance-build.json') == BUILD_MANIFEST
        assert build['build_id'] == BUILD and build['upstream_commit'] == UPSTREAM
        artifacts()  # Unmodified strict original V4/V5 loaders and content pins.
        checkpoints = {p.relative_to(ROOT).as_posix():load_checkpoint(p).sha256 for p in dependencies[:2]}
        cp = load_checkpoint(CELL/'reinforce-a.json'); original_model = asdict(cp)
        checkpoints[(CELL/'reinforce-a.json').relative_to(ROOT).as_posix()] = cp.sha256
        battles = rows(CELL/'battles.jsonl'); b = battles[2]
        end = read(CELL/b['engine_record']['path'])
        events = [e for e in rows(CELL/'events.jsonl') if e.get('match') == 2]
        frozen_source = ATTEMPT/'source-snapshot/src/battlemind/trajectory_eligibility.py'
        node = next(n for n in ast.parse(frozen_source.read_text()).body
                    if isinstance(n, ast.FunctionDef) and n.name == 'natural_reward')
        namespace = {'known_gen1_warning': exp.known_gen1_warning}
        exec(compile(ast.Module(body=[node], type_ignores=[]), str(frozen_source), 'exec'), namespace)
        rejections = []
        for validator in (namespace['natural_reward'], natural_reward):
            try:
                validator(b, end, events)
            except ValueError as e:
                assert str(e) == 'terminal_identity_mismatch'
                rejections.append(str(e))
            else:
                raise AssertionError('Historical rejection lost')
        terminal = validate_terminal(b, end, events, contract=PUBLIC_V2, engine_build=BUILD)
        ev = AcceptanceEvidence(CELL/'privileged/acceptance', ATTEMPT/'inputs/acceptance-build.json')
        own = [r for r in rows(CELL/'decisions.jsonl') if r['match'] == 2 and r['player'] == 'a']
        verdict = assess_episode(CELL, read(CELL/'run.json'), cp, b, own, events, ev, terminal_contract=PUBLIC_V2)
        assert verdict.status == 'accepted'
        episodes, targets = acceptance_trajectories(CELL, cp, 'diagnostic', ev, dry_run=True, terminal_contract=PUBLIC_V2)
        assert not episodes and all(t['reward'] is None for t in targets)

        fixture = output/'callback-fixture'
        shutil.copytree(CELL, fixture)
        config = exp.runner.RunConfig(**read(fixture/'run.json')['config'])
        replayed = []
        # Ordinary retained win/draw reproduce the historical caller report.
        for row in battles[:2]:
            destination = fixture/f'privileged/{row["match"]:03d}-acceptance-report.json'
            original = read(destination); destination.unlink()  # This new copy only.
            result = exp.replay_game(fixture, row, config, None, {'a':cp}, fixture/'privileged/acceptance')
            assert read(destination) == original
            replayed.append(result)
        # Fixture models the instant before the caller appended its exception.
        # Retain an explicit record of that sole copied-input edit.
        all_events = rows(fixture/'events.jsonl')
        removed = [e for e in all_events if 'match' not in e]
        assert removed == [{'kind':'experiment_failure', 'message':'ValueError: terminal_identity_mismatch'}]
        save(output/'fixture-only-changes.json', dict(reason='post-battle caller before its historical exception', removed_events=removed,
            not_training_data=True, original_events_sha256=sha256(CELL/'events.jsonl')))
        (fixture/'events.jsonl').write_text(''.join(json.dumps(e)+'\n' for e in all_events if 'match' in e))
        replayed.append(exp.replay_game(fixture, b, config, None, {'a':cp}, fixture/'privileged/acceptance', terminal_contract=PUBLIC_V2))
        assert asdict(cp) == original_model
        result = dict(schema='bm-terminal-repair-verification-1', ok=True,
            historical_rejections=rejections, terminal_diagnostic=asdict(terminal),
            episode_scoped_diagnostic=asdict(verdict), stopped_cell_diagnostic_targets=targets,
            stopped_cell_diagnostic_episodes=len(episodes), caller_replay=replayed,
            replayed_decisions=sum(r['replayed_decisions'] for r in replayed), strict_checkpoints=checkpoints,
            v4_v5_strict_loads=True, source_reference=dict(commit=UPSTREAM,battle_ts_sha256=BATTLE_SOURCE_SHA256),
            servers_started=0, games_requested=0, optimizer_calls=0, checkpoint_writes=0,
            historical_eligibility_changed=False, seconds=time.monotonic()-started)
        save(output/'verification.json', result)
        print(json.dumps({k:v for k,v in result.items() if k not in ('episode_scoped_diagnostic','stopped_cell_diagnostic_targets','caller_replay')}, indent=2))
    finally:
        after = {p:sha256(ROOT/p) for p in before}
        save(output/'after-hashes.json', after)
        changed = [p for p in before if before[p] != after[p]]
        save(output/'preservation.json', dict(files=len(before), changed=changed, ok=not changed))
        if changed:
            raise ValueError('Historical repair inputs changed')


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--output', type=Path, required=True)
    args = parser.parse_args()
    def forbidden(*a, **kw):
        raise AssertionError('Offline verification cannot collect or optimize')
    with patch('battlemind.reinforce_training.update', forbidden), patch('battlemind.reinforce_training.gradients', forbidden), \
         patch('diagnostics.eligibility_compare.batch_update', forbidden), patch('diagnostics.eligibility_compare.collect_cell', forbidden), \
         patch('diagnostics.eligibility_compare.LocalServer', forbidden), patch('battlemind.runner.play_match', forbidden), \
         patch('battlemind.reinforce.save_checkpoint', forbidden):
        verify(args.output)
