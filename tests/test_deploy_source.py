import copy
import json
from pathlib import Path
import sys

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'scripts'))
import deploy_source


@pytest.fixture
def source_host(tmp_path, monkeypatch):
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


@pytest.fixture
def deployment(source_host, monkeypatch):
    contract = source_host[5]
    monkeypatch.setattr(deploy_source, 'runtime_contract', lambda: copy.deepcopy(contract))
    return source_host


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
    ref = dict(url='https://example.org/source', revision='v1')
    english = dict(language='en', text='English evidence', owner_entity_id=entity, source_refs=[ref.copy()],
                   evidence_type='overview', evidence_id='section-overview-en')
    return binding, {
        'catalog': dict(build_id=binding['detail'], total=12, items=[row], mod_diff_applicable=False),
        'search': dict(build_id=binding['rag'], status='ok', ordered_result_ids=['other', entity],
                       groups=[dict(results=[dict(entity_id=entity, entity_type=kind, display_name=row['name'],
                                                 name_en=row['name_en'])])]),
        'detail': dict(build_id=binding['detail'], entry=dict(entity_id=entity, name_zh=row['name'],
                       name_en=row['name_en'], entity_type=kind, subcategory='mod_guide', description='Private text'),
                       sections=[
                           dict(kind='overview', source_refs=[ref.copy()], data=dict(description='Private text')),
                           dict(kind='evidence', source_refs=[ref.copy()], data=dict(items=[english])),
                       ]),
    }


def _guide_registration(dataset):
    return dict(id=dataset, api_prefix='/datasets/' + dataset, version='edition-1',
                release=dict(game='eldenring', dataset=dataset, release='edition-1'),
                scope='excerpt', baseline=None, languages=['zh-CN', 'en'], available=True,
                capabilities=dict(hybrid=True, detail=True, catalog=True))


@pytest.mark.parametrize('field,value', [
    ('version', 'changed'), ('scope', 'overlay'), ('baseline', {}), ('languages', ['zh-CN']),
    ('release', {'game': 'eldenring', 'dataset': 'foreign-guide', 'release': 'edition-1'}),
    ('api_prefix', '/datasets/other'), ('capabilities', {'hybrid': True, 'detail': True, 'catalog': False}),
    ('capabilities', {'hybrid': True, 'detail': True, 'catalog': True, 'dataset_comparison': True}),
    ('capabilities', {'hybrid': True, 'detail': True, 'catalog': True, 'icon_search': True}),
])
def test_source_contract_recognizes_only_independent_bilingual_guides(monkeypatch, field, value):
    guide = _guide_registration('tidal-guide')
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
    _, _, _, _, _, contract, calls = deployment
    contract['the-hollow-throne'] = {'rag': 'overlay', 'detail': 'overlay-detail'}
    responses, log = {}, []
    for name, kind in (('tidal', 'mechanic'), ('forest', 'item'), ('hill', 'npc'), ('mist', 'weapon')):
        dataset = name + '-guide'
        contract[dataset], responses[dataset] = _guide_api(dataset, kind)
    old = copy.deepcopy(responses)

    def request(path, body=None):
        log.append((path, body))
        prefix, endpoint = path.split('/v1/')
        dataset = prefix.rsplit('/', 1)[-1]
        if dataset not in responses:
            return dict(ordered_result_ids=['sample'])
        if endpoint.startswith('entries/'):
            assert endpoint == 'entries/' + old[dataset]['catalog']['items'][0]['id'] + '/detail' and body is None
            endpoint = 'detail'
        if not any('up' in call for call in calls):
            assert endpoint == 'detail' or (endpoint == 'catalog' and body == {'limit': 1})
            return old[dataset][endpoint]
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
            {'limit': 1}, None, {'limit': 1}, {'query': '潮钟', 'limit_per_group': 5}, None,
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


def test_public_mcp_transition_retains_the_mount_and_locks_the_permission(monkeypatch):
    caps = dict(detail=True, mcp_enabled=True, mcp_http=True, mcp_stdio=True)
    diagnostics = dict(detail=dict(build_id='detail', status='ready'), capabilities=caps)
    responses = {
        '/v1/datasets': {'datasets': [dict(id='eldenring', available=True)]},
        '/v1/health': dict(profile='local-full', status='ready', build_id='rag', retrieval_profile='hybrid'),
        '/v1/diagnostics': diagnostics,
    }
    monkeypatch.setattr(deploy_source, 'request', lambda path: copy.deepcopy(responses[path]))
    old = deploy_source.runtime_contract()
    caps['mcp_http'] = False
    unmounted = deploy_source.runtime_contract()
    diagnostics['mcp_http_policy'] = 'public_split_mounted_v1'
    current = deploy_source.runtime_contract()
    deploy_source._check_transition(old, current)
    assert current == deploy_source.runtime_contract()
    deploy_source._check_transition(current, copy.deepcopy(current))
    caps['mcp_stdio'] = False
    changed = deploy_source.runtime_contract()
    for before, after in [(old, unmounted), (unmounted, current), (current, old),
                          (current, unmounted), (old, changed), (current, changed)]:
        with pytest.raises(ValueError):
            deploy_source._check_transition(before, after)
    for key in ('detail', 'mcp_enabled', 'mcp_http'):
        caps[key] = not caps[key]
        with pytest.raises(ValueError, match='MCP'):
            deploy_source.runtime_contract()
        caps[key] = not caps[key]
    diagnostics['mcp_http_policy'] = 'unknown'
    with pytest.raises(ValueError, match='MCP'):
        deploy_source.runtime_contract()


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


