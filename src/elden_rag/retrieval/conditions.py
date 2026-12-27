"""Explicit query conditions, kept separate from approximate description retrieval."""
from __future__ import annotations

from dataclasses import dataclass
import math
import re
from typing import Any, Literal

from elden_rag.domain.equipment import FIELD_LABELS, NumericPredicate
from elden_rag.retrieval.acquisition_language import acquisition_terms
from elden_rag.retrieval.combat_effects import COMBAT_EFFECTS, negated_action, normalize_combat_effects
from elden_rag.retrieval.condition_labels import EFFECT_LABELS_EN, chip, numeric_label, qualifier_chip, target_chip
from elden_rag.retrieval.condition_language import (
    EFFECT_PATTERN, EFFECTS, ConditionGrouping, chinese_numbers, expand_shared_recovery,
    group_conditions, normalize_effect_text,
)
from elden_rag.retrieval.condition_targets import (
    WEAPON_TARGETS,
    compact_target,
    condition_target,
    only_condition_target,
    ungroup_annotations,
)
from elden_rag.retrieval.condition_vocabulary import condition_residue, normalize_comparisons
from elden_rag.retrieval.equipment_language import equipment_terms
from elden_rag.retrieval.scaling_language import scaling_alternatives
from elden_rag.retrieval.status_constraints import status_constraints


_ALIASES = {
    "weight": ("重量",), "fp_cost": ("专注值消耗", "消耗专注值", "fp消耗", "消耗fp"),
    "stamina_cost": ("精力消耗", "消耗精力", "耐力消耗"),
    **{f"requirements.{key}": (label + "需求", label + "要求", "需求" + label, "要求" + label, label)
       for key, label in (("strength", "力量"), ("dexterity", "灵巧"),
                         ("intelligence", "智力"), ("faith", "信仰"), ("arcane", "感应"))},
    **{field: (label, label.removesuffix("积累")) for field, label in FIELD_LABELS.items()
       if field.startswith("status_buildup.")},
}
_ALIASES["status_buildup.sleep"] += ("睡眠", "睡眠积累")
_ALIASES["status_buildup.madness"] += ("癫狂", "癫狂积累")
_FIELD_BY_ALIAS = {alias: field for field, aliases in _ALIASES.items() for alias in aliases}
_FIELDS = "|".join(map(re.escape, sorted(_FIELD_BY_ALIAS, key=len, reverse=True)))
_NUMBER = r"-?\d+(?:\.\d+)?(?:e[+-]?\d+)?(?!\d|[.,]\d)"
_OPERATOR = r"别超过|不要超过|不能超过|不超过|最多|不低于|不小于|不高于|不大于|至少|最少|至多|<=|>=|≤|≥|小于|低于|大于|高于|等于|<|>|="
_UNIT = r"(?:\s*(?:点(?![零〇一二两三四五六七八九\d])|个?单位|points?\b|units?\b))?"
_UNSUPPORTED_UNIT = re.compile(r"\s*(?:[%％]|公斤|千克|斤|磅|(?:kg|kilograms?|lb[s]?|pounds?|percent)\b)", re.I)
_CN_BOUND = rf"(?:(?:{_OPERATOR})\s*{_NUMBER}{_UNIT}|{_NUMBER}{_UNIT}\s*(?:以下|以内|以上))"
_POST_REQUIREMENT = re.compile(rf"(?:需要|需求|要求|所需)\s*({_CN_BOUND})\s*(力量|灵巧|智力|信仰|感应)")
_POST_COST = re.compile(rf"消耗\s*({_CN_BOUND})\s*(专注值|精力|耐力|fp)", re.I)
_COMPARISON = re.compile(
    rf"(?:自带)?(?P<field>{_FIELDS})\s*(?:为|是否|是|[:：]|还要?|要|范围)?\s*(?:"
    rf"(?P<between>介于|在)\s*(?P<low>{_NUMBER}){_UNIT}\s*(?:到|至|和|与|~|～|-)\s*"
    rf"(?P<high>{_NUMBER}){_UNIT}(?:\s*之间)?|"
    rf"(?P<op>{_OPERATOR})\s*(?P<value>{_NUMBER}){_UNIT})", re.I,
)
_FOLLOWING_BOUND = re.compile(
    r"\s*(?:(并且|同时|但是|或者|或是|且|和|与|及|但|或|but)\s*|(?=[\u4e00-\u9fff]))"
    rf"((?:{_OPERATOR})\s*{_NUMBER})(?!\s*[a-z])", re.I,
)
_EXCLUSION = re.compile(
    r"(?:不要|排除|不会造成|不造成|不引发|不施加|不带|不含|没有|无|不)(?:带|含|自带|附带)?(?:有)?(?:的)?"
    r"(出血|冻伤|中毒|猩红腐败|催眠|睡眠|发狂|癫狂|死诞)(?!(?:积累)?(?:抗性|耐性|伤害|免疫))(?:积累)?"
)


