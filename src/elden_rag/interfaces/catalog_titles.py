"""Search published catalogue names without relying on any private full-text index."""
from __future__ import annotations

from collections import Counter
from collections.abc import Iterable, Mapping
from typing import TYPE_CHECKING, Any

from elden_rag.application.catalog import CatalogFilters, CatalogQuery, CatalogService
from elden_rag.application.entry_chapters import displayable_record
from elden_rag.application.search_facets import _shared_catalog, search_catalog_members, search_facets
from elden_rag.domain.equipment import NumericPredicate
from elden_rag.domain.scope import ScopeCapability, ScopeResolution
from elden_rag.domain.search import API_SCHEMA_VERSION
from elden_rag.retrieval.base import SearchRequest, content_scope_allows, normalize_query
from elden_rag.retrieval.described_places import PlaceDescription
from elden_rag.retrieval.described_spirits import describes_summon, summon_acquisition, war_summon, war_title_matches
from elden_rag.retrieval.pagination import filter_hash, paginate

from .catalog_counts import public_catalog_counts
from .player_search import PlayerSearchGroup, PlayerSearchResponse, PlayerSearchResult
from .public_read import GAME_DATASETS
from .seo_urls import listed_article

if TYPE_CHECKING:
    from elden_rag.application.search_service import SearchService
    from elden_rag.retrieval.base import StatContext
    from .search_routes import SearchBody


def _unsupported(filters: CatalogFilters) -> bool:
    return bool(filters.model_dump(include=set(CatalogFilters.model_fields), exclude_defaults=True))


def _titles(
    catalog: CatalogService, query: str, *, all_terms: bool, sort: str = "name_asc",
    exact_names: tuple[str, ...] = (),
) -> list[tuple[int, dict[str, Any]]]:
    exact = {normalize_query(name) for name in exact_names}
    key = normalize_query(query)
    terms = key.split() if all_terms else [key]
    matches = []
    for row in catalog.names_for_browse(sort):
        if not displayable_record(row) or listed_article(catalog, row["id"]) != row["id"]:
            continue
        names = [normalize_query(name) for name in (row["name"], row["name_en"]) if name]
        if exact and exact.isdisjoint(names):
            continue
        if not all(any(term in name for name in names) for term in terms):
            continue
        rank = 0 if key in names else 1 if any(name.startswith(key) for name in names) else 2
        matches.append((rank, row))
    return matches


def _selected(row: dict[str, Any], types: list[str]) -> bool:
    return not types or any(
        kind in types or (kind == "other_npc" and "npc" in types) for kind in row["types"]
    )


def _facets(rows: list[tuple[int, dict[str, Any]]]) -> dict[str, list[dict[str, Any]]]:
    counts = Counter(kind for _, row in rows for kind in row["types"])
    return {"types": [{"value": kind, "count": count} for kind, count in sorted(counts.items())]}


def title_terms_only(dataset_id: str, request: CatalogQuery | SearchBody) -> bool:
    return dataset_id in GAME_DATASETS and request.require_all_terms and bool(request.query.strip())


def _needs_private_index(request: CatalogFilters, *, numbers: bool = False) -> bool:
    return bool(request.weapon_types or request.armor_slots or request.effects or request.numeric_conditions and not numbers)


def _numeric_titles(
    catalog: CatalogService, request: CatalogQuery, ids: frozenset[str],
    service: SearchService | None, *, stat_context: StatContext = "any",
) -> frozenset[str]:
    """Apply the public search reader's stats to named main entries, never to a folded sibling."""
    if not ids or not request.numeric_conditions:
        return ids
    if service is None or not request.query.strip():
        return frozenset()
    reader = service.repository
    if (reader is None or reader is catalog.repository or not isinstance(getattr(catalog.repository, "manifest", None), Mapping)
            or not _shared_catalog(catalog, public=True, repository=reader)):
        return frozenset()
    structured = service.retrievers.get("structured")
    if getattr(structured, "repository", None) is not reader:
        return frozenset()
    query = SearchRequest(
        request.query, allowed_entity_ids=ids, allow_local_descriptions=False, automatic_conditions=False,
        content_scope=request.scope, stat_context=stat_context,
        numeric_conditions=tuple(NumericPredicate(**row.model_dump()) for row in request.numeric_conditions),
    )
    return ids.intersection(structured.matching_configurations(query, ()))


