"""Expose a chapter, quest step or single reviewed relation in the mounted detail edition."""
from __future__ import annotations

from collections.abc import Mapping
import math
import re
import sqlite3
from typing import Any

from fastapi import Request
from pydantic import ValidationError

from elden_rag.application.acquisition_search import DESCRIPTION_ACQUISITION_FIELD, DescriptionAcquisition
from elden_rag.application.article_intents import confirmed_relation, relation_results, verified_quest_step
from elden_rag.application.configuration_evidence import _matches_dataset
from elden_rag.application.described_lookup import local_original
from elden_rag.application.entry_chapters import _conditions_visible, displayable_record
from elden_rag.application.entry_detail_service import EntryDetailService
from elden_rag.application.legendary_lookup import _active, _revision
from elden_rag.application.relation_graph_service import RelationGraphService, boss_character_relations
from elden_rag.config import Profile
from elden_rag.domain.acquisition import sanitize_acquisition_dict
from elden_rag.domain.detail_mechanics import DETAIL_GAME_VERSION
from elden_rag.domain.p0 import SourceRef
from elden_rag.domain.search import EvidenceView, ResultView, SearchResponse
from elden_rag.retrieval.base import SearchRequest, StructuredFilters
from elden_rag.retrieval.query import normalize_user_query, question_text
from elden_rag.retrieval.question_intent import weight_question
from elden_rag.retrieval.route_frames import ACQUISITION, DIRECTIONS, METHOD, off_topic, unsupported_prerequisite
from elden_rag.retrieval.route_prices import PRICE
from elden_rag.retrieval.route_query import RouteQuery
from elden_rag.storage import RepositoryVersionError
from elden_rag.storage.overlay import file_identity
from elden_rag.storage.topic_remembrances import matches_original_regulation

from .entry_access import _approved_game
from .player_search import PlayerQuestStage, PlayerRelation, PlayerSearchResponse
from .seo_urls import listed_article


def _bound_repository(state: Any, build_id: str) -> Any | None:
    service = getattr(state, "search_service", None)
    detail = getattr(state, "detail_projection_service", None)
    catalog = getattr(state, "catalog_service", None)
    if not (service and detail and catalog and state.detail_enabled and state.detail_diagnostics.get("status") == "ready"):
        return None
    repo = detail.repository
    baseline = repo.manifest.get("rag_baseline") or {}
    if (repo is not catalog.repository or repo is not service.quest_projection_repository
            or repo.build_id != state.detail_diagnostics.get("build_id") or repo.build_id != catalog.build_id
            or build_id != service.repository.build_id or baseline.get("build_id") != build_id
            or not baseline.get("database_sha256")
            or baseline["database_sha256"] != service.repository.manifest.get("database_sha256")
            or state.dataset_id != service.serving_dataset_id or state.dataset_id != detail.serving_dataset_id):
        return None
    return repo


def numbered_quest_enabled(state: Any, *, public: bool) -> bool:
    detail = getattr(state, "detail_projection_service", None)
    service = getattr(state, "search_service", None)
    if (public or state.dataset_id.endswith("-guide") or not detail or not service
            or getattr(detail, "profile", None) != Profile.LOCAL_FULL or not detail.quest_enabled
            or not state.ui_config.quest_player_enabled or not service.quest_search_enabled):
        return False
    repo = _bound_repository(state, service.repository.build_id)
    return repo is not None and getattr(repo, "public_only", None) is False and not getattr(repo, "is_mod_guide", False)


_ACQUISITION_FIELDS = {
    "acquisition", "acquisition.entity", "acquisition.type", "acquisition.location", "acquisition.region",
}
_UNSUPPORTED_ROUTE = re.compile(
    r"不|无需|无法|免(?:打|杀|做)|并非|排除|以外|之外|除外|别(?:看|说|告诉|显示)|"
    r"\b(?:not|no|never|without|except|exclude|excluding|\w+n['’]t)\b|"
    r"\+\s*\d|强化|质变|\b(?:upgraded?|infusion|affinity)\b"
)
_POSSESSIVE = re.compile(r"(?:的|所需|['’]s)\s*(?=\w)")
_ROUTE_NOUN = re.compile(r"位置|地点|坐标|路线|出处|来源|取得|\b(?:locations?|sources?|drops?)\b")
_OTHER_OBJECT = re.compile(r"\b(?:materials?|skills?|recipes?|weapon art|ash of war|talisman for)\b")
_FOCUSED_METHOD = re.compile(
    r"(?P<merchant>买|商人)|(?P<pickup>捡)|(?P<crafting>制作|合成|\bcraft(?:ed|ing)?\b)|"
    r"(?P<enemy_drop>敌人|小怪|怪物|\b(?:enemy|enemies|mobs?|monsters?)\b)|(?P<boss_reward>首领|头目|boss)"
)


