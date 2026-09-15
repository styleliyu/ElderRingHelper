"""Vendor-neutral provider protocol and safe output boundary."""

from __future__ import annotations

from collections.abc import Callable, Mapping
from enum import Enum
import json
import math
from typing import TYPE_CHECKING, Any, Protocol, TypeAlias

from pydantic import ValidationError

from elden_rag.domain.answer import (
    AnswerError,
    EvidenceBundle,
    ModelMetadata,
    ProviderMetadata,
    ProviderOutput,
    ProviderResponse,
    ProviderResult,
)

if TYPE_CHECKING:
    from ..prompt import AnswerPrompt


ProviderRawOutput: TypeAlias = str | bytes | Mapping[str, Any] | ProviderOutput


class ProviderErrorCategory(str, Enum):
    """Stable failure categories exposed to a future answer service."""

    DISABLED = "provider_disabled"
    TIMEOUT = "provider_timeout"
    UNAVAILABLE = "provider_unavailable"
    INVALID_OUTPUT = "invalid_output"
    FORGED_CITATION = "forged_citation"
    MISSING_CITATION = "citation_missing"
    CONFIGURATION = "provider_configuration"


class ProviderError(RuntimeError):
    """Base provider error whose message never contains a raw provider payload."""

    category = ProviderErrorCategory.UNAVAILABLE
    retryable = False

    def __init__(self, message: str = "answer provider failed", *, provider_id: str | None = None) -> None:
        # Provider SDK exceptions and response bodies are deliberately not
        # chained into this public error.  The caller gets a stable category and
        # safe message, while an operator can still inspect the process locally.
        safe = _safe_message(message)
        super().__init__(safe)
        self.message = safe
        self.provider_id = provider_id

    @property
    def code(self) -> str:
        return self.category.value

    def as_answer_error(self) -> AnswerError:
        return AnswerError(
            category=self.category.value,
            message=self.message,
            retryable=self.retryable,
        )


class ProviderTimeoutError(ProviderError):
    category = ProviderErrorCategory.TIMEOUT
    retryable = True

    def __init__(self, *, provider_id: str | None = None) -> None:
        super().__init__("answer provider request timed out", provider_id=provider_id)


class ProviderUnavailableError(ProviderError):
    category = ProviderErrorCategory.UNAVAILABLE
    retryable = True

    def __init__(self, *, provider_id: str | None = None) -> None:
        super().__init__("answer provider is unavailable", provider_id=provider_id)


class ProviderFormatError(ProviderError):
    category = ProviderErrorCategory.INVALID_OUTPUT

    def __init__(self, *, provider_id: str | None = None) -> None:
        super().__init__("answer provider returned invalid structured output", provider_id=provider_id)


class ProviderCitationError(ProviderError):
    category = ProviderErrorCategory.FORGED_CITATION

    def __init__(self, *, provider_id: str | None = None) -> None:
        super().__init__("answer provider referenced evidence outside the supplied bundle", provider_id=provider_id)


class ProviderMissingCitationError(ProviderError):
    category = ProviderErrorCategory.MISSING_CITATION

    def __init__(self, *, provider_id: str | None = None) -> None:
        super().__init__(
            "answer provider returned a claim without an evidence citation",
            provider_id=provider_id,
        )


class ProviderDisabledError(ProviderError):
    category = ProviderErrorCategory.DISABLED

    def __init__(self) -> None:
        super().__init__("answer provider is disabled")


class ProviderConfigurationError(ProviderError):
    category = ProviderErrorCategory.CONFIGURATION

    def __init__(self, message: str = "answer provider configuration is invalid") -> None:
        super().__init__(message)


class ProviderProtocolError(ProviderError):
    category = ProviderErrorCategory.CONFIGURATION

    def __init__(self, message: str = "provider protocol input is invalid", *, provider_id: str | None = None) -> None:
        super().__init__(message, provider_id=provider_id)


class AnswerProvider(Protocol):
    """Minimal provider surface; implementations know nothing about storage."""

    metadata: ModelMetadata

    def complete(
        self,
        bundle: EvidenceBundle,
        *,
        timeout_seconds: float | None = None,
    ) -> ProviderOutput:
        """Return locally parsed structured output for one evidence bundle."""

    def generate(
        self,
        bundle: EvidenceBundle,
        *,
        timeout_seconds: float | None = None,
    ) -> ProviderRawOutput:
        """Return an untrusted provider payload for local parsing."""


ProviderProtocol = AnswerProvider
Provider = AnswerProvider
ModelProvider = AnswerProvider


def _safe_message(message: str) -> str:
    """Keep exception strings generic and strip common credential-shaped text."""

    if not isinstance(message, str) or not message.strip():
        return "answer provider failed"
    # Do not return arbitrary SDK text.  This is intentionally conservative:
    # provider errors are control-flow diagnostics, not debugging transcripts.
    lowered = message.casefold()
    if any(token in lowered for token in ("api_key", "apikey", "authorization", "bearer", "password", "secret", "token=")):
        return "answer provider failed"
    return message.strip()[:240]


