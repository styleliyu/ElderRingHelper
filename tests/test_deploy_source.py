import copy
import json
from pathlib import Path
import sys

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'scripts'))
import deploy_source


@pytest.fixture
def deployment(tmp_path, monkeypatch):
    workdir = tmp_path / 'deployment'
    workdir.mkdir()
    env_file = workdir / '.env'
    env_file.write_bytes(b'COMPOSE_FILE=/previous/compose.json\nPRIVATE_SETTING=kept\n')
    root = tmp_path / 'releases'
    root.mkdir()
    previous = root / 'previous'
    previous.mkdir()
    service = {
        'image': 'sha256:old', 'command': ['python', '-m', 'app'], 'environment': {'PATH_RULE': 'literal$$value'},
        'volumes': [{'type': 'bind', 'source': '/private/' + name, 'target': target, 'read_only': readonly}
                    for name, target, readonly in (
                        ('config', '/app/config/rag', True), ('original', '/app/artifacts/rag', True),
                        ('detail', '/app/artifacts/detail-v2', True), ('images', '/app/entry-images', True),
                        ('mod-and-model', '/app/convergence', True), ('feedback', '/app/artifacts/feedback', False),
                        ('mod-feedback', '/app/convergence-feedback', False))],
    }
    compose = {'name': 'existing-project', 'services': {'elden-rag': service}}
    (previous / 'compose.json').write_text(json.dumps(compose), encoding='utf-8')
    contract = {'eldenring': {'rag': 'original', 'detail': 'detail'}, 'convergence': {'rag': 'mod', 'detail': 'mod-detail'}}
    calls = []
    monkeypatch.chdir(workdir)
    monkeypatch.setattr(deploy_source.state, 'capture', lambda *a: previous)
    monkeypatch.setattr(deploy_source.state, 'validate_snapshot', lambda *a: {})
    monkeypatch.setattr(deploy_source, 'runtime_contract', lambda: copy.deepcopy(contract))
    monkeypatch.setattr(deploy_source.state, 'command', lambda *a: calls.append(a))
    monkeypatch.setattr(deploy_source, 'wait_for_ui', lambda *a: {'compose_up_to_ui_ms': 1000})
    monkeypatch.setattr(deploy_source, 'first_requests', lambda *a: [])
    monkeypatch.setattr(deploy_source.state, 'accept', lambda *a: calls.append(('accept',)))
    monkeypatch.setattr(deploy_source.state, 'restore', lambda *a: calls.append(('restore',)))
    container = {
        'Image': 'sha256:new', 'State': {'Health': {'Status': 'healthy'}},
        'Config': {'Labels': {'org.opencontainers.image.revision': 'a' * 40},
                   'Cmd': service['command'], 'Env': ['PATH_RULE=literal$value']},
        'NetworkSettings': {'Ports': {'8000/tcp': [{'HostIp': '127.0.0.1', 'HostPort': '18081'}]}},
        'Mounts': [{'Type': 'bind', 'Source': v['source'], 'Destination': v['target'], 'RW': not v['read_only']}
                   for v in service['volumes']],
    }
    monkeypatch.setattr(deploy_source, 'current_container', lambda *a: container)
    return workdir, root, previous, compose, container, contract, calls


def test_source_release_keeps_both_datasets_model_images_inboxes_and_private_settings(deployment):
    workdir, root, previous, compose, container, contract, calls = deployment
    report = deploy_source.activate(root, workdir, 'sha256:new', 'a' * 40)
    selected = json.loads(Path(report['compose']).read_text(encoding='utf-8'))
    original_service = compose['services']['elden-rag']
    new_service = selected['services']['elden-rag']
    assert new_service['volumes'] == original_service['volumes']
    assert new_service['command'] == original_service['command']
    assert new_service['environment'] == original_service['environment']
    assert report['datasets'] == contract
    assert new_service['image'] == 'sha256:new'
    assert (workdir / '.env').read_text(encoding='utf-8') == 'COMPOSE_FILE=' + report['compose'] + '\nPRIVATE_SETTING=kept\n'
    assert ('accept',) in calls and ('restore',) not in calls
    assert all('--remove-orphans' not in call or call[3] == 'existing-project' for call in calls)


