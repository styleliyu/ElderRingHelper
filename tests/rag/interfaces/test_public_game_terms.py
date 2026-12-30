"""Combined name checks must not depend on locally indexed gameplay descriptions."""
from __future__ import annotations

from contextlib import closing
from dataclasses import replace
import json
from unittest.mock import Mock

import pytest
from fastapi.testclient import TestClient

from elden_rag.application import SearchService
from elden_rag.application.catalog import CatalogService
from elden_rag.interfaces.api import create_app
from elden_rag.interfaces.public_read import is_release_state, names_only
from elden_rag.retrieval.base import SearchRequest
from elden_rag.retrieval.pagination import filter_hash
from elden_rag.storage import ReadOnlyRepository
from elden_rag.storage import overlay
from tests.rag.application.test_catalog_released_stats import released
from tests.rag.interfaces.test_map_routes_current import current_vanilla
from tests.rag.interfaces.test_public_read import DIRECT, PROXY, ROOT, WEAPON, site


def test_public_terms_do_not_enter_description_search_or_member_text(site, monkeypatch):
    app, client = site
    catalog = app.state.catalog_service
    original = catalog.eligible_entity_ids

    def checked(request):
        assert not request.query and not request.require_all_terms
        return original(request)

    def private_index(*args, **kwargs):
        pytest.fail("A public all-terms request used a private retrieval channel")

    monkeypatch.setattr(catalog, "eligible_entity_ids", checked)
    monkeypatch.setattr(app.state.knowledge_facade, "search", private_index)
    statements = []
    assert not catalog.prepared
    catalog.db.set_trace_callback(statements.append)
    try:
        for endpoint in ("search", "catalog"):
            for query, count in (("焰星 短刃", 1), ("焰星 不存在的词", 0)):
                response = client.post("/v1/" + endpoint, headers=PROXY, json={
                    "query": query, "require_all_terms": True,
                })
                assert response.status_code == 200 and response.json()["total"] == count
    finally:
        catalog.db.set_trace_callback(None)
    assert not any("m.text" in statement.lower() for statement in statements)


def test_public_and_local_description_permissions_have_separate_cursors():
    request = SearchRequest("山谷 南岸", retain_results=True)
    assert filter_hash(request) != filter_hash(replace(request, allow_local_descriptions=False))


def test_shared_titles_cannot_probe_local_weight_even_after_a_local_match(site, monkeypatch):
    app, client = site
    reader = app.state.catalog_service.repository
    monkeypatch.setattr(reader, "iter_stats", lambda **_: iter([
        {"entity_id": WEAPON, "weight": 6.5, "context": "shared"},
    ]))
    body = {"query": "焰星 短刃", "require_all_terms": True}
    with closing(CatalogService(reader, use_prepared=False)) as catalog, monkeypatch.context() as patch:
        patch.setattr(app.state, "catalog_service", catalog)
        for ceiling, expected in ((10, [WEAPON]), (1, [])):
            filters = {"numeric_conditions": [{"field": "weight", "operator": "lt", "value": ceiling}]}
            result = client.post("/v1/catalog", json={**body, **filters})
            assert result.status_code == 200 and [row["id"] for row in result.json()["items"]] == expected
            for path, fields in (("/v1/catalog", filters), ("/v1/search", {"catalog_filters": filters})):
                response = client.post(path, headers=PROXY, json={**body, **fields})
                assert response.status_code == 200 and response.json()["total"] == 0
                assert WEAPON not in response.text and not response.json().get("numeric_fields")
                assert response.headers["cache-control"] == "private, no-store"


@pytest.fixture
def public_weight(released, tmp_path, monkeypatch):
    monkeypatch.delenv("ELDEN_RAG_PUBLIC_BASE_URL", raising=False)
    with closing(SearchService(released)) as service:
        app = create_app(service, project_root=tmp_path, ui_enabled=False, mcp_enabled=False, mcp_http_enabled=False)
        with TestClient(app, **DIRECT) as client:
            assert is_release_state(app.state)
            yield client


def _weight_request(client, endpoint, ceiling):
    body = {"query": "焰星 短刃", "require_all_terms": True}
    filters = {"numeric_conditions": [{"field": "weight", "operator": "lt", "value": ceiling}]} if ceiling else {}
    if endpoint == "search":
        body.update(entity_types=["weapon"], catalog_filters=filters)
    else:
        body.update(types=["weapon"], **filters)
    response = client.post("/v1/" + endpoint, headers=PROXY, json=body)
    assert response.headers["cache-control"] == "private, no-store"
    return response


