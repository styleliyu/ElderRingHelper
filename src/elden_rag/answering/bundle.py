"""Evidence Bundle assembly for the P3 answer boundary."""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
import hashlib
import json
from typing import Any, Literal

from elden_rag.domain.answer import Evidence, EvidenceBundle

from .evidence_selector import (
    EvidenceSelection,
    EvidenceCandidate,
    EvidenceSelector,
    _as_mapping,
    iter_evidence_candidates,
)
from .token_budget import TokenBudget


BundleDataScope = Literal["local-full"]


def _source_value(source: Any, key: str, default: Any = None) -> Any:
    mapped = _as_mapping(source)
    if mapped is not None and key in mapped:
        return mapped[key]
    return getattr(source, key, default)


def _nested_value(source: Any, parent: str, key: str, default: Any = None) -> Any:
    value = _source_value(source, parent)
    if isinstance(value, Mapping):
        return value.get(key, default)
    return getattr(value, key, default) if value is not None else default


def _source_kind(source: Any) -> str:
    if isinstance(source, EvidenceBundle):
        return "evidence_bundle"
    mapped = _as_mapping(source)
    if mapped is not None and ("groups" in mapped or "weak_results" in mapped):
        return "search_response"
    if mapped is not None and "evidence" in mapped:
        return "evidence_mapping"
    if isinstance(source, Evidence):
        return "evidence"
    return "evidence_sequence"


def _query_from_source(source: Any) -> str | None:
    query = _source_value(source, "query")
    if query is None:
        request = _source_value(source, "request")
        query = _source_value(request, "query")
    if query is None:
        query = _nested_value(source, "search_request", "query")
    if query is None:
        return None
    text = str(query).strip()
    return text or None


def _build_id_from_source(source: Any) -> str | None:
    value = _source_value(source, "build_id")
    if value is not None and str(value).strip():
        return str(value).strip()
    if isinstance(source, Evidence):
        return source.build_id
    if isinstance(source, EvidenceCandidate):
        return source.evidence.build_id
    return None


def _build_ids_from_sequence(source: Any) -> set[str]:
    """Collect explicit item build IDs without failing on one bad row."""

    mapped = _as_mapping(source)
    if mapped is not None and "evidence" in mapped:
        values = mapped.get("evidence")
        if isinstance(values, (Evidence, Mapping)):
            values = (values,)
    elif isinstance(source, (Evidence, EvidenceCandidate)):
        values = (source,)
    elif isinstance(source, (str, bytes)) or not hasattr(source, "__iter__"):
        values = ()
    else:
        values = source
    result: set[str] = set()
    for value in values or ():
        if isinstance(value, Evidence):
            if value.build_id:
                result.add(value.build_id)
            continue
        if isinstance(value, EvidenceCandidate):
            if value.evidence.build_id:
                result.add(value.evidence.build_id)
            continue
        item = _as_mapping(value)
        if item is not None and item.get("build_id"):
            result.add(str(item["build_id"]))
    return result


def _profile_from_source(source: Any) -> str | None:
    value = _source_value(source, "retrieval_profile")
    if value is not None and str(value).strip():
        return str(value).strip()
    diagnostics = _source_value(source, "query_plan")
    if isinstance(diagnostics, Mapping):
        nested = diagnostics.get("diagnostics")
        if isinstance(nested, Mapping) and nested.get("retrieval_profile"):
            return str(nested["retrieval_profile"])
    return None


def _scope_from_source(source: Any) -> BundleDataScope | None:
    value = _source_value(source, "data_scope") or _source_value(source, "profile")
    if value is None:
        return None
    text = str(getattr(value, "value", value))
    return text if text in {"local-full"} else None  # type: ignore[return-value]


