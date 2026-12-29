"""Resolve explicit descriptions before a mentioned modifier can become the search target."""
from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import replace
import re
import sqlite3
from typing import Any

from elden_rag.application.acquisition_search import RouteMatches, _verified_routes
from elden_rag.application.search_subjects import explicit_conditions, question_notice
from elden_rag.domain.detail_mechanics import DETAIL_GAME_VERSION
from elden_rag.domain.text_sources import native_text_prefix
from elden_rag.retrieval.base import SearchRequest, content_scope_allows, normalize_query
from elden_rag.retrieval.described_places import PlaceDescription, WaterCondition
from elden_rag.retrieval.described_spirits import (
    SpiritDescription, SummonAcquisition, describes_summon, summon_acquisition, summon_counts,
    war_effect_in_text, war_summon, war_title_matches,
)
from elden_rag.retrieval.planner import QueryPlan, QueryPlanner
from elden_rag.retrieval.structured import StructuredRetriever
from elden_rag.storage import RepositoryVersionError


_Row = Mapping[str, Any]
_REVISION = re.compile(r"[0-9a-f]{40}|(?:sha256:)?[0-9a-f]{64}")
_GOODS = ("consumable", "material", "item")
_PROOF_LIMIT = 32
_SUMMON_HIT_LIMIT = 256
_MEMBER_FIELDS = ("game_id", "name_zh", "name_en", "identity_id", "identity_primary", "is_dlc")


def local_original(repository: Any) -> bool:
    manifest = getattr(repository, "manifest", {})
    return (isinstance(manifest, Mapping) and getattr(repository, "public_only", None) is False
            and not getattr(repository, "is_mod_guide", False) and not getattr(repository, "_closed", False)
            and not getattr(repository, "_overlay_mode", False) and manifest.get("overlay_base") is None
            and manifest.get("dataset_id") in (None, "eldenring") and not manifest.get("public_only")
            and manifest.get("profile", "local-full") == "local-full")


def bound_geography(repo: Any, detail: Any) -> bool:
    """Only read geography from the local detail build paired to this search index."""
    if repo is detail or not local_original(repo) or not local_original(detail):
        return False
    manifest = getattr(detail, "manifest", {})
    baseline, options = manifest.get("rag_baseline"), manifest.get("options")
    rag = getattr(repo, "manifest", {})
    return bool(
        isinstance(baseline, Mapping) and isinstance(options, Mapping)
        and callable(getattr(detail, "enrichments_for_entity", None))
        and baseline.get("build_id") and baseline["build_id"] == getattr(repo, "build_id", None)
        and rag.get("build_id", repo.build_id) == repo.build_id
        and manifest.get("build_id", getattr(detail, "build_id", None)) == getattr(detail, "build_id", None)
        and baseline.get("database_sha256") and baseline["database_sha256"] == rag.get("database_sha256")
        and ("manifest_sha256" not in baseline or (
            baseline["manifest_sha256"] and baseline["manifest_sha256"] == rag.get("manifest_sha256")
        ))
        and options.get("detail_game_version") == DETAIL_GAME_VERSION
    )


def _available(row: _Row, *, partial: bool = False) -> bool:
    return (isinstance(row, Mapping)
            and (row.get("availability", "available") == "available" or partial and row.get("availability") == "partial")
            and row.get("reviewed", True) is True
            and row.get("withdrawn", False) is False and row.get("revoked", False) is False
            and ("uses" not in row or isinstance(row["uses"], list) and "local" in row["uses"]))


def _verified(entity: _Row, eid: str, build: str, kind: str, scope: str) -> bool:
    return (entity.get("entity_id") == eid and entity.get("build_id") == build
            and entity.get("entity_type") == kind and entity.get("verification_status") == "verified_by_game_id"
            and _available(entity) and bool(entity.get("name_zh"))
            and content_scope_allows(entity.get("is_dlc"), scope))


