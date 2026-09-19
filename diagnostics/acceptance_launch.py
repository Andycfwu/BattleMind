"""Scenario-specific Node preload serialization and zero-battle readiness."""
import json
import os
from pathlib import Path
import subprocess
import sys

from battlemind.environment import ROOT, executable
from diagnostics.acceptance_preflight import DeadlineIO, supervise
from diagnostics.acceptance_readiness import save


def scenario_environment(base, setup, engine, output, name):
    if name not in ('wrap', 'clamp', 'fight', 'struggle', 'stale', 'replace_cancel', 'terminal_clause'):
        raise ValueError('Unknown scenario')
    # NODE_OPTIONS has its own tokenizer, including backslash escaping inside
    # quotes. Windows accepts forward slashes; Python shell quoting is irrelevant.
    path = Path(setup).resolve().as_posix()
    if any(c in path for c in ('"', '\n', '\r', '\x00')):
        raise ValueError('Unsupported preload path')
    env = dict(base)
    # Deliberately replace inherited options, as the isolated scenario harness did.
    env.update(NODE_OPTIONS=f'--require "{path}"',
               BM_SCENARIO_ENGINE=str(Path(engine).resolve()),
               BM_SCENARIO_SETUP_LOG=str(Path(output).resolve()), BM_SCENARIO_NAME=name)
    return env


def preload_check(setup, engine, env, io):
    """Node itself proves require-cache presence; imports no battle instance."""
    script = "const p=require.resolve(process.argv[1]);if(!require.cache[p])throw Error('Preload absent');console.log(JSON.stringify({loaded:p,marker:'preload-loaded',games_requested:0}));"
    result = subprocess.run([executable('node'), '-e', script, str(Path(setup).resolve())],
        cwd=engine, env=env, capture_output=True, text=True, encoding='utf-8',
        timeout=min(10, io.remaining('preload check')),
        creationflags=subprocess.CREATE_NO_WINDOW if os.name == 'nt' else 0)
    io.check('preload check finished')
    if result.returncode:
        raise ValueError('Node preload failed: ' + result.stderr[-3000:])
    value = json.loads(result.stdout)
    if value['marker'] != 'preload-loaded' or Path(value['loaded']).resolve() != Path(setup).resolve():
        raise ValueError('Wrong preload loaded')
    return value


def main():
    import argparse
    import time
    from battlemind.environment import process_env
    from battlemind.acceptance_build import recording_environment
    from diagnostics.acceptance_readiness import listeners
    parser = argparse.ArgumentParser(description='Two zero-battle scenario-preload startup checks; no collection.')
    parser.add_argument('--output', type=Path, required=True)
    args = parser.parse_args()
    output = args.output.resolve()
    if not output.is_relative_to(ROOT/'runs'):
        raise ValueError('Output must be under runs/')
    output.mkdir(parents=True, exist_ok=False)
    started = time.monotonic()
    io = DeadlineIO(started+120)
    results = {}
    failure = None
    try:
        spec = json.loads(io.read_text(ROOT/'configs/acceptance-normalization-replacement.json'))
        setup = ROOT/'diagnostics/acceptance_scenario_setup_v2.cjs'
        for name, engine in (('original', ROOT/'.local/pokemon-showdown'),
                             ('instrumented', ROOT/spec['derived'])):
            if name == 'instrumented':
                base = recording_environment(engine, output/'privileged/acceptance', io=io)
            else:
                base = {k:v for k,v in process_env().items() if not k.startswith('BATTLEMIND_ACCEPTANCE_')}
            env = scenario_environment(base, setup, engine, output/f'privileged/{name}-setup.json', 'wrap')
            results[name] = scenario_readiness(setup, engine, env, output/name, io)
            if (output/f'privileged/{name}-setup.json').exists():
                raise ValueError('Unexpected battle setup during zero-battle readiness')
    except Exception as exc:
        failure = f'{type(exc).__name__}: {exc}'
    value = {'failure':failure, 'games_requested':0, 'scenario_instances_requested':0,
             'elapsed_seconds':time.monotonic()-started, 'maximum_seconds':120,
             'results':results, 'remaining_listeners':listeners(8000)}
    save(output/'verification.json', value)
    print(json.dumps({k:v for k,v in value.items() if k!='results'}))
    if failure or value['remaining_listeners']:
        raise SystemExit(1)


def scenario_readiness(setup, engine, env, output, io, port=8000):
    """Same preload/env, LocalServer entry point and cwd as real scenarios."""
    io.check('scenario readiness')
    output.mkdir(parents=True, exist_ok=False)
    save(output/'preload.json', preload_check(setup, engine, env, io))
    if io.remaining('startup reserve') < 35:
        raise ValueError('Insufficient startup/cleanup reservation')
    until = min(io.until-5, io.clock()+40)
    with (output/'console.txt').open('x') as log:
        supervise([sys.executable, '-B', str(ROOT/'diagnostics/acceptance_readiness.py'),
                   '--worker', '--engine', str(engine), '--output', str(output),
                   '--port', str(port), '--until', str(until)], DeadlineIO(until), log,
                  env=env, record=lambda row: save(output/'process.json', row))
    value = json.loads(io.read_text(output/'lifecycle.json'))
    if value['failure']:
        raise ValueError(value['failure'])
    return value


if __name__ == '__main__':
    main()
