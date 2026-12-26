from __future__ import annotations

import pytest

from elden_rag.application.guide_topics import guide_topics
from elden_rag.application.mod_upgrade import verified_attack_row
from elden_rag.domain.mod_items import ModItem, ModItemFact, ModItemSource


def _fact(zh: str, en: str, left: str = "示例", right: str = "Example") -> ModItemFact:
    return ModItemFact(label_zh=zh, label_en=en, value_zh=left, value_en=right)


def _card(*facts: ModItemFact) -> ModItem:
    return ModItem(
        summary_zh="战场参照、打法、形态、操作、限量商品、原版替换位置和攻击力 +10。",
        summary_en="Encounter reference, controls, forms, stock, replacement and attack +10.",
        facts=facts,
        sources=(ModItemSource(url="https://example.org/controls", revision="Combat", locator="Forms"),),
    )


def _topics(guide: str, kind: str, *facts: ModItemFact, slug: str = "mist") -> frozenset[str]:
    dataset = f"{guide}-guide"
    return guide_topics(dataset, f"er:{kind}:{dataset}-{slug}", _card(*facts))


_VERSION = _fact("商店版本", "Inventory version", "重铸 2.3.4.1 商店清单。", "Reforged 2.3.4.1 shop inventory.")
_STOCK = _fact("限量商品 1", "Limited stock 1", "箭 ×2（单价 10 卢恩）", "Arrow ×2 (10 runes each)")
_SLOT = _fact("原版替换位置", "Replaces in base game", "云纹剑", "Cloud Sword")
_LEVEL = _fact("攻击力 +5", "Attack +5", "物理 102 · 雷 73", "Physical 102 · Lightning 73")
_FIRST = _fact("初阶攻击力 +5", "Lv1 attack +5", "物理 80", "Physical 80")


@pytest.mark.parametrize("eid", [
    "er:weapon:graceborne-guide-mist", "er:weapon:clever-guide", "er:weapon:clever-guide-",
    "er:weapon:clever-guide--mist", "er:weapon:clever-guide-mist:extra", "er:weapon:clever-guide-mist ",
    "er:weapon:clever-guide-../mist", "other:weapon:clever-guide-mist", "er:weapon:clever-mist",
])
def test_requires_identity_in_this_guide(eid):
    assert not guide_topics("clever-guide", eid, _card(_fact("操作", "Input")))


@pytest.mark.parametrize("guide,kind", [
    ("reforged", "npc"), ("onimusha", "weapon"), ("clever", "skill"), ("graceborne", "boss"),
    ("golden-age", "boss"), ("age-of-night", "boss"), ("erte", "weapon"), ("unknown", "weapon"),
])
def test_no_topics_from_summary_source_or_fact_body(guide, kind):
    result = _topics(guide, kind, _fact("说明", "Description", "连招、战场参照和战斗提示", "Controls and combos"))
    assert result == frozenset()
    assert isinstance(result, frozenset)


@pytest.mark.parametrize("heading", [
    ("限量商品", "Limited stock"), ("限量商品 5", "Limited stock 5"),
    ("不限量商品", "Unlimited stock"), ("不限量商品 2", "Unlimited stock 2"),
])
def test_shop_requires_released_inventory_on_a_reforged_npc(heading):
    stock = _fact(*heading, "示例商品", "Example item")
    assert _topics("reforged", "npc", stock, _VERSION) == {"shop_stock"}
    assert not _topics("reforged", "item", stock, _VERSION)
    assert not _topics("clever", "npc", stock, _VERSION)
    assert not _topics("reforged", "npc", stock)


@pytest.mark.parametrize("rows", [
    (_VERSION,), (_VERSION, _fact("供货誓约", "Supply Pledge")),
    (_VERSION, _fact("限量商品", "Unlimited stock")), (_VERSION, _fact("不限量商品 1", "Unlimited stock 2")),
    (_VERSION, _fact("限量商品 0", "Limited stock 0")), (_VERSION, _fact("限量商品", "Limited stock 1")),
    (_VERSION, _fact("通用商品", "Shared stock")), (_VERSION, _STOCK, _VERSION),
    (_STOCK, _fact("商店版本", "Version", _VERSION.value_zh, _VERSION.value_en)),
    (_STOCK, _fact("商店版本", "Inventory version", _VERSION.value_zh, "Reforged 2.3.11.4 shop inventory.")),
])
def test_shop_rejects_mismatched_stock_and_versions(rows):
    assert not _topics("reforged", "npc", *rows)