def _original(chunk: _Row, entity: _Row, *, english: bool) -> bool:
    """A shared chunk can also be linked to e.g. the throwable mentioned in the text."""
    eid = entity["entity_id"]
    title = entity.get("name_en" if english else "name_zh")
    family = {"location": "Place", "ash_of_war": "Gem"}.get(entity["entity_type"], "Goods")
    game_id = str(entity.get("game_id") or "")
    record = game_id.removeprefix(family + ":")
    if (not game_id.startswith(family + ":") or not record.isdecimal() or not title or chunk.get("title") != title
            or chunk.get("build_id") != entity["build_id"] or not _available(chunk)
            or not isinstance(chunk.get("text"), str) or not chunk.get("chunk_id") or not chunk.get("evidence_id")
            or chunk.get("evidence_type", "chunk") != "chunk" or chunk.get("evidence_kind") != "original_text"
            or chunk.get("evidence_strength") != "direct"
            or not isinstance(chunk.get("entity_ids"), (list, tuple)) or eid not in chunk["entity_ids"]
            or any(chunk.get(key) not in (None, eid) for key in ("member_id", "entity_id", "owner_entity_id"))
            or chunk.get("game_version") not in (None, DETAIL_GAME_VERSION)
            or chunk.get("is_dlc") not in (None, entity.get("is_dlc"))
            or chunk.get("language") != ("en" if english else "zh-CN")):
        return False
    sources = chunk.get("sources") or ()
    datasets = ("eldenring-local-game-en",) if english else ("elden-ring-msg", "eldenring-local-game")
    tables = set()
    for ref in sources:
        if (not _available(ref) or ref.get("dataset") not in datasets or ref.get("record_ids") != [record]
                or native_text_prefix(str(ref.get("table") or "")) != family.lower()
                or ref.get("kind") not in (None, "fact") or not _REVISION.fullmatch(str(ref.get("revision") or ""))
                or ref.get("game_version") not in (None, DETAIL_GAME_VERSION)):
            return False
        tables.update(str(ref.get("table") or "").split("+"))
    return (family + "Name.fmg" in tables and (family == "Place" or family + "Info.fmg" in tables)
            and (family != "Gem" or "GemCaption.fmg" in tables))


def _spirit_matches(asked: SpiritDescription, entity: _Row, chunks: Sequence[_Row]) -> bool:
    counts: set[int] = set()
    supported = False
    upgrade = re.compile(re.escape(normalize_query(entity["name_zh"])) + r"\s*\+\d+")
    for chunk in chunks:
        if (chunk.get("content_type") != "item_description" or not isinstance(chunk.get("text"), str)
                or chunk.get("build_id") != entity["build_id"] or entity["entity_id"] not in (chunk.get("entity_ids") or ())):
            continue
        # Upgrade variants may disprove a fixed count, never establish it.
        if upgrade.fullmatch(normalize_query(chunk.get("title") or "")):
            counts.update(summon_counts(chunk["text"]))
            continue
        english = chunk.get("language") == "en"
        if not _original(chunk, entity, english=english):
            continue
        counts.update(summon_counts(chunk["text"]))
        if english != asked.english:
            continue
        if (asked.projectile or asked.agile) and not any(
            "GoodsCaption.fmg" in str(ref.get("table") or "").split("+") for ref in chunk["sources"]
        ):
            continue
        if asked.matches(chunk["text"]):
            supported = True
    return supported and counts == {asked.count}


def _named_spirits(
    asked: SpiritDescription, entities: Mapping[str, _Row], scope: SearchRequest, repo: Any,
) -> list[_Row]:
    """Prove only the object, without inferring a fixed count from an upgrade or an article."""
    if not entities:
        return []
    if asked.english and callable(getattr(repo, "search_chunks_fts", None)):
        # The index also contains incidental mentions and other languages. Never trust a truncated pool.
        hits = repo.search_chunks_fts(
            '"summons" OR "summon"', entity_types=("spirit_ash",), content_scope=scope.content_scope,
            allowed_entity_ids=frozenset(entities), limit=_SUMMON_HIT_LIMIT + 1,
        )
        if len(hits) > _SUMMON_HIT_LIMIT:
            return []
        chunks: dict[str, list[_Row]] = {}
        for hit in hits:
            eid = hit.get("matched_entity_id")
            if (eid in entities and hit.get("matched_entity_type") == "spirit_ash"
                    and hit.get("matched_link_method") in ("explicit_entry_owner", "reviewed_document_anchor")):
                chunks.setdefault(eid, []).append(hit)
    else:
        chunks = repo.chunks_for_evidence(sorted(entities), content_types=frozenset({"item_description"}))
    return [row for eid, row in entities.items() if _named_match(asked, row, chunks.get(eid, ()))]


