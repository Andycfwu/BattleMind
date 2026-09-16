"""Offline process-launch tests: no server or battle is created."""
import json
import os
from pathlib import Path
import subprocess
import time

import pytest

from battlemind.environment import process_env, executable
from diagnostics import acceptance_launch as launch
from diagnostics.acceptance_preflight import DeadlineIO, DeadlineExpired


def fixture(tmp_path):
    folder=tmp_path/'preload directory with spaces';folder.mkdir()
    setup=folder/'setup file.cjs'
    setup.write_text("global.__launchMarker='loaded';",encoding='utf-8')
    return setup


def test_real_node_loads_spaced_preload_and_preserves_base(tmp_path):
    setup=fixture(tmp_path);base=process_env();base['NODE_OPTIONS']='--trace-warnings'
    env=launch.scenario_environment(base,setup,tmp_path,tmp_path/'setup.json','wrap')
    assert '\\' not in env['NODE_OPTIONS']
    assert base['NODE_OPTIONS']=='--trace-warnings'
    value=launch.preload_check(setup,tmp_path,env,DeadlineIO(time.monotonic()+10))
    assert value['marker']=='preload-loaded' and value['games_requested']==0


@pytest.mark.skipif(os.name!='nt',reason='Windows backslash regression')
def test_old_windows_serialization_fails_with_existing_spaced_path(tmp_path):
    setup=fixture(tmp_path);env=process_env()
    env['NODE_OPTIONS']=f'--require "{setup}"'
    result=subprocess.run([executable('node'),'-e',''],cwd=tmp_path,env=env,
        capture_output=True,text=True,timeout=10,creationflags=subprocess.CREATE_NO_WINDOW)
    assert result.returncode!=0 and 'Cannot find module' in result.stderr


def test_missing_preload_stops_before_server_worker(tmp_path,monkeypatch):
    setup=tmp_path/'missing.cjs'
    env=launch.scenario_environment(process_env(),setup,tmp_path,tmp_path/'setup.json','clamp')
    monkeypatch.setattr(launch,'supervise',lambda *a,**k:pytest.fail('Server must not start'))
    with pytest.raises(ValueError,match='preload failed'):
        launch.scenario_readiness(setup,tmp_path,env,tmp_path/'out',DeadlineIO(time.monotonic()+50))


def test_expired_deadline_stops_before_process(tmp_path,monkeypatch):
    monkeypatch.setattr(launch.subprocess,'run',lambda *a,**k:pytest.fail('No process after deadline'))
    with pytest.raises(DeadlineExpired):
        launch.preload_check(tmp_path/'setup.cjs',tmp_path,{},DeadlineIO(time.monotonic()-1))


def test_actual_preload_required_not_just_resolvable(tmp_path):
    setup=fixture(tmp_path);env=process_env();env.pop('NODE_OPTIONS',None)
    with pytest.raises(ValueError,match='Preload absent'):
        launch.preload_check(setup,tmp_path,env,DeadlineIO(time.monotonic()+10))


def test_readiness_passes_exact_env_to_owned_worker(tmp_path,monkeypatch):
    env={'NODE_OPTIONS':'sentinel'}
    monkeypatch.setattr(launch,'preload_check',lambda *a:{'marker':'test-only'})
    def worker(args,io,log,**kwargs):
        assert kwargs['env'] is env
        assert args[args.index('--engine')+1]==str(tmp_path)
        launch.save(tmp_path/'out/lifecycle.json',{'failure':None,'games_requested':0})
    monkeypatch.setattr(launch,'supervise',worker)
    assert launch.scenario_readiness(tmp_path/'setup.cjs',tmp_path,env,tmp_path/'out',
        DeadlineIO(time.monotonic()+50))['games_requested']==0


def test_invalid_scenario_rejected(tmp_path):
    with pytest.raises(ValueError,match='Unknown scenario'):
        launch.scenario_environment({},tmp_path/'x',tmp_path,tmp_path/'out','unknown')
