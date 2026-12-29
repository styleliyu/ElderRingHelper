"""HTTP read boundaries shared by search, cards, article details and media."""
from __future__ import annotations

from collections.abc import Iterable, Iterator
from typing import Any

from fastapi import Request
from pydantic import ValidationInfo, field_validator

from elden_rag.application.entry_chapters import displayable, displayable_record
from elden_rag.application.search_projection import structured_fact_for_evidence
from elden_rag.domain.equipment import FIELD_LABELS
from elden_rag.domain.search import EvidenceView, ResultView, SearchResponse
from elden_rag.retrieval.equipment_language import form_affinity
from elden_rag.storage import ReadOnlyRepository, RepositoryVersionError

from .entry_access import _local_reader
from .player_search import PlayerSearchGroup, PlayerSearchResponse, PlayerSearchResult
from .seo_urls import listed_article


GAME_DATASETS = frozenset({"eldenring", "convergence", "the-hollow-throne"})


def public_read(request: Request) -> bool:
    if not _local_reader(request):
        return True
    # A loopback request cannot upgrade an explicitly public-only reader.
    state = request.app.state
    readers = (
        getattr(state, "search_service", None),
        getattr(state, "detail_projection_service", None),
        getattr(getattr(state, "knowledge_facade", None), "search_service", None),
    )
    return any(getattr(getattr(service, "repository", None), "public_only", False) is True for service in readers)


def is_public_release(request: Request, *, entity_id: str | None = None) -> bool:
    """Only the release's own filtered reader may supply public evidence."""
    return is_release_state(request.app.state, entity_id=entity_id)


def is_release_state(state: Any, *, entity_id: str | None = None) -> bool:
    """Check the selected dataset's own services, including in a multi-library picker."""
    try:
        service = state.search_service
        repository = service.repository
        facade, catalog = state.knowledge_facade, state.catalog_service
        return (
            isinstance(repository, ReadOnlyRepository)
            and repository.public_only is True and repository.verified_public_release
            and facade.search_service is service
            and service.serving_dataset_id == state.dataset_id
            and service.quest_projection_repository is repository
            and catalog.repository is repository
            and state.detail_projection_service is None
            and facade.build_id == service.build_id == catalog.build_id == repository.build_id
            and service.hybrid_engine is None and service.vector_retriever is None
            and service.evidence_hydrator is None and service.mod_fact_lookup is None
            and all(reader.repository is repository for reader in service.retrievers.values())
            and (entity_id is None or listed_article(catalog, entity_id) is not None)
        )
    except (AttributeError, RepositoryVersionError, OSError):
        return False


class ReleasedSearchResult(PlayerSearchResult):
    evidence: list[EvidenceView]

    @field_validator("evidence")
    @classmethod
    def released_evidence(cls, rows: list[EvidenceView], info: ValidationInfo) -> list[EvidenceView]:
        released = []
        for row in rows:
            if (row.publicly_releasable is not True or row.entity_id != info.data.get("entity_id")
                    or not displayable_record({"source_refs": row.source_refs})):
                continue
            fact = row.structured_fact
            if row.evidence_type == "chunk":
                # The audited release limits excerpts to 240 characters.
                if not row.chunk_id or not row.text or len(row.text) > 240 or fact is not None:
                    continue
            else:
                if (row.chunk_id is not None or not fact or not displayable_record(fact)
                        or fact.get("entity_id", row.entity_id) != row.entity_id):
                    continue
                # A stored fact payload can contain extra internal fields.
                fact = structured_fact_for_evidence({
                    **{k: v for k, v in fact.items() if k != "payload"}, "evidence_type": row.evidence_type,
                })
                if not fact:
                    continue
            released.append(row.model_copy(update={
                "source_refs": [], "structured_fact": fact, "text": row.text if row.chunk_id else None,
            }))
        return released


class ReleasedSearchGroup(PlayerSearchGroup):
    results: list[ReleasedSearchResult]


class ReleasedSearchResponse(PlayerSearchResponse):
    """Release evidence without raw request parameters, previews or diagnostics."""

    groups: list[ReleasedSearchGroup]
    weak_results: list[ReleasedSearchResult]


