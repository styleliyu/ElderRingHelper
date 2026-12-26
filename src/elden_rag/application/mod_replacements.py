"""Join explicit bilingual replacement facts to unambiguous base catalog identities."""
from __future__ import annotations

from collections.abc import Mapping
import re
import unicodedata

from elden_rag.domain.mod_items import ModItem, ModItemFact


_GUIDES = {"onimusha-guide", "reforged-guide", "graceborne-guide", "clever-guide"}
_SLOTS = {
    ("原版替换位置", "replaces in base game"): 0,
    ("dlc替换位置", "replaces in dlc"): 1,
    ("初阶替换位置", "lv1 replaces"): None,
    ("替换位置", "replaces"): None,
    ("替换对象", "replaces"): None,
}
_VARIANT = ("装备对应", "variant")
_CANCELLED = re.compile(r"不再替换|替换.{0,10}(?:失效|取消)|no longer replaces|replacement (?:was |is )?reverted", re.I)
_QUOTES = str.maketrans({"‘": "'", "’": "'", "ʼ": "'", "“": '"', "”": '"', "‐": "-"})
_ID_FAMILIES = {
    "weapon": {"weapon"}, "shield": {"weapon", "shield"},
    "talisman": {"accessory", "talisman"}, "armor": {"protector", "armor"},
    "spirit_ash": {"goods", "spirit_ash"}, "ash_of_war": {"gem", "ash_of_war"},
    "skill": {"skill"}, "sorcery": {"goods", "sorcery"}, "incantation": {"goods", "incantation"},
    "item": {"goods", "item"}, "consumable": {"goods", "consumable"},
    "material": {"goods", "material"}, "mechanic": {"mechanic"},
}


def _key(text: str, *, chinese: bool) -> str:
    if not text:
        return ""
    value = unicodedata.normalize("NFKC", text).casefold().translate(_QUOTES)
    if chinese:
        return "".join(value.split())
    value = " ".join(value.split())
    return re.sub(r"\s*(['+])\s*", r"\1", value)


def _unique(names: Mapping[str, str], *, chinese: bool) -> dict[str, str | None]:
    # Ambiguity in either catalog language vetoes a match, even if a duplicate
    # happens to be missing the other language.
    index: dict[str, str | None] = {}
    for eid, name in names.items():
        key = _key(name, chinese=chinese)
        if key:
            index[key] = None if key in index else eid
    return index


def _variant_names(slug: str, zh: str, en: str) -> tuple[str, str] | None:
    # Both halves name the current stage and its separate Lv1 counterpart.
    left = re.fullmatch(r"([^,。]+)(二阶|终阶)替换原版的([^,。]+),与\1初阶分别获得。", zh)
    right = re.fullmatch(
        r"([a-z0-9-]+) (lv2|max) replaces (.+?) and is acquired separately from \1 lv1\.", en,
    )
    if not left or not right:
        return None
    stage, suffix = ("lv2", "-2") if left[2] == "二阶" else ("max", "-max")
    if right[2] != stage or slug != right[1] + suffix:
        return None
    return left[3], right[3]


def replacement_claim(kind: str, slug: str, item: ModItem) -> tuple[str, str, int | None] | None:
    claims: list[tuple[tuple[str, str], ModItemFact]] = []
    for fact in item.facts:
        label = _key(fact.label_zh, chinese=True), _key(fact.label_en, chinese=False)
        if _CANCELLED.search(fact.value_zh) or _CANCELLED.search(fact.value_en):
            return None
        if (
            label[0] == _VARIANT[0] or label[1] == _VARIANT[1]
            or any(word in label[0] for word in ("替换", "替代", "取代"))
            or "replac" in label[1] or "替换原版" in fact.value_zh
        ):
            claims.append((label, fact))
    if len(claims) != 1:
        return None
    label, fact = claims[0]
    zh = _key(fact.value_zh, chinese=True)
    en = _key(fact.value_en, chinese=False)
    if label == _VARIANT:
        names = _variant_names(slug, zh, en) if kind == "weapon" else None
        return (*names, None) if names else None
    if label not in _SLOTS or not zh or not en:
        return None
    if label[0] == "初阶替换位置" and (kind != "weapon" or slug.endswith(("-2", "-max"))):
        return None
    return zh, en, _SLOTS[label]


def _compatible(kind: str, target: str, base_types: Mapping[str, str] | None) -> bool:
    fields = target.split(":")
    if len(fields) != 3 or fields[0] != "er" or not fields[2]:
        return False
    if any(fields[2].startswith(dataset + "-") for dataset in _GUIDES):
        return False
    family = fields[1]
    if family not in _ID_FAMILIES[kind]:
        return False
    if base_types is not None:
        return base_types.get(target) == kind
    # Without the type projection, accept literal type IDs or a one-to-one
    # storage alias. Shared families cannot establish a shield or ash type.
    return family == kind or family in {"accessory", "protector", "gem"}


def verified_replacements(
    dataset: str,
    cards: Mapping[str, ModItem],
    base_names: Mapping[str, str],
    base_english: Mapping[str, str],
    *,
    base_types: Mapping[str, str] | None = None,
    base_dlc: Mapping[str, int | None] | None = None,
) -> dict[str, str]:
    """Return one edge per verified Mod card. Several cards can target the same original.

    A supplied type or edition index is authoritative. Gaps in it are never
    filled from a title, another card's data, or the broader ID family.
    """
    if dataset not in _GUIDES:
        return {}
    prefix = dataset + "-"
    candidates: dict[str, tuple[str, str, str, int | None]] = {}
    for eid, item in cards.items():
        fields = eid.split(":")
        if len(fields) != 3 or fields[0] != "er" or not fields[2].startswith(prefix):
            continue
        kind, slug = fields[1], fields[2][len(prefix):]
        if kind not in _ID_FAMILIES or not slug:
            continue
        claim = replacement_claim(kind, slug, item)
        if claim is not None:
            candidates[eid] = (kind, *claim)
    if not candidates:
        return {}

    chinese = _unique(base_names, chinese=True)
    english = _unique(base_english, chinese=False)
    result: dict[str, str] = {}
    for eid, (kind, zh, en, dlc) in candidates.items():
        target = chinese.get(zh)
        if not target or target != english.get(en) or not _compatible(kind, target, base_types):
            continue
        if base_dlc is not None and dlc is not None and base_dlc.get(target) != dlc:
            continue
        result[eid] = target
    return result
