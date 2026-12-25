import sqlite3

import pytest

from elden_rag.application.catalog import CatalogQuery, CatalogService


def test_reviewed_catalog_reader_change_reuses_only_the_exact_player_v4_binding():
    from elden_rag.application.catalog import _projection_rules
    from elden_rag.application.catalog_binding import matches_catalog_binding

    published = {
        "version": 3, "build_id": "test", "public_only": False, "database_sha256": "source",
        "rules": "1244d39846e2e9fb6f869d8f86ed1a77da07524253bd3dc45333a55133602527",
    }
    current = {**published, "rules": _projection_rules()}
    assert current != published
    assert matches_catalog_binding(published, current)
    for legacy in (
        "14a87406591407191f2037b0b7079f8a24d56fdcf5f5c8738554473cf1ed763b",
        "ba515ff06a6acaa3549122c01a100061e071f2e8d7a80383afcbbcf374d8f368",
    ):
        assert matches_catalog_binding({**published, "rules": legacy}, current)
    for binding in (published, current):
        for malformed in ({"public_only": 0}, {"version": 3.0}, {"rules": []}, {"extra": 1}):
            assert not matches_catalog_binding({**binding, **malformed}, current)
        assert not matches_catalog_binding(binding, {**current, "rules": "unreviewed-change"})
    for changes in ({"version": 4}, {"build_id": "other"}, {"public_only": True},
                    {"database_sha256": "other"}, {"rules": "unknown"}):
        assert not matches_catalog_binding({**published, **changes}, current)
        assert not matches_catalog_binding(published, {**current, **changes})


@pytest.fixture
def prepared_repository(tmp_path):
    repository = Repository()
    repository.database_path = tmp_path / "knowledge.sqlite3"
    repository.manifest = {"database_sha256": "test-source"}
    service = CatalogService(repository)
    try:
        service.write_projection()
    finally:
        service.close()
    return repository


@pytest.mark.parametrize("prepared", [False, True])
def test_catalog_closes_connection_when_index_construction_fails(monkeypatch, prepared_repository, prepared):
    opened = []

    def fail_loading(service):
        opened.append(service.db)
        raise RuntimeError("incomplete index")

    monkeypatch.setattr(CatalogService, "_load_memory_facet_index", fail_loading)
    with pytest.raises(RuntimeError, match="incomplete index"):
        CatalogService(prepared_repository, use_prepared=prepared)
    with pytest.raises(sqlite3.ProgrammingError, match="closed"):
        opened[0].execute("SELECT 1")


def test_thread_connection_closed_on_pragma_failure(monkeypatch, prepared_repository):
    service = CatalogService(prepared_repository)
    connect = sqlite3.connect
    opened = []

    class BrokenReader(sqlite3.Connection):
        def execute(self, sql, *args, **kwargs):
            if "cache_size" in sql:
                opened.append(self)
                raise sqlite3.OperationalError("cannot configure reader")
            return super().execute(sql, *args, **kwargs)

    try:
        with monkeypatch.context() as local:
            local.setattr(sqlite3, "connect", lambda *a, **kw: connect(*a, factory=BrokenReader, **kw))
            with pytest.raises(sqlite3.OperationalError, match="configure reader"):
                service._conn_context()
        with pytest.raises(sqlite3.ProgrammingError, match="closed"):
            opened[0].execute("SELECT 1")
        assert service._thread_conns == []
        assert service._conn_context()[0].execute("PRAGMA query_only").fetchone()[0] == 1
    finally:
        service.close()


def test_closed_catalog_cannot_open_another_thread_reader(prepared_repository):
    from concurrent.futures import ThreadPoolExecutor

    service = CatalogService(prepared_repository)
    assert service.prepared
    reader, _ = service._conn_context()
    service.close()
    service.close()
    with pytest.raises(sqlite3.ProgrammingError, match="closed"):
        reader.execute("SELECT 1")
    with ThreadPoolExecutor(max_workers=1) as pool:
        with pytest.raises(sqlite3.ProgrammingError, match="closed"):
            pool.submit(service._conn_context).result()
    assert service._thread_conns == []


def test_rejects_ambiguous_catalog_metadata(prepared_repository):
    from contextlib import closing

    path = prepared_repository.database_path.with_name("catalog.sqlite3")
    with closing(sqlite3.connect(path)) as db, db:
        db.execute("INSERT INTO catalog_projection SELECT * FROM catalog_projection")
    with closing(CatalogService(prepared_repository)) as service:
        assert not service.prepared


