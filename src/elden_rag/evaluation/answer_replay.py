"""Bind replayed citations to their original source and served entry."""
from __future__ import annotations

from collections.abc import Mapping
import json
from typing import Any

from elden_rag.answering.token_budget import TRUNCATION_MARKER
from elden_rag.domain.answer import AnswerResponse, Evidence, EvidenceBundle, EvidenceSourceRef


def _matches_source(ref: EvidenceSourceRef, original: EvidenceSourceRef, evidence_id: str) -> bool:
    if ref == original:
        return True
    redacted = original.model_copy(update={
        k: None for k in ("path", "file") if getattr(ref, k) is None
    })
    if not any((redacted.source_id, redacted.dataset, redacted.record_ids, redacted.url, redacted.repository_url)):
        redacted = redacted.model_copy(update={"source_id": f"redacted:{evidence_id}"})
    return ref == redacted


def _visible_excerpt(item: Evidence, original: Evidence) -> bool:
    """Only a marked prefix and removal of local source paths can change."""
    if item.text != original.text:
        if not original.text or not item.text or not item.text.endswith(TRUNCATION_MARKER):
            return False
        prefix = item.text.removesuffix(TRUNCATION_MARKER)
        if not prefix.strip() or not original.text.startswith(prefix):
            return False
    if len(item.source_refs) != len(original.source_refs) or any(
        not _matches_source(ref, source, item.evidence_id)
        for ref, source in zip(item.source_refs, original.source_refs, strict=True)
    ):
        return False
    projected = original.model_copy(update={"source_refs": item.source_refs, "text": item.text})
    # Canonical JSON keeps booleans distinct from numeric zero and one.
    return json.dumps(item.model_dump(mode="json"), sort_keys=True) == json.dumps(
        projected.model_dump(mode="json"), sort_keys=True
    )


def verify_replay(
    case_id: str, case: Mapping[str, Any], response: AnswerResponse, bundle: EvidenceBundle | None,
) -> None:
    diagnostics = response.retrieval_diagnostics
    dataset = diagnostics.get("dataset_id")
    expected_dataset = case.get("expected_dataset_id")
    if expected_dataset is not None and dataset != expected_dataset:
        raise ValueError(f"{case_id}: response belongs to another dataset")
    if case.get("expected_build_id", response.build_id) != response.build_id:
        raise ValueError(f"{case_id}: response belongs to another build")
    if case.get("query", response.query) != response.query:
        raise ValueError(f"{case_id}: response belongs to another query")
    if any(item.build_id not in (None, response.build_id) for item in response.evidence):
        raise ValueError(f"{case_id}: response contains evidence from another build")
    if bundle is not None:
        if response.build_id != bundle.build_id or response.query != bundle.query:
            raise ValueError(f"{case_id}: response and evidence bundle belong to different builds or queries")
        if bundle.diagnostics.get("dataset_id", dataset) != dataset:
            raise ValueError(f"{case_id}: response and bundle belong to different datasets")
        if response.generation_diagnostics.get("bundle_id", bundle.bundle_id) != bundle.bundle_id:
            raise ValueError(f"{case_id}: response belongs to another evidence bundle")
        selected = {item.evidence_id: item for item in bundle.evidence}
        for item in response.evidence:
            source = selected.get(item.evidence_id)
            if source is None or not _visible_excerpt(item, source):
                raise ValueError(f"{case_id}: response evidence does not match the selected source")

    visible = {item.evidence_id: item for item in response.evidence}
    cited = {key for claim in response.claims for key in claim.evidence_ids}
    if len(visible) != len(response.evidence) or not cited.issubset(visible):
        raise ValueError(f"{case_id}: each citation must resolve to exactly one visible evidence item")

    targets = diagnostics.get("citation_targets")
    if targets is None and (expected_dataset is None or response.status != "ok"):
        return
    if not dataset or not isinstance(targets, Mapping) or set(targets) != cited:
        raise ValueError(f"{case_id}: citation targets do not match cited evidence")
    for key in cited:
        item = visible[key]
        entity = item.entity_id or (item.entity_ids[0] if len(item.entity_ids) == 1 else None)
        if not entity or targets[key] != {
            "dataset_id": dataset, "build_id": response.build_id, "entity_id": entity, "chunk_id": item.chunk_id,
        }:
            raise ValueError(f"{case_id}: citation target does not match its entry")
