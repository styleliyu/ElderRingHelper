"""Provider-independent orchestration for structured answer generation."""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
import inspect
import math
from typing import Any, Protocol

from elden_rag.domain.answer import EvidenceBundle, ModelMetadata, ProviderOutput

from .prompt import (
    OUTPUT_PROTOCOL_VERSION,
    OUTPUT_SCHEMA_VERSION,
    PROMPT_VERSION,
    AnswerPrompt,
    PromptBuilder,
)
from .providers.base import (
    AnswerProvider,
    ProviderError,
    ProviderConfigurationError,
    ProviderRawOutput,
    ProviderTimeoutError,
    ProviderUnavailableError,
    complete_provider,
    parse_provider_output,
)
from .providers.base import ProviderDisabledError


GENERATION_CONFIG_VERSION = "p3-generation-v1"


@dataclass(frozen=True, slots=True)
class GenerationConfig:
    """Versioned generation parameters independent of any vendor SDK."""

    config_version: str = GENERATION_CONFIG_VERSION
    prompt_version: str = PROMPT_VERSION
    output_protocol_version: str = OUTPUT_PROTOCOL_VERSION
    output_schema_version: int = OUTPUT_SCHEMA_VERSION
    temperature: float = 0.0
    max_output_tokens: int = 512
    response_format: str = "json"

    def __post_init__(self) -> None:
        if not self.config_version.strip():
            raise ValueError("generation config version must be non-empty")
        if not self.prompt_version.strip() or not self.output_protocol_version.strip():
            raise ValueError("generation prompt/protocol versions must be non-empty")
        if type(self.output_schema_version) is not int or self.output_schema_version < 1:
            raise ValueError("output_schema_version must be a positive integer")
        if isinstance(self.temperature, bool) or not math.isfinite(float(self.temperature)):
            raise ValueError("temperature must be finite")
        if not 0.0 <= float(self.temperature) <= 2.0:
            raise ValueError("temperature must be between 0 and 2")
        if type(self.max_output_tokens) is not int or not 1 <= self.max_output_tokens <= 32768:
            raise ValueError("max_output_tokens must be between 1 and 32768")
        if self.response_format != "json":
            raise ValueError("response_format must be json")

    def as_dict(self) -> dict[str, Any]:
        return {
            "config_version": self.config_version,
            "prompt_version": self.prompt_version,
            "output_protocol_version": self.output_protocol_version,
            "output_schema_version": self.output_schema_version,
            "temperature": float(self.temperature),
            "max_output_tokens": self.max_output_tokens,
            "response_format": self.response_format,
        }


@dataclass(frozen=True, slots=True)
class GenerationResult:
    """Parsed provider output together with safe generation trace metadata."""

    output: ProviderOutput
    prompt: AnswerPrompt
    diagnostics: Mapping[str, Any]
    model: ModelMetadata | None = None

    def __post_init__(self) -> None:
        object.__setattr__(self, "diagnostics", dict(self.diagnostics))


class PromptAwareProvider(Protocol):
    """Optional extension implemented by adapters that consume chat messages."""

    metadata: ModelMetadata

    def complete_with_prompt(
        self,
        bundle: EvidenceBundle,
        prompt: AnswerPrompt,
        *,
        timeout_seconds: float | None = None,
    ) -> ProviderOutput | ProviderRawOutput:
        ...


def _accepts_keyword(callable_obj: Any, name: str) -> bool:
    try:
        parameters = inspect.signature(callable_obj).parameters.values()
    except (TypeError, ValueError):
        return False
    return any(
        parameter.kind is inspect.Parameter.VAR_KEYWORD or parameter.name == name
        for parameter in parameters
    )


