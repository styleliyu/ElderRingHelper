"""Optional cross-dataset comparisons. Never forward review records or tombstone IDs."""
from __future__ import annotations

import logging
from pathlib import Path
import sqlite3
from typing import Any, Literal

from fastapi import FastAPI, HTTPException, Query, Request

from elden_rag.application.dataset_comparison import ComparisonService, DisplayField
from elden_rag.domain.dataset import Address
from elden_rag.domain.p0 import StrictModel
from elden_rag.storage.comparison_store import ComparisonStore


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
        self.catalogs = {k: apps[k].state.catalog_service for k in self.owners}
        self.service = ComparisonService(store.reader, self.exists, set(store.manifest.slots))

    def exists(self, address: Address) -> bool:
        return address.entity in self.catalogs[address.owner.dataset].article_names

    def _label(self, address: Address, *, removed: bool = False) -> ComparisonLabel:
        owner = address.owner
        catalog = self.catalogs[owner.dataset]
        return ComparisonLabel(
            dataset_id=owner.dataset, release=owner.release,
            entity_id=None if removed else address.entity,
            name=None if removed else catalog.article_names[address.entity],
            name_en=None if removed else catalog.article_names_en.get(address.entity),
        )

    def lookup(self, dataset_id: str, entity_id: str) -> ComparisonResponse:
        address = Address(owner=self.owners[dataset_id], entity=entity_id)
        if not self.exists(address):
            raise HTTPException(status_code=404, detail="当前资料库没有该词条")
        items = tuple(
            ComparisonItem(
                original=self._label(link.original),
                target=self._label(link.target, removed=link.target_link is None),
                status=link.status, fields=link.fields,
            )
            for link in self.service.compare(address)
        )
        return ComparisonResponse(dataset_id=dataset_id, entity_id=entity_id, items=items)


def install_comparison_route(app: FastAPI) -> None:
    app.state.comparison_view = None
    app.state.comparison_store = None

    @app.get("/v1/dataset-comparisons", responses={
        404: {"description": "Entry unavailable"}, 503: {"description": "No matching comparison package"},
    })
    def comparisons(request: Request, entity_id: str = Query(min_length=1, max_length=256)) -> ComparisonResponse:
        view = request.app.state.comparison_view
        if view is None:
            raise HTTPException(status_code=503, detail="资料库对照尚未启用")
        if not entity_id.strip() or entity_id != entity_id.strip() or not entity_id.isprintable():
            raise HTTPException(status_code=422, detail="无效的词条编号")
        try:
            return view.lookup(request.app.state.dataset_id, entity_id)
        except (ValueError, sqlite3.Error, KeyError) as exc:
            raise HTTPException(status_code=503, detail="资料库对照暂不可用") from exc


def install_comparisons(
    app: FastAPI, choices: list[dict[str, Any]], root: str | Path | None, pin: str | None,
) -> None:
    if not root:
        return
    apps = {"eldenring": app, **app.state.dataset_apps}
    publications = {
        key: pub for key, pub in app.state.dataset_publications.items()
        if apps[key].state.detail_enabled and apps[key].state.catalog_service is not None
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
