"""Same-build entry-to-quest navigation. No names or mentions are used to discover rewards."""
from __future__ import annotations

import sqlite3
from typing import Literal

from pydantic import Field

from elden_rag.application.catalog import CatalogService
from elden_rag.application.facade import KnowledgeFacadeError
from elden_rag.application.quest_directions import QuestDirections, reviewed_directions
from elden_rag.application.quest_labels import _basis, _label
from elden_rag.application.quest_places import (
    QuestDetailReader, QuestPlaceIndex, QuestStepLink, reachable_actors, reachable_step,
)
from elden_rag.domain.p0 import QuestEvidenceLevel, QuestTransition, StrictModel
from elden_rag.storage import RepositoryVersionError
from elden_rag.storage.detail_repository import DetailReadOnlyRepository
from elden_rag.storage.quest_item_mentions import QuestItemMentionIndex
from elden_rag.storage.quest_item_mentions_review import Interaction
from elden_rag.storage.quest_places import BODY_FIELDS
from elden_rag.storage.quest_rewards import QuestRewardIndex, RewardBinding, vanilla_rewards_available

_ITEM_TYPES = frozenset({
    "weapon", "shield", "armor", "talisman", "sorcery", "incantation", "ash_of_war",
    "spirit_ash", "material", "consumable", "item",
})


class UnknownRewardEntry(LookupError):
    pass


class RewardChoice(StrictModel):
    kind: Literal["optional", "exclusive", "failure"]
    label_zh: str | None
    label_en: str | None
    evidence_level: QuestEvidenceLevel


class RewardBranch(RewardChoice):
    stage_id: str


class RewardCheck(StrictModel):
    stage_id: str
    display_order: int
    has_warning: bool
    alternatives: tuple[RewardChoice, ...]


class RewardStep(StrictModel):
    reward_id: str
    relation: Literal["guide_item", "reward"]
    amount: int | None
    character_id: str
    character_name: str
    character_name_en: str | None
    quest_id: str
    quest_name: str
    quest_name_en: str | None
    stage_id: str
    display_order: int
    title_zh: str | None
    title_en: str | None
    script_verification_status: Literal["unverified", "partial", "verified", "conflicted"]
    evidence_level: QuestEvidenceLevel
    has_warning: bool
    branches: tuple[RewardBranch, ...]
    checks: tuple[RewardCheck, ...]


class RewardDetail(RewardStep):
    directions: QuestDirections | None = Field(default=None, exclude_if=lambda value: value is None)


class QuestItemMention(QuestStepLink):
    item_id: str
    relation: Literal["text_mention"] = "text_mention"
    evidence_level: Literal["guide"] = "guide"
    interaction: Interaction | None = Field(default=None, exclude_if=lambda value: value is None)
    mention_fields: tuple[Literal["next", "warning", "hint", "recap"], ...]


class QuestRewards(StrictModel):
    dataset_id: str
    build_id: str
    entity_id: str
    availability: Literal["available", "empty", "no_data", "not_applicable"]
    total: int = 0
    items: tuple[RewardDetail, ...] = ()
    mentions: tuple[QuestItemMention, ...] = ()


class ItemMentionReader:
    def __init__(self) -> None:
        self.index = QuestItemMentionIndex()
        self.forward = QuestPlaceIndex()

    def read(
        self, catalog: CatalogService, repository: DetailReadOnlyRepository, read_detail: QuestDetailReader,
        center: str, members: tuple[str, ...], awards: list[RewardDetail],
    ) -> tuple[QuestItemMention, ...]:
        proven = {(item.reward_id, item.quest_id, item.stage_id) for item in awards}
        article_members = set(catalog.member_ids.get(center, ()))
        visible = tuple(dict.fromkeys(
            member for member in members if member in article_members
            and catalog.article_for_member(member) == center
        ))
        bindings = [
            row for row in self.index.lookup(repository, visible)
            if catalog.article_types.get(center) == [row.member_type]
            and (row.member_id, row.quest.quest_id, row.stage.stage_id) not in proven
        ]
        actors = reachable_actors(catalog, repository, read_detail, self.forward, bindings)
        result = []
        for row in bindings:
            if not (verified := reachable_step(row, actors)):
                continue
            step, fields = verified
            result.append(QuestItemMention(
                **step.model_dump(), item_id=row.member_id,
                interaction=row.interaction_for(fields),
                mention_fields=tuple(field for field in BODY_FIELDS if field in fields),
            ))
        return tuple(sorted(result, key=lambda item: (item.quest_id, item.display_order, item.stage_id, item.item_id)))


def _choice(edge: QuestTransition) -> RewardChoice:
    return RewardChoice(
        kind=edge.transition_type,
        label_zh=_label(edge.label_zh), label_en=_label(edge.label_en),
        evidence_level=_basis(edge.field_evidence, "from_stage_id", "to_stage_id", "transition_type",
                              "label_zh", "label_en", "condition_ids"),
    )


