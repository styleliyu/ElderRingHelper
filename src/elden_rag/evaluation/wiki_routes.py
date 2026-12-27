"""M01 inventory. Catalog filters, acquisition records and markers have distinct identities."""
from __future__ import annotations

from collections import Counter, defaultdict
from dataclasses import asdict, dataclass, field
import math
import re
import sqlite3
from typing import Any, get_args

from elden_rag.domain.mod_items import AcquisitionType
from elden_rag.evaluation.wiki_evidence import SourceIndex, token


ITEM_TYPES = frozenset({
    "weapon", "shield", "ammo", "armor", "ash_of_war", "talisman", "incantation", "sorcery",
    "spirit_ash", "material", "consumable", "item",
})
POINT_METHODS = {"pickup", "chest"}
METHODS = {*get_args(AcquisitionType), "author_guide"}
VERIFIED_REGION = "verified_item_id_with_derived_region"
_NEXT = {
    1: "retrace_derived_region_and_verify_pickup",
    2: "disambiguate_place_entrance_and_floor",
    3: "verify_source_and_member_before_sampling",
    4: "distinguish_coincident_reference_from_target",
    5: "bind_each_candidate_to_route_layer_and_frame",
}


def known(text: str | None) -> bool:
    return bool(text and text.strip().casefold() not in {"", "unknown", "unmapped"})


def create_routes(db: sqlite3.Connection) -> None:
    db.executescript("""
        CREATE TABLE article (
            dataset TEXT, article_id TEXT, kind TEXT, item_scope INTEGER, catalog_rows INTEGER,
            catalog_method_region INTEGER, routes INTEGER, pickup_candidates INTEGER, gap TEXT,
            PRIMARY KEY(dataset, article_id)
        ) WITHOUT ROWID;
        CREATE TABLE route (
            dataset TEXT, article_id TEXT, route_key TEXT, member_id TEXT, origin TEXT, method TEXT,
            region INTEGER, location_text INTEGER, verification TEXT, sources INTEGER, status TEXT,
            reason TEXT, overlay_decision TEXT, base_route_key TEXT, PRIMARY KEY(dataset, route_key)
        ) WITHOUT ROWID;
        CREATE TABLE marker (
            dataset TEXT, article_id TEXT, member_id TEXT, geography_key TEXT, role TEXT,
            map_id TEXT, position_key TEXT, layer_recorded INTEGER, section_has_images INTEGER,
            section_sources INTEGER, visibility TEXT
        );
        CREATE VIEW map_inventory AS
            SELECT dataset, map_id, role, count(*) positions, count(DISTINCT position_key) distinct_xyz,
                   sum(layer_recorded) with_layer, count(DISTINCT article_id) articles
            FROM marker GROUP BY dataset, map_id, role;
        CREATE VIEW route_inventory AS
            SELECT r.*, coalesce(d.restricted, 0) has_restricted_source,
                   CASE WHEN d.restricted THEN 'restricted' ELSE 'unverified' END public_status
            FROM route r LEFT JOIN (
                SELECT dataset, record_key,
                       max(CASE WHEN policy IN ('personal_local_rag_only','derived_locations_local_only',
                                                 'import_forbidden') OR manifest_purpose='evaluation'
                                     OR restriction_key IN ('local-only','local-full') OR license='local-only'
                                THEN 1 ELSE 0 END) restricted
                FROM withdrawal_impact WHERE product IN ('acquisition','guide_method')
                GROUP BY dataset, record_key
            ) d ON r.dataset=d.dataset AND r.route_key=d.record_key;
    """)


@dataclass
class Route:
    route_key: str
    member_id: str
    origin: str
    method: str
    region: bool
    location_text: bool | None
    verification: str
    sources: int
    status: str
    reason: str
    overlay_decision: str | None
    base_route_key: str | None


@dataclass
class Article:
    kind: str
    catalog_rows: int = 0
    catalog_pickup: bool = False
    method_region: bool = False
    routes: list[Route] = field(default_factory=list)
    geography: int = 0
    pickup_count: int = 0
    with_images: bool = False
    pickups: set[str] = field(default_factory=set)
    references: set[str] = field(default_factory=set)

    def batch(self) -> int:
        if self.pickup_count:
            return 4 if self.pickups & self.references else 5
        routes = [route for route in self.routes if route.method in POINT_METHODS]
        if any(route.verification == VERIFIED_REGION for route in routes):
            return 1
        return 2 if any(route.region and route.location_text for route in routes) else 3