def _validate_input(bundle: EvidenceBundle, timeout_seconds: float | None) -> None:
    if not isinstance(bundle, EvidenceBundle):
        raise ProviderProtocolError("provider input must be an EvidenceBundle")
    if timeout_seconds is not None:
        if isinstance(timeout_seconds, bool) or not math.isfinite(float(timeout_seconds)):
            raise ProviderConfigurationError("provider timeout must be finite")
        if float(timeout_seconds) <= 0:
            raise ProviderConfigurationError("provider timeout must be positive")


def validate_provider_input(
    bundle: EvidenceBundle,
    *,
    timeout_seconds: float | None = None,
) -> None:
    """Validate the public provider input boundary for custom adapters."""

    _validate_input(bundle, timeout_seconds)


def _payload_from_raw(raw: ProviderRawOutput, *, provider_id: str | None) -> Mapping[str, Any] | ProviderOutput:
    if isinstance(raw, ProviderOutput):
        return raw
    if isinstance(raw, bytes):
        raw, valid_utf8 = _decode_utf8(raw)
        if not valid_utf8:
            raise ProviderFormatError(provider_id=provider_id) from None
    if isinstance(raw, str):
        if not raw.strip():
            raise ProviderFormatError(provider_id=provider_id)
        value, valid_json = _decode_json(raw)
        if not valid_json:
            raise ProviderFormatError(provider_id=provider_id) from None
        raw = value
    if not isinstance(raw, Mapping):
        raise ProviderFormatError(provider_id=provider_id)
    return raw


def _decode_utf8(value: bytes) -> tuple[str, bool]:
    try:
        return value.decode("utf-8"), True
    except UnicodeDecodeError:
        return "", False


def _decode_json(value: str) -> tuple[Any, bool]:
    try:
        return json.loads(
            value,
            parse_constant=lambda constant: (_ for _ in ()).throw(ValueError(constant)),
        ), True
    except (TypeError, ValueError, json.JSONDecodeError):
        return None, False


def parse_provider_output(
    raw: ProviderRawOutput,
    *,
    bundle: EvidenceBundle,
    provider_id: str | None = None,
) -> ProviderOutput:
    """Parse and boundary-check one untrusted provider response.

    The parser intentionally checks citation existence only.  Whether an
    existing evidence item actually supports a natural-language claim remains
    a later citation-audit concern and is not delegated to the provider.
    """

    _validate_input(bundle, None)
    payload = _payload_from_raw(raw, provider_id=provider_id)
    if isinstance(payload, Mapping) and _has_missing_citation(payload):
        raise ProviderMissingCitationError(provider_id=provider_id)
    if isinstance(payload, ProviderOutput):
        output = payload
    else:
        output, valid_output = _validate_output(payload)
        if not valid_output:
            raise ProviderFormatError(provider_id=provider_id) from None
    if output.status == "ok":
        if any(not claim.evidence_ids for claim in output.claims):
            raise ProviderMissingCitationError(provider_id=provider_id)
        if not bundle.is_generatable:
            raise ProviderProtocolError(
                "provider cannot produce a factual answer from an ineligible evidence bundle",
                provider_id=provider_id,
            )
        known = set(bundle.evidence_ids)
        if any(evidence_id not in known for claim in output.claims for evidence_id in claim.evidence_ids):
            raise ProviderCitationError(provider_id=provider_id)
    return output


def _has_missing_citation(value: Mapping[str, Any]) -> bool:
    if value.get("status") != "ok":
        return False
    claims = value.get("claims")
    if not isinstance(claims, (list, tuple)):
        return False
    for claim in claims:
        if not isinstance(claim, Mapping):
            continue
        evidence_ids = claim.get("evidence_ids", claim.get("citations"))
        if evidence_ids is None or evidence_ids == [] or evidence_ids == ():
            return True
    return False


def _validate_output(value: Mapping[str, Any]) -> tuple[ProviderOutput | None, bool]:
    try:
        return ProviderOutput.model_validate(value), True
    except ValidationError:
        return None, False


