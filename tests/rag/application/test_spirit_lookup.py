"""A spirit redirect must have one same-guide, bilingual witness for the entire question."""
from __future__ import annotations

import pytest

from elden_rag.application.spirit_lookup import SpiritLookup, spirit_description
from elden_rag.domain.mod_items import ModItem, ModItemFact, ModItemSource

pytestmark = pytest.mark.synthetic_contract

SPIRIT = "er:spirit_ash:garden-guide-keepers"
OTHER = "er:spirit_ash:garden-guide-other"
SPELL = "er:sorcery:garden-guide-glow"
RULE = "er:mechanic:garden-guide-rules"
SKILL = "er:ash_of_war:garden-guide-signal"
ZH = "召唤两名守卫。一名使用冰刺。激怒后，远处的守卫会用晨辉照明并帮你少量回蓝。"
EN = "Call two guards. One uses Ice Spike. Enrage them for Morning Glow and a small FP recovery from the caster."
QUERY = "Which spirit uses Morning Glow and restores FP when enraged?"
SOURCE = ModItemSource(url="https://guide.example/spirits", locator="Spirit actions", revision="v2")
GENERAL = ModItemFact(label_zh="召唤与激怒", label_en="Summon and enrage",
                      value_zh="激怒消耗两倍 FP，恢复最大生命值的 10%。",
                      value_en="Enrage costs twice the initial FP and restores 10% HP.")


def card(zh=ZH, en=EN, *, facts=(GENERAL,)):
    return ModItem(summary_zh=zh, summary_en=en, facts=facts, sources=(SOURCE,))


def lookup(*, spirit=None, spell=SPELL, others=None, data=None, names=None, english=None):
    items = {SPIRIT: spirit or card(), RULE: card(), spell: card("照明。", "Illumination.")}
    items.update(others or {})
    zh = {SPIRIT: "清晨守卫", OTHER: "夜晚守卫", RULE: "灵体规则", spell: "晨辉", SKILL: "战灰：金铃"}
    en = {SPIRIT: "Morning Guards", OTHER: "Night Guards", RULE: "Spirit Rules",
          spell: "Morning Glow", SKILL: "Ash of War: Golden Bell"}
    return SpiritLookup("garden-guide", data if data is not None else items,
                        {**zh, **(names or {})}, {**en, **(english or {})})


@pytest.mark.parametrize("query", [
    QUERY,
    "Which spirit ash casts the spell Morning Glow and restores some FP when enraged?",
    "What summon can replenish your focus points and cast Morning Glow after Spirit Fury?",
    "What ashes use Morning Glow and regenerate FP while enraged?",
    "Which spirit restores FP and uses Morning Glow?",
    "Which spirit casts Morning Glow when enraged?",
    "Which spirit grants FP recovery on enrage?",
    "What ashes regen FP and cast Morning Glow after enraging them?",
    "Which spirit summons two guards and casts Morning Glow on enrage?",
    "Which spirit summons 2 guards and gives back FP while enraged?",
    "哪种骨灰激怒后能用晨辉照明并帮你少量回蓝？",
    "哪个灵体激怒后会放晨辉并恢复专注值？",
    "哪个灵体被激怒时能帮我回蓝？",
    "什么骨灰在进入狂怒状态后施放「晨辉」并恢复ＦＰ？",
    "哪份骨灰召唤两名守卫，激怒后会用晨辉回蓝？",
    "召唤２个守卫，激怒后用晨辉并恢复FP的是哪个灵体？",
    "会用晨辉照明并少量回蓝的是哪种骨灰",
    "能召唤两个守卫、激怒后会放晨辉还能回蓝的骨灰叫什么？",
    "哪种骨灰激怒后会使用魔法晨辉，帮玩家恢复一点专注值？",
    "哪个灵体激怒后用晨辉来恢复少量 FP？",
    "重铸 哪种骨灰激怒后使用 ＭＯＲＮＩＮＧ　ＧＬＯＷ 并回蓝？",
])
def test_accepts_only_all_requested_traits_from_one_summary(query):
    result = lookup().match(query)
    assert result == (SPIRIT, spirit_description(card()))
    _, fact = result
    assert (fact.value_zh, fact.value_en) == (ZH, EN)
    assert (fact.label_zh, fact.label_en) == ("灵体特性", "Spirit traits")


