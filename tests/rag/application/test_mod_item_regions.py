import pytest

from elden_rag.application.mod_item_regions import reviewed_region


@pytest.mark.parametrize(("guide", "method", "zh", "en", "expected"), [
    ("clever", "merchant", "圆桌厅堂·孪生老妪", "Twin Maiden Husks at Roundtable Hold", "Roundtable Hold"),
    ("clever", "merchant", "桂奥尔龙墓·隐居商人", "Isolated Merchant in Dragonbarrow", "Greyoll's Dragonbarrow"),
    ("clever", "boss_reward", "击败幽影城·穿刺者梅瑟莫获得", "Defeat Messmer the Impaler at Shadow Keep", "Shadow Keep"),
    ("clever", "chest", "在魔法学院大书库开宝箱", "Open the chest in the Raya Lucaria Grand Library", "Raya Lucaria Academy"),
    ("clever", "pickup", "在恩希斯城的祭坛拾取", "Pick it up at the altar in Castle Ensis", "Ensis"),
    ("clever", "quest_reward", "与圆桌厅堂的恩雅交谈领取", "Speak to Enia at Roundtable Hold", "Roundtable Hold"),
    ("graceborne", "boss_reward", "击败日荫城的癫狂守墓人", "Defeat the Mad Gravetender in the Shaded Castle", "Altus"),
    ("age-of-night", "boss_reward", "击败灰城罗德尔的敌人", "Defeat the enemy in Leyndell, Capital of Ash", "Ashen Capital"),
    ("golden-age", "chest", "在日荫城开宝箱", "Open the chest at the Shaded Castle", "Altus"),
    ("graceborne", "enemy_drop", "在索尔城内击败敌人", "Defeat the enemy inside Castle Sol", "Mountaintops of the Giants"),
    ("graceborne", "pickup", "在匠人的破屋拾取", "Pick up the set in Craftsman’s Shack", "Mt. Gelmir"),
    ("graceborne", "pickup", "在希芙拉导水桥拾取", "Loot the body at Siofra Aqueduct", "Siofra River"),
    ("graceborne", "pickup", "在深根底层拾取", "Collect the set in Deeproot Depths", "Deeproot Depths"),
    ("graceborne", "merchant", "在艾雷教堂向商人购买", "Buy from the merchant at the Church of Elleh", "Limgrave"),
    ("graceborne", "merchant", "向蒙格温王朝庙的商人购买", "Buy from the merchant inside the Mohgwyn Dynasty Mausoleum", "Mohgwyn"),
    ("graceborne", "chest", "Alpha 0.2 在史东薇尔城开宝箱", "Open the chest at Stormveil in Alpha 0.2", "Stormveil"),
    ("onimusha", "chest", "在墓地平原眺望镇开宝箱", "Open the chest in Prospect Town in Gravesite Plain", "Gravesite"),
    ("onimusha", "chest", "在摩恩城开宝箱", "Open the chest at Castle Morne", "Weeping"),
    ("onimusha", "chest", "在旧亚坛坑道开宝箱", "Open the chest in Old Altus Tunnel", "Altus"),
    ("onimusha", "enemy_drop", "在逐渐崩毁的法姆·亚兹拉稀有掉落", "Rare drop in Crumbling Farum Azula", "Farum Azula"),
    ("onimusha", "boss_reward", "击败禁域的黑剑眷属", "Defeat the Black Blade Kindred in the Forbidden Lands", "Forbidden Lands"),
    ("onimusha", "pickup", "王城化灰后在床边拾取", "Once Leyndell turns to ash, loot the bed", "Ashen Capital"),
    ("onimusha", "pickup", "在幽影城保藏库拾取", "Loot the body in Shadow Keep’s Storehouse", "Specimen Storehouse"),
    ("reforged", "pickup", "在艾尼尔·伊利姆拾取", "Search Spiral Rise in Enir-Ilim", "Enir Ilim"),
    ("reforged", "pickup", "在卡罗隐藏墓地拾取", "Search the grave in Charo’s Hidden Grave", "Charo's Hidden Grave"),
    ("reforged", "pickup", "在幽影亚坛拾取", "Look in the pit in Scadu Altus", "Scadu Altus"),
    ("reforged", "pickup", "在劳弗古遗迹拾取", "Pick it up early in the Ancient Ruins of Rauh", "Ancient Ruins"),
    ("reforged", "pickup", "在蝎河地下墓地搜查尸体", "Loot the corpse in Scorpion River Catacombs", "Rauh Base"),
    ("reforged", "pickup", "在艾布雷菲尔拾取", "Loot the body in Elphael", "Haligtree"),
    ("reforged", "enemy_drop", "在化圣雪原击败巨人", "Kill the giant in Consecrated Snowfield", "Consecrated Snowfield"),
    ("reforged", "merchant", "在安瑟尔河向商人购买", "Buy from the merchant in Ainsel River", "Ainsel River"),
    ("reforged", "quest_reward", "在利耶尼亚与商人交谈", "Speak to the merchant in Liurnia", "Liurnia"),
    ("reforged", "remembrance_exchange", "在圆桌厅堂向恩雅交付首领追忆兑换", "Trade a Remembrance to Enia in Roundtable Hold", "Roundtable Hold"),
    ("reforged", "dragon_communion_exchange", "到盖利德大龙飨教堂用三颗龙心脏兑换", "Spend three Dragon Hearts at the Cathedral of Dragon Communion in Caelid", "Caelid"),
])
def test_acquisition_maps_to_catalog_region_id(guide, method, zh, en, expected):
    assert reviewed_region(f"{guide}-guide", method, zh, en) == expected


