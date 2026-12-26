"""Single-list inventory evidence. Synthetic names avoid tying the grammar to one mod."""
from __future__ import annotations

import pytest

from elden_rag.retrieval.guide_owner import guide_owner


pytestmark = pytest.mark.synthetic_contract


@pytest.mark.parametrize(("question", "required", "passage"), [
    ("开局想同时拿潮钟锤、灯芯盾和 18 支弩箭，选哪个出身？", ("潮钟锤", "灯芯盾", "弩箭"),
     "开局兼顾远近，随身携带潮钟锤、灯芯盾和十八支弩箭。资料版本 1.2."),
    ("哪个出身一开始就有潮钟锤和灯芯盾？", ("潮钟锤", "灯芯盾"), "踏浪人一开始就有潮钟锤和灯芯盾。"),
    ("哪一个初始职业自带月光剑、三十支箭？", ("月光剑", "箭"), "初始武器清单列有月光剑，另有 30 支箭。"),
    ("哪个职业开局携带落日弓和多少支箭？", ("落日弓", "箭"), "武器和道具 落日弓、箭×42。"),
    ("哪个职业开局携带落日弓和几支箭？", ("落日弓", "箭"), "武器和道具 落日弓、八支箭。"),
    ("哪个职业开局自带两把弯刃？", ("弯刃",), "开局携带 2 把弯刃，可进行双持。"),
    ("Which class starts with a Tide Mace and a Wick Shield?", ("tide mace", "wick shield"),
     "The Runner starts with a Tide Mace and a Wick Shield."),
    ("Which starting class gets a Tide Mace, a Wick Shield and １８ bolts together?",
     ("tide mace", "wick shield", "bolts"),
     "Open with a Tide Mace for melee, plus a Wick Shield and eighteen bolts for ranged attacks."),
    ("Which initial class has both a Tide Mace and a Storm Knife?", ("tide mace", "storm knife"),
     "Starting loadout Tide Mace, Storm Knife, Longbow."),
    ("Which starting class gets both Dusk and Dawn?", ("dusk", "dawn"),
     "To begin with both Dusk and Dawn, look for Night Watcher in the first slot."),
    ("Which class starts with an Ember Bow and 12 arrows?", ("ember bow", "arrows"),
     "Starting gear Arrow × 12, Ember Bow."),
])
def test_questions_about_a_single_class_and_its_starting_equipment(question, required, passage):
    owner = guide_owner(question)
    assert owner and owner.kind == "class"
    assert owner.required == required
    assert owner.matches(passage)


@pytest.mark.parametrize(("question", "passage"), [
    ("开局想找同一个商人买潮钟锤、落日弓和灯芯盾，谁家这三样都有？", "新增商品 灯芯盾、潮钟锤、落日弓、幽影匕首."),
    ("哪个商人同时出售潮钟锤与灯芯盾？", "东方的商店出售潮钟锤、落日弓和灯芯盾。"),
    ("能在哪位商人手里买到潮钟锤和灯芯盾？", "商店 Alpha 0.2 上架潮钟锤、灯芯盾和猎人帽。"),
    ("Which merchant sells a bell mace, a red bow and a dusk shield in one place early on?",
     "New stock Dusk Shield, Bell Mace, Red Bow, Indigo Pike."),
    ("Which vendor stocks both a bell mace and a dusk shield?",
     "Shop Stock in Alpha 0.2 includes Dusk Shield and Bell Mace."),
    ("Where can I buy a bell mace and a dusk shield from the same merchant?",
     "Stock The undated shop table lists Dusk Shield, Bell Mace and the Snowfall Set."),
    ("Which shopkeeper carries a King's Helm and a silver lance?",
     "Inventory includes King's Helm and Silver Lance."),
    ("Which vendor sells “Dusk and Dawn” and a silver lance?",
     "New stock “Dusk and Dawn”, Silver Lance."),
    ("哪个商人卖《风与火》和长枪？", "新增商品 《风与火》、长枪。"),
])
def test_queries_require_an_explicit_single_shop_listing(question, passage):
    owner = guide_owner(question)
    assert owner and owner.kind == "npc"
    assert owner.matches(passage)


