"""Offline reviewed quest spans; no runtime name search or inferred links."""

from __future__ import annotations

from collections.abc import Mapping
import unicodedata
from typing import Any, Literal

from pydantic import Field

from elden_rag.domain.entry_detail import QuestMention


class QuestMentionRecord(QuestMention):
    stage_id: str = Field(pattern=r"^er:quest:[a-z0-9][a-z0-9._-]*:stage:[a-z0-9][a-z0-9._-]*$")
    text_sha256: str = Field(pattern=r"^[a-f0-9]{64}$")
    review_status: Literal["reviewed"]


def name_key(value: str) -> str:
    return unicodedata.normalize("NFKC", value).casefold().strip()


def entity_names(entity: Mapping[str, Any]) -> tuple[str, ...]:
    return tuple(value for value in (
        entity.get("name_zh"), entity.get("name_en"), *entity.get("aliases", ()),
    ) if isinstance(value, str) and value.strip())
