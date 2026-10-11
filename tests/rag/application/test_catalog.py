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
