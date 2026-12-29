"""Optional local map targets backed by two independently pinned files."""
from __future__ import annotations

import os
from pathlib import Path
import sqlite3

from fastapi import FastAPI, HTTPException, Query, Request, Response

from elden_rag.application.map_loot import LootView
from elden_rag.application.map_points import MapPointReader, MapPoints, PointIndex
from elden_rag.application.map_routes import (
    ACQUISITION_PATTERN, ItemType, MapQuery, Method, ScopeFilter, UnknownMapEntry,
)
from elden_rag.interfaces.entry_access import check_entry_read
from elden_rag.storage.map_points import PointFiles


# Only admit filters explicitly forwarded to the marker reader. In particular,
# a multi-region text query must never fall through to an unfiltered point read.
_FILTERS = frozenset({
    "entity_id", "place_id", "region", "location", "method", "entity_type", "scope", "q", "route_id", "acquisition_id", "loot",
})
_UNAVAILABLE = (OSError, ValueError, KeyError, AttributeError, TypeError, RuntimeError, OverflowError, sqlite3.Error)


def _active(app: FastAPI) -> PointIndex | None:
    state = app.state
    if os.environ.get("ELDEN_RAG_PUBLIC_BASE_URL") or getattr(state, "dataset_id", None) != "eldenring":
        return None
    points, review = os.getenv("ELDEN_RAG_MAP_POINTS"), os.getenv("ELDEN_RAG_MAP_REVIEW")
    source_pin, review_pin = os.getenv("ELDEN_RAG_MAP_POINTS_SHA256"), os.getenv("ELDEN_RAG_MAP_REVIEW_SHA256")
    if not (points and review and source_pin and review_pin):
        return None
    try:
        files = PointFiles(Path(points), source_pin, Path(review), review_pin)
        return state.map_point_reader.load(
            files, state.catalog_service, state.detail_projection_service.repository, state.map_reader,
        )
    except _UNAVAILABLE:
        return None


def map_points_available(app: FastAPI) -> bool:
    """Called only after entry_access checks the request and the selected release."""
    return _active(app) is not None


def install_map_points(app: FastAPI) -> None:
    app.state.map_point_reader = MapPointReader()

    @app.get("/v1/map/markers", response_model=MapPoints)
    def markers(
        request: Request, response: Response,
        entity_id: str | None = Query(default=None, min_length=1, max_length=256),
        place_id: str | None = Query(default=None, min_length=1, max_length=256),
        region: str | None = Query(default=None, min_length=1, max_length=96),
        location: str | None = Query(default=None, min_length=1, max_length=160),
        method: Method | None = None,
        entity_type: ItemType | None = None,
        loot: LootView = "all",
        scope: ScopeFilter = "all",
        q: str | None = Query(default=None, min_length=1, max_length=120),
        route_id: str | None = Query(default=None, pattern="^[a-f0-9]{64}$"),
        acquisition_id: str | None = Query(default=None, pattern=ACQUISITION_PATTERN),
    ) -> MapPoints:
        params = request.query_params
        if (region is not None and ("|" in region or region != region.strip())
                or any(k not in _FILTERS or len(params.getlist(k)) != 1 or not v.strip() or not v.isprintable()
                       for k, v in params.items())):
            raise HTTPException(422, "无效的地图查询条件")
        access = check_entry_read(request, response, entity_id)
        state = request.app.state
        index = _active(request.app) if access["map_routes"] and access["map_markers"] else None
        if index is not None:
            try:
                return index.read(MapQuery(
                    entity_id=entity_id, place_id=place_id, region=region, location=location,
                    method=method, entity_type=entity_type, scope=scope, q=q,
                    route_id=route_id, acquisition_id=acquisition_id, loot=loot,
                ))
            except UnknownMapEntry as exc:
                raise HTTPException(404, "当前资料库没有该词条或地点") from exc
            except _UNAVAILABLE:
                pass
        return MapPoints(dataset_id=state.dataset_id, build_id=state.detail_projection_service.repository.build_id,
                         availability="no_data")
