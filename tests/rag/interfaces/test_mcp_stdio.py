from __future__ import annotations

import asyncio
from pathlib import Path
import sys
from typing import Any

from mcp import Client, StdioServerParameters


PROJECT_ROOT = Path(__file__).resolve().parents[3]


def _run(coroutine: Any) -> Any:
    return asyncio.run(coroutine)


def test_stdio_subprocess_initializes_lists_calls_reads_and_closes() -> None:
    async def exercise() -> dict[str, Any]:
        parameters = StdioServerParameters(
            command=sys.executable,
            args=["-m", "elden_rag.interfaces.cli", "mcp-stdio"],
            cwd=PROJECT_ROOT,
        )
        async with Client(parameters) as client:
            tools = await client.list_tools()
            status = await client.call_tool("get_service_status", {})
            templates = await client.list_resource_templates()
            schema = await client.read_resource(
                "eldenring://schema/entry-detail"
            )
            entry = await client.read_resource(
                "eldenring://entries/er:weapon:1010000"
            )
            return {
                "tools": [tool.name for tool in tools.tools],
                "status": status,
                "templates": [item.uri_template for item in templates.resource_templates],
                "schema": schema.contents[0],
                "entry": entry.contents[0],
            }

    result = _run(exercise())
    assert result["tools"] == [
        "search_knowledge",
        "answer_question",
        "get_entry_detail",
        "get_service_status",
        "get_entry_graph",
        "get_crafting_links",
    ]
    assert result["status"].is_error is False
    assert result["templates"] == ["eldenring://entries/{entity_id}"]
    assert result["schema"].mime_type == "application/schema+json"
    assert result["entry"].mime_type == "application/json"
