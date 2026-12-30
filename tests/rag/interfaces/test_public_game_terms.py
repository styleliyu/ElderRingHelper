"""Combined name checks must not depend on locally indexed gameplay descriptions."""
from __future__ import annotations

from dataclasses import replace

import pytest

from elden_rag.retrieval.base import SearchRequest
from elden_rag.retrieval.pagination import filter_hash
from tests.rag.interfaces.test_map_routes_current import current_vanilla
from tests.rag.interfaces.test_public_read import PROXY, site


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


def test_public_numbers_require_the_search_reader_and_never_use_detail_rows(current_vanilla, monkeypatch):
    client = current_vanilla
    catalog = client.app.state.catalog_service
    service = client.app.state.search_service
    structured = service.retrievers["structured"]
    original = structured.matching_configurations
    matched = []

    def check(request, branches):
        assert request.allow_local_descriptions is False
        assert request.allowed_entity_ids == {"er:weapon:9060000"}
        matched.append(request.stat_context)
        return original(request, branches)

    monkeypatch.setattr(structured, "matching_configurations", check)
    monkeypatch.setattr(catalog, "_numeric_ids", lambda *_: pytest.fail("private detail stats must not be queried"))
    filters = {"numeric_conditions": [{"field": "weight", "operator": "lt", "value": 10}]}

    def results(endpoint, constraints):
        body = {"query": "名刀 月隐", "require_all_terms": True}
        body.update({"catalog_filters": constraints, "stat_context": "shared"} if endpoint == "search" else constraints)
        response = client.post("/v1/" + endpoint, headers=PROXY, json=body)
        assert response.status_code == 200
        return response.json()["total"]

    for endpoint in ("search", "catalog"):
        assert results(endpoint, filters) == 1
        assert results(endpoint, {**filters, "weapon_types": ["1"]}) == 0
        with monkeypatch.context() as changed:
            changed.setattr(structured, "repository", catalog.repository)
            assert results(endpoint, filters) == 0
    assert matched == ["shared", "any"]


@pytest.mark.private_current
def test_public_game_name_intersection_scope_and_numeric_filters_are_consistent(current_vanilla):
    client = current_vanilla

    def run(endpoint, query, kind="spirit_ash", scope="all", filters=None, **extra):
        body = {"query": query, "require_all_terms": True, **extra}
        if endpoint == "search":
            body.update(entity_types=[kind], catalog_filters=filters or {}, content_scope=scope)
        else:
            body.update(types=[kind], scope=scope, **(filters or {}))
        response = client.post("/v1/" + endpoint, headers=PROXY, json=body)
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
            assert run(endpoint, "名刀 月隐", "weapon", filters=constraint)[1] == expected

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
