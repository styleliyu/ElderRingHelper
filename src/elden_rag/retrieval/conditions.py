"""Explicit query conditions, kept separate from approximate description retrieval."""
from __future__ import annotations

from dataclasses import asdict, dataclass
import math
import re
from typing import Any, Mapping


FIELD_LABELS = {
    "weight": "重量", "fp_cost": "专注值消耗", "stamina_cost": "精力消耗",
    **{f"requirements.{key}": label + "需求" for key, label in (
        ("strength", "力量"), ("dexterity", "灵巧"), ("intelligence", "智力"),
        ("faith", "信仰"), ("arcane", "感应"))},
    **{f"status_buildup.{key}": label + "积累" for key, label in (
        ("bleed", "出血"), ("frost", "冻伤"), ("poison", "中毒"),
        ("scarlet_rot", "猩红腐败"), ("sleep", "催眠"),
        ("madness", "发狂"), ("death_blight", "死诞"))},
}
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
_NUMBER = r"-?\d+(?:\.\d+)?"
_COMPARISON = re.compile(
    rf"(?:自带)?(?P<field>{_FIELDS})\s*(?:为|是)?\s*(?:"
    rf"(?P<between>介于|在)\s*(?P<low>{_NUMBER})\s*(?:到|至|和|与|~|～|-)\s*(?P<high>{_NUMBER})(?:之间)?|"
    rf"(?P<op>不超过|不低于|不小于|不高于|不大于|至少|至多|<=|>=|≤|≥|小于|低于|大于|高于|等于|<|>|=)\s*(?P<value>{_NUMBER}))"
)
_EXCLUSION = re.compile(r"(?:不要|排除|不带|不含|没有|无)(?:带|含|自带|附带)?(?:有)?(?:的)?(出血|冻伤|中毒|猩红腐败|催眠|睡眠|发狂|癫狂|死诞)(?:积累)?")
_TARGETS = {
    "武器": ("weapon",), "盾牌": ("shield",), "大盾": ("shield",), "护符": ("talisman",),
    "祷告": ("incantation",), "魔法": ("sorcery",), "骨灰": ("spirit_ash",),
    "战灰": ("ash_of_war",), "战技": ("skill",), "防具": ("armor",),
    "道具": ("item", "consumable", "material"), "物品": ("item", "consumable", "material"),
    "火把": ("weapon",), "弓": ("weapon",), "盾": ("shield",),
}
# The existing catalogue's weapon_type values, used only for explicit result
# nouns. This does not infer a type from a word inside a protected name.
_WEAPON_TARGETS = {
    '短剑': (1,), '直剑': (3,), '大剑': (5,), '特大剑': (7,), '曲剑': (9,), '大曲剑': (11,),
    '刀': (13,), '双头剑': (14,), '刺剑': (15,), '重刺剑': (16,), '斧': (17,), '大斧': (19,),
    '锤': (21,), '大锤': (23,), '连枷': (24,), '矛': (25,), '大矛': (28,), '戟': (29,),
    '镰刀': (31,), '拳头': (35,), '钩爪': (37,), '软鞭': (39,), '特大武器': (41,),
    '小弓': (50,), '长弓': (51,), '大弓': (53,), '弓': (50,51,53), '弩': (55,), '弩炮': (56,),
    '法杖': (57,), '圣印记': (61,), '小盾': (65,), '中盾': (67,), '大盾': (69,),
    '火把': (87,), '格斗术': (88,), '调香瓶': (89,), '突刺盾': (90,),
    '投掷剑': (91,), '反手剑': (92,), '轻大剑': (93,), '大刀': (94,), '兽爪': (95,),
}
_TARGETS.update({label: ('shield',) if values[0] in (65,67,69,90) else ('weapon',)
                 for label, values in _WEAPON_TARGETS.items()})
_TARGET_NAMES = '|'.join(map(re.escape, sorted(_TARGETS, key=len, reverse=True)))


