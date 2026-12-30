"""Check a named relationship against the currently mounted formal edge before answering."""
from __future__ import annotations

from collections.abc import Mapping
from dataclasses import replace
import re
import sqlite3
from typing import Any

from elden_rag.application.article_intents import (
    _PERSON_TYPES, _ROLES, _fact_sources, _named_allegiance_edges, focus_character_request, relation_results,
)
from elden_rag.application.search_projection import structured_fact_for_evidence
from elden_rag.application.search_subjects import explicit_conditions, question_notice
from elden_rag.domain.search import SearchResponse
from elden_rag.retrieval.base import SearchRequest
from elden_rag.retrieval.intent import QueryIntent
from elden_rag.retrieval.planner import QueryPlan, QueryPlanner
from elden_rag.storage import RepositoryVersionError


_KINDS = {
    "亲属": "family", "亲人": "family", "家人": "family", "配偶": "spouses", "夫妻": "spouses",
    "兄弟姐妹": "siblings", "手足": "siblings",
}
_KIN = "|".join((*_KINDS, "同一个人"))
_PAIR = re.compile(rf"(.+?)(?:和|与|跟)(.+?)(?:是不是|是否为|是)({_KIN})(?:吗|么)?")
_POSSESSIVE = re.compile(rf"(.+?)(?:是不是|是否为|是)(.+?)的({_KIN})(?:吗|么)?")
_LOYAL = re.compile(r"(.+?)(?:是否)?(?:效忠于?|侍奉|追随(?!者)|效力于|效命于)(.+?)(?:吗|么)")


def _unique_person(structured: Any, name: str, scope: str) -> tuple[tuple[str, ...], str] | None:
    aliases = structured.repository.find_alias_matches(
        name.strip(), limit=33, entity_types=_PERSON_TYPES, content_scope=scope,
    )
    if not aliases or len(aliases) >= 33:
        return None
    ids = tuple(dict.fromkeys(row["entity_id"] for row in aliases))
    identities = {structured.entity_metadata(eid).get("identity_id") or eid for eid in ids}
    return (ids, next(iter(identities))) if len(identities) == 1 else None


def paired_relationship(plan: QueryPlan, request: SearchRequest, structured: Any) -> QueryPlan | None:
    """Resolve both names before single-subject focus can discard the second one."""
    if (not request.automatic_conditions or "question" in request.ignored_conditions or not plan.request
            or request.semantic_queries or plan.skill or explicit_conditions(request)
            or not callable(getattr(getattr(structured, "repository", None), "find_alias_matches", None))):
        return None
    text = request.query.strip().rstrip("?？。!！").strip()
    pair = _PAIR.fullmatch(text) or _POSSESSIVE.fullmatch(text)
    loyal = _LOYAL.fullmatch(text)
    if not pair and not loyal and not re.search(r"听从谁的(?:指令|安排|命令)", text):
        return None
    if structured.repository.find_alias_matches(text, limit=1):
        return None
    conditions = dict(plan.diagnostics.get("query_conditions") or {})
    role = _KINDS.get(pair[3]) if pair else "allegiance" if loyal else None
    match = pair or loyal
    subject = target = None
    if role and match and not any(conditions.get(key) for key in (
        "issues", "route", "equipment", "branches", "clauses", "preferences",
    )):
        subject = _unique_person(structured, match[1], plan.content_scope)
        target = _unique_person(structured, match[2], plan.content_scope)
    if not role or not subject or not target or subject[1] == target[1]:
        return question_notice(
            plan, "clarify", message="请核对两个人物的完整名称和直接关系。无法凭未收录的关系推断否定结论。",
            message_en="Check the two names and the direct relationship. A missing record cannot prove a negative.",
        )
    types = tuple(t for t in _PERSON_TYPES if not request.entity_types or t in request.entity_types)
    allowed = frozenset(target[0]) if types else frozenset()
    if plan.request.allowed_entity_ids is not None:
        allowed &= plan.request.allowed_entity_ids
    name = match[1].strip()
    scoped = replace(plan.request, query=name, allowed_entity_ids=allowed, entity_types=types, filters=request.filters)
    rule = _ROLES[role]
    conditions.pop("question", None)
    conditions["applied"] = [*conditions.get("applied", ()),
                             {"id": "question", "label": rule.label, "label_en": rule.label_en}]
    scope = {"role": role, "subject_ids": subject[0], "requested_target_ids": target[0]}
    return replace(
        plan, request=scoped, intent=QueryIntent.RELATIONSHIP, keywords=(name,), anchor=name,
        entity_types=types, filters=request.filters, relationship_enabled=True, channels=("structured",),
        entity_anchor_ids=(), form_anchor_ids=(), identity_anchor_ids=(), coverage_passes=(), fallback=False,
        matched_rules=(*plan.matched_rules, role), diagnostics={
            **plan.diagnostics, "relation_scope": scope, "query_conditions": conditions,
            "focused_question": True, "descriptive_context": False,
        },
    )


