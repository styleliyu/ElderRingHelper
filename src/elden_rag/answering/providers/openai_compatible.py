"""Minimal OpenAI-compatible chat-completions provider.

The adapter deliberately uses the standard library: configuration supplies a
base URL and model, while the API key is resolved from the process environment
before construction.  Provider responses remain untrusted and are parsed by
the existing local structured-output and citation boundary.
"""

from __future__ import annotations

from collections.abc import Callable
import json
import socket
from typing import Any
from urllib.error import HTTPError, URLError
from urllib.parse import urlsplit
from urllib.request import Request, urlopen

from elden_rag.answering.prompt import AnswerPrompt, PromptBuilder
from elden_rag.domain.answer import EvidenceBundle, ModelMetadata

from .base import (
    BaseAnswerProvider,
    ProviderConfigurationError,
    ProviderFormatError,
    ProviderRawOutput,
    ProviderTimeoutError,
    ProviderUnavailableError,
    validate_provider_input,
)


DEFAULT_OPENAI_COMPATIBLE_BASE_URL = "https://api.openai.com/v1"
MAX_PROVIDER_RESPONSE_BYTES = 2_000_000


class OpenAICompatibleProvider(BaseAnswerProvider):
    """Call an OpenAI-compatible ``chat/completions`` endpoint."""

    def __init__(
        self,
        *,
        api_key: str,
        model_id: str,
        base_url: str = DEFAULT_OPENAI_COMPATIBLE_BASE_URL,
        provider_id: str = "openai-compatible",
        opener: Callable[..., Any] = urlopen,
    ) -> None:
        if not isinstance(api_key, str) or not api_key.strip():
            raise ProviderConfigurationError("remote provider API key is unavailable")
        if not isinstance(model_id, str) or not model_id.strip():
            raise ProviderConfigurationError("remote provider model is unavailable")
        if not isinstance(provider_id, str) or not provider_id.strip():
            raise ProviderConfigurationError(
                "remote provider identifier is unavailable"
            )
        if not callable(opener):
            raise ProviderConfigurationError("remote provider transport is unavailable")
        endpoint = self._endpoint(base_url)
        self._api_key = api_key.strip()
        self._endpoint_url = endpoint
        self._model_id = model_id.strip()
        self._opener = opener
        self.metadata = ModelMetadata(
            provider_id=provider_id.strip(),
            model_id=self._model_id,
            protocol_version="openai-chat-completions-v1",
        )

    @staticmethod
    def _endpoint(base_url: str) -> str:
        if not isinstance(base_url, str) or not base_url.strip():
            raise ProviderConfigurationError("remote provider base URL is unavailable")
        value = base_url.strip().rstrip("/")
        parsed = urlsplit(value)
        if (
            parsed.scheme not in {"http", "https"}
            or not parsed.netloc
            or parsed.username is not None
            or parsed.password is not None
            or parsed.query
            or parsed.fragment
        ):
            raise ProviderConfigurationError("remote provider base URL is invalid")
        if value.casefold().endswith("/chat/completions"):
            return value
        return f"{value}/chat/completions"

    def generate(
        self,
        bundle: EvidenceBundle,
        *,
        timeout_seconds: float | None = None,
    ) -> ProviderRawOutput:
        prompt = PromptBuilder().build(bundle)
        return self.generate_with_prompt(
            bundle,
            prompt,
            timeout_seconds=timeout_seconds,
        )

    def generate_with_prompt(
        self,
        bundle: EvidenceBundle,
        prompt: AnswerPrompt,
        *,
        timeout_seconds: float | None = None,
    ) -> ProviderRawOutput:
        validate_provider_input(bundle, timeout_seconds=timeout_seconds)
        if not isinstance(prompt, AnswerPrompt):
            raise ProviderConfigurationError("remote provider prompt is invalid")
        payload = json.dumps(
            {
                "model": self._model_id,
                "messages": list(prompt.messages),
                "temperature": 0,
                "stream": False,
            },
            ensure_ascii=False,
            separators=(",", ":"),
        ).encode("utf-8")
        request = Request(
            self._endpoint_url,
            data=payload,
            method="POST",
            headers={
                "Accept": "application/json",
                "Authorization": f"Bearer {self._api_key}",
                "Content-Type": "application/json; charset=utf-8",
            },
        )
        try:
            with self._opener(request, timeout=timeout_seconds) as response:
                raw = response.read(MAX_PROVIDER_RESPONSE_BYTES + 1)
        except (TimeoutError, socket.timeout):
            raise ProviderTimeoutError(provider_id=self.metadata.provider_id) from None
        except (HTTPError, URLError, OSError):
            raise ProviderUnavailableError(
                provider_id=self.metadata.provider_id
            ) from None
        if len(raw) > MAX_PROVIDER_RESPONSE_BYTES:
            raise ProviderFormatError(provider_id=self.metadata.provider_id)
        try:
            envelope = json.loads(raw.decode("utf-8"))
            choices = envelope["choices"]
            content = choices[0]["message"]["content"]
        except (
            UnicodeDecodeError,
            json.JSONDecodeError,
            KeyError,
            IndexError,
            TypeError,
        ):
            raise ProviderFormatError(provider_id=self.metadata.provider_id) from None
        if not isinstance(content, str) or not content.strip():
            raise ProviderFormatError(provider_id=self.metadata.provider_id)
        value = content.strip()
        if value.startswith("```json") and value.endswith("```"):
            value = value[7:-3].strip()
        elif value.startswith("```") and value.endswith("```"):
            value = value[3:-3].strip()
        return value


__all__ = [
    "DEFAULT_OPENAI_COMPATIBLE_BASE_URL",
    "MAX_PROVIDER_RESPONSE_BYTES",
    "OpenAICompatibleProvider",
]