@pytest.mark.parametrize('failure', ['changed_dataset', 'lost_feedback_mount', 'failed_compose_up'])
def test_failed_source_release_restores_runtime_and_selects_restored_compose(deployment, monkeypatch, failure):
    workdir, root, previous, compose, container, contract, calls = deployment
    if failure == 'changed_dataset':
        values = iter([contract, {'eldenring': contract['eldenring']}])
        monkeypatch.setattr(deploy_source, 'runtime_contract', lambda: next(values))
    elif failure == 'lost_feedback_mount':
        container['Mounts'] = [v for v in container['Mounts'] if v['Destination'] != '/app/convergence-feedback']
    else:
        def command(*args):
            calls.append(args)
            if 'up' in args:
                raise RuntimeError('interrupted replacement')
        monkeypatch.setattr(deploy_source.state, 'command', command)
    with pytest.raises((ValueError, RuntimeError)):
        deploy_source.activate(root, workdir, 'sha256:new', 'a' * 40)
    assert ('restore',) in calls and ('accept',) not in calls
    assert (workdir / '.env').read_text(encoding='utf-8') == 'COMPOSE_FILE=' + str(previous / 'compose.json') + '\nPRIVATE_SETTING=kept\n'


def test_runtime_contract_rejects_a_degraded_dataset(monkeypatch):
    def request(path):
        if path == '/v1/datasets':
            return {'datasets': [{'id': 'eldenring', 'available': True}, {'id': 'convergence', 'available': True}]}
        if path.endswith('/health'):
            return {'status': 'ready', 'profile': 'local-full', 'degraded_reason': 'model unavailable'}
        return {'detail': {'build_id': 'test'}}
    monkeypatch.setattr(deploy_source, 'request', request)
    with pytest.raises(ValueError, match='without degradation'):
        deploy_source.runtime_contract()


def test_source_layer_rejects_runtime_changes_before_build_or_activation(tmp_path, monkeypatch):
    monkeypatch.setattr(deploy_source, 'runtime_signature', lambda image: {'numpy': 'old' if image == 'runtime' else 'new'})
    def unexpected(*args):
        raise AssertionError('A dependency change must not build, replace, or activate a source layer')
    monkeypatch.setattr(deploy_source.state, 'command', unexpected)
    with pytest.raises(ValueError, match='separate runtime upgrade'):
        deploy_source.source_layer(tmp_path, 'artifact', 'runtime', 'a' * 40)
    assert list(tmp_path.iterdir()) == []


def test_source_layer_uses_artifact_code_and_existing_runtime_without_touching_private_mounts(tmp_path, monkeypatch):
    monkeypatch.setattr(deploy_source, 'runtime_signature', lambda image: {'python': 'same', 'packages': {'numpy': 'same'}})
    calls = []
    def command(*args):
        calls.append(args)
        if args[1] == 'create': return 'source-container'
        if args[1] == 'cp':
            target = Path(args[-1]) / ('elden_rag/interfaces/cli.py' if args[2].endswith('/src') else 'index.html')
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_text('new artifact content', encoding='utf-8')
        if args[1:3] == ('image', 'inspect'): return '[{"Id":"sha256:layer"}]'
        return ''
    monkeypatch.setattr(deploy_source.state, 'command', command)
    def build(args, **kwargs):
        calls.append(tuple(args))
        dockerfile = (Path(args[-1]) / 'Dockerfile').read_text(encoding='utf-8')
        assert dockerfile.startswith('FROM elden-rag:runtime-accepted\n')
        assert 'RUN rm -rf /app/src /app/web/dist' in dockerfile
        assert 'COPY --chown=app:app src/' in dockerfile and 'COPY --chown=app:app dist/' in dockerfile
        assert '/app/data' not in dockerfile and '/app/artifacts' not in dockerfile
        assert args[2:4] == ['--network', 'none']
        return 0
    monkeypatch.setattr(deploy_source.subprocess, 'call', build)
    assert deploy_source.source_layer(tmp_path, 'artifact', 'sha256:accepted', 'a' * 40) == 'sha256:layer'
    assert ('docker', 'rm', 'source-container') in calls


