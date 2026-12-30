"""Private, edition-bound reference landmarks for the vanilla world map."""
from __future__ import annotations

import sqlite3
from typing import Literal

from fastapi import FastAPI, HTTPException, Request, Response
from fastapi.responses import JSONResponse
from pydantic import Field

from elden_rag.application import API_SCHEMA_VERSION
from elden_rag.application.map_loot import LootView
from elden_rag.application.map_routes import (
    ACQUISITION_PATTERN, MAX_REGION_LENGTH, MAX_REGIONS, ItemType, MapQuery, Method, ScopeFilter, UnknownMapEntry,
)
from elden_rag.application.world_landmarks import (
    WorldGracePinReader, WorldGracePins, WorldLandmarkReader, WorldLandmarks,
)
from elden_rag.domain.p0 import StrictModel
from elden_rag.interfaces.entry_access import check_entry_read
from elden_rag.interfaces.public_read import public_read
from elden_rag.interfaces.reader_locks import bind_reader


_ERRORS = {404: "当前资料库没有该地图或词条", 422: "无效的地标筛选条件", 503: "地标资料暂不可用"}
_RESPONSES = {status: {"description": message} for status, message in _ERRORS.items()}
_UNAVAILABLE = (HTTPException, AttributeError, LookupError, OSError, OverflowError, RuntimeError, TypeError,
                ValueError, sqlite3.Error)


class _Filters(StrictModel):
    q: str | None = Field(default=None, max_length=120)
    entity_id: str | None = Field(default=None, max_length=256)
    place_id: str | None = Field(default=None, max_length=256)
    region: str | None = Field(default=None, max_length=MAX_REGION_LENGTH)
    regions: str | None = Field(default=None, max_length=(MAX_REGION_LENGTH + 1) * MAX_REGIONS - 1)
    location: str | None = Field(default=None, max_length=160)
    method: Method | None = None
    entity_type: ItemType | Literal["location"] | None = None
    scope: ScopeFilter = "all"
    loot: LootView = "all"
    route_id: str | None = Field(default=None, pattern=r"^[a-f0-9]{64}$")
    acquisition_id: str | None = Field(default=None, pattern=ACQUISITION_PATTERN)


class _GraceFilters(_Filters):
    q: str | None = Field(default=None, max_length=120, description="赐福名称")
    item_q: str | None = Field(default=None, max_length=120, description="物品名称或别名")
    entity_type: ItemType | None = None
    grace_id: str | None = Field(default=None, pattern=r"^[a-f0-9]{64}$")
    within_m: str | None = Field(default=None, pattern=r"^(?:[1-9][0-9]{0,3}|10000)$")


def _parse(request: Request, schema: type[_Filters]) -> tuple[MapQuery, _Filters]:
    params = request.query_params
    if any(len(params.getlist(k)) != 1 or not value.strip() or not value.isprintable() for k, value in params.items()):
        raise ValueError("malformed landmark query")
    filters = schema.model_validate(dict(params))
    if isinstance(filters, _GraceFilters) and filters.within_m and not filters.grace_id:
        raise ValueError("a grace is required for radius queries")
    if (filters.region and "|" in filters.region or any(
        key and key != key.strip() for key in (filters.region, filters.place_id, filters.entity_id)
    )):
        raise ValueError("malformed landmark identifier")
    places_only = filters.entity_type == "location"
    return MapQuery(
        q=filters.q, entity_id=filters.entity_id, place_id=filters.place_id, region=filters.region,
        regions=tuple(filters.regions.split("|")) if filters.regions else None,
        method=filters.method, scope=filters.scope, entity_type=None if places_only else filters.entity_type,
        location=filters.location, route_id=filters.route_id, acquisition_id=filters.acquisition_id, loot=filters.loot,
    ), filters


def _error(status: int) -> JSONResponse:
    return JSONResponse(
        status_code=status, headers={"Cache-Control": "private, no-store"},
        content={
            "schema_version": API_SCHEMA_VERSION, "build_id": None,
            "code": "index_not_ready" if status == 503 else "invalid_request", "message": _ERRORS[status],
        },
    )


def _permitted(request: Request, response: Response) -> bool:
    state = request.app.state
    return (state.dataset_id == "eldenring" and not public_read(request)
            and check_entry_read(request, response).get("map_routes") is True)


def _parameters(schema: type[_Filters]) -> dict:
    return {"parameters": [
        {"name": name, "in": "query", "required": False, "schema": field}
        for name, field in schema.model_json_schema()["properties"].items()
    ]}


def install_world_landmarks(app: FastAPI) -> None:
    get_reader = bind_reader(app, WorldLandmarkReader())
    get_graces = bind_reader(app, WorldGracePinReader())

    def read(request: Request, response: Response, schema: type[_Filters]):
        response.headers["Cache-Control"] = "private, no-store"
        state = request.app.state
        try:
            if not _permitted(request, response):
                return _error(404)
            try:
                query, filters = _parse(request, schema)
            except ValueError:
                return _error(422)
            catalog = state.catalog_service
            search, detail = state.search_service.repository, state.detail_projection_service.repository
            routes = state.map_reader
            identity = search.verified_database_identity
            if isinstance(filters, _GraceFilters):
                result = get_graces(request).read(
                    catalog, detail, routes, query=query, grace_id=filters.grace_id, item_q=filters.item_q,
                    within_m=int(filters.within_m) if filters.within_m else None,
                )
            else:
                result = get_reader(request).read(
                    catalog, detail, routes, query=query, places_only=filters.entity_type == "location",
                )
            if (not _permitted(request, response) or state.catalog_service is not catalog
                    or state.search_service.repository is not search or search.verified_database_identity != identity
                    or state.detail_projection_service.repository is not detail or state.map_reader is not routes):
                return _error(503)
            return result
        except UnknownMapEntry:
            return _error(404)
        except _UNAVAILABLE:
            return _error(503)

    @app.get("/v1/map/landmarks", response_model=WorldLandmarks, response_model_exclude_unset=True, responses=_RESPONSES,
             openapi_extra=_parameters(_Filters))
    def landmarks(request: Request, response: Response):
        """All matching article references, including places without item routes."""
        return read(request, response, _Filters)

    @app.get("/v1/map/grace-pins", response_model=WorldGracePins, responses=_RESPONSES,
             openapi_extra=_parameters(_GraceFilters))
    def grace_pins(request: Request, response: Response):
        """Grace names and exact warp members with distinct matching item clues."""
        return read(request, response, _GraceFilters)
