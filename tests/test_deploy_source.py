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
    monkeypatch.setattr(deploy_source, 'request', lambda *a: {'ordered_result_ids': ['sample']})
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
    assert [item['kind'] for item in report['first_requests']] == ['catalog', 'name', 'description'] * 2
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


def _guide_api(name='tidal-guide', kind='mechanic'):
    entity = 'er:' + kind + ':' + name + '-bell'
    row = dict(id=entity, name='潮钟', name_en='Tide bell', type='other_npc' if kind == 'npc' else kind)
    binding = dict(rag='p1-' + '1' * 16, detail='p5-' + '2' * 16)
    return binding, {
        'catalog': dict(build_id=binding['detail'], total=12, items=[row], mod_diff_applicable=False),
        'search': dict(build_id=binding['rag'], status='ok', ordered_result_ids=['other', entity],
                       groups=[dict(results=[dict(entity_id=entity, entity_type=kind)])]),
        'detail': dict(build_id=binding['detail'], entry=dict(entity_id=entity, name_zh=row['name'],
                       name_en=row['name_en'], entity_type=kind, subcategory='mod_guide', description='Private text'),
                       sections=[
                           dict(kind='overview', source_refs=[dict(url='https://example.org/source', revision='v1')]),
                           dict(kind='evidence', data=dict(items=[dict(language='en', text='English evidence',
                                                                       owner_entity_id=entity)])),
                       ]),
    }


@pytest.mark.parametrize('field,value', [
    ('version', 'changed'), ('scope', 'overlay'), ('baseline', {}), ('languages', ['zh-CN']),
    ('release', {'game': 'eldenring', 'dataset': 'foreign-guide', 'release': 'edition-1'}),
    ('api_prefix', '/datasets/other'), ('capabilities', {'hybrid': True, 'detail': True, 'catalog': False}),
    ('capabilities', {'hybrid': True, 'detail': True, 'catalog': True, 'dataset_comparison': True}),
    ('capabilities', {'hybrid': True, 'detail': True, 'catalog': True, 'icon_search': True}),
])
def test_source_contract_recognizes_only_independent_bilingual_guides(monkeypatch, field, value):
    guide = dict(id='tidal-guide', api_prefix='/datasets/tidal-guide', version='edition-1',
                 release=dict(game='eldenring', dataset='tidal-guide', release='edition-1'),
                 scope='excerpt', baseline=None, languages=['zh-CN', 'en'], available=True,
                 capabilities=dict(hybrid=True, detail=True, catalog=True))
    binding, _ = _guide_api()

    def request(path):
        if path == '/v1/datasets':
            return dict(datasets=[{'id': 'eldenring', 'available': True}, guide])
        if path.endswith('/health'):
            return dict(status='ready', profile='local-full', build_id=binding['rag'], retrieval_profile='hybrid')
        return dict(detail=dict(build_id=binding['detail'], status='ready'), capabilities={})

    monkeypatch.setattr(deploy_source, 'request', request)
    assert deploy_source.runtime_contract()['tidal-guide']['publication']['scope'] == 'excerpt'
    guide[field] = value
    with pytest.raises(ValueError, match='guide'):
        deploy_source.runtime_contract()


@pytest.fixture
def guide_deployment(deployment, monkeypatch):
    _, _, _, _, _, contract, _ = deployment
    contract['the-hollow-throne'] = {'rag': 'overlay', 'detail': 'overlay-detail'}
    responses, log = {}, []
    for name, kind in (('tidal', 'mechanic'), ('forest', 'item'), ('hill', 'npc'), ('mist', 'weapon')):
        dataset = name + '-guide'
        contract[dataset], responses[dataset] = _guide_api(dataset, kind)
    old = copy.deepcopy(responses)
    seen = set()

    def request(path, body=None):
        log.append((path, body))
        prefix, endpoint = path.split('/v1/')
        dataset = prefix.rsplit('/', 1)[-1]
        if dataset not in responses:
            return dict(ordered_result_ids=['sample'])
        if dataset not in seen:
            assert endpoint == 'catalog' and body == {'limit': 1}
            seen.add(dataset)
            return old[dataset]['catalog']
        if endpoint.startswith('entries/'):
            assert endpoint == 'entries/' + old[dataset]['catalog']['items'][0]['id'] + '/detail' and body is None
            endpoint = 'detail'
        if endpoint == 'catalog' and 'query' in body:
            assert body == {'query': '潮钟', 'limit': 5}
            endpoint = 'filtered'
        return responses[dataset][endpoint]

    monkeypatch.setattr(deploy_source, 'request', request)
    return responses, log


def test_source_restart_uses_each_guide_catalog_and_retains_the_three_original_probes(deployment, guide_deployment):
    workdir, root, _, _, _, _, calls = deployment
    guides, log = guide_deployment
    report = deploy_source.activate(root, workdir, 'sha256:new', 'a' * 40)
    assert len(report['first_requests']) == 7 * 3
    for name in guides:
        prefix = '/datasets/' + name + '/v1/'
        assert [body for path, body in log if path.startswith(prefix)] == [
            {'limit': 1}, {'limit': 1}, {'query': '潮钟', 'limit_per_group': 5}, None,
        ]
    assert [body['query'] for path, body in log if path.endswith('/search') and '-guide/' not in path] == [
        '石剑钥匙', '给半神的衣装重新裁剪用的金色针',
    ] * 3
    assert ('accept',) in calls and ('restore',) not in calls
    saved = json.dumps(report, ensure_ascii=False)
    assert all(value not in saved for value in ('潮钟', 'Private text', 'er:mechanic:', 'English evidence', 'example.org'))


