import gc
from pathlib import Path
import weakref

from fastapi.testclient import TestClient
import pytest

from elden_rag.application import SearchService
from elden_rag.interfaces.api import create_app
from elden_rag.storage import ReadOnlyRepository


def _closed_application():
    fixture = Path(__file__).resolve().parents[2] / "fixtures/synthetic_release/release-manifest.json"
    service = SearchService(ReadOnlyRepository.open_manifest(fixture), owns_repository=True)
    try:
        app = create_app(service, mcp_enabled=False, mcp_http_enabled=False)
        with TestClient(app) as client:
            assert client.get("/v1/health").status_code == 200
            assert client.post("/v1/search", json={"query": "测试"}).status_code == 200
        return [weakref.ref(value) for value in (app, app.state, service, service.repository)]
    finally:
        service.close()


def test_closed_routes_release_app_state_and_repositories_without_clearing_framework_caches():
    refs = _closed_application()
    gc.collect()
    assert [type(ref()).__name__ for ref in refs if ref() is not None] == []


def test_shutdown_drops_visual_owners_while_the_app_is_retained():
    fixture = Path(__file__).resolve().parents[2] / "fixtures/synthetic_release/release-manifest.json"
    with SearchService(ReadOnlyRepository.open_manifest(fixture), owns_repository=True) as service:
        app = create_app(service, mcp_enabled=False, mcp_http_enabled=False)
        with TestClient(app):
            app.state.icon_search = object()
            app.state.visual_search = object()
            app.state.indexed_icon_sources = {"peer": (object(), {})}
        assert app.state.icon_search is app.state.visual_search is None
        assert not app.state.indexed_icon_sources


def test_retained_endpoints_release_warm_dataset_picker_and_entry_suggestions():
    def close_and_retain_endpoints():
        fixture = Path(__file__).resolve().parents[2] / "fixtures/synthetic_release/release-manifest.json"
        service = SearchService(ReadOnlyRepository.open_manifest(fixture), owns_repository=True)
        try:
            app = create_app(service, mcp_enabled=False, mcp_http_enabled=False)
            paths = {"/v1/datasets", "/v1/entry-suggestions"}
            endpoints = {r.path: r.endpoint for r in app.routes if getattr(r, "path", None) in paths}
            with TestClient(app) as client:
                for query in ("", "?include_unavailable=true"):
                    response = client.get("/v1/datasets" + query)
                    assert response.status_code == 200
                    assert response.json()["datasets"][0]["id"] == "eldenring"
                body = {"query": "测试", "datasets": ["eldenring"]}
                assert client.post("/v1/entry-suggestions", json=body).status_code == 200
            return endpoints, [weakref.ref(value) for value in (app, app.state, service, service.repository)]
        finally:
            service.close()

    endpoints, refs = close_and_retain_endpoints()
    gc.collect()
    assert set(endpoints) == {"/v1/datasets", "/v1/entry-suggestions"}
    assert [type(ref()).__name__ for ref in refs if ref() is not None] == []


@pytest.mark.parametrize("caller_owns", [False, True])
def test_invalid_registry_releases_only_app_owned_search(tmp_path, monkeypatch, caller_owns):
    fixture = Path(__file__).resolve().parents[2] / "fixtures/synthetic_release/release-manifest.json"
    service = SearchService(ReadOnlyRepository.open_manifest(fixture), owns_repository=True)
    closed = []
    close = service.close
    monkeypatch.setattr(SearchService, "open", lambda **kwargs: service)
    monkeypatch.setattr(service, "close", lambda: closed.append(True))
    try:
        with pytest.raises(FileNotFoundError):
            create_app(service if caller_owns else None, datasets_config_path=tmp_path / "not-present.json",
                       mcp_enabled=False, mcp_http_enabled=False)
        assert closed == ([] if caller_owns else [True])
    finally:
        close()


def test_root_search_receives_the_same_explicit_detail_path_as_the_api(tmp_path, monkeypatch):
    fixture = Path(__file__).resolve().parents[2] / "fixtures/synthetic_release/release-manifest.json"
    service = SearchService(ReadOnlyRepository.open_manifest(fixture), owns_repository=True)
    detail = tmp_path / "prepared" / "detail"
    opened = []

    def open_search(**kwargs):
        opened.append(kwargs["detail_output_root"])
        return service

    monkeypatch.setattr(SearchService, "open", open_search)
    try:
        app = create_app(detail_output_root=detail, mcp_enabled=False, mcp_http_enabled=False)
        with TestClient(app):
            assert opened == [detail]
            assert app.state.search_service is service
    finally:
        service.close()
