"""Name completion over the selected, already mounted catalogue projections."""
from __future__ import annotations

from collections import defaultdict
from collections.abc import Mapping
from dataclasses import dataclass
from heapq import heapify, heappop
from threading import Lock
from typing import Annotated, Any
from unicodedata import normalize

from fastapi import FastAPI, HTTPException, Request, Response
from pydantic import BaseModel, ConfigDict, Field

from elden_rag.application.catalog import CatalogService
from elden_rag.application.entry_chapters import displayable_record
from elden_rag.domain.entry_images import EntryImage
from elden_rag.storage import ReadOnlyRepository
from elden_rag.storage.entry_images import EntryImageStore

from .entry_access import DatasetBinding, public_only_reader
from .public_read import GAME_DATASETS, current_entry_images, is_release_state, names_only, public_read, public_titles_only
from .seo_urls import listed_article

_MOUNT_LOCK = Lock()
_DATA_ERRORS = (AttributeError, LookupError, TypeError, ValueError, RuntimeError, OSError)


class SuggestionBody(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)

    query: str = Field(min_length=1, max_length=200)
    datasets: list[Annotated[str, Field(pattern=r"^[a-z][a-z0-9-]{0,47}$")]] = Field(min_length=1, max_length=12)
    limit: int = Field(default=8, ge=1, le=24)


def _key(value: str) -> str:
    # Punctuation varies between locales, but + separates upgrade tiers.
    return "".join(c for c in normalize("NFKD", value).casefold() if c.isalnum() or c == "+")


def _loaded_names(app: FastAPI) -> Mapping[str, tuple[tuple[str, str], ...]]:
    # SearchService.retrievers is a cached_property. Never cause a lazy load.
    state = getattr(getattr(app.state, "search_service", None), "__dict__", {})
    if state.get("serving_dataset_id", app.state.dataset_id) != app.state.dataset_id:
        return {}
    loaded = state.get("retrievers")
    if not isinstance(loaded, Mapping):
        return {}
    # The structured projection stores only (name or alias, compact key) pairs here.
    anchors = getattr(loaded.get("structured"), "_anchor_values", {})
    return anchors if isinstance(anchors, Mapping) else {}


@dataclass(frozen=True, slots=True)
class _Entry:
    id: str
    name: str
    name_en: str | None
    type: str


class _Index:
    def __init__(
        self, catalog: CatalogService, anchors: Mapping[str, tuple[tuple[str, str], ...]] | None = None,
    ) -> None:
        self.catalog = catalog
        self.anchors = anchors
        self.source = catalog._sorted_rows
        self.rows = tuple(self.source)
        entries = []
        postings = defaultdict(list)
        # Use the canonical browse rows, including the primary display type of folded identities.
        for index, row in enumerate(self.rows):
            eid = row["id"]
            name_en = catalog.article_names_en.get(eid)
            entries.append(_Entry(eid, row["name"], name_en, row["type"]))
            primary = {_key(row["name"]), _key(name_en or "")}
            names = primary.copy()
            if anchors:
                for member in catalog.member_ids.get(eid, (eid,)):
                    names.update(_key(name) for name, _ in anchors.get(member, ()))
            for name in names:
                term = (name, name not in primary, index)
                for letter in set(name):
                    postings[letter].append(term)
        self.entries = tuple(entries)
        self.postings = {char: tuple(terms) for char, terms in postings.items()}

    def _current_alias(self, article: str, value: str) -> bool:
        # A folded member or its spelling can be removed without replacing the index.
        return self.anchors is not None and any(
            listed_article(self.catalog, member) == article
            and any(_key(name) == value for name, _ in self.anchors.get(member, ()))
            for member in self.catalog.member_ids.get(article, ())
        )

    def visible(self, index: int, *, public: bool) -> bool:
        entry, row = self.entries[index], self.rows[index]
        return (
            (not public or displayable_record(row)) and row.get("id") == entry.id
            and row.get("type") == entry.type and row.get("name") == entry.name
            and listed_article(self.catalog, entry.id) == entry.id
            and self.catalog.article_names.get(entry.id) == entry.name
            and self.catalog.article_names_en.get(entry.id) == entry.name_en
        )

    def matches(
        self, query: str, limit: int, *, public: bool, public_places: bool,
    ) -> list[tuple[int, int, str | None]]:
        # The rarest input character narrows even a middle-of-name match.
        terms = min((self.postings.get(char, ()) for char in query), key=len)
        scores = []
        for value, alias, index in terms:
            if public_places and alias and self.entries[index].type == "location":
                continue
            position = value.find(query)
            if position < 0:
                continue
            if value == query:
                tier = int(alias)
            else:
                tier = 2 if position == 0 else 3
            scores.append((tier, alias, position, len(value), index, value))
        # Check only contenders for the requested page. A stale alias must
        # neither consume a slot nor suppress a valid spelling of the same ID.
        heapify(scores)
        seen = set()
        hits = []
        while scores and len(hits) < limit:
            tier, alias, _, _, index, value = heappop(scores)
            if index in seen:
                continue
            if alias and not self._current_alias(self.entries[index].id, value):
                continue
            seen.add(index)
            if self.visible(index, public=public):
                hits.append((tier, index, value if alias else None))
        return hits