@pytest.mark.parametrize("endpoint", ["search", "catalog"])
@pytest.mark.parametrize("all_terms", [False, True])
def test_title_fallback_keeps_effective_scope_after_release_loss(public_weight, monkeypatch, endpoint, all_terms):
    state = public_weight.app.state
    assert state.scope_capability.supported

    def lookup(scope):
        fields = ({"content_scope": scope, "entity_types": ["weapon"]} if endpoint == "search"
                  else {"scope": scope, "types": ["weapon"]})
        response = public_weight.post("/v1/" + endpoint, headers=PROXY, json={
            "query": "焰星 短刃" if all_terms else "焰星短刃", "require_all_terms": all_terms, **fields,
        })
        assert response.status_code == 200 and response.headers["cache-control"] == "private, no-store"
        data = response.json()
        assert data["effective_scope"] == scope
        ids = ([item["id"] for item in data["items"]] if endpoint == "catalog" else
               [row["entity_id"] for group in data["groups"] for row in group["results"]])
        assert len(ids) == data["total"]
        return ids, data

    assert lookup("base")[0] == [WEAPON]
    ids, before = lookup("dlc")
    assert not ids
    with monkeypatch.context() as patch:
        patch.setattr(state.search_service.repository, "verified_database_identity", None)
        assert not is_release_state(state)
        names = Mock(wraps=state.catalog_service.names_for_browse)
        patch.setattr(state.catalog_service, "names_for_browse", names)
        assert lookup("base")[0] == [WEAPON]
        names.assert_called_once()
        names.reset_mock()
        ids, empty = lookup("dlc")
        names.assert_called_once()
        assert not ids and not empty["facets"]["types"]
        if endpoint == "catalog":
            assert empty["type_unfiltered_total"] == before["type_unfiltered_total"] > 0
    assert lookup("base")[0] == [WEAPON]


def test_mixed_public_catalogue_drops_picker_filters_along_with_browse(public_weight, monkeypatch):
    state = public_weight.app.state

    def choices():
        response = public_weight.get("/v1/datasets?include_unavailable=true", headers=PROXY)
        assert response.status_code == 200 and response.headers["cache-control"] == "private, no-store"
        return response.json()["datasets"][0]

    baseline = choices()
    assert not baseline["capabilities"].get("catalog_names_only")
    with monkeypatch.context() as patch:
        patch.setattr(state, "detail_projection_service", state.search_service)
        assert state.catalog_service.repository.verified_public_release and not is_release_state(state)
        page = public_weight.post("/v1/catalog", headers=PROXY, json={}).json()
        row = choices()
        assert row["available"] and row["capabilities"].get("catalog_names_only") is True
        assert row["catalog_summary"]["facets"] == page["facets"]
        assert not row["catalog_summary"]["numeric_fields"]
    assert choices() == baseline


def test_suggestions_verify_a_published_database_once_per_boundary(public_weight, monkeypatch):
    state = public_weight.app.state
    check = Mock(wraps=overlay.file_identity)
    monkeypatch.setattr(overlay, "file_identity", check)
    for _ in range(2):
        check.reset_mock()
        response = public_weight.post("/v1/entry-suggestions", headers=PROXY, json={
            "query": "焰星", "datasets": ["eldenring"],
        })
        assert response.status_code == 200 and response.json()["items"][0]["id"] == WEAPON
        path = state.search_service.repository.database_path
        assert [call.args[0] for call in check.call_args_list if call.args[0] == path] == [path, path]


def test_public_service_cannot_reuse_local_aliases_from_a_shared_catalogue(site, monkeypatch):
    app, client = site
    state = app.state
    service = state.search_service
    structured = service.retrievers["structured"]
    monkeypatch.setattr(structured, "_anchor_values", {WEAPON: (("Retired alias", "retiredalias"),)})

    def hits(term):
        result = client.post("/v1/entry-suggestions", headers=PROXY, json={
            "query": term, "datasets": ["eldenring"],
        })
        assert result.status_code == 200
        return [row["id"] for row in result.json()["items"]]

    assert hits("Retired alias") == [WEAPON]
    path = ROOT / "tests/fixtures/synthetic_release/release-manifest.json"
    with ReadOnlyRepository.open_manifest(path, public_only=True) as public, monkeypatch.context() as patch:
        patch.setattr(service, "repository", public)
        assert not is_release_state(state)
        assert not hits("Retired alias")
        assert hits("焰星短刃") == [WEAPON]
    assert hits("Retired alias") == [WEAPON]


