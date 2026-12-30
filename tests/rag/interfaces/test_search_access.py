"""REST search must retain the same authority through both reads and final projection."""
from __future__ import annotations

from copy import copy
import json
from types import SimpleNamespace
from unittest.mock import Mock

from fastapi import Request, Response
from fastapi.testclient import TestClient
import pytest

from elden_rag.application import SearchService
from elden_rag.domain.p0 import SourceRef
from elden_rag.interfaces import search_routes
from elden_rag.interfaces.api import create_app
from elden_rag.interfaces.public_read import is_release_state
from elden_rag.storage import ReadOnlyRepository
from elden_rag.storage.sqlite_builder import _SourceCatalog
from tests.fixtures import build_synthetic_release as demo
from tests.rag.interfaces.test_public_read import DIRECT, PROXY, WEAPON, site
from tests.rag.interfaces.test_search_scope import client as scoped_client


pytestmark = pytest.mark.synthetic_contract
OTHER = WEAPON + "-second"
LIGHT = {"numeric_conditions": [{"field": "weight", "operator": "lt", "value": 10}]}


@pytest.fixture
def published(tmp_path, monkeypatch):
    """Two independent IDs sharing the same visible title and a registered P0 source."""
    monkeypatch.delenv("ELDEN_RAG_PUBLIC_BASE_URL", raising=False)
    data = json.loads(demo.CATALOG_PATH.read_bytes())
    first = next(item for item in data["entities"] if item["entity_id"] == WEAPON)
    data["entities"].append(dict(first, entity_id=OTHER, game_id="demo-weapon-002", name_en="Emberstar Blade II"))
    source = SourceRef(
        source_id="fixture:page-weight", kind="fact", game_version=data["source"]["game_version"],
        revision="measurements-v1", path="fixture/measurements", captured_at="2026-12-28",
        license="CC0-1.0", usage_restrictions="public",
    )
    data["measurements"] = {WEAPON: 5.25, OTHER: 7.0}
    data["references"] = [source.model_dump(mode="json")]
    original = demo._rows

    def with_weights(catalog, build):
        rows = original(catalog, build)
        registered = _SourceCatalog(build)
        registered.add_ref(source)
        rows["sources"].extend(registered.rows.values())
        references = json.dumps(catalog["references"])
        rows["entities"] = [
            (*row[:-1], references) if row[0] in catalog["measurements"] else row for row in rows["entities"]
        ]
        for owner, weight in catalog["measurements"].items():
            rows["stats"].append((
                "weight-" + owner, build, owner, source.game_version, "shared", None, None, None,
                weight, None, None, None, None, None, references,
            ))
        return rows

    monkeypatch.setattr(demo, "_rows", with_weights)
    monkeypatch.setattr(demo, "PUBLIC_DATA", tmp_path)
    monkeypatch.setattr(demo, "CATALOG_PATH", tmp_path / "catalog.json")
    monkeypatch.setattr(demo, "DATABASE_PATH", tmp_path / "public-demo.sqlite3")
    monkeypatch.setattr(demo, "RELEASE_MANIFEST_PATH", tmp_path / "release-manifest.json")
    demo.CATALOG_PATH.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
    demo.build_public_data()
    with ReadOnlyRepository.open_manifest(demo.RELEASE_MANIFEST_PATH, public_only=True) as repo:
        app = create_app(SearchService(repo), project_root=tmp_path, ui_enabled=False, mcp_enabled=False,
                         mcp_http_enabled=False)
        with TestClient(app, **DIRECT) as client:
            assert is_release_state(app.state)
            yield client


def _query(*, terms=False, retain=False):
    return {"query": "焰星 短刃" if terms else "焰星短刃", "require_all_terms": terms,
            "catalog_filters": LIGHT, "entity_types": ["weapon"], "limit_per_group": 1, "retain_results": retain}


def _search(client, body, view="full", *, headers=PROXY):
    response = client.post("/v1/search?view=" + view, json=body, headers=headers)
    assert response.headers["cache-control"] == "private, no-store"
    return response


def _ids(response):
    assert response.status_code == 200, response.text
    return [item["entity_id"] for group in response.json()["groups"] for item in group["results"]]


def _rejected(response, status):
    assert response.status_code == status
    assert not {"groups", "weak_results", "facets", "next_cursor", "ordered_result_ids"} & response.json().keys()
    assert WEAPON not in response.text