def _route_constraint(query: str, text: str, route: dict[str, Any], manual: StructuredFilters) -> RouteQuery | None:
    # Negative price comparators are already bound by the parsed price, e.g. 不超过 500 卢恩.
    wording = PRICE.sub(" ", text) if route.get("price") else text
    if off_topic(wording) or unsupported_prerequisite(wording) or _UNSUPPORTED_ROUTE.search(wording):
        return None
    # Focused questions can carry a method in the wording alone ("where can I buy ...?").
    methods = {match.lastgroup for match in METHOD.finditer(text) if match.lastgroup} if not route else set()
    if not route:
        if _OTHER_OBJECT.search(text):
            return None
        for possessive in _POSSESSIVE.finditer(text):
            # "Moonveil's location" is about Moonveil. A different or unknown object is not.
            if not any(pattern.match(text, possessive.end()) for pattern in (
                ACQUISITION, DIRECTIONS, METHOD, _ROUTE_NOUN,
            )):
                return None
        methods.update(match.lastgroup for match in _FOCUSED_METHOD.finditer(text) if match.lastgroup)
    if len(methods) > 1:
        return None
    if not route and not methods and re.search(r"掉落|谁掉|哪[里儿]?掉|\bdrop(?:s|ped)?\b", text):
        methods.update(("enemy_drop", "boss_reward"))
    if route or manual.region or manual.location or manual.acquisition_type:
        request = SearchRequest(query, filters=manual, catalog_acquisition_types=tuple(methods))
        constraint = RouteQuery.from_request(request, route)
        if constraint is not None:
            return constraint
    return RouteQuery(frozenset(), frozenset(methods), "", None, None)


def _focused_clauses(
    text: str, parts: list[dict[str, Any]], mentions: list[dict[str, Any]],
) -> dict[str, str]:
    targets = {}
    assigned = []
    for part in parts:
        subjects = part.get("subjects") or ()
        if len(subjects) != 1 or not 0 <= subjects[0] < len(mentions):
            continue
        ids = mentions[subjects[0]]["entity_ids"]
        if "acquisition" in part["goals"]:
            targets.update(dict.fromkeys(ids, text))
        if span := part.get("span"):
            assigned.append((ids, span))
    # The intent parser can omit a standalone qualifier ("不打 boss，...").
    # Remove only clauses explicitly assigned to a different subject.
    for eid, clause in targets.items():
        for ids, (start, end) in assigned:
            if eid not in ids:
                clause = clause[:start] + " " * (end - start) + clause[end:]
        targets[eid] = clause
    return targets


