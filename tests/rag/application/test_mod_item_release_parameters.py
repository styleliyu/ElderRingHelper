"""Same-release parameter facts must be bound to a specific release, table, and approved field."""
from __future__ import annotations

import pytest

from elden_rag.application.mod_item_traits import ModItemTraits, mod_item_traits
from elden_rag.domain.mod_items import ModItem, ModItemFact, ModItemSource


pytestmark = pytest.mark.synthetic_contract
_RELEASES = {
    "clever": ("Clever’s Moveset Modpack", "26.2", "1928"),
    "age-of-night": ("The Age of Night", "1.5.0", "11844"),
    "graceborne": ("Graceborne", "0.2.7.5", "5207"),
}
_WEAPON = "EquipParamWeapon · row 11 · iconId 101 · WeaponName_dlc01 · engus · row 11"
_ARMOR = "EquipParamProtector · row 21 · iconIdM/iconIdF 201 · ProtectorName · zhocn · row 21"
_TALISMAN = "EquipParamAccessory · row 31 · iconId 301 · AccessoryName_dlc02 · engus · row 31"


def _fact(zh, en, left, right):
    return ModItemFact(label_zh=zh, label_en=en, value_zh=left, value_en=right)


def _source(guide="graceborne", locator=_WEAPON):
    title, version, project = _RELEASES[guide]
    return ModItemSource(
        url=f"https://www.nexusmods.com/eldenring/mods/{project}?tab=files",
        revision=f"{title} · {version} · Same-release equipment parameters", locator=locator,
    )


def _icon(guide, table="Weapon", row=11, texture=101, suffix="_dlc01"):
    title, version, _ = _RELEASES[guide]
    locator = f"Native menu icon · EquipParam{table}.csv / {row} → MENU_Knowledge_{texture}"
    revision = f"{guide}-guide {version} · local package"
    if guide == "age-of-night":
        revision = f"{title} · {version} · local item identity and icon only"
        locator = f"{table}Name{suffix}.csv → {locator}"
    return ModItemSource(url=_source(guide).url, revision=revision, locator=locator)


def _atlas(guide):
    title, version, _ = _RELEASES[guide]
    name = title if guide == "age-of-night" else f"{guide}-guide"
    return ModItemSource(
        url=_source(guide).url, revision=f"{name} · {version} · local item identity and icon only",
        locator="Native menu atlas · 01_common · WeaponName_dlc01.csv → EquipParamWeapon.csv / 11 → "
                "SB_Icon_12_A.layout.xml + SB_Icon_12_A.dds → MENU_ItemIcon_00101.png · x=2, y=1, 8×6 px",
    )


def _marker(guide="graceborne", scope="both"):
    version = _RELEASES[guide][1]
    zh, en = {
        "both": ("能力需求与重量", "Requirements and weight"),
        "weight": ("重量", "Weight"),
        "req": ("能力需求", "Requirements"),
    }[scope]
    return _fact("同版参数表", "Same-release parameters", f"{version} · 仅限{zh}", f"{version} · {en} only")


_REQ = _fact("能力需求", "Requirements", "力气 14 · 灵巧 16 · 信仰 0", "Strength 14 · Dexterity 16 · Faith 0")
_WEIGHT = _fact("重量", "Weight", "2.5", "2.5")
_HISTORY = ModItemSource(url="https://example.org/chapter", revision="v1", locator="Old guide")
_EXPECTED = {"requirements.strength": 14.0, "requirements.dexterity": 16.0, "requirements.faith": 0.0}


def _traits(*facts, guide="graceborne", kind="weapon", slug="sample", sources=None):
    card = ModItem(
        summary_zh="旧攻略没有提供具体数值。", summary_en="The old guide has no numbers.",
        facts=facts, sources=sources or (_HISTORY, _source(guide)),
    )
    return mod_item_traits(f"er:{kind}:{guide}-guide-{slug}", card)