@pytest.mark.parametrize("terms", [False, True])
@pytest.mark.parametrize("retain", [False, True])
def test_mixed_mount_cannot_continue_or_restart_released_search(published, monkeypatch, terms, retain):
    state = published.app.state
    body = _query(terms=terms, retain=retain)
    first = _search(published, body)
    assert first.json()["total"] == 2 and first.json()["next_cursor"]
    page = {**body, "cursor": first.json()["next_cursor"]}
    second = _search(published, page)
    assert len(_ids(first)) == len(_ids(second)) == 1
    assert set(_ids(first) + _ids(second)) == {WEAPON, OTHER}
    for field in ("detail_projection_service", "verified_database_identity"):
        with monkeypatch.context() as patch:
            if field == "detail_projection_service":
                patch.setattr(state, field, state.search_service)
            else:
                patch.setattr(state.search_service.repository, field, None)
            assert not is_release_state(state)
            _rejected(_search(published, page), 409)
            search = Mock(wraps=state.knowledge_facade.search)
            patch.setattr(state.knowledge_facade, "search", search)
            blocked = _search(published, body)
            assert not _ids(blocked) and not blocked.json()["total"] and not blocked.json()["weak_results"]
            assert not blocked.json()["next_cursor"] and WEAPON not in blocked.text
            assert _ids(_search(published, {"query": "焰星短刃"}))
            search.assert_not_called()
        assert _ids(_search(published, page)) == _ids(second)


@pytest.mark.parametrize("terms", [False, True])
@pytest.mark.parametrize("view", ["full", "player"])
@pytest.mark.parametrize("stage", ["search", "relaxed", "decoration"])
def test_published_search_discards_the_whole_page_on_withdrawal(published, monkeypatch, stage, terms, view):
    state = published.app.state
    facade = state.knowledge_facade
    original, decorate = facade.search, search_routes._decorate
    calls = []

    def search(query):
        calls.append(query)
        result = original(query)
        if (stage, len(calls)) in (("search", 1), ("relaxed", 2)):
            monkeypatch.setattr(state, "detail_projection_service", state.search_service)
        return result

    def decorate_then_detach(*args, **kwargs):
        result = decorate(*args, **kwargs)
        if stage == "decoration":
            monkeypatch.setattr(state, "catalog_service", copy(state.catalog_service))
        return result

    monkeypatch.setattr(facade, "search", search)
    monkeypatch.setattr(search_routes, "_decorate", decorate_then_detach)
    _rejected(_search(published, _query(terms=terms, retain=True), view), 503)
    assert len(calls) == (1 if stage == "search" else 2)


@pytest.mark.parametrize("public", [False, True])
def test_shared_search_discards_a_replaced_service_and_skips_the_relaxed_read(site, monkeypatch, public):
    app, client = site
    state = app.state
    original = state.knowledge_facade.search
    calls = []

    def swap(query):
        calls.append(query)
        result = original(query)
        monkeypatch.setattr(state, "search_service", copy(state.search_service))
        return result

    monkeypatch.setattr(state.knowledge_facade, "search", swap)
    _rejected(_search(client, {"query": "焰星短刃", "entity_types": ["weapon"]}, headers=PROXY if public else {}), 503)
    assert len(calls) == 1


@pytest.mark.parametrize("public", [False, True])
def test_shared_catalog_rechecks_identity_on_return(site, monkeypatch, public):
    app, client = site
    state = app.state
    original = state.catalog_service.browse

    def swap(*args, **kwargs):
        rows = original(*args, **kwargs)
        monkeypatch.setattr(state, "search_service", copy(state.search_service))
        return rows

    monkeypatch.setattr(state.catalog_service, "browse", swap)
    response = client.post("/v1/catalog", json={"query": "焰星短刃"}, headers=PROXY if public else {})
    _rejected(response, 503)
    assert response.headers["cache-control"] == "private, no-store"


