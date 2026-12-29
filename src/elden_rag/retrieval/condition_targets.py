"""Resolve explicit result nouns without inferring a class inside a proper name."""
from __future__ import annotations

from dataclasses import dataclass
import re


_TARGETS = {
    "武器": ("weapon",), "盾牌": ("shield",), "大盾": ("shield",), "护符": ("talisman",),
    "祷告": ("incantation",), "魔法": ("sorcery",), "骨灰": ("spirit_ash",),
    "战灰": ("ash_of_war",), "战技": ("skill",), "防具": ("armor",), "护甲": ("armor",),
    "道具": ("item", "consumable", "material"), "物品": ("item", "consumable", "material"),
    "火把": ("weapon",), "弓": ("weapon",), "盾": ("shield",), "职业": ("class",),
}
_GOODS = {
    "消耗品": ("consumable",), "消耗道具": ("consumable",),
    "材料": ("material",), "制作材料": ("material",),
}
_TARGETS.update(_GOODS)
ARMOR_TARGETS = {
    "头部": "head", "头盔": "head", "头甲": "head", "头饰": "head",
    "身体": "body", "胸部": "body", "上身": "body", "躯干": "body", "胸甲": "body", "身甲": "body",
    "手部": "arms", "臂部": "arms", "手臂": "arms", "臂甲": "arms", "手甲": "arms",
    "手套": "arms", "护手": "arms", "护臂": "arms", "护腕": "arms",
    "腿部": "legs", "足部": "legs", "脚部": "legs", "腿甲": "legs", "护腿": "legs", "护胫": "legs",
    "靴子": "legs", "战靴": "legs", "长靴": "legs", "短靴": "legs", "胫甲": "legs",
}
_TARGETS.update({label: ("armor",) for label in ARMOR_TARGETS})
_FILTERED_NOUNS = frozenset((*ARMOR_TARGETS, *_GOODS, "护甲"))
# The existing catalogue's weapon_type values, used only for explicit result
# nouns. This does not infer a type from a word inside a protected name.
WEAPON_TARGETS = {
    '短剑': (1,), '直剑': (3,), '大剑': (5,), '特大剑': (7,), '曲剑': (9,), '大曲剑': (11,),
    '刀': (13,), '太刀': (13,), '双头剑': (14,), '刺剑': (15,), '重刺剑': (16,), '斧': (17,), '大斧': (19,),
    '锤': (21,), '大锤': (23,), '连枷': (24,), '矛': (25,), '大矛': (28,), '戟': (29,),
    '镰刀': (31,), '徒手': (33,), '拳头': (35,), '钩爪': (37,), '软鞭': (39,), '特大武器': (41,),
    '小弓': (50,), '长弓': (51,), '大弓': (53,), '弓': (50,51,53), '弩': (55,), '弩炮': (56,),
    '法杖': (57,), '圣印记': (61,), '小盾': (65,), '中盾': (67,), '大盾': (69,),
    '火把': (87,), '格斗术': (88,), '调香瓶': (89,), '突刺盾': (90,),
    '投掷剑': (91,), '反手剑': (92,), '轻大剑': (93,), '大刀': (94,), '兽爪': (95,),
}
_TARGETS.update({label: ('shield',) if values[0] in (65,67,69,90) else ('weapon',)
                 for label, values in WEAPON_TARGETS.items()})
_TARGET_NAMES = '|'.join(map(re.escape, sorted(_TARGETS, key=len, reverse=True)))

