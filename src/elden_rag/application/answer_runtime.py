"""Shared runtime wiring for the answer CLI and HTTP interface."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from elden_rag.answering import (
    DEFAULT_OPENAI_COMPATIBLE_BASE_URL,
    AnswerService,
    BaseAnswerProvider,
    FakeProvider,
    OpenAICompatibleProvider,
)
from elden_rag.answering.answer_service import ANSWER_RUNTIME_VERSION
from elden_rag.answering.providers.base import (
    ProviderConfigurationError,
    ProviderRawOutput,
)
from elden_rag.config import (
    ConfigurationError,
    Profile,
    ProviderKind,
    RuntimeConfig,
    resolve_provider_secret,
)
from elden_rag.domain.answer import EvidenceBundle, ModelMetadata, AnswerResponse


@dataclass(frozen=True, slots=True)
class RetryPolicy:
    """Bounded retry settings shared by every transport."""

    max_retries: int = 0
    backoff_seconds: float = 0.0


class ConfiguredUnavailableProvider(BaseAnswerProvider):
    """Safe placeholder for a configured provider with no local adapter."""

    def __init__(self, *, provider_id: str, model_id: str, reason: str) -> None:
        self.metadata = ModelMetadata(
            provider_id=provider_id,
            model_id=model_id,
            protocol_version="p3-provider-v1",
        )
        self.reason = reason

    def generate(
        self,
        bundle: EvidenceBundle,
        *,
        timeout_seconds: float | None = None,
    ) -> ProviderRawOutput:
        raise ProviderConfigurationError(self.reason)


def build_answer_provider(config: RuntimeConfig | None) -> Any | None:
    """Build the configured local or OpenAI-compatible answer provider."""

    if config is None:
        return None
    answering = config.answering
    if not answering.enabled or answering.provider is ProviderKind.DISABLED:
        return None
    if answering.provider is ProviderKind.FAKE:
        return FakeProvider(
            provider_id="fake",
            model_id=answering.model or "fake-answer-v1",
        )
    if answering.provider is ProviderKind.REMOTE:
        model_id = answering.model or "configured-remote"
        try:
            secret = resolve_provider_secret(config)
        except ConfigurationError:
            return ConfiguredUnavailableProvider(
                provider_id="remote",
                model_id=model_id,
                reason="remote answer provider configuration is unavailable",
            )
        assert secret is not None
        return OpenAICompatibleProvider(
            api_key=secret,
            model_id=model_id,
            base_url=(answering.base_url or DEFAULT_OPENAI_COMPATIBLE_BASE_URL),
        )
    raise ConfigurationError("answering.provider is not supported by this runtime")


class AnswerRuntime:
    """One answer service plus its safe transport/runtime diagnostics."""

    version = ANSWER_RUNTIME_VERSION

    def __init__(
        self,
        answer_service: AnswerService,
        *,
        retry_policy: RetryPolicy | None = None,
        config: RuntimeConfig | None = None,
    ) -> None:
        if not isinstance(answer_service, AnswerService):
            raise TypeError("answer_runtime requires an AnswerService")
        self.answer_service = answer_service
        self.config = config
        self.retry_policy = retry_policy or RetryPolicy()
        # Reuse the AnswerService validation so direct construction and
        # configuration-based construction share the exact same bounds.
        AnswerService._validate_retry_options(
            self.retry_policy.max_retries,
            self.retry_policy.backoff_seconds,
        )

    @classmethod
    def from_config(
        cls,
        search_service: Any,
        config: RuntimeConfig | None = None,
        *,
        answer_service: AnswerService | None = None,
    ) -> "AnswerRuntime":
        if answer_service is None:
            provider = build_answer_provider(config)
            answering = config.answering if config is not None else None
            answer_service = AnswerService(
                provider,
                search_service=search_service,
                remote=bool(
                    answering
                    and (
                        answering.remote_enabled
                        or config.profile is Profile.PUBLIC_DEMO
                    )
                ),
                allow_proprietary_text=bool(
                    answering and answering.allow_proprietary_text
                ),
            )
        answering = config.answering if config is not None else None
        return cls(
            answer_service,
            config=config,
            retry_policy=RetryPolicy(
                max_retries=answering.max_retries if answering is not None else 0,
                backoff_seconds=(
                    answering.retry_backoff_seconds if answering is not None else 0.0
                ),
            ),
        )

    @classmethod
    def from_openai_compatible(
        cls,
        search_service: Any,
        *,
        credential: str,
        model_id: str,
        base_url: str,
        provider_id: str = "openai-compatible",
        retry_policy: RetryPolicy | None = None,
        allow_proprietary_text: bool = False,
    ) -> "AnswerRuntime":
        """Build an in-memory remote runtime without persisting credentials."""

        provider = OpenAICompatibleProvider(
            api_key=credential,
            model_id=model_id,
            base_url=base_url,
            provider_id=provider_id,
        )
        return cls(
            AnswerService(
                provider,
                search_service=search_service,
                remote=True,
                allow_proprietary_text=allow_proprietary_text,
            ),
            retry_policy=retry_policy,
        )

    @property
    def provider(self) -> Any | None:
        return self.answer_service.provider

    @property
    def build_id(self) -> str | None:
        value = getattr(self.answer_service.search_service, "build_id", None)
        return str(value) if value is not None and str(value).strip() else None

    def answer(
        self,
        request: Any,
        *,
        timeout_seconds: float | None = None,
        max_retries: int | None = None,
        retry_backoff_seconds: float | None = None,
    ) -> AnswerResponse:
        policy = self.retry_policy
        if max_retries is not None or retry_backoff_seconds is not None:
            policy = RetryPolicy(
                max_retries=(
                    policy.max_retries if max_retries is None else max_retries
                ),
                backoff_seconds=(
                    policy.backoff_seconds
                    if retry_backoff_seconds is None
                    else retry_backoff_seconds
                ),
            )
            AnswerService._validate_retry_options(
                policy.max_retries,
                policy.backoff_seconds,
            )
        return self.answer_service.answer_with_retry(
            request,
            timeout_seconds=(
                timeout_seconds
                if timeout_seconds is not None
                else (
                    self.config.answering.timeout_seconds
                    if self.config is not None
                    else None
                )
            ),
            max_retries=policy.max_retries,
            retry_backoff_seconds=policy.backoff_seconds,
        )

    generate = answer
    invoke = answer

    def _provider_diagnostics(self) -> dict[str, Any]:
        provider = self.provider
        metadata = getattr(provider, "metadata", None)
        provider_id = getattr(metadata, "provider_id", None)
        model_id = getattr(metadata, "model_id", None)
        if provider is None:
            status = "disabled"
        elif isinstance(provider, ConfiguredUnavailableProvider):
            status = "unavailable"
        else:
            status = "ready"
        return {
            "status": status,
            "provider_id": provider_id,
            "model_id": model_id,
            "remote": bool(self.answer_service.remote),
            "allow_proprietary_text": bool(self.answer_service.allow_proprietary_text),
        }

    def diagnostics(self) -> dict[str, Any]:
        """Return operator-safe runtime state without paths, secrets or text."""

        service = self.answer_service.search_service
        profile = getattr(getattr(service, "profile", None), "value", None)
        if profile is None and getattr(service, "profile", None) is not None:
            profile = str(service.profile)
        retrieval: dict[str, Any] = {
            "status": "ready" if service is not None else "not_ready",
            "build_id": self.build_id,
            "profile": profile,
        }
        if service is not None:
            try:
                health = service.health()
            except Exception:
                health = None
            if health is not None and hasattr(health, "model_dump"):
                safe_health = health.model_dump(mode="json")
                for key in ("retrieval_profile", "backend", "degraded_reason"):
                    if safe_health.get(key) is not None:
                        retrieval[key] = safe_health[key]
        answering = self._provider_diagnostics()
        answering.update(
            {
                "runtime_version": self.version,
                "max_retries": self.retry_policy.max_retries,
                "retry_backoff_seconds": self.retry_policy.backoff_seconds,
                "timeout_seconds": (
                    self.config.answering.timeout_seconds
                    if self.config is not None
                    else 30.0
                ),
            }
        )
        return {
            "schema_version": self.version,
            "build_id": self.build_id,
            "status": "ready" if retrieval["status"] == "ready" else "not_ready",
            "retrieval": retrieval,
            "answering": answering,
        }


__all__ = [
    "ANSWER_RUNTIME_VERSION",
    "AnswerRuntime",
    "ConfiguredUnavailableProvider",
    "RetryPolicy",
    "build_answer_provider",
]
