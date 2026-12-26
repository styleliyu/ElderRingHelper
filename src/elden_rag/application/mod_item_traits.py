"""Catalog filters backed by explicit bilingual guide facts, never by base-game stats."""
from __future__ import annotations

from collections import defaultdict
from collections.abc import Iterator
from dataclasses import dataclass, field
from datetime import date
from decimal import Decimal
import re
from typing import TypeVar

from elden_rag.domain.mod_items import ModItem, ModItemFact, ModItemSource


@dataclass(frozen=True)
class ModItemTraits:
    weapon_type: str | None = None
    armor_slot: str | None = None
    numbers: dict[str, float] = field(default_factory=dict)


# The catalog's weapon_type codes describe the primary inventory category.
_WEAPON_TYPES = {
    ("短剑", "Dagger"): "1",
    ("直剑", "Straight Sword"): "3",
    ("大剑", "Greatsword"): "5",
    ("特大剑", "Colossal Sword"): "7",
    ("曲剑", "Curved Sword"): "9",
    ("大曲剑", "Curved Greatsword"): "11",
    ("刀", "Katana"): "13",
    ("双头剑", "Twinblade"): "14",
    ("刺剑", "Thrusting Sword"): "15",
    ("重刺剑", "Heavy Thrusting Sword"): "16",
    ("斧", "Axe"): "17",
    ("大斧", "Greataxe"): "19",
    ("锤", "Hammer"): "21",
    ("大锤", "Great Hammer"): "23",
    ("连枷", "Flail"): "24",
    ("矛", "Spear"): "25",
    ("大矛", "Great Spear"): "28",
    ("戟", "Halberd"): "29",
    ("镰刀", "Reaper"): "31",
    ("拳头", "Fist"): "35",
    ("爪", "Claw"): "37",
    ("爪", "Claws"): "37",
    ("软鞭", "Whip"): "39",
    ("特大武器", "Colossal Weapon"): "41",
    ("小弓", "Light Bow"): "50",
    ("弓", "Bow"): "51",
    ("大弓", "Greatbow"): "53",
    ("弩", "Crossbow"): "55",
    ("弩炮", "Ballista"): "56",
    ("辉石杖", "Glintstone Staff"): "57",
    ("双系触媒", "Dual Catalyst"): "59",
    ("圣印记", "Sacred Seal"): "61",
    ("小盾", "Small Shield"): "65",
    ("中盾", "Medium Shield"): "67",
    ("大盾", "Greatshield"): "69",
    ("火把", "Torch"): "87",
    ("格斗术", "Hand-to-Hand"): "88",
    ("调香瓶", "Perfume Bottle"): "89",
    ("突刺盾", "Thrusting Shield"): "90",
    ("投掷剑", "Throwing Blade"): "91",
    ("反手剑", "Backhand Blade"): "92",
    ("轻大剑", "Light Greatsword"): "93",
    ("大刀", "Great Katana"): "94",
    ("兽爪", "Beast Claw"): "95",
    ("刺剑 · 双系触媒", "Thrusting Sword · Weapon catalyst"): "15",
    ("戟 · 魔法触媒", "Halberd · Weapon catalyst"): "29",
    ("枪 · 祷告触媒", "Spear · Weapon catalyst"): "25",
    ("拳头 · 祷告触媒", "Fist · Weapon catalyst"): "35",
}
_SHIELDS = {"65", "67", "69", "90"}
_SLOTS = {
    ("头部", "Head"): "head", ("身体", "Chest"): "body",
    ("手部", "Arms"): "arms", ("腿部", "Legs"): "legs",
}
_GRACE_SLOTS = {
    ("头部", "Head"): "head", ("上身", "Chest"): "body",
    ("手部", "Hand"): "arms", ("腿部", "Leg"): "legs",
}
_REQUIREMENTS = {
    ("力气", "Str"): "strength", ("力气", "Strength"): "strength",
    ("灵巧", "Dex"): "dexterity", ("灵巧", "Dexterity"): "dexterity",
    ("智力", "Int"): "intelligence", ("智力", "Intelligence"): "intelligence",
    ("信仰", "Fai"): "faith", ("信仰", "Faith"): "faith",
    ("感应", "Arc"): "arcane", ("感应", "Arcane"): "arcane",
}
_ARMAMENTS = {"weapon", "shield"}
_SPELLS = {"sorcery", "incantation"}
_PARAMETER_RELEASES = {
    "clever": ("Clever’s Moveset Modpack", "26.2", "1928"),
    "age-of-night": ("The Age of Night", "1.5.0", "11844"),
    "graceborne": ("Graceborne", "0.2.7.5", "5207"),
}
_PARAMETER_SCOPES = {
    ("仅限能力需求与重量", "Requirements and weight only"): {"requirements", "weight"},
    ("仅限能力需求", "Requirements only"): {"requirements"},
    ("仅限重量", "Weight only"): {"weight"},
}
_PARAMETER_ROW = re.compile(
    r"EquipParam(?P<table>Weapon|Protector|Accessory) · row (?P<row>[1-9][0-9]{0,9}) · "
    r"(?P<icon>iconId(?:M/iconIdF)?) (?P<id>[1-9][0-9]{0,4}) · (?P<family>(?P=table)Name(?:_dlc0[12])?) · "
    r"(?P<language>engus|zhocn) · row (?P=row)"
)
_CLEVER_SKILL = re.compile(
    r"(?P<family>WeaponName(?P<layer>(?:_dlc0[12])?)) (?P<row>[1-9][0-9]{0,9}) · EquipParamWeapon (?P=row) · "
    r"swordArtsParamId (?P<skill>[1-9][0-9]{0,9}) · ArtsName(?P=layer) (?P=skill)"
    r"(?: · WeaponCaption(?P=layer) (?P=row))?"
)
_NIGHT_ITEM = re.compile(
    r"lhydrosa · (?P<version>[0-9.]+) · engus · (?P<family>WeaponName(?P<layer>(?:_dlc0[12])?))"
    r"\.fmg #(?P<row>[1-9][0-9]{0,9}), (?:WeaponCaption(?P=layer)\.fmg #(?P=row), )?"
    r"WeaponInfo(?P=layer)\.fmg #(?P=row)"
    r"(?:, GoodsName\.fmg #(?P<goods>[1-9][0-9]{0,9}), GoodsCaption\.fmg #(?P=goods))?"
)
# These spellings come from the package's WeaponInfo rows, not from historical patch notes.
_NIGHT_ITEM_TYPES = {
    ("大矛", "Greatspear"): "28", ("特大剑", "Colossal sword"): "7", ("大槌", "Great hammer"): "23",
    ("拳头", "Fists"): "35", ("曲剑", "Curved sword"): "9", ("钩爪", "Claws"): "37",
}
_NATIVE_ICON = re.compile(
    r"(?:(?P<family>(?:Weapon|Protector|Accessory)Name(?:_dlc0[12])?)\.csv → )?"
    r"Native menu icon · EquipParam(?P<table>Weapon|Protector|Accessory)\.csv / "
    r"(?P<row>[1-9][0-9]{0,9}) → MENU_Knowledge_(?P<id>[1-9][0-9]{0,4})"
)
_NATIVE_ATLAS = re.compile(
    r"Native menu atlas · 01_common · (?P<family>(?:Weapon|Protector|Accessory)Name(?:_dlc0[12])?)\.csv → "
    r"EquipParam(?P<table>Weapon|Protector|Accessory)\.csv / (?P<row>[1-9][0-9]{0,9}) → "
    r"(?P<page>SB_Icon(?:_[a-zA-Z0-9]+)*)\.layout(?:\.xml)? \+ (?P=page)\.(?:dds|png) → "
    r"MENU_ItemIcon_(?P<id>[0-9]{5})\.png · x=(?P<x>0|[1-9][0-9]{0,5}), y=(?P<y>0|[1-9][0-9]{0,5}), "
    r"(?P<width>[1-9][0-9]{0,5})×(?P<height>[1-9][0-9]{0,5}) px"
)
_REVIEWED_MENU_REGION = re.compile(
    r"Native menu atlas · 01_common · (?P<family>(?:Weapon|Protector|Accessory)Name(?:_dlc0[12])?)\.csv → "
    r"EquipParam(?P<table>Weapon|Protector|Accessory)\.csv / (?P<row>[1-9][0-9]{0,9}) → "
    r"(?P<page>SB_Icon_[0-9]{2}(?:_dlc)?(?:_[A-Z])?)\.dds · "
    r"(?P<proof>ID fingerprint|model review|item review) · iconId (?P<id>[1-9][0-9]{0,4}) · "
    r"x=(?P<x>0|[1-9][0-9]{0,3}), y=(?P<y>0|[1-9][0-9]{0,3}), "
    r"(?P<width>[1-9][0-9]{1,2})×(?P<height>[1-9][0-9]{1,2}) px"
)
_PARAMETER_STATS = (
    ("力气", "Strength"), ("灵巧", "Dexterity"), ("智力", "Intelligence"),
    ("信仰", "Faith"), ("感应", "Arcane"),
)
_NUMERIC = {
    ("重量", "Weight"): ("weight", _ARMAMENTS | {"talisman", "armor"}),
    ("单件重量", "Weight"): ("weight", {"armor"}),
    ("消耗专注值", "FP cost"): ("fp_cost", _ARMAMENTS | {"skill", "spirit_ash"}),
    ("消耗 FP", "FP cost"): ("fp_cost", _SPELLS | {"skill"}),
    ("战技消耗 FP", "Skill FP cost"): ("fp_cost", _ARMAMENTS),
    ("召唤消耗 FP", "Summon FP"): ("fp_cost", {"spirit_ash"}),
}


