"""Exercise the CLI and ASGI transport without a listener or a private index."""
from __future__ import annotations

import asyncio
from contextlib import asynccontextmanager, nullcontext
from copy import copy
import json
from types import SimpleNamespace
from unittest.mock import Mock

from fastapi import FastAPI
from fastapi.testclient import TestClient
import httpx2
from mcp import Client
from mcp.client.streamable_http import streamable_http_client
import pytest

from elden_rag.application import SearchService
from elden_rag.application.crafting_service import CraftingService
from elden_rag.application.entry_detail_service import EntryDetailService
from elden_rag.application.facade import KnowledgeFacade
from elden_rag.application.relation_graph_service import RelationGraphService
from elden_rag.interfaces import api, cli, mcp
from elden_rag.storage import ReadOnlyRepository
from tests.rag.interfaces.test_mcp_tools import _FakeFacade
from tests.rag.interfaces.test_public_read import DIRECT, PROXY, ROOT, WEAPON
from tests.rag.release.test_wiki_recovery import MOD, _mount, _release


pytestmark = pytest.mark.synthetic_contract


@pytest.mark.parametrize("mode", ["ready", "disabled", "offline", "error"])
def test_cli_stdio_always_finishes_the_owning_lifespan(monkeypatch, capsys, mode):
    events = []
    search = Mock()

    @asynccontextmanager
    async def lifespan(app):
        events.append("open")
        try:
            yield
        finally:
            events.append("shutdown")
            if app.state.search_service is not None:
                app.state.search_service.close()

    async def transport():
        events.append("stdio")
        if mode == "error":
            raise OSError("pipe closed")

    app = FastAPI(lifespan=lifespan)
    app.state.mcp_stdio_enabled = mode != "disabled"
    app.state.mcp_server = SimpleNamespace(run_stdio_async=transport, run=lambda _: asyncio.run(transport()))
    app.state.search_service = None if mode == "offline" else search
    factory = Mock(return_value=app)
    monkeypatch.setattr(api, "create_app", factory)
    assert cli.main(["mcp-stdio"]) == (0 if mode == "ready" else 2)
    assert factory.call_args.kwargs["mcp_http_enabled"] is False
    assert events == (["open", "shutdown"] if mode in {"disabled", "offline"} else ["open", "stdio", "shutdown"])
    assert search.close.call_count == int(mode != "offline")
    output = capsys.readouterr()
    assert not output.out and bool(output.err) == (mode != "ready")


@pytest.fixture
def local_app(monkeypatch):
    monkeypatch.delenv("ELDEN_RAG_PUBLIC_BASE_URL", raising=False)
    with ReadOnlyRepository.open_manifest(ROOT / "tests/fixtures/synthetic_release/release-manifest.json") as repo:
        yield api.create_app(SearchService(repo), mcp_enabled=True, mcp_http_enabled=True, detail_enabled=True)


def test_http_transport_rechecks_public_access_before_session_dispatch(local_app, monkeypatch):
    with TestClient(local_app, base_url="http://127.0.0.1:8000", client=DIRECT["client"]) as client:
        assert "/mcp" in client.get("/llms.txt").text
        assert client.get("/v1/diagnostics").json()["capabilities"]["mcp_http"]
        with monkeypatch.context() as patch:
            patch.setattr(local_app.state, "mcp_http_app", None)
            assert client.post("/mcp", json={}).status_code == 404
            assert not client.get("/v1/diagnostics").json()["capabilities"]["mcp_http"]
            assert "/mcp" not in client.get("/llms.txt").text
        assert "/mcp" in client.get("/llms.txt").text
        assert "no-store" in client.post("/mcp", json={}).headers["cache-control"]
        for headers in (PROXY, {"X-Real-IP": "127.0.0.1"}, {"Origin": "https://outside.example"}):
            for path in ("/mcp", "/mcp/"):
                response = client.post(path, headers=headers, json={})
                assert response.status_code == 404
                assert response.headers["cache-control"] == "private, no-store"
                assert "mcp-session-id" not in response.headers
            llms = client.get("/llms.txt", headers=headers)
            assert "/mcp" not in llms.text and llms.headers["cache-control"] == "private, no-store"
            assert not client.get("/v1/diagnostics", headers=headers).json()["capabilities"]["mcp_http"]
        assert "/mcp" in client.get("/llms.txt").text
        with monkeypatch.context() as patch:
            patch.setattr(local_app.state.catalog_service, "_closed", True)
            assert client.post("/mcp", json={}).status_code == 404
            assert "/mcp" not in client.get("/llms.txt").text
        monkeypatch.setenv("ELDEN_RAG_PUBLIC_BASE_URL", "https://guide.example")
        assert client.post("/mcp", json={}).status_code == 404