@pytest.mark.parametrize("guide", _RELEASES)
@pytest.mark.parametrize("kind", ["weapon", "shield"])
def test_approved_sparse_fields_have_real_zero_and_no_implied_values(guide, kind):
    result = _traits(_marker(guide), _REQ, _WEIGHT, guide=guide, kind=kind)
    assert result == ModItemTraits(numbers={**_EXPECTED, "weight": 2.5})
    assert all(type(value) is float for value in result.numbers.values())
    assert _traits(_marker(guide, "weight"), _REQ, _WEIGHT, guide=guide, kind=kind).numbers == {"weight": 2.5}
    assert _traits(_marker(guide, "req"), _REQ, _WEIGHT, guide=guide, kind=kind).numbers == _EXPECTED
    all_stats = _fact("能力需求", "Requirements", "力气 0 · 灵巧 2 · 智力 3 · 信仰 4 · 感应 99",
                      "Strength 0 · Dexterity 2 · Intelligence 3 · Faith 4 · Arcane 99")
    assert _traits(_marker(guide, "req"), all_stats, guide=guide, kind=kind).numbers == {
        "requirements.strength": 0, "requirements.dexterity": 2, "requirements.intelligence": 3,
        "requirements.faith": 4, "requirements.arcane": 99,
    }


@pytest.mark.parametrize("guide", _RELEASES)
@pytest.mark.parametrize(("kind", "locator"), [("armor", _ARMOR), ("talisman", _TALISMAN)])
def test_armor_and_talismans_can_receive_only_weight(guide, kind, locator):
    args = dict(guide=guide, kind=kind, sources=(_source(guide, locator),))
    zero = _fact("重量", "Weight", "0", "0")
    assert _traits(_marker(guide, "weight"), zero, **args).numbers == {"weight": 0.0}
    assert not _traits(_marker(guide), _REQ, _WEIGHT, **args).numbers


@pytest.mark.parametrize("guide", _RELEASES)
def test_parameter_rows_without_matching_markers_and_sources_cannot_upgrade_an_existing_guide(guide):
    assert not _traits(_REQ, _WEIGHT, guide=guide).numbers
    assert not _traits(_marker(guide), _REQ, _WEIGHT, guide=guide, sources=(_HISTORY,)).numbers
    assert not _traits(_REQ, _WEIGHT, _marker(guide), guide=guide).numbers
    assert not _traits(_marker(guide), _REQ, _WEIGHT, _marker(guide), guide=guide).numbers
    assert not _traits(_marker(guide), _REQ, _WEIGHT, slug="malformed:slug", guide=guide).numbers
    for foreign in _RELEASES.keys() - {guide}:
        assert not _traits(_marker(foreign), _REQ, _WEIGHT, guide=guide).numbers
        assert not _traits(_marker(guide), _REQ, _WEIGHT, guide=guide, sources=(_source(foreign),)).numbers


@pytest.mark.parametrize("guide", ["reforged", "onimusha", "golden-age", "erte", "other"])
def test_other_collections_cannot_consume_the_imported_equipment_contract(guide):
    assert not _traits(_marker(), _REQ, _WEIGHT, guide=guide, sources=(_source(),)).numbers


@pytest.mark.parametrize("field,value", [
    ("label_en", "Equipment"), ("label_zh", "版本"),
    ("value_zh", "0.2.7.4 · 仅限能力需求与重量"), ("value_en", "0.2.7.5 · Weight only"),
    ("value_zh", "0.2.7.5 · 可用全部数值"), ("value_en", "0.2.7.5 · Requirements and weight"),
])
def test_scope_must_be_explicit_and_match_in_both_languages(field, value):
    bad = _marker().model_copy(update={field: value})
    assert not _traits(bad, _REQ, _WEIGHT).numbers