@pytest.mark.parametrize('code', ['startup_exit', 'homepage_timeout', 'healthcheck_failed', 'healthcheck_timeout', None])
def test_ci_reports_only_controlled_activation_codes(monkeypatch, code):
    def fail():
        if code is None:
            raise RuntimeError('homepage_timeout /private/release/config secret')
        raise deploy_source._ActivationFailure(code)
    monkeypatch.setattr(deploy_source, 'main', fail)
    with pytest.raises(SystemExit) as exc:
        deploy_source.run()
    expected = code or 'RuntimeError'
    assert str(exc.value) == f'Source deployment failed ({expected}). Verify the private deployment state.'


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
    with pytest.raises(RuntimeError, match='within 180 seconds') as exc:
        deploy_source.wait_for_ui(['docker', 'compose'], 0)
    assert exc.value.code == 'homepage_timeout'
    assert elapsed[0] == 180


def test_startup_wait_stops_on_early_exit(monkeypatch):
    monkeypatch.setattr(deploy_source, 'current_container', lambda *a: {'State': {'Status': 'exited'}})
    with pytest.raises(RuntimeError) as exc:
        deploy_source.wait_for_ui([], 0)
    assert exc.value.code == 'startup_exit'


@pytest.mark.parametrize('next_probe, expected, seconds', [
    ('healthy', None, 1),
    ('stale_success', 'healthcheck_failed', 1),
    ('failed', 'healthcheck_failed', 1),
    ('no_update', 'healthcheck_timeout', 100),
    ('missing', 'healthcheck_failed', 0),
    ('malformed', 'healthcheck_failed', 0),
    ('fresh', 'healthcheck_failed', 0),
    ('restarting', 'startup_exit', 0),
])
def test_release_waits_only_for_failed_probes_older_than_ui_readiness(
        deployment, monkeypatch, next_probe, expected, seconds):
    workdir, root, _, _, container, _, calls = deployment
    elapsed = [0]
    monkeypatch.setattr(deploy_source.time, 'time', lambda: 2.0)
    monkeypatch.setattr(deploy_source.time, 'monotonic', lambda: elapsed[0])
    previous = '1970-01-01T08:00:01.999999999+08:00'
    fresh = '1970-01-01T00:00:02Z'
    health = {'Status': 'unhealthy', 'Log': [{'End': previous}]}
    container['State'] = {'Status': 'running', 'Health': health}
    if next_probe == 'missing':
        del health['Log']
    elif next_probe == 'malformed':
        health['Log'][0]['End'] = 'invalid'
    elif next_probe == 'fresh':
        health['Log'].append({'End': fresh})
    elif next_probe == 'restarting':
        container['State']['Status'] = 'restarting'

    def wait(delay):
        elapsed[0] += delay
        if next_probe in {'healthy', 'failed'}:
            health['Log'].append({'End': fresh})
        if next_probe in {'healthy', 'stale_success'}:
            health['Status'] = 'healthy'

    monkeypatch.setattr(deploy_source.time, 'sleep', wait)
    if expected:
        with pytest.raises(RuntimeError) as exc:
            deploy_source.activate(root, workdir, 'sha256:new', 'a' * 40)
        assert exc.value.code == expected
        assert ('restore',) in calls and ('accept',) not in calls
    else:
        deploy_source.activate(root, workdir, 'sha256:new', 'a' * 40)
        assert ('accept',) in calls and ('restore',) not in calls
    assert elapsed[0] == seconds


def _guide_icon(dataset):
    return {
        name: {"url": f"/datasets/{dataset}/media/entry-images/ei-0123456789abcdef/{role}/00001.webp",
               "width": 128, "height": 128}
        for name, role in (("thumbnail", "thumb"), ("detail", "detail"))
    }


def test_illustrated_guide_checks_each_surface_and_rejects_borrowed_icons():
    dataset = "tidal-guide"
    binding, api = _guide_api()
    image = _guide_icon(dataset)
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