def _named_match(asked: SpiritDescription, row: _Row, chunks: Sequence[_Row]) -> bool:
    originals = [chunk for chunk in chunks if chunk.get("content_type") == "item_description"
                 and _original(chunk, row, english=asked.english)]
    if len(originals) != 1:
        return False
    original = originals[0]
    if (original.get("sequence_count", 1) != 1 or original.get("sequence_index", 0) != 0
            or not any("GoodsCaption.fmg" in ref["table"].split("+") for ref in original["sources"])):
        return False
    title, _, body = original["text"].partition("\n")
    return title.strip() == original["title"] and asked.names_object(body)


def _spirits(asked: SpiritDescription, scope: SearchRequest, structured: StructuredRetriever) -> list[_Row]:
    repo = structured.repository
    ids = structured.eligible_entity_ids(scope)
    entities = {eid: row for eid, row in repo.get_entities_many(sorted(ids)).items()
                if eid in ids and _verified(row, eid, repo.build_id, "spirit_ash", scope.content_scope)}
    if asked.object_only:
        if not asked.english:
            entities = {eid: row for eid, row in entities.items() if asked.names_object(row.get("description") or "")}
        return _named_spirits(asked, entities, scope, repo)
    # For omitted counts, the action still needs an explicit subject and one consistent count in the source.
    if asked.count is None and not asked.projectile:
        return []
    candidates = {}
    for eid, row in entities.items():
        caption = row.get("description") or ""
        counts = summon_counts(caption)
        if len(counts) != 1 or (asked.count is not None and asked.count not in counts):
            continue
        if asked.english or asked.noun in caption:
            candidates[eid] = (row, replace(asked, count=next(iter(counts))))
    if not candidates:
        return []
    chunks = repo.chunks_for_evidence(list(candidates), content_types=frozenset({"item_description"}))
    return [row for eid, (row, request) in candidates.items() if _spirit_matches(request, row, chunks.get(eid, ()))]


def summon_routes(
    source: SummonAcquisition, plan: QueryPlan, structured: StructuredRetriever, detail: Any,
) -> RouteMatches | None:
    """A resolved spirit name alone cannot qualify a route or a different upgrade."""
    repo = structured.repository
    if (not plan.request or not bound_geography(repo, detail) or not getattr(detail, "build_id", None)
            or not plan.question or set(plan.question.goals) != {"acquisition"}
            or len(plan.entity_anchor_ids) != 1 or set(plan.entity_anchor_ids) != plan.request.allowed_entity_ids
            or any(set(m["entity_ids"]) != set(plan.entity_anchor_ids) for m in plan.mention_matches)
            or not all(callable(getattr(reader, op, None)) for reader in (repo, detail)
                       for op in ("get_entities_many", "chunks_for_evidence", "acquisitions_for_entities"))):
        return None
    eid, = plan.entity_anchor_ids
    asked = SpiritDescription.parse(source.subject)
    if not asked:
        return None
    try:
        entity = repo.get_entities_many([eid]).get(eid) or {}
        mounted = detail.get_entities_many([eid]).get(eid) or {}
        if (not _verified(entity, eid, repo.build_id, "spirit_ash", plan.content_scope)
                or not _verified(mounted, eid, detail.build_id, "spirit_ash", plan.content_scope)
                or not entity.get("name_en")
                or any(entity.get(k) != mounted.get(k) for k in (*_MEMBER_FIELDS, "description"))):
            return None
        chunks = detail.chunks_for_evidence([eid], content_types=frozenset({"item_description"})).get(eid, ())
        if asked.object_only:
            if not _named_match(asked, mounted, chunks):
                return None
        else:
            if asked.count is None:
                counts = summon_counts(mounted.get("description") or "")
                if len(counts) != 1:
                    return None
                asked = replace(asked, count=next(iter(counts)))
            if not _spirit_matches(asked, mounted, chunks):
                return None
        rows = repo.acquisitions_for_entities([eid]).get(eid, ())
        records = detail.acquisitions_for_entities([eid]).get(eid, ())
    except (RepositoryVersionError, OSError, sqlite3.Error):
        return None
    approved = _verified_routes(records, mounted, detail.build_id)
    matched = {
        aid: {**row, "evidence_type": "acquisition"}
        for aid, row in _verified_routes(rows, entity, repo.build_id).items()
        if aid in approved and {**row, "build_id": detail.build_id} == approved[aid]
        and (not source.method or source.method == row["acquisition_type"])
    }
    if not matched:
        return None
    all_ids = {row["acquisition_id"] for row in rows if row.get("acquisition_id")}
    return RouteMatches({eid: tuple(sorted(matched))}, all_ids, matched)


