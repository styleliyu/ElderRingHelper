from __future__ import annotations

import json
from io import BytesIO
from pathlib import Path

import pytest
from jsonschema import Draft202012Validator

from elden_rag.answering.providers import (
    BaseAnswerProvider,
    FakeMode,
    FakeProvider,
    OpenAICompatibleProvider,
    ProviderCitationError,
    ProviderDisabledError,
    ProviderFormatError,
    ProviderOutput,
    ProviderProtocolError,
    ProviderTimeoutError,
    complete_provider,
)
from elden_rag.config import (
    ConfigurationError,
    ProviderKind,
    load_config,
    resolve_provider_secret,
)
from elden_rag.application import API_SCHEMA_VERSION, SearchService
from elden_rag.domain.answer import Evidence, EvidenceBundle, ModelMetadata
from elden_rag.retrieval import SearchRequest
from elden_rag.storage import ReadOnlyRepository


PROJECT_ROOT = Path(__file__).resolve().parents[3]
SCHEMA_PATH = PROJECT_ROOT / "schemas" / "rag" / "answer.schema.json"


def _evidence(evidence_id: str = "evidence:one") -> Evidence:
    return Evidence(
        evidence_id=evidence_id,
        chunk_id="chunk:one",
        entity_id="er:item:one",
        evidence_type="description",
        evidence_kind="original_text",
        text="A source-backed fragment.",
        source_refs=[{"source_id": "source:fixture", "record_ids": ["one"]}],
        game_version="1.00",
        data_version="sha256:fixture",
        build_id="build-fixture",
        strength="direct",
        publicly_releasable=True,
    )


def _bundle(*, evidence: tuple[Evidence, ...] | None = None) -> EvidenceBundle:
    return EvidenceBundle(
        bundle_id="bundle:fixture",
        query="where is the item",
        build_id="build-fixture",
        evidence=() if evidence is None else evidence,
    )


@pytest.mark.parametrize(
    ("mode", "expected_status"),
    [
        (FakeMode.NORMAL, "ok"),
        (FakeMode.NO_EVIDENCE, "no_evidence"),
        (FakeMode.REFUSAL, "refused"),
    ],
)
def test_fake_provider_reproduces_structured_success_and_non_answer_modes(
    mode: FakeMode, expected_status: str
) -> None:
    result = FakeProvider(mode).complete(_bundle(evidence=(_evidence(),)))

    assert result.status == expected_status
    if expected_status == "ok":
        assert result.claims[0].evidence_ids == ("evidence:one",)
    else:
        assert result.claims == ()


@pytest.mark.parametrize(
    ("mode", "error_type", "error_code"),
    [
        (FakeMode.TIMEOUT, ProviderTimeoutError, "provider_timeout"),
        (FakeMode.INVALID_FORMAT, ProviderFormatError, "invalid_output"),
        (FakeMode.FORGED_CITATION, ProviderCitationError, "forged_citation"),
    ],
)
def test_fake_provider_failure_matrix_is_classified_without_raw_payload(
    mode: FakeMode, error_type: type[Exception], error_code: str
) -> None:
    with pytest.raises(error_type) as raised:
        FakeProvider(mode).complete(_bundle(evidence=(_evidence(),)))

    assert getattr(raised.value, "code") == error_code
    assert "evidence:forged-by-fake-provider" not in str(raised.value)


def test_empty_bundle_is_an_explicit_no_evidence_result() -> None:
    bundle = _bundle()

    assert bundle.status == "no_evidence"
    assert not bundle.is_generatable
    assert FakeProvider().complete(bundle).status == "no_evidence"


def test_provider_input_is_only_an_evidence_bundle() -> None:
    with pytest.raises(ProviderProtocolError, match="EvidenceBundle"):
        FakeProvider().complete({"query": "not a bundle"})  # type: ignore[arg-type]
    with pytest.raises(ProviderProtocolError, match="EvidenceBundle"):
        FakeProvider().generate({"query": "not a bundle"})  # type: ignore[arg-type]


def test_provider_replacement_is_parsed_at_the_local_boundary() -> None:
    class ReplacementProvider(BaseAnswerProvider):
        metadata = ModelMetadata(
            provider_id="replacement",
            model_id="replacement-v1",
            protocol_version="p3-provider-v1",
        )

        def generate(
            self,
            bundle: EvidenceBundle,
            *,
            timeout_seconds: float | None = None,
        ) -> str:
            return json.dumps(
                {
                    "schema_version": 1,
                    "status": "ok",
                    "answer": "replacement answer",
                    "claims": [
                        {
                            "claim_id": "claim-replacement",
                            "text": "replacement claim",
                            "evidence_ids": [bundle.evidence_ids[0]],
                        }
                    ],
                }
            )

    result = complete_provider(ReplacementProvider(), _bundle(evidence=(_evidence(),)))

    assert isinstance(result, ProviderOutput)
    assert result.status == "ok"
    assert result.claims[0].evidence_ids == ("evidence:one",)


def test_disabled_provider_is_explicit_and_structured_search_remains_available() -> None:
    with pytest.raises(ProviderDisabledError) as raised:
        complete_provider(None, _bundle(evidence=(_evidence(),)))

    assert raised.value.code == "provider_disabled"

    repository = ReadOnlyRepository.open_current(PROJECT_ROOT / "artifacts" / "rag")
    service = SearchService(repository)
    try:
        response = service.search(SearchRequest("Ranni"))
    finally:
        repository.close()
    assert response.schema_version == API_SCHEMA_VERSION
    assert response.status == "ok"
    assert response.groups and response.groups[0].results


