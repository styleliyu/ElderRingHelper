"""One local index for recorded acquisition rows and independent named-place clues."""
from __future__ import annotations

from collections import Counter, defaultdict
from collections.abc import Callable, Iterable
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from functools import cache
import hashlib
import json
import re
from threading import Lock
from types import SimpleNamespace
from typing import Literal, get_args
from unicodedata import normalize

from pydantic import Field

from elden_rag.application.catalog import CatalogService
from elden_rag.application.catalog_builder import REGION_ALIASES
from elden_rag.application.entry_detail_service import EntryDetailService
from elden_rag.application.location_disambiguation import _ID_PREFIX4_REGIONS, _REGION_ZH_TO_EN
from elden_rag.application.map_loot import LootView, matches_loot
from elden_rag.application.shop_offers import shop_counterparts
from elden_rag.domain.acquisition import sanitize_acquisition_fields, sanitize_public_location
from elden_rag.domain.p0 import StrictModel
from elden_rag.retrieval.pagination import CursorError, decode_cursor, filter_hash, paginate
from elden_rag.storage.acquisition_labels import localized_clue
from elden_rag.storage.detail_repository import DetailReadOnlyRepository
from elden_rag.storage.local_repairs import active_repairs, dialogue_grant, npc_drop, repair_revision
from elden_rag.storage.map_grace_snapshot import snapshot_identity
from elden_rag.storage.map_graces import grace_evidence
from elden_rag.storage.map_routes import (
    PlaceEvidence, RouteNames, acquisition_evidence, flat_source_key, place_evidence, route_acquisitions,
    vanilla_routes_available,
)
from elden_rag.storage.mod_map_routes import mod_guides, mod_pair_available
from elden_rag.storage.repository import ReadOnlyRepository


Method = Literal["pickup", "chest", "merchant", "enemy_drop", "boss_reward", "quest_reward",
                 "crafting", "remembrance_exchange", "starting_equipment", "unknown"]
RouteMethod = Method | Literal["author_guide"]
_METHODS = get_args(Method)
ACQUISITION_PATTERN = r"^[A-Za-z0-9._:-]{1,192}$"
ItemType = Literal[
    "weapon", "shield", "ammo", "armor", "talisman", "ash_of_war", "sorcery", "incantation",
    "spirit_ash", "material", "consumable", "item",
]
_ITEMS = frozenset(get_args(ItemType))
ItemScope = Literal["base", "dlc", "unknown"]
ScopeFilter = Literal["all", "base", "dlc", "unknown"]
GroupBy = Literal["article"]
OfferView = Literal["distinct"]
MAX_REGIONS = 40
MAX_REGION_LENGTH = 96
_UNSAFE = re.compile(
    r"(?i)(?:[a-z]:[\\/]|\\|://|file:|data:image|(?:^|\s)/\S|/(?:home|users|tmp|var)/"
    r"|(?:api[_-]?key|token|password|secret)\s*[:=])"
)
_BARE_TILE = re.compile(
    r"(?:treasure · )?m\d{2}(?:_\d{2}){1,3}(?:\s*\((?:region unconfirmed|\d+)\))*", re.IGNORECASE,
)
_UNCERTAIN = re.compile(r"\s*\(region unconfirmed\)\s*$", re.IGNORECASE)
_AT_PLACE = re.compile(r"(from|defeat) (.+?) at (.+)", re.IGNORECASE)
_MERCHANT_TITLE = re.compile(r"\b(?:nomadic|hermit|isolated) merchant\b", re.IGNORECASE)


class UnknownMapEntry(LookupError):
    pass


class InvalidMapRegions(ValueError):
    pass


class GraceIdentity(StrictModel):
    id: str
    name: str
    name_en: str | None
    entity_id: str | None
    identity: Literal["entity", "text"]


class GraceReference(GraceIdentity):
    """Straight-line references for one acquisition, never a target or a travel distance."""

    source: Literal["nearest_grace", "recorded_location"]
    distances_m: tuple[int, ...] = Field(min_length=1)


class MapRoute(StrictModel):
    route_id: str
    acquisition_id: str | None
    entity_id: str
    member_id: str | None
    name: str
    name_en: str | None
    entity_type: ItemType
    scope: ItemScope
    method: RouteMethod
    source_kind: Literal["acquisition", "place_link"]
    evidence_scope: Literal["member", "article"]
    region: str | None = None
    region_zh: str | None = None
    region_id: str | None = None
    region_status: Literal["derived", "unconfirmed", "recorded", "missing"] = "missing"
    location: str | None = None
    location_zh: str | None = None
    place_id: str | None = None
    source_entity_id: str | None = None
    has_conditions: bool | None = None
    via_dialogue: bool = Field(default=False, exclude_if=lambda value: not value)
    via_npc: bool = Field(default=False, exclude_if=lambda value: not value)
    precision: Literal["place", "text", "region", "unknown"]
    grace_refs: tuple[GraceReference, ...] = ()
    guide_source: Literal["in_game_guide", "author_guide"] | None = None
    guide_hint_zh: str | None = None
    # The located record can cover its counterpart. The bare record remains independent.
    unlocated_offer: str | None = Field(default=None, exclude=True, repr=False)


