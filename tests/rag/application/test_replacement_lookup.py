from __future__ import annotations

import pytest

from elden_rag.application.replacement_lookup import ReplacementLookup
from elden_rag.domain.mod_items import ModItem, ModItemFact, ModItemSource


DATASET = "onimusha-guide"
RING = f"er:talisman:{DATASET}-petal"
SWORD = f"er:weapon:{DATASET}-cirrus"
SLOT = ("原版替换位置", "Replaces in base game")
SUBJECT = (*SLOT, "云雾护符", "Mistral's Talisman")
EFFECT = ("佩戴效果", "Effect", "生命值低于 25% 时攻击力提高 15%。", "Raises attack power by 15% below 25% HP.")


def card(*rows: tuple[str, str, str, str]) -> ModItem:
    return ModItem(
        summary_zh="云雾护符被替换。", summary_en="Replaces Mistral's Talisman.",
        facts=tuple(ModItemFact(label_zh=a, label_en=b, value_zh=c, value_en=d) for a, b, c, d in rows),
        sources=(ModItemSource(url="https://example.org/entry", locator="inventory", revision="test"),),
    )


def lookup(*rows: tuple[str, str, str, str]) -> ReplacementLookup:
    return ReplacementLookup(dataset=DATASET, items={RING: card(SUBJECT, *rows)})


@pytest.mark.parametrize("question", [
    "云雾护符换成什么戒指，残血加多少攻击？",
    "在鬼武者里，原版的云雾护符被什么替换了？",
    "请问哪枚戒指取代了云雾护符？",
    "云雾护符被换成了哪个护符？血量低于 25% 时攻击力提高多少？",
    "云雾护符换成了什么，有什么效果？",
    "鬼武者：云雾护符换成什么了？",
    "鬼武者 Mod 里，云雾护符被哪枚戒指替换了？",
    "什么装备替换了原版的云雾护符？",
    "What replaces Mistral’s Talisman?",
    "What ring replaces the base game Mistral's Talisman?",
    "In Onimusha, which ring replaces Mistral's Talisman and how much attack power does it give at low HP?",
    "What is MISTRAL'S TALISMAN replaced by in Onimusha?",
    "What is the replacement for Mistral's Talisman? What does it do?",
    "Which ring replaces Mistral’s Talisman? How much does it raise attack power below 25% HP?",
    "Mistral's Talisman 换成什么戒指？",
])
def test_answers_with_the_original_replacement_row_not_a_generated_effect(question):
    item = card(EFFECT, SUBJECT)
    index = ReplacementLookup(dataset=DATASET, items={RING: item})
    result = index.match(question)
    assert result and result[0] == RING and result[1] is item.facts[1]


@pytest.mark.parametrize("question", [
    "云雾护符", "云雾护符有什么效果？", "什么替换了云雾", "什么替换了云雾护符+1",
    "云雾护符换成什么武器", "DLC 云雾护符换成了什么", "谁替换了旧版云雾护符",
    "云雾护符没有被什么替换吗", "云雾护符替换了什么", "云雾护符换成什么？去哪买？",
    "云雾护符换成什么，残血加攻击还能叠加吗", "云雾护符换成什么，满血加多少攻击",
    "云雾护符换成什么，残血减伤多少", "云雾护符换成什么，低于 20% 血量时加多少攻击",
    "云雾护符换成什么，强化+10加多少攻击", "云雾护符换成什么，残血加多少攻击，能卖多少卢恩",
    "What did Mistral's Talisman replace?", "What replaces Mistral's Talisman in Reforged?",
    "What replaces Mistrals Talisman?", "What replaces Mistral's Talisman +10?",
    "What replaces Mistral's Talisman and how much attack does it give at full HP?",
    "What replaces Mistral's Talisman and how much damage reduction does it give at low health?",
    "Which shield replaces Mistral's Talisman?", "What no longer replaces Mistral's Talisman?",
    "What replaces Mistral's Talisman and how much does it cost?",
])
def test_rejects_reverse_direction_wrong_scope_and_unsupported_goals(question):
    assert lookup(EFFECT).match(question) is None