def war_lookup(
    plan: QueryPlan, request: SearchRequest, planner: QueryPlanner, structured: StructuredRetriever | None,
) -> QueryPlan | None:
    effect = war_summon(request.query)
    if (not effect or planner.guide_text or not plan.request or plan.relationship_enabled or plan.is_ambiguous
            or structured is None or not local_original(getattr(structured, "repository", None))
            or {"known_full_name", "scoped_name_lookup"} & set(plan.matched_rules)):
        return None
    kind = "ash_of_war"
    if request.entity_types and kind not in request.entity_types:
        return question_notice(plan, "unsupported", message="所选类型不包含战灰。请核对筛选条件。",
                               message_en="The selected types exclude Ashes of War. Check the filters.")
    scope = replace(plan.request, entity_types=(kind,))
    if (not request.automatic_conditions or request.ignored_conditions or explicit_conditions(request)
            or request.semantic_queries or request.require_all_terms or not request.allow_local_descriptions):
        return replace(plan, request=scope, entity_types=(kind,))
    repo = structured.repository
    ids = structured.eligible_entity_ids(scope)
    rows = {eid: row for eid, row in repo.get_entities_many(sorted(ids)).items()
            if eid in ids and _verified(row, eid, repo.build_id, kind, scope.content_scope)}
    english = " of war " in request.query
    matches = {eid for eid, row in rows.items()
               if war_title_matches(effect, row.get("name_en" if english else "name_zh") or "")}
    pending = [eid for eid, row in rows.items() if eid not in matches
               and (english or effect in (row.get("description") or ""))]
    if pending:
        chunks = repo.chunks_for_evidence(pending, content_types=frozenset({"item_description"}))
        for eid in pending:
            if any(c.get("content_type") == "item_description" and _original(c, rows[eid], english=english)
                   and war_effect_in_text(effect, c["text"])
                   for c in chunks.get(eid, ())):
                matches.add(eid)
    if not matches:
        return question_notice(
            plan, "unsupported", message="无法核实符合这段描述的战灰。请核对召唤对象或直接搜索战灰名称。",
            message_en="No Ash of War could be verified for that description. Check the effect or search by name.",
        )
    scope = replace(scope, allowed_entity_ids=frozenset(matches))
    if english:
        term = rows[next(iter(matches))]["name_en"] if len(matches) == 1 else effect
        lookup = planner.plan(replace(scope, query=term))
        lookup = replace(lookup, original_query=plan.original_query, question=plan.question)
    else:
        lookup = replace(plan, request=scope, entity_types=(kind,))
    if plan.question and "acquisition" in plan.question.goals:
        return question_notice(lookup, "partial", message="仅匹配了相关战灰，未核实获取方式。",
                               message_en="Matching Ashes of War are listed. Acquisition was not verified.")
    if re.match(r"一[团道股]..", effect):
        return question_notice(lookup, "partial", message="仅按战灰名称匹配，未核实具体数量。",
                               message_en="Only the Ash of War name matched. The count was not verified.")
    return lookup


def _one_place(rows: Sequence[_Row]) -> bool:
    return bool(rows) and len({
        (r.get("identity_id") or r["entity_id"], r["name_zh"], r.get("name_en"), r.get("is_dlc")) for r in rows
    }) == 1


