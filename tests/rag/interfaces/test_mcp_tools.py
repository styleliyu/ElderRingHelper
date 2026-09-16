from __future__ import annotations

import asyncio
import json
from pathlib import Path
from typing import Any

import pytest
from mcp import Client

from elden_rag.application import (
    FacadeErrorCode,
    KnowledgeFacade,
    KnowledgeFacadeError,
    SearchService,
)
from elden_rag.domain.answer import AnswerRequest
from elden_rag.interfaces.mcp import (
    MCP_OUTPUT_MAX_BYTES,
    McpAnswerRequest,
    create_mcp_server,
)
from elden_rag.storage import ReadOnlyRepository


def _run(coroutine: Any) -> Any:
    return asyncio.run(coroutine)


class _FakeFacade:
    build_id = "p4-test-build"
    profile = "public-demo"

    def __init__(self) -> None:
        self.calls: list[tuple[str, Any]] = []

    def search_knowledge(self, request: Any) -> dict[str, Any]:
        self.calls.append(("search_knowledge", request))
        return {
            "schema_version": "p1-search-v1",
            "build_id": self.build_id,
            "status": "no_results",
            "request": {"query": request.query},
            "query_plan": {},
            "total": 0,
            "group_totals": {},
            "groups": [],
            "weak_total": 0,
            "weak_results": [],
            "next_cursor": None,
        }

    def answer_question(self, request: Any, *, timeout_seconds: float) -> dict[str, Any]:
        self.calls.append(("answer_question", (request, timeout_seconds)))
        return {
            "schema_version": 1,
            "build_id": self.build_id,
            "query": request.query,
            "status": "no_evidence",
            "answer": None,
            "evidence": [],
            "claims": [],
            "confidence": "uncertain",
        }

    def get_entry_detail(self, request: Any) -> dict[str, Any]:
        self.calls.append(("get_entry_detail", request))
        return {
            "schema_version": "p1-search-v1",
            "build_id": self.build_id,
            "status": "found",
            "entity": {"entity_id": request.entity_id, "name_en": "Moonveil"},
            "aliases": [],
            "facts": [],
            "stats": [],
            "acquisitions": [],
            "evidence": [],
            "relations": [],
            "related_entities": [],
        }

    def get_service_status(self, request: Any = None) -> dict[str, Any]:
        self.calls.append(("get_service_status", request))
        return {
            "schema_version": "p1-search-v1",
            "build_id": self.build_id,
            "status": "ready",
            "profile": self.profile,
        }


async def _call(server: Any, name: str, arguments: dict[str, Any]) -> Any:
    async with Client(server) as client:
        return await client.call_tool(name, arguments)


def test_mcp_server_lists_only_the_approved_read_only_tools() -> None:
    server = create_mcp_server(_FakeFacade())

    tools = _run(server.list_tools())
    assert [tool.name for tool in tools] == [
        "search_knowledge",
        "answer_question",
        "get_entry_detail",
        "get_service_status",
        "get_entry_graph",
        "get_crafting_links",
    ]
    assert all(tool.annotations is not None for tool in tools)
    assert all(tool.annotations.read_only_hint is True for tool in tools)
    assert all(tool.annotations.open_world_hint is False for tool in tools)
    schema_text = json.dumps(
        [
            {
                "name": tool.name,
                "input": tool.input_schema,
                "output": tool.output_schema,
            }
            for tool in tools
        ],
        ensure_ascii=False,
    ).casefold()
    assert "get_entry_graph" in schema_text
    assert "get_crafting_links" in schema_text
    assert '"path"' not in schema_text
    assert '"file"' not in schema_text


def test_mcp_tools_return_structured_data_and_short_text() -> None:
    facade = _FakeFacade()
    server = create_mcp_server(facade)

    results = _run(
        _call(server, "search_knowledge", {"request": {"query": "Ranni"}})
    )
    assert results.is_error is False
    assert results.structured_content is not None
    assert results.structured_content["schema_version"] == "p4-mcp-tools-v1"
    assert results.structured_content["status"] == "ok"
    assert results.structured_content["data"]["status"] == "no_results"
    assert len(results.content) == 1
    assert len(results.content[0].text) < 100
    assert facade.calls[0][0] == "search_knowledge"

    answer = _run(
        _call(
            server,
            "answer_question",
            {"request": {"query": "Ranni", "timeout_seconds": 12}},
        )
    )
    assert answer.is_error is False
    assert answer.structured_content["data"]["status"] == "no_evidence"
    answer_request, timeout = facade.calls[1][1]
    assert isinstance(answer_request, AnswerRequest)
    assert timeout == 12

    detail = _run(
        _call(
            server,
            "get_entry_detail",
            {"request": {"entity_id": "er:weapon:1010000"}},
        )
    )
    assert detail.is_error is False
    assert detail.structured_content["data"]["entity"]["entity_id"] == "er:weapon:1010000"

    status = _run(_call(server, "get_service_status", {}))
    assert status.is_error is False
    assert status.structured_content["data"]["status"] == "ready"
    assert status.structured_content["data"]["profile"] == "public-demo"
    assert status.structured_content["profile"] == "public-demo"


@pytest.fixture
def real_facade() -> Any:
    root = Path(__file__).resolve().parents[3]
    repository = ReadOnlyRepository.open_current(root / "artifacts" / "rag")
    service = SearchService(repository)
    active = KnowledgeFacade(service)
    try:
        yield active
    finally:
        repository.close()


