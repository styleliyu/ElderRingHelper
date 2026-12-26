"""Synthetic package records. No game files, catalog, or network access required."""
from __future__ import annotations

import pytest

from elden_rag.application.mod_item_traits import mod_item_traits
from elden_rag.domain.mod_items import ModItem, ModItemFact, ModItemSource


pytestmark = pytest.mark.synthetic_contract
CLEVER = "clever"
NIGHT = "age-of-night"
PACKS = {
    CLEVER: ("1928", "Clever’s Moveset Modpack", "26.2"),
    NIGHT: ("11844", "The Age of Night", "1.5.0"),
}
ROW = "EquipParamWeapon · row 123 · iconId 34 · WeaponName · engus · row 123"
DEFAULT = "WeaponName 123 · EquipParamWeapon 123 · swordArtsParamId 56 · ArtsName 56"
ITEM = "lhydrosa · 1.5.0 · engus · WeaponName.fmg #123, WeaponInfo.fmg #123"
FULL = ITEM.replace("WeaponInfo", "WeaponCaption.fmg #123, WeaponInfo") + ", GoodsName.fmg #45, GoodsCaption.fmg #45"
NUMBERS = {"weight": 3.5, "requirements.strength": 12.0, "requirements.faith": 0.0}


def fact(zh: str, en: str, value: str, english: str) -> ModItemFact:
    return ModItemFact(label_zh=zh, label_en=en, value_zh=value, value_en=english)


def ref(guide: str, locator: str, revision: str) -> ModItemSource:
    return ModItemSource(url=f"https://www.nexusmods.com/eldenring/mods/{PACKS[guide][0]}?tab=files",
                         locator=locator, revision=revision)


def parameters(guide: str, row: str = ROW) -> ModItemSource:
    _, name, version = PACKS[guide]
    return ref(guide, row, f"{name} · {version} · Same-release equipment parameters")


def skill(locator: str = DEFAULT) -> ModItemSource:
    return ref(CLEVER, locator, "Clever's Moveset Modpack 26.2 · 2026-08-29 · engus")


def icon(guide: str, row: int = 123) -> ModItemSource:
    receipt = f"Native menu icon · EquipParamWeapon.csv / {row} → MENU_Knowledge_34"
    if guide == NIGHT:
        return ref(guide, "WeaponName.csv → " + receipt, "The Age of Night · 1.5.0 · local item identity and icon only")
    return ref(guide, receipt, "clever-guide 26.2 · local package")


def traits(guide: str, *sources: ModItemSource, kind: str = "weapon", facts: tuple = ()):
    version = PACKS[guide][2]
    item = ModItem(
        summary_zh="同版装备。", summary_en="Equipment from the same release.",
        facts=(*facts, fact("同版参数表", "Same-release parameters", version + " · 仅限能力需求与重量",
                           version + " · Requirements and weight only"),
               fact("能力需求", "Requirements", "力气 12 · 信仰 0", "Strength 12 · Faith 0"),
               fact("重量", "Weight", "3.5", "3.5")),
        sources=sources,
    )
    return mod_item_traits(f"er:{kind}:{guide}-guide-example", item)


SKILL = fact("原配战技", "Default skill", "试剑的原配战技为逆流（Undertow）。", "Trial Sword comes with Undertow.")
HISTORY = ModItemSource(
    url="https://www.nexusmods.com/eldenring/mods/1928?tab=description", locator="Weapon Locations",
    revision="Clever's Moveset Modpack 26.2 (2026-08-29)",
)


@pytest.mark.parametrize("layer", ["", "_dlc01", "_dlc02"])
def test_default_skill_may_share_the_parameter_row_and_one_matching_icon(layer):
    receipt = skill(DEFAULT.replace("Name ", "Name" + layer + " "))
    values = parameters(CLEVER, ROW.replace("WeaponName", "WeaponName" + layer))
    for sources in ((HISTORY, receipt, values), (values, HISTORY, icon(CLEVER), receipt), (receipt, values, icon(CLEVER))):
        assert traits(CLEVER, *sources, facts=(SKILL,)).numbers == NUMBERS
    caption = skill(receipt.locator + f" · WeaponCaption{layer} 123")
    assert traits(CLEVER, caption, icon(CLEVER), values, facts=(SKILL,)).numbers == NUMBERS
    assert not traits(CLEVER, receipt, icon(CLEVER), facts=(SKILL,)).numbers


