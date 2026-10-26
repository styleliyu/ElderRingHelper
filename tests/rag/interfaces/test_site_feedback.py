import json
import pytest
from elden_rag.storage.feedback_repository import FeedbackError
from fastapi import FastAPI
from fastapi.testclient import TestClient
from elden_rag.config import FeedbackConfig
from elden_rag.interfaces.feedback import create_feedback_router
from elden_rag.storage.feedback_repository import FeedbackRepository

HEADERS = {"Origin": "http://testserver", "Idempotency-Key": "a" * 24}
BODY = {"schema_version": 1, "entity_id": "entry", "build_id": "build", "content": "修正", "reference_urls": []}


def client_for(tmp_path, *, enabled=True, validate=None):
    repo = FeedbackRepository(tmp_path / "inbox")
    app = FastAPI()
    app.include_router(create_feedback_router(FeedbackConfig(enabled=enabled, allowed_origins=("http://testserver",)),
                                              repo, validate or (lambda _: "local-full")))
    return TestClient(app), repo

SITE = {"schema_version": 1, "feedback_type": "site", "category": "problem", "content": "首页搜索没有反应", "reference_urls": []}


def test_site_feedback_is_private_idempotent_and_independent_of_entry_availability(tmp_path):
    def unavailable(_):
        raise FeedbackError(503, "feedback_detail_unavailable")
    client, repo = client_for(tmp_path, validate=unavailable)
    first = client.post("/v1/site-feedback", json=SITE, headers=HEADERS)
    assert first.status_code == 201
    assert first.headers["cache-control"] == "no-store"
    replay = client.post("/v1/site-feedback", json=SITE, headers=HEADERS)
    assert replay.status_code == 200 and replay.json() == first.json()
    assert client.get("/v1/site-feedback").status_code == 405
    assert json.loads(repo.rows()[0]["payload"])["category"] == "problem"
    assert client.post("/v1/entry-feedback", json=BODY, headers={**HEADERS, "Idempotency-Key": "b"*24}).status_code == 503
    assert client.post("/v1/site-feedback", json={**SITE, "category": "suggestion"}, headers=HEADERS).status_code == 409


@pytest.mark.parametrize("change", [{"category": "unknown"}, {"entity_id": "fake"}, {"content": " "}, {"reference_urls": ["javascript:alert(1)"]}])
def test_site_feedback_rejects_bad_input(tmp_path, change):
    client, _ = client_for(tmp_path)
    assert client.post("/v1/site-feedback", json={**SITE, **change}, headers=HEADERS).status_code == 422


def test_site_feedback_shares_same_origin_disable_and_quota_guards(tmp_path):
    client, _ = client_for(tmp_path)
    assert client.post("/v1/site-feedback", json=SITE, headers={**HEADERS, "Origin": "https://outside.invalid"}).status_code == 403
    assert client.post("/v1/site-feedback", content=b" "*16385, headers={**HEADERS, "Content-Type": "application/json"}).status_code == 413
    for index in range(5):
        path, body = ("/v1/site-feedback", SITE) if index % 2 else ("/v1/entry-feedback", BODY)
        assert client.post(path, json=body, headers={**HEADERS, "Idempotency-Key": str(index)*24}).status_code == 201
    assert client.post("/v1/site-feedback", json=SITE, headers={**HEADERS, "Idempotency-Key": "z"*24}).status_code == 429
    disabled, _ = client_for(tmp_path / "disabled", enabled=False)
    assert disabled.post("/v1/site-feedback", json=SITE, headers=HEADERS).status_code == 404