def test_catalog_opens_exact_path_containing_uri_escapes(tmp_path):
    from contextlib import closing

    repository = Repository()
    directory = tmp_path / "catalog %20 #1"
    directory.mkdir()
    repository.database_path = directory / "knowledge.sqlite3"
    with closing(CatalogService(repository)) as service:
        service.write_projection()
    with closing(CatalogService(repository)) as service:
        assert service.prepared
        assert service._conn_context()[0].execute("SELECT COUNT(*) FROM entity").fetchone()[0] == 3


def test_prepared_catalog_preserves_browse_and_numeric_scope_without_reading_source_rows(tmp_path):
    from unittest.mock import Mock

    repository = Repository()
    repository.database_path = tmp_path / 'knowledge.sqlite3'
    repository.manifest = {'database_sha256': 'test-source'}
    repository.iter_stats = lambda: iter([{'entity_id': 'w1', 'context': 'shared', 'weight': 2}])
    original = CatalogService(repository)
    request = CatalogQuery(query='甲', limit=1, numeric_conditions=[{'field': 'weight', 'operator': 'lt', 'value': 5}])
    before = original.browse(request)
    scope = original.eligible_entity_ids(request)
    path = original.write_projection()
    original.close()
    repository.iter_entities = Mock(side_effect=AssertionError('prepared catalog should not rebuild'))
    loaded = CatalogService(repository)
    try:
        assert loaded.prepared and loaded.browse(request) == before
        assert loaded.eligible_entity_ids(request) == scope
        assert loaded.member_ids == {'w1': ('w1',), 'w2': ('w2',), 'n1': ('n1',)}
        assert path.exists()
        with pytest.raises(sqlite3.OperationalError, match='readonly'):
            loaded.db.execute('DELETE FROM entity')
    finally:
        loaded.close()


def test_prepared_catalog_is_not_reused_for_other_source_or_rules(tmp_path, monkeypatch):
    import elden_rag.application.catalog as module

    repository = Repository()
    repository.database_path = tmp_path / 'knowledge.sqlite3'
    repository.manifest = {'database_sha256': 'first-source'}
    first = CatalogService(repository)
    first.write_projection()
    first.close()
    repository.manifest = {'database_sha256': 'changed-source'}
    changed = CatalogService(repository)
    assert not changed.prepared
    changed.close()
    repository.build_id = 'another-build'
    changed = CatalogService(repository)
    assert not changed.prepared
    changed.close()
    repository.build_id = 'test'
    repository.manifest = {'database_sha256': 'first-source'}
    monkeypatch.setattr(module, '_projection_rules', lambda: 'changed-rules')
    changed = CatalogService(repository)
    assert not changed.prepared
    changed.close()
    import sqlite3
    with sqlite3.connect(repository.database_path.with_name('catalog.sqlite3')) as db:
        db.execute("UPDATE catalog_projection SET payload='[]'")
    changed = CatalogService(repository)
    assert not changed.prepared
    changed.close()


def test_multiple_numeric_conditions_share_one_row_and_keep_strict_endpoints():
    class NumericRepository(Repository):
        def iter_stats(self):
            for weight, strength, context in [(5, 20, 'shared'), (10, 5, 'pve')]:
                yield {'entity_id': 'w1', 'context': context, 'weight': weight,
                       'requirements': {'strength': strength}}
            yield {'entity_id': 'w2', 'context': 'shared', 'weight': 0, 'requirements': {'strength': 10}}
    service = CatalogService(NumericRepository())
    def browse(*conditions):
        return service.browse(CatalogQuery(numeric_conditions=list(conditions)))['total']
    assert browse({'field': 'weight', 'operator': 'gt', 'value': 5}) == 1
    assert browse({'field': 'weight', 'operator': 'lt', 'value': 5}) == 1
    assert browse({'field': 'weight', 'operator': 'eq', 'value': 0}) == 1
    assert browse({'field': 'weight', 'operator': 'between', 'value': 5, 'upper': 10}) == 1
    # Separate rows satisfy each condition, but neither satisfies both.
    assert browse({'field': 'weight', 'operator': 'gt', 'value': 5},
                  {'field': 'requirements.strength', 'operator': 'gt', 'value': 10}) == 0