def _available(row: Mapping[str, Any]) -> bool:
    return (row.get("withdrawn", False) is False and row.get("revoked", False) is False
            and row.get("reviewed", True) is True and row.get("availability", "available") == "available"
            and ("uses" not in row or isinstance(row["uses"], (list, tuple)) and "local" in row["uses"]))


def _current(repository: Any, build: str) -> bool:
    manifest = getattr(repository, "manifest", None)
    return bool(
        isinstance(manifest, Mapping) and _available(manifest)
        and getattr(repository, "public_only", None) is False and not getattr(repository, "_closed", False)
        and build == repository.build_id == manifest.get("active_build_id") == manifest.get("build_id", build)
    )


def _matches_question(response: SearchResponse, planner: QueryPlanner, structured: Any) -> bool:
    request = response.request
    if any(request.get(key) for key in (
        "filters", "numeric_conditions", "condition_branches", "catalog_regions", "catalog_acquisition_types",
    )):
        return False
    original = SearchRequest(
        query=request["query"], entity_types=tuple(request.get("entity_types", ())),
        content_scope=request.get("content_scope", "all"),
        automatic_conditions=request.get("automatic_conditions", True),
        ignored_conditions=tuple(request.get("ignored_conditions", ())),
    )
    plan = planner.plan(original)
    resolved = paired_relationship(plan, original, structured) or focus_character_request(plan, original, structured)
    expected = resolved.diagnostics.get("relation_scope")
    diagnostics = response.query_plan["diagnostics"]
    actual = diagnostics["relation_scope"]
    if not expected or expected.keys() != actual.keys():
        return False
    if diagnostics.get("include_child_endpoint") != resolved.diagnostics.get("include_child_endpoint"):
        return False
    return all(
        isinstance(actual[k], (list, tuple)) and tuple(actual[k]) == tuple(v)
        if k in ("subject_ids", "requested_target_ids") else v == actual[k]
        for k, v in expected.items()
    )


def recheck_relationships(
    response: SearchResponse, repository: Any, planner: QueryPlanner, structured: Any,
) -> SearchResponse | None:
    """Use only the selected direction and the live sources. Never promote unrelated prose."""
    diagnostics = response.query_plan.get("diagnostics") or {}
    scope = diagnostics.get("relation_scope")
    if (response.status != "ok" or not isinstance(scope, Mapping)
            or response.request.get("allow_local_descriptions", True) is not True
            or not isinstance(scope.get("subject_ids"), (list, tuple)) or not scope["subject_ids"]
            or not all(isinstance(value, str) and value for value in scope["subject_ids"])):
        return None
    groups = []
    try:
        if (not _current(repository, response.build_id) or structured.repository is not repository
                or not _matches_question(response, planner, structured)):
            return None
        keys = tuple(dict.fromkeys(
            item.evidence_id for group in response.groups for row in group.results for item in row.evidence
            if item.evidence_type == "relation"
        ))
        if not keys:
            return None
        records = repository.get_evidence_many(keys)
        if scope.get("target_title"):
            by_subject = {owner: tuple(records.values()) for owner in scope["subject_ids"]}
            named = _named_allegiance_edges(repository, by_subject, scope, response.request.get("content_scope", "all"))
            records = {edge["relationship_id"]: edge for rows in named.values() for edge in rows}
        for group in response.groups:
            results = []
            for row in group.results:
                if "requested_target_ids" in scope and (
                    not isinstance(scope["requested_target_ids"], (list, tuple))
                    or row.entity_id not in scope["requested_target_ids"]
                ):
                    return None
                verified = []
                for item in row.evidence:
                    raw = records.get(item.evidence_id)
                    if item.evidence_type != "relation":
                        continue
                    if (not raw or not _available(raw) or raw.get("evidence_type") != "relation"
                            or raw.get("build_id") != response.build_id or raw.get("relationship_id") != item.evidence_id
                            or item.entity_id != row.entity_id or row.entity_id not in relation_results(raw, diagnostics)
                            or item.strength not in (None, "direct") or item.text or item.chunk_id
                            or not _fact_sources(raw.get("source_refs")) or item.source_refs != raw["source_refs"]
                            or not all(isinstance(ref, Mapping) and _available(ref) for ref in item.source_refs)
                            or item.structured_fact != structured_fact_for_evidence(raw)):
                        return None
                    verified.append(item.model_copy(update={"strength": "direct", "publicly_releasable": False}))
                if not verified:
                    return None
                results.append(row.model_copy(update={"evidence": verified}))
            groups.append(group.model_copy(update={"results": results}))
        if not _current(repository, response.build_id):
            return None
    except (AttributeError, KeyError, TypeError, ValueError, OSError, sqlite3.Error, RepositoryVersionError):
        return None
    return response.model_copy(update={"groups": groups, "weak_results": []})