def test_public_mcp_policy_requires_both_a_split_reader_and_bound_transport(local_app, monkeypatch):
    with TestClient(local_app, **DIRECT) as client:
        def diagnostics(headers):
            return client.get("/v1/diagnostics", headers=headers).json()

        assert "mcp_http_policy" not in diagnostics(PROXY)
        monkeypatch.setattr(local_app.state, "detail_projection_service", object())
        assert "mcp_http_policy" not in diagnostics({})
        public = diagnostics(PROXY)
        assert public["mcp_http_policy"] == "public_split_mounted_v1"
        assert not public["capabilities"]["mcp_http"]
        assert client.post("/mcp", headers=PROXY, json={}).status_code == 404
        monkeypatch.setattr(local_app.state, "mcp_http_app", None)
        assert "mcp_http_policy" not in diagnostics(PROXY)


def test_http_sdk_and_rest_read_the_same_synthetic_entry_locally(local_app):
    async def exercise():
        base = "http://127.0.0.1:8000"
        async with local_app.router.lifespan_context(local_app), httpx2.AsyncClient(
            transport=httpx2.ASGITransport(app=local_app), base_url=base,
        ) as http:
            async with Client(streamable_http_client(base + "/mcp", http_client=http)) as client:
                rest = await http.get(f"/v1/entries/{WEAPON}/detail")
                resource = await client.read_resource("eldenring://entries/" + WEAPON)
                tool = await client.call_tool("get_entry_detail", {"request": {"entity_id": WEAPON}})
                assert rest.status_code == 200 and not tool.is_error
                for payload in (json.loads(resource.contents[0].text), tool.structured_content):
                    assert payload["data"]["entry"]["entity_id"] == rest.json()["entry"]["entity_id"] == WEAPON
                    assert payload["data"]["build_id"] == rest.json()["build_id"]

    asyncio.run(exercise())


@pytest.mark.parametrize("path", ["/mcp", "/mcp/"])
@pytest.mark.parametrize("stage", ["start", "body", "stream"])
def test_http_transport_stops_after_public_file_withdrawal(tmp_path, monkeypatch, stage, path):
    monkeypatch.delenv("ELDEN_RAG_PUBLIC_BASE_URL", raising=False)
    with ReadOnlyRepository.open_manifest(
        ROOT / "tests/fixtures/synthetic_release/release-manifest.json", public_only=True,
    ) as reader:
        app = api.create_app(SearchService(reader), project_root=tmp_path, mcp_enabled=True, mcp_http_enabled=True)
        dispatched = []

        async def transport(scope, receive, send):
            dispatched.append(scope["app"])
            scope["app"] = object()  # Starlette replaces the outer app on dispatch.
            stream = stage == "stream"
            headers = [(b"mcp-session-id", b"synthetic")]
            if stream:
                headers.append((b"content-type", b"text/event-stream"))
            else:
                headers.extend([(b"content-type", b"application/json"), (b"content-length", b"7")])
            if stage == "start":
                monkeypatch.setattr(reader, "verified_database_identity", None)
            await send({"type": "http.response.start", "status": 200, "headers": headers})
            if stream:
                await send({"type": "http.response.body", "body": b": ready\n\n", "more_body": True})
            if stage in {"body", "stream"}:
                monkeypatch.setattr(reader, "verified_database_identity", None)
            await send({"type": "http.response.body", "body": b"private"})

        monkeypatch.setattr(app.state.mcp_http_app, "transport", transport)
        with TestClient(app, **DIRECT) as client:
            assert "/mcp" in client.get("/llms.txt", headers=PROXY).text
            response = client.post(path, headers=PROXY, json={})
            assert dispatched == [app]
            assert response.content == (b": ready\n\n" if stage == "stream" else b"")
            assert "no-store" in response.headers["cache-control"]
            if stage != "stream":
                assert response.status_code == 404 and "mcp-session-id" not in response.headers
            assert "/mcp" not in client.get("/llms.txt", headers=PROXY).text
            assert client.post(path, headers=PROXY, json={}).status_code == 404
            assert dispatched == [app]


