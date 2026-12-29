"""Place links use the local article's named, same-edition source records."""
from collections import Counter
from contextlib import closing
import json
import os
from pathlib import Path
import sqlite3
from types import SimpleNamespace
from unittest.mock import Mock

from fastapi.testclient import TestClient
import pytest

from elden_rag.application.catalog import CatalogService
from elden_rag.application.entry_detail_service import EntryDetailService
from elden_rag.application.facade import KnowledgeFacade
from elden_rag.application.place_variants import attach_place_variants, place_role_hint, verified_place_members
from elden_rag.application.search_service import SearchService
from elden_rag.config import Profile
from elden_rag.domain.entry_detail import EntryDetail
from elden_rag.evaluation.catalog_release import expectations
from elden_rag.interfaces.api import create_app
from elden_rag.interfaces.public_detail import public_detail
from elden_rag.storage import DetailReadOnlyRepository
from elden_rag.storage.map_grace_snapshot import _digest


AREA, SITE, MARK = "er:place:10", "er:place:20", "er:place:30"
PAIR = [{"entity_id": AREA, "kind": "region"}, {"entity_id": SITE, "kind": "grace"}]


def _record(db, rid="1", *, point=False, name="Vale", **values):
    kind = "map_point" if point else "grace"
    label = f"Dungeon - {name}" if point else f"[{name}] {name}"
    payload = {"text_ids": [30]} if point else {"subcategory_id": 10, "text_id": 20, "is_warp_destination": True}
    payload.update(disabled=False)
    payload.update(values)
    key = f"er:{kind}:{rid}"
    ref = {"source_id": "local_regulation", "visibility": "local_only", "game_version": "1.17.1",
           "table": "WorldMapPointParam" if point else "BonfireWarpParam", "record_id": rid}
    digest = _digest(dict(entity_key=key, entity_kind=kind, authoritative_id=rid, name_en=label, payload=payload))
    db.execute("INSERT INTO structured_entities VALUES(?,?,?,?,?,?,?,?,?)",
               (key, kind, rid, label, json.dumps(payload), json.dumps([ref]), digest, "detail", "local_only"))


@pytest.fixture
def places():
    db = sqlite3.connect(":memory:", check_same_thread=False)
    db.execute("""CREATE TABLE structured_entities(entity_key,entity_kind,authoritative_id,name_en,
                  payload_json,source_refs_json,content_hash,build_id,visibility)""")
    _record(db)
    members = {m: {"entity_id": m, "build_id": "detail", "entity_type": "location",
                   "name_zh": "山谷", "name_en": "Vale", "identity_id": "same", "identity_primary": m == AREA, "is_dlc": False,
                   "game_id": "Place:" + m.split(":")[-1], "verification_status": "verified_by_game_id"}
               for m in (AREA, SITE, MARK)}
    geo = {"kind": "geography", "availability": "partial",
           "source_refs": [{"source_id": "local_original_game_geography", "game_version": "1.17.1"}],
           "data": {"links": [{"entity_id": "er:place:40", "name": "山口", "relation": "contains"}]}}
    repo = SimpleNamespace(
        build_id="detail", public_only=False, is_mod_guide=False, verified_database_identity=(1, 2, 3, 4),
        _ro_conn=lambda: db, get_entities_many=lambda _: members, iter_acquisitions=lambda: (),
        enrichments_for_entity=lambda _: (geo,),
        manifest={"database_sha256": "a" * 64, "rag_baseline": {"build_id": "rag", "database_sha256": "b" * 64},
                  "options": {"detail_game_version": "1.17.1", "entry_content": {
                      "version": "entry-content-build-v1", "enrichments": "c" * 64}}},
    )
    catalog = SimpleNamespace(
        build_id="detail", repository=repo, member_ids={AREA: tuple(members)},
        article_names={AREA: "山谷"}, article_names_en={AREA: "Vale"}, article_types={AREA: ["location"]},
        _primary_names={"山谷": {AREA}, "vale": {AREA}},
        _named_articles=lambda names: CatalogService._named_articles(catalog, names),
        article_for_member=lambda m: AREA if m in members else None,
        article_disambiguation={AREA: {"zh": "区域", "en": "Area"}, SITE: {"zh": "赐福", "en": "Site of Grace"},
                                MARK: {"zh": "地图地标", "en": "Landmark"}},
    )
    yield catalog, members, db
    db.close()


