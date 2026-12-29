"""Local and external clients share services, never a disclosure decision."""
from __future__ import annotations

from pathlib import Path

from fastapi import FastAPI
from fastapi.testclient import TestClient
import pytest

from elden_rag.application import SearchService
from elden_rag.application.configuration_search import ConfigurationQuery
from elden_rag.domain.entry_detail import EntryDetail
from elden_rag.interfaces.api import create_app
from elden_rag.retrieval import SearchRequest
from elden_rag.retrieval.conditions import parse_conditions
from elden_rag.retrieval.equipment_language import form_affinity
from elden_rag.storage import ReadOnlyRepository


ROOT = Path(__file__).resolve().parents[3]
WEAPON = "demo:weapon:ember-blade"
QUERY = {"query": "焰星短刃"}
DIRECT = {"base_url": "http://127.0.0.1", "client": ("127.0.0.1", 3210)}
PROXY = {"Forwarded": "for=127.0.0.1"}


@pytest.fixture
def site(monkeypatch):
    monkeypatch.delenv("ELDEN_RAG_PUBLIC_BASE_URL", raising=False)
    with ReadOnlyRepository.open_manifest(ROOT / "tests/fixtures/synthetic_release/release-manifest.json") as repo:
        app = create_app(SearchService(repo), mcp_enabled=False, detail_enabled=True)
        with TestClient(app, **DIRECT) as local:
            yield app, local


@pytest.mark.parametrize("headers", [
    PROXY, {"X-Forwarded-For": "127.0.0.1"}, {"X-Forwarded-Proto": "https"},
    {"Via": "edge"}, {"X-Real-IP": "::1"}, {"Origin": "https://outside.example"},
    {"Sec-Fetch-Site": "cross-site"}, {"Host": "wiki.example"},
    {"CF-Connecting-IP": "127.0.0.1"}, {"X-Original-Forwarded-For": "127.0.0.1"},
])
def test_proxy_and_foreign_requests_get_player_only_even_on_loopback(site, headers):
    _, local = site
    local_payload = local.post("/v1/search", json=QUERY).json()
    assert local_payload["groups"][0]["results"][0]["entity_id"] == WEAPON
    assert "evidence" in local_payload["groups"][0]["results"][0]
    for suffix in ("", "?view=full", "?view=player"):
        result = local.post("/v1/search" + suffix, headers=headers, json=QUERY)
        assert result.status_code == 200 and "no-store" in result.headers["cache-control"]
        payload = result.json()
        assert payload["total"] == local_payload["total"]
        hit = payload["groups"][0]["results"][0]
        assert hit["entity_id"] == WEAPON
        assert not {"query_plan", "request", "channel_latency_ms"} & payload.keys()
        assert not {"preview", "evidence", "source_refs", "variants", "reasons"} & hit.keys()
    assert local.get(f"/v1/entities/{WEAPON}", headers=headers).status_code == 404
    assert local.get(f"/v1/entities/{WEAPON}").status_code == 200
    assert "request" in local.post("/v1/search?view=full", json=QUERY).json()


def test_external_client_and_public_base_cannot_read_legacy_entities(site, monkeypatch):
    app, local = site
    external = TestClient(app, base_url="http://127.0.0.1", client=("192.0.2.190", 3210))
    try:
        assert external.get(f"/v1/entities/{WEAPON}").status_code == 404
        assert "query_plan" not in external.post("/v1/search?view=full", json=QUERY).json()
        assert local.get(f"/v1/entities/{WEAPON}").status_code == 200
        monkeypatch.setenv("ELDEN_RAG_PUBLIC_BASE_URL", "https://wiki.example")
        assert local.get(f"/v1/entities/{WEAPON}").status_code == 404
        assert "request" not in local.post("/v1/search", json=QUERY).json()
    finally:
        external.close()


def test_player_view_also_drops_preview_derived_hints_and_nested_configuration_evidence(site, monkeypatch):
    app, local = site
    facade = app.state.knowledge_facade
    search = facade.search

    def with_hints(query):
        response = search(query)
        hit = response.groups[0].results[0]
        hit.same_name_hint = "PRIVATE-PREVIEW"
        hit.matching_configurations = [
            {"entity_id": WEAPON, "context": "shared", "values": {
                "weight": 0, "requirements": {"strength": 2, "source": "PRIVATE-RECORD"},
                "preview": "PRIVATE-TEXT",
            }, "evidence": ["PRIVATE-ID"]},
            {"entity_id": WEAPON, "values": {"weight": 999}, "visibility": "local_only"},
            {"entity_id": "demo:weapon:withdrawn", "values": {"weight": 998}},
        ]
        return response

    monkeypatch.setattr(facade, "search", with_hints)
    path = "/v1/search?view=player"
    response = local.post(path, json=QUERY, headers=PROXY)
    assert response.status_code == 200 and "PRIVATE-" not in response.text
    row = response.json()["groups"][0]["results"][0]
    assert not row["same_name_hint"]
    assert row["matching_configurations"] == [
        {"entity_id": WEAPON, "context": "shared", "values": {"weight": 0, "requirements": {"strength": 2}}},
    ]
    assert "PRIVATE-PREVIEW" in local.post(path, json=QUERY).text


