"""Player-facing quest directory restricted to steps reachable in a character article."""
from __future__ import annotations

from collections import Counter
from collections.abc import Mapping
from threading import Lock
from typing import Literal

from elden_rag.application.catalog import CatalogService
from elden_rag.application.quest_items import _article
from elden_rag.application.quest_places import QuestDetailReader
from elden_rag.application.topic_quest_choices import _character, _label, _text
from elden_rag.application.wiki_topics import TopicUnavailable
from elden_rag.domain.entry_detail import QuestlineData, QuestStageData
from elden_rag.domain.p0 import QuestStage, Questline, StrictModel
from elden_rag.storage.detail_repository import DetailReadOnlyRepository
from elden_rag.storage.quest_directory import DirectoryBinding, directory_bindings
from elden_rag.storage.quest_places import quest_places_readable
from elden_rag.storage.quest_rewards import quest_cache_identity


class DirectoryCharacter(StrictModel):
    member_id: str
    entity_id: str
    name: str


class DirectoryStage(StrictModel):
    stage_id: str
    display_order: int
    title: str
    warning: str | None
    choice: bool
    failure: bool


class DirectoryQuest(StrictModel):
    quest_id: str
    name: str
    scope: Literal["base_game", "dlc"]
    characters: tuple[DirectoryCharacter, ...]
    stages: tuple[DirectoryStage, ...]


class QuestDirectory(StrictModel):
    dataset_id: Literal["eldenring"] = "eldenring"
    build_id: str
    items: tuple[DirectoryQuest, ...]


def _display(
    record: Questline | QuestStage, article: QuestlineData | QuestStageData, field: str,
) -> str | None:
    clean = _text if field == "warning" else _label
    for locale, guide in (("zh", "questpath_lang_zh_cn"), ("en", "questpath_lang_en")):
        path = f"{field}_{locale}"
        value = clean(getattr(record, path))
        if (not value or value != clean(getattr(article, path))
                or not any(e.field_path == path and e.level == "guide"
                           and {ref.source_id for ref in e.source_refs} == {guide}
                           for e in record.field_evidence)):
            continue
        return value
    return None


def _stages(binding: DirectoryBinding, article: QuestlineData) -> tuple[DirectoryStage, ...]:
    counts = Counter(s.stage_id for s in article.stages)
    orders = Counter(s.display_order for s in article.stages)
    visible: dict[str, DirectoryStage] = {}
    for step in article.stages:
        source = binding.stages.get(step.stage_id)
        if (not source or source.display_order != step.display_order or not 0 < step.display_order < 2**53
                or counts[step.stage_id] != 1 or orders[step.display_order] != 1):
            continue
        if title := _display(source, step, "title"):
            visible[step.stage_id] = DirectoryStage(
                stage_id=step.stage_id, display_order=step.display_order, title=title,
                warning=_display(source, step, "warning"), choice=False, failure=False,
            )

    transitions = Counter(t.transition_id for s in article.stages for t in s.transitions)
    for step in article.stages:
        if step.stage_id not in visible:
            continue
        kinds = set()
        for link in step.transitions:
            edge = binding.branches.get(link.transition_id)
            if (edge and transitions[link.transition_id] == 1
                    and edge.from_stage_id == link.from_stage_id == step.stage_id
                    and edge.to_stage_id == link.to_stage_id and link.to_stage_id in visible
                    and edge.transition_type == link.transition_type and edge.branch_group == link.branch_group
                    and edge.condition_ids == link.condition_ids
                    and set(link.condition_ids).issubset(c.condition_id for c in step.conditions)):
                kinds.add(link.transition_type)
        if kinds:
            visible[step.stage_id] = visible[step.stage_id].model_copy(update={
                "choice": "exclusive" in kinds, "failure": "failure" in kinds,
            })
    return tuple(sorted(visible.values(), key=lambda step: step.display_order))


def _quest(catalog: CatalogService, binding: DirectoryBinding, read_detail: QuestDetailReader) -> DirectoryQuest | None:
    quest = binding.quest
    selected: DirectoryQuest | None = None
    for member in binding.members:
        actor = _character(catalog, member)
        if not actor:
            continue
        article = _article(read_detail, catalog.build_id, member)
        if not article or article.quest_id != quest.quest_id or article.scope != quest.scope:
            continue
        name = _display(quest, article, "name")
        stages = _stages(binding, article)
        if not name or not stages:
            continue
        character = DirectoryCharacter(member_id=member, entity_id=actor.entity_id, name=actor.name)
        # Two characters may lead to the same quest. Never combine different
        # article projections into a directory that neither character can open.
        if not selected or len(stages) > len(selected.stages):
            selected = DirectoryQuest(
                quest_id=quest.quest_id, name=name, scope=quest.scope, characters=(character,), stages=stages,
            )
        elif selected.name == name and selected.stages == stages:
            selected = selected.model_copy(update={"characters": (*selected.characters, character)})
    return selected


class QuestDirectoryReader:
    """Share the character projections only while the same local edition is mounted."""

    def __init__(self) -> None:
        self._lock = Lock()
        self._identity: tuple | None = None
        self._result: QuestDirectory | None = None

    def read(
        self, catalog: CatalogService, repository: DetailReadOnlyRepository, *, dataset_id: str,
        access: Mapping[str, bool], read_detail: QuestDetailReader | None, mount: tuple,
    ) -> QuestDirectory:
        def snapshot() -> tuple:
            if (dataset_id != "eldenring" or access.get("wiki_topics") is not True
                    or access.get("quest_rewards") is not True or catalog.repository is not repository
                    or catalog.build_id != repository.build_id or getattr(catalog, "_closed", False)
                    or not quest_places_readable(repository)):
                raise TopicUnavailable
            return (catalog, repository, read_detail, mount, tuple(sorted(access.items())),
                    *quest_cache_identity(repository))

        if not callable(read_detail):
            raise TopicUnavailable
        with self._lock:
            identity = snapshot()
            if identity == self._identity and self._result is not None:
                return self._result
            items = tuple(item for row in directory_bindings(repository) if (item := _quest(catalog, row, read_detail)))
            if snapshot() != identity:
                raise TopicUnavailable
            result = QuestDirectory(build_id=repository.build_id, items=items)
            self._identity, self._result = identity, result
            return result