@pytest.fixture
def independent(places):
    catalog, members, db = places
    for member in members:
        members[member].update(identity_id=None, identity_primary=False, subcategory="place_name")
    members[SITE]["name_zh"] = "山谷（宁姆格福）"
    members[MARK]["name_zh"] = "山谷（湖之利耶尼亚）"
    catalog.member_ids = {m: (m,) for m in members}
    catalog.article_for_member = lambda m: m if m in members else None
    catalog.article_types = {m: ["location"] for m in members}
    catalog.article_names = dict.fromkeys(members, "山谷")
    catalog.article_names_en = dict.fromkeys(members, "Vale")
    catalog._primary_names = {"山谷": set(members), "vale": set(members)}
    catalog.article_disambiguation = {
        SITE: {"zh": "宁姆格福", "en": "Limgrave"},
        MARK: {"zh": "湖之利耶尼亚 · 赐福 · 近「山口」", "en": "Liurnia · Site of Grace · Near Pass"},
    }
    _record(db, "2", text_id=30)
    return catalog, members, db


def _view(member):
    return EntryDetail(
        build_id="detail", profile="local-full",
        entry={"entity_id": member, "entity_type": "location", "detail_kind": "location",
               "subcategory": "place_name", "name_zh": "山谷", "name_en": "Vale", "identity_id": "same"},
        sections=[{"kind": "overview", "availability": "no_data", "context": {}}],
        links={"self": "detail", "legacy_entity": "legacy"},
    )


@pytest.mark.synthetic_contract
def test_two_way_links_require_evidence_for_each_member_including_the_current_one(places):
    catalog, _, db = places
    for member in (AREA, SITE):
        view = _view(member)
        assert attach_place_variants(view, catalog).model_dump(mode="json")["place_variants"] == PAIR
        assert "place_variants" not in view.model_dump()
    assert attach_place_variants(_view(MARK), catalog).place_variants is None
    assert verified_place_members(catalog, "山谷", "landmark") == ()
    _record(db, "2", point=True)
    assert verified_place_members(catalog, "山谷", "landmark") == (MARK,)
    assert attach_place_variants(_view(MARK), catalog).model_dump(mode="json")["place_variants"] == [
        PAIR[0], {"entity_id": MARK, "kind": "landmark"}, PAIR[1],
    ]


@pytest.mark.synthetic_contract
def test_only_full_bilingual_place_titles_with_a_verified_role_resolve(places):
    catalog, members, _ = places
    read = catalog.repository.get_entities_many = Mock(return_value=members)
    for name in ("", "山", "谷", "山 谷", "山谷赐福", "Val", "Vale.", "Old Vale"):
        assert verified_place_members(catalog, name, "grace") == ()
    assert verified_place_members(catalog, "Vale", "site") == ()
    catalog._primary_names["alias"] = {AREA}
    assert verified_place_members(catalog, "Alias", "grace") == ()
    read.assert_not_called()
    assert verified_place_members(catalog, "  ＶａＬｅ  ", "grace") == (SITE,)
    read.assert_called_once_with(catalog.member_ids[AREA])
    assert verified_place_members(catalog, " 山谷 ", "region") == (AREA,)
    catalog.article_names_en[AREA] = "Changed"
    assert verified_place_members(catalog, "山谷", "grace") == ()
    catalog.article_names_en[AREA] = "Vale"
    catalog.member_ids[AREA] = (AREA,)
    assert verified_place_members(catalog, "Vale", "region") == ()


@pytest.mark.synthetic_contract
def test_another_place_blocks_resolution_even_without_verified_roles_but_a_creature_does_not(places):
    catalog, members, _ = places
    read = catalog.repository.get_entities_many = Mock(return_value=members)
    catalog._primary_names["vale"].add("er:npc:1")
    catalog.article_types["er:npc:1"] = ["creature"]
    assert verified_place_members(catalog, "VALE", "grace") == (SITE,)
    read.assert_called_once_with(catalog.member_ids[AREA])
    read.reset_mock()
    catalog._primary_names["vale"].add("er:place:40")
    catalog.article_types["er:place:40"] = ["location"]
    assert verified_place_members(catalog, "Vale", "grace") == ()
    read.assert_not_called()


