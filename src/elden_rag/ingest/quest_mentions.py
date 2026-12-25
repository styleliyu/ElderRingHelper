"""Offline reviewed quest spans; no runtime name search or inferred links."""

from __future__ import annotations

from collections.abc import Mapping
import unicodedata
from typing import Any

from elden_rag.domain.quest_projection import QuestMentionRecord as QuestMentionRecord


def name_key(value: str) -> str:
    return unicodedata.normalize("NFKC", value).casefold().strip()


def entity_names(entity: Mapping[str, Any]) -> tuple[str, ...]:
    return tuple(value for value in (
        entity.get("name_zh"), entity.get("name_en"), *entity.get("aliases", ()),
    ) if isinstance(value, str) and value.strip())