_T = TypeVar("_T")


def _single(values: set[_T]) -> _T | None:
    return next(iter(values)) if len(values) == 1 else None


def _scalar(zh: str, en: str, *, fractional: bool = False) -> float | None:
    pattern = r"[0-9]+(?:\.[0-9]+)?" if fractional else r"[0-9]+"
    if not (re.fullmatch(pattern, zh) and re.fullmatch(pattern, en)):
        return None
    value = Decimal(zh)
    number = float(value)
    return number if value == Decimal(en) == Decimal(str(number)) else None


def _requirements(fact: ModItemFact, item: ModItem) -> Iterator[tuple[str, float | None]]:
    zh, en = fact.value_zh, fact.value_en
    if fact.label_zh == "要求":
        if zh.endswith("（Alpha 0.2）") and en.endswith(" (Alpha 0.2)"):
            if _versions(item, "版本") != {("Alpha 0.2", "Alpha 0.2")}:
                return
            zh, en = zh.removesuffix("（Alpha 0.2）"), en.removesuffix(" (Alpha 0.2)")
        elif zh.endswith("。") and en.endswith("."):
            zh, en = zh[:-1], en[:-1]
        left, right = zh.split("、"), en.split(", ")
    else:
        left, right = zh.split(" · "), en.split(" · ")
    if len(left) != len(right):
        return
    for chinese, english in zip(left, right, strict=True):
        name, _, value = chinese.partition(" ")
        if fact.label_zh == "要求":
            number, _, attribute = english.rpartition(" ")
        else:
            attribute, _, number = english.partition(" ")
        stat = _REQUIREMENTS.get((name, attribute))
        if stat:
            yield f"requirements.{stat}", _scalar(value, number)


