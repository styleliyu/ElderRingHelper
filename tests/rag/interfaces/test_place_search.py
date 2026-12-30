"""A location role is attached by the local reader, never by arbitrary request fields."""
from __future__ import annotations

from dataclasses import replace
import sqlite3
from types import SimpleNamespace
from unittest.mock import Mock

import pytest

from elden_rag.interfaces import place_search
from elden_rag.retrieval.base import SearchRequest, StructuredFilters
from elden_rag.retrieval.pagination import filter_hash
from tests.rag.interfaces.test_map_routes_current import current_vanilla
from tests.rag.interfaces.test_public_read import PROXY, site


@pytest.fixture
def lookup(monkeypatch):
    eid = "er:place:101"
    common = dict(entity_id=eid, identity_id="i", game_id="Place:101", form_id=None,
                  name_zh="山谷", name_en="Valley", is_dlc=False, entity_type="location",
                  verification_status="verified_by_game_id")
    row = dict(common, build_id="p1")
    peer = dict(common, build_id="p5")
    rag = Mock(build_id="p1")
    rag.get_entities_many.return_value = {eid: row}
    rag.find_alias_matches.return_value = []
    catalog = Mock(build_id="p5")
    catalog.repository.get_entities_many.return_value = {eid: peer}
    state = SimpleNamespace(search_service=SimpleNamespace(repository=rag), catalog_service=catalog)
    request = SimpleNamespace(app=SimpleNamespace(state=state))
    monkeypatch.setattr(place_search, "_approved_game", Mock(return_value=True))
    monkeypatch.setattr(place_search, "verified_place_members", Mock(return_value=(eid,)))
    monkeypatch.setattr(place_search, "named_place_articles", Mock(return_value=()))
    return request, rag, row, peer


@pytest.mark.parametrize(("text", "name", "kind"), [
    ("山谷赐福", "山谷", "grace"), ("山谷　· 地图地标", "山谷", "landmark"),
    ("山谷地标", "山谷", "landmark"), ("山谷区域", "山谷", "region"),
    ("Valley  SITE of Grace", "valley", "grace"), ("Valley · Landmark", "valley", "landmark"),
    ("Valley Area", "valley", "region"), ("Valley — Site of Grace", "valley", "grace"),
    ("山谷（赐福）", "山谷", "grace"), ("Valley (Landmark)", "valley", "landmark"),
])
def test_place_role_narrows_existing_scope_and_keeps_user_query(lookup, text, name, kind):
    request, _, row, _ = lookup
    query = SearchRequest(text, allowed_entity_ids=frozenset({"er:place:101", "er:place:202"}))
    resolved = place_search.resolve_place(request, query)
    place_search.verified_place_members.assert_called_once_with(request.app.state.catalog_service, name, kind)
    assert resolved.query == query.query and resolved.verified_place == (name, kind)
    assert resolved.allowed_entity_ids == frozenset({row["entity_id"]})
    assert filter_hash(resolved) != filter_hash(replace(resolved, verified_place=None))
    excluded = replace(query, allowed_entity_ids=frozenset({"er:place:202"}))
    assert place_search.resolve_place(request, excluded).allowed_entity_ids == frozenset()


@pytest.mark.parametrize("query", [
    SearchRequest("山谷"), SearchRequest("山谷赐福在哪里"), SearchRequest("ValleyLandmark"),
    SearchRequest("山谷赐福", automatic_conditions=False), SearchRequest("山谷赐福", require_all_terms=True),
    SearchRequest("山谷赐福", entity_types=("weapon",)), SearchRequest("山谷赐福", stat_context="pvp"),
    SearchRequest("山谷赐福", filters=StructuredFilters(region="宁姆格福")),
])
def test_place_role_does_not_erase_other_constraints(lookup, query):
    request, *_ = lookup
    assert place_search.resolve_place(request, query) is query
    place_search.verified_place_members.assert_not_called()


