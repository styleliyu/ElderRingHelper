from __future__ import annotations

import json
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from elden_rag.application import API_SCHEMA_VERSION, SearchService
from elden_rag.config import Profile
from elden_rag.interfaces.api import create_app
from elden_rag.interfaces.cli import main
from elden_rag.retrieval import SearchRequest
from elden_rag.retrieval.pagination import encode_cursor, filter_hash
from elden_rag.storage import ReadOnlyRepository


ROOT = Path(__file__).resolve().parents[3]
ARTIFACTS = ROOT / "artifacts" / "rag"
SNAPSHOT = Path(__file__).with_name("openapi-contract.snapshot.json")


@pytest.fixture
def service() -> SearchService:
    repository = ReadOnlyRepository.open_current(ARTIFACTS)
    active = SearchService(repository)
    try:
        yield active
    finally:
        repository.close()


@pytest.fixture
def client(service: SearchService, monkeypatch) -> TestClient:
    monkeypatch.delenv("ELDEN_RAG_PUBLIC_BASE_URL", raising=False)
    return TestClient(create_app(service), base_url="http://127.0.0.1", client=("127.0.0.1", 3210))


def _entity_order(payload: dict) -> list[str]:
    return [
        result["entity_id"]
        for group in payload["groups"]
        for result in group["results"]
    ]


@pytest.mark.parametrize("query", ["月隐", "武器", "zzxx-never-here-7119"])
def test_player_search_preserves_display_fields_without_serializing_full_evidence(client, query):
    body = {"query": query, "limit": 4, "retain_results": True}
    full = client.post("/v1/search", json=body)
    compact = client.post("/v1/search?view=player", json=body)
    assert compact.status_code == full.status_code == 200
    source, projected = full.json(), compact.json()
    assert "query_plan" in source and "request" in source
    assert "request" not in projected and "query_plan" not in projected
    assert _entity_order(source) == _entity_order(projected)
    keys = {
        "schema_version", "build_id", "status", "total", "next_cursor", "ordered_result_ids", "query_conditions",
        "facets", "facet_scope", "scope_adjusted", "scope_capability", "degraded_reason",
        "requested_scope", "effective_scope",
    }
    assert set(projected) == keys | {"groups", "weak_results"}
    assert {key: source[key] for key in keys} == {key: projected[key] for key in keys}
    row_keys = {
        "group_id", "entity_id", "entity_type", "display_name", "name_en", "hit_channels",
        "image", "equipment_hint", "article_entity_id", "article_name", "matching_configurations",
        "same_name_hint", "disambiguation_hint", "disambiguation_hint_en", "mod_diff",
    }
    for left, right in zip(source["groups"], projected["groups"], strict=True):
        assert (left["name"], left["total"]) == (right["name"], right["total"])
    for data in (source, projected):
        data["groups"].append({"results": data["weak_results"]})
    for left, right in zip(source["groups"], projected["groups"], strict=True):
        for original, player in zip(left["results"], right["results"], strict=True):
            assert "evidence" in original
            assert player == {key: original[key] for key in row_keys}
    assert len(compact.content) < len(full.content)


def test_search_rejects_unknown_projection_without_affecting_full_response(client):
    body = {"query": "月隐"}
    assert client.post("/v1/search?view=unrecognized", json=body).status_code == 422
    assert "query_plan" in client.post("/v1/search?view=full", json=body).json()


@pytest.mark.parametrize("enabled", [True, False])
def test_serving_hybrid_bad_manifest_or_explicit_disable_preserves_name_search(tmp_path, monkeypatch, enabled):
    monkeypatch.setenv("ELDEN_RAG_DATA_ROOT", str(ROOT / "data"))
    manifest = tmp_path / "invalid-vector.json"
    manifest.write_text("{}", encoding="utf-8")
    with SearchService.open(output_root=ARTIFACTS, project_root=ROOT,
                            config_path=ROOT / "config/rag/local-full.toml",
                            vector_manifest_path=manifest, hybrid_enabled=enabled) as active:
        response = active.search(SearchRequest("月隐"))
        assert response.status == "ok"
        assert response.retrieval_profile == "p1"
        assert active.vector_retriever is None
        assert response.ordered_result_ids[0] == "er:weapon:9060000"


def test_partial_names_outrank_text_mentions_and_single_cjk_is_searchable(
    service: SearchService,
) -> None:
    broad = service.search(SearchRequest("大剑", limit=50, limit_per_group=30))
    weapon_group = next(group for group in broad.groups if group.name == "weapon")
    names = [result.display_name for result in weapon_group.results]

    assert names[0] == "大剑"
    assert "混种大剑" in names
    assert all("大剑" in name for name in names[:10])
    assert weapon_group.results[0].evidence[0].text is not None
    assert weapon_group.results[0].evidence[0].text.splitlines()[0] == "大剑"

    single = service.search(SearchRequest("龙", limit=50, limit_per_group=20))
    single_names = [
        result.display_name
        for group in single.groups
        for result in group.results
    ]
    assert single.status == "ok"
    assert single_names
    assert all("龙" in name for name in single_names)