_TARGET_TOKEN = re.compile(_TARGET_NAMES)
_JOIN_WORD = r"(?:或(?:者|是)?|和|与|及|以及)"
_CLASS_JOIN = rf"(?:[、,，]\s*{_JOIN_WORD}?|{_JOIN_WORD}|[&/])"
_CLASS_TAIL = rf"(?:\s*{_CLASS_JOIN}\s*(?:{_TARGET_NAMES}))"
_CLASS_LIST = re.compile(rf"(?:{_TARGET_NAMES}){_CLASS_TAIL}+")
_WEAPON_NAME = "|".join(map(re.escape, sorted(WEAPON_TARGETS, key=len, reverse=True)))
_WEAPON_LIST = rf"(?:{_WEAPON_NAME})(?:类)?(?:\s*{_CLASS_JOIN}\s*(?:{_WEAPON_NAME})(?:类)?)*"
_EXCLUDED_CLASSES = re.compile(
    rf"(?:(?:不要选|不要|不想要|排除|不包括|不含|去掉|别选|除去|除了)\s*(?P<before>{_WEAPON_LIST})"
    rf"(?:以外|之外|外)?|(?:^|(?<=[\s，,；;]))(?P<after>{_WEAPON_LIST})\s*除外)"
    r"(?=$|[\s，,；;。？！!?]|的|且|并|但|也)"
)
_CLASS_PREFIX = re.compile(rf"^({_TARGET_NAMES})\s*(?=[,，;；]|$)")
_FINAL = re.compile(rf"({_TARGET_NAMES})(?:是什么|叫什么|有哪些|是哪(?:一)?(?:个|种))?[?？。 ]*$")
_POSSESSIVE = re.compile(rf"的({_TARGET_NAMES})(?=\s|[?？。]|$)")
_INITIAL = re.compile(rf"^(?:查找|寻找|找|搜索)?\s*({_TARGET_NAMES})(?=[ ：:]|给|能|会|用来|用于|可以|让)")
_FILLER = re.compile(_TARGET_NAMES + r"|哪些|什么|有哪些|的|并且|并|且|或是|或者|或|和|与|以及|及|[\s?？，,、。&/]")
_CLASS_MARKER = re.compile(rf"({_TARGET_NAMES})(?=\s*(?:类|都?有哪些|有哪几))")
_ANNOTATION = re.compile(
    rf"[(（]\s*(?:(?:{_TARGET_NAMES})类?|pvp|pve|dlc|本体|原版|共享数值)\s*[)）]", re.I,
)
_LEADING_COUNT = re.compile(
    r"^(?:[零〇一二两三四五六七八九十几\d]{1,3}\s*[把柄面件套个根张支款种顶双副]|"
    r"(?:few|some|several|one|two|three|four|five|six|seven|eight|nine|ten|\d{1,2})\s+)"
    r"[\s，,、的]*", re.I,
)
_SPECIFIC = re.compile(
    rf"(?:(武器|盾牌|防具)(?:里|中)?(?:的)?)?({_TARGET_NAMES})(?:类)?(武器|盾牌|防具|牌)?"
)
_SLOT_NOUN = re.compile(
    rf"({'|'.join(ARMOR_TARGETS)})\s*的?\s*(?:防具|护甲|装备)"
)
_NOUN_SUFFIX = re.compile(rf"((?:突刺|小|中|大)盾)牌|({_TARGET_NAMES})类(?=$|\s*{_CLASS_JOIN})")
_COLOR = re.compile(r"(?:^|[的，,\s])(?:亮|暗|深|浅)?[黑白灰红黄蓝绿紫金银铜青棕褐橙粉]{1,2}色$")
_GROUPS = {"shield": "盾牌", "weapon": "武器", "armor": "防具"}


def explicit_class_spans(text: str) -> tuple[tuple[int, int], ...]:
    """Only an explicit class or plural marker can override a same-named item."""
    return tuple(match.span() for pattern in (_CLASS_MARKER, _EXCLUDED_CLASSES) for match in pattern.finditer(text))


def weapon_exclusions(text: str) -> tuple[str, tuple[str, ...]]:
    """Remove only complete class lists. Named items stay with the subject parser."""
    excluded = []

    def collect(match: re.Match[str]) -> str:
        if re.search(r"(?:不|非|不是|没有|或|或者|要么)\s*$", text[:match.start()]):
            return match[0]
        excluded.extend(_TARGET_TOKEN.findall(match["before"] or match["after"]))
        return " "

    remaining = _EXCLUDED_CLASSES.sub(collect, text)
    return remaining, tuple(dict.fromkeys(excluded))


def ungroup_annotations(text: str) -> str:
    """Only parentheses around actual predicates take part in boolean grouping."""
    text = _ANNOTATION.sub(lambda match: " " + match[0][1:-1] + " ", text)
    # Keep the original nouns and joins in the display residue. A class union
    # between two numeric predicates cannot make those predicates alternatives.
    return _CLASS_LIST.sub(lambda match: " " * len(match[0]), text)


def _noun_forms(text: str) -> str:
    return _NOUN_SUFFIX.sub(lambda m: m[1] or m[2], _SLOT_NOUN.sub(r"\1", text))


def compact_target(description: str) -> str:
    """Discard counters and duplicate type words only in a complete class phrase."""
    value = _LEADING_COUNT.sub("", description).strip(" ,，、的")
    value = re.sub(r"(?:(?:中|里)哪些)?是$", "", value)
    value = _noun_forms(value.removesuffix("都要").rstrip())
    value = re.sub(r"\b(and|or)\b", lambda m: "和" if m[1].casefold() == "and" else "或", value, flags=re.I)
    if _CLASS_LIST.fullmatch(value):
        return value
    value = re.sub(r"^pairs?\s+of\s+(?=手套|臂甲|护手|护腿|腿甲|足部)", "", value, flags=re.I)
    match = _SPECIFIC.fullmatch(re.sub(r"\s+", "", value))
    if match:
        prefix, noun, suffix = match.groups()
        group = _GROUPS.get(_TARGETS[noun][0])
        if (not prefix or prefix == group) and (not suffix or suffix == group or suffix == "牌" and noun.endswith("盾")):
            return noun
    return description


def only_condition_target(description: str) -> bool:
    return not _FILLER.sub("", description)


