"""Read each topic once per immutable vanilla snapshot and summarize only visible rows."""
from __future__ import annotations

from collections.abc import Mapping
import sqlite3
from threading import Lock
from typing import Annotated, Literal

from pydantic import Field

from elden_rag.application.catalog import CatalogService
from elden_rag.application.quest_labels import _label
from elden_rag.application.topic_collection_model import Collection
from elden_rag.application.topic_collections import (
    CollectionItem, DetailLookup, has_item_routes, read_collection_items, read_collections,
)
from elden_rag.application.topic_quest_choices import (
    QuestChoiceGroup, quest_choices_available, read_quest_choices,
)
from elden_rag.application.topic_remembrances import (
    RemembranceGroup, read_remembrances, remembrances_available,
)
from elden_rag.domain.p0 import StrictModel
from elden_rag.storage import DetailReadOnlyRepository
from elden_rag.storage.map_routes import _local_record, vanilla_routes_available


TopicId = Literal["remembrances", "quest-choices"]
TopicRoute = TopicId | Literal["collections"]
_Count = Annotated[int, Field(ge=0, strict=True)]
_READ_ERRORS = (OSError, sqlite3.Error, RuntimeError, ValueError, LookupError, TypeError, AttributeError)


class TopicSummary(StrictModel):
    id: TopicId
    availability: Literal["available", "empty", "no_data"]
    total: _Count = 0
    article_total: _Count = 0
    relation_total: _Count = 0


class _Edition(StrictModel):
    dataset_id: Literal["eldenring"]
    build_id: str = Field(min_length=1)


class WikiTopics(_Edition):
    items: tuple[TopicSummary, TopicSummary]


class TopicCollections(_Edition):
    items: tuple[Collection, ...]


class TopicDirectory(TopicCollections):
    names: dict[str, str]


class CollectionAcquisitions(_Edition):
    build_id: str = Field(pattern=r"^[A-Za-z0-9._-]{1,96}$")
    slug: str
    items: tuple[CollectionItem, ...]


class RemembranceTopic(_Edition, TopicSummary):
    id: Literal["remembrances"] = "remembrances"
    items: tuple[RemembranceGroup, ...] = ()


class QuestChoiceTopic(_Edition, TopicSummary):
    id: Literal["quest-choices"] = "quest-choices"
    items: tuple[QuestChoiceGroup, ...] = ()


class TopicUnavailable(Exception):
    """A read cannot be bound to the active, permitted vanilla edition."""


class CollectionNotFound(Exception):
    """The slug is outside the visible, countable series."""


def _snapshot(catalog: CatalogService, repo: DetailReadOnlyRepository) -> tuple:
    if (catalog.repository is not repo or catalog.build_id != repo.build_id or repo.public_only
            or repo.is_mod_guide or getattr(repo, "_overlay_mode", False) or getattr(repo, "_closed", False)
            or repo.verified_database_identity is None or repo.manifest.get("overlay_base") is not None):
        raise TopicUnavailable
    return repo.build_id, repo.manifest["database_sha256"], repo.verified_database_identity


def read_collection_acquisitions(
    catalog: CatalogService, repo: DetailReadOnlyRepository, *, dataset_id: str,
    access: Mapping[str, bool], slug: str, lookup: DetailLookup | None,
) -> CollectionAcquisitions:
    def current_series() -> Collection | None:
        if (dataset_id != "eldenring" or access.get("wiki_topics") is not True or access.get("map_routes") is not True
                or not vanilla_routes_available(repo) or not _local_record(repo.manifest["options"]["entry_content"])):
            raise TopicUnavailable
        return next((card for card in read_collections(catalog)
                     if card.slug == slug and has_item_routes(card)), None)

    try:
        identity = _snapshot(catalog, repo)
        card = current_series()
        if card is None:
            raise CollectionNotFound
        if not callable(lookup):
            raise TopicUnavailable
        items = read_collection_items(catalog, card, lookup)
        if current_series() != card or _snapshot(catalog, repo) != identity:
            raise TopicUnavailable
        return CollectionAcquisitions(dataset_id="eldenring", build_id=identity[0], slug=card.slug, items=items)
    except _READ_ERRORS as exc:
        raise TopicUnavailable from exc


