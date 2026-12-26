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


_RESOURCE = (r"(?<![a-z])(?:hp|fp|health|stamina|focus points?)(?![a-z])|专注值?|法力值?|"
             r"生命值?|精力|耐力|(?:蓝|血)量?(?!瓶|药|色|条|剑)")
_CN_NUMBER = re.compile(_CN + rf"(?=\s*(?:点?(?:{_RESOURCE}|伤害)|帧|秒|伤|级|%))")
_CN_PERCENT = re.compile(r"百分之(" + _CN + r"|\d{1,5})|([一二三四五六七八九十])成(半|[一二三四五六七八九])?")
_EN_NUMBER = re.compile(r"\b(" + "|".join(_EN) + r")(?:(?:[- ])(" + "|".join(_EN)
                        + rf"))?(?=\s+(?:percent|{_RESOURCE}|(?:(?:safe|invulnerable) )?frames?|seconds?)\b)")
_TIME = re.compile(r"(?<!\d)(\d{1,4}):(\d{2})(?!\d)|(" + _CN + r"|\d{1,4})分(" + _CN + r"|\d{1,2})秒")
_NUMBER = re.compile(r"(?<![\da-z.])(?:[av](?=\d))?([+-]?\d+(?:\.\d+)*)"
                     r"(?P<unit>\s*(?:%|percent\b|fps(?![a-z])|(?:(?:safe|invulnerable) )?frames?\b|seconds?\b|"
                     rf"帧|秒|(?:点\s*)?(?:{_RESOURCE}|伤害)))?(?![\da-z])")
