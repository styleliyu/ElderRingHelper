from __future__ import annotations

from dataclasses import replace
from itertools import combinations

import pytest
from pydantic import ValidationError

from elden_rag.application.guide_outfits import guide_outfits
from elden_rag.domain.mod_items import GuideOutfit, ModItem, ModItemFact, ModItemSource
from elden_rag.storage.guide_links import GuideLink


GUIDE = "onimusha-guide"
C, A, L = (f"er:armor:{GUIDE}-{slug}" for slug in ("vest", "mitts", "boots"))
SLOTS = (("身体", "Chest"), ("手部", "Arms"), ("腿部", "Legs"))
SHOP = ModItemSource(url="https://eronimusha.wiki.gg/wiki/Onimusha_Shop", locator="Shop", revision="Wiki 8 · 2026-01-01")


def fact(zh: str, en: str, value: str, english: str) -> ModItemFact:
    return ModItemFact(label_zh=zh, label_en=en, value_zh=value, value_en=english)


def unit(amount: str = "12,000") -> ModItemFact:
    return fact("单件售价", "Unit price", f"在圆桌厅堂的鬼武者商店购买，单件 {amount} 卢恩。",
                f"Buy at the Onimusha Shop at Roundtable Hold for {amount} runes per piece.")


def outfit(
    zh_suffix: tuple[str, ...] = ("", "", ""), en_suffix: tuple[str, ...] = ("", "", ""),
    ids: tuple[str, ...] = (C, A, L),
):
    names = dict(zip(ids, (n + s for n, s in zip(("薄雾铠甲", "薄雾护手", "薄雾腿甲"), zh_suffix))))
    english = dict(zip(ids, (n + s for n, s in zip(("Mist Armor", "Mist Gauntlets", "Mist Greaves"), en_suffix))))
    evidence = ("、".join(names.values()), ", ".join(english.values()))
    title = english[ids[0]]
    source = ModItemSource(
        url="https://eronimusha.wiki.gg/wiki/" + title.replace(" ", "_"),
        locator=f"Elden Ring × Onimusha Wiki contributors · {title} · CC BY-SA 4.0",
        revision="Wiki 7 · 2026-01-01",
    )
    cards = {eid: ModItem(
        summary_zh="三件防具。", summary_en="Three pieces of armor.", sources=(SHOP, source),
        facts=(fact("装备部位", "Slot", *slot), unit(), fact("同套部件", "Matching pieces", *evidence),
               fact("适用版本", "Version", "鬼武者 8 · Wiki 资料", "Onimusha 8 · Wiki reference"),
               fact("开局出身", "Starting class", "驭风开局装备", "Yūki starting equipment")),
    ) for eid, slot in zip(ids, SLOTS)}
    links = [GuideLink(
        b, a, "related", b, *evidence, None, None,
        names[b], english[b], "armor", names[a], english[a], "armor",
    ) for a, b in combinations(ids, 2)]
    return cards, names, english, links


def edit(card: ModItem, index: int, replacement: ModItemFact | None) -> ModItem:
    facts = list(card.facts)
    if replacement:
        facts[index] = replacement
    else:
        del facts[index]
    return card.model_copy(update={"facts": tuple(facts)})


@pytest.mark.parametrize("change", ["missing", "duplicate", "order", "price", "class"])
def test_outfit_response_rejects_incomplete_or_ambiguous_pieces(change):
    value = guide_outfits(GUIDE, *outfit())[C]
    assert GuideOutfit.model_validate(value).model_dump(mode="json") == value
    members = value["members"]
    if change == "missing":
        members.pop()
    elif change == "duplicate":
        members[1]["entity_id"] = members[0]["entity_id"]
    elif change == "order":
        members.reverse()
    elif change == "price":
        members[0]["unit_runes"] = True
    else:
        value["starting_class_en"] = None
    with pytest.raises(ValidationError):
        GuideOutfit.model_validate(value)


def test_shares_ordered_verified_members_and_extracts_only_the_bilingual_class_name():
    cards, names, english, edges = outfit()
    source = cards[C].sources[1].model_copy(update={"revision": "Consulted 2025-12-31"})
    cards[C] = cards[C].model_copy(update={"sources": (source,)})
    edges[-1] = replace(edges[-1], qualifier_zh="薄雾铠甲同套部件，分别占用手部和腿部栏。",
                        qualifier_en="Matching arm and leg pieces from the Mist Armor set.")
    by_id = guide_outfits(GUIDE, dict(reversed(cards.items())), names, english, iter(edges))
    assert set(by_id) == {C, A, L}
    assert by_id[C] is by_id[A] is by_id[L]
    assert by_id[C] == {
        "members": [
            {"entity_id": eid, "slot": slot, "name_zh": names[eid], "name_en": english[eid], "unit_runes": 12000}
            for eid, slot in ((C, "chest"), (A, "arms"), (L, "legs"))
        ],
        "starting_class_zh": "驭风", "starting_class_en": "Yūki",
    }


@pytest.mark.parametrize(("index", "replacement"), [
    (0, fact("装备部位", "Slot", "身体", "Chest")), (0, fact("装备部位", "Slot", "手部", "Chest")),
    (1, None), (1, unit("0")), (1, unit("12,00")), (1, unit("15,000")),
    (1, unit().model_copy(update={"value_en": unit("15,000").value_en})),
    (1, unit().model_copy(update={"value_en": "12,000 runes per bundle."})),
    (1, unit().model_copy(update={"label_en": "Set price"})),
    (2, None), (2, fact("同套部件", "Matching pieces", "薄雾铠甲、薄雾护手、薄雾腿甲", "Mist Armor")),
    (3, fact("适用版本", "Version", "鬼武者 8 · Wiki 资料", "Onimusha 9 · Wiki reference")),
    (3, fact("适用版本", "Version", "鬼武者 9 · Wiki 资料", "Onimusha 9 · Wiki reference")),
])
def test_no_price_or_set_inferred_from_shared_shop_source_when_a_piece_is_inconsistent(index, replacement):
    cards, names, english, edges = outfit()
    cards[A] = edit(cards[A], index, replacement)
    assert not guide_outfits(GUIDE, cards, names, english, edges)