def test_disabled_provider_keeps_offline_synthetic_search_available() -> None:
    with pytest.raises(ProviderDisabledError) as raised:
        complete_provider(None, _bundle(evidence=(_evidence(),)))

    assert raised.value.code == "provider_disabled"

    manifest = PROJECT_ROOT / "tests" / "fixtures" / "synthetic_release" / "release-manifest.json"
    with ReadOnlyRepository.open_manifest(manifest) as repository, SearchService(repository) as service:
        response = service.search(SearchRequest("Mooncrest Scholar"))
    assert response.schema_version == API_SCHEMA_VERSION
    assert response.status == "ok"
    assert response.groups[0].results[0].entity_id == "demo:character:moon-scholar"


def test_answer_schema_is_a_valid_draft_schema_and_accepts_bundle() -> None:
    schema = json.loads(SCHEMA_PATH.read_text(encoding="utf-8"))
    Draft202012Validator.check_schema(schema)
    errors = list(Draft202012Validator(schema).iter_errors(_bundle(evidence=(_evidence(),)).model_dump(mode="json")))

    assert not errors, errors


def test_provider_exception_does_not_retain_a_secret_in_message_or_cause() -> None:
    secret = "sk-live-example-not-for-logs"

    class LeakyProvider(BaseAnswerProvider):
        metadata = ModelMetadata(
            provider_id="leaky-fixture",
            model_id="fixture-v1",
            protocol_version="p3-provider-v1",
        )

        def generate(
            self,
            bundle: EvidenceBundle,
            *,
            timeout_seconds: float | None = None,
        ) -> str:
            raise RuntimeError(f"Authorization: Bearer {secret}")

    with pytest.raises(Exception) as raised:
        LeakyProvider().complete(_bundle(evidence=(_evidence(),)))

    assert secret not in str(raised.value)
    assert raised.value.__cause__ is None


def test_config_defaults_disable_answering_and_only_names_a_key_environment() -> None:
    public = load_config(PROJECT_ROOT / "tests" / "fixtures" / "runtime.toml")

    assert public.answering.enabled is False
    assert public.answering.provider is ProviderKind.DISABLED
    assert public.answering.api_key_env is None
    assert "api_key" not in (
        PROJECT_ROOT / "tests" / "fixtures" / "runtime.toml"
    ).read_text(encoding="utf-8").casefold()


def test_remote_config_does_not_accept_a_literal_secret_and_lookup_is_explicit(
    tmp_path: Path,
) -> None:
    path = tmp_path / "remote.toml"
    path.write_text(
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
model = "fixture-remote-v1"
timeout_seconds = 15
remote_enabled = true
api_key_env = "FIXTURE_PROVIDER_KEY"
""",
        encoding="utf-8",
    )

    config = load_config(path)
    assert config.answering.api_key_env == "FIXTURE_PROVIDER_KEY"
    assert resolve_provider_secret(config, environ={"FIXTURE_PROVIDER_KEY": "secret-value"}) == "secret-value"

    literal_secret_path = tmp_path / "literal-secret.toml"
    literal_secret_path.write_text(
        path.read_text(encoding="utf-8").replace(
            'api_key_env = "FIXTURE_PROVIDER_KEY"',
            'api_key = "sk-live-should-not-be-here"',
        ),
        encoding="utf-8",
    )
    with pytest.raises(ConfigurationError, match="unknown key"):
        load_config(literal_secret_path)


def test_remote_secret_missing_error_names_only_environment_variable(tmp_path: Path) -> None:
    path = tmp_path / "remote.toml"
    path.write_text(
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
model = "fixture-remote-v1"
remote_enabled = true
api_key_env = "FIXTURE_PROVIDER_KEY"
""",
        encoding="utf-8",
    )
    config = load_config(path)

    with pytest.raises(ConfigurationError) as raised:
        resolve_provider_secret(config, environ={})

    assert "FIXTURE_PROVIDER_KEY" in str(raised.value)
    assert "secret" not in str(raised.value).casefold()


def test_openai_compatible_provider_sends_prompt_and_returns_structured_output() -> None:
    captured: dict[str, object] = {}

    class Response(BytesIO):
        def __enter__(self):
            return self

        def __exit__(self, *_args: object) -> None:
            self.close()

    def opener(request, *, timeout):
        captured["url"] = request.full_url
        captured["authorization"] = request.get_header("Authorization")
        captured["payload"] = json.loads(request.data.decode("utf-8"))
        captured["timeout"] = timeout
        evidence_id = _bundle(evidence=(_evidence(),)).evidence_ids[0]
        content = {
            "schema_version": 1,
            "status": "ok",
            "answer": "只根据证据回答。",
            "claims": [
                {
                    "schema_version": 1,
                    "claim_id": "claim:one",
                    "text": "证据支持这条回答。",
                    "evidence_ids": [evidence_id],
                    "confidence": "supported",
                }
            ],
            "refusal_reason": None,
        }
        envelope = {"choices": [{"message": {"content": json.dumps(content, ensure_ascii=False)}}]}
        return Response(json.dumps(envelope, ensure_ascii=False).encode("utf-8"))

    provider = OpenAICompatibleProvider(
        api_key="unit-test",
        model_id="third-party-model",
        base_url="https://example.invalid/v1",
        opener=opener,
    )

    result = provider.complete(_bundle(evidence=(_evidence(),)), timeout_seconds=12)

    assert result.status == "ok"
    assert captured["url"] == "https://example.invalid/v1/chat/completions"
    assert captured["authorization"] == "Bearer unit-test"
    assert captured["timeout"] == 12
    payload = captured["payload"]
    assert isinstance(payload, dict)
    assert payload["model"] == "third-party-model"
    assert [message["role"] for message in payload["messages"]] == ["system", "user"]
    assert "unit-test" not in json.dumps(payload, ensure_ascii=False)