def _acquisition_constraints(
    response: SearchResponse, rows: dict[str, ResultView], public: bool,
) -> dict[str, RouteQuery]:
    plan, conditions = response.query_plan, response.query_conditions
    if not rows or conditions.get("issues") or conditions.get("equipment"):
        return {}
    original = plan.get("original_query") or response.request.get("query", "")
    query = plan.get("normalized_query") or normalize_user_query(original)
    # Preserve price separators while using the same mention offsets as analyze_question.
    spelling = question_text(original)
    text = spelling if len(spelling) == len(query) else query
    mentions = plan.get("mention_matches") or ()
    # Preserve qualifiers that are part of an actual title, e.g. 黄金树的恩惠+2.
    for mention in mentions:
        if span := mention.get("span"):
            start, end = span
            text = text[:start] + " " * (end - start) + text[end:]
    route = conditions.get("route") or {}
    manual = StructuredFilters.from_mapping(response.request.get("filters"))
    anchors = set(plan.get("entity_anchor_ids") or ())
    parts = (plan.get("diagnostics") or {}).get("intent_analysis", {}).get("parts", ())
    sources = any("acquisition" in part["goals"] for part in parts)
    targets: dict[str, str] = {}
    if sources and mentions:
        # The focused search reads acquisition evidence for all subjects of a mixed question.
        targets = _focused_clauses(text, parts, mentions)
        rows = {eid: row for eid, row in rows.items() if eid in targets}
    elif parts and not sources and not (route or manual.region or manual.location or manual.acquisition_type):
        return {}

    # A named, explicitly filtered route can be bound by RouteMatches even
    # when the candidate's original text channels carry no acquisition field.
    named_route = (
        not public and plan.get("intent") == "entity_detail" and route.keys() == {"region", "method"}
        and {item["id"] for item in conditions.get("applied", ())} == {"route:region", "route:method"}
        and len(anchors) == len(mentions) == 1 and plan.get("anchor_confidence") == "high"
        and set(mentions[0]["entity_ids"]) == anchors and not conditions.get("description")
    )
    constraints: dict[str, RouteQuery] = {}
    by_clause: dict[str, RouteQuery | None] = {}
    for eid, row in rows.items():
        if (anchors and eid not in anchors) or "numeric_conditions" in row.matched_fields:
            continue
        if public and not any(
            hit.evidence_type == "acquisition" and hit.entity_id == eid and hit.evidence_id
            and hit.publicly_releasable is not False and hit.structured_fact and displayable_record(hit.structured_fact)
            and hit.source_refs and displayable_record({"source_refs": hit.source_refs})
            for hit in row.evidence
        ):
            continue
        if not (_ACQUISITION_FIELDS.intersection(row.matched_fields)
                or (named_route and {"all_terms", "entity_link"} <= set(row.matched_fields))):
            continue
        clause = targets.get(eid, text)
        if clause not in by_clause:
            try:
                by_clause[clause] = _route_constraint(query, clause, route, manual)
            except ValueError:
                by_clause[clause] = None
        if by_clause[clause] is not None:
            constraints[eid] = by_clause[clause]
    return constraints


def _described_target(
    state: Any, response: SearchResponse, public: bool,
) -> DescriptionAcquisition | None:
    # A question about a described item can have an entity_detail plan. The field is
    # issued only after the search and detail editions have agreed on one route.
    if (public or state.dataset_id != "eldenring" or not response.query_conditions.get("description")
            or getattr(getattr(state, "detail_projection_service", None), "profile", None) != Profile.LOCAL_FULL
            or not any(DESCRIPTION_ACQUISITION_FIELD in item.matched_fields
                       for group in response.groups for item in group.results)):
        return None
    query = response.request.get("query")
    if isinstance(query, str) and query.strip():
        return DescriptionAcquisition.parse(response, SearchRequest(query))
    return None


def _described_member(
    target: DescriptionAcquisition, row: ResultView, member: dict[str, Any],
) -> bool:
    name, text = member.get("name_zh"), member.get("description")
    if (row.entity_type != "talisman" or member.get("verification_status") != "verified_by_game_id"
            or not name or not text or not target.matches(name, text)
            or not row.preview or row.preview.kind != "description"):
        return False
    return any(
        hit.entity_id == row.entity_id and hit.evidence_id in row.preview.evidence_ids
        and hit.evidence_type == "chunk" and hit.evidence_kind == "original_text"
        and hit.strength == "direct" and hit.source_refs and text in (hit.text or "")
        for hit in row.evidence
    )


