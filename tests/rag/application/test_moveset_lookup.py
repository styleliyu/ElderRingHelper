from __future__ import annotations

import pytest

from elden_rag.application.moveset_lookup import MovesetLookup
from elden_rag.domain.mod_items import ModItem, ModItemFact, ModItemSource


SEAL = "er:weapon:clever-guide-seal"
OTHER = "er:weapon:clever-guide-twin"
KEY_ITEM = "er:item:clever-guide-key"
PAD = "er:mechanic:clever-guide-pad"
HANDS = "er:mechanic:clever-guide-grips"
ZH = {SEAL: "素雪之印·法师", OTHER: "双头素雪之印", KEY_ITEM: "素雪之印·关键道具", PAD: "按键说明", HANDS: "握法速查"}
EN = {SEAL: "Pale Seal", OTHER: "Twin Pale Seal", KEY_ITEM: "Pale Seal — Key Item",
      PAD: "Button reference", HANDS: "Grip reference"}
ALIASES = {SEAL: ("雪印", "Snow Seal"), OTHER: ("双雪印",),
           KEY_ITEM: ("剧情雪印", "Story Seal", "Pale Seal", "雪印")}


def fact(zh: str, en: str, value_zh: str, value_en: str) -> ModItemFact:
    return ModItemFact(label_zh=zh, label_en=en, value_zh=value_zh, value_en=value_en)


def card(*facts: ModItemFact) -> ModItem:
    return ModItem(
        summary_zh="双手施法", summary_en="Cast with both hands", facts=facts,
        sources=(ModItemSource(url="https://guide.example/actions", revision="v1", locator="moves"),),
    )


FORM = fact("招式类型", "Moveset", "冰霜剑与施法", "Casting and a frost sword")
SWITCH = fact("切换方式", "Switch", "单手重击拔剑，双手蓄力时闪避切回",
              "One-handed heavy to draw, dodge while charging in two hands to switch back")
FAST = fact("快速拔剑", "Quick draw", "单手跳跃重击也可拔剑", "A one-handed jumping heavy also draws the sword")
XBOX = fact("Xbox·单体 v2.0", "Xbox · standalone v2.0", "按住 RT，再按 B 切回施法形态",
            "Hold RT and press B to resume casting")
CHAIN = fact("连段", "Combo", "箭后接 R1 前冲", "R1 after a shot to lunge")
LINE = fact("直线投掷", "Straight throw", "按住 L2，再按 R1", "Hold L2, then press R1")
SWEEP = fact("环身投掷", "Sweeping throw", "按住 L2，再按 R2", "Hold L2, then press R2")
PC = fact("默认按键·单体 v2.0", "Default controls · standalone v2.0",
          "按 RT，键鼠用 Shift 加左键", "Press RT, or Shift and left click on PC")
LIGHT = fact("轻击", "Light attack", "R1 / RB / 鼠标左键", "R1 / RB / Left click")
HEAVY = fact("重击与蓄力", "Heavy and charged attack", "R2 / RT / Shift + 左键", "R2 / RT / Shift + left click")
SKILL = fact("战技", "Skill", "L2 / LT / Shift + 右键", "L2 / LT / Shift + right click")
GUARD = fact("防御或左手", "Guard or left hand", "L1 / LB / 右键", "L1 / LB / Right click")
LEFT = fact("左手切换", "Left-hand toggle", "△ 加 L1，Y 加 LB，E 加右键",
            "Triangle and L1, Y and LB, E and right click")
RIGHT = fact("右手切换", "Right-hand toggle", "△ 加 R1，Y 加 RB，E 加左键",
             "Triangle and R1, Y and RB, E and left click")


def lookup(*, dataset="clever-guide", aliases=ALIASES, updates=None):
    items = {
        SEAL: card(FORM, SWITCH, FAST, XBOX, CHAIN), OTHER: card(LINE, SWEEP, PC),
        KEY_ITEM: card(SWITCH), PAD: card(LIGHT, HEAVY, SKILL, GUARD), HANDS: card(LEFT, RIGHT),
    }
    return MovesetLookup(dataset, {**items, **(updates or {})}, ZH, EN, aliases)


@pytest.mark.parametrize(("query", "owner", "expected"), [
    ("素雪之印从冰霜特大剑怎么切回施法形态？", SEAL, SWITCH),
    ("How can I switch from a frost sword back to casting with Snow Seal?", SEAL, SWITCH),
    ("雪印怎么变形", SEAL, SWITCH),
    ("素雪之印切换方式", SEAL, SWITCH),
    ("雪印单手怎么拔剑", SEAL, SWITCH),
    ("双手蓄力闪避怎么让雪印切回施法", SEAL, SWITCH),
    ("ＰＡＬＥ　ＳＥＡＬ switch forms", SEAL, SWITCH),
    ("雪印单手跳跃重击怎么快速拔剑", SEAL, FAST),
    ("Xbox 雪印怎么切回施法", SEAL, XBOX),
    ("How to resume casting on Xbox with Pale Seal?", SEAL, XBOX),
    ("雪印射箭后的前冲连段", SEAL, CHAIN),
    ("Pale Seal combo after a shot", SEAL, CHAIN),
    ("双头素雪之印按住 L2 再按 R1", OTHER, LINE),
    ("Twin Pale Seal L2 into R2", OTHER, SWEEP),
    ("双雪印键鼠默认按键", OTHER, PC),
    ("Twin Pale Seal keyboard and mouse controls", OTHER, PC),
])
def test_named_action_returns_the_original_fact(query, owner, expected):
    eid, found = lookup().match(query)
    assert eid == owner
    assert found is expected


