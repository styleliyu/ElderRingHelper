"""Item mentions that can still be followed in the visible quest article."""
from __future__ import annotations

from collections.abc import Mapping
from dataclasses import replace
from typing import Literal

from elden_rag.application.catalog import CatalogService
from elden_rag.application.quest_places import (
    QuestDetailReader, QuestPlaceIndex, reachable_actors, reachable_step,
)
from elden_rag.application.quest_rewards import QuestItemMention
from elden_rag.application.topic_quest_choices import _label
from elden_rag.application.wiki_topics import TopicUnavailable
from elden_rag.domain.entry_detail import EntryDetail, EntryDetailRequest, QuestlineData, QuestStageData
from elden_rag.domain.p0 import StrictModel
from elden_rag.storage.detail_repository import DetailReadOnlyRepository
from elden_rag.storage.quest_item_mentions import ItemMentionBinding, QuestItemMentionIndex
from elden_rag.storage.quest_places import BODY_FIELDS, quest_places_readable
from elden_rag.storage.quest_rewards import quest_cache_identity


class QuestTextItem(StrictModel):
    item_id: str
    entity_type: str
    name: str
    name_en: str | None
    zh: QuestItemMention | None
    en: QuestItemMention | None


class QuestTextItems(StrictModel):
    dataset_id: Literal["eldenring"] = "eldenring"
    build_id: str
    availability: Literal["available", "empty"]
    total: int
    items: tuple[QuestTextItem, ...]


def _article_name(catalog: CatalogService, row: ItemMentionBinding) -> tuple[str, str | None] | None:
    center = catalog.article_for_member(row.member_id)
    if (not center or catalog.article_for_member(center) != center
            or row.member_id not in catalog.member_ids.get(center, ())
            or catalog.article_types.get(center) != [row.member_type]):
        return None
    english = _label(catalog.article_names_en.get(center))
    name = _label(catalog.article_names.get(center)) or english
    return (name, english) if name else None


def _display_paths(stage: QuestStageData, locale: str) -> set[str]:
    # The article chooses a language per block, then suppresses repeated text except for warnings.
    paths, shown = set(), set()
    for field in BODY_FIELDS:
        path = f"{field}_{locale}"
        if not (getattr(stage, path) or "").strip():
            path = field + ("_en" if locale == "zh" else "_zh")
        value = (getattr(stage, path) or "").strip()
        if value and (field == "warning" or value not in shown):
            paths.add(path)
            shown.add(value)
    return paths


def _mention(
    row: ItemMentionBinding, actor: str, stage: QuestStageData, locale: str, actors: dict,
) -> QuestItemMention | None:
    paths = _display_paths(stage, locale)
    links = tuple(link for link in row.mentions if link.field_path in paths
                  and sum(other.field_path == link.field_path and other.start < link.end and link.start < other.end
                          for other in stage.mentions) == 1)
    if not links:
        return None
    # Keep each actor and locale separate. A link proven in one article cannot validate another.
    match = reachable_step(replace(row, character_ids=(actor,), mentions=links), actors)
    if not match:
        return None
    step, fields = match
    return QuestItemMention(
        **step.model_dump(), item_id=row.member_id,
        interaction=row.interaction_for(fields),
        mention_fields=tuple(field for field in BODY_FIELDS if field in fields),
    )


def read_quest_text_items(
    catalog: CatalogService, repository: DetailReadOnlyRepository, index: QuestItemMentionIndex, *,
    dataset_id: str, access: Mapping[str, bool], read_detail: QuestDetailReader | None,
) -> QuestTextItems:
    if (dataset_id != "eldenring" or not callable(read_detail)
            or not all(access.get(key) is True for key in ("wiki_topics", "quest_rewards", "quest_places"))
            or catalog.repository is not repository or catalog.build_id != repository.build_id
            or getattr(catalog, "_closed", False) or not quest_places_readable(repository)):
        raise TopicUnavailable
    identity = quest_cache_identity(repository)
    rows = [(row, names) for row in index.text_only(repository) if (names := _article_name(catalog, row))]
    projected: dict[tuple[str, str], QuestStageData] = {}

    def capture(request: EntryDetailRequest) -> EntryDetail:
        detail = read_detail(request)
        sections = [s for s in detail.sections if s.kind == "questline"]
        if (detail.status == "found" and detail.entry.availability in {"available", "partial"}
                and len(sections) == 1 and isinstance(sections[0].data, QuestlineData)):
            for stage in sections[0].data.stages:
                projected[request.entity_id, stage.stage_id] = stage
        return detail

    actors = reachable_actors(catalog, repository, capture, QuestPlaceIndex(), (row for row, _ in rows))
    items = []
    for row, (name, english) in rows:
        for actor in dict.fromkeys(row.character_ids):
            stage = projected.get((actor, row.stage.stage_id))
            if (actor not in actors or not stage or stage.display_order != row.stage.display_order
                    or any(r.entity and r.entity.entity_id == row.member_id for r in stage.rewards)):
                continue
            zh = _mention(row, actor, stage, "zh", actors)
            en = _mention(row, actor, stage, "en", actors)
            if zh or en:
                items.append(QuestTextItem(
                    item_id=row.member_id, entity_type=row.member_type, name=name, name_en=english, zh=zh, en=en,
                ))
    if (catalog.repository is not repository or catalog.build_id != repository.build_id
            or getattr(catalog, "_closed", False) or not quest_places_readable(repository)
            or identity != quest_cache_identity(repository)):
        raise TopicUnavailable
    return QuestTextItems(
        build_id=repository.build_id, availability="available" if items else "empty", total=len(items), items=tuple(items),
    )