def _acquisition(
    row: ResultView, records: tuple[dict[str, Any], ...], constraint: RouteQuery,
    search_build: str, detail_build: str, public_catalog: Any | None,
) -> bool:
    # The detail section combines provenance from every actionable row before filtering chapters.
    if public_catalog is not None and any(
        not displayable_record({"source_refs": record.get("source_refs")}) and sanitize_acquisition_dict(record)
        for record in records
    ):
        return False
    evidence = {e.evidence_id: e for e in row.evidence if e.evidence_type == "acquisition"
                and e.entity_id == row.entity_id and e.evidence_id and e.source_refs}
    for record in records:
        hit = evidence.get(record.get("acquisition_id"))
        if not hit or not (fact := hit.structured_fact):
            continue
        if (record.get("build_id") != detail_build or record.get("entity_id") != row.entity_id
                or fact.get("build_id", search_build) != search_build or fact.get("entity_id", row.entity_id) != row.entity_id
                or fact.get("acquisition_id") != hit.evidence_id or fact.get("acquisition_type") in (None, "", "unknown")
                or any(fact[key] != record.get(key) for key in ("acquisition_type", "region", "location", "source_entity_id")
                       if key in fact)):
            continue
        refs = {(ref.get("source_id"), ref.get("revision")) for ref in record.get("source_refs") or ()
                if isinstance(ref, dict) and ref.get("kind") == "fact"}
        if not all(ref.get("kind") == "fact" and ref.get("source_id") and ref.get("revision") and ref in row.source_refs
                   and (ref["source_id"], ref["revision"]) in refs for ref in hit.source_refs):
            continue
        if public_catalog is not None:
            source = record.get("source_entity_id")
            if (hit.publicly_releasable is False or not displayable_record(record)
                    or not displayable_record(fact) or not displayable_record({"source_refs": hit.source_refs})
                    or not _conditions_visible(record) or not _conditions_visible(fact)
                    or (source and not listed_article(public_catalog, source))):
                continue
        if constraint.metadata_matches(fact) and constraint.matches(record):
            return True
    return False


def _relation_matches(
    row: ResultView, records: tuple[dict[str, Any], ...], diagnostics: dict[str, Any],
) -> list[tuple[EvidenceView, dict[str, Any]]]:
    matches = []
    for hit in row.evidence:
        fact = hit.structured_fact
        if (hit.evidence_type != "relation" or hit.entity_id != row.entity_id or not hit.source_refs
                or not fact or not confirmed_relation(fact) or fact["relationship_id"] != hit.evidence_id
                or row.entity_id not in (fact["source_entity_id"], fact["target_entity_id"])):
            continue
        for record in records:
            if (record.get("relationship_id") != hit.evidence_id or not record.get("source_refs")
                    or not confirmed_relation(record) or any(record.get(k) != fact.get(k) for k in (
                        "source_entity_id", "target_entity_id", "relationship_type", "directionality"))):
                continue
            if diagnostics.get("relation_scope") is None or row.entity_id in relation_results(record, diagnostics):
                matches.append((hit, record))
    return matches


def _visible_person(entity: dict[str, Any], eid: str, build: str) -> bool:
    if (entity.get("entity_id") != eid or entity.get("build_id") != build
            or not re.fullmatch(r"(?:er|demo):[^:]+:.+", eid)
            or entity.get("subcategory") == "unresolved_actor_name"
            or not any(str(entity.get(field) or "").strip() for field in ("name_zh", "name_en"))):
        return False
    if entity.get("entity_type") == "boss":
        return entity.get("subcategory") == "boss" and bool(re.fullmatch(r"er:npc:[A-Za-z0-9._-]+", eid))
    return entity.get("entity_type") in ("character", "other_npc")


def _relation_target(
    row: ResultView, matches: list[tuple[EvidenceView, dict[str, Any]]],
    entities: dict[str, dict[str, Any]], detail: Any, search_build: str,
) -> PlayerRelation | None:
    repo = detail.repository
    if (len(matches) != 1 or getattr(detail, "profile", None) != Profile.LOCAL_FULL
            or getattr(repo, "public_only", None) is not False or getattr(repo, "is_mod_guide", False)):
        return None
    hit, record = matches[0]
    fact = hit.structured_fact or {}
    if (record.get("build_id") != repo.build_id or fact.get("build_id", search_build) != search_build
            or any(r.get("entity_id", row.entity_id) != row.entity_id or r.get("inference_note") is not None
                   or r.get("visibility") not in (None, "local_only", "public_only", "public") for r in (record, fact))
            or any(fact.get(k) != record.get(k) for k in ("relationship_category", "confidence", "event_name"))
            or not isinstance(record.get("relationship_type"), str)
            or record.get("relationship_type") not in RelationGraphService.RELATION_TYPES
            or record.get("directionality") not in ("directed", "symmetric")):
        return None
    for eid in (record["source_entity_id"], record["target_entity_id"]):
        if not isinstance(eid, str) or not _visible_person(entities.get(eid, {}), eid, repo.build_id):
            return None
    documents = record["evidence"]
    if (fact["evidence"] != documents or not isinstance(documents, (list, tuple))
            or not all(isinstance(doc, dict) and isinstance(doc.get("document_id"), str)
                       and doc["document_id"].strip() for doc in documents)):
        return None
    if (record["source_refs"] != hit.source_refs or fact.get("source_refs", hit.source_refs) != hit.source_refs
            or not all(ref.get("kind") == "fact" and ref in row.source_refs
                       and all(isinstance(ref.get(k), str) and ref[k].strip() for k in ("source_id", "revision"))
                       for ref in hit.source_refs)):
        return None
    try:
        return PlayerRelation(relationship_id=hit.evidence_id, build_id=repo.build_id)
    except ValidationError:
        return None