def test_distinguishes_full_health_reduction_from_low_health_attack():
    effect = ("佩戴效果", "Effect", "满血时受到的伤害降低 25%。", "Reduces incoming damage by 25% at full HP.")
    index = lookup(effect)
    assert index.match("云雾护符换成什么，满血减伤多少？")
    assert index.match("What replaces Mistral's Talisman and how much damage reduction does it give at full HP?")
    assert not index.match("云雾护符换成什么，残血减伤多少？")
    assert not index.match("云雾护符换成什么，满血加多少攻击？")


@pytest.mark.parametrize(("zh", "en", "question", "english", "wrong"), [
    ("力气提高 5 点。", "Raises Strength by 5.", "加多少点力气", "how much strength does it grant", "加多少点灵巧"),
    ("精力恢复速度提高 17.7%。", "Increases stamina recovery speed by 17.7%.", "精力恢复速度提高多少",
     "how much does it increase stamina recovery speed", "精力上限提高多少"),
    ("生命值上限提高 8%。", "Raises maximum HP by 8%.", "生命值上限提高多少",
     "how much maximum HP does it grant", "生命值上限提高多少点"),
    ("受到的火属性伤害降低 14%。", "Reduces fire damage taken by 14%.", "火减伤多少",
     "how much fire damage reduction does it give", "物理减伤多少"),
])
def test_direct_bonus_requires_the_right_stat_unit_and_amount_in_both_languages(zh, en, question, english, wrong):
    index = lookup(("佩戴效果", "Effect", zh, en))
    assert index.match("云雾护符换成什么，" + question + "？")
    assert index.match("What replaces Mistral's Talisman and " + english + "?")
    assert not index.match("云雾护符换成什么，" + wrong + "？")
    assert not index.match("云雾护符换成什么，满血时" + question + "？")
    conflict = lookup(("佩戴效果", "Effect", zh, "Raises Strength by 50."))
    assert not conflict.match("云雾护符换成什么，" + question + "？")
    assert not conflict.match("云雾护符换成什么，有什么效果？")


def test_mount_lookup_preserves_the_mechanic_fact_and_does_not_infer_an_equipment_type():
    mount = card(("替换对象", "Replaces", "银色灵马", "Silver Steed"))
    eid = f"er:mechanic:{DATASET}-mount"
    index = ReplacementLookup(dataset=DATASET, items={eid: mount})
    assert index.match("银色灵马换成什么坐骑？") == (eid, mount.facts[0])
    assert not index.match("银色灵马换成什么武器？")


@pytest.mark.parametrize("rows", [
    (), (EFFECT, EFFECT), (("说明", *EFFECT[1:]),), ((*EFFECT[:3], "Raises attack power by 25% below 15% HP."),),
    ((*EFFECT[:3], "Raises attack power by 15% at full HP."),),
    ((*EFFECT[:3], "Reduces incoming damage by 15% below 25% HP."),),
    ((*EFFECT[:3], "Raises attack power by 15% below 25% HP. Unconfirmed."),),
])
def test_compound_effect_requires_one_paired_fact_with_matching_trigger_and_bonus(rows):
    index = lookup(*rows)
    assert index.match("云雾护符换成什么？")
    assert not index.match("云雾护符换成什么戒指，残血加多少攻击？")
    assert not index.match("云雾护符换成什么，有什么效果？")


@pytest.mark.parametrize("rows", [
    (), (("说明", "Note", *SUBJECT[2:]),), (("原版替换位置", "Replaces in DLC", *SUBJECT[2:]),),
    (SUBJECT, (*SLOT, "雾草护符", "Second Talisman")),
    (SUBJECT, ("版本", "Version", "不再替换", "No longer replaces it.")),
    ((*SLOT, "云雾护符", "Unknown"),), ((*SLOT, "云雾护符", "Mistral's Talisman / Other"),),
    ((*SLOT, "云雾护符", "Mistral's Talisman +2"),),
])
def test_absent_superseded_mixed_or_unpaired_replacements_do_not_create_subjects(rows):
    index = ReplacementLookup(dataset=DATASET, items={RING: card(*rows)})
    assert not index.match("云雾护符换成什么")
    assert not index.match("What replaces Mistral's Talisman?")