@pytest.mark.parametrize("endpoint", ["search", "catalog"])
def test_independent_release_matches_only_its_own_authorized_weight(public_weight, endpoint):
    for ceiling, expected in ((None, 1), (10, 1), (1, 0), (10, 1)):
        response = _weight_request(public_weight, endpoint, ceiling)
        assert response.status_code == 200
        data = response.json()
        assert data["total"] == expected
        ids = ([item["id"] for item in data["items"]] if endpoint == "catalog" else
               [item["entity_id"] for group in data["groups"] for item in group["results"]])
        assert ids == ([WEAPON] if expected else [])
        assert not data.get("numeric_fields")


@pytest.mark.parametrize("endpoint", ["search", "catalog"])
def test_reader_alone_cannot_authorize_public_numeric_queries(public_weight, endpoint, monkeypatch):
    state = public_weight.app.state
    catalog = state.catalog_service
    assert _weight_request(public_weight, endpoint, None).json()["total"] == 1
    with monkeypatch.context() as patch:
        patch.setattr(state, "detail_projection_service", state.search_service)
        assert catalog.repository.verified_public_release and not is_release_state(state)
        assert _weight_request(public_weight, endpoint, None).json()["total"] == 1
        calls = []

        def observed(method):
            def check(query, *args, **kwargs):
                calls.append(query.numeric_conditions)
                return method(query, *args, **kwargs)
            return check

        for name in ("eligible_entity_ids", "browse"):
            patch.setattr(catalog, name, observed(getattr(catalog, name)))
        for ceiling in (10, 1):
            response = _weight_request(public_weight, endpoint, ceiling)
            assert response.status_code == 200 and response.json()["total"] == 0
            assert WEAPON not in response.text and not response.json().get("numeric_fields")
        assert not any(calls)
    assert is_release_state(state)


def test_catalog_discards_the_response_if_the_public_mount_changes_during_browse(public_weight, monkeypatch):
    state = public_weight.app.state
    original = state.catalog_service.browse

    def change(*args, **kwargs):
        data = original(*args, **kwargs)
        monkeypatch.setattr(state, "detail_projection_service", state.search_service)
        return data

    monkeypatch.setattr(state.catalog_service, "browse", change)
    response = _weight_request(public_weight, "catalog", 10)
    assert response.status_code == 503 and WEAPON not in response.text


def test_unverified_active_manifest_allows_only_title_reads(public_weight, monkeypatch):
    state = public_weight.app.state
    with monkeypatch.context() as patch:
        patch.setattr(state.search_service.repository, "verified_database_identity", None)
        assert not is_release_state(state)
        assert names_only(state.catalog_service, "eldenring")
        for endpoint in ("catalog", "search"):
            assert _weight_request(public_weight, endpoint, None).json()["total"] == 1
            response = _weight_request(public_weight, endpoint, 10)
            assert response.status_code == 200 and response.json()["total"] == 0
            assert WEAPON not in response.text
    assert is_release_state(state)


@pytest.mark.parametrize("marker", [{"withdrawn": True}, {"options": {"revoked": True}}])
def test_inactive_manifest_never_enables_numeric_reads_at_mount(released, tmp_path, marker, monkeypatch):
    manifest = json.loads(released.manifest_path.read_bytes())
    inactive = tmp_path / "inactive-manifest.json"
    inactive.write_text(json.dumps({**manifest, **marker}), encoding="utf-8")
    with ReadOnlyRepository.open_manifest(inactive, public_only=True) as reader, closing(SearchService(reader)) as service:
        app = create_app(service, project_root=tmp_path, ui_enabled=False, mcp_enabled=False, mcp_http_enabled=False)
        with TestClient(app, **DIRECT) as client:
            assert not is_release_state(app.state)
            assert names_only(app.state.catalog_service, "eldenring")
            catalog = app.state.catalog_service
            calls = Mock(side_effect=AssertionError("withdrawn edition reached the catalogue or search service"))
            monkeypatch.setattr(catalog, "eligible_entity_ids", calls)
            monkeypatch.setattr(catalog, "browse", calls)
            monkeypatch.setattr(app.state.knowledge_facade, "search", calls)
            for endpoint in ("catalog", "search"):
                for ceiling in (10, None):
                    response = _weight_request(client, endpoint, ceiling)
                    assert response.status_code == 503 and "total" not in response.json()
                    assert WEAPON not in response.text
            calls.assert_not_called()