def test_source_bundle_transfers_only_application_and_preserves_runtime_check(tmp_path, monkeypatch):
    revision = 'a' * 40
    bundle = tmp_path / 'source.tar.gz'
    releases = tmp_path / 'releases'
    signature = {'python': '3.11', 'packages': {'numpy': '1.0'}}

    def copy_sources(image, context):
        assert image == 'runner-artifact'
        for name, contents in (
            ('src/elden_rag/interfaces/cli.py', 'app source'),
            ('dist/index.html', 'frontend'),
            ('private.txt', 'must not be packaged'),
        ):
            target = context / name
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_text(contents, encoding='utf-8')

    def build(context, runtime, target_revision):
        assert runtime == 'accepted-runtime'
        assert target_revision == revision
        assert {entry.name for entry in context.iterdir()} == {'src', 'dist'}
        assert (context / 'src/elden_rag/interfaces/cli.py').read_text(encoding='utf-8') == 'app source'
        assert (context / 'dist/index.html').read_text(encoding='utf-8') == 'frontend'
        return 'sha256:layer'

    monkeypatch.setattr(deploy_source, 'copy_artifact_sources', copy_sources)
    monkeypatch.setattr(deploy_source, 'runtime_signature', lambda image: signature)
    monkeypatch.setattr(deploy_source, 'build_source_layer', build)

    deploy_source.pack_source_bundle('runner-artifact', revision, bundle)
    with pytest.raises(ValueError, match='revision differs'):
        deploy_source.source_bundle_layer(releases, bundle, 'accepted-runtime', 'b' * 40)
    assert deploy_source.source_bundle_layer(releases, bundle, 'accepted-runtime', revision) == 'sha256:layer'

    monkeypatch.setattr(deploy_source, 'runtime_signature', lambda image: {'python': '3.12', 'packages': {}})
    with pytest.raises(ValueError, match='separate runtime upgrade'):
        deploy_source.source_bundle_layer(releases, bundle, 'accepted-runtime', revision)


def test_startup_wait_checks_http_without_launching_docker_for_each_request(monkeypatch):
    elapsed = [0.0]
    monkeypatch.setattr(deploy_source.time, 'monotonic', lambda: elapsed[0])
    monkeypatch.setattr(deploy_source.time, 'sleep', lambda seconds: elapsed.__setitem__(0, elapsed[0] + seconds))
    containers = []
    def current(prefix):
        containers.append(prefix)
        return {'Id': 'starting', 'State': {'Status': 'running', 'StartedAt': '2026-10-28T00:00:00.123456789Z'}}
    monkeypatch.setattr(deploy_source, 'current_container', current)
    def unexpected(*args):
        raise AssertionError('Docker inspection is unnecessary during these first HTTP attempts')
    monkeypatch.setattr(deploy_source.state, 'command', unexpected)
    class Ready:
        status = 200
        def __enter__(self): return self
        def __exit__(self, *args): pass
    def open_url(*args, **kwargs):
        if elapsed[0] < 4:
            raise deploy_source.urllib.error.URLError('connection refused during startup')
        return Ready()
    monkeypatch.setattr(deploy_source.urllib.request, 'urlopen', open_url)
    measured = deploy_source.wait_for_ui(['docker', 'compose'], 0)
    assert measured['compose_up_to_ui_ms'] == 4000
    assert len(containers) == 1


def test_startup_wait_retains_180_second_limit_when_http_never_becomes_ready(monkeypatch):
    elapsed = [0.0]
    monkeypatch.setattr(deploy_source.time, 'monotonic', lambda: elapsed[0])
    monkeypatch.setattr(deploy_source.time, 'sleep', lambda seconds: elapsed.__setitem__(0, elapsed[0] + seconds))
    container = {'Id': 'starting', 'State': {'Status': 'running'}}
    monkeypatch.setattr(deploy_source, 'current_container', lambda *args: container)
    monkeypatch.setattr(deploy_source.state, 'command', lambda *args: json.dumps([container]))
    def unavailable(*args, **kwargs):
        raise deploy_source.urllib.error.URLError('connection refused')
    monkeypatch.setattr(deploy_source.urllib.request, 'urlopen', unavailable)
    with pytest.raises(RuntimeError, match='within 180 seconds'):
        deploy_source.wait_for_ui(['docker', 'compose'], 0)
    assert elapsed[0] == 180
