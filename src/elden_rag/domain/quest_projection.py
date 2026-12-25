"""Validated quest records, reviewed mentions and their release scope."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Literal

from pydantic import BaseModel, Field

from elden_rag.domain.entry_detail import QuestMention
from elden_rag.domain.p0 import QuestDialogueLink, QuestStage, QuestTransition, Questline


_PUBLIC_RESTRICTION_MARKERS = (
    "不得重新分发",
    "仅限用户个人",
    "游戏专有",
    "proprietary",
    "private",
    "local-only",
    "local only",
)


class QuestMentionRecord(QuestMention):
    stage_id: str = Field(pattern=r"^er:quest:[a-z0-9][a-z0-9._-]*:stage:[a-z0-9][a-z0-9._-]*$")
    text_sha256: str = Field(pattern=r"^[a-f0-9]{64}$")
    review_status: Literal["reviewed"]


@dataclass(frozen=True, slots=True)
class QuestDetailImport:
    """Validated quest records and a path-free input manifest."""

    enabled: bool
    questlines: tuple[Questline, ...] = ()
    quest_stages: tuple[QuestStage, ...] = ()
    quest_transitions: tuple[QuestTransition, ...] = ()
    quest_dialogue_links: tuple[QuestDialogueLink, ...] = ()
    quest_mentions: tuple[QuestMentionRecord, ...] = ()
    input_manifest: dict[str, Any] = field(default_factory=dict)
    source_artifacts: tuple[dict[str, Any], ...] = ()
    quality_report: dict[str, Any] | None = None

    def __post_init__(self) -> None:
        if not self.input_manifest:
            object.__setattr__(self, "input_manifest", {"enabled": self.enabled})

    @property
    def counts(self) -> dict[str, int]:
        return {
            "questlines": len(self.questlines),
            "quest_stages": len(self.quest_stages),
            "quest_transitions": len(self.quest_transitions),
            "quest_dialogue_links": len(self.quest_dialogue_links),
            "quest_mentions": len(self.quest_mentions),
        }

    @property
    def all_records(self) -> tuple[BaseModel, ...]:
        return (
            *self.questlines,
            *self.quest_stages,
            *self.quest_transitions,
            *self.quest_dialogue_links,
        )


def quest_record_visibility(record: BaseModel) -> str:
    """Return the release boundary for one validated quest record."""

    sources: list[Any] = []
    top_sources = getattr(record, "source_refs", ())
    sources.extend(top_sources)
    if isinstance(record, QuestStage):
        sources.extend(
            source
            for nested in (*record.conditions, *record.state_changes, *record.rewards)
            for evidence in nested.field_evidence
            for source in evidence.source_refs
        )
    for source in sources:
        text = " ".join(
            str(value or "").casefold()
            for value in (source.license, source.usage_restrictions, source.source_id)
        )
        if any(marker.casefold() in text for marker in _PUBLIC_RESTRICTION_MARKERS):
            return "local_only"
    return "public_only"