@pytest.mark.private_current
def test_public_title_filters_never_consult_local_structured_or_detail_rows(current_vanilla, monkeypatch):
    client = current_vanilla
    catalog = client.app.state.catalog_service
    service = client.app.state.search_service
    structured = service.retrievers["structured"]
    deny = Mock(side_effect=AssertionError("title filter reached local numbers"))
    monkeypatch.setattr(structured, "matching_configurations", deny)
    monkeypatch.setattr(catalog, "_numeric_ids", deny)
    filters = {"numeric_conditions": [{"field": "weight", "operator": "lt", "value": 10}]}

    def results(endpoint, constraints):
        body = {"query": "名刀 月隐", "require_all_terms": True}
        body.update({"catalog_filters": constraints, "stat_context": "shared"} if endpoint == "search" else constraints)
        response = client.post("/v1/" + endpoint, headers=PROXY, json=body)
        assert response.status_code == 200
        return response.json()["total"]

    for endpoint in ("search", "catalog"):
        assert results(endpoint, filters) == 0
        assert results(endpoint, {**filters, "weapon_types": ["1"]}) == 0
        with monkeypatch.context() as changed:
            changed.setattr(structured, "repository", catalog.repository)
            assert results(endpoint, filters) == 0
    deny.assert_not_called()



def test_released_combined_terms_keep_the_numeric_context_and_visible_owner(public_weight, monkeypatch):
    state = public_weight.app.state
    reader = state.search_service.repository
    assert reader is state.catalog_service.repository and reader.verified_public_release
    facade = state.knowledge_facade
    search = Mock(wraps=facade.search)
    monkeypatch.setattr(facade, "search", search)
    response = public_weight.post("/v1/search", headers=PROXY, json={
        "query": "焰星 短刃", "require_all_terms": True, "stat_context": "shared",
        "catalog_filters": {"numeric_conditions": [{"field": "weight", "operator": "lt", "value": 10}]},
    })
    assert response.status_code == 200 and response.json()["total"] == 1
    # Facets may issue a second search without the numeric predicate.
    queries = [call.args[0] for call in search.call_args_list]
    assert sum(bool(query.numeric_conditions) for query in queries) == 1
    for query in queries:
        assert not query.allow_local_descriptions and query.stat_context == "shared"
        assert query.allowed_entity_ids == {WEAPON}


@pytest.mark.private_current
def test_public_game_name_intersection_scope_and_numeric_filters_are_consistent(current_vanilla):
    client = current_vanilla

    def run(endpoint, query, kind="spirit_ash", scope="all", filters=None, *, headers=PROXY, **extra):
        body = {"query": query, "require_all_terms": True, **extra}
        if endpoint == "search":
            body.update(entity_types=[kind], catalog_filters=filters or {}, content_scope=scope)
        else:
            body.update(types=[kind], scope=scope, **(filters or {}))
        response = client.post("/v1/" + endpoint, headers=headers, json=body)
        assert response.status_code == 200
        data = response.json()
        ids = ([row["id"] for row in data["items"]] if endpoint == "catalog" else
               [row["entity_id"] for group in data["groups"] for row in group["results"]])
        return data, set(ids)

    for endpoint in ("search", "catalog"):
        for phrase in ("小恶魔 魔力壶", "两只 小恶魔"):
            data, ids = run(endpoint, phrase)
            assert data["total"] == 0 and not ids and not data.get("weak_results")
            assert not any(row["count"] for row in data["facets"]["types"])
        assert run(endpoint, "尖牙 小恶魔")[1] == {"er:goods:203000"}
        assert run(endpoint, "小恶魔 Ashes", scope="base")[1] == {"er:goods:203000"}
        assert run(endpoint, "小恶魔 Ashes", scope="dlc")[1] == {"er:goods:2210000"}
        for ceiling, expected in ((10, {"er:weapon:9060000"}), (1, set())):
            constraint = {"numeric_conditions": [{"field": "weight", "operator": "lt", "value": ceiling}]}
            assert run(endpoint, "名刀 月隐", "weapon", filters=constraint, headers={})[1] == expected
            public, ids = run(endpoint, "名刀 月隐", "weapon", filters=constraint)
            assert public["total"] == 0 and not ids and not public.get("numeric_fields")

    first, first_ids = run("search", "巨 剑", "weapon", limit_per_group=1)
    assert first["next_cursor"] and len(first_ids) == 1
    _, next_ids = run("search", "巨 剑", "weapon", limit_per_group=1, cursor=first["next_cursor"])
    assert len(next_ids) == 1 and not first_ids.intersection(next_ids)
    for headers, text in ((PROXY, "黑 刀"), ({}, "巨 剑")):
        response = client.post("/v1/search", headers=headers, json={
            "query": text, "entity_types": ["weapon"], "require_all_terms": True,
            "limit_per_group": 1, "cursor": first["next_cursor"],
        })
        assert response.status_code == 409
    local = client.post("/v1/catalog", json={
        "query": "小恶魔 魔力壶", "types": ["spirit_ash"], "require_all_terms": True,
    })
    assert [item["id"] for item in local.json()["items"]] == ["er:goods:203000"]
