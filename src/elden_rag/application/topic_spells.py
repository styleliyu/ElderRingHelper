"""Reading paths through finger sorceries, Dragon Communion and attacks from above."""

from .topic_collection_model import Chapter, Collection


SPELLS: tuple[Collection, ...] = (
    Collection(
        "finger-sorceries", "指头魔法与指头武器", "Finger Sorceries and Weapons",
        "辉石指爪用于远射，守护指头能拨开来箭，近身时可用戒指指头弹击。",
        "Glintstone Nail strikes at range and Cherishing Fingers deflects arrows. Up close, the Ringed Finger "
        "flicks enemies away and the Gazing Finger sets off a blast.",
        (
            Chapter(
                "四道指头魔法的用途与智力需求", "Four Finger Sorceries and Their Requirements",
                "智力 18 能放出一枚辉石指爪，32 能用辉石繁指爪打出一簇。守护指头要 36，能拨开来箭和法术，智力到 42 则可用虚幻小宇宙在对手脚边先震后炸。",
                "At 18 Intelligence you can fire one nail, at 32 a volley. Cherishing Fingers deflects arrows and "
                "spells at 36, while Fleeting Microcosm sends out a shockwave and bursts at the target's feet at "
                "42.",
                ("er:goods:2004500", "er:goods:2004510", "er:goods:2007420", "er:goods:2007410"),
            ),
            Chapter(
                "指头魔法的手杖和长袍", "A Staff and Robe for Finger Sorceries",
                "幽影之地的母亲杖和指头长袍都强化指头魔法。拿起母亲杖需要力气 7、智力和感应各 21，大祭司帽子能同时提高后两项。",
                "Both the Maternal Staff and Finger Robe boost finger sorceries in the Realm of Shadow. The staff "
                "needs 7 Strength and 21 each in Intelligence and Arcane, the two attributes raised by the High "
                "Priest Hat.",
                ("er:weapon:33520000", "er:protector:5062100", "er:protector:5060000"),
            ),
            Chapter(
                "拿不起母亲杖时怎么用指爪", "Casting Nails Before the Maternal Staff",
                "智力刚到 18 时，力气 6 就能用辉石杖施展辉石指爪。感应 21 是母亲杖的装备条件。辉石指爪每次用 10 点专注值，换成辉石繁指爪要 23 点。",
                "At 18 Intelligence and 6 Strength, a Glintstone Staff can cast Glintstone Nail. The 21 "
                "Arcane requirement belongs to the Maternal Staff. A single nail costs 10 FP and a cluster "
                "costs 23 FP.",
                ("er:weapon:33000000", "er:goods:9101"),
            ),
            Chapter(
                "指爪的魔力增幅与灵药", "Magic Damage and Physick for Nails",
                "准备在原地连发时，可以先用智力 20 的魔法之境。想边走边换位置，可在灵药里调入带魔力破露滴。魔力对蝎也能提高魔力攻击，但会降低减伤率。",
                "For repeated casts from one position, set up Terra Magica at 20 Intelligence. For a mobile "
                "boost, mix the Magic-Shrouding Cracked Tear into your Physick. The Magic Scorpion Charm "
                "trades defense for magic attack power.",
                ("er:goods:4130", "er:goods:250", "er:goods:11029", "er:accessory:2000"),
            ),
            Chapter(
                "戒指指头与弹指", "Ringed Finger and Claw Flick",
                "本篇的戒指指头是一把槌，拾取线索在格密尔英雄墓地一带。专用战技「弹指」会让指头胀大弯曲后弹飞敌人，动作列表里同名的弹指只是手势。",
                "Look near Gelmir Hero's Grave for the Ringed Finger, a base game hammer whose Claw Flick skill "
                "curls the swollen finger to fling a foe away. Finger Snap is a separate gesture.",
                ("er:weapon:11130000", "er:skill:1046", "er:goods:9030", "er:place:30090"),
            ),
            Chapter(
                "指头之母的两件追忆武器", "Metyr's Two Remembrance Weapons",
                "梅蒂尔的尾部指做成了无上远方杖，力气 7、智力和信仰各 25 就能用它施展魔法和祷告。也可以用同一份追忆换凝望指头，持续发动「叩头之怒」让怒气累积后爆开。",
                "Trade Metyr's remembrance for the Staff of the Great Beyond to cast sorceries and incantations at "
                "7 Strength, 25 Intelligence and 25 Faith. The other choice, the Gazing Finger, builds up a blast "
                "when you hold Kowtower's Resentment.",
                (
                    "er:goods:2002909", "er:npc:905200000", "er:weapon:33510000", "er:weapon:23520000",
                    "er:skill:5390",
                ),
            ),
            Chapter(
                "无战技与指纹石盾", "No Skill and the Fingerprint Stone Shield",
                "两根杖都自带「无战技」，可以留给另一只手出招。改拿指纹石盾，默认的盾牌冲击能边防边撞，想保留另一手的招式则可看「无战技」战灰。",
                "Both staves have No Skill, leaving the other hand free to use a skill. The Fingerprint Stone "
                "Shield starts with the guarded rush of Shield Bash, an alternative to fitting a shield with the "
                "No Skill Ash of War.",
                ("er:weapon:32130000", "er:skill:300", "er:gem:30000", "er:skill:10", "er:gem:30900"),
            ),
            Chapter(
                "尤弥尔、项链与三张遗迹地图", "Ymir, the Necklace and Three Maps",
                "在玛努斯·美特大教堂找「大祭司」尤弥尔，能学到两种辉石指爪和虚幻小宇宙。跟着他的地图依次走访利亚、狄欧、密亚三处指头遗迹，用孔洞项链吹响吊钟。",
                "Count Ymir, High Priest, at the Cathedral of Manus Metyr teaches both nail sorceries and Fleeting "
                "Microcosm. His maps lead to the Finger Ruins of Rhia, Dheo and Miyr in turn, where the Hole-Laden "
                "Necklace sounds the bells.",
                (
                    "er:goods:2008008", "er:npc:142000", "er:place:690006", "er:goods:2008016", "er:place:683004",
                    "er:goods:2008017", "er:place:6930000", "er:goods:2008018", "er:place:6900000",
                ),
            ),
            Chapter(
                "遗迹的两枚种子护符与开路手势", "Two Seed Talismans and the O Mother Gesture",
                "利亚的钟对应红种子护符+１，能让红露滴圣杯瓶多回些血。第二口钟在狄欧，奖励换成提升蓝露滴圣杯瓶恢复量的蓝种子护符+１，开路要用波尼村一带的「母亲啊」手势。",
                "The bell at Rhia rewards you with the Crimson Seed Talisman +1 for more HP per flask. The bell at "
                "Dheo offers its Cerulean counterpart for FP, and the O Mother gesture from near Bonny Village "
                "opens the way.",
                ("er:accessory:7140", "er:accessory:7150", "er:goods:2009004", "er:place:690003"),
            ),
            Chapter(
                "大祭司装束、铃珠与指虫骨灰", "Robes, Bell Bearing and Fingercreeper Ashes",
                "击败「指头之母」尤弥尔可得母亲杖、大祭司装束和铃珠，之后在大教堂西侧墓地找守护指头。想在战斗中得到治疗，可以召唤指虫。",
                "Defeat Count Ymir, Mother of Fingers, for the Maternal Staff, High Priest set and his Bell "
                "Bearing, then look for Cherishing Fingers in the graveyard west of the cathedral. The "
                "Fingercreeper Ashes summon a spirit that can heal you.",
                (
                    "er:protector:5060100", "er:protector:5060200", "er:protector:5060300", "er:goods:2008901",
                    "er:goods:2217000", "er:npc:900000606",
                ),
            ),
            Chapter(
                "制作光辉指爪", "Crafting Glinting Nails",
                "光辉指爪是能直接使用的道具，省下记忆空格但仍要花专注值。配方在指头追寻者的第一本笔记里，做一枚用 3 颗指甲石和 1 片珍珠色鳞片。",
                "Glinting Nail fires a nail without using a spell slot but still costs FP. The first "
                "Finger-Weaver's Cookbook lists this item, crafted with 3 Nailstones and 1 Pearlescent Scale.",
                ("er:goods:2003200", "er:goods:2009342", "er:goods:2020033", "er:goods:2015020", "er:goods:8500"),
            ),
            Chapter(
                "指纹秘药的材料与代价", "Fingerprint Nostrum and Its Cost",
                "第二本笔记的指纹秘药用 3 份玉露，再各加 1 份野兽角、珍珠色鳞片和拟态指头。它能提高集中力、智力、信仰和感应，代价是血量缓慢流失。",
                "Fingerprint Nostrum in the second cookbook takes 3 Dewgems and one each of Beast Horn, "
                "Pearlescent Scale and Finger Mimic. It raises Mind, Intelligence, Faith and Arcane while "
                "gradually draining HP.",
                (
                    "er:goods:2001110", "er:goods:2009308", "er:goods:2020005", "er:goods:2015000",
                    "er:goods:2020024",
                ),
            ),
            Chapter(
                "补足智力、感应和信仰", "Meeting Casting Requirements",
                "观星少女、外在神祇和双指的传说分别补智力、感应和信仰。玛莉卡的两种烙印能一起提高这些能力，也会让你受到更多伤害。",
                "The Stargazer, Outer God and Two Fingers heirlooms raise Intelligence, Arcane and Faith "
                "respectively. Marika's Scarseal and Soreseal raise all three but increase damage taken.",
                (
                    "er:accessory:1080", "er:accessory:8020", "er:accessory:1090", "er:accessory:1220",
                    "er:accessory:1221",
                ),
            ),
            Chapter(
                "魔法威力、蓄力与咏唱速度", "Sorcery Power, Charging and Cast Speed",
                "魔法师球和魔法师块护符提高魔法威力，四道指头魔法都能蓄力，偏爱蓄力可看葛孚雷的肖像。拉达冈的肖像和亲爱的星尘缩短咏唱，后者会增加承伤。",
                "The two Graven talismans boost sorcery power, while Godfrey Icon rewards charging, an option on "
                "all four finger sorceries. Radagon Icon and Beloved Stardust shorten casting time, but the latter "
                "increases damage taken.",
                (
                    "er:accessory:3000", "er:accessory:3001", "er:accessory:3090", "er:accessory:3070",
                    "er:accessory:8190",
                ),
            ),
            Chapter(
                "法术的专注值和记忆空格", "Spell Costs and Memory Slots",
                "四道指头魔法各占一格，记忆石和诺克史黛拉之月能增加空格。要省专注值，源辉石刀会压低血量上限，辉石粪金龟则会增加承伤。",
                "Each finger sorcery takes one slot, and Memory Stones and the Moon of Nokstella add more. To save "
                "FP, the Primal Glintstone Blade lowers maximum HP and the Glintstone Scarab increases damage "
                "taken.",
                ("er:goods:10030", "er:accessory:1140", "er:accessory:3080", "er:protector:1902000"),
            ),
            Chapter(
                "战技威力和专注值", "Skill Power and FP",
                "围绕弹指或叩头之怒选护符，战士壶碎片和亚历山大的碎片侧重战技攻击力，卡利亚徽章侧重省专注值。头部也能戴战灰粪金龟省专注值，但挨打更疼。",
                "For Claw Flick or Kowtower's Resentment, compare the two jar shards for skill damage with the "
                "Carian Filigreed Crest for lower FP costs. The Ash-of-War Scarab saves FP too, but you take more "
                "damage.",
                ("er:accessory:1230", "er:accessory:1231", "er:accessory:6020", "er:protector:1900000"),
            ),
            Chapter(
                "五指剑、指头圣印记和猎杀指头刀", "Other Finger Items and Their Uses",
                "五指剑自带碎步，强化的是野兽祷告，指头圣印记也用来施展祷告。猎杀指头刀是诺克隆恩的宝物，找能装备的指头兵器时要把它和武器分开。",
                "Cinquedea comes with Quickstep and strengthens bestial incantations. The Finger Seal casts "
                "incantations, while the Fingerslayer Blade belongs among Nokron's treasures.",
                ("er:weapon:1110000", "er:skill:800", "er:gem:80000", "er:weapon:34000000", "er:goods:8159"),
            ),
            Chapter(
                "母亲杖的普通强化", "Upgrading the Maternal Staff",
                "母亲杖、辉石杖和指头圣印记能强化到 +25。普通锻造石每档管三级，锻造石【８】到 +24，最后一级用古龙岩锻造石。",
                "The Maternal Staff, Glintstone Staff and Finger Seal go to +25. Each grade covers three levels through +24, "
                "followed by an Ancient Dragon Smithing Stone for the final level.",
                (
                    "er:goods:10100", "er:goods:10101", "er:goods:10102", "er:goods:10103", "er:goods:10104",
                    "er:goods:10105", "er:goods:10106", "er:goods:10107", "er:goods:10140",
                ),
            ),
            Chapter(
                "两把指头武器与无上远方杖的失色强化", "Somber Upgrades for Metyr's Weapons and the Ringed Finger",
                "戒指指头、凝望指头和无上远方杖的强化上限都是 +10。失色锻造石的编号对应目标等级，最后一级用古龙岩失色锻造石。",
                "The Ringed Finger, Gazing Finger and Staff of the Great Beyond reach +10. Match each numbered "
                "Somber Smithing Stone to the next level, then use a Somber Ancient Dragon Smithing Stone at +10.",
                (
                    "er:goods:10160", "er:goods:10161", "er:goods:10162", "er:goods:10163", "er:goods:10164",
                    "er:goods:10165", "er:goods:10166", "er:goods:10167", "er:goods:10200", "er:goods:10168",
                ),
            ),
        ),
    ),
    Collection(
        "dragon-communion", "龙飨祷告与龙心脏", "Dragon Communion Incantations and Dragon Hearts",
        "用龙心脏换祷告，用龙飨印记强化吐息。幽影之地的岩石心脏还能让你变身。",
        "Offer a Dragon Heart at an altar and use the Dragon Communion Seal for breaths, bites and roars. In the "
        "Realm of Shadow, the Rock Heart changes your form and the Grand Altar offers Bayle's incantations.",
        (
            Chapter(
                "猎取龙心脏的线索", "Where to Look for Dragon Hearts",
                "本篇找龙心脏，可以从盖利德的桂雷尔、湖之利耶尼亚的亚杜拉或格密尔火山的熔岩土龙查起。到了幽影之地，灵火龙和尖刺山的飞龙也有龙心脏的获取线索。",
                "Follow the Dragon Heart trail to Greyll in Caelid, Adula in Liurnia or a Magma Wyrm on Mt. "
                "Gelmir. In the Realm of Shadow, look for Ghostflame Dragons and the Jagged Peak Drake.",
                (
                    "er:goods:10060", "er:npc:904500601", "er:npc:904502601", "er:npc:904910320",
                    "er:npc:905860600", "er:npc:905580600",
                ),
            ),
            Chapter(
                "龙飨印记与本篇两座教堂", "The Seal and Two Base Game Altars",
                "本篇的龙飨教堂和大龙飨教堂是两处不同的祭坛，找冠有龙名的吐息可以先去盖利德的大龙飨教堂。龙飨印记要求信仰、感应各 10，感应也能提高祷告威力。",
                "The Church and Cathedral of Dragon Communion are separate stops, with named breaths at the "
                "cathedral in Caelid. The Dragon Communion Seal needs 10 Faith and 10 Arcane and scales with "
                "Arcane.",
                ("er:weapon:34080000", "er:place:610008", "er:place:640002"),
            ),
            Chapter(
                "火焰、寒冰、腐败与辉石吐息", "Fire, Ice, Rot and Glintstone",
                "信仰 15、感应 12 就能在龙焰、龙冰、腐败吐息和辉石吐息之间换用。四道祷告各占一格，蓄力都能延长吐息。",
                "With 15 Faith and 12 Arcane you can choose Dragonfire, Dragonice, Rotten Breath or Glintstone "
                "Breath. Each takes one slot and lasts longer when charged.",
                ("er:goods:7000", "er:goods:7020", "er:goods:7030", "er:goods:7040"),
            ),
            Chapter(
                "四种吐息各花多少专注值", "Starting FP for Four Breaths",
                "龙焰和辉石吐息起手各用 28 点专注值，龙冰和腐败吐息各用 36 点。要连续换招，蓝露滴圣杯瓶能马上补充专注值，恩惠蓝露滴护符则适合在两场战斗之间慢慢恢复。",
                "Dragonfire and Glintstone Breath start at 28 FP, Dragonice and Rotten Breath at 36. Use a "
                "Flask of Cerulean Tears to refill between casts or the Blessed Blue Dew Talisman to "
                "recover between fights.",
                ("er:goods:1051", "er:accessory:8000", "er:goods:9101"),
            ),
            Chapter(
                "跳跃吐息与对应的飞龙", "Breaths You Can Cast Mid-Jump",
                "亚基尔的火焰、玻列琉斯的冰雾、艾格基斯的腐败和史玛拉格的辉石都能跳起来施展。它们同样要求信仰 23、感应 15，换吐息时不用再为这两项加点。",
                "Agheel's Flame, Borealis's Mist, Ekzykes's Decay and Smarag's Glintstone Breath all work "
                "mid-jump. All four require 23 Faith and 15 Arcane, so you can switch between them without raising "
                "either stat.",
                (
                    "er:goods:7001", "er:npc:904500600", "er:goods:7021", "er:npc:904503600", "er:goods:7031",
                    "er:npc:904501600", "er:goods:7041", "er:npc:904502600",
                ),
            ),
            Chapter(
                "熔岩吐息与土龙的追击", "Magma Breaths and Follow-Ups",
                "熔岩吐息需要信仰 14、感应 10，席欧朵利克的熔岩需要 21、14，两者都能再追击一次。狂龙护符提升的是熔岩威力，选它时要看吐出的是什么。",
                "Magma Breath needs 14 Faith and 10 Arcane, and Theodorix's Magma needs 21 and 14. Both allow one "
                "follow-up, and the Talisman of the Dread boosts magma.",
                ("er:goods:7010", "er:goods:7011", "er:npc:904911600", "er:accessory:8170"),
            ),
            Chapter(
                "龙爪、龙咬与桂奥尔的咆哮", "Claws, Bites and Greyoll's Roar",
                "龙爪要信仰 17、感应 13，挥过后能补一爪，龙咬要信仰 24、感应 16，朝正前方咬下。要同时削弱周围敌人的攻防，桂奥尔的咆哮需要信仰 28、感应 17 和两个记忆空格。",
                "Dragonclaw allows a second swipe at 17 Faith and 13 Arcane, while Dragonmaw bites straight ahead "
                "at 24 Faith and 16 Arcane. Greyoll's Roar weakens nearby enemies' attack and defense and takes "
                "two slots, 28 Faith and 17 Arcane.",
                ("er:goods:7060", "er:goods:7080", "er:goods:7090"),
            ),
            Chapter(
                "龙飨大祭坛与灵火吐息", "Ghostflame at the Grand Altar",
                "幽影之地的灵火吐息也能在跳跃中施展，要求信仰 23、感应 15。到龙飨大祭坛可以查到这道祷告，附近还可找埃贡的第一本制作笔记。",
                "Ghostflame Breath also works mid-jump at 23 Faith and 15 Arcane. Look for the incantation at the "
                "Grand Altar of Dragon Communion in the Realm of Shadow and Igon's first cookbook nearby.",
                ("er:goods:2007020", "er:place:684000", "er:goods:2009331"),
            ),
            Chapter(
                "按吐息选择火焰或魔力增幅", "Choosing Fire or Magic for Breath Attacks",
                "常用龙焰可在灵药里调入带火破露滴，换辉石吐息时可改用带魔力破露滴。火对蝎和魔力对蝎也按属性选择，两枚护符都会降低减伤率。",
                "Try the Flame-Shrouding Cracked Tear for Dragonfire or the Magic-Shrouding Cracked Tear "
                "for Glintstone Breath. The matching fire and magic Scorpion Charms both come with a "
                "defensive cost.",
                (
                    "er:goods:250", "er:goods:11028", "er:goods:11029", "er:accessory:2020",
                    "er:accessory:2000",
                ),
            ),
            Chapter(
                "贝勒的心脏、咆哮与焰雷", "The Heart of Bayle, a Roar and a Strike",
                "在龙飨大祭坛使用贝勒的心脏，可以选占两格的咆哮或敲击。贝勒的残虐需要感应 49，咆哮时热风炸向四周，贝勒的焰雷需要感应 53，用缠着焰雷的尖骨敲击。",
                "At the Grand Altar, the Heart of Bayle offers a choice of two incantations that each need two "
                "slots. Bayle's Tyranny blasts hot air in a roar at 49 Arcane, while Bayle's Flame Lightning "
                "strikes with a lightning-wreathed bone at 53.",
                ("er:goods:2008011", "er:npc:905120000", "er:goods:2007000", "er:goods:2007010"),
            ),
            Chapter(
                "岩石心脏和女巫心脏的变身区别", "Rock Heart or Priestess Heart",
                "岩石心脏的线索在尖刺山中段，变身要卸下全身防具，直到死亡才恢复人形。变身后再用岩石心脏能暂时强化龙飨祷告，女巫心脏强化的则是碎石圣印记对应的王城古龙信仰祷告。",
                "Look near Jagged Peak Mountainside for the Rock Heart, then remove all armor to transform until "
                "death. A second use temporarily boosts Dragon Communion, while the Priestess Heart boosts the "
                "Dragon Cult incantations favored by the Gravel Stone Seal.",
                ("er:goods:2002010", "er:goods:2002020", "er:weapon:34030000", "er:place:685001"),
            ),
            Chapter(
                "龙飨女巫的恩泽、祷告与骨灰", "The Priestess's Blessing, Incantation and Ashes",
                "古龙恩泽消耗专注值提高自己的减伤率。芙柔桑克斯的龙雷要信仰 52、专注值 35，还能保护附近同伴。要把古龙本人召来助战，找「古龙」芙柔桑克斯的骨灰。",
                "Ancient Dragon's Blessing spends FP on your defenses. At 52 Faith and 35 FP, Dragonbolt of Florissax protects "
                "nearby allies too. The ashes of Ancient Dragon Florissax let you summon the dragon herself.",
                ("er:goods:2002100", "er:npc:140600", "er:goods:2006910", "er:goods:2215000"),
            ),
            Chapter(
                "龙飨女巫支线里的秘药选择", "Giving the Priestess Thiollier's Concoction",
                "把穆尔的黑色浓浆交给休里耶，再向他打听，能拿到休里耶的秘药。击败贝勒前用药让龙飨女巫入睡，后续可追查龙雷和骨灰，没给药则去祭坛找女巫心脏和花岩槌。",
                "Take Moore's Black Syrup to Thiollier and ask about it to get his concoction. Giving it to the "
                "priestess before defeating Bayle opens the path to her dragonbolt and ashes, while withholding it "
                "leaves the Priestess Heart and Flowerstone Gavel at the altar.",
                ("er:goods:2002140", "er:goods:2008019", "er:npc:141500", "er:npc:141900"),
            ),
            Chapter(
                "龙王的吐息与熊飨的咆哮", "The Dragonlord's Breath and Bear Communion",
                "普拉顿桑克斯的凋亡来自龙王的追忆，空中吐息要信仰 36、三格记忆和 62 点专注值。鲁格利亚的咆哮只要信仰 14、一格记忆和 17 点专注值，强化熊飨可看拉鲁瓦毛皮。",
                "Placidusax's Ruin comes from the Remembrance of the Dragonlord and takes three slots and 36 Faith "
                "for a 62 FP breath. Roar of Rugalea costs 17 FP and one slot at 14 Faith. For Bear Communion try the Pelt of "
                "Ralva.",
                ("er:goods:2958", "er:goods:7050", "er:npc:904520000", "er:goods:2006800", "er:protector:5020000"),
            ),
            Chapter(
                "吐息、咆哮与祷告的强化", "Boosting Breaths, Roars and Incantations",
                "咆哮链坠兼顾咆哮和吐息，高地斧侧重咆哮，斧上还自带战吼。想在几种龙飨祷告间切换，可以比较两块提升祷告威力的立誓布。",
                "The Roar Medallion covers both roars and breaths, while the Highland Axe boosts roars and comes "
                "with War Cry. For a mix of incantations, compare the two Canvas talismans.",
                (
                    "er:accessory:2190", "er:weapon:14100000", "er:skill:651", "er:gem:65100", "er:accessory:3040",
                    "er:accessory:3050",
                ),
            ),
            Chapter(
                "信仰、感应与记忆空格", "Faith, Arcane and Memory Slots",
                "双指的传说补信仰，外在神祇的传说补感应，玛莉卡的两种烙印能兼顾两项但会增加承伤。要把两格的咆哮和一格的吐息一起带上，记忆石和诺克史黛拉之月能增加空格。",
                "The Two Fingers Heirloom raises Faith, the Outer God Heirloom raises Arcane, and Marika's seals "
                "raise both at the cost of taking more damage. Memory Stones and the Moon of Nokstella add room "
                "for a roar alongside a breath.",
                (
                    "er:accessory:1090", "er:accessory:8020", "er:accessory:1220", "er:accessory:1221",
                    "er:goods:10030", "er:accessory:1140",
                ),
            ),
            Chapter(
                "祷告的咏唱与专注值", "Casting Time and FP",
                "拉达冈的肖像和亲爱的星尘能缩短咏唱，后者会增加承伤。省专注值可以戴祷告粪金龟或源辉石刀，前者也会增加承伤，后者会压低血量上限。",
                "Radagon Icon and Beloved Stardust shorten casting time, though Stardust increases damage taken. "
                "To save FP, the Incantation Scarab carries a similar risk, while the Primal Glintstone Blade cuts "
                "maximum HP.",
                ("er:accessory:3070", "er:accessory:8190", "er:protector:1901000", "er:accessory:3080"),
            ),
            Chapter(
                "猎龙大刀、花岩槌与土龙鳞剑", "Three Weapons for a Dragon Hunter",
                "龙洞一带的猎龙大刀能蓄力使出伤龙斩，龙飨女巫的花岩槌则用花之龙雷暂时削弱对手的雷抗。喜欢土龙的熔岩和追击，还可以试土龙鳞剑的熔岩断首。",
                "Look near Dragon's Pit for the Dragon-Hunter's Great Katana and its chargeable Dragonwound Slash. "
                "The priestess's Flowerstone Gavel lowers lightning resistance with Flower Dragonbolt, while the "
                "Magma Wyrm's Scalesword offers a follow-up with Magma Guillotine.",
                (
                    "er:weapon:66510000", "er:skill:5000", "er:place:43010", "er:npc:140700", "er:weapon:11500000",
                    "er:skill:5380", "er:weapon:8040000", "er:skill:1176",
                ),
            ),
            Chapter(
                "用兵器喷火的两种战技", "Breathing Fire with a Weapon",
                "不占记忆空格也能喷火。接肢飞龙的「敬请见证！」让龙焰落到前方，分岔舌手斧的龙形火焰则会在地面多烧片刻。",
                "For a breath attack without a spell slot, the Grafted Dragon rains fire ahead with Bear Witness! "
                "Dragonform Flame on the Forked-Tongue Hatchet leaves fire burning on the ground.",
                ("er:weapon:21060000", "er:skill:1011", "er:goods:2950", "er:weapon:14540000", "er:skill:5570"),
            ),
            Chapter(
                "埃贡的大弓、战灰与召唤", "Igon's Greatbow, Ash of War and Summon",
                "埃贡的猎龙伴随咆哮发射大箭，贯穿射击则要让箭旋转穿过敌人，两者各有战灰。召唤埃贡用勾指，想买埃贡的鱼叉，找他的铃珠交给孪生老妪。",
                "Igon's Drake Hunt adds a roar to a greatbow shot, while Through and Through spins the arrow "
                "through enemies. Use Igon's Furled Finger to summon him or take his Bell Bearing to the Twin "
                "Maiden Husks for Igon's Harpoon.",
                (
                    "er:weapon:42500000", "er:skill:4210", "er:gem:548000", "er:npc:140300", "er:goods:2008003",
                    "er:goods:2008907", "er:skill:400", "er:gem:40000",
                ),
            ),
            Chapter(
                "龙飨油脂与龙飨鱼叉", "Dragon Communion Grease and Harpoons",
                "埃贡第一本笔记里的两种猎龙道具都用尖锐碎石。抹在武器上的油脂用 1 份配 1 份瘤脂，投掷的鱼叉用 2 份，另加 1 根粗大兽骨和 2 条绳索。",
                "Both recipes in Igon's first cookbook use Sharp Gravel Stone. Combine one with Knot Resin for a "
                "weapon coating, or use two with a Hefty Beast Bone and 2 lengths of String for a throwable "
                "harpoon.",
                (
                    "er:goods:2001480", "er:goods:2001710", "er:goods:2020034", "er:goods:2020004",
                    "er:goods:15341", "er:goods:15400", "er:goods:8500",
                ),
            ),
            Chapter(
                "龙飨肉块和逆鳞肉块", "Dragon Communion Flesh and Dragonscale Flesh",
                "埃贡第二本笔记里的龙飨肉块用 5 颗拉答果实，另加野兽肉块、尖锐碎石和龙热花各 1 份。它和逆鳞肉块都能提高生命力、耐力、力气与灵巧，同时缓慢消耗血量。",
                "For Dragon Communion Flesh in Igon's second cookbook, use 5 Rada Fruit and one each of Lump of "
                "Flesh, Sharp Gravel Stone and Dragon's Calorbloom. Like Dragonscale Flesh, it raises Vigor, "
                "Endurance, Strength and Dexterity while draining HP.",
                (
                    "er:goods:2001100", "er:goods:2009307", "er:goods:2020001", "er:goods:15020",
                    "er:goods:2020023", "er:goods:2001105",
                ),
            ),
            Chapter(
                "本篇的伤龙油脂", "Dragonwound Grease in the Base Game",
                "本篇就能制作伤龙油脂，配方在古龙信徒的制作笔记【３】。根脂、野兽血液和普通碎石各取一份，留着尖锐碎石做幽影之地的鱼叉。",
                "Ancient Dragon Apostle's Cookbook [3] covers Dragonwound Grease. Use one each of Root Resin, "
                "Beast Blood and regular Gravel Stone, saving Sharp Gravel Stone for harpoons in the Realm of "
                "Shadow.",
                ("er:goods:1480", "er:goods:9403", "er:goods:20775", "er:goods:15030", "er:goods:20855"),
            ),
            Chapter(
                "变身前的龙骑士防具", "Drake Knight Armor Before Transformation",
                "想穿着龙骑士防具使用龙飨祷告，可以保留头盔和铠甲，原版与轻装各有一件。要用心脏变身，臂甲和腿甲也得卸下。",
                "Both the helm and chest piece in the Drake Knight set have altered versions. If you switch from "
                "armored casting to a heart transformation, take off the gauntlets and greaves too.",
                (
                    "er:protector:60000", "er:protector:61000", "er:protector:60100", "er:protector:61100",
                    "er:protector:60200", "er:protector:60300",
                ),
            ),
            Chapter(
                "埃贡套装的轻装选择", "Altered Pieces of Igon's Set",
                "搭配埃贡的大弓时，头盔和铠甲各有一件轻装，每件都比原款轻 0.3。手脚两栏对应埃贡臂甲和埃贡腰巾。",
                "The altered versions of Igon's Helm and Igon's Armor each weigh 0.3 less than the originals. His "
                "gauntlets and loincloth fill the arm and leg slots.",
                (
                    "er:protector:5100000", "er:protector:5101000", "er:protector:5100100", "er:protector:5101100",
                    "er:protector:5100200", "er:protector:5100300",
                ),
            ),
            Chapter(
                "碎石圣印记、埃贡的大弓与高地斧的强化", "Upgrading the Seal, Greatbow and Axe",
                "碎石圣印记、埃贡的大弓和高地斧能强化到 +25。普通锻造石【８】到 +24，古龙岩锻造石用在最后一级。",
                "The Gravel Stone Seal, Igon's Greatbow and Highland Axe go to +25. Smithing Stone [8] takes them "
                "to +24, leaving the last level for an Ancient Dragon Smithing Stone.",
                (
                    "er:goods:10100", "er:goods:10101", "er:goods:10102", "er:goods:10103", "er:goods:10104",
                    "er:goods:10105", "er:goods:10106", "er:goods:10107", "er:goods:10140",
                ),
            ),
            Chapter(
                "龙飨印记与猎龙兵器的强化", "Somber Upgrades for the Seal and Hunting Weapons",
                "龙飨印记、猎龙大刀、花岩槌和土龙鳞剑的强化上限是 +10。前九级用对应编号的失色锻造石，最后用古龙岩失色锻造石。",
                "The Dragon Communion Seal, Dragon-Hunter's Great Katana, Flowerstone Gavel and Magma Wyrm's "
                "Scalesword reach +10. Use numbered Somber Smithing Stones through +9 and a Somber Ancient Dragon "
                "Smithing Stone for the last step.",
                (
                    "er:goods:10160", "er:goods:10161", "er:goods:10162", "er:goods:10163", "er:goods:10164",
                    "er:goods:10165", "er:goods:10166", "er:goods:10167", "er:goods:10200", "er:goods:10168",
                ),
            ),
        ),
    ),
    Collection(
        "raining-magic", "箭雨、星雨与火焰雨", "Rain of Arrows, Stars and Fire",
        "创星雨让星光从云中持续落下，流星雨射出的六道流星会追踪敌人。",
        "Rain of Arrows falls on a foe, Founding Rain of Stars showers an area beneath a dark cloud, and Rain of "
        "Fire forms over a target. Star Shower sends six stars after the target instead.",
        (
            Chapter(
                "对空射击与箭雨战灰", "Sky Shot and Rain of Arrows",
                "对空射击仰弓射出一箭，箭雨让多支箭从敌人头顶落下。两枚战灰的武器范围不同，前者写明小弓和长弓，后者还包括大弓，选弓时也要看它能否更换战技。",
                "Sky Shot drops one arrow from a light bow or bow, while Rain of Arrows also lists greatbows and "
                "drops a volley. Check whether the individual bow accepts a different skill.",
                ("er:gem:40500", "er:skill:405", "er:gem:40600", "er:skill:406"),
            ),
            Chapter(
                "狮子大弓与拉塔恩的骤雨", "Lion Greatbow and Radahn's Rain",
                "碎星的追忆能换狮子大弓，拉塔恩的骤雨就是它的专用战技。它用大箭，想配将军自己的箭，可以在弓的说明里找到「拉塔恩的矛」。",
                "Trade the Remembrance of the Starscourge for the Lion Greatbow to use its unique skill, Radahn's "
                "Rain. It fires great arrows, and the bow's description singles out Radahn's Spear.",
                ("er:weapon:42000000", "er:skill:1169", "er:goods:2951", "er:npc:904730000"),
            ),
            Chapter(
                "能放箭雨和落雷的骨灰", "Spirit Ashes for Arrows and Lightning",
                "英灵地下墓地的奥加能回应咆哮，战斗中有一次降下重力箭雨的机会。想召来会落雷战技的帮手，可以改选「古龙骑士」克里斯托福。",
                "Look in the War-Dead Catacombs for Redmane Knight Ogha, who can answer a roar with a one-time "
                "rain of gravity arrows. Ancient Dragon Knight Kristoff uses the Thunderbolt skill.",
                ("er:goods:257000", "er:place:30160", "er:goods:256000"),
            ),
            Chapter(
                "创星雨和天降魔力", "Founding Rain of Stars and Magic Downpour",
                "创星雨要智力 52、两格记忆，蓄力提高威力。智力 15 就能用一格的天降魔力，蓄力让魔力球下得更久，拾取线索在湖之利耶尼亚的书斋入口一带。",
                "Founding Rain of Stars needs 52 Intelligence and two slots, with extra power when charged. Near "
                "the Study Hall Entrance in Liurnia, look for Magic Downpour, a one-slot spell at 15 Intelligence "
                "that lasts longer when charged.",
                ("er:goods:4210", "er:goods:4370", "er:place:341100"),
            ),
            Chapter(
                "追向目标的三种流星", "Three Star Sorceries That Pursue a Target",
                "辉石流星、流星雨、毁灭流星分别发出 3、6、12 道流星，所需智力依次是 12、24、43。教室卷轴里记着流星雨，想看辉石流星也可以召唤辉石魔法师。",
                "Glintstone Stars, Star Shower and Stars of Ruin fire 3, 6 and 12 stars at 12, 24 and 43 "
                "Intelligence respectively. The Conspectus Scroll teaches Star Shower, while the Glintstone "
                "Sorcerer Ashes let you see Glintstone Stars in action.",
                ("er:goods:4040", "er:goods:4050", "er:goods:4220", "er:goods:8850", "er:goods:218000"),
            ),
            Chapter(
                "飞散结晶和结晶杖", "Crystal Release and Crystal Staves",
                "飞散结晶需要智力 41，先把结晶块升到空中，再大范围洒下碎片。到学院结晶洞窟找这道魔法时，也可以对照结晶杖和腐败结晶杖，两者都强化结晶人的魔法。",
                "Crystal Release lifts a mass of crystal and showers an area with shards at 41 Intelligence. Look "
                "in Academy Crystal Cave for this Crystalian spell and compare the Crystal Staff and Rotten "
                "Crystal Staff for a boost.",
                ("er:goods:4510", "er:place:31060", "er:weapon:33040000", "er:weapon:33270000"),
            ),
            Chapter(
                "智力 41 时用哪根杖放飞散结晶", "Casting Crystal Release at 41 Intelligence",
                "结晶杖和腐败结晶杖都要力气 8、智力 48。刚够放飞散结晶时，可以先用力气 6、智力 28 的学院辉石杖。只想试智力 12 的辉石流星，力气 6、智力 10 的辉石杖就够了。",
                "Both crystal staves need 8 Strength and 48 Intelligence. At 41 Intelligence you can use "
                "the Academy Glintstone Staff, which needs 6 Strength and 28 Intelligence. For Glintstone "
                "Stars at 12 Intelligence, the Glintstone Staff needs 6 Strength and 10 Intelligence.",
                ("er:weapon:33200000", "er:weapon:33000000", "er:goods:9101"),
            ),
            Chapter(
                "两种持续施展的陨石", "Sustaining a Meteor Shower",
                "陨石要智力 30 和一格记忆，耶罗·亚尼斯坑道的艾丝缇陨石则要智力 55 和两格。两种魔法都能持续施展，陨石杖能强化这类重力魔法。",
                "Meteorite needs 30 Intelligence and a single slot, while Meteorite of Astel from Yelough Anix "
                "Tunnel needs 55 and two. Both can be sustained, and the Meteorite Staff strengthens gravity "
                "sorceries.",
                ("er:goods:4700", "er:goods:4701", "er:weapon:33250000", "er:place:32110"),
            ),
            Chapter(
                "落地的双月与飞向对手的满月", "Moons That Fall or Fly at a Foe",
                "双月骑士的追忆能换蕾菈娜的双月，智力 72 能让两轮月亮先后落地，蕾娜菈的满月和菈妮的暗月则朝敌人飞去。满月女王的追忆能换蕾娜菈的魔法或强化满月魔法的卡利亚权杖，权杖自带的「转啊转」不能替换。",
                "Rellana's Twin Moons from the Twin Moon Knight's remembrance drop in turn at 72 Intelligence, "
                "while Rennala's Full Moon and Ranni's Dark Moon fly at a foe. The Full Moon Queen's remembrance "
                "offers Rennala's spell or the Carian Regal Scepter, which boosts full moon sorceries and has "
                "Spinning Weapon as a fixed skill.",
                (
                    "er:goods:2004320", "er:goods:2002903", "er:goods:4360", "er:goods:4361", "er:goods:2959",
                    "er:weapon:33090000", "er:skill:120", "er:gem:12000",
                ),
            ),
            Chapter(
                "萨赞的火焰雨与巨人火焰", "Salza's Rain of Fire and Giants' Flame",
                "萨赞的火焰雨要信仰 52，蓄力会增强威力，去幽影城西边城墙一带找。巨人祷告书中的「火焰啊，倾注吧」向前掷出多颗火球，火焰巨人的追忆换来的「火焰啊，吞噬一切！」则在自己四周升起火柱。",
                "Find Salza's Rain of Fire near the West Rampart of Shadow Keep and charge it for extra power at "
                "52 Faith. The Giant's Prayerbook offers a volley of fireballs, while the fire giant's remembrance "
                "offers pillars that rise around you.",
                (
                    "er:goods:2007810", "er:place:210201", "er:goods:6020", "er:goods:8856", "er:goods:6120",
                    "er:goods:2961",
                ),
            ),
            Chapter(
                "光芒雨、光柱和黄金流星", "A Rain of Light, Pillars and Golden Stars",
                "信仰 27 能用熔炉百相之花召来光芒雨，米凯拉的光则要 72，光芒头冠能强化这道光柱。旋流从目标脚边接连生出光柱，艾尔登流星让黄金流星四散攻击。",
                "At 27 Faith a Crucible flower calls down a rain of light, while Light of Miquella requires 72 "
                "Faith and gains power from the Circlet of Light. Spira raises pillars at a foe's feet and Elden "
                "Stars scatters golden stars.",
                (
                    "er:goods:2006660", "er:goods:2006700", "er:protector:5272000", "er:goods:2007720",
                    "er:goods:6720",
                ),
            ),
            Chapter(
                "落在目标头上或向外爬窜的雷", "Lightning Above a Target or Across the Ground",
                "精准雷击能连续点打目标头顶，雷击朝前爬窜，古龙雷击向四周散开。读两本祷告书时留意蓄力的区别，古龙雷击扩大范围，死龙的追忆换来的死亡雷击则延长落雷时间。",
                "Repeat Honed Bolt over a target, send Lightning Strike forward or charge Ancient Dragons' "
                "Lightning Strike for a wider spread. Charging Death Lightning from the Lichdragon's remembrance "
                "makes the storm last longer.",
                (
                    "er:goods:6930", "er:goods:6920", "er:goods:6910", "er:goods:8864", "er:goods:8865",
                    "er:goods:5040", "er:goods:2960",
                ),
            ),
            Chapter(
                "雷枪命中后的落雷", "Lightning After a Spear Hits",
                "雷电枪与骑士雷电枪蓄力后，命中还能追加落雷。冰雷枪先刺入地面再向前放雷，带电则把雷击的中心留在自己身上。",
                "Charging Lightning Spear or Knight's Lightning Spear adds a bolt on impact. Frozen Lightning "
                "Spear strikes the ground before sending lightning forward, while Electrocharge releases repeated "
                "strikes around you.",
                ("er:goods:6900", "er:goods:2006900", "er:goods:6921", "er:goods:2006920"),
            ),
            Chapter(
                "从空中刺下或横扫的红雷", "Plunging and Sweeping with Red Lightning",
                "古龙雷枪从空中刺地，信仰 32 就能用，死龙的追忆换来的弗尔桑克斯的雷枪则要 46，能连续刺下两枪。想在空中横扫，兰斯桑克斯的刀需要信仰 40。",
                "Ancient Dragons' Lightning Spear plunges into the ground at 32 Faith, while Fortissax's Lightning "
                "Spear from the Lichdragon's remembrance strikes twice at 46. For a sweep from the air, Lansseax's "
                "Glaive takes 40 Faith.",
                ("er:goods:6940", "er:goods:6941", "er:npc:904510000", "er:goods:6950", "er:npc:904510600"),
            ),
            Chapter(
                "兵器战技的灵矛、泡泡与毒粉", "Spears, Bubbles and Poison from Weapon Skills",
                "死亡仪式矛让灵矛从天而降，众使者的长笛子吹出缓缓飘向目标的泡泡，配大头冠能强化泡泡战技。剧毒调香瓶的释放剧毒则让毒粉在大片范围内洒落。",
                "Death Ritual Spear rains down spectral spears, while the Envoy's Long Horn sends bubbles drifting "
                "at a foe with a boost from the Envoy Crown. The Deadly Poison Perfume Bottle scatters poison over "
                "a wide area.",
                (
                    "er:weapon:16120000", "er:skill:1024", "er:weapon:12160000", "er:skill:1004",
                    "er:protector:820000", "er:weapon:61540000", "er:skill:5490",
                ),
            ),
            Chapter(
                "落下的龙焰和旋身泼洒的熔岩", "Falling Dragonfire and a Spinning Magma Attack",
                "接肢飞龙的「敬请见证！」会在前方降下龙焰。熔岩刀的泼洒熔岩随旋身斩洒向四周，分岔舌手斧的龙形火焰会留在地面燃烧。",
                "The Grafted Dragon rains fire ahead with Bear Witness! Magma Shower on the Magma Blade scatters "
                "magma as you spin, while Dragonform Flame on the Forked-Tongue Hatchet leaves fire burning on the "
                "ground.",
                (
                    "er:weapon:21060000", "er:skill:1011", "er:goods:2950", "er:weapon:7050000", "er:skill:1172",
                    "er:weapon:14540000", "er:skill:5570",
                ),
            ),
            Chapter(
                "落雷战灰与两种专用雷击", "Thunderbolt and Two Unique Lightning Skills",
                "落雷战灰能让合适的兵器连续引雷，星兽半颚也能在远处连放重力雷电。花岩槌的花之龙雷还能暂时降低对手的雷属性减伤率。",
                "The Thunderbolt Ash of War gives compatible weapons repeatable strikes. Fallingstar Beast Jaw can "
                "repeat Gravity Bolt at range, while Flower Dragonbolt on the Flowerstone Gavel briefly lowers the "
                "target's lightning resistance.",
                (
                    "er:gem:21600", "er:skill:216", "er:weapon:23080000", "er:skill:1194", "er:weapon:11500000",
                    "er:skill:5380",
                ),
            ),
            Chapter(
                "米凯拉的光与拉塔恩的两把大剑", "Light of Miquella and Radahn's Two Greatswords",
                "神祇与王的追忆除了能换米凯拉的光，也能换两种拉塔恩的大剑。「王」的连斩伴随光柱，「光」则在跳起下砍后接上连续的光之追击。",
                "The Remembrance of a God and a Lord offers Light of Miquella or either of Radahn's greatswords. "
                "The Lord version pairs slashes with pillars of light, while the Light version follows a diving "
                "strike with repeated hits of light.",
                ("er:goods:2002907", "er:weapon:4530000", "er:skill:5150", "er:weapon:4550000", "er:skill:5580"),
            ),
            Chapter(
                "追踪箭、扇形箭和魔力大箭", "Homing Shots, Fans and Magic Greatarrows",
                "宿灵射击和骸骨弓的怨魂射击让箭追敌，安帕赫的长弓一次扇形射出八支箭。想用手杖射大箭，罗蕾塔的大弓射一支，罗蕾塔的绝招一次射四支。",
                "Enchanted Shot and the Bone Bow's Rancor Shot track enemies, while Ansbach's Longbow fires eight "
                "arrows in a fan. For greatarrows from a staff, Loretta's Greatbow shoots one and Loretta's "
                "Mastery fires four at once.",
                (
                    "er:gem:40400", "er:skill:404", "er:weapon:40500000", "er:skill:5600", "er:weapon:41510000",
                    "er:skill:5360", "er:goods:4380", "er:goods:4381",
                ),
            ),
            Chapter(
                "悬在身旁再追敌的魔力与怨魂", "Hovering Magic and Pursuing Spirits",
                "看门犬锡杖的魔法球从身旁自动飞向敌人，守护灵则跟着施法者分次放出怨魂。想直接放出追敌的怨魂群，可以比较召唤怨魂与古老死亡怨魂的智力、信仰需求。",
                "Watchdog's Staff creates floating orbs that seek enemies, while Watchful Spirit follows you and "
                "releases spirits in bursts. Compare the Intelligence and Faith requirements of Rancorcall and "
                "Ancient Death Rancor to send out a pursuing swarm directly.",
                ("er:weapon:23010000", "er:skill:1192", "er:goods:2007600", "er:goods:5000", "er:goods:5001"),
            ),
            Chapter(
                "小弓与连续射击", "Light Bows and Barrage",
                "短弓、混种小弓、红木短弓和竖琴弓自带连续射击，横持弓就能快速连发。复合弓的默认战技换成了拉满弓，适合想把力气用在一箭上的人。",
                "The Shortbow, Misbegotten Shortbow, Red Branch Shortbow and Harp Bow use Barrage to fire in rapid "
                "succession. For a single powerful shot the Composite Bow comes with Mighty Shot.",
                (
                    "er:weapon:40000000", "er:weapon:40010000", "er:weapon:40020000", "er:weapon:40030000",
                    "er:skill:401", "er:gem:40100", "er:weapon:40050000", "er:skill:402", "er:gem:40200",
                ),
            ),
            Chapter(
                "长弓的射程和箭种搭配", "Bow Range and Arrow Pairings",
                "要拉远距离可看滑轮弓，要快速连射可看黑弓。角弓给箭附加魔力，蛇弓附毒，黄金树弓则能用信仰提高箭的攻击力。",
                "The Pulley Bow favors range and the Black Bow rapid fire. The Horn Bow adds magic, the Serpent "
                "Bow adds poison and the Erdtree Bow scales arrow damage with Faith.",
                (
                    "er:weapon:41000000", "er:weapon:41010000", "er:weapon:41060000", "er:weapon:41070000",
                    "er:weapon:41020000", "er:weapon:41040000", "er:weapon:41030000",
                ),
            ),
            Chapter(
                "大弓、贯穿射击与埃贡的猎龙", "Greatbows, Piercing Shots and Igon's Drake Hunt",
                "大弓使用大箭，贯穿射击让大箭旋转着穿过敌人。想配合咆哮射出一箭，可以对照埃贡的大弓和单独的战灰「埃贡的猎龙」。",
                "Greatbows fire great arrows, and Through and Through spins one through an enemy. For a shot "
                "accompanied by a roar, compare Igon's Greatbow with the separate Ash of War for Igon's Drake "
                "Hunt.",
                (
                    "er:weapon:42040000", "er:weapon:42010000", "er:weapon:42030000", "er:skill:400",
                    "er:gem:40000", "er:weapon:42500000", "er:skill:4210", "er:gem:548000",
                ),
            ),
            Chapter(
                "弓箭护符与精密射击", "Bow Talismans and Precision Shots",
                "远箭护符管射程，硬箭护符管箭和弩箭的攻击力，远硬箭护符同时照顾两项。狙击弓护符强调的是精密射击，挑箭雨的配套时要分开看。",
                "Arrow's Reach extends range, Arrow's Sting boosts arrow and bolt damage, and Arrow's Soaring "
                "Sting covers both. The Sharpshot Talisman specifically rewards precision aiming.",
                (
                    "er:accessory:2100", "er:accessory:2150", "er:accessory:8070", "er:accessory:8150",
                    "er:goods:9102",
                ),
            ),
            Chapter(
                "兽骨箭、大箭与箭羽", "Bone Arrows, Great Arrows and Fletching",
                "3 根细小兽骨做 10 支兽骨箭，1 根粗大兽骨做 5 支兽骨大箭。做附箭羽的版本时，每批再用 1 根拨风羽毛，分别看流浪战士的第一和第十三本笔记。",
                "Turn 3 Thin Beast Bones into 10 Bone Arrows or 1 Hefty Beast Bone into 5 Bone Great Arrows. Add a "
                "Flight Pinion per batch for the fletched versions in Nomadic Warrior's Cookbooks 1 and 13.",
                (
                    "er:weapon:50110000", "er:weapon:50030000", "er:weapon:51060000", "er:weapon:51050000",
                    "er:goods:9300", "er:goods:9308", "er:goods:15340", "er:goods:15341", "er:goods:15060",
                    "er:goods:8500",
                ),
            ),
            Chapter(
                "火箭与雷箭配方", "Firebone and Lightningbone Arrows",
                "沿用每批 3 根细小兽骨的底料，兽骨火箭另加 1 只火星蝶，兽骨雷箭另加 1 朵雷电花。两种箭都有普通和附箭羽的配方。",
                "Start each batch with 3 Thin Beast Bones. Add one Smoldering Butterfly for fire or one "
                "Fulgurbloom for lightning, with the option to fletch either batch.",
                (
                    "er:weapon:50140000", "er:weapon:50130000", "er:goods:9321", "er:goods:20802",
                    "er:weapon:50210000", "er:weapon:50200000", "er:goods:9400", "er:goods:20652",
                ),
            ),
            Chapter(
                "魔力箭与圣箭配方", "Magicbone and Haligbone Arrows",
                "给角弓备魔力箭，每批除了细小兽骨还要 2 只辉石萤火虫。要换成圣箭，改用 2 朵金轮草，两种配方都可加箭羽。",
                "To stock a Horn Bow with Magicbone Arrows, add 2 Glintstone Fireflies to each batch of bones. "
                "Switch to 2 Golden Sunflowers for Haligbone Arrows, with the option to fletch either kind.",
                (
                    "er:weapon:50270000", "er:weapon:50260000", "er:goods:9342", "er:goods:20812",
                    "er:weapon:50290000", "er:weapon:50280000", "er:goods:9364", "er:goods:20683",
                ),
            ),
            Chapter(
                "毒箭与出血箭配方", "Poisonbone and Bloodbone Arrows",
                "蛇弓适合配毒箭，细小兽骨之外每批加 1 朵毒花。想换出血箭，用 1 朵血蔷薇，配方在流浪战士的第六本笔记。",
                "The Serpent Bow pairs well with poison arrows, which take one Poisonbloom per batch of bones. For "
                "Bloodbone Arrows, use one Bloodrose and the recipe in Nomadic Warrior's Cookbook 6.",
                (
                    "er:weapon:50160000", "er:weapon:50150000", "er:goods:9301", "er:goods:20650",
                    "er:weapon:50310000", "er:weapon:50300000", "er:goods:9302", "er:goods:20723",
                ),
            ),
            Chapter(
                "催眠箭与结冰箭配方", "Sleepbone and Coldbone Arrows",
                "每批催眠箭用 1 朵托莉娜睡莲，结冰箭用 3 个冰结晶木芽，另备相同的细小兽骨。催眠看法力斯的第二本笔记，结冰查辉石工匠的第七本。",
                "Alongside the bones, allow 1 Trina's Lily for sleep or 3 Rimed Crystal Buds for frost. See "
                "Fevor's Cookbook [2] for Sleepbone Arrows and Glintstone Craftsman's Cookbook [7] for Coldbone "
                "Arrows.",
                (
                    "er:weapon:50180000", "er:weapon:50170000", "er:goods:9422", "er:goods:20651",
                    "er:weapon:50330000", "er:weapon:50320000", "er:goods:9347", "er:goods:20751",
                ),
            ),
            Chapter(
                "腐败箭与诱惑箭配方", "Rotbone and Piquebone Arrows",
                "腐败箭要在细小兽骨之外加 1 只艾奥尼亚蝶。诱惑箭的配方在幽影之地的守墓者笔记里，另加 2 份凝固融泥和 1 片人骨碎片。",
                "Add 1 Aeonian Butterfly to the bones for Rotbone Arrows. For Piquebone Arrows, the Grave Keeper's "
                "recipe in the Realm of Shadow calls for 2 Congealed Putrescence and 1 Human Bone Shard alongside "
                "the bones.",
                (
                    "er:weapon:50350000", "er:weapon:50340000", "er:goods:9390", "er:goods:20801",
                    "er:weapon:50550000", "er:weapon:50540000", "er:goods:2009344", "er:goods:2020026",
                    "er:goods:15100",
                ),
            ),
            Chapter(
                "风暴羽毛、虹彩石与生音箭", "Stormwing, Rainbow Stone and Shattershard Arrows",
                "同样从 3 根细小兽骨做起，每批风暴羽毛兽骨箭配 1 根风暴鹰羽毛。虹彩石箭另用 3 个遗迹石，碎片生音箭用 2 颗崩解结晶。",
                "Each batch starts with 3 Thin Beast Bones. Add a Stormhawk Feather for Stormwing Bone Arrows, 3 "
                "Ruin Fragments for Rainbow Stone Arrows or 2 Cracked Crystals for Shattershard Arrows.",
                (
                    "er:weapon:50190000", "er:goods:9303", "er:goods:15430", "er:weapon:50220000", "er:goods:9305",
                    "er:goods:1760", "er:weapon:50230000", "er:goods:9322", "er:goods:20780",
                ),
            ),
            Chapter(
                "流星魔法的手杖和头冠", "Staves and Crowns for Star Sorceries",
                "毁灭流星是卢瑟特的起源魔法，他的头冠会强化这类魔法。卢瑟特的辉石杖重威力，亚兹勒的辉石杖重咏唱速度，这三件装备都会增加专注值消耗。",
                "Lusat's Glintstone Crown boosts his primeval sorceries, including Stars of Ruin. His staff favors "
                "power and Azur's favors cast speed, but all three increase FP costs.",
                ("er:protector:580000", "er:npc:111000", "er:weapon:33240000", "er:weapon:33230000"),
            ),
            Chapter(
                "火焰、光芒和雷击的圣印记", "Seals for Fire, Light and Lightning",
                "巨人圣印记强化巨人火焰，火焰骑士圣印记强化梅瑟莫之火，萨赞风帽提高的则是智力。要用旋流和王城古龙信仰的祷告，可以分别看螺旋树圣印记和碎石圣印记。",
                "The Giant's Seal boosts Giants' Flame and the Fire Knight's Seal boosts Messmer's flame, while "
                "Salza's Hood raises Intelligence. Compare the Spiraltree Seal for spiral incantations with the "
                "Gravel Stone Seal for Dragon Cult incantations.",
                (
                    "er:weapon:34020000", "er:weapon:34510000", "er:protector:5184000", "er:weapon:34520000",
                    "er:weapon:34030000",
                ),
            ),
            Chapter(
                "四枚圣印记的力气和信仰要求", "Strength and Faith for Four Seals",
                "力气 4 时，巨人圣印记要信仰 14，碎石圣印记要 18。力气 8 时，螺旋树圣印记要信仰 17，火焰骑士圣印记要 23。若差一点信仰，可选双指的传说或信仰瘤结晶露滴。",
                "At 4 Strength the Giant's Seal requires 14 Faith and the Gravel Stone Seal 18. At 8 "
                "Strength the Spiraltree Seal needs 17 Faith and the Fire Knight's Seal 23. The Two Fingers "
                "Heirloom or Faith-knot Crystal Tear can close a gap.",
                ("er:accessory:1090", "er:goods:11024", "er:goods:250"),
            ),
            Chapter(
                "用死王子杖施展怨魂魔法", "Casting Rancor Sorceries",
                "死王子杖要力气 6、智力和信仰各 18，强化死亡魔法。召唤怨魂只要智力 16、信仰 14，可先用辉石杖。想用一根杖兼放古老死亡怨魂和守护灵，可选力气 7、智力和信仰各 25 的无上远方杖，再满足各自的法术要求。",
                "The Prince of Death's Staff boosts death sorceries at 6 Strength and 18 each in "
                "Intelligence and Faith. Use a Glintstone Staff for Rancorcall at 16 Intelligence and 14 "
                "Faith. The Staff of the Great Beyond needs 7 Strength and 25 in both attributes to cast "
                "either kind of spell. Check each spell's requirements too.",
                ("er:weapon:33180000", "er:weapon:33510000", "er:goods:2002909"),
            ),
            Chapter(
                "梅瑟莫之火与古龙信仰防具", "Armor for Messmer's Flame and the Dragon Cult",
                "梅瑟莫头盔和火焰骑士铠甲强化梅瑟莫之火的祷告。换成死骑士防具，强化范围转向王城古龙信仰的战技与祷告。",
                "Messmer's helm and the Fire Knight Armor strengthen Messmer's fire incantations. The Death Knight "
                "pieces instead boost the skills and incantations of the Dragon Cult.",
                (
                    "er:protector:5220000", "er:protector:5221000", "er:protector:5180100", "er:protector:5200000",
                    "er:protector:5200100", "er:protector:5200200", "er:protector:5200300",
                ),
            ),
            Chapter(
                "光芒雨与熔炉防具", "Crucible Armor for a Rain of Light",
                "熔炉百相之花属于熔炉百相祷告，配套防具有斧形、树形和槌形头盔。两件铠甲都能对照轻装，臂甲和腿甲则是共用的部件。",
                "The flower that calls down light belongs to the Crucible incantations. Compare the axe, tree and "
                "hammer helms, the regular and altered chest pieces, and the shared gauntlets and greaves.",
                (
                    "er:protector:570000", "er:protector:571000", "er:protector:5310000", "er:protector:570100",
                    "er:protector:572100", "er:protector:571100", "er:protector:573100", "er:protector:570200",
                    "er:protector:570300",
                ),
            ),
            Chapter(
                "魔法、祷告和战技的护符", "Talismans for Spells and Skills",
                "魔法师球与魔法师块护符强化魔法，两种立誓布强化祷告，壶碎片侧重战技。要缩短咏唱选拉达冈的肖像，想强化蓄力出手则看葛孚雷的肖像。",
                "Compare the two Graven talismans for sorceries, the Canvas talismans for incantations and jar "
                "shards for skills. Radagon Icon speeds up casting, while Godfrey Icon favors charging spells and "
                "skills.",
                (
                    "er:accessory:3000", "er:accessory:3001", "er:accessory:3040", "er:accessory:3050",
                    "er:accessory:1230", "er:accessory:1231", "er:accessory:3070", "er:accessory:3090",
                ),
            ),
            Chapter(
                "专注值与记忆空格", "FP and Memory Slots",
                "卡利亚徽章节省战技的专注值，源辉石刀节省施法的专注值但会减少血量上限。三种粪金龟分别对应战技、魔法和祷告，都会增加承伤，需要多带几道法术则看记忆石和诺克史黛拉之月。",
                "The Carian Filigreed Crest saves FP on skills and the Primal Glintstone Blade on spells at a cost "
                "to maximum HP. The three scarabs trade defense for FP savings, while Memory Stones and the Moon "
                "of Nokstella add spell slots.",
                (
                    "er:accessory:6020", "er:accessory:3080", "er:protector:1900000", "er:protector:1902000",
                    "er:protector:1901000", "er:goods:10030", "er:accessory:1140",
                ),
            ),
            Chapter(
                "普通弓与圣印记的强化", "Standard Upgrades for Bows and Seals",
                "短弓、长弓、大弓，辉石杖、学院辉石杖、死王子杖，以及巨人、火焰骑士、螺旋树和碎石圣印记都能强化到 +25。普通锻造石每档覆盖三级，最后一级另用古龙岩锻造石。",
                "The Shortbow, Longbow, Greatbow, Glintstone Staff, Academy Glintstone Staff, Prince of Death's "
                "Staff and all four seals reach +25. Each grade of "
                "Smithing Stone covers three levels, with an Ancient Dragon Smithing Stone for the last step.",
                (
                    "er:goods:10100", "er:goods:10101", "er:goods:10102", "er:goods:10103", "er:goods:10104",
                    "er:goods:10105", "er:goods:10106", "er:goods:10107", "er:goods:10140",
                ),
            ),
            Chapter(
                "狮子大弓与结晶杖的强化", "Somber Upgrades for the Lion Greatbow and Crystal Staves",
                "狮子大弓、死亡仪式矛、两根结晶杖、卡利亚权杖、无上远方杖和卢瑟特、亚兹勒的辉石杖能强化到 +10，前九级用失色锻造石，最后用古龙岩失色锻造石。陨石杖没有后续强化档位。",
                "The Lion Greatbow, Death Ritual Spear, both crystal staves, Carian Regal Scepter, Staff of the "
                "Great Beyond and the staves of Lusat and Azur go to +10 using the nine numbered "
                "Somber Smithing Stones and a Somber Ancient Dragon Smithing Stone. The Meteorite Staff has no "
                "upgrade levels.",
                (
                    "er:goods:10160", "er:goods:10161", "er:goods:10162", "er:goods:10163", "er:goods:10164",
                    "er:goods:10165", "er:goods:10166", "er:goods:10167", "er:goods:10200", "er:goods:10168",
                ),
            ),
        ),
    ),
)
