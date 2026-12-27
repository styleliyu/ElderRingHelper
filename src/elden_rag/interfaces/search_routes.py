"""HTTP search input and catalog decoration for the selected dataset."""
from __future__ import annotations

from collections.abc import Callable
from dataclasses import replace
import json
import logging
from typing import Any, Literal

from fastapi import FastAPI, HTTPException, Request, Response
from pydantic import BaseModel, ConfigDict, Field

from elden_rag.application import KnowledgeFacade, SearchResponse, SearchService
from elden_rag.application.acquisition_presentation import sanitize_public_text
from elden_rag.application.article_intents import numbered_quest
from elden_rag.application.catalog import CatalogFilters, CatalogQuery, CatalogService
from elden_rag.application.guide_conditions import guide_literal_terms
from elden_rag.application.mod_source_version import mod_source_version
from elden_rag.application.search_service import ResultView
from elden_rag.domain.equipment import FIELD_LABELS, NumericPredicate
from elden_rag.domain.mod_items import ModItem
from elden_rag.domain.scope import resolve_scope_request
from elden_rag.retrieval import SearchRequest, StructuredFilters
from elden_rag.storage import ReadOnlyRepository
from elden_rag.storage.entry_images import EntryImageStore

from .catalog_routes import equipment_hint, resolve_regions
from .player_search import PlayerSearchResponse
from .search_destinations import numbered_quest_enabled, player_destinations
from .public_read import ReleasedSearchResponse, is_public_release, listed_results, public_read, show_media


class FilterBody(BaseModel):
    model_config = ConfigDict(extra="forbid")

    theme: str | None = None
    subtype: str | None = None
    relation: str | None = None
    region: str | None = None
    location: str | None = None
    acquisition_type: str | None = None
    stat_field: str | None = None
    stat_min: float | None = None
    stat_max: float | None = None


class SearchBody(BaseModel):
    model_config = ConfigDict(extra="forbid")

    query: str = Field(min_length=1)
    entity_types: list[str] = Field(default_factory=list)
    content_scope: Literal["all", "base", "dlc"] = "all"
    strict_scope: bool = False
    stat_context: Literal["any", "default_pve", "shared", "pve", "pvp"] = "any"
    limit: int = Field(default=20, ge=1, le=10000)
    limit_per_group: int = Field(default=10, ge=1, le=10000)
    require_all_terms: bool = False
    filters: FilterBody = Field(default_factory=FilterBody)
    cursor: str | None = None
    catalog_filters: CatalogFilters = Field(default_factory=CatalogFilters)
    automatic_conditions: bool = True
    ignored_conditions: list[str] = Field(default_factory=list, max_length=30)
    retain_results: bool = False
    include_facets: bool | None = None

    def to_domain(self) -> SearchRequest:
        effects = tuple(NumericPredicate('status_buildup.' + effect, 'gt', 0)
                        for effect in self.catalog_filters.effects if 'status_buildup.' + effect in FIELD_LABELS)
        effect_branches = ((effects,) if self.catalog_filters.effect_match == 'all'
                           else tuple((effect,) for effect in effects)) if effects else ()
        return SearchRequest(
            query=self.query,
            entity_types=tuple(self.entity_types),
            content_scope=self.content_scope,
            stat_context=self.stat_context,
            limit=self.limit,
            limit_per_group=self.limit_per_group,
            require_all_terms=self.require_all_terms,
            filters=StructuredFilters.from_mapping(
                self.filters.model_dump(exclude_none=True)
            ),
            cursor=self.cursor,
            numeric_conditions=tuple(NumericPredicate(**row.model_dump()) for row in self.catalog_filters.numeric_conditions),
            condition_branches=effect_branches,
            automatic_conditions=self.automatic_conditions,
            ignored_conditions=tuple(self.ignored_conditions),
            scope_binding=json.dumps({
                "types": self.entity_types, "catalog": self.catalog_filters.model_dump(exclude_defaults=True),
            }, sort_keys=True) if self.catalog_filters.model_fields_set else None,
            retain_results=self.retain_results,
            manual_weapon_types=tuple(int(value) for value in self.catalog_filters.weapon_types if value.isdigit()),
            manual_armor_slots=tuple(self.catalog_filters.armor_slots),
            catalog_regions=tuple(self.catalog_filters.regions),
            catalog_acquisition_types=tuple(self.catalog_filters.acquisition_types),
        )


def _normalize_search_body(
    body: SearchBody, service: CatalogService | None, *, dataset_id: str,
) -> tuple[SearchBody, dict[str, Any]]:
    filters_dump = body.catalog_filters.model_dump(exclude_defaults=True)
    if body.catalog_filters.regions and service is not None:
        filters_dump["regions"] = resolve_regions(service, body.catalog_filters.regions)
    if dataset_id == "eldenring":
        filters_dump.pop("mod_diff", None)
    if body.catalog_filters.regions or (dataset_id == "eldenring" and "mod_diff" in body.catalog_filters.model_fields_set):
        normalized_filters = CatalogFilters.model_validate(filters_dump)
        normalized_body = body.model_copy(update={"catalog_filters": normalized_filters})
        return normalized_body, filters_dump
    return body, filters_dump