def test_proxied_convergence_member_keeps_verified_form_without_promoting_the_null_axis(site, monkeypatch):
    app, local = site
    monkeypatch.setattr(app.state, "dataset_id", "convergence")
    facade = app.state.knowledge_facade
    search = facade.search
    request = SearchRequest("厚重 大剑 +12")
    query = ConfigurationQuery.from_request(request, parse_conditions(request.query).as_dict())
    member = {"entity_id": WEAPON, "affinity": None, "upgrade_level": 12, "context": "shared",
              "values": {"weight": 9.5}, "fact_id": "PRIVATE-FACT", "scaling_revision": "PRIVATE-REVISION"}
    confirmed, = query.selected_rows((member,), form_affinity("affinity:厚重"))
    assert "form_affinity" not in member

    def with_form(query):
        response = search(query)
        response.groups[0].results[0].matching_configurations = [
            confirmed, {**confirmed, "form_affinity": "PRIVATE-INVALID"},
            {**confirmed, "entity_id": "demo:weapon:unlisted"},
            {**confirmed, "affinity": "keen"},
        ]
        return response

    monkeypatch.setattr(facade, "search", with_form)
    response = local.post("/v1/search?view=player", json=QUERY, headers={"Via": "proxy"})
    assert response.status_code == 200 and "PRIVATE-" not in response.text
    valid, unknown, mismatch = response.json()["groups"][0]["results"][0]["matching_configurations"]
    assert valid == {"entity_id": WEAPON, "affinity": None, "form_affinity": "heavy",
                     "upgrade_level": 12, "context": "shared", "values": {"weight": 9.5}}
    assert "form_affinity" not in unknown and "form_affinity" not in mismatch


def _detail(source: str) -> EntryDetail:
    refs = [{"source_id": source, "revision": "PRIVATE-REVISION", "url": "file:///PRIVATE-URL"}]
    return EntryDetail.model_validate({
        "profile": "local-full", "build_id": "example-build",
        "entry": {"entity_id": WEAPON, "entity_type": "weapon", "subcategory": "sword",
                  "detail_kind": "weapon", "name_zh": "焰星短刃", "name_en": "Ember Blade",
                  "description": "PRIVATE-IDENTITY", "aliases": ["PRIVATE-ALIAS"]},
        "links": {"self": f"/v1/entries/{WEAPON}/detail", "legacy_entity": f"/v1/entities/{WEAPON}"},
        "sections": [
            {"kind": "overview", "availability": "available", "context": {}, "source_refs": refs,
             "data": {"description": "概述内容", "facts": [{"evidence": "PRIVATE-FACT"}]}},
            {"kind": "evidence", "availability": "available", "context": {}, "source_refs": refs,
             "data": {"items": [
                 {"evidence_id": "PRIVATE-ID", "evidence_type": "chunk", "language": "en",
                  "evidence_kind": "物品说明", "text": "Ember Blade\n\nAn entry overview.",
                  "owner_entity_id": WEAPON, "source_refs": refs, "context_excerpt": "PRIVATE-EXCERPT"},
                 {"evidence_id": "dialogue", "evidence_type": "chunk", "language": "en",
                  "evidence_kind": "对话片段", "text": "PRIVATE-TEXT",
                  "owner_entity_id": WEAPON, "source_refs": refs},
             ]}},
            {"kind": "geography", "availability": "available", "context": {}, "source_refs": refs,
             "data": {"coverage_note": "PRIVATE-NOTE",
                      "map_image": {"data_uri": "data:image/png;base64,AA==", "alt": "A", "caption": "B"}}},
            {"kind": "weapon", "availability": "available", "context": {}, "source_refs": refs,
             "data": {"stats": [
                 {"weight": 777, "source_refs": [{"source_id": "local_regulation"}]},
                 {"weight": 0, "source_refs": refs},
             ]}},
        ],
    })


