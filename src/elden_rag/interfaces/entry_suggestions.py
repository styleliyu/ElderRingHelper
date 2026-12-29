"""Name completion over the selected, already mounted catalogue projections."""
from __future__ import annotations

from collections import defaultdict
from collections.abc import Mapping
from dataclasses import dataclass
from heapq import nsmallest
from threading import Lock
from typing import Annotated, Any
from unicodedata import normalize

from fastapi import FastAPI, HTTPException, Request, Response
from pydantic import BaseModel, ConfigDict, Field

from elden_rag.application.catalog import CatalogService
from elden_rag.application.entry_chapters import displayable_record
from elden_rag.domain.entry_images import EntryImage

from .public_read import GAME_DATASETS, names_only, public_read, show_media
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
    displayable: bool


class _Index:
    def __init__(
        self, catalog: CatalogService, anchors: Mapping[str, tuple[tuple[str, str], ...]] | None = None,
    ) -> None:
        self.catalog = catalog
        self.anchors = anchors
        entries = []
        postings = defaultdict(list)
        # Use the canonical browse rows, including the primary display type of folded identities.
        for index, row in enumerate(catalog._sorted_rows):
            eid = row["id"]
            name_en = catalog.article_names_en.get(eid)
            entries.append(_Entry(eid, row["name"], name_en, row["type"], displayable_record(row)))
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

    def matches(self, query: str, limit: int, *, public_places: bool = False) -> list[tuple[int, _Entry]]:
        # The rarest input character narrows even a middle-of-name match.
        terms = min((self.postings.get(char, ()) for char in query), key=len)
        best: dict[int, tuple[int, bool, int, int, int]] = {}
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
            score = (tier, alias, position, len(value), index)
            if index not in best or score < best[index]:
                best[index] = score
        return [(score[0], self.entries[score[-1]]) for score in nsmallest(limit, best.values())]


class _CatalogCache:
    def __init__(self) -> None:
        self.lock = Lock()
        self.index: _Index | None = None
        self.titles: _Index | None = None

    def get(self, app: FastAPI, catalog: CatalogService, *, titles_only: bool) -> _Index:
        with self.lock:
            if titles_only:
                if self.titles is None or self.titles.catalog is not catalog:
                    self.titles = _Index(catalog)
                return self.titles
            # A title lookup can precede lazy retrieval, or outlive a mounted reader.
            anchors = _loaded_names(app) or None
            if self.index is None or self.index.catalog is not catalog or self.index.anchors is not anchors:
                self.index = _Index(catalog, anchors)
            return self.index


def _index(app: FastAPI, catalog: CatalogService, *, titles_only: bool = False) -> _Index:
    # Mounted children can also be called directly. Both routes share one cache.
    with _MOUNT_LOCK:
        cache = getattr(app.state, "entry_suggestions", None)
        if cache is None:
            app.state.entry_suggestions = cache = _CatalogCache()
    return cache.get(app, catalog, titles_only=titles_only)


def _item(app: FastAPI, catalog: CatalogService, entry: _Entry, *, public: bool) -> dict[str, Any]:
    item = {
        "dataset": app.state.dataset_id, "id": entry.id, "name": entry.name,
        "name_en": entry.name_en, "type": entry.type,
    }
    if public and names_only(catalog, app.state.dataset_id):
        return item
    if not (public and entry.type == "location" and app.state.dataset_id in GAME_DATASETS):
        hints = getattr(catalog, "article_disambiguation", {}).get(entry.id, {})
        if hints.get("zh"):
            item["hint"] = hints["zh"]
        if hints.get("en"):
            item["hint_en"] = hints["en"]
    images = getattr(app.state, "entry_images", None) if show_media(app.state.dataset_id, public=public) else None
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
            raise HTTPException(status_code=422, detail="请输入要查找的词条名称")
        root = request.app
        current = getattr(root.state, "dataset_id", None)
        children = getattr(root.state, "dataset_apps", None) or {}
        unavailable = []
        candidates = []
        for order, dataset in enumerate(dict.fromkeys(body.datasets)):
            target = root if dataset == current else children.get(dataset)
            if target is None or getattr(target.state, "dataset_id", None) != dataset:
                unavailable.append(dataset)
                continue
            catalog = getattr(target.state, "catalog_service", None)
            if catalog is None or getattr(catalog, "_closed", False):
                unavailable.append(dataset)
                continue
            try:
                titles_only = public and names_only(catalog, dataset)
                matches = _index(target, catalog, titles_only=titles_only).matches(
                    query, body.limit, public_places=public and dataset in GAME_DATASETS,
                )
            except _DATA_ERRORS:
                unavailable.append(dataset)
                continue
            offsets = [0, 0, 0, 0]
            for tier, entry in matches:
                if public and (not entry.displayable or listed_article(catalog, entry.id) != entry.id):
                    continue
                candidates.append((tier, offsets[tier], order, target, catalog, entry))
                offsets[tier] += 1
        # Relevance comes first. Round-robin across datasets only within the same tier.
        items = [_item(target, catalog, entry, public=public) for _, _, _, target, catalog, entry
                 in sorted(candidates, key=lambda value: value[:3])[:body.limit]]
        return {"items": items, "unavailable": unavailable}
