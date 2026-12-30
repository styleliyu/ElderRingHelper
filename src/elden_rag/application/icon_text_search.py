"""Narrow icon bindings to words belonging to the same visible catalogue member."""
from __future__ import annotations

from collections import defaultdict
from collections.abc import Callable, Mapping
from dataclasses import dataclass
from weakref import WeakKeyDictionary, ref

from elden_rag.application.catalog import CatalogService
from elden_rag.application.entry_chapters import displayable_record
from elden_rag.application.entry_detail_service import EntryDetailService
from elden_rag.application.mechanic_presentation import player_mechanic_text
from elden_rag.application.reading_mentions import _english_body, _word
from elden_rag.domain.mod_items import ModItem
from elden_rag.retrieval.base import normalize_query
from elden_rag.storage import ReadOnlyRepository
from elden_rag.storage.reading_mentions import english_descriptions, guide_lines


def _text(value: str | None) -> str:
    text = EntryDetailService._safe_text(value)
    return normalize_query(text).replace("’", "'") if text and text != "[redacted]" else ""


def _matches_term(text: str, term: str) -> bool:
    """Match English prefixes at word starts and retain substring search for other scripts."""
    if not "a" <= term[0] <= "z":
        return term in text
    start = text.find(term)
    while start > 0 and _word(text[start - 1]):
        start = text.find(term, start + 1)
    return start >= 0


def _listed(catalog: CatalogService, eid: str) -> bool:
    members = getattr(catalog, "member_ids", None)
    return (
        eid in catalog.article_names
        and (members is None or eid in members.get(eid, ()))
        and (not hasattr(catalog, "article_for_member") or catalog.article_for_member(eid) == eid)
    )


def visible_icon_source(catalog: CatalogService, eid: str) -> bool:
    """An image URL or an old index row does not grant access to a withdrawn entry."""
    if not _listed(catalog, eid) or getattr(catalog, "_closed", False):
        return False
    rows = getattr(catalog, "_sorted_rows", None)
    return rows is None or any(row["id"] == eid and displayable_record(row) for row in rows)


def visible_icon_members(catalog: CatalogService, ids: frozenset[str]) -> frozenset[str]:
    """Recheck a whole result set in one pass, including shared-icon siblings."""
    rows = getattr(catalog, "_sorted_rows", None)
    if getattr(catalog, "_closed", False):
        return frozenset()
    if rows is None:
        return frozenset(eid for eid in ids if _listed(catalog, eid))
    return frozenset(
        row["id"] for row in rows
        if row["id"] in ids and displayable_record(row) and _listed(catalog, row["id"])
    )


@dataclass(frozen=True, slots=True)
class _Fields:
    zh: str
    en: str | None
    text: str


def _local_fields(
    catalog: CatalogService, indexed: frozenset[str], *, guide: bool,
) -> dict[str, _Fields]:
    """Read immutable labels and overview prose once, without querying individual entries."""
    repo = catalog.repository
    fields: dict[str, list[str]] = defaultdict(list)
    alias_rows = getattr(repo, "iter_alias_records", None)
    if alias_rows:
        for row in alias_rows():
            eid = row["entity_id"]
            if eid not in indexed or row.get("alias_type", "alias") not in (
                "alias", "form_alias", "shared_alias", "evidence_alias",
            ) or not displayable_record(row):
                continue
            label = row.get("alias") or row.get("alias_text")
            if row.get("entity_type") == "mechanic":
                label = player_mechanic_text(label)
            fields[eid].append(_text(label))
    # Only the locally mounted, checked guide cards may supply guide descriptions.
    if not guide:
        native = isinstance(repo, ReadOnlyRepository)
        hidden = guide_lines(repo) if native else {}
        entities = getattr(repo, "iter_catalog_entities", None) or repo.iter_entities
        owners = set()
        for row in entities():
            eid = row["entity_id"]
            if eid not in indexed or not displayable_record(row):
                continue
            description = EntryDetailService._safe_text(row.get("description"))
            if not description or description == "[redacted]":
                continue
            if row.get("entity_type") == "mechanic":
                description = player_mechanic_text(description)
            if hidden and description:
                excluded = {line for mid in catalog.member_ids.get(eid, ()) for line in hidden.get(mid, ())}
                description = "\n".join(line for line in description.splitlines() if line not in excluded)
            if description and description.strip():
                fields[eid].append(_text(description))
                owners.add(eid)
        # The catalogue's full-text column can include unowned English mentions.
        # Native articles use the same explicit ownership checks as reading links.
        if native:
            descriptions = english_descriptions(repo, owners).items()
        else:
            descriptions = getattr(repo, "iter_catalog_descriptions", lambda: ())()
        for eid, text in descriptions:
            if eid in owners:
                fields[eid].append(_text(_english_body(text, catalog.article_names_en.get(eid))))
    result = {}
    for eid in indexed.intersection(catalog.article_names):
        zh, en = catalog.article_names[eid], catalog.article_names_en.get(eid)
        parts = [_text(zh), _text(en), *fields.get(eid, ())]
        result[eid] = _Fields(zh, en, "\n".join(parts))
    return result


