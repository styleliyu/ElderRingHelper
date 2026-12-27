"""Synthetic contract for member-accurate local provider navigation."""
from __future__ import annotations

from contextlib import closing
import json
import sqlite3
from types import SimpleNamespace

from fastapi.testclient import TestClient
import pytest

from elden_rag.application.catalog import CatalogService
from elden_rag.application.facade import KnowledgeFacade
from elden_rag.config import Profile
from elden_rag.interfaces.api import create_app
from elden_rag.storage import DetailReadOnlyRepository


pytestmark = pytest.mark.synthetic_contract
PROVIDER, FORM, BOSS, SELLER = ("er:npc:10", "er:npc:11", "er:npc:12", "er:npc:13")
ITEM, VARIANT, OTHER, PLACE = ("er:weapon:1", "er:weapon:2", "er:goods:3", "er:place:4")
DROP = f"p10-enemy:{PROVIDER}:701:1:{VARIANT}"
SOURCE = {
    "source_id": "local_regulation", "kind": "fact", "path": "private-record/never-return", "revision": "r1",
    "captured_at": "2026-01-01", "game_version": "1.17.1", "license": "local test", "usage_restrictions": "local",
}


def _insert(db, aid, member, actor, method, *, location=None, refs=None, conditions=None):
    record = "enemy_drops.tsv:1" if aid.startswith("p10-enemy:") else "fixture:" + aid
    db.execute("""INSERT INTO acquisitions VALUES (?,'detail',?,?,?,?,?,NULL,NULL,'701',?,
               '["npc_param:71"]','pending_region',?)""",
               (aid, member, method, actor, location, json.dumps(conditions), record,
                json.dumps([SOURCE] if refs is None else refs)))


def _data(db):
    db.row_factory = sqlite3.Row
    db.executescript("""
        CREATE TABLE entities(entity_id PRIMARY KEY,build_id,entity_type,subcategory,name_zh,
                              name_zh_normalized,name_en_normalized);
        CREATE TABLE entry_enrichments(entity_id,build_id,kind,visibility,section_json);
        CREATE TABLE acquisitions(acquisition_id PRIMARY KEY,build_id,entity_id,acquisition_type,source_entity_id,
            location,requirements_json,prerequisites_json,earliest_stage,local_param_row_id,source_record_id,
            source_tags_json,verification_status,source_refs_json);
        CREATE TABLE sources(build_id,source_id,kind,path,revision,captured_at,game_version,license,
                             usage_restrictions,dataset);
        CREATE TABLE creature_drop_relations(build_id,creature_entity_id,relation,npc_param_ids_json,source_refs_json);
    """)
    db.executemany("INSERT INTO entities VALUES (?,'detail',?,NULL,?,NULL,NULL)", [
        (PROVIDER, "creature", "守卫"), (FORM, "creature", "守卫"), (BOSS, "boss", "首领"),
        (SELLER, "character", "商人"), (ITEM, "weapon", "武器"), (VARIANT, "weapon", "武器"),
        (OTHER, "item", "物品"), (PLACE, "location", "守卫"),
    ])
    db.execute("""INSERT INTO sources VALUES ('detail',:source_id,:kind,:path,:revision,:captured_at,
               :game_version,:license,:usage_restrictions,NULL)""", SOURCE)
    db.execute("INSERT INTO creature_drop_relations VALUES ('detail',?,'may_drop','[\"71\"]',?)",
               (PROVIDER, json.dumps([SOURCE])))
    _insert(db, DROP, VARIANT, PROVIDER, "enemy_drop", location="Road")
    _insert(db, "drop-2", ITEM, FORM, "enemy_drop")
    _insert(db, "drop-3", OTHER, FORM, "enemy_drop")
    _insert(db, "trade", OTHER, PROVIDER, "merchant", conditions=[{"summary_zh": "仅供测试"}])
    _insert(db, "sale", VARIANT, SELLER, "merchant")
    _insert(db, "reward", OTHER, BOSS, "boss_reward")
    _insert(db, "unowned", ITEM, None, "enemy_drop", location="守卫")
    _insert(db, "location-only", ITEM, PLACE, "merchant")
    for kind in ("quest_reward", "pickup", "unknown", "chest", "crafting", "remembrance_exchange"):
        _insert(db, "other-" + kind, ITEM, PROVIDER, kind)


