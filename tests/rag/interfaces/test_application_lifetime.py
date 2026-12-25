import gc
from pathlib import Path
import weakref

from fastapi.testclient import TestClient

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