@pytest.mark.parametrize("change", [
    {"revision": "Graceborne · 0.2.7.4 · Same-release equipment parameters"},
    {"revision": "Other · 0.2.7.5 · Same-release equipment parameters"},
    {"url": "https://www.nexusmods.com/eldenring/mods/5207?tab=posts"},
    {"url": "https://www.nexusmods.com/eldenring/mods/1928?tab=files"},
    {"locator": _WEAPON.replace("row 11", "row 12", 1)},
    {"locator": _WEAPON.replace("row 11", "row 0")},
    {"locator": _WEAPON.replace("row 11", "row 2147483648")},
    {"locator": _WEAPON.replace("iconId 101", "iconId 65535")},
    {"locator": _WEAPON.replace("iconId 101", "iconId 0")},
    {"locator": _WEAPON.replace("WeaponName", "AccessoryName")},
    {"locator": _WEAPON.replace("engus", "other")}, {"locator": _WEAPON.replace("_dlc01", "_dlc03")},
    {"locator": _WEAPON + " · row 11"},
])
def test_unbound_or_wrong_edition_source_never_contributes_values(change):
    invalid = _source().model_copy(update=change)
    assert not _traits(_marker(), _REQ, _WEIGHT, sources=(_HISTORY, invalid)).numbers
    assert not _traits(_marker(), _REQ, _WEIGHT, sources=(_source(), invalid)).numbers


@pytest.mark.parametrize(("kind", "locator"), [
    ("armor", _WEAPON), ("armor", _ARMOR.replace("iconIdM/iconIdF", "iconIdM")),
    ("armor", _ARMOR.replace("iconIdM/iconIdF", "iconIdF")), ("weapon", _ARMOR),
    ("talisman", _WEAPON), ("shield", _TALISMAN), ("class", _WEAPON), ("item", _TALISMAN),
    ("ammo", _WEAPON), ("skill", _WEAPON), ("sorcery", _WEAPON), ("armor_set", _ARMOR),
])
def test_table_is_limited_to_its_approved_entity_types(kind, locator):
    assert not _traits(_marker(scope="weight"), _WEIGHT, kind=kind, sources=(_source(locator=locator),)).numbers


def test_whole_armor_sets_never_receive_a_slot_or_a_weight_from_one_piece():
    args = dict(kind="armor", sources=(_source(locator=_ARMOR),))
    facts = (_marker(scope="weight"), _WEIGHT)
    assert not _traits(*facts, slug="armor-set", **args).numbers
    assert not _traits(_fact("套装部位", "Pieces", "头、手", "Head, hands"), *facts, **args).numbers
    assert _traits(_fact("部位", "Slot", "头部防具。", "Head armor."), *facts, **args) == ModItemTraits(
        armor_slot="head", numbers={"weight": 2.5},
    )


@pytest.mark.parametrize("zh,en", [
    ("力气 12 · 信仰 7", "Strength 12 · Faith 8"),
    ("力气 12 · 信仰 7", "Strength 12"), ("力气 12", "Str 12"),
    ("力气 12 · 力气 12", "Strength 12 · Strength 12"),
    ("感应 5 · 力气 10", "Arcane 5 · Strength 10"), ("灵巧 10", "Strength 10"),
    ("力气 -1", "Strength -1"), ("力气 100", "Strength 100"), ("力气 2.5", "Strength 2.5"),
    ("力气 12 · 未记录", "Strength 12 · Unknown"),
])
def test_invalid_attribute_group_does_not_lend_individual_numbers_or_invalidate_weight(zh, en):
    req = _fact("能力需求", "Requirements", zh, en)
    assert _traits(_marker(), req, _WEIGHT).numbers == {"weight": 2.5}


@pytest.mark.parametrize("zh,en", [
    ("2.5", "2.6"), ("-1", "-1"), ("NaN", "NaN"), ("7kg", "7kg"), ("1e2", "1e2"),
    ("7 / 8", "7 / 8"), ("9" * 700, "9" * 700),
])
def test_invalid_weight_preserves_independently_approved_requirements(zh, en):
    assert _traits(_marker(), _REQ, _fact("重量", "Weight", zh, en)).numbers == _EXPECTED