class MapCounts(StrictModel):
    """Both facets count matching clues before pagination, including within a single place."""

    entity_types: dict[ItemType, int] = Field(default_factory=dict)
    scopes: dict[ItemScope, int] = Field(default_factory=dict)


class MapPlace(MapCounts):
    id: str
    name: str
    name_en: str | None
    region: str | None
    region_zh: str | None
    region_id: str | None
    total: int
    article_total: int
    methods: dict[str, int]


class MapRegion(StrictModel):
    id: str
    name: str
    total: int


class TextLocation(StrictModel):
    """An exact spelling in the current guide, with no geographical identity."""

    name: str
    total: int
    article_total: int


class MapPage(MapCounts):
    dataset_id: str
    build_id: str
    availability: Literal["available", "empty", "no_data"]
    total: int = 0
    next_cursor: str | None = None
    marker_status: Literal["no_verified_positions", "verified_subset"] = "no_verified_positions"


class MapRoutes(MapPage):
    items: tuple[MapRoute, ...] = ()
    article_total: int = 0
    article_route_totals: dict[str, int] | None = None
    methods: dict[str, int] = Field(default_factory=dict)
    regions: tuple[MapRegion, ...] = ()
    text_locations: tuple[TextLocation, ...] = ()


class MapPlaces(MapPage):
    items: tuple[MapPlace, ...] = ()
    route_total: int = 0


class GraceGroup(GraceIdentity, MapCounts):
    total: int
    article_total: int
    methods: dict[Method, int]
    distance_min_m: int
    distance_max_m: int
    distance_total: int


class MapGraces(MapPage):
    items: tuple[GraceGroup, ...] = ()
    route_total: int = 0
    article_total: int = 0


@dataclass(frozen=True, slots=True)
class MapQuery:
    method: RouteMethod | None = None
    entity_type: ItemType | None = None
    scope: ScopeFilter = "all"
    region: str | None = None
    location: str | None = None
    entity_id: str | None = None
    place_id: str | None = None
    route_id: str | None = None
    acquisition_id: str | None = None
    q: str | None = None
    regions: tuple[str, ...] | None = None
    loot: LootView = "all"

    def __post_init__(self) -> None:
        ids = self.regions
        if ids is None:
            return
        if (self.region is not None or not isinstance(ids, tuple) or not 2 <= len(ids) <= MAX_REGIONS
                or any(not isinstance(key, str) or not key or len(key) > MAX_REGION_LENGTH
                       or not key.isprintable() or key != key.strip() or "|" in key for key in ids)
                or len(set(ids)) != len(ids)):
            raise InvalidMapRegions("invalid region selection")


def _normal(text: str | None) -> str:
    return " ".join(normalize("NFKC", text or "").casefold().split())


_REGION_KEYS = {_normal(k): v for k, v in REGION_ALIASES.items()}


def _region(value: str | None) -> str | None:
    return _REGION_KEYS.get(_normal(value), value)


def _text(value: str | None, *, maximum: int = 512) -> str | None:
    text = sanitize_public_location(value)
    if (not text or _normal(text) in {"unknown", "unmapped", "[redacted]"} or _UNSAFE.search(text)
            or len(text) > maximum or not text.isprintable()):
        return None
    return text


def _kind(catalog: CatalogService, eid: str | None) -> str | None:
    kinds = catalog.article_types.get(eid, ())
    return kinds[0] if len(kinds) == 1 else None


def _article_scope(catalog: CatalogService, article: str) -> ItemScope:
    # The catalog's scope_flags union every member. The map classifies the displayed article once.
    flag = catalog._member_dlc.get(article)
    if type(flag) not in (int, bool) or flag not in (0, 1):
        return "unknown"
    return "dlc" if flag else "base"


def _item(catalog: CatalogService, member: str) -> dict | None:
    article = catalog.article_for_member(member)
    kind = _kind(catalog, article)
    if not article or kind not in _ITEMS or not (name := _text(catalog.article_names[article])):
        return None
    return dict(entity_id=article, name=name, name_en=_text(catalog.article_names_en.get(article)),
                entity_type=kind, scope=_article_scope(catalog, article))


def _counts(rows: list[MapRoute]) -> dict[str, dict[str, int]]:
    return {
        "entity_types": dict(Counter(row.entity_type for row in rows)),
        "scopes": dict(Counter(row.scope for row in rows)),
    }


