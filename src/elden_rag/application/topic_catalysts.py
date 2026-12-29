"""Choosing a catalyst for sorceries or incantations in the original game."""

from .topic_collection_model import Chapter, Collection


_SMITHING_STONES = (
    "er:goods:10100", "er:goods:10101", "er:goods:10102", "er:goods:10103", "er:goods:10104", "er:goods:10105",
    "er:goods:10106", "er:goods:10107", "er:goods:10140",
)

_SOMBER_STONES = (
    "er:goods:10160", "er:goods:10161", "er:goods:10162", "er:goods:10163", "er:goods:10164", "er:goods:10165",
    "er:goods:10166", "er:goods:10167", "er:goods:10200", "er:goods:10168",
)


CATALYSTS: tuple[Collection, ...] = (
    Collection(
        "sorcery-staves", "法杖与魔法加成", "Staves and Sorcery Scaling",
        "先看常用魔法要多少智力，再看哪根杖能强化它。卡利亚迅剑只要智力 14，能强化它的卡利亚辉石杖却要智力 24。还差几点时，先用手边的杖就能练习。",
        "Check your spell's requirements before choosing a staff to boost it. Carian Slicer takes 14 "
        "Intelligence, while the Carian Glintstone Staff that boosts it needs 24. You can start practicing "
        "with another staff.",
        (
            Chapter(
                "智力 10 可用辉石杖或亚人女王杖", "Glintstone Staff or Demi-Human Queen's Staff",
                "力气 6、智力 10 就能拿这两根杖，也刚好能用 7 点专注值施展辉石魔砾。囚犯开局有辉石杖和智力 14 的魔法辉剑，花 12 点专注值就能让辉剑稍后飞向敌人。这两根杖都自带「无战技」，左手拿杖时可直接用右手武器的战技。",
                "Both staves need 6 Strength and 10 Intelligence, enough for Glintstone Pebble at 7 FP. "
                "Prisoners start with a Glintstone Staff and Magic Glintblade. At 14 Intelligence, spend 12 "
                "FP to set up a delayed shot. Both staves have No Skill, leaving your right-hand weapon "
                "skill available when you hold one in your left.",
                (
                    "er:weapon:33000000", "er:weapon:33060000", "er:class:3008", "er:goods:4000",
                    "er:goods:4390", "er:skill:10",
                ),
            ),
            Chapter(
                "用观星杖起步，何时能换学院辉石杖", "Starting with the Astrologer's Staff",
                "观星者自带观星杖和辉石弯弧。杖要力气 7、智力 16，弯弧只需智力 13，每发 9 点专注值。换学院辉石杖要力气 6、智力 28。托普斯回到魔法学院后，可到校舍内的教室附近找杖。",
                "Astrologers start with the Astrologer's Staff and Glintstone Arc. The staff takes 7 "
                "Strength and 16 Intelligence. The arc needs 13 Intelligence and 9 FP. The Academy "
                "Glintstone Staff needs 6 Strength and 28 Intelligence. Look near the Schoolhouse Classroom "
                "after Thops returns to the academy.",
                (
                    "er:weapon:33130000", "er:class:3004", "er:goods:4070", "er:weapon:33200000",
                    "er:npc:133300", "er:place:140003",
                ),
            ),
            Chapter(
                "卡利亚魔法剑用重攻击施法", "Casting with the Carian Sorcery Sword",
                "想把刺剑和施法放在同一只手，去恩希斯城关卡一带找卡利亚魔法剑。它要力气 10、灵巧 19、智力 16。记忆辉石迅魔砾后，重攻击能花 5 点专注值发射，按战技键则是贯穿。",
                "Look near Castle Ensis Checkpoint for a thrusting sword that also casts sorceries. It needs "
                "10 Strength, 19 Dexterity and 16 Intelligence. Memorize Swift Glintstone Shard and use a "
                "strong attack to cast it for 5 FP. The skill button triggers Impaling Thrust.",
                ("er:weapon:2530000", "er:goods:4010", "er:skill:101", "er:place:682000"),
            ),
            Chapter(
                "要让辉剑自动出击，选卡利亚辉剑杖", "Carian Glintblade Staff for Phalanxes",
                "这根杖强化辉剑魔法，要求力气 6、灵巧 12、智力 22。魔法辉剑在智力 14 就能用，换杖可以晚些。到 22 时可记忆辉剑圆阵，花 18 点专注值让一圈辉剑迎击靠近的敌人。",
                "This staff boosts glintblade sorceries and needs 6 Strength, 12 Dexterity and 22 "
                "Intelligence. You can already cast Magic Glintblade at 14 Intelligence. At 22, try "
                "Glintblade Phalanx for 18 FP to have blades launch at approaching foes.",
                ("er:weapon:33170000", "er:goods:4300"),
            ),
            Chapter(
                "要亲手挥剑，选卡利亚辉石杖", "Carian Glintstone Staff for Sword Sorceries",
                "在卡利亚书斋入口附近找这根杖。力气 6、灵巧 8、智力 24 就能用它强化卡利亚剑魔法。近身连斩用卡利亚迅剑，智力 14、每次 4 点专注值。要横扫更大范围，可用智力 24、消耗 12 点的卡利亚大剑。",
                "Look near the Carian Study Hall entrance. This staff boosts Carian sword sorceries at 6 "
                "Strength, 8 Dexterity and 24 Intelligence. Use Carian Slicer for quick cuts at 14 "
                "Intelligence and 4 FP each, or Carian Greatsword for a wider sweep at 24 Intelligence and "
                "12 FP.",
                ("er:weapon:33210000", "er:place:341100", "er:goods:4440", "er:goods:4430"),
            ),
            Chapter(
                "一份王室卷轴能学两种剑法", "Two Sorceries from the Royal House Scroll",
                "把王室卷轴交给结缘教堂的米利耶，可花 1500 卢恩学卡利亚迅剑，花 2500 卢恩学辉剑圆阵。想先试手感，两道都能用普通辉石杖施展，分别达到魔法的智力要求即可。",
                "Give the Royal House Scroll to Miriel at the Church of Vows. Carian Slicer costs 1,500 "
                "runes and Glintblade Phalanx costs 2,500. Try both with a plain Glintstone Staff once you "
                "meet each spell's Intelligence requirement.",
                ("er:goods:8851", "er:npc:133000", "er:place:620039"),
            ),
            Chapter(
                "陨石杖强化重力魔法，自己不能强化", "Meteorite Staff for Gravity Sorceries",
                "力气 6、智力 18 就能拿陨石杖，正好配同样要智力 18 的岩石球。花 18 点专注值掷出岩石，或用 12 点放重力球把敌人拉近。陨石杖不能升级，锻造石留给别的武器。",
                "At 6 Strength and 18 Intelligence the Meteorite Staff is ready for Rock Sling, which also "
                "takes 18 Intelligence. Spend 18 FP to hurl rocks, or 12 FP on Gravity Well to pull a foe "
                "closer. The staff cannot be upgraded, so save your stones.",
                ("er:weapon:33250000", "er:goods:4710", "er:goods:4720"),
            ),
            Chapter(
                "挖石杖配爆碎岩盘和爆破岩盘", "Digger's Staff for Stonedigger Sorceries",
                "挖石杖是敌人掉落的法杖，力气 8、智力 12 就能拿。它强化挖石魔法。智力到 15 才能花 10 点专注值用爆碎岩盘，到 21 可用爆破岩盘，起手要 22 点，持续施法还会再消耗。",
                "The Digger's Staff drops from enemies and boosts stonedigger sorceries. It takes 8 Strength "
                "and 12 Intelligence. Shatter Earth needs 15 Intelligence and 10 FP. Rock Blaster needs 21 "
                "Intelligence and 22 FP to start, with further FP spent while you hold it.",
                ("er:weapon:33120000", "er:goods:4100", "er:goods:4110"),
            ),
            Chapter(
                "丧失杖配黑夜魔砾和黑夜彗星", "Staff of Loss for Night Shard and Night Comet",
                "从瑟利亚镇楼梯下方一带找丧失杖。它偏重隐形魔法，要力气 6、灵巧 12、智力 14。智力到 18 可用黑夜魔砾接招，消耗 7 点专注值。到 38 再试能蓄力的黑夜彗星，每发 21 点。",
                "Look around Sellia Under-Stair for this staff, which favors invisibility sorceries. It "
                "needs 6 Strength, 12 Dexterity and 14 Intelligence. At 18 Intelligence, follow up with "
                "Night Shard for 7 FP. At 38, switch to the chargeable Night Comet for 21 FP per cast.",
                ("er:weapon:33280000", "er:goods:4610", "er:goods:4620", "er:place:640017"),
            ),
            Chapter(
                "结晶杖和腐败结晶杖怎样选", "Crystal Staff or Rotten Crystal Staff",
                "两根都要力气 8、智力 48，都强化结晶人魔法。结晶杖可在学院结晶洞窟一带找，腐败结晶杖靠敌人掉落。智力 38 就能用别的杖放爆散结晶，消耗 21 点专注值。腐败结晶杖上的腐败积累不能算进这道魔法。",
                "Both staves boost Crystalian sorceries and require 8 Strength and 48 Intelligence. Look "
                "around Academy Crystal Cave for the Crystal Staff. The rotten version drops from enemies. "
                "Shattering Crystal needs just 38 Intelligence and 21 FP with another staff. The rotten "
                "staff's scarlet rot buildup belongs to the weapon.",
                ("er:weapon:33040000", "er:weapon:33270000", "er:goods:4500", "er:place:31060"),
            ),
            Chapter(
                "智力 52 时选咏唱速度还是威力", "Casting Speed or Power at 52 Intelligence",
                "力气 10、智力 52 就能拿亚兹勒的辉石杖或卢瑟特的辉石杖。前者缩短咏唱，去魔法学院的杜鹃教堂一带找。后者提高魔法威力，去瑟利亚椅子庙一带找。两根都会多耗专注值，原本花 24 点的帚星要多留余量。",
                "Both staves take 10 Strength and 52 Intelligence. Look near the Church of the Cuckoo at the "
                "academy for Azur's Glintstone Staff to cast faster, or near the Chair-Crypt of Sellia for "
                "Lusat's Glintstone Staff to hit harder. Both raise FP costs. Allow more than Comet's usual "
                "24 FP.",
                (
                    "er:weapon:33230000", "er:weapon:33240000", "er:goods:4021", "er:place:140002",
                    "er:place:640008",
                ),
            ),
            Chapter(
                "卡利亚权杖能拿了，满月还要多少智力", "Equipping the Carian Regal Scepter Before Casting a Moon",
                "卡利亚权杖能强化满月魔法，自带战技「转啊转」。拿杖要力气 8、灵巧 10、智力 60。再补 8 点智力能用菈妮的暗月，补 10 点能用蕾娜菈的满月。两道各占两格，分别要 57 和 47 点专注值。",
                "The Carian Regal Scepter boosts full moon sorceries and has Spinning Weapon. It takes 8 "
                "Strength, 10 Dexterity and 60 Intelligence. Add 8 Intelligence for Ranni's Dark Moon or 10 "
                "for Rennala's Full Moon. Each needs two slots, with costs of 57 and 47 FP respectively.",
                ("er:weapon:33090000", "er:skill:120", "er:goods:4361", "er:goods:4360"),
            ),
            Chapter(
                "满月女王的追忆先换哪一件", "Trading the Full Moon Queen's Remembrance",
                "在魔法学院雷亚卢卡利亚击败蕾娜菈，拿满月女王的追忆去找「解指」恩雅。已有暗月，想为它换杖，可以选卡利亚权杖。已有合用的杖，想学蕾娜菈的满月，就把这份追忆换成魔法。",
                "Defeat Rennala at Raya Lucaria Academy and take the Full Moon Queen's remembrance to Finger "
                "Reader Enia. Choose the scepter to support a Dark Moon you already know, or trade for "
                "Rennala's Full Moon if you have a staff you like.",
                ("er:goods:2959", "er:npc:120000", "er:npc:110200", "er:place:14000"),
            ),
            Chapter(
                "格密尔辉石杖提高熔岩魔法威力", "Gelmir Glintstone Staff for Magma",
                "格密尔辉石杖由敌人掉落，要力气 6、智力和信仰各 14，魔法威力受智力与信仰影响。熔岩球只需信仰 10，智力却要 19，每发 16 点专注值。如果只有信仰 10，先用普通辉石杖也能放熔岩球。",
                "This enemy drop boosts magma sorceries and scales with Intelligence and Faith. It needs 6 "
                "Strength, 14 Intelligence and 14 Faith. Magma Shot costs 16 FP and takes 19 Intelligence "
                "but just 10 Faith. With those stats and 6 Strength, a Glintstone Staff will do until you "
                "reach 14 Faith.",
                ("er:weapon:33050000", "er:goods:4800"),
            ),
            Chapter(
                "死王子杖看智力和信仰", "Prince of Death's Staff for Death Sorceries",
                "想强化死亡魔法，到深根底层的无名永恒之城一带找死王子杖。它要力气 6、智力和信仰各 18，两项都能提高魔法威力。召唤怨魂只要智力 16、信仰 14，消耗 12 点专注值。古老死亡怨魂则要智力 34、信仰 24，消耗 21 点。",
                "Look near the Nameless Eternal City in Deeproot Depths. This staff boosts death sorceries "
                "and needs 6 Strength plus 18 Intelligence and Faith. Both stats contribute to spell power. "
                "Rancorcall takes 16 Intelligence, 14 Faith and 12 FP. Ancient Death Rancor takes 34 "
                "Intelligence, 24 Faith and 21 FP.",
                ("er:weapon:33180000", "er:goods:5000", "er:goods:5001", "er:place:120304"),
            ),
            Chapter(
                "罪人杖用信仰施展荆棘魔法", "Staff of the Guilty for Faith and Thorns",
                "罪人杖由敌人掉落，要力气 8、信仰 12，靠信仰提高魔法威力，尤其适合荆棘魔法。信仰 21 时花 9 点专注值用责罚荆棘追打敌人，24 时花 6 点用罪恶荆棘扫向四周。两道都会伤到自己。",
                "This enemy drop needs 8 Strength and 12 Faith. It scales with Faith and boosts thorn "
                "sorceries. At 21 Faith, spend 9 FP to send Briars of Punishment after a foe. At 24, spend 6 "
                "FP for Briars of Sin around you. Both also cost you HP.",
                ("er:weapon:33260000", "er:goods:4910", "er:goods:4900"),
            ),
            Chapter(
                "白金杖能用感应提高魔法威力", "Albinauric Staff for Arcane Casters",
                "力气 6、智力 10、感应 12 能用白金杖。想把感应用在魔法上，可以试神谕泡泡，需智力 19、感应 15，消耗 12 点专注值。神谕大泡泡要智力 25、感应 18，消耗 16 点。",
                "The Albinauric Staff scales with Arcane and needs 6 Strength, 10 Intelligence and 12 "
                "Arcane. Try Oracle Bubbles at 19 Intelligence, 15 Arcane and 12 FP. Great Oracular Bubble "
                "takes 25 Intelligence, 18 Arcane and 16 FP.",
                ("er:weapon:33190000", "er:goods:5100", "er:goods:5110"),
            ),
            Chapter(
                "强化指头魔法，找尤弥尔的母亲杖", "Maternal Staff for Finger Sorceries",
                "母亲杖要力气 7、智力和感应各 21，能强化指头魔法。辉石指爪只需智力 18、专注值 10，可先用别的杖施展。辉石繁指爪要智力 32、专注值 23。在尤弥尔支线后段，回玛努斯·美特大教堂击败「指头之母」尤弥尔可得母亲杖。",
                "The Maternal Staff boosts finger sorceries at 7 Strength, 21 Intelligence and 21 Arcane. "
                "Try Glintstone Nail earlier with another staff at 18 Intelligence and 10 FP. Glintstone "
                "Nails takes 32 Intelligence and 23 FP. Late in Ymir's quest, defeat Count Ymir, Mother of "
                "Fingers at the Cathedral of Manus Metyr for the staff.",
                (
                    "er:weapon:33520000", "er:goods:2004500", "er:goods:2004510", "er:npc:900000606",
                    "er:place:690006",
                ),
            ),
            Chapter(
                "用梅蒂尔的追忆换无上远方杖", "Staff of the Great Beyond for Both Spell Types",
                "击败「指头之母」梅蒂尔后，指头之母的追忆可换无上远方杖或凝望指头。装备这根杖要力气 7、智力和信仰各 25。留两格记忆，就能用同一根杖放魔法「灵魂光环」和祷告「光环」，分别消耗 14 和 3 点专注值。",
                "After defeating Metyr, Mother of Fingers, trade her remembrance for the Staff of the Great "
                "Beyond or Gazing Finger. With 7 Strength, 25 Intelligence and 25 Faith, the staff casts "
                "both Rings of Spectral Light, a 14 FP sorcery, and Discus of Light, a 3 FP incantation. Set "
                "aside two slots for the pair.",
                (
                    "er:weapon:33510000", "er:npc:905200000", "er:goods:2002909", "er:weapon:23520000",
                    "er:goods:2005000", "er:goods:6700",
                ),
            ),
            Chapter(
                "差的是智力、灵巧还是感应", "Meeting a Staff's Secondary Requirements",
                "从卡利亚辉石杖换成辉剑杖，智力门槛降了，灵巧却从 8 升到 12。补灵巧可选义手剑士的传说，补智力可选观星少女的传说。想换母亲杖，大祭司帽子能同时补智力和感应。",
                "Switching from the Carian Glintstone Staff to the Glintblade Staff lowers the Intelligence "
                "requirement but raises Dexterity from 8 to 12. Try Prosthesis-Wearer Heirloom for Dexterity "
                "or Stargazer Heirloom for Intelligence. High Priest Hat helps with both Intelligence and "
                "Arcane for the Maternal Staff.",
                ("er:accessory:1070", "er:accessory:1080", "er:protector:5060000"),
            ),
            Chapter(
                "想省专注值还是缩短咏唱", "Managing FP and Casting Time",
                "在赐福记忆魔法后，先用常用的杖试一发。辉石粪金龟能减少施法消耗，但会增加承伤。源辉石刀也能省专注值，代价是血量上限下降。若只想出手更快，可以保留原杖，戴拉达冈的肖像。",
                "Memorize a sorcery at a site of grace and try a cast with your usual staff. Glintstone "
                "Scarab saves FP but increases damage taken. Primal Glintstone Blade cuts casting costs at "
                "the expense of maximum HP. For faster casting, try Radagon Icon with your current staff.",
                ("er:goods:9101", "er:protector:1902000", "er:accessory:3080", "er:accessory:3070"),
            ),
            Chapter(
                "普通锻造石能把哪些杖升到 +25", "Which Staves Take Regular Stones to +25",
                "辉石杖、亚人女王杖、观星杖、学院辉石杖、卡利亚辉剑杖、卡利亚辉石杖、挖石杖、丧失杖、格密尔辉石杖、死王子杖、罪人杖、白金杖、母亲杖和卡利亚魔法剑都用普通锻造石。【１】至【８】每档管三级，到 +24 后用古龙岩锻造石升到 +25。",
                "Use regular stones for the Glintstone, Demi-Human Queen's, Astrologer's, Academy, Carian "
                "Glintblade, Carian Glintstone, Digger's, Loss, Gelmir, Prince of Death's, Guilty, "
                "Albinauric and Maternal staves, plus the Carian Sorcery Sword. Grades [1] to [8] cover "
                "three levels each. Finish with an Ancient Dragon Smithing Stone for +25.",
                _SMITHING_STONES,
            ),
            Chapter(
                "六根法杖用失色锻造石", "Six Staves That Take Somber Stones",
                "卡利亚权杖、结晶杖、腐败结晶杖、亚兹勒的辉石杖、卢瑟特的辉石杖和无上远方杖都用失色锻造石。从 +1 到 +9 按等级找同编号的石头，最后用古龙岩失色锻造石升到 +10。",
                "The Carian Regal Scepter, both crystal staves, Azur's and Lusat's glintstone staves and the "
                "Staff of the Great Beyond take Somber Smithing Stones. Match each level from +1 to +9 to "
                "its stone number. Finish with a Somber Ancient Dragon Smithing Stone for +10.",
                _SOMBER_STONES,
            ),
        ),
    ),
    Collection(
        "sacred-seals", "圣印记与祷告加成", "Sacred Seals and Incantation Scaling",
        "力气 4、信仰 10，指头圣印记和爪痕圣印记都拿得起。常用兽石就选爪痕圣印记。想改用雷电枪或龙焰，再看哪一枚印记能加强这类祷告，要补多少信仰或感应。",
        "At 4 Strength and 10 Faith you can use both the Finger Seal and the Clawmark Seal. Pick Clawmark "
        "for Bestial Sling. To switch to Lightning Spear or Dragonfire, check which seal supports the spell "
        "and how much Faith or Arcane you need.",
        (
            Chapter(
                "预言家和密使的指头圣印记", "Finger Seal for Prophets and Confessors",
                "力气 4、信仰 10 就能用指头圣印记。预言家开局带它和恢复、燃火，密使则带它和紧急恢复、刺客步法。其他出身可以在圆桌厅堂向孪生老妪买一枚，花 800 卢恩。",
                "The Finger Seal needs 4 Strength and 10 Faith. Prophets start with it, Heal and Catch "
                "Flame. Confessors get it with Urgent Heal and Assassin's Approach. Other classes can buy "
                "the seal from the Twin Maiden Husks at Roundtable Hold for 800 runes.",
                (
                    "er:weapon:34000000", "er:class:3005", "er:class:3006", "er:goods:6421", "er:goods:6000",
                    "er:goods:6420", "er:goods:6510", "er:npc:160000", "er:place:11100",
                ),
            ),
            Chapter(
                "左手拿印记，右手保留战技", "Using a Seal with a Right-Hand Weapon",
                "这十二枚圣印记都自带「无战技」。左手拿印记，右手拿能附魔的武器，可以照常发动武器战技。信仰 15 时用 27 点专注值放雷武器，信仰 17 时也可用 15 点专注值放黑焰刀刃。",
                "All twelve seals have No Skill. Keep a seal in your left hand and a buffable weapon in your "
                "right to use its skill. Cast Electrify Armament for 27 FP at 15 Faith, or Black Flame Blade "
                "for 15 FP at 17 Faith.",
                ("er:skill:10", "er:goods:6960", "er:goods:6250"),
            ),
            Chapter(
                "力气高，试试爪痕圣印记", "Clawmark Seal for Strength Builds",
                "爪痕圣印记也要力气 4、信仰 10，能靠力气提高祷告威力，还能强化野兽祷告。刚够拿印记时就能用 7 点专注值打出兽石，或花 10 点放兽爪。兽爪本身只要信仰 8。",
                "The Clawmark Seal has the same requirements as the Finger Seal. It scales with Strength and "
                "boosts bestial incantations. With 10 Faith you can throw Bestial Sling for 7 FP or cast "
                "Beast Claw for 10 FP. The claw spell itself takes just 8 Faith.",
                ("er:weapon:34040000", "er:goods:6800", "er:goods:6820"),
            ),
            Chapter(
                "第一份死根交给谁", "Who Takes Your First Deathroot",
                "把第一份死根交给野兽神殿的「野兽祭司」古兰格，可得爪痕圣印记和野兽眼眸。想继续找死根，留意眼眸靠近死根时的提示。",
                "Give your first Deathroot to Gurranq, Beast Clergyman at Bestial Sanctum for the Clawmark "
                "Seal and Beast Eye. Watch for the eye's cue when another Deathroot is nearby.",
                ("er:goods:2090", "er:npc:120200", "er:place:640025", "er:goods:8979"),
            ),
            Chapter(
                "癫火圣印记没有能力门槛", "Frenzied Flame Seal Without Stat Requirements",
                "信仰只有 8 时，已经拿到癫火圣印记就能施展紧急恢复或兽爪。这枚印记能靠力气、灵巧、智力和信仰提高祷告威力，也能强化癫火祷告。想拿到它，可沿海妲的支线查到弃置恶兆的地底和癫火封印。",
                "With 8 Faith you can cast Urgent Heal or Beast Claw if you already have the Frenzied Flame "
                "Seal. It scales with Strength, Dexterity, Intelligence and Faith and boosts frenzied flame "
                "incantations. Follow Hyetta's quest to the Frenzied Flame Proscription in the Subterranean "
                "Shunning-Grounds.",
                ("er:weapon:34090000", "er:npc:131010", "er:place:35000", "er:place:350004"),
            ),
            Chapter(
                "放癫火时留意自己的发狂量表", "Watch Your Madness Buildup",
                "癫火圣印记没有能力要求，祷告仍要看信仰。癫火要信仰 16、专注值 16，会让自己也累积发狂。要蓄力打远处的敌人，划空癫火需信仰 22、专注值 24。",
                "The seal has no stat requirements, but the spells do. The Flame of Frenzy needs 16 Faith "
                "and 16 FP and builds up madness in the caster too. For a charged shot at a distant foe, "
                "Frenzied Burst needs 22 Faith and 24 FP.",
                ("er:goods:7310", "er:goods:7320"),
            ),
            Chapter(
                "碎石圣印记配雷电枪", "Gravel Stone Seal for Dragon Cult Lightning",
                "王城罗德尔有敌人会掉落碎石圣印记。它要力气 4、信仰 18，强化王城古龙信仰的祷告。信仰 17 时就能先用指头圣印记放雷电枪，消耗 18 点专注值。到 26 可用 36 点发动古龙雷击。",
                "Enemies in Leyndell can drop the Gravel Stone Seal. It boosts dragon cult incantations and "
                "needs 4 Strength and 18 Faith. Try Lightning Spear with the Finger Seal at 17 Faith for 18 "
                "FP. At 26 Faith, Ancient Dragons' Lightning Strike costs 36 FP.",
                ("er:weapon:34030000", "er:goods:6900", "er:goods:6910", "er:place:11000"),
            ),
            Chapter(
                "龙飨印记配龙焰和龙爪", "Dragon Communion Seal for Breath and Claws",
                "宁姆格福有敌人会掉落龙飨印记。它要信仰和感应各 10，能靠感应提高祷告威力，还能强化龙飨祷告。龙焰要信仰 15、感应 12，起手消耗 28 点专注值，延长吐息还要多花。龙爪则要信仰 17、感应 13，出爪用 24 点。",
                "This seal boosts dragon communion incantations, scales with Arcane and needs 10 Faith and "
                "10 Arcane. Look for an enemy drop in Limgrave. Dragonfire takes 15 Faith, 12 Arcane and 28 "
                "FP to start, with extra FP for a longer breath. Dragonclaw takes 17 Faith, 13 Arcane and 24 "
                "FP to cast.",
                ("er:weapon:34080000", "er:goods:7000", "er:goods:7060", "er:place:61000"),
            ),
            Chapter(
                "狩猎神祇圣印记强化黑焰", "Godslayer's Seal for Black Flame",
                "在史东薇尔城的城墙塔一带找狩猎神祇圣印记和神皮祷告书。黑焰只要信仰 20，每次花 18 点专注值。到力气 4、信仰 27，可换这枚印记强化狩猎神祇的祷告。再加 1 点信仰，就能花 21 点放横扫黑焰。",
                "Look around Rampart Tower in Stormveil Castle for the Godslayer's Seal and Godskin "
                "Prayerbook. Black Flame costs 18 FP at 20 Faith. At 4 Strength and 27 Faith, switch to this "
                "seal to boost godslayer incantations. One more point of Faith opens up Scouring Black Flame "
                "for 21 FP.",
                (
                    "er:weapon:34010000", "er:goods:6210", "er:goods:6230", "er:goods:8857", "er:place:10000",
                    "er:place:100005",
                ),
            ),
            Chapter(
                "巨人圣印记强化巨人火焰", "Giant's Seal for Giantsflame",
                "去巨人山顶的巨人战争的英雄墓地找巨人圣印记。印记要力气 4、信仰 14。想放「感受巨人火焰吧」，还得把信仰提到 30，留两格记忆和 30 点专注值。想在身边升起火柱，可用信仰 27、占一格的「火焰啊，吞噬一切！」。",
                "Look for the Giant's Seal in Giant-Conquering Hero's Grave in the Mountaintops of the "
                "Giants. The seal needs 4 Strength and 14 Faith. Giantsflame Take Thee needs 30 Faith, two "
                "slots and 30 FP. Burn, O Flame! raises pillars around you at 27 Faith and takes one slot.",
                ("er:weapon:34020000", "er:goods:6100", "er:goods:6120", "er:place:30170", "er:place:65000"),
            ),
            Chapter(
                "火焰骑士圣印记强化梅瑟莫之火", "Fire Knight's Seal for Messmer's Flame",
                "火焰骑士圣印记要力气 8、信仰 23，可在幽影城教区的沉水礼拜堂一带找。火焰蛇在信仰 16 就能用，消耗 11 点专注值，可先带指头圣印记去保藏库阁楼附近找这道祷告。梅瑟莫的火球要信仰 60、专注值 31，占两格。",
                "Look near Sunken Chapel in the Shadow Keep Church District. The seal needs 8 Strength and "
                "23 Faith. With 16 Faith and a Finger Seal, try Fire Serpent from around the Storehouse Loft "
                "for 11 FP. Messmer's Orb needs 60 Faith, 31 FP and two slots.",
                (
                    "er:weapon:34510000", "er:goods:2007800", "er:goods:2007820", "er:place:21001",
                    "er:place:210007", "er:place:210107",
                ),
            ),
            Chapter(
                "雷电枪、黑焰和巨人火焰去哪里学", "Prayerbooks for Lightning and Fire",
                "把祷告书交给结缘教堂的「结缘牧师」米利耶，再用卢恩学祷告。龙信仰祷告书对应雷电枪，学费 6000。神皮祷告书对应黑焰，学费 7500。巨人祷告书对应「感受巨人火焰吧」，学费 13000。",
                "Give prayerbooks to Miriel, Pastor of Vows at the Church of Vows, then pay to learn each "
                "spell. The Dragon Cult Prayerbook unlocks Lightning Spear for 6,000 runes, the Godskin "
                "Prayerbook unlocks Black Flame for 7,500, and the Giant's Prayerbook unlocks Giantsflame "
                "Take Thee for 13,000.",
                ("er:goods:8864", "er:goods:8856", "er:npc:133000", "er:place:620039"),
            ),
            Chapter(
                "黄金律法圣印记要智力和信仰各 17", "Golden Order Seal for Intelligence and Faith",
                "在小黄金树教堂附近找黄金律法圣印记，装备要智力和信仰各 17。它同时受智力和信仰加成，强化黄金律法基本主义祷告。两项刚到 17 就能用 17 点专注值放纠死圣律，对付死诞者。两项到 23 可用化三光环，每次消耗 23 点。",
                "Look near Minor Erdtree Church. The Golden Order Seal scales with Intelligence and Faith "
                "and boosts fundamentalist incantations. At 17 in both stats, spend 17 FP on Litany of "
                "Proper Death against Those Who Live in Death. At 23 in both, Triple Rings of Light costs 23 "
                "FP.",
                ("er:weapon:34060000", "er:place:630002", "er:goods:6750", "er:goods:6701"),
            ),
            Chapter(
                "回归性原理只要求智力，怎样施展", "Casting Law of Regression on Intelligence",
                "回归性原理虽然只要智力 37，仍是祷告，要花 55 点专注值。信仰还不到 17，用不了黄金律法圣印记时，可选已经拿到的癫火圣印记。若有力气 4、信仰 10，用指头圣印记也行。",
                "Law of Regression needs only 37 Intelligence, but it's an incantation and costs 55 FP. "
                "Below the Golden Order Seal's 17 Faith requirement, use a Frenzied Flame Seal if you have "
                "one. With 4 Strength and 10 Faith, a Finger Seal also works.",
                ("er:goods:6730", "er:goods:9101"),
            ),
            Chapter(
                "落叶圣印记配黄金光环", "Dryleaf Seal for Rings of Light",
                "隐者河下游一带的落叶圣印记要力气 8、信仰 27，强化黄金光环祷告。光环本身只要智力和信仰各 13，消耗 3 点专注值。没有加智力的打算，可在信仰 36 时试试石棺大洞一带的相迭光环，消耗 23 点。",
                "Look near Recluses' River Downstream for the Dryleaf Seal. It boosts rings of light at 8 "
                "Strength and 27 Faith. Discus of Light takes 13 Intelligence and Faith and costs 3 FP. To "
                "skip investing in Intelligence, try Multilayered Ring of Light from around Stone Coffin "
                "Fissure at 36 Faith for 23 FP.",
                ("er:weapon:34500000", "er:goods:6700", "er:goods:2006710", "er:place:690018", "er:place:22000"),
            ),
            Chapter(
                "螺旋树圣印记配黄金弯弧", "Spiraltree Seal for Golden Arcs",
                "黄金弯弧和黄金大弯弧属于螺旋祷告，可选力气 8、信仰 17 的螺旋树圣印记。信仰 22 时用 12 点专注值放黄金弯弧，到 34 可花 24 点放黄金大弯弧。想用旋流，到第一塔附近找这道祷告，还得有信仰 48 和两格记忆。",
                "Golden Arcs and Giant Golden Arc are spiral incantations. The Spiraltree Seal boosts them "
                "and needs 8 Strength and 17 Faith. Golden Arcs takes 22 Faith and 12 FP. Giant Golden Arc "
                "takes 34 Faith and 24 FP. Look near First Rise for Spira, which requires 48 Faith and two "
                "slots.",
                (
                    "er:weapon:34520000", "er:goods:2007700", "er:goods:2007710", "er:goods:2007720",
                    "er:place:200103",
                ),
            ),
            Chapter(
                "黄金树圣印记要信仰 40", "Erdtree Seal at 40 Faith",
                "黄金树圣印记重量为零，适合主要提升信仰、经常换祷告的人。可从牢镇教堂一带找起。信仰 38 就能先用指头圣印记放黄金树恩惠，消耗 60 点专注值持续回血。换成黄金树圣印记后，信仰再到 42 才能花 65 点放黄金树恢复。",
                "The weightless Erdtree Seal near Prison Town Church is an option for Faith builds that "
                "switch between incantations. At 38 Faith, use a Finger Seal for Blessing of the Erdtree, "
                "which restores HP over time for 60 FP. The Erdtree Seal needs 40 Faith, and Erdtree Heal "
                "takes 42 Faith and 65 FP.",
                ("er:weapon:34070000", "er:goods:6431", "er:goods:6424", "er:place:160003"),
            ),
            Chapter(
                "想一手放魔法和祷告，换无上远方杖", "One Hand for Sorceries and Incantations",
                "拿指头之母的追忆找「解指」恩雅换无上远方杖。力气 7、智力和信仰各 25 就能拿杖。在赐福留两格，花 16 点专注值用魔法「熔岩球」远攻，花 45 点用祷告「大恢复」治疗自己和身边同伴。切换法术时不用换手里的杖。",
                "Trade the Remembrance of the Mother of Fingers with Finger Reader Enia for the Staff of the "
                "Great Beyond. With 7 Strength, 25 Intelligence and 25 Faith, cast Magma Shot for 16 FP at "
                "range and Great Heal for 45 FP to heal yourself and nearby allies. The pair takes two slots "
                "and you can keep the same staff in hand.",
                ("er:weapon:33510000", "er:goods:2002909", "er:npc:110200", "er:goods:4800", "er:goods:6422"),
            ),
            Chapter(
                "要提高祷告威力，还是多放几次", "Power or More Casts",
                "想加强攻击祷告，可以选信徒的立誓布或群聚信徒的立誓布。想省专注值，祷告粪金龟会让自己受到更多伤害，源辉石刀会降低血量上限。若只想补回专注值，可戴恩惠蓝露滴护符慢慢恢复。",
                "For stronger offensive incantations, try Faithful's Canvas Talisman or Flock's Canvas "
                "Talisman. To save FP, Incantation Scarab increases damage taken and Primal Glintstone Blade "
                "lowers maximum HP. Blessed Blue Dew Talisman gradually restores FP instead.",
                (
                    "er:accessory:3040", "er:accessory:3050", "er:protector:1901000", "er:accessory:3080",
                    "er:accessory:8000",
                ),
            ),
            Chapter(
                "八枚圣印记用普通锻造石", "Eight Seals That Take Regular Smithing Stones",
                "指头、爪痕、碎石、狩猎神祇、巨人、火焰骑士、落叶和螺旋树圣印记都重 1.5，都能升到 +25。普通锻造石【１】到【８】每档覆盖三级，升到 +24 后换古龙岩锻造石。",
                "The Finger, Clawmark, Gravel Stone, Godslayer's, Giant's, Fire Knight's, Dryleaf and "
                "Spiraltree seals each weigh 1.5. Smithing Stones [1] through [8] each cover three levels up "
                "to +24. Use an Ancient Dragon Smithing Stone for +25.",
                _SMITHING_STONES,
            ),
            Chapter(
                "四枚零重量印记用失色锻造石", "Four Weightless Seals That Take Somber Stones",
                "黄金树圣印记、黄金律法圣印记、龙飨印记和癫火圣印记都不增加装备重量。它们和无上远方杖都用失色锻造石，【１】至【９】各升一级，再用古龙岩失色锻造石升到 +10。无上远方杖另有 2.5 的重量。",
                "The Erdtree, Golden Order, Dragon Communion and Frenzied Flame seals weigh nothing. They "
                "use the same stones as the Staff of the Great Beyond, which weighs 2.5. Somber Smithing "
                "Stones [1] through [9] each cover one level. A Somber Ancient Dragon Smithing Stone takes "
                "you to +10.",
                _SOMBER_STONES,
            ),
        ),
    ),
)