def _official_parent(rows: Sequence[_Row]) -> _Row | None:
    """Resolve the name before reading evidence. A sibling cannot stand in for the primary."""
    if not _one_place(rows):
        return None
    if len(rows) == 1 and not rows[0].get("identity_id"):
        return rows[0]
    primary = [row for row in rows if row.get("identity_primary") in (True, 1)]
    return primary[0] if len(primary) == 1 else None


def _within_region(
    parents: list[_Row], candidates: list[_Row], repo: Any, detail: Any,
) -> list[_Row]:
    if not _one_place(parents) or not bound_geography(repo, detail):
        return []
    if len(parents) > 1:
        parents = [row for row in parents if row.get("identity_primary")]
    if len(parents) != 1:
        return []
    children = set()
    for section in detail.enrichments_for_entity(parents[0]["entity_id"]):
        if (section.get("kind") != "geography" or not section.get("availability") or not _available(section, partial=True)
                or not section.get("source_refs") or not all(
                    _available(ref) and ref.get("source_id") == "local_original_game_geography"
                    and ref.get("kind") == "fact" and ref.get("game_version") == DETAIL_GAME_VERSION
                    for ref in section["source_refs"])):
            continue
        for link in (section.get("data") or {}).get("links", ()):
            if _available(link) and link.get("relation") == "contains":
                children.add((link.get("entity_id"), link.get("name")))
    return [row for row in candidates if (row["entity_id"], row["name_zh"]) in children]


def _verified_places(
    ids: set[str], locations: Mapping[str, _Row], scope: SearchRequest, repo: Any, *, english: bool,
) -> dict[str, _Row]:
    entities = repo.get_entities_many(sorted(ids))
    chunks = repo.chunks_for_evidence(sorted(ids), content_types=frozenset({"location"}))
    verified = {}
    for eid in ids:
        row = entities.get(eid, {})
        if (not _verified(row, eid, repo.build_id, "location", scope.content_scope)
                or any(row.get(k) != locations[eid].get(k) for k in _MEMBER_FIELDS)
                or (english and not any(
                    _available(ref) and ref.get("source_id") == "local_game_en_text" and ref.get("kind") == "fact"
                    and _REVISION.fullmatch(str(ref.get("revision") or "")) for ref in (row.get("source_refs") or ())
                ))):
            continue
        if any(c.get("content_type") == "location" and _original(c, row, english=False)
               and c["text"].strip() == row["name_zh"] for c in chunks.get(eid, ())):
            verified[eid] = row
    return verified


def _water_proven(
    condition: WaterCondition, name: str, places: Mapping[str, _Row], scope: SearchRequest, repo: Any, detail: Any,
) -> bool:
    """Only the qualifier comes from the item. Never add its ID or text to the place result."""
    hits = repo.search_chunks_fts(
        condition.search_terms, entity_types=_GOODS, content_scope=scope.content_scope,
        allowed_entity_ids=scope.allowed_entity_ids, limit=_PROOF_LIMIT + 1,
    )
    if len(hits) > _PROOF_LIMIT:
        return False
    candidates = [c for c in hits if c.get("content_type") == "item_description" and c.get("language") == "en"
                  and c.get("evidence_id") and c.get("matched_entity_id")
                  and c.get("matched_link_method") == "explicit_entry_owner"
                  and c.get("entity_ids") == [c["matched_entity_id"]]]
    if not candidates:
        return False
    owners = repo.get_entities_many(sorted({c["matched_entity_id"] for c in candidates}))
    peers = detail.get_entities_many(sorted(places.keys() | owners.keys()))
    for eid, row in places.items():
        peer = peers.get(eid, {})
        if (not _verified(peer, eid, detail.build_id, "location", scope.content_scope)
                or any(row.get(k) != peer.get(k) for k in _MEMBER_FIELDS)):
            return False
    evidence = detail.get_evidence_many([c["evidence_id"] for c in candidates])
    supported = False
    for chunk in candidates:
        eid = chunk["matched_entity_id"]
        owner, peer = owners.get(eid, {}), peers.get(eid, {})
        other = evidence.get(chunk["evidence_id"], {})
        kind = chunk.get("matched_entity_type")
        if (kind not in _GOODS or not _verified(owner, eid, repo.build_id, kind, scope.content_scope)
                or not _verified(peer, eid, detail.build_id, kind, scope.content_scope)
                or any(owner.get(k) != peer.get(k) for k in _MEMBER_FIELDS)
                or not _original(chunk, owner, english=True) or not _original(other, peer, english=True)
                or any(chunk.get(k) != other.get(k) for k in (
                    "evidence_id", "chunk_id", "entity_ids", "content_type", "text", "sources",
                    "data_version", "game_version", "content_hash", "rule_version",
                ))
                or not any("GoodsCaption.fmg" in str(ref.get("table") or "").split("+") for ref in chunk["sources"])):
            continue
        title, _, body = chunk["text"].partition("\n")
        if title != owner["name_en"]:
            continue
        verdict = condition.supports(body, name)
        if verdict is False:
            return False
        supported |= verdict is True
    return supported