@pytest.mark.parametrize(("query", "expected"), [
    ("L2 into R1 keyboard and mouse defaults", SKILL),
    ("键鼠默认战技接轻击怎么按", SKILL),
    ("Ｒ１ 接 Ｌ２ 键鼠", LIGHT),
    ("What is Shift + left click on Xbox?", HEAVY),
    ("What is left click on Xbox?", LIGHT),
    ("Shift + 右键对应手柄哪个键", SKILL),
    ("鼠标右键对应手柄哪个键", GUARD),
    ("LT then RB on keyboard", SKILL),
    ("双手握持左手武器键鼠怎么按", LEFT),
    ("△ + R1", RIGHT),
    ("Y 加 LB 默认键鼠怎么按", LEFT),
    ("E + 左键对应手柄", RIGHT),
    ("How do I two-hand my right-hand weapon on PC?", RIGHT),
    ("left trigger followed by right bumper on KB&M", SKILL),
    ("Left bumper on keyboard and mouse", GUARD),
    ("Shift + LMB on DualSense", HEAVY),
    ("E + RMB on Xbox One", LEFT),
    ("keyboard shortcut for right trigger", HEAVY),
])
def test_default_sequences_are_anchored_to_the_first_requested_control(query, expected):
    owner = HANDS if expected in (LEFT, RIGHT) else PAD
    assert lookup().match(query) == (owner, expected)


@pytest.mark.parametrize("query", [
    "剧情雪印如何切回施法", "素雪之印·关键道具怎么变形", "Pale Seal — Key Item switch forms",
    "Story Seal switch forms", "雪印任务切换", "素雪之印与双雪印怎么变形", "Pale Seal or Twin Pale Seal combo",
    "AliasedPale Seal switch forms", "Pale Seals switch forms", "雪印怎么获得", "Pale Seal switch forms FP cost",
    "雪印切换会不会造成伤害", "雪印不能切回施法", "雪印切换到火焰剑", "雪印 L2 接 R1 键鼠默认值",
    "雪印单手蓄力切回施法", "Pale Seal one handed heavy into casting", "雪印双手重击拔剑",
    "Twin Pale Seal switch back to casting", "双雪印先按 R1 再按 L2", "双雪印 L2 接 R1 再按 R2",
    "Twin Pale Seal hold R1", "R3 on PC", "未知武器 L2 键鼠", "Unknown blade L2 into R1 on PC",
    "L2 and Y + RB keyboard defaults", "左手右手双手握持键鼠", "how do I switch forms", "双持怎么变形",
    "How do I switch without dodging with Pale Seal?", "Pale Seal switch forms +10", "Pale Seal", "R1",
    "Pale Seal Xbox", "Pale Seal and Story Seal switch forms", "Pale Seal key item switch forms",
    "Pale Seal questline switch forms", "Pale Seal keyboard and mouse defaults", "Pale Seal default L2",
    "雪印怎么领任务切换形态", "雪印怎么拿到切换形态", "雪印切回道具形态", "hold L2 on PC",
])
def test_unsupported_ambiguous_and_unrelated_questions_yield_to_regular_search(query):
    assert lookup().match(query) is None


def test_every_default_key_must_have_unambiguous_bilingual_evidence_on_one_card():
    query = "L2 into R1 keyboard defaults"
    bad = fact("轻击", "Light attack", "R1 / RB / 鼠标左键", "R2 / RT / Left click")
    wrong_label = fact("轻击", "Skill", "R1 / RB / 鼠标左键", "R1 / RB / Left click")
    for table in (card(SKILL), card(SKILL, bad), card(SKILL, LIGHT, LIGHT), card(SKILL, wrong_label)):
        assert lookup(updates={PAD: table, HANDS: card(LIGHT)}).match(query) is None
    assert lookup(updates={HANDS: card(SKILL, LIGHT)}).match(query) is None


def test_no_summary_fallback_cross_dataset_match_or_colliding_alias():
    assert lookup(dataset="other-guide").match("素雪之印怎么变形") is None
    assert lookup(aliases={**ALIASES, OTHER: ("雪印",)}).match("雪印怎么变形") is None
    assert lookup(updates={SEAL: card(FORM)}).match("雪印怎么切回施法") is None


def test_the_plain_combo_is_not_shadowed_by_the_running_variant():
    sprint = fact("冲刺连段", "Running chain", "双手冲刺后轻击", "Two-handed running attack into a light")
    index = lookup(updates={SEAL: card(sprint, CHAIN)})
    assert index.match("雪印连段") == (SEAL, CHAIN)
    assert index.match("Snow Seal running combo") == (SEAL, sprint)


