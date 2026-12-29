"""Resolve a literal place name and a role against the installed local edition."""
from __future__ import annotations

from dataclasses import replace
import re
import sqlite3

from fastapi import Request

from elden_rag.application.location_disambiguation import clean_location_name
from elden_rag.application.place_variants import named_place_articles, verified_place_members, verified_place_variants
from elden_rag.application.search_subjects import explicit_conditions
from elden_rag.retrieval.base import SearchRequest, VerifiedPlace, normalize_query
from elden_rag.storage import RepositoryVersionError

from .entry_access import _approved_game
from .player_search import PlayerSearchResponse


_ROLES = {
    "赐福": "grace", "地图地标": "landmark", "地标": "landmark", "区域": "region",
    "site of grace": "grace", "landmark": "landmark", "area": "region",
}
_SUFFIX = re.compile(
    r"(.+?)(?: ?(?:[·:—–-] ?)?(地图地标|地标|赐福|区域)"
    r"|(?: | ?[·:—–-] ?)(site of grace|landmark|area)"
    r"| ?\((地图地标|地标|赐福|区域|site of grace|landmark|area)\))"
)


def requested_place(text: str) -> tuple[str, str] | None:
    match = _SUFFIX.fullmatch(text)
    if not match or not (name := match[1].strip()):
        return None
    return name, _ROLES[match[2] or match[3] or match[4]]


def _plain_title(query: SearchRequest) -> bool:
    return (query.automatic_conditions and not query.ignored_conditions and not query.require_all_terms
            and query.entity_types in ((), ("location",)) and not explicit_conditions(query)
            and not query.semantic_queries and query.stat_context == "any")


def _matching_titles(request: Request, members: tuple[str, ...], name: str) -> bool:
    state = request.app.state
    rag, catalog = state.search_service.repository, state.catalog_service
    rows = rag.get_entities_many(members)
    peers = catalog.repository.get_entities_many(members)
    for member in members:
        row, peer = rows.get(member), peers.get(member)
        if (not row or not peer or row.get("entity_id") != member or row.get("build_id") != rag.build_id
                or peer.get("build_id") != catalog.build_id or row.get("entity_type") != "location"
                or row.get("verification_status") != "verified_by_game_id"
                or any(row.get(key) != peer.get(key) for key in (
                    "entity_id", "identity_id", "game_id", "form_id", "name_zh", "name_en", "is_dlc",
                ))):
            return False
        zh = clean_location_name(row["name_zh"], row["name_en"])
        if name not in (normalize_query(zh or ""), normalize_query(row["name_en"])):
            return False
    return True


def attach_title_variants(request: Request, query: SearchRequest, player: PlayerSearchResponse) -> None:
    """Offer the other verified roles of one full-title hit without changing the ranking."""
    if query.verified_place or not _plain_title(query):
        return
    matches = [
        (group, index, row) for group in player.groups for index, row in enumerate(group.results)
        if row.entity_type == "location" and "exact" in row.hit_channels and "fuzzy" not in row.hit_channels
        and query.query in (normalize_query(row.display_name), normalize_query(row.name_en or ""))
    ]
    if len(matches) != 1 or not _approved_game(request.app, request, dataset_id="eldenring"):
        return
    group, index, row = matches[0]
    state = request.app.state
    catalog = state.catalog_service
    article = row.article_entity_id
    if (player.build_id != state.search_service.repository.build_id or row.intent_section
            or not article or len(catalog.member_ids.get(article, ())) < 2
            or catalog.article_for_member(row.entity_id) != article):
        return
    try:
        if named_place_articles(catalog, query.query) != (article,):
            return
        variants = verified_place_variants(catalog, article)
        # The exact hit may be another text record folded into the primary article.
        members = tuple(sorted({row.entity_id, *(v.entity_id for v in variants)}))
        if (variants and (query.allowed_entity_ids is None or set(members) <= query.allowed_entity_ids)
                and _matching_titles(request, members, query.query)):
            group.results[index] = row.model_copy(update={"place_variants": variants})
    except (RepositoryVersionError, sqlite3.Error, OSError, TypeError, ValueError, LookupError):
        return


def resolve_place(request: Request, query: SearchRequest) -> SearchRequest:
    """Keep full names, range queries, and explicit user filters on their original paths."""
    if not _plain_title(query):
        return query
    target = requested_place(query.query)
    if not target or not _approved_game(request.app, request, dataset_id="eldenring"):
        return query
    name, role = target
    state = request.app.state
    rag, catalog = state.search_service.repository, state.catalog_service
    try:
        if rag.find_alias_matches(query.query, limit=1):
            return query
        members = verified_place_members(catalog, name, role)
        verified_role = role if members else None
        if not members:
            members = named_place_articles(catalog, name)
        if not members or not _matching_titles(request, members, name):
            return query
    except (RepositoryVersionError, sqlite3.Error, OSError, TypeError, ValueError, LookupError):
        return query
    allowed = frozenset(members)
    if query.allowed_entity_ids is not None:
        allowed &= query.allowed_entity_ids
    return replace(query, verified_place=VerifiedPlace(name, verified_role), allowed_entity_ids=allowed)