class BaseAnswerProvider:
    """Convenience base class that converts raw output into ``ProviderOutput``."""

    metadata: ModelMetadata

    def generate(
        self,
        bundle: EvidenceBundle,
        *,
        timeout_seconds: float | None = None,
    ) -> ProviderRawOutput:
        raise NotImplementedError

    def generate_with_prompt(
        self,
        bundle: EvidenceBundle,
        prompt: AnswerPrompt,
        *,
        timeout_seconds: float | None = None,
    ) -> ProviderRawOutput:
        """Generate with a rendered prompt while preserving the P3-T1 hook.

        The default delegates to ``generate`` so existing provider adapters
        remain source-compatible.  A real adapter may override this method to
        send the prompt messages to its SDK; it still receives the same
        request-scoped EvidenceBundle and its output is parsed locally.
        """

        return self.generate(bundle, timeout_seconds=timeout_seconds)

    def _complete_call(
        self,
        bundle: EvidenceBundle,
        *,
        timeout_seconds: float | None,
        call: Callable[[], ProviderRawOutput],
    ) -> ProviderOutput:
        _validate_input(bundle, timeout_seconds)
        metadata = getattr(self, "metadata", None)
        if not isinstance(metadata, ModelMetadata):
            raise ProviderConfigurationError("provider metadata is invalid")
        provider_id = metadata.provider_id
        provider_error: ProviderError | None = None
        try:
            raw = call()
        except ProviderError:
            raise
        except TimeoutError:
            provider_error = ProviderTimeoutError(provider_id=provider_id)
        except Exception:
            provider_error = ProviderUnavailableError(provider_id=provider_id)
        if provider_error is not None:
            raise provider_error
        return parse_provider_output(raw, bundle=bundle, provider_id=provider_id)

    def complete(
        self,
        bundle: EvidenceBundle,
        *,
        timeout_seconds: float | None = None,
    ) -> ProviderOutput:
        return self._complete_call(
            bundle,
            timeout_seconds=timeout_seconds,
            call=lambda: self.generate(bundle, timeout_seconds=timeout_seconds),
        )

    def complete_with_prompt(
        self,
        bundle: EvidenceBundle,
        prompt: AnswerPrompt,
        *,
        timeout_seconds: float | None = None,
    ) -> ProviderOutput:
        """Complete from a generated prompt using the same local parser."""

        return self._complete_call(
            bundle,
            timeout_seconds=timeout_seconds,
            call=lambda: self.generate_with_prompt(
                bundle,
                prompt,
                timeout_seconds=timeout_seconds,
            ),
        )

    def invoke(
        self,
        bundle: EvidenceBundle,
        *,
        timeout_seconds: float | None = None,
    ) -> ProviderOutput:
        """Alias for integrations that call one provider invocation ``invoke``."""

        return self.complete(bundle, timeout_seconds=timeout_seconds)

    def invoke_with_prompt(
        self,
        bundle: EvidenceBundle,
        prompt: AnswerPrompt,
        *,
        timeout_seconds: float | None = None,
    ) -> ProviderOutput:
        """Alias for prompt-aware integrations."""

        return self.complete_with_prompt(
            bundle,
            prompt,
            timeout_seconds=timeout_seconds,
        )


def complete_provider(
    provider: AnswerProvider | None,
    bundle: EvidenceBundle,
    *,
    timeout_seconds: float | None = None,
) -> ProviderOutput:
    """Invoke any provider implementation through the same safe boundary."""

    _validate_input(bundle, timeout_seconds)
    if provider is None:
        raise ProviderDisabledError()
    provider_id = getattr(getattr(provider, "metadata", None), "provider_id", None)
    provider_error: ProviderError | None = None
    complete = getattr(provider, "complete", None)
    try:
        if callable(complete):
            raw = complete(bundle, timeout_seconds=timeout_seconds)
        else:
            generate = getattr(provider, "generate", None)
            if not callable(generate):
                raise ProviderConfigurationError("provider does not implement generate")
            raw = generate(bundle, timeout_seconds=timeout_seconds)
    except ProviderError:
        raise
    except TimeoutError:
        provider_error = ProviderTimeoutError(provider_id=provider_id)
    except ProviderConfigurationError:
        raise
    except Exception:
        provider_error = ProviderUnavailableError(provider_id=provider_id)
    if provider_error is not None:
        raise provider_error
    return parse_provider_output(raw, bundle=bundle, provider_id=provider_id)


# Compatibility names for callers that use the shorter provider terminology.
ProviderOutputError = ProviderFormatError
ProviderContractError = ProviderProtocolError
BaseProvider = BaseAnswerProvider


__all__ = [
    "AnswerProvider",
    "BaseAnswerProvider",
    "BaseProvider",
    "ProviderCitationError",
    "ProviderConfigurationError",
    "ProviderContractError",
    "ProviderDisabledError",
    "ProviderError",
    "ProviderErrorCategory",
    "ProviderFormatError",
    "ProviderMissingCitationError",
    "ProviderOutput",
    "ProviderOutputError",
    "ProviderMetadata",
    "ProviderResponse",
    "ProviderResult",
    "ProviderProtocol",
    "Provider",
    "ModelProvider",
    "ProviderProtocolError",
    "ProviderRawOutput",
    "ProviderTimeoutError",
    "ProviderUnavailableError",
    "complete_provider",
    "parse_provider_output",
    "validate_provider_input",
]