def _quest_hit(row: ResultView) -> bool:
    # Only the quest projection appends labels beyond the item's ordinary evidence.
    if ("questline" not in row.hit_channels
            or not any(field.startswith(("questline.", "quest_stage.")) for field in row.matched_fields)):
        return False
    return any(ref.get("source_id") and ref.get("revision")
               and not any(ref in fact.source_refs for fact in row.evidence) for ref in row.source_refs)


def _relationship_rows(
    detail: Any, rows: dict[str, ResultView],
) -> tuple[dict[str, dict[str, Any]], dict[str, tuple[dict[str, Any], ...]]]:
    repo = detail.repository
    records = dict(repo.relations_for_entities(rows, limit=100))
    # The graph hides an edge if either endpoint is absent or not a visible character.
    endpoints = {eid for values in records.values() for fact in values
                 for key in ("source_entity_id", "target_entity_id") if isinstance(eid := fact.get(key), str)}
    entities = repo.get_entities_many(endpoints.union(rows))
    bosses = {eid for eid, row in rows.items() if row.entity_type == "boss" and records.get(eid)}
    review = getattr(repo, "character_directory_reviews", None)
    if not bosses:
        return entities, records
    if (not callable(review) or getattr(detail, "profile", None) != Profile.LOCAL_FULL
            or getattr(repo, "public_only", None) is not False or getattr(repo, "is_mod_guide", False)):
        return entities, {eid: values for eid, values in records.items() if eid not in bosses}
    reviews = review()
    for eid in bosses:
        entity = entities.get(eid) or {}
        records[eid] = (
            boss_character_relations(entity, records[eid], entities, reviews)
            if entity.get("build_id") == repo.build_id and reviews else ()
        )
    return entities, records


def player_destinations(
    state: Any, response: SearchResponse, *, public: bool, place_members: frozenset[str] = frozenset(),
    request: Request | None = None,
) -> PlayerSearchResponse:
    player = PlayerSearchResponse.model_validate(response, from_attributes=True)
    if response.status != "ok" or not response.groups or state.dataset_id.endswith("-guide"):
        return player
    if place_members and not public and state.dataset_id == "eldenring":
        for group in player.groups:
            for index, item in enumerate(group.results):
                if (item.entity_id in place_members and item.entity_type == "location"
                        and "exact" in item.hit_channels and "fuzzy" not in item.hit_channels):
                    group.results[index] = item.model_copy(update={"intent_section": "geography"})
        return player
    try:
        return _with_destinations(player, state, response, public, request)
    except (RepositoryVersionError, OSError, sqlite3.Error):
        # Optional detail reads must not take down the primary search path.
        return player


def _eligible_result(row: ResultView, kind: str, catalog: Any) -> bool:
    return (not row.matching_configurations and "fuzzy" not in row.hit_channels
            and (kind != "relationship_summary" or "relationship" in row.matched_fields)
            and listed_article(catalog, row.entity_id) == (row.article_entity_id or row.entity_id))


def _weight_readers(
    state: Any, response: SearchResponse, request: Request | None,
) -> tuple[Any, Any] | None:
    facade = getattr(state, "knowledge_facade", None)
    if (request is None or request.app.state is not state or not _matches_dataset(response, state.dataset_id)
            or not _approved_game(request.app, request, dataset_id="eldenring")
            or getattr(facade, "search_service", None) is not state.search_service):
        return None
    repo = _bound_repository(state, response.build_id)
    search = state.search_service.repository
    if repo is None or repo is search:
        return None
    options, baseline = repo.manifest.get("options"), repo.manifest["rag_baseline"]
    if not _active(options) or options.get("detail_game_version") != DETAIL_GAME_VERSION or not _active(baseline):
        return None
    if "manifest_sha256" in baseline and baseline["manifest_sha256"] != search.manifest.get("manifest_sha256"):
        return None
    for layer in (search, repo):
        if (not local_original(layer) or not _active(layer.manifest)
                or layer.manifest.get("active_build_id", layer.build_id) != layer.build_id
                or getattr(layer, "database_path", None) is None
                or file_identity(layer.database_path) != layer.verified_database_identity):
            return None
    return search, repo


