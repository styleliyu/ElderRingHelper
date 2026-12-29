"""Article-level world-map references. No coordinate is assigned to an acquisition."""
from __future__ import annotations

from collections import Counter, defaultdict
from collections.abc import Iterable
from dataclasses import dataclass, replace
from functools import cache
import math
import re
from threading import Lock
from typing import Literal, get_args

from pydantic import Field

from elden_rag.application.catalog import CatalogService
from elden_rag.application.location_disambiguation import _compass_direction, _resolve_region_from_geo_and_id
from elden_rag.application.map_loot import matches_loot
from elden_rag.application.map_routes import (
    ItemScope, ItemType, MapQuery, MapReader, MapRoute, UnknownMapEntry,
    _article_scope, _kind, _normal, _region, _text,
)
from elden_rag.application.named_references import NamedReference, named_references
from elden_rag.application.quest_labels import _label
from elden_rag.domain.p0 import StrictModel
from elden_rag.storage import DetailReadOnlyRepository
from elden_rag.storage.local_repairs import repair_revision
from elden_rag.storage.map_routes import _local_record, place_evidence, vanilla_routes_available
from elden_rag.storage.world_graces import world_grace_snapshot, world_graces
from elden_rag.storage.world_landmarks import WorldReference, world_landmarks


Layer = Literal["M00", "M01", "M10"]
_KINDS = {*get_args(ItemType), "location"}
_KEY = re.compile(r"er:[a-z0-9_]+:[A-Za-z0-9][A-Za-z0-9._:-]*")


class WorldLandmark(StrictModel):
    entity_id: str
    name: str
    name_en: str | None
    disambiguation_hint: str | None = None
    disambiguation_hint_en: str | None = None
    entity_type: ItemType | Literal["location"]
    scope: ItemScope
    kind: Literal["place", "item_reference"]
    layer: Layer
    x: float = Field(ge=0, lt=10496)
    y: float = Field(ge=0, lt=10496)
    region: str | None
    route_total: int = Field(ge=0)


class NamedLandmark(WorldLandmark):
    named_only: bool
    named_references: tuple[NamedReference, ...] = Field(min_length=1)


class WorldLandmarks(StrictModel):
    dataset_id: Literal["eldenring"]
    build_id: str
    availability: Literal["available", "empty"]
    total: int
    items: tuple[NamedLandmark | WorldLandmark, ...]


class WorldGracePin(StrictModel):
    grace_id: str = Field(pattern=r"^[a-f0-9]{64}$")
    entity_id: str
    name: str
    name_en: str | None
    entity_type: Literal["location"] = "location"
    scope: ItemScope
    kind: Literal["grace"] = "grace"
    layer: Layer
    x: float = Field(ge=0, lt=10496)
    y: float = Field(ge=0, lt=10496)
    region: str | None
    route_total: int = Field(gt=0)


class NamedGracePin(WorldGracePin):
    named_only: bool
    named_references: tuple[NamedReference, ...] = Field(min_length=1)


class WorldGracePins(StrictModel):
    dataset_id: Literal["eldenring"] = "eldenring"
    build_id: str
    availability: Literal["available", "empty"]
    total: int
    items: tuple[NamedGracePin | WorldGracePin, ...]


def _snapshot(catalog: CatalogService, repo: DetailReadOnlyRepository) -> tuple:
    if (catalog.repository is not repo or catalog.build_id != repo.build_id or getattr(catalog, "_closed", False)
            or getattr(repo, "_closed", False) or repo.verified_database_identity is None
            or not vanilla_routes_available(repo)):
        raise ValueError("inactive world catalogue")
    manifest = repo.manifest
    options = manifest["options"]
    content = options["entry_content"]
    if not all(_local_record(part) for part in (manifest, manifest["rag_baseline"], options, content)):
        raise ValueError("unavailable reference source")
    return (repo.build_id, repo.verified_database_identity, manifest["database_sha256"],
            content["enrichments"], repair_revision(repo))


def _title(raw: str | None) -> str | None:
    return _label(_text(raw))


def _on_map(ref: WorldReference) -> bool:
    return (ref.layer in ("M00", "M01", "M10")
            and all(type(n) in (int, float) and math.isfinite(n) and 0 <= n < 10496 for n in (ref.x, ref.y)))