def names_only(catalog: Any, dataset_id: str | None = None) -> bool:
    """Call only for public reads. Do not expose a local guide through derived filters."""
    restricted = getattr(catalog, "public_names_only", None)
    if isinstance(restricted, bool):
        return restricted
    # A child catalogue can be unavailable while its cached selector is still visible.
    return dataset_id in {"age-of-night-guide", "golden-age-guide", "erte-guide"}


def show_media(dataset_id: str, *, public: bool) -> bool:
    # Existing game WebP releases have their own reviewed, build-bound store.
    # The separate atlas registration checks file integrity, not publication.
    return not public or not dataset_id.endswith("-guide")


def listed_identity(catalog: Any, entity_id: str, row: dict[str, Any]) -> str | None:
    if (row.get("entity_id") != entity_id or not displayable(row)
            or row.get("availability", "available") not in ("available", "partial")):
        return None
    # Private text provenance cannot grant access to an identity. The catalogue
    # supplies its own display names. Honour an explicit withdrawal in either.
    for ref in row.get("source_refs") or ():
        if not isinstance(ref, dict):
            return None
        if ref.get("usage_restrictions") in ("local", "local_only", "local-only", "private"):
            return None
        if not displayable({k: v for k, v in ref.items() if k != "usage_restrictions"}):
            return None
    return listed_article(catalog, entity_id)


def _player_configuration(row: dict[str, Any]) -> dict[str, Any]:
    config = {key: row[key] for key in (
        "entity_id", "context", "affinity", "upgrade_level", "branches", "manual_branches",
        "scaling_grades", "is_max_upgrade", "unknown",
    ) if key in row}
    form = row.get("form_affinity")
    if (row.get("entity_id") and "affinity" in row and row["affinity"] is None
            and isinstance(form, str) and form_affinity("affinity:" + form) == form):
        config["form_affinity"] = form
    numeric: dict[str, Any] = {}
    values = row.get("values")
    for field, value in values.items() if isinstance(values, dict) else ():
        if field in FIELD_LABELS and (value is None or type(value) in (int, float)):
            numeric[field] = value
        elif field in ("requirements", "status_buildup"):
            if value is None:
                numeric[field] = None
            elif isinstance(value, dict):
                numeric[field] = {
                    name: amount for name, amount in value.items()
                    if f"{field}.{name}" in FIELD_LABELS and (amount is None or type(amount) in (int, float))
                }
    config["values"] = numeric
    return config


def listed_results(
    response: SearchResponse, catalog: Any, *, allowed: frozenset[str] | None = None,
) -> SearchResponse:
    """Discard stale hits before decoration, including retained and weak hits."""
    def visible(entity_id: str) -> bool:
        return (allowed is None or entity_id in allowed) and listed_article(catalog, entity_id) is not None

    def selected(rows: Iterable[ResultView]) -> Iterator[ResultView]:
        for row in rows:
            if not visible(row.entity_id):
                continue
            configs = [
                _player_configuration(config)
                for config in row.matching_configurations
                if displayable_record(config) and visible(config.get("entity_id", row.entity_id))
            ]
            yield row.model_copy(update={
                "matching_configurations": configs, "mod_item": None, "image": None,
                "article_entity_id": None, "article_name": None,
                # The retrieval service derives this hint from the first line
                # of the full preview, even for items with private evidence.
                "same_name_hint": None,
            })

    groups = []
    hidden = 0
    for group in response.groups:
        results = list(selected(group.results))
        removed = len(group.results) - len(results)
        hidden += removed
        if results or not removed:
            groups.append(group.model_copy(update={"results": results, "total": max(0, group.total - removed)}))
    weak = list(selected(response.weak_results))
    ordered = response.ordered_result_ids
    if ordered is not None:
        ordered = [entity_id for entity_id in ordered if visible(entity_id)]
    updates = {"groups": groups, "weak_results": weak, "ordered_result_ids": ordered}
    if hidden or len(weak) != len(response.weak_results) or ordered != response.ordered_result_ids:
        # Totals, facets and continuation cursors refer to a different catalogue.
        # Count only visible rows on this response and don't replay stale state.
        total = sum(len(group.results) for group in groups)
        updates.update(
            groups=[g.model_copy(update={"total": len(g.results)}) for g in groups],
            total=total, next_cursor=None, facets=None, facet_scope="unavailable",
            status="ok" if total else "no_results", query_conditions={},
        )
    return response.model_copy(update=updates)
