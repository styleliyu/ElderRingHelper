import sqlite3

import pytest

from elden_rag.application.catalog import CatalogQuery, CatalogService


def test_reviewed_catalog_reader_change_reuses_only_the_exact_player_v4_binding():
    from elden_rag.application.catalog_binding import matches_catalog_binding

    published = {
        "version": 3, "build_id": "test", "public_only": False, "database_sha256": "source",
        "rules": "1244d39846e2e9fb6f869d8f86ed1a77da07524253bd3dc45333a55133602527",
    }
    current = {**published, "rules": "e4959d97fad9d030c7a4209d4578f17be4e99ebdd308e099143ea4c73c293589"}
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


def test_read_time_numeric_validation_reuses_only_identical_location_rows():
    from elden_rag.application.catalog import _projection_rules
    from elden_rag.application.catalog_binding import matches_catalog_binding

    current = dict(version=3, build_id="test", public_only=False, database_sha256="source", rules=_projection_rules())
    old = dict(current, rules="4a3d51cab0caca216a054acde2aa8c9c32acbcdb36f34deb517f4a69f2c6e8df")
    assert matches_catalog_binding(old, current)
    for change in ({"database_sha256": "changed"}, {"build_id": "new"}, {"public_only": True}):
        assert not matches_catalog_binding({**old, **change}, current)


def test_shared_location_rules_reuse_only_the_unchanged_writer(monkeypatch):
    from pathlib import Path

    from elden_rag.application.catalog import _projection_rules
    from elden_rag.application.catalog_binding import matches_catalog_binding

    current = dict(version=3, build_id="test", public_only=False, database_sha256="source", rules=_projection_rules())
    previous = dict(current, rules="457cbfbe0e66081f1f19cc431294b28e72a4945010b0f001581b3c26db79e94b")
    assert current["rules"] != previous["rules"]
    assert matches_catalog_binding(previous, current)
    for change in ({"public_only": True}, {"build_id": "other"}, {"database_sha256": "changed"}, {"version": 4}):
        assert not matches_catalog_binding({**previous, **change}, current)

    read_text = Path.read_text

    def changed_normalizer(path, *args, **kwargs):
        text = read_text(path, *args, **kwargs)
        return text + "\n# changed\n" if path.name == "location_names.py" else text

    monkeypatch.setattr(Path, "read_text", changed_normalizer)
    changed = dict(current, rules=_projection_rules())
    for old in (current, previous):
        assert not matches_catalog_binding(old, changed, guide_places_verified=True)


def test_changed_place_names_cannot_reuse_a_game_or_an_unverified_catalogue():
    from elden_rag.application.catalog import _projection_rules
    from elden_rag.application.catalog_binding import matches_catalog_binding

    current = dict(version=3, build_id="test", public_only=False, database_sha256="source", rules=_projection_rules())
    assert matches_catalog_binding(current, current)
    for writer in (
        "1244d39846e2e9fb6f869d8f86ed1a77da07524253bd3dc45333a55133602527",
        "14a87406591407191f2037b0b7079f8a24d56fdcf5f5c8738554473cf1ed763b",
        "ba515ff06a6acaa3549122c01a100061e071f2e8d7a80383afcbbcf374d8f368",
        "e4959d97fad9d030c7a4209d4578f17be4e99ebdd308e099143ea4c73c293589",
    ):
        previous = {**current, "rules": writer}
        assert not matches_catalog_binding(previous, current)
        assert matches_catalog_binding(previous, current, guide_places_verified=True)
        for change in ({"public_only": 0}, {"version": 3.0}, {"public_only": True}, {"build_id": "other"},
                       {"database_sha256": "different"}, {"rules": "unknown"}, {"extra": 1}):
            assert not matches_catalog_binding({**previous, **change}, current, guide_places_verified=True)
            assert not matches_catalog_binding(previous, {**current, **change}, guide_places_verified=True)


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


