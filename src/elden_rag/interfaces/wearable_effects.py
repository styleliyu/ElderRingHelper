"""Batch reads for the local vanilla loadout and equipment articles."""
from __future__ import annotations

from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path
import sqlite3
from typing import Any

from fastapi import FastAPI, HTTPException, Request, Response

from elden_rag.application.catalog import CatalogService
from elden_rag.application.wearable_effects import (
    WearableCatalogRequest, WearableEffects, WearableRequest, read_wearable_catalog, read_wearable_effects,
)
from elden_rag.interfaces.elemental_weapons import _snapshot as _equipment_snapshot
from elden_rag.interfaces.public_read import show_media
from elden_rag.interfaces.reader_locks import bind_reader
from elden_rag.storage import RepositoryVersionError
from elden_rag.storage.detail_repository import DetailReadOnlyRepository
from elden_rag.storage.wearable_effects import WearableEffectReader

_PRIVATE = {"Cache-Control": "private, no-store"}
_HIDDEN = "当前资料库没有这项内容"
_UNAVAILABLE = "装备效果暂不可用"


@contextmanager
def _equipment_read(
    request: Request, response: Response, build_id: str,
) -> Iterator[tuple[CatalogService, DetailReadOnlyRepository]]:
    response.headers.update(_PRIVATE)
    try:
        before = _equipment_snapshot(request, response)
        if request.query_params:
            raise HTTPException(422, "无效的装备查询")
        if build_id != before[3]:
            raise HTTPException(404, _HIDDEN)
        yield before[0], before[1]
        if before != _equipment_snapshot(request, response):
            raise RuntimeError("equipment sources changed")
    except HTTPException as exc:
        message = _UNAVAILABLE if exc.status_code == 503 else exc.detail
        raise HTTPException(exc.status_code, message, headers=_PRIVATE) from exc
    except PermissionError as exc:
        raise HTTPException(404, _HIDDEN, headers=_PRIVATE) from exc
    except (AttributeError, LookupError, OSError, RepositoryVersionError, RuntimeError,
            TypeError, ValueError, sqlite3.Error) as exc:
        raise HTTPException(503, _UNAVAILABLE, headers=_PRIVATE) from exc


def install_wearable_effects(app: FastAPI, project_root: Path) -> None:
    get_reader = bind_reader(app, WearableEffectReader(project_root))

    @app.post("/v1/wearable-effects", response_model=WearableEffects)
    def wearable_effects(request: Request, body: WearableRequest, response: Response) -> WearableEffects:
        with _equipment_read(request, response, body.build_id) as (catalog, repository):
            return read_wearable_effects(
                catalog, repository, get_reader(request), body, dataset_id="eldenring", permitted=True,
            )

    @app.post("/v1/wearable-effects/catalog")
    def wearable_catalog(request: Request, body: WearableCatalogRequest, response: Response) -> dict[str, Any]:
        with _equipment_read(request, response, body.build_id) as (catalog, repository):
            result = read_wearable_catalog(
                catalog, repository, get_reader(request), body, dataset_id="eldenring", permitted=True,
            )
            images = getattr(request.app.state, "entry_images", None)
            if images is not None and show_media("eldenring", public=False):
                for item in result["items"]:
                    image = images.get(item["id"], build_id=body.build_id)
                    if image is not None:
                        item["image"] = image.model_dump(mode="json")
                if images is not getattr(request.app.state, "entry_images", None):
                    raise RuntimeError("equipment images changed")
            return result
