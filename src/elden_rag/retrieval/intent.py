"""Versioned, database-free query intent rules for the P1 planner."""

from __future__ import annotations

from dataclasses import dataclass
from enum import Enum
import hashlib
from pathlib import Path
from typing import Any, Mapping
import tomllib

from elden_rag.retrieval.base import StructuredFilters, normalize_query
from elden_rag.retrieval.query import (
    contains_cjk,
    has_explicit_separator,
    looks_like_multi_keyword,
    normalize_user_query,
)


_ROOT = Path(__file__).resolve().parents[3]
_DEFAULT_RULES = _ROOT / "config" / "rag" / "query-rules.toml"


class QueryRulesError(ValueError):
    """Raised when the versioned query rule configuration is invalid."""


class QueryIntent(str, Enum):
    """Stable intent names shared with the P1 golden set."""

    EXACT_ENTITY = "exact_entity"
    ACQUISITION = "acquisition"
    THEME = "theme"
    STRUCTURED_FILTER = "structured_filter"
    LOCATION = "location"
    RELATIONSHIP = "relationship"
    MULTI_KEYWORD = "multi_keyword"
    AMBIGUOUS = "ambiguous"
    EMPTY = "empty"
    GENERIC = "generic"
    ENTITY_DETAIL = "entity_detail"


# Short alias for callers that prefer the name used in design discussions.
Intent = QueryIntent
IntentType = QueryIntent


def _string_tuple(value: Any, *, name: str) -> tuple[str, ...]:
    if value is None:
        return ()
    if not isinstance(value, list) or any(not isinstance(item, str) or not item for item in value):
        raise QueryRulesError(f"{name} must be a non-empty string array")
    return tuple(dict.fromkeys(normalize_user_query(item) for item in value if normalize_user_query(item)))


def _string_table(value: Any, *, name: str) -> tuple[tuple[str, tuple[str, ...]], ...]:
    if not isinstance(value, dict) or not value:
        raise QueryRulesError(f"{name} must be a non-empty TOML table")
    result: list[tuple[str, tuple[str, ...]]] = []
    for key, terms in value.items():
        if not isinstance(key, str) or not key:
            raise QueryRulesError(f"{name} keys must be non-empty strings")
        result.append((key, _string_tuple(terms, name=f"{name}.{key}")))
    return tuple(sorted(result))


@dataclass(frozen=True, slots=True)
class QueryRules:
    """Parsed query rules with a content hash for explainable plans."""

    schema_version: int
    config_version: str
    path: Path
    sha256: str
    terms: tuple[tuple[str, tuple[str, ...]], ...]
    normalization: tuple[tuple[str, tuple[str, ...]], ...]
    stat_fields: tuple[tuple[str, tuple[str, ...]], ...]
    themes: tuple[tuple[str, tuple[str, ...]], ...]
    theme_relations: tuple[tuple[str, tuple[str, ...]], ...]
    entity_types: tuple[tuple[str, tuple[str, ...]], ...]
    content_scope: tuple[tuple[str, tuple[str, ...]], ...]
    stat_context: tuple[tuple[str, tuple[str, ...]], ...]
    regions: tuple[str, ...]
    location_suffixes: tuple[str, ...]
    ambiguity_terms: tuple[str, ...]
    empty_markers: tuple[str, ...]

    @classmethod
    def from_toml(cls, path: Path | str = _DEFAULT_RULES) -> "QueryRules":
        config_path = Path(path).resolve()
        try:
            raw_bytes = config_path.read_bytes()
            raw = tomllib.loads(raw_bytes.decode("utf-8"))
        except (OSError, UnicodeError, tomllib.TOMLDecodeError) as exc:
            raise QueryRulesError(f"invalid query rules {config_path}: {exc}") from exc
        if raw.get("schema_version") != 1:
            raise QueryRulesError("query rules schema_version must equal 1")
        config_version = raw.get("config_version")
        if not isinstance(config_version, str) or not config_version:
            raise QueryRulesError("query rules config_version must be non-empty")
        try:
            terms = _string_table(raw.get("terms"), name="terms")
            normalization_raw = raw.get("normalization")
            if not isinstance(normalization_raw, dict):
                raise QueryRulesError("normalization must be a TOML table")
            raw_separators = normalization_raw.get("separators")
            if not isinstance(raw_separators, list) or any(
                not isinstance(item, str) or not item for item in raw_separators
            ):
                raise QueryRulesError("normalization.separators must be a non-empty string array")
            normalization = (
                ("separators", tuple(dict.fromkeys(raw_separators))),
                ("stopwords", _string_tuple(normalization_raw.get("stopwords"), name="normalization.stopwords")),
            )
            stat_fields = _string_table(raw.get("stat_fields"), name="stat_fields")
            themes = _string_table(raw.get("themes"), name="themes")
            theme_relations = _string_table(raw.get("theme_relations"), name="theme_relations")
            entity_types = _string_table(raw.get("entity_types"), name="entity_types")
            content_scope = _string_table(raw.get("content_scope"), name="content_scope")
            stat_context = _string_table(raw.get("stat_context"), name="stat_context")
            regions_raw = raw.get("regions")
            if not isinstance(regions_raw, dict):
                raise QueryRulesError("regions must be a TOML table")
            regions = _string_tuple(regions_raw.get("terms"), name="regions.terms")
            locations_raw = raw.get("locations")
            if not isinstance(locations_raw, dict):
                raise QueryRulesError("locations must be a TOML table")
            location_suffixes = _string_tuple(locations_raw.get("suffixes"), name="locations.suffixes")
            ambiguity_raw = raw.get("ambiguity")
            if not isinstance(ambiguity_raw, dict):
                raise QueryRulesError("ambiguity must be a TOML table")
            ambiguity_terms = _string_tuple(ambiguity_raw.get("terms"), name="ambiguity.terms")
            empty_raw = raw.get("empty")
            if not isinstance(empty_raw, dict):
                raise QueryRulesError("empty must be a TOML table")
            empty_markers = _string_tuple(empty_raw.get("markers"), name="empty.markers")
        except QueryRulesError:
            raise
        except (TypeError, ValueError) as exc:
            raise QueryRulesError(f"invalid query rules {config_path}: {exc}") from exc
        return cls(
            schema_version=1,
            config_version=config_version,
            path=config_path,
            sha256=hashlib.sha256(raw_bytes).hexdigest(),
            terms=terms,
            normalization=normalization,
            stat_fields=stat_fields,
            themes=themes,
            theme_relations=theme_relations,
            entity_types=entity_types,
            content_scope=content_scope,
            stat_context=stat_context,
            regions=regions,
            location_suffixes=location_suffixes,
            ambiguity_terms=ambiguity_terms,
            empty_markers=empty_markers,
        )

    def table(self, name: str) -> dict[str, tuple[str, ...]]:
        """Return a defensive mapping for one versioned rule table."""

        value = getattr(self, name)
        return dict(value)

    @property
    def stopwords(self) -> tuple[str, ...]:
        return dict(self.normalization)["stopwords"]

    @property
    def separators(self) -> tuple[str, ...]:
        return dict(self.normalization)["separators"]

    def terms_for(self, category: str) -> tuple[str, ...]:
        return dict(self.terms).get(category, ())