def _step(catalog: CatalogService, center: str, row: RewardBinding) -> RewardStep | None:
    member, actor = row.reward.entity_id, row.character_id
    # Character details resolve quests by the exact owner ID, not interchangeable forms.
    if (not member or member not in catalog.member_ids.get(center, ()) or catalog.article_for_member(member) != center
            or catalog.article_types.get(center) != [row.member_type]
            or catalog.article_for_member(actor) != actor or catalog.article_types.get(actor) != ["character"]):
        return None
    if row.review_owner:
        owner, owner_type = row.review_owner
        article = catalog.article_for_member(owner)
        if not article or owner_type not in _ITEM_TYPES or catalog.article_types.get(article) != [owner_type]:
            return None
    character_en = _label(catalog.article_names_en.get(actor))
    character = _label(catalog.article_names.get(actor)) or character_en
    quest_en = _label(row.quest.name_en)
    quest = _label(row.quest.name_zh) or quest_en
    stage = row.stage
    zh, en = _label(stage.title_zh), _label(stage.title_en)
    if not character or not quest or not (zh or en) or stage.display_order >= 2**53:
        return None
    # Tracker lists may include purchases or drops. The stage identifies where to
    # read, but does not establish that the character handed over this item.
    tracked = any(
        ref.source_id == "er_quest_tracker" for field in row.reward.field_evidence
        if field.field_path in {"entity_id", "mapping_status"} for ref in field.source_refs
    )
    return RewardStep(
        reward_id=member, relation="guide_item" if tracked else "reward",
        amount=None if tracked else row.reward.amount, character_id=actor,
        character_name=character, character_name_en=character_en,
        quest_id=row.quest.quest_id, quest_name=quest, quest_name_en=quest_en,
        stage_id=stage.stage_id, display_order=stage.display_order, title_zh=zh, title_en=en,
        script_verification_status=stage.script_verification_status,
        evidence_level=_basis(row.reward.field_evidence, "entity_id", "mapping_status", "amount"),
        has_warning=bool(stage.warning_zh or stage.warning_en),
        branches=tuple(RewardBranch(stage_id=edge.from_stage_id, **_choice(edge).model_dump())
                       for edge in row.branches),
        checks=tuple(RewardCheck(
            stage_id=check.stage.stage_id, display_order=check.stage.display_order,
            has_warning=bool(check.stage.warning_zh or check.stage.warning_en),
            alternatives=tuple(_choice(edge) for edge in check.alternatives),
        ) for check in row.checks if check.stage.display_order < 2**53),
    )


def _detail(
    catalog: CatalogService, center: str, row: RewardBinding, read_detail: QuestDetailReader | None,
) -> RewardDetail | None:
    step = _step(catalog, center, row)
    if not step:
        return None
    directions = None
    if callable(read_detail):
        try:
            directions = reviewed_directions(row, read_detail, catalog.build_id)
        except (sqlite3.Error, RepositoryVersionError, KnowledgeFacadeError, KeyError, ValueError):
            # Failure to confirm the route must not remove the independently verified link.
            pass
    return RewardDetail(**step.model_dump(), directions=directions)


def read_quest_rewards(
    catalog: CatalogService, repository: DetailReadOnlyRepository, index: QuestRewardIndex, *,
    dataset_id: str, entity_id: str, permitted: bool,
    read_detail: QuestDetailReader | None = None, mention_reader: ItemMentionReader | None = None,
) -> QuestRewards:
    result = QuestRewards(
        dataset_id=dataset_id, build_id=repository.build_id, entity_id=entity_id, availability="no_data",
    )
    if (not permitted or dataset_id != "eldenring" or catalog.repository is not repository
            or catalog.build_id != repository.build_id or not vanilla_rewards_available(repository)):
        return result
    center = catalog.article_for_member(entity_id)
    if not center:
        raise UnknownRewardEntry("unknown entry")
    kinds = catalog.article_types.get(center, ())
    if len(kinds) != 1 or kinds[0] not in _ITEM_TYPES:
        return result.model_copy(update={"availability": "not_applicable"})
    members = tuple(catalog.member_ids[center]) if center == entity_id else (entity_id,)
    items = sorted(
        (item for binding in index.lookup(repository, members) if (item := _detail(catalog, center, binding, read_detail))),
        key=lambda item: (item.quest_id, item.display_order, item.stage_id, item.reward_id),
    )
    mentions = ()
    if mention_reader and callable(read_detail):
        try:
            mentions = mention_reader.read(catalog, repository, read_detail, center, members, items)
        except (sqlite3.Error, RepositoryVersionError, KnowledgeFacadeError, KeyError, ValueError):
            # An unavailable text anchor must not hide independently verified rewards.
            pass
    return result.model_copy(update={
        "availability": "available" if items else "empty", "items": tuple(items), "total": len(items),
        "mentions": mentions,
    })