def _extra_clue(names: RouteNames, description: str) -> str | None:
    """Translate only explicit actions and landmarks. No join key is inferred from text."""
    if description.casefold() == "ruins cellar":
        return "废墟地下室"
    for prefix, template in (("treasure · ", "{place}的宝物"), ("corpse near ", "{place}附近的遗体")):
        if description.casefold().startswith(prefix):
            place = names.unique_label(description[len(prefix):], "location")
            return template.format(place=place) if place else None
    if match := _AT_PLACE.fullmatch(description):
        action, subject, landmark = match.groups()
        actor = names.actor_label(subject)
        place = names.unique_label(landmark, "location")
        if not place and landmark.lower().startswith("the "):
            place = names.unique_label(landmark[4:], "location")
        if actor and place:
            return f"在{place}从{actor}处获得" if action.lower() == "from" else f"在{place}击败{actor}"
    return None


@dataclass(frozen=True, slots=True)
class _Clue:
    region: str | None
    region_zh: str | None
    location: str | None
    location_zh: str | None
    acquisition_type: Method
    source_entity_id: str | None
    archipelago: bool
    has_conditions: bool


def _location(
    record: _Clue, names: RouteNames, catalog: CatalogService, clean: Callable[..., str | None],
) -> tuple[str | None, str | None]:
    location = clean(record.location, maximum=4096)
    if not location:
        return None, None
    localized = clean(record.location_zh)
    if not record.archipelago:
        return location, localized
    # A region :: product header can survive the removal of a conflicting place.
    # A product or an internal tile alone supplies no player-readable location.
    _, header, body = location.partition(" :: ")
    _, separator, detail = body.partition(" - ") if header else ("", "", location)
    if header and not separator:
        product = re.sub(r"^\[[^\]]+\]\s*", "", _UNCERTAIN.sub("", body))
        kinds = names.kinds(product)
        if kinds and kinds <= _ITEMS and sanitize_public_location(record.region):
            return None, None
        return location, localized
    description = _UNCERTAIN.sub("", detail).strip()
    if _BARE_TILE.fullmatch(description):
        return None, None
    if not localized and record.acquisition_type in ("pickup", "chest"):
        localized = _extra_clue(names, description)
        if localized and _UNCERTAIN.search(detail):
            localized += "（区域待确认）"
    if (localized and record.acquisition_type == "merchant" and not record.source_entity_id
            and _MERCHANT_TITLE.search(description)):
        full = names.unique_label("Nomadic Merchant", "creature")
        short = catalog.faction_labels.get("nomadic")
        if full and short and "nomadic merchant" in description.casefold():
            localized = localized.replace(full, short)
        localized += "（具体商人待确认）"
    return clean(detail, maximum=4096), clean(localized)


def _grace_titles(member: str | None, name: str, english: str | None) -> tuple[str, str | None]:
    """Qualify the verified member only. A same-name text group has no known capital phase."""
    if not member:
        return name, english
    if match := re.fullmatch(r"er:place:(1100|1105)\d{2}", member):
        region, qualifier = _ID_PREFIX4_REGIONS[match[1]]
        name = f"{name}（{region}）"
    else:
        qualifier = _REGION_ZH_TO_EN.get(name.rpartition("（")[2].removesuffix("）"))
    if english and qualifier:
        english = f"{english} ({qualifier})"
    return name, english


class _RouteDetail(EntryDetailService):
    """Project only the map fields, using the detail service's localization and condition rules."""

    def __init__(self, names: RouteNames) -> None:
        super().__init__(SimpleNamespace(repository=names))
        self._archipelago: dict[tuple, bool] = {}

    def _has_archipelago(self, row: dict) -> bool:
        key = flat_source_key(row["source_refs"])
        if key is not None and key in self._archipelago:
            return self._archipelago[key]
        result = any(ref.source_id == "er_archipelago_locations" for ref in self._sources_for_rows((row,)))
        if key is not None:
            self._archipelago[key] = result
        return result

    def _has_conditions(self, row: dict) -> bool:
        if self._safe_text(row.get("earliest_stage")):
            return True
        if row.get("requirements") is None and row.get("prerequisites") is None:
            return False
        fields = sanitize_acquisition_fields({
            "requirements": self._structured_value(row, "requirements"),
            "prerequisites": self._sequence_value(row, "prerequisites"),
        })
        return bool(fields["requirements"] or fields["prerequisites"])

    def clue(self, row: dict) -> _Clue:
        region, location = self._acquisition_place(row)
        return _Clue(
            region=region, region_zh=self._region_zh(region), location=location, location_zh=self._location_zh(location),
            acquisition_type=row["acquisition_type"],
            source_entity_id=self._safe_text(row.get("source_entity_id") or row.get("source_entity")),
            archipelago=self._has_archipelago(row), has_conditions=self._has_conditions(row),
        )


