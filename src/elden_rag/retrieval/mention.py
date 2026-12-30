"""Deterministic mention and entity/form anchor resolution.

The resolver is deliberately metadata-only.  It does not know anything about
evaluation labels and it never performs fuzzy or model-based entity linking.
Its job is to turn a normalized natural-language query into auditable hints for
the retrieval planner.  Ordinary identity mentions remain identity anchors;
only an unambiguous form alias is promoted to a form anchor.
"""

from __future__ import annotations

from collections import defaultdict
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass
from functools import cached_property
from typing import Any

from elden_rag.domain.alias_keys import CJK_CHAR, alias_text, compact_alias_key
from elden_rag.retrieval.base import SearchRequest, current_reader, current_record, normalize_query
from elden_rag.retrieval.name_terms import RegionalTitle, current_alias, regional_title


_FORM_CONTEXT = frozenset({"形态", "形式", "状态", "身份", "本体", "名字是", "名称是"})
_GENERIC_FORM_PREFIXES = (
    "魔女",
    "骑士",
    "半狼",
    "战士",
    "女王",
    "王",
    "龙",
    "法师",
    "贤者",
)


def _normalise(value: Any) -> str:
    return normalize_query(str(value or ""))


def _is_short_alias(value: str) -> bool:
    compact = compact_alias_key(value)
    if not compact:
        return True
    if all(CJK_CHAR.fullmatch(character) for character in compact):
        return len(compact) < 3
    return len(compact) < 4


def _inside_word(query: str, position: int) -> bool:
    """Check the original spacing after locating a compact alias."""
    if position <= 0 or position >= len(query):
        return False
    pair = query[position - 1:position + 1]
    return pair.isalnum() and not CJK_CHAR.search(pair)


def _form_suffixes(name: str) -> tuple[str, ...]:
    """Return conservative suffixes for non-primary form names.

    Source aliases already contain full form aliases.  This small derivation
    only handles a common Chinese title-plus-name shape such as
    ``魔女蕾娜`` -> ``蕾娜`` and is used for non-primary forms only.
    """

    compact = "".join(name.split())
    values: list[str] = []
    for prefix in _GENERIC_FORM_PREFIXES:
        if compact.startswith(prefix) and len(compact) - len(prefix) >= 2:
            suffix = compact[len(prefix) :]
            if suffix not in values:
                values.append(suffix)
    return tuple(values)


@dataclass(frozen=True, slots=True)
class MentionMatch:
    """One non-overlapping alias mention in a normalized query."""

    text: str
    normalized_text: str
    start: int
    end: int
    entity_ids: tuple[str, ...]
    identity_ids: tuple[str, ...]
    form_ids: tuple[str, ...]
    alias_types: tuple[str, ...]
    kind: str
    confidence: str
    reason: str

    def as_dict(self) -> dict[str, Any]:
        return {
            "text": self.text,
            "normalized_text": self.normalized_text,
            "span": [self.start, self.end],
            "entity_ids": list(self.entity_ids),
            "identity_ids": list(self.identity_ids),
            "form_ids": list(self.form_ids),
            "alias_types": list(self.alias_types),
            "kind": self.kind,
            "confidence": self.confidence,
            "reason": self.reason,
        }


@dataclass(frozen=True, slots=True)
class MentionResolution:
    """Planner-facing mention resolution with stable, JSON-friendly fields."""

    query: str
    mentions: tuple[MentionMatch, ...] = ()
    entity_anchor_ids: tuple[str, ...] = ()
    identity_anchor_ids: tuple[str, ...] = ()
    form_anchor_ids: tuple[str, ...] = ()
    ambiguous_terms: tuple[str, ...] = ()
    confidence: str = "none"
    reasons: tuple[str, ...] = ()

    @property
    def has_form_anchor(self) -> bool:
        return bool(self.form_anchor_ids)

    @property
    def has_hard_anchor(self) -> bool:
        return bool(self.entity_anchor_ids or self.form_anchor_ids)

    def as_dict(self) -> dict[str, Any]:
        return {
            "query": self.query,
            "mentions": [mention.as_dict() for mention in self.mentions],
            "entity_anchor_ids": list(self.entity_anchor_ids),
            "identity_anchor_ids": list(self.identity_anchor_ids),
            "form_anchor_ids": list(self.form_anchor_ids),
            "ambiguous_terms": list(self.ambiguous_terms),
            "confidence": self.confidence,
            "reasons": list(self.reasons),
        }