def test_distinct_or_repeated_rows_are_never_joined_across_reviews():
    assert _traits(_marker(), _REQ, _WEIGHT, _WEIGHT).numbers == _EXPECTED
    assert _traits(_marker(), _REQ, _WEIGHT, _fact("能力需求", "Requirements", "智力 6", "Intelligence 6")).numbers == {
        "weight": 2.5,
    }
    assert _traits(_marker(), _REQ, _WEIGHT, _fact("重量", "Cost", "3", "3")).numbers == _EXPECTED


def test_previous_requirements_remain_scoped_to_the_historical_guide():
    version = _fact("版本", "Version", "Alpha 0.2", "Alpha 0.2")
    old = _fact("要求", "Requirements", "力气 9（Alpha 0.2）", "9 Strength (Alpha 0.2)")
    assert _traits(version, old, _marker(scope="weight"), _WEIGHT).numbers == {
        "requirements.strength": 9, "weight": 2.5,
    }
    assert _traits(version, old, _marker(), _REQ, _WEIGHT).numbers == {"weight": 2.5}
    assert _traits(version, _marker(), old, _WEIGHT).numbers == {"weight": 2.5}
    assert not _traits(_REQ, _WEIGHT, sources=(_HISTORY,)).numbers


def test_night_patch_citations_are_checked_independently_of_the_new_table():
    patch = _fact("资料版本", "Source version", "黑夜时代 1.3.2", "The Age of Night 1.3.2")
    family = _fact("武器类型", "Weapon type", "曲剑", "Curved Sword")
    guide = "age-of-night"
    original = _HISTORY.model_copy(update={"revision": "The Age of Night · 1.3.2 · 2026-12-26"})
    facts = (patch, family, _marker(guide, "weight"), _WEIGHT)
    assert _traits(*facts, guide=guide, sources=(original, _source(guide))) == ModItemTraits(
        weapon_type="9", numbers={"weight": 2.5},
    )
    assert _traits(*facts, guide=guide, sources=(_HISTORY, _source(guide))) == ModItemTraits(
        numbers={"weight": 2.5},
    )
    assert _traits(*facts, guide=guide, sources=(original, _icon(guide), _source(guide))) == ModItemTraits(
        weapon_type="9", numbers={"weight": 2.5},
    )
    assert _traits(patch, family, guide=guide, sources=(original, _icon(guide))) == ModItemTraits(weapon_type="9")
    assert _traits(*facts, guide=guide, sources=(original, _atlas(guide), _source(guide))) == ModItemTraits(
        weapon_type="9", numbers={"weight": 2.5},
    )
    assert _traits(*facts, guide=guide, sources=(_icon(guide), _source(guide))) == ModItemTraits(
        numbers={"weight": 2.5},
    )


@pytest.mark.parametrize("guide", _RELEASES)
@pytest.mark.parametrize(("kind", "table", "row", "texture", "suffix", "locator"), [
    ("weapon", "Weapon", 11, 101, "_dlc01", _WEAPON),
    ("shield", "Weapon", 11, 101, "_dlc01", _WEAPON),
    ("armor", "Protector", 21, 201, "", _ARMOR),
    ("talisman", "Accessory", 31, 301, "_dlc02", _TALISMAN),
])
def test_verified_icon_and_parameter_receipts_may_share_one_row_in_either_order(
    guide, kind, table, row, texture, suffix, locator,
):
    image = _icon(guide, table, row, texture, suffix)
    parameters = _source(guide, locator)
    args = dict(guide=guide, kind=kind)
    facts = (_marker(guide, "weight"), _WEIGHT)
    for sources in ((_HISTORY, image, parameters), (_HISTORY, parameters, image)):
        assert _traits(*facts, **args, sources=sources).numbers == {"weight": 2.5}
    assert not _traits(*facts, **args, sources=(_HISTORY, image)).numbers