@pytest.mark.parametrize(("guide", "stale"), [
    (False, None), (True, None), (True, "member"), (True, "hint"), (True, "owner"),
])
def test_legacy_catalogue_reuse_rejects_unbound_locations(prepared_repository, guide, stale):
    from contextlib import closing
    import json

    path = prepared_repository.database_path.with_name("catalog.sqlite3")
    with closing(sqlite3.connect(path)) as db, db:
        payload = json.loads(db.execute("SELECT payload FROM catalog_projection").fetchone()[0])
        payload["binding"]["rules"] = "e4959d97fad9d030c7a4209d4578f17be4e99ebdd308e099143ea4c73c293589"
        if stale == "member":
            db.execute("UPDATE member SET type='location' WHERE id='n1'")
        if stale == "hint":
            payload["metadata"]["article_disambiguation"] = {"n1": {"zh": "地名", "en": "Place"}}
        if stale == "owner":
            db.execute("UPDATE entity SET type='location' WHERE id='n1'")
        db.execute("UPDATE catalog_projection SET payload=?", (json.dumps(payload),))
    prepared_repository.is_mod_guide = guide
    with closing(CatalogService(prepared_repository)) as service:
        assert service.prepared is (guide and stale is None)


@pytest.mark.parametrize("mismatch", [None, "game", "dataset", "missing", "group", "member", "mixed", "hint"])
def test_guide_places_are_bound_to_owning_dataset_and_single_article(mismatch):
    from contextlib import closing

    from elden_rag.application.catalog_binding import guide_only_locations

    guide = "example-guide"
    key = "er:place:6815901" if mismatch == "game" else f"er:location:{guide}-shore"
    owner = "other-guide" if mismatch == "dataset" else guide
    metadata = {
        "article_disambiguation": {key: {"zh": "湖畔"}} if mismatch == "hint" else {},
        "article_types": {key: ["location", "item"] if mismatch == "mixed" else ["location"]},
        "member_ids": {key: [key, "other"] if mismatch == "group" else [key]},
    }
    with closing(sqlite3.connect(":memory:")) as db:
        db.execute("CREATE TABLE entity(id TEXT PRIMARY KEY, type TEXT)")
        db.execute("CREATE TABLE member(id TEXT PRIMARY KEY, type TEXT, canonical_id TEXT)")
        db.execute("INSERT INTO entity VALUES (?, 'location')", (key,))
        if mismatch != "missing":
            db.execute("INSERT INTO member VALUES (?, 'location', ?)", (key, "other" if mismatch == "member" else key))
        assert not guide_only_locations(db, metadata, None)
        assert guide_only_locations(db, metadata, owner) is (mismatch is None)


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


def test_reviewed_catalog_removes_only_the_stale_hint_on_every_reader(prepared_repository, monkeypatch):
    from concurrent.futures import ThreadPoolExecutor
    from contextlib import closing
    import hashlib
    import json

    from elden_rag.application import catalog_binding

    repo = prepared_repository
    path = repo.database_path.with_name("catalog.sqlite3")
    key = "er:place:6815901"
    names = "地点\nplace\n别名"
    with closing(sqlite3.connect(path)) as db, db:
        payload = json.loads(db.execute("SELECT payload FROM catalog_projection").fetchone()[0])
        payload["binding"]["rules"] = catalog_binding._WRITER_RULES
        meta = payload["metadata"]
        meta["article_disambiguation"][key] = {"zh": "原分区", "en": "Old Region"}
        meta["member_ids"][key] = [key]
        meta["article_types"][key] = ["location"]
        meta["article_names"][key] = "地点"
        meta["article_names_en"][key] = "Place"
        db.execute("UPDATE catalog_projection SET payload=?", (json.dumps(payload),))
        db.execute("INSERT INTO member VALUES(?,?,?,?,?)", (key, key, "location", 0, "地点"))
        db.execute("INSERT INTO entity VALUES(?,?,?,?,?,?)",
                   (key, "地点", "location", 0, names + "\n原分区\nold region", 1))
    digest = hashlib.sha256(path.read_bytes()).hexdigest()
    monkeypatch.setattr(catalog_binding, "_REVIEWED_GAME_CATALOGS", {digest})

    def check(db):
        assert db.execute("SELECT names FROM entity WHERE id=?", (key,)).fetchone()[0] == names
        assert db.execute("PRAGMA query_only").fetchone()[0] == 1
        assert db.execute("SELECT names FROM main.entity WHERE id=?", (key,)).fetchone()[0] != names

    with closing(CatalogService(repo)) as catalog:
        assert catalog.prepared and key not in catalog.article_disambiguation
        check(catalog.db)
        check(catalog._conn_context()[0])
        with ThreadPoolExecutor(max_workers=1) as pool:
            pool.submit(lambda: check(catalog._conn_context()[0])).result()
    assert hashlib.sha256(path.read_bytes()).hexdigest() == digest
    repo.public_only = True
    with closing(CatalogService(repo)) as other:
        assert not other.prepared
    repo.public_only = False
    with closing(sqlite3.connect(path)) as db, db:
        db.execute("UPDATE entity SET names='changed' WHERE id='w1'")
    with closing(CatalogService(repo)) as changed:
        assert not changed.prepared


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