@dataclass(frozen=True, slots=True)
class _AliasEntry:
    entity_id: str
    alias: str
    alias_type: str
    identity_id: str | None
    form_id: str | None
    identity_primary: bool
    derived: bool = False


class MentionResolver:
    """Resolve longest, non-overlapping aliases from immutable repository data."""

    def __init__(
        self,
        repository: Any | None = None,
        *,
        aliases: Iterable[Mapping[str, Any]] | None = None,
        entities: Mapping[str, Mapping[str, Any]] | Iterable[Mapping[str, Any]] | None = None,
        min_short_alias_length: int = 2,
    ) -> None:
        if min_short_alias_length < 1:
            raise ValueError("min_short_alias_length must be positive")
        self._repository = None
        if (
            repository is not None
            and aliases is None
            and entities is None
            and hasattr(repository, "find_alias_mentions")
            and hasattr(repository, "non_primary_form_entities")
        ):
            # Query the immutable indexed repository on demand.  The former
            # eager path decoded every entity and alias (including source
            # payloads) during service startup and consumed most of P2.2's
            # non-model cold budget.
            self._repository = repository
            self.entities = {}
            self.min_short_alias_length = int(min_short_alias_length)
            self._aliases = {}
            self._ordered_aliases = ()
            return
        if repository is not None:
            if aliases is None and hasattr(repository, "iter_alias_records"):
                aliases = tuple(repository.iter_alias_records())
            if entities is None and hasattr(repository, "iter_entities"):
                entities = tuple(repository.iter_entities())
        entity_map: dict[str, Mapping[str, Any]] = {}
        if isinstance(entities, Mapping):
            entity_map = {str(key): value for key, value in entities.items()}
        elif entities is not None:
            entity_map = {
                str(value.get("entity_id")): value
                for value in entities
                if value.get("entity_id")
            }
        self.entities = entity_map
        self.min_short_alias_length = int(min_short_alias_length)
        grouped: dict[str, list[_AliasEntry]] = defaultdict(list)

        for raw in aliases or ():
            entity_id = str(raw.get("entity_id") or "")
            normalized = _normalise(raw.get("normalized_alias") or raw.get("alias"))
            if not entity_id or not normalized:
                continue
            entity = entity_map.get(entity_id, {})
            entry = _AliasEntry(
                entity_id=entity_id,
                alias=str(raw.get("alias") or normalized),
                alias_type=str(raw.get("alias_type") or "alias"),
                identity_id=self._optional_text(entity.get("identity_id")),
                form_id=self._optional_text(entity.get("form_id")),
                identity_primary=bool(entity.get("identity_primary")),
            )
            grouped[normalized].append(entry)

        # A few repository/test doubles do not expose names in aliases.  Add
        # them as metadata aliases without replacing source alias provenance.
        for entity_id, entity in entity_map.items():
            for field, alias_type in (("name_zh", "name_zh"), ("name_en", "name_en")):
                normalized = _normalise(entity.get(field))
                if not normalized:
                    continue
                grouped[normalized].append(
                    _AliasEntry(
                        entity_id=entity_id,
                        alias=str(entity.get(field)),
                        alias_type=alias_type,
                        identity_id=self._optional_text(entity.get("identity_id")),
                        form_id=self._optional_text(entity.get("form_id")),
                        identity_primary=bool(entity.get("identity_primary")),
                    )
                )
            # Only non-primary forms get a derived short form alias.  A
            # shared identity alias such as 菈妮 must remain identity-level.
            if entity.get("form_id") and not bool(entity.get("identity_primary")):
                for suffix in _form_suffixes(str(entity.get("name_zh") or "")):
                    normalized = _normalise(suffix)
                    grouped[normalized].append(
                        _AliasEntry(
                            entity_id=entity_id,
                            alias=suffix,
                            alias_type="derived_form_alias",
                            identity_id=self._optional_text(entity.get("identity_id")),
                            form_id=self._optional_text(entity.get("form_id")),
                            identity_primary=False,
                            derived=True,
                        )
                    )

        self._aliases = {
            key: tuple(
                sorted(
                    set(values),
                    key=lambda value: (
                        value.entity_id,
                        value.alias_type,
                        value.alias,
                    ),
                )
            )
            for key, values in grouped.items()
            if key
        }
        variants: dict[str, list[str]] = defaultdict(list)
        for alias in self._aliases:
            variants[compact_alias_key(alias)].append(alias)
        self._ordered_aliases = tuple(
            (key, tuple(sorted(variants[key]))) for key in sorted(variants, key=lambda value: (-len(value), value))
        )

    def _select_spelling(self, variants: tuple[str, ...], text: str) -> tuple[str, tuple[_AliasEntry, ...]]:
        """Prefer the literal spelling. Preserve ties when punctuation erased a distinction."""
        if text in variants:
            return text, self._aliases[text]
        if len(variants) > 1:
            compact = text.replace(" ", "")
            literal = tuple(name for name in variants if name.replace(" ", "") == compact)
            if literal:
                variants = literal
            else:
                ranges = alias_text(text).title_ranges
                variants = tuple(name for name in variants if alias_text(name).title_ranges == ranges) or variants
        if len(variants) == 1:
            return variants[0], self._aliases[variants[0]]
        return text, tuple(entry for name in variants for entry in self._aliases[name])

    def entities_for_ids(self, entity_ids: tuple[str, ...]) -> Mapping[str, Mapping[str, Any]]:
        if self._repository is not None:
            if not current_reader(self._repository):
                return {}
            rows = self._repository.get_entities_many(entity_ids)
            if not current_reader(self._repository):
                return {}
            return {key: rows[key] for key in entity_ids if current_record(self._repository, rows.get(key), key)}
        return {key: self.entities[key] for key in entity_ids if key in self.entities}

    def regional_title(self, request: SearchRequest) -> RegionalTitle | None:
        finder = getattr(self._repository, "find_name_contains", None)
        if not callable(finder) or getattr(self._repository, "public_only", False) or not current_reader(self._repository):
            return None
        return regional_title(request, finder, repository=self._repository)

    @staticmethod
    def _optional_text(value: Any) -> str | None:
        text = str(value).strip() if value is not None else ""
        return text or None

    def whole_name(self, text: str) -> MentionMatch | None:
        """A bound name slot can use single-character titles omitted by substring indexes."""
        value = _normalise(text)
        if len(value) == 1 and CJK_CHAR.fullmatch(value):
            by_alias = getattr(self._repository, "find_entities_by_alias", None)
            if callable(by_alias):
                if not current_reader(self._repository):
                    return None
                entities = [row for row in by_alias(value)
                            if current_record(self._repository, row, row.get("entity_id"))]
                if not current_reader(self._repository):
                    return None
                resolver = MentionResolver(entities=entities, min_short_alias_length=1)
                return resolver.whole_name(value)
            entries = self._aliases.get(value)
            return self._make_match(value, value, 0, len(value), entries, form_context=False) if entries else None
        return next((m for m in self.resolve(value).mentions if m.start == 0 and m.end == len(value)), None)

    def resolve(self, query: str) -> MentionResolution:
        normalized_query = _normalise(query)
        if not normalized_query:
            return MentionResolution(query="")
        if self._repository is not None:
            if not current_reader(self._repository):
                return MentionResolution(query=normalized_query)
            matches = tuple(
                value for value in self._repository.find_alias_mentions(normalized_query)
                if current_alias(self._repository, value)
            )
            aliases = tuple(
                {
                    "entity_id": str(value["entity_id"]),
                    "alias": str(value["alias"]),
                    "alias_type": str(value["alias_type"]),
                }
                for value in matches
            )
            entity_map = {
                str(value["entity_id"]): value["entity"]
                for value in matches
            }
            compact_query = compact_alias_key(normalized_query)
            for suffix, entities in self._derived_form_entities.items():
                if suffix in compact_query:
                    for entity in entities:
                        if current_record(self._repository, entity, entity.get("entity_id")):
                            entity_map.setdefault(str(entity["entity_id"]), entity)
            if not current_reader(self._repository):
                return MentionResolution(query=normalized_query)
            resolver = MentionResolver(
                aliases=aliases,
                entities=entity_map,
                min_short_alias_length=self.min_short_alias_length,
            )
            return resolver.resolve(normalized_query)
        source = alias_text(normalized_query)
        compact_query = source.key
        form_context = any(term in normalized_query for term in _FORM_CONTEXT)
        matches: list[MentionMatch] = []
        occupied: list[tuple[int, int]] = []
        for compact_alias, variants in self._ordered_aliases:
            if len(compact_alias) < self.min_short_alias_length:
                continue
            if _is_short_alias(compact_alias) and not form_context and compact_alias != compact_query:
                # Short aliases can still be exact whole-query anchors.
                continue
            offset = compact_query.find(compact_alias)
            matched_spellings: set[str] = set()
            while offset >= 0:
                end = offset + len(compact_alias)
                span = source.span(offset, end)
                if (span is None or _inside_word(normalized_query, span[0])
                        or _inside_word(normalized_query, span[1])):
                    offset = compact_query.find(compact_alias, offset + 1)
                    continue
                if not any(offset < right and end > left for left, right in occupied):
                    left, right = span
                    alias, entries = self._select_spelling(variants, normalized_query[left:right])
                    if alias in matched_spellings:
                        offset = compact_query.find(compact_alias, offset + 1)
                        continue
                    match = self._make_match(
                        normalized_query,
                        alias,
                        left,
                        right,
                        entries,
                        form_context=form_context,
                    )
                    matches.append(match)
                    occupied.append((offset, end))
                    if len(variants) == 1:
                        break
                    matched_spellings.add(alias)
                offset = compact_query.find(compact_alias, offset + 1)

        matches.sort(key=lambda value: (value.start, -(value.end - value.start), value.normalized_text))
        entity_ids: list[str] = []
        identity_ids: list[str] = []
        form_ids: list[str] = []
        ambiguous: list[str] = []
        reasons: list[str] = []
        for match in matches:
            if match.kind == "ambiguous":
                ambiguous.append(match.normalized_text)
                reasons.append(match.reason)
                continue
            if match.kind == "form":
                # The planner's form anchor is an entity boundary, not an
                # opaque form label.  This lets downstream channels suppress
                # the sibling without having to perform a second fuzzy join.
                form_ids.extend(match.entity_ids)
            elif match.kind == "entity":
                entity_ids.extend(match.entity_ids)
            elif match.kind == "identity":
                identity_ids.extend(match.identity_ids)
            reasons.append(match.reason)

        # Conflicting explicit forms are unsafe to hard-anchor.  Keep the
        # mentions for diagnostics, but expose only an ambiguity to the plan.
        if len(set(form_ids)) > 1:
            ambiguous.extend(form_ids)
            form_ids.clear()
            reasons.append("multiple form anchors conflict; hard anchoring disabled")

        unique_entities = tuple(dict.fromkeys(entity_ids))
        unique_identities = tuple(dict.fromkeys(identity_ids))
        unique_forms = tuple(dict.fromkeys(form_ids))
        if ambiguous:
            confidence = "ambiguous"
        elif unique_forms or unique_entities:
            confidence = "high" if any(match.confidence == "high" for match in matches) else "medium"
        elif unique_identities:
            confidence = "medium"
        else:
            confidence = "none"
        return MentionResolution(
            query=normalized_query,
            mentions=tuple(matches),
            entity_anchor_ids=unique_entities,
            identity_anchor_ids=unique_identities,
            form_anchor_ids=unique_forms,
            ambiguous_terms=tuple(dict.fromkeys(ambiguous)),
            confidence=confidence,
            reasons=tuple(dict.fromkeys(reasons)),
        )

    @cached_property
    def _derived_form_entities(self) -> Mapping[str, tuple[Mapping[str, Any], ...]]:
        # Repository contents are immutable for this resolver's lifetime.
        # Cache only the forms with derived suffixes; rebuilding aliases for
        # thousands of unrelated affinity forms on every request is wasteful.
        grouped: dict[str, list[Mapping[str, Any]]] = defaultdict(list)
        for entity in self._repository.non_primary_form_entities():
            for suffix in _form_suffixes(str(entity.get("name_zh") or "")):
                key = compact_alias_key(_normalise(suffix))
                if len(key) >= self.min_short_alias_length:
                    grouped[key].append(entity)
        return {key: tuple(values) for key, values in grouped.items()}

    def _make_match(
        self,
        query: str,
        alias: str,
        start: int,
        end: int,
        entries: Sequence[_AliasEntry],
        *,
        form_context: bool,
    ) -> MentionMatch:
        entity_ids = tuple(dict.fromkeys(entry.entity_id for entry in entries))
        identity_ids = tuple(dict.fromkeys(entry.identity_id for entry in entries if entry.identity_id))
        form_ids = tuple(dict.fromkeys(entry.form_id for entry in entries if entry.form_id))
        alias_types = tuple(dict.fromkeys(entry.alias_type for entry in entries))
        is_form_alias = any(
            entry.form_id and (
                entry.alias_type in {"form_alias", "derived_form_alias"}
                or entry.derived
            )
            for entry in entries
        )
        identities = set(identity_ids)
        forms = set(form_ids)
        if is_form_alias and len(forms) == 1 and len(entity_ids) == 1:
            kind = "form"
            confidence = "high" if "form_alias" in alias_types or not _is_short_alias(alias) else "medium"
            reason = f"explicit form alias matched: {alias}"
        elif len(identities) == 1 and all(entry.identity_id for entry in entries):
            kind = "identity"
            confidence = "medium"
            reason = f"shared identity alias matched: {alias}"
        elif len(entity_ids) == 1:
            kind = "entity"
            confidence = "high" if not _is_short_alias(alias) or alias == query else "medium"
            reason = f"entity alias matched: {alias}"
        elif len(entity_ids) > 1:
            kind = "ambiguous"
            confidence = "ambiguous"
            reason = f"same-length alias remains ambiguous: {alias}"
        else:
            kind = "none"
            confidence = "none"
            reason = f"alias metadata has no resolvable entity: {alias}"
        if form_context and kind == "identity" and len(forms) == 1 and len(entity_ids) == 1:
            kind = "form"
            confidence = "medium"
            reason = f"form context promoted an unambiguous alias: {alias}"
        return MentionMatch(
            text=query[start:end],
            normalized_text=alias,
            start=start,
            end=end,
            entity_ids=entity_ids,
            identity_ids=identity_ids,
            form_ids=form_ids,
            alias_types=alias_types,
            kind=kind,
            confidence=confidence,
            reason=reason,
        )


__all__ = ["MentionMatch", "MentionResolution", "MentionResolver"]
