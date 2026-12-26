from dataclasses import FrozenInstanceError

import pytest

from elden_rag.application.catalog_conditions import STAT_FIELDS
from elden_rag.application.mod_item_traits import ModItemTraits, mod_item_traits
from elden_rag.domain.mod_items import ModItem, ModItemFact, ModItemSource


def _traits(entity_id: str, *facts: tuple[str, str, str, str]) -> ModItemTraits:
    item = ModItem(
        summary_zh="大剑，重量 19，消耗专注值 20。",
        summary_en="Greatsword. Weight 19. FP cost 20.",
        facts=tuple(
            ModItemFact(label_zh=zh, label_en=en, value_zh=z, value_en=e)
            for zh, en, z, e in facts
        ),
        sources=(ModItemSource(url="https://example.org/item", revision="v1", locator="Table"),),
    )
    return mod_item_traits(entity_id, item)


def test_reforged_weapon_preserves_native_fp_and_sparse_requirements():
    traits = _traits(
        "er:weapon:reforged-guide-sample",
        ("武器类型", "Armament type", "刺剑 · 双系触媒", "Thrusting Sword · Weapon catalyst"),
        ("能力需求", "Requirements", "力气 15 · 灵巧 15 · 智力 20", "Str 15 · Dex 15 · Int 20"),
        ("能力补正", "Scaling", "信仰 C", "Fai C"),
        ("重量", "Weight", "6.50", "6.5"),
        ("战技消耗 FP", "Skill FP cost", "280", "280"),
    )
    assert traits == ModItemTraits("15", None, {
        "requirements.strength": 15.0,
        "requirements.dexterity": 15.0,
        "requirements.intelligence": 20.0,
        "weight": 6.5,
        "fp_cost": 280.0,
    })
    assert set(traits.numbers).issubset(STAT_FIELDS)
    assert all(type(v) is float for v in traits.numbers.values())
    with pytest.raises(FrozenInstanceError):
        traits.weapon_type = "59"


@pytest.mark.parametrize(("kind", "fact", "expected"), [
    ("shield", ("武器类型", "Type", "大盾", "Greatshield"), "69"),
    ("shield", ("武器类型", "Armament type", "中盾", "Medium Shield"), "67"),
    ("weapon", ("武器类型", "Armament type", "双系触媒", "Dual Catalyst"), "59"),
    ("weapon", ("武器类型", "Type", "爪", "Claws"), "37"),
    ("weapon", ("武器类型", "Armament type", "枪 · 祷告触媒", "Spear · Weapon catalyst"), "25"),
    ("shield", ("武器类型", "Type", "短剑", "Dagger"), None),
    ("weapon", ("武器类型", "Type", "大盾", "Greatshield"), None),
    ("weapon", ("武器类型", "Type", "大剑", "Colossal Sword"), None),
    ("weapon", ("武器类型", "Forms", "大剑", "Greatsword"), None),
    ("class", ("武器类型", "Type", "刀", "Katana"), None),
])
def test_category_needs_agreeing_kind_label_and_values(kind, fact, expected):
    assert _traits(f"er:{kind}:onimusha-guide-entry", fact).weapon_type == expected


@pytest.mark.parametrize(("kind", "zh", "en", "code"), [
    ("shield", "突刺盾", "Thrusting Shields", "90"), ("weapon", "大锤", "Great Hammers", "23"),
    ("weapon", "大斧", "Greataxes", "19"), ("weapon", "格斗术", "Hand-to-Hand", "88"),
    ("weapon", "刺剑", "Heavy Thrusting Swords", None), ("weapon", "斧", "Axes / Daggers", None),
])
def test_reforged_fated_table_has_plural_categories_but_no_attribute_requirements(kind, zh, en, code):
    actual = _traits(
        f"er:{kind}:reforged-guide-fated", ("武器类型", "Armament type", zh, en),
        ("宿命补正", "Fated scaling", "力气 D- · 灵巧 D", "Strength D- · Dexterity D"),
    )
    assert actual == ModItemTraits(weapon_type=code)


@pytest.mark.parametrize(("kind", "label", "expected"), [
    ("spirit_ash", ("召唤消耗 FP", "Summon FP"), 500.0),
    ("skill", ("消耗 FP", "FP cost"), 500.0),
    ("weapon", ("战技消耗 FP", "Skill FP cost"), 500.0),
    ("sorcery", ("消耗 FP", "FP cost"), 500.0),
    ("incantation", ("消耗 FP", "FP cost"), 500.0),
    ("spirit_ash", ("激怒消耗 FP", "Spirit Fury FP"), None),
    ("skill", ("起手专注值", "Opening FP cost"), None),
    ("skill", ("命中时消耗", "FP on hit"), None),
    ("weapon", ("消耗 FP", "Summon FP"), None),
    ("class", ("消耗 FP", "FP cost"), None),
])
def test_fp_source_and_kind_must_match(kind, label, expected):
    actual = _traits(f"er:{kind}:reforged-guide-example", (*label, "500", "500"))
    assert actual.numbers == ({"fp_cost": expected} if expected is not None else {})


@pytest.mark.parametrize("cost", [
    "6 - 6", "220 ( - 220)", "(340 340)", "100 (+60)", "12 / 20", "-1", "10.5",
    "10 +", "12 FP", "N/A", "—", "NaN", "1e2", "9" * 700,
])
def test_non_scalar_or_ambiguous_fp_is_omitted(cost):
    actual = _traits("er:skill:onimusha-guide-example", ("消耗专注值", "FP cost", cost, cost))
    assert actual == ModItemTraits()


