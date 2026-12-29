"""Player-visible passive text must not contain unresolved game values."""

import pytest

from elden_rag.application.diff_presentation import project_public_dataset_diff_dict, project_public_diff_items
from elden_rag.interfaces.seo_pages import _render_dataset_diff_section


def _item(before, after, field="passive_effect"):
    return {"field": field, "vanilla_value": before, "mod_value": after}


@pytest.mark.parametrize("status", ["bleed", "poison", "freeze", "disease", "madness", "sleep", "curse"])
def test_known_dynamic_values_keep_effect_and_explicit_numbers(status):
    token = f"<?{status}ATKpwr?>"
    raw = [
        _item(f"累积量表（{token}）", f"大幅累积量表（{token}）", "EquipParamWeapon.spEffectMsgId0"),
        _item(f"累积量表（{token}）", "大幅累积量表"),
        _item("Buildup 0", f"Buildup 12 ({token})"),
        _item(0, 23, "status.bleed"),
    ]
    projected = project_public_diff_items(raw)
    assert [(x.vanilla_value, x.mod_value) for x in projected] == [
        ("累积量表", "大幅累积量表"), ("Buildup 0", "Buildup 12"), (0, 23),
    ]
    for lang, label in (("zh", "被动特效"), ("en", "Passive Effect")):
        html = _render_dataset_diff_section({"status": "modified", "diff_items": raw}, "convergence", lang)
        assert label in html and "大幅累积量表" in html and "Buildup 0" in html
        assert "ATKpwr" not in html


@pytest.mark.parametrize("bad", [
    "<?bleedATKpwr?>",
    "效果（<?newATKpwr?>）",
    "Effect <?unknown?>",
    "Effect &lt;?unknown?&gt;",
    "Effect <?unfinished",
    "Effect <?bleedATKpwr?> <?unmapped?>",
])
def test_unresolved_values_do_not_invent_additions_or_removals(bad):
    raw = [
        _item("有效说明", bad), _item(bad, "Existing effect"), _item("A", bad, "description"),
        _item(["First"], [bad], "effects"), {**_item("A", "B", "name_en"), "delta": bad},
    ]
    assert not project_public_diff_items(raw)
    assert not _render_dataset_diff_section({"diff_items": raw}, "convergence")


@pytest.mark.parametrize("delta", ["&#x3c;?unresolved?&gt;", "<?bleedATKpwr?>", ["<?unknown?>"]])
def test_unresolved_delta_cannot_replace_a_verified_value_during_deduplication(delta):
    raw = [
        {**_item(0, 99, "attackBasePhysics"), "delta": delta},
        {**_item("旧说明", "新说明"), "delta": delta},
        _item(0, 12, "attackBasePhysics"),
    ]
    item, = project_public_diff_items(raw)
    assert (item.field, item.vanilla_value, item.mod_value, item.delta) == ("attackBasePhysics", 0, 12, "+12")
    html = _render_dataset_diff_section({"diff_items": raw}, "convergence")
    assert "+12" in html and "+99" not in html and "新说明" not in html


def test_passive_message_changes_are_separate_from_enchantability() -> None:
    raw = [
        _item(-1, "可附魔提示", "EquipParamWeapon.spEffectMsgId0"),
        _item("另一条提示", -1, "EquipParamWeapon.spEffectMsgId1"),
        _item(8123, "缺少原版文本", "EquipParamWeapon.spEffectMsgId2"),
        _item(1, 1, "isEnhance"),
    ]
    projected = project_public_diff_items(raw)
    assert [(item.field, item.vanilla_value, item.mod_value, item.delta) for item in projected] == [
        ("passive_effect", None, "可附魔提示", "新增说明"),
        ("passive_effect", "另一条提示", None, "移除说明"),
    ]
    assert project_public_diff_items(projected) == projected
    assert project_public_diff_items([_item(0, 1, "isEnhance")])[0].delta == "启用"
    html = _render_dataset_diff_section({"status": "modified", "diff_items": raw}, "the-hollow-throne")
    assert "新增说明" in html and "移除说明" in html and "8123" not in html


