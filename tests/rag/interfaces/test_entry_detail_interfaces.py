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
from elden_rag.storage import CraftingSQLiteBuilder, DetailReadOnlyRepository


def _run(coroutine: Any) -> Any:
    return asyncio.run(coroutine)


def _build_facade(tmp_path: Path) -> tuple[KnowledgeFacade, DetailReadOnlyRepository]:
    result = CraftingSQLiteBuilder(output_root=tmp_path / "detail-v2").build()
    repository = DetailReadOnlyRepository.open_current(result.current_manifest_path.parent)
    return KnowledgeFacade(SearchService(repository)), repository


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


def test_openapi_adds_only_the_three_p5_entry_paths(tmp_path: Path) -> None:
    facade, repository = _build_facade(tmp_path)
    try:
        document = TestClient(create_app(facade=facade, mcp_enabled=False)).get(
            "/v1/openapi.json"
        ).json()
    finally:
        repository.close()

    assert {
        "/v1/entries/{entity_id}/detail",
        "/v1/entries/{entity_id}/relations",
        "/v1/entries/{entity_id}/crafting",
    } <= set(document["paths"])
    assert {"EntryDetail", "RelationGraph", "CraftingLinks"} <= set(
        document["components"]["schemas"]
    )
    assert "/v1/entities/{entity_id}" in document["paths"]
