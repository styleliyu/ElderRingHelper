"""Reading paths through perfumes, spirit ashes and throwing pots."""

from .topic_collection_model import Chapter, Collection


TOOLS: tuple[Collection, ...] = (
    Collection(
        "perfume-bottles", "调香瓶武器与香药制作", "Perfume Bottle Weapons and Crafted Aromatics",
        "火花调香瓶能反复挥洒火粉，制成的振奋香能替同伴挡下大部分伤害。",
        "Swing a Firespark Perfume Bottle to scatter flames, or craft Uplifting Aromatic to soften the next "
        "blow for nearby allies. The weapon takes upgrades and skills, while the aromatic needs an empty "
        "bottle, a cookbook and ingredients.",
        (
            Chapter(
                "火花、雷电与寒气调香瓶的能力要求", "Firespark, Lightning and Chilling Bottle Requirements",
                "幽影之地的这三把瓶子都只需３点力气。火花看灵巧１４，雷电要灵巧１６和信仰１４，寒气要灵巧、"
                "智力各１３，打出魔力伤害并带６０点冻伤累积。",
                "These three weapons from the Realm of Shadow need 3 Strength. Firespark takes 14 Dexterity, "
                "Lightning takes 16 Dexterity and 14 Faith, and Chilling needs 13 each in Dexterity and "
                "Intelligence for magic damage with 60 frost buildup.",
                ("er:weapon:61500000", "er:weapon:61530000", "er:weapon:61510000"),
            ),
            Chapter(
                "癫火与剧毒调香瓶的异常效果", "Madness and Deadly Poison Bottles",
                "癫火瓶需要力气３、灵巧１０、智力和信仰各１２，火伤之外还带６０点发狂累积。"
                "休里耶调制的剧毒瓶要力气３、灵巧１３、感应１８，面板中毒累积６６，专用战技能从头顶大范围洒下毒粉。",
                "Frenzyflame requires 3 Strength, 10 Dexterity, 12 Intelligence and 12 Faith, with fire damage "
                "and 60 madness buildup. Thiollier’s Deadly Poison bottle needs 3 Strength, 13 Dexterity and 18 "
                "Arcane, lists 66 poison buildup and has a dedicated overhead spray.",
                ("er:weapon:61520000", "er:weapon:61540000", "er:skill:5490", "er:npc:141900"),
            ),
            Chapter(
                "从踢击换到四面或串联火花香", "Kick, Wall of Sparks and Rolling Sparks",
                "火花、寒气、癫火和雷电瓶默认用踢击破防，带砥石小刀到赐福可换装一种火花香战灰。四面火花香延迟环爆，"
                "蓄力可扩大范围并增伤，串联火花香向前连爆，两者都随瓶种改变火花性质。",
                "Firespark, Chilling, Frenzyflame and Lightning start with the guard-breaking Kick. Use the "
                "Whetstone Knife at a grace to fit one skill at a time, choosing a delayed ring that gains "
                "reach and power when charged or a line of successive bursts ahead, both shaped by the bottle.",
                (
                    "er:skill:503", "er:goods:8590", "er:goods:9116", "er:gem:404000",
                    "er:skill:4040", "er:gem:405000", "er:skill:4050",
                ),
            ),
            Chapter(
                "两种火花香战灰的拾取与复制", "Finding and Copying the Two Spark Ashes of War",
                "找四面火花香可从幽影城的拾取线索入手，串联火花香的线索在幽影亚坛。要在另一把瓶子上也装同一战技，"
                "拿失力战灰找圆桌厅堂的铁匠修古复制，施放时留意专注值。",
                "Look in Shadow Keep for Wall of Sparks and Scadu Altus for Rolling Sparks. To equip the same "
                "skill on a second bottle, take Lost Ashes of War to Smithing Master Hewg at Roundtable Hold "
                "and budget FP for the skill.",
                ("er:goods:10070", "er:npc:121300", "er:place:21000", "er:place:69000", "er:goods:9129"),
            ),
            Chapter(
                "调香师盾的格挡和无战技", "Parry and No Skill on the Perfumer’s Shield",
                "调香师盾需要力气８，重１．５，能提高免疫力，自带的格挡要配合近身攻击的时机使用。"
                "若想持盾时直接施展另一手的调香瓶战技，可给盾装上无战技。",
                "The Perfumer’s Shield needs 8 Strength, weighs 1.5 and improves immunity. Time its built-in "
                "Parry against a close attack, or fit No Skill to the shield to use the bottle skill in your "
                "other hand.",
                ("er:weapon:30010000", "er:skill:302", "er:gem:30200", "er:gem:30900", "er:skill:10"),
            ),
            Chapter(
                "调香容器、工具皮袋与拉纳香油瓶", "Crafting Containers and Perfumed Oil of Ranah",
                "找咖列买工具皮袋，在调香师的隐藏洞窟附近找空瓶。从主选单制作香药，每份占用一个瓶子，用完可再装。"
                "瓶装香药使用时要花专注值，幽影之地另有消耗专注值向前喷火的拉纳香油瓶。",
                "Buy a Crafting Kit from Kalé, look near Perfumer’s Grotto for empty bottles and open Item Crafting. Each "
                "aromatic ties up one bottle until used and costs FP to activate, while the separate Perfumed "
                "Oil of Ranah from the Realm of Shadow spends FP to project fire ahead.",
                (
                    "er:goods:9510", "er:goods:8500", "er:goods:9113", "er:goods:9135",
                    "er:place:31180", "er:goods:2003140", "er:npc:180000",
                ),
            ),
            Chapter(
                "调香师笔记一，火花香与振奋香", "Perfumer’s Cookbook 1, Sparks and Protection",
                "两种香都消耗专注值，各用１朵亚塔斯花。火花香再加１份米兰达花粉，向前铺开火星，"
                "振奋香另加洞窟苔藓的花苞、银色泪滴空壳和亚缇莉亚叶各１份，"
                "让自己与附近同伴提升攻击力并减轻下一击的伤害。",
                "Both spend FP and start with one Altus Bloom. Add one Miranda Powder for a forward spray of "
                "sparks, or one each of Budding Cave Moss, Silver Tear Husk and Arteria Leaf to boost attack "
                "and soften the next hit for you and nearby allies.",
                (
                    "er:goods:3510", "er:goods:3500", "er:goods:9384", "er:goods:20681",
                    "er:goods:15150", "er:goods:20841", "er:goods:20825", "er:goods:20691",
                ),
            ),
            Chapter(
                "调香师笔记二，毒发喷雾与狂热香药", "Perfumer’s Cookbook 2, Poison and Bloodboil",
                "在城主大厅一带找第二册。毒发喷雾用亚塔斯花、米兰达花粉和毒花各１份，喷雾累积中毒。狂热香药用亚塔斯花２朵，"
                "加洞窟苔藓的花苞、章鱼卵和亚缇莉亚叶各１份，换来更高攻击力和精力上限，代价是承受更多伤害。",
                "Look near Castellan’s Hall for Book 2. Poison Spraymist builds poison with one each of Altus Bloom, Miranda Powder and Poisonbloom. "
                "Bloodboil takes two Altus Blooms and one each of Budding Cave Moss, Land Octopus Ovary and "
                "Arteria Leaf to raise attack and maximum stamina at the cost of taking more damage.",
                ("er:goods:3580", "er:goods:3550", "er:goods:9385", "er:place:630050", "er:goods:20650", "er:goods:15140"),
            ),
            Chapter(
                "调香师笔记三，铁壶香药", "Perfumer’s Cookbook 3 and Ironjar Aromatic",
                "在亚雷萨副墓地附近找第三册。用亚塔斯花２朵、洞窟苔藓的花苞１份和活壶碎片３片做铁壶香药。"
                "喝下能提高减伤率和强韧度，但行动变慢也更怕雷。",
                "Look near Auriza Side Tomb for Book 3. Use two Altus Blooms, one Budding Cave Moss and "
                "three Living Jar Shards for Ironjar, trading mobility and lightning resistance for poise and protection.",
                ("er:goods:3520", "er:goods:9386", "er:goods:15410", "er:place:30130"),
            ),
            Chapter(
                "调香师笔记四，酸蚀喷雾", "Perfumer’s Cookbook 4 and Acid Spraymist",
                "到安瑟尔河找商人买第四册。用亚塔斯花和米兰达花粉各１份、蚁酸石４块做酸蚀喷雾，暂时削弱对手武器的攻击力。",
                "A merchant in Ainsel River sells Book 4. Mix an Altus Bloom, a Miranda Powder and four "
                "Formic Rocks into Acid Spraymist to weaken enemy weapons briefly.",
                ("er:goods:3610", "er:goods:9392", "er:goods:20852", "er:place:12012"),
            ),
            Chapter(
                "火花、寒气、癫火、雷电瓶的锻造石", "Smithing Stones for the Four Bottles with Swappable Skills",
                "这四把瓶子走普通强化路线。锻造石【１】到【８】每档覆盖三级，先升到＋２４，"
                "最后用古龙岩锻造石升到＋２５。",
                "Firespark, Chilling, Frenzyflame and Lightning use regular reinforcement. Smithing Stones 1 "
                "through 8 each cover three levels up to +24, then an Ancient Dragon Smithing Stone brings the "
                "weapon to +25.",
                (
                    "er:goods:10100", "er:goods:10101", "er:goods:10102", "er:goods:10103",
                    "er:goods:10104", "er:goods:10105", "er:goods:10106", "er:goods:10107",
                    "er:goods:10140", "er:goods:9131",
                ),
            ),
            Chapter(
                "剧毒调香瓶的失色锻造石", "Somber Stones for the Deadly Poison Bottle",
                "剧毒瓶从＋１到＋９逐级用对应编号的失色锻造石，＋１０用古龙岩失色锻造石。升级能提高基础物理攻击力，"
                "起点和终点的中毒累积都为６６。",
                "For Deadly Poison, match each level from +1 to +9 to the numbered Somber Smithing Stone and "
                "use a Somber Ancient Dragon Smithing Stone for +10. Base physical attack rises, while poison "
                "buildup reads 66 at both ends.",
                (
                    "er:goods:10160", "er:goods:10161", "er:goods:10162", "er:goods:10163",
                    "er:goods:10164", "er:goods:10165", "er:goods:10166", "er:goods:10167",
                    "er:goods:10200", "er:goods:10168",
                ),
            ),
            Chapter(
                "两条强化路线的矿工铃珠", "Miner’s Bell Bearings for Both Upgrade Paths",
                "交给圆桌厅堂的孪生老妪后，锻造石矿工的前四颗铃珠依次供应一到八号锻造石，每颗对应两档。"
                "失色石矿工的前四颗也按两档一组，第五颗另开九号失色石。",
                "Give the bearings to the Twin Maiden Husks at Roundtable Hold. The four Smithing-Stone Miner’s "
                "bearings and the first four Somberstone Miner’s bearings each unlock two successive grades "
                "through 8, and the fifth Somberstone bearing adds grade 9.",
                (
                    "er:goods:8951", "er:goods:8952", "er:goods:8953", "er:goods:8954",
                    "er:goods:8955", "er:goods:8956", "er:goods:8957", "er:goods:8958",
                    "er:goods:8959", "er:npc:160000",
                ),
            ),
            Chapter(
                "调香与战技护符，专注值补给", "Perfume and Skill Talismans, FP Supply",
                "调香师护符提升调香术威力，战士壶碎片与亚历山大的碎片用于战技增伤，蓄力战技还可看葛孚雷的肖像。"
                "卡利亚徽章能省战技消耗，香药和战技共用的专注值可用蓝露滴圣杯瓶或恩惠蓝露滴护符补充。",
                "Perfumer’s Talisman boosts perfume arts, the two jar shards boost skill attacks, and Godfrey "
                "Icon covers charged skills. Carian Filigreed Crest cuts skill costs, while a Cerulean Flask or "
                "Blessed Blue Dew Talisman replenishes the FP used by both skills and aromatics.",
                (
                    "er:accessory:2220", "er:accessory:1230", "er:accessory:1231", "er:accessory:3090",
                    "er:accessory:6020", "er:goods:1051", "er:accessory:8000",
                ),
            ),
            Chapter(
                "按瓶种选对蝎护符与破露滴", "Elemental Scorpion Charms and Cracked Tears",
                "火花和癫火瓶看火属性，寒气瓶看魔力，雷电瓶看雷属性。相应的对蝎护符能提高属性攻击力但会降低减伤率，"
                "想要短时间强化也可以在灵药圣杯瓶里调入对应的破露滴。",
                "Match fire to Firespark and Frenzyflame, magic to Chilling and lightning to Lightning. A "
                "matching Scorpion Charm boosts that attack type at the cost of damage negation, while a "
                "Shrouding Cracked Tear in the Flask of Wondrous Physick offers a temporary boost.",
                (
                    "er:accessory:2020", "er:accessory:2000", "er:accessory:2010", "er:goods:11028",
                    "er:goods:11029", "er:goods:11030", "er:goods:250",
                ),
            ),
            Chapter(
                "中毒与发狂生效后的增伤装备", "Attack Bonuses from Poison or Madness",
                "附近有人中毒时可用腐败眷属的欢愉、蘑菇王冠或毒皮手套提高攻击力，前两件也适用于猩红腐败。"
                "老翁的欢愉和癫狂皮手套看周围人物发狂，黑头罩则要求自己发狂。",
                "Poison nearby can trigger Kindred of Rot’s Exultation, Mushroom Crown or Poisoned Hand, with "
                "the first two also responding to scarlet rot. Aged One’s Exultation and Madding Hand respond "
                "to madness nearby, while Black Dumpling requires madness in the wearer.",
                (
                    "er:accessory:2170", "er:protector:2010000", "er:weapon:21520000", "er:accessory:8060",
                    "er:weapon:21530000", "er:protector:2020000",
                ),
            ),
            Chapter(
                "王城调香师与旅行调香师的防具", "Perfumer and Traveler Armor",
                "王城调香师穿刺绣围裙，旅行调香师换成皮革，两套的上衣重量都是５．１。想减轻负重，"
                "可选重量４．１的轻装上衣，头部、手部与腿部装备各自独立。",
                "The capital’s embroidered apron and the traveler’s leather version each weigh 5.1. Either "
                "altered chest piece weighs 4.1, so you can save one unit of load while keeping the same "
                "headwear, gloves and legwear.",
                (
                    "er:protector:90100", "er:protector:91100", "er:protector:90000", "er:protector:90200",
                    "er:protector:90300", "er:protector:100100", "er:protector:101100", "er:protector:100000",
                    "er:protector:100200", "er:protector:100300",
                ),
            ),
            Chapter(
                "堕落调香师防具与调香师骨灰", "Depraved Perfumer Armor and Perfumer Summons",
                "堕落调香师长袍重量５，轻装为４，长裤本身就重４．３，配装时记得一起算。想让调香师并肩参战，"
                "可查托莉夏和卡尔曼的骨灰。",
                "The Depraved Perfumer Robe weighs 5, or 4 when altered, and the trousers alone weigh 4.3. For "
                "a perfumer companion, look up the spirits of Tricia and Carmaan.",
                (
                    "er:protector:540100", "er:protector:541100", "er:protector:540000", "er:protector:540200",
                    "er:protector:540300", "er:goods:217000", "er:goods:216000",
                ),
            ),
        ),
    ),
    Collection(
        "spirit-summons", "骨灰召唤与强化", "Summoning and Upgrading Spirit Ashes",
        "离群野狼分散敌人注意，大盾士兵守在前排，勒缇娜在原地放箭。",
        "Lone Wolves distract enemies, Greatshield Soldiers hold the front and Latenna shoots from one spot. "
        "Check the monument icon and summoning cost first, then match the glovewort to the ashes when "
        "upgrading.",
        (
            Chapter(
                "召魂铃的购买线索与召咒魂铃的区别", "Where to Find the Spirit Calling Bell and How the Wraith Bell Differs",
                "手里有骨灰却缺召魂铃，可以去圆桌厅堂找孪生老妪。名字相近的召咒魂铃消耗专注值唤出咒魂，"
                "可以连续摇动，无法替代召魂铃。",
                "If you have ashes but lack the Spirit Calling Bell, check the Twin Maiden Husks at Roundtable "
                "Hold. The Wraith Calling Bell can be rung repeatedly to call wraiths for FP, but it cannot "
                "activate ashes.",
                ("er:goods:8158", "er:npc:160000", "er:goods:3080"),
            ),
            Chapter(
                "还魂碑、召唤消耗与联机限制", "Rebirth Monuments, Summoning Costs and Multiplayer",
                "带召魂铃靠近还魂碑，画面左侧出现碑文图案时可用骨灰，一次只能召唤一种灵魂，通常消耗专注值。"
                "一般联机时无法召唤，竞技场有允许使用骨灰的对战。",
                "With the bell in hand, look for the icon on the left near a rebirth monument and use one kind "
                "of ashes at a time, usually for FP. Regular multiplayer disables summoning, though some "
                "Colosseum matches allow ashes.",
                ("er:goods:9127", "er:goods:9111", "er:goods:9152"),
            ),
            Chapter(
                "消耗血量的仿身泪滴与血怪咒术师", "HP Costs for Mimic Tear and Bloodfiend Hexer",
                "在黑夜神域附近可找仿身泪滴，它会模仿你的模样参战，血怪咒术师则会使用血焰咒术。"
                "两者都从血量扣除召唤费用，出手前给自己留足血量。",
                "Look near Night’s Sacred Ground for Mimic Tear to bring a copy of yourself into battle, or "
                "pick the Bloodfiend Hexer for bloodflame. Both draw on HP, so leave yourself enough health to "
                "survive the next hit.",
                ("er:goods:207000", "er:place:120208", "er:goods:2201000"),
            ),
            Chapter(
                "消耗血量的毒雾群与自爆活壶", "HP Costs for Poison Clouds and Exploding Jars",
                "这三组也消耗血量，３只陆生海鞘在远处现身喷毒，５只小米兰达缓慢散出毒粉，遇火很脆弱。"
                "特攻先锋群的３只小壶死亡会爆炸，碰火更会立刻引爆，记得避开以免被波及。",
                "These groups also cost HP. Three Land Squirts spray poison from a distance, five slow Miranda "
                "Sprouts shed toxic pollen but fear fire, and the three Soldjars explode on death or "
                "immediately on contact with fire, endangering allies too.",
                ("er:goods:244000", "er:goods:245000", "er:goods:246000"),
            ),
            Chapter(
                "狼群、鼠群和夜间更凶的亚人", "Wolves, Rats and Nighttime Demi-Humans",
                "３只离群野狼动作快，适合干扰敌人，５名徘徊权贵和５名亚人则胜在人多，亚人入夜更勇猛。"
                "大老鼠不花专注值，起初３只在远方现身，强化后数量会增加。",
                "Three fast wolves harry foes, while Wandering Nobles and Demi-Humans each bring five allies, "
                "with the latter fighting harder at night. Giant Rats cost no FP and appear farther away, "
                "starting with three and gaining numbers as you upgrade.",
                ("er:goods:232000", "er:goods:240000", "er:goods:234000", "er:goods:233000"),
            ),
            Chapter(
                "举盾防守、吸引敌人与抵挡刀剑", "Shield Walls, Decoys and Resistance to Blades",
                "５名大盾士兵会合力牵制，２名罗德尔士兵配矛和大盾，４名腐烂长生者在远处呻吟引敌。"
                "结晶人耐刀剑却怕打击，想兼顾远攻还可选能发射拳头的锻造魔像泰乌尔。",
                "Five Greatshield Soldiers pin foes down, two Leyndell Soldiers guard with spears and shields, "
                "and four Putrid Corpses draw attention from afar. The Crystalian withstands blades but "
                "struggles against strikes, while Taylew can fire his fists at range.",
                ("er:goods:248000", "er:goods:252000", "er:goods:215000", "er:goods:208000", "er:goods:2212000"),
            ),
            Chapter(
                "能复活的骸骨与会隐身、自爆的士兵", "Reviving Skeletons, Vanishing Troops and Explosive Soldiers",
                "２名骸骨民兵和单独行动的骸骨山贼只要没被补上致命一击就能复活，倒下时可替它们引开敌人。"
                "５名灵庙士兵靠消失再现身扰敌，４名圣树士兵陷入劣势会自爆。",
                "Two Skeletal Militiamen or a lone Skeletal Bandit can rise again if spared a finishing blow, "
                "so draw enemies away when they fall. Five Mausoleum Soldiers vanish and reappear, while the "
                "four Haligtree Soldiers can blow themselves up when outmatched.",
                ("er:goods:212000", "er:goods:213000", "er:goods:254000", "er:goods:255000"),
            ),
            Chapter(
                "锤弩配合、火焰突击与蓄力士兵", "Hammer and Crossbow Teams, Fire and Charged Attacks",
                "葛瑞克士兵由锤手顶在前面、弩手在后，雷亚卢卡利亚士兵则由２名小兵和１名士兵组成。"
                "拉塔恩的２名士兵一出场就持火焰武器进攻，梅瑟莫的斧兵和矛兵都擅长蓄力攻击。",
                "Godrick’s hammer wielder screens a crossbowman, while Raya Lucaria sends two foot soldiers and "
                "a soldier. Radahn’s pair go straight into battle with fiery weapons, and Messmer’s axe and "
                "spear wielders both excel at charged attacks.",
                ("er:goods:250000", "er:goods:251000", "er:goods:253000", "er:goods:2207000"),
            ),
            Chapter(
                "原地射击、空中放箭与重力箭雨", "Fixed Archers, Aerial Shots and Gravity Arrows",
                "眠狼的破屋附近有勒缇娜的线索，她会留在召唤处，先挑视野开阔的位置。祖灵之民擅射，"
                "带翼混种能边飞边射，３名操弓士兵能齐射寒冷灵火箭，大弓手奥加还可回应一次咆哮降下重力箭雨。",
                "Look near the Slumbering Wolf’s Shack for Latenna and give her a clear line of fire because "
                "she stays put. The Ancestral Follower excels with a bow, the Winged Misbegotten shoots in "
                "flight, three Archers fire cold ghostflame volleys, and Ogha answers a roar once with gravity "
                "arrows.",
                (
                    "er:goods:204000", "er:place:620030", "er:goods:209000", "er:goods:210000",
                    "er:goods:249000", "er:goods:257000",
                ),
            ),
            Chapter(
                "弩手、投壶小恶魔与人偶火力", "Crossbows, Pot Throwers and Artillery",
                "随从能换用刺剑与弩，２只尖牙小恶魔靠魔力壶扰敌，大嘴小恶魔从后方开炮。人偶士兵双手持弓，"
                "鸟身人偶能从空中投火焰壶，两种人偶都是一对出战，也都可能失控或故障。",
                "The Page wields a rapier and crossbow, two Fanged Imps throw Magic Pots, and the Bigmouth Imp "
                "fires a cannon from the rear. Marionettes shoot bows with both hands and Avionettes drop Fire "
                "Pots, each arriving in pairs that can malfunction.",
                ("er:goods:220000", "er:goods:203000", "er:goods:2210000", "er:goods:225000", "er:goods:226000"),
            ),
            Chapter(
                "毒液、腐败、出血与丝线攻击", "Venom, Rot, Blood Loss and Threads",
                "腐败野狗用带腐败毒素的牙撕咬，灵魂水母喷毒，蜘蛛蝎在远处出现后用毒尾进攻。"
                "３只人形苍蝇中有１只从后方吐毒，３名恶兵擅长打出出血，腐败眷属的攻击手段则是黏性丝线。",
                "The Rotten Stray bites with rot-tainted teeth, the Jellyfish spits venom, and the Spider "
                "Scorpion appears at a distance and uses its poisonous tail. One of three Man-Flies spits "
                "poison from behind, three Vulgar Militia specialize in blood loss, and the Kindred of Rot "
                "attacks with sticky threads.",
                (
                    "er:goods:235000", "er:goods:236000", "er:goods:2204000", "er:goods:2211000",
                    "er:goods:242000", "er:goods:224000",
                ),
            ),
            Chapter(
                "战鹰、提振士气的汀涅与守墓鸟", "Warhawk, Deenh’s Rallying Cry and Gravebird",
                "战鹰爪部装有薄刀，风暴鹰汀涅能用叫声鼓舞同伴，守墓鸟则会飞行和喷吐灵火。"
                "另有一份叫风暴鹰古王的骨灰，古王不会回应召唤，选出战同伴时要分清。",
                "A Warhawk has blades in place of talons, Deenh’s cry rallies allies, and a Gravebird flies and "
                "breathes ghostflame. The similarly named Stormhawk King refuses every summons, so keep that "
                "distinction in mind when choosing a companion.",
                ("er:goods:237000", "er:goods:238000", "er:goods:2202000", "er:goods:8194"),
            ),
            Chapter(
                "辉石魔法师、双贤与战场魔法师", "Glintstone, Twinsage and Battle Mages",
                "权贵魔法师只会初阶魔法，辉石魔法师学的是辉石流星，双贤魔法师则能用辉石彗星和结晶散射。"
                "想找兼用海摩炮弹与大槌的同伴，可选战场魔法师犹格。",
                "The Noble Sorcerer knows basic magic, the Glintstone Sorcerer studied Glintstone Stars, and "
                "the Twinsage learned Glintstone Cometshard and Crystal Burst. Battlemage Hugues brings both "
                "the Cannon and Gavel of Haima.",
                (
                    "er:goods:241000", "er:goods:218000", "er:goods:219000", "er:goods:221000",
                    "er:goods:4040", "er:goods:4020", "er:goods:4090", "er:goods:4080",
                    "er:goods:4120",
                ),
            ),
            Chapter(
                "神圣术法、泡泡与寒冷吐息", "Holy Arts, Bubbles and Frosty Breath",
                "神谕众使者一次来４位，能施展神圣术法，２名泥人脚步慢却不易硬直，会施放大小泡泡。"
                "需要能翻滚换位的同伴，可选持波纹剑、吐寒气的２名白金之子。",
                "Four Oracle Envoys use holy arts, while two slow Claymen resist staggering and cast bubbles of "
                "both sizes. For a pair that can roll to reposition, the Albinaurics carry ripple swords and "
                "breathe frost.",
                ("er:goods:214000", "er:goods:222000", "er:goods:211000"),
            ),
            Chapter(
                "火焰祷告、癫火、熔岩与雷电", "Fire Incantations, Frenzy, Magma and Lightning",
                "火焰习武修士耐火且会火焰祷告，亚蒙追随黑焰，流浪民族能从眼中迸出癫火但血量偏低。蛇人挥动熔岩软鞭，"
                "２位亚兹拉的兽人则用带雷电的武器近战。",
                "The Fire Monk resists fire and casts flame incantations, Amon follows the black flame, and the "
                "Nomad unleashes frenzy from the eyes but has little HP. The Man-Serpent swings a magma whip, "
                "and the two Azula Beastmen carry lightning weapons.",
                ("er:goods:227000", "er:goods:228000", "er:goods:205000", "er:goods:229000", "er:goods:230000"),
            ),
            Chapter(
                "立刻进攻的剑士与咆哮增攻的佣兵", "Immediate Attackers and the Sellsword’s Roar",
                "猎犬骑士弗罗和挥动圆刀的咒剑士米拉一出场就开打，凯丹佣兵能咆哮增攻，亚人剑士约西修习连星剑。"
                "发狂南瓜头士兵力气大，遇上出血或听见昆虫振翅却会失控。",
                "Bloodhound Knight Floh and the circling blades of Curseblade Meera rush in immediately, the "
                "Kaiden Sellsword roars to raise attack, and Yosh trained with the Star-Lined Sword. Mad "
                "Pumpkin Head has great strength but loses control around blood loss or buzzing insects.",
                (
                    "er:goods:239000", "er:goods:2200000", "er:goods:231000", "er:goods:2206000",
                    "er:goods:243000", "er:weapon:2520000",
                ),
            ),
            Chapter(
                "失乡骑士双翼与尊腐骑士芬雷", "The Two Banished Knights and Cleanrot Knight Finlay",
                "奥雷格与英格威尔曾并称风暴王的双翼，追猎叛徒的是奥雷格，长年守城的是英格威尔，两人各有独立骨灰。"
                "两名骑士和曾护送玛莲妮亚返回圣树的芬雷都保有名字，强化时准备灵依墓地铃兰。",
                "Oleg hunted traitors and Engvall guarded a castle, and each of the two Wings of the Storm King "
                "has separate ashes. Use Ghost Glovewort for these named knights and for Finlay, the Cleanrot "
                "Knight who carried Malenia back to the Haligtree.",
                ("er:goods:201000", "er:goods:202000", "er:goods:223000"),
            ),
            Chapter(
                "黑刀、落雷与幻影枪", "Black Knife, Thunderbolt and Spectral Lance",
                "狄希是手持死亡卢恩黑刀的刺客，克里斯托福能使出落雷，露缇尔则能投出幻影枪。想亲自试用后两种招式，"
                "可以查对应的战灰和战技。",
                "Tiche carried a Black Knife imbued with the Rune of Death, Kristoff can call down a "
                "Thunderbolt, and Lhutel throws a Spectral Lance. Check the matching skills and Ashes of War to "
                "try the latter two attacks yourself.",
                (
                    "er:goods:200000", "er:goods:256000", "er:goods:258000", "er:weapon:1010000",
                    "er:gem:21600", "er:skill:216", "er:gem:22600", "er:skill:226",
                ),
            ),
            Chapter(
                "调香师与恶兆猎人的骨灰线索", "Where to Look for Perfumers and the Omenkiller",
                "想召唤曾是治愈者的托莉夏，可查丑恶地下墓地的首领奖励，堕落调香师卡尔曼则有火山官邸附近的拾取线索。"
                "罗洛也曾调香，找他的骨灰可从东亚坛神授塔门口附近的首领奖励入手。",
                "Check the boss reward at Unsightly Catacombs for Tricia, a former healer, and look near "
                "Volcano Manor for the ashes of Carmaan, a depraved perfumer. For Rollo, the perfumer who "
                "became an Omenkiller, check the boss reward near the gate of the Divine Tower of East Altus.",
                (
                    "er:goods:217000", "er:place:30120", "er:goods:216000", "er:place:16000",
                    "er:goods:247000", "er:place:341400",
                ),
            ),
            Chapter(
                "流体武器、双斧与咆哮傀儡", "Puppets with Flowing Weapons, Twin Axes and a Cursed Roar",
                "黑夜女巫与剑士是结伴挥舞流体武器的姊妹，涅斐丽的傀儡双持鹰斧施放雷电风暴，"
                "食粪者的傀儡则挥动脊椎骨大剑并发出诅咒咆哮。赛尔维斯的药水提到了涅斐丽，处理药水前可先核对人选。",
                "The Nightmaiden and Swordstress wield flowing weapons together, Nepheli’s puppet calls a "
                "thunderstorm with twin axes, and the Dung Eater’s puppet roars a curse while wielding a spine "
                "blade. Seluvis’s Potion names Nepheli, so check the intended recipient before handing it over.",
                (
                    "er:goods:206000", "er:goods:259000", "er:goods:260000", "er:weapon:14140000",
                    "er:weapon:3160000", "er:goods:8164",
                ),
            ),
            Chapter(
                "治疗、催眠与投壶傀儡", "Healing, Sleep Arrows and Throwing Pots",
                "赛尔维斯的傀儡中，瑟萝莉娜能执行恢复祷告并投掷圣水壶，朵罗雷丝用小弓发射托莉娜箭。"
                "若想让同伴灵活换用不同的壶，可选壶男。",
                "Among Seluvis’s puppets, Therolina heals and throws Holy Water Pots, and Dolores fires Trina’s "
                "arrows from a shortbow. Pick Jarwight for a companion who switches between different types of "
                "throwing pot.",
                ("er:goods:261000", "er:goods:262000", "er:goods:263000", "er:npc:130700", "er:goods:350"),
            ),
            Chapter(
                "和瑟萝莉娜一起用圣水壶", "Carrying Holy Water Pots Alongside Therolina",
                "找咖列买工具皮袋和龟裂壶。按传道士的制作笔记【１】，用蘑菇、褪色金轮草各１份装一壶。投掷要花专注值，用它击倒死诞者能阻止复活。",
                "Kalé sells a Crafting Kit and Cracked Pots. With Missionary’s Cookbook [1], pack 1 Mushroom "
                "and 1 Tarnished Golden Sunflower into a Cracked Pot. Throwing it costs FP. Use it to finish "
                "off Those Who Live in Death and keep them from rising again.",
                (
                    "er:goods:8500", "er:npc:180000", "er:goods:9113", "er:goods:9500",
                    "er:goods:9361", "er:goods:20685",
                ),
            ),
            Chapter(
                "幽影之地的黑骑士、角战士与神鸟战士", "Black Knights, Horned Warriors and Divine Birds",
                "安卓斯和修都能引出熔炉的力量，想看双头剑连招可选副团长修。角战士能在大曲剑上施展角降临，"
                "神鸟战士奥尼斯则借降神获得双翼与羽毛。",
                "Andreas and Huw both draw on the Crucible, with Captain Huw favoring flowing twinblade "
                "attacks. The Horned Warrior invokes horns on a curved greatsword, while Divine Bird Warrior "
                "Ornis gains wings and feathers through divine invocation.",
                ("er:goods:2208000", "er:goods:2209000", "er:goods:2214000", "er:goods:2213000"),
            ),
            Chapter(
                "火焰骑士、约兰与赐福覆眼膜", "Fire Knights, Jolán and the Iris of Grace",
                "希德会火焰祷告，昆兰一出场便以火焰穿刺，昆兰和黑夜剑士约兰的骨灰都与交付赐福覆眼膜有关。"
                "约兰能用暗黑刀突破防御，加入安娜的傀儡后，两人可用刀与钩爪一同破防。",
                "Hilde casts fire incantations and Queelign immediately attacks with fiery thrusts. Queelign "
                "and Jolán both received an Iris of Grace, and adding Anna’s puppet to Jolán’s ashes pairs a "
                "guard-piercing blade with claws that also bypass defenses.",
                (
                    "er:goods:2203000", "er:goods:2218000", "er:goods:2219000", "er:goods:2220000",
                    "er:goods:2002120", "er:skill:4140", "er:weapon:9500000", "er:weapon:22500000",
                ),
            ),
            Chapter(
                "恢复血量、提高减伤与削弱雷防", "Healing, Damage Negation and Lightning Support",
                "指虫会帮召唤者回血，２名拷问官中一人负责恢复，另一人提高自己的攻击力。"
                "古龙芙柔桑克斯能提高自己与附近同伴的各项减伤率，花岩槌的战技「花之龙雷」命中还能降低敌人的雷属性减伤率。",
                "A Fingercreeper heals its summoner, while one Inquisitor heals and the other raises her own "
                "attack. Florissax boosts every type of damage negation for herself and nearby allies, and her "
                "Flowerstone Gavel’s lightning lowers the target’s lightning negation on a hit.",
                ("er:goods:2217000", "er:goods:2205000", "er:goods:2215000", "er:weapon:11500000", "er:skill:5380"),
            ),
            Chapter(
                "召唤消耗、干枯花束与鲜血赐福", "Summoning Costs, Dried Bouquet and Blessing of Blood",
                "死亡面具头盔能省下召唤用的专注值，蓝露滴补专注值，红露滴补血。"
                "干枯花束在自己召唤的灵魂死亡时提高攻击力，装备蒙格的大卢恩并用卢恩弯弧激活，"
                "还能让灵魂得到鲜血赐福。",
                "Wear the Death Mask Helm to reduce FP costs, then use a Cerulean Flask for FP or a Crimson "
                "Flask for HP. Dried Bouquet raises your attack when a summoned spirit dies, and activating "
                "Mohg’s Great Rune with a Rune Arc gives spirits a blessing of blood.",
                (
                    "er:protector:5182000", "er:goods:1051", "er:goods:1001", "er:accessory:8100",
                    "er:goods:195", "er:goods:190",
                ),
            ),
            Chapter(
                "咒血壶指定攻击目标", "Directing Spirits with a Cursed-Blood Pot",
                "多个敌人挤在一起时，把咒血壶投向想让灵魂集中攻击的那一个。在湖中坠落遗迹附近找流浪战士的制作笔记【１２】，"
                "用仪式壶装入２份蘑菇、１份野兽血液和１朵血蔷薇。",
                "Throw a Cursed-Blood Pot at the foe you want your spirits to focus on in a crowd. Nomadic "
                "Warrior’s Cookbook 12 near Fallen Ruins of the Lake calls for a Ritual Pot, two Mushrooms, one Beast Blood and one "
                "Bloodrose.",
                (
                    "er:goods:630", "er:goods:9501", "er:goods:9306", "er:goods:20760",
                    "er:goods:15030", "er:goods:20723", "er:place:620051",
                ),
            ),
            Chapter(
                "龟裂壶和仪式壶分开备", "Keeping Both Types of Pot Ready",
                "圣水壶占用龟裂壶，咒血壶占用仪式壶。想同时带上两种，先各留一个空壶。壶村一带能找到仪式壶，用过成品后空壶还能再装。",
                "Keep one Cracked Pot free for holy water and one Ritual Pot for cursed blood. Look around "
                "Jarburg for Ritual Pots. Each container is available again after you use its contents.",
                ("er:goods:9135", "er:place:620060"),
            ),
            Chapter(
                "幽影之地的灵灰庇佑与灵药增攻", "Revered Spirit Ash Blessing and a Physick Boost",
                "在赐福消耗灵灰可提高受召唤灵魂与灵马的攻击力和减伤率，这项庇佑只在幽影之地生效。"
                "想暂时提高灵魂的攻击力，可在赐福将铃兰结晶露滴调入灵药圣杯瓶。",
                "Spend Revered Spirit Ash at a grace for stronger attacks and higher damage negation on spirits "
                "and your steed, effective only in the Realm of Shadow. Mix the Glovewort Crystal Tear into "
                "your Physick at a grace for a temporary boost to spirit attack.",
                ("er:goods:2010100", "er:goods:2009161", "er:goods:2011060", "er:goods:250", "er:goods:9115"),
            ),
            Chapter(
                "在圆桌厅堂开启调灵", "Unlocking Spirit Tuning at Roundtable Hold",
                "罗德莉卡初见时叫颓丧的女性，蛹群的遗物与她的经历有关。到圆桌厅堂后，找铁匠修古谈她的天赋，"
                "转告罗德莉卡，再劝修古收徒，随后在赐福休息就能找她调灵。",
                "Roderika first appears as the Heartbroken Maiden, whose story involves the Chrysalids’ "
                "Memento. At Roundtable Hold, ask Hewg about her talent, tell her what he said, ask him to "
                "teach her, then rest at a grace to unlock spirit tuning.",
                ("er:goods:9132", "er:npc:132000", "er:npc:121300", "er:goods:8171"),
            ),
            Chapter(
                "普通骨灰的墓地铃兰", "Grave Glovewort for Regular Ashes",
                "调灵时若要求墓地铃兰，从＋１到＋９按目标等级准备同号花材，地下墓地是寻找铃兰的去处。"
                "最后从＋９升到＋１０要换成大朵墓地铃兰。",
                "When tuning calls for Grave Glovewort, match the grade to the desired level from +1 through +9 "
                "and look in catacombs for supplies. For the last step from +9 to +10, use Great Grave "
                "Glovewort.",
                (
                    "er:goods:10900", "er:goods:10901", "er:goods:10902", "er:goods:10903",
                    "er:goods:10904", "er:goods:10905", "er:goods:10906", "er:goods:10907",
                    "er:goods:10908", "er:goods:10909",
                ),
            ),
            Chapter(
                "有名字的骨灰用灵依墓地铃兰", "Ghost Glovewort for Renowned Ashes",
                "有名字的灵魂要用灵依墓地铃兰，升＋１用【１】，往后逐级换到【９】。升＋１０时留好大朵灵依墓地铃兰，"
                "两种大朵铃兰各有用途。",
                "Renowned ashes use Ghost Glovewort, beginning with grade 1 for +1 and advancing through grade "
                "9. Keep Great Ghost Glovewort for +10, since the two Great varieties serve different upgrade "
                "paths.",
                (
                    "er:goods:10910", "er:goods:10911", "er:goods:10912", "er:goods:10913",
                    "er:goods:10914", "er:goods:10915", "er:goods:10916", "er:goods:10917",
                    "er:goods:10918", "er:goods:10919",
                ),
            ),
            Chapter(
                "两类铃兰的摘采工铃珠", "Picker’s Bell Bearings for Both Types of Glovewort",
                "把相应的摘采工铃珠交给圆桌厅堂的孪生老妪，两套铃珠都按一至三、四至六、七至九分档供应铃兰。"
                "两种大朵铃兰都要另外寻找。",
                "Give the appropriate bearings to the Twin Maiden Husks at Roundtable Hold. Both sets unlock "
                "grades 1 to 3, 4 to 6 and 7 to 9 in turn, leaving the two Great varieties to be found "
                "separately.",
                (
                    "er:goods:8960", "er:goods:8961", "er:goods:8962", "er:goods:8963",
                    "er:goods:8964", "er:goods:8965",
                ),
            ),
        ),
    ),
    Collection(
        "explosive-pots", "投掷壶制作与使用", "Crafting and Throwing Pots",
        "附绳火焰壶能扔向身后的追兵。先扔油壶，再用火攻，伤害更高。",
        "Toss a Roped Fire Pot behind you, coat a foe in oil before a fire attack, or send flames swirling with "
        "a Hefty Furnace Pot. Match the recipe to an empty container, then check its cookbook and ingredients.",
        (
            Chapter(
                "工具皮袋与三种可复用的空壶", "Crafting Kit and Three Reusable Containers",
                "找咖列买工具皮袋和龟裂壶，到壶村附近找仪式壶，幽影之地的贝瑞特监牢附近有大龟裂壶。"
                "从主选单制作时，每份成品占用对应的空壶，投出后就能再装。",
                "Buy a Crafting Kit and Cracked Pots from Kalé. Look around Jarburg for Ritual Pots and near "
                "Belurat Gaol for Hefty Cracked Pots. Each recipe in Item Crafting occupies its own type of "
                "container until you throw the pot.",
                (
                    "er:goods:9500", "er:goods:9501", "er:goods:2009500", "er:goods:8500",
                    "er:goods:9113", "er:goods:9135", "er:place:41000", "er:npc:180000", "er:place:620060",
                ),
            ),
            Chapter(
                "火焰壶与向后投掷的附绳壶", "Fire Pots and Backward Throws with String",
                "火焰壶用龟裂壶装１份蘑菇和１只火星蝶，普通款和向后投掷的附绳款都能直接制作。凡是有附绳款的配方，"
                "都要在原有材料上多备１根绳索。",
                "Fill a Cracked Pot with a Mushroom and a Smoldering Butterfly for a Fire Pot, or include "
                "String to throw it behind you. Neither needs a cookbook, and every roped recipe adds one "
                "String to the usual ingredients.",
                ("er:goods:300", "er:goods:400", "er:goods:20760", "er:goods:20802", "er:goods:15400"),
            ),
            Chapter(
                "油壶增伤与火山壶持续灼烧", "Oil for Fire Damage and Lingering Volcanic Heat",
                "用１份稠液蘑菇做油壶，先让敌人沾油再用火攻，附绳油壶可丢向身后。火山壶和附绳火山壶都要２块火山石，"
                "能在落点留下短暂热气，这几种壶都用龟裂壶制作。",
                "Use one Melted Mushroom for an Oil Pot and coat the target before a fire attack, adding String "
                "to throw behind you. Both regular and roped Volcano Pots need two Volcanic Stones and leave "
                "lingering heat, and all four recipes use Cracked Pots.",
                (
                    "er:goods:380", "er:goods:450", "er:goods:9310", "er:goods:20761",
                    "er:goods:600", "er:goods:490", "er:goods:9323", "er:goods:20850",
                ),
            ),
            Chapter(
                "红狮子火焰壶与信仰加成的巨人火", "Redmane Fire and Faith-Scaling Giantsflame",
                "红狮子火焰壶用２份蘑菇、１只火星蝶和１枚古牙，适合用仪式壶打出大幅火伤。同样用仪式壶，"
                "巨人火火焰壶只装２朵火焰花，投掷要花专注值，威力受信仰影响。",
                "For heavy fire damage, fill a Ritual Pot with two Mushrooms, a Smoldering Butterfly and an Old "
                "Fang to make Redmane Fire. Giantsflame uses the same container with two Fire Blossoms, costs "
                "FP to throw and gains power from Faith.",
                ("er:goods:301", "er:goods:9326", "er:goods:302", "er:goods:9325", "er:goods:20682"),
            ),
            Chapter(
                "雷电壶、附绳雷电壶与古龙雷电壶", "Lightning, Roped Lightning and Ancient Dragonbolt",
                "龟裂壶装１份蘑菇和１朵雷电花就能投出雷电，加绳索可往身后丢。换仪式壶做古龙雷电壶时用２份蘑菇、"
                "１朵雷电花和１块碎石，无须依靠信仰也能打出大幅雷伤。",
                "One Mushroom and one Fulgurbloom in a Cracked Pot give a lightning attack, with String for a "
                "backward throw. For a stronger bolt without relying on Faith, pack a Ritual Pot with two "
                "Mushrooms, one Fulgurbloom and one Gravel Stone.",
                (
                    "er:goods:320", "er:goods:420", "er:goods:9401", "er:goods:20652",
                    "er:goods:321", "er:goods:9402", "er:goods:20855",
                ),
            ),
            Chapter(
                "圣水壶与圣律壶阻止死诞者复活", "Holy Water and Sacred Order Against Those Who Live in Death",
                "圣水壶用龟裂壶、蘑菇和褪色金轮草各１份，也可附绳。圣律壶换成仪式壶、２份蘑菇、"
                "１朵金轮草和１只黄金百足，两种圣属性配方都花专注值，击倒死诞者能阻止其复活。",
                "Holy Water takes a Cracked Pot, a Mushroom and a Tarnished Golden Sunflower, with String "
                "optional. Sacred Order uses a Ritual Pot, two Mushrooms, one Golden Sunflower and one Golden "
                "Centipede, and both recipes spend FP to put Those Who Live in Death down for good.",
                (
                    "er:goods:350", "er:goods:510", "er:goods:9361", "er:goods:20685",
                    "er:goods:351", "er:goods:9363", "er:goods:20683", "er:goods:20820",
                ),
            ),
            Chapter(
                "魔力壶与学院魔力壶", "Magic Pots and Academy Magic Pots",
                "把２只辉石萤火虫装入龟裂壶可制成魔力壶，另加绳索就能向后投掷。要提高魔力伤害，"
                "可换成仪式壶并加１枚古牙做学院魔力壶，投掷这几种壶都要花专注值。",
                "Two Glintstone Fireflies in a Cracked Pot make a Magic Pot, with String for a backward throw. "
                "For more magic damage, switch to a Ritual Pot and add one Old Fang for Academy Magic, "
                "budgeting FP for any of these throws.",
                (
                    "er:goods:660", "er:goods:460", "er:goods:9340", "er:goods:20812",
                    "er:goods:661", "er:goods:9344", "er:goods:15040",
                ),
            ),
            Chapter(
                "毒壶与会殃及自己的粪便壶", "Poison and the Risk of Handling Fetid Pots",
                "毒壶用１份毒霉蘑菇和１朵毒花，粪便壶用１份蘑菇和１份金色排泄物，两种龟裂壶配方都可附绳。"
                "前者累积中毒，后者累积剧毒，拿着粪便壶也会让自己逐渐沾上剧毒。",
                "Mix a Toxic Mushroom and a Poisonbloom for poison, or a Mushroom and one Gold-Tinged Excrement "
                "for deadly poison. Both Cracked Pot recipes can take String, but handling a Fetid Pot also "
                "builds deadly poison on you.",
                (
                    "er:goods:370", "er:goods:440", "er:goods:9387", "er:goods:20770",
                    "er:goods:20650", "er:goods:330", "er:goods:430", "er:goods:9380",
                    "er:goods:20830",
                ),
            ),
            Chapter(
                "血蝇累积出血与怨魂追击", "Blood Loss from Swarms and Pursuit by Rancor",
                "苍蝇壶用１份蘑菇和１份和血排泄物，能放出累积出血的蝇群，还可加绳索。想让怨魂追击目标，"
                "用２朵墓地紫花和１片人骨碎片制作怨魂壶，投掷要花专注值，两种都用龟裂壶。",
                "A Mushroom and one Blood-Tainted Excrement make a Swarm Pot for blood loss, with an option to "
                "add String. For pursuing spirits, use two Grave Violets and a Human Bone Shard in a Rancor Pot "
                "and spend FP to throw it, using a Cracked Pot for either recipe.",
                (
                    "er:goods:340", "er:goods:470", "er:goods:9391", "er:goods:20831",
                    "er:goods:650", "er:goods:9343", "er:goods:20654", "er:goods:15100",
                ),
            ),
            Chapter(
                "催眠壶和永眠壶的两种睡莲", "Two Lilies for Sleep and Eternal Sleep",
                "催眠壶用龟裂壶、蘑菇和托莉娜睡莲各１份，烟雾会累积催眠。永眠壶要用仪式壶、"
                "白肉蘑菇和深紫睡莲各１份，改为累积永眠，两种都消耗专注值。",
                "For sleep buildup, fill a Cracked Pot with one Mushroom and one Trina’s Lily. For eternal "
                "sleep, use a Ritual Pot with one Whiteflesh Mushroom and one Deep-Purple Lily, and reserve FP "
                "for either version.",
                (
                    "er:goods:640", "er:goods:9420", "er:goods:20651", "er:goods:2000740",
                    "er:goods:2009326", "er:goods:2020003", "er:goods:2020014",
                ),
            ),
            Chapter(
                "结冰壶与腐败壶", "Freezing Pots and Rot Pots",
                "要累积冻伤，用２颗冰结晶木芽做结冰壶。想改用猩红腐败，同样准备仪式壶，装入２份毒霉蘑菇、"
                "２朵变色落叶花和１只艾奥尼亚蝶。",
                "For frost buildup, use two Rimed Crystal Buds in a Ritual Pot. For scarlet rot, fill the same "
                "kind of container with two Toxic Mushrooms, two Faded Erdleaf Flowers and one Aeonian "
                "Butterfly.",
                (
                    "er:goods:360", "er:goods:9346", "er:goods:20751", "er:goods:670",
                    "er:goods:9389", "er:goods:20660", "er:goods:20801",
                ),
            ),
            Chapter(
                "诱敌壶和引兽壶的生效对象", "Which Enemies Follow Alluring and Beastlure Pots",
                "诱敌壶用１份白金凝血和５片人骨碎片，能引开尚未交战的人形敌人，亚人交战后也受影响。"
                "引兽壶用１份野兽血液和２根粗大兽骨，只引野兽，交战前后都有效，两种都要仪式壶和专注值。",
                "One Albinauric Bloodclot and five Human Bone Shards make a lure for human foes outside combat "
                "and even for fighting demi-humans. Beastlure uses one Beast Blood and two Hefty Beast Bones "
                "for beasts in or out of combat, with both lures requiring a Ritual Pot and FP.",
                (
                    "er:goods:390", "er:goods:9312", "er:goods:15420", "er:goods:391",
                    "er:goods:9383", "er:goods:15030", "er:goods:15341",
                ),
            ),
            Chapter(
                "白金壶妨碍恢复，咒血壶引导灵魂", "Blocking Flask Recovery and Directing Spirits",
                "这两种仪式壶配方各用２份蘑菇，白金壶另加１份白金凝血，消耗专注值投出后能暂时妨碍圣杯瓶恢复。"
                "咒血壶加１份野兽血液和１朵血蔷薇，用来让召唤的灵魂集中攻击被咒血沾上的敌人。",
                "Start either Ritual Pot with two Mushrooms. Add one Albinauric Bloodclot and spend FP on the "
                "throw to hinder flask recovery briefly, or add one Beast Blood and one Bloodrose to mark an "
                "enemy for your summoned spirits with a Cursed-Blood Pot.",
                ("er:goods:610", "er:goods:9348", "er:goods:630", "er:goods:9306", "er:goods:20723"),
            ),
            Chapter(
                "癫火壶、附绳癫火壶与大癫火壶", "Frenzied Flame in Regular, Roped and Hefty Pots",
                "发狂工匠笔记第一册用１份白肉蘑菇和１只灯笼虫装入龟裂壶，附绳款再加１根绳索。"
                "第二册的大癫火壶用大龟裂壶，原料改成３份白肉蘑菇和２只灯笼虫，能大幅累积发狂。",
                "Mad Craftsman’s Cookbook 1 calls for a Cracked Pot with a Whiteflesh Mushroom and a "
                "Winter-Lantern Fly, plus one String for the roped version. Book 2 uses three Whiteflesh "
                "Mushrooms and two flies in a Hefty Cracked Pot for greater madness buildup.",
                (
                    "er:goods:2000710", "er:goods:2000760", "er:goods:2009325", "er:goods:2020016",
                    "er:goods:2000620", "er:goods:2009317",
                ),
            ),
            Chapter(
                "红雷壶的范围与大雷电壶的用料", "Red Lightning Splash and Hefty Lightning Ingredients",
                "红雷能波及周围敌人，仪式壶装红肉蘑菇和红雷花各１份，换大龟裂壶则用３份红肉蘑菇和２朵红雷花。"
                "若把大壶的花材换成２朵黄雷电花，就能做出大雷电壶。",
                "Red lightning reaches nearby enemies, using a Redflesh Mushroom and a Red Fulgurbloom in a "
                "Ritual Pot or three mushrooms and two blooms in a Hefty Cracked Pot. Switch the latter to two "
                "Yellow Fulgurblooms for a Hefty Lightning Pot.",
                (
                    "er:goods:2000700", "er:goods:2009324", "er:goods:2020032", "er:goods:2000690",
                    "er:goods:2009322", "er:goods:2020002", "er:goods:2000320", "er:goods:2009311",
                    "er:goods:2020008",
                ),
            ),
            Chapter(
                "大火焰壶与大火山壶", "Hefty Fire and Hefty Volcano Pots",
                "两种大龟裂壶配方都要３份红肉蘑菇，填入２只黑火蝶可制成大火焰壶，直接造成火焰伤害。"
                "若敌人会接连经过同一处，换成２块燃气石制作大火山壶，让热气在落点停留片刻。",
                "Both Hefty Cracked Pot recipes start with three Redflesh Mushrooms. Add two Black Pyreflies "
                "for direct fire damage, or two Gas Stones for a Hefty Volcano Pot that leaves heat in the path "
                "of approaching foes.",
                (
                    "er:goods:2000300", "er:goods:2009309", "er:goods:2020006", "er:goods:2000600",
                    "er:goods:2009320", "er:goods:2020020",
                ),
            ),
            Chapter(
                "大燃炉壶的火焰漩涡与工匠警示", "Hefty Furnace Pot and the Keeper’s Warning",
                "大维壶师的制作笔记【２】记有大燃炉壶的配方，大龟裂壶中装２份红肉蘑菇、"
                "２份梅瑟莫的余火和１个燃炉面具。投出会卷起火焰漩涡，燃炉工匠的笔记特别警告，"
                "魔像燃炉有火时严禁混入这种火焰。",
                "Greater Potentate’s Cookbook 2 lists two Redflesh Mushrooms, two Embers of Messmer and a "
                "Furnace Visage for the Hefty Cracked Pot. Its swirling flames are exactly what the Furnace "
                "Keeper’s Note warns against mixing into a golem’s burning furnace.",
                (
                    "er:goods:2000680", "er:goods:2009323", "er:goods:2020030", "er:goods:2020035",
                    "er:goods:2008025",
                ),
            ),
            Chapter(
                "大岩石壶与大魔力壶", "Hefty Rock and Hefty Magic Pots",
                "大岩石壶只需把３块浑圆岩石装入大龟裂壶，用碎石重击目标。想打魔力伤害，"
                "同样的容器换装３份红肉蘑菇和３只辉石块萤火虫。",
                "Fill a Hefty Cracked Pot with three Roundrocks for a heavy hit from shattered stone. For magic "
                "damage, use three Redflesh Mushrooms and three Glintslab Fireflies in the same kind of "
                "container.",
                (
                    "er:goods:2000310", "er:goods:2009312", "er:goods:2020027", "er:goods:2000660",
                    "er:goods:2009310", "er:goods:2020007",
                ),
            ),
            Chapter(
                "苍蝇霉制作大粪便壶与大苍蝇壶", "Fly Mold for Hefty Fetid and Fly Pots",
                "这两种大壶都以２份苍蝇霉打底，加入３份和角排泄物能大幅累积剧毒，持壶者也有中毒风险。"
                "改加２朵鲜血孤挺花可放出大量血蝇，靠蝇群累积出血。",
                "Start both hefty recipes with two pieces of Fly Mold. Add three portions of Horn-Strewn "
                "Excrement for deadly poison that threatens the holder too, or two Sanguine Amaryllis flowers "
                "for a large swarm of bloodflies that inflict blood loss.",
                (
                    "er:goods:2000330", "er:goods:2009318", "er:goods:2020019", "er:goods:2015040",
                    "er:goods:2000340", "er:goods:2009315", "er:goods:2020012",
                ),
            ),
            Chapter(
                "苍蝇霉制作大毒壶与大腐败壶", "Fly Mold for Hefty Poison and Rot Pots",
                "大毒壶用２份苍蝇霉和２只毒苔藓虫，适合大幅累积中毒。大腐败壶沿用大龟裂壶和２份苍蝇霉，"
                "把虫换成２颗猩红花蕾，效果改为大幅累积猩红腐败。",
                "Two Fly Molds and two Toxic Mosslings in a Hefty Cracked Pot build up poison quickly. Keep the "
                "container and Fly Mold but replace the mosslings with two Scarlet Buds for heavy scarlet rot "
                "buildup.",
                (
                    "er:goods:2000370", "er:goods:2009313", "er:goods:2020010", "er:goods:2000670",
                    "er:goods:2009314", "er:goods:2020011",
                ),
            ),
            Chapter(
                "白肉蘑菇制作大结冰壶、大油壶和大怨魂壶", "Whiteflesh Mushrooms for Frost, Oil and Rancor",
                "每只大壶都先装３份白肉蘑菇，加３只结冻蛆虫能大幅累积冻伤，加３份玉露则能让敌人更怕火。"
                "需要持续追击时加２朵灵火花制作大怨魂壶，投掷消耗专注值。",
                "Use three Whiteflesh Mushrooms in each Hefty Cracked Pot. Add three Frozen Maggots for heavy "
                "frost buildup, three Dewgems to make fire hit harder, or two Ghostflame Blooms and FP on the "
                "throw for a pursuing swarm of rancors.",
                (
                    "er:goods:2000360", "er:goods:2009316", "er:goods:2020013", "er:goods:2000380",
                    "er:goods:2009319", "er:goods:2020005", "er:goods:2000650", "er:goods:2009321",
                    "er:goods:2020021",
                ),
            ),
            Chapter(
                "友好壶护符与两种壶头罩", "Companion Jar Talisman and Two Jar Helms",
                "友好壶护符和壶头罩都能提高投掷壶威力，大壶头罩还明确能强化大壶。壶头罩重量６．８，"
                "大壶头罩重１２．３，换装前先看负重余量。",
                "Companion Jar and the Jar helm improve throwing pots, and Greatjar explicitly boosts hefty "
                "pots too. Check your equip load before switching from the Jar’s weight of 6.8 to Greatjar’s "
                "12.3.",
                ("er:accessory:2210", "er:protector:1120000", "er:protector:5320000"),
            ),
            Chapter(
                "中毒、腐败和出血后的增攻装备", "Attack Bonuses from Poison, Rot and Blood Loss",
                "附近有人中毒或陷入猩红腐败，腐败眷属的欢愉和蘑菇王冠能提高攻击力，毒皮手套则看中毒。"
                "用苍蝇壶引发出血时，可以搭配鲜血君王的欢愉或白面具。",
                "Kindred of Rot’s Exultation and the Mushroom Crown boost attack when poison or rot takes hold "
                "nearby, while the Poisoned Hand checks for poison. For blood loss from swarms, consider Lord "
                "of Blood’s Exultation or the White Mask.",
                (
                    "er:accessory:2170", "er:protector:2010000", "er:weapon:21520000", "er:accessory:2160",
                    "er:protector:680000",
                ),
            ),
            Chapter(
                "发狂与催眠触发的增攻装备", "Attack Bonuses from Madness and Sleep",
                "附近有人陷入发狂时，老翁的欢愉和癫狂皮手套能提高攻击力。换用催眠壶可配托莉娜的微笑，"
                "触发条件是附近有人陷入催眠。",
                "Aged One’s Exultation and the Madding Hand raise attack when madness takes hold nearby. Pair a "
                "Sleep Pot with St. Trina’s Smile for an attack boost when someone nearby falls asleep.",
                ("er:accessory:8060", "er:weapon:21530000", "er:accessory:8160"),
            ),
            Chapter(
                "补充蘑菇、苍蝇霉、绳索和兽骨的铃珠", "Restocking Mushrooms, Fly Mold, String and Bones",
                "把蘑菇贩子的铃珠交给圆桌厅堂的孪生老妪，第一颗供应蘑菇和红肉蘑菇，第二颗供应毒霉蘑菇和白肉蘑菇。"
                "反复制作大壶、附绳壶或引兽壶，还能用对应铃珠补苍蝇霉、绳索和粗大兽骨。",
                "Give the Twin Maiden Husks the first Mushroom-Seller’s bearing for Mushrooms and Redflesh "
                "Mushrooms, and the second for Toxic and Whiteflesh Mushrooms. The other bearings supply Fly "
                "Mold, String and Hefty Beast Bones for repeated crafting.",
                (
                    "er:goods:2008903", "er:goods:2008904", "er:goods:2008906", "er:goods:2008909",
                    "er:goods:8945", "er:npc:160000",
                ),
            ),
            Chapter(
                "能替你投壶的傀儡与小恶魔", "Puppets and Imps That Throw Pots",
                "壶男的傀儡会用多种壶，瑟萝莉娜能在施放恢复祷告之外投圣水壶。尖牙小恶魔擅长用魔力壶干扰，"
                "鸟身人偶士兵则能从空中投下火焰壶。",
                "Jarwight throws a variety of pots and Therolina mixes healing incantations with Holy Water "
                "Pots. Fanged Imps disrupt enemies with Magic Pots, while Avionette Soldiers drop Fire Pots "
                "from above.",
                ("er:goods:263000", "er:goods:261000", "er:goods:203000", "er:goods:226000"),
            ),
        ),
    ),
)
