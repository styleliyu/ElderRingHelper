"""Route resource questions to the published rule, not a skill with the same FP number."""
from __future__ import annotations

import re
from collections.abc import Mapping
from unicodedata import normalize

from elden_rag.domain.mod_items import ModItem, ModItemFact

_RULE = "er:mechanic:reforged-guide-fp-and-stamina"
_SCALING = "https://err.fandom.com/wiki/Character_Changes"
_UPGRADING = "https://err.fandom.com/wiki/Armament_Upgrading"
_BILINGUAL_DISCOUNT = (
    re.compile(r"未强化时减免\s*(\d+(?:\.\d+)?)%"),
    re.compile(r"discount is (\d+(?:\.\d+)?)% at base level\b", re.I),
)
_EXAMPLE = (
    re.compile(r"([^，。]+?)的战技「([^」]+)」标示消耗\s*([1-9]\d*)\s*FP。"),
    re.compile(r"(.+?) on (.+?) has a listed cost of ([1-9]\d*) FP\."),
)
_RESOURCE = re.compile(r"(?<![a-z])fp(?![a-z])|专注值|耗蓝|蓝耗|蓝量")
_LEVEL = re.compile(
    r"(?<![\d+])\+\s*0(?!\d|\.\d)|未强化|没强化|不强化|零强化|低强化|"
    r"\b(?:unupgraded|un-upgraded|base level|low upgrade(?: level)?s?)\b"
)
_DISCOUNT = re.compile(
    r"减免|折减|减耗|减少|折扣|降低|节省|打几折|减多少|省多少|"
    r"\b(?:discount(?:ed|s)?|reduc(?:ed|e|es|tion)|save[ds]?)\b"
)
_FILLER = re.compile(
    r"重铸|法环|艾尔登|多少|什么|请问|怎么|如何|为什么|能否|有没有|是否|有多大|"
    r"装备|武器|战技|法术|道具|技能|强化等级|实际|消耗|花费|标示|基础|比例|幅度|规则|"
    r"每次|施放|使用|会|能|有|的|吗|呢|是|了|在|下|时|里|要|对|可|和|与|从|"
    r"\b(?:elden ring|reforged|err|a|an|the|and|of|on|when|is|are|at|in|for|with|do|does|how|much|"
    r"why|what|by|if|my|i|can|it|to|there|per|cast|using|use|listed|actual|base|costs?|spent|consumption|"
    r"weapons?|armaments?|skills?|spells?|items?|percentage|percent|rate|apply|applies|get)\b"
)
_PUNCT = re.compile(r"""[\s?,!。、“”「」"'():]+|(?<!\d)\.(?!\d)""")


def _text(value: str) -> str:
    return " ".join(normalize("NFKC", value).casefold().replace("’", "'").split())


def _fact(card: ModItem, zh: str, en: str) -> ModItemFact | None:
    rows = [f for f in card.facts if f.label_zh == zh or f.label_en == en]
    if len(rows) == 1 and (rows[0].label_zh, rows[0].label_en) == (zh, en):
        return rows[0]
    return None


def _without_example(text: str, card: ModItem) -> tuple[str, bool]:
    example = _fact(card, "武器实例", "Weapon example")
    if not example:
        return text, False
    zh = _EXAMPLE[0].match(example.value_zh)
    en = _EXAMPLE[1].match(example.value_en)
    if not zh or not en or zh[3] != en[3]:
        return text, False
    names = [_text(name) for name in (zh[1], zh[2], en[1], en[2])]
    for name in sorted(names, key=len, reverse=True):
        found = re.search(r"(?<![a-z0-9])" + re.escape(name) + r"(?![a-z0-9])", text)
        if found:
            rest = text[:found.start()] + " " + text[found.end():]
            rest = re.sub(r"(?<![\d.+-])" + zh[3] + r"(?=\s*(?:fp|专注值))", "", rest, count=1)
            return rest, True
    return text, False


def resource_rule(query: str, items: Mapping[str, ModItem]) -> tuple[str, ModItemFact] | None:
    """Only accept a whole question about the low-level discount or an attested example."""
    card = items.get(_RULE)
    if not card or len(query) > 200:
        return None
    text = _text(query)
    if not _DISCOUNT.search(text) or not _LEVEL.search(text):
        return None
    urls = {source.url for source in card.sources}
    if not {_UPGRADING, _SCALING} <= urls:
        return None
    discount = _fact(card, "低强化减免", "Low upgrade discounts")
    if not discount or "FP" not in discount.value_zh or "FP" not in discount.value_en:
        return None
    zh = _BILINGUAL_DISCOUNT[0].search(discount.value_zh)
    en = _BILINGUAL_DISCOUNT[1].search(discount.value_en)
    if not zh or not en or zh[1] != en[1]:
        return None
    rest, example = _without_example(text, card)
    if not example and not _RESOURCE.search(rest):
        return None
    rest = _DISCOUNT.sub(" ", _RESOURCE.sub(" ", _LEVEL.sub(" ", rest)))
    if _PUNCT.sub("", _FILLER.sub(" ", rest)):
        return None
    return _RULE, discount
