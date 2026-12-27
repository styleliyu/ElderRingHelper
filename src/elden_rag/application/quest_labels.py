"""Safe player-facing quest labels and evidence grades shared by reading links."""
from __future__ import annotations

import re

from elden_rag.domain.p0 import QuestEvidenceLevel, QuestFieldEvidence

_UNSAFE = re.compile(
    r"(?i)(?:[a-z]:[\\/]|\\|://|file:|(?:^|\s)/\S|(?:api[_-]?key|token|password|secret)\s*[:=]"
    r"|[<>]|[0-9a-f]{32,})"
)


def _label(value: str | None) -> str | None:
    if not value or len(value) > 384 or not value.isprintable() or _UNSAFE.search(value):
        return None
    return value.strip() or None


def _basis(fields: tuple[QuestFieldEvidence, ...], *paths: str) -> QuestEvidenceLevel:
    levels = {item.level for item in fields if item.field_path in paths}
    if not levels or "unknown" in levels:
        return "unknown"
    if "reviewed_derivation" in levels:
        return "reviewed_derivation"
    return "guide" if "guide" in levels else "game_script"
