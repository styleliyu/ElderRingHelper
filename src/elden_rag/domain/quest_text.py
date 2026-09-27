"""Exact quest text lookup shared by offline validation and detail composition."""

from collections.abc import Mapping
from typing import Any


def mention_text(stage: Mapping[str, Any], path: str) -> str | None:
    value: Any = stage
    for part in path.split("."):
        if isinstance(value, Mapping):
            value = value.get(part)
        elif isinstance(value, (list, tuple)) and part.isdigit() and int(part) < len(value):
            value = value[int(part)]
        else:
            return None
    return value if isinstance(value, str) else None


def stage_evidence(stage: Mapping[str, Any]) -> dict[str, Mapping[str, Any]]:
    records = [stage, *stage.get("conditions", ()), *stage.get("state_changes", ()), *stage.get("rewards", ())]
    return {
        item["evidence_id"]: item
        for record in records for item in record.get("field_evidence", ())
        if item.get("level") != "unknown" and item.get("source_refs")
    }
