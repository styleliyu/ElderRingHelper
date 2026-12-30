import gc
from pathlib import Path
import weakref

from fastapi.testclient import TestClient
import pytest

from elden_rag.application import SearchService
from elden_rag.interfaces.api import create_app
from elden_rag.storage import ReadOnlyRepository


def test_kept_feedback_endpoints_release_their_repository(monkeypatch):
    from elden_rag.interfaces import api

    original = api.create_feedback_router
    held = []
    repositories = []

    def observe(config, repository, *args, **kwargs):
        router = original(config, repository, *args, **kwargs)
        repositories.append(weakref.ref(repository))
        held.extend(route.endpoint for route in router.routes)
        return router

    monkeypatch.setattr(api, "create_feedback_router", observe)
    _closed_application()
    gc.collect()
    assert len(held) == 2 and len(repositories) == 1
    assert repositories[0]() is None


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


@pytest.mark.parametrize("stage", ["mount_failed", "shutdown", "startup_failed"])
def test_external_search_is_reusable_with_its_original_scope_and_projection(
    tmp_path, monkeypatch, stage,
):
    from contextlib import asynccontextmanager
    from types import SimpleNamespace

    from elden_rag.storage import DetailReadOnlyRepository
    from tests.rag.release.test_wiki_recovery import BASE, _release

    active = _release(tmp_path / "current", "new").root
    previous = _release(tmp_path / "previous", "old").root
    monkeypatch.setenv("ELDEN_RAG_DATA_ROOT", str(active / BASE))

    @asynccontextmanager
    async def interrupted():
        raise OSError("session unavailable")
        yield

    with (
        ReadOnlyRepository.open_current(active / BASE / "rag") as repo,
        DetailReadOnlyRepository.open_current(previous / BASE / "detail") as original,
        SearchService(
            repo, quest_projection_repository=original, owns_quest_projection_repository=True,
            quest_enabled=False, quest_search_enabled=True,
        ) as service,
    ):
        service.serving_dataset_id = "caller"
        assert not hasattr(service, "api_prefix")
        options = dict(
            output_root=active / BASE / "rag", detail_output_root=active / BASE / "detail",
            config_path=active / BASE / "local-full.toml", project_root=active, mcp_enabled=False,
        )
        if stage == "mount_failed":
            with pytest.raises(FileNotFoundError):
                create_app(service, datasets_config_path=active / "missing.json", **options)
        else:
            app = create_app(service, **options)
            borrowed = app.state.detail_projection_service.repository
            assert service.quest_projection_repository is borrowed and borrowed is not original
            assert service.serving_dataset_id == BASE and service.api_prefix == ""
            if stage == "startup_failed":
                app.state.mcp_http_enabled = True
                app.state.mcp_server = SimpleNamespace(session_manager=SimpleNamespace(run=interrupted))
                with pytest.raises(OSError, match="session unavailable"):
                    with TestClient(app):
                        pytest.fail("startup succeeded")
            else:
                with TestClient(app) as client:
                    assert client.get("/v1/health").status_code == 200
            assert borrowed._closed
        assert service.serving_dataset_id == "caller" and not hasattr(service, "api_prefix")
        assert not service.quest_enabled
        service.quest_enabled = True
        assert service.quest_search_enabled
        assert service.quest_projection_repository is original and original.counts()["entities"]
        service.close()
        assert original._closed and not repo._closed


@pytest.mark.parametrize("caller_owns", [True, False])
@pytest.mark.parametrize("stage", ["ui", "feedback", "routes"])
def test_early_app_failure_closes_allocated_resources_and_preserves_borrowed_service(
    tmp_path, monkeypatch, caller_owns, stage,
):
    from elden_rag.interfaces import api

    fixture = Path(__file__).resolve().parents[2] / "fixtures/synthetic_release/release-manifest.json"
    repository = ReadOnlyRepository.open_manifest(fixture)
    service = SearchService(repository, owns_repository=True)
    catalogs = []
    constructor = api.CatalogService

    def observe_catalog(*args, **kwargs):
        catalog = constructor(*args, **kwargs)
        catalogs.append(catalog)
        return catalog

    def fail_routes(*args, **kwargs):
        raise ValueError("route configuration failed")

    monkeypatch.setattr(SearchService, "open", lambda **kwargs: service)
    monkeypatch.setattr(api, "CatalogService", observe_catalog)
    monkeypatch.setattr(api, "install_catalog_routes", fail_routes)
    try:
        message = {"ui": "ui_default_entry", "feedback": "separate private", "routes": "route configuration"}
        with pytest.raises(ValueError, match=message[stage]):
            create_app(
                service if caller_owns else None, project_root=tmp_path, mcp_enabled=False,
                ui_enabled=False, ui_default_entry=stage == "ui",
                feedback_config=api.FeedbackConfig(
                    enabled=stage == "feedback", directory=Path("web/feedback"),
                    allowed_origins=("http://127.0.0.1",),
                ),
            )
        assert repository._closed is (not caller_owns)
        assert all(catalog._closed for catalog in catalogs)
        if stage == "routes":
            assert len(catalogs) == 1
    finally:
        for catalog in catalogs:
            catalog.close()
        service.close()


@pytest.mark.parametrize("stage", ["scaling", "counts"])
def test_failed_detail_preparation_never_publishes_a_partial_reader(tmp_path, monkeypatch, stage):
    from elden_rag.interfaces import api
    from tests.rag.release.test_wiki_recovery import BASE, _release

    root = _release(tmp_path / "release", "new").root
    monkeypatch.setenv("ELDEN_RAG_DATA_ROOT", str(root / BASE))
    opened = []

    def fail_detail(repository):
        opened.append(repository)
        raise ValueError("bad detail input")

    if stage == "scaling":
        monkeypatch.setattr(api, "attach_configured_scaling", fail_detail)
    else:
        monkeypatch.setattr(api.DetailReadOnlyRepository, "counts", fail_detail)
    with ReadOnlyRepository.open_current(root / BASE / "rag") as repo, SearchService(repo) as service:
        try:
            app = create_app(
                service, output_root=root / BASE / "rag", detail_output_root=root / BASE / "detail",
                config_path=root / BASE / "local-full.toml", project_root=root, mcp_enabled=False,
            )
            with TestClient(app):
                assert app.state.detail_diagnostics["status"] == "schema_unavailable"
                assert len(opened) == 1 and opened[0]._closed
                assert app.state.detail_projection_service is None
                assert service.quest_projection_repository is repo
        finally:
            for reader in opened:
                reader.close()