def test_exact_names_match_either_primary_language_but_not_aliases_or_substrings():
    from contextlib import closing

    class Bilingual(Repository):
        def iter_entities(self):
            yield {"entity_id": "w1", "entity_type": "weapon", "name_zh": "月剑", "name_en": "Moon Sword"}
            yield {"entity_id": "w2", "entity_type": "weapon", "name_zh": "明月剑", "name_en": "Full Moon Sword"}
            yield {"entity_id": "w3", "entity_type": "skill", "name_zh": "月剑", "name_en": "Lunar"}
            yield {"entity_id": "w4", "entity_type": "weapon", "name_zh": "月刃", "name_en": "MOON SWORD"}

        def aliases_for_entity(self, eid):
            return [{"alias": "Moon Sword"}] if eid == "w2" else []

    with closing(CatalogService(Bilingual())) as service:
        request = CatalogQuery(exact_names=[" 月剑 ", "Ｍoon   Sword"], limit=1)
        assert service.browse(request)["total"] == 3
        assert service.eligible_entity_ids(request) == {"w1", "w3", "w4"}
        request = request.model_copy(update={"types": ["weapon"], "query": "剑"})
        assert [row["id"] for row in service.browse(request)["items"]] == ["w1"]
        assert service.browse(CatalogQuery(exact_names=["Moon"]))["total"] == 0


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


@pytest.mark.parametrize("query", ["", "剑"])
def test_catalog_sorts_filtered_articles_before_slicing_with_stable_ties(query):
    from contextlib import closing

    class Bilingual(Repository):
        def iter_entities(self):
            for eid, zh, en in (("c", "乙剑", "AXE"), ("a", "甲剑", "Zebra"),
                                ("d", "丙剑", None), ("b", "乙剑", "axe")):
                yield {"entity_id": eid, "entity_type": "weapon", "name_zh": zh, "name_en": en}
            yield {"entity_id": "x", "entity_type": "skill", "name_zh": "剑", "name_en": "Ash"}

        def iter_detail_records(self):
            return iter(())

        def iter_acquisitions(self):
            return iter(())

    with closing(CatalogService(Bilingual())) as service:
        for order, ids in (("default", "dbca"), ("name_asc", "dbca"), ("name_desc", "abcd"),
                           ("name_en_asc", "bcad"), ("name_en_desc", "dabc")):
            pages = [service.browse(CatalogQuery(query=query, types=["weapon"], limit=1, offset=i, sort=order))
                     for i in range(5)]
            assert [r["id"] for p in pages for r in p["items"]] == list(ids)
            assert all(p["total"] == 4 and p["facets"] == pages[0]["facets"] for p in pages)
            assert pages[0]["type_counts"] == {"weapon": 4, "skill": 1}


