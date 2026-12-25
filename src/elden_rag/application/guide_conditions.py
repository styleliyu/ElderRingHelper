"""Preserve guide prose unless the player asks to verify explicit equipment data."""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import replace
import re
from typing import Any

from elden_rag.application.configuration_search import configuration_issue
from elden_rag.domain.equipment import FIELD_LABELS
from elden_rag.domain.weapon_scaling import ScalingUnavailable, requires_source_rows
from elden_rag.retrieval.base import SearchRequest
from elden_rag.retrieval.conditions import parse_conditions
from elden_rag.retrieval.equipment_language import equipment_terms
from elden_rag.retrieval.guide_evidence import GuideRequirements
from elden_rag.retrieval.planner import QueryPlan
from elden_rag.retrieval.scope_language import scope_terms


_NUMBER = re.compile(r"[\d零〇一二两三四五六七八九十百千]")
_LEVEL = re.compile(r"\+\s*\d{1,2}(?![\d.%])")
_STAT_OR_COST = re.compile(
    r"数值|面板|补正|多重(?=[呢吗? ]|$)|消耗(?!品|道具)|耗蓝|耗费|费用|售价|价格|(?:持续|冷却)(?:时间|多久)"
    r"|\b(?:weigh(?:t|s|ing)?|how heavy|costs?|price|free to (?:cast|use)|stats?|scaling|duration|cooldown"
    r"|(?:need|require)s? (?:any )?(?:fp|hp|stamina)|stat requirements?|how long\b.{0,24}\blasts?)\b"
)
_ATTRIBUTE = re.compile("|".join(
    [r"\b(?:str|dex|int|fai|arc)\b"] + [
        rf"{label.removesuffix('需求')}|\b{key.removeprefix('requirements.')}\b"
        for key, label in FIELD_LABELS.items() if key.startswith("requirements.")
    ]
))
_AMOUNT = re.compile(
    r"多少|多高|几[点成秒倍]|一半|[零一二两三四五六七八九十百]+[点成倍]"
    r"|(?<![v.\d])\d+(?:\.\d+)?(?![.\d版])|\bhow (?:much|many)\b"
)
_EFFECT = re.compile(
    r"伤害|攻击力|减伤|提升|降低|增加|减少|加成|恢复|专注值|精力|卢恩|冷却|持续|"
    r"\b(?:damage|boost|bonus|increase|reduce|restore|fp|hp|stamina|runes?)\b"
)


def guide_search_request(
    request: SearchRequest, *, scope_table: Mapping[str, Sequence[str]] | None = None,
) -> SearchRequest:
    if not request.automatic_conditions:
        return request
    if scope_table and not request.supports_content_scope and "scope" not in request.ignored_conditions:
        scope = scope_terms(request.query, scope_table)
        if scope.exclusive or scope.conflict:
            return request
    equipment = equipment_terms(request.query, request.ignored_conditions)
    if requires_source_rows(equipment.selected):
        return request
    if _NUMBER.search(request.query):
        if _LEVEL.search(request.query) or "upgrade_level" in (equipment.selected or {}):
            return request
        # A guide can mention dates, patch versions, counts or an effect. Only
        # bind the number when the equipment grammar recognized a predicate.
        parsed = parse_conditions(request.query, ignored=request.ignored_conditions)
        if any(parsed.branches):
            return request
    return replace(request, automatic_conditions=False)


def guide_configuration_issue(
    request: SearchRequest, conditions: Mapping[str, Any],
) -> tuple[str, str] | None:
    selected = conditions.get("equipment") or {}
    if requires_source_rows(selected) or "upgrade_level" in selected:
        return configuration_issue(ScalingUnavailable("no_equipment_source"))
    if (any(conditions.get("branches", ())) or request.numeric_conditions or request.condition_branches
            or request.filters.stat_min is not None or request.filters.stat_max is not None):
        return (
            "这份指南没有逐件装备的数值表，无法核对这些条件。可撤销数值条件后搜索说明。",
            "This guide has no per-item stats to check these filters. Remove the numeric filters to search the text.",
        )
    return None


def _asks_for_value(text: str) -> bool:
    requirements = GuideRequirements.parse(text)
    if requirements.measured or any(flag.startswith(("cost_", "free_")) for flag in requirements.flags):
        return True
    if _STAT_OR_COST.search(text) or any(label in text for label in FIELD_LABELS.values()):
        return True
    amount = _AMOUNT.search(text)
    if _ATTRIBUTE.search(text):
        return bool(amount or re.search(r"要求|需求|\b(?:required|requirements?|needed)\b", text))
    return bool(amount and _EFFECT.search(text))


def add_guide_value_notice(plan: QueryPlan, conditions: dict[str, Any], matches: frozenset[str]) -> None:
    """An exact title match locates a guide but cannot validate a stat or cost."""
    if not plan.question or not plan.request or plan.request.ignored_conditions or plan.skill:
        return
    question = conditions.get("question") or {}
    named_detail = question.get("kind") == "subject" and "detail" in plan.question.goals
    # An informal bound can survive as prose without an executable numeric filter.
    prose_filter = not question and plan.question.goals == ("filter",) and not conditions.get("applied")
    if not (named_detail or prose_filter):
        return
    if not any(eid in matches for mention in plan.mention_matches for eid in mention["entity_ids"]):
        return
    # The planner already removed resolved titles, including their numbers.
    if not _asks_for_value(conditions.get("description") or ""):
        return
    conditions["notices"] = [*conditions.get("notices", ()), "已找到相关指南。请在原文中核对具体数值或条件。"]
    conditions["notices_en"] = [
        *conditions.get("notices_en", ()),
        "Found a matching guide. Please check the original text for exact values or conditions.",
    ]
