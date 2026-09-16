from __future__ import annotations

import asyncio
import json
from typing import Any

from mcp import Client

from elden_rag.interfaces.mcp import create_mcp_server


def _run(coroutine: Any) -> Any:
    return asyncio.run(coroutine)


class _DetailFacade:
    build_id = "p5-interface-build"
    profile = "local-full"

    def get_entry_detail(self, request: Any) -> dict[str, Any]:
        return {
            "schema_version": "entry-detail-v1",
            "build_id": self.build_id,
            "profile": self.profile,
            "status": "found",
            "entry": {"entity_id": request.entity_id, "name_en": "Moonveil"},
            "sections": [],
            "links": {},
        }

    def get_entry_graph(self, request: Any) -> dict[str, Any]:
        return {
            "schema_version": "relation-graph-v1",
            "build_id": self.build_id,
            "profile": self.profile,
            "center_entity_id": request.entity_id,
            "nodes": [],
            "edges": [],
            "depth": request.depth,
            "limit": request.limit,
            "total_edges": 0,
            "next_cursor": None,
            "coverage": {"note": "bounded reviewed scope"},
            "path": r"D:\private\should-not-be-visible.json",
        }

    def get_crafting_links(self, request: Any) -> dict[str, Any]:
        return {
            "schema_version": "crafting-links-v1",
            "build_id": self.build_id,
            "profile": self.profile,
            "entity_id": request.entity_id,
            "direction": request.direction,
            "status": "empty",
            "links": [],
            "total_links": 0,
            "limit": request.limit,
            "next_cursor": None,
            "is_truncated": False,
            "note": "no links",
            "source_record_id": "private-row",
        }


async def _call(server: Any, name: str, request: dict[str, Any]) -> Any:
    async with Client(server) as client:
        return await client.call_tool(name, {"request": request})


def test_p5_mcp_tools_are_read_only_structured_and_safe() -> None:
    server = create_mcp_server(_DetailFacade())
    tools = _run(server.list_tools())
    assert [tool.name for tool in tools] == [
        "search_knowledge",
        "answer_question",
        "get_entry_detail",
        "get_service_status",
        "get_entry_graph",
        "get_crafting_links",
    ]
    assert all(tool.annotations.read_only_hint is True for tool in tools)
    assert all(tool.annotations.open_world_hint is False for tool in tools)

    graph = _run(
        _call(server, "get_entry_graph", {"entity_id": "er:npc:110600", "depth": 2})
    )
    crafting = _run(
        _call(
            server,
            "get_crafting_links",
            {"entity_id": "er:goods:150", "direction": "inputs"},
        )
    )
    assert graph.is_error is False
    assert graph.structured_content["data"]["center_entity_id"] == "er:npc:110600"
    assert crafting.is_error is False
    assert crafting.structured_content["data"]["status"] == "empty"
    wire = json.dumps(crafting.structured_content, ensure_ascii=False)
    assert "source_record_id" not in wire
    assert "D:\\private" not in json.dumps(graph.structured_content, ensure_ascii=False)


def test_p5_detail_resource_uses_typed_detail_and_schema() -> None:
    async def exercise() -> tuple[str, str]:
        async with Client(create_mcp_server(_DetailFacade())) as client:
            detail = await client.read_resource("eldenring://entries/er:weapon:1010000")
            schema = await client.read_resource("eldenring://schema/entry-detail")
        return detail.contents[0].text, schema.contents[0].text

    detail_text, schema_text = _run(exercise())
    detail = json.loads(detail_text)
    schema = json.loads(schema_text)
    assert detail["data"]["entry"]["entity_id"] == "er:weapon:1010000"
    data_schema = schema["properties"]["data"]["anyOf"][0]
    assert data_schema["properties"]["schema_version"]["const"] == "entry-detail-v1"
    assert "entry" in data_schema["properties"]