def test_illustrations_filter_both_sql_and_in_memory_paths_before_paging_and_facet_counts():
    from contextlib import closing

    with closing(CatalogService(Repository())) as service:
        assert service.summary()["illustrated"] == 0
        assert not service.browse(CatalogQuery(illustrated=True))["items"]
        service.bind_illustrations({"w1", "n1"})
        assert service.summary()["illustrated"] == 2
        assert service.summary()["total"] == 3
        first = service.browse(CatalogQuery(limit=1))
        second = service.browse(CatalogQuery(limit=1, offset=1))
        tail = service.browse(CatalogQuery(limit=1, offset=2))
        assert [page["items"][0]["id"] for page in (first, second, tail)] == ["w1", "n1", "w2"]
        assert service.browse(CatalogQuery(sort="name_asc"))["items"][0]["id"] == "w2"
        for query in ("", "甲"):
            selected = CatalogQuery(illustrated=True, types=["weapon"], query=query)
            result = service.browse(selected)
            assert [item["id"] for item in result["items"]] == ["w1"]
            assert service.eligible_entity_ids(selected) == frozenset({"w1"})
            assert service.browse(selected.model_copy(update={"scope": "dlc"}))["total"] == 0
            assert {item["value"]: item["count"] for item in result["facets"]["regions"]} == {
                "Caelid": 1, "Limgrave": 1,
            }
        assert service.browse(CatalogQuery(illustrated=True, query="乙"))["total"] == 0
        with pytest.raises(ValueError, match="outside"):
            service.bind_illustrations({"other"})


def test_bound_guide_topics_combine_with_link_roles_names_and_ranked_filters():
    from contextlib import closing
    from types import SimpleNamespace

    class Guide(Repository):
        is_mod_guide = True

        def guide_links(self):
            return [SimpleNamespace(source_id="w1", target_id="w2", kind="default_skill")]

    def counts(result):
        return {f["value"]: f["count"] for f in result["facets"]["guide_roles"]}

    linked = {"default_art": 1, "bound_art": 1}
    with closing(CatalogService(Guide())) as service:
        assert counts(service.summary()) == linked
        service.bind_guide_topics({"w1": {"forms", "controls"}, "w2": {"controls"}, "n1": {"shop_stock"}})
        assert counts(service.summary()) == {**linked, "controls": 2, "forms": 1, "shop_stock": 1}
        for roles, expected in [
            (["controls", "forms"], {"w1", "w2"}),
            (["shop_stock", "default_art"], {"w1", "n1"}),
            (["smithing_budget"], set()),
            (["armor_set"], set()),
        ]:
            query = CatalogQuery(guide_roles=roles)
            assert {r["id"] for r in service.browse(query)["items"]} == expected
            assert service.eligible_entity_ids(query) == expected
        name = CatalogQuery(query="甲", name_only=True, guide_roles=["controls"])
        assert service.eligible_entity_ids(name) == {"w1"}
        assert [r["id"] for r in service.browse(name)["items"]] == ["w1"]
        assert counts(service.browse(name)) == {"default_art": 1, "controls": 1, "forms": 1}
        for invalid in ({"w1": {"bound_art"}}, {"w1": {"bad"}}, {"other": {"controls"}}):
            with pytest.raises(ValueError):
                service.bind_guide_topics(invalid)
        assert counts(service.summary())["controls"] == 2
        service.bind_guide_topics({"w2": {"combat_tips"}})
        assert counts(service.summary()) == {**linked, "combat_tips": 1}
    with closing(CatalogService(Repository())) as game:
        with pytest.raises(ValueError, match="unbound"):
            game.bind_guide_topics({"w1": {"controls"}})