@pytest.mark.parametrize("owner", ["knowledge_facade", "mcp_http_app", "mcp_http_enabled", "remove_http_app"])
def test_http_local_transport_rechecks_the_original_facade(local_app, monkeypatch, owner):
    async def transport(scope, receive, send):
        if owner == "remove_http_app":
            monkeypatch.delattr(local_app.state, "mcp_http_app")
        else:
            monkeypatch.setattr(local_app.state, owner, _FakeFacade() if owner == "knowledge_facade" else None)
        await send({"type": "http.response.start", "status": 200, "headers": []})
        await send({"type": "http.response.body", "body": b"old"})

    monkeypatch.setattr(local_app.state.mcp_http_app, "transport", transport)
    with TestClient(local_app, **DIRECT) as client:
        response = client.post("/mcp", json={})
        assert response.status_code == 404 and not response.content
        assert "no-store" in response.headers["cache-control"]


def _memory_search(app, body):
    async def exercise():
        async with Client(app.state.mcp_server) as client:
            return await client.call_tool("search_knowledge", {"request": body})

    return asyncio.run(exercise())


@pytest.mark.parametrize("all_terms", [False, True])
def test_local_search_agrees_across_rest_mcp_and_cli(local_app, monkeypatch, capsys, all_terms):
    service = local_app.state.search_service
    monkeypatch.setattr(SearchService, "open", Mock(return_value=nullcontext(service)))
    query = "焰星 短刃" if all_terms else "焰星短刃"
    body = {"query": query, "require_all_terms": all_terms, "entity_types": ["weapon"],
            "limit_per_group": 1, "stat_context": "shared"}
    argv = ["search", query, "--entity-type", "weapon", "--limit-per-group", "1", "--stat-context", "shared"]
    with TestClient(local_app, **DIRECT) as client:
        response = client.post("/v1/search", json=body)
        assert response.status_code == 200
        rest = response.json()
        tool = _memory_search(local_app, body)
        assert not tool.is_error
        assert cli.main(argv + (["--require-all-terms"] if all_terms else [])) == 0
        terminal = json.loads(capsys.readouterr().out)
        for payload in (rest, tool.structured_content["data"], terminal):
            assert payload["build_id"] == service.build_id
            assert payload["total"] == 1 and payload["status"] == rest["status"]
            assert [row["entity_id"] for group in payload["groups"] for row in group["results"]] == [WEAPON]
            assert payload.get("next_cursor") is None


@pytest.mark.parametrize("adapter", ["rest", "cli", "mcp"])
@pytest.mark.parametrize("during", [False, True])
def test_local_search_rechecks_withdrawal_across_adapters(local_app, monkeypatch, capsys, adapter, during):
    service = local_app.state.search_service
    monkeypatch.setattr(SearchService, "open", Mock(return_value=nullcontext(service)))
    original = service.search
    manifest = service.repository._current_manifest

    def withdraw():
        monkeypatch.setitem(manifest, "options", {**manifest.get("options", {}), "revoked": True})

    def read(*args, **kwargs):
        result = original(*args, **kwargs)
        withdraw()
        return result

    guarded = Mock(side_effect=read)
    monkeypatch.setattr(service, "search", guarded)
    if not during:
        withdraw()
    query = "焰星短刃"
    with TestClient(local_app, **DIRECT) as client:
        if adapter == "rest":
            result = client.post("/v1/search", json={"query": query})
            assert result.status_code == 503 and WEAPON not in result.text
        elif adapter == "cli":
            assert cli.main(["search", query]) == 2
            captured = capsys.readouterr()
            assert not captured.out and captured.err and WEAPON not in captured.err
        else:
            tool = _memory_search(local_app, {"query": query})
            assert tool.is_error and tool.structured_content["error"]["code"] == "data_unavailable"
            assert not tool.structured_content["data"] and WEAPON not in json.dumps(tool.structured_content)
    assert guarded.call_count == int(during)


