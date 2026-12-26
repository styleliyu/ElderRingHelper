from __future__ import annotations

from dataclasses import replace

import pytest

from elden_rag.application.merchant_ingredients import merchant_ingredients
from elden_rag.domain.guide import GuideRecipeQuantities
from elden_rag.domain.mod_items import ModAcquisition, ModItem, ModItemFact, ModItemSource
from elden_rag.storage.guide_links import GuideLink


DATASET = "reforged-guide"
PRODUCT = "er:consumable:reforged-guide-feather-arrow"
MATERIAL = "er:material:reforged-guide-silver-feather"
SHOP = "er:npc:reforged-guide-merchant-dawn"
REV = "2026-01-01 · r77"


def fact(zh: str, en: str, value: str, english: str) -> ModItemFact:
    return ModItemFact(label_zh=zh, label_en=en, value_zh=value, value_en=english)


def merchant(name: str) -> ModItemSource:
    return ModItemSource(
        url="https://err.fandom.com/wiki/Merchants#" + name.replace(" ", "_"),
        revision=REV, locator=f"ERR Wiki · Merchants · {name} · inventory 3.4",
    )


def sample(*, limited: bool = True) -> tuple[dict, dict, dict, list[GuideLink]]:
    names = {PRODUCT: "银箭", MATERIAL: "银羽", SHOP: "晨光"}
    english = {PRODUCT: "Silver Arrow", MATERIAL: "Silver Feather", SHOP: "Dawn"}
    quote = fact("制作配方", "Crafting recipe", "银箭 ×10 ← 银羽 ×2", "Silver Arrow ×10 ← Silver Feather ×2")
    version = fact("商店版本", "Inventory version", "重铸 3.4 商店清单。", "Reforged 3.4 shop inventory.")
    if limited:
        listing = fact("限量商品", "Limited stock", "银羽 ×5（单价 150 卢恩）", "Silver Feather ×5 (150 runes each)")
        sale = fact("商店货源", "Shop", "晨光出售，限购 5，单价 150 卢恩。", "Sold by Dawn, stock 5 at 150 runes each.")
    else:
        listing = fact("不限量商品", "Unlimited stock", "银羽（150 卢恩）", "Silver Feather (150 runes)")
        sale = fact("商店货源", "Shop", "晨光出售，不限量，单价 150 卢恩。", "Sold by Dawn, unlimited at 150 runes each.")
    recipe = ModItemSource(url="https://err.fandom.com/wiki/Crafting", locator="Crafting", revision="r8")
    source = merchant("Dawn")
    material = ModItem(
        summary_zh="制箭材料。", summary_en="Arrow material.", facts=(sale, version), sources=(recipe, source),
        acquisition_types=("merchant",), acquisition_evidence=(
            ModAcquisition(method="merchant", evidence_zh=sale.value_zh, evidence_en=sale.value_en),
        ),
    )
    items = {
        PRODUCT: ModItem(summary_zh="箭。", summary_en="Arrow.", facts=(quote,), sources=(recipe,)),
        MATERIAL: material,
        SHOP: ModItem(summary_zh="商人。", summary_en="Merchant.", facts=(listing, version), sources=(source,)),
    }
    links = [
        GuideLink(PRODUCT, MATERIAL, "crafting_ingredient", PRODUCT, quote.value_zh, quote.value_en,
                  "×2", "×2", names[PRODUCT], english[PRODUCT], "consumable", names[MATERIAL], english[MATERIAL],
                  "material", GuideRecipeQuantities(output_quantity=10, ingredient_quantity=2)),
        GuideLink(MATERIAL, SHOP, "related", MATERIAL, sale.value_zh, sale.value_en, None, None,
                  names[MATERIAL], english[MATERIAL], "material", names[SHOP], english[SHOP], "npc"),
    ]
    return items, names, english, links


@pytest.mark.parametrize("limited", [True, False])
def test_binds_a_single_regular_lot_to_the_current_recipe_and_shop(limited):
    items, names, english, links = sample(limited=limited)
    assert merchant_ingredients(DATASET, items, names, english, iter(links)) == [{
        "entity_id": MATERIAL, "name_zh": "银羽", "name_en": "Silver Feather", "merchant_id": SHOP,
        "version": "3.4", "revision": REV, "price": 150, "limit": 5 if limited else None,
    }]


@pytest.mark.parametrize(("index", "changes"), [
    (0, {"recipe": None}), (0, {"evidence_id": MATERIAL}), (0, {"qualifier_zh": "×1"}),
    (0, {"recipe": GuideRecipeQuantities(output_quantity=10, ingredient_quantity=1)}),
    (0, {"target_name_en": "Silver Quill"}), (0, {"target_type": "item"}), (0, {"source_type": "material"}),
    (1, {"kind": "default_skill"}), (1, {"evidence_id": SHOP}), (1, {"target_name_zh": "星光"}),
    (1, {"qualifier_en": "At night"}), (1, {"evidence_zh": "晨光出售。"}), (1, {"target_type": "material"}),
])
def test_only_the_reviewed_matching_ingredient_and_forward_sale_edges_count(index, changes):
    items, names, english, links = sample()
    links[index] = replace(links[index], **changes)
    assert merchant_ingredients(DATASET, items, names, english, links) == []


def test_never_trusts_a_partial_fixed_formula_even_when_the_queried_input_is_intact():
    items, names, english, links = sample()
    raw = fact("制作配方", "Crafting recipe", "银箭 ×10 ← 银羽 ×2 + 木材 ×1",
               "Silver Arrow ×10 ← Silver Feather ×2 + Wood ×1")
    items[PRODUCT] = items[PRODUCT].model_copy(update={"facts": (raw,)})
    links[0] = replace(links[0], evidence_zh=raw.value_zh, evidence_en=raw.value_en)
    assert not merchant_ingredients(DATASET, items, names, english, links)