def _qualified_banks(
    asked: PlaceDescription, condition: WaterCondition, locations: Mapping[str, _Row],
    positioned: set[str], scope: SearchRequest, repo: Any, detail: Any,
) -> list[_Row]:
    if (not bound_geography(repo, detail) or not getattr(detail, "build_id", None)
            or not callable(getattr(repo, "search_chunks_fts", None))
            or not callable(getattr(detail, "get_entities_many", None))
            or not callable(getattr(detail, "get_evidence_many", None))):
        return []
    zh_bank = replace(asked, water=condition.water, english=False)
    en_bank = replace(zh_bank, english=True)
    banks = {}
    for eid in positioned:
        row = locations[eid]
        zh, en = row.get("name_zh") or "", row.get("name_en") or ""
        stem = zh_bank.title_stem(zh, en)
        if stem and stem != condition.water:
            banks[eid] = stem, en_bank.title_stem(zh, en)
    if not banks or len(banks) > _PROOF_LIMIT:
        return []
    rows = [locations[eid] for eid in banks]
    region = None
    if condition.region:
        key = "name_en" if asked.english else "name_zh"
        region = _official_parent([row for row in locations.values()
                                   if normalize_query(row.get(key) or "") == condition.region])
        if not region:
            return []
        rows = _within_region([region], rows, repo, detail)
    if not _one_place(rows):
        return []
    stem, en_stem = banks[rows[0]["entity_id"]]
    feature = _official_parent([row for row in locations.values() if normalize_query(row.get("name_zh") or "") == stem])
    if not en_stem or not feature:
        return []
    name = feature.get("name_en") or ""
    if not condition.names_match(name, en_stem):
        return []
    english_name = normalize_query(name)
    same_name = []
    for row in locations.values():
        en = normalize_query(row.get("name_en") or "")
        if en == english_name:
            same_name.append(row)
        elif condition.names_another_place(row.get("name_zh") or "", en):
            return []
    if not _one_place(same_name):
        return []
    targets = {row["entity_id"] for row in rows}
    ids = targets | {feature["entity_id"]}
    if region:
        ids.add(region["entity_id"])
    verified = _verified_places(ids, locations, scope, repo, english=True)
    if verified.keys() != ids or not _water_proven(condition, name, verified, scope, repo, detail):
        return []
    return [verified[eid] for eid in sorted(targets)]