@pytest.mark.parametrize("public", [False, True], ids=["local", "public"])
def test_mounted_reader_entries_never_cache_private_results_or_denials(site, public):
    child, _ = site
    parent = FastAPI()
    prefix = "/datasets/convergence"
    parent.mount(prefix, child)
    with TestClient(parent, headers=PROXY.copy() if public else None, **DIRECT) as client:
        base = f"{prefix}/v1/entries/{WEAPON}"
        graph = client.get(base + "/relations")
        recipes = client.get(base + "/crafting")
        missing = client.get(f"{prefix}/v1/entries/demo:weapon:missing/detail")
        assert graph.status_code == (404 if public else 200)
        assert recipes.status_code == 200
        assert missing.status_code == 404
        if public:
            assert recipes.json()["status"] == "restricted_by_profile"
        invalid = client.get(base + "/relations", params={"limit": 0})
        assert invalid.status_code == 422
        for response in (graph, recipes, missing, invalid):
            assert response.headers.get("cache-control") == "private, no-store"


@pytest.mark.parametrize("exposure", ["proxy", "public_base", "external", "public_repository"])
def test_graph_and_recipe_data_require_a_local_reader_before_lookup(site, monkeypatch, exposure):
    app, local = site
    facade = app.state.knowledge_facade
    original = _detail("display-source")
    base = f"/v1/entries/{WEAPON}"
    links = original.links.model_copy(update={"relations": base + "/relations", "crafting": base + "/crafting"})
    original = original.model_copy(update={"links": links})
    monkeypatch.setattr(facade, "get_entry_detail", lambda _: original)
    monkeypatch.setattr(facade, "get_entry_graph", lambda _: pytest.fail("private graph lookup"))
    monkeypatch.setattr(facade, "get_crafting_links", lambda _: pytest.fail("private recipe lookup"))
    assert local.get(base + "/detail").json()["links"] == links.model_dump()
    with monkeypatch.context() as patch:
        if exposure == "public_base":
            patch.setenv("ELDEN_RAG_PUBLIC_BASE_URL", "https://wiki.example")
        elif exposure == "public_repository":
            patch.setattr(app.state.search_service.repository, "public_only", True)
        peer = ("192.0.2.10", 3210) if exposure == "external" else DIRECT["client"]
        remote = TestClient(app, base_url=DIRECT["base_url"], client=peer,
                            headers=PROXY if exposure == "proxy" else {})
        try:
            exposed = remote.get(base + "/detail").json()["links"]
            assert {k for k, v in exposed.items() if v} == {"self"}
            for params in ({}, {"depth": 2, "limit": 1, "cursor": "stale"}):
                graph = remote.get(links.relations, params=params)
                assert graph.status_code == 404 and "no-store" in graph.headers["cache-control"]
            for direction in ("inputs", "outputs", "both"):
                recipes = remote.get(links.crafting, params={"direction": direction, "limit": 1})
                assert recipes.status_code == 200 and "no-store" in recipes.headers["cache-control"]
                data = recipes.json()
                assert data["status"] == "restricted_by_profile" and data["relationship_state"] == "restricted"
                assert not data["links"] and data["total_links"] == 0 and not data["next_cursor"]
            assert remote.get("/v1/entries/demo:weapon:missing/crafting").status_code == 404
        finally:
            remote.close()
    assert local.get(base + "/detail").json()["links"] == links.model_dump()


@pytest.mark.parametrize("source", ["display-source", "local_game_zh_text", "eldenring-local-game-en"])
def test_external_detail_uses_only_shared_chapters_and_owner_language(site, monkeypatch, source):
    app, local = site
    original = _detail(source)
    monkeypatch.setattr(app.state.knowledge_facade, "get_entry_detail", lambda _: original)
    path = f"/v1/entries/{WEAPON}/detail"
    assert "PRIVATE-IDENTITY" in local.get(path).text
    response = local.get(path, headers=PROXY)
    assert response.status_code == 200 and "no-store" in response.headers["cache-control"]
    assert "PRIVATE-" not in response.text and "data:image" not in response.text
    entry = EntryDetail.model_validate(response.json())
    assert not entry.entry.aliases and not entry.mod_item
    sections = {section.kind: section for section in entry.sections if section.data}
    if source == "display-source":
        assert entry.entry.description == "概述内容"
        assert [item.text for item in sections["evidence"].data.items] == ["An entry overview."]
        assert [row.weight for row in sections["weapon"].data.stats] == [0]
    else:
        assert not entry.entry.description and not sections
    assert local.get(path).json() == original.model_dump(mode="json")


