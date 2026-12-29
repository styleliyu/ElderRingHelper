"""调灵材料、圣杯瓶强化与法术记忆空格。"""

from .topic_collection_model import Chapter, Collection


JOURNEY: tuple[Collection, ...] = (
    Collection(
        "gloveworts", "墓地铃兰与灵依墓地铃兰", "Grave and Ghost Glovewort",
        "离群野狼用墓地铃兰，狄希用灵依墓地铃兰。铃兰编号对应调灵后的等级，升到 +10 要用各自的大朵铃兰。",
        "Lone Wolves use Grave Glovewort and Tiche uses Ghost Glovewort. Match the grade to the next level "
        "and use the Great variety of the same kind for +10.",
        (
            Chapter(
                "普通骨灰 +1 至 +3 与威达姆地下墓地", "Regular Ashes +1 to +3 and Wyndham Catacombs",
                "离群野狼从 +2 升到 +3，用墓地铃兰【３】。威达姆地下墓地的首领奖励有铃兰摘采工的铃珠【１】，"
                "交给圆桌厅堂的孪生老妪，就能买到【１】至【３】。",
                "Use Grave Glovewort [3] to take Lone Wolf Ashes from +2 to +3. Give the first Glovewort "
                "Picker’s Bell Bearing from the boss at Wyndham Catacombs to the Twin Maiden Husks for grades 1 to 3.",
                (
                    "er:goods:10900", "er:goods:10901", "er:goods:10902", "er:goods:232000",
                    "er:goods:8960", "er:place:30070", "er:npc:160000", "er:place:11100",
                ),
            ),
            Chapter(
                "在圆桌厅堂找罗德莉卡调灵", "Spirit Tuning with Roderika",
                "初遇罗德莉卡时，她叫「颓丧的女性」。她到圆桌厅堂后，向铁匠修古打听她的天赋，转告她，再请修古收她为徒。"
                "在赐福休息后，就能到修古身旁找她强化骨灰。",
                "Roderika first appears as the Heartbroken Maiden. At Roundtable Hold, ask Hewg about her gift, "
                "tell her what he said and ask him to teach her. Rest at a grace to find her beside Hewg.",
                ("er:goods:9132", "er:npc:132000", "er:npc:121300", "er:mechanic:vanilla-spirit-summoning"),
            ),
            Chapter(
                "墓地铃兰 +4 至 +6 与巨人山顶地下墓地", "Grave Glovewort +4 to +6",
                "巨人山顶地下墓地有铃兰摘采工的铃珠【２】的线索，交出后能买【４】至【６】。"
                "到了幽影之地，也能在雾谷地下墓地一带找【５】和【６】。",
                "Look for the second Glovewort Picker’s Bell Bearing at Giants’ Mountaintop Catacombs to buy "
                "grades 4 to 6. In the Realm of Shadow, try Fog Rift Catacombs for grades 5 and 6.",
                (
                    "er:goods:8961", "er:goods:10903", "er:goods:10904", "er:goods:10905",
                    "er:place:30180", "er:place:40000",
                ),
            ),
            Chapter(
                "墓地铃兰 +7 至 +9 与渐毁野兽墓", "Grave Glovewort +7 to +9",
                "在渐毁野兽墓（深处）附近找铃兰摘采工的铃珠【３】，交出后能买【７】至【９】。"
                "想直接采花，可在大洞中段一带找【７】和【８】，在青蓝海岸找【９】。",
                "Look near Crumbling Beast Grave Depths for the third bearing to buy grades 7 to 9. "
                "For pickups, try Fissure Waypoint for grades 7 and 8 and the Cerulean Coast for grade 9.",
                (
                    "er:goods:8962", "er:goods:10906", "er:goods:10907", "er:goods:10908",
                    "er:place:130004", "er:place:220003", "er:place:68300",
                ),
            ),
            Chapter(
                "大朵墓地铃兰与普通骨灰 +10", "Great Grave Glovewort for +10",
                "普通骨灰升到 +10 另找大朵墓地铃兰。本篇可在龙教堂、龙卷旁露台和祈祷室附近寻找，"
                "幽影之地可去青蓝海岸西边、十字记号或卡罗隐藏墓地一带。",
                "For the final upgrade, look near Dragon Temple, Tempest-Facing Balcony or the Prayer Room. "
                "In the Realm of Shadow, try Cerulean Coast West, Cerulean Coast Cross or Charo’s Hidden Grave.",
                (
                    "er:goods:10909", "er:place:130006", "er:place:130005", "er:place:150001",
                    "er:place:683002", "er:place:683005", "er:place:68400", "er:place:210007", "er:place:686001",
                ),
            ),
            Chapter(
                "有名骨灰 +1 至 +3 与诺克隆恩", "Renowned Ashes +1 to +3 and Nokron",
                "「黑刀」狄希这类保有姓名的灵魂要用灵依墓地铃兰。去「永恒之城」诺克隆恩一带找灵依摘采工的铃珠【１】，"
                "交给孪生老妪可买【１】至【３】。",
                "Named spirits such as Black Knife Tiche require Ghost Glovewort. Look around Nokron for the "
                "first Ghost-Glovewort Picker’s Bell Bearing and take it to the Twin Maiden Husks for grades 1 to 3.",
                (
                    "er:goods:10910", "er:goods:10911", "er:goods:10912", "er:goods:200000",
                    "er:goods:8963", "er:place:12020",
                ),
            ),
            Chapter(
                "灵依墓地铃兰 +4 至 +6 与诺克史黛拉", "Ghost Glovewort +4 to +6 and Nokstella",
                "灵依摘采工的铃珠【２】在「永恒之城」诺克史黛拉一带，解锁【４】至【６】。"
                "只缺【４】可去尊贵者的英雄墓地附近找，缺【６】可去罗德尔地下墓地附近找。",
                "Look around Nokstella for the second ghost bearing to buy grades 4 to 6. Try Sainted Hero’s "
                "Grave for grade 4 or Leyndell Catacombs for grade 6.",
                (
                    "er:goods:8964", "er:goods:10913", "er:goods:10914", "er:goods:10915",
                    "er:place:120105", "er:place:30080", "er:place:35002",
                ),
            ),
            Chapter(
                "灵依墓地铃兰 +7 至 +9 与圣树底层", "Ghost Glovewort +7 to +9 and Haligtree Roots",
                "到圣树底层附近找灵依摘采工的铃珠【３】，可解锁【７】至【９】。"
                "蝎河地下墓地和驱暗地下墓地附近都能找【７】和【８】，还可留意大朵灵依墓地铃兰。",
                "The third ghost bearing near Haligtree Roots unlocks grades 7 to 9. Scorpion River and "
                "Darklight Catacombs also have leads for grades 7 and 8 and Great Ghost Glovewort.",
                (
                    "er:goods:8965", "er:goods:10916", "er:goods:10917", "er:goods:10918",
                    "er:place:150004", "er:place:40010", "er:place:40020",
                ),
            ),
            Chapter(
                "大朵灵依墓地铃兰与有名骨灰 +10", "Great Ghost Glovewort for +10",
                "在安瑟尔河，赐福「诺克史黛拉的龙人士兵」一带有灵依墓地铃兰【９】和大朵灵依墓地铃兰的拾取线索。"
                "前者升到 +9，后者升到 +10。",
                "Near the Dragonkin Soldier of Nokstella grace in Ainsel River, look for Ghost Glovewort [9] "
                "for +9 and Great Ghost Glovewort for +10.",
                ("er:goods:10919", "er:place:12012", "er:place:120100"),
            ),
            Chapter(
                "召唤骨灰前看碑文和消耗", "Checking Summoning Conditions After Tuning",
                "强化后带上召魂铃。画面左侧出现碑文图案时，选一种骨灰召唤，联机时无法使用。离群野狼会用掉专注值，仿身泪滴则消耗血量。",
                "Carry the Spirit Calling Bell and watch for the monument icon on the left. Summon one type "
                "of spirit at a time outside multiplayer. Lone Wolves cost FP and the Mimic Tear costs HP.",
                ("er:goods:8158", "er:goods:9127", "er:goods:9111", "er:goods:207000"),
            ),
            Chapter(
                "灵灰庇佑与铃兰结晶露滴", "Revered Spirit Ash and Glovewort Crystal Tear",
                "在赐福消耗灵灰，能在幽影之地提升受召唤灵魂和灵马的攻击力与减伤率。"
                "想暂时增强灵魂的攻击力，可把铃兰结晶露滴调进灵药圣杯瓶。",
                "Spend Revered Spirit Ash at a grace to boost spirit and steed attack and damage negation in "
                "the Realm of Shadow. Mix Glovewort Crystal Tear into the Physick for a temporary spirit attack boost.",
                (
                    "er:goods:2010100", "er:mechanic:vanilla-revered-spirit-ash", "er:goods:2011060",
                    "er:goods:250", "er:goods:9115", "er:goods:2009161",
                ),
            ),
        ),
    ),
    Collection(
        "flask-upgrades", "黄金种子与圣杯露滴", "Golden Seeds and Sacred Tears",
        "圣杯瓶不够用，在赐福用黄金种子增加次数。喝一口补得太少，用圣杯露滴提高恢复量。红瓶补血，蓝瓶补专注值。",
        "Use Golden Seeds at a grace for more charges and Sacred Tears for more recovery per sip. "
        "Crimson flasks restore HP and Cerulean flasks restore FP.",
        (
            Chapter(
                "增加次数、提高恢复量与分配红蓝瓶", "Charges, Recovery and Flask Allocation",
                "黄金种子和圣杯露滴都在赐福使用。若红瓶常喝空、蓝瓶却有剩余，可以把部分次数分给红瓶。"
                "休息能补满圣杯瓶，也会让大部分敌人复活。",
                "Use both upgrades at a grace. If you run out of Crimson flasks with Cerulean charges to spare, "
                "reallocate some to Crimson. Resting refills the flasks and revives most enemies.",
                (
                    "er:goods:10010", "er:goods:10020", "er:goods:1001", "er:goods:1051",
                    "er:mechanic:vanilla-wondrous-physick", "er:goods:9100",
                ),
            ),
            Chapter(
                "给托雷特喂果干，留一瓶红露滴应急", "Healing Torrent and Saving a Flask Charge",
                "骑马时用罗亚果干给托雷特回血。拿到工具皮袋，１颗罗亚果实就能做１份。若托雷特已经死亡，再用灵马哨笛召唤要花１次红瓶。",
                "Feed Torrent a Rowa Raisin while mounted to restore his HP. A Crafting Kit turns 1 Rowa Fruit "
                "into 1 raisin. If he dies, calling him back with the Spectral Steed Whistle costs a Crimson flask charge.",
                (
                    "er:goods:130", "er:goods:9109", "er:goods:810", "er:goods:20720",
                    "er:goods:8500", "er:goods:9113",
                ),
            ),
            Chapter(
                "甜酿果干与冰冻果干", "Sweet and Frozen Raisins",
                "要给灵马多补些血，按流浪战士的制作笔记【１９】，用１颗黄金罗亚果实做甜酿果干。"
                "【２３】里的冰冻果干用１颗罗亚原种果实，回血更多。",
                "Nomadic Warrior’s Cookbook [19] turns 1 Golden Rowa into a Sweet Raisin for greater healing. "
                "Book [23] uses 1 Rimed Rowa for a Frozen Raisin that restores even more HP.",
                (
                    "er:goods:811", "er:goods:9307", "er:goods:20721",
                    "er:goods:812", "er:goods:9309", "er:goods:20722",
                ),
            ),
            Chapter(
                "风暴山丘的破屋与罗德莉卡的黄金种子", "Roderika’s Golden Seed",
                "在风暴山丘的破屋遇见罗德莉卡后，可从史东薇尔城带回蛹群的遗物交给她。"
                "她搬去圆桌厅堂后，到壁炉旁和她交谈。若没拿到黄金种子，可回破屋看看。",
                "Bring the Chrysalids’ Memento from Stormveil Castle to Roderika at Stormhill Shack. "
                "After she moves to Roundtable Hold, speak to her by the fire or check the shack for the seed.",
                ("er:goods:8171", "er:npc:132000", "er:place:610001", "er:place:10000", "er:place:11100"),
            ),
            Chapter(
                "黄金种子与腐烂树灵", "Golden Seeds from Ulcerated Tree Spirits",
                "边境英雄墓地和巨人山顶地下墓地的腐烂树灵都有黄金种子奖励。"
                "不想打首领，可在海德要塞西方附近找幻影树，或沿摩恩城方向找商人与城堡之间的路旁山坡。",
                "Ulcerated Tree Spirits at Fringefolk Hero’s Grave and Giants’ Mountaintop Catacombs reward "
                "Golden Seeds. For pickups, try Fort Haight West or the hill between the merchant and Castle Morne.",
                (
                    "er:npc:904640000", "er:place:18001", "er:place:30180",
                    "er:place:610004", "er:place:611001",
                ),
            ),
            Chapter(
                "利耶尼亚与盖利德的黄金种子", "Golden Seeds in Liurnia and Caelid",
                "学院门前镇、学院正门口和校舍内的教室附近都有黄金种子线索。往北还可找城寨上部通往罗蕾塔的路、"
                "谷底秘村西南方。到了盖利德，可从野兽神殿往南找。",
                "Check Academy Gate Town, Main Academy Gate and Schoolhouse Classroom. Other leads include the "
                "road from Manor Upper Level to Loretta, southwest of Ravine-Veiled Village and south of Bestial Sanctum.",
                (
                    "er:place:620004", "er:place:620005", "er:place:140003",
                    "er:place:620045", "er:place:620044", "er:place:640025",
                ),
            ),
            Chapter(
                "亚坛高原与格密尔火山的黄金种子", "Golden Seeds on Altus Plateau and Mt. Gelmir",
                "城外幻影树旁能捡到黄金种子，沿路往上走过铺石路段还有。"
                "卢克斯废墟北边、风车村东边、沸滚河北边和火山官邸西北方也值得找。",
                "Check the Outer Wall Phantom Tree and follow the road uphill past the paving for more seeds. "
                "Look north of Lux Ruins, east of Windmill Village, north of Seethewater River and northwest of Volcano Manor.",
                (
                    "er:place:630011", "er:place:6300501", "er:place:630001",
                    "er:place:631004", "er:place:16000", "er:place:110002",
                ),
            ),
            Chapter(
                "地下河、雪原与龙教堂的黄金种子", "Golden Seeds Underground and Beyond the Capital",
                "从信仰者森林向北过桥，或在诺克史黛拉水潭附近的升降机旁找。"
                "雪原可往「仪典镇」奥缇那西边走，在法姆·亚兹拉则留意龙教堂屋顶附近山坡上的石柱间。",
                "Cross the bridge north of Worshippers’ Woods or check near the lift by Nokstella Waterfall Basin. "
                "Try west of Ordina or the pillars on the hill near Dragon Temple Rooftop in Farum Azula.",
                (
                    "er:place:120204", "er:place:120109", "er:place:120503",
                    "er:place:650007", "er:place:65002", "er:place:651002", "er:place:130009",
                ),
            ),
            Chapter(
                "宁姆格福与啜泣半岛的圣杯露滴", "Sacred Tears in Limgrave and the Weeping Peninsula",
                "圣杯露滴可在玛莉卡第三教堂拾取。往南到啜泣半岛，巡礼教堂、卡尔洗礼教堂和玛莉卡第四教堂也能补强圣杯瓶。",
                "Pick up a Sacred Tear at the Third Church of Marika. On the Weeping Peninsula, visit the "
                "Church of Pilgrimage, Callu Baptismal Church and Fourth Church of Marika.",
                ("er:place:610003", "er:place:611012", "er:place:6110302", "er:place:611000"),
            ),
            Chapter(
                "利耶尼亚与盖利德的圣杯露滴", "Sacred Tears in Liurnia and Caelid",
                "在湖之利耶尼亚可去伊利斯教堂、彼鲁姆教堂和镇静教堂找圣杯露滴。"
                "走盖利德一线，则去魔法镇瑟利亚一带的腐败病教堂。",
                "In Liurnia, visit the Church of Irith, Bellum Church and Church of Inhibition. "
                "In Caelid, look in the Church of the Plague.",
                ("er:place:6200300", "er:place:620011", "er:place:620055", "er:place:640018"),
            ),
            Chapter(
                "亚坛高原与巨人山顶的圣杯露滴", "Sacred Tears on Altus Plateau and the Mountaintops",
                "亚坛高原的圣杯露滴可在玛莉卡第二教堂和唤雷教堂拾取。"
                "到了巨人山顶，还有玛莉卡第一教堂和安歇教堂。",
                "On Altus Plateau, look in the Second Church of Marika and Stormcaller Church. "
                "On the Mountaintops, try the First Church of Marika and the Church of Repose.",
                ("er:place:6300301", "er:place:6300300", "er:place:650004", "er:place:650006"),
            ),
            Chapter(
                "红蓝种子护符与喝药时的强韧度", "Seed Talismans and Poise While Drinking",
                "尊贵者的英雄墓地一带的红种子护符提高红瓶回血量，书斋入口附近的蓝种子护符提高蓝瓶恢复的专注值。"
                "若常在喝药时被打断，王受赐护符能提高这个动作中的强韧度。",
                "Look near Sainted Hero’s Grave for the Crimson Seed Talisman to restore more HP, or Study Hall "
                "Entrance for the Cerulean one to restore more FP. Talisman of Lord’s Bestowal raises poise while drinking.",
                ("er:accessory:5000", "er:place:30080", "er:accessory:5010", "er:place:341100", "er:accessory:8200"),
            ),
            Chapter(
                "指头遗迹的红种子护符＋１与蓝种子护符＋１", "Seed Talismans +1 at the Finger Ruins",
                "从尤弥尔处取得孔洞项链，吹响利亚指头遗迹的吊钟可得红种子护符＋１。"
                "到幽影城后门附近的祭坛前做「母亲啊」动作，通往狄欧指头遗迹，吹响第二口钟可得蓝种子护符＋１。",
                "Sound the bell at Rhia with Ymir’s Hole-Laden Necklace for the Crimson Seed Talisman +1. "
                "Use O Mother at the altar near Shadow Keep, Back Gate to reach Dheo for the Cerulean Seed Talisman +1.",
                (
                    "er:accessory:7140", "er:accessory:7150", "er:goods:2008008", "er:npc:142000",
                    "er:place:690006", "er:place:683004", "er:goods:2009004", "er:place:692001", "er:place:6930000",
                ),
            ),
            Chapter(
                "提高恢复量的头具与上衣", "Armor That Boosts Flask Recovery",
                "红露滴粪金龟和蓝露滴粪金龟分别略微增强红瓶、蓝瓶，但都会增加受到的伤害。"
                "守卫上衣（开花）能让红瓶多回血，代价是火属性减伤率大幅下降。",
                "Crimson and Cerulean Tear Scarabs slightly boost the matching flask at the cost of taking more damage. "
                "Guardian Garb (Full Bloom) improves Crimson recovery but greatly reduces fire damage negation.",
                ("er:protector:1910000", "er:protector:1920000", "er:protector:330100"),
            ),
            Chapter(
                "白金壶会暂时妨碍喝药恢复", "When an Albinauric Pot Blocks Healing",
                "被白金壶击中后，圣杯瓶的恢复会暂时受阻。自己要投这种壶，按辉石工匠的制作笔记【３】，"
                "往仪式壶里放２份蘑菇和１份白金凝血，投掷时要花专注值。",
                "An Albinauric Pot temporarily interferes with flask recovery. Glintstone Craftsman’s Cookbook [3] "
                "lets you pack 2 Mushrooms and 1 Albinauric Bloodclot into a Ritual Pot. Throwing it costs FP.",
                (
                    "er:goods:610", "er:goods:9348", "er:goods:9501", "er:goods:9135",
                    "er:goods:20760", "er:goods:15420",
                ),
            ),
            Chapter(
                "红瓶回血变少的原因", "Effects That Reduce HP Recovery",
                "白金之子头罩提高感应，玛莲妮亚的大卢恩让你受伤后能靠反击回血，两者都会削弱红瓶。"
                "黑焰庇佑提高物理减伤率，同时会压低各种回血手段的恢复量。",
                "The Albinauric Mask raises Arcane and Malenia’s Great Rune lets attacks recover recent damage. "
                "Both weaken Crimson flasks. Black Flame’s Protection improves physical defense but reduces healing.",
                ("er:protector:1060000", "er:goods:196", "er:goods:6260"),
            ),
            Chapter(
                "幽影之地降低圣杯瓶恢复量的头具", "Headgear That Weakens Flasks in the Realm of Shadow",
                "咒剑士面具增灵巧，角战士头盔增力气。神兽头盔、神兽头部和神鸟头盔兼顾两项。"
                "这些头具都会降低露滴圣杯瓶的恢复量和理智度。",
                "Curseblade Mask boosts Dexterity, Horned Warrior Helm boosts Strength and the Divine Beast and "
                "Divine Bird headgear boost both. All reduce flask recovery and focus.",
                (
                    "er:protector:5210000", "er:protector:5250000", "er:protector:5252000",
                    "er:protector:5290000", "er:protector:5253000",
                ),
            ),
        ),
    ),
    Collection(
        "memory-slots", "记忆石与法术槽位", "Memory Stones and Spell Slots",
        "记忆石能增加记忆空格，装备诺克史黛拉之月也能扩充。辉石魔砾只占一格，菈妮的暗月占两格，彗星亚兹勒要留三格。",
        "Memory Stones and the Moon of Nokstella talisman add spell slots. Glintstone Pebble takes one slot, "
        "Ranni’s Dark Moon takes two and Comet Azur takes three.",
        (
            Chapter(
                "在圆桌厅堂购买记忆石", "Buying a Memory Stone at Roundtable Hold",
                "孪生老妪出售的记忆石要 3000 卢恩。增加空格后，在赐福记忆想带的魔法和祷告。"
                "空格决定能带哪些法术，施放时还要消耗专注值。",
                "The Twin Maiden Husks sell a Memory Stone for 3,000 runes. Memorize sorceries and incantations "
                "at a grace. Slots hold the spells and FP pays for casting them.",
                ("er:goods:10030", "er:npc:160000", "er:place:11100", "er:goods:9101"),
            ),
            Chapter(
                "改宗塔与雷恩魔法师塔的记忆石", "Memory Stones at Converted Tower and Lenne’s Rise",
                "找记忆石宝箱可去利耶尼亚的改宗塔或盖利德的雷恩魔法师塔。"
                "啜泣半岛的「地坑旁」、利耶尼亚的魔法师塔的小岛和城寨下部一带也有拾取线索。",
                "Look for chests near Converted Tower in Liurnia and Lenne’s Rise in Caelid. Other pickup "
                "leads include Beside the Crater-Pocked Glade, Sorcerer’s Isle and Manor Lower Level.",
                ("er:place:620052", "er:place:640023", "er:place:611005", "er:place:620021", "er:place:620046"),
            ),
            Chapter(
                "格密尔火山与魔法学院的首领奖励", "Boss Rewards on Mt. Gelmir and at the Academy",
                "在格密尔火山击败「亚人女王」玛姬能取得记忆石。魔法学院雷亚卢卡利亚也有一场首领战会给记忆石。",
                "Defeat Demi-Human Queen Maggie on Mt. Gelmir for a Memory Stone. Another Memory Stone is a "
                "boss reward at the Academy of Raya Lucaria.",
                ("er:npc:904130600", "er:place:63001", "er:place:14000"),
            ),
            Chapter(
                "用诺克史黛拉之月增加空格", "Extra Slots from Moon of Nokstella",
                "想多带法术，也可以腾出护符位置，装备诺克史黛拉之月。沿安瑟尔河前往「永恒之城」诺克史黛拉，"
                "在诺克史黛拉水潭一带找这枚护符。",
                "If you can spare a talisman slot, equip Moon of Nokstella. Look for it around Nokstella "
                "Waterfall Basin in the Eternal City along Ainsel River.",
                ("er:accessory:1140", "er:place:12012", "er:place:120105", "er:place:120109"),
            ),
            Chapter(
                "一格魔法与一格祷告的触媒", "Catalysts for One-Slot Spells",
                "辉石魔砾和燃火各占一格，前者可用辉石杖连射，后者能用指头圣印记接在其他动作后。"
                "想用同一把杖施展两类法术，无上远方杖要求力气 7、智力 25、信仰 25。",
                "Glintstone Pebble and Catch Flame take one slot each. Use a Glintstone Staff for the first and "
                "a Finger Seal for the second. The Staff of the Great Beyond casts both at 7 Strength, 25 Intelligence and 25 Faith.",
                ("er:goods:4000", "er:goods:6000", "er:weapon:33000000", "er:weapon:34000000", "er:weapon:33510000"),
            ),
            Chapter(
                "有空格却缺专注值", "Finding FP for Equipped Spells",
                "蓝琥珀链坠提高专注值上限，蓝露滴圣杯瓶能补回已消耗的专注值。想减少每次施法的消耗，魔法选辉石粪金龟，祷告选祷告粪金龟。两件头具都会增加受到的伤害。",
                "The Cerulean Amber Medallion raises maximum FP. A Cerulean flask restores spent FP. "
                "Glintstone Scarab cuts sorcery costs and Incantation Scarab cuts incantation costs. "
                "Both helmets increase the damage you take.",
                ("er:accessory:1010", "er:goods:1051", "er:protector:1902000", "er:protector:1901000"),
            ),
            Chapter(
                "两格魔法里的满月、暗月与双月", "Two-Slot Moon Sorceries",
                "菈妮的暗月要智力 68，蕾娜菈的满月要 70，两者都把月亮送向敌人。"
                "蕾菈娜的双月要智力 72，月亮在身边接连砸向地面。三道魔法各占两格。",
                "Ranni’s Dark Moon at 68 Intelligence and Rennala’s Full Moon at 70 fly towards the enemy. "
                "Rellana’s Twin Moons at 72 strike the ground around you. Each costs two slots.",
                ("er:goods:4361", "er:goods:4360", "er:goods:2004320"),
            ),
            Chapter(
                "两格魔法里的星雨、陨石与岩刃", "Two-Slot Star and Stone Sorceries",
                "创星雨施展后会持续落下，艾丝缇陨石则能靠持续施法让陨石接连坠落。"
                "岩块刀刃从地面刺出，蓄力可连出三次。每道占两格。",
                "Founding Rain of Stars lingers after casting. Keep casting Meteorite of Astel to sustain the "
                "barrage, or charge Blades of Stone for three eruptions. Each takes two slots.",
                ("er:goods:4210", "er:goods:4701", "er:goods:2004700"),
            ),
            Chapter(
                "兼需智力与信仰的两格魔法", "Two-Slot Sorceries Requiring Intelligence and Faith",
                "拉卡德的怨魂沿飞行轨迹延迟爆炸，要智力 40、信仰 18。"
                "融泥漩命中后散出灵火，要智力 32、信仰 26。两道各占两格。",
                "Rykard’s Rancor leaves delayed explosions at 40 Intelligence and 18 Faith. Vortex of Putrescence "
                "spreads ghostflame on impact at 32 Intelligence and 26 Faith. Both take two slots.",
                ("er:goods:4830", "er:goods:2006200"),
            ),
            Chapter(
                "两格祷告里的火球与癫火", "Two-Slot Fireballs and Frenzied Flame",
                "感受巨人火焰吧用信仰 30 就能投出大火球。恶神火焰与米德拉的癫火都要 41，前者爆开后点燃地面，"
                "后者能边走边释放。梅瑟莫的火球要 60。每道各占两格。",
                "Giantsflame Take Thee needs 30 Faith. At 41, Flame of the Fell God ignites the ground while "
                "Midra’s Flame of Frenzy allows movement. Messmer’s Orb needs 60. Each takes two slots.",
                ("er:goods:6100", "er:goods:6110", "er:goods:2007300", "er:goods:2007820"),
            ),
            Chapter(
                "两格龙飨祷告与死亡雷击", "Two-Slot Dragon Communion and Death Lightning",
                "桂奥尔的咆哮降低周围敌人的攻防。贝勒的残虐以咆哮引爆热风，贝勒的焰雷则用尖骨敲击。"
                "同样占两格的死亡雷击属于古龙祷告，蓄力能延长落雷时间。",
                "Greyoll’s Roar weakens nearby enemies. Bayle’s Tyranny blasts the area and Bayle’s Flame "
                "Lightning strikes with bone. Death Lightning also costs two slots and charging extends its storm.",
                ("er:goods:7090", "er:goods:2007000", "er:goods:2007010", "er:goods:5040"),
            ),
            Chapter(
                "两格祷告里的光柱、流星与治疗", "Two-Slot Light, Stars and Healing",
                "旋流在目标脚下升起光柱，米凯拉的光也用光柱攻击。想打向四周可用艾尔登流星，"
                "近身接光波可用黑剑，要持续治疗附近同伴则留两格给小黄金树。",
                "Spira and Light of Miquella attack with pillars of light. Elden Stars covers the surroundings "
                "and Black Blade follows a strike with a wave. Minor Erdtree heals nearby allies. Each takes two slots.",
                ("er:goods:2007720", "er:goods:2006700", "er:goods:6720", "er:goods:7530", "er:goods:2006670"),
            ),
            Chapter(
                "占三格的彗星亚兹勒、猩红艾奥尼亚与龙王吐息", "Three-Slot Sorceries and Incantations",
                "彗星亚兹勒要智力 60，可持续放出彗星。猩红艾奥尼亚要信仰 35，引爆猩红腐败。"
                "普拉顿桑克斯的凋亡要信仰 36，从空中喷出金色吐息，三者各占三格。",
                "Comet Azur sustains a beam at 60 Intelligence. Scarlet Aeonia unleashes rot at 35 Faith and "
                "Placidusax’s Ruin breathes gold from the air at 36 Faith. Allow three slots for each.",
                ("er:goods:4200", "er:goods:7240", "er:goods:7050"),
            ),
        ),
    ),
)