@pytest.fixture
def mounted(tmp_path, monkeypatch):
    monkeypatch.delenv("ELDEN_RAG_PUBLIC_BASE_URL", raising=False)
    monkeypatch.delenv("ELDEN_RAG_DATASETS_CONFIG", raising=False)
    pins = tmp_path / "config/rag/catalog-release.json"
    pins.parent.mkdir(parents=True)
    spec = {"detail": ["detail", "a" * 64], "rag": ["rag", "b" * 64]}
    pins.write_text(json.dumps({"player-v5": {"eldenring": spec, "convergence": spec}}), encoding="utf-8")
    app = create_app(facade=KnowledgeFacade(), detail_enabled=True, mcp_enabled=False, project_root=tmp_path)
    state = app.state
    state.dataset_choices = lambda _: [
        {"id": key, "available": True, "capabilities": {}} for key in ("eldenring", "convergence")
    ]
    repo = object.__new__(DetailReadOnlyRepository)
    repo._current_manifest = {
        "active_build_id": "detail", "database_sha256": spec["detail"][1],
        "rag_baseline": {"build_id": "rag", "database_sha256": spec["rag"][1]},
        "options": {"detail_game_version": "1.17.1", "entry_content": {
            "version": "entry-content-build-v1", "enrichments": "c" * 64,
        }},
    }
    repo._closed = repo.public_only = repo.is_mod_guide = repo._overlay_mode = False
    repo.verified_database_identity = (1, 2, 3, 4)
    rag = SimpleNamespace(build_id="rag", manifest={"database_sha256": spec["rag"][1]},
                          public_only=False, is_mod_guide=False, verified_database_identity=(5, 6, 7, 8))
    state.search_service = SimpleNamespace(repository=rag, profile=Profile.LOCAL_FULL, serving_dataset_id="eldenring")
    state.detail_projection_service = SimpleNamespace(
        repository=repo, profile=Profile.LOCAL_FULL, serving_dataset_id="eldenring",
    )
    state.detail_diagnostics = {"status": "ready"}
    catalog = state.catalog_service = object.__new__(CatalogService)
    catalog.build_id, catalog.repository = repo.build_id, repo
    catalog.article_names = {ITEM: "武器", OTHER: "物品", PROVIDER: "守卫", BOSS: "首领", SELLER: "商人", PLACE: "守卫"}
    catalog.article_names_en = {ITEM: "Weapon"}
    catalog.article_types = {
        PROVIDER: ["creature"], BOSS: ["boss", "creature"], SELLER: ["character"],
        ITEM: ["weapon"], OTHER: ["item"], PLACE: ["location"],
    }
    catalog.member_ids = {**{k: (k,) for k in catalog.article_names}, ITEM: (ITEM, VARIANT), PROVIDER: (PROVIDER, FORM)}
    catalog._all_entity_ids = frozenset(catalog.article_names)
    catalog._canonical_by_member = {member: cid for cid, ids in catalog.member_ids.items() for member in ids}
    catalog._member_dlc = {key: 0 for key in catalog._canonical_by_member}
    catalog.region_labels = catalog.faction_labels = {}
    with closing(sqlite3.connect(":memory:", check_same_thread=False)) as db:
        _data(db)
        repo._connection = db
        repo.iter_acquisitions = lambda: (
            repo._decode_row("acquisitions", row) for row in db.execute("SELECT * FROM acquisitions")
        )
        with TestClient(app, base_url="http://localhost", client=("127.0.0.1", 12345)) as client:
            yield client, db, state


def _path(actor):
    return f"/v1/entries/{actor}/provided-items"


def _read(client, actor=PROVIDER, *, headers=None, **params):
    response = client.get(_path(actor), params=params, headers=headers)
    assert response.status_code == 200, response.text
    assert response.headers["cache-control"] == "private, no-store"
    return response.json()


def _ids(result):
    return {record["acquisition_id"] for item in result["items"] for record in item["acquisitions"]}