def _versions(item: ModItem, label: str) -> set[tuple[str, str]]:
    return {
        (f.value_zh, f.value_en) for f in item.facts
        if (f.label_zh, f.label_en) == (label, "Version")
    }


def _paired_fact(item: ModItem, zh: str, en: str) -> ModItemFact | None:
    # A conflicting row in either language invalidates this field only.
    row = _single({f for f in item.facts if f.label_zh == zh or f.label_en == en})
    return row if row and (row.label_zh, row.label_en) == (zh, en) else None


def _table_source(source: ModItemSource) -> bool:
    locator = source.locator.casefold()
    revision = source.revision.casefold()
    return ("equipparam" in locator or "native menu icon" in locator or "native menu atlas" in locator
            or "same-release equipment parameters" in revision or "local item identity and icon only" in revision
            or revision.endswith(" · local package"))


def _iso_day(day: str) -> bool:
    try:
        return date.fromisoformat(day).isoformat() == day
    except ValueError:
        return False


def _clever_skill_row(item: ModItem, source: ModItemSource, row: re.Match[str]) -> bool:
    title, version, project = _PARAMETER_RELEASES["clever"]
    base = f"https://www.nexusmods.com/eldenring/mods/{project}?tab="
    pack = title.replace("’", "'") + " " + version
    reference, _, locale = source.revision.rpartition(" · ")
    name, _, day = reference.partition(" · ")
    skill = _CLEVER_SKILL.fullmatch(source.locator)
    if (source.url != base + "files" or name != pack or not _iso_day(day) or locale != "engus"
            or locale != row["language"] or not skill or skill["family"] != row["family"]
            or skill["row"] != row["row"] or int(skill["skill"]) > 2147483647):
        return False
    for other in item.sources:
        if other.url in (base + "description", base + "logs"):
            edition = other.revision.replace("’", "'")
            if edition.startswith(pack + " ") and edition not in (f"{pack} ({day})", f"{pack} · {day}"):
                return False
        if other.locator.endswith(" · English menu name"):
            expected = f"{row['family']} · {row['row']} · English menu name"
        elif other.locator.startswith("WeaponName and WeaponCaption · "):
            if skill["layer"]:
                return False
            expected = f"WeaponName and WeaponCaption · {row['row']} · ArtsName and ArtsCaption · {skill['skill']}"
        else:
            continue
        if other.locator != expected or other.url != source.url or other.revision != source.revision:
            return False
    facts = [f for f in item.facts if f.label_zh == "原配战技" or f.label_en == "Default skill"]
    if not facts:
        return True
    if len(facts) != 1 or (facts[0].label_zh, facts[0].label_en) != ("原配战技", "Default skill"):
        return False
    english = re.fullmatch(r".+ comes with (.+)\.", facts[0].value_en)
    _, marker, translated = facts[0].value_zh.partition("的原配战技为")
    return bool(english and marker and (translated == english[1] + "。" or translated.endswith(f"（{english[1]}）。")))