def test_weapon_can_have_independent_upgrade_and_replacement_topics():
    result = _topics("onimusha", "weapon", _SLOT, _LEVEL)
    assert result == frozenset({"upgrade_attack", "replacement_slot"})
    assert isinstance(result, frozenset)
    assert _topics("onimusha", "shield", _SLOT, _LEVEL) == result
    assert _topics("onimusha", "talisman", _SLOT, _LEVEL) == {"replacement_slot"}
    assert not _topics("reforged", "weapon", _SLOT, _LEVEL)
    assert not _topics("onimusha", "armor", _SLOT, _LEVEL)


def test_upgrade_rows_need_agreeing_damage_types_and_stage():
    other = _fact("强化后攻击力 +10", "Attack +10", "物理 168 · 火 0", "Fire 0 · Physical 168")
    assert _topics("onimusha", "weapon", other, slug="mist-max") == {"upgrade_attack"}
    assert _topics("onimusha", "weapon", _FIRST) == {"upgrade_attack"}
    assert not _topics("onimusha", "weapon", _FIRST, slug="mist-2")
    assert not _topics("onimusha", "shield", _FIRST)
    assert _topics("onimusha", "weapon", _LEVEL, _LEVEL, other) == {"upgrade_attack"}


def test_aggregate_zero_is_displayable_without_inventing_a_per_type_breakdown():
    zero = _fact("攻击力 +25", "Attack +25", "全属性 0", "All types 0")
    assert _topics("onimusha", "weapon", zero) == {"upgrade_attack"}
    assert verified_attack_row(_card(zero), "25", {"physical"}, title="Mist", explicit_first=False) is None
    assert not _topics("onimusha", "weapon", zero, zero)
    assert not _topics("onimusha", "weapon", zero, _fact("攻击力 +25", "Attack +25", "火 1", "Fire 1"))
    assert not _topics("onimusha", "weapon", _fact("攻击力 +25", "Attack +25", "全属性 0", "Physical 0"))
    assert not _topics("onimusha", "weapon", _fact("攻击力 +25", "Attack +25", "全属性 1", "All types 1"))


@pytest.mark.parametrize("rows", [
    (_LEVEL, _LEVEL), (_LEVEL, _FIRST), (_fact("基础攻击力", "Base attack", "物理 100", "Physical 100"),),
    (_fact("强化", "Upgrade", "锻造石 +25", "Smithing Stones +25"),),
    (_fact("防御强度 +5", "Guard boost +5", "60", "60"),),
    (_fact("攻击力 +0", "Attack +0", "物理 80", "Physical 80"),),
    (_fact("攻击力 +5", "Attack +10", "物理 80", "Physical 80"),),
    (_fact("攻击力 +5", "Lv1 attack +5", "物理 80", "Physical 80"),),
    (_fact("攻击力 +5", "Attack +5", "物理 80", "Magic 80"),),
    (_fact("攻击力 +5", "Attack +5", "物理 80", "Physical 78"),),
])
def test_upgrade_does_not_graft_labels_or_values(rows):
    assert not _topics("onimusha", "weapon", *rows)


@pytest.mark.parametrize("zh,en,slug", [("二阶", "Lv2", "mist-2"), ("终阶", "MAX", "mist-max")])
def test_replacement_checks_variant_stage_and_full_pair(zh, en, slug):
    variant = _fact(
        "装备对应", "Variant", f"雾剑{zh}替换原版的云纹剑，与雾剑初阶分别获得。",
        f"Mist {en} replaces Cloud Sword and is acquired separately from Mist Lv1.",
    )
    assert _topics("onimusha", "weapon", variant, slug=slug) == {"replacement_slot"}
    assert not _topics("onimusha", "weapon", variant)
    assert not _topics("onimusha", "weapon", variant, slug="other-2")
    assert not _topics("onimusha", "shield", variant, slug=slug)
    assert not _topics("onimusha", "weapon", _SLOT, variant, slug=slug)


def test_replacement_separates_explicit_equipment_slots_from_related_headings():
    first = _fact("初阶替换位置", "Lv1 replaces", "云纹剑", "Cloud Sword")
    dlc = _fact("DLC 替换位置", "Replaces in DLC", "明光护符", "Bright Talisman")
    assert _topics("onimusha", "weapon", first) == {"replacement_slot"}
    assert _topics("onimusha", "talisman", dlc) == {"replacement_slot"}
    assert not _topics("onimusha", "weapon", first, slug="mist-max")
    assert not _topics("onimusha", "weapon", _fact("原版替换位置", "Replaces in DLC"))
    assert not _topics("onimusha", "weapon", _SLOT, _fact("版本变动", "Availability", "不再替换", "No longer replaces"))
    assert _topics("onimusha", "spirit_ash", _fact("替换位置", "Replaces")) == {"replacement_slot"}
    assert not _topics("onimusha", "spirit_ash", _fact("替换对象", "Replaces"))
    assert not _topics("onimusha", "class", _fact("原版位置", "Base slot"))
    assert _topics("onimusha", "mechanic", _fact("替换对象", "Replaces")) == {"replacement_slot"}
    assert not _topics("onimusha", "mechanic", _fact("替换位置", "Replaces"))