def _capabilities(client, **kwargs):
    picker = client.get("/v1/datasets?include_unavailable=true", **kwargs).json()
    return [item["capabilities"]["provided_items"] for item in picker["datasets"]]


def test_article_paging_keeps_all_exact_acquisitions_and_reuses_the_shared_map(mounted):
    client, db, state = mounted
    assert _capabilities(client) == [True, False]
    response = client.get("/v1/map/routes", params={"acquisition_id": DROP})
    assert response.json()["items"][0]["member_id"] == VARIANT
    state.catalog_service.repository.iter_acquisitions = lambda: pytest.fail("full scan after warm map")
    queries = []
    db.set_trace_callback(queries.append)
    first = _read(client, limit=1)
    assert (first["dataset_id"], first["build_id"], first["entity_id"]) == ("eldenring", "detail", PROVIDER)
    assert (first["availability"], first["total"], first["record_total"]) == ("available", 2, 4)
    assert first["methods"] == {"enemy_drop": 2, "merchant": 1}
    assert _ids(first) == {"trade", "drop-3"}
    assert first["items"][0]["name_en"] is None
    assert first["items"][0]["acquisitions"][1]["has_conditions"] is True
    assert first["next_cursor"]
    second = _read(client, limit=1, cursor=first["next_cursor"])
    assert second["next_cursor"] is None and second["total"] == 2 and second["record_total"] == 4
    item, = second["items"]
    assert (item["entity_id"], item["name"], item["name_en"], item["entity_type"]) == (ITEM, "武器", "Weapon", "weapon")
    assert item["acquisitions"] == [
        {"acquisition_id": DROP, "member_id": VARIANT, "source_member_id": PROVIDER, "method": "enemy_drop",
         "has_conditions": None, "location": "Road", "location_zh": None},
        {"acquisition_id": "drop-2", "member_id": ITEM, "source_member_id": FORM, "method": "enemy_drop",
         "has_conditions": None, "location": None, "location_zh": None},
    ]
    assert "never-return" not in json.dumps(second) and "source_refs" not in json.dumps(second)
    assert sum("FROM creature_drop_relations" in query for query in queries) == 1
    assert all("acquisition_id IN" in query for query in queries if "FROM acquisitions" in query)


def test_filter_and_member_scope_keep_source_and_item_forms_separate(mounted):
    client, _, _ = mounted
    assert _ids(_read(client, FORM)) == {"drop-2", "drop-3"}
    assert _ids(_read(client, SELLER)) == {"sale"}
    assert _ids(_read(client, BOSS)) == {"reward"}
    assert _read(client, PLACE)["availability"] == "not_applicable"
    assert _read(client, ITEM)["availability"] == "not_applicable"
    assert client.get(_path("missing")).status_code == 404
    sale = _read(client, method="merchant")
    assert (sale["total"], sale["record_total"], _ids(sale)) == (1, 1, {"trade"})
    assert sale["methods"] == {"enemy_drop": 2, "merchant": 1}
    empty = _read(client, method="boss_reward")
    assert empty["availability"] == "empty" and empty["items"] == [] and empty["methods"] == sale["methods"]


@pytest.mark.parametrize("query", [
    "method=quest_reward", "method=pickup", "method=enemy_drop&method=merchant", "limit=0", "limit=51",
    "limit=1&limit=2", "dataset=other", "cursor=", "cursor=bad", "acquisition_id=not-allowed",
])
def test_bad_query_is_rejected(mounted, query):
    assert mounted[0].get(_path(PROVIDER) + "?" + query).status_code == 422


def test_cursor_cannot_change_method_source_or_visible_records_within_one_article(mounted):
    client, _, state = mounted
    cursor = _read(client, limit=1)["next_cursor"]
    assert client.get(_path(PROVIDER), params={"cursor": cursor, "method": "merchant"}).status_code == 409
    assert client.get(_path(FORM), params={"cursor": cursor}).status_code == 409
    assert client.get(_path(PROVIDER), params={"cursor": cursor + "!"}).status_code == 422
    state.catalog_service.member_ids[ITEM] = (ITEM,)
    assert client.get(_path(PROVIDER), params={"cursor": cursor}).status_code == 409