@dataclass(frozen=True, slots=True)
class NumericPredicate:
    field: str
    operator: str
    value: float
    upper: float | None = None

    def __post_init__(self) -> None:
        if self.field not in FIELD_LABELS or self.operator not in {"gt", "lt", "eq", "between"}:
            raise ValueError("unsupported numeric condition")
        if not math.isfinite(self.value) or (self.upper is not None and not math.isfinite(self.upper)):
            raise ValueError("numeric condition must be finite")
        if self.operator == "between" and (self.upper is None or self.value > self.upper):
            raise ValueError("between requires ordered endpoints")

    def matches(self, row: Mapping[str, Any]) -> bool:
        value: Any = row
        for key in self.field.split("."):
            value = value.get(key) if isinstance(value, Mapping) else None
        if type(value) not in (int, float) or not math.isfinite(value):
            return False
        if self.operator == "between":
            return self.value <= value <= self.upper
        return {"gt": value > self.value, "lt": value < self.value, "eq": value == self.value}[self.operator]

    def as_dict(self) -> dict[str, Any]:
        return asdict(self)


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

    def as_dict(self) -> dict[str, Any]:
        return {"branches": [[p.as_dict() for p in branch] for branch in self.branches],
                "entity_types": list(self.entity_types), "description": self.description,
                "applied": list(self.applied), "issues": list(self.issues), "disjunction": self.disjunction,
                "weapon_types": list(self.weapon_types)}


def only_condition_target(description: str) -> bool:
    return not re.sub(_TARGET_NAMES
                      + r'|哪些|什么|有哪些|的|并|且|或|和|与|及|[\s?？，,、。]', '', description)