def test_preserves_exact_upgrade_suffixes_dlc_and_overlapping_names():
    dlc = card(("DLC 替换位置", "Replaces in DLC", "云雾护符 ＋１", "Mistral’s Talisman +1"))
    longer = card((*SLOT, "大云雾护符", "Great Mistral's Talisman"))
    entries = {RING: card(SUBJECT), RING + "-more": dlc, RING + "-large": longer}
    index = ReplacementLookup(dataset=DATASET, items=entries)
    assert index.match("DLC 云雾护符+1 换成什么") == (RING + "-more", dlc.facts[0])
    assert index.match("What replaces Mistral's Talisman + 1?") == (RING + "-more", dlc.facts[0])
    assert index.match("大云雾护符换成什么") == (RING + "-large", longer.facts[0])
    assert not index.match("本体云雾护符+1换成什么")
    assert not index.match("云雾护符+2换成什么")
    assert not index.match("云雾护符和大云雾护符换成什么")
    assert not index.match("What replaces Mistral's Talisman and Great Mistral's Talisman?")


def test_a_list_of_originals_does_not_establish_a_unique_subject():
    merged = card((*SLOT, "云雾护符与月牙护符", "Mistral's Talisman and Crescent Talisman"))
    index = ReplacementLookup(dataset=DATASET, items={RING: merged})
    assert not index.match("云雾护符与月牙护符换成什么")
    assert not index.match("What replaces Mistral's Talisman and Crescent Talisman?")


@pytest.mark.parametrize("other", [
    SUBJECT, (*SLOT, "云雾护符", "Other Charm"), (*SLOT, "另一件", "Mistral’s Talisman"),
])
def test_either_language_can_veto_ambiguity_even_if_one_card_has_more_evidence(other):
    index = ReplacementLookup(dataset=DATASET, items={RING: card(SUBJECT, EFFECT), RING + "-other": card(other)})
    assert not index.match("云雾护符换成什么戒指，残血加多少攻击？")
    assert not index.match("What replaces Mistral's Talisman?")


def test_recognizes_explicit_stages_and_never_guesses_from_a_slug():
    initial = card(("初阶替换位置", "Lv1 replaces", "薄雾刀", "Cloud Knife"))
    later = card(("装备对应", "Variant", "卷云剑二阶替换原版的晨风刀，与卷云剑初阶分别获得。",
                  "Cirrus Lv2 replaces Morning Blade and is acquired separately from Cirrus Lv1."))
    index = ReplacementLookup(dataset=DATASET, items={SWORD: initial, SWORD + "-2": later, SWORD + "-max": later})
    assert index.match("薄雾刀换成哪把武器") == (SWORD, initial.facts[0])
    assert index.match("晨风刀被谁替换") == (SWORD + "-2", later.facts[0])
    assert index.match("What replaces Morning Blade?") == (SWORD + "-2", later.facts[0])
    assert not index.match("卷云剑被什么替换")
    assert not index.match("What replaces Cirrus?")


def test_scope_is_bound_to_valid_owned_entities_not_just_matching_names():
    ash = card(("替换位置", "Replaces", "小鸟的骨灰", "Little Bird Ashes"))
    eid = "er:spirit_ash:garden-guide-cloud"
    index = ReplacementLookup(dataset="garden-guide", items={
        eid: ash, f"er:spirit_ash:{DATASET}-cloud": ash, "er:spirit_ash:garden-guide--cloud": ash, RING: card(SUBJECT),
    })
    assert index.match("小鸟的骨灰换成什么骨灰？") == (eid, ash.facts[0])
    assert not index.match("鬼武者里小鸟的骨灰换成什么骨灰？")
    assert not index.match("云雾护符换成什么？")
    assert not ReplacementLookup(dataset="garden", items={eid: ash}).match("小鸟的骨灰换成什么？")
