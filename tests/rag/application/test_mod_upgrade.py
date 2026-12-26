from __future__ import annotations

import pytest

from elden_rag.application.mod_upgrade import verified_level_question
from elden_rag.domain.mod_items import ModItem, ModItemFact, ModItemSource


_WEAPON = "er:weapon:sample-guide-mist-max"
_SHIELD = "er:shield:sample-guide-shell"
_FIVE = ("攻击力 +5", "Attack +5", "物理 102 · 雷 73", "Physical 102 · Lightning 73")
_TEN = ("强化后攻击力 +10", "Attack +10", "物理 165 · 雷 88", "Physical 165 · Lightning 88")
_FIRST = ("初阶攻击力 +5", "Lv1 attack +5", "物理 80 · 雷 55", "Physical 80 · Lightning 55")
_NAMES = {_WEAPON: "雾砂剑终阶", _SHIELD: "云纹盾"}
_ENGLISH = {_WEAPON: "Mistral’s Blade MAX", _SHIELD: "Cloud Shield"}
_QUESTION = "雾砂剑终阶 +5 物理和雷攻击力"


def _card(*rows: tuple[str, str, str, str]) -> ModItem:
    return ModItem(
        summary_zh="面板介绍中也有 +5 物理攻击力。",
        summary_en="The description mentions physical attack at +5.",
        facts=tuple(
            ModItemFact(label_zh=z, label_en=e, value_zh=zh, value_en=en) for z, e, zh, en in rows
        ),
        sources=(ModItemSource(url="https://example.org/reference", revision="test", locator="table"),),
    )


def _ask(query: str, *rows: tuple[str, str, str, str]):
    return verified_level_question(query, names=_NAMES, english=_ENGLISH, cards={_WEAPON: _card(*rows)})


@pytest.mark.parametrize("query", [
    _QUESTION,
    "雾砂剑终阶＋５的物理攻击力是多少？",
    "请问雾砂剑终阶强化到 +5 后的雷属性攻击力是多少？",
    "雾砂剑终阶 +5 物理攻击力和雷电攻击力各是多少",
    "查询雾砂剑终阶 +5 面板物理、雷攻击力",
    "Mistral's Blade MAX +5 physical and lightning attack",
    "Show me Mistral’s  Blade max at +5 lightning attack power.",
    "What is the physical attack of Mistral’s Blade MAX at +5?",
    "Mistral’s Blade MAX upgraded to +5 physical attack and lightning attack",
    "Mistral’s Blade MAX +5 physical, lightning attack power",
])
def test_exact_question_returns_the_original_bilingual_row(query):
    item = _card(_TEN, _FIVE, ("防御强度 +5", "Guard boost +5", "60", "60"))
    result = verified_level_question(query, names=_NAMES, english=_ENGLISH, cards={_WEAPON: item})
    assert result is not None
    assert result[0] == _WEAPON
    assert result[1] is item.facts[1]


@pytest.mark.parametrize("query", ["雾砂剑+5雷攻击力", "雾砂剑初阶 +5 雷攻击力", "Mist Lv1 +5 lightning attack"])
def test_bare_or_explicit_first_stage_has_a_separate_upgrade_number(query):
    early = "er:weapon:sample-guide-mist"
    item = _card(_FIRST)
    result = verified_level_question(
        query, names={early: "雾砂剑", **_NAMES}, english={early: "Mist", **_ENGLISH},
        cards={early: item, _WEAPON: _card(_FIVE)},
    )
    assert result == (early, item.facts[0])


def test_shield_and_explicit_zero_are_supported_without_filling_other_attributes():
    item = _card(("攻击力 +12", "Attack +12", "物理 94 · 魔力 0", "Magic 0 · Physical 94"))
    args = dict(names=_NAMES, english=_ENGLISH, cards={_SHIELD: item})
    assert verified_level_question("云纹盾 +12 魔力攻击力", **args) == (_SHIELD, item.facts[0])
    assert verified_level_question("Cloud Shield +12 physical and magic attack", **args) == (_SHIELD, item.facts[0])
    assert verified_level_question("云纹盾 +12 物理和神圣攻击力", **args) is None


def test_all_five_named_types_can_be_requested_together_or_individually():
    fact = ("攻击力 +25", "Attack +25", "物理 100 · 魔力 50 · 火 20 · 雷 30 · 圣 10",
            "Physical 100 · Magic 50 · Fire 20 · Lightning 30 · Holy 10")
    assert _ask("雾砂剑终阶 +25 物理、魔力、火焰、雷、神圣攻击力", fact)
    assert _ask("Mistral's Blade MAX +25 physical, magic, fire, lightning, and holy attack power", fact)
    assert _ask("Mistral's Blade MAX +25 holy attack", fact)
    assert _ask("雾砂剑终阶 +25 火属性攻击力", fact)


