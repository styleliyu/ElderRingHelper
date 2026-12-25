"""Deterministic token-budget helpers for the offline answer layer.

P3 deliberately does not require a model SDK or a provider tokenizer.  The
answer context therefore uses a conservative, versioned local estimator.  It
is not presented as a provider's billing token count; it is a reproducible
upper-bound budget used to make bundle selection deterministic before a
provider is called.
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass
import json
import math
import unicodedata
from typing import Any


TOKEN_ESTIMATOR_VERSION = "unicode-run-v1"
TRUNCATION_MARKER = " [...truncated]"


def _is_cjk_like(character: str) -> bool:
    """Return whether a character is normally represented as its own token."""

    name = unicodedata.name(character, "")
    return any(
        marker in name
        for marker in (
            "CJK",
            "HIRAGANA",
            "KATAKANA",
            "HANGUL",
            "THAI",
            "LAO",
            "KHMER",
        )
    )


def estimate_text_tokens(value: str) -> int:
    """Estimate tokens without importing a model-specific tokenizer.

    CJK-like characters count individually.  Consecutive non-CJK characters
    (including punctuation, identifiers and JSON punctuation) are counted in
    four-character runs.  Whitespace is a separator and never makes the
    estimate zero for non-empty text.
    """

    if not isinstance(value, str):
        raise TypeError("token estimation expects text")
    if not value:
        return 0
    if value.isascii():
        return max(sum((len(run) + 3) // 4 for run in value.split()), 1)
    tokens = 0
    ascii_run = 0
    for character in value:
        if character.isspace():
            if ascii_run:
                tokens += math.ceil(ascii_run / 4)
                ascii_run = 0
            continue
        if not character.isascii() and _is_cjk_like(character):
            if ascii_run:
                tokens += math.ceil(ascii_run / 4)
                ascii_run = 0
            tokens += 1
        else:
            ascii_run += 1
    if ascii_run:
        tokens += math.ceil(ascii_run / 4)
    return max(tokens, 1)


def _jsonable(value: Any) -> Any:
    if hasattr(value, "model_dump"):
        return value.model_dump(mode="json")
    if isinstance(value, Mapping):
        return {str(key): _jsonable(item) for key, item in value.items()}
    if isinstance(value, (set, frozenset)):
        return [_jsonable(item) for item in sorted(value, key=repr)]
    if isinstance(value, (tuple, list)):
        return [_jsonable(item) for item in value]
    return value


def estimate_value_tokens(value: Any) -> int:
    """Estimate a JSON-compatible value using the same stable text rules."""

    if isinstance(value, str):
        return estimate_text_tokens(value)
    try:
        encoded = json.dumps(
            _jsonable(value),
            ensure_ascii=False,
            sort_keys=True,
            separators=(",", ":"),
            default=str,
        )
    except (TypeError, ValueError):
        encoded = str(value)
    return estimate_text_tokens(encoded)


def estimate_evidence_tokens(evidence: Any) -> int:
    """Estimate the provider-visible semantic payload of one Evidence item.

    Field names and JSON punctuation are a small fixed envelope in every
    provider serialization, so the estimator counts the semantic values
    individually.  This keeps the budget useful for small fixtures while
    still accounting for source URLs, structured facts and version metadata.
    """

    if hasattr(evidence, "model_dump"):
        payload = evidence.model_dump(mode="json", exclude_none=True)
    elif isinstance(evidence, Mapping):
        payload = dict(evidence)
    else:
        raise TypeError("evidence token estimation expects an Evidence-like value")
    tokens = 2  # object envelope and the stable citation boundary
    scalar_fields = (
        "evidence_id",
        "chunk_id",
        "entity_id",
        "evidence_type",
        "evidence_kind",
        "game_version",
        "data_version",
        "build_id",
        "strength",
    )
    for field in scalar_fields:
        value = payload.get(field)
        if value is not None:
            tokens += estimate_text_tokens(str(value))
    for field in ("entity_ids",):
        for value in payload.get(field) or ():
            tokens += estimate_text_tokens(str(value))
    if payload.get("text"):
        tokens += estimate_text_tokens(str(payload["text"]))
    if payload.get("structured_fact"):
        tokens += estimate_value_tokens(payload["structured_fact"])
    for source in payload.get("source_refs") or payload.get("sources") or ():
        if hasattr(source, "model_dump"):
            source = source.model_dump(mode="json")
        if isinstance(source, Mapping):
            for key in (
                "source_id",
                "dataset",
                "file",
                "path",
                "record_ids",
                "repository_url",
                "revision",
                "table",
                "url",
                "license",
                "usage_restrictions",
            ):
                value = source.get(key)
                if value is not None:
                    tokens += estimate_value_tokens(value)
        else:
            tokens += estimate_text_tokens(str(source))
    if "publicly_releasable" in payload:
        tokens += 1
    return max(tokens, 1)


@dataclass(frozen=True, slots=True)
class TokenBudget:
    """A finite, deterministic context budget."""

    max_tokens: int = 2048
    estimator_version: str = TOKEN_ESTIMATOR_VERSION

    def __post_init__(self) -> None:
        if type(self.max_tokens) is not int or self.max_tokens <= 0:
            raise ValueError("max_tokens must be a positive integer")
        if self.estimator_version != TOKEN_ESTIMATOR_VERSION:
            raise ValueError("unsupported token estimator version")

    def estimate(self, value: Any) -> int:
        if isinstance(value, str):
            return estimate_text_tokens(value)
        return estimate_value_tokens(value)

    def estimate_evidence(self, evidence: Any) -> int:
        return estimate_evidence_tokens(evidence)

    def remaining(self, used_tokens: int) -> int:
        if type(used_tokens) is not int or used_tokens < 0:
            raise ValueError("used_tokens must be a non-negative integer")
        return max(0, self.max_tokens - used_tokens)

    def fits(self, used_tokens: int, value: Any) -> bool:
        return used_tokens + self.estimate(value) <= self.max_tokens


@dataclass(frozen=True, slots=True)
class TokenUsage:
    """Serializable accounting returned by a bundle selection run."""

    max_tokens: int
    used_tokens: int
    selected_count: int
    truncated_count: int = 0

    def __post_init__(self) -> None:
        if self.max_tokens <= 0:
            raise ValueError("max_tokens must be positive")
        if self.used_tokens < 0 or self.used_tokens > self.max_tokens:
            raise ValueError("used_tokens must be within the token budget")
        if self.selected_count < 0 or self.truncated_count < 0:
            raise ValueError("token usage counts must be non-negative")

    @property
    def remaining_tokens(self) -> int:
        return self.max_tokens - self.used_tokens

    def as_dict(self) -> dict[str, int | str]:
        return {
            "estimator_version": TOKEN_ESTIMATOR_VERSION,
            "max_tokens": self.max_tokens,
            "used_tokens": self.used_tokens,
            "remaining_tokens": self.remaining_tokens,
            "selected_count": self.selected_count,
            "truncated_count": self.truncated_count,
        }


def truncate_text_to_budget(value: str, max_tokens: int) -> tuple[str, bool]:
    """Keep a deterministic prefix that fits, retaining a boundary marker."""

    if not isinstance(value, str):
        raise TypeError("text truncation expects a string")
    if type(max_tokens) is not int or max_tokens < 0:
        raise ValueError("max_tokens must be a non-negative integer")
    if estimate_text_tokens(value) <= max_tokens:
        return value, False
    if max_tokens == 0:
        return "", True

    # Binary search is deterministic and avoids a quadratic scan for long
    # dialogue chunks.
    low = 0
    high = len(value)
    best = ""
    while low <= high:
        middle = (low + high) // 2
        candidate = value[:middle].rstrip() + TRUNCATION_MARKER
        if estimate_text_tokens(candidate) <= max_tokens:
            best = candidate
            low = middle + 1
        else:
            high = middle - 1
    if best:
        return best, True

    # A very small budget may not fit the full marker.  Keep the largest
    # prefix that does fit and let the selection diagnostics carry the
    # explicit truncation flag; the Evidence ID and source boundary remain
    # unchanged.
    low = 0
    high = len(value)
    best_prefix = ""
    while low <= high:
        middle = (low + high) // 2
        candidate = value[:middle]
        if estimate_text_tokens(candidate) <= max_tokens:
            best_prefix = candidate
            low = middle + 1
        else:
            high = middle - 1
    return best_prefix, True


__all__ = [
    "TOKEN_ESTIMATOR_VERSION",
    "TRUNCATION_MARKER",
    "TokenBudget",
    "TokenUsage",
    "estimate_evidence_tokens",
    "estimate_text_tokens",
    "estimate_value_tokens",
    "truncate_text_to_budget",
]
