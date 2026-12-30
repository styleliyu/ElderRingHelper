"""Attach a separated keyword's proof to a strong, named local game result."""
from __future__ import annotations

from collections.abc import Mapping
from dataclasses import replace
import re
import sqlite3
from typing import Any

from elden_rag.application.acquisition_search import _MEMBER_FIELDS, _ROUTE_FIELDS, _paired, _verified_routes
from elden_rag.application.legendary_lookup import _active, _base_fire, _bound, _collection, _matches_tag, _revision
from elden_rag.application.search_subjects import explicit_conditions
from elden_rag.domain.search import EvidenceView, ResultView, SearchResponse
from elden_rag.retrieval.acquisition_language import canonical_region, region_names
from elden_rag.retrieval.base import SearchRequest, StructuredFilters, content_scope_allows
from elden_rag.storage import RepositoryVersionError


def title_description_matches(
    request: SearchRequest, entities: Mapping[str, Mapping[str, Any]], *,
    build: str, type_terms: Mapping[str, tuple[str, ...]],
) -> set[str]:
    """Order already admitted local cards by independent clues on one verified member."""
    words = request.query.split()
    if (not request.allow_local_descriptions or not 2 <= len(words) <= 6 or len(set(words)) != len(words)
            or not request.automatic_conditions or explicit_conditions(request) or request.ignored_conditions
            or request.semantic_queries or any(not re.fullmatch(r"[\u3400-\u9fff]{2,}", word) for word in words)
            or re.search(r"不|不要|无|没|排除|除外|非|禁止|避免|别", request.query)):
        return set()
    labels = {word for terms in type_terms.values() for word in terms if word in words}
    clues = [word for word in words if word not in labels]
    if len(clues) < 2:
        return set()
    matches = set()
    for eid, record in entities.items():
        if (record.get("entity_id") != eid or record.get("build_id") != build or not record.get("game_id")
                or record.get("verification_status") != "verified_by_game_id" or not record.get("source_refs")
                or not labels.issubset(type_terms.get(record.get("entity_type"), ()))
                or not content_scope_allows(record.get("is_dlc"), request.content_scope)):
            continue
        title = record.get("name_zh") or ""
        remaining = [word for word in clues if word not in title]
        if not 0 < len(remaining) < len(clues):
            continue
        # Detached mentions and a negated sentence must not earn the title's priority.
        for passage in re.split(r"[。！？；\n]", record.get("description") or ""):
            if not re.search(r"不|没|无|未|禁止|无法|并非|不能", passage) and all(w in passage for w in remaining):
                matches.add(eid)
                break
    return matches


def _current(repository: Any, detail: Any, response: SearchResponse) -> bool:
    return bool(
        repository is not detail
        and all(
            getattr(reader, "public_only", None) is False and not getattr(reader, "_closed", False)
            and not getattr(reader, "is_mod_guide", False) and not getattr(reader, "_overlay_mode", False)
            and _active(manifest := getattr(reader, "manifest", None))
            and manifest.get("active_build_id") == reader.build_id == manifest.get("build_id", reader.build_id)
            for reader in (repository, detail)
        )
        and _paired(repository, detail, response)
        and _active(detail.manifest["rag_baseline"]) and _active(detail.manifest["options"])
    )


def _region(word: str) -> str | None:
    # A city name without the final generic 城 can still identify a registered region.
    if region_names(word):
        return canonical_region(word)
    if re.fullmatch(r"[\u3400-\u9fff]{3,}", word) and region_names(word + "城"):
        return canonical_region(word + "城")
    return None


def _target(words: list[str], title: str, kind: str) -> tuple[str, str] | None:
    places = [(i, name) for i, word in enumerate(words) if (name := _region(word))]
    if len(places) == 1:
        index, region = places[0]
        pattern = "的?".join(re.escape(word) for i, word in enumerate(words) if i != index)
        if re.fullmatch(pattern, title):
            return "region", region
        return None
    if places:
        return None
    if kind in {"incantation", "sorcery"}:
        label = "祷告" if kind == "incantation" else "魔法"
        if sorted(words) in (sorted([title, "火属性"]), sorted([title, "火属性", label])):
            return "theme", "fire_spell"
    if kind == "weapon":
        rest = [word for word in words if not re.fullmatch(r"火焰?(?:属性攻击力?|伤害|属性伤害)", word)]
        if len(rest) != len(words) - 1:
            return None
        name = "".join(rest)
        if name == title:
            return "theme", "actual_fire_damage"
        if (match := re.fullmatch(r"(.{2,}?)的?(?:传奇|传说(?:中)?)的?武器", name)) and title.startswith(match[1]):
            return "legendary", "actual_fire_damage"
    return None


