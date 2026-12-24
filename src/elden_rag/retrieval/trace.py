"""Opt-in offline stage trace helpers for retrieval quality diagnosis.

This module has no I/O and never persists user input.  Callers pass an
explicit mutable ``trace_sink`` list during offline evaluation or debugging to
capture per-stage planning, channel, admission, exclusion, and timing facts.
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from typing import Any


def classify_query_category(plan: Any, *, has_numeric_conditions: bool = False) -> str:
    """Return a concise, stable category for offline quality slicing."""

    diagnostics = getattr(plan, "diagnostics", None) or {}
    intent = getattr(getattr(plan, "intent", None), "value", str(getattr(plan, "intent", "")))
    descriptive = bool(diagnostics.get("descriptive_context"))
    has_conditions = bool(has_numeric_conditions or (diagnostics.get("query_conditions") or {}).get("branches"))
    has_filters = bool(getattr(plan, "filters", None) and plan.filters.values())
    has_mentions = bool(getattr(plan, "mention_matches", ()))

    if has_conditions or has_filters:
        return "mixed" if (descriptive or has_mentions) else "multi_condition"
    if descriptive:
        return "mixed" if has_mentions else "effect_description"
    if intent == "location":
        return "location_lookup"
    if intent in {"exact_entity", "ambiguous", "entity_detail"}:
        return "exact_name"
    if intent == "multi_keyword":
        return "multi_keyword"
    return intent or "unknown"


@dataclass(frozen=True, slots=True)
class SearchStageTrace:
    """Structured offline trace for a single SearchService.search call."""

    query_category: str
    intent: str
    descriptive_context: bool
    name_suggestions_only: bool
    effective_terms: tuple[str, ...]
    name_match_spans: tuple[dict[str, Any], ...]
    channel_counts: dict[str, int]
    matched_fields: tuple[str, ...]
    excluded_reasons: dict[str, int]
    main_count: int
    weak_count: int
    stage_timings_ms: dict[str, float] = field(default_factory=dict)

    def as_dict(self) -> dict[str, Any]:
        return {
            "query_category": self.query_category,
            "intent": self.intent,
            "descriptive_context": self.descriptive_context,
            "name_suggestions_only": self.name_suggestions_only,
            "effective_terms": list(self.effective_terms),
            "name_match_spans": [dict(span) for span in self.name_match_spans],
            "channel_counts": dict(self.channel_counts),
            "matched_fields": list(self.matched_fields),
            "excluded_reasons": dict(self.excluded_reasons),
            "main_count": self.main_count,
            "weak_count": self.weak_count,
            "stage_timings_ms": dict(self.stage_timings_ms),
        }


def build_stage_trace(
    *,
    plan: Any,
    raw_by_channel: Mapping[str, Sequence[Any]],
    name_suggestions_only: bool,
    excluded_reasons: Mapping[str, int],
    main_candidates: Sequence[Any],
    weak_candidates: Sequence[Any],
    stage_timings_ms: Mapping[str, Any] | None = None,
    has_numeric_conditions: bool = False,
) -> dict[str, Any]:
    """Assemble a JSON-serializable stage trace without raw user query logging."""

    diagnostics = getattr(plan, "diagnostics", None) or {}
    terms = tuple(
        str(term)
        for term in (
            diagnostics.get("description_match_terms")
            or getattr(plan, "keywords", ())
            or ()
        )
        if term
    )
    spans = tuple(
        {
            "start": int(item.get("start", 0)),
            "end": int(item.get("end", 0)),
            "match_type": str(item.get("match_type") or item.get("reason") or ""),
            "entity_count": len(item.get("entity_ids") or ()),
        }
        for item in (getattr(plan, "mention_matches", ()) or ())
        if isinstance(item, Mapping)
    )
    channel_counts = {str(channel): len(items) for channel, items in raw_by_channel.items()}
    fields = tuple(
        sorted(
            {
                str(field_name)
                for items in raw_by_channel.values()
                for cand in items
                for field_name in (getattr(cand, "matched_fields", ()) or ())
            }
        )
    )
    timings = {
        str(key): float(value)
        for key, value in (stage_timings_ms or {}).items()
        if isinstance(value, (int, float))
    }
    trace = SearchStageTrace(
        query_category=classify_query_category(plan, has_numeric_conditions=has_numeric_conditions),
        intent=str(getattr(getattr(plan, "intent", None), "value", getattr(plan, "intent", ""))),
        descriptive_context=bool(diagnostics.get("descriptive_context")),
        name_suggestions_only=bool(name_suggestions_only),
        effective_terms=terms,
        name_match_spans=spans,
        channel_counts=channel_counts,
        matched_fields=fields,
        excluded_reasons={str(k): int(v) for k, v in excluded_reasons.items() if int(v) > 0},
        main_count=len(main_candidates),
        weak_count=len(weak_candidates),
        stage_timings_ms=timings,
    )
    return trace.as_dict()


__all__ = [
    "SearchStageTrace",
    "build_stage_trace",
    "classify_query_category",
]