def _call_compat(callable_obj: Any, *args: Any, **kwargs: Any) -> Any:
    """Call an adapter while tolerating legacy methods without optional kwargs."""

    try:
        parameters = inspect.signature(callable_obj).parameters.values()
    except (TypeError, ValueError):
        return callable_obj(*args, **kwargs)
    accepts_kwargs = any(
        parameter.kind is inspect.Parameter.VAR_KEYWORD
        for parameter in parameters
    )
    if accepts_kwargs:
        return callable_obj(*args, **kwargs)
    accepted = {
        parameter.name
        for parameter in parameters
        if parameter.kind
        in {inspect.Parameter.POSITIONAL_OR_KEYWORD, inspect.Parameter.KEYWORD_ONLY}
    }
    return callable_obj(
        *args,
        **{key: value for key, value in kwargs.items() if key in accepted},
    )


def _provider_metadata(provider: Any) -> ModelMetadata | None:
    value = getattr(provider, "metadata", None)
    return value if isinstance(value, ModelMetadata) else None


def _provider_id(provider: Any) -> str | None:
    metadata = _provider_metadata(provider)
    if metadata is not None:
        return metadata.provider_id
    value = getattr(provider, "provider_id", None)
    if value is None or not str(value).strip():
        return None
    return str(value).strip()


def _validate_timeout(timeout_seconds: float | None) -> None:
    if timeout_seconds is None:
        return
    if isinstance(timeout_seconds, bool) or not math.isfinite(float(timeout_seconds)):
        raise ProviderConfigurationError("provider timeout must be finite")
    if float(timeout_seconds) <= 0:
        raise ProviderConfigurationError("provider timeout must be positive")


def _invoke_raw(
    provider: AnswerProvider,
    bundle: EvidenceBundle,
    prompt: AnswerPrompt,
    *,
    timeout_seconds: float | None,
) -> ProviderRawOutput | ProviderOutput:
    """Invoke a prompt-aware adapter, then compatible P3-T1 adapters."""

    if provider is None:
        raise ProviderDisabledError()
    complete_with_prompt = getattr(provider, "complete_with_prompt", None)
    if callable(complete_with_prompt):
        return _call_compat(
            complete_with_prompt,
            bundle,
            prompt,
            timeout_seconds=timeout_seconds,
        )

    complete = getattr(provider, "complete", None)
    if callable(complete):
        kwargs: dict[str, Any] = {"timeout_seconds": timeout_seconds}
        if _accepts_keyword(complete, "prompt"):
            kwargs["prompt"] = prompt
        return _call_compat(complete, bundle, **kwargs)

    generate_with_prompt = getattr(provider, "generate_with_prompt", None)
    if callable(generate_with_prompt):
        return _call_compat(
            generate_with_prompt,
            bundle,
            prompt,
            timeout_seconds=timeout_seconds,
        )
    return complete_provider(provider, bundle, timeout_seconds=timeout_seconds)


def _invoke_and_parse(
    provider: AnswerProvider | None,
    bundle: EvidenceBundle,
    prompt: AnswerPrompt,
    *,
    timeout_seconds: float | None,
) -> ProviderOutput:
    provider_id = _provider_id(provider)
    try:
        raw = _invoke_raw(
            provider,
            bundle,
            prompt,
            timeout_seconds=timeout_seconds,
        )
    except ProviderError:
        raise
    except TimeoutError:
        raise ProviderTimeoutError(provider_id=provider_id) from None
    except Exception:
        # Do not expose SDK exception text or retain it as a cause.
        raise ProviderUnavailableError(provider_id=provider_id) from None
    return parse_provider_output(raw, bundle=bundle, provider_id=provider_id)


def _base_diagnostics(
    *,
    bundle: EvidenceBundle,
    prompt: AnswerPrompt,
    config: GenerationConfig,
    provider: Any,
    invoked: bool,
) -> dict[str, Any]:
    metadata = _provider_metadata(provider)
    value: dict[str, Any] = {
        "generation_version": "p3-answer-generation-v1",
        "provider_invoked": invoked,
        "bundle_id": bundle.bundle_id,
        "evidence_ids": list(prompt.evidence_ids),
        "evidence_count": len(prompt.evidence_ids),
        "prompt_version": prompt.prompt_version,
        "output_protocol_version": prompt.output_protocol_version,
        "output_schema_version": prompt.output_schema_version,
        "config": config.as_dict(),
    }
    if metadata is not None:
        value["provider_id"] = metadata.provider_id
        value["model_id"] = metadata.model_id
        value["protocol_version"] = metadata.protocol_version
        if metadata.revision is not None:
            value["model_revision"] = metadata.revision
    return value


