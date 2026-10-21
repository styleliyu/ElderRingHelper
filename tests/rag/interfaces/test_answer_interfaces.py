from __future__ import annotations

import json
from pathlib import Path

from fastapi.testclient import TestClient

from elden_rag.answering import (
    AnswerService,
    BaseAnswerProvider,
    FakeProvider,
    OpenAICompatibleProvider,
)
from elden_rag.application import AnswerRuntime, RetryPolicy, SearchService
from elden_rag.application.answer_runtime import build_answer_provider
from elden_rag.config import load_config
from elden_rag.domain.answer import Evidence, EvidenceBundle, ModelMetadata
from elden_rag.interfaces.api import create_app
from elden_rag.interfaces.cli import main
from elden_rag.storage import ReadOnlyRepository


ROOT = Path(__file__).resolve().parents[3]
ARTIFACTS = ROOT / "artifacts" / "rag"


def _evidence() -> Evidence:
    return Evidence(
        evidence_id="evidence:runtime:one",
        entity_id="er:item:runtime",
        evidence_type="description",
        text="A public runtime fixture.",
        source_refs=[
            {
                "source_id": "source:runtime",
                "path": "D:/private/runtime-source.jsonl",
            }
        ],
        build_id="build:runtime",
        publicly_releasable=True,
    )


def _bundle() -> EvidenceBundle:
    return EvidenceBundle(
        bundle_id="bundle:runtime",
        query="runtime fixture",
        build_id="build:runtime",
        evidence=[_evidence()],
        data_scope="local-full",
    )


class _FlakyProvider(BaseAnswerProvider):
    metadata = ModelMetadata(
        provider_id="flaky-runtime",
        model_id="flaky-v1",
        protocol_version="p3-provider-v1",
    )

    def __init__(self) -> None:
        self.calls = 0

    def generate(self, bundle, *, timeout_seconds=None):
        self.calls += 1
        if self.calls == 1:
            raise TimeoutError("provider internals must not escape")
        evidence_id = bundle.evidence_ids[0]
        return {
            "status": "ok",
            "answer": "retry answer",
            "claims": [
                {
                    "claim_id": "claim:retry",
                    "text": "retry claim",
                    "evidence_ids": [evidence_id],
                }
            ],
        }


def test_answer_api_exposes_evidence_versions_and_shared_runtime() -> None:
    repository = ReadOnlyRepository.open_current(ARTIFACTS)
    service = SearchService(repository)
    answer_service = AnswerService(FakeProvider(), search_service=service)
    client = TestClient(create_app(service, answer_service=answer_service))
    try:
        response = client.post("/v1/answer", json={"query": "Ranni"})
        assert response.status_code == 200
        payload = response.json()
        assert payload["schema_version"] == 1
        assert payload["build_id"] == service.build_id
        assert payload["status"] == "ok"
        assert payload["model"]["provider_id"] == "fake"
        assert payload["evidence"]
        cited = set(payload["claims"][0]["evidence_ids"])
        assert cited <= {item["evidence_id"] for item in payload["evidence"]}

        health = client.get("/v1/health")
        assert health.status_code == 200
        assert health.json()["answering_status"] == "ready"
        version = client.get("/v1/version")
        assert version.json()["answer_schema_version"] == 1
        assert version.json()["answer_runtime_version"] == "p3-answer-runtime-v1"
    finally:
        repository.close()


def test_disabled_provider_returns_structured_fallback_and_health_stays_ready() -> None:
    repository = ReadOnlyRepository.open_current(ARTIFACTS)
    service = SearchService(repository)
    client = TestClient(create_app(service))
    try:
        response = client.post("/v1/answer", json={"query": "Ranni"})
        assert response.status_code == 200
        payload = response.json()
        assert payload["status"] == "provider_error"
        assert payload["error"]["category"] == "provider_disabled"
        assert payload["error"]["stage"] == "generation"
        assert payload["fallback"]["kind"] == "structured_search"
        assert payload["evidence"]
        assert client.get("/v1/health").json()["status"] == "ready"
        diagnostics = client.get("/v1/diagnostics")
        assert diagnostics.status_code == 200
        assert diagnostics.json()["answering"]["status"] == "disabled"
        assert "D:/" not in diagnostics.text
    finally:
        repository.close()