def _safe_source_diagnostics(source: Any) -> dict[str, Any]:
    mapped = _as_mapping(source) or {}
    kind = _source_kind(source)
    value: dict[str, Any] = {"kind": kind}
    for key in ("schema_version", "status", "total", "weak_total", "retrieval_profile", "backend", "degraded_reason"):
        item = _source_value(source, key)
        if item is not None and not isinstance(item, (Mapping, list, tuple, set)):
            value[key] = item
    if kind == "search_response":
        plan = mapped.get("query_plan")
        if isinstance(plan, Mapping):
            for key in ("intent", "normalized_query"):
                if plan.get(key) is not None:
                    value.setdefault("query_plan", {})[key] = plan[key]
            plan_diagnostics = plan.get("diagnostics")
            if isinstance(plan_diagnostics, Mapping):
                for key in ("retrieval_profile", "backend", "vector_admitted", "admission_mode"):
                    if plan_diagnostics.get(key) is not None:
                        value.setdefault("query_plan", {}).setdefault("diagnostics", {})[key] = plan_diagnostics[key]
    return value


def _canonical_bundle_identity(
    *,
    query: str,
    build_id: str,
    retrieval_profile: str,
    data_scope: BundleDataScope | None,
    selection: EvidenceSelection,
) -> str:
    payload = {
        "schema_version": 1,
        "query": query,
        "build_id": build_id,
        "retrieval_profile": retrieval_profile,
        "data_scope": data_scope,
        "status": selection.status,
        "evidence": [item.model_dump(mode="json") for item in selection.evidence],
        "selected_evidence_ids": list(selection.evidence_ids),
    }
    encoded = json.dumps(payload, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode("utf-8")
    return "bundle:" + hashlib.sha256(encoded).hexdigest()[:32]


@dataclass(frozen=True, slots=True)
class BundleBuildOptions:
    """Stable defaults used by :class:`EvidenceBundleBuilder`."""

    token_budget: TokenBudget = TokenBudget()
    max_evidence: int = 24
    minimum_direct_evidence: int = 1
    minimum_evidence_count: int = 1
    include_weak: bool = True


class EvidenceBundleBuilder:
    """Build a request-scoped bundle from existing retrieval evidence."""

    bundle_version = "p3-evidence-bundle-v1"

    def __init__(
        self,
        token_budget: TokenBudget | int = 2048,
        *,
        max_tokens: int | None = None,
        selector: EvidenceSelector | None = None,
        max_evidence: int = 24,
        minimum_direct_evidence: int = 1,
        minimum_evidence_count: int = 1,
        include_weak: bool = True,
        public_only: bool = False,
        remote: bool = False,
        allow_proprietary_text: bool = False,
        data_scope: BundleDataScope | None = None,
    ) -> None:
        if selector is not None and any(
            value != default
            for value, default in (
                (max_evidence, 24),
                (minimum_direct_evidence, 1),
                (minimum_evidence_count, 1),
                (include_weak, True),
                (public_only, False),
                (remote, False),
                (allow_proprietary_text, False),
                (data_scope, None),
                (max_tokens, None),
            )
        ):
            raise ValueError("selector and selection options cannot both be configured")
        self.selector = selector or EvidenceSelector(
            token_budget=token_budget,
            max_tokens=max_tokens,
            max_evidence=max_evidence,
            minimum_direct_evidence=minimum_direct_evidence,
            minimum_evidence_count=minimum_evidence_count,
            include_weak=include_weak,
            public_only=public_only,
            remote=remote,
            allow_proprietary_text=allow_proprietary_text,
            data_scope=data_scope,
        )

    def build(
        self,
        source: Any,
        *,
        query: str | None = None,
        build_id: str | None = None,
        retrieval_profile: str | None = None,
        data_scope: BundleDataScope | None = None,
        bundle_id: str | None = None,
        max_tokens: int | None = None,
        max_evidence: int | None = None,
        minimum_direct_evidence: int | None = None,
        minimum_evidence_count: int | None = None,
        include_weak: bool | None = None,
        public_only: bool | None = None,
        remote: bool | None = None,
        allow_proprietary_text: bool | None = None,
    ) -> EvidenceBundle:
        # A SearchResponse can contain many result groups. Take one snapshot
        # for selection and diagnostics instead of projecting it for every key.
        if not isinstance(source, (EvidenceBundle, Evidence, Mapping)):
            mapped = _as_mapping(source)
            if mapped is not None:
                source = mapped
        resolved_query = (query or _query_from_source(source) or "unknown-query").strip()
        if not resolved_query:
            raise ValueError("bundle query must not be empty")
        resolved_build = (build_id or _build_id_from_source(source) or "").strip()
        if not resolved_build:
            # Direct Evidence fixtures are allowed to omit build_id in the
            # P3-T1 contract.  Keep the bundle valid while making the absence
            # visible in diagnostics; a SearchResponse normally supplies it.
            try:
                candidates = iter_evidence_candidates(source)
            except (TypeError, ValueError):
                candidates = ()
            builds = sorted(
                {item.evidence.build_id for item in candidates if item.evidence.build_id}
                or _build_ids_from_sequence(source)
            )
            if len(builds) == 1:
                resolved_build = builds[0]
            elif len(builds) > 1:
                raise ValueError("bundle build_id is required when evidence spans builds")
            else:
                resolved_build = "unknown-build"

        resolved_scope = data_scope if data_scope is not None else _scope_from_source(source)
        if resolved_scope not in {None, "local-full"}:
            raise ValueError("data_scope must be local-full or None")
        resolved_profile = (retrieval_profile or _profile_from_source(source) or "p1").strip()
        if not resolved_profile:
            raise ValueError("retrieval_profile must not be empty")

        selection_kwargs: dict[str, Any] = {
            "build_id": resolved_build,
            "max_tokens": max_tokens,
            "max_evidence": max_evidence,
            "minimum_direct_evidence": minimum_direct_evidence,
            "minimum_evidence_count": minimum_evidence_count,
            "include_weak": include_weak,
            "public_only": public_only,
            "remote": remote,
            "allow_proprietary_text": allow_proprietary_text,
            "data_scope": resolved_scope,
        }
        selection = self.selector.select(
            source,
            **{key: value for key, value in selection_kwargs.items() if value is not None},
        )
        generated_bundle_id = bundle_id or _canonical_bundle_identity(
            query=resolved_query,
            build_id=resolved_build,
            retrieval_profile=resolved_profile,
            data_scope=resolved_scope,
            selection=selection,
        )
        if not str(generated_bundle_id).strip():
            raise ValueError("bundle_id must not be empty")

        diagnostics = dict(selection.diagnostics)
        diagnostics["bundle_version"] = self.bundle_version
        diagnostics["source"] = _safe_source_diagnostics(source)
        diagnostics["retrieval_profile"] = resolved_profile
        diagnostics["data_scope"] = resolved_scope
        diagnostics["fallback"] = "none"
        diagnostics["build_id_binding"] = {
            "bundle_build_id": resolved_build,
            "evidence_build_ids": sorted({item.build_id for item in selection.evidence if item.build_id}),
            "mixed_builds_rejected": True,
        }
        return EvidenceBundle(
            bundle_id=str(generated_bundle_id),
            query=resolved_query,
            build_id=resolved_build,
            status=selection.status,
            evidence=selection.evidence,
            retrieval_profile=resolved_profile,
            data_scope=resolved_scope,
            diagnostics=diagnostics,
        )

    __call__ = build
    build_from_search_response = build
    from_search_response = build


def build_evidence_bundle(source: Any, **kwargs: Any) -> EvidenceBundle:
    """Functional convenience wrapper for deterministic Bundle assembly."""

    selector_options = {
        key: kwargs.pop(key)
        for key in (
            "token_budget",
            "max_evidence",
            "minimum_direct_evidence",
            "minimum_evidence_count",
            "include_weak",
            "public_only",
            "remote",
            "allow_proprietary_text",
            "data_scope",
        )
        if key in kwargs
    }
    return EvidenceBundleBuilder(**selector_options).build(source, **kwargs)


assemble_evidence_bundle = build_evidence_bundle
build_bundle = build_evidence_bundle


__all__ = [
    "BundleBuildOptions",
    "BundleDataScope",
    "EvidenceBundleBuilder",
    "assemble_evidence_bundle",
    "build_bundle",
    "build_evidence_bundle",
]
