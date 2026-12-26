from __future__ import annotations

import pytest

from elden_rag.application.mod_replacements import verified_replacements
from elden_rag.domain.mod_items import ModItem, ModItemFact, ModItemSource


_GUIDE = "onimusha-guide"
_MOD = f"er:weapon:{_GUIDE}-cirrus"
_BASE = "er:weapon:101"
_LABEL = ("原版替换位置", "Replaces in base game")
_ZH = "雾砂剑"
_EN = "Mistral's Blade"


def _card(*rows: tuple[str, str, str, str]) -> ModItem:
    return ModItem(
        summary_zh="示例武器替换原版的雾砂剑。",
        summary_en="This example weapon replaces Mistral’s Blade.",
        facts=tuple(
            ModItemFact(label_zh=z, label_en=e, value_zh=zh, value_en=en) for z, e, zh, en in rows
        ),
        sources=(ModItemSource(url="https://example.org/guide", revision="test", locator="section"),),
    )


def _lookup(card: ModItem, **kwargs) -> dict[str, str]:
    return verified_replacements(_GUIDE, {_MOD: card}, {_BASE: _ZH}, {_BASE: _EN}, **kwargs)


def _variant(stage: str = "二阶", code: str = "Lv2") -> tuple[str, str, str, str]:
    return (
        "装备对应", "Variant",
        f"卷云剑{stage}替换原版的雾砂剑，与卷云剑初阶分别获得。",
        f"Cirrus {code} replaces Mistral’s Blade and is acquired separately from Cirrus Lv1.",
    )


def test_normalizes_both_languages_but_returns_only_unchanged_ids():
    mod = f"er:talisman:{_GUIDE}-spire"
    base = "er:accessory:101"
    card = _card(("ＤＬＣ 替换位置", "Replaces in DLC", "“尖塔”护符＋３", "Spire’s　 𝗖harm +３"))
    result = verified_replacements(
        _GUIDE, {mod: card}, {base: '"尖塔" 护符 +3'}, {base: "Spire's Charm+3"},
        base_types={base: "talisman"}, base_dlc={base: 1},
    )
    assert result == {mod: base}


def test_accepts_single_typed_target_with_four_arguments():
    assert _lookup(_card((*_LABEL, "雾  砂剑", "MISTRAL’S   BLADE"))) == {_MOD: _BASE}


@pytest.mark.parametrize(("zh", "en"), [
    ("雾砂剑＋１", _EN), (_ZH, "Mistral's Blade +1"), (_ZH, "Mistrals Blade"),
    ("原版雾砂剑", _EN), (_ZH, "Mistral's Blades"), ("雾砂剑／双刃", _EN),
    ("雾砂剑", "Mistral's Blade / Another Blade"), ("未确认", "Unknown"),
])
def test_no_partial_names_aliases_or_matching_a_different_upgrade(zh, en):
    assert not _lookup(_card((*_LABEL, zh, en)))


@pytest.mark.parametrize("facts", [
    (),
    (("武器类型", "Type", _ZH, _EN),),
    (("替换位置", "Acquisition", _ZH, _EN),),
    (("对应道具", "Replaces", _ZH, _EN),),
    (("原版替换位置", "Replaces in DLC", _ZH, _EN),),
    (("旧攻略辨认", "Old guide", "旧版替换雾砂剑", "Formerly replaced Mistral's Blade"),),
    ((*_LABEL, _ZH, _EN), ("替换位置", "Replaces", "夜砂杖", "Dusk Cane")),
    ((*_LABEL, _ZH, _EN), (*_LABEL, _ZH, _EN)),
    ((*_LABEL, _ZH, _EN), ("替代说明", "Alternative replacement", "夜砂杖", "Dusk Cane")),
    ((*_LABEL, _ZH, _EN), _variant()),
    ((*_LABEL, _ZH, _EN), ("旧攻略辨认", "Old guide", "旧攻略的替换关系已失效。", "No longer replaces it.")),
    ((*_LABEL, _ZH, _EN), ("说明", "Note", "本刀替换原版的夜砂杖。", "Replaces Dusk Cane.")),
    ((*_LABEL, _ZH, _EN), ("装备对应", "Item", "其他", "Other")),
])
def test_requires_one_explicit_paired_fact_and_never_uses_summary(facts):
    assert _lookup(_card(*facts)) == {}