def test_disagreement_and_repeated_facts_cannot_override_other_values():
    traits = _traits(
        "er:weapon:reforged-guide-dual",
        ("武器类型", "Armament type", "大剑", "Greatsword"),
        ("武器类型", "Armament type", "短剑", "Dagger"),
        ("能力需求", "Requirements", "灵巧 12 · 信仰 20 · 感应 18", "Dex 13 · Fai 20 · Arc 18"),
        ("能力需求", "Requirements", "感应 16", "Arc 16"),
        ("重量", "Weight", "7.5", "7.6"),
        ("战技消耗 FP", "Skill FP cost", "310", "310"),
        ("战技消耗 FP", "Skill FP cost", "310", "310"),
    )
    assert traits == ModItemTraits(numbers={"requirements.faith": 20.0, "fp_cost": 310.0})


def test_zero_requires_explicit_agreement_and_cost_has_no_fallback():
    assert _traits("er:talisman:onimusha-guide-a", ("重量", "Weight", "0", "0.0")).numbers == {"weight": 0.0}
    assert _traits("er:skill:onimusha-guide-a", ("消耗专注值", "FP cost", "0", "0")).numbers == {"fp_cost": 0.0}
    assert _traits("er:weapon:onimusha-guide-greatsword") == ModItemTraits()
    assert _traits("er:weapon:other", ("重量", "Weight", "10", "10")) == ModItemTraits()


@pytest.mark.parametrize(("zh", "en", "slot"), [
    ("头部", "Head", "head"), ("身体", "Chest", "body"),
    ("手部", "Arms", "arms"), ("腿部", "Legs", "legs"), ("手部", "Head", None),
])
def test_single_piece_slots_use_the_bilingual_fact_even_if_name_suggests_another_slot(zh, en, slot):
    assert _traits(
        "er:armor:onimusha-guide-ogre-gauntlet",
        ("装备部位", "Slot", zh, en), ("单件重量", "Weight", "1.5", "1.5"),
    ) == ModItemTraits(armor_slot=slot, numbers={"weight": 1.5})
    assert _traits(
        "er:armor:reforged-guide-sample", ("防具部位", "Armor slot", zh, en),
    ).armor_slot == slot


@pytest.mark.parametrize(("slug", "zh", "en", "slot"), [
    ("gloves", "遗民套装的手部防具。", "Hand armor from the Forsaken Set.", "arms"),
    ("vest", "遗民套装的上身防具。", "Chest armor from the Forsaken Set.", "body"),
    ("mask", "头部防具，张开的兽口朝前。", "Head armor with an open maw facing forward.", "head"),
    ("mask", "在头部装备栏查找 Beastkiller Mask。", "Look for Beastkiller Mask in the head slot.", "head"),
    ("trousers", "猎人长裤占用腿部装备栏。", "Hunter Trousers occupy the leg slot.", "legs"),
    ("mask", "头部防具。", "Hand armor.", None),
    ("set", "腿部可单独更换。", "The trousers occupy the leg slot.", None),
    ("hero-set", "头部防具。", "Head armor.", None),
    ("multi", "手部防具，或头部。", "Hand armor or head armor.", None),
    ("multi", "手部防具。", "Hand armor. Can also be worn on the head.", None),
])
def test_graceborne_only_explicit_individual_slots(slug, zh, en, slot):
    actual = _traits(f"er:armor:graceborne-guide-{slug}", ("部位", "Slot", zh, en))
    assert actual.armor_slot == slot


def test_graceborne_versioned_requirements_require_matching_edition():
    reqs = ("要求", "Requirements", "力气 14、灵巧 16（Alpha 0.2）", "14 Strength, 16 Dexterity (Alpha 0.2)")
    entity = "er:weapon:graceborne-guide-adams-arsenal"
    assert _traits(entity, reqs, ("版本", "Version", "Alpha 0.2", "Alpha 0.2")).numbers == {
        "requirements.strength": 14.0, "requirements.dexterity": 16.0,
    }
    assert not _traits(entity, reqs, ("版本", "Version", "Alpha 0.2", "Alpha 0.2.3")).numbers
    assert not _traits(entity, reqs).numbers
    assert _traits(entity, ("要求", "Requirements", "信仰 1。", "1 Faith.")).numbers == {"requirements.faith": 1.0}


def test_clever_current_inventory_category_is_distinct_from_old_category_and_moveset():
    current = ("适用版本", "Version", "整包 26.2 收录，动作参考作者独立版 v1.03", "Pack 26.2 roster, moves from standalone")
    bow = ("背包分类", "Inventory", "弓", "Bow")
    entity = "er:weapon:clever-guide-heaven-splitter"
    assert _traits(entity, current, bow).weapon_type == "51"
    assert _traits(entity, ("适用版本", "Version", "整包 23.0 收录", "Pack 23.0 roster"), bow) == ModItemTraits()
    assert _traits(entity, bow) == ModItemTraits()
    assert _traits(entity, current, ("旧攻略分类", "Old weapon category", "格斗术", "Martial Arts")) == ModItemTraits()
    assert _traits("er:class:clever-guide-samurai", current, bow) == ModItemTraits()
    form = (
        "辨认形态", "Identify the form", "御火术在整包属于格斗术。想切到刀法需另找火之神。",
        "Firebending belongs to Hand-to-Hand in the pack. For a katana form, use Hinokami.",
    )
    assert _traits("er:weapon:clever-guide-firebending", current, form).weapon_type == "88"
    assert _traits("er:weapon:clever-guide-hinokami", current, form) == ModItemTraits()