def _guide_combination(text_only):
    game = dict(id='eldenring', available=True, capabilities=dict(
        similar_icons=True, icon_search=True, visual_search=True, indexed_icon_sources=['eldenring'],
    ))
    combination = {'eldenring': dict(registration=game, rag='original', detail_build='detail')}
    for dataset, illustrated in (('tidal-guide', True), ('mist-guide', False)):
        binding, api = _guide_api(dataset)
        registration = _guide_registration(dataset)
        mounted = dict(visual_search=illustrated, similar_icons=illustrated, icon_search=illustrated)
        visible_icons = 5 if illustrated and not text_only else 0
        registration['mod_collection'] = dict(items=12, illustrated=visible_icons)
        api['catalog']['illustrated'] = visible_icons
        if text_only:
            registration['media_policy'] = dict(mode='guide_text_only_v1', mounted=mounted)
        else:
            english = api['detail']['sections'][1]['data']['items'][0]
            english.update(text='Tide bell\n\nEnglish evidence', evidence_type='chunk', evidence_id='original')
        if illustrated and not text_only:
            registration['capabilities'].update(mounted, indexed_icon_sources=[dataset, 'eldenring'])
            game['capabilities']['indexed_icon_sources'].append(dataset)
            image = _guide_icon(dataset)
            api['catalog']['items'][0]['image'] = image
            api['search']['groups'][0]['results'][0]['image'] = image
            api['detail']['image'] = image
        api.update(registration=registration, rag=binding['rag'], detail_build=binding['detail'])
        combination[dataset] = api
    return combination


@pytest.fixture
def media_rollout(source_host, monkeypatch):
    _, _, previous, _, _, _, calls = source_host
    before, after = _guide_combination(False), _guide_combination(True)
    snapshots = []

    def capture(root, service, selected):
        snapshots.append(copy.deepcopy(selected))
        return previous

    def request(path, body=None):
        combination = after if any('up' in call for call in calls) else before
        if path in ('/v1/datasets', '/v1/datasets?include_unavailable=true'):
            rows = [copy.deepcopy(api['registration']) for api in combination.values()]
            if '?' in path:
                assert any('media_policy' in row for row in rows)
                for row in rows:
                    row['catalog_summary'] = dict(total=12, illustrated=4 if row['id'] == 'eldenring' else 0)
                    row.update(combination[row['id']].get('picker', {}))
            return dict(default='eldenring', datasets=rows)
        prefix, endpoint = path.split('/v1/')
        dataset = prefix.rsplit('/', 1)[-1] or 'eldenring'
        api = combination[dataset]
        if endpoint == 'health':
            return dict(status='ready', profile='local-full', build_id=api['rag'], retrieval_profile='hybrid')
        if endpoint == 'diagnostics':
            return dict(detail=dict(build_id=api['detail_build'], status='ready'), capabilities={})
        if dataset == 'eldenring':
            return dict(ordered_result_ids=['sample'])
        if endpoint.startswith('entries/'):
            assert endpoint == 'entries/' + api['detail']['entry']['entity_id'] + '/detail'
            endpoint = 'detail'
        if endpoint == 'catalog' and 'query' in body:
            endpoint = 'filtered'
        return copy.deepcopy(api[endpoint])

    monkeypatch.setattr(deploy_source.state, 'capture', capture)
    monkeypatch.setattr(deploy_source, 'request', request)
    return before, after, snapshots


@pytest.mark.parametrize('transition', ['remove_icons', 'sorted', 'restart'])
def test_public_guide_rollout_preserves_mounted_features_for_snapshot_and_restart(
        source_host, media_rollout, transition):
    workdir, root, _, _, _, _, calls = source_host
    before, after, snapshots = media_rollout
    if transition == 'restart':
        before.update(copy.deepcopy(after))
    if transition == 'sorted':
        guide = after['tidal-guide']
        item = guide['catalog']['items'][0]
        other = dict(item, id='er:mechanic:tidal-guide-other', name='塔', name_en='Tower')
        guide['catalog']['items'] = [other]
        guide['filtered'] = dict(guide['catalog'], total=2, items=[other, item])
    old = deploy_source.runtime_contract()
    report = deploy_source.activate(root, workdir, 'sha256:new', 'a' * 40)
    assert ('accept',) in calls and ('restore',) not in calls
    assert snapshots == [{name: binding['features'] for name, binding in old.items()}]
    assert report['datasets']['eldenring'] == old['eldenring']
    for dataset in ('tidal-guide', 'mist-guide'):
        binding = report['datasets'][dataset]
        policy = after[dataset]['registration']['media_policy']
        assert binding['media_policy'] == policy
        assert binding['features'] == old[dataset]['features'] == dict(policy['mounted'], dataset_comparison=False)
        checks = ['catalog', 'name', 'detail']
        if transition == 'sorted' and dataset == 'tidal-guide':
            checks.insert(1, 'catalog-name')
        assert [r['kind'] for r in report['first_requests'] if r['dataset'] == dataset] == checks
    saved = json.dumps(report, ensure_ascii=False)
    assert all(value not in saved for value in ('潮钟', 'Private text', 'English evidence', 'example.org', '.webp'))


