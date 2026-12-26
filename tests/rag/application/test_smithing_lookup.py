from __future__ import annotations

import pytest

from elden_rag.application.guide_smithing import smithing_guide
from elden_rag.application.smithing_lookup import SmithingLookup
from elden_rag.domain.mod_items import GuideSmithing

from .test_guide_smithing import DATASET, FINAL, GUIDE, MATERIAL, SOMBER_FINAL, items as items


@pytest.fixture
def schedule(items):
    return GuideSmithing.model_validate(smithing_guide(DATASET, items))


@pytest.fixture
def lookup(items, schedule):
    return SmithingLookup(items=items, schedule=schedule)


def _check(items, lookup, question, expected_id, label):
    answer = lookup.match(question)
    assert answer is not None, question
    eid, fact = answer
    assert eid == expected_id, question
    assert fact is next(f for f in items[eid].facts if f.label_en == label), question


def test_all_reviewed_levels_and_numbered_tiers_return_original_card_objects(items, schedule, lookup):
    ordinals = "first second third fourth fifth sixth seventh eighth ninth".split()
    for row in schedule.tiers:
        track = "普通" if row.track == "regular" else "失色"
        for level in range(row.first_level, row.last_level + 1):
            label = "Merchant" if row.requires_elden_beast else "Upgrade range"
            _check(items, lookup, f"{track}武器从+{level - 1}升到+{level}要什么石头？", row.entity_id, label)
            _check(items, lookup, f"Which stone do I need for a {row.track} weapon at +{level}?", row.entity_id, label)
        if row.requires_elden_beast:
            continue
        n = int(row.entity_id.rsplit("-", 1)[1])
        _check(items, lookup, f"修古卖{track}锻造石【{n}】每块多少钱", row.entity_id, "Merchant")
        _check(items, lookup, f"{track}武器到几级无限卖{'一二三四五六七八九'[n - 1]}级石", row.entity_id, "Merchant")
        _check(items, lookup, f"When can I buy the {ordinals[n - 1]} {row.track} smithing stone from Hewg?",
               row.entity_id, "Merchant")
        _check(items, lookup, f"{track}武器升至+{row.last_level}后修古无限卖哪种锻造石", row.entity_id, "Merchant")


@pytest.mark.parametrize(("question", "slug", "label"), [
    ("＋２１ 到 ＋２４ 普通武器要锻造石", "smithing-stone-8", "Upgrade range"),
    ("普通武器 +21 到 +24 锻造石用量", "smithing-stone-8", "Upgrade range"),
    ("常规武器 +6 到 +9 的锻造石消耗量", "smithing-stone-3", "Upgrade range"),
    ("Regular weapon +12 to +15 smithing stone quantity", "smithing-stone-5", "Upgrade range"),
    ("重铸武器二十一到二十四需要多少锻造石？", "smithing-stone-8", "Upgrade range"),
    ("普通武器从十一级强化至十二级用什么石头", "smithing-stone-4", "Upgrade range"),
    ("第六阶锻造石能强化到几级", "smithing-stone-6", "Upgrade range"),
    ("Smithing Stone [4] upgrade range", "smithing-stone-4", "Upgrade range"),
    ("How many stones to upgrade a standard weapon +9 → +12?", "smithing-stone-4", "Upgrade range"),
    ("Which stones for regular +6-+8?", "smithing-stone-3", "Upgrade range"),
    ("失色锻造石（四）可以升到几级", "somber-smithing-stone-4", "Upgrade range"),
    ("修古无限购买失色锻造石9要解锁到几级", "somber-smithing-stone-9", "Merchant"),
    ("重铸八级锻造石修古到+几开卖", "smithing-stone-8", "Merchant"),
    ("Which stones should I buy from Hewg for a regular weapon at +7?", "smithing-stone-3", "Merchant"),
    ("锻造石【二】一块多少卢恩？", "smithing-stone-2", "Merchant"),
    ("普通八级石单价", "smithing-stone-8", "Merchant"),
    ("What level unlocks tier 3 regular smithing stones at Smithing Master Hewg?", "smithing-stone-3", "Merchant"),
    ("How much does the 2nd somber smithing stone cost at Hewg?", "somber-smithing-stone-2", "Merchant"),
    ("When does Hewg sell unlimited somber smithing stone [9]?", "somber-smithing-stone-9", "Merchant"),
    ("Reforged: Hewg’s price for Somber Smithing Stone [ 7 ]?", "somber-smithing-stone-7", "Merchant"),
])
def test_distinguishes_a_stone_number_from_a_weapon_level(items, lookup, question, slug, label):
    _check(items, lookup, question, MATERIAL + slug, label)