def test_guide_method_tags_bind_once_for_browse_and_ranked_search_without_region_inference():
    from contextlib import closing

    class GuideRepository(Repository):
        def iter_acquisitions(self):
            return iter(())

    with closing(CatalogService(GuideRepository())) as service:
        assert service.browse(CatalogQuery())["facets"]["acquisition_types"] == []
        with pytest.raises(ValueError, match="unbound"):
            service.bind_guide_acquisitions({"other": ("merchant",)})
        service.bind_guide_acquisitions({"w1": ("merchant", "chest"), "w2": ("merchant",)})
        assert service.browse(CatalogQuery())["facets"]["acquisition_types"] == [
            {"value": "chest", "count": 1}, {"value": "merchant", "count": 2},
        ]
        for query in ("", "甲"):
            request = CatalogQuery(query=query, acquisition_types=["chest"])
            assert [i["id"] for i in service.browse(request)["items"]] == ["w1"]
            assert service.eligible_entity_ids(request) == {"w1"}
            region = request.model_copy(update={"regions": ["Caelid"]})
            assert service.browse(region)["total"] == 0
            assert not service.eligible_entity_ids(region)
        with pytest.raises(ValueError, match="override"):
            service.bind_guide_acquisitions({"w2": ("enemy_drop",)})
    with closing(CatalogService(Repository())) as game:
        with pytest.raises(ValueError, match="override"):
            game.bind_guide_acquisitions({"w2": ("merchant",)})


def test_guide_route_never_mixes_the_region_of_a_drop_with_its_vendor():
    from contextlib import closing

    class GuideRepository(Repository):
        def iter_acquisitions(self):
            return iter(())

    methods = {"w1": ("merchant", "enemy_drop"), "w2": ("merchant",)}
    with closing(CatalogService(GuideRepository())) as catalog:
        with pytest.raises(ValueError, match="reviewed acquisition path"):
            catalog.bind_guide_acquisitions(methods, regions={"w2": {"chest": "Limgrave"}})
        catalog.bind_guide_acquisitions(methods, regions={
            "w1": {"merchant": "Limgrave", "enemy_drop": "Caelid"},
        })
        assert catalog.summary()["facets"]["regions"] == [
            {"value": "Caelid", "count": 1}, {"value": "Limgrave", "count": 1},
        ]
        assert catalog.eligible_entity_ids(CatalogQuery(acquisition_types=["merchant"])) == {"w1", "w2"}
        for query in ("", "甲"):
            requested = CatalogQuery(query=query, acquisition_types=["merchant"], regions=["Caelid"])
            assert not catalog.eligible_entity_ids(requested)
            miss = catalog.browse(requested)
            assert miss["total"] == 0
            assert {r["value"]: r["count"] for r in miss["facets"]["regions"]} == {"Caelid": 0, "Limgrave": 1}
            same_route = requested.model_copy(update={"acquisition_types": ["enemy_drop"]})
            assert [row["id"] for row in catalog.browse(same_route)["items"]] == ["w1"]
            assert catalog.eligible_entity_ids(same_route) == {"w1"}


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


def test_category_counts_use_whole_dataset_and_deduplicate_articles():
    from contextlib import closing

    class SharedRoles(Repository):
        def iter_entities(self):
            yield from super().iter_entities()
            for kind in ('creature', 'boss', 'character'):
                yield {'entity_id': kind, 'name_zh': '同一人物', 'entity_type': kind, 'identity_id': 'queen'}
            yield {'entity_id': 'arrow', 'name_zh': '箭', 'entity_type': 'weapon', 'subcategory': 'arrow'}

    with closing(CatalogService(SharedRoles())) as service:
        empty = service.browse(CatalogQuery(types=['armor'], scope='dlc', query='none', limit=1, offset=2))
        assert empty['total'] == 0
        counts = empty['category_counts']
        assert counts == {
            'all': 5, 'classes': 0, 'weapons': 3, 'armor': 0, 'talismans': 0,
            'arts': 0, 'spells': 0, 'spirits': 0, 'characters': 2,
            'creatures': 1, 'locations': 0, 'items': 0, 'mechanics': 0,
        }
        counts['all'] = 0
        result = service.browse(CatalogQuery(types=['creature', 'boss']))
        assert result['category_counts']['all'] == 5
        assert result['category_counts']['creatures'] == result['total'] == 1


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