def test_answer_validation_is_422_and_missing_index_is_503(tmp_path: Path) -> None:
    repository = ReadOnlyRepository.open_current(ARTIFACTS)
    service = SearchService(repository)
    client = TestClient(create_app(service))
    try:
        invalid = client.post("/v1/answer", json={})
        assert invalid.status_code == 422
        assert invalid.json()["code"] == "invalid_request"
    finally:
        repository.close()

    missing = TestClient(create_app(output_root=tmp_path / "missing"))
    response = missing.post("/v1/answer", json={"query": "Ranni"})
    assert response.status_code == 503
    assert response.json()["code"] == "index_not_ready"


def test_runtime_retries_only_once_with_same_bundle_and_reports_bound() -> None:
    provider = _FlakyProvider()
    runtime = AnswerRuntime(
        AnswerService(provider, remote=True),
        retry_policy=RetryPolicy(max_retries=1, backoff_seconds=0),
    )

    response = runtime.answer(_bundle())

    assert response.status == "ok"
    assert provider.calls == 2
    assert response.generation_diagnostics["answer_runtime"] == {
        "runtime_version": "p3-answer-runtime-v1",
        "attempts": 2,
        "retries": 1,
        "max_retries": 1,
        "retry_backoff_seconds": 0.0,
        "bounded": True,
    }
    assert "D:/private/runtime-source.jsonl" not in response.model_dump_json()


def test_cli_answer_and_diagnostics_commands_are_json_safe(
    capsys, tmp_path: Path
) -> None:
    assert main(["answer", "Ranni"]) == 0
    answer_payload = json.loads(capsys.readouterr().out)
    assert answer_payload["status"] == "provider_error"
    assert answer_payload["error"]["category"] == "provider_disabled"

    assert main(["diagnostics", "--output-root", str(tmp_path / "missing")]) == 0
    diagnostic_payload = json.loads(capsys.readouterr().out)
    assert diagnostic_payload["status"] == "not_ready"
    assert "missing" not in json.dumps(diagnostic_payload, ensure_ascii=False)


def test_configured_fake_runtime_uses_the_same_configured_retry_bounds(
    tmp_path: Path,
) -> None:
    config_path = tmp_path / "runtime.toml"
    config_path.write_text(
        """schema_version = 1
profile = "local-full"

[content]
scope = "local-full"
allow_proprietary_text = true
source = "environment"
root_env = "ELDEN_RAG_DATA_ROOT"

[answering]
enabled = true
provider = "fake"
model = "fake-runtime-v1"
max_retries = 2
retry_backoff_seconds = 0
""",
        encoding="utf-8",
    )
    config = load_config(config_path)
    repository = ReadOnlyRepository.open_current(ARTIFACTS)
    service = SearchService(repository)
    runtime = AnswerRuntime.from_config(service, config)
    try:
        assert runtime.retry_policy == RetryPolicy(max_retries=2, backoff_seconds=0.0)
        response = runtime.answer(_bundle())
        assert response.status == "ok"
        assert response.model is not None
        assert response.model.model_id == "fake-runtime-v1"
    finally:
        repository.close()


def test_remote_config_builds_openai_compatible_provider(
    tmp_path: Path,
    monkeypatch,
) -> None:
    config_path = tmp_path / "remote-runtime.toml"
    config_path.write_text(
        """schema_version = 1
profile = "local-full"

[content]
scope = "local-full"
allow_proprietary_text = true
source = "environment"
root_env = "ELDEN_RAG_DATA_ROOT"

[answering]
enabled = true
provider = "remote"
model = "third-party-model"
base_url = "https://example.invalid/v1"
remote_enabled = true
allow_proprietary_text = true
api_key_env = "ELDEN_RAG_API_KEY"
""",
        encoding="utf-8",
    )
    monkeypatch.setenv("ELDEN_RAG_API_KEY", "runtime-test-key")

    provider = build_answer_provider(load_config(config_path))

    assert isinstance(provider, OpenAICompatibleProvider)
    assert provider.metadata.provider_id == "openai-compatible"
    assert provider.metadata.model_id == "third-party-model"