class AnswerGenerator:
    """Turn one eligible EvidenceBundle into parsed structured provider output."""

    generator_version = "p3-answer-generation-v1"

    def __init__(
        self,
        provider: AnswerProvider | None,
        *,
        prompt_builder: PromptBuilder | None = None,
        config: GenerationConfig | None = None,
        generation_config: GenerationConfig | None = None,
    ) -> None:
        if config is not None and generation_config is not None:
            raise ValueError("config and generation_config cannot both be provided")
        selected_config = config or generation_config or GenerationConfig()
        if not isinstance(selected_config, GenerationConfig):
            raise TypeError("generation config must be GenerationConfig")
        self.provider = provider
        self.config = selected_config
        self.prompt_builder = prompt_builder or PromptBuilder(
            prompt_version=self.config.prompt_version,
            output_protocol_version=self.config.output_protocol_version,
            output_schema_version=self.config.output_schema_version,
        )

    @property
    def metadata(self) -> ModelMetadata | None:
        return _provider_metadata(self.provider)

    def build_prompt(self, bundle: EvidenceBundle) -> AnswerPrompt:
        return self.prompt_builder.build(bundle)

    prompt = build_prompt

    def diagnostics_for(
        self,
        bundle: EvidenceBundle,
        *,
        prompt: AnswerPrompt | None = None,
        invoked: bool = False,
    ) -> dict[str, Any]:
        """Return safe trace metadata for success or a provider failure."""

        rendered = prompt or self.build_prompt(bundle)
        return _base_diagnostics(
            bundle=bundle,
            prompt=rendered,
            config=self.config,
            provider=self.provider,
            invoked=invoked,
        )

    def run(
        self,
        bundle: EvidenceBundle,
        *,
        timeout_seconds: float | None = None,
    ) -> GenerationResult:
        if not isinstance(bundle, EvidenceBundle):
            raise TypeError("generation input must be an EvidenceBundle")
        _validate_timeout(timeout_seconds)
        prompt = self.build_prompt(bundle)
        if not bundle.is_generatable:
            status = "no_evidence" if bundle.status == "no_evidence" else "insufficient_evidence"
            output = ProviderOutput(status=status, claims=())  # type: ignore[arg-type]
            diagnostics = self.diagnostics_for(bundle, prompt=prompt, invoked=False)
            diagnostics["short_circuit"] = status
            return GenerationResult(
                output=output,
                prompt=prompt,
                diagnostics=diagnostics,
                model=None,
            )

        output = _invoke_and_parse(
            self.provider,
            bundle,
            prompt,
            timeout_seconds=timeout_seconds,
        )
        diagnostics = self.diagnostics_for(bundle, prompt=prompt, invoked=True)
        diagnostics["provider_status"] = output.status
        return GenerationResult(
            output=output,
            prompt=prompt,
            diagnostics=diagnostics,
            model=self.metadata,
        )

    def generate(
        self,
        bundle: EvidenceBundle,
        *,
        timeout_seconds: float | None = None,
    ) -> ProviderOutput:
        return self.run(bundle, timeout_seconds=timeout_seconds).output

    complete = generate
    invoke = generate


def generate_answer(
    bundle: EvidenceBundle,
    provider: AnswerProvider | None,
    *,
    timeout_seconds: float | None = None,
    config: GenerationConfig | None = None,
) -> ProviderOutput:
    """Functional convenience wrapper for one provider-independent generation."""

    return AnswerGenerator(provider, config=config).generate(
        bundle,
        timeout_seconds=timeout_seconds,
    )


__all__ = [
    "AnswerGenerator",
    "GENERATION_CONFIG_VERSION",
    "GenerationConfig",
    "GenerationResult",
    "PromptAwareProvider",
    "generate_answer",
]