@pytest.mark.parametrize("interrupt", [KeyboardInterrupt, SystemExit, RuntimeError, ValueError])
def test_prepared_handle_is_owned_until_catalog_adopts_it(prepared_repository, monkeypatch, interrupt):
    from contextlib import closing

    opened = []
    connect = sqlite3.connect
    failure = interrupt("before adoption")

    class Reader(sqlite3.Connection):
        closes = 0

        def close(self):
            self.closes += 1
            super().close()

    def track(*args, **kwargs):
        opened.append(connect(*args, factory=Reader, **kwargs))
        return opened[-1]

    def fail_binding(self):
        raise failure

    with monkeypatch.context() as patch:
        patch.setattr(sqlite3, "connect", track)
        patch.setattr(CatalogService, "_projection_binding", fail_binding)
        if interrupt is ValueError:
            with closing(CatalogService(prepared_repository)) as catalog:
                assert len(opened) == 2 and not catalog.prepared
                assert catalog.db is opened[1] and opened[0].closes == 1
                assert catalog.db.execute("SELECT 1").fetchone()[0] == 1
        else:
            with pytest.raises(interrupt) as caught:
                CatalogService(prepared_repository)
            assert caught.value is failure and len(opened) == 1
    for db in opened:
        assert db.closes == 1
        with pytest.raises(sqlite3.ProgrammingError, match="closed"):
            db.execute("SELECT 1")
    with closing(CatalogService(prepared_repository)) as reopened:
        assert reopened.prepared and reopened.db.execute("PRAGMA query_only").fetchone()[0] == 1


@pytest.mark.parametrize("adopted", [False, True])
def test_catalog_init_preserves_interruption_and_close_failure(prepared_repository, monkeypatch, adopted):
    connect = sqlite3.connect
    failure = KeyboardInterrupt("interrupted")
    cleanup = sqlite3.OperationalError("close")
    closed = []

    class Reader(sqlite3.Connection):
        def close(self):
            super().close()
            closed.append(self)
            raise cleanup

    def fail(self):
        raise failure

    monkeypatch.setattr(sqlite3, "connect", lambda *a, **kw: connect(*a, factory=Reader, **kw))
    monkeypatch.setattr(CatalogService, "_load_memory_facet_index" if adopted else "_projection_binding", fail)
    with pytest.raises(KeyboardInterrupt) as caught:
        CatalogService(prepared_repository)
    assert caught.value is failure and len(closed) == 1
    assert caught.value.__cause__.exceptions == (cleanup,)
    with pytest.raises(sqlite3.ProgrammingError, match="closed"):
        closed[0].execute("SELECT 1")


@pytest.mark.parametrize("stage", ["append", "publish"])
def test_catalog_reader_registration_interruption_can_retry(prepared_repository, stage):
    from contextlib import closing

    captured = []

    class Registry(list):
        def append(self, conn):
            super().append(conn)
            if stage == "append":
                captured.append(conn)
                raise KeyboardInterrupt

    class Publishing:
        def __setattr__(self, key, value):
            super().__setattr__(key, value)
            captured.append(value)
            raise KeyboardInterrupt

    with closing(CatalogService(prepared_repository)) as catalog:
        local = catalog._thread_local
        catalog._thread_conns = Registry()
        if stage == "publish":
            catalog._thread_local = Publishing()
        with pytest.raises(KeyboardInterrupt):
            catalog._conn_context()
        assert catalog._thread_conns == [] and not hasattr(catalog._thread_local, "conn")
        with pytest.raises(sqlite3.ProgrammingError, match="closed"):
            captured[0].execute("SELECT 1")
        catalog._thread_local = local
        catalog._thread_conns = []
        reader, _ = catalog._conn_context()
        assert reader is not captured[0] and reader.execute("SELECT 1").fetchone()[0] == 1
    with pytest.raises(sqlite3.ProgrammingError, match="closed"):
        reader.execute("SELECT 1")


def test_catalog_close_attempts_every_registered_reader_and_main_handle(prepared_repository):
    from unittest.mock import Mock

    catalog = CatalogService(prepared_repository)
    primary = sqlite3.OperationalError("reader")
    secondary = KeyboardInterrupt("another reader")
    readers = [Mock(), Mock(), Mock()]
    readers[0].close.side_effect, readers[1].close.side_effect = primary, secondary
    catalog._thread_conns.extend(readers)
    with pytest.raises(sqlite3.OperationalError) as caught:
        catalog.close()
    assert caught.value is primary and primary.__cause__.exceptions == (secondary,)
    catalog.close()
    for reader in readers:
        reader.close.assert_called_once_with()
    with pytest.raises(sqlite3.ProgrammingError, match="closed"):
        catalog.db.execute("SELECT 1")


