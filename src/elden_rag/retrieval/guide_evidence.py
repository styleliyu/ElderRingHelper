"""Check explicit guide qualifiers in one source passage, before ranking by similarity."""
from __future__ import annotations

from functools import lru_cache
import re
from typing import NamedTuple


_DIGITS = {"零": 0, "〇": 0, "一": 1, "二": 2, "两": 2, "三": 3, "四": 4, "五": 5,
           "六": 6, "七": 7, "八": 8, "九": 9}
_UNITS = {"千": 1000, "百": 100, "十": 10}
_CN = r"[〇零一二两三四五六七八九十百千]{1,8}"
_EN = {word: n for n, word in enumerate(
    "zero one two three four five six seven eight nine ten eleven twelve thirteen fourteen "
    "fifteen sixteen seventeen eighteen nineteen".split())}
_EN.update({word: 10 * n for n, word in enumerate(
    "twenty thirty forty fifty sixty seventy eighty ninety".split(), 2)})
ENGLISH_NUMBERS = frozenset(_EN)


def _integer(value: str) -> int:
    if value.isdecimal():
        return int(value)
    total = current = 0
    for ch in value:
        if ch in _UNITS:
            total += (current or 1) * _UNITS[ch]
            current = 0
        else:
            current = current * 10 + _DIGITS[ch]
    return total + current


_CN_NUMBER = re.compile(_CN + r"(?=\s*(?:点(?:专注|蓝|生命|伤害)|帧|秒|伤害|伤|级|fp\b|hp\b|%))")
_CN_PERCENT = re.compile(r"百分之(" + _CN + r"|\d{1,5})|([一二三四五六七八九十])成(半|[一二三四五六七八九])?")
_EN_NUMBER = re.compile(r"\b(" + "|".join(_EN) + r")(?:(?:[- ])(" + "|".join(_EN)
                        + r"))?(?=\s+(?:percent|fp|hp|(?:(?:safe|invulnerable) )?frames?|seconds?)\b)")
_TIME = re.compile(r"(?<!\d)(\d{1,4}):(\d{2})(?!\d)|(" + _CN + r"|\d{1,4})分(" + _CN + r"|\d{1,2})秒")
_NUMBER = re.compile(r"(?<![\da-z.])(?:[av](?=\d))?([+-]?\d+(?:\.\d+)*)"
                     r"(?P<unit>\s*(?:%|percent\b|fps?\b|hp\b|(?:(?:safe|invulnerable) )?frames?\b|seconds?\b|"
                     r"帧|秒|点?(?:蓝|专注值|生命值|伤害)))?(?![\da-z])")
_UNIT_NAMES = {
    "percent": "%", "帧": "frames", "frame": "frames", "秒": "seconds", "second": "seconds",
    "蓝": "fp", "专注值": "fp", "生命值": "hp", "伤害": "damage",
}
_ATTRIBUTE = r"(?:range|distance|射程|距离|attack|damage|攻击力?|伤害)"
_AFTER = re.compile(rf"[\s的]*(?:(?:more|extra|additional|bonus|to)\s+)*({_ATTRIBUTE})")
_BEFORE = re.compile(rf"({_ATTRIBUTE})(?:\s*(?:increases?|by|of|up|加|增幅为|增加|提升|提高|扩大|变为)){{0,3}}\s*$")
_DISTANT = re.compile(r"\b(range|distance|damage|attack) of [a-z ,'-]{1,80} by\s*$")


def _percent(match: re.Match[str]) -> str:
    if match[1]:
        return f"{_integer(match[1])}%"
    fraction = 5 if match[3] == "半" else _DIGITS.get(match[3], 0)
    return f"{_integer(match[2]) * 10 + fraction}%"


class Quantity(NamedTuple):
    value: str
    unit: str
    attribute: str = ""


def _quantities(text: str) -> tuple[Quantity, ...]:
    found = []
    for m in _TIME.finditer(text):
        minutes, seconds = (_integer(m[1] or m[3]), _integer(m[2] or m[4]))
        found.append(Quantity(f"{minutes}:{seconds:02d}", "time"))
    text = _TIME.sub(" ", text)
    text = _CN_PERCENT.sub(_percent, text)
    text = _CN_NUMBER.sub(lambda m: str(_integer(m[0])), text)
    text = _EN_NUMBER.sub(lambda m: str(_EN[m[1]] + _EN.get(m[2], 0)), text)
    for m in _NUMBER.finditer(text):
        unit = (m["unit"] or "").strip().removeprefix("点").removeprefix("invulnerable ").removeprefix("safe ")
        unit = _UNIT_NAMES.get(unit, unit)
        attribute = ""
        if unit == "%":
            before = text[max(0, m.start() - 100):m.start()]
            field = _AFTER.match(text, m.end()) or _BEFORE.search(before) or _DISTANT.search(before)
            if field:
                attribute = "range" if field[1] in ("range", "distance", "射程", "距离") else "damage"
        value = m[1].removeprefix("+") if unit else m[1]
        found.append(Quantity(value, unit, attribute))
    return tuple(found)