def _assert_rollout_restored(source_host):
    workdir, root, previous, _, _, _, calls = source_host
    with pytest.raises(ValueError):
        deploy_source.activate(root, workdir, 'sha256:new', 'a' * 40)
    assert ('restore',) in calls and ('accept',) not in calls
    assert str(previous / 'compose.json') in (workdir / '.env').read_text(encoding='utf-8')


def _set_guide_refs(detail, refs):
    overview, evidence = detail['sections']
    for row in (overview, evidence, evidence['data']['items'][0]):
        row['source_refs'] = copy.deepcopy(refs)


@pytest.mark.parametrize('restart', [False, True])
def test_public_guide_preserves_single_revision_when_another_url_has_several(
        source_host, media_rollout, restart):
    workdir, root, _, _, _, _, calls = source_host
    before, after, _ = media_rollout
    first = dict(url='https://example.org/source', revision='v1')
    second = dict(url='https://example.org/other', revision='v3')
    _set_guide_refs(before['tidal-guide']['detail'], [first, second, dict(first, revision='v2')])
    _set_guide_refs(after['tidal-guide']['detail'], [second, dict(first, revision=None)])
    if restart:
        before.update(copy.deepcopy(after))
    deploy_source.activate(root, workdir, 'sha256:new', 'a' * 40)
    assert ('accept',) in calls and ('restore',) not in calls


@pytest.mark.parametrize('change', [
    'wrong_mode', 'missing_feature', 'extra_feature', 'not_boolean', 'malformed', 'game_policy',
    'inconsistent_icons', 'visual_search', 'similar_icons', 'icon_search', 'own_sources', 'game_sources',
    'collection_count', 'extra_policy_field', 'null_policy', 'empty_sources', 'false_capability',
])
def test_public_guide_contract_rejects_invalid_policies_and_advertised_icons(media_rollout, change):
    before, after, _ = media_rollout
    before.update(after)
    guide = before['tidal-guide']['registration']
    game = before['eldenring']['registration']
    policy = guide['media_policy']
    if change == 'wrong_mode':
        policy['mode'] = 'guide_text_only_v2'
    elif change == 'missing_feature':
        del policy['mounted']['visual_search']
    elif change == 'extra_feature':
        policy['mounted']['dataset_comparison'] = False
    elif change == 'not_boolean':
        policy['mounted']['visual_search'] = 1
    elif change == 'malformed':
        guide['media_policy'] = 'guide_text_only_v1'
    elif change == 'null_policy':
        guide['media_policy'] = None
    elif change == 'extra_policy_field':
        policy['other'] = True
    elif change == 'collection_count':
        guide['mod_collection']['illustrated'] = 1
    elif change == 'game_policy':
        game['media_policy'] = policy
    elif change == 'inconsistent_icons':
        policy['mounted']['similar_icons'] = False
    elif change == 'own_sources':
        guide['capabilities']['indexed_icon_sources'] = ['eldenring']
    elif change == 'empty_sources':
        guide['capabilities']['indexed_icon_sources'] = []
    elif change == 'false_capability':
        guide['capabilities']['icon_search'] = False
    elif change == 'game_sources':
        game['capabilities']['indexed_icon_sources'].append('tidal-guide')
    else:
        guide['capabilities'][change] = True
    with pytest.raises(ValueError):
        deploy_source.runtime_contract()