def _native_icon_row(guide: str, source: ModItemSource, table: str) -> re.Match[str] | None:
    title, version, project = _PARAMETER_RELEASES[guide]
    if source.url != f"https://www.nexusmods.com/eldenring/mods/{project}?tab=files":
        return None
    atlas = source.locator.startswith("Native menu atlas")
    night = guide == "age-of-night"
    if night or atlas:
        name = title if night else f"{guide}-guide"
        revision = f"{name} · {version} · local item identity and icon only"
    else:
        revision = f"{guide}-guide {version} · local package"
    if source.revision != revision:
        return None
    icon = (_NATIVE_ATLAS if atlas else _NATIVE_ICON).fullmatch(source.locator)
    if atlas and not icon and guide in {"clever", "age-of-night"}:
        icon = _REVIEWED_MENU_REGION.fullmatch(source.locator)
        if icon:
            x, y, width, height = (int(icon[key]) for key in ("x", "y", "width", "height"))
            if (not 96 <= width <= 168 or not 96 <= height <= 168
                    or x + width > 4096 or y + height > 2048):
                return None
            if icon["proof"] == "ID fingerprint" and (x % 164 or y % 164 or (width, height) != (160, 160)):
                return None
            if icon["proof"] == "model review" and table not in {"Weapon", "Protector"}:
                return None
    if (not icon or icon["table"] != table or int(icon["row"]) > 2147483647 or not 1 <= int(icon["id"]) <= 65534
            or bool(icon["family"]) != (night or atlas)):
        return None
    if icon["family"] and not icon["family"].startswith(table + "Name"):
        return None
    if atlas and (int(icon["x"]) + int(icon["width"])) * (int(icon["y"]) + int(icon["height"])) > 4096**2:
        return None
    return icon


def _parameter_marker(fact: ModItemFact) -> bool:
    return fact.label_zh == "同版参数表" or fact.label_en == "Same-release parameters"


def _parameter_fact(item: ModItem, marker: ModItemFact, zh: str, en: str) -> ModItemFact | None:
    # The reviewer appends its scope and approved rows together. An earlier
    # same-name fact is historical data even when its two numbers agree.
    matches = [f for f in item.facts if f.label_zh == zh or f.label_en == en]
    if len(matches) != 1 or (matches[0].label_zh, matches[0].label_en) != (zh, en):
        return None
    return matches[0] if item.facts.index(matches[0]) > item.facts.index(marker) else None


def _parameter_requirements(fact: ModItemFact) -> dict[str, float]:
    """An ordered table row is atomic. Never salvage isolated cells from a mismatched translation."""
    left, right = fact.value_zh.split(" · "), fact.value_en.split(" · ")
    if len(left) != len(right) or len(left) > len(_PARAMETER_STATS):
        return {}
    previous = -1
    result = {}
    for zh, en in zip(left, right, strict=True):
        name, _, number = zh.partition(" ")
        label, _, translated = en.partition(" ")
        pair = (name, label)
        if (number != translated or not re.fullmatch(r"0|[1-9][0-9]?", number)
                or pair not in _PARAMETER_STATS or _PARAMETER_STATS.index(pair) <= previous):
            return {}
        previous = _PARAMETER_STATS.index(pair)
        result[f"requirements.{_REQUIREMENTS[pair]}"] = float(number)
    return result


