"""Bestial incantations, glintstone sorceries and the magic of the Crystalians."""

from .topic_collection_model import Chapter, Collection


_SMITHING_STONES = (
    "er:goods:10100", "er:goods:10101", "er:goods:10102", "er:goods:10103", "er:goods:10104", "er:goods:10105",
    "er:goods:10106", "er:goods:10107", "er:goods:10140",
)

_SOMBER_STONES = (
    "er:goods:10160", "er:goods:10161", "er:goods:10162", "er:goods:10163", "er:goods:10164", "er:goods:10165",
    "er:goods:10166", "er:goods:10167", "er:goods:10200", "er:goods:10168",
)


SPELLCRAFT: tuple[Collection, ...] = (
    Collection(
        "bestial-incantations", "野兽祷告与死根", "Bestial Incantations and Deathroot",
        "用兽石接在其他动作后，拉开距离再投古兰格的岩石。近身可用兽爪撕开地面，遇到包围再换古兰格的兽爪。",
        "Follow a move with Bestial Sling or throw a boulder from farther away. Cast Beast Claw up close "
        "and switch to Gurranq's Beast Claw when surrounded.",
        (
            Chapter(
                "爪痕圣印记与五指剑", "Clawmark Seal and Cinquedea",
                "爪痕圣印记要力气 4、信仰 10，能用力气提高祷告威力。另一手可拿力气和灵巧各 10 的五指剑，剑和印记都能增强野兽祷告。施法用印记，五指剑自己的战技是碎步。",
                "The Clawmark Seal needs 4 Strength and 10 Faith and scales with Strength. Cinquedea takes "
                "10 Strength and Dexterity. Both boost bestial incantations. Cast with the seal and use the "
                "dagger for Quickstep.",
                ("er:weapon:34040000", "er:weapon:1110000", "er:skill:800", "er:skill:10"),
            ),
            Chapter(
                "兽石快攻与连续掷岩", "A Quick Sling or Repeated Boulders",
                "信仰 10 时，兽石用 7 点专注值撒出一把碎石，适合接在其他动作后。信仰到 13，可花 15 点专注值向前掷出古兰格的岩石，还能接着投。",
                "At 10 Faith, Bestial Sling scatters stones for 7 FP and follows other actions quickly. At "
                "13 Faith, Stone of Gurranq hurls a boulder ahead for 15 FP and can be cast repeatedly.",
                ("er:goods:6800", "er:goods:6810"),
            ),
            Chapter(
                "兽爪蓄力与向四周出爪", "Charged Claws or a Ring of Claws",
                "兽爪要信仰 8、专注值 10，蓄力能增强威力。古兰格的兽爪改为向四周出击，需要信仰 15、专注值 21。两招各占一格，常蓄力用兽爪可配葛孚雷的肖像。",
                "Beast Claw takes 8 Faith and 10 FP and gains power when charged. Gurranq's Beast Claw "
                "strikes all around you for 21 FP at 15 Faith. Both use one slot. Consider Godfrey Icon for "
                "charged Beast Claw casts.",
                ("er:goods:6820", "er:goods:6830", "er:accessory:3090"),
            ),
            Chapter(
                "野兽活力回血，野兽健壮减轻积累", "Bestial Vitality and Bestial Constitution",
                "野兽活力要信仰 12，消耗 18 点专注值持续回血。出血或冻伤量表快满时，信仰 9 的野兽健壮能用 10 点专注值减轻两种积累。已经冻伤时，可用冻伤苔药治疗。",
                "Bestial Vitality restores HP over time for 18 FP at 12 Faith. Bestial Constitution reduces "
                "blood loss and frost buildup for 10 FP at 9 Faith. Use Thawfrost Boluses if frostbite has "
                "already set in.",
                ("er:goods:6840", "er:goods:6850"),
            ),
            Chapter(
                "出血苔药与冻伤苔药的用料", "Boluses for Blood Loss and Frost",
                "两种苔药每份都用 1 株赫帕草和 1 份洞窟苔藓。出血苔药另加 1 个章鱼卵，冻伤苔药另加 1 个蟹卵，配方分别看流浪战士的第七本和第十六本笔记。",
                "Both boluses start with one Herba and one Cave Moss. Add a Land Octopus Ovary for "
                "Stanching Boluses or a Crab Egg for Thawfrost Boluses. See Nomadic Warrior's Cookbooks [7] "
                "and [16] respectively.",
                (
                    "er:goods:910", "er:goods:920", "er:goods:9305", "er:goods:9329", "er:goods:20690",
                    "er:goods:20840", "er:goods:15140", "er:goods:15130",
                ),
            ),
            Chapter(
                "信仰只有 8 或 9 时怎样施法", "Casting with 8 or 9 Faith",
                "先在赐福记忆祷告。兽爪和野兽健壮的信仰要求都低于爪痕圣印记。可以用没有能力门槛的癫火圣印记，或用双指的传说补足信仰。普通指头圣印记也要力气 4、信仰 10。",
                "Memorize incantations at a site of grace. Beast Claw and Bestial Constitution need less "
                "Faith than the Clawmark Seal. The Frenzied Flame Seal has no attribute requirements. The "
                "Two Fingers Heirloom raises Faith. The Finger Seal takes 4 Strength and 10 Faith.",
                ("er:goods:9101", "er:weapon:34090000", "er:accessory:1090", "er:weapon:34000000"),
            ),
            Chapter(
                "从水唤村带死根去野兽神殿", "From Summonwater Village to Bestial Sanctum",
                "在水唤村击败提比亚的唤声船，拿着死根找「狩猎死亡」Ｄ。循他的指引去盖利德的野兽神殿，把死根交给「野兽祭司」古兰格。想找五指剑，也可从神殿周边查起。",
                "After defeating the Tibia Mariner at Summonwater Village, show Deathroot to D, Hunter of "
                "the Dead. Follow his directions to Bestial Sanctum in Caelid and offer it to Gurranq, "
                "Beast Clergyman. The sanctum is also a starting point for finding Cinquedea.",
                (
                    "er:goods:2090", "er:npc:904950600", "er:place:6100504", "er:npc:131900",
                    "er:place:640025", "er:npc:120200",
                ),
            ),
            Chapter(
                "野兽眼眸与地下墓地", "The Beast Eye and Catacombs",
                "带着野兽眼眸靠近死根时，留意眼眸颤动的提示。在宁姆格福还可去死亡降临的地下墓地找。收集时把眼眸留在身上，交给祭司的是死根。",
                "Watch for the Beast Eye to quiver near Deathroot. Deathtouched Catacombs in Limgrave is "
                "another place to look. Keep the eye and give the roots to the clergyman.",
                ("er:goods:8979", "er:place:30110"),
            ),
            Chapter(
                "对付会复活的死诞者", "Stopping the Dead from Returning",
                "回头找Ｄ学圣律剑刃或纠死圣律。前者要智力和信仰各 13，给右手可附魔的武器加圣属性。后者要两项各 17，能攻击四周。用这两招击败死诞者可阻止复活。",
                "Learn Order's Blade and Litany of Proper Death from D. At 13 Intelligence and Faith, "
                "enchant a compatible right-hand weapon. At 17 in both, attack around you with the litany. "
                "Kills with these rites prevent revival.",
                ("er:goods:6770", "er:goods:6750"),
            ),
            Chapter(
                "智力不够时备几只圣水壶", "Holy Water Pots Without Intelligence Investment",
                "按传道士的第一本笔记，备好工具皮袋和龟裂壶，每壶用 1 朵蘑菇和 1 朵褪色金轮草。多加 1 条绳索能做成向后投的版本。两种都消耗专注值，都能让被击败的死诞者无法复活。",
                "With Missionary's Cookbook [1], a Crafting Kit and a Cracked Pot, combine a Mushroom and a "
                "Tarnished Golden Sunflower. Add one String for a backward throw. Both pots use FP and keep "
                "defeated undead from rising.",
                (
                    "er:goods:350", "er:goods:510", "er:goods:9361", "er:goods:8500", "er:goods:9500",
                    "er:goods:20760", "er:goods:20685", "er:goods:15400",
                ),
            ),
            Chapter(
                "兽爪大锤与野兽爪", "Beastclaw Greathammer and Beast Claw Weapon",
                "兽爪大锤要力气 20、灵巧 10、信仰 18，用战技兽王爪震裂地面。幽影之地的野兽爪是另一把近战武器，需要力气 13、灵巧 11，自带野兽爪击。两种战技都不用记忆祷告。",
                "The Beastclaw Greathammer takes 20 Strength, 10 Dexterity and 18 Faith. Its Regal "
                "Beastclaw tears up the ground. The DLC Beast Claw weapon requires 13 Strength and 11 "
                "Dexterity and comes with Savage Claws. Neither skill uses a spell slot.",
                ("er:weapon:12150000", "er:skill:1044", "er:weapon:68500000", "er:skill:4070"),
            ),
            Chapter(
                "野兽咆哮用战灰，兽石用圣印记", "Beast's Roar and Bestial Sling",
                "想把远攻留给武器，可用砥石小刀给适用兵器装上野兽咆哮战灰。咆哮链坠和高地斧可增强咆哮。若改用兽石，换回爪痕圣印记与增强祷告的护符。",
                "Apply Beast's Roar to a compatible weapon with the Whetstone Knife. Roar Medallion and "
                "Highland Axe boost roars. For Bestial Sling, switch back to the Clawmark Seal and an "
                "incantation talisman.",
                ("er:gem:65200", "er:skill:652", "er:goods:8590", "er:accessory:2190", "er:weapon:14100000"),
            ),
            Chapter(
                "野兽祷告与兽王爪各用什么护符", "Talismans for Incantations and Regal Beastclaw",
                "想提高攻击祷告的威力，可选信徒的立誓布或群聚信徒的立誓布。若主要靠大锤的兽王爪输出，战士壶碎片和亚历山大的碎片侧重战技，卡利亚徽章减少战技消耗。",
                "The Faithful's and Flock's Canvas Talismans boost offensive incantations. For Regal "
                "Beastclaw, the Warrior Jar Shard and Shard of Alexander favor skills and the Carian "
                "Filigreed Crest reduces skill FP costs.",
                (
                    "er:accessory:3040", "er:accessory:3050", "er:accessory:1230", "er:accessory:1231",
                    "er:accessory:6020",
                ),
            ),
            Chapter(
                "六道野兽祷告要留几格", "Slots for Six Bestial Incantations",
                "两道投石、两道兽爪、野兽活力和野兽健壮各占一格。只有两格时，试试兽石接兽爪，或把其中一格留给野兽活力。记忆石和诺克史黛拉之月都能增加空格。",
                "Each of these six incantations takes one slot. With two slots, pair Bestial Sling with "
                "Beast Claw or save one for Bestial Vitality. Memory Stones and the Moon of Nokstella add "
                "slots.",
                ("er:goods:10030", "er:accessory:1140"),
            ),
            Chapter(
                "缩短咏唱和补充专注值", "Casting Speed and FP",
                "拉达冈的肖像缩短咏唱，祷告粪金龟节省专注值却增加承伤。连续掷岩后，可用蓝露滴圣杯瓶补充专注值，赶路时则可佩戴恩惠蓝露滴护符慢慢恢复。",
                "Radagon Icon shortens casting time. The Incantation Scarab saves FP but raises damage "
                "taken. Refill with a Flask of Cerulean Tears after repeated boulder throws, or recover "
                "gradually with the Blessed Blue Dew Talisman.",
                ("er:accessory:3070", "er:protector:1901000", "er:goods:1051", "er:accessory:8000"),
            ),
            Chapter(
                "力气与信仰差一点时怎么调灵药", "Strength and Faith in the Physick",
                "要试用兽爪大锤，可先用碎星的传说补力气，义手剑士的传说补灵巧。临时补力气和信仰时，可在灵药圣杯瓶里调入对应的瘤结晶露滴。",
                "For the hammer, Starscourge Heirloom raises Strength and Prosthesis-Wearer Heirloom raises "
                "Dexterity. Mix the Strength-knot and Faith-knot Crystal Tears in your Physick for "
                "temporary boosts.",
                (
                    "er:accessory:1060", "er:accessory:1070", "er:goods:250", "er:goods:11021",
                    "er:goods:11024",
                ),
            ),
            Chapter(
                "爪痕圣印记的普通锻造石", "Regular Stones for the Clawmark Seal",
                "爪痕圣印记、指头圣印记、高地斧和野兽爪用普通锻造石。每档覆盖三级，锻造石【８】升到 +24，最后用古龙岩锻造石升到 +25。",
                "The Clawmark Seal, Finger Seal, Highland Axe and Beast Claw weapon use regular stones. "
                "Each grade covers three levels up to +24. Use an Ancient Dragon Smithing Stone for +25.",
                _SMITHING_STONES,
            ),
            Chapter(
                "五指剑与兽爪大锤的失色锻造石", "Somber Stones for Cinquedea and the Hammer",
                "五指剑、兽爪大锤和癫火圣印记都用失色锻造石。+1 到 +9 各有对应编号，升到 +10 要用古龙岩失色锻造石。",
                "Cinquedea, the Beastclaw Greathammer and the Frenzied Flame Seal take the matching "
                "numbered Somber Smithing Stone through +9. A Somber Ancient Dragon Smithing Stone takes "
                "them to +10.",
                _SOMBER_STONES,
            ),
        ),
    ),
    Collection(
        "glintstone-sorceries", "辉石魔法与学院卷轴", "Glintstone Sorceries and Academy Scrolls",
        "从辉石魔砾起步，敌人成排时换辉石弯弧。找到学院卷轴学快慢两种魔砾，找到教室卷轴再选追敌的流星雨或能蓄力的辉石彗星。",
        "Start with Glintstone Pebble and switch to Glintstone Arc for a line of enemies. The Academy "
        "Scroll unlocks two shards. The Conspectus Scroll leads to Star Shower and Glintstone Cometshard.",
        (
            Chapter(
                "第一根手杖与辉石魔砾", "Your First Staff and Glintstone Pebble",
                "力气 6、智力 10 就能拿辉石杖或亚人女王杖。先在赐福记忆辉石魔砾，花 7 点专注值打一发，可以连放。若用观星杖，先把力气提到 7、智力提到 16。",
                "At 6 Strength and 10 Intelligence, equip a Glintstone Staff or a Demi-Human Queen's Staff. "
                "Memorize Glintstone Pebble at a site of grace and cast repeatedly for 7 FP per shot. The "
                "Astrologer's Staff needs 7 Strength and 16 Intelligence.",
                (
                    "er:goods:4000", "er:weapon:33000000", "er:weapon:33060000", "er:weapon:33130000",
                    "er:goods:9101",
                ),
            ),
            Chapter(
                "瑟濂、托普斯与辉石弯弧", "Sellen, Thops and Glintstone Arc",
                "辉石魔砾和辉石弯弧都可向瑟濂或托普斯学习。在驿站街遗迹的地下室找瑟濂，伊利斯教堂找托普斯。智力 13 时可用 9 点专注值放出向两侧展开的弯弧，打成排的敌人。",
                "Look for Sellen in Waypoint Ruins Cellar or Thops at the Church of Irith for Glintstone "
                "Pebble and Glintstone Arc. At 13 Intelligence, the widening arc costs 9 FP and can hit a "
                "row of enemies.",
                ("er:goods:4070", "er:npc:131600", "er:place:610018", "er:npc:133300", "er:place:6200300"),
            ),
            Chapter(
                "学院卷轴教哪两种魔砾", "Two Shards from the Academy Scroll",
                "把学院卷轴交给能教授魔法的人，例如结缘教堂的米利耶。辉石迅魔砾要智力 12、专注值 5，适合接在其他动作后。辉石大魔砾要智力 16、专注值 12，可以连续施展。",
                "Give the Academy Scroll to a sorcery teacher such as Miriel at the Church of Vows. Swift "
                "Glintstone Shard follows other actions for 5 FP at 12 Intelligence. Great Glintstone Shard "
                "costs 12 FP at 16 Intelligence and can be cast repeatedly.",
                ("er:goods:8866", "er:goods:4010", "er:goods:4001", "er:npc:133000", "er:place:620039"),
            ),
            Chapter(
                "教室卷轴里的流星雨与辉石彗星", "Star Shower and Glintstone Cometshard",
                "到魔法学院雷亚卢卡利亚找教室卷轴。流星雨用 23 点专注值放出六道追敌流星，要智力 24。辉石彗星要智力 36，每发用 17 点专注值。两道都能蓄力。",
                "Look for the Conspectus Scroll at Raya Lucaria Academy. Star Shower sends six stars after "
                "a target for 23 FP at 24 Intelligence. Glintstone Cometshard takes 17 FP at 36 "
                "Intelligence. Both can be charged.",
                ("er:goods:8850", "er:goods:4050", "er:goods:4020", "er:place:14000"),
            ),
            Chapter(
                "辉石流星与旋飞魔砾", "Glintstone Stars and Shard Spiral",
                "智力 12 就能用辉石流星同时追出三道流星，每次用 12 点专注值。智力到 27 可改用旋飞魔砾，花 14 点专注值射出旋转前进的魔砾。两道都能蓄力，后者还能连放。",
                "Glintstone Stars sends three stars after a target for 12 FP at 12 Intelligence. At 27 "
                "Intelligence, Shard Spiral fires spiraling projectiles for 14 FP. Both can be charged and "
                "the latter can be cast in succession.",
                ("er:goods:4040", "er:goods:4030"),
            ),
            Chapter(
                "帚星和彗星亚兹勒要留几格", "Comet or Comet Azur",
                "智力 52 的帚星占一格，消耗 24 点专注值，可蓄力也可连发。智力 60 的彗星亚兹勒占三格，起手就要 40 点，还能持续施展。亚兹勒辉石头冠强化他的起源魔法，也会增加消耗。",
                "Comet takes one slot, 52 Intelligence and 24 FP. Charge it or fire repeatedly. Comet Azur "
                "takes three slots, 60 Intelligence and 40 FP to start, then can be sustained. Azur's "
                "Glintstone Crown boosts his primeval sorceries but increases FP costs.",
                ("er:goods:4021", "er:goods:4200", "er:npc:111100", "er:protector:581000"),
            ),
            Chapter(
                "海摩炮弹远射，海摩大槌追击", "Haima's Cannon and Gavel",
                "两道海摩魔法都要智力 25。炮弹能蓄力远射，消耗 38 点专注值。大槌近身砸下后能再追击，起手消耗 22 点。海摩辉石头罩提高力气和智力，会降低专注值上限。",
                "Both Haima sorceries require 25 Intelligence. Charge the cannon for a ranged shot at 38 "
                "FP, or slam the gavel up close for 22 FP with a follow-up available. Haima Glintstone "
                "Crown raises Strength and Intelligence but lowers maximum FP.",
                ("er:goods:4080", "er:goods:4120", "er:protector:1000000"),
            ),
            Chapter(
                "右手魔力武器与左手魔力盾牌", "Enchanting a Weapon or Shield",
                "智力 12 就能施展这两道魔法。给右手可附魔的武器加魔力攻击，用魔力武器，消耗 25 点专注值。想强化左手盾牌的防御，用魔力盾牌，消耗 30 点。施法时把手杖拿在另一手。",
                "Both enchantments need 12 Intelligence. Scholar's Armament costs 25 FP for an enchantable "
                "right-hand weapon. Scholar's Shield costs 30 FP for a left-hand shield. Hold the staff in "
                "your other hand.",
                ("er:goods:4460", "er:goods:4470"),
            ),
            Chapter(
                "辉石魔砾战灰与辉石彗砾战技", "Glintstone Pebble and Glintstone Dart Skills",
                "拉兹利辉石剑自带辉石魔砾战技，射出魔砾后可接重攻击突刺。想给其他适用兵器装这招，可找同名战灰和砥石小刀。辉石克力士的战技叫辉石彗砾，能蓄力，也能接突刺。",
                "Lazuli Glintstone Sword's Glintstone Pebble skill can lead into a heavy thrust. Apply the "
                "matching Ash of War to compatible weapons with the Whetstone Knife. Glintstone Kris "
                "instead uses the chargeable Glintstone Dart with its own thrust follow-up.",
                (
                    "er:weapon:2250000", "er:skill:203", "er:gem:20300", "er:goods:8590", "er:weapon:1070000",
                    "er:skill:1017",
                ),
            ),
            Chapter(
                "用卡利亚魔法剑施法", "Casting with the Carian Sorcery Sword",
                "幽影之地的卡利亚魔法剑需要力气 10、灵巧 19、智力 16。记忆好魔法后，用重攻击施展，武器战技仍是贯穿。若主要靠战技输出，可看亚历山大的碎片，想省战技消耗则看卡利亚徽章。",
                "The DLC Carian Sorcery Sword takes 10 Strength, 19 Dexterity and 16 Intelligence. Use a "
                "heavy attack to cast a memorized sorcery. Its skill is Impaling Thrust. Shard of Alexander "
                "boosts skills and Carian Filigreed Crest cuts their FP cost.",
                ("er:weapon:2530000", "er:skill:101", "er:accessory:1231", "er:accessory:6020"),
            ),
            Chapter(
                "学院辉石杖与两根高智力手杖", "Academy Staff and Two High-Intelligence Options",
                "力气 6、智力 28 可以换学院辉石杖。力气 10、智力 52 时，亚兹勒的辉石杖偏咏唱速度，卢瑟特的辉石杖偏魔法威力，两根都会增加专注值消耗。",
                "At 6 Strength and 28 Intelligence, try the Academy Glintstone Staff. With 10 Strength and "
                "52 Intelligence, Azur's Glintstone Staff favors casting speed and Lusat's favors sorcery "
                "power. Both increase FP consumption.",
                ("er:weapon:33200000", "er:weapon:33230000", "er:weapon:33240000", "er:skill:10"),
            ),
            Chapter(
                "魔法之境与魔力增幅", "Terra Magica and Magic Damage",
                "智力 20 时，先用 20 点专注值施展魔法之境，再站在法阵里连发。需要走动时，灵药里的带魔力破露滴也能增强魔力攻击。魔力对蝎同样能增伤，但会降低减伤率。",
                "At 20 Intelligence, spend 20 FP on Terra Magica and cast from inside its circle. For a "
                "mobile boost, mix the Magic-Shrouding Cracked Tear into your Physick. The Magic Scorpion "
                "Charm trades defense for damage.",
                ("er:goods:4130", "er:goods:250", "er:goods:11029", "er:accessory:2000"),
            ),
            Chapter(
                "智力、蓄力和咏唱速度", "Intelligence, Charging and Cast Speed",
                "观星少女的传说和智力瘤结晶露滴补智力。双贤辉石头罩也能提高智力，但会减少血量和精力。常用蓄力帚星可配葛孚雷的肖像，想缩短咏唱可选拉达冈的肖像。",
                "Stargazer Heirloom and the Intelligence-knot Crystal Tear raise Intelligence. Twinsage "
                "Glintstone Crown also raises it at a cost to HP and stamina. Use Godfrey Icon for charged "
                "Comet casts or Radagon Icon for faster casting.",
                (
                    "er:accessory:1080", "er:goods:11023", "er:protector:830000", "er:accessory:3090",
                    "er:accessory:3070",
                ),
            ),
            Chapter(
                "魔法师护符与专注值消耗", "Sorcery Talismans and FP Costs",
                "魔法师球与魔法师块护符提高魔法威力。源辉石刀能省下施法消耗，代价是降低血量上限。辉石粪金龟则以增加承伤换取更低的魔法消耗。",
                "The Graven-School and Graven-Mass Talismans boost sorcery power. Primal Glintstone Blade "
                "reduces spell costs at the expense of maximum HP. Glintstone Scarab saves FP on sorceries "
                "but increases damage taken.",
                ("er:accessory:3000", "er:accessory:3001", "er:accessory:3080", "er:protector:1902000"),
            ),
            Chapter(
                "星光照明与长时间施法", "Starlight and Sustained Casting",
                "在托普斯处学到的星光需要智力 15，用 9 点专注值照亮周围。想同时带照明和三格的彗星亚兹勒，可用记忆石或诺克史黛拉之月增加空格。蓝秘密露滴能短时间免除专注值消耗。",
                "Starlight from Thops illuminates the area for 9 FP at 15 Intelligence. Memory Stones or "
                "the Moon of Nokstella help fit Starlight alongside the three-slot Comet Azur. The Cerulean "
                "Hidden Tear briefly eliminates FP costs.",
                ("er:goods:4140", "er:goods:10030", "er:accessory:1140", "er:goods:11025", "er:goods:1051"),
            ),
            Chapter(
                "用结晶木芽做魔力油脂", "Magic Grease from Crystal Buds",
                "想省一个记忆空格，可以给能涂油的武器抹魔力油脂。辉石工匠的第五本笔记里，根脂和结晶木芽各要 1 份。多加 1 条绳索做附绳版，涂得快，持续也短。",
                "Save a spell slot with Magic Grease on a weapon that accepts coatings. Glintstone "
                "Craftsman's Cookbook [5] uses one Root Resin and one Crystal Bud. Add a String for the "
                "quicker, shorter-lived drawstring version.",
                (
                    "er:goods:1420", "er:goods:1520", "er:goods:9342", "er:goods:20775", "er:goods:20750",
                    "er:goods:15400", "er:goods:8500",
                ),
            ),
            Chapter(
                "用辉石萤火虫做魔力箭和弩箭", "Magicbone Arrows and Bolts",
                "第五本笔记也教做魔力箭和弩箭。每批十支都用 2 只辉石萤火虫。箭另用 3 根细小兽骨，弩箭只要 2 根。做附箭羽的箭时再添 1 根拨风羽毛。",
                "Cookbook [5] also covers magic ammunition. Use two Glintstone Fireflies per batch of ten. "
                "Add three Thin Beast Bones for arrows or two for bolts. A Flight Pinion lets you fletch "
                "the arrows.",
                (
                    "er:weapon:50270000", "er:weapon:50260000", "er:weapon:52120000", "er:goods:20812",
                    "er:goods:15340", "er:goods:15060",
                ),
            ),
            Chapter(
                "魔力壶与学院魔力壶", "Magic Pots and Academy Magic Pots",
                "辉石工匠的第四本笔记教做魔力壶，龟裂壶里放 2 只辉石萤火虫，附绳版再加 1 条绳索。第八本教做学院魔力壶，改用仪式壶，另加 1 枚古牙。投壶时还要留出专注值。",
                "Cookbook [4] uses two Glintstone Fireflies in a Cracked Pot for a Magic Pot. Add a String "
                "for a roped throw. For the Academy Magic Pot in [8], combine the two fireflies with one "
                "Old Fang in a Ritual Pot. Save FP for the throw.",
                (
                    "er:goods:660", "er:goods:460", "er:goods:9340", "er:goods:9500", "er:goods:661",
                    "er:goods:9344", "er:goods:9501", "er:goods:15040",
                ),
            ),
            Chapter(
                "幽影之地的大魔力壶和王室魔力油脂", "Hefty Magic Pots and Royal Magic Grease",
                "大魔力壶用大龟裂壶装 3 份红肉蘑菇和 3 只辉石块萤火虫。若要做王室魔力油脂，1 只辉石块萤火虫配 1 份瘤脂就够，做附绳版再加 1 条绳索。",
                "A Hefty Magic Pot uses a Hefty Cracked Pot, three Redflesh Mushrooms and three Glintslab "
                "Fireflies. For Royal Magic Grease, pair one Glintslab Firefly with one Knot Resin. Add a "
                "String for drawstring grease.",
                (
                    "er:goods:2000660", "er:goods:2009310", "er:goods:2009500", "er:goods:2020002",
                    "er:goods:2020007", "er:goods:2001420", "er:goods:2001520", "er:goods:2009329",
                    "er:goods:2020004",
                ),
            ),
            Chapter(
                "辉石杖和卡利亚魔法剑的普通强化", "Standard Stones for Staves and the Sorcery Sword",
                "辉石杖、亚人女王杖、观星杖、学院辉石杖和卡利亚魔法剑都能升到 +25。普通锻造石每档覆盖三级，锻造石【８】用到 +24，最后一级用古龙岩锻造石。",
                "The Glintstone, Demi-Human Queen's, Astrologer's and Academy Glintstone staves and the "
                "Carian Sorcery Sword reach +25. Each regular stone grade covers three levels through +24, "
                "followed by an Ancient Dragon Smithing Stone.",
                _SMITHING_STONES,
            ),
            Chapter(
                "亚兹勒与卢瑟特的辉石杖用哪种石头", "Somber Stones for Azur and Lusat",
                "亚兹勒和卢瑟特的辉石杖、拉兹利辉石剑和辉石克力士都用失色锻造石。前九级按编号强化，最后用古龙岩失色锻造石升到 +10。",
                "The staves of Azur and Lusat, Lazuli Glintstone Sword and Glintstone Kris use numbered "
                "Somber Smithing Stones up to +9, then a Somber Ancient Dragon Smithing Stone for +10.",
                _SOMBER_STONES,
            ),
        ),
    ),
    Collection(
        "crystalian-sorceries", "结晶人魔法与结晶杖", "Crystalian Sorceries and Crystal Staves",
        "爆散结晶打前方，飞散结晶从空中洒下碎片，奔放结晶能持续发射。三招的智力要求都比结晶杖低，拿起专用手杖前就能试。",
        "Scatter shards ahead with Shattering Crystal, rain them down with Crystal Release or sustain "
        "Crystal Torrent. All three spells require less Intelligence than the Crystal Staff.",
        (
            Chapter(
                "爆散结晶打前方", "Shattering Crystal for Frontal Attacks",
                "在魔法学院雷亚卢卡利亚找爆散结晶。智力 38 时，花 21 点专注值让结晶块在前方炸开。能留出蓄力时间时，可用葛孚雷的肖像增强这一击。",
                "Look for Shattering Crystal at Raya Lucaria Academy. At 38 Intelligence, spend 21 FP to "
                "burst a crystal mass ahead. Use Godfrey Icon for a stronger charged cast.",
                ("er:goods:4500", "er:place:14000", "er:accessory:3090"),
            ),
            Chapter(
                "飞散结晶从上方落下", "Crystal Release from Above",
                "学院结晶洞窟有飞散结晶的首领奖励线索。智力 41 时，用 34 点专注值让结晶块升到空中，向一大片区域洒下碎片。洞窟里还可找结晶杖，两件分开查。",
                "Check the boss rewards at Academy Crystal Cave for Crystal Release. At 41 Intelligence, "
                "spend 34 FP to lift a crystal mass and rain shards over a wide area. Look separately for "
                "the Crystal Staff in the cave.",
                ("er:goods:4510", "er:place:31060"),
            ),
            Chapter(
                "奔放结晶持续发射", "Sustaining Crystal Torrent",
                "奔放结晶的线索在盖利德的瑟利亚隐藏洞窟。智力 47 就能用，起手要 20 点专注值，继续施法还会消耗专注值。想维持射击，可在灵药里调入蓝秘密露滴。",
                "Look in Sellia Hideaway in Caelid for Crystal Torrent. At 47 Intelligence it costs 20 FP "
                "to start, with further costs as you sustain it. Mix the Cerulean Hidden Tear into your "
                "Physick for a brief window of free casting.",
                ("er:goods:4520", "er:place:31110", "er:goods:11025", "er:goods:250"),
            ),
            Chapter(
                "结晶杖与腐败结晶杖", "Crystal Staff or Rotten Crystal Staff",
                "两根手杖都要力气 8、智力 48，都强化前面三道结晶人魔法。腐败结晶杖的猩红腐败积累属于杖身，别把它算进发射的结晶碎片。两根杖都自带无战技。",
                "Both staves require 8 Strength and 48 Intelligence and boost the three Crystalian spells "
                "above. The Rotten Crystal Staff's rot buildup belongs to the weapon itself. Do not add it "
                "to the spell shards. Both staves come with No Skill.",
                ("er:weapon:33040000", "er:weapon:33270000", "er:skill:10"),
            ),
            Chapter(
                "智力还没到 48 时用哪根杖", "Casting Below 48 Intelligence",
                "力气 6、智力 28 的学院辉石杖就能拿来试这三道魔法，达到各自的智力要求即可。智力差一点时，可选观星少女的传说或智力瘤结晶露滴。双贤辉石头罩也补智力，但会降低血量与精力。",
                "The Academy Glintstone Staff needs just 6 Strength and 28 Intelligence. Use it once you "
                "meet each spell's requirement. Stargazer Heirloom and the Intelligence-knot Crystal Tear "
                "raise Intelligence. Twinsage Glintstone Crown does too, at a cost to HP and stamina.",
                ("er:weapon:33200000", "er:accessory:1080", "er:goods:11023", "er:protector:830000"),
            ),
            Chapter(
                "学院的结晶散射与结晶连弹", "Crystal Burst and Crystal Barrage at the Academy",
                "智力 18 的结晶散射一次放出多枚碎片，智力 23 的结晶连弹接连发射。两道起手各用 14 点专注值，都能蓄力。它们属于学院研究结晶人的魔法，选择手杖时与前三道分开看。",
                "Crystal Burst scatters shards at 18 Intelligence. Crystal Barrage fires a sequence at 23. "
                "Both start at 14 FP and can be charged. These Academy studies of the Crystalians form a "
                "separate pair from the three sorceries above.",
                ("er:goods:4090", "er:goods:4060", "er:npc:131600", "er:weapon:33000000"),
            ),
            Chapter(
                "挖石杖与两道岩盘魔法", "Digger's Staff and Stonedigger Sorceries",
                "想把手杖插向地面打出冲击波，可用力气 8、智力 12 的挖石杖强化挖石魔法。智力 15 的爆碎岩盘能追击，智力 21 的爆破岩盘则能持续施展。",
                "Use the Digger's Staff at 8 Strength and 12 Intelligence to boost stonedigger sorceries. "
                "Strike the ground with Shatter Earth at 15 Intelligence and follow up, or sustain Rock "
                "Blaster at 21 Intelligence.",
                ("er:weapon:33120000", "er:goods:4100", "er:goods:4110"),
            ),
            Chapter(
                "两座结晶坑道与崩裂辉石", "Two Crystal Tunnels and Glintstone Scraps",
                "找爆碎岩盘可从雷亚卢卡利亚结晶坑道查起，爆破岩盘则看瑟利亚结晶坑道。背包里的崩裂辉石和大块崩裂辉石是消耗品，使用时花专注值，省下记忆空格。",
                "Look in Raya Lucaria Crystal Tunnel for Shatter Earth and Sellia Crystal Tunnel for Rock "
                "Blaster. Glintstone Scrap and Large Glintstone Scrap are consumables. They spend FP "
                "without taking spell slots.",
                ("er:place:32020", "er:place:32080", "er:goods:3050", "er:goods:3051"),
            ),
            Chapter(
                "记忆空格和魔法护符", "Spell Slots and Graven Talismans",
                "爆散、飞散、奔放三道结晶魔法各占一格，在赐福记忆时一起带要留三格。记忆石和诺克史黛拉之月补空格。想提高魔法威力，可选魔法师球或魔法师块护符。",
                "Reserve three slots at a site of grace for Shattering Crystal, Crystal Release and Crystal "
                "Torrent. Each uses one. Memory Stones and the Moon of Nokstella add slots. The "
                "Graven-School and Graven-Mass Talismans boost sorcery power.",
                (
                    "er:goods:9101", "er:goods:10030", "er:accessory:1140", "er:accessory:3000",
                    "er:accessory:3001",
                ),
            ),
            Chapter(
                "持续施法时怎样补专注值", "Managing FP During Long Casts",
                "先用拉达冈的肖像缩短咏唱。源辉石刀降低施法消耗，也会减少血量上限。辉石粪金龟会让你挨打更疼。若要直接补回专注值，可用蓝种子护符提高蓝露滴圣杯瓶的恢复量。",
                "Radagon Icon shortens casts. Primal Glintstone Blade saves FP at a cost to maximum HP. "
                "Glintstone Scarab saves FP on sorceries but increases damage taken. A Cerulean Seed "
                "Talisman increases the FP restored by a Flask of Cerulean Tears.",
                (
                    "er:accessory:3070", "er:accessory:3080", "er:protector:1902000", "er:accessory:5010",
                    "er:accessory:7150", "er:goods:1051",
                ),
            ),
            Chapter(
                "结晶剑与腐败结晶剑", "Crystal Sword and Rotten Crystal Sword",
                "两把直剑都要力气 13、灵巧 10、智力 15，自带回旋斩，转身一斩后还能继续追击。想用近战命中积累猩红腐败，可选腐败结晶剑。",
                "Both straight swords take 13 Strength, 10 Dexterity and 15 Intelligence. Use Spinning "
                "Slash and follow up after the first cut. Choose the Rotten Crystal Sword for rot buildup "
                "on melee hits.",
                ("er:weapon:2150000", "er:weapon:2260000", "er:skill:103"),
            ),
            Chapter(
                "结晶矛的贯穿与腐败结晶矛的突击", "Impaling Thrust and Charge Forth",
                "两把矛都要力气 10、灵巧 16、智力 16。结晶矛自带贯穿，腐败结晶矛自带突击，可延长冲刺。想提高战技威力可看亚历山大的碎片，节省战技消耗可选卡利亚徽章。",
                "Both spears require 10 Strength, 16 Dexterity and 16 Intelligence. Crystal Spear has "
                "Impaling Thrust. Rotten Crystal Spear has Charge Forth, which you can hold for a longer "
                "rush. Shard of Alexander boosts skills and Carian Filigreed Crest cuts their FP costs.",
                (
                    "er:weapon:16020000", "er:weapon:16160000", "er:skill:101", "er:skill:105",
                    "er:accessory:1231", "er:accessory:6020",
                ),
            ),
            Chapter(
                "结晶小刀与结晶飞刀", "Crystal Knife or Crystal Dart",
                "结晶小刀是能装备的短剑，需要力气 8、灵巧 12、智力 9，自带碎步。结晶飞刀是消耗专注值的投掷道具。拿到工具皮袋和流浪战士的第十一本笔记后，3 颗崩解结晶能做 5 把飞刀。",
                "Equip the Crystal Knife at 8 Strength, 12 Dexterity and 9 Intelligence to use Quickstep. "
                "Crystal Darts are throwable items that cost FP. With the Crafting Kit and Nomadic "
                "Warrior's Cookbook [11], three Cracked Crystals make five darts.",
                (
                    "er:weapon:1050000", "er:skill:800", "er:goods:1740", "er:goods:8500", "er:goods:9322",
                    "er:goods:20780",
                ),
            ),
            Chapter(
                "崩解结晶还可以做什么", "Other Uses for Cracked Crystals",
                "辉石工匠的第一本笔记里，1 颗崩解结晶和 1 个结晶木芽能做杜鹃辉石。第十一本流浪战士笔记里的碎片生音箭每批用 2 颗崩解结晶、3 根细小兽骨，做出 10 支。",
                "Glintstone Craftsman's Cookbook [1] pairs one Cracked Crystal with one Crystal Bud for a "
                "Cuckoo Glintstone. Nomadic Warrior's Cookbook [11] uses two Cracked Crystals and three "
                "Thin Beast Bones for ten Shattershard Arrows.",
                ("er:goods:3030", "er:goods:9341", "er:goods:20750", "er:weapon:50230000", "er:goods:15340"),
            ),
            Chapter(
                "结晶小刀与挖石杖用普通锻造石", "Regular Stones for the Crystal Knife and Digger's Staff",
                "结晶小刀、挖石杖、辉石杖和学院辉石杖用普通锻造石。每档覆盖三级，从锻造石【１】用到【８】可升至 +24，最后一级要用古龙岩锻造石。",
                "The Crystal Knife, Digger's Staff, Glintstone Staff and Academy Glintstone Staff use "
                "regular stones. Each grade covers three levels through +24. Finish with an Ancient Dragon "
                "Smithing Stone.",
                _SMITHING_STONES,
            ),
            Chapter(
                "结晶杖、剑和矛用失色锻造石", "Somber Stones for Crystal Staves, Swords and Spears",
                "结晶杖、结晶剑、结晶矛和各自的腐败版本都用失色锻造石。+1 到 +9 按目标等级挑同编号的石头，最后用古龙岩失色锻造石升到 +10。",
                "Both versions of the crystal staff, sword and spear use somber stones. Match each numbered "
                "Somber Smithing Stone to the next level through +9. Use a Somber Ancient Dragon Smithing "
                "Stone for +10.",
                _SOMBER_STONES,
            ),
        ),
    ),
)