def test_cli_and_api_share_order_evidence_and_version(
    client: TestClient, capsys
) -> None:
    api = client.post(
        "/v1/search", json={"query": "Ranni", "limit_per_group": 1}
    )
    assert api.status_code == 200
    api_payload = api.json()

    assert main(["search", "Ranni", "--limit-per-group", "1"]) == 0
    cli_payload = json.loads(capsys.readouterr().out)

    assert cli_payload["schema_version"] == API_SCHEMA_VERSION
    assert cli_payload["build_id"] == api_payload["build_id"]
    assert api_payload["query_plan"]["diagnostics"]["config_path"] == (
        "config/rag/query-rules.toml"
    )
    assert _entity_order(cli_payload) == _entity_order(api_payload)
    assert cli_payload["groups"][0]["results"][0]["evidence"] == (
        api_payload["groups"][0]["results"][0]["evidence"]
    )


def test_business_statuses_and_entity_lookup_are_http_200(client: TestClient) -> None:
    no_results = client.post(
        "/v1/search", json={"query": "zzzxqvnonexistenttoken987654321"}
    )
    ambiguous = client.post("/v1/search", json={"query": "拉塔恩"})
    unknown = client.get("/v1/entities/er:missing:1")

    assert no_results.status_code == 200
    assert no_results.json()["status"] == "no_results"
    assert ambiguous.status_code == 200
    assert ambiguous.json()["status"] == "ambiguous"
    assert unknown.status_code == 200
    assert unknown.json()["status"] == "unknown_entity"
    assert unknown.json()["build_id"]
    assert unknown.json()["aliases"] == []
    assert unknown.json()["stats"] == []


def test_detail_rollback_switch_removes_only_additive_routes(
    service: SearchService,
) -> None:
    client = TestClient(create_app(service, detail_enabled=False, mcp_enabled=False),
                        base_url="http://127.0.0.1", client=("127.0.0.1", 3210))

    assert client.get("/v1/entities/er:weapon:9060000").status_code == 200
    for path in (
        "/v1/characters/graph",
        "/v1/entries/er:weapon:9060000/detail",
        "/v1/entries/er:weapon:9060000/relations",
        "/v1/entries/er:weapon:9060000/crafting",
    ):
        assert client.get(path).status_code == 404
    openapi_paths = client.get("/v1/openapi.json").json()["paths"]
    assert "/v1/characters/graph" not in openapi_paths
    assert "/v1/entries/{entity_id}/detail" not in openapi_paths
    assert "/v1/entries/{entity_id}/relations" not in openapi_paths
    assert "/v1/entries/{entity_id}/crafting" not in openapi_paths


def test_entity_detail_includes_aliases_stats_and_related_entities(
    client: TestClient,
) -> None:
    weapon = client.get("/v1/entities/er:weapon:9060000")
    character = client.get("/v1/entities/er:npc:110600")

    assert weapon.status_code == 200
    weapon_payload = weapon.json()
    assert weapon_payload["status"] == "found"
    assert weapon_payload["entity"]["name_en"] == "Moonveil"
    assert {item["alias"] for item in weapon_payload["aliases"]} >= {
        "名刀月隐",
        "Moonveil",
    }
    assert weapon_payload["stats"][0]["requirements"] == {
        "dexterity": 18,
        "intelligence": 23,
        "strength": 12,
    }

    assert character.status_code == 200
    character_payload = character.json()
    related_ids = {item["entity_id"] for item in character_payload["related_entities"]}
    assert character_payload["relations"]
    assert "er:npc:121600" in related_ids


def test_configured_empty_marker_returns_a_business_empty_result(service: SearchService) -> None:
    response = service.search(SearchRequest("黄金树打印机"))

    assert response.status == "no_results"
    assert response.total == 0
    assert response.query_plan["intent"] == "empty"


def test_acquisition_anchor_keeps_type_word_and_relations_include_both_ends(
    service: SearchService,
) -> None:
    item = service.search(SearchRequest("双头剑护符在哪里", entity_types=("talisman",)))
    relation = service.search(SearchRequest("拉卡德是谁的孩子"))
    item_ids = {result.entity_id for group in item.groups for result in group.results}
    relation_ids = {
        entity_id
        for group in relation.groups
        for result in group.results
        for entity_id in (result.entity_id, *(variant["entity_id"] for variant in result.variants))
    }

    assert "er:accessory:2120" in item_ids
    assert "er:npc:904710001" in relation_ids
    assert "er:npc:902190000" in relation_ids
    assert any(
        evidence.evidence_id == "rel:rykard:child_of:radagon"
        for group in relation.groups
        for result in group.results
        for evidence in result.evidence
    )


