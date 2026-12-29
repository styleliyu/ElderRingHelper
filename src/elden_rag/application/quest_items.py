"""Searchable step items with links back to the visible quest and item articles."""
from __future__ import annotations

from collections import Counter
from collections.abc import Mapping
from dataclasses import replace
import re
from typing import Literal

from elden_rag.application.catalog import CatalogService
from elden_rag.application.facade import FacadeErrorCode, KnowledgeFacadeError
from elden_rag.application.quest_places import QuestDetailReader
from elden_rag.application.quest_rewards import RewardStep, _step
from elden_rag.application.topic_quest_choices import _character, _label, _text
from elden_rag.application.wiki_topics import TopicUnavailable
from elden_rag.domain.entry_detail import EntryDetailRequest, QuestStageData, QuestlineData
from elden_rag.domain.p0 import QuestStage, QuestTransition, StrictModel
from elden_rag.storage.detail_repository import DetailReadOnlyRepository
from elden_rag.storage.quest_reward_items import quest_item_bindings
from elden_rag.storage.quest_rewards import RewardBinding, quest_cache_identity, vanilla_rewards_available


class QuestItemWarning(StrictModel):
    stage_id: str
    warning_zh: str | None
    warning_en: str | None


class QuestItem(RewardStep):
    entity_id: str
    name: str
    name_en: str | None
    entity_type: str
    scope: Literal["base_game", "dlc"]
    warnings: tuple[QuestItemWarning, ...]


class QuestItems(StrictModel):
    dataset_id: Literal["eldenring"] = "eldenring"
    build_id: str
    availability: Literal["available", "empty"]
    total: int
    items: tuple[QuestItem, ...]


def _article(reader: QuestDetailReader, build: str, actor: str) -> QuestlineData | None:
    try:
        detail = reader(EntryDetailRequest(entity_id=actor, include=("questline",)))
    except KnowledgeFacadeError as exc:
        if exc.code == FacadeErrorCode.NOT_FOUND:
            return None
        raise
    if (detail.profile != "local-full" or detail.build_id != build or detail.entry.entity_id != actor
            or detail.entry.entity_type != "character"):
        return None
    sections = [s for s in detail.sections if s.kind == "questline"]
    if len(sections) != 1 or sections[0].availability not in {"available", "partial"}:
        return None
    data = sections[0].data
    if not isinstance(data, QuestlineData) or not any(
        link.entity_id == actor and link.role == "character" for link in data.characters
    ):
        return None
    return data


def _warning(stage: QuestStage, visible: QuestStageData) -> QuestItemWarning | None:
    def approved(path: str, guide: str) -> str | None:
        value = getattr(stage, path)
        if value != getattr(visible, path) or not any(
            field.field_path == path and field.level == "guide"
            and {ref.source_id for ref in field.source_refs} == {guide} for field in stage.field_evidence
        ):
            return None
        return _text(value)

    zh, en = approved("warning_zh", "questpath_lang_zh_cn"), approved("warning_en", "questpath_lang_en")
    if zh or en:
        return QuestItemWarning(stage_id=stage.stage_id, warning_zh=zh, warning_en=en)
    return None