def test_restricted_description_can_only_link_the_same_public_catalog(site, monkeypatch):
    app, local = site
    catalog = app.state.catalog_service
    original = _detail("local_game_zh_text").model_copy(update={"build_id": catalog.build_id})
    monkeypatch.setattr(app.state.knowledge_facade, "get_entry_detail", lambda _: original)
    path = f"/v1/entries/{WEAPON}/detail"
    assert "catalog_navigation" not in local.get(path).json()
    response = local.get(path, headers=PROXY)
    assert "PRIVATE-" not in response.text
    navigation = response.json()["catalog_navigation"]
    assert navigation["filters"][0]["value"] == "weapon"
    assert set(navigation) == {"filters", "peers"}
    assert all(set(item) == {"id", "name", "name_en"} and item["id"] != WEAPON
               for item in navigation["peers"])
    for link in navigation["filters"]:
        result = local.post("/v1/catalog", json={link["facet"]: [link["value"]]}, headers=PROXY)
        assert WEAPON in {item["id"] for item in result.json()["items"]}
    monkeypatch.setattr(app.state.knowledge_facade, "get_entry_detail",
                        lambda _: original.model_copy(update={"build_id": "another-build"}))
    assert "catalog_navigation" not in local.get(path, headers=PROXY).json()


def test_removed_article_cannot_resurface_in_cached_or_batch_views(site, monkeypatch):
    app, local = site
    detail = _detail("display-source")
    monkeypatch.setattr(app.state.knowledge_facade, "get_entry_detail", lambda _: detail)
    suggest = {**QUERY, "datasets": ["eldenring"]}
    assert local.post("/v1/entry-suggestions", json=suggest).json()["items"]
    monkeypatch.delitem(app.state.catalog_service.member_ids, WEAPON)
    batch = local.post("/v1/entries/summary", json={"entity_ids": [WEAPON]}, headers=PROXY).json()
    assert batch["items"] == [] and batch["missing_ids"] == [WEAPON]
    assert local.get(f"/v1/entries/{WEAPON}/detail", headers=PROXY).status_code == 404
    assert not local.post("/v1/entry-suggestions", json=suggest, headers=PROXY).json()["items"]
    assert not local.post("/v1/catalog", json=QUERY, headers=PROXY).json()["items"]
    results = local.post("/v1/search", json={**QUERY, "retain_results": True}, headers=PROXY)
    assert results.status_code == 200
    assert WEAPON not in results.text
    assert not results.json()["total"] and not results.json()["next_cursor"]


def test_starting_class_stats_are_a_mapping_and_restricted_sections_are_empty(site, monkeypatch):
    app, local = site
    raw = _detail("display-source").model_dump(mode="json")
    raw["sections"] = [
        {"kind": "starting_class", "availability": "available", "context": {},
         "source_refs": [{"source_id": "reviewed-class"}],
         "data": {"dataset_id": "eldenring", "level": 1, "stats": {"vigor": 10},
                  "guide_note_ids": ["PRIVATE-ID"],
                  "starting_items": [{"name": "PRIVATE-ITEM", "slot": "one", "slot_label": "one",
                                      "entity_id": "demo:goods:withdrawn"}]}},
        {"kind": "weapon", "availability": "restricted_by_profile", "context": {},
         "reason": "PRIVATE-REASON", "source_refs": [{"source_id": "PRIVATE-REF"}]},
    ]
    monkeypatch.setattr(app.state.knowledge_facade, "get_entry_detail", lambda _: EntryDetail.model_validate(raw))
    response = local.get(f"/v1/entries/{WEAPON}/detail", headers=PROXY)
    assert response.status_code == 200 and "PRIVATE-" not in response.text
    starting, restricted = response.json()["sections"]
    assert starting["data"]["stats"] == {"vigor": 10}
    assert restricted["availability"] == "restricted_by_profile" and not restricted["data"]


@pytest.mark.parametrize("mark", [
    {"visibility": "local_only"}, {"availability": "restricted"}, {"publicly_releasable": False},
    {"source_refs": [{"source_id": "withdrawn", "revoked": True}]},
    {"source_refs": [{"source_id": "local", "usage_restrictions": "local_only"}]},
    {"source_refs": [{"source_id": "local", "uses": ["local"], "reviewed": True}]},
])
def test_restricted_names_are_missing_from_public_summaries(site, monkeypatch, mark):
    app, local = site
    repo = app.state.search_service.repository
    row = {"entity_id": WEAPON, "entity_type": "weapon", "name_zh": "PRIVATE-NAME", **mark}
    monkeypatch.setattr(repo, "get_entities_many", lambda _: {WEAPON: row})
    body = {"entity_ids": [WEAPON]}
    exposed = local.post("/v1/entries/summary", json=body, headers=PROXY)
    assert exposed.json()["items"] == [] and exposed.json()["missing_ids"] == [WEAPON]
    assert "PRIVATE-NAME" not in exposed.text
    assert local.post("/v1/entries/summary", json=body).json()["items"][0]["name_zh"] == "PRIVATE-NAME"
