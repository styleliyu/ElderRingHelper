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


def _set_host_network(compose, container):
    command = ['python', '-m', 'elden_rag.interfaces.cli', 'serve', '--host', '127.0.0.1', '--port', '18081']
    compose['services']['elden-rag'].update(network_mode='host', command=list(command))
    container['Config']['Cmd'] = list(command)
    container['HostConfig'] = {'NetworkMode': 'host'}
    container['NetworkSettings']['Ports'] = {'8000/tcp': None}


def test_host_network_accepts_explicit_loopback_and_no_published_port(deployment):
    _, _, _, compose, container, _, _ = deployment
    _set_host_network(compose, container)
    deploy_source.check_runtime(container, compose, 'sha256:new', 'a' * 40)


@pytest.mark.parametrize('change', [
    'wildcard', 'wrong_port', 'duplicate_host', 'extra_port', 'workers', 'network', 'other_command', 'entrypoint',
])
def test_host_network_requires_verifiable_single_loopback_process(deployment, change):
    _, _, _, compose, container, _, _ = deployment
    _set_host_network(compose, container)
    command = container['Config']['Cmd']
    if change == 'wildcard':
        command[-3] = '0.0.0.0'
    elif change == 'wrong_port':
        command[-1] = '8000'
    elif change == 'duplicate_host':
        command.append('--host=127.0.0.1')
    elif change == 'extra_port':
        container['NetworkSettings']['Ports']['9000/tcp'] = [{'HostIp': '127.0.0.1', 'HostPort': '18082'}]
    elif change == 'workers':
        command.append('--workers=2')
    elif change == 'network':
        container['HostConfig']['NetworkMode'] = 'bridge'
    elif change == 'other_command':
        command[2] = 'other.main'
    else:
        container['Config']['Entrypoint'] = ['/start.sh']
    compose['services']['elden-rag']['command'] = list(command)
    with pytest.raises(ValueError):
        deploy_source.check_runtime(container, compose, 'sha256:new', 'a' * 40)


@pytest.mark.parametrize('change', ['publishes_extra_port', 'host_mode', 'workers'])
def test_bridge_rejects_an_extra_port_host_mode_or_worker_override(deployment, change):
    _, _, _, compose, container, _, _ = deployment
    if change == 'publishes_extra_port':
        container['NetworkSettings']['Ports']['9000/tcp'] = [{'HostIp': '0.0.0.0', 'HostPort': '9000'}]
    elif change == 'host_mode':
        container['HostConfig'] = {'NetworkMode': 'host'}
    else:
        container['Config']['Cmd'].append('--workers=2')
    with pytest.raises(ValueError):
        deploy_source.check_runtime(container, compose, 'sha256:new', 'a' * 40)


@pytest.mark.parametrize('attribute', [
    'icon_search', 'similar_icons', 'visual_search', 'dataset_comparison', 'release', 'baseline', 'ui_enabled',
])
def test_runtime_contract_observes_feature_and_publication_changes(monkeypatch, attribute):
    dataset = {'id': 'eldenring', 'available': True, 'capabilities': {},
               'release': {'dataset': 'eldenring', 'release': 'original'}, 'baseline': None}
    diagnostics = {'detail': {'build_id': 'detail', 'status': 'ready'}, 'capabilities': {},
                   'answering': {'ui_enabled': False, 'session_status': 'unconfigured'}}
    responses = {
        '/v1/datasets': {'datasets': [dataset]},
        '/v1/health': {'profile': 'local-full', 'status': 'ready', 'build_id': 'rag', 'retrieval_profile': 'hybrid'},
        '/v1/diagnostics': diagnostics,
    }
    monkeypatch.setattr(deploy_source, 'request', lambda path: copy.deepcopy(responses[path]))
    before = deploy_source.runtime_contract()
    diagnostics['answering']['session_status'] = 'temporary'
    assert before == deploy_source.runtime_contract()
    if attribute == 'ui_enabled':
        diagnostics['answering']['ui_enabled'] = True
    elif attribute in {'release', 'baseline'}:
        dataset[attribute] = {'dataset': 'eldenring', 'release': 'updated'}
    else:
        dataset['capabilities'][attribute] = True
    assert before != deploy_source.runtime_contract()


def test_failed_env_rewrite_still_restores_the_previous_service(deployment, monkeypatch):
    workdir, root, _, _, _, _, calls = deployment
    def fail(*args):
        raise OSError('unwritable deployment environment')
    monkeypatch.setattr(deploy_source, 'select_compose', fail)
    monkeypatch.setattr(Path, 'write_bytes', fail)
    with pytest.raises(OSError, match='unwritable'):
        deploy_source.activate(root, workdir, 'sha256:new', 'a' * 40)
    assert ('restore',) in calls


@pytest.mark.parametrize('change', ['duplicate_selector', 'network_disagreement'])
def test_invalid_selection_stops_before_replacing_the_service(deployment, change):
    workdir, root, _, _, container, _, calls = deployment
    if change == 'duplicate_selector':
        (workdir / '.env').write_text('COMPOSE_FILE=first\nCOMPOSE_FILE=other\n')
    else:
        container['HostConfig'] = {'NetworkMode': 'host'}
    with pytest.raises(ValueError):
        deploy_source.activate(root, workdir, 'sha256:new', 'a' * 40)
    assert not any('up' in args for args in calls)
    assert ('restore',) not in calls


def test_extra_environment_override_and_its_value_are_never_accepted_or_logged(deployment):
    _, _, _, compose, container, _, _ = deployment
    container['Config']['Env'].append('ELDEN_RAG_VISUAL_ROOT=/private/extra')
    with pytest.raises(ValueError, match='environment changed') as exc:
        deploy_source.check_runtime(container, compose, 'sha256:new', 'a' * 40)
    assert 'extra' not in str(exc.value)


def test_ci_status_contains_no_private_manifest_locations_or_dataset_payload(deployment, monkeypatch, capsys):
    workdir, root, _, _, _, _, _ = deployment
    monkeypatch.setattr(sys, 'argv', [
        'deploy_source.py', '--source-bundle', 'bundle.tar.gz', '--workdir', str(workdir),
        '--root', str(root), '--revision', 'a' * 40,
    ])
    monkeypatch.setattr(deploy_source.os, 'umask', lambda mask: None)
    monkeypatch.setattr(deploy_source, 'source_bundle_layer', lambda *args: 'sha256:new')
    deploy_source.run()
    output = json.loads(capsys.readouterr().out)
    assert set(output) == {'status', 'revision', 'startup'}
    assert output['status'] == 'published'
    assert str(root) not in json.dumps(output)


def test_ci_failure_hides_private_arguments_and_files(monkeypatch):
    def fail():
        raise OSError('/private/release/config printed secret')
    monkeypatch.setattr(deploy_source, 'main', fail)
    with pytest.raises(SystemExit, match='OSError') as exc:
        deploy_source.run()
    assert 'private/release' not in str(exc.value)
    assert 'secret' not in str(exc.value)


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
