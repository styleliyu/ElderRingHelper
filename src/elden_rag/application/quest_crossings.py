"""Follow a reviewed name from an exact visible passage to another readable quest."""
from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from functools import cache
from typing import Literal

from elden_rag.application.catalog import CatalogService
from elden_rag.application.facade import FacadeErrorCode, KnowledgeFacadeError
from elden_rag.application.quest_places import QuestDetailReader
from elden_rag.application.quest_text_items import _display_paths
from elden_rag.application.topic_quest_choices import _label
from elden_rag.domain.entry_detail import EntryDetailRequest, QuestlineData
from elden_rag.domain.p0 import Questline, StrictModel
from elden_rag.storage.detail_repository import DetailReadOnlyRepository
from elden_rag.storage.quest_crossings import CrossingAnchor, QuestCrossingIndex
from elden_rag.storage.quest_rewards import quest_cache_identity


class QuestCrossing(StrictModel):
    quest_id: str
    quest_name: str
    stage_id: str
    display_order: int
    source_character_id: str
    source_character_name: str
    field_path: Literal["next_zh", "warning_zh", "hint_zh", "recap_zh"]
    start: int
    end: int
    label: str
    character_id: str
    character_name: str
    target_quest_id: str
    target_quest_name: str


class QuestCrossings(StrictModel):
    dataset_id: Literal["eldenring"] = "eldenring"
    build_id: str
    entity_id: str
    items: tuple[QuestCrossing, ...]


@dataclass(frozen=True, slots=True)
class _Article:
    center: str
    member: str
    name: str
    data: QuestlineData

    def shows(self, quest: Questline) -> bool:
        return (self.data.quest_id == quest.quest_id and self.data.scope == quest.scope
                and self.data.name_zh == quest.name_zh and self.member in quest.character_entity_ids)


def _article(catalog: CatalogService, reader: QuestDetailReader, member: str) -> _Article | None:
    # Gurranq's article also contains boss members. Require the exact, readable
    # character row that owns the quest, even when the shared entry has other types.
    center = catalog.article_for_member(member)
    if (not center or catalog.article_for_member(center) != center
            or "character" not in catalog.article_types.get(center, ())
            or member not in catalog.member_ids.get(center, ()) or not _label(catalog.article_names.get(center))):
        return None
    try:
        detail = reader(EntryDetailRequest(entity_id=member, include=("questline",)))
    except KnowledgeFacadeError as exc:
        if exc.code == FacadeErrorCode.NOT_FOUND:
            return None
        raise
    sections = [section for section in detail.sections if section.kind == "questline"]
    if (detail.build_id != catalog.build_id or detail.profile != "local-full" or detail.status != "found"
            or detail.entry.entity_id != member or detail.entry.entity_type != "character"
            or detail.entry.availability not in {"available", "partial"} or len(sections) != 1
            or sections[0].availability not in {"available", "partial"}):
        return None
    data = sections[0].data
    if not isinstance(data, QuestlineData) or not data.stages or not _label(data.name_zh):
        return None
    matches = [item for item in data.characters if item.role == "character" and item.entity_id == member]
    if len(matches) != 1 or not (name := _label(matches[0].name_zh)):
        return None
    return _Article(center, member, name, data)


def _visible(row: CrossingAnchor, source: _Article) -> bool:
    stages = [s for s in source.data.stages if s.stage_id == row.stage.stage_id]
    if len(stages) != 1 or not source.shows(row.quest):
        return False
    stage = stages[0]
    text = getattr(stage, row.field_path)
    if (stage.display_order != row.stage.display_order or not 0 <= stage.display_order < 2**53
            or not text or text != getattr(row.stage, row.field_path)
            or text[row.start:row.end] != row.label or row.field_path not in _display_paths(stage, "zh")
            or not any(e.field_path == row.field_path and e.level == "guide" and e.evidence_id == row.evidence_id
                       and {ref.source_id for ref in e.source_refs} == {"questpath_lang_zh_cn"}
                       for e in stage.field_evidence)):
        return False
    overlaps = [link for link in stage.mentions
                if link.field_path == row.field_path and link.start < row.end and row.start < link.end]
    if not row.linked:
        return not overlaps
    # An existing unresolved name or a different target takes precedence over this navigation aid.
    if len(overlaps) != 1:
        return False
    link = overlaps[0]
    return (link.mapping_status == "mapped" and link.entity_id == row.member_id
            and (link.start, link.end, link.label) == (row.start, row.end, row.label)
            and link.evidence_ids == (row.evidence_id,))


def read_quest_crossings(
    catalog: CatalogService, repository: DetailReadOnlyRepository, index: QuestCrossingIndex, *,
    dataset_id: str, entity_id: str, access: Mapping[str, bool], read_detail: QuestDetailReader,
) -> QuestCrossings:
    if (dataset_id != "eldenring" or not callable(read_detail)
            or access.get("entry_links") is not True or access.get("quest_places") is not True
            or catalog.repository is not repository or catalog.build_id != repository.build_id
            or getattr(catalog, "_closed", False) or getattr(repository, "_closed", False)):
        raise RuntimeError("Quest reading unavailable")
    identity = quest_cache_identity(repository)

    @cache
    def article(member: str) -> _Article | None:
        return _article(catalog, read_detail, member)

    items = []
    for row in index.lookup(repository, entity_id):
        target = article(row.member_id)
        if (not target or not target.shows(row.target)
                or any(catalog.article_for_member(owner) != target.center
                       or owner not in catalog.member_ids.get(target.center, ()) for owner in row.alias_owners)):
            continue
        # A shared quest has several entry points. Preserve the open member on
        # the way out and use the first readable member for a reverse link.
        sources = row.sources if entity_id == target.member else (entity_id,)
        for member in sources:
            source = article(member)
            if not source or source.center == target.center or not _visible(row, source):
                continue
            text = getattr(row.stage, row.field_path)
            start = len(text[:row.start].encode("utf-16-le")) // 2
            items.append(QuestCrossing(
                quest_id=row.quest.quest_id, quest_name=source.data.name_zh,
                stage_id=row.stage.stage_id, display_order=row.stage.display_order,
                source_character_id=member, source_character_name=source.name,
                field_path=row.field_path, label=row.label, start=start,
                end=start + len(row.label.encode("utf-16-le")) // 2,
                character_id=target.member, character_name=target.name,
                target_quest_id=row.target.quest_id, target_quest_name=target.data.name_zh,
            ))
            break
    if (identity != quest_cache_identity(repository) or catalog.repository is not repository
            or catalog.build_id != repository.build_id or getattr(catalog, "_closed", False)
            or getattr(repository, "_closed", False)):
        raise RuntimeError("Quest reading changed")
    items.sort(key=lambda item: (item.quest_id, item.display_order, item.stage_id, item.field_path, item.start))
    return QuestCrossings(build_id=repository.build_id, entity_id=entity_id, items=tuple(items))