@pytest.mark.parametrize("query", [
    "", "Which spirit?", "Morning Glow", "Which spirit casts Morning Glow?",
    "Which spirit recovers FP?", "Which spirit enters fury?", "激怒后回蓝", "哪个骨灰会晨辉",
    "Which spell uses Morning Glow and restores FP when enraged?",
    "Which spirit uses Morning Glow and restores HP when enraged?",
    "Which spirit can cast Morning Glow and restore FP while passive?",
    "Which spirit uses Morning Glow or restores FP when enraged?",
    "Which spirit uses Morning Glow and does not restore FP when enraged?",
    "Which spirit uses Morning Glow and loses FP when enraged?",
    "Which spirit immediately uses Morning Glow when enraged?",
    "Which spirit uses Morning Glow at two FP when enraged?",
    "Which spirit uses Morning Glow and restores 10 FP when enraged?",
    "Which spirit uses Morning Glow and restores FP for 10 seconds when enraged?",
    "Which spirit restores stamina and FP when enraged?",
    "Which spirit uses Ice Spike and restores FP when enraged?",
    "Which spirit uses Morning Glow Token and restores FP when enraged?",
    "Which spirit uses Morning Glowing and restores FP when enraged?",
    "Which spirit uses Morning Glow incantation and restores FP when enraged?",
    "Which spirit calls three guards and restores FP when enraged?",
    "Which spirit summons 2 birds and restores FP when enraged?",
    "Which spirit uses Morning Glow and restores FP in phase 2 when enraged?",
    "哪种骨灰没恢复专注值但激怒后放晨辉？",
    "哪种骨灰激怒后不会用晨辉回蓝？",
    "哪种骨灰召唤三名守卫，激怒会用晨辉回蓝？",
    "哪种骨灰召唤两名士兵，激怒会用晨辉回蓝？",
    "哪种骨灰激怒后用晨辉或回蓝", "哪个灵体激怒后消耗FP", "激怒消耗1040FP的骨灰会晨辉回蓝吗",
    "哪种骨灰的被动状态放晨辉恢复FP", "哪种骨灰激怒后用晨辉大量恢复FP", "晨辉回蓝的骨灰哪里掉",
    "Which spirit uses Morning Glow and restores FP when enraged?" + " " * 241,
])
def test_unsupported_queries_fall_back(query):
    assert lookup().match(query) is None


@pytest.mark.parametrize(("zh", "en"), [
    (ZH.replace("两名", "三名"), EN),
    (ZH, EN.replace("two guards", "four guards")),
    (ZH, EN.replace("two guards", "guards")),
    (ZH.replace("激怒后", "被动时"), EN),
    (ZH.replace("晨辉", "别的法术"), EN),
    (ZH, EN.replace("Morning Glow", "Ice Spike")),
    (ZH, EN.replace("FP recovery", "HP recovery")),
    (ZH.replace("少量回蓝", "恢复生命"), EN),
    (ZH.replace("会用", "不会用"), EN),
    (ZH, EN.replace("a small FP recovery", "no FP recovery")),
    ("平时会使用晨辉。激怒后回蓝。", "Casts Morning Glow while passive. Restores FP when enraged."),
    ("激怒后使用晨辉。平时回蓝。", "When enraged, casts Morning Glow. Restores FP while passive."),
    ("激怒后用晨辉消耗FP并回复生命。", "When enraged, uses Morning Glow and spends FP to restore HP."),
    ("激怒后使用晨辉，但需要其他道具回蓝。", "When enraged, uses Morning Glow but needs a potion to recover FP."),
    ("激怒后使用晨辉并为敌人回蓝。", "When enraged, uses Morning Glow and restores FP for enemies."),
    ("激怒后使用晨辉。激怒后也会回蓝。", "On enrage, uses Morning Glow. On enrage, restores FP."),
    ("激怒后用晨辉回蓝。", "On enrage, casts Morning Glow and restores FP." + "x" * 800),
])
def test_bilingual_correspondence_quantity_and_positive_scope_are_required(zh, en):
    assert lookup(spirit=card(zh, en)).match(QUERY) is None


def test_generic_fury_fp_cost_and_merchant_note_are_not_spirit_traits():
    note = ModItemFact(label_zh="商店", label_en="Shop", value_zh=ZH, value_en=EN)
    plain = card("激怒后触发防御。", "When enraged, guards.", facts=(GENERAL, note))
    index = lookup(spirit=plain)
    assert index.match(QUERY) is None
    assert index.match("哪份骨灰激怒后能恢复FP？") is None