def _route(
    owner: Mapping[str, Any], region: str, left: Any, right: Any, repository: Any, detail: Any,
) -> EvidenceView | None:
    paths = _verified_routes(left, owner, repository.build_id)
    mounted = _verified_routes(right, owner, detail.build_id)
    for key, row in paths.items():
        if (key in mounted and canonical_region(row["region"]) == region
                and all(row[k] == mounted[key][k] for k in (*_ROUTE_FIELDS, "source_refs"))
                and all(_active(ref) for ref in row["source_refs"])):
            return EvidenceView(
                evidence_id=key, entity_id=owner["entity_id"], evidence_type="acquisition", publicly_releasable=False,
                structured_fact={k: row[k] for k in _ROUTE_FIELDS}, source_refs=row["source_refs"],
            )
    return None


_TAG_FIELDS = ("entity_id", "theme", "subtype", "relation", "basis", "evidence")
_INDEX_FIELDS = ("fact_id", "fact_type", "include_in_build", *_TAG_FIELDS)


def _tag(rows: Any, eid: str, build: str, relation: str) -> Mapping[str, Any] | None:
    tags = [row for row in rows if row.get("fact_type") == "theme_tag" and row.get("theme") == "fire"
            and row.get("relation") == relation and row.get("include_in_build")]
    if len(tags) != 1:
        return None
    tag, = tags
    payload = tag.get("payload")
    if (not _active(tag) or tag.get("entity_id") != eid or tag.get("build_id") != build
            or type(tag["include_in_build"]) is not int or tag["include_in_build"] != 1
            or not _active(payload) or payload.get("include_in_build") is not True
            or not tag.get("fact_id") or tag["fact_id"] != payload.get("tag_id")
            or payload.get("source_refs") != tag.get("source_refs")
            or any(tag.get(k) != payload.get(k) for k in _TAG_FIELDS)):
        return None
    return tag


def _theme(
    owner: Mapping[str, Any], mounted: Mapping[str, Any], relation: str, repository: Any, detail: Any,
    structured: Any, request: SearchRequest, facts: Any, other: Any, stats: Any,
) -> EvidenceView | None:
    eid = owner["entity_id"]
    tag = _tag(facts, eid, repository.build_id, relation)
    counterpart = _tag(other, eid, detail.build_id, relation)
    if not tag or not counterpart or any(tag.get(k) != counterpart.get(k) for k in (*_INDEX_FIELDS, "source_refs")):
        return None
    scoped = replace(request, filters=StructuredFilters(theme="fire", relation=relation))
    indexed = structured.matching_theme_facts(scoped, eid)
    if (len(indexed) != 1 or not _active(indexed[0]) or indexed[0].get("build_id", repository.build_id) != repository.build_id
            or any(indexed[0].get(k) != tag.get(k) for k in _INDEX_FIELDS)):
        return None
    if relation == "actual_fire_damage":
        base = _base_fire(eid, repository.build_id, stats)
        if not base or not base[0] or not _matches_tag(eid, repository.build_id, facts, indexed, *base):
            return None
    else:
        text = tag.get("evidence")
        revisions = {_revision(row, "local_game_zh_text") for row in (tag, counterpart, owner, mounted)}
        if (tag.get("basis") != "game_text" or None in revisions or len(revisions) != 1
                or not text or text not in (owner["name_zh"] + "\n" + (owner.get("description") or ""))):
            return None
    return EvidenceView(
        evidence_id=tag["fact_id"], entity_id=eid, evidence_type="fact", publicly_releasable=False,
        structured_fact={key: tag.get(key) for key in _INDEX_FIELDS}, source_refs=tag["source_refs"],
    )


