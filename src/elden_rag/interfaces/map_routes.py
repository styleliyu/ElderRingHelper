"""Local-only, build-bound text lookups in both directions. No tile or coordinate service."""
from __future__ import annotations

from dataclasses import replace
import sqlite3

from fastapi import FastAPI, HTTPException, Query, Request, Response

from elden_rag.application.map_loot import LootView
from elden_rag.application.map_routes import (
    ACQUISITION_PATTERN, MAX_REGION_LENGTH, MAX_REGIONS, GroupBy, InvalidMapRegions, ItemType, MapGraces,
    MapPlaces, MapQuery, MapReader, MapRoutes, Method, OfferView, RouteMethod, ScopeFilter, UnknownMapEntry,
)
from elden_rag.interfaces.entry_access import check_entry_read
from elden_rag.retrieval.pagination import CursorError
from elden_rag.storage import RepositoryVersionError


_REGIONS_LENGTH = (MAX_REGION_LENGTH + 1) * MAX_REGIONS - 1


def install_map_routes(app: FastAPI) -> None:
    app.state.map_reader = MapReader()

    def lookup(request: Request, response: Response, query: MapQuery, places: bool,
               limit: int, cursor: str | None, *, graces: bool = False,
               grace_id: str | None = None, group_by: GroupBy | None = None,
               within_m: int | None = None, regions: str | None = None,
               offers: OfferView | None = None) -> MapPlaces | MapRoutes | MapGraces:
        params = request.query_params
        allowed = {"q", "method", "entity_type", "scope", "region", "regions", "limit", "cursor"}
        if request.app.state.dataset_id == "eldenring":
            allowed.add("loot")
        if not places and not graces:
            allowed.update(("entity_id", "place_id", "location", "route_id", "acquisition_id", "grace_id", "group_by"))
            if request.app.state.dataset_id == "eldenring":
                allowed.add("offers")
            if grace_id:
                allowed.add("within_m")
        if any(k not in allowed or len(params.getlist(k)) != 1 or not v.strip() or not v.isprintable()
               for k, v in params.items()):
            raise HTTPException(422, "无效的地点查询条件")
        if within_m is not None and params["within_m"] != str(within_m):
            raise HTTPException(422, "赐福参照距离应为正整数")
        if query.region is not None and ("|" in query.region or query.region != query.region.strip()):
            raise HTTPException(422, "无效的地区编号")
        state = request.app.state
        if query.method == "author_guide" and state.dataset_id != "the-hollow-throne":
            raise HTTPException(422, "当前资料库不支持该获取方式")
        try:
            if regions is not None:
                query = replace(query, regions=tuple(regions.split("|")))
            access = check_entry_read(request, response, query.entity_id)
            search_repo = None
            if access["map_routes"] and state.dataset_id != "eldenring":
                search_repo = state.search_service.repository
            result = state.map_reader.read(
                state.catalog_service, state.detail_projection_service.repository, dataset_id=state.dataset_id,
                query=query, permitted=access["map_routes"], places=places, limit=limit, cursor=cursor,
                graces=graces, grace_id=grace_id, group_by=group_by, within_m=within_m,
                search_repo=search_repo, offers=offers,
            )
            if (state.dataset_id == "eldenring" and regions is None and access["map_markers"]
                    and result.availability != "no_data"):
                return result.model_copy(update={"marker_status": "verified_subset"})
            return result
        except InvalidMapRegions as exc:
            raise HTTPException(422, "请选择 2 到 40 个不同地区，单个地区请使用 region") from exc
        except UnknownMapEntry as exc:
            raise HTTPException(404, "当前资料库没有该词条或地点") from exc
        except CursorError:
            raise
        except (OSError, sqlite3.Error, RepositoryVersionError, ValueError, TypeError, KeyError) as exc:
            raise HTTPException(503, "地点与获取线索暂不可用") from exc

    @app.get("/v1/map/routes", response_model=MapRoutes)
    def routes(
        request: Request, response: Response,
        entity_id: str | None = Query(default=None, min_length=1, max_length=256),
        place_id: str | None = Query(default=None, min_length=1, max_length=256),
        grace_id: str | None = Query(default=None, pattern="^[a-f0-9]{64}$"),
        within_m: int | None = Query(default=None, ge=1, le=10000),
        group_by: GroupBy | None = None,
        offers: OfferView | None = None,
        region: str | None = Query(default=None, min_length=1, max_length=MAX_REGION_LENGTH),
        regions: str | None = Query(default=None, min_length=1, max_length=_REGIONS_LENGTH),
        location: str | None = Query(default=None, min_length=1, max_length=160),
        method: RouteMethod | None = None,
        entity_type: ItemType | None = None,
        loot: LootView = "all",
        scope: ScopeFilter = "all",
        q: str | None = Query(default=None, min_length=1, max_length=120),
        route_id: str | None = Query(default=None, pattern="^[a-f0-9]{64}$"),
        acquisition_id: str | None = Query(default=None, pattern=ACQUISITION_PATTERN),
        limit: int = Query(default=20, ge=1, le=50),
        cursor: str | None = Query(default=None, min_length=1, max_length=2048),
    ) -> MapRoutes:
        """Filter first, optionally combine verified shop offers, then group by article and paginate."""
        query = MapQuery(method=method, entity_type=entity_type, scope=scope, region=region,
                         location=location, entity_id=entity_id,
                         place_id=place_id, route_id=route_id, acquisition_id=acquisition_id, q=q, loot=loot)
        return lookup(request, response, query, False, limit, cursor, grace_id=grace_id,
                      group_by=group_by, within_m=within_m, regions=regions, offers=offers)

    @app.get("/v1/map/graces", response_model=MapGraces)
    def graces(
        request: Request, response: Response, q: str | None = Query(default=None, min_length=1, max_length=120),
        region: str | None = Query(default=None, min_length=1, max_length=MAX_REGION_LENGTH),
        regions: str | None = Query(default=None, min_length=1, max_length=_REGIONS_LENGTH),
        method: Method | None = None,
        entity_type: ItemType | None = None,
        loot: LootView = "all",
        scope: ScopeFilter = "all",
        limit: int = Query(default=20, ge=1, le=50),
        cursor: str | None = Query(default=None, min_length=1, max_length=2048),
    ) -> MapGraces:
        """Search reference names. Pass a group id as grace_id in /v1/map/routes for its item clues."""
        query = MapQuery(method=method, entity_type=entity_type, scope=scope, region=region, q=q, loot=loot)
        return lookup(request, response, query, False, limit, cursor, graces=True, regions=regions)

    @app.get("/v1/map/places", response_model=MapPlaces)
    def places(
        request: Request, response: Response, q: str | None = Query(default=None, min_length=1, max_length=120),
        region: str | None = Query(default=None, min_length=1, max_length=MAX_REGION_LENGTH),
        regions: str | None = Query(default=None, min_length=1, max_length=_REGIONS_LENGTH),
        method: Method | None = None,
        entity_type: ItemType | None = None,
        loot: LootView = "all",
        scope: ScopeFilter = "all",
        limit: int = Query(default=20, ge=1, le=50),
        cursor: str | None = Query(default=None, min_length=1, max_length=2048),
    ) -> MapPlaces:
        """List only recorded item-to-place edges. Use each id as place_id in /v1/map/routes."""
        query = MapQuery(method=method, entity_type=entity_type, scope=scope, region=region, q=q, loot=loot)
        return lookup(request, response, query, True, limit, cursor, regions=regions)