def _positions(
    catalog: CatalogService, references: tuple[WorldReference, ...],
) -> dict[str, set[tuple[Layer, float, float]]]:
    grouped = defaultdict(set)
    for ref in references:
        if not _on_map(ref):
            continue
        article = catalog.article_for_member(ref.member_id)
        if (not article or len(article) > 192 or not _KEY.fullmatch(article) or not _label(article)
                or catalog.article_for_member(article) != article or _kind(catalog, article) not in _KINDS):
            continue
        grouped[article].add((ref.layer, ref.x, ref.y))
    return grouped


def _regions(catalog: CatalogService, rows: tuple[MapRoute, ...], *, own_links_only: bool = False) -> dict[str, str]:
    # Never derive a more specific region by first narrowing the list of acquisition methods.
    known = {r.region for r in rows if r.region}
    names: dict[str, set[str]] = defaultdict(set)
    if not own_links_only:
        for row in rows:
            if row.region:
                names[row.entity_id].add(row.region)
                if row.place_id:
                    names[row.place_id].add(row.region)
                if row.region_id:
                    names[row.region_id].add(row.region)
    for edge in place_evidence(catalog.repository):
        if (edge.relation != "region" or edge.member != catalog.article_for_member(edge.member)
                or _kind(catalog, edge.member) != "location"):
            continue
        parent = catalog.article_for_member(edge.place)
        if not parent or parent == edge.member or _kind(catalog, parent) != "location":
            continue
        region = _region(_title(catalog.article_names_en.get(parent)) or _title(catalog.article_names.get(parent)))
        if region:
            names[edge.member].add(region)
    return {key: value for key, values in names.items()
            if len(values) == 1 and (value := next(iter(values))) in known and _title(value) == value}


def _aliases(catalog: CatalogService, ids: set[str]) -> dict[str, tuple[str, ...]]:
    # Use the catalogue's accepted member spellings. They aid matching but do not leave the server.
    if not hasattr(catalog, "_name_lock"):
        return {}
    with catalog._name_lock:
        if missing := ids.difference(catalog._name_variants):
            catalog._load_name_variants(missing)
        return {key: tuple(_normal(name) for name in catalog._name_variants[key] if _title(name)) for key in ids}


@dataclass(frozen=True, slots=True)
class _Index:
    points: tuple[WorldLandmark, ...]
    names: dict[str, str]
    routes: dict[str, str]
    homonyms: tuple[WorldLandmark, ...]


def _counts(rows: Iterable[MapRoute]) -> Counter[str]:
    totals = Counter()
    for row in rows:
        totals[row.entity_id] += 1
        if row.place_id:
            totals[row.place_id] += 1
    return totals


def _project(
    catalog: CatalogService, refs: tuple[WorldReference, ...], rows: tuple[MapRoute, ...],
) -> _Index:
    positions = _positions(catalog, refs)
    regions = _regions(catalog, rows)
    aliases = _aliases(catalog, set(positions))
    totals = _counts(rows)
    points, names = [], {}
    normal = cache(_normal)
    for eid, locations in positions.items():
        if not (name := _title(catalog.article_names.get(eid))):
            continue
        english = _title(catalog.article_names_en.get(eid))
        kind = _kind(catalog, eid)
        names[eid] = "\0".join((normal(name), normal(english), *aliases.get(eid, ())))
        for layer, x, y in locations:
            points.append(WorldLandmark(
                entity_id=eid, name=name, name_en=english, entity_type=kind, scope=_article_scope(catalog, eid),
                kind="place" if kind == "location" else "item_reference", layer=layer, x=x, y=y,
                region=regions.get(eid), route_total=totals[eid],
            ))
    # A separator that is never valid in q prevents a match spanning two unrelated fields.
    routes = {
        r.route_id: "\0".join(map(normal, (r.name, r.name_en, r.location, r.location_zh, r.region, r.region_zh)))
        for r in rows if r.entity_id in names or r.place_id in names
    }
    places = [p for p in points if p.kind == "place"]
    counts = Counter((p.layer, p.name) for p in places)
    homonyms = tuple(
        p for p in places if counts[p.layer, p.name] > 1 and len(positions[p.entity_id]) == 1
    )
    return _Index(tuple(sorted(points, key=lambda p: (p.layer, p.y, p.x, p.entity_id))), names, routes, homonyms)