def _catalog_terms(body: SearchBody, request: SearchRequest, catalog: CatalogService | None) -> str:
    if (request.require_all_terms and getattr(catalog, "uses_guide_traits", False) is True
            and any(catalog.numeric_fields.values())):
        return guide_literal_terms(request)
    return body.query


def _request(
    body: SearchBody, active_catalog_filters: dict[str, Any],
    catalog_service: CatalogService | None, service: SearchService | None,
) -> SearchRequest:
    try:
        request = body.to_domain()
        needs_catalogue = bool(active_catalog_filters) or "ammo" in body.entity_types or body.require_all_terms
        guide_traits = getattr(catalog_service, "uses_guide_traits", False) is True
        # Native equipment conditions require a single game configuration. A
        # reviewed guide has one fact set per card and no configuration rows.
        if guide_traits:
            request = replace(request, numeric_conditions=(), manual_weapon_types=(), manual_armor_slots=())
        literal = _catalog_terms(body, request, catalog_service)
        selected_catalog_query = CatalogQuery(
            **body.catalog_filters.model_dump(exclude=set() if guide_traits else {"numeric_conditions"}),
            types=body.entity_types,
            scope=body.content_scope,
            query=literal,
            require_all_terms=body.require_all_terms and bool(literal),
        )
        if needs_catalogue or (body.entity_types and catalog_service is not None):
            if catalog_service is None:
                raise HTTPException(status_code=503, detail="范围筛选暂不可用")
            allowed_ids = catalog_service.eligible_entity_ids(selected_catalog_query)
            native_types = tuple(
                "weapon" if t == "ammo" else ("npc" if t == "other_npc" else t)
                for t in selected_catalog_query.selected_types
            )
            if native_types and service is not None and isinstance(service.repository, ReadOnlyRepository) and allowed_ids:
                native_types = service.repository.entity_types_for_ids(allowed_ids)
            request = replace(
                request,
                entity_types=native_types,
                allowed_entity_ids=allowed_ids,
            )
    except (TypeError, ValueError) as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    return request


def _facets(
    body: SearchBody, active_catalog_filters: dict[str, Any], response: SearchResponse,
    catalog_service: CatalogService | None, facade: KnowledgeFacade, dataset_id: str,
    *, supports_content_scope: bool = True,
) -> tuple[dict[str, list[dict[str, Any]]] | None, Literal["strong_matches", "unavailable"] | None]:
    strong_ids = getattr(response, "_strong_entity_ids", frozenset())
    want_facets = body.include_facets if body.include_facets is not None else body.cursor is None
    if not want_facets:
        return None, None
    if catalog_service is None:
        return None, "unavailable"
    try:
        facet_base_ids = strong_ids
        if body.entity_types or active_catalog_filters or body.content_scope != "all":
            relaxed_body = body.model_copy(
                update={
                    "entity_types": [],
                    "content_scope": "all",
                    "catalog_filters": CatalogFilters(),
                    "cursor": None,
                    "retain_results": False,
                    "include_facets": False,
                }
            )
            relaxed_req = replace(relaxed_body.to_domain(), include_configuration_sources=False,
                                  supports_content_scope=supports_content_scope)
            if body.require_all_terms:
                literal = _catalog_terms(relaxed_body, relaxed_req, catalog_service)
                relaxed_allowed = catalog_service.eligible_entity_ids(
                    CatalogQuery(
                        query=literal,
                        require_all_terms=bool(literal),
                        scope="all",
                    )
                )
                relaxed_req = replace(relaxed_req, allowed_entity_ids=relaxed_allowed)
            relaxed_resp = facade.search(relaxed_req)
            facet_base_ids = getattr(relaxed_resp, "_strong_entity_ids", frozenset()) | strong_ids
        full_cat_query = CatalogQuery(
            **body.catalog_filters.model_dump(),
            types=body.entity_types,
            scope=body.content_scope,
            query=body.query,
            require_all_terms=body.require_all_terms,
        )
        computed_facets = catalog_service.facets_for_query(
            full_cat_query,
            base_entity_ids=facet_base_ids,
        )
        if dataset_id == "eldenring":
            computed_facets.pop("mod_diff", None)
        return computed_facets, "strong_matches"
    except Exception:
        logging.getLogger(__name__).warning("Dynamic search facets failed, marking unavailable", exc_info=True)
        return None, "unavailable"