def test_cannot_merge_two_partial_witnesses_and_ties_abstain():
    cast = card("激怒后使用晨辉。", "When enraged, uses Morning Glow.")
    heal = card("激怒后回复专注值。", "Restores FP when enraged.")
    split = lookup(spirit=cast, others={OTHER: heal})
    assert split.match(QUERY) is None
    assert split.match("哪个灵体激怒后回复FP？") == (OTHER, spirit_description(heal))
    assert split.match("Which spirit casts Morning Glow on enrage?") == (SPIRIT, spirit_description(cast))
    assert lookup(others={OTHER: card()}).match(QUERY) is None
    assert lookup(others={OTHER: heal}).match(QUERY) == (SPIRIT, spirit_description(card()))


def test_two_valid_spirits_can_be_disambiguated_only_by_a_supported_count():
    three = card(ZH.replace("两名", "三名"), EN.replace("two guards", "three guards"))
    index = lookup(others={OTHER: three})
    assert index.match(QUERY) is None
    assert index.match("哪种骨灰召唤三名守卫，激怒后放晨辉回复FP") == (OTHER, spirit_description(three))
    assert index.match("Which spirit summons two guards and restores FP when enraged?")[0] == SPIRIT


@pytest.mark.parametrize("spell", [
    "er:item:garden-guide-glow", "er:sorcery:other-guide-glow", "er:sorcery:garden-guide-",
    "er:sorcery:garden-guide-bad:id", "er:mechanic:garden-guide-glow",
])
def test_spell_requires_a_local_ability_card(spell):
    assert lookup(spell=spell).match(QUERY) is None


def test_ambiguous_and_untranslated_titles_do_not_identify_a_power():
    extra = "er:incantation:garden-guide-glow"
    for zh, en in (("晨辉", "Unknown"), ("异名", "Morning Glow"), ("晨辉", "Morning Glow")):
        assert lookup(others={extra: card()}, names={extra: zh}, english={extra: en}).match(QUERY) is None
    assert lookup(english={SPELL: None}).match(QUERY) is None
    assert lookup(english={SPIRIT: None}).match(QUERY) is None
    assert lookup(names={SPIRIT: ""}).match(QUERY) is None


def test_ability_names_come_from_the_current_catalog_and_support_paired_ash_prefixes():
    changed = card("激怒后触发攻势，立即发动金铃。", "On enrage, the guard immediately uses Golden Bell.")
    index = lookup(spirit=changed, others={SKILL: card()})
    assert index.match("Which spirit uses Golden Bell on enrage?") == (SPIRIT, spirit_description(changed))
    assert index.match("哪份骨灰激怒后发动金铃") == (SPIRIT, spirit_description(changed))
    assert index.match("哪份骨灰激怒后立即发动金铃") == (SPIRIT, spirit_description(changed))
    assert index.match("Which spirit immediately uses Golden Bell on enrage?") == (SPIRIT, spirit_description(changed))
    assert index.match("Which spirit uses Golden Bell and restores FP on enrage?") is None
    assert lookup(spirit=changed, others={SKILL: card()}, english={SKILL: "Golden Bell"}).match(
        "Which spirit uses Golden Bell on enrage?"
    ) is None


def test_phase_transition_must_be_directional():
    right = card("平时使用第一阶段动作，激怒后切换到第二阶段的招式。",
                 "Spirit Fury switches it from the first-phase moveset to the second.")
    wrong = card("激怒后从第二阶段切换到第一阶段。", "When enraged, changes from phase two to phase one.")
    q = "Which spirit switches to the second-phase moveset when enraged?"
    assert lookup(spirit=right).match(q) == (SPIRIT, spirit_description(right))
    assert lookup(spirit=right).match("哪个灵体激怒后进入二阶段") == (SPIRIT, spirit_description(right))
    assert lookup(spirit=wrong).match(q) is None


def test_summaries_can_be_displayed_only_within_both_fact_limits():
    item = card(ZH.ljust(800, "。"), EN.ljust(800, "."))
    assert spirit_description(item).value_zh == item.summary_zh
    assert spirit_description(item).value_en == item.summary_en
    assert spirit_description(card(ZH.ljust(801, "。"), EN)) is None
    assert spirit_description(card(ZH, EN.ljust(801, "."))) is None
