"""Verify source ownership and construct path-free, request-bound citation links."""
from __future__ import annotations

from collections.abc import Iterable, Mapping
from typing import Any

from elden_rag.domain.answer import Evidence, EvidenceBundle, EvidenceSourceRef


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