def test_guide_sort_change_rechecks_the_original_catalog_entry(deployment, guide_deployment):
    workdir, root, _, _, _, _, calls = deployment
    api = guide_deployment[0]['tidal-guide']
    previous = api['catalog']['items'][0]
    new = dict(previous, id='er:mechanic:tidal-guide-tower', name='潮钟塔', name_en='Tide bell tower')
    api['catalog']['items'] = [new]
    api['filtered'] = dict(api['catalog'], total=2, items=[new, previous])
    report = deploy_source.activate(root, workdir, 'sha256:new', 'a' * 40)
    assert [row['kind'] for row in report['first_requests'] if row['dataset'] == 'tidal-guide'] == [
        'catalog', 'catalog-name', 'name', 'detail',
    ]
    assert ('accept',) in calls and ('restore',) not in calls


@pytest.mark.parametrize('change', ['missing', 'duplicate', 'renamed', 'wrong-build'])
def test_guide_sort_change_requires_the_same_verified_row(deployment, guide_deployment, change):
    workdir, root, _, _, _, _, calls = deployment
    api = guide_deployment[0]['tidal-guide']
    previous = api['catalog']['items'][0]
    new = dict(previous, id='er:mechanic:tidal-guide-tower', name='潮钟塔', name_en='Tide bell tower')
    api['catalog']['items'] = [new]
    api['filtered'] = dict(api['catalog'], total=2, items=[new, previous])
    if change == 'missing':
        api['filtered']['items'] = [new]
    elif change == 'duplicate':
        api['filtered']['items'] = [previous, previous]
    elif change == 'renamed':
        previous['name_en'] = 'Renamed'
    else:
        api['filtered']['build_id'] = 'wrong'
    with pytest.raises(ValueError, match='guide'):
        deploy_source.activate(root, workdir, 'sha256:new', 'a' * 40)
    assert ('restore',) in calls and ('accept',) not in calls


def test_first_requests_requires_matching_guide_samples():
    with pytest.raises(ValueError, match='guide samples'):
        deploy_source.first_requests({'tidal-guide': {}})
    with pytest.raises(ValueError, match='guide samples'):
        deploy_source.first_requests({'eldenring': {}}, {'tidal-guide': ()})


@pytest.mark.parametrize('location,key,value', [
    ('catalog', 'total', 11), ('catalog', 'total', True), ('catalog', 'items', []),
    ('catalog', 'build_id', 'wrong'), ('catalog', 'mod_diff_applicable', True),
    ('item', 'type', 'item'), ('item', 'id', 'er:mechanic:other-guide-bell'),
    ('item', 'id', 'er:mechanic:tidal-guide-bell/../other'), ('item', 'image', {'url': 'other'}),
    ('search', 'ordered_result_ids', ['a', 'b', 'c', 'er:mechanic:tidal-guide-bell']),
    ('search', 'dataset_id', 'other-guide'), ('search', 'build_id', 'wrong'),
    ('search', 'degraded_reason', 'missing'), ('search', 'groups', []),
    ('search', 'groups', [{'results': [{'entity_id': 'er:mechanic:tidal-guide-bell', 'entity_type': 'item'}]}]),
    ('detail', 'dataset_id', 'other-guide'), ('detail', 'build_id', 'wrong'),
    ('detail', 'image', {}), ('detail', 'sections', [{'kind': 'dataset_diff'}]),
    ('source', 'url', 'http://example.org'), ('source', 'revision', ''),
    ('evidence', 'owner_entity_id', 'er:mechanic:other-guide-bell'), ('evidence', 'language', 'zh-CN'),
    ('evidence', 'text', ''), ('entry', 'name_zh', 'wrong'), ('entry', 'name_en', ''), ('entry', 'description', ' '),
    ('entry', 'entity_id', 'er:mechanic:other-guide-bell'), ('entry', 'entity_type', 'npc'),
    ('entry', 'subcategory', 'other'),
])
def test_mismatched_guide_probe_restores_previous_selection(deployment, guide_deployment, location, key, value):
    workdir, root, previous, _, _, _, calls = deployment
    api = guide_deployment[0]['tidal-guide']
    overview, evidence = api['detail']['sections']
    targets = {**api, 'entry': api['detail']['entry'], 'item': api['catalog']['items'][0],
               'source': overview['source_refs'][0], 'evidence': evidence['data']['items'][0]}
    targets[location][key] = value
    with pytest.raises(ValueError, match='guide'):
        deploy_source.activate(root, workdir, 'sha256:new', 'a' * 40)
    assert ('restore',) in calls and ('accept',) not in calls
    assert str(previous / 'compose.json') in (workdir / '.env').read_text()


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


def test_illustrated_guide_checks_each_surface_and_rejects_borrowed_icons():
    dataset = "tidal-guide"
    binding, api = _guide_api()
    image = {
        name: {"url": f"/datasets/{dataset}/media/entry-images/ei-0123456789abcdef/{role}/00001.webp",
               "width": 128, "height": 128}
        for name, role in (("thumbnail", "thumb"), ("detail", "detail"))
    }
    api["catalog"]["items"][0]["image"] = image
    hit = api["search"]["groups"][0]["results"][0]
    hit["image"] = api["detail"]["image"] = image
    sample = deploy_source._guide_sample(dataset, binding, api["catalog"])

    def probe(name, path, body):
        return api["search" if name == "name" else name]

    deploy_source._guide_requests(dataset, binding, sample, probe)
    hit["image"] = None
    with pytest.raises(ValueError, match="search"):
        deploy_source._guide_requests(dataset, binding, sample, probe)
    image["detail"]["url"] = image["detail"]["url"].replace("tidal-guide", "other-guide")
    with pytest.raises(ValueError, match="image"):
        deploy_source._guide_sample(dataset, binding, api["catalog"])