def load_query_rules(path: Path | str = _DEFAULT_RULES) -> QueryRules:
    return QueryRules.from_toml(path)


@dataclass(frozen=True, slots=True)
class IntentDecision:
    """Classifier output before filters and coverage planning are applied."""

    intent: QueryIntent
    normalized_query: str
    matched_rules: tuple[str, ...] = ()
    reasons: tuple[str, ...] = ()
    ambiguous_terms: tuple[str, ...] = ()
    fallback: bool = False

    @property
    def intent_name(self) -> str:
        return self.intent.value


class IntentClassifier:
    """Apply prioritized lexical rules without database or model access."""

    def __init__(self, rules: QueryRules | None = None) -> None:
        self.rules = rules or load_query_rules()

    def classify(
        self,
        query: str,
        *,
        entity_types: tuple[str, ...] = (),
        filters: StructuredFilters | Mapping[str, Any] | None = None,
    ) -> IntentDecision:
        normalized = normalize_user_query(query)
        if not normalized:
            return IntentDecision(QueryIntent.EMPTY, normalized, ("empty",), ("query is empty",))

        lowered = normalize_query(normalized)
        if self._contains_any(lowered, self.rules.empty_markers):
            return IntentDecision(
                QueryIntent.EMPTY,
                normalized,
                ("empty_marker",),
                ("query contains a configured no-evidence marker",),
            )

        explicit_filters = (
            StructuredFilters.from_mapping(filters)
            if isinstance(filters, Mapping)
            else filters
        )
        filter_values = explicit_filters.values() if explicit_filters else ()
        if explicit_filters and explicit_filters.relation is not None:
            return IntentDecision(
                QueryIntent.RELATIONSHIP,
                normalized,
                ("explicit_relation_filter",),
                ("relationship filtering was requested explicitly",),
            )
        if explicit_filters and (explicit_filters.theme is not None or explicit_filters.subtype is not None):
            return IntentDecision(
                QueryIntent.THEME,
                normalized,
                ("explicit_theme_filter",),
                ("theme or subtype filtering was requested explicitly",),
            )
        if explicit_filters and (
            explicit_filters.location is not None
            or explicit_filters.region is not None
            or explicit_filters.acquisition_type is not None
        ):
            return IntentDecision(
                QueryIntent.ACQUISITION,
                normalized,
                ("explicit_acquisition_filter",),
                ("location or acquisition filtering was requested explicitly",),
            )
        if self._contains_any(lowered, self.rules.terms_for("relationship")):
            return IntentDecision(
                QueryIntent.RELATIONSHIP,
                normalized,
                ("relationship_cue",),
                ("relationship cue takes precedence over entity lookup",),
            )
        if self._contains_any(lowered, self.rules.terms_for("acquisition")):
            return IntentDecision(
                QueryIntent.ACQUISITION,
                normalized,
                ("acquisition_cue",),
                ("acquisition/location cue selected the acquisition route",),
            )
        if self._contains_any(lowered, self.rules.terms_for("theme")) and not (
            has_explicit_separator(normalized)
            and looks_like_multi_keyword(normalized, stopwords=self.rules.stopwords)
        ):
            return IntentDecision(
                QueryIntent.THEME,
                normalized,
                ("theme_cue",),
                ("theme cue selected the structured theme route",),
            )
        if "location" in entity_types:
            # Selecting the location category does not select one of its homonyms.
            if not filter_values and self._is_bare_ambiguity(normalized, self.rules.ambiguity_terms):
                return IntentDecision(
                    QueryIntent.AMBIGUOUS, normalized, ("ambiguous_entity",),
                    ("the location label still has multiple known interpretations",),
                    ambiguous_terms=(normalized.strip("()（）[]【】 "),),
                )
            return IntentDecision(
                QueryIntent.LOCATION,
                normalized,
                ("location_entity_type",),
                ("the explicit location type selected the location route",),
            )
        if filter_values or self._contains_any(lowered, self.rules.terms_for("stat")) or self._contains_any(lowered, self.rules.terms_for("type")):
            return IntentDecision(
                QueryIntent.STRUCTURED_FILTER,
                normalized,
                ("structured_filter_cue",),
                ("numeric, type, or explicit structured filtering cue",),
            )

        terms = tuple(item for item in normalized.split() if item)
        if looks_like_multi_keyword(normalized, stopwords=self.rules.stopwords):
            return IntentDecision(
                QueryIntent.MULTI_KEYWORD,
                normalized,
                ("explicit_multi_terms",),
                ("multiple CJK terms were explicitly separated",),
            )

        ambiguous = tuple(
            term
            for term in self.rules.ambiguity_terms
            if term and term in lowered
        )
        if ambiguous and self._is_bare_ambiguity(normalized, ambiguous):
            return IntentDecision(
                QueryIntent.AMBIGUOUS,
                normalized,
                ("ambiguous_entity",),
                ("the lexical entity has multiple known interpretations",),
                ambiguous_terms=ambiguous,
            )

        if self._looks_like_location(lowered, entity_types):
            return IntentDecision(
                QueryIntent.LOCATION,
                normalized,
                ("location_shape",),
                ("location type or configured location suffix matched",),
            )

        if self._contains_any(lowered, self.rules.terms_for("detail")):
            return IntentDecision(
                QueryIntent.ENTITY_DETAIL,
                normalized,
                ("entity_detail_cue",),
                ("descriptive entity-detail cue selected semantic evidence retrieval",),
            )

        if self._contains_any(lowered, self.rules.terms_for("question")):
            return IntentDecision(
                QueryIntent.GENERIC,
                normalized,
                ("unknown_question",),
                ("no specialized rule matched; use generic search explicitly",),
                fallback=True,
            )

        if len(terms) == 1 or not has_explicit_separator(normalized) or all(
            not contains_cjk(term) for term in terms
        ):
            return IntentDecision(
                QueryIntent.EXACT_ENTITY,
                normalized,
                ("entity_default",),
                ("single contiguous lexical phrase defaults to exact lookup",),
            )

        return IntentDecision(
            QueryIntent.GENERIC,
            normalized,
            ("generic_fallback",),
            ("no specialized rule matched; use generic search explicitly",),
            fallback=True,
        )

    @staticmethod
    def _contains_any(value: str, terms: tuple[str, ...]) -> bool:
        return any(term and normalize_query(term) in value for term in terms)

    def _looks_like_location(self, query: str, entity_types: tuple[str, ...]) -> bool:
        if "location" in entity_types:
            return True
        if query in self.rules.regions:
            return True
        return any(query.endswith(suffix) for suffix in self.rules.location_suffixes)

    @staticmethod
    def _is_bare_ambiguity(query: str, ambiguous_terms: tuple[str, ...]) -> bool:
        # Parenthetical/base/DLC qualifiers and other trailing entity words are
        # sufficient disambiguators; a bare configured term must stay visible.
        stripped = query.strip("()（）[]【】 ")
        return stripped in ambiguous_terms


def classify_intent(
    query: str,
    *,
    rules: QueryRules | None = None,
    entity_types: tuple[str, ...] = (),
    filters: StructuredFilters | Mapping[str, Any] | None = None,
) -> IntentDecision:
    """Convenience wrapper around :class:`IntentClassifier`."""

    return IntentClassifier(rules).classify(query, entity_types=entity_types, filters=filters)


__all__ = [
    "Intent",
    "IntentType",
    "IntentClassifier",
    "IntentDecision",
    "QueryIntent",
    "QueryRules",
    "QueryRulesError",
    "classify_intent",
    "load_query_rules",
]