def _acquisition_key(binding: tuple[str, ...]) -> Callable[[str], str]:
    """Share the canonical filter_hash prefix. Only ACQUISITION_PATTERN IDs can reach this encoder."""
    header = json.dumps((*binding, "acquisition"), ensure_ascii=False, separators=(",", ":"))
    prefix = hashlib.sha256((header[:-1] + ',"').encode("utf-8"))

    def encode(raw_id: str) -> str:
        digest = prefix.copy()
        digest.update(raw_id.encode("ascii"))
        digest.update(b'"]')
        return digest.hexdigest()

    return encode


def _project(catalog: CatalogService, repo: DetailReadOnlyRepository) -> tuple[MapRoute, ...]:
    names = RouteNames(repo, catalog.article_for_member)
    acquisitions = route_acquisitions(repo)
    if not isinstance(repo, DetailReadOnlyRepository):
        return _project_rows(catalog, repo, names, acquisitions, lambda: place_evidence(repo))
    # Finish the cursor first. The read-only vanilla connection can then extract geography
    # in SQLite while this thread localizes the acquisition fields already in memory.
    records = list(acquisitions)
    with ThreadPoolExecutor(max_workers=1, thread_name_prefix="map-geography") as pool:
        places = pool.submit(tuple, place_evidence(repo))
        return _project_rows(catalog, repo, names, records, places.result)


def _project_rows(
    catalog: CatalogService, repo: DetailReadOnlyRepository, names: RouteNames, acquisitions: Iterable[dict],
    places: Callable[[], Iterable[PlaceEvidence]],
) -> tuple[MapRoute, ...]:
    routes: dict[str, MapRoute] = {}
    eligible: list[dict] = []
    eligible_keys: dict[str, str] = {}
    offers: list[dict] = []
    binding = ("map-routes-v1", "eldenring", repo.build_id, repo.manifest["database_sha256"])
    acquisition_key = _acquisition_key(binding)
    detail = _RouteDetail(names)
    clean = cache(_text)

    @cache
    def item_for(member: str) -> dict | None:
        return _item(catalog, member)

    excluded = getattr(repo, "excluded_acquisition_ids", ())
    repairs = active_repairs(repo)
    for row in acquisitions:
        item = item_for(row["entity_id"])
        method = row.get("acquisition_type")
        raw_id = row.get("acquisition_id")
        if (not item or method not in _METHODS or not acquisition_evidence(row)
                or row.get("build_id") != repo.build_id or not isinstance(raw_id, str)
                or raw_id in excluded or not re.fullmatch(ACQUISITION_PATTERN, raw_id) or _UNSAFE.search(raw_id)):
            continue
        if method == "merchant":
            offers.append(row)
        record = detail.clue(row)
        region = _region(clean(record.region, maximum=MAX_REGION_LENGTH))
        region_zh = catalog.region_labels.get(region) or record.region_zh
        if region == "Ashen Capital" and not region_zh:
            # The local place index has the full post-change name, distinct from Royal Capital.
            region_zh = names.unique_label("Leyndell, Ashen Capital", "location")
        location, location_zh = _location(record, names, catalog, clean)
        reviewed_menu = method == "merchant" and repairs is not None and repairs.merchant_updates.get(raw_id) == row
        if repairs and location and not location_zh:
            if method == "merchant" and (seller := repairs.seller_for_label(row)):
                location_zh = clean(detail._menu_location_zh(seller))
            else:
                location_zh = clean(localized_clue(repairs.location_labels, row))
        provider = catalog.article_for_member(record.source_entity_id or "")
        conditions = record.has_conditions
        if not (region or location or provider or conditions or method in {"crafting", "starting_equipment"}
                or reviewed_menu):
            continue
        derived = row.get("verification_status") == "verified_item_id_with_derived_region"
        key = acquisition_key(raw_id)
        if key in routes:
            raise ValueError("ambiguous acquisition identity")
        routes[key] = MapRoute(
            **item, route_id=key, acquisition_id=raw_id, member_id=row["entity_id"], method=method,
            source_kind="acquisition", evidence_scope="member", region=region,
            region_zh=clean(region_zh) if region else None,
            region_status=("derived" if derived else "unconfirmed") if region else "missing",
            location=location, location_zh=location_zh if location else None,
            source_entity_id=provider, has_conditions=conditions or None,
            via_dialogue=dialogue_grant(repo, row),
            via_npc=npc_drop(repo, row),
            precision="text" if location else "region" if region else "unknown",
        )
        # A reassigned reward has an area or a text clue only. Its shared flag
        # cannot attest a grace measurement for a different member.
        if repairs is not None and raw_id in repairs.by_id:
            continue
        measured_text = str(row.get("location") or "").startswith("距赐福")
        corrected_drop = method == "enemy_drop" and repairs is not None and repairs.method_updates.get(raw_id) == row
        if ((measured_text and row.get("location") == location)
                or (not measured_text and (method in ("pickup", "chest") or corrected_drop) and row.get("source_flag_id"))):
            eligible.append(row)
            eligible_keys[raw_id] = key

    for bare, located in shop_counterparts(offers).items():
        key = acquisition_key(bare)
        route = routes.get(acquisition_key(located))
        if key in routes and route and (route.region or route.location):
            routes[route.route_id] = route.model_copy(update={"unlocated_offer": key})

    def visible_place(member: str) -> str | None:
        article = catalog.article_for_member(member)
        if article and _kind(catalog, article) == "location":
            return clean(catalog.article_names.get(article))
        return None

    @cache
    def identity(member: str | None, name: str, english: str | None) -> dict:
        title, title_en = _grace_titles(member, name, english)
        return dict(id=filter_hash(("map-grace-v1", *binding, member, name)), entity_id=member,
                    name=title, name_en=title_en, identity="entity" if member else "text")

    geography = places()
    for raw_id, references in grace_evidence(repo, eligible, visible_place).items():
        key = eligible_keys[raw_id]
        refs = tuple(GraceReference(
            **identity(ref.entity_id, ref.name, ref.name_en), source=ref.source, distances_m=ref.distances_m,
        ) for ref in references)
        routes[key] = routes[key].model_copy(update={"grace_refs": refs})
    # location_graph copies the canonical section onto every alias. Only the primary
    # section attests an article-level edge, never a particular member or acquisition.
    parents: dict[str, set[str]] = defaultdict(set)
    links = []
    for edge in geography:
        if edge.member != catalog.article_for_member(edge.member):
            continue
        place = catalog.article_for_member(edge.place)
        if _kind(catalog, place) != "location" or place == edge.member:
            continue
        if edge.relation == "region":
            if _kind(catalog, edge.member) == "location":
                parents[edge.member].add(place)
        elif item := item_for(edge.member):
            links.append((item, place, edge.method))
    for item, place, method in links:
        if not (name := clean(catalog.article_names[place])):
            continue
        parent = next(iter(parents[place])) if len(parents[place]) == 1 else None
        region_zh = clean(catalog.article_names.get(parent))
        region = _region(clean(catalog.article_names_en.get(parent)) or region_zh)
        key = filter_hash((*binding, "place_link", item["entity_id"], place, method))
        routes[key] = MapRoute(
            **item, route_id=key, acquisition_id=None, member_id=None, method=method, source_kind="place_link",
            evidence_scope="article", place_id=place, location=clean(catalog.article_names_en.get(place)),
            location_zh=name, precision="place", region_id=parent, region=region, region_zh=region_zh,
            region_status="recorded" if region else "missing",
        )
    return tuple(routes.values())