@pytest.mark.parametrize("public, effect, total", [
    (False, "bleed", 1), (False, "frost", 0), (True, "bleed", 0), (True, "frost", 0),
])
def test_manual_facets_use_only_original_matches(scoped_client, monkeypatch, public, effect, total):
    facade = scoped_client.app.state.knowledge_facade
    search = Mock(wraps=facade.search)
    monkeypatch.setattr(facade, "search", search)
    body = {
        "query": "焰星短刃", "entity_types": ["weapon"], "stat_context": "shared",
        "catalog_filters": {"effects": [effect]}, "retain_results": True, "automatic_conditions": False,
    }
    response = _search(scoped_client, body, headers=PROXY if public else {})
    assert len(_ids(response)) == response.json()["total"] == total
    if public:
        # The fixture's local equipment rows cannot prove a public measurement.
        assert response.json()["query_conditions"]["question"]["kind"] == "unsupported"
        assert WEAPON not in response.text
    assert response.json()["facet_scope"] == "strong_matches"
    search.assert_called_once()
    request = search.call_args.args[0]
    assert request.allow_local_descriptions is (not public)
    assert request.retain_results and not request.automatic_conditions
    assert request.stat_context == "shared"
    assert request.condition_branches[0][0].field == "status_buildup." + effect


@pytest.mark.parametrize("facets", [True, False])
def test_type_facets_can_still_count_other_types_without_retaining_relaxed_results(scoped_client, monkeypatch, facets):
    facade = scoped_client.app.state.knowledge_facade
    search = Mock(wraps=facade.search)
    monkeypatch.setattr(facade, "search", search)
    body = {"query": "焰星短刃", "entity_types": ["weapon"], "retain_results": True, "include_facets": facets}
    response = _search(scoped_client, body, headers={})
    assert _ids(response) == [WEAPON]
    assert search.call_count == (2 if facets else 1)
    main = search.call_args_list[0].args[0]
    assert main.entity_types == ("weapon",) and main.retain_results
    if facets:
        relaxed = search.call_args_list[1].args[0]
        assert not relaxed.entity_types and not relaxed.retain_results and relaxed.cursor is None


@pytest.mark.parametrize("public", [False, True])
def test_reentrant_search_does_not_share_request_permissions(site, monkeypatch, public):
    app, _ = site
    facade = app.state.knowledge_facade
    endpoint = next(route.endpoint for route in app.routes if getattr(route, "path", "") == "/v1/search")
    search = facade.search
    calls = []
    responses = {}

    def invoke(forwarded):
        headers = [(b"host", b"127.0.0.1")]
        if forwarded:
            headers.append((b"forwarded", b"for=127.0.0.1"))
        request = Request({"type": "http", "method": "POST", "path": "/v1/search", "scheme": "http",
                           "client": DIRECT["client"], "headers": headers, "app": app, "query_string": b""})
        body = search_routes.SearchBody(query="焰星短刃", retain_results=True, include_facets=False)
        responses[forwarded] = endpoint(request, body, Response()).model_dump()

    def nested(query):
        calls.append(query.allow_local_descriptions)
        if len(calls) == 1:
            invoke(not public)
        return search(query)

    monkeypatch.setattr(facade, "search", nested)
    invoke(public)
    assert calls == [not public, public]
    for forwarded, payload in responses.items():
        hit = payload["groups"][0]["results"][0]
        assert hit["entity_id"] == WEAPON
        assert ("request" in payload) is (not forwarded)
        assert ("evidence" in hit) is (not forwarded)


@pytest.mark.parametrize("endpoint, payload", [
    ("visual", {"query": "焰星"}), ("icon", {"entity_id": WEAPON}),
])
@pytest.mark.parametrize("change", ["none", "service", "reader", "permission"])
def test_media_results_must_still_belong_to_the_mounted_reader(site, monkeypatch, endpoint, payload, change):
    app, client = site
    state = app.state
    key = endpoint + "_search"
    calls = []

    def match(*args, **kwargs):
        calls.append(True)
        if change == "service":
            monkeypatch.setattr(state, key, None)
        elif change == "reader":
            monkeypatch.setattr(state, "catalog_service", copy(state.catalog_service))
        elif change == "permission":
            monkeypatch.setenv("ELDEN_RAG_PUBLIC_BASE_URL", "https://guide.example")
        return [{"entity_id": WEAPON}]

    monkeypatch.setattr(state, key, SimpleNamespace(search=match))
    response = client.post("/v1/" + endpoint + "-search", json=payload)
    assert calls == [True]
    if change == "none":
        assert response.status_code == 200 and response.json()["cards"] == [{"entity_id": WEAPON}]
    else:
        assert response.status_code == 503 and "cards" not in response.json() and WEAPON not in response.text
    assert response.headers["cache-control"] == "private, no-store"