_NEGATIVE = r"(?:\b(?:no|not|never|without)\b|n't\b|不|没|无|免|排除|不能|无需)"
_EXPENSE = r"(?:\b(?:(?:spend|cost|consum|drain)[a-z]*|us(?:e|es|ing))\b|扣|消耗|耗费?|花费|支付)"
_NEAR = r"[^。！？?,;，；.\n]{0,12}"
_RESOURCES = {
    "hp": r"(?:\bhealth\b|\bhp\b|血量|生命值?|血)",
    "fp": r"(?:\bfp\b|专注值?|蓝量?|法力)",
    "stamina": r"(?:\bstamina\b|精力|耐力)",
}
_COSTS = tuple(
    (name, re.compile(resource),
     re.compile(rf"{_NEGATIVE}{_NEAR}{_EXPENSE}{_NEAR}{resource}|{_EXPENSE}{_NEAR}{_NEGATIVE}{_NEAR}{resource}"
                rf"|(?:no|zero)\s+{resource}\s+cost"),
     re.compile(rf"{_EXPENSE}\s*(?:(?:your|own|some|its|自身|自己|的|少量)\s*){{0,3}}{resource}"))
    for name, resource in _RESOURCES.items()
)
_NO_SOMBER = re.compile(rf"{_NEGATIVE}.{{0,8}}(?:somber|失色)")
_ORDINARY = re.compile(r"普通锻造石|(?:ordinary|regular) (?:smithing )?stones?")
_NO_ORDINARY = re.compile(rf"{_NEGATIVE}.{{0,8}}(?:普通锻造石|ordinary|regular)")
_NO_SHIELD = re.compile(r"(?:\bno|\bwithout|没带|不用|不举|不拿|无需|不装备|无)\s*(?:a )?(?:盾|shield)|shieldless")
_FULL = re.compile(r"满血|血量全满|full (?:health|hp)")
_LOW = re.compile(r"残血|低血量|血量低于|低于.{0,6}血量|low[- ](?:health|hp)|below.{0,28}(?:hp|health)")
_GUARANTEE = re.compile(r"guarantee\w*|every (?:time|boss|enemy)|always (?:drops?|gives?|grants?)|"
                        r"保证|必定|必给|必掉|(?:所有|每个)(?:头目|首领|敌人)")
_CAVEAT = re.compile(r"(?:not|n.t|never|no) guarantee|not every|doesn.t always|some (?:bosses|enemies)|"
                      r"不能保证|不保证|并非所有|不一定|未必|有机会|别.{0,12}当成必定")
_ALPHA = re.compile(r"(?<![a-z])alpha(?![a-z])|测试版")
_LATERAL = re.compile(r"侧闪|侧身闪|向侧面闪|横向闪|侧向闪|侧步|side[- ]?step|"
                       r"(?:dodg\w*|evad\w*|step\w*) (?:to the side|sideways)|lateral dodge")


def _requirements(text: str) -> frozenset[str]:
    flags = set()
    for name, resource, free, paid in _COSTS:
        if not resource.search(text):
            continue
        if free.search(text):
            flags.add("free_" + name)
        elif paid.search(text):
            flags.add("cost_" + name)
    if (_NO_SOMBER.search(text) or _ORDINARY.search(text)) and not _NO_ORDINARY.search(text):
        flags.add("regular_stone")
    if _NO_SHIELD.search(text):
        flags.add("shieldless")
    if _FULL.search(text):
        flags.add("full_health")
    elif _LOW.search(text):
        flags.add("low_health")
    if _GUARANTEE.search(text) and not _CAVEAT.search(text):
        flags.add("guaranteed")
    if _ALPHA.search(text):
        flags.add("alpha")
    if _LATERAL.search(text):
        flags.add("lateral_step")
    return frozenset(flags)


@lru_cache(maxsize=512)
def _passage_facts(text: str) -> tuple[tuple[Quantity, ...], frozenset[str]]:
    return _quantities(text), _requirements(text)


class GuideRequirements(NamedTuple):
    quantities: tuple[Quantity, ...]
    flags: frozenset[str]

    @classmethod
    def parse(cls, query: str) -> GuideRequirements:
        return cls(_quantities(query), _requirements(query))

    @property
    def measured(self) -> bool:
        return any(q.unit or q.value.startswith("+") for q in self.quantities)

    def matches(self, text: str) -> bool:
        """A different version, timestamp or stat cannot establish a requested value."""
        if not self.quantities and not self.flags:
            return True
        facts, flags = _passage_facts(text)
        return self.flags <= flags and all(
            any(q.value == f.value and q.unit == f.unit and (not q.attribute or q.attribute == f.attribute)
                for f in facts)
            for q in self.quantities
        )