def _same_release_parameters(
    guide: str, kind: str, slug: str, item: ModItem,
) -> tuple[ModItemSource | None, dict[str, float]]:
    markers = [f for f in item.facts if _parameter_marker(f)]
    if len(markers) != 1 or not re.fullmatch(r"[a-z0-9]+(?:-[a-z0-9]+)*", slug):
        return None, {}
    marker = markers[0]
    if (marker.label_zh, marker.label_en) != ("同版参数表", "Same-release parameters"):
        return None, {}
    title, version, project = _PARAMETER_RELEASES[guide]
    zh, _, scope_zh = marker.value_zh.partition(" · ")
    en, _, scope_en = marker.value_en.partition(" · ")
    fields = _PARAMETER_SCOPES.get((scope_zh, scope_en))
    if zh != version or en != version or not fields or ("requirements" in fields and kind not in _ARMAMENTS):
        return None, {}
    records = [
        s for s in item.sources
        if _table_source(s) or (guide == "clever" and "swordartsparamid" in s.locator.casefold())
    ]
    revision = f"{title} · {version} · Same-release equipment parameters"
    parameters = [s for s in records if s.revision == revision]
    if len(parameters) != 1 or parameters[0].url != f"https://www.nexusmods.com/eldenring/mods/{project}?tab=files":
        return None, {}
    source = parameters[0]
    row = _PARAMETER_ROW.fullmatch(source.locator)
    if not row or int(row["row"]) > 2147483647 or int(row["id"]) > 65534:
        return None, {}
    table = {"weapon": "Weapon", "shield": "Weapon", "armor": "Protector", "talisman": "Accessory"}.get(kind)
    icon = "iconIdM/iconIdF" if kind == "armor" else "iconId"
    if row["table"] != table or row["icon"] != icon:
        return None, {}
    # One icon and one default skill may independently cite the same equipment row.
    has_icon = has_skill = False
    for other in records:
        if other == source:
            continue
        if guide == "clever" and kind == "weapon" and _clever_skill_row(item, other, row):
            if has_skill:
                return None, {}
            has_skill = True
            continue
        image = _native_icon_row(guide, other, table)
        if (has_icon or not image or image["row"] != row["row"] or int(image["id"]) != int(row["id"])
                or (image["family"] and image["family"] != row["family"])):
            return None, {}
        has_icon = True
    if kind == "armor" and (slug.endswith("-set") or any(
        f.label_zh == "套装部位" or f.label_en in {"Pieces", "Set pieces"} for f in item.facts
    )):
        return None, {}

    numbers = {}
    if "requirements" in fields and (requirements := _parameter_fact(item, marker, "能力需求", "Requirements")):
        numbers.update(_parameter_requirements(requirements))
    if "weight" in fields and (weight := _parameter_fact(item, marker, "重量", "Weight")):
        value = _scalar(weight.value_zh, weight.value_en, fractional=True)
        if value is not None:
            numbers["weight"] = value
    return source, numbers


def _night_item_row(
    source: ModItemSource, parameters: ModItemSource | None, icon: re.Match[str] | None,
) -> bool:
    title, version, project = _PARAMETER_RELEASES["age-of-night"]
    identity, _, day = source.revision.rpartition(" · ")
    record = _NIGHT_ITEM.fullmatch(source.locator)
    if (source.url != f"https://www.nexusmods.com/eldenring/mods/{project}?tab=files"
            or identity != f"{title} · {version}" or not _iso_day(day) or not record
            or record["version"] != version or int(record["row"]) > 2147483647
            or (record["goods"] and int(record["goods"]) > 2147483647)):
        return False
    row = _PARAMETER_ROW.fullmatch(parameters.locator) if parameters else None
    if parameters and (not row or row["language"] != "engus"):
        return False
    return all(r["row"] == record["row"] and r["family"] == record["family"] for r in (row, icon) if r)


