from __future__ import annotations

import asyncio
from pathlib import Path
from typing import Any

from fastapi.testclient import TestClient
from mcp import Client

from elden_rag.application import KnowledgeFacade, SearchService
from elden_rag.config import Profile
from elden_rag.interfaces.api import create_app
from elden_rag.interfaces.mcp import create_mcp_server
from elden_rag.storage import (
    CraftingSQLiteBuilder,
    DetailReadOnlyRepository,
    ReadOnlyRepository,
)


def _run(coroutine: Any) -> Any:
    return asyncio.run(coroutine)


def _build_facade(tmp_path: Path) -> tuple[KnowledgeFacade, DetailReadOnlyRepository]:
    result = CraftingSQLiteBuilder(output_root=tmp_path / "detail-v2").build()
    repository = DetailReadOnlyRepository.open_current(result.current_manifest_path.parent)
    return KnowledgeFacade(SearchService(repository)), repository


def test_local_full_app_binds_search_v1_and_detail_v2_without_mixing_builds(
    tmp_path: Path,
) -> None:
    CraftingSQLiteBuilder(output_root=tmp_path / "artifacts" / "detail-v2").build()
    config = tmp_path / "local-full.toml"
    config.write_text(
        """schema_version = 1
profile = "local-full"

[content]
scope = "local-full"
allow_proprietary_text = true
source = "environment"
root_env = "ELDEN_RAG_DATA_ROOT"

[detail]
enabled = true
output_root = "artifacts/detail-v2"

[mcp]
enabled = false
http_enabled = false
stdio_enabled = false

[ui]
enabled = false
default_entry = false
""",
        encoding="utf-8",
    )
    root = Path(__file__).resolve().parents[3]
    search_repository = ReadOnlyRepository.open_current(root / "artifacts" / "rag")
    search_service = SearchService(search_repository, profile=Profile.LOCAL_FULL)
    try:
        with TestClient(
            create_app(
                search_service,
                config_path=config,
                project_root=tmp_path,
                mcp_enabled=False,
            )
        ) as client:
            diagnostics = client.get("/v1/diagnostics").json()
            assert diagnostics["build_id"].startswith("p1-")
            random_entry = client.get("/v1/entities/random")
            assert random_entry.status_code == 200
            assert random_entry.json()["build_id"] == diagnostics["detail"]["build_id"]
            assert random_entry.json()["build_id"] != diagnostics["build_id"]
            assert diagnostics["detail"] == {
                "status": "ready",
                "schema_version": 2,
                "build_id": diagnostics["detail"]["build_id"],
                "recipes": 187,
                "recipe_ingredients": 458,
                "relations": 22,
                "crafting_ready": True,
            }
            crafting = client.get(
                "/v1/entries/er:goods:150/crafting",
                params={"direction": "inputs"},
            )
            assert crafting.status_code == 200
            assert crafting.json()["total_links"] > 0
            assert crafting.json()["relationship_state"] == "available"
            assert crafting.json()["build_id"].startswith("p5-")
            ranni = client.get("/v1/entries/er:npc:110600/detail").json()
            evidence = next(
                section for section in ranni["sections"] if section["kind"] == "evidence"
            )["data"]["items"]
            moon_sword = next(
                item for item in evidence if item["title"].startswith("暗月大剑 ·")
            )
            assert moon_sword["evidence_kind"] == "物品说明"
            assert moon_sword["related_entities"][0]["entity_id"] == "er:weapon:3090000"
    finally:
        search_repository.close()


async def _mcp_data(
    facade: KnowledgeFacade,
    tool_name: str,
    request: dict[str, Any],
) -> dict[str, Any]:
    async with Client(create_mcp_server(facade)) as client:
        result = await client.call_tool(tool_name, {"request": request})
    assert result.is_error is False
    assert result.structured_content is not None
    return result.structured_content["data"]