def public_game_members(catalog: CatalogService, request: CatalogQuery) -> frozenset[str]:
    """Filter members after text has been matched separately on visible names or media."""
    if request.query.strip():
        raise ValueError("请先按公开名称匹配关键词。")
    if _shared_catalog(catalog, public=True, repository=None) and _needs_private_index(request):
        return frozenset()
    return frozenset(
        member for member in search_catalog_members(catalog, request, public=True)
        if listed_article(catalog, member) is not None
    )


def _browse_names(
    catalog: CatalogService, request: CatalogQuery,
) -> tuple[frozenset[str], dict[str, str | None]]:
    aliases: dict[str, str | None] = {}
    ids: Iterable[str]
    if request.require_all_terms and request.query.strip():
        return frozenset(row["id"] for _, row in _titles(catalog, request.query, all_terms=True)), aliases
    if request.name_only and request.query.strip():
        aliases = catalog._name_matches(request.query, public_places=True)
        ids = aliases.keys()
    elif request.query.strip():
        ids = catalog._public_browse_ids(request.query)
    else:
        ids = catalog.article_names.keys()
    return frozenset(eid for eid in ids if listed_article(catalog, eid) == eid), aliases


def browse_game_titles(
    catalog: CatalogService, request: CatalogQuery, *, service: SearchService | None = None,
) -> dict[str, Any]:
    """Keep title selection, pagination and counts on the same public catalogue."""
    if not _shared_catalog(catalog, public=True, repository=None):
        ids = _browse_names(catalog, request)[0] if request.require_all_terms and request.query.strip() else None
        return catalog.browse(request, title_ids=ids, public_places=True)
    if _needs_private_index(request, numbers=service is not None and bool(request.query.strip())):
        return {
            **public_catalog_counts({"total": 0}), "build_id": catalog.build_id,
            "offset": request.offset, "limit": request.limit, "type_unfiltered_total": None, "items": [],
        }
    base, aliases = _browse_names(catalog, request)
    selected = request.model_copy(update={"query": "", "require_all_terms": False})
    visible = selected.model_copy(update={"numeric_conditions": []})
    ids = _numeric_titles(catalog, request, base, service)
    if request.subcategories:
        ids &= public_game_members(catalog, visible)
    # The original subcategory index also contains private description-derived
    # labels. The authorized subset has already been selected by title above.
    visible = visible.model_copy(update={"subcategories": []})
    data = catalog.browse(visible, title_ids=ids, public_places=True)
    facets = search_facets(catalog, selected, base_entity_ids=base, strong_entity_ids=ids, public=True)
    rows = [
        {**item, "matched_name": variant} if (variant := aliases.get(item["id"])) else item
        for item in data["items"]
    ]
    return {
        **data, "items": rows, "facets": facets, "numeric_fields": {},
        "category_labels": {row["value"]: row["label"] for row in facets.get("subcategories", ())},
    }