@pytest.mark.parametrize(("zh", "en", "expected"), [
    ("在灰城罗德尔拾取", "Loot the body in Ashen Leyndell.", "Ashen Capital"),
    ("在灰城罗德尔拾取", "Loot the body in Leyndell, Capital of Ash.", "Ashen Capital"),
    ("在灰城罗德尔拾取", "Loot the body in the Ashen Capital.", "Ashen Capital"),
    ("王城化灰后拾取", "After Leyndell turns to ash, pick it up.", "Ashen Capital"),
    ("在王城罗德尔拾取", "Loot the body in Leyndell, Royal Capital.", "Leyndell"),
])
def test_capital_names_are_resolved_as_complete_bilingual_titles(zh, en, expected):
    assert reviewed_region("onimusha-guide", "pickup", zh, en) == expected


@pytest.mark.parametrize(("zh", "en"), [
    ("在灰城罗德尔拾取", "Loot the body in Leyndell."),
    ("在王城罗德尔拾取", "Loot the body in Leyndell, Capital of Ash."),
    ("在灰城罗德尔拾取", "Loot in Leyndell and the Ashen Capital."),
    ("在灰城罗德尔拾取", "Loot in Ashen Leyndell and Leyndell."),
    ("在灰城罗德尔拾取", "Loot in Leyndell, Capital of Ash and the Royal Capital."),
    ("在王城罗德尔与灰城罗德尔拾取", "Loot in Ashen Leyndell."),
    ("王城化灰后拾取", "Before Leyndell turns to ash, loot the body."),
    ("在灰城罗德尔附近拾取", "Loot in the Ashen Capital."),
    ("在灰城罗德尔拾取", "Loot near Leyndell, Capital of Ash."),
    ("在灰城罗德尔拾取", "Loot in Leyndell, Capital of Ashes."),
    ("在灰城罗德尔拾取", "Loot in Leyndell, Capital of Ash and Caelid."),
])
def test_capital_aliases_cannot_hide_a_conflict_or_a_nearby_site(zh, en):
    assert reviewed_region("age-of-night-guide", "pickup", zh, en) is None


