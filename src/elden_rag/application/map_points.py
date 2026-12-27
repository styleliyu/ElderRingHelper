"""Join reviewed geometry to the visible, build-bound acquisition index."""
from __future__ import annotations

from collections import defaultdict
from threading import Lock
from typing import Literal

from elden_rag.application.catalog import CatalogService
from elden_rag.application.map_routes import ItemScope, ItemType, MapQuery, MapReader, MapRoute
from elden_rag.domain.p0 import StrictModel
from elden_rag.storage.detail_repository import DetailReadOnlyRepository
from elden_rag.storage.map_points import (
    PointApproval, PointFiles, PointMarker, ReviewedPoint, SpatialSpace, verified_points,
)
from elden_rag.storage.map_routes import vanilla_routes_available


class SpatialRoute(StrictModel):
    dataset_id: Literal["eldenring"]
    build_id: str
    entity_id: str
    member_id: str
    route_id: str
    acquisition_id: str
    method: Literal["pickup", "chest"]
    source_kind: Literal["acquisition"]
    evidence_scope: Literal["member"]
    name: str
    name_en: str | None
    entity_type: ItemType
    scope: ItemScope


class SpatialSource(StrictModel):
    markers: tuple[PointMarker, ...]
    approvals: tuple[PointApproval, ...]
    routes: tuple[SpatialRoute, ...]


class SpatialSheet(StrictModel):
    space: SpatialSpace
    source: SpatialSource


class MapPoints(StrictModel):
    dataset_id: str
    build_id: str
    availability: Literal["available", "empty", "no_data"]
    sheets: tuple[SpatialSheet, ...] = ()


def _project(row: MapRoute, build_id: str) -> SpatialRoute:
    return SpatialRoute(
        dataset_id="eldenring", build_id=build_id, entity_id=row.entity_id, member_id=row.member_id,
        route_id=row.route_id, acquisition_id=row.acquisition_id, method=row.method,
        source_kind=row.source_kind, evidence_scope=row.evidence_scope,
        name=row.name, name_en=row.name_en, entity_type=row.entity_type, scope=row.scope,
    )


class PointIndex:
    """One invalid binding rejects the whole package before any user filter is applied."""

    def __init__(self, points: tuple[ReviewedPoint, ...], catalog: CatalogService,
                 repo: DetailReadOnlyRepository, reader: MapReader) -> None:
        self.catalog, self.repo, self.reader = catalog, repo, reader
        self.ids = frozenset(point.marker.route_id for point in points)
        visible = reader.select(catalog, repo, query=MapQuery(), route_ids=self.ids)
        self.routes = {row.route_id: row for row in visible}
        if len(self.routes) != len(visible) or self.routes.keys() != self.ids:
            raise ValueError("missing or ambiguous acquisition")
        self.by_route: dict[str, list[ReviewedPoint]] = defaultdict(list)
        for point in points:
            marker = point.marker
            route = self.routes[marker.route_id]
            if (route.source_kind != "acquisition" or route.evidence_scope != "member"
                    or route.entity_id != marker.entity_id or route.member_id != marker.member_id
                    or route.method != marker.method or route.acquisition_id != marker.acquisition_id
                    or catalog.article_for_member(marker.member_id) != marker.entity_id):
                raise ValueError("unverified acquisition identity")
            self.by_route[marker.route_id].append(point)

    def read(self, query: MapQuery) -> MapPoints:
        selected = self.reader.select(self.catalog, self.repo, query=query, route_ids=self.ids)
        groups: dict[SpatialSpace, list[ReviewedPoint]] = defaultdict(list)
        labels: dict[SpatialSpace, dict[str, SpatialRoute]] = defaultdict(dict)
        for row in selected:
            if self.routes.get(row.route_id) != row:
                raise ValueError("map route changed")
            route = _project(row, self.repo.build_id)
            for point in self.by_route[row.route_id]:
                groups[point.space].append(point)
                labels[point.space][row.route_id] = route
        sheets = tuple(SpatialSheet(
            space=space, source=SpatialSource(
                markers=tuple(point.marker for point in groups[space]),
                approvals=tuple(point.approval for point in groups[space]),
                routes=tuple(labels[space].values()),
            ),
        ) for space in sorted(groups, key=lambda value: value.key))
        return MapPoints(dataset_id="eldenring", build_id=self.repo.build_id,
                         availability="available" if sheets else "empty", sheets=sheets)


class MapPointReader:
    """Check both file digests on every access, reusing only the validated join."""

    def __init__(self) -> None:
        self._lock = Lock()
        self._index: PointIndex | None = None
        self._binding: tuple | None = None

    def load(self, files: PointFiles, catalog: CatalogService, repo: DetailReadOnlyRepository,
             reader: MapReader) -> PointIndex:
        with self._lock:
            if (catalog.repository is not repo or catalog.build_id != repo.build_id
                    or repo.verified_database_identity is None or not vanilla_routes_available(repo)):
                raise ValueError("map requires a verified original catalog")
            points, review = files.read()
            digest = repo.manifest["database_sha256"]
            binding = (files, repo.build_id, digest, repo.verified_database_identity)
            index = self._index
            if (not index or self._binding != binding or index.catalog is not catalog
                    or index.repo is not repo or index.reader is not reader):
                verified = verified_points(points, review, build_id=repo.build_id, detail_sha256=digest)
                index = PointIndex(verified, catalog, repo, reader)
                self._index, self._binding = index, binding
            return index