def _weight_source(row: Mapping[str, Any]) -> bool:
    if not _active(row) or _revision(row, "local_regulation") is None:
        return False
    for ref in row["source_refs"]:
        # Only validate the stored SourceRef fields here. Optional restrictions were checked above.
        try:
            source = SourceRef.model_validate({k: ref[k] for k in SourceRef.model_fields if k in ref})
        except ValidationError:
            return False
        if source.source_id == "local_regulation" and (
            source.game_version != row.get("game_version") or not matches_original_regulation(source)
        ):
            return False
    return True


def _weight_row(repo: Any, eid: str) -> Mapping[str, Any] | None:
    records = repo.stats_for_entities([eid])
    rows = records.get(eid) if isinstance(records, Mapping) else None
    if not isinstance(rows, (list, tuple)) or not all(isinstance(row, Mapping) for row in rows):
        return None
    base = [row for row in rows if row.get("context") == "shared" and row.get("affinity") in (None, "standard")
            and row.get("upgrade_level") in (None, 0)]
    if len(base) != 1:
        return None
    row, = base
    weight, stat = row.get("weight"), row.get("stat_id")
    if (row.get("entity_id") != eid or row.get("build_id") != repo.build_id or not _weight_source(row)
            or not isinstance(stat, str) or not stat.strip() or type(row.get("upgrade_level")) not in (int, type(None))
            or type(weight) not in (int, float) or not math.isfinite(weight) or weight < 0):
        return None
    return row


def _named_weight(
    player: PlayerSearchResponse, state: Any, response: SearchResponse, request: Request | None,
) -> None:
    """Show one verified base weight on the named item's local card."""
    plan, conditions = response.query_plan, response.query_conditions
    question = conditions.get("question") or {}
    if (state.dataset_id != "eldenring" or response.total != 1 or len(response.groups) != 1
            or len(response.groups[0].results) != 1 or conditions.get("issues")
            or question.get("kind") != "subject" or tuple(question.get("goals", ())) != ("detail",)
            or len(question.get("subjects", ())) != 1 or not weight_question(conditions.get("description") or "")
            or plan.get("stat_context") not in ("any", "shared")):
        return
    result = response.groups[0].results[0]
    eid = result.entity_id
    if (result.entity_type not in {"weapon", "armor", "talisman"} or "exact" not in result.hit_channels
            or tuple(plan.get("entity_anchor_ids", ())) != (eid,) or result.article_entity_id not in (None, eid)
            or not _eligible_result(result, "detail", state.catalog_service)):
        return
    pair = _weight_readers(state, response, request)
    if pair is None:
        return
    search, repo = pair
    indexed, detail = _weight_row(search, eid), _weight_row(repo, eid)
    fields = ("stat_id", "game_version", "context", "affinity", "upgrade_level", "weight")
    if detail is None or indexed is None or any(detail.get(k) != indexed.get(k) for k in fields):
        return
    for hit in result.evidence:
        fact = hit.structured_fact or {}
        if hit.evidence_type != "stat" or "weight" not in fact:
            continue
        if fact.get("context") != "shared" and hit.evidence_id != indexed["stat_id"]:
            continue
        if (hit.entity_id != eid or hit.evidence_id != indexed["stat_id"] or hit.game_version != indexed["game_version"]
                or type(fact["weight"]) not in (int, float) or any(fact.get(k) != indexed.get(k) for k in fields)
                or not _weight_source(dict(fact, source_refs=hit.source_refs))):
            return
    current = _weight_readers(state, response, request)
    if current is None or current[0] is not search or current[1] is not repo:
        return
    weight = detail["weight"]
    item = player.groups[0].results[0]
    player.groups[0].results[0] = item.model_copy(update={"equipment_hint": {"weight": weight}})


