"""Reverse quest reading links. A stage location does not establish an NPC's presence."""
from __future__ import annotations

from collections import Counter
from collections.abc import Callable, Iterable
from dataclasses import dataclass
from hashlib import sha256
import re
from threading import Lock
from typing import Literal

from elden_rag.application.catalog import CatalogService
from elden_rag.application.facade import FacadeErrorCode, KnowledgeFacadeError
from elden_rag.application.topic_quest_choices import QuestCharacter, _character, _label
from elden_rag.domain.entry_detail import EntryDetail, EntryDetailRequest, QuestMention, QuestStageData, QuestlineData
from elden_rag.domain.p0 import StrictModel
from elden_rag.storage.detail_repository import DetailReadOnlyRepository
from elden_rag.storage.quest_places import BODY_FIELDS, QuestStageBinding, quest_place_bindings, quest_places_readable


QuestDetailReader = Callable[[EntryDetailRequest], EntryDetail]
_LOCATION = re.compile(r"er:(?:place|location):[A-Za-z0-9][A-Za-z0-9._:-]*")


class UnknownPlaceEntry(LookupError):
    pass


class QuestStepLink(StrictModel):
    quest_id: str
    quest_name: str
    quest_name_en: str | None
    scope: Literal["base_game", "dlc"]
    characters: tuple[QuestCharacter, ...]
    stage_id: str
    display_order: int
    title_zh: str | None
    title_en: str | None
    has_warning: bool
    script_verification_status: Literal["unverified", "partial", "verified", "conflicted"]
    mention_languages: tuple[Literal["zh", "en"], ...]


class QuestPlaceStep(QuestStepLink):
    location_id: str
    relation: Literal["stage_location", "text_mention"]
    evidence_level: Literal["reviewed_derivation", "guide"]


class QuestPlaces(StrictModel):
    dataset_id: str
    build_id: str
    entity_id: str
    availability: Literal["available", "empty", "no_data", "not_applicable"]
    total: int = 0
    items: tuple[QuestPlaceStep, ...] = ()


@dataclass(frozen=True, slots=True)
class _ForwardLinks:
    quest_id: str
    scope: str
    locations: frozenset[tuple[str, int, str]]
    mentions: tuple[tuple[str, int, QuestMention, bytes], ...]


def _visible_mentions(stage: QuestStageData) -> Iterable[QuestMention]:
    # The reader suppresses identical instructions/recaps after language fallback.
    paths = set()
    for locale in ("zh", "en"):
        shown = set()
        for field in BODY_FIELDS:
            path = f"{field}_{locale}"
            if not (getattr(stage, path, None) or "").strip():
                path = field + ("_zh" if locale == "en" else "_en")
            text = (getattr(stage, path, None) or "").strip()
            if text and (field == "warning" or text not in shown):
                paths.add(path)
                shown.add(text)
    for link in stage.mentions:
        if (link.mapping_status == "mapped" and link.field_path in paths
                and getattr(stage, link.field_path)[link.start:link.end] == link.label):
            yield link


def quest_article(reader: QuestDetailReader, build: str, actor: str) -> QuestlineData | None:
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


def _forward(read_detail: QuestDetailReader, build: str, member: str) -> _ForwardLinks | None:
    try:
        detail = read_detail(EntryDetailRequest(entity_id=member, include=("questline",)))
    except KnowledgeFacadeError as exc:
        if exc.code == FacadeErrorCode.NOT_FOUND:
            return None
        raise
    if (detail.build_id != build or detail.profile != "local-full" or detail.entry.entity_id != member
            or detail.entry.entity_type != "character"):
        return None
    data = next((section.data for section in detail.sections
                 if section.kind == "questline" and section.availability in {"available", "partial"}), None)
    if not data or not any(actor.entity_id == member and actor.role == "character" for actor in data.characters):
        return None
    counts = Counter(stage.stage_id for stage in data.stages)
    stages = [stage for stage in data.stages if counts[stage.stage_id] == 1]
    return _ForwardLinks(
        data.quest_id, data.scope,
        frozenset((s.stage_id, s.display_order, link.entity_id) for s in stages
                  for link in s.locations if link.role == "location"),
        tuple((s.stage_id, s.display_order, link, sha256(getattr(s, link.field_path).encode()).digest())
              for s in stages for link in _visible_mentions(s)),
    )