def search_game_titles(
    catalog: CatalogService, body: SearchBody, *, build_id: str, dataset_id: str,
    resolved: ScopeResolution, scope: ScopeCapability, service: SearchService | None = None,
) -> PlayerSearchResponse:
    """Match all words on visible names; constrain that set without joining private member text."""
    manifest = getattr(getattr(catalog, "repository", None), "manifest", None)
    if isinstance(manifest, Mapping) and catalog.build_id != build_id:
        baseline = manifest.get("rag_baseline")
        if not isinstance(baseline, Mapping) or not build_id or baseline.get("build_id") != build_id:
            raise ValueError("目录与检索版本不一致，请刷新后重新搜索。")
    requested = CatalogQuery(
        **body.catalog_filters.model_dump(), types=body.entity_types,
        scope=resolved.effective_scope, query=body.query,
    )
    selected = requested.model_copy(update={"query": ""})
    shared = _shared_catalog(catalog, public=True, repository=None)
    unavailable = bool(body.filters.model_dump(exclude_defaults=True)
                       or shared and _needs_private_index(selected, numbers=service is not None))
    rows = [] if unavailable else _titles(catalog, body.query, all_terms=True)
    base = frozenset(row["id"] for _, row in rows)
    visible = selected.model_copy(update={"numeric_conditions": []}) if shared else selected
    members = public_game_members(catalog, visible) if base else frozenset()
    eligible = base & members if shared else frozenset(
        article for member in members if (article := listed_article(catalog, member)) in base
    )
    if shared:
        eligible = _numeric_titles(catalog, requested, eligible, service, stat_context=body.stat_context)
    result = _title_page(
        catalog, body, [(rank, row) for rank, row in rows if row["id"] in eligible],
        build_id, dataset_id, resolved, scope,
    )
    if unavailable:
        return result.model_copy(update={"query_conditions": {
            "notices": ["公开名称检索不支持这组条件。请调整筛选条件。"],
            "notices_en": ["These filters are unavailable for public title searches. Please adjust them."],
        }})
    if result.facets is not None:
        facets = search_facets(catalog, selected, base_entity_ids=base, strong_entity_ids=eligible, public=True)
        if dataset_id == "eldenring":
            facets.pop("mod_diff", None)
        result = result.model_copy(update={"facets": facets})
    return result.model_copy(update={"query_conditions": {
        "notices": ["公开组合检索仅匹配中英文词条名称。"],
        "notices_en": ["All keywords are matched against visible Chinese and English titles."],
    }})


def browse_titles(catalog: CatalogService, request: CatalogQuery) -> dict[str, Any]:
    rows = [] if _unsupported(request) else _titles(
        catalog, request.query, all_terms=request.require_all_terms, sort=request.sort,
        exact_names=tuple(request.exact_names),
    )
    selected = [row for _, row in rows if _selected(row, request.types)]
    type_total = None
    if request.types:
        type_total = sum(
            _selected(row, request.types) for row in catalog.names_for_browse("name_asc")
            if displayable_record(row) and listed_article(catalog, row["id"]) == row["id"]
        )
    return {
        **public_catalog_counts(catalog.summary()),
        "build_id": catalog.build_id, "offset": request.offset, "limit": request.limit,
        "total": len(selected), "type_unfiltered_total": type_total, "facets": _facets(rows),
        "items": selected[request.offset:request.offset + request.limit],
    }


def search_titles(
    catalog: CatalogService, body: SearchBody, *, build_id: str, dataset_id: str,
    resolved: ScopeResolution, scope: ScopeCapability,
) -> PlayerSearchResponse:
    # A private condition must never silently become a successful title match.
    supported = not (_unsupported(body.catalog_filters) or body.filters.model_dump(exclude_defaults=True))
    rows = _titles(catalog, body.query, all_terms=body.require_all_terms) if supported and body.query.strip() else []
    return _title_page(catalog, body, rows, build_id, dataset_id, resolved, scope)


def public_description(
    catalog: CatalogService, body: SearchBody, query: SearchRequest, *, target: tuple[str, str] | None,
    build_id: str, resolved: ScopeResolution, scope: ScopeCapability,
) -> PlayerSearchResponse | None:
    """Keep public questions independent of local descriptions, map records and their facets."""
    spirit = describes_summon(query.query) or summon_acquisition(query.query) is not None
    effect = None if spirit or target else war_summon(query.query)
    place = None if spirit or target or effect else PlaceDescription.parse(query.query)
    if not (target or spirit or place or effect):
        return None
    if isinstance(catalog, CatalogService) and catalog._named_articles([body.query]):
        return None
    allowed = (isinstance(catalog, CatalogService) and not spirit and body.automatic_conditions
               and not body.ignored_conditions and not body.require_all_terms and not _unsupported(body.catalog_filters)
               and not body.filters.model_dump(exclude_defaults=True) and body.stat_context == "any")
    rows = []
    matched = False
    if effect:
        if allowed and (not body.entity_types or "ash_of_war" in body.entity_types):
            label = "name_en" if " of war " in query.query else "name"
            rows = [(1, row) for row in catalog.names_for_browse("name_asc")
                    if row["type"] == "ash_of_war" and content_scope_allows(row["dlc"], resolved.effective_scope)
                    and (query.allowed_entity_ids is None or row["id"] in query.allowed_entity_ids)
                    and war_title_matches(effect, row.get(label) or "")
                    and displayable_record(row) and listed_article(catalog, row["id"]) == row["id"]]
        result = _title_page(catalog, body, rows, build_id, "eldenring", resolved, scope)
        return result.model_copy(update={"query_conditions": {
            "notices": ["公开目录只能按战灰名称查找，无法核实召唤效果。请使用完整战灰名称。"],
            "notices_en": ["The public catalogue can only search Ashes of War by name. Try the full name to look it up."],
        }})
    if allowed:
        for row in catalog.names_for_browse("name_asc"):
            if row["type"] != "location" or not displayable_record(row) or listed_article(catalog, row["id"]) != row["id"]:
                continue
            zh, en = row["name"], row["name_en"] or ""
            if target:
                if target[0] not in (normalize_query(zh), normalize_query(en)):
                    continue
            elif not place or not place.position or place.title_stem(zh, en) != place.feature:
                continue
            matched = True
            if content_scope_allows(row["dlc"], resolved.effective_scope):
                rows.append((0, row))
    if target and not matched and allowed:
        return None
    result = _title_page(catalog, body, rows, build_id, "eldenring", resolved, scope, related=bool(target))
    if not matched:
        conditions = {
            "notices": ["公开目录无法核实这段描述。请直接搜索骨灰名称。" if spirit else
                        "公开目录无法核实这些位置条件。请使用完整地名搜索。"],
            "notices_en": ["The public catalogue cannot verify that description. Search by spirit ash name."
                           if spirit else "The public catalogue cannot verify that position. Try the full place name."],
        }
        return result.model_copy(update={"query_conditions": conditions})
    return result