def test_mcp_resource_discarded_if_its_binding_changes_then_recovers(local_app, monkeypatch):
    server = local_app.state.mcp_server
    facade = local_app.state.knowledge_facade
    original = facade.get_entry_detail

    def replacing(request):
        result = original(request)
        mcp.update_mcp_server_facade(server, _FakeFacade())
        return result

    async def read(client):
        response = await client.read_resource("eldenring://entries/" + WEAPON)
        return json.loads(response.contents[0].text)

    async def exercise():
        async with Client(server) as client:
            assert (await read(client))["data"]["entry"]["entity_id"] == WEAPON
            with monkeypatch.context() as patch:
                patch.setattr(facade, "get_entry_detail", replacing)
                revoked = await read(client)
                assert revoked["error"]["code"] == "data_unavailable"
                assert not revoked["data"] and WEAPON not in json.dumps(revoked)
            mcp.update_mcp_server_facade(server, facade)
            assert (await read(client))["data"]["entry"]["entity_id"] == WEAPON

    with TestClient(local_app, **DIRECT):
        asyncio.run(exercise())


@pytest.mark.parametrize("tool", ["get_entry_detail", "get_entry_graph", "get_crafting_links", "resource"])
@pytest.mark.parametrize("when", ["before", "during", "rebind"])
def test_mcp_checks_the_independent_reader_used_by_each_tool(local_app, monkeypatch, tool, when):
    async def read(client):
        if tool == "resource":
            response = await client.read_resource("eldenring://entries/" + WEAPON)
            return json.loads(response.contents[0].text)
        request = {"entity_id": WEAPON}
        if tool == "get_crafting_links":
            request["direction"] = "inputs"
        result = await client.call_tool(tool, {"request": request})
        return result.structured_content

    async def exercise():
        async with Client(server) as client:
            expected = await read(client)
            assert expected["data"] and not expected.get("error")
            with monkeypatch.context() as patch:
                method = "get_entry_detail" if tool == "resource" else tool
                call = getattr(facade, method)

                def change(request):
                    result = call(request)
                    if when == "rebind":
                        name = {"get_entry_detail": "_entry_detail_service", "get_entry_graph": "_relation_graph_service",
                                "get_crafting_links": "_crafting_service"}[method]
                        patch.setattr(facade, name, copy(getattr(facade, name)))
                    else:
                        patch.setitem(reader._current_manifest, "withdrawn", True)
                    return result

                operation = Mock(side_effect=change)
                patch.setattr(facade, method, operation)
                if when == "before":
                    patch.setitem(reader._current_manifest, "withdrawn", True)
                denied = await read(client)
                assert not denied["data"] and denied["error"]["code"] == "data_unavailable"
                assert WEAPON not in json.dumps(denied)
                assert operation.call_count == int(when != "before")
                search = await client.call_tool("search_knowledge", {"request": {"query": "焰星短刃"}})
                assert not search.is_error and search.structured_content["data"]["total"] == 1
            assert (await read(client))["data"] == expected["data"]

    manifest = ROOT / "tests/fixtures/synthetic_release/release-manifest.json"
    with ReadOnlyRepository.open_manifest(manifest) as reader, SearchService(reader, defer_retrieval=True) as projection:
        with TestClient(local_app, **DIRECT):
            search = local_app.state.search_service
            assert search.repository is not reader and search.quest_projection_repository is not reader
            facade = KnowledgeFacade(
                search, entry_detail_service=EntryDetailService(projection),
                relation_graph_service=RelationGraphService(projection), crafting_service=CraftingService(projection),
            )
            server = mcp.create_mcp_server(facade)
            asyncio.run(exercise())


def test_memory_search_requires_a_live_public_reader_and_recovers(tmp_path, monkeypatch):
    path = ROOT / "tests/fixtures/synthetic_release/release-manifest.json"
    with ReadOnlyRepository.open_manifest(path, public_only=True) as reader:
        app = api.create_app(SearchService(reader), project_root=tmp_path, mcp_enabled=True, mcp_http_enabled=False)
        body = {"query": "焰星短刃"}
        with TestClient(app, **DIRECT):
            assert not _memory_search(app, body).is_error
            with monkeypatch.context() as patch:
                patch.setattr(reader, "verified_database_identity", None)
                revoked = _memory_search(app, body)
                assert revoked.is_error
                assert revoked.structured_content["error"]["code"] == "data_unavailable"
                assert not revoked.structured_content["data"]
            assert not _memory_search(app, body).is_error


