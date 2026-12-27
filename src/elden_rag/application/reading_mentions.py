"""Locate literal display names in prose from one visible entry catalogue."""
from __future__ import annotations

from collections import defaultdict
from dataclasses import dataclass
import re
from string import ascii_lowercase, ascii_uppercase
from threading import Lock
from typing import Literal
from unicodedata import category

from elden_rag.application.catalog import CatalogService
from elden_rag.application.entry_chapters import displayable_record
from elden_rag.application.entry_detail_service import EntryDetailService
from elden_rag.domain.alias_keys import CJK_CHAR
from elden_rag.domain.p0 import StrictModel
from elden_rag.retrieval.pagination import filter_hash, paginate
from elden_rag.storage.detail_repository import DetailReadOnlyRepository
from elden_rag.storage.reading_mentions import english_descriptions, guide_lines


# One code point in, one code point out. Never collapse spaces or punctuation.
_LOWER = str.maketrans(ascii_uppercase, ascii_lowercase)
_JOINERS = "'’ʼ-‐‑.+/"
# A match cannot begin inside a Latin token. Han characters can each begin a name.
_STARTS = re.compile(r"[a-z0-9_]+|[^\sa-z0-9_]")
_DESCRIPTION_KINDS = EntryDetailService._ITEM_LIKE_TYPES | {"ammo"}
_PROPER_NAMES = {"character", "boss", "creature", "other_npc", "npc", "location"}
_MAX_BODY = 4096
_MAX_LABEL = 128
_MAX_LINKS_PER_LANGUAGE = 32


def _word(char: str) -> bool:
    return (char == "_" or category(char).startswith("M")
            or (char.isalnum() and not CJK_CHAR.fullmatch(char)))


def _joined(text: str, edge: int, step: int) -> bool:
    """Reject embedded words and compounds, but allow enclosing quotes."""
    adjacent = edge + step
    if not 0 <= adjacent < len(text) or not _word(text[edge]):
        return False
    char = text[adjacent]
    beyond = adjacent + step
    return _word(char) or (char in _JOINERS and 0 <= beyond < len(text) and _word(text[beyond]))


class MentionMatcher:
    """Index only the supplied bilingual names, never aliases or derived terms."""

    def __init__(self, names: dict[str, tuple[str | None, str | None]]) -> None:
        self._owners: dict[str, str | None] = {}
        self._single_words: dict[str, set[str]] = defaultdict(set)
        widths: dict[str, set[int]] = defaultdict(set)
        for target, labels in names.items():
            for name in labels:
                if not target or not name or not name.isprintable() or name != name.strip():
                    continue
                key = name.translate(_LOWER)
                han = len(CJK_CHAR.findall(key))
                if han:
                    if han < 3:
                        continue
                elif sum("a" <= char <= "z" for char in key) < 4:
                    continue
                elif " " not in key:
                    # A lower-case common noun alone is weak evidence of a title.
                    spellings = self._single_words[key]
                    if any(char.isupper() for char in name):
                        spellings.add(name)
                if self._owners.setdefault(key, target) != target:
                    self._owners[key] = None
                widths[key[:3]].add(len(key))
        self._widths = {prefix: sorted(sizes, reverse=True) for prefix, sizes in widths.items()}

    def find(self, source_id: str, text: str) -> tuple[tuple[str, str, int], ...]:
        """Return target, original spelling and Python code-point offset in reading order."""
        folded = text.translate(_LOWER)
        spans: list[tuple[int, int, str | None]] = []
        for token in _STARTS.finditer(folded):
            start = token.start()
            for width in self._widths.get(folded[start:start + 3], ()):
                end = start + width
                if end > len(text):
                    continue
                key = folded[start:end]
                if key not in self._owners:
                    continue
                if _joined(text, start, -1) or _joined(text, end - 1, 1):
                    continue
                if key in self._single_words and text[start:end] not in self._single_words[key]:
                    continue
                spans.append((start, end, self._owners[key]))
                break

        if not spans:
            return ()
        # Resolve overlaps before dropping ambiguous, self or repeated mentions.
        # Stable sorting gives the leftmost spelling priority at equal lengths.
        covered = bytearray(len(text))
        selected = []
        for start, end, target in sorted(spans, key=lambda span: span[0] - span[1]):
            if any(covered[start:end]):
                continue
            covered[start:end] = b"\x01" * (end - start)
            if target is not None and target != source_id:
                selected.append((start, end, target))
        first: dict[str, tuple[str, str, int]] = {}
        for start, end, target in sorted(selected):
            first.setdefault(target, (target, text[start:end], start))
        return tuple(first.values())


class UnknownMentionEntry(LookupError):
    pass


class Mention(StrictModel):
    id: str
    text: str
    language: Literal["zh", "en"]
    start: int  # UTF-16 code units in the displayed, trimmed description


class MentionSource(StrictModel):
    id: str
    name: str
    name_en: str | None
    entity_type: str


class IncomingMentions(StrictModel):
    total: int = 0
    items: tuple[MentionSource, ...] = ()
    next_cursor: str | None = None


class ReadingMentions(StrictModel):
    dataset_id: str
    build_id: str
    entity_id: str
    availability: Literal["available", "empty", "no_data"] = "no_data"
    outgoing: tuple[Mention, ...] = ()
    incoming: IncomingMentions = IncomingMentions()


def _label(value: str | None, article: str) -> str | None:
    if (not value or value == article or value == "[redacted]" or len(value) > _MAX_LABEL
            or not value.isprintable() or EntryDetailService._safe_text(value) != value):
        return None
    return value