@pytest.mark.parametrize(("before", "after"), [
    ("WeaponName 123", "WeaponName 124"), ("EquipParamWeapon 123", "EquipParamWeapon 124"),
    ("WeaponName", "WeaponName_dlc01"), ("WeaponName", "AccessoryName"),
    ("EquipParamWeapon", "EquipParamProtector"), ("EquipParamWeapon", "Parameter"),
    ("swordArtsParamId 56", "swordArtsParamId 57"), ("ArtsName 56", "ArtsName 57"),
    ("ArtsName", "ArtsName_dlc01"), ("ArtsName", "GoodsName"),
    ("56", "0"), ("56", "056"), ("56", "2147483648"), ("ArtsName 56", "ArtsName 56 · additional row"),
    ("ArtsName 56", "ArtsName 56 · WeaponCaption 124"),
    ("ArtsName 56", "ArtsName 56 · WeaponCaption_dlc01 123"),
])
def test_a_mismatched_weapon_skill_table_layer_or_row_is_not_an_icon_exception(before, after):
    forged = skill(DEFAULT.replace(before, after))
    assert not traits(CLEVER, forged, parameters(CLEVER), facts=(SKILL,)).numbers
    assert not traits(CLEVER, parameters(CLEVER), icon(CLEVER), forged, facts=(SKILL,)).numbers


@pytest.mark.parametrize("source", [
    skill().model_copy(update={"url": "https://www.nexusmods.com/eldenring/mods/11844?tab=files"}),
    skill().model_copy(update={"url": "https://www.nexusmods.com/eldenring/mods/1928?tab=logs"}),
    *(skill().model_copy(update={"revision": skill().revision.replace(part, wrong)}) for part, wrong in [
        ("engus", "zhocn"), ("26.2", "26.1"), ("2026-08-29", "2026-08-28"), ("2026-08-29", "2026-02-30"),
        ("Clever's", "Another"),
    ]),
])
def test_skill_must_be_bound_to_the_correct_project_release_and_language(source):
    assert not traits(CLEVER, HISTORY, parameters(CLEVER), source, facts=(SKILL,)).numbers


def test_no_shared_receipt_for_another_language_kind_or_guide_and_no_duplicate_bindings():
    row = parameters(CLEVER)
    assert not traits(CLEVER, parameters(CLEVER, ROW.replace("engus", "zhocn")), skill()).numbers
    assert not traits(CLEVER, row, skill(), kind="shield").numbers
    assert not traits(NIGHT, parameters(NIGHT), skill()).numbers
    assert not traits(CLEVER, row, skill(), skill(DEFAULT.replace("56", "57"))).numbers
    assert not traits(CLEVER, row, skill(), icon(CLEVER, 124)).numbers
    assert not traits(CLEVER, row, icon(CLEVER), icon(CLEVER, 124)).numbers
    assert not traits(CLEVER, row, skill(), facts=(SKILL, SKILL)).numbers
    wrong = SKILL.model_copy(update={"value_en": "Trial Sword comes with Afterglow."})
    assert not traits(CLEVER, row, skill(), facts=(wrong,)).numbers


def test_text_mentions_of_skill_ids_in_another_package_are_not_new_armor_or_weapon_receipts():
    note = ModItemSource(url="https://example.org/skills", revision="Editorial note", locator="swordArtsParamId")
    assert traits(NIGHT, parameters(NIGHT), note).numbers == NUMBERS
    assert not traits(CLEVER, parameters(CLEVER), note).numbers


def test_additional_menu_name_and_caption_cannot_contradict_a_default_skill_receipt():
    name = skill("WeaponName · 123 · English menu name")
    caption = skill("WeaponName and WeaponCaption · 123 · ArtsName and ArtsCaption · 56")
    sources = (parameters(CLEVER), skill(), icon(CLEVER))
    assert traits(CLEVER, *sources, name, caption).numbers == NUMBERS
    for wrong in (
        skill(name.locator.replace("123", "124")), skill(name.locator.replace("WeaponName", "WeaponName_dlc01")),
        skill(caption.locator.replace("56", "57")), skill(caption.locator.replace("123", "124")),
        name.model_copy(update={"url": item().url}),
        name.model_copy(update={"revision": name.revision.replace("engus", "zhocn")}),
    ):
        assert not traits(CLEVER, *sources, wrong).numbers