def test_local_answering_settings_enable_and_clear_deepseek_without_secret_echo() -> (
    None
):
    repository = ReadOnlyRepository.open_current(ARTIFACTS)
    service = SearchService(repository)
    client = TestClient(
        create_app(service, config_path=ROOT / "config" / "rag" / "local-full.toml"),
        base_url="https://testserver",
    )
    credential = "session-value-that-must-not-be-returned"
    try:
        initial = client.get("/v1/settings/answering")
        assert initial.status_code == 200
        assert initial.json()["configured"] is False
        assert initial.json()["selected_model"] == "deepseek-flash"

        configured = client.put(
            "/v1/settings/answering",
            json={
                "provider": "deepseek",
                "model": "deepseek-v4-pro",
                "credential": credential,
                "allow_local_text": True,
            },
        )
        assert configured.status_code == 200
        assert configured.json() == {
            "provider": "deepseek",
            "display_name": "DeepSeek",
            "base_url": "https://api.deepseek.com",
            "models": ["deepseek-flash", "deepseek-v4-pro"],
            "selected_model": "deepseek-v4-pro",
            "configured": True,
            "source": "session",
            "active_provider": "deepseek",
            "active_model": "deepseek-v4-pro",
            "session_only": True,
            "local_only": True,
            "search_ready": True,
            "recovery_commands": [],
            "session_status": "active",
        }
        diagnostics = client.get("/v1/diagnostics")
        assert diagnostics.json()["answering"]["provider_id"] == "deepseek"
        assert diagnostics.json()["answering"]["model_id"] == "deepseek-v4-pro"
        assert credential not in configured.text
        assert credential not in diagnostics.text

        cleared = client.delete("/v1/settings/answering")
        assert cleared.status_code == 200
        assert cleared.json()["configured"] is False
        assert cleared.json()["source"] == "none"
    finally:
        repository.close()


def test_answering_settings_reject_public_cross_origin_and_arbitrary_provider_fields() -> (
    None
):
    repository = ReadOnlyRepository.open_current(ARTIFACTS)
    service = SearchService(repository)
    public_client = TestClient(
        create_app(SearchService(ReadOnlyRepository.open_manifest(ROOT / "tests/fixtures/synthetic_release/release-manifest.json", public_only=True)), config_path=ROOT / "tests" / "fixtures" / "runtime.toml")
    )
    local_client = TestClient(
        create_app(service, config_path=ROOT / "config" / "rag" / "local-full.toml")
    )
    body = {
        "provider": "deepseek",
        "model": "deepseek-flash",
        "credential": "test-session-value",
        "allow_local_text": True,
    }
    try:
        assert public_client.get("/v1/settings/answering").status_code == 403
        assert public_client.put("/v1/settings/answering", json=body).status_code == 403
        assert (
            local_client.put(
                "/v1/settings/answering",
                headers={"origin": "https://example.invalid"},
                json=body,
            ).status_code
            == 403
        )
        assert (
            local_client.put(
                "/v1/settings/answering",
                json={**body, "base_url": "http://127.0.0.1:9999"},
            ).status_code
            == 422
        )
        assert (
            local_client.put(
                "/v1/settings/answering",
                json={**body, "model": "deepseek-chat"},
            ).status_code
            == 422
        )
        invalid_secret = "must-not-appear-in-validation-response"
        invalid = local_client.put(
            "/v1/settings/answering",
            json={**body, "credential": f" {invalid_secret}"},
        )
        assert invalid.status_code == 422
        assert invalid_secret not in invalid.text
    finally:
        repository.close()


def test_local_settings_report_recovery_when_data_root_is_missing(
    monkeypatch,
) -> None:
    monkeypatch.delenv("ELDEN_RAG_DATA_ROOT", raising=False)
    client = TestClient(
        create_app(config_path=ROOT / "config" / "rag" / "local-full.toml")
    )

    diagnostics = client.get("/v1/diagnostics")
    settings = client.get("/v1/settings/answering")

    assert diagnostics.status_code == 200
    assert diagnostics.json()["status"] == "not_ready"
    assert settings.status_code == 200
    assert settings.json()["search_ready"] is False
    assert settings.json()["configured"] is False
    assert settings.json()["recovery_commands"] == [
        "$env:ELDEN_RAG_DATA_ROOT = (Resolve-Path .\\data).Path",
        "uv run elden-rag serve --config config/rag/local-full.toml "
        "--host 127.0.0.1 --port 8000",
    ]


def test_openapi_lists_answer_and_diagnostics_contracts() -> None:
    repository = ReadOnlyRepository.open_current(ARTIFACTS)
    service = SearchService(repository)
    client = TestClient(create_app(service))
    try:
        document = client.get("/v1/openapi.json").json()
    finally:
        repository.close()
    assert "/v1/answer" in document["paths"]
    assert "/v1/diagnostics" in document["paths"]
    assert "/v1/settings/answering" in document["paths"]
    assert "AnswerRequest" in document["components"]["schemas"]
    assert "AnswerResponse" in document["components"]["schemas"]
    assert "DiagnosticsResponse" in document["components"]["schemas"]
    assert "AnsweringSettingsResponse" in document["components"]["schemas"]
