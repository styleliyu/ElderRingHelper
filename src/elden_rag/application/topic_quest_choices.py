"""Project visible choices by quest and origin, without inferring missing transitions."""
from __future__ import annotations

from collections import defaultdict
import re
from typing import Annotated, Literal

from pydantic import Field

from elden_rag.application.catalog import CatalogService
from elden_rag.application.quest_labels import _UNSAFE, _basis, _label as _short_label
from elden_rag.domain.p0 import QuestStage, StrictModel
from elden_rag.storage.detail_repository import DetailReadOnlyRepository
from elden_rag.storage.topic_quest_choices import ChoiceBinding, choice_bindings, quest_choices_available


__all__ = ["QuestChoiceGroup", "quest_choices_available", "read_quest_choices"]

_ACTOR_ID = r"^er:npc:[A-Za-z0-9][A-Za-z0-9._:-]*$"
_ActorId = Annotated[str, Field(pattern=_ACTOR_ID, max_length=192)]
_Label = Annotated[str, Field(min_length=1, max_length=384)]
_Text = Annotated[str, Field(min_length=1, max_length=1024)]
_Evidence = Literal["guide", "reviewed_derivation", "game_script"]


class QuestCharacter(StrictModel):
    entity_id: _ActorId
    member_id: _ActorId
    name: _Label
    name_en: _Label | None


class QuestChoiceStage(StrictModel):
    stage_id: str = Field(pattern=r"^er:quest:[a-z0-9][a-z0-9._-]*:stage:[a-z0-9][a-z0-9._-]*$", max_length=192)
    display_order: int = Field(ge=0, le=2**53 - 1)
    title_zh: _Label | None
    title_en: _Label | None
    recap_zh: _Text | None
    recap_en: _Text | None
    next_zh: _Text | None
    next_en: _Text | None
    warning_zh: _Text | None
    warning_en: _Text | None
    script_verification_status: Literal["unverified", "partial", "verified", "conflicted"]
    evidence_level: _Evidence


class QuestChoice(StrictModel):
    transition_id: str = Field(pattern=r"^er:quest-transition:[a-z0-9][a-z0-9._:-]*$", max_length=192)
    kind: Literal["exclusive", "failure"]
    label_zh: _Label | None
    label_en: _Label | None
    evidence_level: _Evidence
    target: QuestChoiceStage


class QuestChoiceGroup(StrictModel):
    quest_id: str = Field(pattern=r"^er:quest:[a-z0-9][a-z0-9._-]*$", max_length=192)
    quest_name: _Label
    quest_name_en: _Label | None
    scope: Literal["base_game", "dlc"]
    characters: tuple[QuestCharacter, ...] = Field(min_length=1)
    source: QuestChoiceStage
    choices: tuple[QuestChoice, ...] = Field(min_length=1)


def _label(value: str | None) -> str | None:
    # The web contract measures lengths in UTF-16 code units.
    label = _short_label(value)
    return label if label and len(label.encode("utf-16-le")) <= 2 * 384 else None


def _text(value: str | None) -> str | None:
    if (not value or len(value) > 1024 or not value.isprintable() or _UNSAFE.search(value)
            or len(value.encode("utf-16-le")) > 2 * 1024):
        return None
    return value.strip() or None


def _stage(stage: QuestStage) -> QuestChoiceStage | None:
    labels = dict(
        title_zh=_label(stage.title_zh), title_en=_label(stage.title_en),
        recap_zh=_text(stage.recap_zh), recap_en=_text(stage.recap_en),
        next_zh=_text(stage.next_zh), next_en=_text(stage.next_en),
        warning_zh=_text(stage.warning_zh), warning_en=_text(stage.warning_en),
    )
    if not (labels["title_zh"] or labels["title_en"]) or not _label(stage.stage_id) or stage.display_order >= 2**53:
        return None
    level = _basis(stage.field_evidence, *(field for field, value in labels.items() if value))
    if level == "unknown":
        return None
    return QuestChoiceStage(
        stage_id=stage.stage_id, display_order=stage.display_order, **labels,
        script_verification_status=stage.script_verification_status, evidence_level=level,
    )


def _character(catalog: CatalogService, member: str) -> QuestCharacter | None:
    # Quest sections are attached to the exact member. Its main article can have no quest at all.
    actor = catalog.article_for_member(member)
    if (not actor or catalog.article_for_member(actor) != actor
            or member not in catalog.member_ids.get(actor, ())
            or any(len(key) > 192 or not re.fullmatch(_ACTOR_ID, key)
                   or not _label(key) for key in (member, actor))):
        return None
    types = catalog.article_types.get(actor)
    if types != ["character"]:
        # Gurranq shares his article with two combat records. Only the speaking
        # character itself can own a quest, even when a boss has the same name.
        if types != ["boss", "character"] or actor != member or catalog.repository.public_only:
            return None
        record = catalog.repository.get_entities_many([member]).get(member)
        if (not record or record.get("entity_id") != member or record.get("entity_type") != "character"
                or record.get("build_id") != catalog.build_id):
            return None
    english = _label(catalog.article_names_en.get(actor))
    name = _label(catalog.article_names.get(actor)) or english
    return QuestCharacter(entity_id=actor, member_id=member, name=name, name_en=english) if name else None


def _group(catalog: CatalogService, bindings: list[ChoiceBinding]) -> QuestChoiceGroup | None:
    first = bindings[0]
    quest, source = first.quest, _stage(first.source)
    english = _label(quest.name_en)
    name = _label(quest.name_zh) or english
    characters = tuple(item for actor in first.character_ids if (item := _character(catalog, actor)))
    if not name or not source or not characters or not _label(quest.quest_id):
        return None
    choices = []
    for row in bindings:
        target, edge = _stage(row.target), row.transition
        level = _basis(edge.field_evidence, *(field.field_path for field in edge.field_evidence))
        if not target or level == "unknown" or not _label(edge.transition_id):
            continue
        choices.append(QuestChoice(
            transition_id=edge.transition_id, kind=edge.transition_type, label_zh=_label(edge.label_zh),
            label_en=_label(edge.label_en), evidence_level=level, target=target,
        ))
    if not choices:
        return None
    choices.sort(key=lambda entry: (entry.target.display_order, entry.target.stage_id, entry.transition_id))
    return QuestChoiceGroup(
        quest_id=quest.quest_id, quest_name=name, quest_name_en=english, scope=quest.scope,
        characters=characters, source=source, choices=tuple(choices),
    )


def read_quest_choices(
    catalog: CatalogService, repository: DetailReadOnlyRepository,
) -> tuple[QuestChoiceGroup, ...]:
    if catalog.repository is not repository or catalog.build_id != repository.build_id:
        return ()
    grouped = defaultdict(list)
    for row in choice_bindings(repository):
        grouped[row.quest.quest_id, row.source.stage_id].append(row)
    groups = (group for bindings in grouped.values() if (group := _group(catalog, bindings)))
    return tuple(sorted(groups, key=lambda g: (g.scope, g.quest_id, g.source.display_order, g.source.stage_id)))