@pytest.mark.parametrize("cause", [
    "no_access", "alias", "unverified", "other_build", "identity_id", "game_id", "form_id", "name_en",
    "is_dlc", "wrong_type", "unavailable", "another_row", "empty", "mismatched_title",
])
def test_place_role_falls_back_for_unverified_or_unavailable_pair(lookup, cause):
    request, rag, row, peer = lookup
    if cause == "no_access":
        place_search._approved_game.return_value = False
    elif cause == "alias":
        rag.find_alias_matches.return_value = ["another match"]
    elif cause == "unverified":
        place_search.verified_place_members.return_value = ()
    elif cause == "other_build":
        row["build_id"] = "older"
    elif cause == "wrong_type":
        row["entity_type"] = "weapon"
    elif cause == "unavailable":
        rag.get_entities_many.side_effect = sqlite3.OperationalError("reader unavailable")
    elif cause == "another_row":
        row["entity_id"] = peer["entity_id"] = "er:place:102"
    elif cause == "empty":
        rag.get_entities_many.return_value = {}
    elif cause == "mismatched_title":
        row["name_zh"] = peer["name_zh"] = "山巅"
    else:
        peer[cause] = "different"
    query = SearchRequest("山谷赐福")
    assert place_search.resolve_place(request, query) is query
    if cause == "no_access":
        rag.find_alias_matches.assert_not_called()


@pytest.mark.synthetic_contract
def test_verified_role_disambiguates_a_bare_location_without_changing_plain_search(site, monkeypatch):
    app, client = site
    reader = app.state.search_service.repository
    entity_id = "demo:location:mist-observatory"
    title = "雾谷观测台"
    planner = app.state.search_service.planner
    rules = replace(planner.rules, ambiguity_terms=(*planner.rules.ambiguity_terms, title))
    monkeypatch.setattr(planner, "rules", rules)
    monkeypatch.setattr(planner.classifier, "rules", rules)
    # Supply the same role and matching game identities as the local two-reader fixture.
    original = reader.get_entities_many

    def identities(*args, **kwargs):
        rows = original(*args, **kwargs)
        if entity_id in rows:
            rows[entity_id] = {**rows[entity_id], "verification_status": "verified_by_game_id"}
        return rows

    monkeypatch.setattr(reader, "get_entities_many", identities)
    monkeypatch.setattr(place_search, "_approved_game", lambda app, request, *, dataset_id: "forwarded" not in request.headers)
    members = Mock(return_value=(entity_id,))
    monkeypatch.setattr(place_search, "verified_place_members", members)

    def search(text, **kwargs):
        response = client.post("/v1/search?view=player", json={"query": text, "retain_results": True}, **kwargs)
        assert response.status_code == 200
        payload = response.json()
        return payload, [row for group in payload["groups"] for row in group["results"]]

    plain, rows = search(title)
    assert plain["status"] == "ambiguous" and all(not row.get("intent_section") for row in rows)
    _, forwarded = search(title + "区域", headers=PROXY)
    assert all(not row.get("intent_section") for row in forwarded)
    members.assert_not_called()
    resolved, rows = search(title + "区域")
    members.assert_called_once_with(app.state.catalog_service, title, "region")
    assert resolved["total"] == 1 and len(rows) == 1
    assert rows[0]["entity_id"] == entity_id and "exact" in rows[0]["hit_channels"]
    assert rows[0]["intent_section"] == "geography"