@pytest.mark.parametrize("query", [
    "开局 潮钟锤 灯芯盾", "哪个职业开局有潮钟锤？", "请问灯芯盾哪里卖？", "商人 库存 潮钟锤 落日弓",
    "哪个商人卖潮钟锤或落日弓？", "哪个商人卖潮钟锤/落日弓和灯芯盾？", "哪个商人不卖潮钟锤和灯芯盾？",
    "哪个商人卖潮钟锤和潮钟锤？", "哪个商人卖潮钟锤和灯芯盾，谁家这三样都有？",
    "哪个商人卖潮钟锤和灯芯盾，多少钱？", "哪个职业开局有弓和箭？",
    "Which class gets the dagger that summons a shield?", "Which merchant sells a Sword or a Shield?",
    "Which merchant stocks a pike and where can I get it?", "Which merchant sells a pike instead of a bow?",
    "Which class gets a bow without a shield?", "Which class gets an arrow, a pike and 0 bolts?",
    "What class starts with a bow and a pike or a helmet?", "Find a shop with a bell mace, a red bow",
    "Bell Mace, Dusk Shield", "Which class gets the same bell mace as another class?", "商店" * 200,
    "哪个商人出售《风与火》？", "Which vendor sells “Dusk and Dawn”?",
])
def test_non_owner_queries_ambiguous_lists_and_disjunctions_are_left_alone(query):
    assert guide_owner(query) is None


@pytest.mark.parametrize("passage", [
    "The Runner starts with a bow and 12 fire arrows.",
    "The Runner starts with a bow and 112 arrows.",
    "The Runner starts with 12 bows and arrows.",
    "The Runner starts with a bow and arrows at level 12.",
    "The Runner starts with a bow, 12 bolts and 10 arrows.",
    "The Runner starts with a bow. Another class starts with 12 arrows.",
    "The Runner starts with a bow, the Hunter starts with 12 arrows.",
    "The Runner starts with a bow or 12 arrows.",
    "The Runner starts with a bow and does not get 12 arrows.",
    "The Runner starts with a bow.\nStarting gear 12 arrows.",
    "The Runner starts with a bow in version 12 and arrows.",
    "The merchant sells a bow and 12 arrows.",
    "A bow and 12 arrows are mentioned together.",
])
def test_quantities_belong_to_the_requested_item_in_one_affirmative_loadout(passage):
    owner = guide_owner("Which class gets a bow and 12 arrows?")
    assert owner and not owner.matches(passage)


@pytest.mark.parametrize("passage", [
    "甲出售潮钟锤。乙出售灯芯盾。", "甲出售潮钟锤，乙出售灯芯盾。", "甲出售潮钟锤，灯芯盾在别处出售。",
    "甲出售潮钟锤或灯芯盾。", "甲没有出售潮钟锤和灯芯盾。", "甲计划出售潮钟锤、灯芯盾。",
    "甲无法出售潮钟锤和灯芯盾。", "甲曾经出售潮钟锤和灯芯盾。", "库存 潮钟锤、灯芯盾，均已下架。",
    "出售潮钟锤碎片和灯芯盾。", "出售潮钟锤和旧灯芯盾。", "初始武器有潮钟锤、灯芯盾。",
    "装备比较 潮钟锤、灯芯盾。", "库存 潮钟锤\n库存 灯芯盾", "商人出售潮钟锤。灯芯盾在下一页。",
])
def test_separate_sellers_fragments_and_incidental_mentions_never_establish_an_inventory(passage):
    owner = guide_owner("哪位商人同时卖潮钟锤和灯芯盾？")
    assert owner and not owner.matches(passage)


@pytest.mark.parametrize("passage", [
    "She won't sell Dusk and Dawn.", "He can't sell Dusk and Dawn.", "They used to sell Dusk and Dawn.",
    "New stock Dusk and Dawn, currently sold out.", "New stock “Dusk and Dawn”.",
])
def test_two_names_do_not_match_unavailable_items_or_one_quoted_title(passage):
    owner = guide_owner("Which merchant sells Dusk and Dawn?")
    assert owner and not owner.matches(passage)
