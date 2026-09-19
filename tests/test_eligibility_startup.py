"""Real startup/stop orchestration with no live preflight, games or updates."""
from contextlib import contextmanager
from pathlib import Path
import ast

import pytest

from diagnostics import eligibility_compare as exp


class ProbeComplete(RuntimeError):
    """Intentional offline stop at the collection boundary, before a reservation."""


@pytest.fixture(params=['original', 'replacement'])
def startup(tmp_path, monkeypatch, request):
    root = tmp_path/'fresh-attempt'
    original = exp.ROOT/exp.read(exp.SPEC)['initial']['path']
    if not original.exists():
        pytest.skip('Retained initialization required for startup compatibility test')
    calls = {'preflight': 0, 'collection_boundary': 0, 'forbidden': 0}
    observed = {}
    monkeypatch.setattr(exp, 'OUTPUT' if request.param == 'original' else 'REPLACEMENT_OUTPUT', root)
    monkeypatch.setattr(exp, 'ENTRY', exp.time.monotonic())

    def forbidden(*args, **kwargs):
        calls['forbidden'] += 1
        raise AssertionError('Live collection, subprocesses and optimization are forbidden')

    for name in ('LocalServer', 'inspect_server', 'operational_preflight',
                 'recording_environment', 'supervise', 'batch_update', 'controlled_update'):
        monkeypatch.setattr(exp, name, forbidden)
    monkeypatch.setattr(exp.runner, 'play_match', forbidden)
    monkeypatch.setattr(exp.Ledger, 'request', forbidden)
    monkeypatch.setattr(exp, 'listeners', lambda port: [])

    def offline_preflight(path, io):
        calls['preflight'] += 1
        # Only replace dependency/server preparation, not worker/startup/collection.
        c = exp.read(exp.specification_paths(path)[0])
        io.copy(original, path/'inputs/initial.json')
        exp.save(path/'freeze.json', dict(configuration=c, source={},
            inputs={'inputs/initial.json': io.hash(path/'inputs/initial.json')}))

    async def boundary(path, index, io):
        calls['collection_boundary'] += 1
        observed['manifest'] = exp.read(path/'batches/legacy-b1.json')
        observed['ledger'] = exp.read(path/'ledger.json')
        observed['index'] = index
        raise ProbeComplete('offline collection boundary reached; no game requested')

    monkeypatch.setattr(exp, 'preflight', offline_preflight)
    monkeypatch.setattr(exp, 'collect_cell', boundary)
    # Keep worker guards, phase accounting, collection and partial reporting real.
    monkeypatch.setattr(exp, 'run_worker',
        lambda path, phase, ledger: exp.worker(path, phase, ledger.deadline(phase)))
    return root, calls, observed


def assert_stopped(root, calls, reason, failed_phase):
    ledger = exp.read(root/'ledger.json')
    assert ledger['state'] == 'stopped'
    assert reason in ledger['failure']
    assert ledger['phases'][failed_phase]['state'] == 'stopped'
    assert ledger['phases']['reporting']['state'] == 'finished'
    assert all(p['requested'] == p['reserved'] == 0 for p in ledger['phases'].values())
    assert all(c['state'] == 'planned' and c['requested'] == c['reserved'] == 0
               for c in ledger['cells'])
    assert sum(c['games'] for c in ledger['cells']) == 2088
    assert calls['forbidden'] == 0
    assert not (root/'checkpoints').exists()
    assert not list(root.rglob('battles.jsonl'))
    assert not list((root/'batches').glob('*-update-*.json'))
    assert exp.read(root/'closure.json')['failure'] == ledger['failure']
    report = exp.read(root/'report.json')
    if 'phases' in report:
        for phase, planned in exp.GAMES.items():
            assert report['phases'][phase]['requested'] == 0
            assert report['phases'][phase]['never_requested'] == planned
            assert report['phases'][phase]['completed_mean_terminal_reward'] is None
    else:
        assert report == dict(failure=ledger['failure'], requested=0, complete=False)
    # Neither repeated closure nor phase finish may keep charging a stopped run.
    original = (root/'ledger.json').read_bytes()
    stopped = exp.Ledger(root, clock=lambda: ledger['stop'] + 1000)
    stopped.finish(failed_phase, False, 'second finish')
    stopped.close('second close')
    assert (root/'ledger.json').read_bytes() == original
    with pytest.raises(ValueError, match='Unreserved worker'):
        exp.worker(root, 'training', 0)
    with pytest.raises(FileExistsError):
        exp.main(root)
    assert (root/'ledger.json').read_bytes() == original