def _project(
    key: TopicId, catalog: CatalogService, repo: DetailReadOnlyRepository,
) -> RemembranceTopic | QuestChoiceTopic:
    if key == "remembrances":
        materials = read_remembrances(catalog, repo)
        return RemembranceTopic(
            dataset_id="eldenring", build_id=repo.build_id, items=materials,
            availability="available" if materials else "empty", total=len(materials),
            article_total=len({reward.entity_id for group in materials for reward in group.rewards}),
            relation_total=sum(len(group.rewards) for group in materials),
        )
    choices = read_quest_choices(catalog, repo)
    return QuestChoiceTopic(
        dataset_id="eldenring", build_id=repo.build_id, items=choices,
        availability="available" if choices else "empty", total=len(choices),
        article_total=len({actor.entity_id for group in choices for actor in group.characters}),
        relation_total=sum(len(group.choices) for group in choices),
    )


class TopicReader:
    """Request permissions are evaluated before every cache hit, including the small index."""

    def __init__(self) -> None:
        self._lock = Lock()
        self._catalog: CatalogService | None = None
        self._repo: DetailReadOnlyRepository | None = None
        self._identity: tuple | None = None
        self._topics: dict[TopicId, RemembranceTopic | QuestChoiceTopic] = {}

    def _topic(
        self, key: TopicId, catalog: CatalogService, repo: DetailReadOnlyRepository, access: Mapping[str, bool],
    ) -> RemembranceTopic | QuestChoiceTopic:
        if key == "remembrances":
            if access.get("map_routes") is not True or not remembrances_available(repo):
                self._topics.pop(key, None)
                return RemembranceTopic(dataset_id="eldenring", build_id=repo.build_id, availability="no_data")
        elif access.get("quest_rewards") is not True or not quest_choices_available(repo):
            self._topics.pop(key, None)
            return QuestChoiceTopic(dataset_id="eldenring", build_id=repo.build_id, availability="no_data")
        if key not in self._topics:
            result = _project(key, catalog, repo)
            if _snapshot(catalog, repo) != self._identity:
                raise TopicUnavailable
            self._topics[key] = result
        return self._topics[key]

    def _summary(
        self, key: TopicId, catalog: CatalogService, repo: DetailReadOnlyRepository, access: Mapping[str, bool],
    ) -> TopicSummary:
        try:
            page = self._topic(key, catalog, repo, access)
        except _READ_ERRORS:
            # A failed optional projection must not hide the other topic or cache the failure.
            return TopicSummary(id=key, availability="no_data")
        return TopicSummary(
            id=key, availability=page.availability, total=page.total,
            article_total=page.article_total, relation_total=page.relation_total,
        )

    def read(
        self, catalog: CatalogService, repo: DetailReadOnlyRepository, *, dataset_id: str,
        access: Mapping[str, bool], topic: TopicRoute | None, article: str | None = None, directory: bool = False,
    ) -> WikiTopics | RemembranceTopic | QuestChoiceTopic | TopicCollections:
        if (dataset_id != "eldenring" or access.get("wiki_topics") is not True
                or topic not in (None, "remembrances", "quest-choices", "collections")
                or (directory and (article is not None or topic != "collections"))):
            raise TopicUnavailable
        with self._lock:
            try:
                identity = _snapshot(catalog, repo)
                if self._catalog is not catalog or self._repo is not repo or self._identity != identity:
                    self._topics.clear()
                    self._catalog, self._repo, self._identity = catalog, repo, identity
                if topic == "collections":
                    items = read_collections(catalog, article=article)
                    if directory:
                        names = {}
                        for card in items:
                            for chapter in card.chapters:
                                for eid in chapter.entries:
                                    name = _label(catalog.article_names.get(eid))
                                    if name and name != eid and len(name.encode("utf-16-le")) <= 768:
                                        names[eid] = name
                        result = TopicDirectory(dataset_id="eldenring", build_id=repo.build_id, items=items, names=names)
                    else:
                        result = TopicCollections(dataset_id="eldenring", build_id=repo.build_id, items=items)
                elif topic is None:
                    result = WikiTopics(
                        dataset_id="eldenring", build_id=repo.build_id,
                        items=(self._summary("remembrances", catalog, repo, access),
                               self._summary("quest-choices", catalog, repo, access)),
                    )
                else:
                    result = self._topic(topic, catalog, repo, access)
                if _snapshot(catalog, repo) != identity:
                    self._topics.clear()
                    raise TopicUnavailable
                return result
            except _READ_ERRORS as exc:
                raise TopicUnavailable from exc