def test_relation_question_preserves_curated_plot_inference(service: SearchService) -> None:
    response = service.search(SearchRequest("赛尔维斯与菈妮敌对吗"))
    rows = [result for group in response.groups for result in group.results]
    relation_evidence = [
        evidence
        for result in rows
        for evidence in result.evidence
        if evidence.evidence_id == "rel:seluvis:hostile_to:ranni"
    ]

    assert {result.entity_id for result in rows[:2]} == {
        "er:npc:130700",
        "er:npc:110600",
    }
    assert relation_evidence
    assert all(
        evidence.structured_fact is not None
        and evidence.structured_fact["certainty"] == "high"
        and evidence.structured_fact["assertion_type"] == "plot_inference"
        and evidence.structured_fact["inference_note"]
        for evidence in relation_evidence
    )


def test_invalid_and_stale_cursors_have_distinct_statuses(client: TestClient) -> None:
    request = SearchRequest("Ranni", limit_per_group=1)
    stale = encode_cursor(
        build_id="p1-deadbeefdeadbeef",
        filter_hash_value=filter_hash(request),
        group="groups",
    )

    invalid_request = client.post("/v1/search", json={"query": " "})
    invalid_cursor = client.post(
        "/v1/search", json={"query": "Ranni", "cursor": "not-json"}
    )
    stale_cursor = client.post(
        "/v1/search", json={"query": "Ranni", "limit_per_group": 1, "cursor": stale}
    )

    assert invalid_request.status_code == 422
    assert invalid_request.json()["code"] == "invalid_request"
    assert invalid_cursor.status_code == 422
    assert invalid_cursor.json()["code"] == "invalid_cursor"
    assert stale_cursor.status_code == 409
    assert stale_cursor.json()["code"] == "cursor_mismatch"


def test_grouped_cursor_preserves_totals_and_has_no_page_overlap(
    client: TestClient,
) -> None:
    first = client.post(
        "/v1/search", json={"query": "fire", "limit_per_group": 1}
    ).json()
    assert first["next_cursor"] is not None
    second = client.post(
        "/v1/search",
        json={
            "query": "fire",
            "limit_per_group": 1,
            "cursor": first["next_cursor"],
        },
    ).json()

    assert second["group_totals"] == first["group_totals"]
    assert set(_entity_order(first)).isdisjoint(_entity_order(second))


def test_missing_index_is_503_but_version_remains_available(tmp_path: Path) -> None:
    client = TestClient(create_app(output_root=tmp_path / "missing"))

    health = client.get("/v1/health")
    search = client.post("/v1/search", json={"query": "Ranni"})
    version = client.get("/v1/version")

    assert health.status_code == 503
    assert search.status_code == 503
    assert health.json()["code"] == "index_not_ready"
    assert version.status_code == 200
    assert version.json()["build_id"] is None
    assert version.json()["schema_version"] == API_SCHEMA_VERSION


def test_public_profile_cannot_read_restricted_text() -> None:
    repository = ReadOnlyRepository.open_current(ARTIFACTS, public_only=True)
    service = SearchService(repository, profile=Profile.LOCAL_FULL)
    try:
        response = service.search(SearchRequest("Ranni"))
        entity = service.get_entity("er:npc:110600")
    finally:
        repository.close()

    assert response.status == "no_results"
    assert response.total == 0
    assert entity.entity is not None
    assert entity.entity["description"] is None
    assert entity.entity["source_refs"] == []
    assert entity.facts == []
    assert entity.stats == []
    assert entity.acquisitions == []
    assert entity.evidence == []
    assert "quote" not in json.dumps(entity.relations, ensure_ascii=False)
    assert '"path"' not in json.dumps(entity.relations, ensure_ascii=False)


def test_openapi_contract_matches_snapshot(client: TestClient) -> None:
    document = client.get("/v1/openapi.json").json()
    expected = json.loads(SNAPSHOT.read_text(encoding="utf-8"))
    actual_paths = {
        path: {
            method: sorted(
                status
                for status in definition["responses"]
                if status in set(statuses)
            )
            for method, statuses in methods.items()
            for definition in [document["paths"][path][method]]
        }
        for path, methods in expected["paths"].items()
    }
    available_schemas = document["components"]["schemas"]

    assert actual_paths == expected["paths"]
    assert all(name in available_schemas for name in expected["schemas"])
