from __future__ import annotations

from pathlib import Path
from typing import Any

from fastapi.testclient import TestClient

from elden_rag.domain.answer import AnswerResponse
from elden_rag.interfaces.answer_sessions import AnswerSessionConfig, AnswerSessionStore
from elden_rag.interfaces.api import create_app
from elden_rag.storage import ReadOnlyRepository
from elden_rag.application import SearchService


ROOT = Path(__file__).resolve().parents[3]
ARTIFACTS = ROOT / "artifacts" / "rag"


class _SessionRuntime:
    def __init__(self, model: str) -> None:
        self.model = model

    def answer(self, request: Any, **_: Any) -> AnswerResponse:
        return AnswerResponse.model_validate(
            {
                "schema_version": 1,
                "build_id": "build:session-test",
                "query": request.query,
                "status": "no_evidence",
                "answer": None,
                "evidence": [],
                "claims": [],
                "confidence": "uncertain",
                "model": {
                    "provider_id": "deepseek",
                    "model_id": self.model,
                    "protocol_version": "test",
                },
            }
        )


def _settings(model: str, credential: str) -> dict[str, object]:
    return {
        "provider": "deepseek",
        "model": model,
        "credential": credential,
        "allow_local_text": True,
    }


def test_session_store_enforces_idle_absolute_and_clear() -> None:
    now = [100.0]
    store = AnswerSessionStore(
        idle_ttl_seconds=10,
        absolute_ttl_seconds=30,
        clock=lambda: now[0],
    )
    session_id = store.create(AnswerSessionConfig("deepseek", "deepseek-flash", "secret"))

    assert store.resolve(session_id)[0] == "active"
    now[0] = 109.0
    assert store.resolve(session_id)[0] == "active"
    now[0] = 120.0
    assert store.resolve(session_id)[0] == "idle_expired"
    assert store.resolve(session_id)[0] == "idle_expired"

    absolute_id = store.create(AnswerSessionConfig("deepseek", "deepseek-flash", "secret-2"))
    now[0] = 129.0
    assert store.resolve(absolute_id)[0] == "active"
    now[0] = 151.0
    assert store.resolve(absolute_id)[0] == "absolute_expired"

    clear_id = store.create(AnswerSessionConfig("deepseek", "deepseek-flash", "secret-3"))
    store.clear()
    assert store.resolve(clear_id)[0] == "missing"


def test_two_browser_sessions_use_distinct_answer_runtime_and_never_echo_keys() -> None:
    repository = ReadOnlyRepository.open_current(ARTIFACTS)
    service = SearchService(repository)
    app = create_app(
        service,
        config_path=ROOT / "config" / "rag" / "local-full.toml",
        answer_session_runtime_factory=lambda config, _service, _retry: _SessionRuntime(config.model),
        answer_provider_probe=lambda _config: None,
    )
    first = TestClient(app, base_url="https://testserver")
    second = TestClient(app, base_url="https://testserver")
    first_key = "first-session-key"
    second_key = "second-session-key"
    try:
        first_saved = first.put(
            "/v1/settings/answering",
            json=_settings("deepseek-flash", first_key),
        )
        second_saved = second.put(
            "/v1/settings/answering",
            json=_settings("deepseek-v4-pro", second_key),
        )

        assert first_saved.status_code == second_saved.status_code == 200
        cookie = first_saved.headers["set-cookie"].casefold()
        assert "httponly" in cookie and "secure" in cookie and "samesite=strict" in cookie
        assert first_key not in first_saved.text
        assert second_key not in second_saved.text
        assert first.get("/v1/settings/answering").json()["active_model"] == "deepseek-flash"
        assert second.get("/v1/settings/answering").json()["active_model"] == "deepseek-v4-pro"
        assert first.post("/v1/answer", json={"query": "first"}).json()["model"]["model_id"] == "deepseek-flash"
        assert second.post("/v1/answer", json={"query": "second"}).json()["model"]["model_id"] == "deepseek-v4-pro"
        assert first.post("/v1/settings/answering/test").json()["status"] == "reachable"

        cleared = first.delete("/v1/settings/answering")
        assert cleared.json()["configured"] is False
        assert second.get("/v1/settings/answering").json()["configured"] is True
    finally:
        repository.close()


def test_expired_cookie_returns_distinct_safe_error() -> None:
    now = [0.0]
    store = AnswerSessionStore(
        idle_ttl_seconds=10,
        absolute_ttl_seconds=30,
        clock=lambda: now[0],
    )
    repository = ReadOnlyRepository.open_current(ARTIFACTS)
    service = SearchService(repository)
    client = TestClient(
        create_app(
            service,
            config_path=ROOT / "config" / "rag" / "local-full.toml",
            answer_session_store=store,
        ),
        base_url="https://testserver",
    )
    try:
        assert client.put(
            "/v1/settings/answering",
            json=_settings("deepseek-flash", "expiring-key"),
        ).status_code == 200
        now[0] = 11.0
        expired = client.post("/v1/answer", json={"query": "expired"})
        assert expired.status_code == 401
        assert expired.json()["code"] == "answer_session_expired"
        assert "expiring-key" not in expired.text
    finally:
        repository.close()