def test_new_rest_and_mcp_projections_are_business_json_equivalent(tmp_path: Path) -> None:
    facade, repository = _build_facade(tmp_path)
    try:
        client = TestClient(create_app(facade=facade, mcp_enabled=False))
        detail_request = {
            "entity_id": "er:weapon:9060000",
            "game_version": "1.17.1",
            "context": "shared",
            "include": ["overview", "weapon", "evidence"],
        }
        rest_detail = client.get(
            "/v1/entries/er:weapon:9060000/detail",
            params=[
                ("game_version", "1.17.1"),
                ("context", "shared"),
                ("include", "overview"),
                ("include", "weapon"),
                ("include", "evidence"),
            ],
        )
        rest_graph = client.get(
            "/v1/entries/er:npc:110600/relations",
            params={"depth": 2, "limit": 2},
        )
        rest_crafting = client.get(
            "/v1/entries/er:goods:150/crafting",
            params={"direction": "inputs", "limit": 10},
        )

        assert rest_detail.status_code == 200
        assert rest_graph.status_code == 200
        assert rest_crafting.status_code == 200
        assert rest_detail.json()["entry"]["entity_id"] == detail_request["entity_id"]
        assert rest_graph.json()["center_entity_id"] == "er:npc:110600"
        assert rest_crafting.json()["status"] == "ok"
        assert rest_crafting.json()["relationship_state"] == "available"

        mcp_detail = _run(_mcp_data(facade, "get_entry_detail", detail_request))
        mcp_graph = _run(
            _mcp_data(
                facade,
                "get_entry_graph",
                {"entity_id": "er:npc:110600", "depth": 2, "limit": 2},
            )
        )
        mcp_crafting = _run(
            _mcp_data(
                facade,
                "get_crafting_links",
                {"entity_id": "er:goods:150", "direction": "inputs", "limit": 10},
            )
        )

        assert mcp_detail == rest_detail.json()
        assert mcp_graph == rest_graph.json()
        assert mcp_crafting == rest_crafting.json()
    finally:
        repository.close()


def test_character_graph_rest_pages_filters_and_preserves_isolates(tmp_path: Path) -> None:
    facade, repository = _build_facade(tmp_path)
    try:
        client = TestClient(create_app(facade=facade, mcp_enabled=False))
        first = client.get("/v1/characters/graph", params={"limit": 100})
        assert first.status_code == 200
        payload = first.json()
        assert payload["coverage"]["available_candidate_count"] == 484
        assert payload["coverage"]["status"] == "incomplete"
        assert payload["coverage"]["reviewed_relation_count"] == 22
        assert len(payload["nodes"]) == 100
        assert payload["next_cursor"]
        assert all(node["relation_review"] == "pending" for node in payload["nodes"])
        assert all(
            {edge["source_entity_id"], edge["target_entity_id"]}
            <= {node["entity_id"] for node in payload["nodes"]}
            for edge in payload["edges"]
        )
        next_page = client.get("/v1/characters/graph", params={"limit": 100, "cursor": payload["next_cursor"]})
        assert next_page.status_code == 200
        assert {node["entity_id"] for node in payload["nodes"]}.isdisjoint(
            node["entity_id"] for node in next_page.json()["nodes"]
        )
        name = client.get("/v1/characters/graph", params={"name": "菈妮"})
        assert name.status_code == 200
        assert any(node["entity_id"] == "er:npc:110600" for node in name.json()["nodes"])
        assert client.get("/v1/characters/graph", params={"relation_type": "unknown"}).status_code == 422
        assert client.get("/v1/characters/graph", params={"limit": 201}).status_code == 422
        assert client.get("/v1/characters/graph", params={"name": "菈妮", "cursor": payload["next_cursor"]}).status_code == 409
    finally:
        repository.close()


