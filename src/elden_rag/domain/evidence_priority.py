"""Identical ownership ordering for indexed chunk titles and hydrated records."""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
import unicodedata


def _compact(value: object) -> str:
    return "".join(unicodedata.normalize("NFKC", str(value or "")).casefold().split())


@dataclass(frozen=True, slots=True)
class EvidencePriority:
    name_zh: str
    name_en: str

    @classmethod
    def for_entity(cls, entity: Mapping[str, object]) -> EvidencePriority:
        return cls(_compact(entity.get("name_zh")), _compact(entity.get("name_en")))

    def chunk(self, title: object) -> int:
        """Prefer an exact ownership match, then a prefix or suffix."""
        value = _compact(title)
        if not value:
            return 4
        if value == self.name_zh:
            return 0
        if value == self.name_en:
            return 1
        if self.name_zh and (value.startswith(self.name_zh) or value.endswith(self.name_zh)):
            return 2
        if self.name_en and (value.startswith(self.name_en) or value.endswith(self.name_en)):
            return 3
        return 4

    def record(self, row: Mapping[str, object] | None) -> int:
        if not isinstance(row, Mapping) or row.get("evidence_type") != "chunk":
            return 0
        return self.chunk(row.get("title"))
