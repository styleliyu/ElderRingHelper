"""Reject ambiguous reviews and report field locations without echoing private source values."""
from __future__ import annotations

import json
from typing import TypeVar

from pydantic import ValidationError

from elden_rag.domain.p0 import StrictModel


_PLACEHOLDERS = {"unknown", "pending", "none", "n/a", "todo", "未知", "待定", "未核验"}


def placeholder(value: str) -> bool:
    return value.casefold() in _PLACEHOLDERS


def _unique(pairs: list[tuple[str, object]]) -> dict[str, object]:
    fields = dict(pairs)
    if len(fields) != len(pairs):
        raise ValueError("duplicate JSON key")
    return fields


T = TypeVar("T", bound=StrictModel)


def parse_review(raw: bytes, model: type[T], location: str) -> T:
    try:
        json.loads(raw, object_pairs_hook=_unique)
        return model.model_validate_json(raw, strict=True)
    except ValidationError as exc:
        problems = ", ".join(f"{'.'.join(map(str, item['loc']))} ({item['type']})"
                             for item in exc.errors(include_input=False, include_context=False)[:10])
        raise ValueError(f"{location}: {problems}") from None
    except (UnicodeError, json.JSONDecodeError):
        raise ValueError(f"{location}: invalid JSON") from None