@pytest.mark.parametrize("query", [
    "", "+5 物理攻击力", "雾砂剑终阶 物理攻击力", "雾砂剑 +5 物理攻击力", "雾砂剑终阶 +5", "雾砂剑终阶+5攻击力",
    "雾砂剑终阶+5物理", "雾砂剑终阶 5 物理攻击力", "雾砂剑终阶 +0 物理攻击力",
    "雾砂剑终阶 +05 物理攻击力", "雾砂剑终阶 +5.5 物理攻击力", "雾砂剑终阶 +6 雷攻击力",
    "雾砂剑终阶 +5 和 +10 的物理攻击力", "雾砂剑终阶 +5/+10 物理攻击力", "雾砂剑终阶 +5 至 10 雷攻击力",
    "雾砂剑终阶 +5 物理和魔力攻击力", "雾砂剑终阶 +5 物理或雷攻击力", "雾砂剑终阶 +5 雷和雷攻击力",
    "雾砂剑终阶 +5 雷攻击力超过 80 吗", "雾砂剑终阶 +5 实际雷伤害", "雾砂剑终阶 +5 雷攻击力加成",
    "雾砂剑终阶 +5 物理攻击力总和", "雾砂剑终阶 +5 的雷攻击力要多少力气", "雾砂剑终阶 +5 计算物理攻击力",
    "雾砂剑终阶 +5 火焰质变后物理攻击力", "雾砂剑终阶 +5 双手共持雷攻击力", "不查雾砂剑终阶 +5 物理攻击力",
    "雾砂剑终阶 +5 非雷攻击力", "雾砂剑终阶和云纹盾 +5 物理攻击力", "雾砂剑终阶 +5 物理防御力",
    "雾砂剑终阶 +5 物理攻击力？另算出血", "Mistral's Blade MAX +5 attack power",
    "Mistral's Blade MAX +5 physical damage", "Mistral's Blade MAX +5 total attack",
    "Mistral's Blade MAX +5 physical attack with buffs", "Mistral's Blade MAX +5 not lightning attack",
    "Mistral's Blade MAX +5 physical or lightning attack", "Mistral's Blade MAX +5 magic and lightning attack",
    "Mistral's Blade MAX +5 compare physical attack", "Mistral's Blade MAX +5 physical attack > 90",
    "Mistral's Blade MAX +5 physical attack and stamina cost", "Mistral's Blade MAX +5 physical attack +10",
])
def test_no_guessing_or_calculations(query):
    assert _ask(query, _FIVE, _TEN) is None


@pytest.mark.parametrize("rows", [
    (),
    (_TEN,),
    (_FIVE, _FIVE),
    (_FIRST,),
    (("攻击力 +5", "Attack +10", *_FIVE[2:]),),
    (("攻击力 +5", "Guard boost +5", *_FIVE[2:]),),
    (("攻击力 +5", "Lv1 attack +5", *_FIVE[2:]),),
    (("防御强度 +5", "Guard boost +5", *_FIVE[2:]),),
    (("强化材料", "Upgrade material", "锻造石 +5", "Stones +5"),),
    (("强化记录", "Upgrade example", "强化至 +5", "Upgraded to +5"),),
    (("攻击力 +5", "Attack +5", "全属性 0", "All types 0"),),
    ((*_FIVE[:3], "Physical 102 · Lightning 72"),),
    ((*_FIVE[:3], "Physical 102 · Fire 73"),),
    ((*_FIVE[:3], "Physical 102"),),
    ((*_FIVE[:2], "物理 102 · 物理 102 · 雷 73", "Physical 102 · Lightning 73"),),
    ((*_FIVE[:2], "物理 102 · 雷 72–73", "Physical 102 · Lightning 72–73"),),
    ((*_FIVE[:2], "物理 102 · 雷 73%", "Physical 102 · Lightning 73%"),),
    ((*_FIVE[:2], "物理 102 · 雷 73 · 暗 30", "Physical 102 · Lightning 73 · Dark 30"),),
    (_FIVE, ("攻击力 +5", "Attack +10", *_TEN[2:])),
])
def test_requires_one_consistent_level_and_an_unambiguous_bilingual_breakdown(rows):
    assert _ask(_QUESTION, *rows) is None


@pytest.mark.parametrize("kind", ["armor", "skill", "talisman", "ash_of_war", "item", "class"])
def test_only_weapons_and_shields_are_eligible(kind):
    eid = f"er:{kind}:sample-guide-demo"
    assert verified_level_question(
        _QUESTION, names={eid: _NAMES[_WEAPON]}, english={}, cards={eid: _card(_FIVE)}
    ) is None


def test_collisions_are_rejected_before_filtering_by_available_facts():
    other = "er:weapon:another-guide-mist-max"
    item = _card(_FIVE)
    assert verified_level_question(
        _QUESTION, names={**_NAMES, other: _NAMES[_WEAPON]}, english=_ENGLISH, cards={_WEAPON: item},
    ) is None
    assert verified_level_question(
        "Mistral's Blade MAX +5 physical attack", names=_NAMES,
        english={**_ENGLISH, other: "MISTRAL’S   Blade Max"}, cards={_WEAPON: item, other: _card(_TEN)},
    ) is None
    assert verified_level_question(
        _QUESTION, names=_NAMES, english={_WEAPON: None}, cards={_WEAPON: item},
    ) == (_WEAPON, item.facts[0])
    assert verified_level_question(_QUESTION, names=_NAMES, english=_ENGLISH, cards={}) is None


def test_first_stage_may_not_be_implied_by_a_plain_attack_row():
    assert verified_level_question(
        "雾砂剑初阶 +5 雷攻击力", names={_WEAPON: "雾砂剑"}, english={}, cards={_WEAPON: _card(_FIVE)},
    ) is None