def _mod_projection(catalog: CatalogService, detail: DetailReadOnlyRepository, search: ReadOnlyRepository,
                    dataset: str) -> tuple[MapRoute, ...]:
    route_key = _acquisition_key(("mod-guides-v1", dataset, detail.build_id, detail.manifest["database_sha256"]))
    result = []
    for guide in mod_guides(detail, search, dataset):
        item = _item(catalog, guide.member)
        if (not item or item["entity_id"] != guide.member
                or not re.fullmatch(ACQUISITION_PATTERN, guide.acquisition) or _UNSAFE.search(guide.acquisition)
                or _text(guide.hint, maximum=160) != guide.hint
                or _text(guide.location, maximum=160) != guide.location):
            continue
        # These guide rows attest neither a base/DLC partition nor additional gameplay conditions.
        item["scope"] = "unknown"
        result.append(MapRoute(
            **item, route_id=route_key(guide.acquisition), acquisition_id=guide.acquisition,
            member_id=guide.member, method=guide.method, source_kind="acquisition", evidence_scope="member",
            guide_source=guide.source, guide_hint_zh=guide.hint,
            location=guide.location, precision="text" if guide.location else "unknown",
        ))
    return tuple(result)


def _text_locations(rows: list[MapRoute]) -> tuple[TextLocation, ...]:
    labels: dict[str, list[str]] = defaultdict(list)
    for row in rows:
        if row.location:
            labels[row.location].append(row.entity_id)
    return tuple(TextLocation(name=name, total=len(owners), article_total=len(set(owners)))
                 for name, owners in sorted(labels.items()))