def _position(point: dict) -> tuple[str | None, str | None]:
    name = point.get("map_id")
    if not known(name):
        return None, None
    map_id = name if re.fullmatch(r"m\d\d_\d\d_\d\d_\d\d", name) else token(name)
    xyz = [point.get(axis) for axis in "xyz"]
    if not all(type(x) in (float, int) and math.isfinite(x) for x in xyz):
        return map_id, None
    return map_id, token(name, [float(x) if x else 0.0 for x in xyz])


class Routes:
    def __init__(self, index: SourceIndex, catalog: sqlite3.Connection):
        self.index = index
        self.name = index.dataset
        self.articles = {eid: Article(kind) for eid, kind in catalog.execute("SELECT id,type FROM entity")}
        for eid, method, region in catalog.execute("SELECT entity_id,method,region FROM acquisition"):
            self.catalog_row(eid, method, region)
        self.unmapped = 0

    def catalog_row(self, eid: str, method: str, region: str | None) -> None:
        article = self.articles[eid]
        article.catalog_rows += 1
        article.catalog_pickup |= method in POINT_METHODS
        article.method_region |= method in METHODS and known(region)

    def geography(self, member: str, section: dict, visibility: str) -> None:
        if visibility not in {"local_only", "public_only"}:
            visibility = "unknown"
        article_id = self.index.members.get(member)
        article = self.articles.get(article_id)
        key = token("geography", member)
        sources = self.index.trace("geography", key, [member], section.get("source_refs") or [], visibility)
        data = section.get("data") or {}
        has_images = bool(data.get("map_images"))
        if article:
            article.geography += 1
        for point in data.get("positions") or []:
            role = point.get("role")
            if role not in {"pickup", "reference", "grace", "entrance", "range"}:
                role = "other"
            map_id, position = _position(point)
            layer = point.get("map_layer")
            self.index.db.execute("INSERT INTO marker VALUES (?,?,?,?,?,?,?,?,?,?,?)", (
                self.name, article_id, member if article else None, key, role, map_id, position,
                layer is not None and known(str(layer)), has_images, sources, visibility,
            ))
            if article and role == "pickup":
                article.pickup_count += 1
                article.with_images |= has_images
                if position:
                    article.pickups.add(position)
            if article and role == "reference" and position:
                article.references.add(position)

    def acquisition(self, row: dict, decision: str | None = None, base_id: str | None = None) -> None:
        self._add(row["entity_id"], token("acquisition", row["acquisition_id"]), "acquisition",
                  row["acquisition_type"], known(row.get("region")), known(row.get("location")),
                  row.get("verification_status"), row.get("source_refs") or [], decision, base_id)

    def guide_method(self, eid: str, method: str, region: str | None, paired: bool, refs: list[dict]) -> None:
        self.catalog_row(eid, method, region)
        self._add(eid, token("guide_method", eid, method), "guide_method", method, known(region), paired,
                  "paired_text" if paired else "method_only", refs, None, None)

    def _add(self, member: str, key: str, origin: str, method: str, region: bool, text: bool,
             verification: str | None, refs: list[dict], decision: str | None, base_id: str | None) -> None:
        if method not in METHODS:
            method = "unknown"
        if verification not in {VERIFIED_REGION, "pending_region", "verified_param_row",
                                "verified_source_record_identity", "paired_text", "method_only"}:
            verification = "unknown"
        if decision not in {None, "partial_override", "local_only", "unresolved"}:
            decision = "unknown"
        linked = self.index.trace(origin, key, [member], refs)
        eid = self.index.members.get(member)
        article = self.articles.get(eid)
        status = "needs_verification"
        if not article:
            self.unmapped += 1
            reason = "no_catalog_member"
        elif not linked:
            reason = "no_source"
        elif decision in {"unresolved", "unknown"}:
            reason = "unresolved_overlay"
        elif method in POINT_METHODS and article.pickup_count:
            reason = "candidate_not_bound_to_route"
        elif text:
            status = "text_only"
            reason = "method_unknown" if method == "unknown" else "no_verified_position"
        elif method in {"crafting", "starting_equipment"}:
            reason = "check_unlock_or_starting_class"
        else:
            reason = "method_unknown" if method == "unknown" else "no_location_text"
        route = Route(key, member if article else token(member), origin, method, region,
                      text if origin == "acquisition" else None, verification, linked, status, reason, decision,
                      token("acquisition", base_id) if base_id else None)
        self.index.db.execute("INSERT INTO route VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                              (self.name, eid, *asdict(route).values()))
        if article:
            article.routes.append(route)

    def first_batch(self) -> dict:
        groups = []
        for number, action in _NEXT.items():
            rows = []
            for eid, article in sorted(self.articles.items()):
                if article.kind != "weapon" or not article.catalog_pickup or article.batch() != number:
                    continue
                routes = sorted(article.routes, key=lambda route: route.route_key)
                rows.append(dict(article_id=eid, geography_sections=article.geography,
                                 pickup_candidates=article.pickup_count, section_has_images=article.with_images,
                                 coincident_reference=bool(article.pickups & article.references),
                                 point_routes=sum(r.method in POINT_METHODS for r in routes),
                                 routes=[asdict(r) for r in routes]))
            # Keep a multi-route example in the first round when available.
            pilot = next((r for r in rows if r["point_routes"] > 1), None) if number == 1 else None
            pilot = pilot or next((r for r in rows if r["point_routes"] == 1), rows[0] if rows else None)
            groups.append(dict(batch=number, next_check=action, count=len(rows),
                               pilot=pilot["article_id"] if pilot else None, articles=rows))
        all_rows = [row for group in groups for row in group["articles"]]
        missing = [r for r in all_rows if not r["pickup_candidates"]]
        return dict(dataset=self.name, groups=groups, classified=len(all_rows),
                    without_candidate=len(missing), with_candidate=len(all_rows) - len(missing),
                    with_section_images=sum(r["section_has_images"] for r in all_rows),
                    missing_candidate_multi_route=sum(r["point_routes"] > 1 for r in missing),
                    missing_candidate_methods=dict(Counter(
                        r["method"] for a in missing for r in a["routes"] if r["method"] in POINT_METHODS
                    )))

    def summary(self) -> dict[str, Any]:
        by_kind: dict[str, Counter] = defaultdict(Counter)
        for eid, article in self.articles.items():
            gap = "no_acquisition_row"
            if article.routes:
                gap = "review_routes" if any(r.method in METHODS for r in article.routes) else "unclassified_method"
            elif article.catalog_rows:
                gap = "catalog_clue_only"
            self.index.db.execute("INSERT INTO article VALUES (?,?,?,?,?,?,?,?,?)", (
                self.name, eid, article.kind, article.kind in ITEM_TYPES, article.catalog_rows,
                article.method_region, len(article.routes), article.pickup_count, gap,
            ))
            by_kind[article.kind].update(dict(articles=1, with_route=bool(article.routes), **{gap: 1},
                                              catalog_method_region=article.method_region,
                                              with_pickup_candidate=bool(article.pickup_count)))
        items = [a for a in self.articles.values() if a.kind in ITEM_TYPES]
        routes = [r for a in items for r in a.routes]
        points = [r for r in routes if r.method in POINT_METHODS]
        geography = {}
        for role, count, maps, xyz, layer, images, refs in self.index.db.execute("""
                SELECT role,count(*),count(DISTINCT map_id),count(DISTINCT position_key),
                       sum(layer_recorded),sum(section_has_images),sum(section_sources>0)
                FROM marker WHERE dataset=? GROUP BY role""", (self.name,)):
            geography[role] = dict(positions=count, maps=maps, distinct_map_xyz=xyz, with_layer=layer,
                                   in_sections_with_images=images, in_sections_with_sources=refs)
        return dict(
            by_kind={k: dict(v) for k, v in by_kind.items()}, geography=geography,
            missing_catalog_endpoint=self.unmapped,
            item_inventory=dict(classified=len(items), denominator=len(items),
                                with_route=sum(bool(a.routes) for a in items),
                                with_catalog_clue=sum(a.catalog_rows > 0 for a in items)),
            item_routes=dict(total=len(routes), by_method=dict(Counter(r.method for r in routes)),
                             location_text=sum(r.location_text is True for r in routes),
                             with_paired_evidence=sum(r.verification == "paired_text" for r in routes),
                             by_reason=dict(Counter(r.reason for r in routes)),
                             by_status=dict(Counter(r.status for r in routes)),
                             with_source=sum(r.sources > 0 for r in routes),
                             same_row_method_region=sum(r.method in METHODS and r.region for r in routes)),
            executable=dict(verified=None, denominator=None, reason="obtainability_and_retracing_not_established"),
            exact_location=dict(verified=0, denominator=len(points), unverified=len(points),
                                status="missing_route_layer_and_frame_proof" if points else "not_applicable",
                                excluded_other_methods=len(routes) - len(points)),
        )
