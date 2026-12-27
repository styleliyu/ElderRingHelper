from __future__ import annotations

import asyncio
import json
from pathlib import Path
from typing import Any

import httpx2
import pytest
from fastapi.testclient import TestClient
from mcp import Client
from mcp.client.streamable_http import streamable_http_client

from elden_rag.answering import AnswerService, FakeProvider
from elden_rag.application import AnswerRuntime, KnowledgeFacade, SearchService
from elden_rag.interfaces.api import create_app
from elden_rag.interfaces.cli import main
from elden_rag.interfaces.mcp import create_mcp_server
from elden_rag.retrieval import SearchRequest
from elden_rag.retrieval.pagination import encode_cursor, filter_hash
from elden_rag.storage import ReadOnlyRepository


PROJECT_ROOT = Path(__file__).resolve().parents[3]
ARTIFACTS = PROJECT_ROOT / "artifacts" / "rag"
KNOWN_ENTITY_ID = "er:weapon:9060000"


def _run(coroutine: Any) -> Any:
    return asyncio.run(coroutine)


async def _call_mcp(
    facade: KnowledgeFacade,
    name: str,
    arguments: dict[str, Any],
) -> Any:
    async with Client(create_mcp_server(facade)) as client:
        return await client.call_tool(name, arguments)


def _result_entity_ids(payload: dict[str, Any]) -> list[str]:
    return [
        result["entity_id"]
        for group in payload["groups"]
        for result in group["results"]
    ]


def _without_sensitive_transport_fields(value: Any) -> Any:
    """Remove only fields that the MCP adapter must not put on its wire."""

    if isinstance(value, dict):
        return {
            key: _without_sensitive_transport_fields(item)
            for key, item in value.items()
            if key
            not in {
                "absolute_path",
                "local_param_row_id",
                "local_path",
                "path",
                "record_id",
                "source_flag_id",
                "source_record_id",
            }
        }
    if isinstance(value, list):
        return [_without_sensitive_transport_fields(item) for item in value]
    return value


@pytest.fixture
def facade(monkeypatch: pytest.MonkeyPatch) -> Any:
    monkeypatch.delenv("ELDEN_RAG_PUBLIC_BASE_URL", raising=False)
    repository = ReadOnlyRepository.open_current(ARTIFACTS)
    active = KnowledgeFacade(SearchService(repository))
    try:
        yield active
    finally:
        repository.close()


def test_frozen_success_matrix_matches_rest_mcp_and_cli(
    facade: KnowledgeFacade,
    capsys: pytest.CaptureFixture[str],
) -> None:
    client = TestClient(create_app(facade=facade), base_url="http://127.0.0.1", client=("127.0.0.1", 3210))

    rest_search = client.post(
        "/v1/search", json={"query": "Ranni", "limit_per_group": 1}
    ).json()
    mcp_search = _run(
        _call_mcp(
            facade,
            "search_knowledge",
            {"request": {"query": "Ranni", "limit_per_group": 1}},
        )
    ).structured_content["data"]
    assert main(["search", "Ranni", "--limit-per-group", "1"]) == 0
    cli_search = json.loads(capsys.readouterr().out)

    search_rows = (rest_search, mcp_search, cli_search)
    assert {row["status"] for row in search_rows} == {rest_search["status"]}
    assert {row["build_id"] for row in search_rows} == {facade.build_id}
    assert {row["next_cursor"] for row in search_rows} == {
        rest_search["next_cursor"]
    }
    assert all(
        _result_entity_ids(row) == _result_entity_ids(rest_search)
        for row in search_rows
    )

    rest_answer = client.post("/v1/answer", json={"query": "Ranni"}).json()
    mcp_answer = _run(
        _call_mcp(
            facade,
            "answer_question",
            {"request": {"query": "Ranni"}},
        )
    ).structured_content["data"]
    assert main(["answer", "Ranni"]) == 0
    cli_answer = json.loads(capsys.readouterr().out)
    answer_rows = (rest_answer, mcp_answer, cli_answer)
    assert {row["status"] for row in answer_rows} == {"provider_error"}
    assert {row["build_id"] for row in answer_rows} == {facade.build_id}
    assert {
        tuple(item["evidence_id"] for item in row["evidence"])
        for row in answer_rows
    } == {tuple(item["evidence_id"] for item in rest_answer["evidence"])}

    rest_detail = client.get(f"/v1/entries/{KNOWN_ENTITY_ID}/detail").json()
    mcp_detail = _run(
        _call_mcp(
            facade,
            "get_entry_detail",
            {"request": {"entity_id": KNOWN_ENTITY_ID}},
        )
    ).structured_content["data"]
    assert main(["entity", KNOWN_ENTITY_ID]) == 0
    cli_detail = json.loads(capsys.readouterr().out)
    detail_rows = (rest_detail, mcp_detail, cli_detail)
    assert {row["status"] for row in detail_rows} == {"found"}
    assert {row["build_id"] for row in detail_rows} == {facade.build_id}
    assert rest_detail["entry"]["entity_id"] == KNOWN_ENTITY_ID
    assert mcp_detail["entry"]["entity_id"] == KNOWN_ENTITY_ID
    assert mcp_detail == rest_detail

    # The old entity endpoint and CLI remain a separate compatibility wire.
    legacy_rest = client.get(f"/v1/entities/{KNOWN_ENTITY_ID}").json()
    assert main(["entity", KNOWN_ENTITY_ID]) == 0
    legacy_cli = json.loads(capsys.readouterr().out)
    assert legacy_rest["status"] == legacy_cli["status"] == "found"
    assert legacy_rest["entity"]["entity_id"] == legacy_cli["entity"]["entity_id"] == KNOWN_ENTITY_ID

    rest_status = client.get("/v1/health").json()
    mcp_status = _run(
        _call_mcp(facade, "get_service_status", {})
    ).structured_content["data"]
    assert main(["diagnostics"]) == 0
    cli_status = json.loads(capsys.readouterr().out)
    assert rest_status["status"] == mcp_status["status"] == cli_status["status"]
    assert rest_status["build_id"] == mcp_status["build_id"] == cli_status["build_id"]
    assert rest_status["profile"] == mcp_status["profile"]
    assert cli_status["retrieval"]["profile"] == rest_status["profile"]