@pytest.mark.synthetic_contract
def test_independent_place_namesakes_keep_every_proven_member_and_batch_their_lookup(independent):
    catalog, members, db = independent
    read = catalog.repository.get_entities_many = Mock(return_value=members)
    statements = []
    db.set_trace_callback(statements.append)
    assert verified_place_members(catalog, "山谷", "grace") == (SITE, MARK)
    read.assert_called_once_with((AREA, SITE, MARK))
    assert len([stmt for stmt in statements if "structured_entities" in stmt]) == 1
    assert verified_place_members(catalog, "Vale", "grace") == (SITE, MARK)
    assert verified_place_members(catalog, "山谷", "region") == (AREA,)
    assert verified_place_members(catalog, "山谷", "landmark") == ()
    assert verified_place_members(catalog, "山谷（宁姆格福）", "grace") == ()
    assert attach_place_variants(_view(SITE), catalog).place_variants is None
    _record(db, "3", point=True)
    assert verified_place_members(catalog, "山谷", "grace") == (SITE,)
    assert verified_place_members(catalog, "山谷", "landmark") == ()


@pytest.mark.synthetic_contract
@pytest.mark.parametrize("change", [
    {"name_zh": "山谷（未核实）"}, {"name_en": "Other"}, {"game_id": "Place:30"}, {"build_id": "old"},
    {"identity_id": "elsewhere"}, {"identity_primary": True}, {"form_id": "other"},
    {"entity_type": "creature"}, {"subcategory": "other"}, {"verification_status": "unresolved"},
])
def test_independent_places_cannot_inherit_another_places_identity(independent, change):
    catalog, members, _ = independent
    members[SITE].update(change)
    assert verified_place_members(catalog, "山谷", "grace") == (MARK,)


@pytest.mark.synthetic_contract
@pytest.mark.parametrize("hint", [
    {"zh": "山口 · 地图地标", "en": "Pass · Landmark"},
    {"zh": "山口 · 赐福", "en": "Pass · Area"},
    {"zh": "山口 · 赐福", "en": "Pass"},
    {"zh": "山口 · 区域 · 近「村落」", "en": "Pass · Area · Near Village"},
    {"zh": "区域分区", "en": "Area Zone"},
])
def test_existing_role_labels_must_agree_in_both_languages(independent, hint):
    catalog, _, _ = independent
    catalog.article_disambiguation[MARK] = hint
    assert verified_place_members(catalog, "Vale", "grace") == (SITE,)


@pytest.mark.synthetic_contract
def test_independent_results_require_a_readable_chapter_live_record_and_local_catalog(independent):
    catalog, _, db = independent
    original = catalog.repository.enrichments_for_entity
    catalog.repository.enrichments_for_entity = lambda m: () if m == MARK else original(m)
    assert verified_place_members(catalog, "Vale", "grace") == (SITE,)
    db.execute("DELETE FROM structured_entities WHERE authoritative_id='1'")
    _record(db, disabled=True)
    assert verified_place_members(catalog, "Vale", "grace") == ()
    catalog.repository.public_only = True
    assert verified_place_members(catalog, "Vale", "region") == ()
    catalog.repository.public_only = False
    catalog.build_id = "other"
    assert verified_place_members(catalog, "Vale", "region") == ()


@pytest.mark.synthetic_contract
def test_role_hint_keeps_both_region_and_reference_without_mutating_or_repeating_labels(independent):
    catalog, _, _ = independent
    hints = catalog.article_disambiguation
    assert place_role_hint({}, "region") == {"zh": "区域", "en": "Area"}
    assert place_role_hint(hints[SITE], "grace") == {"zh": "宁姆格福 · 赐福", "en": "Limgrave · Site of Grace"}
    assert hints[SITE] == {"zh": "宁姆格福", "en": "Limgrave"}
    labeled = place_role_hint(hints[MARK], "grace")
    assert labeled == hints[MARK] and labeled is not hints[MARK]
    assert place_role_hint(labeled, "grace") == labeled


@pytest.mark.synthetic_contract
@pytest.mark.parametrize("change", [
    {"name_zh": "另一座山谷"}, {"name_en": "Other"}, {"identity_id": "another"}, {"build_id": "stale"},
    {"entity_type": "item"}, {"verification_status": "unresolved"}, {"game_id": "Place:99"},
    {"form_id": "other"}, {"is_dlc": True},
])
def test_no_same_name_shortcut_past_member_identity(places, change):
    catalog, members, _ = places
    members[SITE].update(change)
    assert attach_place_variants(_view(AREA), catalog).place_variants is None
    assert verified_place_members(catalog, "Vale", "grace") == ()


