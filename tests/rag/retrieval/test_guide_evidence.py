"""Guide-only evidence must come from one owned passage, including explicit qualifiers."""
from types import SimpleNamespace

import pytest

from elden_rag.application.search_projection import description_has_subject_support
from elden_rag.retrieval.guide_text import chinese_question, english_clues, supports_english


def _accepted(query, *passages, terms=(), score=0.64, anchor=False, owner="bell"):
    diagnostics = {"guide_description": True, "description_match_terms": terms}
    if clues := english_clues(query.casefold()):
        diagnostics["guide_english_clues"] = clues
    plan = SimpleNamespace(
        original_query=query, diagnostics=diagnostics, entity_anchor_ids=("bell",) if anchor else (),
        identity_anchor_ids=(),
    )
    evidence = {
        str(i): dict(entity_ids=(owner,), evidence_type="chunk", content_type="item_description",
                     title="潮钟", text="潮钟\n\n" + text)
        for i, text in enumerate(passages)
    }
    item = SimpleNamespace(entity_id="bell", evidence_ids=tuple(evidence),
                           diagnostics={"channel_diagnostics": {"vector": [{"vector_score": score}]}})
    return description_has_subject_support(plan, item, evidence, entity={"name_zh": "潮钟"})


@pytest.mark.parametrize(("request_text", "body"), [
    ("哪些弯刀重击能吸血？", "弯刀的强攻击可以从对方身上吸取生命。"),
    ("我想拿法杖用技能键施法", "在触媒上按战技键就能施放法术。"),
    ("火伤会让敌人积累冻伤吗？", "对敌人造成火焰伤害并累积冻伤。"),
    ("Can I crouch to evade a strike?", "Duck under a swing to avoid the blow."),
    ("Can the spellbook make my bars stay visible?", "This spellbook keeps the HUD visible."),
    ("Which ring boosts range by seventeen percent?", "The ring adds 17% range."),
    ("Which spell adds 40% range to bows?", "It boosts the range of longbows, bows and ballistas by 40%."),
    ("A ward for eight safe frames at 60 fps?", "The ward adds eight invulnerable frames at 60 fps."),
    ("Which shard spends HP?", "The shard consumes your health to cast."),
    ("Which club adds +7% attack?", "The club adds 7% to attack."),
    ("哪个手势不耗蓝？", "白色手势施放时不会消耗专注值。"),
    ("Which song calls birds without spending FP?", "The song summons birds at no FP cost."),
])
def test_colloquial_phrases_have_evidence_even_when_word_boundaries_change(request_text, body):
    assert _accepted(request_text, body)
    assert not _accepted(request_text, body, owner="other", score=0.99)


@pytest.mark.parametrize("text", ["往后跳为啥蹲下？", "这张文书去哪找", "巨矛能吸血么", "哪件能挡箭"])
def test_unanchored_chinese_questions_include_short_predicates(text):
    assert chinese_question(text)


@pytest.mark.parametrize("text", ["上古战神的铠甲", "玛利亚的长枪", "黑色巨剑", "毒", "前方机关 L1"])
def test_names_are_not_questions(text):
    assert not chinese_question(text)


@pytest.mark.parametrize(("query", "text"), [
    ("Which shop gives a guaranteed reward from every dragon?", "The shop gives a reward from some dragons."),
    ("所有巨龙都保证掉落银钥匙吗？", "击败巨龙时，有机会掉落银钥匙。"),
    ("Does a silver axe use no health for its charged skill?", "The silver axe spends health to use its charged skill."),
    ("找不会消耗生命的锤子战技", "锤子战技会扣血。"),
    ("Which fire hammer takes regular stones, no somber stones?", "Upgrade the fire hammer with Somber stones."),
    ("哪种雷电枪不需要失色锻造石？", "这把雷电枪要用失色石来强化。"),
    ("I want 12% damage at full health.", "Gain 12% damage at low health."),
    ("哪枚戒指满血时能提升25%攻击力？", "戒指让血量低于四分之一时的攻击力提升25%。"),
    ("How do I raise the tide at 12:03 in the demo?", "Raise the tide at 03:12 in the demo."),
    ("哪把剑能在五分二十秒的演示中看到？", "演示中在20:05可以看到这把剑。"),
    ("Which storm blast costs 9 FP?", "This storm blast costs 19 FP."),
    ("哪个魔法消耗十五点蓝？", "这个魔法造成十五点伤害。"),
    ("Which rune has 31% range and 7% damage?", "This rune adds 7% range and 31% damage."),
    ("哪枚符文能增加百分之十一的射程？", "这枚符文扩大射程11米。"),
    ("Did the dash change in the launch alpha?", "The dash changed in the final release."),
    ("Do the cold shackles cost HP?", "Cold shackles work without spending any HP."),
    ("哪件能用普通锻造石强化？", "战锤无法用普通锻造石强化，必须用失色石。"),
    ("Can the dagger dodge sideways into a slash?", "The dagger can dodge backward then slash."),
    ("侧闪接蓄力攻击的武器", "长棍的招式里有后撤步、蓄力攻击和格挡。"),
    ("Which boots add nine safe frames?", "The boots add ten invulnerable frames."),
    ("15 FP for what lightning attack?", "The lightning attack costs 15 HP."),
    ("Which cold sword does not consume stamina?", "The cold sword consumes stamina."),
    ("Can this meteor spell be cast without spending FP?", "The meteor spell spends FP."),
    ("哪份铭文不消耗专注值？", "铭文发动时会消耗专注值。"),
    ("Which club gives 7% damage?", "The club gives -7% damage."),
    ("Can the flame charm guarantee a rare drop?", "The flame charm cannot guarantee a rare drop."),
    ("Which blue sword costs 12 FP?", "The green staff costs 12 FP."),
    ("A poison weapon with 7% damage?", "This fire spell adds 7% damage."),
])
def test_specific_or_negative_conditions_cannot_be_ignored(query, text):
    assert not _accepted(query, text, terms=("魔法", "演示", "符文", "雷电", "射程", "锤子", "提升", "攻击力", "巨龙"),
                         score=0.99)


