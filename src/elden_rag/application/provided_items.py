"""Read exact provider-to-item acquisitions in groups of visible item articles."""
from __future__ import annotations

from collections import defaultdict
import re
from typing import Literal

from pydantic import Field

from elden_rag.application.catalog import CatalogService
from elden_rag.application.map_routes import ACQUISITION_PATTERN, ItemType, MapReader, MapRoute
from elden_rag.domain.p0 import StrictModel
from elden_rag.retrieval.pagination import CursorError, CursorMismatch, filter_hash, paginate
from elden_rag.storage.detail_repository import DetailReadOnlyRepository
from elden_rag.storage.provided_items import (
    PROVIDER_TYPES, ProvidedBinding, ProvidedMethod, ProviderEvidence, vanilla_provided_items_available,
)


_ENTITY_ID = re.compile(r"er:[a-z0-9_]+:[A-Za-z0-9._:-]+")


class UnknownProvider(LookupError):
    pass


class ProvidedAcquisition(StrictModel):
    acquisition_id: str
    member_id: str
    source_member_id: str
    method: ProvidedMethod
    has_conditions: bool | None
    location: str | None
    location_zh: str | None


class ProvidedItem(StrictModel):
    entity_id: str
    name: str
    name_en: str | None
    entity_type: ItemType
    acquisitions: tuple[ProvidedAcquisition, ...]


class ProvidedItems(StrictModel):
    dataset_id: str
    build_id: str
    entity_id: str
    availability: Literal["available", "empty", "no_data", "not_applicable"]
    total: int = 0
    record_total: int = 0
    methods: dict[ProvidedMethod, int] = Field(default_factory=dict)
    next_cursor: str | None = None
    items: tuple[ProvidedItem, ...] = ()


def _label(value: str | None) -> str | None:
    return value if value and "<" not in value and ">" not in value else None


def _matches(
    catalog: CatalogService, requested: str, provider: str, route: MapRoute, row: ProvidedBinding,
) -> bool:
    source = row.source_member_id
    kinds = catalog.article_types.get(provider, ())
    if row.source_type == "npc":
        eligible = bool({"npc", "other_npc", "character"} & set(kinds))
    else:
        eligible = row.source_type in kinds
    return bool(
        eligible and (requested == provider or requested == source)
        and catalog.article_for_member(source) == provider == route.source_entity_id
        and source in catalog.member_ids.get(provider, ())
        and row.member_id == route.member_id and row.method == route.method
        and row.item_type == route.entity_type
        and catalog.article_for_member(row.member_id) == route.entity_id
        and catalog.article_types.get(route.entity_id) == [row.item_type]
        and row.member_id in catalog.member_ids.get(route.entity_id, ())
        and _label(route.name)
        and all(len(key) <= 256 and _ENTITY_ID.fullmatch(key) for key in (source, row.member_id, route.entity_id))
    )


def read_provided_items(
    catalog: CatalogService, repository: DetailReadOnlyRepository, reader: MapReader | None, evidence: ProviderEvidence,
    *, dataset_id: str, entity_id: str, permitted: bool, method: ProvidedMethod | None,
    limit: int, cursor: str | None,
) -> ProvidedItems:
    context = dict(dataset_id=dataset_id, build_id=repository.build_id, entity_id=entity_id)
    if (not permitted or dataset_id != "eldenring" or catalog.repository is not repository
            or catalog.build_id != repository.build_id or not vanilla_provided_items_available(repository)
            or reader is None or not callable(getattr(reader, "by_provider", None))):
        return ProvidedItems(**context, availability="no_data")
    provider = catalog.article_for_member(entity_id)
    if not provider:
        raise UnknownProvider()
    kinds = catalog.article_types.get(provider, ())
    if not kinds or not set(kinds) <= {"character", "npc", "other_npc", "boss", "creature"}:
        return ProvidedItems(**context, availability="not_applicable")

    routes = {}
    for route in reader.by_provider(catalog, repository, entity_id=provider):
        aid = route.acquisition_id
        if (not aid or not re.fullmatch(ACQUISITION_PATTERN, aid) or route.method not in PROVIDER_TYPES
                or route.source_kind != "acquisition" or route.evidence_scope != "member" or not route.member_id
                or route.source_entity_id != provider):
            continue
        if aid in routes:
            raise ValueError("ambiguous acquisition identity")
        routes[aid] = route

    groups: dict[str, list[ProvidedAcquisition]] = defaultdict(list)
    facets: dict[ProvidedMethod, set[str]] = defaultdict(set)
    for aid, row in evidence.bindings(repository, set(routes)).items():
        route = routes[aid]
        if not _matches(catalog, entity_id, provider, route, row):
            continue
        facets[row.method].add(route.entity_id)
        if method is None or method == row.method:
            groups[route.entity_id].append(ProvidedAcquisition(
                acquisition_id=aid, member_id=row.member_id, source_member_id=row.source_member_id,
                method=row.method, has_conditions=route.has_conditions,
                location=_label(route.location), location_zh=_label(route.location_zh),
            ))

    visible_ids = sorted((key, row.acquisition_id) for key, rows in groups.items() for row in rows)
    digest = filter_hash((dataset_id, repository.manifest["database_sha256"], provider, entity_id, method, visible_ids))
    try:
        page = paginate(groups, key=lambda key: (key,), limit=limit, cursor=cursor, build_id=repository.build_id,
                        group="provided-items", filter_hash_value=digest)
    except (OverflowError, RecursionError) as exc:
        raise CursorError("invalid provided-items cursor") from exc
    if cursor and (not page.position or not page.items):
        raise CursorMismatch("cursor does not continue a visible page")
    items = []
    for article in page.items:
        records = sorted(groups[article], key=lambda r: (r.method, r.source_member_id, r.member_id, r.acquisition_id))
        visible = routes[records[0].acquisition_id]
        items.append(ProvidedItem(
            entity_id=article, name=visible.name, name_en=_label(visible.name_en),
            entity_type=visible.entity_type, acquisitions=tuple(records),
        ))
    return ProvidedItems(
        **context, availability="available" if items else "empty", total=page.total,
        record_total=sum(map(len, groups.values())), methods={key: len(ids) for key, ids in facets.items()},
        next_cursor=page.next_cursor, items=tuple(items),
    )