@pytest.mark.parametrize("adapter", ["mcp", "cli"])
def test_public_search_rejects_an_independent_local_retriever(tmp_path, monkeypatch, capsys, adapter):
    path = ROOT / "tests/fixtures/synthetic_release/release-manifest.json"
    with ReadOnlyRepository.open_manifest(path, public_only=True) as reader, ReadOnlyRepository.open_manifest(path) as local:
        service = SearchService(reader)
        app = api.create_app(service, project_root=tmp_path, mcp_enabled=True, mcp_http_enabled=False)
        monkeypatch.setattr(SearchService, "open", Mock(return_value=nullcontext(service)))
        query = "焰星短刃"

        def read(allowed):
            if adapter == "cli":
                code = cli.main(["search", query])
                result = capsys.readouterr()
                assert code == (0 if allowed else 2)
                assert (WEAPON in result.out) is allowed
            else:
                tool = _memory_search(app, {"query": query})
                assert tool.is_error is not allowed
                if not allowed:
                    assert not tool.structured_content["data"]
                    assert tool.structured_content["error"]["code"] == "data_unavailable"

        with TestClient(app, **DIRECT) as client, SearchService(local) as private:
            read(True)
            with monkeypatch.context() as patch:
                patch.setitem(service.retrievers, "exact", private.retrievers["exact"])
                assert reader.verified_public_release
                response = client.post("/v1/search", json={"query": query})
                assert response.status_code == 200 and WEAPON in response.text
                assert not response.json()["groups"][0]["results"][0].get("evidence")
                read(False)
            read(True)


@pytest.mark.parametrize("command, value", [("entity", WEAPON), ("answer", "焰星短刃")])
def test_cli_does_not_dispatch_content_on_a_withdrawn_build(local_app, monkeypatch, capsys, command, value):
    service = local_app.state.search_service
    monkeypatch.setattr(SearchService, "open", Mock(return_value=nullcontext(service)))
    monkeypatch.setitem(service.repository._current_manifest, "withdrawn", True)
    operation = Mock()
    monkeypatch.setattr(cli.KnowledgeFacade, "answer" if command == "answer" else "get_legacy_entity", operation)
    with TestClient(local_app, **DIRECT):
        assert cli.main([command, value]) == 2
        captured = capsys.readouterr()
        assert not captured.out and "unavailable" in captured.err and value not in captured.err
        operation.assert_not_called()


def test_root_disabling_http_also_disables_the_registered_child(tmp_path):
    with _mount(_release(tmp_path, "new")) as client:
        child = client.app.state.dataset_apps[MOD]
        assert not child.state.mcp_http_enabled
        assert child.state.mcp_http_app is None
        for path in ("/mcp", "/mcp/"):
            assert client.post(f"/datasets/{MOD}{path}", json={}).status_code == 404


def test_mcp_tool_drops_private_field_variants_and_embedded_local_files():
    class WithDiagnostics(_FakeFacade):
        def get_service_status(self, request=None):
            return {
                **super().get_service_status(request),
                "internal": {
                    "apiKey": "private-key", "authorization": "private-authorization",
                    "clientSecret": "private-secret", "sourceRecordId": "private-record",
                    "errors": ["open /home/test/private-db", r"C:\Private Folder\private-file.db"],
                    "uri": "file:///tmp/private-user.db",
                    "route": "/v1/entries/demo", "url": "https://docs.example/home/test",
                },
            }

    async def exercise():
        async with Client(mcp.create_mcp_server(WithDiagnostics())) as client:
            return await client.call_tool("get_service_status", {})

    result = asyncio.run(exercise())
    assert not result.is_error
    data = result.structured_content["data"]
    assert data["profile"] == "local-full"
    assert data["internal"]["route"] == "/v1/entries/demo"
    assert data["internal"]["url"] == "https://docs.example/home/test"
    assert "private" not in json.dumps(data).lower()