def test_fresh_main_reaches_first_manifest_without_live_work(startup):
    root, calls, observed = startup
    assert not root.exists()
    assert exp.main(root) is False  # Deliberate boundary stop, not a completed experiment.
    assert calls == {'preflight': 1, 'collection_boundary': 1, 'forbidden': 0}
    assert observed['index'] == 0
    ledger = observed['ledger']
    assert ledger['phases']['preflight']['state'] == 'finished'
    assert ledger['phases']['training']['state'] == 'running'
    assert ledger['all_allocations_reserved_before_training'] is True
    assert observed['manifest'] == dict(
        parent_sha256=exp.read(exp.SPEC)['initial']['sha256'], eligibility='legacy-v1',
        schedule=[c for c in ledger['cells'] if c['phase'] == 'training'
                  and c['arm'] == 'legacy' and c['batch'] == 1])
    assert len(observed['manifest']['schedule']) == 3
    assert_stopped(root, calls, 'ProbeComplete', 'training')


@pytest.mark.parametrize('kind', ['empty_directory', 'retained_directory', 'file'])
def test_existing_output_rejected_unchanged(startup, kind):
    root, calls, _ = startup
    if kind == 'file':
        root.write_bytes(b'existing file')
    else:
        root.mkdir()
        if kind == 'retained_directory':
            (root/'ledger.json').write_bytes(b'{"state":"stopped"}')
            (root/'evidence').write_bytes(b'preserve')
    before = {str(p): p.read_bytes() for p in ([root] if root.is_file()
              else root.rglob('*')) if p.is_file()}
    with pytest.raises(FileExistsError):
        exp.main(root)
    after = {str(p): p.read_bytes() for p in ([root] if root.is_file()
             else root.rglob('*')) if p.is_file()}
    assert before == after
    assert calls == {'preflight': 0, 'collection_boundary': 0, 'forbidden': 0}


def test_batch_directory_failure_stops_before_preflight_or_collection(startup, monkeypatch):
    root, calls, _ = startup
    mkdir = Path.mkdir

    def deny(path, *args, **kwargs):
        if path == root/'batches':
            raise PermissionError('injected batch directory failure')
        return mkdir(path, *args, **kwargs)

    monkeypatch.setattr(Path, 'mkdir', deny)
    assert exp.main(root) is False
    assert calls == {'preflight': 0, 'collection_boundary': 0, 'forbidden': 0}
    assert_stopped(root, calls, 'injected batch directory failure', 'preflight')