def test_frozen_error_matrix_preserves_business_codes_and_legacy_rest_wires(
    facade: KnowledgeFacade,
    capsys: pytest.CaptureFixture[str],
    tmp_path: Path,
) -> None:
    client = TestClient(create_app(facade=facade), base_url="http://127.0.0.1", client=("127.0.0.1", 3210))

    invalid_rest = client.post(
        "/v1/search", json={"query": "Ranni", "cursor": "not-json"}
    )
    invalid_mcp = _run(
        _call_mcp(
            facade,
            "search_knowledge",
            {"request": {"query": "Ranni", "cursor": "not-json"}},
        )
    )
    assert main(["search", "Ranni", "--cursor", "not-json"]) == 2
    invalid_cli = capsys.readouterr()
    assert invalid_rest.status_code == 422
    # The old REST contract retains invalid_cursor; the shared business code
    # used by MCP and CLI remains invalid_request.
    assert invalid_rest.json()["code"] == "invalid_cursor"
    assert invalid_mcp.structured_content["error"]["code"] == "invalid_request"
    assert "request is invalid" in invalid_cli.err

    request = SearchRequest("Ranni", limit_per_group=1)
    stale = encode_cursor(
        build_id="p1-deadbeefdeadbeef",
        filter_hash_value=filter_hash(request),
        group="groups",
    )
    stale_rest = client.post(
        "/v1/search",
        json={"query": "Ranni", "limit_per_group": 1, "cursor": stale},
    )
    stale_mcp = _run(
        _call_mcp(
            facade,
            "search_knowledge",
            {
                "request": {
                    "query": "Ranni",
                    "limit_per_group": 1,
                    "cursor": stale,
                }
            },
        )
    )
    assert main(
        ["search", "Ranni", "--limit-per-group", "1", "--cursor", stale]
    ) == 3
    stale_cli = capsys.readouterr()
    assert stale_rest.status_code == 409
    assert stale_rest.json()["code"] == "cursor_mismatch"
    assert stale_mcp.structured_content["error"]["code"] == "cursor_mismatch"
    assert "cursor mismatch" in stale_cli.err

    unknown_rest = client.get("/v1/entities/er:missing:1")
    unknown_mcp = _run(
        _call_mcp(
            facade,
            "get_entry_detail",
            {"request": {"entity_id": "er:missing:1"}},
        )
    )
    assert main(["entity", "er:missing:1"]) == 0
    unknown_cli = json.loads(capsys.readouterr().out)
    assert unknown_rest.status_code == 200
    assert unknown_rest.json()["status"] == unknown_cli["status"] == "unknown_entity"
    assert unknown_mcp.structured_content["error"]["code"] == "not_found"

    missing_root = tmp_path / "missing-index"
    unavailable_rest = TestClient(create_app(output_root=missing_root)).post(
        "/v1/search", json={"query": "Ranni"}
    )
    unavailable_mcp = _run(
        _call_mcp(
            KnowledgeFacade(),
            "search_knowledge",
            {"request": {"query": "Ranni"}},
        )
    )
    assert main(["search", "Ranni", "--output-root", str(missing_root)]) == 2
    capsys.readouterr()
    assert unavailable_rest.status_code == 503
    assert unavailable_rest.json()["code"] == "index_not_ready"
    assert unavailable_mcp.structured_content["error"]["code"] == "index_not_ready"