@pytest.mark.synthetic_contract
@pytest.mark.parametrize("reason", [
    "unlisted", "wrong_article", "wrong_label", "stale_catalog", "public", "no_chapter", "two_sites",
    "two_roles", "two_labels", "no_source", "damaged", "disabled", "different_group", "withdrawn", "closed",
    "query_failed",
])
def test_incomplete_or_conflicting_roles_leave_the_original_entry_alone(places, reason):
    catalog, _, db = places
    if reason == "unlisted":
        catalog.member_ids[AREA] = (AREA, MARK)
    elif reason == "wrong_article":
        catalog.article_for_member = lambda member: member
    elif reason == "wrong_label":
        catalog.article_disambiguation[SITE]["zh"] = "区域"
    elif reason == "two_labels":
        catalog.article_disambiguation[SITE] = {"zh": "区域 · 赐福", "en": "Area · Site of Grace"}
    elif reason == "stale_catalog":
        catalog.build_id = "stale"
    elif reason == "closed":
        catalog._closed = True
    elif reason == "query_failed":
        catalog.repository.get_entities_many = Mock(side_effect=sqlite3.OperationalError())
    elif reason == "public":
        catalog.repository.public_only = True
    elif reason == "no_chapter":
        catalog.repository.enrichments_for_entity = lambda _: ()
    elif reason == "withdrawn":
        catalog.repository.enrichments_for_entity(SITE)[0]["source_refs"][0]["withdrawn"] = True
    elif reason == "two_sites":
        catalog.article_disambiguation[MARK] = catalog.article_disambiguation[SITE]
        _record(db, "2", text_id=30)
    elif reason == "two_roles":
        _record(db, "2", point=True, text_ids=[20])
    elif reason == "no_source":
        db.execute("UPDATE structured_entities SET source_refs_json='[]'")
    elif reason == "damaged":
        db.execute("UPDATE structured_entities SET payload_json='invalid'")
    else:
        db.execute("DELETE FROM structured_entities")
        _record(db, disabled=reason == "disabled", name="Other" if reason == "different_group" else "Vale")
    view = _view(AREA)
    assert attach_place_variants(view, catalog) is view
    assert verified_place_members(catalog, "山谷", "grace") == ()


@pytest.mark.synthetic_contract
def test_only_a_direct_local_request_to_the_pinned_base_game_can_see_variants(places, tmp_path, monkeypatch):
    monkeypatch.delenv("ELDEN_RAG_PUBLIC_BASE_URL", raising=False)
    monkeypatch.delenv("ELDEN_RAG_DATASETS_CONFIG", raising=False)
    app = create_app(facade=KnowledgeFacade(), project_root=tmp_path, detail_enabled=True, mcp_enabled=False)
    catalog, _, _ = places
    view, state = _view(AREA), app.state
    state.knowledge_facade = SimpleNamespace(get_entry_detail=lambda _: view, build_id="detail")
    state.catalog_service = catalog
    state.local_entry_pins = {"eldenring": {"detail": ["detail", "a" * 64], "rag": ["rag", "b" * 64]}}
    state.detail_diagnostics = {"status": "ready", "build_id": "detail"}
    rag = SimpleNamespace(build_id="rag", manifest={"database_sha256": "b" * 64}, public_only=False,
                          is_mod_guide=False, verified_database_identity=(5, 6, 7, 8))
    state.search_service = SimpleNamespace(repository=rag, profile=Profile.LOCAL_FULL, serving_dataset_id="eldenring")
    state.detail_projection_service = SimpleNamespace(repository=catalog.repository, profile=Profile.LOCAL_FULL,
                                                      serving_dataset_id="eldenring")
    with TestClient(app, base_url="http://localhost", client=("127.0.0.1", 3210)) as client:
        url = f"/v1/entries/{AREA}/detail"
        response = client.get(url)
        assert response.json()["place_variants"] == PAIR
        assert response.headers["cache-control"] == "private, no-store"
        assert "place_variants" not in public_detail(state, AREA, EntryDetail.model_validate(response.json())).model_dump()
        for headers in ({"Forwarded": "for=127.0.0.1"}, {"Host": "example.org"}):
            safe = client.get(url, headers=headers)
            assert safe.status_code == 200 and "place_variants" not in safe.json()
        state.dataset_id = "convergence"
        assert "place_variants" not in client.get(url).json()
        state.dataset_id = "eldenring"
        rag.manifest["database_sha256"] = "z" * 64
        assert "place_variants" not in client.get(url).json()