@pytest.mark.parametrize('kind', ['open_denied', 'partial_write', 'existing_manifest'])
def test_batch_manifest_failure_stops_before_collection(startup, monkeypatch, kind):
    root, calls, _ = startup
    target = root/'batches/legacy-b1.json'
    open_file = Path.open
    preflight = exp.preflight

    if kind == 'existing_manifest':
        def collision(path, io):
            preflight(path, io)
            target.write_bytes(b'pre-existing manifest must not be overwritten')
        monkeypatch.setattr(exp, 'preflight', collision)
    else:
        class BrokenWriter:
            def __init__(self, stream): self.stream = stream
            def write(self, text):
                self.stream.write(text[:1])
                raise OSError('injected partial manifest write failure')

        @contextmanager
        def partial(path, *args, **kwargs):
            with open_file(path, *args, **kwargs) as stream:
                yield BrokenWriter(stream)

        def deny(path, mode='r', *args, **kwargs):
            if path == target and mode == 'x':
                if kind == 'open_denied':
                    raise PermissionError('injected manifest open failure')
                return partial(path, mode, *args, **kwargs)
            return open_file(path, mode, *args, **kwargs)
        monkeypatch.setattr(Path, 'open', deny)

    assert exp.main(root) is False
    assert calls == {'preflight': 1, 'collection_boundary': 0, 'forbidden': 0}
    reason = {'existing_manifest': 'FileExistsError', 'open_denied': 'injected manifest open failure',
              'partial_write': 'injected partial manifest write failure'}[kind]
    assert_stopped(root, calls, reason, 'training')
    if kind == 'existing_manifest':
        assert target.read_bytes() == b'pre-existing manifest must not be overwritten'
    elif kind == 'partial_write':
        assert target.read_text() == '{'


def test_cannot_create_root_never_enters_worker(startup, monkeypatch):
    root, calls, _ = startup
    mkdir = Path.mkdir

    def deny(path, *args, **kwargs):
        if path == root: raise PermissionError('injected output root failure')
        return mkdir(path, *args, **kwargs)

    monkeypatch.setattr(Path, 'mkdir', deny)
    with pytest.raises(PermissionError, match='injected output root failure'):
        exp.main(root)
    assert not root.exists()  # No on-disk report is possible without a writable root.
    assert calls == {'preflight': 0, 'collection_boundary': 0, 'forbidden': 0}


@pytest.mark.parametrize('kind', ['directory', 'file'])
def test_existing_batch_path_not_reused(startup, monkeypatch, kind):
    root, calls, _ = startup
    mkdir = Path.mkdir
    target = root/'batches'

    def collision(path, *args, **kwargs):
        result = mkdir(path, *args, **kwargs)
        if path == root:
            if kind == 'directory':
                mkdir(target)
                (target/'preserve').write_bytes(b'existing evidence')
            else:
                target.write_bytes(b'existing evidence')
        return result

    monkeypatch.setattr(Path, 'mkdir', collision)
    assert exp.main(root) is False
    assert calls == {'preflight': 0, 'collection_boundary': 0, 'forbidden': 0}
    assert_stopped(root, calls, 'FileExistsError', 'preflight')
    assert (target/'preserve' if kind == 'directory' else target).read_bytes() == b'existing evidence'


def test_replacement_changes_only_attempt_metadata():
    original = exp.read(exp.SPEC)
    new_spec, manifest = exp.specification_paths(exp.REPLACEMENT_OUTPUT)
    replacement = exp.read(new_spec)
    assert replacement.pop('replacement_of')['ledger_sha256'] == 'd11bb5bc87b3a601ed3ef3f421307620624211b60d53596fa42316effcce3864'
    assert replacement.pop('document') == 'docs/ELIGIBILITY-COMPARISON-REPLACEMENT.md'
    original.pop('document')
    assert replacement == original
    exp.validate_spec(replacement)
    assert exp.schedule(replacement) == exp.schedule(original)
    old_inputs, new_inputs = exp.read(exp.INPUTS), exp.read(manifest)
    assert set(old_inputs['project_files']) <= set(new_inputs['project_files'])
    assert old_inputs['inventory_files'] == new_inputs['inventory_files']
    assert all(new_inputs['pinned_files'][k] == v for k, v in old_inputs['pinned_files'].items())
    assert all((exp.ROOT/n).is_file() for n in new_inputs['project_files'])
    with pytest.raises(ValueError, match='Single fixed'):
        exp.specification_paths(exp.ROOT/'runs/arbitrary-unapproved-attempt')