@pytest.mark.parametrize(("question", "eid"), [
    ("古龙岩锻造石什么时候才能无限购买", FINAL),
    ("失色古龙岩锻造石在修古那里多少钱", SOMBER_FINAL),
    ("古龙岩失色锻造石击败艾尔登之兽后才能无限购买吗", SOMBER_FINAL),
    ("普通武器最后一级要什么锻造石", FINAL),
    ("普通武器从+24到+25材料价格", FINAL),
    ("失色武器+9→+10要多少卢恩", SOMBER_FINAL),
    ("Hewg's price for an ancient dragon smithing stone", FINAL),
    ("When can I buy a Somber Ancient Dragon Smithing Stone?", SOMBER_FINAL),
])
def test_final_upgrade_links_its_card_and_does_not_claim_a_level_unlock(items, lookup, question, eid):
    _check(items, lookup, question, eid, "Merchant")


@pytest.mark.parametrize(("question", "label"), [
    ("普通武器 +2 到 +5 要几块锻造石", "Unlimited stock"),
    ("失色武器从+6升到+10购买材料要多少卢恩", "Unlimited stock"),
    ("Which stones do I need for a somber weapon from +5 to +7?", "Unlimited stock"),
    ("修古如何解锁无限购买锻造石", "Unlimited stock"),
    ("普通武器从零升到满级要多少卢恩", "Full purchase cost"),
    ("失色武器+0到+10全部材料要多少钱", "Full purchase cost"),
    ("How much does it cost to max out a regular weapon?", "Full purchase cost"),
])
def test_only_full_plans_surface_full_purchase_totals(items, lookup, question, label):
    _check(items, lookup, question, GUIDE, label)


@pytest.mark.parametrize("question", [
    "", "普通武器+1", "失色锻造石【9】", "Smithing Stone [3]", "what is a smithing stone [4]?",
    "武器+4要什么石头", "普通武器和失色武器从+2到+4要多少锻造石", "九级石多少钱", "普通失色锻造石3价格",
    "失色锻造石10价格", "普通锻造石9价格", "锻造石【0】修古卖多少钱", "锻造石09每块多少钱",
    "somber smithing stone [11] price", "what does the 2th somber stone cost?", "Smithing stone 1 and 2 prices",
    "失色武器+11要什么石头", "普通武器+26要多少材料", "普通武器+0需要多少材料", "普通武器+4到+4要什么材料",
    "普通武器-1到+2需要什么石头", "普通武器+2.5到+3要什么石头", "普通武器+5到+3用什么锻造石",
    "普通武器+3 +4需要多少材料", "普通武器+1到+2到+4材料价格", "普通武器+6用锻造石【4】吗",
    "失色武器+8修古解锁失色锻造石9吗", "普通武器升到+5修古无限卖几级石", "失色武器+10解锁古龙岩失色锻造石吗",
    "修古卖古龙岩锻造石【9】吗", "击败艾尔登之兽后修古解锁普通锻造石1吗", "古龙岩锻造石在哪里掉落",
    "原版失色锻造石9价格", "旧版重铸锻造石一多少钱", "Reforged 2.3.4.1 somber smithing stone [2] price",
    "咖列卖锻造石1多少钱", "门卫葛托克卖古龙岩锻造石多少钱", "How much is Smithing Stone [2] at Kalé?",
    "What does Gostoc charge for an ancient dragon smithing stone?", "Where does somber smithing stone 6 drop?",
    "How can I craft smithing stone [7]?", "How many smithing stones for Moonveil +5?", "普通武器+15属性攻击力",
    "普通武器+9伤害需要多少锻造石", "失色武器+4强化工费", "somber weapon +6 attack power",
    "Somber smithing stone +10 price", "失色武器+3用几块石头打折", "修古的锻造石1还有库存吗",
    "锻造石3块多少钱", "修古的锻造石1失色锻造石单价",
    "普通武器 +9 到 +12 锻造石库存数量", "失色武器+6升到+7锻造石掉落数量",
])
def test_no_guess_for_ambiguous_out_of_scope_or_impossible_questions(lookup, question):
    assert lookup.match(question) is None


def test_disabled_or_mismatched_schedule_cannot_supply_an_answer(items, schedule):
    question = "修古卖锻造石【2】多少钱"
    assert SmithingLookup(items=items, schedule=None).match(question) is None
    other = schedule.model_copy(update={"revision": "another revision"})
    assert SmithingLookup(items=items, schedule=other).match(question) is None
    items.pop(MATERIAL + "smithing-stone-2")
    assert SmithingLookup(items=items, schedule=schedule).match(question) is None