def attach_keyword_evidence(
    response: SearchResponse, request: SearchRequest, repository: Any, detail: Any,
    entities: Mapping[str, Mapping[str, Any]], *, structured: Any, dataset: str | None,
    display_entities: Mapping[str, Mapping[str, Any]] | None = None,
) -> None:
    """Do not infer a filter, widen the page or rewrite a user's evidence contract."""
    if (dataset not in (None, "eldenring") or not request.allow_local_descriptions
            or response.request.get("query") != request.query or response.status != "ok"
            or response.query_plan.get("intent") not in ("multi_keyword", "entity_detail")
            or request.ignored_conditions or not request.automatic_conditions or explicit_conditions(request)
            or request.semantic_queries or request.stat_context != "any" or request.require_all_terms
            or any(value for key, value in response.query_conditions.items()
                   if key not in ("applied", "description", "entity_types"))):
        return
    words = request.query.split()
    if not 2 <= len(words) <= 6 or not _current(repository, detail, response):
        return
    selected: dict[str, tuple[ResultView, str, str]] = {}
    for group in response.groups:
        for row in group.results:
            eid = row.entity_id
            owner = entities.get(eid)
            if (not _active(owner) or owner.get("entity_id") != eid or owner.get("build_id") != response.build_id
                    or owner.get("entity_type") != row.entity_type or not owner.get("game_id")
                    or owner.get("verification_status") != "verified_by_game_id"
                    or row.display_name != owner.get("name_zh") or row.matching_configurations
                    or "fuzzy" in row.hit_channels or not any(v.get("entity_id") == eid for v in row.variants)
                    or request.entity_types and row.entity_type not in request.entity_types
                    or request.allowed_entity_ids is not None and eid not in request.allowed_entity_ids
                    or not content_scope_allows(owner.get("is_dlc"), request.content_scope)):
                continue
            if target := _target(words, row.display_name, row.entity_type):
                if target[0] == "legendary" and not request.allow_original_topics:
                    continue
                kind = "acquisition" if target[0] == "region" else "fact"
                if not any(e.evidence_type == kind for e in row.evidence):
                    selected[eid] = (row, *target)
    if not selected:
        return
    try:
        if display_entities is None:
            display_entities = detail.get_entities_many(tuple(selected))
        eligible = {eid for eid in selected if _active(display := display_entities.get(eid))
                    and display.get("build_id") == detail.build_id
                    and all(display.get(k) == entities[eid].get(k) for k in _MEMBER_FIELDS)}
        places = {eid for eid in eligible if selected[eid][1] == "region"}
        themes = eligible - places
        additions: list[tuple[ResultView, EvidenceView]] = []
        if places:
            left, right = repository.acquisitions_for_entities(places), detail.acquisitions_for_entities(places)
            for eid in places:
                row, _, region = selected[eid]
                proof = _route(entities[eid], region, left.get(eid, ()), right.get(eid, ()), repository, detail)
                if proof:
                    additions.append((row, proof))
        if themes and getattr(structured, "repository", None) is repository:
            legendary = {eid for eid in themes if selected[eid][1] == "legendary"}
            if legendary:
                collection = _collection(repository, detail) if _bound(repository, detail) else None
                themes -= legendary.difference(collection or ())
            weapons = {eid for eid in themes if selected[eid][2] == "actual_fire_damage"}
            stats = repository.stats_for_entities(weapons) if weapons else {}
            left, right = (repository.facts_for_entities(themes), detail.facts_for_entities(themes)) if themes else ({}, {})
            for eid in themes:
                row, _, relation = selected[eid]
                proof = _theme(entities[eid], display_entities[eid], relation, repository, detail, structured, request,
                               left.get(eid, ()), right.get(eid, ()), stats.get(eid, ()))
                if proof:
                    additions.append((row, proof))
            if (getattr(structured, "repository", None) is not repository
                    or legendary & themes and not _bound(repository, detail)):
                return
        if not _current(repository, detail, response):
            return
    except (AttributeError, KeyError, TypeError, ValueError, RepositoryVersionError, OSError, sqlite3.Error):
        return
    for row, proof in additions:
        row.evidence.append(proof)
        for ref in proof.source_refs:
            if ref not in row.source_refs:
                row.source_refs.append(ref)