def test_single_library_lookup_cannot_supply_both_skill_names() -> None:
    def lookup(key: str) -> dict[str, str]:
        assert key == "er:skill:160"
        return {"name_zh": "本库战技", "entity_id": key, "entity_type": "skill"}

    raw = [_item(501, 160, "swordArtsParamId")]
    assert not project_public_diff_items(raw, entity_lookup=lookup)
    assert not project_public_diff_items([
        _item(501, 160, "Magic.swordArtsParamId"),
        _item("未核实", 160, "default_skill"),
        _item("未核实", "混入名称", "swordArtsParamId"),
    ], entity_lookup=lookup, base_skill_lookup=lambda key: {"name_zh": "原版战技"})
    named = _item("原版战技", "本库战技", "default_skill")
    pair, = project_public_diff_items([named])
    assert (pair.vanilla_value, pair.mod_value, pair.delta) == ("原版战技", "本库战技", "变更")


def test_guard_repel_requires_paired_weapon_levels_and_keeps_missing_parameter_notice() -> None:
    field = "EquipParamWeapon.guardBaseRepel"
    raw = [
        _item(30, 10, field), _item(30, 10, "guardBaseRepel"), _item(30, 35, "staminaGuardDef"),
    ]
    projected = project_public_diff_items(raw)
    assert [(i.label, i.vanilla_value, i.mod_value, i.delta, i.unit, i.category) for i in projected] == [
        ("防御强度", 30, 35, "+5", None, "defense"), ("防御弹刀等级", 30, 10, "-20", None, "defense"),
    ]
    assert project_public_diff_items(projected) == projected
    assert project_public_diff_items([_item(0, 30, field)])[0].delta == "+30"
    assert not project_public_diff_items([
        _item(10, 30, "Magic.guardBaseRepel"), _item(10, 30, "EquipParamWeapon.guardmotionCategory"),
        _item(10, 10, field), _item(10, -1, field), _item(True, 30, field), _item("10", 30, field),
        _item(10, 30.5, field), _item(None, 30, "guardBaseRepel"),
    ])
    data = {"dataset_id": "the-hollow-throne", "status": "modified", "diff_items": [_item(10, 30, field)]}
    visible = project_public_dataset_diff_dict(data)
    assert visible["coverage_kind"] is None
    html = _render_dataset_diff_section(visible, "the-hollow-throne")
    assert "防御弹刀等级" in html and "+20" in html and "guardBaseRepel" not in html
    for key in (field, "guardBaseRepel"):
        missing = project_public_dataset_diff_dict({**data, "diff_items": [_item(10, None, key)]})
        assert not missing["diff_items"] and missing["coverage_kind"] == "parameters"
        assert "尚无逐项数值对照" in missing["coverage_note"]
        assert project_public_dataset_diff_dict(missing) == missing


def test_repeat_diff_projection_preserves_verified_labels_without_reversing_flags() -> None:
    raw = [
        _item(0, 1, "EquipParamWeapon.isEnhance"), _item(0, 2, "EquipParamWeapon.gemMountType"),
        _item(0, 1, "EquipParamWeapon.disableGemAttr"), _item(0, 11, "EquipParamWeapon.defaultWepAttr"),
    ]
    projected = project_public_diff_items(raw)
    assert [(i.field, i.vanilla_value, i.mod_value, i.delta) for i in projected] == [
        ("isEnhance", "否", "是", "启用"), ("gemMountType", "不可替换战灰", "可替换战灰", "变更"),
        ("disableGemAttr", "是", "否", "关闭"), ("defaultWepAttr", "普通", "血", "变更"),
    ]
    assert project_public_diff_items(projected) == projected
    data = project_public_dataset_diff_dict({"status": "modified", "diff_items": raw})
    assert project_public_dataset_diff_dict(data) == data
    html = _render_dataset_diff_section(data, "the-hollow-throne")
    for i in projected:
        assert i.label in html and i.vanilla_value in html and i.mod_value in html
    assert not project_public_diff_items([
        _item("否", "未核实", "isEnhance"), _item(0, "否", "disableGemAttr"),
        _item("普通", "Bullet#1", "defaultWepAttr"), _item("普通", 11, "defaultWepAttr"),
        _item("普通", "血", "gemMountType"), _item(0, 1, "gemMountType"), _item(0, 99, "defaultWepAttr"),
        _item("否", "是", "EquipParamWeapon.isEnhance"), _item("普通", "血", "EquipParamWeapon.defaultWepAttr"),
    ])
