"""Safe structured-search fallback payloads for failed answer generation."""

from __future__ import annotations

from collections.abc import Iterable, Mapping
from typing import Any

from elden_rag.application.search_service import SearchResponse
from elden_rag.domain.answer import EvidenceBundle

from .bundle import build_evidence_bundle


FALLBACK_VERSION = "p3-structured-fallback-v1"


def _safe_code(value: str | None, default: str) -> str:
    if value is None:
        return default
    text = str(value).strip()
    if not text or len(text) > 96 or any(
        not (char.isascii() and (char.isalnum() or char in "_-:")) for char in text
    ):
        return default
    return text


def _scrub_source_refs(value: Any, *, public_only: bool) -> Any:
    if isinstance(value, Mapping):
        result = {
            str(key): _scrub_source_refs(item, public_only=public_only)
            for key, item in value.items()
            if not (public_only and str(key) in {"file", "path"})
        }
        return result
    if isinstance(value, list):
        return [_scrub_source_refs(item, public_only=public_only) for item in value]
    if isinstance(value, tuple):
        return [_scrub_source_refs(item, public_only=public_only) for item in value]
    return value


def _project_search_response(
    response: SearchResponse,
    *,
    allowed_evidence_ids: set[str] | None,
    public_only: bool,
) -> dict[str, Any]:
    """Project only evidence still allowed in the answer boundary."""

    raw = response.model_dump(mode="json")
    if allowed_evidence_ids is None:
        return _scrub_source_refs(raw, public_only=public_only)
    groups: list[dict[str, Any]] = []
    for group in raw.get("groups", []):
        results: list[dict[str, Any]] = []
        for result in group.get("results", []):
            evidence = [
                item
                for item in result.get("evidence", [])
                if str(item.get("evidence_id")) in allowed_evidence_ids
            ]
            if not evidence:
                continue
            projected = dict(result)
            projected["evidence"] = evidence
            results.append(projected)
        if results:
            projected_group = dict(group)
            projected_group["total"] = len(results)
            projected_group["results"] = results
            groups.append(projected_group)
    weak_results = [
        result
        for result in raw.get("weak_results", [])
        if any(
            str(item.get("evidence_id")) in allowed_evidence_ids
            for item in result.get("evidence", [])
        )
    ]
    for result in weak_results:
        result["evidence"] = [
            item
            for item in result.get("evidence", [])
            if str(item.get("evidence_id")) in allowed_evidence_ids
        ]
    raw["groups"] = groups
    raw["group_totals"] = {str(group["name"]): int(group["total"]) for group in groups}
    raw["total"] = sum(int(group["total"]) for group in groups)
    raw["weak_results"] = weak_results
    raw["weak_total"] = len(weak_results)
    if raw.get("status") == "ok" and raw["total"] == 0 and raw["weak_total"] == 0:
        raw["status"] = "no_results"
    return _scrub_source_refs(raw, public_only=public_only)


def _bundle_response(
    bundle: EvidenceBundle, *, public_only: bool, allowed: set[str] | None,
) -> dict[str, Any]:
    evidence = [
        item.model_dump(mode="json") for item in bundle.evidence
        if (not public_only or item.publicly_releasable)
        and (allowed is None or item.evidence_id in allowed)
    ]
    evidence = _scrub_source_refs(evidence, public_only=public_only)
    search_status = {
        "ready": "ok" if evidence else "no_results",
        "insufficient_evidence": "ok" if evidence else "no_results",
        "no_evidence": "no_results",
    }[bundle.status]
    if bundle.diagnostics.get("source", {}).get("status") == "ambiguous":
        search_status = "ambiguous"
    return {
        "schema_version": "p1-search-response-v1",
        "build_id": bundle.build_id,
        "status": search_status,
        "request": {"query": bundle.query},
        "query_plan": {"diagnostics": {"retrieval_profile": bundle.retrieval_profile}},
        "total": len(evidence),
        "group_totals": {"evidence": len(evidence)} if evidence else {},
        "groups": [
            {
                "name": "evidence",
                "total": len(evidence),
                "results": [
                    {
                        "group_id": "fallback:evidence",
                        "entity_id": item.get("entity_id") or (item.get("entity_ids") or ["unknown"])[0],
                        "entity_type": "evidence",
                        "display_name": item.get("entity_id") or "evidence",
                        "score": 0.0,
                        "channels": ["structured"],
                        "matched_fields": [str(item.get("evidence_type") or "evidence")],
                        "reasons": ["selected EvidenceBundle item"],
                        "variants": [],
                        "evidence": [item],
                    }
                    for item in evidence
                ],
            }
        ]
        if evidence
        else [],
        "weak_total": 0,
        "weak_results": [],
        "next_cursor": None,
        "retrieval_profile": bundle.retrieval_profile,
        "backend": bundle.retrieval_profile,
        "channel_latency_ms": {},
        "degraded_reason": "answer_generation_fallback",
    }


def build_structured_fallback(
    source: SearchResponse | EvidenceBundle | None = None,
    *,
    reason: str,
    error_category: str | None = None,
    bundle: EvidenceBundle | None = None,
    query: str | None = None,
    build_id: str | None = None,
    allowed_evidence_ids: Iterable[str] | None = None,
    public_only: bool = False,
) -> dict[str, Any]:
    """Create a structured-search payload without exposing provider output.

    Local responses keep the search projection. Public responses use selected
    evidence only, since an ID allowlist cannot validate previews or reused IDs.
    """

    if bundle is None and isinstance(source, EvidenceBundle):
        bundle = source
    if public_only and isinstance(source, SearchResponse):
        if bundle is None:
            bundle = build_evidence_bundle(source, public_only=True)
        source = bundle
    allowed = None if allowed_evidence_ids is None else {
        str(item) for item in allowed_evidence_ids if str(item).strip()
    }
    response_payload: dict[str, Any] | None = None
    source_kind = "unavailable"
    status = "unavailable"
    if isinstance(source, SearchResponse):
        response_payload = _project_search_response(
            source,
            allowed_evidence_ids=allowed,
            public_only=public_only,
        )
        source_kind = "search_response"
        status = str(response_payload.get("status") or "unavailable")
    elif bundle is not None:
        response_payload = _bundle_response(bundle, public_only=public_only, allowed=allowed)
        source_kind = "evidence_bundle"
        status = str(response_payload.get("status") or "unavailable")
    result: dict[str, Any] = {
        "fallback_version": FALLBACK_VERSION,
        "kind": "structured_search",
        "source_kind": source_kind,
        "status": status,
        "reason": _safe_code(reason, "answer_generation_failed"),
        "served_without_generation": True,
        "response": response_payload,
    }
    if error_category is not None:
        result["error_category"] = _safe_code(error_category, "answer_generation_failed")
    if query is not None and str(query).strip():
        result["query"] = str(query).strip()
    if build_id is not None and str(build_id).strip():
        result["build_id"] = str(build_id).strip()
    return result


structured_search_fallback = build_structured_fallback
build_fallback = build_structured_fallback
fallback_response = build_structured_fallback


__all__ = [
    "FALLBACK_VERSION",
    "build_fallback",
    "build_structured_fallback",
    "fallback_response",
    "structured_search_fallback",
]