def _place_context(catalog: CatalogService, points: tuple[WorldLandmark, ...]) -> dict[str, dict[str, str]]:
    """Only reuse a directory region confirmed by the place ID. Nearby names have no layer binding."""
    hints = getattr(catalog, "article_disambiguation", {})
    groups: dict[tuple[Layer, str, str, str], list[WorldLandmark]] = defaultdict(list)
    for point in points:
        hint = hints.get(point.entity_id)
        if not isinstance(hint, dict):
            continue
        zh, en = _resolve_region_from_geo_and_id(point.entity_id, None, {})
        if zh and en and all(
            isinstance(value, str) and _title(value) and value.partition(" · ")[0] == region
            for value, region in ((hint.get("zh"), zh), (hint.get("en"), en))
        ):
            groups[point.layer, point.name, zh, en].append(point)

    labels = {}
    for (_, _, zh, en), peers in groups.items():
        # Use the entire group before any viewport or route filtering. Map y increases southward.
        cx = sum(p.x for p in peers) / len(peers)
        cy = sum(p.y for p in peers) / len(peers)
        for point in peers:
            local, english = zh, en
            if (point.x, point.y) != (cx, cy):
                side, direction = _compass_direction(point.x - cx, cy - point.y)
                local += " · " + side
                english += " · " + direction
            labels[point.entity_id] = {"disambiguation_hint": local, "disambiguation_hint_en": english}
    return labels


def _matches_region(query: MapQuery, region: str | None, labels: dict) -> bool:
    if query.regions:
        return region in query.regions
    if not query.region:
        return True
    return bool(region and _normal(_region(query.region)) in (_normal(region), _normal(labels.get(region))))


def _item_focus(query: MapQuery) -> bool:
    return bool(query.entity_id or query.route_id or query.acquisition_id)


def _filtered_references(
    catalog: CatalogService, rows: Iterable[MapRoute],
) -> set[WorldReference]:
    """Keep only the reference associated with the actual source, not another way to get the same item."""
    from elden_rag.storage.landmark_acquisitions import landmark_acquisitions

    routes = {
        (r.entity_id, r.member_id, r.acquisition_id)
        for r in rows if r.source_kind == "acquisition" and r.method in ("pickup", "chest")
        and r.evidence_scope == "member" and r.member_id and r.acquisition_id
    }
    if not routes:
        return set()
    return {
        ref for ref, (member, acquisition) in landmark_acquisitions(catalog.repository).items()
        if (ref.member_id, member, acquisition) in routes and catalog.article_for_member(member) == ref.member_id
    }


def _named(
    catalog: CatalogService, rows: list[MapRoute], needle: str, refs: tuple[WorldReference, ...],
    targets: Iterable[WorldLandmark | WorldGracePin], *, graces: bool = False,
) -> dict[str, tuple[NamedReference, ...]]:
    candidates = [row for row in rows if not row.grace_refs and row.region and row.location and (
        (row.precision == "text" and row.member_id and row.acquisition_id)
        or (graces and row.source_kind == "place_link" and row.place_id)
    )]
    if needle:
        aliases = _aliases(catalog, {row.entity_id for row in candidates})
        candidates = [row for row in candidates if needle in (
            _normal(row.name), _normal(row.name_en), *aliases.get(row.entity_id, ()),
        )]
    if not candidates:
        return {}
    return named_references(catalog, candidates, refs, targets)


def _select(
    catalog: CatalogService, reader: MapReader, index: _Index, query: MapQuery, *, places_only: bool,
    refs: tuple[WorldReference, ...] = (),
) -> tuple[WorldLandmark, ...]:
    if query == MapQuery():
        return tuple(p for p in index.points if p.kind == "place") if places_only else index.points
    entity = catalog.article_for_member(query.entity_id) if query.entity_id else None
    place = catalog.article_for_member(query.place_id) if query.place_id else None
    if (query.entity_id and not entity) or (query.place_id and _kind(catalog, place) != "location"):
        raise UnknownMapEntry
    if _kind(catalog, entity) == "location":
        if place and place != entity:
            return ()
        query = replace(query, entity_id=None, place_id=entity)
        place = entity
    text = _normal(query.q)
    hits = {eid for eid, names in index.names.items() if text in names} if text else set()
    rows = reader._matching(catalog, catalog.repository, replace(query, q=None), places=False)
    matched = [r for r in rows if not text or r.entity_id in hits or r.place_id in hits
               or text in index.routes.get(r.route_id, "")]
    totals = _counts(matched)
    focused = _item_focus(query)
    named = _named(catalog, rows, text, refs, (p for p in index.points if p.kind == "place")) if (
        not place and (text or focused)
    ) else {}
    route_required = any((query.route_id, query.acquisition_id, query.method, query.location))
    source_filter = route_required or bool(query.region or query.regions or place or entity != query.entity_id)
    bound: set[WorldReference] | None = None
    points = []
    for point in index.points:
        eid = point.entity_id
        if point.kind == "item_reference" and not matches_loot(query.loot, eid, point.entity_type):
            continue
        # A filtered place_link attests the place itself, even if the selected
        # article has no map reference of its own. Its method is never copied to an acquisition.
        attached = point.kind == "place" and focused and totals[eid] > 0
        if links := named.get(eid):
            points.append(NamedLandmark(
                **point.model_dump(exclude={"route_total"}, exclude_unset=True), route_total=totals[eid],
                named_only=not totals[eid], named_references=links,
            ))
            continue
        if ((entity and eid != entity and not attached) or (point.kind == "place" and place and place != eid)
                or (places_only and point.kind != "place")
                or (query.entity_type and point.entity_type != query.entity_type and not attached)
                or (query.scope != "all" and query.scope != point.scope and not attached)):
            continue
        if not totals[eid] and (
            (query.loot not in ("all", "compact") and point.kind == "place")
            or route_required or (place and eid != place) or (text and eid not in hits)
            or (query.entity_id and query.entity_id != eid)
            or not _matches_region(query, point.region, catalog.region_labels)
        ):
            continue
        if point.kind == "item_reference" and (source_filter or (text and eid not in hits)):
            if bound is None:
                bound = _filtered_references(catalog, matched)
            if WorldReference(eid, point.layer, point.x, point.y) not in bound:
                continue
        if totals[eid] != point.route_total:
            point = point.model_copy(update={"route_total": totals[eid]})
        points.append(point)
    if text:
        points.sort(key=lambda p: (
            p.entity_id not in hits, text not in (_normal(p.name), _normal(p.name_en)), p.kind != "place",
        ))
    return tuple(points)