@pytest.mark.parametrize(("query", "text"), [
    ("Which ring adds 7% damage and 31% range?", "This ring adds 31% range and 7% damage."),
    ("找满血能加九成攻击的刀", "刀在血量全满时攻击力提升90%。"),
    ("哪招消耗十六点蓝？", "招式在全部形态都需要16点专注值。"),
    ("What spell works without spending HP?", "This spell works without spending any health."),
    ("不会扣血的巨斧战技？", "巨斧的战技不会消耗生命。"),
    ("哪把镰刀在三分零八秒登场？", "在03:08展示了镰刀的变形。"),
    ("Which crest adds 5FP to my healing costs?", "The crest raises healing costs by 5 FP."),
    ("What dagger can dodge sideways and counter?", "This dagger follows its sidestep with a counter."),
])
def test_qualified_support_accepts_exact_units_and_matching_polarity(query, text):
    assert _accepted(query, text, terms=("巨斧", "战技", "血量", "攻击", "镰刀", "需要"), score=0.7)


def test_same_owner_but_multiple_chunks_cannot_supply_independent_thresholds():
    query = "Which ring gives 18% damage and 9% range?"
    assert not _accepted(query, "The ring gives 18% damage.", "The ring gives 9% range.")
    assert _accepted(query, "The ring gives 18% damage and 9% range.")
    assert _accepted(query, "The ring was found at the docks.", anchor=True)


def test_two_combat_concepts_with_a_literal_clue_survive_weak_vector_scores():
    assert _accepted("战锤重击能吸血吗？", "战锤的强攻击可以吸取生命。", terms=("战锤", "重击", "吸血"), score=0.34)
    assert not _accepted("战锤重击能吸血吗？", "只有战锤能打碎这扇门。", terms=("战锤", "重击", "吸血"), score=0.34)


def test_a_publication_date_alone_does_not_support_a_subject():
    assert not _accepted("2025 年长弓能击退龙吗？", "据 2025 年的展示，猫能爬墙。", terms=("长弓", "2025"), score=0.86)
    assert not _accepted("Which bow can repel dragons in 2025?", "A 2025 guide on how to hide from dragons.")


def test_matching_fp_cost_does_not_hide_a_different_weapon():
    assert not _accepted("哪把剑消耗十二点蓝？", "魔杖战技消耗12点专注值。", terms=("剑消", "消耗", "点蓝"))
    assert _accepted("Which axe costs twelve FP?", "The listed axes cost 12 FP.")


def test_timeline_is_a_locator_only_in_matching_media_context():
    assert _accepted("武器演示八分零七秒是什么？", "实机视频中 08:07 开始为投掷动作。", score=0.4)
    assert not _accepted("武器演示八分零七秒是什么？", "限时挑战的通关记录为 08:07。", score=0.4)
    assert not _accepted("武器演示八分零七秒是什么？", "实机视频中 07:08 开始。", score=0.4)
    assert _accepted("武器演示٠٨:٠٧是什么？", "实机视频中 08:07 开始。", score=0.4)


def test_timestamp_does_not_override_an_explicit_combat_clue():
    assert not _accepted("演示八分零七秒吸血的是啥？", "视频中在 08:07 就换到下一件了。", score=0.8)
    assert _accepted("演示八分零七秒吸血的是啥？", "视频中 08:07 演示了吸取生命。", score=0.45)


@pytest.mark.parametrize(("query", "text"), [
    ("Which quest gives a new pearl after he visits the ruined dock?", "He goes on a quest."),
    ("What class improves the defense of both axes?", "This class can use both swords."),
    ("Can I use the market chart to find all spell costs?", "The chart includes a table of locations."),
    ("Which skill has a return shot after a charged attack?", "The attack changes form on a charged hit."),
])
def test_filler_and_broad_action_words_do_not_validate_unrelated_text(query, text):
    assert not supports_english(english_clues(query.casefold()), text.casefold())