def test_scientific_functions_equal_failed_freeze():
    frozen = exp.ROOT/'runs/eligibility-comparison-1/source-snapshot/diagnostics/eligibility_compare.py'
    if not frozen.exists(): pytest.skip('Retained source freeze required')

    def functions(path):
        return {n.name: ast.dump(n, include_attributes=False)
                for n in ast.parse(path.read_text()).body
                if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef))}

    before, after = functions(frozen), functions(Path(exp.__file__))
    for name in ('schedule', 'validate_spec', 'Ledger', 'candidate', 'opponent', 'frozen',
                 'child_environment', 'evidence_for',
                 'dual_trajectories', 'batch_update', 'choose', 'collection', 'run_worker'):
        assert before[name] == after[name], name

    # The terminal-repair extension is opt-in. Specialize only its explicit
    # version branches to legacy and require the entire old caller AST, rather
    # than exempting policy replay, acceptance or output behavior from this test.
    class LegacyReplay(ast.NodeTransformer):
        def visit_If(self, node):
            test = ast.unparse(node.test)
            if test == 'terminal_contract == LEGACY':
                return [self.visit(n) for n in node.body]
            if test == 'terminal_contract != LEGACY':
                return [self.visit(n) for n in node.orelse]
            return self.generic_visit(node)

    def parsed(path):
        return next(n for n in ast.parse(path.read_text()).body
                    if isinstance(n, ast.FunctionDef) and n.name == 'replay_game')
    old, new = parsed(frozen), parsed(Path(exp.__file__))
    assert [n.arg for n in new.args.kwonlyargs] == ['terminal_contract']
    assert ast.literal_eval(new.args.kw_defaults[0]) == 'legacy-terminal-v1'
    new.args.kwonlyargs = []; new.args.kw_defaults = []
    assert isinstance(new.body[0], ast.ImportFrom) and new.body[0].module == 'battlemind.terminal_evidence'
    assert ast.unparse(new.body[1]) == 'check_contract(terminal_contract)'
    new.body = new.body[2:]
    new = LegacyReplay().visit(new)
    assert isinstance(new.body[-2], ast.Assign) and ast.unparse(new.body[-2].targets[0]) == 'result'
    assert ast.unparse(new.body[-1]) == 'return result'
    new.body[-2:] = [ast.Return(value=new.body[-2].value)]
    assert ast.dump(old, include_attributes=False) == ast.dump(new, include_attributes=False)

    # The smoke reuses collection through an explicit context; specializing its
    # default must preserve the entire historical collection body.
    def collect(path):
        return next(n for n in ast.parse(path.read_text()).body
                    if isinstance(n, ast.AsyncFunctionDef) and n.name == 'collect_cell')
    class LegacyCollect(ast.NodeTransformer):
        def visit_If(self,node):
            condition=ast.unparse(node.test)
            if condition=='context is None':return [self.visit(n) for n in node.body]
            if condition=='context is not None':return []
            if condition=="len(matches) != entry['games'] or len(set(matches)) != len(matches)":return []
            return self.generic_visit(node)
        def visit_Assign(self,node):
            target=ast.unparse(node.targets[0])
            if target=='ledger':node.value=ast.parse('Ledger(root)',mode='eval').body
            if target=='matches':return []
            return self.generic_visit(node)
        def visit_For(self,node):
            if ast.unparse(node.target)=='(request_number, match)':
                node.target=ast.Name(id='match',ctx=ast.Store())
                node.iter=ast.parse("range(entry['games'])",mode='eval').body
            return self.generic_visit(node)
        def visit_Name(self,node):
            if node.id=='request_number':node.id='match'
            return node
    old,new=collect(frozen),collect(Path(exp.__file__))
    assert [a.arg for a in new.args.kwonlyargs]==['context'] and ast.literal_eval(new.args.kw_defaults[0]) is None
    new.args.kwonlyargs=[];new.args.kw_defaults=[]
    new=LegacyCollect().visit(new)
    assert ast.dump(old,include_attributes=False)==ast.dump(new,include_attributes=False)