@pytest.mark.parametrize('change', [
    'policy_removed', 'partial_policy', 'no_policy', 'unmounted', 'unexpected_mount', 'game_change', 'build_change',
    'catalog', 'search', 'second_hit', 'weak_hit', 'detail', 'filtered', 'name', 'old_image_preserved',
    'picker_count', 'picker_policy', 'picker_sources', 'display_name', 'name_en', 'image_url',
])
def test_public_guide_rollout_restores_on_contract_or_probe_failure(source_host, media_rollout, change):
    before, after, _ = media_rollout
    if change not in ('no_policy', 'old_image_preserved'):
        before.update(copy.deepcopy(after))
    guide = after['tidal-guide']
    policy = guide['registration']['media_policy']
    item = guide['catalog']['items'][0]
    hits = guide['search']['groups'][0]['results']
    image = _guide_icon('tidal-guide')
    if change in ('policy_removed', 'partial_policy'):
        if change == 'policy_removed':
            # An unillustrated guide can lose its policy without changing any mounted features.
            del before['tidal-guide'], after['tidal-guide']
        del after['mist-guide']['registration']['media_policy']
    elif change == 'no_policy':
        after.update(copy.deepcopy(before))
        guide = after['tidal-guide']
        del guide['catalog']['items'][0]['image']
        del guide['search']['groups'][0]['results'][0]['image']
        del guide['detail']['image']
    elif change == 'unmounted':
        policy['mounted']['visual_search'] = False
    elif change == 'unexpected_mount':
        after['mist-guide']['registration']['media_policy']['mounted']['visual_search'] = True
    elif change == 'game_change':
        after['eldenring']['registration']['capabilities']['visual_search'] = False
    elif change == 'build_change':
        guide['rag'] = guide['search']['build_id'] = 'p1-' + '3' * 16
    elif change == 'picker_count':
        guide['picker'] = dict(catalog_summary=dict(total=12, illustrated=1))
    elif change == 'picker_policy':
        guide['picker'] = dict(media_policy=dict(policy, mounted=dict(policy['mounted'], icon_search=False)))
    elif change == 'picker_sources':
        game = after['eldenring']
        game['picker'] = dict(capabilities=dict(game['registration']['capabilities'],
                                                indexed_icon_sources=['eldenring', 'tidal-guide']))
    elif change == 'old_image_preserved':
        item['image'] = hits[0]['image'] = guide['detail']['image'] = image
    elif change == 'catalog':
        item['image'] = image
    elif change == 'search':
        hits[0]['image'] = image
    elif change in ('display_name', 'name_en'):
        hits[0][change] = 'Another entry'
    elif change == 'image_url':
        guide['detail']['entry']['mod_item'] = dict(image_url='https://example.org/guide.webp')
    elif change in ('second_hit', 'weak_hit'):
        other = dict(hits[0], entity_id='er:mechanic:tidal-guide-other', image=image)
        if change == 'second_hit':
            hits.append(other)
        else:
            guide['search']['weak_results'] = [other]
    elif change == 'detail':
        guide['detail']['image'] = image
    elif change == 'filtered':
        other = dict(item, id='er:mechanic:tidal-guide-other')
        guide['catalog']['items'] = [other]
        guide['filtered'] = dict(guide['catalog'], total=2, items=[dict(other, image=image), item])
    elif change == 'name':
        item['name_en'] = guide['detail']['entry']['name_en'] = 'Changed title'
    _assert_rollout_restored(source_host)


def test_inconsistent_original_guide_citations_stop_before_replacing_the_container(source_host, media_rollout):
    workdir, root, _, _, _, _, calls = source_host
    before, _, snapshots = media_rollout
    english = before['tidal-guide']['detail']['sections'][1]['data']['items'][0]
    english['source_refs'][0]['revision'] = 'other'
    with pytest.raises(ValueError, match='guide sources'):
        deploy_source.activate(root, workdir, 'sha256:new', 'a' * 40)
    assert not snapshots and not calls


@pytest.mark.parametrize('change', [
    'overview', 'english', 'revision', 'url', 'wrong_title', 'empty_english', 'missing_source',
    'entry_mismatch', 'section_mismatch', 'english_mismatch', 'lost_revision',
])
def test_guide_media_transition_cannot_change_the_bilingual_article_or_its_sources(
        source_host, media_rollout, change):
    before, after, _ = media_rollout
    detail = after['tidal-guide']['detail']
    overview, evidence = detail['sections']
    english = evidence['data']['items'][0]
    if change == 'overview':
        overview['data']['description'] = detail['entry']['description'] = '新的内容'
    elif change == 'english':
        english['text'] = 'Changed description'
    elif change in ('revision', 'url'):
        for section in (overview, evidence, english):
            section['source_refs'][0][change] = 'v2' if change == 'revision' else 'https://example.org/other'
    elif change == 'lost_revision':
        _set_guide_refs(detail, [dict(url='https://example.org/source', revision=None)])
    elif change == 'wrong_title':
        before['tidal-guide']['detail']['sections'][1]['data']['items'][0]['text'] = 'Other\n\nEnglish evidence'
    elif change == 'empty_english':
        english['text'] = '  '
    elif change == 'missing_source':
        overview['source_refs'] = []
    elif change == 'entry_mismatch':
        overview['data']['description'] = '另一条内容'
    elif change == 'section_mismatch':
        evidence['source_refs'][0]['revision'] = 'v2'
    elif change == 'english_mismatch':
        english['source_refs'][0]['url'] = 'https://example.org/other'
    _assert_rollout_restored(source_host)


_NAMES_ONLY_EDITIONS = {
    'age-of-night-guide': '1.5.0-guide-2026-12-26.4',
    'erte-guide': 'erte-notes-2026-12-26.4',
    'golden-age-guide': 'guide-2026-12-26.3',
}
_GUIDE_IDS = (*_NAMES_ONLY_EDITIONS, 'reforged-guide', 'graceborne-guide', 'clever-guide', 'onimusha-guide')
_GAME_IDS = ('eldenring', 'convergence', 'the-hollow-throne')