def _english_body(raw: str, title: str | None) -> str:
    text = EntryDetailService._safe_text(raw)
    if not text or text == "[redacted]" or EntryDetailService._evidence_language(text) != "en":
        return ""
    # Mirror stripLeadingTitle in entry-detail/registry.ts, including spirit ashes.
    heading, _, rest = text.partition("\n\n")
    if title and rest.strip() and heading.strip().lower() in (title.lower(), title.lower() + " ashes"):
        return rest.strip()
    return text


@dataclass(frozen=True, slots=True)
class _Index:
    articles: frozenset[str]
    outgoing: dict[str, tuple[Mention, ...]]
    incoming: dict[str, set[str]]
    sources: dict[str, MentionSource]


def _listed(catalog: CatalogService, key: str) -> bool:
    return catalog.article_for_member(key) == key and key in catalog.member_ids.get(key, ())


def _build(catalog: CatalogService, repo: DetailReadOnlyRepository) -> _Index:
    # Use the canonical browse type even for identities containing several types.
    types = {
        row["id"]: row["type"] for row in catalog._sorted_rows
        if displayable_record(row) and _listed(catalog, row["id"])
        and 0 < len(row["id"]) <= 256 and row["id"].isprintable() and row["id"] == row["id"].strip()
    }
    names: dict[str, tuple[str, str | None]] = {}
    descriptions: dict[str, str] = {}
    excluded = guide_lines(repo)
    for row in repo.iter_catalog_entities():
        key = row["entity_id"]
        if key not in types or not displayable_record(row):
            continue
        kind = EntryDetailService.classify_entity(row.get("entity_type"), row.get("subcategory"))
        label = _label(catalog.article_names[key], key)
        if kind == "unknown" or not label:
            continue
        names[key] = (label, _label(catalog.article_names_en.get(key), key))
        if kind not in _DESCRIPTION_KINDS:
            continue
        body = EntryDetailService._safe_text(row.get("description"))
        if not body or body == "[redacted]" or len(body) > _MAX_BODY:
            continue
        lines = excluded.get(key)
        if excluded and any(member != key and member in excluded for member in catalog.member_ids[key]):
            lines = {line for member in repo.article_member_ids(key) for line in excluded.get(member, ())}
        if lines:
            body = "\n".join(line for line in body.splitlines() if line not in lines).strip()
        if body:
            descriptions[key] = body

    matcher = MentionMatcher(names)
    english = english_descriptions(repo, set(descriptions))
    outgoing = {}
    sources = {}
    incoming: dict[str, set[str]] = defaultdict(set)
    for key, body in descriptions.items():
        title, title_en = names[key]
        translated = _english_body(english.get(key, ""), title_en)
        links: list[Mention] = []
        seen: set[str] = set()
        for language, text in (("zh", body), ("en", translated)):
            if not text or len(text) > _MAX_BODY:
                continue
            used = 0
            for target, literal, pos in matcher.find(key, text):
                # A capitalised equipment word at the start of a sentence can
                # denote a category. Require corroboration in the other text.
                if (literal.isascii() and literal.isalpha() and types[target] not in _PROPER_NAMES
                        and target not in seen):
                    continue
                links.append(Mention(
                    id=target, text=literal, language=language,
                    start=len(text[:pos].encode("utf-16-le")) // 2,
                ))
                seen.add(target)
                incoming[target].add(key)
                used += 1
                if used == _MAX_LINKS_PER_LANGUAGE:
                    break
        if links:
            outgoing[key] = tuple(links)
            sources[key] = MentionSource(id=key, name=title, name_en=title_en, entity_type=types[key])
    # Neither the text nor the matching dictionary survives the cold read.
    return _Index(frozenset(names), outgoing, dict(incoming), sources)


class ReadingMentionsReader:
    """One lazily built index per mounted application. Never cache authorisation."""

    def __init__(self) -> None:
        self._lock = Lock()
        self._index: _Index | None = None
        self._catalog: CatalogService | None = None
        self._repo: DetailReadOnlyRepository | None = None
        self._binding: tuple | None = None

    def read(
        self, catalog: CatalogService, repo: DetailReadOnlyRepository, *, dataset_id: str,
        entity_id: str, permitted: bool, limit: int, cursor: str | None,
    ) -> ReadingMentions:
        center = catalog.article_for_member(entity_id)
        if center is None:
            raise UnknownMentionEntry("unknown entry")
        result = ReadingMentions(dataset_id=dataset_id, entity_id=entity_id, build_id=repo.build_id)
        if (not permitted or center != entity_id or catalog.repository is not repo
                or catalog.build_id != repo.build_id or getattr(catalog, "_closed", False)
                or getattr(repo, "_closed", False) or not _listed(catalog, center)):
            return result

        digest = repo.manifest["database_sha256"]
        binding = (dataset_id, repo.build_id, digest, repo.verified_database_identity, catalog._all_entity_ids)
        with self._lock:
            if (self._index is None or self._catalog is not catalog or self._repo is not repo
                    or self._binding != binding):
                self._index = _build(catalog, repo)
                self._catalog, self._repo, self._binding = catalog, repo, binding
            index = self._index
        if center not in index.articles:
            return result
        links = tuple(link for link in index.outgoing.get(center, ()) if _listed(catalog, link.id))
        page = paginate(
            (key for key in index.incoming.get(center, ()) if _listed(catalog, key)),
            limit=limit, cursor=cursor, build_id=repo.build_id,
            group="reading-mentions", key=lambda eid: (eid,),
            filter_hash_value=filter_hash((dataset_id, digest, center)),
        )
        return result.model_copy(update={
            "availability": "available" if links or page.total else "empty",
            "outgoing": links,
            "incoming": IncomingMentions(
                total=page.total, items=tuple(index.sources[key] for key in page.items), next_cursor=page.next_cursor,
            ),
        })