def parse_conditions(query: str, *, ignored: tuple[str, ...] = (), enabled: bool = True) -> QueryConditions:
    """Parse a flat AND/OR expression; ambiguous/unsupported requirements stay visible."""
    # A correction retracts a proposed interpretation, not an absolute effect.
    text = re.sub(r"(?:不是|并非).*?而是", "", query)
    matches = sorted([*list(_COMPARISON.finditer(text)), *list(_EXCLUSION.finditer(text))], key=lambda m: m.start())
    applied, issues, parsed = [], [], []
    masked = list(text)
    if any(left.end() > right.start() for left, right in zip(matches, matches[1:])):
        issues.append('排除要求与数值条件重叠，请分别写清条件。')
    for match in matches:
        key = f"condition:{match.start()}"
        predicate = None
        if match.re is _EXCLUSION:
            field = _FIELD_BY_ALIAS[match[1]]
            predicate = NumericPredicate(field, "eq", 0)
            label = "不带" + FIELD_LABELS[field]
        else:
            field = _FIELD_BY_ALIAS[match['field']]
            op = match['op']
            if op in {"至少", "不超过", "不低于", "不小于", "不高于", "不大于", "至多", "<=", ">=", "≤", "≥"}:
                issues.append(f"暂不支持“{match[0]}”，请使用大于、小于、等于或介于。")
            else:
                try:
                    predicate = (NumericPredicate(field, "between", float(match['low']), float(match['high']))
                                 if match['between'] else NumericPredicate(field, {"大于":"gt", "高于":"gt", ">":"gt", "小于":"lt", "低于":"lt", "<":"lt", "等于":"eq", "=":"eq"}[op], float(match['value'])))
                except ValueError:
                    issues.append(f"“{match[0]}”的数值范围无效。")
            label = match[0]
        if key not in ignored and predicate is not None:
            parsed.append((match.start(), match.end(), predicate))
            applied.append({"id": key, "label": label})
        masked[match.start():match.end()] = ' ' * (match.end()-match.start())
    remainder = ''.join(masked)
    # Unsupported explicit requirements cannot be silently treated as prose.
    if re.search(r"攻击力\s*(?:小于|大于|等于|介于|[<>=]|至少|不超过)", remainder):
        issues.append("攻击力条件不在本轮支持范围内。")
    if re.search(r"(?:小于|大于|等于|介于|至少|不超过|[<>≤≥])\s*-?\d", remainder):
        issues.append("有数值条件未能识别字段或比较方式，请明确字段和数值。")
    if re.search(rf'(?:{_FIELDS})\s*{_NUMBER}|(?:小于|大于|等于|介于|至少|不超过)\s*[一二三四五六七八九十百]', remainder):
        issues.append('数值条件尚未识别，请使用明确字段、大于／小于／等于／介于及阿拉伯数字。')
    if re.search(r"不要|排除|不带|不含|不需要|无需|并非|不是|没有|必须|只能|仅限", remainder):
        issues.append("现有资料或规则无法可靠执行这部分要求，请改写或撤销自动条件后仅按描述搜索。")
    target = re.search(r"(" + _TARGET_NAMES + r")(?:是什么|叫什么|有哪些|是哪(?:一)?(?:个|种))?[?？。 ]*$", remainder)
    if not target:
        target = re.search(r"的(" + _TARGET_NAMES + r")(?=\s|[?？。]|$)", remainder)
    if not target:
        target = re.match(r"^(?:查找|寻找|找|搜索)?\s*(" + _TARGET_NAMES + r")(?=[ ：:]|给|能|会|用来|用于|可以|让)", remainder)
    if target and target[1] in _WEAPON_TARGETS and target.start() > 0:
        prefix = remainder[:target.start()]
        if prefix[-1].isalnum() and prefix[-1] not in '的类' and not re.search(r'一[把面柄张]$', prefix):
            target = None
    types = _TARGETS[target[1]] if target and 'type' not in ignored else ()
    if types:
        applied.append({"id": "type", "label": target[1]})
    # Only connectors between numeric spans join numeric branches. The
    # relation-bearing description after them remains a single query.
    links = [text[left.end():right.start()] for left, right in zip(matches, matches[1:])]
    has_or = any(re.search(r'或者|或', link) for link in links)
    has_and = any(not re.search(r'或者|或', link) for link in links)
    if has_or and has_and and len(matches) > 1:
        issues.append("混合“并且／或者”的分组不明确，请拆成一次只含一种连接关系的条件。")
    if matches and re.search(r"[()（）]", text):
        issues.append("暂不支持带括号的条件分组。")
    if matches:
        outside = text[:matches[0].start()] + text[matches[-1].end():]
        if re.search(r'或者|或', outside):
            issues.append("“或者”包含尚不能执行的条件分支，请明确每个分支的数值条件。")
    for left, right in zip(matches, matches[1:]):
        for connector in re.finditer(r'并且|而且|或者|并|且|或|和|与|及', text[left.end():right.start()]):
            start, end = left.end()+connector.start(), left.end()+connector.end()
            masked[start:end] = ' ' * (end-start)
    branches: list[list[NumericPredicate]] = [[]]
    for index, (start, end, predicate) in enumerate(parsed):
        if index and re.search(r"或者|或", text[parsed[index-1][1]:start]):
            branches.append([])
        branches[-1].append(predicate)
    description = ''.join(masked)
    description = re.sub(r"^\s*(?:并|且|或|和|与|及|的)\s*", "", description).strip(' ，,、。')
    if not enabled:
        return QueryConditions(description=description, has_condition_syntax=bool(matches))
    return QueryConditions(tuple(tuple(b) for b in branches) if parsed else (), types, description,
                           tuple(applied), tuple(dict.fromkeys(issues)), has_or, bool(matches),
                           _WEAPON_TARGETS.get(target[1], ()) if target and 'type' not in ignored else ())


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
            else:
                low, high = max(low, predicate.value), min(high, predicate.upper)
            if low > high:
                return True
            bounds[predicate.field] = (low, high)
        return False
    return all(impossible((*manual, *branch)) for branch in (branches or ((),)))
