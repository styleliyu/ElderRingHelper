"""Preserve guide prose unless the player asks to verify explicit equipment data."""

from __future__ import annotations

from collections.abc import Callable, Mapping, Sequence
from dataclasses import replace
import re
from typing import Any

from elden_rag.application.configuration_search import configuration_issue
from elden_rag.domain.equipment import FIELD_LABELS
from elden_rag.domain.weapon_scaling import ScalingUnavailable, requires_source_rows
from elden_rag.retrieval.base import SearchRequest
from elden_rag.retrieval.condition_targets import condition_target
from elden_rag.retrieval.conditions import only_condition_target, parse_conditions
from elden_rag.retrieval.equipment_language import CONFIGURATION_EXCLUSION_KEYS, equipment_terms
from elden_rag.retrieval.guide_evidence import GuideRequirements
from elden_rag.retrieval.guide_text import guide_target
from elden_rag.retrieval.planner import QueryPlan
from elden_rag.retrieval.query import normalize_user_query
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
_STRENGTH = re.compile(
    r"力气\s*(?=需求|要求|介于|(?:别|不[要能]?)超过|不[高低大小]于|至少|最[多少]|至多|[小大低高等]于|[<>=≤≥]"
    r"|[\d零〇一二两三四五六七八九十百千]+\s*(?:点\s*)?(?:或|及)?以[内上下])"
)
_EXPLICIT_BOUND = re.compile(r"不超过|不高于|不低于|至少|最多|至多|[小大低高等]于|[<>=≤≥]|\b(?:under|over|than|below|above)\b")
_SAVE = re.compile(r"存档|旧档|老档|原档|\bsave(?:s|game|games| files?)?\b")
_EDITION = re.compile(r"原版|本体|模组|旧版|\b(?:mods?|vanilla|unmodded|base[ -]game)\b")
_TRANSFER = re.compile(
    r"带(?:进|入|到|过来|过去)|转移|迁移|导入|继承|沿用|"
    r"\b(?:bring(?:ing)?|brought|carry(?:ing)?|carried|import(?:ed|ing)?|transfer(?:red|ring)?|migrat\w*)\b"
)
_UPGRADE_CONTEXT = re.compile(
    r"强化(?:等级)?(?:的)?上限|异常|离谱|失真|不正常|不对劲|出问题|过高|过低|兼容|风险|坏档|"
    r"\b(?:upgrade(?: level)? (?:cap|limit|ceiling)|abnormal\w*|unusual\w*|absurd\w*|excessive\w*|"
    r"too (?:much damage|hard|strong|high|low|weak)|broken|glitch\w*|bug(?:ged)?|compatib\w*|safe|risks?)\b"
)
_UPGRADE_LOOKUP = re.compile(
    r"攻击力|物理攻击|实际数据|装备数据|重量|需求|属性|哪些|列出|筛选|[<>≤≥=]|"
    r"(?:伤害|输出|攻击)(?:值|力)?(?:是|有|为|能到)?(?:多少|多高|几[点百千])|"
    r"\b(?:attack (?:power|rating)|ar|damage (?:numbers?|values?)|how (?:much|high)|"
    r"what(?:'s| is) (?:the |its )?damage|requirements?|which weapons?|filter|list)\b"
)

GuideNumericFilter = Callable[[Mapping[str, Any], tuple[str, ...]], frozenset[str] | None]


def guide_numeric_text(text: str) -> str:
    """The reviewed requirements use 力气 while the shared query grammar uses 力量."""
    return _STRENGTH.sub("力量", text)


def guide_numeric_remainder(description: str, *, has_type: bool) -> str:
    if only_condition_target(description):
        return ""
    if not has_type:
        return description.strip()
    target = condition_target(description, filtered=True, disjunction=False)
    if target.label and description.endswith(target.label):
        description = description.removesuffix(target.label).rstrip().removesuffix("的")
    return " ".join(term for term in description.split() if not only_condition_target(term))


def guide_literal_terms(request: SearchRequest) -> str:
    """Apply require-all to the textual remainder, never to a numeric operator."""
    if not request.automatic_conditions or not request.require_all_terms:
        return request.query
    parsed = parse_conditions(guide_numeric_text(request.query), ignored=request.ignored_conditions)
    if not any(parsed.branches) or parsed.issues:
        return request.query
    return guide_numeric_remainder(parsed.description, has_type=bool(parsed.entity_types))