class QuestPlaceIndex:
    """Only retain reachable anchors for the current app's immutable detail reader."""

    def __init__(self) -> None:
        self._lock = Lock()
        self._identity: tuple | None = None
        self._links: dict[str, _ForwardLinks] = {}

    def lookup(
        self, repo: DetailReadOnlyRepository, reader: QuestDetailReader, member: str,
    ) -> _ForwardLinks | None:
        identity = (repo, repo.build_id, repo.manifest["database_sha256"], repo.verified_database_identity,
                    repo._ro_conn().total_changes, reader)
        with self._lock:
            if self._identity != identity:
                self._links.clear()
                self._identity = identity
            if member not in self._links:
                links = _forward(reader, repo.build_id, member)
                if links is None:
                    return None
                self._links[member] = links
            return self._links[member]


def reachable_actors(
    catalog: CatalogService, repository: DetailReadOnlyRepository, read_detail: QuestDetailReader,
    index: QuestPlaceIndex, bindings: Iterable[QuestStageBinding],
) -> dict[str, tuple[QuestCharacter, _ForwardLinks]]:
    actors = {}
    for member in sorted({member for row in bindings for member in row.character_ids}):
        actor = _character(catalog, member)
        if actor and (data := index.lookup(repository, read_detail, member)):
            actors[member] = (actor, data)
    return actors


def reachable_step(
    row: QuestStageBinding, actors: dict[str, tuple[QuestCharacter, _ForwardLinks]],
) -> tuple[QuestStepLink, set[str]] | None:
    quest, stage = row.quest, row.stage
    english = _label(quest.name_en)
    name = _label(quest.name_zh) or english
    zh, en = _label(stage.title_zh), _label(stage.title_en)
    if (not name or not (zh or en) or stage.display_order >= 2**53
            or not _label(stage.stage_id) or not _label(quest.quest_id)):
        return None
    characters = []
    fields = set()
    for member in row.character_ids:
        if member not in actors:
            continue
        actor, data = actors[member]
        if data.quest_id != quest.quest_id or data.scope != quest.scope:
            continue
        target = (stage.stage_id, stage.display_order)
        if row.mentions:
            paths = {
                link.field_path for link in row.mentions
                if (*target, link, sha256(getattr(stage, link.field_path).encode()).digest()) in data.mentions
            }
            if not paths:
                continue
            fields.update(paths)
        elif (*target, row.member_id) not in data.locations:
            continue
        characters.append(actor)
    if not characters:
        return None
    return QuestStepLink(
        quest_id=quest.quest_id, quest_name=name, quest_name_en=english,
        scope=quest.scope, characters=tuple(characters), stage_id=stage.stage_id, display_order=stage.display_order,
        title_zh=zh, title_en=en, has_warning=bool(stage.warning_zh or stage.warning_en),
        script_verification_status=stage.script_verification_status,
        mention_languages=tuple(lang for lang in ("zh", "en") if any(path.endswith("_" + lang) for path in fields)),
    ), {path.rsplit("_", 1)[0] for path in fields}


def _step(
    row: QuestStageBinding, actors: dict[str, tuple[QuestCharacter, _ForwardLinks]],
) -> QuestPlaceStep | None:
    if not (step := reachable_step(row, actors)):
        return None
    return QuestPlaceStep(
        **step[0].model_dump(), location_id=row.member_id,
        relation="text_mention" if row.mentions else "stage_location",
        evidence_level="guide" if row.mentions else "reviewed_derivation",
    )


def read_quest_places(
    catalog: CatalogService, repository: DetailReadOnlyRepository, read_detail: QuestDetailReader | None,
    index: QuestPlaceIndex, *,
    dataset_id: str, entity_id: str, permitted: bool,
) -> QuestPlaces:
    page = QuestPlaces(dataset_id=dataset_id, build_id=repository.build_id, entity_id=entity_id, availability="no_data")
    if (not permitted or dataset_id != "eldenring" or catalog.repository is not repository
            or catalog.build_id != repository.build_id or not callable(read_detail)
            or not quest_places_readable(repository)):
        return page
    center = catalog.article_for_member(entity_id)
    if not center or entity_id not in catalog.member_ids.get(center, ()):
        raise UnknownPlaceEntry
    if catalog.article_types.get(center) != ["location"]:
        return page.model_copy(update={"availability": "not_applicable"})
    members = tuple(
        member for member in (catalog.member_ids[center] if center == entity_id else (entity_id,))
        if len(member) <= 192 and _LOCATION.fullmatch(member) and catalog.article_for_member(member) == center
    )
    bindings = quest_place_bindings(repository, members)
    actors = reachable_actors(catalog, repository, read_detail, index, bindings)
    items = sorted(
        (item for row in bindings if (item := _step(row, actors))),
        key=lambda item: (item.relation, item.quest_id, item.display_order, item.stage_id, item.location_id),
    )
    return page.model_copy(update={
        "availability": "available" if items else "empty", "total": len(items), "items": tuple(items),
    })