def _project(
    catalog: CatalogService, row: RewardBinding, data: QuestlineData,
) -> QuestItem | None:
    if (data.quest_id != row.quest.quest_id or data.scope != row.quest.scope
            or not re.fullmatch(r"er:quest:[a-z0-9][a-z0-9._-]*", data.quest_id)):
        return None
    center = catalog.article_for_member(row.reward.entity_id or "")
    if (not center or len(center) > 192 or not re.fullmatch(r"er:(weapon|goods|protector|accessory|gem):[0-9]+", center)
            or catalog.article_for_member(center) != center):
        return None
    name_en = _label(catalog.article_names_en.get(center))
    name = _label(catalog.article_names.get(center)) or name_en
    if not name or (row.reward.amount is not None and row.reward.amount >= 2**53):
        return None
    counts = Counter(s.stage_id for s in data.stages)
    stages = {
        s.stage_id: s for s in data.stages if counts[s.stage_id] == 1 and len(s.stage_id) <= 192
        and re.fullmatch(re.escape(data.quest_id) + r":stage:[a-z0-9][a-z0-9._-]*", s.stage_id)
    }
    stage = stages.get(row.stage.stage_id)
    if not stage or stage.display_order != row.stage.display_order:
        return None
    linked = [r for r in stage.rewards if r.reward_ref_id == row.reward.reward_ref_id]
    if (len(linked) != 1 or linked[0].mapping_status != "mapped" or linked[0].amount != row.reward.amount
            or not linked[0].entity or linked[0].entity.role != "reward" or linked[0].entity.entity_id != row.reward.entity_id):
        return None

    def visible(edge: QuestTransition) -> bool:
        source = stages.get(edge.from_stage_id)
        return bool(source and edge.to_stage_id in stages and any(
            t.transition_id == edge.transition_id and t.from_stage_id == edge.from_stage_id
            and t.to_stage_id == edge.to_stage_id and t.transition_type == edge.transition_type
            and t.condition_ids == edge.condition_ids for t in source.transitions
        ))

    branches = tuple(edge for edge in row.branches if visible(edge))
    incoming = Counter(t.to_stage_id for s in data.stages for t in s.transitions)
    checks = []
    warnings = []
    for check in row.checks:
        prior = stages.get(check.stage.stage_id)
        if not prior or prior.display_order != check.stage.display_order or prior.display_order >= 2**53:
            continue
        # A missing middle step or another visible way into it breaks the predecessor chain.
        if not check.path or any(not visible(edge) or incoming[edge.to_stage_id] != 1 for edge in check.path):
            continue
        if any(len(stages[edge.from_stage_id].transitions) != 1 for edge in check.path[1:]):
            continue
        choices = tuple(edge for edge in check.alternatives if visible(edge))
        if choices or ((prior.warning_zh or prior.warning_en) and (check.stage.warning_zh or check.stage.warning_en)):
            checks.append(replace(check, alternatives=choices))
        if warning := _warning(check.stage, prior):
            warnings.append(warning)
    if warning := _warning(row.stage, stage):
        warnings.append(warning)
    step = _step(catalog, center, replace(row, branches=branches, checks=tuple(checks)))
    if not step:
        return None
    step = step.model_copy(update={
        "amount": step.amount if step.relation == "reward" else None,
        "has_warning": step.has_warning and bool(stage.warning_zh or stage.warning_en),
    })
    return QuestItem(
        **step.model_dump(),
        entity_id=center, name=name, name_en=name_en, entity_type=row.member_type,
        scope=data.scope, warnings=tuple(warnings),
    )


def read_quest_items(
    catalog: CatalogService, repository: DetailReadOnlyRepository, *, dataset_id: str, access: Mapping[str, bool],
    read_detail: QuestDetailReader | None,
) -> QuestItems:
    if (dataset_id != "eldenring" or access.get("wiki_topics") is not True
            or access.get("quest_rewards") is not True or not callable(read_detail)
            or catalog.repository is not repository or catalog.build_id != repository.build_id
            or getattr(catalog, "_closed", False) or not vanilla_rewards_available(repository)):
        raise TopicUnavailable
    identity = quest_cache_identity(repository)
    actors: dict[str, QuestlineData | None] = {}
    items = []
    for row in quest_item_bindings(repository):
        actor = row.character_id
        if actor not in actors:
            if not _character(catalog, actor):
                continue
            actors[actor] = _article(read_detail, repository.build_id, actor)
        if (data := actors[actor]) and (item := _project(catalog, row, data)):
            items.append(item)
    if (catalog.repository is not repository or catalog.build_id != repository.build_id
            or not vanilla_rewards_available(repository) or identity != quest_cache_identity(repository)):
        raise TopicUnavailable
    items.sort(key=lambda item: (item.relation != "reward", item.quest_id, item.display_order, item.stage_id, item.reward_id))
    return QuestItems(
        build_id=repository.build_id, availability="available" if items else "empty", total=len(items), items=tuple(items),
    )
