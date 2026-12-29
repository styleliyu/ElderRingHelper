"""Project candidate groups from explicit quest and relationship records."""
from __future__ import annotations

from collections import defaultdict
from collections.abc import Mapping
import json
from typing import Any

from elden_rag.application.article_intents import numbered_quest_rows
from elden_rag.retrieval.base import Candidate
from elden_rag.retrieval.query import normalize_user_query
from elden_rag.storage import ReadOnlyRepository


_QUEST_EVIDENCE_LABELS = {
    "guide": "攻略提示",
    "game_script": "游戏脚本已验证",
    "reviewed_derivation": "人工审核推导",
    "unknown": "尚未验证",
}


def quest_projection_candidates(
    plan: Any,
    *,
    repository: ReadOnlyRepository,
    build_id: str,
    limit: int,
    public_only: bool = False,
) -> tuple[Candidate, ...]:
    """Read the bounded quest projection without entering the old indexes."""

    if plan.request is None:
        return ()
    # The same local index may serve public and private requests concurrently.
    public_only = (
        public_only or repository.public_only
        or not getattr(plan.request, "allow_local_descriptions", True)
    )
    if public_only and "quest_step_order" in plan.diagnostics:
        return ()
    # An explicit non-character filter is a caller boundary.  Inferred
    # entity types remain eligible because a location/stage query should
    # still be able to return the character whose quest contains it.
    if (
        bool(plan.diagnostics.get("explicit_entity_types"))
        and plan.entity_types
        and "character" not in plan.entity_types
    ):
        return ()
    search = getattr(repository, "search_quest_projection", None)
    if not callable(search):
        return ()
    terms = tuple(
        dict.fromkeys(
            normalize_user_query(str(value))
            for value in (plan.keywords or (plan.normalized_query,))
            if normalize_user_query(str(value))
        )
    )
    if not terms:
        return ()
    try:
        if public_only:
            rows = search(terms, scope=plan.content_scope, limit=limit, public_only=True)
            rows = tuple(
                row for row in rows or ()
                if isinstance(row, Mapping) and row.get("visibility") == "public_only"
            )
        else:
            rows = search(terms, scope=plan.content_scope, limit=limit)
    except TypeError:
        if public_only:
            return ()
        # Keep injected read-only test repositories compatible with the
        # small pre-P4 method shape while the real repository remains
        # explicit about scope and the hard candidate cap.
        try:
            rows = search(terms, limit=limit)
        except Exception:
            return ()
    except Exception:
        # The additive route is fail-closed: a malformed optional
        # projection must not take down the established P1 search path.
        return ()

    if "quest_step_order" in plan.diagnostics:
        rows = numbered_quest_rows(plan, repository, rows)
    grouped = _group_quest_matches(rows, terms)
    candidates: list[Candidate] = []
    for entity_id, bucket in grouped.items():
        matched = tuple(sorted(bucket["matched_terms"]))
        coverage = len(matched) / len(terms)
        matches = tuple(
            bucket["matches"][key]
            for key in sorted(bucket["matches"])
        )
        source_refs = tuple(
            bucket["source_refs"][key]
            for key in sorted(bucket["source_refs"])
        )
        evidence_levels = tuple(sorted(bucket["evidence_levels"]))
        target_reasons = tuple(
            "支线阶段命中："
            + str(item["quest_id"])
            + (f" / {item['stage_id']}" if item.get("stage_id") else "")
            for item in matches
        )
        label_reasons = tuple(
            f"证据标签：{_QUEST_EVIDENCE_LABELS.get(level, level)}"
            for level in evidence_levels
        )
        candidates.append(
            Candidate(
                entity_id=entity_id,
                channel="structured",
                matched_fields=tuple(bucket["matched_fields"]),
                raw_score=1.0 + coverage + min(0.25, len(matches) / 1000),
                evidence_ids=(),
                build_id=build_id,
                reasons=(*target_reasons, *label_reasons),
                diagnostics={
                    "entity_type": "character",
                    "quest_projection": True,
                    "quest_visibility": "public_only" if public_only else "local_only",
                    "quest_matches": matches,
                    "quest_source_refs": source_refs,
                    "quest_evidence_levels": evidence_levels,
                    "matched_terms": matched,
                    "query_terms": terms,
                    "all_terms": len(matched) == len(terms),
                    "term_coverage": coverage,
                    "hit_channel": "questline",
                    "quest_scope": bucket["scope"],
                },
            )
        )
    candidates.sort(
        key=lambda candidate: (
            -int(candidate.diagnostics.get("all_terms", False)),
            -float(candidate.diagnostics.get("term_coverage", 0.0)),
            -candidate.raw_score,
            candidate.entity_id,
        )
    )
    return tuple(candidates)


