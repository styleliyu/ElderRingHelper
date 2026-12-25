"""Preserve guide prose unless the player asks to verify explicit equipment data."""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import replace
import re
from typing import Any

from elden_rag.application.configuration_search import configuration_issue
from elden_rag.domain.weapon_scaling import ScalingUnavailable, requires_source_rows
from elden_rag.retrieval.base import SearchRequest
from elden_rag.retrieval.conditions import parse_conditions
from elden_rag.retrieval.equipment_language import equipment_terms
from elden_rag.retrieval.scope_language import scope_terms


_NUMBER = re.compile(r"[\d零〇一二两三四五六七八九十百千]")
_LEVEL = re.compile(r"\+\s*\d{1,2}(?![\d.%])")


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
