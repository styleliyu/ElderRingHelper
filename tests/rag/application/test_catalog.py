from elden_rag.application.catalog import CatalogQuery, CatalogService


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