@pytest.mark.parametrize("guide,kind,zh,en,topic", [
    ("clever", "weapon", "操作", "Input", "controls"),
    ("clever", "ash_of_war", "默认按键", "Default controls", "controls"),
    ("clever", "skill", "首次 L2", "First L2", "controls"),
    ("clever", "skill", "手柄输入", "Controller sequence", "controls"),
    ("clever", "weapon", "连段", "Combo", "controls"),
    ("clever", "weapon", "追击", "Follow-up", "controls"),
    ("clever", "mechanic", "右手切换", "Right-hand toggle", "controls"),
    ("clever", "weapon", "切换方式", "Switch", "forms"),
    ("clever", "weapon", "形制", "Form", "forms"),
    ("clever", "class", "形态", "Forms", "forms"),
    ("clever", "skill", "切换形态", "Transformation", "forms"),
    ("graceborne", "weapon", "连招", "Combo", "controls"),
    ("graceborne", "item", "操作", "Controls", "controls"),
    ("graceborne", "mechanic", "形态", "Forms", "forms"),
    ("graceborne", "creature", "打法", "Combat", "combat_tips"),
    ("graceborne", "location", "实战", "In combat", "combat_tips"),
    ("golden-age", "boss", "战斗提示", "Encounter notes", "combat_tips"),
    ("golden-age", "boss", "战斗提示", "Combat notes", "combat_tips"),
    ("golden-age", "spirit_ash", "战斗提示", "Encounter", "combat_tips"),
    ("golden-age", "weapon", "战斗准备", "Fight preparation", "combat_tips"),
    ("age-of-night", "boss", "战场参照", "Encounter reference", "encounter_reference"),
])
def test_guide_specific_bilingual_fields(guide, kind, zh, en, topic):
    assert _topics(guide, kind, _fact(zh, en)) == {topic}
    assert not _topics(guide, kind, _fact(zh, "Other"), _fact("其他", en))


def test_forms_can_be_paired_or_coexist_with_multiple_other_topics():
    single = _fact("单手", "One hand")
    both = _fact("双手共持", "Two hands")
    assert not _topics("clever", "weapon", single)
    assert _topics("clever", "weapon", single, both) == {"forms"}
    base = _fact("原形", "Base form")
    transformed = _fact("变形", "Transformed")
    assert not _topics("graceborne", "weapon", base)
    result = _topics("graceborne", "weapon", base, transformed, _fact("连招", "Combo"), _fact("打法", "Combat"))
    assert result == {"forms", "controls", "combat_tips"}


@pytest.mark.parametrize("guide,kind,zh,en", [
    ("age-of-night", "boss", "战场", "Arena"),
    ("age-of-night", "boss", "阶段变化", "Phases"),
    ("age-of-night", "mechanic", "战场参照", "Encounter reference"),
    ("age-of-night", "location", "战场参照", "Encounter reference"),
    ("age-of-night", "consumable", "战斗提示", "Fight tip"),
    ("golden-age", "weapon", "挑战参考", "Encounter reference"),
    ("golden-age", "boss", "首领血量", "Boss HP"),
    ("golden-age", "talisman", "战斗变动", "Combat changes"),
    ("golden-age", "weapon", "连段修复", "Combo fix"),
    ("graceborne", "weapon", "操作", "Input"),
    ("graceborne", "weapon", "连段", "Combo"),
    ("clever", "weapon", "操作", "Controls"),
    ("clever", "npc", "操作", "Input"),
    ("clever", "skill", "旧攻略辨认", "Older guides"),
    ("clever", "weapon", "招式类型", "Moveset"),
    ("clever", "weapon", "对应武器", "Weapon"),
    ("erte", "weapon", "操作", "Input"),
    ("unknown", "boss", "战场参照", "Encounter reference"),
])
def test_other_kinds_guides_and_patch_headings_do_not_imply_topics(guide, kind, zh, en):
    assert not _topics(guide, kind, _fact(zh, en))
