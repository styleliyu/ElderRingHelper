"""Match separate words in one visible formal name, optionally qualified by a region."""
from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
import re
from typing import Any

from elden_rag.retrieval.acquisition_language import region_names
from elden_rag.retrieval.base import SearchRequest, content_scope_allows, normalize_query


_CJK = re.compile(r"[\u3400-\u9fff]+")
_WORD = re.compile(r"[a-z]+(?:['’-][a-z]+)*")
_Finder = Callable[..., tuple[dict[str, Any], ...]]


def _matches(title: str, terms: tuple[str, ...]) -> bool:
    # Longest first so a shared substring cannot count as two separate hits.
    text = normalize_query(title).replace("’", "'")
    for term in sorted(terms, key=len, reverse=True):
        if term.isascii() or "’" in term:
            pattern = r"(?<![a-z0-9])" + re.escape(term.replace("’", "'")) + r"(?![a-z0-9])"
            match = re.search(pattern, text)
            if not match:
                return False
            start = match.start()
        else:
            start = text.find(term)
            if start < 0:
                return False
        text = text[:start] + " " + text[start + len(term):]
    return True


def title_matches(request: SearchRequest, finder: _Finder, terms: tuple[str, ...]) -> list[dict[str, Any]]:
    """Fetch one scoped name posting, then verify all words on that same member."""
    if not terms or len(terms) > 10 or len(set(terms)) != len(terms):
        return []
    if len(terms) == 1 and len(terms[0]) < 3:
        return []
    if not all(_CJK.fullmatch(term) or _WORD.fullmatch(term) for term in terms):
        return []
    # A possessive suffix can use either apostrophe in the source name.
    seed = max((part for term in terms for part in re.split("['’]", term)), key=len)
    allowed = request.allowed_entity_ids
    scope = {"allowed_entity_ids": allowed} if allowed is not None else {}
    matches = []
    for match in finder(seed, limit=10000, entity_types=request.entity_types,
                        content_scope=request.content_scope, **scope):
        entity, eid = match["entity"], match["entity_id"]
        if (entity.get("entity_id") != eid or (allowed is not None and eid not in allowed)
                or (request.entity_types and entity.get("entity_type") not in request.entity_types)
                or not content_scope_allows(entity.get("is_dlc"), request.content_scope)):
            continue
        for field in ("name_zh", "name_en"):
            title = entity.get(field)
            if title and (normalize_query(title) == terms[0] if len(terms) == 1 else _matches(title, terms)):
                matches.append({"entity_id": eid, "entity": entity, "alias": title, "alias_type": field,
                                "match_kind": "contains", "name_terms": terms})
                break
    return matches


@dataclass(frozen=True, slots=True)
class RegionalTitle:
    label: str
    region: str
    terms: tuple[str, ...]
    ids: frozenset[str]


def regional_title(request: SearchRequest, finder: _Finder) -> RegionalTitle | None:
    """Require one standalone region and a separate title before narrowing retrieval."""
    words = tuple(request.normalized_query.split())
    if not 2 <= len(words) <= 15:
        return None
    regions = []
    start = 0
    while start < len(words):
        for end in range(min(start + 5, len(words)), start, -1):
            label = " ".join(words[start:end])
            if names := region_names(label):
                regions.append((label, names[0], words[:start] + words[end:]))
                start = end
                break
        else:
            start += 1
    if not regions and request.filters.region and (manual := region_names(request.filters.region)):
        regions.append(("", manual[0], words))
    if len(regions) != 1:
        return None
    label, region, terms = regions[0]
    matches = title_matches(request, finder, terms)
    if label and any(_matches(row["alias"], words) for row in matches):
        # A region in a title does not imply the item is obtained there.
        return None
    ids = frozenset(row["entity_id"] for row in matches if row["entity"].get("entity_type") != "location")
    return RegionalTitle(label, region, terms, ids) if ids else None
