"""Choosing talismans, shields and armor for direct hits and status buildup."""

from .topic_collection_model import Chapter, Collection


PROTECTION: tuple[Collection, ...] = (
    Collection(
        "dragoncrest-talismans", "龙徽护符怎么选", "Dragoncrests and Elemental Talismans",
        "敌人一击就打掉很多血，按物理、魔力、火、雷、圣选对应的龙徽护符。如果是连挨几刀后出血量表攒满，换装备时要看健壮度。",
        "If a single hit costs too much HP, match your talisman to physical, magic, fire, lightning or "
        "holy damage. If several hits fill your bleed gauge, look for Robustness instead.",
        (
            Chapter(
                "防物理，龙徽盾护符之后找哪一枚", "Physical Hits and the Dragoncrest Greatshield",
                "龙徽盾护符在野兽神殿附近，＋１看尊贵者的英雄墓地，＋２在逐渐崩毁的法姆·亚兹拉。"
                "这三枚的物理减伤依次提高。再往上找龙徽大盾护符，可留意圣树底层附近。四枚都重 0.8，装备后就能减轻物理伤害。",
                "Look near Bestial Sanctum for the Dragoncrest Shield Talisman, in Sainted Hero’s Grave for +1 "
                "and in Crumbling Farum Azula for +2. Each step improves physical negation. For the strongest "
                "of these four, look near Haligtree Roots for the Dragoncrest Greatshield Talisman. All weigh 0.8.",
                (
                    "er:accessory:4003", "er:accessory:4000", "er:accessory:4001", "er:accessory:4002",
                    "er:place:640025", "er:place:30080", "er:place:13000", "er:place:150004",
                ),
            ),
            Chapter(
                "防魔力，从垂穴洞窟到魔力龙徽护符＋３", "Magic Damage and the Spelldrake Series",
                "打倒垂穴洞窟的头目可拿基本款。＋１在瑟利亚镇（楼梯下方）附近的宝箱，＋２可去通往圣树的密道找。"
                "前三档都重 0.6。幽影之地的＋３减轻魔力伤害最多，重 0.9，可在赐福「城的前方」附近找。",
                "Beat the boss of Earthbore Cave for the base Spelldrake. Check the chest near Sellia Under-Stair "
                "for +1 and the Hidden Path to the Haligtree for +2. These weigh 0.6 each. The strongest, +3, "
                "weighs 0.9. Look near Castle Front in the Realm of Shadow.",
                (
                    "er:accessory:4010", "er:accessory:4011", "er:accessory:4012", "er:accessory:7090",
                    "er:place:31010", "er:place:640017", "er:place:30200", "er:place:681003",
                ),
            ),
            Chapter(
                "防火，两座洞窟给的版本不同", "Fire Damage and Two Cave Rewards",
                "近林洞窟的头目给火龙徽护符，龙墓洞窟的头目给＋２。中间的＋１可在东亚坛神授塔（门口）附近拾取。"
                "要进一步减轻火伤，可在惩罚要塞（后方）附近的宝箱里找＋３。",
                "Groveside Cave’s boss awards the base Flamedrake Talisman. Dragonbarrow Cave’s boss awards +2. "
                "Look near Divine Tower of East Altus, Gate for +1. For the strongest fire protection in the "
                "series, check the chest near Behind the Fort of Reprimand for +3.",
                (
                    "er:accessory:4020", "er:accessory:4021", "er:accessory:4022", "er:accessory:7100",
                    "er:place:31030", "er:place:341400", "er:place:31100", "er:place:690010",
                ),
            ),
            Chapter(
                "防雷，按手头的雷龙徽护符换装", "Lightning Damage and the Boltdrake Series",
                "宁姆格福神授塔（桥上）附近可找基本款。＋１在旧亚坛坑道，＋２可留意龙教堂（屋顶）一带。"
                "魔力、火、雷这三组龙徽都是基本款到＋２各重 0.6，＋３重 0.9。雷龙徽护符＋３可在保藏库（内区）附近找。",
                "Look near Limgrave Tower Bridge for Boltdrake, in Old Altus Tunnel for +1 and near Dragon "
                "Temple Rooftop for +2. Look near Storehouse, Back Section for +3. As with magic and fire, "
                "the first three tiers weigh 0.6 each and +3 weighs 0.9.",
                (
                    "er:accessory:4030", "er:accessory:4031", "er:accessory:4032", "er:accessory:7110",
                    "er:place:341000", "er:place:32040", "er:place:130009", "er:place:210106",
                ),
            ),
            Chapter(
                "防圣，圣龙徽护符＋２之后找金黄色编发", "Holy Damage and Golden Braid",
                "基本款可在求学洞窟附近找，＋１看罗德尔地下墓地，＋２看王朝庙（中段）一带。三枚各重 0.6，圣属性减伤逐档提高。"
                "到了幽影之地，想再提高圣属性减伤，搜「金黄色编发」，重量是 0.9。",
                "Look near the Cave of Knowledge for the base Haligdrake, in Leyndell Catacombs for +1 "
                "and near Dynasty Mausoleum Midpoint for +2. All weigh 0.6 and each step gives better holy "
                "protection. In the Realm of Shadow, look up Golden Braid for the stronger 0.9 option.",
                (
                    "er:accessory:4040", "er:accessory:4041", "er:accessory:4042", "er:accessory:7120",
                    "er:place:180000", "er:place:35002", "er:place:120503",
                ),
            ),
            Chapter(
                "敌人会换属性，只空出一个护符位", "One Slot against Several Elements",
                "珍珠龙徽护符能一起减轻魔力、火、雷、圣伤害。基本款、＋１、＋２逐档增强，都重 0.9。基本款在法姆·亚兹拉，＋２可在圣树镇附近找。"
                "保藏库（七楼）附近可找＋３，防护最强，重 1.2。想多装一枚护符，可留意护符皮袋。",
                "Pearldrake covers magic, fire, lightning and holy damage. The base, +1 and +2 each weigh "
                "0.9. Look for the base version in Farum Azula and +2 near Haligtree Town. The strongest, +3, weighs "
                "1.2 and is near Storehouse, Seventh Floor. A Talisman Pouch opens an extra slot.",
                (
                    "er:accessory:4050", "er:accessory:4051", "er:accessory:4052", "er:accessory:7130",
                    "er:place:150007", "er:place:210103", "er:goods:10040",
                ),
            ),
            Chapter(
                "举盾后掉的是血还是精力", "Losing HP or Stamina While Guarding",
                "防御时仍被属性攻击打掉血，可在古遗迹下方附近找珍珠盾护符。它只在防御时减轻非物理伤害。"
                "若先耗光的是精力，换大盾护符提高防御强度，格挡更省精力。想连没挡住的物理攻击也减伤，就选龙徽大盾护符。",
                "If elemental damage gets through your guard, try the Pearl Shield Talisman near Ancient Ruins "
                "Base. It works while guarding. If blocks drain your stamina, Greatshield Talisman raises guard "
                "boost. Dragoncrest Greatshield Talisman helps against physical hits even when you miss a block.",
                ("er:accessory:8090", "er:place:690012", "er:accessory:4100", "er:goods:9112"),
            ),
            Chapter(
                "护符位已满，给盾牌涂坚盾油脂", "Shield Grease When Slots Are Full",
                "备好工具皮袋，选能涂油脂的盾。按辉石工匠的制作笔记【４】，用根脂、银色泪滴空壳、结晶木芽各 1 份做 1 份坚盾油脂，能提高盾牌各项减伤率和防御强度。"
                "树根旁找根脂，永恒之城找空壳，利耶尼亚湖找结晶木芽。安瑟尔河（下游）附近也可找成品。",
                "Have a Crafting Kit and a shield that takes grease. Glintstone Craftsman’s Cookbook [4] uses 1 Root Resin, "
                "1 Silver Tear Husk and 1 Crystal Bud for Shield Grease to raise guard negation and guard boost. "
                "Gather them at tree roots, around the Eternal City and in Liurnia’s lake respectively. "
                "Look near Ainsel River Downstream for ready-made grease.",
                (
                    "er:goods:1690", "er:goods:9340", "er:goods:20775", "er:goods:20825",
                    "er:goods:20750", "er:place:120103", "er:goods:8500",
                ),
            ),
            Chapter(
                "满血、残血和重装有不同条件", "Full HP, Low HP and Heavy Load",
                "能经常回满血，可用献斗盾护符，满血才提高防御力。蓝羽七刃剑在血量偏低时提高防御力，宁姆格福的死之鸟会掉。"
                "铜绿圆碟看装备重量，穿得越重越有利。想稳妥应对固定属性，优先选对应龙徽。",
                "Ritual Shield Talisman boosts defense at full HP. Blue-Feathered Branchsword from a Deathbird "
                "in Limgrave works at low HP. Verdigris Discus rewards heavier equipment. For a particular "
                "damage type, its matching crest works regardless of HP.",
                (
                    "er:accessory:4090", "er:accessory:4080", "er:accessory:8210",
                    "er:place:61000",
                ),
            ),
            Chapter(
                "常被处决或射中头部", "Critical Hits and Headshots",
                "罗德尔地下墓地还能找到熔炉鳞护符，能减轻致命一击的伤害。熔炉瘤护符针对头部射击的伤害和冲击，可在湖之利耶尼亚挑战恶兆猎人。"
                "熔炉全护符兼顾两者，也有增加承伤的代价。",
                "Crucible Scale Talisman in Leyndell Catacombs reduces critical damage. Defeat the Omenkiller "
                "in Liurnia for Crucible Knot Talisman against headshot damage and impact. The Talisman of All "
                "Crucibles covers both but also comes with a damage-taken penalty.",
                ("er:accessory:4060", "er:accessory:4110", "er:accessory:8240", "er:place:62000"),
            ),
            Chapter(
                "对蝎护符会让自己更容易受伤", "Checking for Scorpion Charms",
                "魔力、火、雷、圣四枚对蝎各自增强对应属性的攻击力，代价是降低减伤率。"
                "例如对付喷火的敌人，火对蝎适合加强你打出去的火伤，想减轻自己受到的火伤就换火龙徽护符。",
                "Each Scorpion Charm raises your attack power in one element at the cost of damage negation. "
                "Against a fire-breathing enemy, Fire Scorpion Charm boosts the fire damage you deal. "
                "Switch to Flamedrake to reduce the fire damage you take.",
                ("er:accessory:2000", "er:accessory:2020", "er:accessory:2010", "er:accessory:2030"),
            ),
            Chapter(
                "不增加负重，换件胸甲防火或防魔", "Changing Chest Armor at the Same Weight",
                "大树守卫铠甲和老将铠甲都重 18.9，普通物理减伤率都是 18.7。遇上火伤，大树守卫铠甲的火减伤率为 17.1，老将铠甲为 14.1。"
                "换成魔力伤害，老将铠甲为 13.5，大树守卫铠甲为 13.0。这里比较的都是普通款。",
                "The regular Tree Sentinel Armor and Veteran’s Armor both weigh 18.9 and show 18.7 physical "
                "negation. Tree Sentinel has the edge against fire at 17.1 versus 14.1. For magic, Veteran’s "
                "has 13.5 versus 13.0 on Tree Sentinel.",
                ("er:protector:270100", "er:protector:780100"),
            ),
            Chapter(
                "信仰 10 时，留一格给防护祷告", "A Protection Spell at 10 Faith",
                "在赐福记忆对应属性的防护祷告。魔力防护、火防护、雷防护、圣防护各需信仰 10，每次消耗 20 专注值。"
                "施放要用圣印记，例如指头圣印记需力气 4、信仰 10。想防物理可用黑焰庇佑，需信仰 30、专注值 30，代价是回血量减少。",
                "Memorize Magic, Flame, Lightning or Divine Fortification at a site of grace. Each needs 10 "
                "Faith and 20 FP per cast. Use a seal such as the Finger Seal, requiring 4 Strength and 10 Faith. "
                "Black Flame’s Protection covers physical damage at 30 Faith and 30 FP but reduces healing.",
                (
                    "er:goods:6460", "er:goods:6450", "er:goods:6470", "er:goods:6480",
                    "er:weapon:34000000", "er:goods:9101", "er:goods:6260",
                ),
            ),
            Chapter(
                "要挡一下重击，还是连续减伤", "One Heavy Blow or Repeated Hits",
                "在赐福调配灵药。珍珠泡状露滴能大幅减轻一次伤害，珍珠硬露滴能暂时提高各项减伤率。"
                "红漩泡状露滴则能短暂把非物理伤害转成回血，可在巨人墓碑附近找。面对物理攻击，选前两种更合适。",
                "Mix your Physick at a site of grace. Opaline Bubbletear cushions one hit, while Opaline "
                "Hardtear raises all damage negation for a time. Crimsonwhorl Bubbletear near Giants’ Gravepost "
                "briefly turns nonphysical damage into healing. Choose an opaline tear for physical attacks.",
                (
                    "er:goods:11008", "er:goods:11011", "er:goods:11020", "er:place:650005",
                    "er:goods:250", "er:goods:9115",
                ),
            ),
        ),
    ),
    Collection(
        "status-resistance-gear", "异常抵抗护符、盾牌与防具", "Talismans, Shields and Armor for Status Resistance",
        "毒和腐败看免疫力，出血和冻伤看健壮度，催眠和发狂看理智度，死亡看抗死度。换装后在状态栏核对抵抗力，数值提高也可能中招。",
        "Check Immunity for poison and rot, Robustness for bleed and frostbite, Focus for sleep and madness, "
        "and Vitality for death blight. Check resistances after swapping gear. Buildup can still reach the limit.",
        (
            Chapter(
                "只有一格，斑斓项链能防哪些异常", "What One Mottled Necklace Covers",
                "一路上既有毒又有冻伤，可用斑斓项链提高免疫力、健壮度、理智度。基本款和＋１都在希芙拉河区域，各重 0.9，＋１提升更多。"
                "＋２重 1.2，提升最多，可留意劳弗古遗迹（东方）一带。项链不加抗死度，遇到死亡量表还要另选装备。",
                "Mottled Necklace raises Immunity, Robustness and Focus, useful for hazards like poison and frostbite "
                "on one trip. The base and stronger +1 in the Siofra River region weigh 0.9 each. Look near Rauh "
                "Ancient Ruins, East for +2 at 1.2. Death blight calls for separate Vitality gear.",
                (
                    "er:accessory:1200", "er:accessory:1201", "er:accessory:7080", "er:place:12070",
                    "er:place:694001",
                ),
            ),
            Chapter(
                "护符位要留给减伤，试试旋角盾", "A Spiralhorn Shield Leaves the Talisman Slot Free",
                "若要保留物理减伤护符，可在遗迹迷宫附近找旋角盾。它重 2，需力气 8、灵巧 10，能小幅提高免疫力、健壮度和理智度。"
                "标准＋０时，防御物理攻击的减伤率为 75。选它时也要考虑格挡后的掉血。",
                "Keep a physical negation talisman and look near Ruined Labyrinth for Spiralhorn Shield. "
                "At 2 weight, 8 Strength and 10 Dexterity, it gives a small lift to Immunity, Robustness and "
                "Focus. Its standard +0 physical guard negation is 75, so expect some damage through a block.",
                ("er:weapon:30190000", "er:place:620040", "er:accessory:4000"),
            ),
            Chapter(
                "防中毒和猩红腐败，换免疫角饰品", "Immunity against Poison and Scarlet Rot",
                "进毒沼前可在安瑟尔河（下游）附近找免疫角饰品。＋１来自敌人掉落，和基本款同重 0.6，免疫力提升更多。"
                "＋２重 0.9，在「塔之镇」贝瑞特一带找。若已经中毒或腐败，对应的苔药能解除症状。",
                "Look near Ainsel River Downstream for the Immunizing Horn Charm. The +1 drops from an enemy and "
                "gives more Immunity at the same weight of 0.6. Look around Belurat, Tower Settlement for +2, "
                "which weighs 0.9. For active poison or rot, use Neutralizing or Preserving Boluses respectively.",
                (
                    "er:accessory:1170", "er:accessory:1171", "er:accessory:7050", "er:place:120103",
                    "er:place:20000", "er:goods:900", "er:goods:940",
                ),
            ),
            Chapter(
                "防毒的小盾和大盾，各需多少力气", "Light and Heavy Shields for Immunity",
                "调香师盾重 1.5，只需力气 8，日荫城附近有敌人会掉。蚂蚁头盾重 12.5，需力气 28，可在「永恒之城」诺克史黛拉附近找。"
                "两面都能提高免疫力。若还要挡物理攻击，标准＋０时的物理减伤率分别是 78 和 100。",
                "Perfumer’s Shield weighs 1.5 and requires 8 Strength. Enemies around the Shaded Castle can drop "
                "it. Ant’s Skull Plate near Nokstella, Eternal City weighs 12.5 and needs 28 Strength. Both raise "
                "Immunity. Their standard +0 physical guard negation is 78 and 100 respectively.",
                (
                    "er:weapon:30010000", "er:place:6302700", "er:weapon:32220000", "er:place:120105",
                ),
            ),
            Chapter(
                "毒沼旁还有火，换胸甲前看两栏", "Poison Resistance versus Fire Negation",
                "沸滚河洞窟的蘑菇身体和留水洞窟的贤者长袍都重 5.1。前者免疫力 102，后者 38。"
                "遇到火焰时差别正好反过来，蘑菇身体火减伤率 5.3，贤者长袍 12.6。要防哪一种，就对照哪一栏。",
                "Mushroom Body from Seethewater Cave and Sage Robe from Stillwater Cave both weigh 5.1. "
                "The former has 102 Immunity, the latter 38. For fire, the robe gives 12.6 negation against "
                "the Mushroom Body’s 5.3. Choose the column that matches the threat.",
                ("er:protector:1130100", "er:place:31070", "er:protector:430100", "er:place:31040"),
            ),
            Chapter(
                "防出血和冻伤，先看健壮度", "Robustness against Bleed and Frostbite",
                "健壮角饰品可在群集灵庙附近找。基本款和＋１各重 0.6，＋２重 0.9，健壮度逐档提高，＋２可去波尼监牢找。"
                "穿拉塔恩狮子铠甲时也要看款式，普通款重 17.5、健壮度 99，轻装款重 16.4、健壮度 82。",
                "Look near Mausoleum Compound for Stalwart Horn Charm. The base and +1 each weigh 0.6. "
                "The strongest, +2, weighs 0.9 and is found in Bonny Gaol. Radahn’s Lion Armor has 99 "
                "Robustness at 17.5 weight. The altered chest has 82 at 16.4.",
                (
                    "er:accessory:1160", "er:accessory:1161", "er:accessory:7040", "er:place:620041",
                    "er:place:41010", "er:protector:470100", "er:protector:471100",
                ),
            ),
            Chapter(
                "冻伤还伴随魔力伤害，选哪面盾", "Frostbite with Incoming Magic Damage",
                "冰纹铁盾和熏烧盾都能抵抗冻伤，均重 3。按标准＋０看，冰纹铁盾防御时的魔力减伤率为 57，熏烧盾为 38。"
                "前者需力气 9，城寨上部附近可找。后者需力气 10、灵巧 9、信仰 12，可在牢镇教堂附近找。",
                "Ice Crest Shield and Smoldering Shield both resist frostbite and weigh 3. At standard +0 they "
                "block magic at 57 and 38 respectively. Ice Crest near Manor Upper Level needs 9 Strength. "
                "Smoldering Shield near Prison Town Church needs 10 Strength, 9 Dexterity and 12 Faith.",
                ("er:weapon:30140000", "er:weapon:30150000", "er:place:620045", "er:place:160003"),
            ),
            Chapter(
                "防催眠和发狂，换理智角饰品", "Focus against Sleep and Madness",
                "基本款可在希芙拉河的「出口井的下方」附近找，＋１同在希芙拉河区域，两枚各重 0.6。＋２重 0.9，理智度提升最多，可在喟叹监牢找。"
                "想保留护符位，湖之利耶尼亚有售裂缝盾，标价 1800 卢恩。巡礼教堂附近也可找罪人盾。两面盾都重 2，需力气 8，能提高理智度。",
                "Find Clarifying Horn Charm near Below the Well. The +1 is also in the Siofra River region. Both "
                "weigh 0.6. For the strongest boost, look in Lamenter’s Gaol for +2 at 0.9. To save a slot, "
                "buy Rift Shield in Liurnia for 1,800 runes or seek Shield of the Guilty near Church of Pilgrimage. "
                "Both raise Focus, weigh 2 and need 8 Strength.",
                (
                    "er:accessory:1180", "er:accessory:1181", "er:accessory:7060", "er:place:120209",
                    "er:place:41020", "er:weapon:30110000", "er:place:62000",
                    "er:weapon:31170000", "er:place:611012",
                ),
            ),
            Chapter(
                "理智度偏低，检查头具的附加效果", "Headgear That Lowers Focus",
                "老翁面具、咒剑士面具加灵巧，角战士头盔加力气，神兽头部、神兽头盔和神鸟头盔兼加两项，代价都包括降低理智度。"
                "换下头具后看状态栏，也要确认武器的力气和灵巧需求仍然满足。",
                "Okina Mask and Curseblade Mask raise Dexterity. Horned Warrior Helm raises Strength. Divine Beast "
                "Head, Divine Beast Helm and Divine Bird Helm raise both. All six lower Focus. If you switch "
                "headgear, check Focus and make sure you still meet your weapon’s requirements.",
                (
                    "er:protector:872000", "er:protector:5210000", "er:protector:5250000",
                    "er:protector:5290000", "er:protector:5252000", "er:protector:5253000",
                ),
            ),
            Chapter(
                "防死亡累积要另看抗死度", "Vitality against Death Blight",
                "史东薇尔城的城墙塔附近可找死王子的脓疮。想提高更多，留意深根底层的敌人掉落，找死王子的恶性脓疮。"
                "两枚都重 0.6。若护符位已满，牢狱洞窟的枷锁盾也能提高抗死度，需力气 10，重 3.5。",
                "Look near Rampart Tower in Stormveil Castle for Prince of Death’s Pustule. For a larger boost, "
                "look for Prince of Death’s Cyst as an enemy drop in Deeproot Depths. Each weighs 0.6. "
                "Pillory Shield in Gaol Cave also raises Vitality. It requires 10 Strength and weighs 3.5.",
                (
                    "er:accessory:1190", "er:accessory:1191", "er:place:100005", "er:place:10000",
                    "er:place:12030", "er:weapon:30040000", "er:place:31210",
                ),
            ),
            Chapter(
                "换掉蘑菇身体，抗死度能提高多少", "Trading Immunity for Vitality",
                "同样重 5.1，蘑菇身体的抗死度是 76，菲雅长袍是 108，换上后免疫力会从 102 降到 46。"
                "想再轻一点，王城底层教堂附近的死眠连身裙重 3.2，抗死度 107，但普通物理减伤率只有 0.6。",
                "At the same 5.1 weight, replacing Mushroom Body with Fia’s Robe moves chest Vitality from 76 to "
                "108 and Immunity from 102 to 46. Deathbed Dress near Lower Capital Church weighs 3.2 and has "
                "107 Vitality, but only 0.6 physical negation.",
                ("er:protector:1940100", "er:protector:1930100", "er:place:110003"),
            ),
            Chapter(
                "死亡量表快满时怎么处理", "Before the Death Blight Gauge Fills",
                "抗死度能减慢累积，量表满了会立刻死亡。先备好死亡苔药，量表还没满就用。巨人山顶有售传道士的制作笔记【７】，标价 7500 卢恩。"
                "每份用 2 份夜露赫帕草、1 份洞窟苔藓的结晶、1 只黄金百足。教堂附近可找黄金百足。",
                "Vitality slows buildup. A full death blight gauge kills you, so use Rejuvenating Boluses before "
                "it fills. Buy Missionary’s Cookbook [7] in the Mountaintops of the Giants for 7,500 runes. "
                "Each dose takes 2 Dewkissed Herba, 1 Crystal Cave Moss and 1 Golden Centipede. Check near churches "
                "for centipedes.",
                (
                    "er:goods:950", "er:goods:9423", "er:place:65000", "er:goods:20710",
                    "er:goods:20842", "er:goods:20820",
                ),
            ),
            Chapter(
                "疾病护符要先触发，斑斓硬露滴要先调配", "Ailment Talisman and Speckled Hardtear",
                "在赐福「大桥北方」附近可找疾病护符。先陷入某种异常，接下来一段时间再碰上同一种异常时，抵抗力才会提高。"
                "想在第一次接触前就加强防护，可在赐福把斑斓硬露滴调进灵药。喝下能暂时提高抵抗力，也能清除异常。",
                "Look near Greatbridge, North for Ailment Talisman. After an ailment takes hold, it temporarily "
                "raises resistance to that same ailment. To prepare before exposure, mix Speckled Hardtear into "
                "your Physick at a site of grace. Drinking it temporarily raises resistances and clears ailments.",
                (
                    "er:accessory:8120", "er:place:680005", "er:goods:11006", "er:goods:250",
                    "er:goods:9115",
                ),
            ),
            Chapter(
                "敌人既能引发异常又会放雷", "Status Hazards with Lightning Attacks",
                "龙雷庇佑需信仰 21，用圣印记施放，消耗 20 专注值。它提高各类异常抵抗力，也会降低雷属性减伤率。"
                "若还要频繁挨雷，可改用对应的角饰品防异常。想减轻雷击本身的伤害，则看雷龙徽护符。",
                "Cast Dragonbolt Blessing with a seal at 21 Faith for 20 FP. It raises status resistances but "
                "lowers lightning negation. Against frequent lightning attacks, consider a horn charm for the "
                "ailment, or Boltdrake Talisman for the lightning damage itself.",
                ("er:goods:6971", "er:weapon:34000000", "er:goods:9101", "er:accessory:4030"),
            ),
            Chapter(
                "想同时提高减伤率、强韧度与抵抗力", "Ironjar Aromatic and Its Drawbacks",
                "亚雷萨副墓地附近可找调香师的制作笔记【３】。带工具皮袋，留 1 个空调香瓶，在战斗外用 2 朵亚塔斯花、1 份洞窟苔藓的花苞和 3 块活壶碎片做铁壶香药。"
                "使用会消耗专注值，能暂时提高减伤率、强韧度与抵抗力，代价是行动迟缓，也更怕雷。",
                "Find Perfumer’s Cookbook [3] near Auriza Side Tomb. Outside combat, use a Crafting Kit, an empty "
                "Perfume Bottle, 2 Altus Bloom, 1 Budding Cave Moss and 3 Living Jar Shards. Ironjar Aromatic "
                "costs FP to use. It raises damage negation, poise and resistances but slows you down and leaves "
                "you vulnerable to lightning.",
                (
                    "er:goods:3520", "er:goods:9386", "er:place:30130", "er:goods:9510",
                    "er:goods:8500", "er:goods:9113", "er:goods:20681", "er:goods:20841",
                    "er:goods:15410",
                ),
            ),
        ),
    ),
)
