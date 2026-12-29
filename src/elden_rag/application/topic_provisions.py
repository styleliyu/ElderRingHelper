"""Choosing protective food and gathering runes or enemy drops."""

from .topic_collection_model import Chapter, Collection


PROVISIONS: tuple[Collection, ...] = (
    Collection(
        "defensive-provisions", "肉干、腌制肝与属性防护", "Cured Meat and Elemental Protection",
        "敌人会喷火，开打前吃抗火肝脏干。怕冻伤量表攒满，就先备健壮肉干。肝脏用来减轻属性伤害，肉干用来抵抗异常累积。",
        "Use Fireproof Dried Liver against fire damage. If frostbite keeps building up, pack Invigorating "
        "Cured Meat for the next fight. Match the food to the damage type or status gauge.",
        (
            Chapter(
                "要同时防魔力、火、雷和圣", "Covering All Four Elements",
                "敌人会换属性时，可以吃珍珠腌制肝，暂时提高物理以外的减伤率。按集物虫的制作笔记【５】，"
                "用 3 颗拉答果实、野兽肝和蝎子肝各 1 份、1 片珍珠色鳞片做 1 份。打蜘蛛蝎有机会拿蝎子肝，打八目鳗找鳞片。",
                "For enemies that switch elements, Opaline Pickled Liver raises all nonphysical damage negation. "
                "Forager Brood Cookbook [5] uses 3 Rada Fruit, 1 Beast Liver, 1 Scorpion Liver and 1 Pearlescent "
                "Scale per serving. Spider-scorpions can drop Scorpion Livers and lampreys can drop scales.",
                (
                    "er:goods:2001160", "er:goods:2009306", "er:goods:2020001", "er:goods:15010",
                    "er:goods:2015030", "er:goods:2015020",
                ),
            ),
            Chapter(
                "缺野兽肝或拉答果实时", "Restocking Liver and Rada Fruit",
                "找咖列买工具皮袋，脱离战斗就能制作。狩猎草食性野兽有机会拿到野兽肝，宁姆格福也有卖，每份 500 卢恩。"
                "拉答果实在幽影之地采。想改用买的，可在火吻废墟附近找药草贩子的铃珠，交给圆桌厅堂的孪生老妪。",
                "Buy a Crafting Kit from Kalé and craft outside combat. Hunt herbivores for Beast Liver or buy "
                "one in Limgrave for 500 runes. Gather Rada Fruit in the Realm of Shadow. To buy it, find the "
                "Herbalist’s Bell Bearing near Scorched Ruins and give it to the Twin Maiden Husks at Roundtable Hold.",
                (
                    "er:goods:8500", "er:npc:180000", "er:goods:9113", "er:place:61000",
                    "er:goods:2008902", "er:place:680001", "er:npc:160000", "er:place:11100",
                ),
            ),
            Chapter(
                "抗火用火星蝶还是黑火蝶", "Fire Protection and Two Butterflies",
                "野火旁找 1 只火星蝶，配 3 颗罗亚果实和 1 份野兽肝，按武器工匠的制作笔记【１】做抗火肝脏干。"
                "在幽影之地，集物虫的制作笔记【２】教做抗火腌制肝，用 1 只黑火蝶、3 颗拉答果实和野兽肝、蝎子肝各 1 份。",
                "For Fireproof Dried Liver, Armorer’s Cookbook [1] calls for 1 Smoldering Butterfly from near "
                "a fire, 3 Rowa Fruit and 1 Beast Liver. For Fireproof Pickled Liver, Forager Brood Cookbook [2] "
                "uses 1 Black Pyrefly, 3 Rada Fruit, 1 Beast Liver and 1 Scorpion Liver.",
                (
                    "er:goods:1160", "er:goods:9320", "er:goods:20802", "er:goods:20720",
                    "er:goods:2001130", "er:goods:2009303", "er:goods:2020006",
                ),
            ),
            Chapter(
                "抗魔的两种萤火虫要分清", "Two Different Fireflies for Magic Protection",
                "在湖之利耶尼亚花 1500 卢恩买流浪战士的制作笔记【１１】。抗魔肝脏干用 2 只辉石萤火虫、3 颗罗亚果实和 1 份野兽肝。"
                "抗魔腌制肝看集物虫的制作笔记【１】，用 1 只辉石块萤火虫、3 颗拉答果实、野兽肝和蝎子肝各 1 份。辉石块萤火虫可在玛努斯·美特大教堂附近找。",
                "Buy Nomadic Warrior’s Cookbook [11] in Liurnia for 1,500 runes. Spellproof Dried Liver takes "
                "2 Glintstone Fireflies, 3 Rowa Fruit and 1 Beast Liver. The pickled recipe in Forager Brood "
                "Cookbook [1] takes 1 Glintslab Firefly, 3 Rada Fruit, 1 Beast Liver and 1 Scorpion Liver. "
                "Look near the Cathedral of Manus Metyr for Glintslab Fireflies.",
                (
                    "er:goods:1150", "er:goods:9322", "er:place:62000", "er:goods:20812",
                    "er:goods:2001120", "er:goods:2009302", "er:goods:2020007", "er:place:690006",
                ),
            ),
            Chapter(
                "抗雷看花的颜色", "Fulgurblooms for Lightning Protection",
                "龙卷旁露台附近可找古龙信徒的制作笔记【４】。做抗雷肝脏干，把落雷处的雷电花 1 朵配上 3 颗罗亚果实、1 份野兽肝。"
                "如果采到的是黄雷电花，按集物虫的制作笔记【３】做抗雷腌制肝。每朵配 3 颗拉答果实、野兽肝和蝎子肝各 1 份。",
                "Look near Tempest-Facing Balcony for Ancient Dragon Apostle’s Cookbook [4]. Lightningproof "
                "Dried Liver uses 1 Fulgurbloom from a lightning strike site, 3 Rowa Fruit and 1 Beast Liver. "
                "For the pickled version, Forager Brood Cookbook [3] uses 1 Yellow Fulgurbloom, 3 Rada Fruit, "
                "1 Beast Liver and 1 Scorpion Liver.",
                (
                    "er:goods:1170", "er:goods:9402", "er:place:130005", "er:goods:20652",
                    "er:goods:2001140", "er:goods:2009304", "er:goods:2020008",
                ),
            ),
            Chapter(
                "抗圣肝脏干要 5 颗黄金罗亚果实", "Golden Rowa for Holy Protection",
                "在艾格蕾教堂附近找传道士的制作笔记【６】。每份抗圣肝脏干用 5 颗黄金罗亚果实、3 株金轮草、1 份野兽肝。"
                "有集物虫的制作笔记【４】就能用幽影树附近的影轮草做抗圣腌制肝，每株另加 3 颗拉答果实、野兽肝和蝎子肝各 1 份。",
                "Find Missionary’s Cookbook [6] near the Temple of Eiglay. Holyproof Dried Liver takes 5 Golden "
                "Rowa, 3 Golden Sunflowers and 1 Beast Liver. Forager Brood Cookbook [4] uses 1 Shadow Sunflower "
                "from near the Scadutree, 3 Rada Fruit, 1 Beast Liver and 1 Scorpion Liver for the pickled version.",
                (
                    "er:goods:1180", "er:goods:9313", "er:place:160001", "er:goods:20721",
                    "er:goods:20683", "er:goods:2001150", "er:goods:2009305", "er:goods:2020009",
                ),
            ),
            Chapter(
                "想省材料，按属性换护符", "Talismans for a Single Element",
                "火伤选火龙徽护符，可去近林洞窟挑战头目。魔力伤害选魔力龙徽护符，可去垂穴洞窟挑战头目。"
                "防雷换雷龙徽护符，防圣可戴圣龙徽护符或金黄色编发。",
                "For fire, defeat the boss of Groveside Cave for the Flamedrake Talisman. For magic, try the "
                "boss of Earthbore Cave for the Spelldrake Talisman. Choose Boltdrake against lightning, or "
                "Haligdrake or Golden Braid against holy damage.",
                (
                    "er:accessory:4020", "er:place:31030", "er:accessory:4010", "er:place:31010",
                    "er:accessory:4030", "er:accessory:4040", "er:accessory:7120",
                ),
            ),
            Chapter(
                "两枚珍珠护符，哪枚需要防御", "When the Pearl Shield Talisman Works",
                "想同时减轻四种属性伤害，可戴珍珠龙徽护符，保藏库（七楼）附近能找＋３款。"
                "珍珠盾护符只有在防御时才减轻这些伤害，可在古遗迹下方附近找。常靠翻滚躲招时，选前一种更合适。",
                "The Pearldrake Talisman covers all four elements. Look near Storehouse, Seventh Floor for "
                "the +3 version. The Pearl Shield Talisman near Ancient Ruins Base only helps while guarding. "
                "If you usually roll, choose Pearldrake.",
                (
                    "er:accessory:4050", "er:accessory:4051", "er:accessory:4052", "er:accessory:7130",
                    "er:place:210103", "er:accessory:8090", "er:place:690012",
                ),
            ),
            Chapter(
                "对付物理伤害，改备虾蟹", "Prawn and Crab for Physical Hits",
                "煮熟虾子能暂时减轻物理伤害，煮熟螃蟹在这方面效果更强。也可以给物理减伤留一个护符位，"
                "戴龙徽盾护符，或在圣树底层附近找龙徽大盾护符。",
                "Boiled Prawn raises physical damage negation. Boiled Crab gives a stronger boost. For a "
                "talisman slot, equip the Dragoncrest Shield Talisman or look near Haligtree Roots for the "
                "Dragoncrest Greatshield Talisman.",
                (
                    "er:goods:830", "er:goods:820", "er:accessory:4000", "er:accessory:4003",
                    "er:place:150004",
                ),
            ),
            Chapter(
                "哪种肉片能做白肉干", "Choosing a Cut for Cured Meat",
                "下面四种肉干每份用 1 份肉片，狩猎草食性野兽有机会取得。把兽肉贩子的铃珠交给孪生老妪也能买肉片。"
                "若打无血生物拿到白色肉片，选同册的白肉干配方，换掉那份肉片即可。白肉干的抗性提升稍小，维持更久。",
                "Each recipe below uses 1 Sliver of Meat. Hunt herbivores or give the Meat Peddler’s Bell "
                "Bearing to the Twin Maiden Husks to buy it. If a bloodless creature drops a Strip of White "
                "Flesh, use it in the same book’s white variant. Its resistance boost is smaller but lasts longer.",
                ("er:goods:15000", "er:goods:15160", "er:goods:8946"),
            ),
            Chapter(
                "中毒、腐败看免疫力", "Immunity against Poison and Rot",
                "进入毒地或腐败区域前，可吃免疫肉干或戴免疫角饰品。广场前房间附近能找到武器工匠的制作笔记【５】。"
                "每份用肉片或白色肉片 1 份、3 颗罗亚果实、1 个大蜻蜓头部和 1 只火星蝶。",
                "Before entering poison or rot, use Immunizing Cured Meat or equip the Immunizing Horn Charm. "
                "Find Armorer’s Cookbook [5] near Chamber Outside the Plaza. Use 1 cut of either meat, 3 Rowa "
                "Fruit, 1 Great Dragonfly Head and 1 Smoldering Butterfly.",
                (
                    "er:goods:1110", "er:goods:1310", "er:goods:9331", "er:place:640011",
                    "er:goods:15110", "er:accessory:1170",
                ),
            ),
            Chapter(
                "出血、冻伤看健壮度", "Robustness against Bleed and Frostbite",
                "担心出血或冻伤，先备健壮肉干或健壮角饰品。咖列卖的流浪战士的制作笔记【２】标价 500 卢恩。"
                "每份用 3 颗黄金罗亚果实、肉片或白色肉片 1 份、蟹卵和章鱼卵各 1 份。打大螃蟹找蟹卵，打陆生章鱼找章鱼卵。",
                "For bleed or frostbite, pack Invigorating Cured Meat or wear the Stalwart Horn Charm. "
                "Kalé sells Nomadic Warrior’s Cookbook [2] for 500 runes. Combine 3 Golden Rowa and 1 cut of "
                "either meat with 1 batch of Crab Eggs from a giant crab and 1 Land Octopus Ovary.",
                (
                    "er:goods:1120", "er:goods:1320", "er:goods:9311", "er:goods:15130",
                    "er:goods:15140", "er:accessory:1160",
                ),
            ),
            Chapter(
                "催眠、发狂看理智度", "Focus against Sleep and Madness",
                "遇到会催眠或引发发狂的敌人，可换理智角饰品。想做理智肉干，去化圣雪原找流浪战士的制作笔记【２３】。"
                "用 5 颗寒冷高地的罗亚原种果实、1 份肉片或白色肉片、1 颗眠卵和 1 颗耶罗眼珠。猎鸮有机会拿眠卵。",
                "Equip the Clarifying Horn Charm against sleep or madness. Find Nomadic Warrior’s Cookbook [23] "
                "in the Consecrated Snowfield for Clarifying Cured Meat. Use 5 Rimed Rowa from cold highlands, "
                "1 cut of either meat, 1 Slumbering Egg and 1 Eye of Yelough. Owls can drop the eggs.",
                (
                    "er:goods:1130", "er:goods:1330", "er:goods:9309", "er:place:65002",
                    "er:goods:20722", "er:goods:15120", "er:goods:20740", "er:accessory:1180",
                ),
            ),
            Chapter(
                "一次备好三种抵抗力", "Covering Three Resistances at Once",
                "斑斓肉干和斑斓项链都能提高免疫力、健壮度与理智度。希芙拉河有售流浪战士的制作笔记【１８】和蜕生蝶，"
                "分别要 6000 和 1500 卢恩。每份肉干用 1 只蜕生蝶、1 枚芽角、5 颗黄金罗亚果实，再选普通或白色肉片 1 份。",
                "Dappled Cured Meat and the Mottled Necklace each raise Immunity, Robustness and Focus. In "
                "Siofra River, Nomadic Warrior’s Cookbook [18] costs 6,000 runes and a Nascent Butterfly costs "
                "1,500. Combine 1 butterfly, 1 Budding Horn, 5 Golden Rowa and 1 cut of either meat.",
                (
                    "er:goods:1140", "er:goods:1340", "er:goods:9327", "er:place:12070",
                    "er:goods:20800", "er:goods:15050", "er:accessory:1200",
                ),
            ),
        ),
    ),
    Collection(
        "pickled-fowl-feet", "金银鸟爪、卢恩与观察力", "Pickled Fowl Feet, Runes and Discovery",
        "手上只有 1 只四趾鸟爪，想多拿击败敌人的卢恩就用金色萤火虫，想刷敌人掉的装备就用银色萤火虫。两种做法要找不同的笔记。",
        "Only one Four-Toed Fowl Foot left? Pick a Gold Firefly for more runes from defeating enemies or "
        "a Silver Firefly for better odds of finding their gear. Each recipe has its own cookbook.",
        (
            Chapter(
                "缺卢恩，打倒敌人前用黄金鸟爪", "Gold for Runes from Defeated Enemies",
                "传道士的制作笔记【２】标价 800 卢恩。3 颗罗亚果实、1 只四趾鸟爪和 1 只金色萤火虫能做 1 只腌制黄金鸟爪。"
                "在鸟爪效果期间打倒敌人，获得的卢恩会增加。只想先用 1 只，可花 600 卢恩买成品，或在城墙塔附近找。",
                "Missionary’s Cookbook [2] costs 800 runes. Use 3 Rowa Fruit, 1 Four-Toed Fowl Foot and 1 Gold "
                "Firefly to make a Gold-Pickled Fowl Foot. Enemies you defeat while it’s active yield more runes. "
                "To try one first, buy it for 600 runes or look near Rampart Tower.",
                (
                    "er:goods:1200", "er:goods:9360", "er:goods:20720", "er:goods:15080",
                    "er:goods:20811", "er:place:100005",
                ),
            ),
            Chapter(
                "想刷掉落，开打前用白银鸟爪", "Silver for Enemy Drops",
                "观察力影响打倒敌人后找到道具的机会。腌制白银鸟爪能暂时提高观察力，具体掉什么仍看敌人。"
                "在熏火教堂附近找传道士的制作笔记【３】。每只用 3 颗罗亚果实、1 只四趾鸟爪和 1 只银色萤火虫。",
                "Discovery affects your chances of finding items on defeated enemies. A Silver-Pickled Fowl Foot "
                "temporarily raises it. What drops depends on the enemy. Find Missionary’s Cookbook [3] near "
                "Smoldering Church. Each foot takes 3 Rowa Fruit, 1 Four-Toed Fowl Foot and 1 Silver Firefly.",
                ("er:goods:1190", "er:goods:9365", "er:place:640000", "er:goods:20810"),
            ),
            Chapter(
                "金银各做 1 只，去哪备料", "Gathering Enough for One of Each",
                "备 6 颗罗亚果实、2 只四趾鸟爪和金银萤火虫各 1 只。狩猎鸟类有机会拿到鸟爪。"
                "金色萤火虫去小黄金树附近的水边找。银色萤火虫喜欢背阴的冷水边，可留意安瑟尔河（水门）或希芙拉河（井底）附近。"
                "找咖列买工具皮袋，在战斗外打开制作选单。",
                "Gather 6 Rowa Fruit, 2 Four-Toed Fowl Feet and 1 firefly of each color. Birds can drop feet. "
                "Look for Gold Fireflies by water near Minor Erdtrees. Silver Fireflies favor cold, shaded water "
                "near places like Ainsel River Sluice Gate or Siofra River Well Depths. Buy a Crafting Kit from "
                "Kalé and craft outside combat.",
                (
                    "er:place:120102", "er:place:120700", "er:goods:8500", "er:npc:180000",
                    "er:goods:9113",
                ),
            ),
            Chapter(
                "没凑齐材料，找现成的鸟爪", "Finding Ready-Made Fowl Feet",
                "史东薇尔城的门卫葛托克开店后，腌制白银鸟爪每只 2000 卢恩。也可以在贤者的洞窟找宝箱。"
                "想捡黄金款，还可以去希芙拉河（岸边）附近找。",
                "When Gatekeeper Gostoc opens his shop at Stormveil Castle, a Silver-Pickled Fowl Foot costs "
                "2,000 runes. You can also check the chests in Sage’s Cave. For a Gold-Pickled Fowl Foot, "
                "look near Siofra River Bank.",
                ("er:npc:130200", "er:place:10000", "er:place:31190", "er:place:120203"),
            ),
            Chapter(
                "留一个护符位，选金色还是银色粪金龟", "Gold Scarab or Silver Scarab",
                "想反复打敌人赚卢恩，可去盖利德的废弃洞窟挑战头目，拿金色粪金龟。装备后打倒敌人能多拿卢恩。"
                "想找特定掉落物，去通往圣树的密道附近找银色粪金龟，装备后提升观察力。",
                "For repeated fights, challenge the boss in Caelid’s Abandoned Cave for the Gold Scarab. "
                "Equip it to gain more runes from defeated enemies. For an item hunt, look near Hidden Path "
                "to the Haligtree for the Silver Scarab and equip it to raise Discovery.",
                (
                    "er:accessory:1110", "er:place:31200", "er:place:64000", "er:accessory:1100",
                    "er:place:30200",
                ),
            ),
            Chapter(
                "换装备提高感应，留意代价", "Arcane Gear and Its Trade-Offs",
                "感应会影响观察力。崖上道路的终点附近能找到提升感应的护符「外在神祇的传说」。"
                "若改用头具提高感应，银色泪滴面具会降低物理攻击力，白金之子头罩会减少红露滴圣杯瓶的恢复量。",
                "Arcane affects Discovery. The Outer God Heirloom near Cliffroad Terminus raises Arcane. "
                "If you use headgear for Arcane, the Silver Tear Mask lowers physical attack power and the "
                "Albinauric Mask reduces healing from the Flask of Crimson Tears.",
                (
                    "er:accessory:8020", "er:place:680004", "er:protector:1090000", "er:protector:1060000",
                ),
            ),
            Chapter(
                "在幽影之地捡到角币怎么用", "Using Horn Tenders in the Realm of Shadow",
                "黄金角币可在米德拉的书库附近找。准备打倒敌人时使用，能多拿卢恩。"
                "民宅小祭坛附近能找到白银角币。想从敌人身上找装备或材料时使用，能暂时提高观察力。",
                "Look near Midra’s Library for a Golden Horn Tender. Use it before defeating enemies for extra "
                "runes. For gear or materials, use a Silver Horn Tender to raise Discovery temporarily. "
                "Look near the Small Private Altar for one.",
                ("er:goods:2001230", "er:place:280002", "er:goods:2001220", "er:place:200002"),
            ),
            Chapter(
                "刷一件命中就给卢恩的武器", "Hunting for a Weapon That Earns Runes on Hit",
                "想试试靠攻击命中赚少量卢恩，可在风车村高台附近找庆典大头盖骨。"
                "也可以先用白银鸟爪提高观察力，再打风车村附近的敌人，找庆典小镰刀、庆典柴刀或庆典肋骨钉耙。"
                "这几件武器命中就能拿卢恩，黄金鸟爪要等打倒敌人才有收益。",
                "Look near Windmill Heights for the Celebrant’s Skull to earn a few runes on hit. Or use a "
                "Silver-Pickled Fowl Foot before hunting enemies around Windmill Village for the Celebrant’s "
                "Sickle, Cleaver or Rib-Rake. These weapons pay on hits. The gold foot pays on kills.",
                (
                    "er:weapon:12130000", "er:place:630013", "er:weapon:1060000", "er:weapon:14060000",
                    "er:weapon:16060000", "er:place:630001",
                ),
            ),
            Chapter(
                "给手上的武器涂庆典油脂", "Earning Runes with Festive Grease",
                "如果武器允许涂抹油脂，涂上庆典油脂就能在命中敌人时拿少量卢恩。"
                "惩罚要塞（后方）附近可找战场神父的制作笔记【２】。做 1 份用 1 份瘤脂和 1 块赐福骨片，瘤脂可在幽影之地的树根旁找。",
                "If your weapon takes grease, apply Festive Grease for a few runes on hit. Look for Battlefield "
                "Priest’s Cookbook [2] near the Behind the Fort of Reprimand site of grace. Use 1 Knot Resin and 1 Blessed "
                "Bone Shard per application. Check tree roots in the Realm of Shadow for resin.",
                (
                    "er:goods:2001600", "er:goods:2009332", "er:place:690010", "er:goods:2020004",
                    "er:goods:2020031",
                ),
            ),
            Chapter(
                "攒够卢恩，先防死亡掉落", "Protecting the Runes You Collected",
                "带着大量卢恩进险地前，可以装备牺牲细枝。死亡时能保住卢恩，细枝会消失。也可在赐福把细枝破露滴调进灵药，喝下后在效果期间死亡可保住卢恩。"
                "如果卢恩已经落在死亡地点，要在下次死亡前取回。",
                "Equip a Sacrificial Twig before risking a large haul. It breaks on death and preserves your "
                "runes. Or mix a Twiggy Cracked Tear into your Physick at a site of grace. Drink it for "
                "protection while the effect lasts. Recover any runes already on the ground before dying again.",
                (
                    "er:accessory:6070", "er:goods:11019", "er:goods:250", "er:goods:9115",
                    "er:goods:9110",
                ),
            ),
        ),
    ),
)
