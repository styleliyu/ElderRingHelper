from __future__ import annotations

import asyncio
import json
from pathlib import Path
from typing import Any

import httpx2
from fastapi.testclient import TestClient
from mcp import Client
from mcp.client.streamable_http import streamable_http_client

from elden_rag.application import KnowledgeFacade, SearchService
from elden_rag.interfaces.api import create_app
from elden_rag.storage import ReadOnlyRepository


PROJECT_ROOT = Path(__file__).resolve().parents[3]
ARTIFACTS = PROJECT_ROOT / "artifacts" / "rag"


def _run(coroutine: Any) -> Any:
    return asyncio.run(coroutine)


def test_streamable_http_mount_lists_tools_and_reads_both_resources() -> None:
    repository = ReadOnlyRepository.open_current(ARTIFACTS)
    facade = KnowledgeFacade(SearchService(repository))
    app = create_app(facade=facade)

    async def exercise() -> dict[str, Any]:
        async with app.router.lifespan_context(app):
            async with httpx2.AsyncClient(
                transport=httpx2.ASGITransport(app=app),
                base_url="http://127.0.0.1:8000",
            ) as http:
                async with Client(
                    streamable_http_client(
                        "http://127.0.0.1:8000/mcp",
                        http_client=http,
                    )
                ) as client:
                    tools = await client.list_tools()
                    templates = await client.list_resource_templates()
                    resources = await client.list_resources()
                    entry = await client.read_resource(
                        "eldenring://entries/er:weapon:1010000"
                    )
                    schema = await client.read_resource(
                        "eldenring://schema/entry-detail"
                    )
                    status = await client.call_tool("get_service_status", {})
                    legacy_health = await http.get("/v1/health")
                    return {
                        "tools": [tool.name for tool in tools.tools],
                        "templates": [
                            (item.uri_template, item.mime_type)
                            for item in templates.resource_templates
                        ],
                        "resources": [
                            (item.uri, item.mime_type) for item in resources.resources
                        ],
                        "entry": entry.contents[0],
                        "schema": schema.contents[0],
                        "status": status,
                        "legacy_health": legacy_health,
                    }

    try:
        result = _run(exercise())
    finally:
        repository.close()

    assert result["tools"] == [
        "search_knowledge",
        "answer_question",
        "get_entry_detail",
        "get_service_status",
        "get_entry_graph",
        "get_crafting_links",
    ]
    assert result["templates"] == [
        ("eldenring://entries/{entity_id}", "application/json")
    ]
    assert result["resources"] == [
        ("eldenring://schema/entry-detail", "application/schema+json")
    ]

    entry_payload = json.loads(result["entry"].text)
    assert result["entry"].mime_type == "application/json"
    assert entry_payload["schema_version"] == "entry-detail-v1"
    assert entry_payload["status"] == "ok"
    assert entry_payload["data"]["entry"]["entity_id"] == "er:weapon:1010000"
    assert result["schema"].mime_type == "application/schema+json"
    assert json.loads(result["schema"].text)["properties"]["schema_version"] == {
        "const": "entry-detail-v1"
    }
    assert result["status"].is_error is False
    assert result["legacy_health"].status_code == 200


def test_http_mount_is_closed_without_affecting_legacy_rest(tmp_path: Path) -> None:
    config = tmp_path / "mcp-off.toml"
    config.write_text(
        'schema_version = 1\n'
        'profile = "public-demo"\n\n'
        '[content]\n'
        'scope = "public-demo"\n'
        'allow_proprietary_text = false\n'
        'source = "release-manifest"\n'
        'release_manifest = "demo/public_data/release-manifest.json"\n\n'
        '[mcp]\n'
        'enabled = false\n'
        'http_enabled = true\n'
        'stdio_enabled = true\n',
        encoding="utf-8",
    )
    repository = ReadOnlyRepository.open_current(ARTIFACTS)
    facade = KnowledgeFacade(SearchService(repository))
    app = create_app(facade=facade, config_path=config)

    try:
        with TestClient(app) as client:
            assert app.state.mcp_enabled is False
            assert app.state.mcp_server is None
            assert client.get("/mcp").status_code == 404
            assert client.get("/v1/health").status_code == 200
            assert client.post(
                "/v1/search",
                json={"query": "Moonveil", "limit_per_group": 1},
            ).status_code == 200
    finally:
        repository.close()


def test_http_can_be_disabled_while_stdio_binding_remains_available(tmp_path: Path) -> None:
    config = tmp_path / "http-off.toml"
    config.write_text(
        'schema_version = 1\n'
        'profile = "public-demo"\n\n'
        '[content]\n'
        'scope = "public-demo"\n'
        'allow_proprietary_text = false\n'
        'source = "release-manifest"\n'
        'release_manifest = "demo/public_data/release-manifest.json"\n\n'
        '[mcp]\n'
        'enabled = true\n'
        'http_enabled = false\n'
        'stdio_enabled = true\n',
        encoding="utf-8",
    )
    repository = ReadOnlyRepository.open_current(ARTIFACTS)
    facade = KnowledgeFacade(SearchService(repository))
    app = create_app(facade=facade, config_path=config)
    try:
        with TestClient(app) as client:
            assert app.state.mcp_enabled is True
            assert app.state.mcp_http_enabled is False
            assert app.state.mcp_stdio_enabled is True
            assert app.state.mcp_server is not None
            assert client.get("/mcp").status_code == 404
            assert client.get("/v1/health").status_code == 200
    finally:
        repository.close()