def _visibility(catalog: CatalogService, refs: tuple[WorldReference, ...]) -> tuple:
    members = tuple(catalog.article_for_member(ref.member_id) for ref in refs)
    labels = {
        eid: (catalog.article_for_member(eid), catalog.article_names.get(eid), catalog.article_names_en.get(eid),
              _kind(catalog, eid), _article_scope(catalog, eid))
        for eid in set(members) if eid
    }
    return members, labels


class WorldLandmarkReader:
    """Share the existing map projection and one small index per immutable edition."""

    def __init__(self) -> None:
        self._lock = Lock()
        self._owner: tuple | None = None
        self._rows: tuple[MapRoute, ...] | list[MapRoute] | None = None
        self._index: _Index | None = None

    def read(
        self, catalog: CatalogService, repo: DetailReadOnlyRepository, reader: MapReader, *,
        query: MapQuery, places_only: bool = False,
    ) -> WorldLandmarks:
        snapshot = _snapshot(catalog, repo)
        refs = world_landmarks(repo)
        if not refs:
            raise ValueError("missing world reference set")
        rows = reader._candidates(catalog, repo, {})
        visibility = _visibility(catalog, refs)
        owner = (catalog, repo, snapshot, refs, visibility)
        with self._lock:
            if self._index is None or self._rows is not rows or self._owner != owner:
                self._index = _project(catalog, refs, tuple(rows))
                self._owner, self._rows = owner, rows
            index = self._index
        items = _select(catalog, reader, index, query, places_only=places_only, refs=refs)
        if index.homonyms:
            labels = _place_context(catalog, index.homonyms)
            items = tuple(p.model_copy(update=labels[p.entity_id]) if p.entity_id in labels else p for p in items)
        if (_snapshot(catalog, repo) != snapshot or world_landmarks(repo) != refs
                or _visibility(catalog, refs) != visibility):
            raise ValueError("world reference edition changed")
        return WorldLandmarks(
            dataset_id="eldenring", build_id=repo.build_id, availability="available" if items else "empty",
            total=len(items), items=items,
        )


def _grace_index(
    catalog: CatalogService, refs: tuple[WorldReference, ...], rows: tuple[MapRoute, ...],
) -> dict[str, WorldGracePin]:
    positions: dict[str, set[WorldReference]] = defaultdict(set)
    for point in refs:
        if _on_map(point) and re.fullmatch(r"er:place:[0-9]{1,20}", point.member_id):
            positions[point.member_id].add(point)
    groups = defaultdict(set)
    routes = defaultdict(set)
    for row in rows:
        for ref in row.grace_refs:
            groups[ref.id].add((ref.identity, ref.entity_id, ref.name, ref.name_en))
            routes[ref.id].add(row.route_id)
    regions = _regions(catalog, rows, own_links_only=True)
    pins = {}
    for key, values in groups.items():
        if len(values) != 1 or not re.fullmatch(r"[a-f0-9]{64}", key):
            continue
        (identity, member, name, english), = values
        if (identity != "entity" or not member or len(positions.get(member, ())) != 1
                or _kind(catalog, catalog.article_for_member(member)) != "location"
                or _title(name) != name or _title(english) != english):
            continue
        # The canonical place can be a dungeon entrance. Only this exact warp member locates its grace.
        point, = positions[member]
        pins[key] = WorldGracePin(
            grace_id=key, entity_id=member, name=name, name_en=english,
            scope=_article_scope(catalog, member), region=regions.get(member),
            layer=point.layer, x=point.x, y=point.y, route_total=len(routes[key]),
        )
    return pins