def test_method_must_match_the_proven_provider_role_and_member_kind(mounted):
    client, db, _ = mounted
    _insert(db, "merchant-boss", ITEM, BOSS, "merchant")
    _insert(db, "seller-drop", ITEM, SELLER, "enemy_drop")
    _insert(db, "seller-reward", OTHER, SELLER, "boss_reward")
    _insert(db, "unresolved-owner", ITEM, None, "merchant", location="商人")
    _insert(db, "wrong-target", PROVIDER, SELLER, "merchant")
    assert _ids(_read(client, SELLER)) == {"sale"}
    assert _ids(_read(client, BOSS)) == {"reward"}


@pytest.mark.parametrize("change", [
    {"withdrawn": True}, {"revoked": True}, {"reviewed": False}, {"uses": ["public"]},
    {"game_version": "other"}, {"source_id": "unapproved"}, {"license": ""}, {"kind": "opinion"},
])
def test_uncleared_facts_and_cross_version_sources_are_not_provider_evidence(mounted, change):
    client, db, _ = mounted
    db.execute("UPDATE acquisitions SET source_refs_json=? WHERE acquisition_id='sale'",
               (json.dumps([{**SOURCE, **change}]),))
    assert _read(client, SELLER)["availability"] == "empty"


@pytest.mark.parametrize("headers", [
    {"Host": "other.example"}, {"Origin": "https://other.example"}, {"Sec-Fetch-Site": "cross-site"},
    {"X-Forwarded-For": "127.0.0.1"}, {"Via": "proxy"},
])
def test_local_permission_precedes_even_a_warm_index_and_unknown_entry(mounted, headers):
    client, db, _ = mounted
    assert _read(client)["total"] == 2
    queries = []
    db.set_trace_callback(queries.append)
    assert _capabilities(client, headers=headers) == [False, False]
    for actor in (PROVIDER, "missing"):
        blocked = _read(client, actor, headers=headers)
        assert blocked["availability"] == "no_data" and not blocked["items"] and not blocked["methods"]
    assert not queries


@pytest.mark.parametrize("change", [
    "public", "guide", "overlay", "production", "closed", "unverified", "database", "baseline",
    "content", "game", "wrong_dataset", "catalog", "reader",
])
def test_unavailable_library_cannot_load_map_or_evidence(mounted, monkeypatch, change):
    client, db, state = mounted
    repo = state.detail_projection_service.repository
    meta = repo._current_manifest
    if change == "public":
        repo.public_only = True
    elif change == "guide":
        repo.is_mod_guide = True
    elif change == "overlay":
        repo._overlay_mode = True
    elif change == "production":
        monkeypatch.setenv("ELDEN_RAG_PUBLIC_BASE_URL", "https://public.example")
    elif change == "closed":
        repo._closed = True
    elif change == "unverified":
        repo.verified_database_identity = None
    elif change == "database":
        meta["database_sha256"] = "d" * 64
    elif change == "baseline":
        meta["rag_baseline"]["build_id"] = "other"
    elif change == "content":
        meta["options"]["entry_content"].pop("enrichments")
    elif change == "game":
        meta["options"]["detail_game_version"] = "other"
    elif change == "wrong_dataset":
        state.dataset_id = "convergence"
        state.search_service.serving_dataset_id = state.detail_projection_service.serving_dataset_id = state.dataset_id
    elif change == "catalog":
        state.catalog_service.build_id = "other"
    else:
        state.map_reader = None
    queries = []
    db.set_trace_callback(queries.append)
    assert _capabilities(client) == [False, False]
    assert _read(client)["availability"] == "no_data"
    assert not queries


