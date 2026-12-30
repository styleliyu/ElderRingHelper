"""Reject ambiguous reviews and report field locations without echoing private source values."""
from __future__ import annotations

from collections.abc import Mapping
import json
from typing import Any, TypeVar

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


def load_review_json(raw: bytes | str) -> Any:
    """Reject repeated keys at every level before interpreting review decisions."""
    return json.loads(raw, object_pairs_hook=_unique)


def active_review(record: Mapping[str, Any]) -> bool:
    """Respect explicit withdrawals even on older inputs without a status field."""
    return (record.get("reviewed", True) is True and record.get("withdrawn", False) is False
            and record.get("revoked", False) is False and record.get("review_status", "approved") == "approved")


T = TypeVar("T", bound=StrictModel)


def parse_review(raw: bytes, model: type[T], location: str) -> T:
    try:
        load_review_json(raw)
        return model.model_validate_json(raw, strict=True)
    except ValidationError as exc:
        problems = ", ".join(f"{'.'.join(map(str, item['loc']))} ({item['type']})"
                             for item in exc.errors(include_input=False, include_context=False)[:10])
        raise ValueError(f"{location}: {problems}") from None
    except (UnicodeError, json.JSONDecodeError):
        raise ValueError(f"{location}: invalid JSON") from None