def _decorate(
    response: SearchResponse, catalog_service: CatalogService | None,
    image_store: EntryImageStore | None, dataset_id: str, *, full: bool,
    mod_items: dict[str, ModItem] | None = None, query: str = "",
) -> SearchResponse:
    def decorate(result: ResultView) -> ResultView:
        updates: dict[str, Any] = {}
        article_id = catalog_service.article_links.get(result.entity_id) if catalog_service is not None else None
        resolved_id = article_id or result.entity_id
        if mod_items and (item := mod_items.get(resolved_id)):
            match = getattr(response, "_reviewed_fact", None)
            updates["mod_item"] = item.preview(
                query, source_version=mod_source_version(dataset_id, item),
                reviewed=match[1] if match and match[0] == resolved_id else None,
            )
        if catalog_service is not None:
            updates['name_en'] = catalog_service.article_names_en.get(resolved_id)
            clean_name = catalog_service.article_names.get(resolved_id)
            if clean_name and result.entity_type in {"location", "mechanic"}:
                updates['display_name'] = clean_name
            hint = catalog_service.article_disambiguation.get(resolved_id)
            if hint:
                updates['disambiguation_hint'] = hint.get('zh')
                updates['disambiguation_hint_en'] = hint.get('en')
        if article_id:
            updates['article_entity_id'] = article_id
            updates['article_name'] = catalog_service.article_names[article_id]
        if image_store is not None:
            updates["image"] = image_store.get(resolved_id, build_id=response.build_id)
        if dataset_id != "eldenring" and catalog_service is not None:
            updates["equipment_hint"] = equipment_hint(catalog_service.equipment_hints.get(resolved_id))
            mod_status = catalog_service.mod_diff_statuses.get(resolved_id)
            if mod_status:
                updates["mod_diff"] = mod_status
        elif dataset_id == "eldenring":
            updates["mod_diff"] = None
        if full and result.entity_type == "mechanic":
            updates["evidence"] = [
                item.model_copy(update={"text": result.preview.text if result.preview
                                        and item.evidence_id in result.preview.evidence_ids else None})
                if item.evidence_type == "chunk" else item
                for item in result.evidence
            ]
        if full and result.preview is not None:
            clean_preview = sanitize_public_text(result.preview.text)
            if clean_preview is None:
                updates["preview"] = None
            elif clean_preview != result.preview.text:
                updates["preview"] = result.preview.model_copy(update={"text": clean_preview})
        return result.model_copy(update=updates)

    return response.model_copy(update={
        "groups": [group.model_copy(update={"results": [decorate(r) for r in group.results]})
                   for group in response.groups],
        "weak_results": [decorate(r) for r in response.weak_results],
    })


def install_search_route(
    app: FastAPI, require_facade: Callable[[], KnowledgeFacade], errors: dict[int, dict[str, Any]],
) -> None:
    @app.post("/v1/search", responses=errors)
    def search(
        request: Request, body: SearchBody, http_response: Response, view: Literal["full", "player"] = "full",
    ) -> SearchResponse | ReleasedSearchResponse | PlayerSearchResponse:
        """Full retrieval evidence is available only to direct local requests."""
        http_response.headers["Cache-Control"] = "private, no-store"
        public = public_read(request)
        release = public and view == "full" and is_public_release(request)
        if public:
            view = "player"
        state = request.app.state
        dataset_id = state.dataset_id
        scope = state.scope_capability
        resolved = resolve_scope_request(body.content_scope, scope, strict=body.strict_scope)
        scoped = body.model_copy(update={"content_scope": resolved.effective_scope})
        normalized, filters = _normalize_search_body(scoped, state.catalog_service, dataset_id=dataset_id)
        query = _request(normalized, filters, state.catalog_service, state.search_service)
        if numbered_quest(query) and not numbered_quest_enabled(state, public=public):
            # A relaxed facet search must not reconstruct the suppressed quest result.
            query = replace(query, allowed_entity_ids=frozenset())
            normalized = normalized.model_copy(update={"include_facets": False})
        facade = require_facade()
        response = facade.search(replace(query, include_configuration_sources=view == "full",
                                         supports_content_scope=scope.supported))
        facets, facet_scope = _facets(normalized, filters, response, state.catalog_service, facade, dataset_id,
                                     supports_content_scope=scope.supported)
        cards = None if public else getattr(state, "mod_items", None)
        if (cards or release) and response.build_id != state.search_service.repository.build_id:
            raise HTTPException(status_code=503, detail="资料版本已变更，请重新搜索")
        response = response.model_copy(update={
            "facets": facets, "facet_scope": facet_scope,
            "requested_scope": resolved.requested_scope, "effective_scope": resolved.effective_scope,
            "scope_adjusted": resolved.adjusted, "scope_adjusted_reason": resolved.reason,
            "scope_capability": scope.to_dict(),
        })
        if public:
            response = listed_results(response, state.catalog_service)
        images = state.entry_images if show_media(dataset_id, public=public) else None
        response = _decorate(response, state.catalog_service, images, dataset_id,
                             full=view == "full", mod_items=cards, query=normalized.query)
        if release:
            return ReleasedSearchResponse.model_validate(response, from_attributes=True)
        if view == "player":
            return player_destinations(state, response, public=public)
        details = {k: v for k, v in response.request.items() if k != "catalog_filters"}
        if filters:
            details["catalog_filters"] = filters
        return response.model_copy(update={"request": details})
