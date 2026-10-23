"""Explainable query planning for the P1 retrieval channels.

The planner only creates a request and an ordered coverage plan.  It does not
execute retrievers, merge candidates, fold entities, or paginate results; those
responsibilities belong to later P1 tasks.
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
import re
from typing import Any

from elden_rag.retrieval.base import SearchRequest, StructuredFilters
from elden_rag.retrieval.intent import (
    IntentClassifier,
    IntentDecision,
    QueryIntent,
    QueryRules,
    load_query_rules,
)
from elden_rag.retrieval.mention import MentionResolver
from elden_rag.retrieval.query import (
    clean_relation_terms,
    meaningful_terms,
    normalize_user_query,
    remove_standalone_terms,
    replace_phrases,
    split_query_terms,
)


_CLEANUP_TERMS = ("类", "专用", "造成", "提升", "会", "能", "可")
_FILTER_FIELDS = (
    "theme",
    "subtype",
    "relation",
    "region",
    "location",
    "acquisition_type",
    "stat_field",
    "stat_min",
    "stat_max",
)


def _first_match(query: str, table: Mapping[str, Sequence[str]]) -> str | None:
    matches: list[tuple[int, str]] = []
    for canonical, terms in table.items():
        for term in terms:
            normalized = normalize_user_query(term)
            if normalized and normalized in query:
                matches.append((len(normalized), canonical))
    if not matches:
        return None
    return max(matches, key=lambda item: (item[0], item[1]))[1]


def _all_matches(query: str, table: Mapping[str, Sequence[str]]) -> tuple[str, ...]:
    found = {
        canonical
        for canonical, terms in table.items()
        if any(normalize_user_query(term) in query for term in terms if term)
    }
    return tuple(sorted(found))


def _merge_filters(
    explicit: StructuredFilters,
    parsed: StructuredFilters,
) -> StructuredFilters:
    values = {
        field: getattr(explicit, field) if getattr(explicit, field) is not None else getattr(parsed, field)
        for field in _FILTER_FIELDS
    }
    return StructuredFilters(**values)


def _replace_cleanup_terms(value: str) -> str:
    text = value
    for term in _CLEANUP_TERMS:
        text = text.replace(term, " ")
    # A possessive connector left after removing a suffix is not an entity
    # anchor; internal ``的`` remains untouched in names such as ``黄金树的恩惠``.
    text = re.sub(r"(^|\s)的", " ", text)
    text = re.sub(r"^的", "", text)
    text = re.sub(r"的$", "", text)
    return normalize_user_query(text)


@dataclass(frozen=True, slots=True)
class CoveragePass:
    """One ordered lexical pass in a multi-keyword retrieval plan."""

    terms: tuple[str, ...]
    query: str
    require_all_terms: bool
    matched_term_count: int
    label: str

    @property
    def coverage_ratio(self) -> float:
        return self.matched_term_count / len(self.terms) if self.terms else 0.0


@dataclass(frozen=True, slots=True)
class QueryPlan:
    """Immutable, JSON-friendly interpretation of one user query."""

    schema_version: int
    rules_version: str
    original_query: str
    normalized_query: str
    intent: QueryIntent
    request: SearchRequest | None
    keywords: tuple[str, ...]
    anchor: str | None
    filters: StructuredFilters
    content_scope: str
    stat_context: str
    entity_types: tuple[str, ...]
    channels: tuple[str, ...]
    coverage_passes: tuple[CoveragePass, ...]
    relationship_enabled: bool
    ambiguous_terms: tuple[str, ...] = ()
    matched_rules: tuple[str, ...] = ()
    reasons: tuple[str, ...] = ()
    fallback: bool = False
    diagnostics: Mapping[str, Any] = field(default_factory=dict)
    # These are internal planner facts exposed only as JSON diagnostics and
    # consumed by the P2.2 admission/folding path.  They do not alter the
    # public SearchRequest or SearchResponse shape.
    entity_anchor_ids: tuple[str, ...] = ()
    identity_anchor_ids: tuple[str, ...] = ()
    form_anchor_ids: tuple[str, ...] = ()
    anchor_confidence: str = "none"
    mention_matches: tuple[Mapping[str, Any], ...] = ()
    anchor_reasons: tuple[str, ...] = ()

    @property
    def intent_name(self) -> str:
        return self.intent.value

    @property
    def status(self) -> str:
        if self.intent is QueryIntent.EMPTY:
            return "empty"
        if self.intent is QueryIntent.AMBIGUOUS:
            return "ambiguous"
        if self.fallback:
            return "fallback"
        return "ready"

    @property
    def is_ambiguous(self) -> bool:
        return self.intent is QueryIntent.AMBIGUOUS

    @property
    def is_empty(self) -> bool:
        return self.intent is QueryIntent.EMPTY

    @property
    def retrieval_channels(self) -> tuple[str, ...]:
        return self.channels

    @property
    def coverage(self) -> tuple[CoveragePass, ...]:
        return self.coverage_passes

    @property
    def structured_filters(self) -> StructuredFilters:
        return self.filters

    def as_dict(self) -> dict[str, Any]:
        """Serialize planning diagnostics without serializing a repository."""

        return {
            "schema_version": self.schema_version,
            "rules_version": self.rules_version,
            "original_query": self.original_query,
            "normalized_query": self.normalized_query,
            "intent": self.intent.value,
            "status": self.status,
            "keywords": list(self.keywords),
            "anchor": self.anchor,
            "entity_types": list(self.entity_types),
            "content_scope": self.content_scope,
            "stat_context": self.stat_context,
            "filters": dict(self.filters.values()),
            "channels": list(self.channels),
            "relationship_enabled": self.relationship_enabled,
            "ambiguous_terms": list(self.ambiguous_terms),
            "matched_rules": list(self.matched_rules),
            "reasons": list(self.reasons),
            "fallback": self.fallback,
            "entity_anchor_ids": list(self.entity_anchor_ids),
            "identity_anchor_ids": list(self.identity_anchor_ids),
            "form_anchor_ids": list(self.form_anchor_ids),
            "anchor_confidence": self.anchor_confidence,
            "mention_matches": [dict(value) for value in self.mention_matches],
            "anchor_reasons": list(self.anchor_reasons),
            "coverage_passes": [
                {
                    "terms": list(step.terms),
                    "query": step.query,
                    "require_all_terms": step.require_all_terms,
                    "matched_term_count": step.matched_term_count,
                    "label": step.label,
                }
                for step in self.coverage_passes
            ],
            "diagnostics": dict(self.diagnostics),
        }


class QueryPlanner:
    """Build a deterministic :class:`QueryPlan` from text or SearchRequest."""

    _CHANNELS_BY_INTENT = {
        QueryIntent.EXACT_ENTITY: ("exact", "bm25"),
        QueryIntent.ACQUISITION: ("exact", "structured", "bm25"),
        QueryIntent.THEME: ("exact", "structured", "bm25"),
        QueryIntent.STRUCTURED_FILTER: ("exact", "structured", "bm25"),
        QueryIntent.LOCATION: ("exact", "structured", "bm25"),
        QueryIntent.RELATIONSHIP: ("exact", "structured", "bm25"),
        QueryIntent.MULTI_KEYWORD: ("exact", "structured", "bm25"),
        QueryIntent.AMBIGUOUS: ("exact", "bm25"),
        QueryIntent.GENERIC: ("exact", "bm25"),
        QueryIntent.EMPTY: (),
        QueryIntent.ENTITY_DETAIL: ("exact", "structured", "bm25"),
    }

    def __init__(
        self,
        rules: QueryRules | None = None,
        *,
        mention_resolver: MentionResolver | None = None,
    ) -> None:
        self.rules = rules or load_query_rules()
        self.classifier = IntentClassifier(self.rules)
        self.mention_resolver = mention_resolver

    def plan(
        self,
        request: SearchRequest | str,
        *,
        entity_types: Sequence[str] | str | None = None,
        content_scope: str | None = None,
        stat_context: str | None = None,
        limit: int | None = None,
        filters: StructuredFilters | Mapping[str, Any] | None = None,
    ) -> QueryPlan:
        """Interpret a request while keeping explicit caller fields authoritative."""

        if isinstance(request, SearchRequest):
            if any(value is not None for value in (entity_types, content_scope, stat_context, limit, filters)):
                raise TypeError("planning options cannot accompany a SearchRequest")
            original = request.query
            normalized = normalize_user_query(request.query)
            explicit_types = request.entity_types
            explicit_scope = request.content_scope
            explicit_context = request.stat_context
            explicit_filters = request.filters
            request_limit = request.limit
        elif isinstance(request, str):
            original = request
            normalized = normalize_user_query(request)
            if isinstance(entity_types, str):
                explicit_types = (entity_types,)
            elif entity_types is None:
                explicit_types = ()
            else:
                explicit_types = tuple(entity_types)
            explicit_scope = content_scope
            explicit_context = stat_context
            explicit_filters = (
                StructuredFilters.from_mapping(filters)
                if isinstance(filters, Mapping)
                else (filters or StructuredFilters())
            )
            request_limit = limit if limit is not None else 20
        else:
            raise TypeError("request must be SearchRequest or string")

        if not normalized:
            return self._empty_plan(original)

        parsed_filters, parsed_scope, parsed_context = self._parse_structured(normalized)
        combined_filters = _merge_filters(explicit_filters, parsed_filters)
        inferred_types = self._infer_entity_types(normalized)
        final_types = tuple(sorted(set(explicit_types) or set(inferred_types)))
        final_scope = explicit_scope or parsed_scope or "all"
        final_context = explicit_context or parsed_context or "any"

        decision = self.classifier.classify(
            normalized,
            entity_types=final_types,
            # Only caller-provided filters force an intent.  Inferred theme or
            # stat fields must not turn a bare entity such as ``火焰壶`` into a
            # structured query; they are diagnostics for the selected route.
            filters=explicit_filters,
        )
        if decision.intent is QueryIntent.EMPTY:
            return self._empty_plan(original, normalized=normalized, decision=decision)

        resolution = (
            self.mention_resolver.resolve(normalized)
            if self.mention_resolver is not None
            else None
        )

        # A type word inside a sentence describes context as often as the
        # requested object. Only metadata-free lexical inference is softened;
        # caller-provided filters and types remain authoritative.
        descriptive = self._is_description(normalized, decision, resolution)
        if descriptive and not explicit_filters.values():
            if not explicit_types:
                final_types = ()
            combined_filters = explicit_filters
            if decision.intent in {QueryIntent.EXACT_ENTITY, QueryIntent.ACQUISITION}:
                decision = IntentDecision(
                    QueryIntent.ENTITY_DETAIL, normalized,
                    (*decision.matched_rules, "descriptive_context"),
                    (*decision.reasons, "descriptive context uses content retrieval rather than a literal name or acquisition lookup"),
                )

        planned_request = SearchRequest(
            normalized,
            entity_types=final_types,
            content_scope=final_scope,
            stat_context=final_context,
            limit=request_limit,
            require_all_terms=False,
            filters=combined_filters,
            limit_per_group=(request.limit_per_group if isinstance(request, SearchRequest) else 10),
            cursor=(request.cursor if isinstance(request, SearchRequest) else None),
            allowed_entity_ids=(request.allowed_entity_ids if isinstance(request, SearchRequest) else None),
        )
        keywords, anchor = self._keywords_and_anchor(normalized, decision, combined_filters)
        coverage = self._coverage_plan(normalized, decision.intent, keywords)
        relationship_enabled = decision.intent is QueryIntent.RELATIONSHIP or explicit_filters.relation is not None
        channels = self._CHANNELS_BY_INTENT[decision.intent]
        if descriptive and decision.intent is QueryIntent.ENTITY_DETAIL and not explicit_filters.values():
            channels = ("exact", "bm25")
        diagnostics = {
            "config_path": str(self.rules.path),
            "config_sha256": self.rules.sha256,
            "query_normalization": "nfkc_casefold_space_v1",
            "coverage_strategy": "all_terms_then_partial_terms" if decision.intent is QueryIntent.MULTI_KEYWORD else "single_pass",
            "explicit_filter_fields": tuple(
                field_name for field_name, value in explicit_filters.values() if value is not None
            ),
            "explicit_entity_types": bool(explicit_types),
            "descriptive_context": descriptive,
        }
        if resolution is not None:
            diagnostics["mention_resolution"] = resolution.as_dict()
        return QueryPlan(
            schema_version=1,
            rules_version=self.rules.config_version,
            original_query=original,
            normalized_query=normalized,
            intent=decision.intent,
            request=planned_request,
            keywords=keywords,
            anchor=anchor,
            filters=combined_filters,
            content_scope=final_scope,
            stat_context=final_context,
            entity_types=final_types,
            channels=channels,
            coverage_passes=coverage,
            relationship_enabled=relationship_enabled,
            ambiguous_terms=decision.ambiguous_terms,
            matched_rules=decision.matched_rules,
            reasons=decision.reasons,
            fallback=decision.fallback,
            diagnostics=diagnostics,
            entity_anchor_ids=resolution.entity_anchor_ids if resolution is not None else (),
            identity_anchor_ids=resolution.identity_anchor_ids if resolution is not None else (),
            form_anchor_ids=resolution.form_anchor_ids if resolution is not None else (),
            anchor_confidence=resolution.confidence if resolution is not None else "none",
            mention_matches=(
                tuple(mention.as_dict() for mention in resolution.mentions)
                if resolution is not None
                else ()
            ),
            anchor_reasons=resolution.reasons if resolution is not None else (),
        )

    def _is_description(self, query: str, decision: IntentDecision, resolution: Any) -> bool:
        if self.mention_resolver is None:
            return False
        mentions = resolution.mentions if resolution is not None else ()
        if any(match.start == 0 and match.end == len(query) for match in mentions):
            return False
        if decision.intent is QueryIntent.EXACT_ENTITY and mentions and (
            len(mentions) > 1 or self._infer_entity_types(query)
        ):
            return True
        # A CJK relative clause has descriptive syntax; it is not evidence of
        # a result type. Keep mixed-script identifiers on the literal route.
        relative_clause = bool(re.search(r"[\u3400-\u9fff]{2,}的[\u3400-\u9fff]+", query))
        # Interrogatives, personal/reflexive pronouns and sentence terminators
        # also establish clause syntax without recognizing a particular name.
        clause = relative_clause or bool(re.search(r"什么|怎样|为何|自己|我们|你们|他们|她们|不要|[。！？]|[吗呢][?？]?$", query))
        if not clause or re.search(r"[a-z0-9]", query):
            return False
        if decision.intent is QueryIntent.ACQUISITION:
            # An acquisition cue at an edge asks for an acquisition target;
            # the same word in the body can be part of a biography.
            return not any(query.startswith(cue) or query.endswith(cue) for cue in self.rules.terms_for("acquisition"))
        return decision.intent in {QueryIntent.EXACT_ENTITY, QueryIntent.MULTI_KEYWORD}

    def _empty_plan(
        self,
        original: str,
        *,
        normalized: str = "",
        decision: IntentDecision | None = None,
    ) -> QueryPlan:
        decision = decision or IntentDecision(QueryIntent.EMPTY, normalized, ("empty",), ("query is empty",))
        empty_filters = StructuredFilters()
        return QueryPlan(
            schema_version=1,
            rules_version=self.rules.config_version,
            original_query=original,
            normalized_query=normalized,
            intent=QueryIntent.EMPTY,
            request=None,
            keywords=(),
            anchor=None,
            filters=empty_filters,
            content_scope="all",
            stat_context="any",
            entity_types=(),
            channels=(),
            coverage_passes=(),
            relationship_enabled=False,
            matched_rules=decision.matched_rules,
            reasons=decision.reasons,
            fallback=False,
            diagnostics={"config_path": str(self.rules.path), "config_sha256": self.rules.sha256},
        )

    def _parse_structured(self, query: str) -> tuple[StructuredFilters, str | None, str | None]:
        stat_field = _first_match(query, self.rules.table("stat_fields"))
        theme = _first_match(query, self.rules.table("themes"))
        relation = _first_match(query, self.rules.table("theme_relations"))
        types = self._infer_entity_types(query)
        subtype = types[0] if types and any(term in query for term in ("类", "类型", "哪类", "哪一类")) else None
        region = next((term for term in self.rules.regions if term in query), None)
        parsed = StructuredFilters(
            theme=theme,
            subtype=subtype,
            relation=relation,
            region=region,
            stat_field=stat_field,
        )
        scope = _first_match(query, self.rules.table("content_scope"))
        context = _first_match(query, self.rules.table("stat_context"))
        return parsed, scope, context

    def _infer_entity_types(self, query: str) -> tuple[str, ...]:
        return _all_matches(query, self.rules.table("entity_types"))

    def _keywords_and_anchor(
        self,
        query: str,
        decision: IntentDecision,
        filters: StructuredFilters,
    ) -> tuple[tuple[str, ...], str | None]:
        if decision.intent is QueryIntent.RELATIONSHIP:
            terms = clean_relation_terms(query, stopwords=self.rules.stopwords)
            return terms, " / ".join(terms) if terms else None
        if decision.intent is QueryIntent.MULTI_KEYWORD:
            terms = remove_standalone_terms(split_query_terms(query), self.rules.stopwords)
            return terms, " ".join(terms) if terms else None

        removal = list(self.rules.terms_for("acquisition"))
        removal.extend(self.rules.terms_for("relationship"))
        removal.extend(self.rules.terms_for("stat"))
        removal.extend(self.rules.terms_for("theme"))
        removal.extend(self.rules.terms_for("type"))
        removal.extend(term for _, terms in self.rules.table("theme_relations").items() for term in terms)
        removal.extend(term for _, terms in self.rules.table("stat_fields").items() for term in terms)
        # Type words are often part of an acquisition target's proper name
        # (for example ``双头剑护符在哪里``).  Remove them only for queries whose
        # intent is actually a type/theme filter, never from an item anchor.
        if decision.intent in {QueryIntent.STRUCTURED_FILTER, QueryIntent.THEME}:
            removal.extend(
                term
                for _, terms in self.rules.table("entity_types").items()
                for term in terms
            )
        removal.extend(term for _, terms in self.rules.table("content_scope").items() for term in terms)
        removal.extend(term for _, terms in self.rules.table("stat_context").items() for term in terms)
        removal.extend(self.rules.terms_for("detail"))
        anchor_text = _replace_cleanup_terms(replace_phrases(query, removal))
        terms = meaningful_terms(anchor_text, stopwords=self.rules.stopwords)
        if decision.intent is QueryIntent.EXACT_ENTITY and anchor_text:
            return (anchor_text,), anchor_text
        if not terms and decision.intent is QueryIntent.EXACT_ENTITY:
            terms = split_query_terms(query)
        anchor = " ".join(terms) if terms else None
        return terms, anchor

    @staticmethod
    def _coverage_plan(
        query: str,
        intent: QueryIntent,
        keywords: tuple[str, ...],
    ) -> tuple[CoveragePass, ...]:
        if not keywords:
            return () if intent is QueryIntent.EMPTY else (CoveragePass((query,), query, False, 0, "full_query"),)
        if intent is not QueryIntent.MULTI_KEYWORD or len(keywords) < 2:
            text = " ".join(keywords)
            return (CoveragePass(keywords, text, False, len(keywords), "full_query"),)

        return (
            CoveragePass(keywords, " ".join(keywords), True, len(keywords), "all_terms"),
            # One OR-style fallback lets the fusion layer rank partial term
            # coverage without an exponential query for every subset.
            CoveragePass(keywords, " ".join(keywords), False, 1, "partial_terms"),
        )


def plan_query(
    request: SearchRequest | str,
    *,
    rules: QueryRules | None = None,
    entity_types: Sequence[str] | str | None = None,
    content_scope: str | None = None,
    stat_context: str | None = None,
    limit: int | None = None,
    filters: StructuredFilters | Mapping[str, Any] | None = None,
) -> QueryPlan:
    """Convenience wrapper around :class:`QueryPlanner`."""

    return QueryPlanner(rules).plan(
        request,
        entity_types=entity_types,
        content_scope=content_scope,
        stat_context=stat_context,
        limit=limit,
        filters=filters,
    )


def parse_structured_filters(
    query: str,
    *,
    rules: QueryRules | None = None,
) -> StructuredFilters:
    """Return only the structured portion of a query interpretation.

    Scope and stat-context are represented on :class:`QueryPlan`; this helper
    is intentionally limited to the existing ``StructuredFilters`` contract.
    """

    normalized = normalize_user_query(query)
    return QueryPlanner(rules)._parse_structured(normalized)[0]


parse_filters = parse_structured_filters


# ``parse_query`` is kept as a readable public alias for callers that do not
# need to distinguish planning from execution.
parse_query = plan_query


__all__ = [
    "CoveragePass",
    "QueryPlan",
    "QueryPlanner",
    "parse_filters",
    "parse_query",
    "parse_structured_filters",
    "plan_query",
]