@pytest.mark.parametrize("statement", [
    "UPDATE acquisitions SET build_id='other' WHERE acquisition_id=?",
    "UPDATE acquisitions SET verification_status='withdrawn' WHERE acquisition_id=?",
    "UPDATE acquisitions SET local_param_row_id='702' WHERE acquisition_id=?",
    "UPDATE acquisitions SET source_record_id='shop_rows.tsv:1' WHERE acquisition_id=?",
    "UPDATE acquisitions SET source_entity_id='er:npc:11' WHERE acquisition_id=?",
    "UPDATE acquisitions SET entity_id='er:weapon:1' WHERE acquisition_id=?",
    "UPDATE acquisitions SET acquisition_type='merchant' WHERE acquisition_id=?",
    "UPDATE acquisitions SET source_tags_json='[]' WHERE acquisition_id=?",
    """UPDATE acquisitions SET source_tags_json='["npc_param:71","npc_param:72"]' WHERE acquisition_id=?""",
    "UPDATE acquisitions SET source_refs_json='[]' WHERE acquisition_id=?",
    "UPDATE acquisitions SET source_refs_json=replace(source_refs_json,'r1','r2') WHERE acquisition_id=?",
    "UPDATE acquisitions SET source_refs_json=replace(source_refs_json,'fact','opinion') WHERE acquisition_id=?",
])
def test_warm_route_cannot_be_reassigned_to_a_different_record(mounted, statement):
    client, db, _ = mounted
    assert DROP in _ids(_read(client))
    db.execute(statement, (DROP,))
    assert _ids(_read(client)) == {"drop-2", "drop-3", "trade"}


@pytest.mark.parametrize("statement", [
    "UPDATE creature_drop_relations SET build_id='other'",
    "UPDATE creature_drop_relations SET source_refs_json='[]'",
    "UPDATE creature_drop_relations SET npc_param_ids_json='[]'",
    "INSERT INTO creature_drop_relations SELECT build_id,'er:npc:11',relation,npc_param_ids_json,source_refs_json "
    "FROM creature_drop_relations",
    "UPDATE entities SET entity_type='location' WHERE entity_id='er:weapon:2'",
    "UPDATE entities SET build_id='other' WHERE entity_id='er:weapon:2'",
    "UPDATE entities SET entity_type='boss' WHERE entity_id='er:npc:10'",
    "DELETE FROM entities WHERE entity_id='er:npc:10'",
    "UPDATE sources SET build_id='other'",
    "UPDATE sources SET revision='different'",
    "UPDATE sources SET usage_restrictions='withdrawn'",
])
def test_mismatched_owner_source_or_item_never_yields_a_drop(mounted, statement):
    client, db, _ = mounted
    db.execute(statement)
    assert DROP not in _ids(_read(client))


def test_hidden_or_ambiguous_catalog_members_are_rechecked_on_warm_reads(mounted):
    client, _, state = mounted
    catalog = state.catalog_service
    assert _read(client)["record_total"] == 4
    catalog.member_ids[PROVIDER] = (PROVIDER,)
    assert _ids(_read(client)) == {DROP, "trade"}
    assert not _ids(_read(client, FORM))
    catalog.member_ids[ITEM] = (ITEM,)
    assert _ids(_read(client)) == {"trade"}
    catalog.article_types[OTHER] = ["item", "location"]
    assert not _ids(_read(client))
    catalog.article_types[OTHER] = ["item"]
    catalog.article_names.pop(OTHER)
    assert not _ids(_read(client))
    catalog.article_names.pop(PROVIDER)
    assert client.get(_path(PROVIDER)).status_code == 404


def test_reopened_database_does_not_borrow_registered_sources(mounted):
    client, db, state = mounted
    assert _read(client)["total"] == 2
    db.execute("DELETE FROM sources")
    state.catalog_service.repository.verified_database_identity = (9, 8, 7, 6)
    result = _read(client)
    assert result["availability"] == "empty" and not result["methods"] and not result["record_total"]


def test_failed_storage_and_private_location_never_echo_the_underlying_payload(mounted):
    client, db, _ = mounted
    db.execute("UPDATE acquisitions SET location='file:///private/never-return' WHERE acquisition_id=?", (DROP,))
    db.execute("UPDATE acquisitions SET location='<private>' WHERE acquisition_id='drop-2'")
    result = _read(client)
    assert DROP in _ids(result) and "never-return" not in json.dumps(result) and "<private>" not in json.dumps(result)
    db.execute("DROP TABLE acquisitions")
    response = client.get(_path(PROVIDER))
    assert response.status_code == 503 and "acquisitions" not in response.text