@pytest.mark.parametrize("kind", ["material-card", "recipe-card", "merchant-card", "acquisition", "related", "stock"])
def test_every_independent_piece_of_evidence_is_required(kind):
    items, names, english, links = sample()
    if kind == "related":
        links.pop()
    elif kind == "acquisition":
        items[MATERIAL] = items[MATERIAL].model_copy(update={"acquisition_evidence": (), "acquisition_types": ()})
    elif kind == "stock":
        items[SHOP] = items[SHOP].model_copy(update={"facts": items[SHOP].facts[1:]})
    else:
        del items[{"material-card": MATERIAL, "recipe-card": PRODUCT, "merchant-card": SHOP}[kind]]
    assert not merchant_ingredients(DATASET, items, names, english, links)


@pytest.mark.parametrize(("zh", "en"), [
    ("银羽 ×5（每组 150 卢恩）", "Silver Feather ×5 (150 runes per set)"),
    ("银羽 ×5（单价 150 卢恩，仅限永恒轮回模式）", "Silver Feather ×5 (150 runes each, Eternal Return mode only)"),
    ("银羽 ×5（单价 150 卢恩）", "Silver Feather ×5 (151 runes each)"),
    ("银羽 ×5（单价 150 卢恩）", "Silver Feather ×4 (150 runes each)"),
    ("银羽 ×5（单价 151 卢恩）", "Silver Feather ×5 (151 runes each)"),
    ("银羽 ×4（单价 150 卢恩）", "Silver Feather ×4 (150 runes each)"),
    ("银羽 ×5（单价 150 卢恩）", "Silver Quill ×5 (150 runes each)"),
    ("银羽 ×5（单价 150 卢恩）、木材 ×2（单价 1 卢恩）", "Silver Feather ×5 (150 runes each)"),
])
def test_never_reinterprets_a_pack_condition_quantity_or_different_item_as_a_regular_lot(zh, en):
    items, names, english, links = sample()
    listing = fact("限量商品", "Limited stock", zh, en)
    items[SHOP] = items[SHOP].model_copy(update={"facts": (listing, items[SHOP].facts[1])})
    assert not merchant_ingredients(DATASET, items, names, english, links)


@pytest.mark.parametrize("changes", [
    {"url": "https://err.fandom.com.example.org/wiki/Merchants#Dawn"},
    {"url": "https://err.fandom.com/wiki/Merchants#Dusk"},
    {"revision": "2026-01-01 · r78"},
    {"locator": "ERR Wiki · Merchants · Dawn · inventory 3.5"},
])
def test_material_and_merchant_must_share_the_exact_inventory_reference(changes):
    items, names, english, links = sample()
    altered = items[MATERIAL].sources[1].model_copy(update=changes)
    items[MATERIAL] = items[MATERIAL].model_copy(update={"sources": (altered,)})
    assert not merchant_ingredients(DATASET, items, names, english, links)


@pytest.mark.parametrize(("zh", "en"), [
    ("银羽", "Silver Feather"), ("白羽", "Silver Feather"), ("银羽", "Silver Quill"), ("银羽", "Silver Feather [2]"),
])
def test_even_an_unlinked_offer_or_a_second_catalog_identity_can_make_the_name_ambiguous(zh, en):
    items, names, english, links = sample()
    duplicate = MATERIAL + "-more"
    items[duplicate] = items[MATERIAL]
    names[duplicate], english[duplicate] = zh, en
    assert not merchant_ingredients(DATASET, items, names, english, links)
    del items[duplicate]
    other = SHOP + "-other"
    names[other], english[other] = "暮光", "Dusk"
    competing = fact("限量商品", "Limited stock", f"{zh} ×2（每组 50 卢恩）", f"{en} ×2 (50 runes per set)")
    items[other] = items[SHOP].model_copy(update={"sources": (merchant("Dusk"),),
                                                 "facts": (competing, items[SHOP].facts[1])})
    assert not merchant_ingredients(DATASET, items, names, english, links)


def test_rejects_duplicated_claims_or_a_different_library():
    items, names, english, links = sample()
    assert not merchant_ingredients("other-guide", items, names, english, links)
    for link in links:
        assert not merchant_ingredients(DATASET, items, names, english, [*links, link])
    assert not merchant_ingredients(DATASET, items, names, {**english, MATERIAL: None}, links)


def test_a_second_price_tier_or_foreign_inventory_is_not_filled_by_a_single_quote():
    items, names, english, links = sample()
    stock = fact("不限量商品", "Unlimited stock", "银羽（200 卢恩）", "Silver Feather (200 runes)")
    items[SHOP] = items[SHOP].model_copy(update={"facts": (*items[SHOP].facts, stock)})
    assert not merchant_ingredients(DATASET, items, names, english, links)
    wrong = SHOP.replace(DATASET, "other-guide")
    items[wrong] = items.pop(SHOP)
    names[wrong], english[wrong] = names.pop(SHOP), english.pop(SHOP)
    links[1] = replace(links[1], target_id=wrong)
    assert not merchant_ingredients(DATASET, items, names, english, links)


def test_wrong_or_duplicate_inventory_version_cannot_be_hidden_in_the_material_card():
    items, names, english, links = sample()
    original = items[MATERIAL]
    stale = fact("商店版本", "Inventory version", "重铸 3.3 商店清单。", "Reforged 3.3 shop inventory.")
    for facts in (original.facts[:1], original.facts[:1] + (stale,), original.facts + (stale,)):
        items[MATERIAL] = original.model_copy(update={"facts": facts})
        assert not merchant_ingredients(DATASET, items, names, english, links)