def _ten_datasets():
    rows = {}
    for dataset in _GAME_IDS:
        rag, detail = dataset + '-rag', dataset + '-detail'
        target = 'er:goods:8000'
        rows[dataset] = dict(
            registration=dict(id=dataset, available=True), rag=rag, detail_build=detail,
            catalog=dict(build_id=detail, total=1, items=[dict(id=target, name='潮钟')]),
            name=dict(build_id=rag, status='ok', total=1, ordered_result_ids=[target], weak_results=[],
                      groups=[dict(results=[dict(entity_id=target)])]),
            description=dict(build_id=rag, status='no_results', total=0, ordered_result_ids=[],
                             groups=[], weak_results=[]),
        )
    for dataset in _GUIDE_IDS:
        binding, api = _guide_api(dataset)
        row = _guide_registration(dataset)
        if dataset in _NAMES_ONLY_EDITIONS:
            row['version'] = row['release']['release'] = _NAMES_ONLY_EDITIONS[dataset]
        row['media_policy'] = dict(mode='guide_text_only_v1', mounted=dict(
            visual_search=False, similar_icons=False, icon_search=False,
        ))
        rows[dataset] = dict(api, registration=row, rag=binding['rag'], detail_build=binding['detail'])
    return rows


@pytest.fixture
def scope_rollout(source_host, monkeypatch):
    before = _ten_datasets()
    after = copy.deepcopy(before)
    for dataset in _NAMES_ONLY_EDITIONS:
        guide = after[dataset]
        guide['registration']['capabilities'].update(catalog_names_only=True, hybrid=False)
        guide['detail']['entry'].update(description=None, aliases=[])
        guide['detail']['links'] = dict(self='/v1/entries/' + guide['detail']['entry']['entity_id'] + '/detail',
                                       legacy_entity=None)
        guide['detail']['sections'] = [dict(kind='overview', availability='restricted_by_profile',
                                          context={}, data=None, source_refs=[])]
    queries = {dataset: [] for dataset in _GAME_IDS}

    def request(path, body=None):
        rows = after if any('up' in call for call in source_host[-1]) else before
        if path in ('/v1/datasets', '/v1/datasets?include_unavailable=true'):
            listing = [copy.deepcopy(api['registration']) for api in rows.values()]
            if '?' in path:
                for row in listing:
                    row.update(rows[row['id']].get('picker', {}))
            return dict(default='eldenring', datasets=listing)
        prefix, endpoint = path.split('/v1/')
        dataset = prefix.rsplit('/', 1)[-1] or 'eldenring'
        api = rows[dataset]
        if endpoint == 'health':
            return dict(status='ready', profile='local-full', build_id=api['rag'],
                        retrieval_profile=api.get('retrieval', 'hybrid'))
        if endpoint == 'diagnostics':
            return dict(detail=dict(build_id=api['detail_build'], status='ready'), capabilities={})
        if endpoint.startswith('entries/'):
            assert endpoint == 'entries/' + api['detail']['entry']['entity_id'] + '/detail'
            endpoint = 'detail'
        if endpoint == 'search' and dataset in queries:
            endpoint = ('name', 'description')[len(queries[dataset])]
            queries[dataset].append(body['query'])
        return copy.deepcopy(api[endpoint])

    monkeypatch.setattr(deploy_source, 'request', request)
    return before, after, queries


@pytest.mark.parametrize('transition', ['first_public', 'tighten', 'restart'])
def test_public_ten_dataset_activation_checks_names_and_hidden_descriptions(source_host, scope_rollout, transition):
    workdir, root, *_, calls = source_host
    before, after, queries = scope_rollout
    if transition == 'first_public':
        for dataset in _GUIDE_IDS:
            del before[dataset]['registration']['media_policy']
    elif transition == 'restart':
        before.update(copy.deepcopy(after))
    report = deploy_source.activate(root, workdir, 'sha256:new', 'a' * 40)
    assert ('accept',) in calls and ('restore',) not in calls
    bindings = report['datasets']
    assert {name for name, binding in bindings.items() if binding.get('catalog_names_only') is True} == set(
        _NAMES_ONLY_EDITIONS
    )
    assert all(bindings[key]['retrieval'] == 'hybrid' and 'media_policy' in bindings[key] for key in _GUIDE_IDS)
    assert all(len(set(terms)) == 2 and terms == queries['eldenring'] for terms in queries.values())
    for dataset in (*_GUIDE_IDS, *_GAME_IDS):
        kinds = [row['kind'] for row in report['first_requests'] if row['dataset'] == dataset]
        assert kinds == ['catalog', 'name', 'detail' if dataset in _GUIDE_IDS else 'description']
    saved = json.dumps(report, ensure_ascii=False)
    assert all(text not in saved for text in (*queries['eldenring'], '潮钟', 'Private text', 'example.org'))