def _check_independent_titles(catalog: CatalogService, reader: EntryDetailService) -> None:
    singles = {a for a, ms in catalog.member_ids.items() if a.startswith("er:place:") and tuple(ms) == (a,)}
    assert len(singles) == 368
    seen = []
    for names in (catalog.article_names, catalog.article_names_en):
        titles = {names[a] for a in singles}
        selected = {}
        sizes = Counter()
        for title in titles:
            for role in ("region", "landmark", "grace"):
                hits = verified_place_members(catalog, title, role)
                if not hits:
                    continue
                sizes[len(hits)] += 1
                for member in hits:
                    assert member in singles and member not in selected and names[member] == title
                    selected[member] = role
        assert sizes == {1: 198, 2: 2, 4: 1}
        assert Counter(selected.values()) == {"region": 13, "landmark": 27, "grace": 166}
        seen.append(selected)
    assert seen[0] == seen[1]
    for member in seen[0]:
        detail = reader.get_detail(member)
        assert detail.entry.entity_id == member and detail.entry.availability == "available"
        assert attach_place_variants(detail, catalog).place_variants is None
    for title in ("画家的破屋", "Artist's Shack"):
        assert len(catalog._named_articles([title])) == 5
        assert verified_place_members(catalog, title, "grace") == ("er:place:610002", "er:place:620032")
        assert verified_place_members(catalog, title, "landmark") == ("er:place:6805901",)
    for title in ("米凯拉的十字记号", "Miquella's Cross"):
        assert verified_place_members(catalog, title, "landmark") == (
            "er:place:6800800", "er:place:6810800", "er:place:6830800", "er:place:6900800",
        )
    assert verified_place_members(catalog, "小黄金树", "landmark") == ()
    assert verified_place_members(catalog, "废弃教堂", "grace") == ("er:place:686004",)
    assert verified_place_members(catalog, "废弃教堂", "landmark") == ("er:place:6864700",)
    assert verified_place_members(catalog, "Church Ruins", "landmark") == ()


@pytest.mark.private_current
def test_local_place_search_preserves_grouped_details_and_checks_independent_places_in_both_languages():
    root = os.environ.get("ELDEN_RAG_MAP_TEST_ROOT")
    if not root:
        pytest.skip("requires the current local vanilla rag/detail parent")
    pin = expectations("player-v5")["eldenring"]
    with DetailReadOnlyRepository.open_current(Path(root).resolve() / "detail") as repo, closing(
        CatalogService(repo)
    ) as catalog, closing(SearchService(repo, defer_retrieval=True)) as search:
        assert [repo.build_id, repo.manifest["database_sha256"]] == pin["detail"]
        rag = repo.manifest["rag_baseline"]
        assert [rag["build_id"], rag["database_sha256"]] == pin["rag"]
        reader = EntryDetailService(search)
        groups, roles = 0, Counter()
        for article, members in catalog.member_ids.items():
            if not article.startswith("er:place:") or len(members) < 2:
                continue
            detail = attach_place_variants(reader.get_detail(article), catalog)
            expected = {v.kind: v.entity_id for v in detail.place_variants or ()}
            if expected:
                groups += 1
                roles.update(expected.keys())
                for member in expected.values():
                    target = attach_place_variants(reader.get_detail(member), catalog)
                    assert target.entry.entity_id == member and target.entry.availability == "available"
                    assert target.place_variants == detail.place_variants
            for title in (catalog.article_names[article], catalog.article_names_en[article]):
                for role in ("region", "landmark", "grace"):
                    target = (expected[role],) if role in expected else ()
                    assert verified_place_members(catalog, title, role) == target, (article, title, role)
        assert groups == 19
        assert roles == {"region": 8, "landmark": 14, "grace": 18}
        assert verified_place_members(catalog, " STONE  Coffin Fissure ", "region") == ("er:place:22000",)
        assert verified_place_members(catalog, "石棺大洞", "landmark") == ("er:place:6831700",)
        assert verified_place_members(catalog, "龙飨教堂", "grace") == ("er:place:610008",)
        assert verified_place_members(catalog, "Grand Altar of Dragon Communion", "landmark") == ("er:place:6844900",)
        assert verified_place_members(catalog, "史东薇尔城", "grace") == ()
        _check_independent_titles(catalog, reader)