def _group_quest_matches(rows: Any, terms: tuple[str, ...]) -> dict[str, dict[str, Any]]:
    grouped: dict[str, dict[str, Any]] = {}
    for row in rows or ():
        if not isinstance(row, Mapping):
            continue
        entity_id = str(row.get("entity_id") or "")
        quest_id = str(row.get("quest_id") or "")
        if not entity_id or not quest_id:
            continue
        search_text = normalize_user_query(str(row.get("search_text") or ""))
        matched_terms = tuple(term for term in terms if term in search_text)
        if not matched_terms:
            continue
        stage_id_value = row.get("stage_id")
        stage_id = str(stage_id_value) if stage_id_value else None
        bucket = grouped.setdefault(
            entity_id,
            {
                "matched_terms": set(),
                "matched_fields": [],
                "matches": {},
                "source_refs": {},
                "evidence_levels": set(),
                "scope": str(row.get("scope") or "base_game"),
            },
        )
        bucket["matched_terms"].update(matched_terms)
        for field_name in row.get("projection_fields") or ():
            value = str(field_name)
            if value and value not in bucket["matched_fields"]:
                bucket["matched_fields"].append(value)
        match_key = (quest_id, stage_id or "")
        bucket["matches"].setdefault(
            match_key,
            {
                "quest_id": quest_id,
                "stage_id": stage_id,
                "scope": str(row.get("scope") or bucket["scope"]),
            },
        )
        for source_ref in row.get("source_labels") or ():
            if not isinstance(source_ref, Mapping):
                continue
            source_id = str(source_ref.get("source_id") or "")
            if not source_id:
                continue
            safe_ref = {
                "source_id": source_id,
                "revision": str(source_ref.get("revision") or ""),
                "kind": str(source_ref.get("kind") or "fact"),
            }
            ref_key = json.dumps(safe_ref, ensure_ascii=False, sort_keys=True)
            bucket["source_refs"][ref_key] = safe_ref
        bucket["evidence_levels"].update(
            str(value)
            for value in row.get("evidence_levels") or ()
            if str(value)
        )
    return grouped


def _relation_anchor_groups(
    repository: ReadOnlyRepository,
    keywords: tuple[str, ...],
    query: str | None,
    anchor_ids: tuple[str, ...],
) -> list[set[str]]:
    anchor_groups: list[set[str]] = [
        {
            str(row["entity_id"])
            for row in repository.find_entities_by_alias(keyword, limit=20)
        }
        for keyword in keywords
    ]
    anchor_groups.extend(
        {str(entity_id)}
        for entity_id in anchor_ids
        if str(entity_id)
    )
    normalized_query = normalize_user_query(query or "")
    if normalized_query:
        embedded: dict[str, set[str]] = defaultdict(set)
        for row in repository.iter_alias_records():
            alias = str(row.get("normalized_alias") or "")
            if alias and alias in normalized_query:
                embedded[alias].add(str(row["entity_id"]))
        anchor_groups.extend(embedded.values())

    # Overlapping aliases (for example a full title and its short form)
    # are alternatives for one endpoint, not separate relation endpoints.
    merged_groups: list[set[str]] = []
    for group in anchor_groups:
        if not group:
            continue
        overlaps = [existing for existing in merged_groups if existing & group]
        if overlaps:
            combined = set(group)
            for existing in overlaps:
                combined.update(existing)
                merged_groups.remove(existing)
            merged_groups.append(combined)
        else:
            merged_groups.append(set(group))
    return merged_groups


def _relation_supported(
    row: Mapping[str, Any], endpoints: set[str], anchor_groups: list[set[str]],
) -> bool:
    certainty = str(row.get("certainty") or "").casefold()
    assertion = row.get("assertion_type")
    confirmed = certainty == "confirmed" and assertion == "direct_fact"
    if endpoints:
        return confirmed and {
            str(row.get("source_entity_id") or ""),
            str(row.get("target_entity_id") or ""),
        } <= endpoints
    if not confirmed and not (
        certainty == "high" and assertion == "plot_inference" and row.get("inference_note")
    ):
        return False
    if len(anchor_groups) < 2:
        return True
    pair = {str(row["source_entity_id"]), str(row["target_entity_id"])}
    return all(pair & group for group in anchor_groups)


def formal_relation_candidates(
    repository: ReadOnlyRepository,
    build_id: str,
    keywords: tuple[str, ...],
    *,
    query: str | None = None,
    entity_types: tuple[str, ...] = (),
    anchor_ids: tuple[str, ...] = (),
    endpoint_ids: tuple[str, ...] = (),
) -> list[Candidate]:
    """Keep inferred links outside queries constrained to two explicit endpoints."""
    anchor_groups = _relation_anchor_groups(repository, keywords, query, anchor_ids)
    anchors = set().union(*anchor_groups)
    endpoint_id_set = {str(entity_id) for entity_id in endpoint_ids if str(entity_id)}
    relation_lookup_ids = endpoint_id_set or anchors
    if not relation_lookup_ids:
        return []
    relations = {
        str(row["relationship_id"]): row
        for entity_id in relation_lookup_ids
        for row in repository.relations_for_entity(entity_id, limit=10000)
        if _relation_supported(row, endpoint_id_set, anchor_groups)
    }
    candidates: list[Candidate] = []
    for relationship_id, row in sorted(relations.items()):
        endpoints = (str(row["source_entity_id"]), str(row["target_entity_id"]))
        for entity_id in endpoints:
            entity = repository.get_entity(entity_id)
            if entity_types and (
                entity is None or str(entity.get("entity_type") or "") not in entity_types
            ):
                continue
            candidates.append(
                Candidate(
                    entity_id=entity_id,
                    channel="structured",
                    matched_fields=("relationship",),
                    raw_score=100.0,
                    evidence_ids=(relationship_id,),
                    build_id=build_id,
                    reasons=(f"正式关系记录命中: {relationship_id}",),
                    diagnostics={
                        "entity_type": (
                            str(entity.get("entity_type") or "unknown")
                            if isinstance(entity, Mapping)
                            else "unknown"
                        ),
                        "relation_layer": "direct",
                        "relationship_ids": (relationship_id,),
                        "required_relationship_ids": (relationship_id,),
                        "confirmed_relation": (
                            str(row.get("certainty") or "").casefold() == "confirmed"
                            and str(row.get("assertion_type") or "") == "direct_fact"
                        ),
                        "relation_endpoints": endpoints,
                        "relation_candidate_source": (
                            "p2_5_endpoint_supplement"
                            if endpoint_id_set
                            else "formal_alias"
                        ),
                        "matched_terms": keywords,
                    },
                )
            )
    return candidates