@dataclass(frozen=True, slots=True)
class _CachedFields:
    reader: Callable[[], object | None]
    build: str
    indexed: frozenset[str]
    guide: bool
    fields: dict[str, _Fields]


def _reader_ref(reader: object) -> Callable[[], object | None]:
    try:
        return ref(reader)
    except TypeError:
        # Some lightweight adapters do not support weak references. Keep identity
        # (never a reusable id) within the lifetime of their catalogue's slot.
        return lambda: reader


class IconTextIndex:
    """One mounted target's static text only. Never retain a request or a source image."""

    def __init__(self) -> None:
        self._cache: WeakKeyDictionary[CatalogService, _CachedFields] = WeakKeyDictionary()

    def match(
        self, catalog: CatalogService, indexed: frozenset[str], allowed: frozenset[str], *,
        query: str, public: bool, guide: bool, cards: Mapping[str, ModItem] | None,
    ) -> frozenset[str]:
        phrase = normalize_query(query).replace("’", "'")
        terms = sorted(set(phrase.split()), key=len, reverse=True)
        candidates = indexed.intersection(allowed, catalog.article_names)
        if not candidates or not terms:
            return frozenset()
        repo = catalog.repository
        build = catalog.build_id
        local = not public and not getattr(repo, "public_only", False)

        def current() -> bool:
            return (
                catalog.repository is repo and catalog.build_id == repo.build_id == build
                and not getattr(catalog, "_closed", False) and not getattr(repo, "_closed", False)
                and (not local or not getattr(repo, "public_only", False))
            )

        if not current():
            return frozenset()
        # A skill can mention the full name of a weapon that shares its icon.
        # Resolve a visible title before facets so a filtered-out owner cannot
        # turn its sibling's incidental mention into a substitute result.
        # A listed title can lack an image in this edition. Establish title
        # ownership across the catalogue before intersecting with the image index.
        titles = frozenset(catalog._named_articles([phrase, phrase.replace("'", "’")]))
        if titles:
            exact = frozenset(eid for eid in visible_icon_members(catalog, titles) if phrase in (
                _text(catalog.article_names[eid]), _text(catalog.article_names_en.get(eid)),
            ))
            if exact:
                return exact.intersection(candidates) if current() else frozenset()
        private: dict[str, _Fields] = {}
        if local:
            with catalog.lock:
                if not current():
                    return frozenset()
                cache = self._cache.get(catalog)
                if (cache is None or cache.reader() is not repo or cache.build != build
                        or cache.indexed != indexed or cache.guide != guide):
                    fields = _local_fields(catalog, indexed, guide=guide)
                    if not current():
                        return frozenset()
                    cache = _CachedFields(_reader_ref(repo), build, indexed, guide, fields)
                    self._cache[catalog] = cache
                private = cache.fields
        matches = set()
        for row in catalog._sorted_rows:
            eid = row["id"]
            if eid not in candidates:
                continue
            zh, en = catalog.article_names[eid], catalog.article_names_en.get(eid)
            saved = private.get(eid)
            card = cards.get(eid) if guide and cards and saved else None
            if saved and saved.zh == zh and saved.en == en and (not guide or card is not None):
                text = saved.text
                if card is not None:
                    text = "\n".join((text, _text(card.summary_zh), _text(card.summary_en)))
            else:
                text = _text(zh) + "\n" + _text(en)
            if (all(_matches_term(text, term) for term in terms)
                    and displayable_record(row) and _listed(catalog, eid)):
                matches.add(eid)
        return frozenset(matches) if current() else frozenset()
