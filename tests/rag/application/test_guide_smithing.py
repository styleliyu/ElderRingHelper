from __future__ import annotations

import pytest

from elden_rag.application.guide_smithing import smithing_guide
from elden_rag.domain.mod_items import ModAcquisition, ModItem, ModItemFact, ModItemSource


DATASET = "reforged-guide"
GUIDE = "er:mechanic:reforged-guide-armament-upgrading"
HEWG = "er:npc:reforged-guide-smithing-master-hewg"
MATERIAL = "er:material:reforged-guide-"
FIRST = MATERIAL + "smithing-stone-1"
SECOND = MATERIAL + "smithing-stone-2"
SOMBER = MATERIAL + "somber-smithing-stone-9"
FINAL = MATERIAL + "ancient-dragon-smithing-stone"
SOMBER_FINAL = MATERIAL + "somber-ancient-dragon-smithing-stone"
SOURCE = "https://err.fandom.com/wiki/Armament_Upgrading"
REVISION = "2025-01-01 · r17"


def _fact(zh: str, en: str, z: str, e: str) -> ModItemFact:
    return ModItemFact(label_zh=zh, label_en=en, value_zh=z, value_en=e)


def _card(section: str, *facts: ModItemFact, zh: str = "示例", en: str = "Example") -> ModItem:
    source = ModItemSource(url=SOURCE, locator="ERR Wiki · Armament Upgrading · " + section, revision=REVISION)
    routes = tuple(ModAcquisition(method="merchant", evidence_zh=f.value_zh, evidence_en=f.value_en)
                   for f in facts if f.label_en == "Merchant")
    return ModItem(summary_zh=zh, summary_en=en, facts=facts, sources=(source,),
                   acquisition_types=tuple(a.method for a in routes), acquisition_evidence=routes)


@pytest.fixture
def items() -> dict[str, ModItem]:
    # Deliberately different prices ensure the projection reads its own edition's evidence.
    guide = _card(
        "Upgrade rules · Smithing Master Hewg · Kalé · Enemy Drops",
        _fact("低等级消耗", "Low-level discounts", "消耗降低 25%。", "Costs 25% less."),
        _fact("无限购买", "Unlimited stock", "先用任意一把武器升完该阶，再向铁匠修古购买。",
              "Finish a tier with any weapon to buy its stones from Smithing Master Hewg."),
        _fact("满级材料预算", "Full purchase cost",
              "全部材料向修古购买时，普通武器 +25 共需 37400 卢恩，失色武器 +10 共需 32000 卢恩。"
              "两种古龙岩锻造石都要击败艾尔登之兽后才可无限购买。",
              "Buying every stone costs 37400 runes to reach regular +25 or 32000 for somber +10. "
              "Both ancient dragon stones have unlimited stock after defeating the Elden Beast."),
        zh="重铸取消武器强化工费。普通武器每级要 3 块锻造石，同一阶升 3 级共 9 块。"
           "失色武器每级要 3 块对应阶的失色锻造石。最终一级改用古龙岩锻造石。",
        en="Reforged removes the rune fee for upgrades. Regular weapons need three stones per level, "
           "or nine per tier. Somber weapons need three per tier. The last upgrade uses an ancient dragon stone.",
    )
    hewg = _card(
        "Smithing Master Hewg",
        _fact("解锁示例", "Example", "普通武器升至 +3 即可解锁无限购买锻造石【1】，每块 100 卢恩。",
              "A regular weapon at +3 unlocks unlimited Smithing Stone [1] purchases for 100 runes each."),
        _fact("古龙岩", "Ancient stones", "击败艾尔登之兽后，古龙岩锻造石和古龙岩失色锻造石均可无限购买，每块 5000 卢恩。",
              "After the Elden Beast, Ancient Dragon Smithing Stones and Somber Ancient Dragon Smithing Stones "
              "have unlimited stock at 5000 runes each."),
    )
    cards = {GUIDE: guide, HEWG: hewg}
    shop = _fact("商店货源", "Shop", "门卫葛托克出售，每块 999 卢恩。", "Sold by Gostoc for 999 runes each.")
    for somber in (True, False):
        track, weapon, base = ("somber", "失色武器", MATERIAL + "somber-") if somber else ("regular", "普通武器", MATERIAL)
        limit, quantity = (10, 3) if somber else (25, 9)
        for n in reversed(range(1, 10 if somber else 9)):
            level = n if somber else n * 3
            levels = f"+{n}" if somber else f"+{level - 2} → +{level}"
            unit = n * (200 if somber else 100)
            cards[base + f"smithing-stone-{n}"] = _card(
                f"Smithing Stone Prices · Tier {n}", shop,
                _fact("商店购买", "Merchant",
                      f"任意{weapon}升至 +{level} 后，铁匠修古无限供应。每块 {unit} 卢恩，买齐该阶需 {unit * quantity} 卢恩。",
                      f"Upgrade any {track} weapon to +{level} for unlimited stock at Smithing Master Hewg. "
                      f"Pay {unit} runes each or {unit * quantity} for the tier."),
                _fact("强化区间", "Upgrade range", f"{weapon} {levels}，每级 3 块，该阶合计 {quantity} 块。",
                      f"Upgrades a {track} weapon through {levels}. Three per level, {quantity} for this tier."),
            )
        cards[base + "ancient-dragon-smithing-stone"] = _card(
            "Smithing Master Hewg · Ancient", shop,
            _fact("商店购买", "Merchant", "击败艾尔登之兽后，铁匠修古无限供应，每块 5000 卢恩。",
                  "After defeating the Elden Beast, buy unlimited stones from Smithing Master Hewg for 5000 runes each."),
            zh=f"将{weapon}从 +{limit - 1} 强化到 +{limit}，不另收卢恩工费。",
            en=f"Completes a {track} weapon’s final upgrade from +{limit - 1} to +{limit} without a rune fee.",
        )
    return cards