def _with_destinations(
    player: PlayerSearchResponse, state: Any, response: SearchResponse, public: bool, request: Request | None,
) -> PlayerSearchResponse:
    plan = response.query_plan
    diagnostics = plan.get("diagnostics") or {}
    subjects = diagnostics.get("questline_subject_ids") or ()
    described = _described_target(state, response, public)
    if described or plan.get("intent") == "acquisition" or response.query_conditions.get("route"):
        kind = "acquisition"
    elif not public and plan.get("intent") == "relationship" and plan.get("relationship_enabled"):
        kind = "relationship_summary"
    elif not public and subjects and diagnostics.get("quest_search", {}).get("enabled"):
        kind = "questline"
    else:
        if not public and plan.get("intent") == "entity_detail":
            _named_weight(player, state, response, request)
        return player
    repo = _bound_repository(state, response.build_id)
    if repo is None:
        return player
    rows = {
        row.entity_id: row for group in response.groups for row in group.results
        if _eligible_result(row, kind, state.catalog_service)
    }
    hint: dict[str, Any] = {"intent_section": kind}
    constraints: dict[str, RouteQuery] = {}
    if kind == "questline":
        if not (state.detail_projection_service.quest_enabled and state.ui_config.quest_player_enabled):
            return player
        rows = {eid: row for eid, row in rows.items() if eid in subjects and _quest_hit(row)}
        # Only one named, unambiguous character can qualify. No per-result detail reads.
        if len(rows) != 1:
            return player
        eid, result = next(iter(rows.items()))
        if "quest_step_order" in diagnostics:
            if (response.total != 1 or not numbered_quest_enabled(state, public=public)
                    or result.entity_type != "character" or "quest_stage.title" not in result.matched_fields):
                return player
            order = diagnostics["quest_step_order"]
            step = verified_quest_step(repo, eid, order, response.effective_scope)
            if (not step or diagnostics.get("quest_step_match") != {"entity_id": eid, "stage_id": step.stage_id}
                    or not step.sources <= {(r.get("source_id"), r.get("revision")) for r in result.source_refs}):
                return player
            hint["intent_quest_stage"] = PlayerQuestStage(stage_id=step.stage_id, display_order=order)
        elif repo.questline_status_for_character(eid) != "available":
            return player
    elif described:
        if getattr(repo, "public_only", None) is not False:
            return player
        rows = {eid: row for eid, row in rows.items() if DESCRIPTION_ACQUISITION_FIELD in row.matched_fields}
        # The parsed description includes a generic acquisition question, never a method or price.
        constraints = dict.fromkeys(rows, RouteQuery(frozenset(), frozenset(), "", None, None))
    elif kind == "acquisition":
        constraints = _acquisition_constraints(response, rows, public)
        rows = {eid: rows[eid] for eid in constraints}
    if not rows:
        return player
    if kind == "relationship_summary":
        entities, records = _relationship_rows(state.detail_projection_service, rows)
    else:
        entities = repo.get_entities_many(rows)
        records = repo.acquisitions_for_entities(rows) if kind == "acquisition" else {}
    for group, original in zip(player.groups, response.groups):
        for index, item in enumerate(group.results):
            eid = item.entity_id
            entity = entities.get(eid) or {}
            if eid not in rows or entity.get("entity_id") != eid or entity.get("entity_type") != item.entity_type:
                continue
            if (kind == "acquisition" or "intent_quest_stage" in hint) and entity.get("build_id") != repo.build_id:
                continue
            if (not (kind == "relationship_summary" and item.entity_type == "boss")
                    and kind not in EntryDetailService.section_kinds_for_entity(item.entity_type, entity.get("subcategory"))):
                continue
            if kind == "acquisition" and (
                rows[eid] is not original.results[index] or (public and not displayable_record(entity))
                or (described and not _described_member(described, rows[eid], entity))
                or not _acquisition(rows[eid], records.get(eid, ()), constraints[eid],
                                    response.build_id, repo.build_id, state.catalog_service if public else None)
            ):
                continue
            update = hint
            if kind == "relationship_summary":
                result = original.results[index]
                if result is not rows[eid] and not _eligible_result(result, kind, state.catalog_service):
                    continue
                matches = _relation_matches(result, records.get(eid, ()), diagnostics)
                if not matches:
                    continue
                target = _relation_target(result, matches, entities, state.detail_projection_service, response.build_id)
                if target:
                    update = {**hint, "intent_relation": target}
            group.results[index] = item.model_copy(update=update)
    return player