def _grace_index(
    selected: list[MapRoute], context: dict, page_args: dict,
) -> MapGraces:
    linked: dict[str, list[MapRoute]] = defaultdict(list)
    identity: dict[str, GraceReference] = {}
    distances: dict[str, list[int]] = defaultdict(list)
    for row in selected:
        for ref in row.grace_refs:
            identity[ref.id] = ref
            linked[ref.id].append(row)
            distances[ref.id].extend(ref.distances_m)
    # A single route can reference several graces. Count it once in the page facets.
    page = paginate(linked, key=lambda key: (_normal(identity[key].name), key), **page_args)
    items = []
    for key in page.items:
        group, rows, meters = identity[key], linked[key], distances[key]
        items.append(GraceGroup(
            **_counts(rows), id=key, name=group.name, name_en=group.name_en, identity=group.identity,
            entity_id=group.entity_id, total=len(rows), article_total=len({row.entity_id for row in rows}),
            methods=dict(Counter(row.method for row in rows)),
            distance_min_m=min(meters), distance_max_m=max(meters), distance_total=len(meters),
        ))
    return MapGraces(
        **context, **_counts(selected), availability="available" if selected else "empty", total=page.total,
        next_cursor=page.next_cursor, items=tuple(items), route_total=len(selected),
        article_total=len({row.entity_id for row in selected}),
    )


def _representatives(rows: list[MapRoute], *, near_grace: bool) -> list[MapRoute]:
    """Pick an existing route per article, including its member and evidence identity."""
    by_article: dict[str, list[MapRoute]] = defaultdict(list)
    for row in rows:
        by_article[row.entity_id].append(row)

    def preference(row: MapRoute) -> tuple:
        distance = min(row.grace_refs[0].distances_m) if near_grace else 0
        acquisition = row.source_kind == "acquisition" and bool(row.acquisition_id and row.member_id)
        return distance, not acquisition, not (row.location_zh or row.location), row.route_id

    return [min(group, key=preference) for group in by_article.values()]


def _within_radius(row: MapRoute, radius: int) -> MapRoute:
    """Trim individual measurements only for the returned page, leaving the cached facts intact."""
    if all(d <= radius for ref in row.grace_refs for d in ref.distances_m):
        return row
    refs = tuple(ref.model_copy(update={"distances_m": tuple(d for d in ref.distances_m if d <= radius)})
                 for ref in row.grace_refs)
    return row.model_copy(update={"grace_refs": refs})