@pytest.mark.parametrize("guide", _RELEASES)
def test_an_unrelated_native_image_is_not_an_exception_to_the_conflict_checks(guide):
    image = _icon(guide)
    wrong_prefix = (
        image.locator.split(" → ", 1)[1] if guide == "age-of-night"
        else "WeaponName_dlc01.csv → " + image.locator
    )
    forged = [
        _icon(guide, row=12), _icon(guide, texture=102), _icon(guide, table="Protector"),
        image.model_copy(update={"url": image.url.replace("files", "posts")}),
        image.model_copy(update={"revision": image.revision + " and parameters"}),
        image.model_copy(update={"revision": image.revision.replace(_RELEASES[guide][1], "0.0")}),
        image.model_copy(update={"locator": wrong_prefix}),
        image.model_copy(update={"locator": image.locator + " · extra row"}),
        image.model_copy(update={"locator": "unrecognized local receipt"}),
        image.model_copy(update={"locator": image.locator.replace("EquipParamWeapon", "OtherTable")}),
        _source(guide, _WEAPON.replace("engus", "zhocn")),
        *(_icon(other) for other in _RELEASES if other != guide),
    ]
    if guide == "age-of-night":
        forged.extend((_icon(guide, suffix=""), _icon(guide, suffix="_dlc02")))
    for extra in forged:
        for sources in ((_source(guide), extra), (_source(guide), image, extra)):
            result = _traits(_marker(guide), _REQ, _WEIGHT, guide=guide, sources=sources)
            assert not result.numbers, (guide, extra.locator)


@pytest.mark.parametrize("guide", _RELEASES)
def test_reviewed_menu_atlas_is_an_image_only_and_must_match_the_approved_parameter_row(guide):
    atlas, parameters = _atlas(guide), _source(guide)
    facts = (_marker(guide), _REQ, _WEIGHT)
    assert not _traits(*facts, guide=guide, sources=(_HISTORY, atlas)).numbers
    variants = [atlas, atlas.model_copy(update={
        "locator": atlas.locator.replace(".layout.xml", ".layout").replace(".dds", ".png"),
    })]
    for image in variants:
        assert _traits(*facts, guide=guide, sources=(_HISTORY, parameters, image)).numbers == {
            **_EXPECTED, "weight": 2.5,
        }
    assert not _traits(*facts, guide=guide, sources=(parameters, atlas, _icon(guide))).numbers
    for field, wrong in [("url", atlas.url.replace("files", "posts")),
                         ("revision", atlas.revision.replace(_RELEASES[guide][1], "0.0"))]:
        forged = atlas.model_copy(update={field: wrong})
        assert not _traits(*facts, guide=guide, sources=(parameters, forged)).numbers


@pytest.mark.parametrize(("old", "new"), [
    ("01_common", "02_common"), ("WeaponName_dlc01", "WeaponName"), ("WeaponName", "ProtectorName"),
    ("EquipParamWeapon", "EquipParamProtector"), (" / 11 ", " / 12 "), ("00101", "00102"),
    ("00101", "101"), ("SB_Icon_12_A.dds", "SB_Icon_12_B.dds"), (".layout.xml", ".xml"),
    ("x=2", "x=-1"), ("8×6", "0×6"), ("8×6", "4096×4096"), ("y=1", "y=1000000"),
    ("8×6 px", "8×6 px · altered"),
])
def test_malformed_or_conflicting_atlas_receipts_are_not_ignored(old, new):
    image = _atlas("age-of-night")
    bad = image.model_copy(update={"locator": image.locator.replace(old, new)})
    assert not _traits(_marker("age-of-night"), _REQ, _WEIGHT, guide="age-of-night",
                       sources=(_source("age-of-night"), bad)).numbers