def test_mcp_memory_client_reuses_the_real_facade_contract(real_facade: KnowledgeFacade) -> None:
    async def exercise() -> dict[str, Any]:
        server = create_mcp_server(real_facade)
        async with Client(server) as client:
            search = await client.call_tool(
                "search_knowledge",
                {"request": {"query": "Moonveil", "limit_per_group": 1}},
            )
            detail = await client.call_tool(
                "get_entry_detail",
                {"request": {"entity_id": "er:weapon:1010000"}},
            )
            answer = await client.call_tool(
                "answer_question",
                {"request": {"query": "Moonveil"}},
            )
            status = await client.call_tool("get_service_status", {})
        return {
            "search": search,
            "detail": detail,
            "answer": answer,
            "status": status,
        }

    results = _run(exercise())
    assert results["search"].is_error is False
    assert results["search"].structured_content["data"]["build_id"] == real_facade.build_id
    assert results["search"].structured_content["data"]["status"] in {"ok", "no_results", "ambiguous"}
    assert results["detail"].is_error is False
    assert results["detail"].structured_content["data"]["entry"]["entity_id"] == "er:weapon:1010000"
    assert results["answer"].is_error is False
    assert results["answer"].structured_content["data"]["build_id"] == real_facade.build_id
    assert results["status"].is_error is False
    assert results["status"].structured_content["data"]["build_id"] == real_facade.build_id


def test_mcp_business_errors_are_structured_and_do_not_expose_exception_details() -> None:
    class ErrorFacade(_FakeFacade):
        def get_entry_detail(self, request: Any) -> dict[str, Any]:
            raise KnowledgeFacadeError(
                FacadeErrorCode.NOT_FOUND,
                r"D:\private\internal-error.json",
                build_id=self.build_id,
                profile=self.profile,
            )

    result = _run(
        _call(
            create_mcp_server(ErrorFacade()),
            "get_entry_detail",
            {"request": {"entity_id": "er:missing:1"}},
        )
    )

    assert result.is_error is True
    assert result.structured_content["status"] == "error"
    assert result.structured_content["error"]["code"] == "not_found"
    assert result.structured_content["build_id"] == "p4-test-build"
    wire_text = json.dumps(result.structured_content, ensure_ascii=False).casefold()
    assert "traceback" not in wire_text
    assert "exception" not in wire_text
    assert "d:\\private" not in wire_text
    assert "er:missing:1" not in result.content[0].text


def test_mcp_unexpected_facade_failure_is_safe_and_does_not_reach_sdk_logs(
    caplog: pytest.LogCaptureFixture,
) -> None:
    class ExplodingFacade(_FakeFacade):
        def search_knowledge(self, request: Any) -> dict[str, Any]:
            raise RuntimeError(r"D:\private\implementation.py:42")

    result = _run(
        _call(
            create_mcp_server(ExplodingFacade()),
            "search_knowledge",
            {"request": {"query": "Ranni"}},
        )
    )

    assert result.is_error is True
    assert result.structured_content["error"]["code"] == "internal_error"
    wire_text = json.dumps(result.structured_content, ensure_ascii=False).casefold()
    assert "d:\\private" not in wire_text
    assert "implementation.py" not in wire_text
    assert "traceback" not in wire_text
    log_text = caplog.text.casefold()
    assert "d:\\private" not in log_text
    assert "implementation.py" not in log_text


def test_mcp_input_bounds_are_rejected_by_the_strict_business_models() -> None:
    server = create_mcp_server(_FakeFacade())

    too_many = _run(
        _call(
            server,
            "search_knowledge",
            {"request": {"query": "Ranni", "limit": 10001}},
        )
    )
    assert too_many.is_error is True
    assert too_many.structured_content is None
    assert "traceback" not in too_many.content[0].text.casefold()

    too_long = _run(
        _call(
            server,
            "answer_question",
            {"request": {"query": "Ranni", "timeout_seconds": 301}},
        )
    )
    assert too_long.is_error is True
    assert too_long.structured_content is None


def test_mcp_output_is_bounded_and_marks_clipping() -> None:
    class LargeFacade(_FakeFacade):
        def get_entry_detail(self, request: Any) -> dict[str, Any]:
            return {
                "schema_version": "p1-search-v1",
                "build_id": self.build_id,
                "status": "found",
                "entity": {"entity_id": request.entity_id},
                "huge_text": "专有长文本" * 100000,
                "path": r"D:\private\game\record.json",
            }

    result = _run(
        _call(
            create_mcp_server(LargeFacade()),
            "get_entry_detail",
            {"request": {"entity_id": "er:weapon:1010000"}},
        )
    )
    assert result.structured_content is not None
    payload = result.structured_content
    assert payload["truncated"] is True
    assert len(json.dumps(payload, ensure_ascii=False, separators=(",", ":")).encode()) <= MCP_OUTPUT_MAX_BYTES
    wire_text = json.dumps(payload, ensure_ascii=False)
    assert "D:\\private" not in wire_text
    assert '"path"' not in wire_text


def test_mcp_answer_input_does_not_expose_bundle_file_fields() -> None:
    schema_text = json.dumps(McpAnswerRequest.model_json_schema(), ensure_ascii=False).casefold()
    assert '"path"' not in schema_text
    assert '"file"' not in schema_text