def test_all_words_match_one_identity_names_aliases_and_description_before_paging():
    class Descriptions(Repository):
        def iter_entities(self):
            yield {'entity_id': 'w1', 'entity_type': 'weapon', 'name_zh': '月剑', 'description': '恢复专注值'}
            yield {'entity_id': 'w2', 'entity_type': 'weapon', 'name_zh': '月刀', 'description': '恢复血量'}
        def aliases_for_entity(self, eid):
            return [{'alias': 'Moon Sword'}] if eid == 'w1' else []
    service = CatalogService(Descriptions())
    result = service.browse(CatalogQuery(query='月 专注值', require_all_terms=True, limit=1))
    assert [item['id'] for item in result['items']] == ['w1']
    assert service.eligible_entity_ids(CatalogQuery(query='Moon 专注值', require_all_terms=True)) == frozenset({'w1'})
    assert service.eligible_entity_ids(CatalogQuery(query='月 不存在', require_all_terms=True)) == frozenset()


def test_item_categories_require_the_items_own_usage_evidence():
    from elden_rag.domain.item_categories import item_category
    def category(name, description):
        return item_category({'entity_type': 'item', 'name_zh': name, 'description': description})
    assert category('圣杯露滴', '能够提升圣杯瓶的恢复量。') == 'items.growth.flasks'
    assert category('结晶露滴', '能在调配灵药时混合。') == 'items.tears'
    assert category('微光野兽卢恩', '使用后能学会野兽祷告。') == 'items.spell_runes'
    assert category('遗物', '可进行遗物精炼。') == 'items.relics'
    assert category('骨灰名字的石头', '用途尚不明确。') == 'items.unresolved'


class Repository:
    build_id = 'test'

    def iter_entities(self):
        return iter([
            {'entity_id': 'w1', 'name_zh': '甲', 'entity_type': 'weapon', 'is_dlc': False},
            {'entity_id': 'w2', 'name_zh': '乙', 'entity_type': 'weapon', 'is_dlc': True},
            {'entity_id': 'n1', 'name_zh': '人物', 'entity_type': 'character', 'is_dlc': False},
        ])

    def iter_acquisitions(self):
        return iter([
            {'entity_id': 'w1', 'region': 'Caelid', 'acquisition_type': 'enemy_drop'},
            {'entity_id': 'w1', 'region': 'Limgrave', 'acquisition_type': 'chest'},
            {'entity_id': 'w2', 'region': 'Caelid', 'acquisition_type': 'chest'},
            {'entity_id': 'w2', 'region': 'Caelid', 'acquisition_type': 'chest'},
        ])

    def iter_detail_records(self):
        for eid, effects in [('w1', {'bleed': 55}), ('w2', {'bleed': 45, 'frost': 60})]:
            yield {'entity_id': eid, 'detail_kind': 'weapon', 'base': {'categories': {'weapon_type': 14}},
                   'computed': {'equipment': {'rows': [{'affinity': 'standard', 'upgrade_level': 0, 'status_buildup': effects},
                                                       {'affinity': 'poison', 'upgrade_level': 0, 'status_buildup': {'poison': 70}}]}}}


def test_acquisition_filters_must_match_one_path_and_deduplicate():
    service = CatalogService(Repository())
    result = service.browse(CatalogQuery(types=['weapon'], regions=['Caelid'], acquisition_types=['chest']))
    assert result['total'] == 1
    assert [e['id'] for e in result['items']] == ['w2']


def test_effects_all_and_scope_and_no_affinity_contamination():
    service = CatalogService(Repository())
    assert service.browse(CatalogQuery(types=['weapon'], effects=['poison']))['total'] == 0
    assert service.browse(CatalogQuery(types=['weapon'], effects=['bleed', 'frost'], effect_match='all'))['total'] == 1
    assert service.browse(CatalogQuery(types=['weapon'], effects=['frost'], scope='base'))['total'] == 0


def test_complete_browse_pagination_and_cross_category_union():
    service = CatalogService(Repository())
    first = service.browse(CatalogQuery(limit=1))
    second = service.browse(CatalogQuery(limit=1, offset=1))
    assert first['total'] == second['total'] == 3
    assert first['items'][0]['id'] != second['items'][0]['id']
    assert service.browse(CatalogQuery(types=['weapon', 'character'], effects=['frost']))['total'] == 2
    assert service.browse(CatalogQuery(query="' OR 1=1 --"))['total'] == 0