def test_projects_a_single_linkable_table_from_bilingual_evidence(items):
    items["er:material:reforged-guide-other"] = _card("Whetblade Fragment")
    result = smithing_guide(DATASET, items)
    assert result is not None
    tiers = result.pop("tiers")
    assert result == {"guide_id": GUIDE, "revision": REVISION, "source_url": SOURCE}
    assert [t["entity_id"] for t in tiers] == [
        *(MATERIAL + f"smithing-stone-{n}" for n in range(1, 9)), FINAL,
        *(MATERIAL + f"somber-smithing-stone-{n}" for n in range(1, 10)), SOMBER_FINAL,
    ]
    assert tiers[1] == {
        "entity_id": SECOND, "track": "regular", "first_level": 4, "last_level": 6,
        "per_level": 3, "unit_runes": 200, "requires_elden_beast": False,
    }
    assert tiers[-1] == {
        "entity_id": SOMBER_FINAL, "track": "somber", "first_level": 10, "last_level": 10,
        "per_level": 1, "unit_runes": 5000, "requires_elden_beast": True,
    }
    for track, expected, limit in (("regular", 37400, 25), ("somber", 32000, 10)):
        rows = [t for t in tiers if t["track"] == track]
        levels = [t for t in rows for _ in range(t["first_level"], t["last_level"] + 1)]
        assert len(levels) == limit
        assert [t["requires_elden_beast"] for t in levels] == [False] * (limit - 1) + [True]
        assert sum(t["per_level"] * t["unit_runes"] for t in levels) == expected
    assert smithing_guide("other-guide", items) is None


@pytest.mark.parametrize("eid", [GUIDE, HEWG, FIRST, SECOND, SOMBER, FINAL, SOMBER_FINAL])
def test_missing_or_misclassified_card_disables_whole_guide(items, eid):
    items["er:item:reforged-guide-wrong-kind"] = items.pop(eid)
    assert smithing_guide(DATASET, items) is None


