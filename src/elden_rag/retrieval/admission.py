"""Mark hard anchors before hybrid rank fusion without changing channel scores."""
from __future__ import annotations

from dataclasses import replace
from typing import Any

from elden_rag.retrieval.base import Candidate
from elden_rag.retrieval.hybrid import HybridConfig


def _lexical_reason(
    candidate: Candidate,
    query_terms: set[str],
    *,
    allow_partial_coverage: bool,
) -> str | None:
    diagnostics = candidate.diagnostics
    if diagnostics.get("all_terms") or "all_terms" in candidate.matched_fields:
        return "protected P1 full-term lexical anchor"
    if not allow_partial_coverage or len(query_terms) < 2:
        return None
    # Planner terms are surface phrases, while the lexical index also contains CJK bigrams.
    coverage = diagnostics.get("surface_term_coverage")
    if coverage is None:
        matched = diagnostics.get("surface_matched_terms", diagnostics.get("matched_terms", ()))
        if isinstance(matched, str):
            matched = (matched,)
        if not isinstance(matched, (tuple, list, set, frozenset)):
            return None
        coverage = len({str(value) for value in matched} & query_terms) / len(query_terms)
    required = max(2, (2 * len(query_terms) + 2) // 3)
    if float(coverage) >= required / len(query_terms):
        return "protected P1 multi-keyword lexical anchor"
    return None


def annotate_admission(
    candidates: tuple[Candidate, ...], plan: Any, *, channel: str, config: HybridConfig | None,
) -> tuple[Candidate, ...]:
    if not candidates:
        return ()
    if config is None or config.admission_mode not in {
        "protected_incremental", "hard_anchor_competitive", "hard_anchor_rrf",
    }:
        return candidates
    protected_incremental = config.admission_mode == "protected_incremental"
    p25_repair = bool(
        config.config_version.startswith("p2_5-")
        or config.location_entity_type_post_filter
        or config.relation_endpoint_supplement
    )
    explicit_fields = set(
        str(value)
        for value in (getattr(plan, "diagnostics", {}).get("explicit_filter_fields", ()) or ())
    )
    # Request-level filters are not the only explicit structured facts.
    # A dedicated natural-language theme route (for example, “带有火焰
    # 属性”) is itself an explicit constraint.  Treat its structured
    # rows as hard anchors while keeping incidental theme words on an
    # entity-detail route competitive.
    intent = str(
        getattr(
            getattr(plan, "intent", None),
            "value",
            getattr(plan, "intent", ""),
        )
    )
    filters = getattr(plan, "filters", None)
    if intent == "theme" and filters is not None:
        explicit_fields.update(
            field
            for field in ("theme", "subtype", "relation")
            if getattr(filters, field, None)
        )
    allow_partial = p25_repair and intent == "multi_keyword"
    query_terms = {str(value) for value in (getattr(plan, "keywords", ()) or ()) if str(value)} if (
        channel == "bm25" and allow_partial
    ) else set()
    values: list[Candidate] = []
    for candidate in candidates:
        diagnostics = dict(candidate.diagnostics)
        admission = "competitive"
        reason = "rank-fusion competitive candidate"
        if channel == "exact" and diagnostics.get("hit_channel") != "fuzzy":
            admission = "hard_anchor"
            reason = "explicit exact/entity/form anchor"
        elif channel == "structured":
            direct = str(diagnostics.get("relation_layer") or "").casefold() in {
                "direct",
                "confirmed",
                "formal",
            }
            if diagnostics.get("acquisition_keyword_match"):
                admission = "hard_anchor"
                reason = "single acquisition row covers region and every keyword"
            elif direct:
                admission = "hard_anchor"
                reason = "confirmed structured relationship"
            elif explicit_fields:
                admission = "hard_anchor"
                reason = "explicit structured filter"
            elif (
                p25_repair
                and intent == "multi_keyword"
                and {"acquisition.region", "acquisition.location"}
                <= {str(value) for value in candidate.matched_fields}
            ):
                # A multilingual acquisition association is a
                # deterministic structured anchor even when the item's
                # description contains none of the query's location
                # words.  Keep it ahead of semantic/lexical competition;
                # vector remains an incremental source only.
                admission = "hard_anchor"
                reason = "protected P2.5 structured acquisition association"
            elif (protected_incremental or p25_repair) and intent in {
                "acquisition",
                "theme",
                "structured_filter",
                "location",
            }:
                # These deterministic P1 routes are hard anchors in both
                # the protected-incremental mode and the P2.5 repair
                # mode.  P2.5 still lets non-anchor BM25/vector results
                # compete for the remaining output slots.
                admission = "hard_anchor"
                reason = "protected P1 structured route"
        elif channel == "bm25" and (protected_incremental or p25_repair):
            lexical = _lexical_reason(candidate, query_terms, allow_partial_coverage=allow_partial)
            if lexical:
                admission = "hard_anchor"
                reason = lexical
        diagnostics["admission_class"] = admission
        diagnostics["admission_reason"] = reason
        values.append(replace(candidate, diagnostics=diagnostics))
    return tuple(values)