@pytest.mark.parametrize(("more_zh", "more_en"), [
    ({"er:weapon:102": "雾 砂剑"}, {}),
    ({}, {"er:weapon:102": "Mistral’s Blade"}),
    ({"er:weapon:102": _ZH}, {"er:weapon:102": "Other"}),
    ({"er:weapon:102": "另一件"}, {"er:weapon:102": _EN}),
    ({"er:weapon:102": _ZH}, {"er:weapon:102": _EN}),
])
def test_each_language_must_identify_a_unique_target_even_if_a_translation_is_missing(more_zh, more_en):
    cards = {_MOD: _card((*_LABEL, _ZH, _EN))}
    assert not verified_replacements(_GUIDE, cards, {_BASE: _ZH, **more_zh}, {_BASE: _EN, **more_en})


def test_two_individually_unique_names_must_resolve_to_the_same_id():
    cards = {_MOD: _card((*_LABEL, _ZH, _EN))}
    assert not verified_replacements(_GUIDE, cards, {_BASE: _ZH}, {"er:weapon:202": _EN})


@pytest.mark.parametrize(("kind", "target", "base_type", "expected"), [
    ("shield", "er:weapon:2", "shield", True),
    ("shield", "er:weapon:2", "weapon", False),
    ("weapon", "er:weapon:2", "shield", False),
    ("weapon", "er:weapon:2", "ammo", False),
    ("weapon", "er:weapon:2", None, False),
    ("weapon", "er:goods:2", "weapon", False),
    ("weapon", "er:weapon:reforged-guide-second", "weapon", False),
    ("talisman", "er:accessory:2", "talisman", True),
    ("spirit_ash", "er:goods:2", "spirit_ash", True),
    ("spirit_ash", "er:goods:2", "item", False),
    ("spirit_ash", "er:goods:2", "sorcery", False),
    ("mechanic", "er:mechanic:2", "mechanic", True),
])
def test_does_not_conflate_display_type_with_a_shared_storage_family(kind, target, base_type, expected):
    mod = f"er:{kind}:{_GUIDE}-test"
    card = _card(("替换位置", "Replaces", "测试名称", "Test name"))
    types = {target: base_type} if base_type else {}
    result = verified_replacements(
        _GUIDE, {mod: card}, {target: "测试名称"}, {target: "Test name"}, base_types=types,
    )
    assert result == ({mod: target} if expected else {})


@pytest.mark.parametrize(("label", "dlc", "expected"), [
    (_LABEL, 0, True), (_LABEL, 1, False), (_LABEL, None, False),
    (("DLC 替换位置", "Replaces in DLC"), 1, True),
    (("DLC 替换位置", "Replaces in DLC"), 0, False),
    (("替换位置", "Replaces"), 1, True),
])
def test_explicit_edition_must_agree_with_catalog(label, dlc, expected):
    result = _lookup(_card((*label, _ZH, _EN)), base_dlc={_BASE: dlc})
    assert result == ({_MOD: _BASE} if expected else {})


def test_stage_claims_preserve_multiple_mod_ids_for_the_same_original():
    cards = {
        _MOD: _card(("初阶替换位置", "Lv1 replaces", _ZH, _EN)),
        _MOD + "-2": _card(_variant()),
        _MOD + "-max": _card(_variant("终阶", "MAX")),
    }
    assert verified_replacements(_GUIDE, cards, {_BASE: _ZH}, {_BASE: _EN}) == {
        key: _BASE for key in cards
    }


@pytest.mark.parametrize(("suffix", "fact"), [
    ("", _variant()), ("-max", _variant()), ("-2", _variant("终阶", "Lv2")),
    ("-2", _variant("二阶", "MAX")), ("-2", ("初阶替换位置", "Lv1 replaces", _ZH, _EN)),
    ("-2", (*_variant()[:3], _variant()[-1].replace("Cirrus", "Altocumulus"))),
    ("-2", (*_variant()[:3], _variant()[-1].replace("Cirrus Lv1", "Another Lv1"))),
    ("-2", (*_variant()[:2], _variant()[2].replace("卷云剑初阶", "积云剑初阶"), _variant()[-1])),
    ("-2", (*_variant()[:3], _variant()[-1] + " Another replacement is possible.")),
])
def test_stage_must_agree_with_subject_slug_and_both_translations(suffix, fact):
    assert not verified_replacements(_GUIDE, {_MOD + suffix: _card(fact)}, {_BASE: _ZH}, {_BASE: _EN})


def test_dataset_scoping_prevents_cross_collection_identity_leaks():
    second = "er:weapon:clever-guide-cirrus"
    cards = {_MOD: _card((*_LABEL, _ZH, _EN)), second: _card((*_LABEL, _ZH, _EN))}
    assert verified_replacements(_GUIDE, cards, {_BASE: _ZH}, {_BASE: _EN}) == {_MOD: _BASE}
    assert verified_replacements("clever-guide", cards, {_BASE: _ZH}, {_BASE: _EN}) == {second: _BASE}
    assert verified_replacements("other-guide", cards, {_BASE: _ZH}, {_BASE: _EN}) == {}