_UNIT_NAMES = {
    "percent": "%", "帧": "frames", "frame": "frames", "秒": "seconds", "second": "seconds",
    "伤害": "damage", "精力": "stamina", "耐力": "stamina",
    **dict.fromkeys(("蓝", "蓝量", "专注", "专注值", "法力", "法力值", "focus point", "focus points"), "fp"),
    **dict.fromkeys(("血", "血量", "生命", "生命值", "health"), "hp"),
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


def _facts(text: str) -> tuple[tuple[Quantity, ...], frozenset[str]]:
    text = text.casefold().replace("’", "'")
    found = []
    for m in _TIME.finditer(text):
        minutes, seconds = (_integer(m[1] or m[3]), _integer(m[2] or m[4]))
        found.append(Quantity(f"{minutes}:{seconds:02d}", "time"))
    text = _TIME.sub(" ", text)
    text = _COST_LABEL.sub(_amount_first, text)
    text = _TRAILING_COST.sub(_amount_first, text)
    text = _CN_PERCENT.sub(_percent, text)
    text = _CN_NUMBER.sub(lambda m: str(_integer(m[0])), text)
    text = _EN_NUMBER.sub(lambda m: str(_EN[m[1]] + _EN.get(m[2], 0)), text)
    for m in _NUMBER.finditer(text):
        unit = (m["unit"] or "").strip().removeprefix("点").lstrip()
        unit = unit.removeprefix("invulnerable ").removeprefix("safe ")
        unit = _UNIT_NAMES.get(unit, unit)
        attribute = ""
        if unit == "%":
            before = text[max(0, m.start() - 100):m.start()]
            field = _AFTER.match(text, m.end()) or _BEFORE.search(before) or _DISTANT.search(before)
            if field:
                attribute = "range" if field[1] in ("range", "distance", "射程", "距离") else "damage"
        value = m[1].removeprefix("+") if unit else m[1]
        found.append(Quantity(value, unit, attribute))
    return tuple(found), _requirements(text)


_NEGATIVE = r"(?:\b(?:no|not|never|without)\b|n't\b|不|没|无|免|排除|不能|无需)"
_EXPENSE = (r"(?:\b(?:spend(?:s|ing)?|spent|costs?|costing|consum(?:es?|ing)|drain(?:s|ing)?|"
            r"us(?:es?|ing)|requires?|needs?)\b|扣除?|消耗|耗费?|花费?|费|支付|需要|使用|用)")
_TRAILING_AMOUNT = (
    rf"\s*(?:is|of|为|[:：=])?\s*(?P<value>\d+(?:\.\d+)?|{_CN}|zero)"
    rf"(?!\d|{_CN}|\.\d|\s*(?:%|秒|帧|分钟|次|回合|seconds?\b|frames?\b))点?"
)
_COST_LABEL = re.compile(rf"(?P<unit>{_RESOURCE})\s*(?P<verb>cost|消耗){_TRAILING_AMOUNT}")
_TRAILING_COST = re.compile(rf"(?P<verb>{_EXPENSE})\s*(?P<unit>{_RESOURCE}){_TRAILING_AMOUNT}")
_RESOURCE_ITEM = re.compile(rf"(?:(?P<value>\d+(?:\.\d+)?)\s*点?\s*)?(?P<unit>{_RESOURCE})")
_COST_VERB = re.compile(
    rf"(?:(?P<negative>{_NEGATIVE})\s*(?:会|用|有|必|须|需要|要|have to|need to)?再?\s*)?{_EXPENSE}\s*"
    r"(?:(?:of|[:：])\s*)?"
    r"(?P<no>no\s+)?(?:(?:your|own|some|any|its|自身|自己|的|少量|任何|额外)\s*){0,3}$")
_JOIN = r"(?:和|与|或|及|以及|、|and|or|nor)"
_COORDINATION = re.compile(rf"\s*,?\s*{_JOIN}\s*")
_OPPOSITE_COST = re.compile(r"\s*,?\s*(?:but|and|or)\s+(?:no|not|without)\s+")
_NO_COST = re.compile(r"(?:\bno|without|无|免|没有)\s*$")
_COST_NOUN = re.compile(rf"(?:\s*{_JOIN}\s*(?:{_RESOURCE})){{0,2}}\s*(?:costs?\b|消耗)")
_UNCERTAIN = re.compile(r"(?:是否|可能|也许|未确认|不确定|尚未证实|\bmay|\bmight|\bpossibly)\s*(?:会|需要)?$")
_UNKNOWN = re.compile(r"\s*(?:(?:尚|暂|仍|还)?(?:未确认|未确定|不明确|未知|不详)|(?:is )?(?:unknown|unconfirmed)\b)")


def _amount_first(match: re.Match[str]) -> str:
    value = match["value"]
    if value == "zero":
        value = "0"
    elif not value[0].isdecimal():
        value = str(_integer(value))
    return f"{match['verb']} {value} {match['unit']}"


def _zero(value: str | None) -> bool:
    return bool(value) and not value.strip("0.")


def _cost_flags(text: str) -> set[str]:
    """Only a coordinated list inherits the preceding expense verb and its negation."""
    flags = set()
    prior_end = 0
    negative = None
    for item in _RESOURCE_ITEM.finditer(text):
        before = text[prior_end:item.start()]
        prior_end = item.end()
        verb = _COST_VERB.search(before)
        if verb and not _UNCERTAIN.search(before[:verb.start()]):
            linked = negative and before[:verb.start()].strip() in {"or", "nor"}
            negative = bool(verb["negative"] or verb["no"] or linked)
        elif _COST_NOUN.match(text, prior_end) and (_NO_COST.search(before) or item["value"]):
            negative = bool(_NO_COST.search(before))
        elif negative is not None and _OPPOSITE_COST.fullmatch(before):
            negative = True
        elif not (_COORDINATION.fullmatch(before) or (before.strip() == "," and item["value"])):
            negative = None
        if _UNKNOWN.match(text, prior_end):
            negative = None
        if negative is None:
            continue
        name = _UNIT_NAMES.get(item["unit"], item["unit"])
        zero = _zero(item["value"])
        if negative and item["value"] and not zero:
            continue
        flags.add(("free_" if negative or zero else "cost_") + name)
    return flags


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
    flags = _cost_flags(text)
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
    return _facts(text)


_AFFINITY = r"(?:affinit(?:y|ies)|infusions?)"
_AFFINITY_LABEL = re.compile(rf"\b{_AFFINITY}\b|质变")
_EN_OPTION = r"([a-z][a-z-]{1,24}(?: [a-z][a-z-]{1,24})??)"
_EN_AFFINITIES = re.compile(
    r"\b(?:choose|pick|compare|difference between)(?:,\s*|\s+)(?:between )?(?:the )?"
    rf"{_EN_OPTION}(?: {_AFFINITY})? (?:and|or|with|vs\.?) (?:the )?{_EN_OPTION} {_AFFINITY}\b"
)
_ZH_AFFINITIES = re.compile(
    r"(?:对比|比较|选择?|^|[\s,，。；;:：?？])([\u3400-\u9fff]{2,3}?)(?:质变)?"
    r"(?:和|与|还是|或|、)([\u3400-\u9fff]{2,3})质变"
)


def _compared_affinities(query: str) -> tuple[str, ...]:
    """Bind the two names only for an explicit comparison with a shared noun."""
    text = query.casefold()
    if not _AFFINITY_LABEL.search(text):
        return ()
    pair = _EN_AFFINITIES.search(text)
    if not pair and re.search(r"选|对比|比较|区别|分别|哪[种个]", text):
        pair = _ZH_AFFINITIES.search(text)
    return pair.groups() if pair else ()


class GuideRequirements(NamedTuple):
    quantities: tuple[Quantity, ...]
    flags: frozenset[str]
    affinities: tuple[str, ...] = ()

    @classmethod
    def parse(cls, query: str) -> GuideRequirements:
        return cls(*_facts(query), _compared_affinities(query))

    @property
    def measured(self) -> bool:
        return any(q.unit or q.value.startswith("+") for q in self.quantities)

    def matches(self, text: str) -> bool:
        """A different version, timestamp or stat cannot establish a requested value."""
        if self.affinities:
            folded = text.casefold()
            if not _AFFINITY_LABEL.search(folded) or not all(
                re.search(rf"\b{re.escape(name)}\b", folded) if name.isascii() else name in folded
                for name in self.affinities
            ):
                return False
        if not self.quantities and not self.flags:
            return True
        facts, flags = _passage_facts(text)
        return self.flags <= flags and all(
            any(q.value == f.value and q.unit == f.unit and (not q.attribute or q.attribute == f.attribute)
                for f in facts)
            for q in self.quantities
            if not (_zero(q.value) and "free_" + q.unit in self.flags)
        )