def item(locator: str = FULL) -> ModItemSource:
    return ref(NIGHT, locator, "The Age of Night · 1.5.0 · 2026-12-26")


VERSION = fact("资料版本", "Source version", "黑夜时代 1.3.2 / 1.5.0", "The Age of Night 1.3.2 / 1.5.0")
PATCH = ModItemSource(url="https://www.nexusmods.com/eldenring/mods/11844?tab=logs",
                      locator="lhydrosa · 1.3.2 · item change", revision="The Age of Night · 1.3.2 · 2026-12-26")
OLD = fact("早期日志称呼", "Earlier changelog wording", "大剑", "Greatsword")
TYPE = fact("武器类型", "Weapon type", "特大剑", "Colossal sword")


@pytest.mark.parametrize(("zh", "en", "code"), [
    ("大矛", "Greatspear", "28"), ("特大剑", "Colossal sword", "7"), ("大槌", "Great hammer", "23"),
    ("曲剑", "Curved sword", "9"), ("拳头", "Fists", "35"), ("钩爪", "Claws", "37"),
])
def test_native_weapon_info_vocabulary_requires_the_actual_item_reference(zh, en, code):
    category = fact("武器类型", "Weapon type", zh, en)
    fields = (VERSION, OLD, category)
    for record in (item(), item(ITEM)):
        projected = traits(NIGHT, PATCH, record, parameters(NIGHT), icon(NIGHT), facts=fields)
        assert projected.weapon_type == code and projected.numbers == NUMBERS
        assert traits(NIGHT, PATCH, record, facts=fields).weapon_type == code
    merely_dated = item().model_copy(update={"url": PATCH.url, "locator": "Version 1.5.0"})
    assert not traits(NIGHT, PATCH, merely_dated, parameters(NIGHT), facts=fields).weapon_type


@pytest.mark.parametrize("record", [
    item().model_copy(update={"url": skill().url}), item().model_copy(update={"url": PATCH.url}),
    item().model_copy(update={"revision": "The Age of Night · 1.5.0 · 2026-12-25"}),
    *(item(FULL.replace(before, after)) for before, after in [
        ("lhydrosa", "Another author"), ("1.5.0", "1.4.0"), ("engus", "zhocn"),
        ("WeaponName", "WeaponName_dlc01"), ("WeaponCaption.fmg #123", "WeaponCaption.fmg #124"),
        ("WeaponInfo.fmg #123", "WeaponInfo.fmg #124"), ("GoodsName.fmg #45", "GoodsName.fmg #46"),
        ("123", "124"), ("123", "0"), ("123", "2147483648"), ("WeaponInfo", "ProtectorInfo"),
        ("GoodsCaption.fmg #45", "GoodsCaption.fmg #45, extra"),
    ]),
])
def test_item_reference_is_not_a_blanket_exception_for_conflicting_sources(record):
    fields = (VERSION, TYPE)
    result = traits(NIGHT, PATCH, parameters(NIGHT), record, facts=fields)
    assert result.weapon_type is None and result.numbers == NUMBERS
    assert not traits(NIGHT, PATCH, icon(NIGHT), record, facts=fields).weapon_type


def test_native_row_does_not_overrule_independent_version_or_category_conflicts():
    facts = (VERSION, TYPE)
    assert not traits(NIGHT, PATCH, item(), item(ITEM), facts=facts).weapon_type
    assert not traits(NIGHT, item(), facts=facts).weapon_type
    wrong = fact("武器类型", "Weapon type", "大剑", "Greatsword")
    assert not traits(NIGHT, PATCH, item(), facts=(*facts, wrong)).weapon_type
    assert not traits(NIGHT, PATCH, item(), parameters(NIGHT, ROW.replace("engus", "zhocn")),
                      facts=facts).weapon_type
    assert not traits(NIGHT, PATCH, item(), parameters(NIGHT, ROW.replace("WeaponName", "WeaponName_dlc01")),
                      facts=facts).weapon_type
    assert not traits(NIGHT, PATCH, item(), PATCH.model_copy(update={"revision": "The Age of Night · 1.3.2 · other"}),
                      facts=facts).weapon_type