def _noun_boundary(prefix: str, *, filtered: bool = True) -> bool:
    return (not prefix or not prefix[-1].isalnum() or prefix[-1] in "的类"
            or bool(re.search(r"一[把面柄张件双]$", prefix) or filtered and _COLOR.search(prefix)))


def _branch_specific_classes(gaps: tuple[str, ...]) -> bool:
    groups = []
    for gap in gaps:
        names: set[str] = set()
        for part in re.split(r"[,，;；]", gap):
            part = re.sub(r"^或(?:者|是)?\s*", "", part.strip())
            if only_condition_target(part):
                names.update(_TARGET_TOKEN.findall(part))
            elif (m := _FINAL.search(part)) and _noun_boundary(part[:m.start()]):
                names.add(m[1])
        groups.append(names)
    return sum(map(bool, groups)) > 1 and len(set().union(*groups)) > 1


@dataclass(frozen=True, slots=True)
class ConditionTarget:
    label: str = ""
    entity_types: tuple[str, ...] = ()
    weapon_types: tuple[int, ...] = ()
    alternatives: int = 0
    issue: str = ""
    armor_slots: tuple[str, ...] = ()


def exclude_weapon_classes(
    target: ConditionTarget, excluded: tuple[str, ...], *, executable: bool,
) -> ConditionTarget:
    """Use the existing positive subtype index so an unrecorded class never passes."""
    if target.issue:
        return target
    if not executable or target.entity_types not in (("weapon",), ("shield",)):
        return ConditionTarget(issue="排除类型时，请写明武器或盾牌，并加上数值、配置或获取条件。")
    known = {code for name, codes in WEAPON_TARGETS.items() if _TARGETS[name] == target.entity_types for code in codes}
    removed = {code for name in excluded for code in WEAPON_TARGETS[name]}
    if not removed <= known:
        return ConditionTarget(issue="请分别指定武器或盾牌要排除的类型。")
    remaining = (set(target.weapon_types) or known) - removed
    if not remaining:
        return ConditionTarget(issue="所选类型已全部排除，请调整类别。")
    label = f"{target.label}（排除{'、'.join(excluded)}）"
    return ConditionTarget(label, target.entity_types, tuple(sorted(remaining)), target.alternatives)


def condition_target(
    description: str, *, filtered: bool, disjunction: bool, predicate_gaps: tuple[str, ...] = (),
) -> ConditionTarget:
    """A list of result nouns is a union independent of numeric alternatives."""
    if disjunction and _branch_specific_classes(predicate_gaps):
        return ConditionTarget(issue="不同分支中的类别不能共用，请按类别分别查询。")
    phrase = _noun_forms(description) if filtered else description
    classes = _CLASS_LIST.search(phrase) if filtered else None
    if ((filtered or disjunction) and only_condition_target(phrase)
            and (not classes or classes.span() != (0, len(phrase)))
            and len(set(_TARGET_TOKEN.findall(phrase))) > 1):
        return ConditionTarget(issue="不同分支中的类别不能共用，请按类别分别查询。")
    if (classes and _noun_boundary(phrase[:classes.start()])
            and (classes.end() == len(phrase) or phrase[classes.end()] in " ，,;；:：")):
        subject = classes[0]
        nouns = tuple(dict.fromkeys(_TARGET_TOKEN.findall(subject)))
        types = tuple(dict.fromkeys(kind for name in nouns for kind in _TARGETS[name]))
        codes = tuple(dict.fromkeys(code for name in nouns for code in WEAPON_TARGETS.get(name, ())))
        slots = tuple(dict.fromkeys(ARMOR_TARGETS[name] for name in nouns if name in ARMOR_TARGETS))
        if slots and any(name not in ARMOR_TARGETS for name in nouns):
            return ConditionTarget(issue="请将具体防具部位和其他大类分开查询。")
        if codes and any(name not in WEAPON_TARGETS for name in nouns):
            return ConditionTarget(issue="请将具体武器类型和其他大类分开查询。")
        return ConditionTarget("、".join(nouns), types, codes, subject.count("或"), armor_slots=slots)

    prefix = _CLASS_PREFIX.match(phrase) if filtered else None
    target = _FINAL.search(phrase) or _POSSESSIVE.search(phrase) or prefix or _INITIAL.match(phrase)
    if not target:
        return ConditionTarget()
    name = target[1]
    if not filtered and name in _FILTERED_NOUNS:
        return ConditionTarget()
    if name in WEAPON_TARGETS or name in _FILTERED_NOUNS:
        if not _noun_boundary(phrase[:target.start()], filtered=filtered):
            return ConditionTarget()
    slots = (ARMOR_TARGETS[name],) if name in ARMOR_TARGETS else ()
    return ConditionTarget(name, _TARGETS[name], WEAPON_TARGETS.get(name, ()), armor_slots=slots)