def _night_sources_agree(
    item: ModItem, parameters: ModItemSource | None = None, *, needs_item: bool = False,
) -> bool:
    note = _paired_fact(item, "资料版本", "Source version")
    if not note or not note.value_zh.startswith("黑夜时代 ") or not note.value_en.startswith("The Age of Night "):
        return False
    zh = note.value_zh.removeprefix("黑夜时代 ").partition(" · ")[0]
    en = note.value_en.removeprefix("The Age of Night ").partition(" · ")[0]
    versions = zh.split(" / ")
    if zh != en or len(set(versions)) != len(versions):
        return False
    if any(not re.fullmatch(r"[0-9]+(?:\.[0-9]+)+", version) for version in versions):
        return False
    sources = [s for s in item.sources if s != parameters]
    icons = [s for s in sources if _table_source(s)]
    icon = _native_icon_row("age-of-night", icons[0], "Weapon") if icons else None
    if len(icons) > 1 or (icons and not icon):
        return False
    payloads = [s for s in sources if s not in icons
                and (s.url.endswith("?tab=files") or ".fmg" in s.locator.casefold())]
    if (len(payloads) > 1 or (needs_item and not payloads)
            or (payloads and not _night_item_row(payloads[0], parameters, icon))):
        return False
    revisions = [s.revision.split(" · ") for s in sources if s not in icons]
    return (
        all(len(r) == 3 and r[0] == "The Age of Night" for r in revisions)
        and len({r[2] for r in revisions}) == 1
        and {r[1] for r in revisions} == set(versions)
    )


def _expansion_weapon(
    guide: str, item: ModItem, parameters: ModItemSource | None, values: dict[str, float],
) -> ModItemTraits:
    category = _paired_fact(item, "武器类型", "Weapon type")
    code = _WEAPON_TYPES.get((category.value_zh, category.value_en)) if category else None
    if code in _SHIELDS:
        code = None
    if guide == "age-of-night":
        needs_item = code is None
        if category and needs_item:
            code = _NIGHT_ITEM_TYPES.get((category.value_zh, category.value_en))
        if code and not _night_sources_agree(item, parameters, needs_item=needs_item):
            code = None
        return ModItemTraits(weapon_type=code, numbers=values)

    # Golden Age records one community reference snapshot, not a numbered game patch.
    if len({s.revision for s in item.sources}) != 1 or any(
        f.label_zh in {"版本", "适用版本", "资料版本"} or f.label_en in {"Version", "Source version"}
        for f in item.facts
    ):
        return ModItemTraits()
    numbers: dict[str, float] = {}
    weight = _paired_fact(item, "重量", "Weight")
    if weight:
        value = _scalar(weight.value_zh, weight.value_en, fractional=True)
        if value is not None:
            numbers["weight"] = value
    requirements = _paired_fact(item, "能力需求", "Requirements")
    if requirements:
        matched = {k: v for k, v in _requirements(requirements, item) if v is not None}
        if len(matched) == len(requirements.value_zh.split(" · ")):
            numbers.update(matched)
    return ModItemTraits(weapon_type=code, numbers=numbers)


def _clever_type(item: ModItem, slug: str) -> str | None:
    version = _single(_versions(item, "适用版本"))
    if not version or not (
        version[0].startswith("整包 26.2 收录") and version[1].startswith("Pack 26.2 roster")
    ):
        return None
    types = set()
    for f in item.facts:
        if (f.label_zh, f.label_en) == ("背包分类", "Inventory"):
            types.add(_WEAPON_TYPES.get((f.value_zh, f.value_en)))
        if (
            slug == "firebending"
            and (f.label_zh, f.label_en) == ("辨认形态", "Identify the form")
            and f.value_zh.startswith("御火术在整包属于格斗术。")
            and f.value_en.startswith("Firebending belongs to Hand-to-Hand in the pack.")
        ):
            types.add("88")
    return _single(types)