@pytest.mark.parametrize("stage", ["descriptor", "replace"])
def test_catalog_projection_interruption_leaves_previous_file_intact(prepared_repository, monkeypatch, stage):
    from contextlib import closing
    import os

    path = prepared_repository.database_path.with_name("catalog.sqlite3")
    before = path.read_bytes()
    close = os.close

    def interrupt(*args):
        if stage == "descriptor":
            close(*args)
        raise KeyboardInterrupt

    with closing(CatalogService(prepared_repository, use_prepared=False)) as writer:
        with monkeypatch.context() as patch:
            patch.setattr(os, "close" if stage == "descriptor" else "replace", interrupt)
            with pytest.raises(KeyboardInterrupt):
                writer.write_projection()
        assert not list(path.parent.glob(".catalog-*.sqlite3"))
        assert path.read_bytes() == before
        assert writer.write_projection() == path
    with closing(CatalogService(prepared_repository)) as reopened:
        assert reopened.prepared


@pytest.mark.parametrize("stage", ["insert", "commit", "close", "replace"])
@pytest.mark.parametrize("unlink_fails", [False, True])
def test_projection_write_keeps_primary_failure_and_all_cleanup_causes(
    prepared_repository, monkeypatch, stage, unlink_fails,
):
    from contextlib import closing
    import os
    from pathlib import Path

    path = prepared_repository.database_path.with_name("catalog.sqlite3")
    before = path.read_bytes()
    connect, unlink = sqlite3.connect, Path.unlink
    primary = KeyboardInterrupt(stage) if stage == "insert" else sqlite3.OperationalError(stage)
    original = ValueError("original cause")
    primary.__cause__ = original
    close_error, unlink_error = OSError("closing"), OSError("unlink after removal")
    closed, removed, replaced = [], [], []

    class Destination(sqlite3.Connection):
        def execute(self, sql, *args, **kwargs):
            if stage == "insert" and "INSERT INTO catalog_projection" in sql:
                raise primary
            return super().execute(sql, *args, **kwargs)

        def commit(self):
            if stage == "commit":
                raise primary
            return super().commit()

        def close(self):
            super().close()
            closed.append(self)
            if stage in ("insert", "commit"):
                raise close_error
            if stage == "close":
                raise primary

    def fail_replace(source, target):
        replaced.append(target)
        raise primary

    def remove(temporary, **kwargs):
        assert temporary.parent == path.parent and temporary.name.startswith(".catalog-")
        removed.append(temporary)
        unlink(temporary, **kwargs)
        if unlink_fails:
            raise unlink_error

    def causes(error):
        if isinstance(error, BaseExceptionGroup):
            for item in error.exceptions:
                yield from causes(item)
        else:
            yield error

    with closing(CatalogService(prepared_repository, use_prepared=False)) as writer:
        with monkeypatch.context() as patch:
            patch.setattr(sqlite3, "connect", lambda *a, **kw: connect(*a, factory=Destination, **kw))
            patch.setattr(os, "replace", fail_replace)
            patch.setattr(Path, "unlink", remove)
            with pytest.raises(type(primary)) as caught:
                writer.write_projection()
        expected = [original]
        if stage in ("insert", "commit"):
            expected.append(close_error)
        if unlink_fails:
            expected.append(unlink_error)
        assert caught.value is primary and list(causes(primary.__cause__)) == expected
        assert len(closed) == len(removed) == 1 and not removed[0].exists()
        assert replaced == ([path] if stage == "replace" else [])
        assert path.read_bytes() == before
        with pytest.raises(sqlite3.ProgrammingError, match="closed"):
            closed[0].execute("SELECT 1")
        assert writer.write_projection() == path
    with closing(CatalogService(prepared_repository)) as reopened:
        assert reopened.prepared