def _title_page(
    catalog: CatalogService, body: SearchBody, rows: list[tuple[int, dict[str, Any]]],
    build_id: str, dataset_id: str, resolved: ScopeResolution, scope: ScopeCapability, *, related: bool = False,
) -> PlayerSearchResponse:
    results = [(rank, row) for rank, row in rows if _selected(row, body.entity_types)]
    fingerprint = filter_hash({
        "dataset": dataset_id, "catalog": getattr(catalog, "build_id", None),
        "mode": "related-places-v1" if related else "public-titles-v1",
        "request": body.model_dump(exclude={"cursor", "include_facets", "retain_results"}),
    })
    page = paginate(
        results, limit=body.limit_per_group, cursor=body.cursor, build_id=build_id,
        filter_hash_value=fingerprint, group="public-titles",
        key=lambda item: (item[0], item[1]["name"], item[1]["id"]),
    )
    counts = Counter(row["type"] for _, row in results)
    groups: dict[str, PlayerSearchGroup] = {}
    suggestions = []
    for rank, row in page.items:
        key, kind = row["id"], row["type"]
        result = PlayerSearchResult(
            group_id=f"identity:{key}", entity_id=key, entity_type=kind, display_name=row["name"],
            name_en=row["name_en"], hit_channels=["exact" if rank == 0 else "name"],
            image=None, equipment_hint=None, article_entity_id=None, article_name=None,
            matching_configurations=[], same_name_hint=None, disambiguation_hint=None,
            disambiguation_hint_en=None, mod_diff=None,
        )
        if related:
            suggestions.append(result)
        else:
            if kind not in groups:
                groups[kind] = PlayerSearchGroup(name=kind, total=counts[kind], results=[])
            groups[kind].results.append(result)
    facets = body.include_facets if body.include_facets is not None else not body.cursor
    conditions = {
        "notices": ["公开资料未核实该地点类型。下方仅列出同名地点。"],
        "notices_en": ["Public records do not verify the requested place type. These places share the same name."],
    } if suggestions else {}
    total = 0 if related else page.total
    return PlayerSearchResponse(
        schema_version=API_SCHEMA_VERSION, build_id=build_id, status="ok" if total else "no_results",
        total=total, next_cursor=page.next_cursor, groups=list(groups.values()), weak_results=suggestions,
        ordered_result_ids=[] if related else [row["id"] for _, row in page.items], degraded_reason=None,
        query_conditions=conditions, facets=_facets([] if related else rows) if facets else None,
        facet_scope="strong_matches" if facets else None, requested_scope=resolved.requested_scope,
        effective_scope=resolved.effective_scope, scope_adjusted=resolved.adjusted, scope_capability=scope.to_dict(),
    )