def _grace_matches(
    catalog: CatalogService, reader: MapReader, pins: dict[str, WorldGracePin], query: MapQuery,
    grace_id: str | None, within_m: int | None, item_q: str | None,
    refs: tuple[WorldReference, ...] = (),
) -> tuple[WorldGracePin, ...]:
    if not item_q and not grace_id and query == MapQuery():
        return tuple(pins.values())
    rows = reader._matching(catalog, catalog.repository, query, places=False, graces=True,
                            grace_id=grace_id, within_m=within_m)
    needle = _normal(item_q)
    if needle:
        # Item names are distinct from the grace name, region, location and recorded hint.
        aliases = _aliases(catalog, {row.entity_id for row in rows})
        rows = [row for row in rows if needle in _normal(row.name) or needle in _normal(row.name_en)
                or any(needle in alias for alias in aliases.get(row.entity_id, ()))]
    linked = defaultdict(set)
    for row in rows:
        for ref in row.grace_refs:
            if ref.id in pins and ref.identity == "entity" and ref.entity_id == pins[ref.id].entity_id:
                linked[ref.id].add(row.route_id)
    selected = {key: pins[key].model_copy(update={"route_total": len(routes)}) for key, routes in linked.items()}
    if within_m is None and (needle or _item_focus(query)):
        text = _normal(query.q)
        targets = [p for p in pins.values() if (not grace_id or grace_id == p.grace_id)
                   and (not text or text in _normal(p.name) or text in _normal(p.name_en))]
        candidates = reader._matching(catalog, catalog.repository, replace(query, q=None), places=False)
        if query.place_id:
            candidates = [r for r in candidates if r.place_id == query.place_id]
        named = _named(catalog, candidates, needle, refs, targets, graces=True)
        for pin in targets:
            if links := named.get(pin.entity_id):
                # A text-only hit uses the existing group's own total. It cannot
                # contribute to the count of measured routes, including mixed hits.
                measured = selected.get(pin.grace_id)
                selected[pin.grace_id] = NamedGracePin(
                    **(measured or pin).model_dump(), named_only=measured is None, named_references=links,
                )
    return tuple(selected.values())


class WorldGracePinReader:
    """Project only the same explicit members as the searchable grace groups."""

    def __init__(self) -> None:
        self._lock = Lock()
        self._owner: tuple | None = None
        self._rows: tuple[MapRoute, ...] | list[MapRoute] | None = None
        self._pins: dict[str, WorldGracePin] = {}

    def read(
        self, catalog: CatalogService, repo: DetailReadOnlyRepository, reader: MapReader, *,
        query: MapQuery, grace_id: str | None = None, within_m: int | None = None, item_q: str | None = None,
    ) -> WorldGracePins:
        if within_m is not None and (not grace_id or type(within_m) is not int or not 1 <= within_m <= 10000):
            raise ValueError("invalid grace radius")
        snapshot = _snapshot(catalog, repo)
        source = world_grace_snapshot(repo)
        if source is None or not (refs := world_graces(repo)):
            raise ValueError("missing grace locations")
        rows = reader._candidates(catalog, repo, {})
        owner = (catalog, repo, snapshot, source, refs, _visibility(catalog, refs),
                 tuple(catalog._member_dlc.get(ref.member_id) for ref in refs))
        with self._lock:
            if self._rows is not rows or self._owner != owner:
                self._pins = _grace_index(catalog, refs, tuple(rows))
                self._rows, self._owner = rows, owner
            pins = self._pins
        selected = _grace_matches(catalog, reader, pins, query, grace_id, within_m, item_q, refs)
        items = tuple(sorted(selected, key=lambda p: (p.layer, p.y, p.x, p.grace_id)))
        if _snapshot(catalog, repo) != snapshot or world_grace_snapshot(repo) != source:
            raise ValueError("world grace edition changed")
        return WorldGracePins(build_id=repo.build_id, availability="available" if items else "empty",
                              total=len(items), items=items)
