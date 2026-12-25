"""Verify source ownership and construct path-free, request-bound citation links."""
from __future__ import annotations

from collections.abc import Iterable, Mapping
from itertools import chain
from typing import Any

from elden_rag.application.search_service import SearchResponse
from elden_rag.domain.answer import Evidence, EvidenceBundle, EvidenceSourceRef

from .evidence_scope import chunk_evidence_type


def verify_search_scope(response: SearchResponse, dataset_id: str | None) -> None:
    """Check serving identifiers before either generation or local fallback."""
    def check(scope: Mapping[str, Any]) -> None:
        nonlocal dataset_id
        if scope.get("build_id") not in (None, response.build_id):
            raise ValueError("search evidence belongs to another build")
        if scope.get("dataset_id") is not None:
            if dataset_id is not None and scope["dataset_id"] != dataset_id:
                raise ValueError("search evidence belongs to another dataset")
            dataset_id = scope["dataset_id"]

    check(response.request)
    check(response.query_plan)
    diagnostics = response.query_plan.get("diagnostics")
    if isinstance(diagnostics, Mapping):
        check(diagnostics)
    matches = (result for group in response.groups for result in group.results)
    for result in chain(matches, response.weak_results):
        for item in result.evidence:
            fact = item.structured_fact
            if fact is None:
                continue
            check(fact)
            if item.game_version is not None and fact.get("game_version") not in (None, item.game_version):
                raise ValueError("search evidence has inconsistent game versions")


def _matches_reference(ref: EvidenceSourceRef, stored: Mapping[str, Any]) -> bool:
    record = EvidenceSourceRef.model_validate({
        name: stored[name] for name in EvidenceSourceRef.model_fields if name in stored
    })
    # Local path and filename may have already been removed at a public boundary.
    if ref.path is None or ref.file is None:
        record = record.model_copy(update={
            key: None for key in ("path", "file") if getattr(ref, key) is None
        })
    return ref == record


def verify_external_chunk(item: Evidence, row: Mapping[str, Any] | None, build_id: str) -> None:
    if (
        not row or item.chunk_id != row["chunk_id"]
        or item.evidence_id not in {row["chunk_id"], row.get("evidence_id")}
        or item.text != row["text"] or item.structured_fact is not None
        or item.evidence_type not in {"text", "chunk", chunk_evidence_type(row.get("content_type"))}
        or item.evidence_kind != row.get("evidence_kind", "original_text")
        or item.strength != row.get("evidence_strength", "direct")
    ):
        raise ValueError("external evidence must match the selected source chunk; query for structured facts")
    if (
        item.build_id not in (None, build_id)
        or item.game_version not in (None, row.get("game_version"))
        or item.data_version not in (None, row.get("data_version"))
        or (item.publicly_releasable and not row.get("publicly_releasable"))
    ):
        raise ValueError("external evidence version or visibility mismatch")
    entities = set(item.entity_ids)
    if item.entity_id:
        entities.add(item.entity_id)
    if not entities or not entities.issubset(row.get("entity_ids", ())):
        raise ValueError("external evidence entity ownership mismatch")
    if not item.source_refs or any(
        not any(_matches_reference(ref, source) for source in row["sources"]) for ref in item.source_refs
    ):
        raise ValueError("external evidence source ownership mismatch")


def citation_targets(
    bundle: EvidenceBundle, dataset_id: str, cited_ids: Iterable[str],
) -> dict[str, dict[str, str | None]]:
    cited = set(cited_ids)
    targets = {}
    for item in bundle.evidence:
        if item.evidence_id not in cited:
            continue
        entity_id = item.entity_id or (item.entity_ids[0] if len(item.entity_ids) == 1 else None)
        if entity_id:
            targets[item.evidence_id] = {
                "dataset_id": dataset_id,
                "build_id": bundle.build_id,
                "entity_id": entity_id,
                "chunk_id": item.chunk_id,
            }
    return targets