@pytest.mark.parametrize("change", [
    {"url": "https://eronimusha.wiki.gg/wiki/Mist_Armor_MAX"},
    {"url": "https://eronimusha.wiki.gg.example.org/wiki/Mist_Armor"},
    {"locator": "Elden Ring × Onimusha Wiki contributors · Mist Armor Lv2 · CC BY-SA 4.0"},
    {"revision": "Wiki 33 · 2026-01-01"}, {"revision": "Unknown"},
])
def test_equipment_page_and_explicit_revision_must_agree(change):
    cards, names, english, edges = outfit()
    source = cards[L].sources[1].model_copy(update=change)
    cards[L] = cards[L].model_copy(update={"sources": (SHOP, source)})
    assert not guide_outfits(GUIDE, cards, names, english, edges)


def test_even_a_complete_price_table_and_three_links_cannot_substitute_for_the_equipment_page():
    cards, names, english, edges = outfit()
    only_shop = {eid: card.model_copy(update={"sources": (SHOP,)}) for eid, card in cards.items()}
    assert not guide_outfits(GUIDE, only_shop, names, english, edges)


@pytest.mark.parametrize("change", [
    {"kind": "default_skill"}, {"evidence_id": L}, {"evidence_en": "Mist Armor"}, {"evidence_zh": "薄雾铠甲"},
    {"target_name_zh": "薄雾铠甲二阶"}, {"source_name_en": "Mist Greaves"}, {"target_type": "weapon"},
    {"qualifier_zh": "不同阶级。", "qualifier_en": "Different tiers."},
])
def test_all_three_related_pairs_must_have_only_consistent_bilingual_evidence(change):
    cards, names, english, edges = outfit()
    changed = replace(edges[0], **change)
    assert not guide_outfits(GUIDE, cards, names, english, [changed, *edges[1:]])
    if changed.kind == "related":
        assert not guide_outfits(GUIDE, cards, names, english, [changed, *edges])


@pytest.mark.parametrize("replacement", [
    None, fact("开局出身", "Starting class", "驭风开局装备", "Cloud starting equipment"),
    fact("开局出身", "Starting class", "云开局装备", "Yūki starting equipment"),
    fact("开局出身", "Starting class", "驭风开局装备", "Yūki"),
])
def test_starting_class_is_optional_and_never_inherited_from_two_members(replacement):
    cards, names, english, edges = outfit()
    cards[L] = edit(cards[L], 4, replacement)
    view = guide_outfits(GUIDE, cards, names, english, edges)[C]
    assert view["starting_class_zh"] is view["starting_class_en"] is None


def test_conflicting_starting_gear_or_unknown_class_does_not_claim_a_free_set():
    cards, names, english, edges = outfit()
    wrong = fact("开局获取", "Starting gear", "云开局自带薄雾铠甲。", "Cloud starts with Mist Armor.")
    cards[C] = cards[C].model_copy(update={"facts": (*cards[C].facts, wrong)})
    assert guide_outfits(GUIDE, cards, names, english, edges)[C]["starting_class_en"] is None
    unknown = fact("开局出身", "Starting class", "未知开局装备", "Unknown starting equipment")
    clean, *_ = outfit()
    unverified = {eid: edit(card, 4, unknown) for eid, card in clean.items()}
    assert guide_outfits(GUIDE, unverified, names, english, edges)[C]["starting_class_zh"] is None


def test_same_slot_tier_links_cannot_close_an_incomplete_triangle():
    cards, names, english, edges = outfit()
    next_ids = tuple(eid + "-2" for eid in (C, A, L))
    later, zh, en, more = outfit(("二阶",) * 3, (" Lv2",) * 3, next_ids)
    horizontal = replace(more[0], source_id=A, source_name_zh=names[A], source_name_en=english[A],
                         target_id=next_ids[1], target_name_zh=zh[next_ids[1]], target_name_en=en[next_ids[1]])
    assembled = cards | later, names | zh, english | en
    assert set(guide_outfits(GUIDE, *assembled, edges[:-1] + more + [horizontal])) == set(next_ids)
    complete = guide_outfits(GUIDE, *assembled, edges + more + [horizontal])
    assert len(complete) == 6 and complete[C] is not complete[next_ids[0]]
    assert not guide_outfits(GUIDE, *outfit(("", "二阶", ""), ("", " Lv2", "")))
    assert not guide_outfits(GUIDE, *outfit(("终阶",) * 3, (" Lv2",) * 3))


def test_missing_names_duplicate_fields_and_unowned_items_cannot_complete_a_group():
    cards, names, english, edges = outfit()
    assert not guide_outfits("other-guide", cards, names, english, edges)
    assert not guide_outfits(GUIDE, *outfit(ids=(C, A, L.replace(GUIDE, "other-guide"))))
    assert not guide_outfits(GUIDE, cards, names, {**english, A: None}, edges)
    assert not guide_outfits(GUIDE, cards, {**names, A: names[C]}, english, edges)
    cards[C] = cards[C].model_copy(update={"facts": (*cards[C].facts, unit())})
    assert not guide_outfits(GUIDE, cards, names, english, edges)
