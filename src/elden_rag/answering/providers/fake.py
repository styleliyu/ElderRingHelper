"""Deterministic offline provider used for P3 contract and failure tests."""

from __future__ import annotations

from enum import Enum
import json
import math

from elden_rag.domain.answer import EvidenceBundle, ModelMetadata

from .base import (
    BaseAnswerProvider,
    ProviderRawOutput,
    ProviderTimeoutError,
    validate_provider_input,
)


class FakeMode(str, Enum):
    NORMAL = "normal"
    NO_EVIDENCE = "no_evidence"
    TIMEOUT = "timeout"
    INVALID_FORMAT = "invalid_format"
    FORGED_CITATION = "forged_citation"
    REFUSAL = "refusal"


_MODE_ALIASES = {
    "format_error": FakeMode.INVALID_FORMAT.value,
    "invalid_output": FakeMode.INVALID_FORMAT.value,
    "forged_reference": FakeMode.FORGED_CITATION.value,
    "refused": FakeMode.REFUSAL.value,
}


class FakeProvider(BaseAnswerProvider):
    """Return fixed, local-only payloads without sleeping or making network calls."""

    def __init__(
        self,
        mode: str | FakeMode = FakeMode.NORMAL,
        *,
        behavior: str | FakeMode | None = None,
        provider_id: str = "fake",
        model_id: str = "fake-answer-v1",
        protocol_version: str = "p3-provider-v1",
        latency_seconds: float = 0.0,
    ) -> None:
        selected = behavior if behavior is not None else mode
        raw_mode = selected.value if isinstance(selected, FakeMode) else str(selected)
        normalized = _MODE_ALIASES.get(raw_mode, raw_mode)
        try:
            self.mode = FakeMode(normalized)
        except ValueError as exc:
            raise ValueError(f"unsupported fake provider mode: {selected}") from exc
        if not provider_id.strip() or not model_id.strip() or not protocol_version.strip():
            raise ValueError("fake provider metadata must be non-empty")
        if isinstance(latency_seconds, bool) or not math.isfinite(float(latency_seconds)) or latency_seconds < 0:
            raise ValueError("fake provider latency_seconds must be finite and non-negative")
        self.latency_seconds = float(latency_seconds)
        self.metadata = ModelMetadata(
            provider_id=provider_id,
            model_id=model_id,
            protocol_version=protocol_version,
        )

    def generate(
        self,
        bundle: EvidenceBundle,
        *,
        timeout_seconds: float | None = None,
    ) -> ProviderRawOutput:
        validate_provider_input(bundle, timeout_seconds=timeout_seconds)
        if self.mode is FakeMode.TIMEOUT or (
            timeout_seconds is not None and self.latency_seconds > timeout_seconds
        ):
            raise ProviderTimeoutError(provider_id=self.metadata.provider_id)
        if self.mode is FakeMode.INVALID_FORMAT:
            return "not-json-output"
        if self.mode is FakeMode.FORGED_CITATION:
            return self._json(
                {
                    "schema_version": 1,
                    "status": "ok",
                    "answer": "这是一条带越界引用的假答案。",
                    "claims": [
                        {
                            "schema_version": 1,
                            "claim_id": "claim-forged",
                            "text": "这条声明引用了不属于输入 bundle 的 evidence。",
                            "evidence_ids": ["evidence:forged-by-fake-provider"],
                            "confidence": "supported",
                        }
                    ],
                }
            )
        if self.mode is FakeMode.REFUSAL:
            return self._json(
                {
                    "schema_version": 1,
                    "status": "refused",
                    "answer": "离线假模型拒绝生成答案。",
                    "claims": [],
                    "refusal_reason": "fake refusal",
                }
            )
        if self.mode is FakeMode.NO_EVIDENCE or not bundle.is_generatable:
            return self._json(
                {
                    "schema_version": 1,
                    "status": "no_evidence",
                    "answer": "没有足够的检索证据生成答案。",
                    "claims": [],
                }
            )

        evidence_id = bundle.evidence_ids[0]
        return self._json(
            {
                "schema_version": 1,
                "status": "ok",
                "answer": f"离线假模型仅根据 {evidence_id} 组织了答案。",
                "claims": [
                    {
                        "schema_version": 1,
                        "claim_id": "claim-1",
                        "text": f"该声明只引用输入 bundle 中的 {evidence_id}。",
                        "evidence_ids": [evidence_id],
                        "confidence": "supported",
                    }
                ],
            }
        )

    @staticmethod
    def _json(value: dict[str, object]) -> str:
        return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"))


__all__ = ["FakeMode", "FakeProvider"]
