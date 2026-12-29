"""Weapon coatings, throwable blades and remedies for status buildup."""

from .topic_collection_model import Chapter, Collection


CONSUMABLES: tuple[Collection, ...] = (
    Collection(
        "weapon-greases", "武器油脂与附魔", "Weapon Greases and Enchantments",
        "开战前涂普通油脂，交手中只有一瞬空当就用附绳款。想省材料，也可给右手武器施法，或用战技让刀身带火。",
        "Coat your weapon before a fight or use drawstring grease for a quick application. "
        "Compare recipes with spells for your right-hand weapon and skills that coat the blade.",
        (
            Chapter(
                "火油脂和附绳火油脂怎么选", "Fire Grease or Drawstring Fire Grease",
                "先装备能涂油的武器。拿到武器工匠的制作笔记【１】，用１份根脂和１只火星蝶做１份火油脂。"
                "同一册的附绳款多用１根绳索，涂得快，火属性加成也消失得快。",
                "Equip a weapon that accepts grease. Armorer’s Cookbook [1] uses 1 Root Resin and "
                "1 Smoldering Butterfly for Fire Grease. Add 1 String for the drawstring version. "
                "It goes on faster but the extra fire damage wears off sooner.",
                (
                    "er:goods:1400", "er:goods:1500", "er:goods:9320", "er:goods:20775",
                    "er:goods:20802", "er:goods:15400",
                ),
            ),
            Chapter(
                "找不到配方，或缺树脂和绳索", "Unlocking Recipes and Restocking Resin",
                "找咖列买工具皮袋，脱离战斗后打开制作选单。每份普通油脂用１份对应的树脂，有附绳款的再加１根绳索。"
                "在幽影之地，教区大道附近可找树脂贩子的铃珠，崖上道路的终点附近可找绳索贩子的铃珠。交给孪生老妪可补购根脂、瘤脂和绳索。",
                "Buy a Crafting Kit from Kalé and craft outside combat. Allow 1 resin per coating, plus 1 String "
                "for any drawstring variant. Look near Church District Highroad for the Greasemonger’s Bell "
                "Bearing and Cliffroad Terminus for the String-Seller’s. Give them to the Twin Maiden Husks "
                "for Root Resin, Knot Resin and String.",
                (
                    "er:goods:8500", "er:npc:180000", "er:goods:9113", "er:goods:2008905",
                    "er:place:690005", "er:goods:2020004", "er:goods:2008909", "er:place:680004",
                    "er:npc:160000",
                ),
            ),
            Chapter(
                "雷油脂与圣油脂", "Lightning and Holy Grease",
                "用根脂打底，做雷油脂加１朵雷电花，做圣油脂加１株金轮草。前者看古龙信徒的制作笔记【１】，后者看传道士的制作笔记【４】，两册都教附绳款。",
                "Add 1 Fulgurbloom to Root Resin for lightning or 1 Golden Sunflower for holy damage. "
                "Ancient Dragon Apostle’s Cookbook [1] covers both lightning versions and Missionary’s "
                "Cookbook [4] covers both holy versions.",
                (
                    "er:goods:1410", "er:goods:1510", "er:goods:9400", "er:goods:20652",
                    "er:goods:1430", "er:goods:1530", "er:goods:9364", "er:goods:20683",
                ),
            ),
            Chapter(
                "结晶木芽加魔力，冰结晶木芽积冻伤", "Choosing the Right Crystal Bud",
                "辉石工匠的制作笔记【５】可在讨论室附近找。根脂加１颗结晶木芽做魔力油脂，也能加绳。"
                "想让命中累积冻伤，按【２】用根脂和１颗冰结晶木芽做结冰油脂。",
                "Look near the Debate Parlor for Glintstone Craftsman’s Cookbook [5]. Add 1 Crystal Bud to "
                "Root Resin for Magic Grease, with String for the quick version. Book [2] uses Root Resin "
                "and 1 Rimed Crystal Bud for Freezing Grease to build frostbite.",
                (
                    "er:goods:1420", "er:goods:1520", "er:goods:9342", "er:place:140001", "er:goods:20750",
                    "er:goods:1470", "er:goods:9345", "er:goods:20751",
                ),
            ),
            Chapter(
                "出血、中毒与猩红腐败", "Blood, Poison and Rot Grease",
                "流浪战士的制作笔记有三册可选。每份都用１份根脂，【６】加１朵血蔷薇积出血，【８】加１朵毒花积中毒，【２２】加１只艾奥尼亚蝶积腐败。三种都有附绳款。",
                "Start each with 1 Root Resin. Nomadic Warrior’s Cookbook [6] adds 1 Bloodrose for bleed, "
                "[8] adds 1 Poisonbloom for poison, and [22] adds 1 Aeonian Butterfly for scarlet rot. "
                "Each book also unlocks its drawstring recipe.",
                (
                    "er:goods:1440", "er:goods:1540", "er:goods:9302", "er:goods:20723",
                    "er:goods:1460", "er:goods:1560", "er:goods:9388", "er:goods:20650",
                    "er:goods:1490", "er:goods:1590", "er:goods:9389", "er:goods:20801",
                ),
            ),
            Chapter(
                "催眠与永眠用两种睡莲", "Sleep and Eternal Sleep",
                "法力斯的制作笔记【２】用根脂和托莉娜睡莲各１份做催眠油脂。"
                "幽影之地的永眠油脂要换成瘤脂和深紫睡莲各１份，看托莉娜信徒的制作笔记【２】。两边都能做附绳款。",
                "Fevor’s Cookbook [2] pairs 1 Root Resin with 1 Trina’s Lily for sleep. In the Realm of "
                "Shadow, St. Trina Disciple’s Cookbook [2] pairs 1 Knot Resin with 1 Deep-Purple Lily "
                "for eternal sleep. Both have drawstring versions.",
                (
                    "er:goods:1450", "er:goods:1550", "er:goods:9422", "er:goods:20651",
                    "er:goods:2001450", "er:goods:2001550", "er:goods:2009345", "er:goods:2020014",
                ),
            ),
            Chapter(
                "打龙时备伤龙油脂或龙飨油脂", "Grease for Fighting Dragons",
                "古龙信徒的制作笔记【３】用根脂、野兽血液和碎石各１份做伤龙油脂。"
                "在龙飨大祭坛附近找埃贡的制作笔记【１】，用瘤脂和尖锐碎石各１份做龙飨油脂，对龙的额外伤害更高。",
                "Ancient Dragon Apostle’s Cookbook [3] combines 1 Root Resin, 1 Beast Blood and 1 Gravel Stone "
                "for Dragonwound Grease. Find Igon’s Cookbook [1] near the Grand Altar of Dragon Communion. "
                "Its Dragon Communion Grease takes 1 Knot Resin and 1 Sharp Gravel Stone for a larger bonus against dragons.",
                (
                    "er:goods:1480", "er:goods:9403", "er:goods:15030", "er:goods:20855",
                    "er:goods:2001480", "er:goods:2009331", "er:goods:2020034", "er:place:684000",
                ),
            ),
            Chapter(
                "梅瑟莫火油脂与龙雷油脂", "Messmerfire and Dragonbolt Grease",
                "在幽影之地用瘤脂做更强的火、雷油脂。火焰骑士的制作笔记【１】加１只黑火蝶，古龙骑士的制作笔记【２】加１朵黄雷电花。想迅速涂抹，两种都能加绳。",
                "Use Knot Resin for stronger fire and lightning coatings. Fire Knight’s Cookbook [1] adds "
                "1 Black Pyrefly. Ancient Dragon Knight’s Cookbook [2] adds 1 Yellow Fulgurbloom. "
                "Add String to either recipe for quick application.",
                (
                    "er:goods:2001400", "er:goods:2001500", "er:goods:2009327", "er:goods:2020006",
                    "er:goods:2001410", "er:goods:2001510", "er:goods:2009328", "er:goods:2020008",
                ),
            ),
            Chapter(
                "王室魔力油脂与黄金油脂", "Royal Magic and Golden Grease",
                "骑士实习生的制作笔记用瘤脂加１只辉石块萤火虫，提高魔力攻击力。战场神父的制作笔记【１】用瘤脂加１株影轮草，提高圣属性攻击力。两册都收录了附绳配方。",
                "For Royal Magic Grease, the Loyal Knight’s Cookbook adds 1 Glintslab Firefly to Knot Resin. "
                "For holy damage, Battlefield Priest’s Cookbook [1] uses Knot Resin and 1 Shadow Sunflower. "
                "Both books include drawstring variants.",
                (
                    "er:goods:2001420", "er:goods:2001520", "er:goods:2009329", "er:goods:2020007",
                    "er:goods:2001430", "er:goods:2001530", "er:goods:2009330", "er:goods:2020009",
                ),
            ),
            Chapter(
                "庆典油脂让命中带来卢恩", "Earning Runes on Hit",
                "想靠攻击命中赚少量卢恩，在惩罚要塞（后方）一带找战场神父的制作笔记【２】。用瘤脂和赐福骨片各１份做庆典油脂，涂好后趁效果还在时出手。",
                "Look near Behind the Fort of Reprimand for Battlefield Priest’s Cookbook [2]. "
                "Mix 1 Knot Resin and 1 Blessed Bone Shard for Festive Grease. Each hit earns a small "
                "amount of runes while the coating lasts.",
                ("er:goods:2001600", "er:goods:2009332", "er:goods:2020031", "er:place:690010"),
            ),
            Chapter(
                "右手武器用魔力武器或结冰武器", "Casting on a Right-Hand Weapon",
                "在赐福留１个记忆空格，左手拿辉石杖，右手拿可附魔武器。智力１２能用魔力武器加魔力伤害，智力１５能用结冰武器积冻伤。施法要花专注值。",
                "Reserve one slot at a grace. Hold a Glintstone Staff on the left and a compatible weapon "
                "on the right. Spend FP to cast Scholar’s Armament at 12 Intelligence for magic damage or "
                "Frozen Armament at 15 for frostbite buildup.",
                ("er:goods:4460", "er:goods:4490", "er:weapon:33000000", "er:goods:9101", "er:goods:10030"),
            ),
            Chapter(
                "左手盾牌用坚盾油脂或魔力盾牌", "Grease or Sorcery for a Shield",
                "辉石工匠的制作笔记【４】用根脂、结晶木芽、银色泪滴空壳各１份做坚盾油脂，暂时提高减伤率和防御强度。"
                "智力１２也可右手持杖，对左手盾牌施放魔力盾牌来提高减伤率。",
                "Glintstone Craftsman’s Cookbook [4] combines 1 Root Resin, 1 Crystal Bud and 1 Silver Tear "
                "Husk for Shield Grease, raising damage negation and guard boost. At 12 Intelligence, use a "
                "staff on the right to cast Scholar’s Shield on your left-hand shield for better damage negation.",
                ("er:goods:1690", "er:goods:9340", "er:goods:20825", "er:goods:4470"),
            ),
            Chapter(
                "用圣印记附加雷电或圣属性", "Lightning and Holy Enchantments",
                "左手持圣印记，给右手武器附魔。雷武器要１５信仰。维克的龙雷要２３信仰，还能提高负重上限，代价是雷属性减伤率下降。"
                "对付死诞者可用智力、信仰各１３的圣律剑刃，靠它击杀能阻止复活。",
                "Hold a seal in your left hand. Electrify Armament needs 15 Faith. Vyke’s Dragonbolt needs "
                "23 and increases equip load at the cost of lightning defense. At 13 Intelligence and 13 Faith, "
                "finish Those Who Live in Death with Order’s Blade to prevent revival.",
                ("er:weapon:34000000", "er:goods:6960", "er:goods:6970", "er:goods:6770"),
            ),
            Chapter(
                "毒刃、血焰刀刃与黑焰刀刃", "Poison, Bloodflame and Black Flame",
                "信仰１０可用毒刃。信仰１２、感应１０可用血焰刀刃，命中后短时间继续积出血。"
                "信仰１７可用黑焰刀刃，能紧接其他动作施放，命中后短时间继续扣血。",
                "Poison Armament needs 10 Faith. At 12 Faith and 10 Arcane, Bloodflame Blade keeps building "
                "bleed briefly after a hit. At 17 Faith, cast Black Flame Blade immediately after another "
                "action to make hits briefly drain HP.",
                ("er:goods:7230", "er:goods:6320", "er:goods:6250"),
            ),
            Chapter(
                "用战技附火、附雷或附圣", "Coating a Weapon with a Skill",
                "给适用武器装炎击，喷火后接重攻击，横扫时才会让武器带火。雷击斩下劈后会暂时留雷，神圣刀刃则在发出光刃后保留圣属性攻击力。"
                "流纹短剑不能装这类附加属性攻击力的战灰。",
                "Follow Flaming Strike with a heavy attack to coat the weapon during the sweep. "
                "Lightning Slash leaves lightning after the chop and Sacred Blade leaves holy damage after "
                "the projectile. The Smithscript Dagger excludes ashes that add elemental attack power this way.",
                (
                    "er:gem:21400", "er:skill:214", "er:gem:21700", "er:skill:217",
                    "er:gem:20100", "er:skill:201", "er:goods:8590", "er:weapon:63500000",
                ),
            ),
        ),
    ),
    Collection(
        "throwing-daggers", "飞刀、扇形暗器与廓尔喀弯刀", "Throwing Daggers, Darts and Kukri",
        "两份细小兽骨能做五把飞刀。想积毒就多备一朵毒花，想打出血用廓尔喀弯刀，敌人散开时换扇形暗器。",
        "Make five darts from two Thin Beast Bones. Add Poisonbloom for poison, switch to Kukri for "
        "bleed or fan out your throw with Fan Daggers.",
        (
            Chapter(
                "没拿到笔记也能做兽骨飞刀", "Bone Darts Without a Cookbook",
                "先找咖列买工具皮袋，脱离战斗后从主选单制作。２份细小兽骨能做５把兽骨飞刀。"
                "只想带几把现成的，可在史东薇尔城的城墙塔附近找投掷匕首。",
                "Buy a Crafting Kit from Kalé and open Item Crafting outside combat. Turn 2 Thin Beast Bones "
                "into 5 Bone Darts. For ready-made Throwing Daggers, look near Rampart Tower in Stormveil.",
                (
                    "er:goods:1710", "er:goods:15340", "er:goods:8500", "er:goods:9113", "er:npc:180000",
                    "er:goods:1700", "er:place:100005",
                ),
            ),
            Chapter(
                "兽骨毒飞刀与廓尔喀弯刀", "Poisonbone Darts and Kukri",
                "在熏火教堂一带找流浪战士的制作笔记【１４】。２份细小兽骨加１朵毒花做５把兽骨毒飞刀，命中能积毒。"
                "廓尔喀弯刀出手较慢，等敌人露出空当再投，命中能积出血。",
                "Look near Smoldering Church for Nomadic Warrior’s Cookbook [14]. Turn 2 Thin Beast Bones "
                "and 1 Poisonbloom into 5 Poisonbone Darts. Kukri build bleed and take longer to throw, "
                "so wait for a clear opening.",
                ("er:goods:1720", "er:goods:9387", "er:place:640000", "er:goods:20650", "er:goods:1730"),
            ),
            Chapter(
                "扇形暗器适合牵制散开的敌人", "Covering a Wide Arc with Fan Daggers",
                "想一次照顾面前几个方向，可找帕奇买扇形暗器。出手时５把小刀向前散开，单把威力较低，适合牵制敌人。",
                "Check Patches’ stock for Fan Daggers. Five small blades spread out in front of you. "
                "Each does little damage on its own, but the spread can keep several enemies in check.",
                ("er:goods:1750", "er:npc:130900"),
            ),
            Chapter(
                "结晶飞刀要留专注值", "Budgeting FP for Crystal Darts",
                "在湖之利耶尼亚找商人买流浪战士的制作笔记【１１】，３块崩解结晶做５把结晶飞刀。"
                "投掷时消耗专注值，命中打出魔力伤害。长途探索可带蓝露滴圣杯瓶，或用恩惠蓝露滴护符慢慢回补。",
                "A merchant in Liurnia sells Nomadic Warrior’s Cookbook [11]. Use 3 Cracked Crystals for "
                "5 Crystal Darts. Spend FP to throw them for magic damage. Bring a Cerulean flask or equip "
                "the Blessed Blue Dew Talisman for slow FP recovery.",
                (
                    "er:goods:1740", "er:goods:9322", "er:goods:20780", "er:goods:1051",
                    "er:accessory:8000",
                ),
            ),
            Chapter(
                "用铃珠补兽骨与崩解结晶", "Restocking Bones and Cracked Crystals",
                "宁姆格福的铃珠猎人会掉落兽骨贩子的铃珠。交给圆桌厅堂的孪生老妪后，买细小兽骨做飞刀。"
                "要补崩解结晶，到亚坛坑道一带找失色石矿工的铃珠【２】交给她们。",
                "Give the Bone Peddler’s Bell Bearing from the Bell Bearing Hunter in Limgrave to the Twin "
                "Maiden Husks at Roundtable Hold. Buy the thin bones for darts. For Cracked Crystals, "
                "bring them Somberstone Miner’s Bell Bearing [2] from around Altus Tunnel.",
                (
                    "er:goods:8945", "er:npc:903100600", "er:npc:160000", "er:place:11100",
                    "er:goods:8956", "er:place:32050",
                ),
            ),
            Chapter(
                "近身触发中毒或出血后追击", "Following Up on Poison or Bleed",
                "贴近敌人再用飞刀时，可按异常效果选护符。附近有人中毒，腐败眷属的欢愉会提高攻击力。"
                "靠廓尔喀弯刀引发出血，可换鲜血君王的欢愉。两者都要等异常实际触发。",
                "At close range, Kindred of Rot’s Exultation raises attack when poisoning occurs nearby. "
                "For Kukri, Lord of Blood’s Exultation rewards nearby blood loss. Wait for the status "
                "to trigger before following up.",
                ("er:accessory:2170", "er:accessory:2160"),
            ),
            Chapter(
                "想一直投刀就换流纹短剑", "A Reusable Throwing Blade",
                "担心飞刀用完，可装备流纹短剑，每次投出后手里都会再形成一把。敌人排成一列时用贯穿投掷，想向前散射可换战灰「多重投掷」，再按一次能接着投。",
                "Equip the Smithscript Dagger to keep throwing without restocking. It reforms in your hand. "
                "Use Piercing Throw against a line of foes or fit Scattershot Throw for a spread and press "
                "again for a second volley.",
                ("er:weapon:63500000", "er:skill:4020", "er:gem:403000", "er:skill:4030"),
            ),
        ),
    ),
    Collection(
        "status-boluses", "解异常苔药与抗性装备", "Boluses and Status Resistance",
        "中毒、腐败、冻伤已经发作，仍能用对应苔药治疗。出血、催眠、发狂和死亡要赶在量表蓄满前吃药。",
        "Treat active poison, scarlet rot and frostbite with the matching boluses. For bleed, sleep, "
        "madness and death blight, use a bolus before the meter fills.",
        (
            Chapter(
                "腐败苔药需要圣血木芽", "Preserving Boluses for Scarlet Rot",
                "先在希芙拉河（岸边）附近找武器工匠的制作笔记【６】。２份夜露赫帕草、１份洞窟苔藓的结晶和１颗圣血木芽能做１份腐败苔药。"
                "量表还在涨时能减轻累积，已经因腐败掉血也能治。",
                "Look near Siofra River Bank for Armorer’s Cookbook [6]. Combine 2 Dewkissed Herba, "
                "1 Crystal Cave Moss and 1 Sacramental Bud. Preserving Boluses reduce buildup and can "
                "also cure scarlet rot after it starts draining HP.",
                (
                    "er:goods:940", "er:goods:9330", "er:place:120203", "er:goods:20710",
                    "er:goods:20842", "er:goods:20753",
                ),
            ),
            Chapter(
                "中毒和出血各备哪种苔药", "Neutralizing and Stanching Boluses",
                "两种每份都用赫帕草和洞窟苔藓各１份。武器工匠的制作笔记【２】加１个大蜻蜓头部，可减轻积毒或解毒。"
                "流浪战士的制作笔记【７】改加１颗章鱼卵，用来压低出血量表。",
                "Start with 1 Herba and 1 Cave Moss. Armorer’s Cookbook [2] adds 1 Great Dragonfly Head "
                "for Neutralizing Boluses to reduce buildup or cure poison. Nomadic Warrior’s Cookbook [7] "
                "adds 1 Land Octopus Ovary for Stanching Boluses to reduce bleed buildup.",
                (
                    "er:goods:900", "er:goods:9321", "er:goods:15110", "er:goods:20690", "er:goods:20840",
                    "er:goods:910", "er:goods:9305", "er:goods:15140",
                ),
            ),
            Chapter(
                "冻伤用蟹卵，催眠用眠卵", "Thawfrost and Stimulating Boluses",
                "在安瑟尔河找商人买流浪战士的制作笔记【１６】。每份用赫帕草和洞窟苔藓各１份。"
                "加１颗蟹卵做冻伤苔药，能减轻累积，也能解除冻伤。加１颗眠卵做催眠苔药，趁清醒时压低催眠量表。",
                "A merchant in Ainsel River sells Nomadic Warrior’s Cookbook [16]. Use 1 Herba and 1 Cave Moss "
                "with 1 portion of Crab Eggs to reduce buildup or cure frostbite. For sleep, use 1 Slumbering Egg instead "
                "and take the bolus while you are still awake.",
                ("er:goods:920", "er:goods:15130", "er:goods:930", "er:goods:15120", "er:goods:9329", "er:place:12012"),
            ),
            Chapter(
                "死亡和发狂都要提前用药", "Rejuvenating and Clarifying Boluses",
                "两种都用２份夜露赫帕草和１份洞窟苔藓的结晶。按传道士的制作笔记【７】加１只黄金百足做死亡苔药，死亡量表满了会立刻丧命。"
                "罹病者的制作笔记【１】在癫火村外一带，配方加１颗耶罗眼珠做发狂苔药，避免发狂损失血量和专注值。",
                "Use 2 Dewkissed Herba and 1 Crystal Cave Moss per bolus. Missionary’s Cookbook [7] adds "
                "1 Golden Centipede for death blight. Act before the meter fills and kills you. "
                "Frenzied’s Cookbook [1] near Frenzied Flame Village Outskirts adds 1 Eye of Yelough for "
                "madness. Use it before losing HP and FP.",
                (
                    "er:goods:950", "er:goods:9423", "er:goods:20820", "er:goods:960",
                    "er:goods:9440", "er:goods:20740", "er:place:620054",
                ),
            ),
            Chapter(
                "自己做七种，铃珠能补购四种", "Crafting and Buying Boluses",
                "找咖列买工具皮袋，拿到相应笔记后在战斗外备药。亚坛高原的铃珠猎人掉落苔药贩子的铃珠，"
                "交给圆桌厅堂的孪生老妪，能补购中毒、出血、冻伤、催眠这四种苔药。",
                "Buy a Crafting Kit from Kalé and use the matching cookbook outside combat. The Bell Bearing "
                "Hunter in Altus Plateau drops the Medicine Peddler’s Bell Bearing. Give it to the Twin Maiden "
                "Husks at Roundtable Hold to buy boluses for poison, bleed, frostbite and sleep.",
                (
                    "er:goods:8500", "er:npc:180000", "er:goods:9113", "er:goods:8947",
                    "er:npc:903100600", "er:npc:160000", "er:place:11100",
                ),
            ),
            Chapter(
                "身上沾了污物时用肥皂", "Cleaning Off Grime with Soap",
                "流浪战士的制作笔记【１７】用２份稠液蘑菇做１块肥皂。它能洗掉身上的脏污，稍微压低中毒量表。已经中毒就用中毒苔药或解毒祷告。",
                "Nomadic Warrior’s Cookbook [17] turns 2 Melted Mushrooms into Soap. Wash off grime and "
                "reduce poison buildup slightly. If poison has already set in, use Neutralizing Boluses "
                "or a curing incantation.",
                ("er:goods:2120", "er:goods:9310", "er:goods:20761"),
            ),
            Chapter(
                "没带解毒药时用圣印记", "Incantations for Poison and Rot",
                "在赐福留１格，装备圣印记。信仰１０可用「疗愈毒性」解毒。信仰１２可用「火焰的疗愈啊」同时处理毒和腐败，需１４点专注值，自己也会被轻微灼伤。",
                "Memorize one spell at a grace and equip a seal. Cure Poison needs 10 Faith. At 12 Faith, "
                "Flame, Cleanse Me treats both poison and scarlet rot for 14 FP and slightly burns the caster.",
                ("er:goods:6440", "er:goods:6040", "er:weapon:34000000", "er:goods:9101"),
            ),
            Chapter(
                "替同伴解毒，或给自己降低累积", "Helping Allies and Reducing Buildup",
                "信仰１２可用王之疗愈给自己和附近同伴解毒，并降低中毒、出血和催眠累积。"
                "自己要减轻出血和冻伤累积，信仰９可用野兽健壮。要压低死亡量表，圣律疗愈需要智力和信仰各１１。",
                "At 12 Faith, Lord’s Aid cures poison and lowers poison, bleed and sleep buildup for you "
                "and nearby allies. Bestial Constitution needs 9 Faith for bleed and frostbite buildup. "
                "Order Healing needs 11 Intelligence and 11 Faith for death blight buildup.",
                ("er:goods:6441", "er:goods:6850", "er:goods:6780"),
            ),
            Chapter(
                "进毒沼看免疫力，防出血和冻伤看健壮度", "Immunity and Robustness",
                "常遇到毒或猩红腐败，戴免疫角饰品，调香师盾也能增加免疫力。防出血或冻伤换健壮角饰品。"
                "这两种角饰品都有＋１和＋２可选。",
                "For poison and scarlet rot, raise immunity with an Immunizing Horn Charm or Perfumer’s Shield. "
                "For bleed and frostbite, raise robustness with a Stalwart Horn Charm. Both charms come "
                "in +1 and +2 versions.",
                (
                    "er:accessory:1170", "er:accessory:1171", "er:accessory:7050", "er:weapon:30010000",
                    "er:accessory:1160", "er:accessory:1161", "er:accessory:7040",
                ),
            ),
            Chapter(
                "理智度防催眠和发狂，抗死度防死亡", "Focus and Vitality",
                "催眠或发狂量表涨得快，用理智角饰品提高理智度。常遇到死亡累积，用死王子的脓疮提高抗死度，恶性脓疮提升更多。",
                "Equip a Clarifying Horn Charm to raise focus against sleep and madness. For death blight, "
                "the Prince of Death’s Pustule raises vitality and the Prince of Death’s Cyst raises it further.",
                (
                    "er:accessory:1180", "er:accessory:1181", "er:accessory:7060",
                    "er:accessory:1190", "er:accessory:1191",
                ),
            ),
            Chapter(
                "同时应对多种异常", "Preparing for Several Status Effects",
                "只空出一个护符位时，斑斓项链能兼顾免疫力、健壮度和理智度。把斑斓硬露滴调进灵药，喝下可解除异常并暂时提高抵抗力。"
                "若还急需补血，玛莉卡的赐福能回满血并解除异常。",
                "The Mottled Necklace raises immunity, robustness and focus in one talisman slot. "
                "Mix Speckled Hardtear into your Physick to clear ailments and temporarily raise resistance. "
                "Blessing of Marika also cures ailments and restores all HP.",
                (
                    "er:accessory:1200", "er:accessory:1201", "er:accessory:7080",
                    "er:goods:11006", "er:goods:250", "er:goods:9115", "er:goods:2000900",
                ),
            ),
        ),
    ),
)