class _CatalogCache:
    def __init__(self) -> None:
        self.lock = Lock()
        self.index: _Index | None = None
        self.titles: _Index | None = None

    def get(self, app: FastAPI, catalog: CatalogService, *, titles_only: bool) -> _Index:
        with self.lock:
            if titles_only:
                if (self.titles is None or self.titles.catalog is not catalog
                        or self.titles.source is not catalog._sorted_rows):
                    self.titles = _Index(catalog)
                return self.titles
            # A title lookup can precede lazy retrieval, or outlive a mounted reader.
            anchors = _loaded_names(app) or None
            if (self.index is None or self.index.catalog is not catalog or self.index.anchors is not anchors
                    or self.index.source is not catalog._sorted_rows):
                self.index = _Index(catalog, anchors)
            return self.index


def _index(app: FastAPI, catalog: CatalogService, *, titles_only: bool = False) -> _Index:
    # Mounted children can also be called directly. Both routes share one cache.
    with _MOUNT_LOCK:
        cache = getattr(app.state, "entry_suggestions", None)
        if cache is None:
            app.state.entry_suggestions = cache = _CatalogCache()
    return cache.get(app, catalog, titles_only=titles_only)


def _titles_only(target: FastAPI, catalog: CatalogService, dataset: str) -> bool:
    reader = getattr(catalog, "repository", None)
    if isinstance(reader, ReadOnlyRepository) or getattr(reader, "verified_public_release", False) is True:
        # A title request must not initialize a lazy retriever. Check the complete
        # binding once instead of verifying the catalogue and service separately.
        loaded = getattr(getattr(target.state, "search_service", None), "__dict__", {})
        released = "retrievers" in loaded and is_release_state(target.state)
        return public_titles_only(target.state, dataset, released=released)
    return names_only(catalog, dataset)


@dataclass(frozen=True, slots=True)
class _Source:
    dataset: str
    target: FastAPI
    binding: DatasetBinding | None
    index: _Index
    public: bool
    titles_only: bool

    def candidates(self, query: str, limit: int, order: int) -> list[tuple[int, int, int, _Source, int, str | None]]:
        offsets = [0, 0, 0, 0]
        ranked = []
        for tier, position, alias in self.index.matches(
            query, limit, public=self.public, public_places=self.public and self.dataset in GAME_DATASETS,
        ):
            ranked.append((tier, offsets[tier], order, self, position, alias))
            offsets[tier] += 1
        return ranked

    def current(self, root: FastAPI, public: bool) -> bool:
        root_id = getattr(root.state, "dataset_id", None)
        site = root if self.dataset == root_id else getattr(root.state, "dataset_apps", {}).get(self.dataset)
        registrations = getattr(root.state, "dataset_bindings", None)
        catalog = self.index.catalog
        return (
            site is self.target and site.state.dataset_id == self.dataset
            and site.state.catalog_service is catalog and not getattr(catalog, "_closed", False)
            and catalog._sorted_rows is self.index.source
            and (registrations is None or registrations.get(self.dataset) is self.binding)
            and (self.binding is None or self.binding.catalog_available())
            and self.public == (public or public_only_reader(site))
            and self.titles_only == (self.public and _titles_only(site, catalog, self.dataset))
            and (self.index.anchors is None or _loaded_names(site) is self.index.anchors)
        )


def _item(
    app: FastAPI, catalog: CatalogService, entry: _Entry, *, public: bool, titles_only: bool,
    images: EntryImageStore | None,
) -> dict[str, Any]:
    item = {
        "dataset": app.state.dataset_id, "id": entry.id, "name": entry.name,
        "name_en": entry.name_en, "type": entry.type,
    }
    if titles_only:
        return item
    if not (public and entry.type == "location" and app.state.dataset_id in GAME_DATASETS):
        hints = getattr(catalog, "article_disambiguation", {}).get(entry.id, {})
        if hints.get("zh"):
            item["hint"] = hints["zh"]
        if hints.get("en"):
            item["hint_en"] = hints["en"]
    if images is not None:
        try:
            image = images.get(entry.id, build_id=catalog.build_id)
        except _DATA_ERRORS:
            return item
        if isinstance(image, EntryImage):
            item["image"] = image.model_dump(mode="json")
    return item