def test_same_menu_name_on_an_item_and_weapon_requires_explicit_supported_weapon_action():
    zh = {SEAL: "暗月戒指·魔剑士", KEY_ITEM: "暗月戒指·关键道具"}
    en = {SEAL: "Dark Moon Ring", KEY_ITEM: "Dark Moon Ring — Key Item"}
    aliases = {SEAL: ("Spellblade Knight",), KEY_ITEM: ("Dark Moon Ring", "Quest Dark Moon Ring", "剧情暗月戒指")}
    index = MovesetLookup("clever-guide", {SEAL: card(FORM, SWITCH, XBOX), KEY_ITEM: card(CHAIN)}, zh, en, aliases)
    question = "How do I switch from the frost greatsword back to casting with the Dark Moon Ring?"
    assert index.match(question) == (SEAL, SWITCH)
    assert index.match("How do I resume casting with Dark Moon Ring on Xbox?") == (SEAL, XBOX)
    assert index.match("Spellblade Knight switch forms") == (SEAL, SWITCH)
    assert index.match("暗月戒指怎么从冰剑切回施法") == (SEAL, SWITCH)
    assert index.match("Where do I buy Dark Moon Ring to switch forms?") is None
    assert index.match("Quest Dark Moon Ring switch forms") is None
    assert index.match("剧情暗月戒指怎么切换形态") is None
    assert index.match("Dark Moon Ring combo") is None
    assert index.match("Dark Moon Ring") is None


def test_an_equipment_namesake_blocks_a_match_even_if_it_has_no_moves_or_no_card():
    aliases = {**ALIASES, OTHER: ("雪印", "Pale Seal")}
    for cards in ({SEAL: card(SWITCH)}, {SEAL: card(SWITCH), OTHER: card(FORM)}):
        index = MovesetLookup("clever-guide", cards, ZH, EN, aliases)
        assert index.match("雪印如何切换形态") is None
        assert index.match("Pale Seal switch forms") is None


def test_standard_counter_and_heavy_share_buttons_but_have_different_triggers():
    counter = fact("普通防御反击", "Standard guard counter", "挡住来招，立刻按 R2 / RT / Shift 加左键。",
                   "After blocking a hit, press R2 / RT / Shift + left click.")
    index = lookup(updates={HANDS: card(counter)})
    assert index.match("手柄普通防御反击怎么按") == (HANDS, counter)
    assert index.match("How do I guard counter on keyboard and mouse?") == (HANDS, counter)
    assert index.match("R2 on PC") == (PAD, HEAVY)
    assert index.match("防御反击按 L2 吗") is None
    wrong = counter.model_copy(update={"value_en": HEAVY.value_en})
    assert lookup(updates={HANDS: card(wrong)}).match("手柄防反怎么按") is None


def test_timed_defaults_require_the_specific_operation_and_support_in_the_same_mapping():
    charge = fact("重击与蓄力", "Heavy and charged attack", "R2 / RT / Shift + 左键。按住蓄力后松开。",
                  "R2 / RT / Shift + left click. Hold to charge, then release.")
    move = fact("后撤步、翻滚与冲刺", "Backstep, roll and sprint", "○ / B / 空格。点按翻滚，按住冲刺。",
                "Circle / B / Space. Tap to roll, hold to sprint.")
    jump = fact("跳跃攻击", "Jump attack", "× / A / F 起跳。", "Jump with Cross / A / F.")
    right = fact("右手切换", "Right-hand toggle", "按住 △ 接 R1，Y 加 RB，E 加左键。",
                 "Hold Triangle and tap R1, Y and RB, E and left click.")
    index = lookup(updates={PAD: card(charge, move, jump), HANDS: card(right)})
    assert index.match("按住重击蓄力键鼠怎么按") == (PAD, charge)
    assert index.match("hold R2 on PC") == (PAD, charge)
    assert index.match("键盘按住冲刺") == (PAD, move)
    assert index.match("tap to roll on Xbox") == (PAD, move)
    assert index.match("Xbox A键 对应键鼠") == (PAD, jump)
    assert index.match("what is button A on keyboard?") == (PAD, jump)
    assert index.match("按住△再按 R1 键鼠默认") == (HANDS, right)
    assert index.match("Hold Triangle and tap R1 on PC") == (HANDS, right)
    assert index.match("键盘点按冲刺") is None
    assert index.match("hold to roll on Xbox") is None
    assert index.match("hold R1 and tap Triangle on PC") is None
    assert lookup().match("hold R2 on PC") is None


def test_different_buttons_versions_or_labels_do_not_prove_an_input():
    for row in (
        fact("默认按键", "Default controls", "按 L2", "Press R1"),
        fact("默认按键·单体 v2.0", "Default controls · standalone v2.1", "按 L2", "Press L2"),
        fact("默认按键", "Older controls", "按 L2", "Press L2"),
        fact("获取方式", "Acquisition", "按 L2", "Press L2"),
    ):
        assert lookup(updates={SEAL: card(row)}).match("雪印默认按键") is None