@pytest.mark.parametrize("eid", [GUIDE, HEWG, FIRST, SOMBER, FINAL, SOMBER_FINAL])
def test_rejects_a_second_card_claiming_the_same_role(items, eid):
    items["er:material:reforged-guide-copy"] = items[eid]
    assert smithing_guide(DATASET, items) is None


@pytest.mark.parametrize("source_change", [
    {"revision": "2025-01-01 · r18"},
    {"url": SOURCE + "?oldid=17"},
    {"locator": "ERR Wiki · Armament Upgrading · Smithing Stone Prices · Tier 3"},
])
@pytest.mark.parametrize("append", [False, True])
def test_rejects_mixed_versions_and_ambiguous_sources(items, source_change, append):
    item = items[SECOND]
    changed = item.sources[0].model_copy(update=source_change)
    sources = item.sources + (changed,) if append else (changed,)
    items[SECOND] = item.model_copy(update={"sources": sources})
    assert smithing_guide(DATASET, items) is None


@pytest.mark.parametrize(("eid", "old", "new"), [
    (GUIDE, "37400", "37401"), (GUIDE, "32000", "31999"), (GUIDE, "regular +25", "regular +24"),
    (GUIDE, "先用任意", "不得用任意"), (GUIDE, "three stones", "four stones"),
    (GUIDE, "Both ancient", "Only regular ancient"),
    (HEWG, "100 runes", "200 runes"), (HEWG, "每块 5000", "每块 4000"),
    (SECOND, "+4 → +6", "+3 → +6"), (SECOND, "该阶合计 9", "该阶合计 8"),
    (SECOND, "Three per level", "One per level"), (SECOND, "升至 +6", "升至 +5"),
    (SECOND, "每块 200", "每块 0"), (SECOND, "每块 200", "每块 0200"),
    (SECOND, "每块 200", "每块 ２００"), (SECOND, "每块 200", "每块 999999999999"),
    (SECOND, "Pay 200", "Pay 300"), (SECOND, "1800", "1799"),
    (SECOND, "铁匠修古", "商人咖列"), (SECOND, "Smithing Master Hewg", "Kalé"),
    (SECOND, "Merchant", "Shop 1"), (SECOND, "Upgrade range", "Old upgrade range"),
    (SOMBER, "失色武器", "普通武器"), (SOMBER, "5400", "5300"),
    (SOMBER, "through +9", "through +8"), (FINAL, "击败艾尔登之兽后", "击败艾尔登之兽前"),
    (FINAL, "5000", "100000"), (FINAL, "+24", "+23"), (SOMBER_FINAL, "+10", "+11"),
    (SOMBER_FINAL, "5000 runes", "4500 runes"), (SOMBER_FINAL, "without", "with"),
])
def test_conflict_is_rejected_even_when_the_acquisition_quotes_it(items, eid, old, new):
    raw = items[eid].model_dump_json()
    assert old in raw
    items[eid] = ModItem.model_validate_json(raw.replace(old, new))
    assert smithing_guide(DATASET, items) is None


@pytest.mark.parametrize("eid", [GUIDE, HEWG, SECOND, SOMBER, FINAL])
@pytest.mark.parametrize("partial_label", [False, True])
def test_rejects_duplicate_and_partially_duplicate_fact_labels(items, eid, partial_label):
    card = items[eid]
    fact = card.facts[-1]
    if partial_label:
        fact = fact.model_copy(update={"label_zh": "旧资料"})
    items[eid] = card.model_copy(update={"facts": (*card.facts, fact)})
    assert smithing_guide(DATASET, items) is None


def test_unreviewed_or_alternate_merchant_cannot_supply_the_price(items):
    item = items[SECOND]
    items[SECOND] = item.model_copy(update={"acquisition_types": (), "acquisition_evidence": ()})
    assert smithing_guide(DATASET, items) is None
    other = item.facts[0]
    acquisition = ModAcquisition(method="merchant", evidence_zh=other.value_zh, evidence_en=other.value_en)
    items[SECOND] = item.model_copy(update={"acquisition_evidence": (acquisition,)})
    assert smithing_guide(DATASET, items) is None
