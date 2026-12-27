"""Expose a chapter or a verified quest step in the mounted detail edition."""
from __future__ import annotations

import sqlite3
from typing import Any

from elden_rag.application.article_intents import confirmed_relation, relation_results, verified_quest_step
from elden_rag.application.entry_chapters import displayable_record
from elden_rag.application.entry_detail_service import EntryDetailService
from elden_rag.application.relation_graph_service import boss_character_relations
from elden_rag.config import Profile
from elden_rag.domain.acquisition import sanitize_acquisition_dict
from elden_rag.domain.search import ResultView, SearchResponse
from elden_rag.storage import RepositoryVersionError

from .player_search import PlayerQuestStage, PlayerSearchResponse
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


def _own_facts(row: ResultView, kind: str, field: str) -> dict[str, dict[str, Any]]:
    facts = {}
    for evidence in row.evidence:
        fact = evidence.structured_fact
        if (evidence.evidence_type == kind and evidence.entity_id == row.entity_id and evidence.evidence_id
                and evidence.source_refs and fact and fact.get(field) == evidence.evidence_id):
            facts[evidence.evidence_id] = fact
    return facts


def _acquisition(row: ResultView, records: tuple[dict[str, Any], ...], public: bool) -> bool:
    facts = _own_facts(row, "acquisition", "acquisition_id")
    for record in records:
        fact = facts.get(record.get("acquisition_id"))
        if (fact and record.get("entity_id") == row.entity_id and record.get("source_refs")
                and fact.get("acquisition_type") == record.get("acquisition_type") not in (None, "", "unknown")
                and (not public or displayable_record(record)) and sanitize_acquisition_dict(record)):
            return True
    return False


def _relation(row: ResultView, records: tuple[dict[str, Any], ...], diagnostics: dict[str, Any]) -> bool:
    facts = _own_facts(row, "relation", "relationship_id")
    for record in records:
        fact = facts.get(record.get("relationship_id"))
        if (not fact or not record.get("source_refs") or not confirmed_relation(fact) or not confirmed_relation(record)
                or row.entity_id not in (fact["source_entity_id"], fact["target_entity_id"])
                or any(record.get(k) != fact.get(k) for k in (
                    "source_entity_id", "target_entity_id", "relationship_type", "directionality"))):
            continue
        if diagnostics.get("relation_scope") is None or row.entity_id in relation_results(record, diagnostics):
            return True
    return False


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
    bosses = {eid for eid, row in rows.items() if row.entity_type == "boss" and records.get(eid)}
    review = getattr(repo, "character_directory_reviews", None)
    if not bosses:
        return repo.get_entities_many(rows), records
    if (not callable(review) or getattr(detail, "profile", None) != Profile.LOCAL_FULL
            or getattr(repo, "public_only", None) is not False or getattr(repo, "is_mod_guide", False)):
        return repo.get_entities_many(rows), {eid: values for eid, values in records.items() if eid not in bosses}
    # Load all endpoints once for this page, then apply the same decision as each Boss detail.
    endpoints = {rid for eid in bosses for fact in records[eid] for key in ("source_entity_id", "target_entity_id")
                 if (rid := fact.get(key))}
    entities = repo.get_entities_many(endpoints.union(rows))
    reviews = review()
    for eid in bosses:
        entity = entities.get(eid) or {}
        records[eid] = (
            boss_character_relations(entity, records[eid], entities, reviews)
            if entity.get("build_id") == repo.build_id and reviews else ()
        )
    return entities, records


def player_destinations(state: Any, response: SearchResponse, *, public: bool) -> PlayerSearchResponse:
    player = PlayerSearchResponse.model_validate(response, from_attributes=True)
    if response.status != "ok" or not response.groups or state.dataset_id.endswith("-guide"):
        return player
    try:
        return _with_destinations(player, state, response, public)
    except (RepositoryVersionError, OSError, sqlite3.Error):
        # Optional detail reads must not take down the primary search path.
        return player


def _with_destinations(
    player: PlayerSearchResponse, state: Any, response: SearchResponse, public: bool,
) -> PlayerSearchResponse:
    plan = response.query_plan
    diagnostics = plan.get("diagnostics") or {}
    subjects = diagnostics.get("questline_subject_ids") or ()
    if plan.get("intent") == "acquisition" or response.query_conditions.get("route"):
        kind = "acquisition"
    elif not public and plan.get("intent") == "relationship" and plan.get("relationship_enabled"):
        kind = "relationship_summary"
    elif not public and subjects and diagnostics.get("quest_search", {}).get("enabled"):
        kind = "questline"
    else:
        return player
    repo = _bound_repository(state, response.build_id)
    if repo is None:
        return player
    rows = {
        row.entity_id: row for group in response.groups for row in group.results
        if not row.matching_configurations and "fuzzy" not in row.hit_channels
        and listed_article(state.catalog_service, row.entity_id) == (row.article_entity_id or row.entity_id)
    }
    hint: dict[str, Any] = {"intent_section": kind}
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
    elif kind == "acquisition":
        rows = {eid: r for eid, r in rows.items() if any(f.startswith("acquisition") for f in r.matched_fields)}
    else:
        rows = {eid: r for eid, r in rows.items() if "relationship" in r.matched_fields}
    if not rows:
        return player
    if kind == "relationship_summary":
        entities, records = _relationship_rows(state.detail_projection_service, rows)
    else:
        entities = repo.get_entities_many(rows)
        records = repo.acquisitions_for_entities(rows) if kind == "acquisition" else {}
    for group in player.groups:
        for index, item in enumerate(group.results):
            eid = item.entity_id
            entity = entities.get(eid) or {}
            if eid not in rows or entity.get("entity_id") != eid or entity.get("entity_type") != item.entity_type:
                continue
            if "intent_quest_stage" in hint and entity.get("build_id") != repo.build_id:
                continue
            if (not (kind == "relationship_summary" and item.entity_type == "boss")
                    and kind not in EntryDetailService.section_kinds_for_entity(item.entity_type, entity.get("subcategory"))):
                continue
            if kind == "acquisition" and not _acquisition(rows[eid], records.get(eid, ()), public):
                continue
            if kind == "relationship_summary" and not _relation(rows[eid], records.get(eid, ()), diagnostics):
                continue
            group.results[index] = item.model_copy(update=hint)
    return player