@pytest.mark.parametrize('dataset', _NAMES_ONLY_EDITIONS)
def test_names_only_contract_requires_the_reviewed_edition_and_one_way_transition(scope_rollout, dataset):
    before, after, _ = scope_rollout
    original = deploy_source.runtime_contract()
    before.update(copy.deepcopy(after))
    restricted = deploy_source.runtime_contract()
    deploy_source._check_transition(original, restricted)
    deploy_source._check_transition(restricted, copy.deepcopy(restricted))
    loosened = copy.deepcopy(restricted)
    del loosened[dataset]['catalog_names_only']
    for previous in (original, restricted):
        with pytest.raises(ValueError):
            deploy_source._check_transition(previous, loosened)
    changed = copy.deepcopy(restricted)
    changed[dataset]['detail'] = 'p5-' + '3' * 16
    with pytest.raises(ValueError):
        deploy_source._check_transition(original, changed)
    row = before[dataset]['registration']
    row['version'] = row['release']['release'] = 'other-edition'
    with pytest.raises(ValueError):
        deploy_source.runtime_contract()


@pytest.mark.parametrize('change', [
    'no_media_policy', 'foreign_guide', 'hybrid', 'missing_flag', 'non_bool', 'health',
    'catalog', 'detail', 'picker', 'mod_collection',
])
def test_names_only_contract_rejects_unverified_or_inconsistent_capabilities(scope_rollout, change):
    before, after, _ = scope_rollout
    before.update(copy.deepcopy(after))
    guide = before['erte-guide']
    caps = guide['registration']['capabilities']
    if change == 'no_media_policy':
        for dataset in _GUIDE_IDS:
            del before[dataset]['registration']['media_policy']
    elif change == 'foreign_guide':
        before['reforged-guide']['registration']['capabilities'].update(catalog_names_only=True, hybrid=False)
    elif change == 'missing_flag':
        del caps['catalog_names_only']
    elif change == 'non_bool':
        caps['catalog_names_only'] = 1
    elif change == 'health':
        guide['retrieval'] = 'lexical'
    elif change == 'picker':
        guide['picker'] = dict(capabilities=dict(hybrid=True, catalog=True, detail=True))
    elif change == 'mod_collection':
        guide['registration']['mod_collection'] = dict(items=12, illustrated=0)
    else:
        caps[change] = change == 'hybrid'
    with pytest.raises(ValueError):
        deploy_source.runtime_contract()


@pytest.mark.parametrize('dataset', ['reforged-guide', 'eldenring'])
def test_transition_rejects_an_unregistered_names_only_exception(scope_rollout, dataset):
    before, after, _ = scope_rollout
    original = deploy_source.runtime_contract()
    before.update(copy.deepcopy(after))
    current = deploy_source.runtime_contract()
    current[dataset]['catalog_names_only'] = True
    with pytest.raises(ValueError):
        deploy_source._check_transition(original, current)


@pytest.mark.parametrize('change', [
    'description', 'overview_data', 'source_refs', 'availability', 'missing', 'duplicate',
    'extra_section', 'entry_id', 'build_id', 'aliases', 'legacy_entity', 'reason', 'guide_links', 'mod_item',
    'guide_layout',
])
def test_names_only_detail_requires_one_empty_restricted_overview(scope_rollout, change):
    before, after, _ = scope_rollout
    before.update(copy.deepcopy(after))
    dataset = 'golden-age-guide'
    api = before[dataset]
    binding = deploy_source.runtime_contract()[dataset]
    sample = deploy_source._guide_sample(dataset, binding, api['catalog'])
    detail = api['detail']
    assert deploy_source._guide_content(dataset, binding, sample, detail) is None
    overview, = detail['sections']
    if change == 'description':
        detail['entry']['description'] = 'Synthetic hidden overview'
    elif change == 'overview_data':
        overview['data'] = dict(description='Synthetic hidden overview')
    elif change == 'source_refs':
        overview['source_refs'] = [dict(url='https://example.org/hidden', revision='v1')]
    elif change == 'availability':
        overview['availability'] = 'available'
    elif change == 'missing':
        detail['sections'] = []
    elif change == 'duplicate':
        detail['sections'].append(overview.copy())
    elif change == 'extra_section':
        detail['sections'].append(dict(kind='evidence', data=dict(items=[])))
    elif change == 'entry_id':
        detail['entry']['entity_id'] += '-other'
    elif change == 'aliases':
        detail['entry']['aliases'] = ['Synthetic hidden alias']
    elif change == 'legacy_entity':
        detail['links']['legacy_entity'] = '/v1/entities/' + sample[1]
    elif change == 'reason':
        overview['reason'] = 'Synthetic hidden reason'
    elif change == 'guide_links':
        detail['guide_links'] = [dict(evidence_zh='Synthetic hidden quote')]
    elif change == 'mod_item':
        detail['mod_item'] = dict(summary_en='Synthetic hidden summary')
    elif change == 'guide_layout':
        detail['guide_layout'] = dict(zh=dict(intro_end=4, note_ends=[], rows=[]))
    else:
        detail['build_id'] = 'p5-' + '4' * 16
    with pytest.raises(ValueError):
        deploy_source._guide_content(dataset, binding, sample, detail)