class MapReader:
    """Per-application lazy projection. Access is checked before consulting the cached data."""

    def __init__(self) -> None:
        self._lock = Lock()
        self._owner: tuple | None = None
        self._rows: tuple[MapRoute, ...] = ()
        self._by_key: dict[tuple[str, str], list[MapRoute]] = {}
        self._mod_owner: tuple | None = None
        self._mod_rows: tuple[MapRoute, ...] = ()

    def _mod_candidates(self, catalog: CatalogService, detail: DetailReadOnlyRepository,
                        search: ReadOnlyRepository, dataset: str) -> tuple[MapRoute, ...]:
        owner = (catalog, detail, search, dataset, detail.build_id, detail.verified_database_identity,
                 search.build_id, search.verified_database_identity)
        with self._lock:
            if (self._mod_owner is None or self._mod_owner[0] is not catalog
                    or self._mod_owner[1] is not detail or self._mod_owner[2] is not search
                    or self._mod_owner[3:] != owner[3:]):
                rows = _mod_projection(catalog, detail, search, dataset)
                if not mod_pair_available(detail, search, dataset):
                    raise ValueError("Mod guide sources changed during projection")
                self._mod_owner, self._mod_rows = owner, rows
            return self._mod_rows

    def _candidates(self, catalog: CatalogService, repo: DetailReadOnlyRepository,
                    filters: dict[str, str | None], *,
                    route_ids: frozenset[str] | None = None) -> tuple[MapRoute, ...] | list[MapRoute]:
        plan = active_repairs(repo)
        owner = (catalog, repo, plan, repo.build_id, repo.manifest["database_sha256"], repo.verified_database_identity,
                 repair_revision(repo), snapshot_identity(repo))
        with self._lock:
            if (self._owner is None or self._owner[0] is not catalog or self._owner[1] is not repo
                    or self._owner[2] is not plan or self._owner[3:] != owner[3:]):
                rows = _project(catalog, repo)
                if active_repairs(repo) is not plan or repair_revision(repo) != owner[-2]:
                    raise ValueError("acquisition repairs changed during projection")
                if snapshot_identity(repo) != owner[-1]:
                    raise ValueError("grace reference sources changed during projection")
                by_key = defaultdict(list)
                for row in rows:
                    for key in ("route_id", "acquisition_id", "place_id", "entity_id", "source_entity_id"):
                        if value := getattr(row, key):
                            by_key[key, value].append(row)
                    for ref in row.grace_refs:
                        by_key["grace_id", ref.id].append(row)
                self._rows, self._by_key, self._owner = rows, by_key, owner
            if route_ids is not None:
                return [row for rid in sorted(route_ids) for row in self._by_key.get(("route_id", rid), ())]
            for key, value in filters.items():
                if value:
                    return self._by_key.get((key, value), ())
            return self._rows

    def by_provider(self, catalog: CatalogService, repo: DetailReadOnlyRepository, *,
                    entity_id: str) -> tuple[MapRoute, ...]:
        if (not entity_id or catalog.repository is not repo or catalog.build_id != repo.build_id
                or not vanilla_routes_available(repo)):
            return ()
        return tuple(self._candidates(catalog, repo, {"source_entity_id": entity_id}))

    def select(self, catalog: CatalogService, repo: DetailReadOnlyRepository, *,
               query: MapQuery, route_ids: frozenset[str]) -> tuple[MapRoute, ...]:
        """Intersect a pinned set of route IDs with the same filters as the text index."""
        if catalog.repository is not repo or catalog.build_id != repo.build_id or not vanilla_routes_available(repo):
            return ()
        return tuple(self._matching(catalog, repo, query, places=False, route_ids=route_ids))

    def _matching(self, catalog: CatalogService, repo: DetailReadOnlyRepository, query: MapQuery, *,
                  places: bool, route_ids: frozenset[str] | None = None,
                  grace_id: str | None = None, graces: bool = False,
                  within_m: int | None = None, mod_rows: tuple[MapRoute, ...] | None = None) -> list[MapRoute]:
        entity = catalog.article_for_member(query.entity_id) if query.entity_id else None
        place = catalog.article_for_member(query.place_id) if query.place_id else None
        if (query.entity_id and not entity) or (query.place_id and _kind(catalog, place) != "location"):
            raise UnknownMapEntry()
        region = _normal(_region(query.region) if mod_rows is None else query.region)
        # MapRegion.id is the exact facet key. region_id links a parent place
        # article and can be absent on acquisitions with a recorded region.
        regions = frozenset(query.regions) if query.regions is not None else None
        location, text = _normal(query.location), _normal(query.q)
        filters = {
            "route_id": query.route_id, "acquisition_id": query.acquisition_id,
            "place_id": place, "entity_id": entity, "grace_id": grace_id,
        }
        selected = []
        candidates = mod_rows if mod_rows is not None else self._candidates(catalog, repo, filters, route_ids=route_ids)
        for row in candidates:
            if ((regions is not None and row.region not in regions)
                    or (places and not row.place_id) or (query.method and row.method != query.method)
                    or (query.entity_type and row.entity_type != query.entity_type)
                    or (query.loot != "all" and not matches_loot(query.loot, row.entity_id, row.entity_type))
                    or (query.scope != "all" and row.scope != query.scope)
                    or (place and row.place_id != place) or (query.route_id and query.route_id != row.route_id)
                    or (query.acquisition_id and query.acquisition_id != row.acquisition_id)
                    or (entity and row.entity_id != entity)
                    or (entity != query.entity_id and row.member_id != query.entity_id)):
                continue
            if region and region not in {_normal(row.region), _normal(row.region_zh)}:
                continue
            if mod_rows is not None:
                if query.location is not None and query.location != row.location:
                    continue
            elif location and not any(location in _normal(v) for v in (row.location, row.location_zh)):
                continue
            if graces or grace_id:
                refs = tuple(ref for ref in row.grace_refs
                             if (not grace_id or ref.id == grace_id)
                             and (within_m is None or min(ref.distances_m) <= within_m)
                             and (not graces or not text or text in _normal(ref.name) or text in _normal(ref.name_en)))
                if not refs:
                    continue
                if len(refs) != len(row.grace_refs):
                    row = row.model_copy(update={"grace_refs": refs})
            if text and not graces:
                fields = (row.location, row.location_zh) if places else (
                    row.location, row.location_zh, row.name, row.name_en, row.region, row.region_zh, row.guide_hint_zh,
                )
                if not any(text in _normal(value) for value in fields):
                    continue
            selected.append(row)
        return selected

    def read(self, catalog: CatalogService, repo: DetailReadOnlyRepository, *, dataset_id: str,
             permitted: bool, query: MapQuery, places: bool, limit: int, cursor: str | None,
             graces: bool = False, grace_id: str | None = None, group_by: GroupBy | None = None,
             within_m: int | None = None, offers: OfferView | None = None,
             search_repo: ReadOnlyRepository | None = None) -> MapRoutes | MapPlaces | MapGraces:
        if offers is not None and (offers != "distinct" or places or graces or dataset_id != "eldenring"):
            raise ValueError("invalid shop offer view")
        if ((places or graces) and (group_by is not None or within_m is not None)
                or group_by not in (None, "article")
                or within_m is not None and (not grace_id or type(within_m) is not int or not 1 <= within_m <= 10000)):
            raise ValueError("invalid route grouping or grace radius")
        response = MapGraces if graces else MapPlaces if places else MapRoutes
        context = dict(dataset_id=dataset_id, build_id=repo.build_id)
        mod = dataset_id != "eldenring"
        if mod and query.loot != "all":
            raise ValueError("loot presets require the vanilla map")
        if (not permitted or catalog.repository is not repo or catalog.build_id != repo.build_id
                or (not mod and not vanilla_routes_available(repo))
                or (mod and (places or graces or grace_id or query.place_id
                             or not mod_pair_available(repo, search_repo, dataset_id)))):
            if group_by:
                return MapRoutes(**context, availability="no_data", article_route_totals={})
            return response(**context, availability="no_data")
        # A tuple keeps multi-region cursors separate from all single-region
        # aliases. Equivalent sets have the same binding regardless of UI order.
        region = tuple(sorted(query.regions)) if query.regions is not None else _normal(
            query.region if mod else _region(query.region))
        location, text = query.location if mod else _normal(query.location), _normal(query.q)
        group = "map-graces" if graces else "map-places" if places else "map-routes"
        snapshot = snapshot_identity(repo) if graces or grace_id else None
        revision = "" if mod else repair_revision(repo)
        if group_by:
            group = "map-route-articles"
        binding = (
            dataset_id, repo.manifest["database_sha256"], query.method, query.entity_id, query.place_id,
            query.route_id, query.acquisition_id, query.entity_type, query.scope, region, location, text,
            grace_id, snapshot,
        )
        if revision:
            binding += (("acquisition_repairs", revision),)
        if offers:
            binding += (("shop-offers-v1", offers),)
        if query.loot != "all":
            binding += (("map-loot-v1", query.loot),)
        if mod:
            assert search_repo is not None
            binding += (("mod-guides-v1", search_repo.build_id, search_repo.manifest["database_sha256"]),)
        digest = filter_hash((*binding, within_m) if within_m is not None else binding)
        if cursor is not None:
            try:
                decode_cursor(cursor, expected_build_id=repo.build_id, expected_filter_hash=digest, expected_group=group)
            except (OverflowError, RecursionError) as exc:
                raise CursorError("invalid map cursor") from exc
        mod_rows = self._mod_candidates(catalog, repo, search_repo, dataset_id) if mod else None
        selected = self._matching(catalog, repo, query, places=places, graces=graces, grace_id=grace_id,
                                  within_m=within_m, mod_rows=mod_rows)
        if offers:
            covered = {row.unlocated_offer for row in selected if row.unlocated_offer}
            selected = [row for row in selected if row.route_id not in covered]
        if not mod and repair_revision(repo) != revision:
            raise ValueError("acquisition repairs changed during query")
        if (graces or grace_id) and snapshot_identity(repo) != snapshot:
            raise ValueError("grace reference sources changed during query")
        page_args = dict(limit=limit, cursor=cursor, build_id=repo.build_id, group=group, filter_hash_value=digest)
        if graces:
            return _grace_index(selected, context, page_args)
        availability = "available" if selected else "empty"
        if places:
            linked = defaultdict(list)
            for row in selected:
                linked[row.place_id].append(row)
            page = paginate(linked, key=lambda key: (key,), **page_args)
            return MapPlaces(**context, **_counts(selected), availability=availability, total=page.total,
                             route_total=len(selected), next_cursor=page.next_cursor,
                             items=tuple(MapPlace(
                                 **_counts(linked[key]),
                                 id=key, name=linked[key][0].location_zh, name_en=linked[key][0].location,
                                 region=linked[key][0].region, region_zh=linked[key][0].region_zh,
                                 region_id=linked[key][0].region_id,
                                 total=len(linked[key]), article_total=len({r.entity_id for r in linked[key]}),
                                 methods=dict(Counter(r.method for r in linked[key])),
                             ) for key in page.items))
        def rank(row: MapRoute) -> tuple:
            order = (row.entity_id, row.route_id)
            return (min(row.grace_refs[0].distances_m), *order) if grace_id else order

        articles = Counter(row.entity_id for row in selected)
        visible = _representatives(selected, near_grace=bool(grace_id)) if group_by else selected
        page = paginate(visible, key=rank, **page_args)
        items = page.items if within_m is None else tuple(_within_radius(row, within_m) for row in page.items)
        counts = Counter(r.region for r in selected if r.region)
        labels = {r.region: r.region_zh for r in selected if r.region_zh}
        return MapRoutes(
            **context, **_counts(selected), availability=availability, total=len(selected),
            next_cursor=page.next_cursor, items=items, article_total=len(articles),
            article_route_totals={row.entity_id: articles[row.entity_id] for row in page.items} if group_by else None,
            methods=dict(Counter(r.method for r in selected)),
            text_locations=_text_locations(selected) if mod else (),
            regions=tuple(MapRegion(id=key, name=labels.get(key) or key, total=count)
                          for key, count in sorted(counts.items())),
        )
