"""Optional cross-dataset comparisons. Never forward review records or tombstone IDs."""
from __future__ import annotations

import logging
from pathlib import Path
import sqlite3
from typing import Any, Literal

from fastapi import FastAPI, HTTPException, Query, Request, Response

from elden_rag.application.dataset_comparison import ComparisonService, DisplayField
from elden_rag.domain.dataset import Address
from elden_rag.domain.p0 import StrictModel
from elden_rag.interfaces.entry_access import DatasetBinding
from elden_rag.interfaces.seo_urls import listed_article
from elden_rag.storage.comparison_store import ComparisonStore

_PRIVATE = {"Cache-Control": "private, no-store"}


class ComparisonLabel(StrictModel):
    dataset_id: str
    release: str
    entity_id: str | None
    name: str | None
    name_en: str | None


class ComparisonItem(StrictModel):
    original: ComparisonLabel
    target: ComparisonLabel
    status: Literal["matched", "removed"]
    fields: tuple[DisplayField, ...]


class ComparisonResponse(StrictModel):
    dataset_id: str
    entity_id: str
    items: tuple[ComparisonItem, ...]


class _ComparisonView:
    def __init__(self, store: ComparisonStore, apps: dict[str, FastAPI]) -> None:
        self.owners = store.owners
        self.store = store
        self.bindings = {k: DatasetBinding.capture(apps["eldenring"], k, apps[k]) for k in self.owners}
        self.service = ComparisonService(store.reader, self.exists, set(store.manifest.slots))

    def _current(self, key: str) -> bool:
        binding = self.bindings.get(key)
        return bool(
            binding and binding.catalog_available() and binding.app.state.detail_enabled
            and binding.app.state.comparison_view is self
            and binding.root.state.comparison_store is self.store
        )

    def available(self, key: str) -> bool:
        if not self._current("eldenring"):
            return False
        if key == "eldenring":
            return any(self._current(other) for other in self.owners if other != key)
        return self._current(key)

    def exists(self, address: Address) -> bool:
        key = address.owner.dataset
        catalog = self.bindings[key].catalog
        return (self._current(key) and catalog is not None and address.entity in catalog.article_names
                and listed_article(catalog, address.entity) == address.entity)

    def _still_visible(self, address: Address, label: ComparisonLabel) -> bool:
        key = address.owner.dataset
        catalog = self.bindings[key].catalog
        if catalog is None or not self._current(key):
            return False
        present = address.entity in catalog.article_names and listed_article(catalog, address.entity) == address.entity
        if label.entity_id is None:
            return not present
        return (present and catalog.article_names.get(address.entity) == label.name
                and catalog.article_names_en.get(address.entity) == label.name_en)

    def _label(self, address: Address, *, removed: bool = False) -> ComparisonLabel:
        owner = address.owner
        catalog = self.bindings[owner.dataset].app.state.catalog_service
        return ComparisonLabel(
            dataset_id=owner.dataset, release=owner.release,
            entity_id=None if removed else address.entity,
            name=None if removed else catalog.article_names[address.entity],
            name_en=None if removed else catalog.article_names_en.get(address.entity),
        )

    def lookup(self, dataset_id: str, entity_id: str) -> ComparisonResponse:
        if not self.available(dataset_id):
            raise HTTPException(503, "资料库对照暂不可用", headers=_PRIVATE)
        address = Address(owner=self.owners[dataset_id], entity=entity_id)
        if not self.exists(address):
            raise HTTPException(status_code=404, detail="当前资料库没有该词条", headers=_PRIVATE)
        candidates = []
        for link in self.service.compare(address):
            if not self._current(link.target.owner.dataset) or not self._current(link.original.owner.dataset):
                continue
            item = ComparisonItem(
                original=self._label(link.original),
                target=self._label(link.target, removed=link.target_link is None),
                status=link.status, fields=link.fields,
            )
            candidates.append((link, item))
        # Later label reads can outlive an earlier link, including a tombstone.
        if not self.available(dataset_id):
            raise HTTPException(503, "资料库对照暂不可用", headers=_PRIVATE)
        if not self.exists(address):
            raise HTTPException(404, "当前资料库没有该词条", headers=_PRIVATE)
        items = tuple(
            item for link, item in candidates
            if self._still_visible(link.original, item.original) and self._still_visible(link.target, item.target)
        )
        return ComparisonResponse(dataset_id=dataset_id, entity_id=entity_id, items=items)


def install_comparison_route(app: FastAPI) -> None:
    app.state.comparison_view = None
    app.state.comparison_store = None

    @app.get("/v1/dataset-comparisons", responses={
        404: {"description": "Entry unavailable"}, 503: {"description": "No matching comparison package"},
    })
    def comparisons(
        request: Request, response: Response, entity_id: str = Query(min_length=1, max_length=256),
    ) -> ComparisonResponse:
        response.headers.update(_PRIVATE)
        view = request.app.state.comparison_view
        if view is None:
            raise HTTPException(status_code=503, detail="资料库对照尚未启用", headers=_PRIVATE)
        if not entity_id.strip() or entity_id != entity_id.strip() or not entity_id.isprintable():
            raise HTTPException(status_code=422, detail="无效的词条编号", headers=_PRIVATE)
        try:
            return view.lookup(request.app.state.dataset_id, entity_id)
        except (ValueError, sqlite3.Error, KeyError) as exc:
            raise HTTPException(status_code=503, detail="资料库对照暂不可用", headers=_PRIVATE) from exc


def install_comparisons(
    app: FastAPI, choices: list[dict[str, Any]], root: str | Path | None, pin: str | None,
) -> None:
    if not root:
        return
    apps = {"eldenring": app, **app.state.dataset_apps}
    publications = {
        key: pub for key, pub in app.state.dataset_publications.items()
        if key in apps and apps[key].state.detail_enabled and apps[key].state.catalog_service is not None
    }
    try:
        store = ComparisonStore(Path(root), pin or "", publications)
    except (OSError, ValueError, sqlite3.Error) as exc:
        logging.getLogger(__name__).warning("Optional comparisons unavailable (%s)", type(exc).__name__)
        return
    app.state.comparison_store = store
    view = _ComparisonView(store, apps)
    for choice in choices:
        if choice["id"] in store.owners:
            apps[choice["id"]].state.comparison_view = view
            choice["capabilities"]["dataset_comparison"] = True