def test_answer_timeout_is_identical_through_rest_and_mcp() -> None:
    repository = ReadOnlyRepository.open_current(ARTIFACTS)
    service = SearchService(repository)
    runtime = AnswerRuntime(
        AnswerService(
            FakeProvider(latency_seconds=1.0),
            search_service=service,
        )
    )
    facade = KnowledgeFacade(service, answer_runtime=runtime)
    try:
        rest = TestClient(create_app(facade=facade)).post(
            "/v1/answer",
            json={"query": "Ranni", "timeout_seconds": 0.01},
        )
        mcp = _run(
            _call_mcp(
                facade,
                "answer_question",
                {"request": {"query": "Ranni", "timeout_seconds": 0.01}},
            )
        )
    finally:
        repository.close()

    assert rest.status_code == 200
    assert rest.json()["status"] == mcp.structured_content["data"]["status"]
    assert rest.json()["error"]["category"] == "provider_timeout"
    assert mcp.structured_content["data"]["error"]["category"] == "provider_timeout"


def test_http_client_disconnect_and_fresh_app_restart_keep_rest_available() -> None:
    async def exercise_one_app() -> None:
        repository = ReadOnlyRepository.open_current(ARTIFACTS)
        app = create_app(facade=KnowledgeFacade(SearchService(repository)))
        try:
            async with app.router.lifespan_context(app):
                async with httpx2.AsyncClient(
                    transport=httpx2.ASGITransport(app=app),
                    base_url="http://127.0.0.1:8000",
                ) as http:
                    for _ in range(2):
                        async with Client(
                            streamable_http_client(
                                "http://127.0.0.1:8000/mcp",
                                http_client=http,
                            )
                        ) as mcp:
                            status = await mcp.call_tool("get_service_status", {})
                            assert status.is_error is False
                        assert (await http.get("/v1/health")).status_code == 200
        finally:
            repository.close()

    # A process restart creates a fresh app/server/session manager. Each app
    # accepts sequential client disconnects and closes its own lifecycle.
    _run(exercise_one_app())
    _run(exercise_one_app())


def test_injected_synthetic_repository_ignores_local_data_root_bait(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    bait_root = tmp_path / "private-local-data"
    bait_root.mkdir()
    (bait_root / "P4_LOCAL_ONLY_BAIT.txt").write_text(
        "P4_LOCAL_ONLY_BAIT", encoding="utf-8"
    )
    monkeypatch.setenv("ELDEN_RAG_DATA_ROOT", str(bait_root))

    repository = ReadOnlyRepository.open_manifest(PROJECT_ROOT / "tests/fixtures/synthetic_release/release-manifest.json", public_only=True)
    app = create_app(SearchService(repository), mcp_enabled=False)
    with TestClient(app, base_url="https://wiki.example", client=("192.0.2.1", 3210)) as client:
        health = client.get("/v1/health")
        search = client.post("/v1/search", json={"query": "P4_LOCAL_ONLY_BAIT"})
        detail = client.get("/v1/entities/demo%3Aweapon%3Aember-blade")

    assert health.status_code == 200
    assert health.json()["profile"] == "local-full"
    assert search.status_code == 200
    assert search.json()["status"] == "no_results"
    assert detail.status_code == 200
    assert detail.json()["entity"]["description"] is None
    combined = health.text + search.text + detail.text
    assert str(bait_root) not in combined
    assert "P4_LOCAL_ONLY_BAIT.txt" not in combined
    repository.close()