@dataclass(frozen=True, slots=True)
class QueryConditions:
    branches: tuple[tuple[NumericPredicate, ...], ...] = ()
    entity_types: tuple[str, ...] = ()
    description: str = ""
    applied: tuple[dict[str, str], ...] = ()
    issues: tuple[str, ...] = ()
    disjunction: bool = False
    has_condition_syntax: bool = False
    weapon_types: tuple[int, ...] = ()
    clauses: tuple[tuple[dict[str, Any], ...], ...] = ()
    interpretation: str = ''
    choices: tuple[dict[str, str], ...] = ()
    notices: tuple[str, ...] = ()
    preferences: tuple[str, ...] = ()
    equipment: dict[str, str | int] | None = None
    route: dict[str, Any] | None = None
    armor_slots: tuple[str, ...] = ()
    interpretation_en: str = ""
    notices_en: tuple[str, ...] = ()

    def as_dict(self) -> dict[str, Any]:
        return {"branches": [[p.as_dict() for p in branch] for branch in self.branches],
                "entity_types": list(self.entity_types), "description": self.description,
                "applied": list(self.applied), "issues": list(self.issues), "disjunction": self.disjunction,
                "weapon_types": list(self.weapon_types), "armor_slots": list(self.armor_slots),
                "clauses": self.clauses,
                "interpretation": self.interpretation, "choices": self.choices,
                **({"interpretation_en": self.interpretation_en} if self.interpretation_en else {}),
                "notices": list(self.notices), "preferences": list(self.preferences),
                **({"notices_en": list(self.notices_en)} if self.notices_en else {}),
                **({"equipment": self.equipment} if self.equipment else {}),
                **({"route": self.route} if self.route else {})}


def _repeat_bound_field(text: str) -> str:
    """Give a second explicit bound its subject, preserving AND versus OR."""
    chunks = []
    previous = 0
    for comparison in _COMPARISON.finditer(text):
        at = comparison.end()
        while follow := _FOLLOWING_BOUND.match(text, at):
            join = "或" if (follow[1] or "").startswith("或") else "且"
            chunks.extend((text[previous:at], join, comparison["field"], follow[2]))
            previous = at = follow.end()
    return "".join((*chunks, text[previous:])) if chunks else text


def _configuration_subject(frame: str) -> str:
    """Verify the class or masked title without treating independent bounds as part of its name."""
    normalized = normalize_comparisons(frame)
    remainder = _EXCLUSION.sub(" ", _COMPARISON.sub(" ", normalized))
    if remainder != normalized:
        remainder = re.sub(r"并且|同时|或者?|和|且|与|及", " ", remainder)
    remainder = re.sub(r"^\s*(?:请问|请查|查询|看看)\s*", "", remainder)
    return compact_target(condition_residue(remainder))