@pytest.mark.parametrize(("method", "zh", "en"), [
    ("pickup", "在宁姆格福拾取", "Pick it up in Caelid"),
    ("pickup", "在艾雷教堂拾取", "Pick it up in Limgrave"),
    ("pickup", "在利耶尼亚的卡利亚城寨拾取", "Pick it up at the Church of Vows in Liurnia"),
    ("pickup", "在盖利德拾取", "Buy it in Caelid"),
    ("pickup", "搜查尸体", "Search the body in Caelid"),
    ("pickup", "在恩希斯城附近的洞窟拾取", "Search a cave near Castle Ensis"),
    ("pickup", "从湖之利耶尼亚传送到诺克隆恩拾取", "Loot the body in Nokron via Liurnia"),
    ("pickup", "从宁姆格福出发，到山坡拾取", "Leave Limgrave and loot the hill"),
    ("pickup", "在利耶尼亚大教堂拾取防具", "Pick up the armor inside the Cathedral of Liurnia"),
    ("pickup", "在幽影城拾取，保藏库也可拾取", "Pick up in Shadow Keep or the Specimen Storehouse"),
    ("pickup", "在幽影亚坛的旧营地拾取，营地已改名", "Search the renamed camp in Scadu Altus"),
    ("pickup", "在盖利德拾取，地图未定", "Pick it up in Caelid, exact location unknown"),
    ("pickup", "在王城罗德尔拾取，变为灰城后地点有变化", "Loot it in Leyndell before the Ashen Capital"),
    ("pickup", "在圆桌厅堂开宝箱，尸体也能拾取", "Open the chest and loot the body in Roundtable Hold"),
    ("pickup", "完成菲雅支线后到圆桌厅堂拾取", "After Fia’s quest, collect it in Roundtable Hold"),
    ("merchant", "从红狮子城取得卷轴交给老师后购买", "Get the scroll in Redmane Castle and buy from a teacher"),
    ("merchant", "首发 Alpha 0.1 在艾雷教堂购买，后续版未确认", "Buy at Church of Elleh in Alpha 0.1, later stock unconfirmed"),
    ("merchant", "Alpha 0.2 在艾雷教堂购买", "Buy it at the Church of Elleh in Alpha 0.1"),
    ("merchant", "商人咖列", "Merchant Kalé"),
    ("merchant", "在史东薇尔城购买，开局也能取得", "Buy in Stormveil or choose the starter"),
    ("merchant", "盖利德的商人出售。另一个商人也出售", "A merchant in Caelid sells one. Another sells three."),
    ("merchant", "在宁姆格福向商人购买，另在盖利德拾取", "Buy in Limgrave and pick up in Caelid"),
    ("merchant", "在盖利德北部向隐居商人购买", "Buy from the Isolated Merchant in northern Caelid"),
    ("chest", "在威达姆废墟开宝箱，地点靠近格密尔火山", "Open the chest at Wyndham Ruins near Mt. Gelmir"),
    ("chest", "清理亚坛高原营地后开营地宝箱", "Open the camp chest on Altus Plateau"),
    ("boss_reward", "在亚坛高原击败坠星兽，或刷唤星者", "Defeat the Fallingstar Beast on Altus Plateau or farm Starcallers"),
    ("boss_reward", "在圆桌厅堂击败敌人，再用追忆兑换", "Defeat the enemy and trade a Remembrance at Roundtable Hold"),
    ("enemy_drop", "击败手持棍棒的圆桌使节", "Random drop from a Roundtable Ambassador"),
    ("enemy_drop", "击败盖利德敌人掉落，持有者除外", "Enemies in Caelid drop this except the wielder"),
    ("enemy_drop", "利耶尼亚与巨人山顶的敌人掉落", "Rare drop in Liurnia and the Mountaintops"),
    ("enemy_drop", "击败史东薇尔城的商人", "Buy from a merchant at Stormveil"),
    ("quest_reward", "加入火山官邸", "Join Volcano Manor"),
    ("remembrance_exchange", "用首领追忆兑换", "Exchange the Remembrance"),
    ("dragon_communion_exchange", "击败盖利德的敌人", "Defeat an enemy in Caelid"),
    ("crafting", "可在圆桌厅堂制作", "Craft it in Roundtable Hold"),
    ("starting_equipment", "在宁姆格福开局", "Start in Limgrave"),
    ("map_lot", "在宁姆格福拾取", "Pick it up in Limgrave"),
    ("pickup", "", ""),
])
def test_does_not_infer_region_from_conflicting_or_incomplete_acquisition(method, zh, en):
    assert reviewed_region("reforged-guide", method, zh, en) is None


@pytest.mark.parametrize("dataset", ["eldenring", "reforged", "other-guide", ""])
def test_only_the_reviewed_guide_datasets_are_supported(dataset):
    assert reviewed_region(dataset, "pickup", "在宁姆格福拾取", "Pick up in Limgrave") is None


def test_killing_a_boss_for_a_remembrance_is_distinct_from_trading_it_later():
    zh = "击败蒙格温王朝庙的鲜血君王蒙格，获得鲜血君王的追忆。"
    en = "Defeat Mohg, Lord of Blood, in the Mohgwyn Dynasty Mausoleum for Remembrance of the Blood Lord."
    assert reviewed_region("graceborne-guide", "boss_reward", zh, en) == "Mohgwyn"
    assert reviewed_region("graceborne-guide", "remembrance_exchange", zh, en) is None


def test_reforged_camp_requires_the_same_named_camp_and_a_single_district():
    zh = "宁姆格福，南望岗哨。从「亚基尔湖南方」赐福往东。击败红眼首领后开启营地宝箱。"
    en = "Southward Overlook, Limgrave. Go east from Agheel Lake South. Clear the red-eyed leaders and open the camp chest."
    assert reviewed_region("reforged-guide", "chest", zh, en) == "Limgrave"
    assert reviewed_region("reforged-guide", "enemy_drop", zh, en) is None
    assert reviewed_region("onimusha-guide", "chest", zh, en) is None
    for other in (
        en.replace("Southward Overlook", "Stormhill Encampment"),
        en.replace("Limgrave", "Caelid"),
        en.replace("Go east", "The camp was renamed. Go east"),
        en.replace("Go east", "Leave Caelid and go east"),
    ):
        assert reviewed_region("reforged-guide", "chest", zh, other) is None


def test_ambiguous_camp_heading_cannot_be_resolved_by_its_nearest_grace():
    zh = "亚坛高原与王城外围，受咒营地。从「城外幻影树」赐福往南。击败红眼首领后开启营地宝箱。"
    en = (
        "Curse-Stricken Encampment, Altus Plateau and Capital Outskirts. Head south from Outer Wall Phantom Tree. "
        "Clear the red-eyed leaders and open the camp chest."
    )
    assert reviewed_region("reforged-guide", "chest", zh, en) is None