def _grace_slot(zh: str, en: str) -> str | None:
    # Slot descriptions on set pages can refer to another item sold separately.
    left = re.fullmatch(r"[\u3400-\u9fff]+套装的(头部|上身|手部|腿部)防具。", zh)
    right = re.fullmatch(r"(Head|Chest|Hand|Leg) armor from the [a-zA-Z ]+ Set\.", en)
    if left and right:
        return _GRACE_SLOTS.get((left[1], right[1]))
    left = re.match(r"(头部|上身|手部|腿部)防具[。，]", zh)
    right = re.match(r"(Head|Chest|Hand|Leg) armor(?:\.| with | listed as | that )", en)
    if (
        left and right
        and not re.search(r"头部|上身|手部|腿部|或|套装", zh[left.end():])
        and not re.search(r"\b(head|chest|hands?|arms?|legs?|or|armor|set)\b", en[right.end():], re.I)
    ):
        return _GRACE_SLOTS.get((left[1], right[1]))
    left = re.fullmatch(r"(?:在(头部)装备栏查找 [a-zA-Z ]+|\w+占用(头部|腿部)装备栏)。", zh)
    right = re.fullmatch(r"(?:Look for [a-zA-Z ]+ in|[a-zA-Z ]+ occup(?:y|ies)) the (head|leg) slot\.", en)
    if left and right:
        return _GRACE_SLOTS.get((left[1] or left[2], right[1].title()))
    return None


def mod_item_traits(entity_id: str, item: ModItem) -> ModItemTraits:
    """Project only explicit, agreeing fields. Missing or disputed values stay absent."""
    match = re.fullmatch(
        r"er:([a-z_]+):(clever|onimusha|reforged|graceborne|golden-age|age-of-night)-guide-([^:]+)",
        entity_id,
    )
    if not match:
        return ModItemTraits()
    kind, guide, slug = match.groups()
    source, parameter_numbers = None, {}
    if guide in _PARAMETER_RELEASES:
        source, parameter_numbers = _same_release_parameters(guide, kind, slug, item)
    elif any(_parameter_marker(f) for f in item.facts) or any(_table_source(s) for s in item.sources):
        return ModItemTraits()
    if guide in {"golden-age", "age-of-night"}:
        if kind == "weapon" and re.fullmatch(r"[a-z0-9]+(?:-[a-z0-9]+)*", slug):
            return _expansion_weapon(guide, item, source, parameter_numbers)
        return ModItemTraits(numbers=parameter_numbers)
    if guide == "clever":
        return ModItemTraits(weapon_type=_clever_type(item, slug) if kind == "weapon" else None,
                             numbers=parameter_numbers)

    types: set[str | None] = set()
    slots: set[str | None] = set()
    numbers: defaultdict[str, set[float | None]] = defaultdict(set)
    for field_name, number in parameter_numbers.items():
        numbers[field_name].add(number)
    historical = None
    if guide == "graceborne" and kind in _ARMAMENTS:
        historical = _paired_fact(item, "要求", "Requirements")
        if historical and any(_parameter_marker(f) for f in item.facts[:item.facts.index(historical)]):
            historical = None
    for fact in item.facts:
        label = (fact.label_zh, fact.label_en)
        values = (fact.value_zh, fact.value_en)
        if kind in _ARMAMENTS and label in {("武器类型", "Type"), ("武器类型", "Armament type")}:
            code = _WEAPON_TYPES.get(values)
            # Reforged's Fated table names whole categories ("Axes", "Thrusting Shields").
            if code is None and guide == "reforged" and " · " not in fact.value_en:
                code = _WEAPON_TYPES.get((fact.value_zh, fact.value_en.removesuffix("s")))
            types.add(code if (code in _SHIELDS) == (kind == "shield") else None)
        if kind == "armor" and not slug.endswith("-set"):
            if label in {("装备部位", "Slot"), ("防具部位", "Armor slot")}:
                slots.add(_SLOTS.get(values))
            if guide == "graceborne" and label == ("部位", "Slot"):
                slots.add(_grace_slot(*values))
        if guide == "graceborne":
            # Earlier guide notes retain their own labelled requirements. A new
            # table row may add weight without relabelling those old numbers.
            if fact is historical:
                for name, number in _requirements(fact, item):
                    numbers[name].add(number)
            continue
        numeric = _NUMERIC.get(label)
        if numeric and kind in numeric[1]:
            name = numeric[0]
            numbers[name].add(_scalar(*values, fractional=name == "weight"))
        if kind in _ARMAMENTS | _SPELLS and label in {("能力需求", "Requirements"), ("要求", "Requirements")}:
            for name, number in _requirements(fact, item):
                numbers[name].add(number)

    return ModItemTraits(
        weapon_type=_single(types),
        armor_slot=_single(slots),
        numbers={name: n for name, options in numbers.items() if (n := _single(options)) is not None},
    )