@pytest.mark.private_current
def test_current_place_role_search_matches_the_actual_article_and_its_scope(current_vanilla):
    client = current_vanilla

    def search(query, view="player", headers=None, **options):
        response = client.post(f"/v1/search?view={view}", headers=headers, json={
            "query": query, "retain_results": True, "include_facets": True, **options,
        })
        assert response.status_code == 200
        payload = response.json()
        return payload, [row for group in payload["groups"] for row in group["results"]]

    catalog = client.app.state.catalog_service
    labels = {"region": ("区域", "Area"), "grace": ("赐福", "Site of Grace"), "landmark": ("地图地标", "Landmark")}
    checked = set()
    for article, members in catalog.member_ids.items():
        if not article.startswith("er:place:") or len(members) < 2:
            continue
        detail = client.get(f"/v1/entries/{article}/detail").json()
        variants = detail.get("place_variants") or ()
        if variants:
            for lang in ("zh", "en"):
                title = detail["entry"]["name_" + lang]
                payload, rows = search(title)
                assert [(row["article_entity_id"], row["place_variants"]) for row in rows
                        if row.get("place_variants")] == [(article, variants)], title
                assert not any("place_variants" in row for row in payload["weak_results"])
        for role in detail.get("place_variants") or ():
            member = role["entity_id"]
            for lang, suffix in zip(("zh", "en"), labels[role["kind"]]):
                title = detail["entry"]["name_" + lang]
                text = title + (" " if lang == "en" else "") + suffix
                payload, rows = search(text)
                assert payload["total"] == len(rows) == 1, text
                assert rows[0]["entity_id"] == member and rows[0]["article_entity_id"] == article
                assert rows[0]["intent_section"] == "geography"
                assert "place_variants" not in rows[0]
                hint = "disambiguation_hint" if lang == "zh" else "disambiguation_hint_en"
                assert rows[0][hint].split(" · ")[-1] == suffix
                checked.add((article, member, lang))
    assert len(checked) == 80 and len({article for article, _, _ in checked}) == 19
    full, rows = search("Altus Plateau · Site of Grace", view="full", entity_types=["location"])
    assert full["request"]["query"] == full["query_plan"]["original_query"] == "altus plateau · site of grace"
    assert full["query_plan"]["normalized_query"] == "altus plateau"
    assert rows[0]["entity_id"] == "er:place:630009"
    for query in ("画家的破屋赐福", "Artist's Shack Site of Grace"):
        payload, rows = search(query)
        assert payload["total"] == 2 and not payload["weak_results"]
        assert {row["entity_id"]: row["disambiguation_hint"] for row in rows} == {
            "er:place:610002": "宁姆格福 · 赐福", "er:place:620032": "湖之利耶尼亚 · 赐福",
        }
        assert all(row["intent_section"] == "geography" for row in rows)
    _, rows = search("米凯拉的十字记号地图地标", content_scope="dlc")
    assert {row["entity_id"] for row in rows} == {
        "er:place:6800800", "er:place:6810800", "er:place:6830800", "er:place:6900800",
    }
    assert not search("Artist's Shack Site of Grace", content_scope="dlc")[1]
    for query, title in (("米凯拉的十字记号 赐福", "米凯拉的十字记号"), ("隐居商人的破屋区域", "隐居商人的破屋")):
        payload, rows = search(query)
        assert not rows and payload["weak_results"]
        assert all(row["display_name"] == title and not row.get("intent_section") for row in payload["weak_results"])
        assert payload["query_conditions"]["notices"] and payload["query_conditions"]["notices_en"]
    assert not search("亚坛高原赐福", content_scope="dlc")[1]
    assert not search("Stone Coffin Fissure Landmark", content_scope="base")[1]
    for text, options in (
        ("亚坛高原", {"headers": {"X-Forwarded-For": "127.0.0.1"}}),
        ("亚坛高原", {"automatic_conditions": False}), ("亚坛高原", {"view": "full"}),
        ("亚坛高原", {"content_scope": "dlc"}), ("亚坛", {}), ("画家的破屋", {}),
    ):
        payload, rows = search(text, **options)
        assert not any("place_variants" in row for row in rows + payload["weak_results"])
    for query, options in (
        ("大赐福", {}), ("亚坛高原", {}), ("史东薇尔城赐福", {}),
        ("亚坛高原赐福", {"headers": {"X-Forwarded-For": "127.0.0.1"}}),
        ("亚坛高原赐福", {"automatic_conditions": False}), ("亚坛高原赐福", {"entity_types": ["weapon"]}),
    ):
        assert all(row.get("intent_section") != "geography" for row in search(query, **options)[1])
    forged = client.post("/v1/search", json={"query": "大赐福", "verified_place": ["亚坛高原", "grace"]})
    assert forged.status_code == 422


@pytest.mark.private_current
def test_current_region_name_cannot_prove_a_terrain_modifier(current_vanilla):
    for text in ("盖利德有毒湿地南侧", "盖利德的有毒湖沼南侧", "盖利德泥泞湖沼南方", "盖利德有毒沼泽南岸"):
        for options in ({}, {"automatic_conditions": False}, {"ignored_conditions": ["route"]}):
            response = current_vanilla.post("/v1/search?view=full", json={"query": text, **options})
            assert response.status_code == 200
            data = response.json()
            assert not data["query_plan"]["diagnostics"].get("directional_place_match")
            assert not any(
                row["entity_id"] == "er:place:640016" and "exact" in row["hit_channels"]
                for group in data["groups"] for row in group["results"]
            )