def test_selected_range_is_complete_and_independent_of_keyword_or_page():
    service = CatalogService(Repository())
    selected = CatalogQuery(types=['weapon'], effects=['bleed'], limit=1, offset=100, query='no such name')
    assert service.eligible_entity_ids(selected) == frozenset({'w1', 'w2'})
    assert service.eligible_entity_ids(CatalogQuery(effects=['frost'], scope='base')) == frozenset()
    assert service.eligible_entity_ids(CatalogQuery(regions=['Caelid'], acquisition_types=['chest'])) == frozenset({'w2'})


def test_public_catalog_does_not_read_local_acquisitions_or_enrichments():
    class PublicRepository(Repository):
        public_only = True

        def iter_acquisitions(self):
            raise AssertionError('local acquisition read')

        def iter_detail_records(self):
            raise AssertionError('local mechanics read')

        def enrichments_for_entity(self, entity_id):
            raise AssertionError('local enrichment read')

    result = CatalogService(PublicRepository()).browse(CatalogQuery())
    assert result['total'] == 3
    assert result['facets']['regions'] == []
    assert result['facets']['effects'] == []


def test_ammunition_is_a_separate_catalog_category_without_changing_entity_id():
    class AmmoRepository(Repository):
        def iter_entities(self):
            yield {'entity_id': 'arrow:1', 'name_zh': '箭', 'entity_type': 'weapon', 'subcategory': 'arrow', 'is_dlc': False}

    service = CatalogService(AmmoRepository())
    assert service.browse(CatalogQuery(types=['weapon']))['total'] == 0
    assert service.browse(CatalogQuery(types=['ammo']))['items'][0]['id'] == 'arrow:1'


def test_identity_folding_merges_filters_and_preserves_scope_without_name_only_dedup():
    class Variants(Repository):
        def iter_entities(self):
            for eid, identity, dlc in [('w1', 'same', False), ('w2', 'same', True), ('n1', None, False)]:
                yield {'entity_id': eid, 'name_zh': '同名', 'entity_type': 'weapon',
                       'identity_id': identity, 'identity_primary': eid == 'w1', 'is_dlc': dlc}
    service = CatalogService(Variants())
    assert service.browse(CatalogQuery())['total'] == 2
    assert service.browse(CatalogQuery(scope='dlc'))['items'][0]['id'] == 'w1'
    result = service.browse(CatalogQuery(regions=['Caelid'], acquisition_types=['chest']))
    assert result['total'] == 1 and result['items'][0]['id'] == 'w1'


def test_multifaction_filter_is_union_within_dimension_and_intersection_with_other_facets():
    class Factions(Repository):
        def iter_character_factions(self):
            yield {'entity_id': 'n1', 'faction_id': 'carian', 'label': '卡利亚王室'}
            yield {'entity_id': 'n1', 'faction_id': 'ranni', 'label': '菈妮一方'}
    service = CatalogService(Factions())
    assert service.browse(CatalogQuery(factions=['carian', 'ranni']))['total'] == 1
    assert service.browse(CatalogQuery(factions=['other']))['total'] == 0
    assert service.browse(CatalogQuery(types=['weapon', 'character'], factions=['other']))['total'] == 2
    assert service.browse(CatalogQuery(factions=['carian'], scope='dlc'))['total'] == 0
    assert service.browse(CatalogQuery())['facets']['factions'][0]['label'] == '卡利亚王室'


def test_same_verified_person_has_one_stable_link_across_npc_and_boss_filters():
    class Roles(Repository):
        def iter_entities(self):
            yield {'entity_id': 'n1', 'name_zh': '女王', 'entity_type': 'character', 'identity_id': 'queen', 'identity_primary': True}
            yield {'entity_id': 'b1', 'name_zh': '女王', 'entity_type': 'boss', 'identity_id': 'queen', 'identity_primary': True}
        def iter_acquisitions(self):
            return iter(())
        def iter_detail_records(self):
            return iter(())
    service = CatalogService(Roles())
    for types in [[], ['character'], ['boss'], ['character', 'boss']]:
        result = service.browse(CatalogQuery(types=types))
        assert result['total'] == 1 and result['items'][0]['id'] == 'n1'
        assert result['items'][0]['types'] == ['boss', 'character']