def test_new_rest_and_mcp_endpoints_keep_unknown_invalid_and_cursor_errors_stable(
    tmp_path: Path,
) -> None:
    facade, repository = _build_facade(tmp_path)
    try:
        client = TestClient(create_app(facade=facade, mcp_enabled=False))
        for path in (
            "/v1/entries/er:missing:1/detail",
            "/v1/entries/er:missing:1/relations",
            "/v1/entries/er:missing:1/crafting",
        ):
            response = client.get(path)
            assert response.status_code == 404
            assert response.json()["code"] == "not_found"

        assert client.get(
            "/v1/entries/er:npc:110600/relations", params={"depth": 3}
        ).json()["code"] == "invalid_request"
        assert client.get(
            "/v1/entries/er:goods:150/crafting", params={"direction": "unknown"}
        ).json()["code"] == "invalid_request"
        assert client.get(
            "/v1/entries/er:weapon:9060000/detail", params={"include": "unknown"}
        ).json()["code"] == "invalid_request"

        graph_page = client.get(
            "/v1/entries/er:npc:110600/relations",
            params={"depth": 2, "limit": 1},
        ).json()
        assert graph_page["next_cursor"]
        stale_graph = client.get(
            "/v1/entries/er:npc:110600/relations",
            params={"depth": 1, "limit": 1, "cursor": graph_page["next_cursor"]},
        )
        assert stale_graph.status_code == 409
        assert stale_graph.json()["code"] == "cursor_mismatch"

        crafting_page = client.get(
            "/v1/entries/er:goods:20680/crafting",
            params={"direction": "outputs", "limit": 1},
        ).json()
        assert crafting_page["next_cursor"]
        async def call_stale_crafting() -> Any:
            async with Client(create_mcp_server(facade)) as mcp:
                return await mcp.call_tool(
                    "get_crafting_links",
                    {
                        "request": {
                            "entity_id": "er:goods:20680",
                            "direction": "inputs",
                            "limit": 1,
                            "cursor": crafting_page["next_cursor"],
                        }
                    },
                )

        mcp_result = _run(call_stale_crafting())
        assert mcp_result.is_error is True
        assert mcp_result.structured_content["error"]["code"] == "cursor_mismatch"
    finally:
        repository.close()


def test_public_profile_returns_restricted_crafting_instead_of_empty_data(
    tmp_path: Path,
) -> None:
    result = CraftingSQLiteBuilder(output_root=tmp_path / "detail-v2").build()
    repository = DetailReadOnlyRepository.open_current(
        result.current_manifest_path.parent,
        public_only=True,
    )
    facade = KnowledgeFacade(SearchService(repository, profile=Profile.PUBLIC_DEMO))
    try:
        client = TestClient(create_app(facade=facade, mcp_enabled=False))
        rest = client.get("/v1/entries/er:goods:150/crafting")
        assert rest.status_code == 200
        assert rest.json()["status"] == "restricted_by_profile"
        assert rest.json()["relationship_state"] == "restricted"
        assert rest.json()["links"] == []

        mcp = _run(
            _mcp_data(
                facade,
                "get_crafting_links",
                {"entity_id": "er:goods:150"},
            )
        )
        assert mcp == rest.json()

        detail = client.get("/v1/entries/er:weapon:9060000/detail")
        assert detail.status_code == 200
        weapon = next(section for section in detail.json()["sections"] if section["kind"] == "weapon")
        assert weapon["availability"] == "restricted_by_profile"
        assert weapon["data"] is None
    finally:
        repository.close()


def test_openapi_keeps_entry_paths_and_adds_character_graph(tmp_path: Path) -> None:
    facade, repository = _build_facade(tmp_path)
    try:
        document = TestClient(create_app(facade=facade, mcp_enabled=False)).get(
            "/v1/openapi.json"
        ).json()
    finally:
        repository.close()

    assert {
        "/v1/characters/graph",
        "/v1/entries/{entity_id}/detail",
        "/v1/entries/{entity_id}/relations",
        "/v1/entries/{entity_id}/crafting",
    } <= set(document["paths"])
    assert {"EntryDetail", "RelationGraph", "CharacterDirectory", "CraftingLinks"} <= set(
        document["components"]["schemas"]
    )
    assert "/v1/entities/{entity_id}" in document["paths"]