@pytest.mark.parametrize('dataset', _GAME_IDS)
@pytest.mark.parametrize('change', [
    'wrong_name', 'name_order', 'name_group', 'name_build', 'description_build',
    'status', 'total', 'ordered', 'group', 'weak', 'cursor', 'degraded',
])
def test_public_game_probe_restores_on_mismatched_name_or_hidden_hits(source_host, scope_rollout, dataset, change):
    _, after, _ = scope_rollout
    game = after[dataset]
    response = game['description']
    if change == 'wrong_name':
        game['name'].update(ordered_result_ids=['other'], groups=[dict(results=[dict(entity_id='other')])])
    elif change == 'name_order':
        game['name']['ordered_result_ids'] = ['a', 'b', 'c', 'er:goods:8000']
    elif change == 'name_group':
        game['name']['groups'] = []
    elif change.endswith('_build'):
        game[change.removesuffix('_build')]['build_id'] = 'other-build'
    elif change == 'status':
        response['status'] = 'ok'
    elif change == 'total':
        response['total'] = 1
    elif change == 'ordered':
        response['ordered_result_ids'] = ['other']
    elif change == 'group':
        response['groups'] = [dict(results=[dict(entity_id='other')])]
    elif change == 'weak':
        response['weak_results'] = [dict(entity_id='other')]
    elif change == 'cursor':
        response['next_cursor'] = 'next-page'
    else:
        response['degraded_reason'] = 'offline'
    _assert_rollout_restored(source_host)


def test_guide_source_text_reinstates_only_field_terminators_at_utf16_offsets():
    text = '🌕甲. 注. 重量 1.25 数量 3'
    layout = dict(intro_end=4, note_ends=[7], rows=[[8, 10, 15], [16, 18, 20]])
    assert deploy_source._guide_source_text(text, layout) == '🌕甲. 注. 重量 1.25. 数量 3.'
    notes = '🌕甲. 注.'
    assert deploy_source._guide_source_text(notes, dict(intro_end=4, note_ends=[7], rows=[])) == notes
    prose = 'A.\n\nNote 1.25. End.'
    assert deploy_source._guide_source_text(prose, dict(intro_end=14, note_ends=[19], rows=[])) == prose


@pytest.mark.parametrize('rows', [
    [[8, 10]], [[8, 10, 21]], [[8, 11, 20]], [[8, 10, 15], [14, 18, 20]],
    [[8, 10, 15]], [[8, 10, True]], [[8, 10, 15], [16, 18, 19]],
])
def test_guide_source_text_rejects_malformed_or_incomplete_field_offsets(rows):
    with pytest.raises(ValueError):
        deploy_source._guide_source_text('🌕甲. 注. 重量 1.25 数量 3', dict(intro_end=4, note_ends=[7], rows=rows))


@pytest.mark.parametrize('change', ['same', 'zh_version', 'en_version', 'punctuation', 'source'])
def test_clever_guide_label_and_layout_preserve_all_other_content(change):
    dataset = 'clever-guide'
    binding, api = _guide_api(dataset)
    binding['media_policy'] = _ten_datasets()[dataset]['registration']['media_policy']
    sample = deploy_source._guide_sample(dataset, binding, api['catalog'])
    original = api['detail']
    original['entry']['description'] = original['sections'][0]['data']['description'] = '潮钟. 同版参数表 1.2 · 仅限重量.'
    original['sections'][1]['data']['items'][0]['text'] = 'Tone. Same-release parameters 1.2 · Weight only.'
    previous = deploy_source._guide_content(dataset, binding, sample, original)
    current = copy.deepcopy(original)
    zh = '潮钟. 核对范围 1.2 · 仅限重量'
    en = 'Tone. Checked fields 1.2 · Weight only'
    if change == 'zh_version':
        zh = zh.replace('1.2', '1.3')
    elif change == 'en_version':
        en = en.replace('1.2', '1.3')
    elif change == 'punctuation':
        en = en.replace('Tone.', 'Tone!')
    elif change == 'source':
        _set_guide_refs(current, [dict(url='https://example.org/other', revision='v1')])
    current['entry']['description'] = current['sections'][0]['data']['description'] = zh
    current['sections'][1]['data']['items'][0]['text'] = en
    current['guide_layout'] = dict(
        zh=dict(intro_end=3, note_ends=[], rows=[[4, 8, len(zh)]]),
        en=dict(intro_end=5, note_ends=[], rows=[[6, 20, len(en)]]),
    )
    updated = deploy_source._guide_content(dataset, binding, sample, current)
    if change == 'same':
        deploy_source._check_guide_content(previous, updated, True)
    else:
        with pytest.raises(ValueError):
            deploy_source._check_guide_content(previous, updated, True)