def guide_numeric_supported(plan: QueryPlan, conditions: Mapping[str, Any]) -> bool:
    """No flat card can validate native configurations or mixed effect branches."""
    mixed = any(atom["kind"] != "numeric" for branch in conditions.get("clauses", ()) for atom in branch)
    return not (mixed or conditions.get("route") or plan.skill or plan.relationship_enabled
                or plan.stat_context != "any" or _LEVEL.search(conditions.get("description", "")))


def _upgrade_in_save_context(
    request: SearchRequest, scope_table: Mapping[str, Sequence[str]] | None,
) -> bool:
    """A carried weapon's level can describe a save compatibility problem."""
    if (request.numeric_conditions or request.condition_branches or request.filters.values()
            or request.manual_weapon_types or request.manual_armor_slots
            or request.content_scope != "all" or request.stat_context != "any"):
        return False
    text = request.query.replace("’", "'")
    if not (_SAVE.search(text) or (_EDITION.search(text) and _TRANSFER.search(text))):
        return False
    if (not _UPGRADE_CONTEXT.search(text) or _UPGRADE_LOOKUP.search(text) or _STAT_OR_COST.search(text)
            or _ATTRIBUTE.search(text) or len(_LEVEL.findall(text)) != 1):
        return False
    if scope_table and "scope" not in request.ignored_conditions:
        scope = scope_terms(text, scope_table)
        if scope.exclusive or scope.conflict or scope.scope == "dlc":
            return False
    parsed = parse_conditions(guide_numeric_text(text), ignored=request.ignored_conditions)
    return not (parsed.issues or parsed.branches or parsed.clauses or parsed.route
                or parsed.weapon_types or parsed.armor_slots or set(parsed.equipment or {}) - {"upgrade_level"})


def guide_search_request(
    request: SearchRequest, *, scope_table: Mapping[str, Sequence[str]] | None = None,
    has_numeric_facts: bool = False,
) -> SearchRequest:
    if not request.automatic_conditions:
        return request
    if scope_table and not request.supports_content_scope and "scope" not in request.ignored_conditions:
        scope = scope_terms(request.query, scope_table)
        if scope.exclusive or scope.conflict:
            return request
    if ("type" not in request.ignored_conditions and "question" not in request.ignored_conditions
            and guide_target(normalize_user_query(request.query), original=request.query)):
        return request
    equipment = equipment_terms(request.query, request.ignored_conditions)
    if (equipment.exclusion_issue or requires_source_rows(equipment.selected)
            or not CONFIGURATION_EXCLUSION_KEYS.isdisjoint(equipment.selected)):
        return request
    if _NUMBER.search(request.query):
        if _LEVEL.search(request.query) or "upgrade_level" in (equipment.selected or {}):
            if not equipment.issues and _upgrade_in_save_context(request, scope_table):
                # Keep the original +N in the text so the guide passage must
                # still substantiate it. Manual ID and category limits survive.
                return replace(request, automatic_conditions=False)
            return request
        # A guide can mention dates, patch versions, counts or an effect. Only
        # bind the number when the equipment grammar recognized a predicate.
        text = guide_numeric_text(request.query) if has_numeric_facts else request.query
        parsed = parse_conditions(text, ignored=request.ignored_conditions)
        if any(parsed.branches) or (has_numeric_facts and parsed.issues and _EXPLICIT_BOUND.search(text)):
            return request
    return replace(request, automatic_conditions=False)


def guide_configuration_issue(
    request: SearchRequest, conditions: Mapping[str, Any],
) -> tuple[str, str] | None:
    selected = conditions.get("equipment") or {}
    if requires_source_rows(selected) or "upgrade_level" in selected or not CONFIGURATION_EXCLUSION_KEYS.isdisjoint(selected):
        return configuration_issue(ScalingUnavailable("no_equipment_source"))
    if (any(conditions.get("branches", ())) or request.numeric_conditions or request.condition_branches
            or request.filters.stat_min is not None or request.filters.stat_max is not None):
        return (
            "这份指南没有逐件装备的数值表，无法核对这些条件。可撤销数值条件后搜索说明。",
            "This guide has no per-item stats to check these filters. Remove the numeric filters to search the text.",
        )
    return None


def asks_for_guide_value(text: str) -> bool:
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
    if not asks_for_guide_value(conditions.get("description") or ""):
        return
    conditions["notices"] = [*conditions.get("notices", ()), "已找到相关指南。请在原文中核对具体数值或条件。"]
    conditions["notices_en"] = [
        *conditions.get("notices_en", ()),
        "Found a matching guide. Please check the original text for exact values or conditions.",
    ]