def parse_conditions(
    query: str, *, ignored: tuple[str, ...] = (), enabled: bool = True, manual_numeric: bool = False,
    target_supplied: bool = False, named_weapon: bool = False,
) -> QueryConditions:
    """Explain natural condition groups; unsupported requirements stay visible."""
    if not enabled:
        return QueryConditions(description=query)
    # A correction retracts a proposed interpretation, not an absolute effect.
    text = chinese_numbers(re.sub(r"(?:不是|并非).*?而是", "", query))
    # Remove the negative syllable of yes/no questions before interpreting
    # innate effects, exclusions or acquisition prerequisites.
    for question, affirmative in (("有没有", "有"), ("能不能", "能"), ("可不可以", "可以"),
                                  ("会不会", "会"), ("是不是", "是")):
        text = text.replace(question, affirmative.rjust(len(question)))
    route = acquisition_terms(text, ignored, weapon_targets=WEAPON_TARGETS, target_supplied=target_supplied)
    status_text, status_issue = status_constraints(route.text, named_weapon=named_weapon)
    equipment = equipment_terms(status_text, ignored, weapon_targets=WEAPON_TARGETS, named_weapon=named_weapon,
                                subject_of=_configuration_subject)
    text = expand_shared_recovery(equipment.text)
    text = normalize_combat_effects(normalize_comparisons(text))
    if _EXCLUSION.search(text) or EFFECT_PATTERN.search(text):
        text = re.sub(r"\b(and|or)\b", lambda m: "和" if m[1].casefold() == "and" else "或", text, flags=re.I)
    text = re.sub(r'恢复(生命值|生命|血量|hp)(\s*(?:或者|或|和|及)\s*)(专注值|专注|fp)', r'恢复\1\2恢复\3', text)
    recovery = r'(?:回血|回蓝|恢复(?:生命值|生命|血量|hp|专注值|专注|fp))'
    text = re.sub(rf'({recovery})\s*(?:和|与|及)\s*({recovery})\s*(?:都可以|均可|任选其一|任意一种|有一个就行)', r'\1或者\2', text)
    text = _POST_REQUIREMENT.sub(r"\2需求\1", text)
    text = _POST_COST.sub(lambda m: m[2].casefold() + "消耗" + m[1], text)
    text = re.sub(rf'({_FIELDS})\s*({_NUMBER}){_UNIT}\s*(?:及|或)?(以下|以内|以上)',
                  lambda m: m[1] + ('不低于' if m[3]=='以上' else '不超过') + m[2], text)
    text = text.replace('不能大于', '不大于').replace('不能小于', '不小于')
    text = _repeat_bound_field(text)
    matches = sorted([*list(_COMPARISON.finditer(text)), *list(_EXCLUSION.finditer(text))], key=lambda m: m.start())
    # Expanded leaves must remain individually revocable via ignored_conditions.
    if len(matches) > 30 and status_text != route.text:
        return QueryConditions(description=query, issues=("展开的条件过多，请分开查询。",), has_condition_syntax=True)
    applied = [qualifier_chip(item, terms.selected) for terms in (route, equipment) for item in terms.applied]
    labels_en: dict[int, str] = {}
    issues, parsed, removed = [*route.issues, *equipment.issues], [], []
    if status_issue:
        issues.append(status_issue)
    masked = list(text)
    if any(left.end() > right.start() for left, right in zip(matches, matches[1:])):
        issues.append('排除要求与数值条件重叠，请分别写清条件。')
    for match in matches:
        key = f"condition:{match.start()}"
        predicate = None
        bound: Literal["ge", "le"] | None = None
        if match.re is _EXCLUSION:
            field = _FIELD_BY_ALIAS[match[1]]
            loose = bool(re.match(r'不要|排除', match[0]))
            predicate = NumericPredicate(field, "not_gt" if loose else "eq", 0)
            label = ("排除已知带有" if loose else "确认不带") + FIELD_LABELS[field]
        else:
            field = _FIELD_BY_ALIAS[match['field'].casefold()]
            if _UNSUPPORTED_UNIT.match(text, match.end()):
                issues.append("数值条件只能核对游戏内原值，请移除百分比或现实计量单位。")
            op = match['op']
            try:
                if op in {"至少", "最少", "不低于", "不小于", ">=", "≥"}:
                    predicate = NumericPredicate(field, 'between', float(match['value']), 1e308)
                    bound = "ge"
                elif op in {"别超过", "不要超过", "不能超过", "不超过", "最多", "不高于", "不大于", "至多", "<=", "≤"}:
                    predicate = NumericPredicate(field, 'between', -1e308, float(match['value']))
                    bound = "le"
                else:
                    predicate = (NumericPredicate(field, "between", float(match['low']), float(match['high']))
                                 if match['between'] else NumericPredicate(field, {"大于":"gt", "高于":"gt", ">":"gt", "小于":"lt", "低于":"lt", "<":"lt", "等于":"eq", "=":"eq"}[op], float(match['value'])))
            except ValueError:
                issues.append(f"“{match[0]}”的数值范围无效。")
            label = match[0]
        if key not in ignored and predicate is not None:
            parsed.append((match.start(), match.end(), predicate))
            english = numeric_label(predicate, bound=bound)
            if english:
                labels_en[match.start()] = english
            applied.append(chip(key, label, english))
        elif key in ignored:
            removed.append((match.start(), match.end(), {"kind": "ignored"}))
        masked[match.start():match.end()] = ' ' * (match.end()-match.start())
    spans = [(start, end, {'kind': 'numeric', 'predicate': p.as_dict(),
                         'label': text[start:end]}) for start, end, p in parsed]
    effect_matches = list(EFFECT_PATTERN.finditer(text))
    soft = re.search(r'(?:重量)?(?:别太重|不要太重|不太重|轻一点|轻一些|轻些|尽量轻|越轻越好)', text)
    combat = any(m.lastgroup in COMBAT_EFFECTS for m in effect_matches)
    use_effects = bool(combat or matches or soft or len(effect_matches)>1 or re.search(r'或者|或是|或|并且|同时|都要|都可以|均可|任意一种', text))
    if use_effects:
        for match in effect_matches:
            if negated_action(text, match.start()) or re.search(r'不带|不需要', text[max(0, match.start()-6):match.start()]):
                issues.append('无法仅凭缺少描述确认不具备该效果。')
                continue
            key = 'condition:' + str(match.start())
            if key not in ignored:
                spans.append((match.start(), match.end(), {'kind': 'effect', 'effect': match.lastgroup,
                              'label': EFFECTS[match.lastgroup][0]}))
                english = EFFECT_LABELS_EN.get(match.lastgroup)
                if english:
                    labels_en[match.start()] = english
                applied.append(chip(key, EFFECTS[match.lastgroup][0], english))
            else:
                removed.append((match.start(), match.end(), {"kind": "ignored"}))
                masked[match.start():match.end()] = ' ' * (match.end()-match.start())
    preferences = ()
    if soft and 'preference:weight' not in ignored:
        preferences = ('weight_asc',)
        applied.append(chip("preference:weight", "优先较轻（无重量门槛）", "Prefer lighter items (no weight limit)"))
    remainder = ''.join(masked)
    if soft:
        remainder = remainder[:soft.start()] + ' '*(soft.end()-soft.start()) + remainder[soft.end():]
    # Unsupported explicit requirements cannot be silently treated as prose.
    if re.search(r"攻击力\s*(?:小于|大于|等于|介于|[<>=]|至少|不超过)", remainder):
        issues.append("攻击力条件不在本轮支持范围内。")
    if re.search(r"(?:小于|大于|等于|介于|至少|不超过|[<>=≤≥])\s*-?\d", remainder):
        issues.append("有数值条件未能识别字段或比较方式，请明确字段和数值。")
    if (matches or route.selected or equipment.selected) and re.search(
        r"\b(?:not|never|without|except|exclude|excluding)\b", remainder, re.I,
    ):
        issues.append("无法核对否定或排除条件，请改用明确的数值范围。")
    if re.search(rf'(?:{_FIELDS})\s*{_NUMBER}|(?:小于|大于|等于|介于|至少|不超过)\s*[一二三四五六七八九十百]', remainder):
        issues.append('数值条件尚未识别，请使用明确字段、大于／小于／等于／介于及阿拉伯数字。')
    if re.search(r"不要|排除|不带|不含|不需要|无需|并非|不是|没有|必须|只能|仅限(?!\s*(?:本体|原版|黄金树幽影|dlc))"
                 r"|(?:^|(?<=[\s，,。；;]))别|别(?=带|用|要|选|加|放|出|给|推荐|显示|包含|出现|算|混)"
                 r"|避免|不会|不能|不消耗|不造成|不增加|不恢复|不具备|不附带|不属于", normalize_effect_text(remainder).strip()):
        issues.append("现有资料或规则无法可靠核对这部分要求，尚未执行；可撤销自动条件后按完整描述搜索。")
    spans.extend(removed)
    spans.sort(key=lambda value: value[0])
    group = ConditionGrouping()
    choices = ()
    notices = list(equipment.notices)
    notices_en = list(equipment.notices_en)
    if spans:
        try:
            text = ungroup_annotations(text)
            or_first = 'group:or_first' in ignored
            group = group_conditions(text, spans, labels_en=labels_en, or_first=or_first)
            if group.ambiguous:
                alternative = group_conditions(text, spans, labels_en=labels_en, or_first=not or_first)
                if alternative.interpretation != group.interpretation:
                    notices.append('这句话有两种分组方式，当前采用下方解释；可切换另一种理解。')
                    notices_en.append("These conditions can be grouped in two ways. Choose the reading you intended.")
                    and_group, or_group = (alternative, group) if or_first else (group, alternative)
                    choices = (
                        chip("group:and_first", and_group.interpretation, and_group.interpretation_en),
                        chip("group:or_first", or_group.interpretation, or_group.interpretation_en),
                    )
        except ValueError as exc:
            issues.append(str(exc))
    clauses = group.clauses
    has_or = len(clauses) > 1
    if any(p.operator == 'not_gt' for _, _, p in parsed):
        notices.append('包含数值未知的配置。')
        notices_en.append("Configurations with unknown values are included.")
    for left, right in zip(spans, spans[1:]):
        gap = text[left[1]:right[0]]
        if re.fullmatch(r"[\s)），,]*(?:但是?|也|但也|但又|而|而且|but)[\s(（]*", gap, re.I):
            masked[left[1]:right[0]] = " " * len(gap)
        for connector in re.finditer(r'并且|而且|同时|或者|或是|以及|并|且|或|和|与|及|[()（）]', gap):
            start, end = left[1]+connector.start(), left[1]+connector.end()
            masked[start:end] = ' ' * (end-start)
    branches = tuple(tuple(NumericPredicate(**atom['predicate']) for atom in branch if atom['kind']=='numeric') for branch in clauses)
    description = ''.join(masked)
    if soft:
        description = description[:soft.start()] + ' '*(soft.end()-soft.start()) + description[soft.end():]
    filtered = bool(matches or equipment.selected or route.selected or combat or manual_numeric)
    if filtered:
        description = condition_residue(description)
    if equipment.selected:
        if matches:
            description = re.sub(r"\s*(?:并且|同时|和|且)\s*$", "", description)
        description = re.sub(r"^请问\s*", "", description)
    description = re.sub(r"[()（）]", ' ', description)
    if status_text != route.text:
        description = re.sub(r"\s+(?:和|且|并且|but)\s*$", "", description, flags=re.I)
    description = re.sub(r"^\s*(?:并且|同时|并|且|或|和|与|及|的)\s*", "", description).strip(' ，,、。')
    if filtered:
        description = compact_target(description)
    gaps = ()
    if has_or:
        starts = (0, *(end for _, end, _ in spans))
        ends = (*(start for start, _, _ in spans), len(text))
        gaps = tuple(condition_residue(text[start:end]) for start, end in zip(starts, ends))
    target = condition_target(description, filtered=filtered, disjunction=has_or, predicate_gaps=gaps)
    if any(key.startswith("scaling.") for key in equipment.selected):
        alternatives = len(re.findall(r"或|\bor\b", description, re.I))
        if alternatives > target.alternatives or (has_or and scaling_alternatives(route.text) > target.alternatives):
            issues.append("补正等级必须适用于全部结果，请将其他可选条件单独括起，或分开查询。")
    # A consumed scaling bound ("A or higher") is not another acquisition route.
    if route.alternatives and len(re.findall(r"或|\bor\b", equipment.text, re.I)) > target.alternatives:
        issues.append("获取方式、价格或前置条件尚未明确，请分开查询或指定一条路线。")
    if spans and (text[:spans[0][0]] + text[spans[-1][1]:]).count('或') > target.alternatives:
        issues.append('“或者”的另一分支暂不能作为明确条件核对，尚未执行；可撤销自动条件后按完整描述搜索。')
    types = target.entity_types if 'type' not in ignored else ()
    if target.issue and 'type' not in ignored:
        issues.append(target.issue)
    if types:
        applied.append(target_chip(target))
    return QueryConditions(branches if parsed else (), types, description,
                           tuple(applied), tuple(dict.fromkeys(issues)), has_or,
                           bool(matches or equipment.selected or equipment.issues or route.selected or status_issue
                                or (use_effects and effect_matches) or preferences or (manual_numeric and target.label)),
                           target.weapon_types if types else (),
                           clauses if use_effects else (), group.interpretation, choices, tuple(notices), preferences,
                           equipment.selected or None, route.selected or None,
                           armor_slots=target.armor_slots if types else (), interpretation_en=group.interpretation_en,
                           notices_en=tuple(notices_en) if len(notices_en) == len(notices) else ())


def conditions_conflict(manual: tuple[NumericPredicate, ...], branches: tuple[tuple[NumericPredicate, ...], ...]) -> bool:
    """Distinguish impossible bounds from a possible query with no sourced matches."""
    def impossible(predicates: tuple[NumericPredicate, ...]) -> bool:
        bounds = {}
        for predicate in predicates:
            low, high = bounds.get(predicate.field, (-math.inf, math.inf))
            if predicate.operator == 'gt':
                low = max(low, math.nextafter(predicate.value, math.inf))
            elif predicate.operator == 'lt':
                high = min(high, math.nextafter(predicate.value, -math.inf))
            elif predicate.operator == 'eq':
                low, high = max(low, predicate.value), min(high, predicate.value)
            elif predicate.operator == 'not_gt':
                high = min(high, predicate.value)
            else:
                low, high = max(low, predicate.value), min(high, predicate.upper)
            if low > high:
                return True
            bounds[predicate.field] = (low, high)
        return False
    return all(impossible((*manual, *branch)) for branch in (branches or ((),)))
