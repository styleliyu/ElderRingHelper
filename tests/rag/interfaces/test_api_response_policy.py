"""Response privacy and capabilities at the real application boundary."""
from pathlib import Path

import pytest
from fastapi import HTTPException
from fastapi.testclient import TestClient

from elden_rag.application import SearchService
from elden_rag.interfaces.api import create_app
from elden_rag.storage import ReadOnlyRepository


pytestmark = pytest.mark.synthetic_contract


@pytest.fixture(scope="module")
def client():
    fixture = Path(__file__).resolve().parents[2] / "fixtures/synthetic_release/release-manifest.json"
    with ReadOnlyRepository.open_manifest(fixture) as repo, SearchService(repo) as service:
        app = create_app(service, mcp_enabled=True, mcp_http_enabled=True, detail_enabled=True)

        @app.get("/v1/retry")
        def retry():
            raise HTTPException(503, "try later", headers={"Retry-After": "5", "Cache-Control": "public"})

        with TestClient(app, base_url="http://127.0.0.1", client=("127.0.0.1", 43001)) as test:
            yield test


@pytest.mark.parametrize("forwarded", [True, False])
@pytest.mark.parametrize(("path", "body"), [
    ("/v1/datasets?include_unavailable=PRIVATE_MARKER", None),
    ("/v1/dataset-comparisons", None),
    ("/v1/entry-suggestions", {"query": ["PRIVATE_MARKER"]}),
    ("/v1/entry-suggestions", {"query": "+", "datasets": ["eldenring"]}),
    ("/v1/catalog", {"limit": "PRIVATE_MARKER"}),
])
def test_invalid_api_requests_are_private_and_do_not_echo_input(client, forwarded, path, body):
    headers = {"Forwarded": "for=127.0.0.1"} if forwarded else {}
    response = client.get(path, headers=headers) if body is None else client.post(path, json=body, headers=headers)
    assert response.status_code == 422
    assert response.headers["cache-control"] == "private, no-store"
    assert "PRIVATE_MARKER" not in response.text


def test_transient_failure_keeps_retry_header_but_is_never_publicly_cached(client):
    response = client.get("/v1/retry")
    assert response.status_code == 503
    assert response.headers["cache-control"] == "private, no-store"
    assert response.headers["retry-after"] == "5"


def test_diagnostics_match_the_current_request_and_cannot_be_reused_across_callers(client):
    for headers, expected in [({}, True), ({"Forwarded": "for=127.0.0.1"}, False), ({}, True)]:
        response = client.get("/v1/diagnostics", headers=headers)
        assert response.status_code == 200
        assert response.json()["capabilities"]["mcp_http"] is expected
        assert response.headers["cache-control"] == "private, no-store"