def prepare_entry_suggestions(app: FastAPI) -> None:
    """Prepare the same read-only index the endpoint uses, without issuing a request."""
    catalog = getattr(app.state, "catalog_service", None)
    if catalog is not None:
        _index(app, catalog)


def install_entry_suggestions(app: FastAPI) -> None:
    @app.post("/v1/entry-suggestions")
    def entry_suggestions(request: Request, body: SuggestionBody, response: Response) -> dict[str, Any]:
        response.headers["Cache-Control"] = "private, no-store"
        public = public_read(request)
        query = _key(body.query)
        if not query.strip("+"):
            raise HTTPException(status_code=422, detail="请输入要查找的词条名称",
                                headers={"Cache-Control": "private, no-store"})
        root = request.app
        current = getattr(root.state, "dataset_id", None)
        children = getattr(root.state, "dataset_apps", None) or {}
        registrations = getattr(root.state, "dataset_bindings", None)
        unavailable = []
        candidates = {}
        for order, dataset in enumerate(dict.fromkeys(body.datasets)):
            target = root if dataset == current else children.get(dataset)
            if target is None or getattr(target.state, "dataset_id", None) != dataset:
                unavailable.append(dataset)
                continue
            catalog = getattr(target.state, "catalog_service", None)
            binding = (registrations.get(dataset) if registrations is not None
                       else getattr(target.state, "dataset_binding", None))
            if (catalog is None or getattr(catalog, "_closed", False)
                    or registrations is not None and binding is None
                    or binding is not None and (binding.app is not target or not binding.catalog_available())):
                unavailable.append(dataset)
                continue
            try:
                restricted = public or public_only_reader(target)
                titles_only = restricted and _titles_only(target, catalog, dataset)
                index = _index(target, catalog, titles_only=titles_only)
                source = _Source(dataset, target, binding, index, restricted, titles_only)
                candidates[dataset] = source.candidates(query, body.limit, order)
            except _DATA_ERRORS:
                unavailable.append(dataset)
        refreshed = set()
        images = {}
        while True:
            # Relevance comes first. Round-robin across datasets only within the same tier.
            ranked = sorted(
                (hit for key, hits in candidates.items() if key not in unavailable for hit in hits),
                key=lambda value: value[:3],
            )
            selected = []
            missing = len(unavailable)
            for _, _, order, source, position, alias in ranked[:body.limit]:
                if source.dataset in unavailable:
                    continue
                try:
                    if source.dataset not in images:
                        images[source.dataset] = current_entry_images(
                            source.target.state, source.dataset, public=source.public, titles_only=source.titles_only,
                        )
                    item = _item(source.target, source.index.catalog, source.index.entries[position],
                                 public=source.public, titles_only=source.titles_only, images=images[source.dataset])
                    selected.append((order, source, position, alias, item))
                except _DATA_ERRORS:
                    unavailable.append(source.dataset)
            # An image lookup can outlive a mount or an alias. Check the entire
            # proposed page, then refill only the discarded slots.
            checked = {}
            visible = []
            changed = {}
            public = public_read(request)
            for order, source, position, alias, item in selected:
                if source.dataset in unavailable:
                    continue
                try:
                    if source.dataset not in checked:
                        checked[source.dataset] = source.current(root, public)
                    if not checked[source.dataset]:
                        unavailable.append(source.dataset)
                        continue
                    if (source.index.visible(position, public=source.public)
                            and (alias is None or source.index._current_alias(item["id"], alias))):
                        if "image" in item and getattr(source.target.state, "entry_images", None) is not images[source.dataset]:
                            item.pop("image")
                        visible.append(item)
                    elif source.dataset not in refreshed:
                        changed[source.dataset] = (source, order)
                except _DATA_ERRORS:
                    unavailable.append(source.dataset)
            if not changed and len(unavailable) == missing:
                return {"items": visible, "unavailable": unavailable}
            # Only a late row change can invalidate a per-library limit. Re-rank
            # its surviving spellings once. A detached library never re-enters.
            for key, (source, order) in changed.items():
                refreshed.add(key)
                if key not in unavailable:
                    try:
                        candidates[key] = source.candidates(query, body.limit, order)
                    except _DATA_ERRORS:
                        unavailable.append(key)
