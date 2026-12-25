"""Resolve explicit result nouns without inferring a class inside a proper name."""
from __future__ import annotations

from dataclasses import dataclass
import re


_TARGETS = {
    "武器": ("weapon",), "盾牌": ("shield",), "大盾": ("shield",), "护符": ("talisman",),
    "祷告": ("incantation",), "魔法": ("sorcery",), "骨灰": ("spirit_ash",),
    "战灰": ("ash_of_war",), "战技": ("skill",), "防具": ("armor",),
    "道具": ("item", "consumable", "material"), "物品": ("item", "consumable", "material"),
    "火把": ("weapon",), "弓": ("weapon",), "盾": ("shield",), "职业": ("class",),
}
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
_CLASS_JOIN = r"(?:、|[,，]|或(?:者|是)?|和|与|及|以及)"
_CLASS_LIST = re.compile(rf"(?:{_TARGET_NAMES})(?:\s*{_CLASS_JOIN}\s*(?:{_TARGET_NAMES}))+")
_FINAL = re.compile(rf"({_TARGET_NAMES})(?:是什么|叫什么|有哪些|是哪(?:一)?(?:个|种))?[?？。 ]*$")
_POSSESSIVE = re.compile(rf"的({_TARGET_NAMES})(?=\s|[?？。]|$)")
_INITIAL = re.compile(rf"^(?:查找|寻找|找|搜索)?\s*({_TARGET_NAMES})(?=[ ：:]|给|能|会|用来|用于|可以|让)")
_FILLER = re.compile(_TARGET_NAMES + r"|哪些|什么|有哪些|的|并且|并|且|或是|或者|或|和|与|以及|及|[\s?？，,、。]")
_CLASS_MARKER = re.compile(rf"({_TARGET_NAMES})(?=\s*(?:类|都?有哪些|有哪几))")
_ANNOTATION = re.compile(
    rf"[(（]\s*(?:(?:{_TARGET_NAMES})类?|pvp|pve|dlc|本体|原版|共享数值)\s*[)）]", re.I,
)
_LEADING_COUNT = re.compile(
    r"^(?:[零〇一二两三四五六七八九十几\d]{1,3}\s*[把柄面件套个根张支款种]|"
    r"(?:few|some|several|one|two|three|four|five|six|seven|eight|nine|ten|\d{1,2})\s+)"
    r"[\s，,、的]*", re.I,
)
_SPECIFIC = re.compile(
    rf"(?:(武器|盾牌)(?:里|中)?(?:的)?)?({_TARGET_NAMES})(?:类)?(武器|盾牌|牌)?"
)


def explicit_class_spans(text: str) -> tuple[tuple[int, int], ...]:
    """Only an explicit class or plural marker can override a same-named item."""
    return tuple(match.span() for match in _CLASS_MARKER.finditer(text))


def ungroup_annotations(text: str) -> str:
    """Only parentheses around actual predicates take part in boolean grouping."""
    return _ANNOTATION.sub(lambda match: " " + match[0][1:-1] + " ", text)


def compact_target(description: str) -> str:
    """Discard counters and duplicate type words only in a complete class phrase."""
    value = _LEADING_COUNT.sub("", description).strip(" ,，、的")
    if _CLASS_LIST.fullmatch(value):
        return value
    match = _SPECIFIC.fullmatch(re.sub(r"\s+", "", value))
    if match:
        prefix, noun, suffix = match.groups()
        group = "盾牌" if _TARGETS[noun] == ("shield",) else "武器" if _TARGETS[noun] == ("weapon",) else None
        if (not prefix or prefix == group) and (not suffix or suffix == group or suffix == "牌" and noun.endswith("盾")):
            return noun
    return description


def only_condition_target(description: str) -> bool:
    return not _FILLER.sub("", description)


@dataclass(frozen=True, slots=True)
class ConditionTarget:
    label: str = ""
    entity_types: tuple[str, ...] = ()
    weapon_types: tuple[int, ...] = ()
    alternatives: int = 0
    issue: str = ""


def condition_target(description: str, *, filtered: bool, disjunction: bool) -> ConditionTarget:
    """A list of result nouns is a union independent of numeric alternatives."""
    if filtered and _CLASS_LIST.fullmatch(description):
        nouns = tuple(dict.fromkeys(_TARGET_TOKEN.findall(description)))
        types = tuple(dict.fromkeys(kind for name in nouns for kind in _TARGETS[name]))
        codes = tuple(dict.fromkeys(code for name in nouns for code in WEAPON_TARGETS.get(name, ())))
        if codes and any(name not in WEAPON_TARGETS for name in nouns):
            return ConditionTarget(issue="请将具体武器类型和其他大类分开查询。")
        return ConditionTarget("、".join(nouns), types, codes, description.count("或"))
    if disjunction and only_condition_target(description) and len(set(_TARGET_TOKEN.findall(description))) > 1:
        return ConditionTarget(issue="不同分支中的类别不能共用，请按类别分别查询。")

    target = _FINAL.search(description) or _POSSESSIVE.search(description) or _INITIAL.match(description)
    if not target:
        return ConditionTarget()
    name = target[1]
    if name in WEAPON_TARGETS and target.start() > 0:
        prefix = description[:target.start()]
        if prefix[-1].isalnum() and prefix[-1] not in "的类" and not re.search(r"一[把面柄张]$", prefix):
            return ConditionTarget()
    return ConditionTarget(name, _TARGETS[name], WEAPON_TARGETS.get(name, ()))
