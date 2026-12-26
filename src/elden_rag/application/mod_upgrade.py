"""Conservative lookup of an explicitly listed weapon attack at one upgrade level."""
from __future__ import annotations

from collections.abc import Mapping
import re
import unicodedata

from elden_rag.domain.mod_items import ModItem, ModItemFact


_DAMAGE_TYPES = {
    "物理": "physical", "魔力": "magic", "火": "fire", "雷": "lightning", "圣": "holy",
}
_ZH_TERMS = {**_DAMAGE_TYPES, "雷电": "lightning", "火焰": "fire", "神圣": "holy"}
_EN_TERMS = {name: name for name in _DAMAGE_TYPES.values()}
_PUNCTUATION = str.maketrans({"‘": "'", "’": "'", "ʼ": "'", "‐": "-"})
_ZH_LEVEL = re.compile(r"(?:(初阶)|强化后)?攻击力\s*\+\s*([0-9]+)")
_EN_LEVEL = re.compile(r"(?:(lv1) )?attack(?: power)?\s*\+\s*([0-9]+)")


def _normalize(text: str) -> str:
    text = unicodedata.normalize("NFKC", text).translate(_PUNCTUATION).casefold()
    return " ".join(text.split())


def _requested_types(text: str) -> set[str] | None:
    # Require an attack heading. A bare "physical" could refer to defense.
    text = text.strip(" ,:")
    if re.search(r" attack(?: power)?$", text):
        text = re.sub(r"^(?:the )?(?:listed )?", "", text)
        terms = re.split(r"\s*(?:,(?: and)?|/|&|\band\b)\s*", text)
        kinds = [_EN_TERMS.get(re.sub(r" attack(?: power)?$", "", term)) for term in terms]
    else:
        phrase = re.fullmatch(
            r"(?:时|后)?的?(?:面板(?:上)?的?)?(.+攻击力?)(?:(?:分别|各)?(?:是|为)?多少(?:点)?|数值)?呢?",
            text.replace(" ", ""),
        )
        if not phrase:
            return None
        terms = re.split(r"和|与|及|、|,|/|&", phrase[1])
        kinds = [_ZH_TERMS.get(re.sub(r"(?:属性)?(?:攻击力?)?$", "", term)) for term in terms]
    fields = {kind for kind in kinds if kind}
    return fields if fields and len(fields) == len(terms) else None


def _question(query: str) -> tuple[str, str, set[str]] | None:
    text = _normalize(query)
    if text.count("+") != 1:
        return None
    text = re.sub(r"[?。.]$", "", text).strip()
    text = re.sub(r"^(?:请问|请查询|查看|查询|what (?:is|are) |show (?:me )?|list )", "", text).strip()
    name, _, suffix = text.partition("+")
    level = re.fullmatch(r"\s*([1-9][0-9]*)(.*)", suffix)
    if not level:
        return None
    # Inverse English form, e.g. "physical attack of <name> at +N".
    request = level[2].strip()
    if not request:
        inverse = re.fullmatch(r"(.+ attack(?: power)?) (?:of|for) (.+)", name.strip())
        if not inverse:
            return None
        request, name = inverse.groups()
    name = re.sub(r"(?:强化(?:至|到)?|升级(?:至|到)?| at| upgraded to)$", "", name.rstrip()).strip()
    kinds = _requested_types(request)
    return (name, level[1], kinds) if name and kinds else None


def _identity(
    title: str,
    names: Mapping[str, str],
    english: Mapping[str, str | None],
) -> tuple[str, bool] | None:
    # A first-stage heading can disambiguate the bare title, never a later stage.
    base = re.sub(r"(?:初阶| lv ?1)$", "", title).strip()
    matches: set[tuple[str, bool]] = set()
    for table in (names, english):
        for eid, raw in table.items():
            if not raw:
                continue
            name = _normalize(raw)
            if name == title:
                matches.add((eid, False))
            elif name == base:
                matches.add((eid, True))
    if len(matches) != 1:
        return None
    eid, explicit_first = next(iter(matches))
    if not re.fullmatch(r"er:(?:weapon|shield):[^:]+", eid):
        return None
    return eid, explicit_first


def _values(value: str, terms: Mapping[str, str]) -> dict[str, str] | None:
    found: dict[str, str] = {}
    for part in _normalize(value).split("·"):
        label, _, number = part.strip().partition(" ")
        key = terms.get(label)
        if not key or key in found or not re.fullmatch(r"0|[1-9][0-9]*", number):
            return None
        found[key] = number
    return found


def verified_attack_row(
    item: ModItem, level: str, kinds: set[str], *, title: str, explicit_first: bool,
) -> ModItemFact | None:
    result = None
    for fact in item.facts:
        zh = _ZH_LEVEL.fullmatch(_normalize(fact.label_zh))
        en = _EN_LEVEL.fullmatch(_normalize(fact.label_en))
        if not ((zh and zh[2] == level) or (en and en[2] == level)):
            continue
        if result is not None or not zh or not en or zh[2] != en[2]:
            return None
        if bool(zh[1]) != bool(en[1]) or (explicit_first and not zh[1]):
            return None
        if zh[1] and re.search(r"(?:二阶|终阶| lv ?[2-9]| max)$", title):
            return None
        values = _values(fact.value_zh, _DAMAGE_TYPES)
        if not values or values != _values(fact.value_en, _EN_TERMS) or not kinds <= values.keys():
            return None
        result = fact
    return result


def verified_level_question(
    query: str,
    *,
    names: Mapping[str, str],
    english: Mapping[str, str | None],
    cards: Mapping[str, ModItem],
) -> tuple[str, ModItemFact] | None:
    """Return the original bilingual fact only for a single, exact stat lookup."""
    request = _question(query) if cards else None
    if request is None:
        return None
    title, level, kinds = request
    target = _identity(title, names, english)
    if target is None:
        return None
    eid, explicit_first = target
    item = cards.get(eid)
    if item is None:
        return None
    fact = verified_attack_row(item, level, kinds, title=title, explicit_first=explicit_first)
    return (eid, fact) if fact is not None else None