def _places(
    asked: PlaceDescription, scope: SearchRequest, structured: StructuredRetriever, detail: Any,
) -> list[_Row]:
    repo = structured.repository
    locations = {eid: structured.entity_metadata(eid) for eid in structured.eligible_entity_ids(scope)}
    direct, regional, parents, positioned = set(), set(), set(), set()
    for eid, row in locations.items():
        stem = asked.title_stem(row.get("name_zh") or "", row.get("name_en") or "")
        if not stem:
            continue
        positioned.add(eid)
        if stem == asked.feature:
            direct.add(eid)
        elif region := asked.possible_region(stem):
            parents.add(region)
            regional.add(eid)
    if not direct and (condition := asked.water_condition()):
        return _qualified_banks(asked, condition, locations, positioned, scope, repo, detail)
    ids = direct or regional
    if not ids:
        return []
    parent_ids = set() if direct else {eid for eid, row in locations.items() if row.get("name_zh") in parents}
    if not _one_place([locations[eid] for eid in (direct or parent_ids)]):
        return []
    verified = _verified_places(ids | parent_ids, locations, scope, repo, english=asked.english)
    rows = [verified[eid] for eid in ids if eid in verified]
    if not direct:
        rows = _within_region([verified[eid] for eid in parent_ids if eid in verified], rows, repo, detail)
    return rows if _one_place(rows) else []


def described_lookup(
    plan: QueryPlan, request: SearchRequest, planner: QueryPlanner, structured: StructuredRetriever | None, detail: Any,
) -> QueryPlan | None:
    if (not request.allow_local_descriptions or not request.automatic_conditions
            or request.ignored_conditions or explicit_conditions(request)
            or request.require_all_terms or request.semantic_queries or not plan.request or plan.relationship_enabled
            or plan.is_ambiguous or planner.guide_text or structured is None
            or {"known_full_name", "scoped_name_lookup"} & set(plan.matched_rules)):
        return None
    conditions = plan.diagnostics.get("query_conditions") or {}
    source = summon_acquisition(request.query)
    if any(conditions.get(k) for k in ("issues", "branches", "equipment", "clauses", "preferences")):
        return None
    if conditions.get("route") and not (source and source.method and conditions["route"] == {"method": source.method}):
        if source and local_original(structured.repository):
            return question_notice(
                plan, "unsupported", message="无法同时核实召唤条件和获取路线。请使用完整骨灰名称。",
                message_en="I could not verify the summon and acquisition conditions together. Try the full ash name.",
            )
        return None
    spirit = source is not None or describes_summon(request.query)
    place = None if spirit else PlaceDescription.parse(request.query)
    if (not spirit and not place) or not local_original(getattr(structured, "repository", None)):
        return None
    kind = "spirit_ash" if spirit else "location"
    scope = replace(plan.request, entity_types=(kind,))
    matches = []
    asked = SpiritDescription.parse(source.subject if source else request.query) if spirit else None
    if not request.entity_types or kind in request.entity_types:
        if place and place.position:
            matches = _places(place, scope, structured, detail)
        elif asked:
            matches = _spirits(asked, scope, structured)
            if source and source.title:
                matches = [row for row in matches if normalize_query(row.get("name_en") or "") == source.title]
    if not matches or (spirit and len(matches) != 1):
        if place:
            return question_notice(
                plan, "unsupported", message="无法在当前范围内同时核实地名、方位和区位条件。请补充完整地名。",
                message_en="I could not verify a unique place with that name and position. Try the full place name.",
            )
        if asked and asked.object_only:
            return question_notice(
                plan, "unsupported", message="无法在当前范围内核实唯一的召唤对象。请补充完整名称或召唤数量。",
                message_en="I could not verify a unique spirit ash. Try the full name of the summon or its count.",
            )
        return question_notice(
            plan, "unsupported", message="无法在当前范围内核实唯一符合全部描述的骨灰。请核对召唤数量、对象和动作。",
            message_en="No single spirit ash could be verified. Check the count, summoned creatures and action.",
        )
    lookup = planner.plan(replace(request, query=matches[0]["name_zh"], entity_types=(kind,),
                                  content_scope=plan.content_scope,
                                  allowed_entity_ids=frozenset(row["entity_id"] for row in matches)))
    if source:
        # The resolved title is a retrieval key. Preserve the actual question and its mention offsets.
        lookup = replace(
            lookup, normalized_query=plan.normalized_query, question=plan.question, mention_matches=plan.mention_matches,
            diagnostics={**lookup.diagnostics, "intent_analysis": plan.diagnostics.get("intent_analysis", {})},
        )
    return replace(lookup, original_query=plan.original_query, diagnostics={
        **lookup.diagnostics, "query_conditions": conditions, "described_subject": kind,
    })
