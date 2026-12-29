"""Thematic reading paths through the original game's canonical articles."""

from .topic_collection_model import Chapter, Collection


FACTIONS: tuple[Collection, ...] = (
    Collection(
        "aspects-of-the-crucible", "熔炉百相与熔炉骑士装备", "Aspects of the Crucible and Crucible Knight Gear",
        "用角突进，用喉囊喷火。想展翼俯冲，可给武器装上百相之羽。",
        "All five Crucible incantations require 27 Faith. Horns drives you forward and Breath lets you "
        "breathe fire. The winged charge comes from a weapon skill.",
        (
            Chapter(
                "角、尾与喉囊", "Horns, Tail and Breath",
                "角、尾、喉囊分别要18、20、28专注值。蓄力能延长角的突进距离、加重尾扫或延长吐息。"
                "角可从史东薇尔的通城隧道附近查起，尾看宁姆格福的熔炉骑士，喉囊查火山官邸一带。",
                "Horns, Tail and Breath cost 18, 20 and 28 FP respectively. Charge Horns to travel farther, "
                "Tail to hit harder or Breath to sustain the flames. Look "
                "near Castleward Tunnel for Horns, a Crucible Knight in Limgrave for Tail and Volcano Manor "
                "for Breath.",
                ("er:goods:7510", "er:goods:7500", "er:goods:7520", "er:npc:902500301", "er:place:6100901",
                 "er:place:16000", "er:place:100002"),
            ),
            Chapter(
                "幽影之地的针与花", "Thorns and Bloom in the Realm of Shadow",
                "熔炉百相之针消耗14专注值，让你滚进敌群，蓄力能多滚几次。熔炉百相之花消耗23专注值，"
                "从胸前唤来光雨，蓄力提升威力。前者见于黄金河马，后者可从峡谷北方附近找起。",
                "Charge Thorns (14 FP) to roll through a crowd more times, or charge Bloom (23 FP) to strengthen its shower "
                "of light. The Golden Hippopotamus bears the thorns. Look near Ravine North for the flower.",
                ("er:goods:2006650", "er:goods:2006660", "er:npc:905010000", "er:place:690014"),
            ),
            Chapter(
                "展翼突击与双头剑回旋", "Wings on Swords and Twinblades",
                "黑骑士艾瑞德的战灰能让剑和能突刺的长柄武器展翼突击，特大型武器除外。"
                "普通双头剑要10力气、18灵巧，黑铁双头剑要18力气、15灵巧、13信仰。"
                "两把装上熔炉百相之羽后都是回旋突击，原有的回旋斩是另一招。",
                "Black Knight Edredd’s Ash of War grants a flying charge to swords and thrusting polearms, "
                "excluding colossal weapons. The Twinblade needs 10 Strength and 18 Dexterity. The Black "
                "Steel Twinblade needs 18 Strength, 15 Dexterity and 13 Faith. On both, the charge spins, "
                "distinct from their default Spinning Slash.",
                ("er:gem:200100", "er:skill:2001", "er:npc:905840500", "er:weapon:10510000", "er:skill:103",
                 "er:gem:10300", "er:weapon:10000000"),
            ),
            Chapter(
                "两把双头剑怎么装百相之羽", "Fitting Crucible Wings to Two Twinblades",
                "想轮流试用两把双头剑，拿到砥石小刀后就能在赐福换战灰。想让两把剑同时保留熔炉百相之羽，"
                "可带失力战灰找铁匠修古复制。",
                "Use the Whetstone Knife at a grace to swap the Ash of War between twinblades. To keep "
                "Crucible Wings on both blades at once, bring a Lost Ash of War to Smithing Master Hewg.",
                ("er:goods:8590", "er:goods:10070", "er:npc:121300"),
            ),
            Chapter(
                "奥陶琵斯大剑与熔炉角盾", "Ordovis’s Greatsword and the Crucible Hornshield",
                "大剑要25力气，蓄力后把旋转的剑身砸向地面。角盾要26力气，自带固定的盾牌冲击。同名战灰供其他合适的盾使用。",
                "The greatsword needs 25 Strength. Charge its spinning slam for more power. The hornshield "
                "needs 26 Strength and has a fixed Shield Bash. The matching Ash of War is for other "
                "compatible shields.",
                ("er:weapon:3060000", "er:skill:1198", "er:npc:902500300", "er:weapon:32030000",
                 "er:skill:300", "er:gem:30000"),
            ),
            Chapter(
                "志留亚的树矛与泥盆亚的大槌", "Siluria’s Tree and Devonia’s Hammer",
                "志留亚的树矛在深根底层，蓄力突刺能向前放出漩涡。泥盆亚的大槌要30力气，蓄力强化的是落地冲击。",
                "Siluria’s Tree comes from Deeproot Depths. Charge its thrust to launch a vortex. Devonia’s "
                "Hammer needs 30 Strength and turns the spin into a ground impact that grows stronger when "
                "charged.",
                ("er:weapon:17020000", "er:skill:1009", "er:npc:902500600", "er:place:12030",
                 "er:weapon:23500000", "er:skill:5180"),
            ),
            Chapter(
                "斧形铠、树形铠与轻装", "Axe and Tree Armor, Regular and Altered",
                "斧形对应奥陶琵斯，树形对应志留亚。两款铠甲改成轻装后仍强化熔炉百相祷告，配重时可以对照四件上身防具。",
                "The axe marks Ordovis’s knights and the tree marks Siluria’s. Both altered chest pieces "
                "still strengthen Crucible incantations. Compare the four weights when fitting the set.",
                ("er:protector:570100", "er:protector:572100", "er:protector:571100", "er:protector:573100"),
            ),
            Chapter(
                "三种头盔与共用护具", "Three Helms, Shared Gauntlets and Greaves",
                "除了斧形盔和树形盔，幽影之地还有泥盆亚的槌形盔。三种头盔、臂甲和腿甲都能强化熔炉百相祷告。",
                "The Realm of Shadow adds Devonia’s Hammer-Helm to the Axe and Tree Helms. All three helms, "
                "the gauntlets and the greaves strengthen Crucible incantations.",
                ("er:protector:570000", "er:protector:571000", "er:protector:5310000",
                 "er:protector:570200", "er:protector:570300"),
            ),
            Chapter(
                "熔炉护符的防护与代价", "Crucible Talismans and Damage Taken",
                "鳞防致命一击，瘤减轻头部射击的损伤与冲击。羽改善翻滚，薄翼改善后跃，两者都会增加受伤。熔炉全护符一并保留这些利弊。",
                "The Scale softens critical hits and the Knot reduces headshot damage and impact. The Feather "
                "improves rolls and the Fine Feather improves backsteps, both at a cost in damage taken. All "
                "Crucibles combines the benefits and the drawback.",
                ("er:accessory:4060", "er:accessory:4110", "er:accessory:4070", "er:accessory:8010",
                 "er:accessory:8240"),
            ),
            Chapter(
                "祷告与蓄力的配套护符", "Talismans for Casting and Charging",
                "角、尾、喉囊、针和花都要27信仰，缺信仰可戴双指的传说。力气有4就可配自带无战技的指头圣印记。"
                "两种立誓布提高祷告威力，拉达冈的肖像缩短施法时间。想加强蓄力施法或蓄力战技，再看葛孚雷的肖像。",
                "All five Aspects require 27 Faith. The Two Fingers Heirloom raises Faith. With 4 Strength "
                "you can use a Finger Seal with No Skill. The Canvas Talismans boost incantations and Radagon "
                "Icon shortens casting time. Godfrey Icon is the option for charged spells and skills.",
                ("er:weapon:34000000", "er:skill:10", "er:accessory:3040", "er:accessory:3050",
                 "er:accessory:3070", "er:accessory:3090", "er:accessory:1090"),
            ),
            Chapter(
                "能使出熔炉力量的灵魂", "Spirits with Crucible Powers",
                "黑骑士安卓斯和修都能运用熔炉的力量，修持双头剑。想让同伴从空中射箭，可改召唤背生羽翼的混种。",
                "Both Black Knight Commander Andreas and Captain Huw wield the power of the Crucible. Huw "
                "fights with a twinblade. For arrows from the air, summon the Winged Misbegotten instead.",
                ("er:goods:2208000", "er:goods:2209000", "er:goods:210000", "er:goods:8158"),
            ),
            Chapter(
                "骑士兵器与角盾的失色锻造石", "Somber Stones for the Knights’ Weapons and Shield",
                "奥陶琵斯大剑、志留亚的树矛、泥盆亚的大槌和熔炉角盾都可升至＋10。失色锻造石按编号逐级使用，＋9之后用古龙岩失色锻造石。",
                "Ordovis’s Greatsword, Siluria’s Tree, Devonia’s Hammer and the Crucible Hornshield all reach "
                "+10. Follow the numbered Somber Smithing Stones to +9, then use a Somber Ancient Dragon "
                "Smithing Stone.",
                ("er:goods:10160", "er:goods:10161", "er:goods:10162", "er:goods:10163", "er:goods:10164",
                 "er:goods:10165", "er:goods:10166", "er:goods:10167", "er:goods:10200", "er:goods:10168"),
            ),
            Chapter(
                "黑铁双头剑与指头圣印记的锻造石", "Smithing Stones for the Twinblade and Finger Seal",
                "想轮流使出展翼突击和百相祷告，可把黑铁双头剑与指头圣印记分开强化。两者都用普通锻造石升到＋24，再用古龙岩锻造石升到＋25。",
                "If you switch between the winged charge and Crucible incantations, upgrade the Black Steel "
                "Twinblade and Finger Seal separately. Both use regular Smithing Stones to +24 and an Ancient "
                "Dragon Smithing Stone for +25.",
                ("er:goods:10100", "er:goods:10101", "er:goods:10102", "er:goods:10103", "er:goods:10104",
                 "er:goods:10105", "er:goods:10106", "er:goods:10107", "er:goods:10140"),
            ),
        ),
    ),
    Collection(
        "saint-trinas-sleep", "托莉娜的催眠与永眠", "St. Trina’s Sleep and Eternal Sleep",
        "托莉娜剑和烛火能催眠，托莉娜暗剑和休里耶的暗针能引发永眠。",
        "The Sword of St. Trina and her torch inflict sleep. The Velvet Sword and Thiollier’s Hidden Needle "
        "inflict eternal sleep. Each lily also has its own pots and greases.",
        (
            Chapter(
                "两把直剑与两种烟雾", "Straight Swords and Their Mists",
                "两把剑都要10力气、12灵巧和14智力。托莉娜剑在盖利德有线索，暗剑则可从大洞的十字记号附近找起。前者放出催眠烟雾，后者放出永眠烟雾。",
                "Both swords need 10 Strength, 12 Dexterity and 14 Intelligence. Look in Caelid for the Sword "
                "of St. Trina and near Fissure Cross for the Velvet Sword. Their mists inflict sleep and "
                "eternal sleep respectively.",
                ("er:weapon:2190000", "er:skill:1023", "er:weapon:2510000", "er:skill:5110",
                 "er:place:220002"),
            ),
            Chapter(
                "烛火横扫与暗针追击", "A Sweeping Flame and a Needle Follow-Up",
                "烛火要14信仰，适合向前横扫。暗针要22灵巧、15智力，永恒沉眠的追击对催眠和永眠都有效。附近有人陷入催眠时，托莉娜的微笑能提升攻击力。",
                "The torch needs 14 Faith and sweeps flame ahead. The needle needs 22 Dexterity and 15 "
                "Intelligence. Sleep Evermore rewards a follow-up against either kind of sleep. St. Trina’s "
                "Smile raises attack power when sleep takes hold nearby.",
                ("er:weapon:24040000", "er:skill:1195", "er:weapon:21500000", "er:skill:5210",
                 "er:accessory:8160"),
            ),
            Chapter(
                "催眠壶与永眠壶", "Sleep Pots and Eternal Sleep Pots",
                "法力斯笔记第一册用托莉娜睡莲和蘑菇各一份，配龟裂壶。托莉娜信徒笔记第一册换成深紫睡莲、白肉蘑菇和仪式壶。弱小的敌人陷入永眠后可能不再醒来。",
                "Fevor’s first book pairs one Trina’s Lily and one Mushroom in a Cracked Pot. The disciple’s "
                "first book uses a Deep-Purple Lily and Whiteflesh Mushroom in a Ritual Pot. Weak foes may "
                "never wake from eternal sleep.",
                ("er:goods:20651", "er:goods:20760", "er:goods:9500", "er:goods:9420", "er:goods:640",
                 "er:goods:2020014", "er:goods:2020003", "er:goods:9501", "er:goods:2009326",
                 "er:goods:2000740"),
            ),
            Chapter(
                "两种油脂与附绳配方", "Greases and Drawstring Recipes",
                "两本第二册都教油脂。催眠用根脂和托莉娜睡莲，永眠用瘤脂和深紫睡莲。各加一条绳索可快速涂抹，持续时间较短。",
                "Both second volumes cover grease. Pair Root Resin with Trina’s Lily for sleep or Knot Resin "
                "with a Deep-Purple Lily for eternal sleep. Adding a length of String speeds up application "
                "but shortens the effect.",
                ("er:goods:1450", "er:goods:1550", "er:goods:9422", "er:goods:20775", "er:goods:2001450",
                 "er:goods:2001550", "er:goods:2009345", "er:goods:2020004", "er:goods:15400"),
            ),
            Chapter(
                "兽骨催眠箭与弩箭", "Sleepbone Arrows and Bolts",
                "按法力斯笔记第二册，一朵托莉娜睡莲配三根细小兽骨可做十支箭，带箭羽的另加一根拨风羽毛。"
                "8力气、10灵巧可用短弓连续射击。做十支弩箭只需一朵睡莲和两根骨，"
                "可配格密尔火山的滑轮弩，力气、灵巧各16就能一扣连发。",
                "Fevor’s Cookbook [2] uses one Trina’s Lily and three Thin Beast Bones for ten arrows, "
                "plus a Flight Pinion for fletching. Fire them with Barrage on a Shortbow at 8 Strength "
                "and 10 Dexterity. Ten bolts take one lily and two bones. At 16 Strength and 16 Dexterity, "
                "the Pulley Crossbow from Mt. Gelmir fires a burst with one pull.",
                ("er:weapon:50180000", "er:weapon:50170000", "er:weapon:52180000", "er:goods:15340",
                 "er:goods:15060", "er:goods:8500", "er:weapon:40000000", "er:skill:401",
                 "er:weapon:43050000", "er:place:63001"),
            ),
            Chapter(
                "召唤深眠之箭朵罗雷丝", "Summoning Dolores the Sleeping Arrow",
                "朵罗雷丝用小弓射托莉娜箭。想请她同行，找赛尔维斯的傀儡条目。人物页与可召唤的傀儡分开收录。",
                "Dolores shoots St. Trina’s Arrows from a shortbow. For a companion, look for Seluvis’s "
                "puppet. Her character and the puppet you can summon have separate entries.",
                ("er:goods:262000", "er:npc:136400", "er:npc:130700", "er:goods:8158"),
            ),
            Chapter(
                "半梦树枝与魅惑树枝", "Lulling and Bewitching Branches",
                "托莉娜信徒笔记第三册用蜜血木芽、玉露、野兽角各一份做半梦树枝，给自己累积催眠并回复专注值。法力斯笔记第三册用米凯拉睡莲和圣血木芽做魅惑树枝，目标是敌人。",
                "The disciple’s third book uses one each of Nectarblood Burgeon, Dewgem and Beast Horn to "
                "restore FP while building sleep on yourself. Fevor’s third book pairs Miquella’s Lily with a "
                "Sacramental Bud to charm a foe.",
                ("er:goods:2000910", "er:goods:2009334", "er:goods:2020015", "er:goods:2020005",
                 "er:goods:2015000", "er:goods:3350", "er:goods:9421", "er:goods:20653", "er:goods:20753"),
            ),
            Chapter(
                "催眠苔药与消减量表的法术", "Boluses and Spells to Reduce Buildup",
                "流浪战士笔记第16册用赫帕草、洞窟苔藓和眠卵制药。6力气、17智力可用辉石杖施放镇定，"
                "消减自身催眠与发狂量表。4力气、12信仰可用指头圣印记施放王之疗愈，兼顾身边队友。"
                "若有7力气、25智力和25信仰，用无上远方杖就能施放这两招。",
                "Nomadic Warrior’s Cookbook [16] combines Herba, Cave Moss and a Slumbering Egg. With 6 "
                "Strength and 17 Intelligence, cast Lucidity with a Glintstone Staff for sleep and madness. "
                "A Finger Seal at 4 Strength and 12 Faith lets Lord’s Aid reach allies too. The Staff of "
                "the Great Beyond casts both at 7 Strength, 25 Intelligence and 25 Faith.",
                ("er:goods:930", "er:goods:9329", "er:goods:20690", "er:goods:20840", "er:goods:15120",
                 "er:goods:8947", "er:goods:4480", "er:goods:6441", "er:weapon:33000000",
                 "er:weapon:34000000", "er:weapon:33510000"),
            ),
            Chapter(
                "理智角饰品与斑斓项链", "Clarifying Horn Charms and Mottled Necklaces",
                "理智度关系到对催眠与发狂的抵抗。只补理智可看角饰品，想同时补免疫力和健壮度则看斑斓项链，两组都有本篇的＋1和幽影之地的＋2。",
                "Focus helps resist sleep and madness. The horn charm concentrates on Focus, while the "
                "necklace also raises Immunity and Robustness. Both have a +1 variant in the base game and a "
                "+2 in the Realm of Shadow.",
                ("er:accessory:1180", "er:accessory:1181", "er:accessory:7060", "er:accessory:1200",
                 "er:accessory:1201", "er:accessory:7080"),
            ),
            Chapter(
                "提升理智度的盾", "Shields That Raise Focus",
                "裂缝盾与罪人盾都要8力气。旋角盾另要10灵巧，也提升免疫力和健壮度。裂缝盾和旋角盾自带格挡，罪人盾自带盾牌冲击。",
                "The Rift Shield and Shield of the Guilty need 8 Strength. Spiralhorn also needs 10 Dexterity "
                "and raises Immunity and Robustness alongside Focus. Rift and Spiralhorn have Parry. The "
                "Shield of the Guilty has Shield Bash.",
                ("er:weapon:30110000", "er:weapon:30190000", "er:weapon:31170000", "er:skill:302",
                 "er:gem:30200", "er:skill:300", "er:gem:30000"),
            ),
            Chapter(
                "会降低理智度的防具", "Armor That Reduces Focus",
                "抵抗催眠时要留意老翁面具和三件黄金文身，前者用理智度换灵巧，后者换信仰。下列五件降神头具既降低理智度，也会减少露滴圣杯瓶的恢复量。",
                "When guarding against sleep, watch for the Okina Mask and Gold Tattoos. They trade Focus for "
                "Dexterity and Faith respectively. The five pieces of divine headgear here reduce both Focus "
                "and the healing from a Flask of Crimson Tears.",
                ("er:protector:872000", "er:protector:5340100", "er:protector:5340200",
                 "er:protector:5340300", "er:protector:5210000", "er:protector:5250000",
                 "er:protector:5252000", "er:protector:5253000", "er:protector:5290000"),
            ),
            Chapter(
                "理智肉干与白肉干", "Clarifying Cured Meat and White Cured Meat",
                "流浪战士笔记第23册记载两款理智肉干。五颗罗亚原种果实、一枚眠卵和一颗耶罗眼珠配肉片。换成白色肉片后，提升较小，持续更久。",
                "For the two recipes in Nomadic Warrior’s Cookbook [23], add five Rimed Rowa, a Slumbering "
                "Egg and an Eye of Yelough to a strip of meat. White Flesh gives a smaller boost for longer.",
                ("er:goods:1130", "er:goods:1330", "er:goods:9309", "er:goods:20722", "er:goods:20740",
                 "er:goods:15000", "er:goods:15160"),
            ),
            Chapter(
                "斑斓肉干的材料", "Ingredients for Dappled Meat",
                "要同时抵抗多种异常，可查流浪战士笔记第18册。每份用五颗黄金罗亚果实、一只蜕生蝶、一根芽角和一片肉。",
                "Nomadic Warrior’s Cookbook [18] covers the broader resistance boost. Both recipes take five "
                "Golden Rowa, one Nascent Butterfly, one Budding Horn and a strip of meat.",
                ("er:goods:1140", "er:goods:1340", "er:goods:9327", "er:goods:20721", "er:goods:20800",
                 "er:goods:15050"),
            ),
            Chapter(
                "休里耶的秘药与剧毒调香瓶", "Thiollier’s Concoction and Poison Perfume",
                "把穆尔托付的黑色浓浆交给通柱坡的十字记号旁的休里耶，再询问秘药。秘药对常人致命。休里耶另有一把剧毒调香瓶，需18感应，战技能大范围撒毒。",
                "Deliver Moore’s Black Syrup to Thiollier at Pillar Path Cross and ask about his concoction. "
                "Drinking it is fatal to ordinary people. His Deadly Poison Perfume Bottle requires 18 Arcane "
                "and its skill sprays poison over a wide area.",
                ("er:goods:2008019", "er:npc:141500", "er:npc:141900", "er:place:681001",
                 "er:goods:2002140", "er:weapon:61540000", "er:skill:5490"),
            ),
            Chapter(
                "龙飨女巫的夜间分支", "The Dragon Communion Priestess at Night",
                "按支线指引，夜里是否交出秘药会改变击败贝勒后的走向。未交药可查女巫心脏与自带花之龙雷的花岩槌，交药后则留意龙雷祷告和坦白后的古龙骨灰。",
                "The guide ties the outcome after Bayle to offering the concoction at night. Without it, look "
                "up the Priestess Heart and the Flowerstone Gavel with Flower Dragonbolt. With it, follow the "
                "dragonbolt incantation and the spirit ashes linked to confessing.",
                ("er:goods:2002100", "er:npc:140600", "er:place:684000", "er:npc:905120000",
                 "er:goods:2002020", "er:weapon:11500000", "er:skill:5380", "er:goods:2006910",
                 "er:goods:2215000"),
            ),
            Chapter(
                "石棺大洞与深紫花园", "Stone Coffin Fissure and the Garden of Deep Purple",
                "托莉娜的藏身所是本篇地点，幽影之地要从石棺大洞找深紫花园。融泥的追忆提到她的花蜜。支线指引提醒，数次吸取花蜜才能听到声音，每次都会死亡。",
                "St. Trina’s Hideaway is in the base game. In the Realm of Shadow, look for the Garden of "
                "Deep Purple in Stone Coffin Fissure. Her nectar appears in the Remembrance of Putrescence. "
                "The quest guide warns that hearing her voice takes repeated fatal doses.",
                ("er:goods:2002910", "er:place:22000", "er:npc:905020000", "er:place:220000",
                 "er:npc:140500", "er:place:6300600"),
            ),
            Chapter(
                "融泥骑士的追忆与武器", "The Putrescent Knight’s Remembrance",
                "拿融泥的追忆找恩雅，可换融泥大柴刀或魔法融泥漩。大柴刀要28力气、10灵巧、15感应，能累积冻伤，"
                "回旋断首可消耗精力连续追击。融泥漩需32智力、26信仰和两个记忆空格，花29专注值，命中后散出灵火。",
                "Trade the Remembrance of Putrescence with Enia. The cleaver needs 28 Strength, 10 Dexterity "
                "and 15 Arcane. It builds frost and Spinning Guillotine chains hits while stamina lasts. "
                "Vortex of Putrescence takes 32 Intelligence, 26 Faith, two slots and 29 FP to scatter "
                "ghostflame on impact.",
                ("er:weapon:8500000", "er:skill:5080", "er:goods:2006200", "er:npc:110200"),
            ),
            Chapter(
                "休里耶套装与托莉娜孤花", "Thiollier’s Set and St. Trina’s Blossom",
                "休里耶面具和普通上衣的银色编发取自托莉娜的形象，两件都提升感应。另有轻装上衣。若想略增专注值上限，可把头部防具换成托莉娜孤花。",
                "The mask and regular garb bear silver braids modeled on St. Trina. Both raise Arcane. There "
                "is a separate altered garb. Swap the mask for St. Trina’s Blossom for a small increase to "
                "maximum FP.",
                ("er:protector:5030000", "er:protector:5030100", "er:protector:5031100",
                 "er:protector:5030200", "er:protector:5030300", "er:protector:5300000"),
            ),
            Chapter(
                "催眠与永眠武器强化", "Upgrading Sleep and Eternal Sleep Weapons",
                "两把直剑、烛火和暗针都用失色锻造石，剧毒调香瓶、花岩槌和融泥大柴刀也一样。前九级用对应编号的石头，从＋9升至＋10用古龙岩失色锻造石。",
                "Both swords, the torch and the needle use Somber stones, as do the perfume bottle, "
                "Flowerstone Gavel and Putrescence Cleaver. Use the numbered stones through +9, then a Somber "
                "Ancient Dragon Smithing Stone for +10.",
                ("er:goods:10160", "er:goods:10161", "er:goods:10162", "er:goods:10163", "er:goods:10164",
                 "er:goods:10165", "er:goods:10166", "er:goods:10167", "er:goods:10200", "er:goods:10168"),
            ),
            Chapter(
                "提升理智度的盾如何强化", "Upgrading Shields That Raise Focus",
                "裂缝盾、旋角盾与罪人盾用普通锻造石，每档能升三级。最后一级需要古龙岩锻造石，强化上限为＋25。",
                "The Rift Shield, Spiralhorn Shield and Shield of the Guilty use regular Smithing Stones. "
                "Each grade covers three levels. An Ancient Dragon Smithing Stone takes a +24 shield to +25.",
                ("er:goods:10100", "er:goods:10101", "er:goods:10102", "er:goods:10103", "er:goods:10104",
                 "er:goods:10105", "er:goods:10106", "er:goods:10107", "er:goods:10140"),
            ),
        ),
    ),
    Collection(
        "warrior-jars", "战士壶亚历山大与壶村", "Alexander the Warrior Jar and Jarburg",
        "用油壶帮亚历山大脱困，把亚历山大的内容物交给壶村的小壶。",
        "An Oil Pot helps free Alexander. His helm and the Companion Jar boost throwing pots. Warrior jar "
        "shards strengthen skills, while Alexander’s Innards belong with Jar-Bairn.",
        (
            Chapter(
                "圣人桥脱困与拉塔恩祭典", "Freeing Alexander and Finding the Festival",
                "支线指引建议在圣人桥附近用重击帮亚历山大脱困。盖尔坑道可再遇他。到红狮子城参加祭典，战后记得在恸哭沙丘听完他的对话。",
                "The quest guide suggests a heavy blow near Saintsbridge to free Alexander. Look for him "
                "again in Gael Tunnel and at Redmane Castle. After fighting Radahn, hear him out on the "
                "Wailing Dunes.",
                ("er:protector:1120000", "er:npc:122000", "er:place:610015", "er:place:32070",
                 "er:place:6402800", "er:npc:904730000", "er:place:6400000"),
            ),
            Chapter(
                "利耶尼亚的油壶配方", "An Oil Pot for Liurnia",
                "若在卡利亚书斋附近再次遇到被困的亚历山大，先投油壶再敲。流浪战士笔记第17册用龟裂壶与一份稠液蘑菇制作油壶。加绳索做的是向后扔的款式。",
                "If Alexander gets stuck again near Carian Study Hall, throw oil before striking him. Nomadic "
                "Warrior’s Cookbook [17] uses a Cracked Pot and one Melted Mushroom. Adding String makes the "
                "version thrown behind you.",
                ("er:goods:380", "er:goods:9310", "er:goods:9500", "er:goods:20761", "er:goods:8500",
                 "er:place:34110", "er:goods:450", "er:goods:15400"),
            ),
            Chapter(
                "用油壶和火焰壶对敌", "Combining Oil and Fire Pots in Combat",
                "对付敌人时，可先泼油再投火焰壶。想同时带上两种壶，向咖列买工具皮袋，备好两个龟裂壶。"
                "一份蘑菇和一只火星蝶就能做火焰壶，无需笔记。多加一根绳索可向后投掷。壶投出后还能再装。",
                "Oil an enemy before throwing a Fire Pot. To carry both, buy a Crafting Kit from Kalé and "
                "set aside two Cracked Pots. A Fire Pot takes a Mushroom and a Smoldering Butterfly, with no "
                "cookbook needed. Add String for a backward throw. Each throw frees a pot to refill.",
                ("er:npc:180000", "er:goods:9113", "er:goods:9135", "er:goods:300", "er:goods:400",
                 "er:goods:20760", "er:goods:20802"),
            ),
            Chapter(
                "熔岩池、决斗与两种碎片", "The Lava Pool, the Duel and the Shards",
                "支线指引建议先在沸滚河终点附近的熔岩池交谈，再从龙卷旁露台前往决斗。战士壶碎片提升战技攻击力，亚历山大的碎片提升更大。决斗留下的内容物另有用途。",
                "The guide suggests speaking at the lava pool near Seethewater Terminus before heading from "
                "Tempest-Facing Balcony to the duel. Both shards raise skill damage, with a larger boost from "
                "the Shard of Alexander. Keep the innards for Jar-Bairn.",
                ("er:accessory:1231", "er:accessory:1230", "er:goods:8222", "er:place:631005",
                 "er:place:13000", "er:place:130005"),
            ),
            Chapter(
                "小壶与壶村的维壶师", "Jar-Bairn and the Potentate of Jarburg",
                "小壶挑选维壶师时要看双手。支线中，狄亚罗斯从学院门前镇辗转火山官邸，最后守护壶村。"
                "把亚历山大的内容物交给小壶，在他离开后回原处找友好壶，戴上能提高投掷壶的威力。",
                "Jar-Bairn judges a potential potentate by their hands. The quest follows Diallos from "
                "Academy Gate Town through Volcano Manor to Jarburg’s defense. Give Jar-Bairn the innards and "
                "check his seat for the Companion Jar after he leaves. Equip it to strengthen throwing pots.",
                ("er:accessory:2210", "er:npc:122600", "er:place:620060", "er:npc:131400",
                 "er:place:620004", "er:place:16000"),
            ),
            Chapter(
                "狄亚罗斯的头盔与花瓣鞭", "Diallos’s Mask and the Petal Whip",
                "小壶的支线指引把狄亚罗斯头盔和霍斯劳花瓣鞭指向村中。花瓣鞭要10力气、20灵巧，能累积出血，自带踢击。踢击也有单独的战灰。",
                "Jar-Bairn’s guide points to the center of the village for Diallos’s Mask and Hoslow’s Petal "
                "Whip. The whip needs 10 Strength and 20 Dexterity, builds blood loss and comes with Kick. "
                "The skill also exists as an Ash of War.",
                ("er:protector:651000", "er:weapon:20050000", "er:skill:503", "er:gem:50300"),
            ),
            Chapter(
                "霍斯劳兄弟的防具", "The Hoslow Brothers’ Armor",
                "狄亚罗斯头盔和霍斯劳头盔分属兄弟二人。查哥哥尤诺时，可从火山官邸的委托读到家族立誓，再对照普通铠甲与轻装。",
                "Diallos’s Mask and Hoslow’s Helm distinguish the two brothers. For the elder brother, Juno, "
                "follow the Volcano Manor contract, look up Hoslow’s Oath and compare the regular and altered "
                "armor.",
                ("er:protector:650000", "er:npc:134700", "er:place:6508701", "er:goods:9023",
                 "er:protector:650100", "er:protector:652100", "er:protector:650200", "er:protector:650300"),
            ),
            Chapter(
                "活壶碎片与铁壶香药", "Living Jar Shards and Ironjar Aromatic",
                "按调香师笔记第三册，在调香瓶中放入三个活壶碎片、两朵亚塔斯花和一个洞窟苔藓的花苞，"
                "做成铁壶香药。使用时消耗专注值，暂时提高抵抗力和强韧度，行动受限，还要提防雷电。",
                "With Perfumer’s Cookbook [3], put three Living Jar Shards, two Altus Blooms and one Budding "
                "Cave Moss in a Perfume Bottle. Ironjar Aromatic costs FP and temporarily raises resistances "
                "and poise at the cost of mobility and lightning defense.",
                ("er:goods:15410", "er:goods:3520", "er:goods:9386", "er:goods:9510", "er:goods:20681",
                 "er:goods:20841"),
            ),
            Chapter(
                "会爆炸的小壶与投壶的傀儡", "Exploding Jars and a Pot-Throwing Puppet",
                "特攻先锋群消耗血量，叫来三个小型活壶。它们碰火就爆炸，也会伤到我方。想让同伴用不同的壶投掷，可查赛尔维斯的壶男傀儡。",
                "Soldjars of Fortune cost HP and summon three small jars. Fire detonates them, and allies can "
                "be caught in the blast. Seluvis’s Jarwight Puppet throws a variety of pots instead.",
                ("er:goods:246000", "er:place:30130", "er:goods:263000", "er:npc:136500", "er:npc:130700",
                 "er:goods:8158"),
            ),
            Chapter(
                "大壶众武护符与大壶头罩", "Great-Jar’s Arsenal and Greatjar",
                "盖利德的大壶众武护符提升装备重量上限。要加强投掷壶，可戴亚历山大的壶头罩。贝瑞特监牢附近的大壶头罩还明确强化大壶类道具。",
                "The Great-Jar’s Arsenal in Caelid raises maximum equip load. Alexander’s helm boosts "
                "throwing pots. The Greatjar near Belurat Gaol explicitly boosts hefty pots as well.",
                ("er:accessory:1032", "er:npc:137300", "er:protector:5320000", "er:place:41000"),
            ),
            Chapter(
                "壶村附近的仪式壶能装什么", "Filling Ritual Pots from Jarburg",
                "在壶村附近找到仪式壶后，可用两份蘑菇、一只火星蝶和一枚古牙做红狮子火焰壶。"
                "信仰高又有余裕消耗专注值时，也可改用两朵火焰花做巨人火火焰壶，威力会随信仰提高。",
                "Look around Jarburg for Ritual Pots. Fill one with two Mushrooms, a Smoldering Butterfly "
                "and an Old Fang for a Redmane Fire Pot. If you have high Faith and FP to spare, use two "
                "Fire Blossoms instead. The resulting Giantsflame Fire Pot scales with Faith.",
                ("er:goods:9501", "er:goods:301", "er:goods:9326", "er:goods:15040", "er:goods:302",
                 "er:goods:9325", "er:goods:20682"),
            ),
            Chapter(
                "波尼村的大维壶师", "Greater Potentates of Bonny Village",
                "波尼肢解菜刀命中可少量回血，磨刀能提高恢复量。大维壶师在仪式中戴毛虫面具。畸齿软鞭则能累积剧毒，战技痛击会拖慢精力恢复。",
                "The Bonny Butchering Knife heals on hit. Hone Blade increases that recovery. Greater "
                "Potentates wear the Caterpillar Mask in their rituals. The Tooth Whip inflicts deadly "
                "poison, and Painful Strike slows stamina recovery.",
                ("er:weapon:15510000", "er:skill:5520", "er:npc:142800", "er:place:690003",
                 "er:protector:5070000", "er:weapon:20500000", "er:skill:5420"),
            ),
            Chapter(
                "监牢大壶与可投掷的内容物", "Gaol Jars and Throwable Innards",
                "内容物肉块可以直接掷出，别和小壶要的遗物混淆。大维壶师笔记第11册用大壶里滋生的结冻蛆虫做大结冰壶，配方为大龟裂壶加三份蛆虫和三份白肉蘑菇。",
                "Innard Meat is a throwable item. Keep Alexander’s Innards for Jar-Bairn. Greater Potentate’s "
                "Cookbook [11] uses the Frozen Maggots found in great jars. Put three maggots and three "
                "Whiteflesh Mushrooms in a Hefty Cracked Pot to make a Hefty Freezing Pot.",
                ("er:goods:2001700", "er:place:41010", "er:goods:2020013", "er:goods:2000360",
                 "er:goods:2009316", "er:goods:2020003", "er:goods:2009500"),
            ),
            Chapter(
                "花瓣鞭的锻造石", "Smithing Stones for the Petal Whip",
                "霍斯劳花瓣鞭可更换战灰，普通锻造石每档覆盖三级。锻造石【８】用到＋24，最后一级需要古龙岩锻造石。",
                "Hoslow’s Petal Whip accepts different Ashes of War. Each numbered Smithing Stone covers "
                "three levels. Stone [8] takes the whip to +24 and an Ancient Dragon Smithing Stone finishes "
                "it at +25.",
                ("er:goods:10100", "er:goods:10101", "er:goods:10102", "er:goods:10103", "er:goods:10104",
                 "er:goods:10105", "er:goods:10106", "er:goods:10107", "er:goods:10140"),
            ),
            Chapter(
                "波尼村菜刀与畸齿软鞭的失色强化", "Somber Stones for the Bonny Butchering Knife and Tooth Whip",
                "畸齿软鞭和波尼肢解菜刀都用失色锻造石。若从霍斯劳花瓣鞭换到畸齿软鞭，记得改备失色材料，强化上限也从＋25变为＋10。",
                "The Tooth Whip and Bonny Butchering Knife both take Somber stones. When switching from "
                "Hoslow’s Petal Whip to the Tooth Whip, change materials and plan for a +10 cap instead of +25.",
                ("er:goods:10160", "er:goods:10161", "er:goods:10162", "er:goods:10163", "er:goods:10164",
                 "er:goods:10165", "er:goods:10166", "er:goods:10167", "er:goods:10200", "er:goods:10168"),
            ),
        ),
    ),
    Collection(
        "mohgwyn-bloodboon", "蒙格温王朝的出血武器与祷告", "Mohgwyn Blood Weapons and Incantations",
        "梵雷的花束能连刺回血，蒙格温圣矛能引爆血焰。",
        "Varré’s Bouquet heals through repeated thrusts and Mohgwyn’s Sacred Spear sets off bloodflame "
        "explosions. Ansbach’s Obsidian Lamina turns a dodge into a sweeping counter.",
        (
            Chapter(
                "梵雷的花束与鲜血征收", "Varré’s Bouquet and Blood Tax",
                "花束归在锤类，要求8力气、16灵巧、24感应，未强化时出血累积为65。它自带的鲜血征收用多次突刺回血。同名战灰可给能突刺的武器使用，特大型武器除外。",
                "The bouquet is a hammer requiring 8 Strength, 16 Dexterity and 24 Arcane, with 65 base blood "
                "loss buildup. Its fixed Blood Tax heals through repeated thrusts. The separate Ash of War "
                "fits thrust-capable weapons other than colossal ones.",
                ("er:weapon:11060000", "er:skill:108", "er:gem:10800", "er:npc:130100"),
            ),
            Chapter(
                "蔷薇教堂的入侵道具与蠕血废墟", "Rose Church and the Red Sign at Writheblood Ruins",
                "梵雷从引导之始前往蔷薇教堂。溃烂血指用一次就消耗，血指可反复使用，血指幻影能再次进入同一世界。想挑战玛格纳斯，可去蠕血废墟找红色记号。",
                "Varré moves from the First Step to Rose Church. Festering Bloody Fingers are single-use, the "
                "Bloody Finger is reusable and a Phantom Bloody Finger lets you re-enter the same world. Find "
                "the red sign at Writheblood Ruins to challenge Magnus.",
                ("er:goods:111", "er:goods:102", "er:goods:107", "er:goods:9124", "er:place:610019",
                 "er:place:6200302", "er:npc:139100", "er:place:6300503"),
            ),
            Chapter(
                "立誓布与前往王朝庙的路线", "The Favor and the Way to the Mausoleum",
                "按梵雷的支线指引，用女巫的血浸染立誓布后交还。纯血骑士勋章可带你前往王朝。用地图分清崖上道路、王朝庙入口和中段，梵雷后续的线索在中段。",
                "Varré’s guide calls for returning the Favor soaked in a maiden’s blood. The medal takes you "
                "to Mohgwyn Palace. Use the map to distinguish the Ledge-Road, the Mausoleum Entrance and the "
                "Midpoint, where Varré’s trail resumes.",
                ("er:goods:8154", "er:goods:2160", "er:goods:8616", "er:place:12050", "er:place:120501",
                 "er:place:6664500", "er:place:120502", "er:place:120503"),
            ),
            Chapter(
                "蒙格的囚具与净血结晶露滴", "Mohg’s Shackle and the Purifying Crystal Tear",
                "囚具能短暂压制蒙格。应对鲜血君王的倒数诅咒，则把净血结晶露滴调入灵药圣杯瓶。神人坠眠之茧是王朝里的定位点。",
                "The shackle briefly pins Mohg down. To counter the Lord of Blood’s countdown curse, mix the "
                "Purifying Crystal Tear into the Flask of Wondrous Physick. The Cocoon of the Empyrean marks "
                "the palace encounter.",
                ("er:goods:2150", "er:goods:11027", "er:goods:250", "er:npc:904800000", "er:place:120500"),
            ),
            Chapter(
                "出血量表快满时怎么办", "Managing Blood Loss Buildup",
                "净血结晶露滴用来应对倒数诅咒。平时防出血可戴健壮角饰品。量表已经涨起时，按流浪战士笔记第七册，"
                "用赫帕草、洞窟苔藓和章鱼卵各一份做出血苔药。野兽健壮要9信仰、10专注值，另看圣印记的门槛。",
                "Save the Purifying Crystal Tear for the countdown curse. A Stalwart Horn Charm raises "
                "robustness. For existing buildup, make Stanching Boluses with Nomadic Warrior’s Cookbook [7] "
                "and one each of Herba, Cave Moss and Land Octopus Ovary. Bestial Constitution takes 9 Faith "
                "and 10 FP, plus a seal you can wield.",
                ("er:accessory:1160", "er:accessory:1161", "er:accessory:7040", "er:goods:910",
                 "er:goods:9305", "er:goods:20690", "er:goods:20840", "er:goods:15140", "er:goods:6850"),
            ),
            Chapter(
                "追忆兑换与授血仪式", "Remembrance Rewards and Bloodboon Ritual",
                "拿鲜血君王的追忆找恩雅换授血祷告或蒙格温圣矛。圣矛要24力气、14灵巧、27感应，未强化时出血累积为55。它的授血仪式最多连刺三次，每次引发爆炸。",
                "Trade the Blood Lord’s remembrance with Enia for Bloodboon or Mohgwyn’s Sacred Spear. The spear needs 24 "
                "Strength, 14 Dexterity and 27 Arcane, with 55 base blood loss buildup. Its ritual allows up "
                "to three thrusts, each causing an explosion.",
                ("er:goods:2955", "er:weapon:17010000", "er:skill:1034", "er:goods:6310", "er:npc:110200"),
            ),
            Chapter(
                "血焰刀刃、爪痕与蝇群", "Bloodflame Blade, Talons and Swarm of Flies",
                "有4力气、12信仰、10感应可左手拿指头圣印记，施放血焰刀刃给右手可附魔的武器缠上血焰，"
                "占一格、用20专注值。爪痕要13信仰、15感应，留下一次延迟爆炸。蝇群要11信仰、16感应，"
                "花14专注值从远处累积出血。",
                "At 4 Strength, 12 Faith and 10 Arcane, use a Finger Seal on the left to cast Bloodflame "
                "Blade on an eligible right-hand weapon for one slot and 20 FP. Talons leaves a delayed blast "
                "at 13 Faith and 15 Arcane. Swarm of Flies builds blood loss at range for 14 FP at 11 Faith "
                "and 16 Arcane.",
                ("er:goods:6320", "er:goods:6300", "er:goods:7210", "er:weapon:34000000", "er:goods:9101"),
            ),
            Chapter(
                "施放授血与安帕赫的狂刃", "Casting Bloodboon and Furious Blade of Ansbach",
                "授血要14信仰、17感应，能边走边泼洒血焰。安帕赫的狂刃要19信仰、27感应，蓄力可增加斩击次数。"
                "龙飨印记需信仰、感应各10，可利用感应加成，流派强化只给龙飨祷告。双指的传说补信仰，外在神祇的传说补感应。",
                "Bloodboon sprays bloodflame while moving at 14 Faith and 17 Arcane. Charge Furious Blade "
                "for more cuts at 19 Faith and 27 Arcane. The Dragon Communion Seal needs 10 in each, scales "
                "with Arcane and boosts only its own school. The Two Fingers Heirloom raises Faith and the "
                "Outer God Heirloom raises Arcane.",
                ("er:goods:2006300", "er:weapon:34080000", "er:skill:10", "er:accessory:8020",
                 "er:accessory:1090"),
            ),
            Chapter(
                "血盟斩击与出血战灰", "Blood Oath Attacks and Blood Affinity Ashes",
                "鲜血斩击用自己的血横扫。血刃可连续发射，适合中小型剑。切腹是芦苇之地的招式，能暂时增强攻击与出血。换战灰前先核对兵器类别。",
                "Bloody Slash sweeps with the wielder’s own blood. Blood Blade fires repeatedly from small or "
                "medium swords. Seppuku, a technique from the Land of Reeds, temporarily boosts attack and "
                "blood loss buildup. Check the weapon class before swapping ashes.",
                ("er:gem:20400", "er:skill:204", "er:gem:22400", "er:skill:224", "er:gem:60600",
                 "er:skill:606", "er:goods:8590", "er:goods:8974"),
            ),
            Chapter(
                "白面具、战场医师与出血增益", "White Masks, War Surgeons and Blood Loss Buffs",
                "白面具和鲜血君王的欢愉都以周围发生出血为触发条件。查白面具时可对照无名白面具与战场医师防具。护符的获取线索则在王城，与鲜血祭司艾斯加一同查阅。",
                "Both White Mask and Lord of Blood’s Exultation react to blood loss nearby. Compare the "
                "Nameless White Mask with the War Surgeon set. For the talisman, follow the Leyndell lead and "
                "look up Esgar, Priest of Blood.",
                ("er:protector:680000", "er:npc:137700", "er:protector:680100", "er:protector:681100",
                 "er:protector:680200", "er:protector:680300", "er:accessory:2160", "er:npc:138600"),
            ),
            Chapter(
                "鲜血君王与鲜血贵族的衣装", "Robes of the Lord of Blood and His Nobles",
                "蒙格的上衣有普通和轻装两种。鲜血贵族的装束则由风帽、长袍和腰巾构成。幽影之地另有以鲜血贵族为号的奈坦。",
                "Mohg’s robe has regular and altered versions. The Sanguine Noble outfit has a hood, robe and "
                "waistcloth. Nataan bears the Sanguine Noble title in the Realm of Shadow.",
                ("er:protector:480100", "er:protector:481100", "er:protector:320000", "er:protector:320100",
                 "er:protector:320300", "er:npc:134310", "er:npc:142600"),
            ),
            Chapter(
                "鲜血旋流与黑曜薄刀", "Bloody Helice and Obsidian Lamina",
                "两种王朝招式都能先闪再用重攻击反打。鲜血旋流的王朝剑技先突刺，再按重攻击横斩。安帕赫的黑曜薄刀可向侧面或后方闪避，再向前上挑。",
                "Both dynastic skills open with an evasion. Follow Dynast’s Finesse with a heavy thrust and "
                "another heavy attack for a sweep. With Ansbach’s Obsidian Lamina, dodge sideways or back, "
                "then advance with a rising slash.",
                ("er:weapon:6000000", "er:skill:1171", "er:weapon:19500000", "er:skill:5120"),
            ),
            Chapter(
                "安帕赫的长弓与纯血骑士防具", "Ansbach’s Longbow and Pureblood Knight Gear",
                "长弓要43灵巧，扇形射击一次架上八支箭。想增强血盟战技与王朝招式，可看安帕赫的两款上衣、腕套和靴子。老贤者面具是同套头部防具。",
                "The longbow needs 43 Dexterity. Fan Shot nocks eight arrows at once. Both versions of "
                "Ansbach’s Attire, his manchettes and his boots boost Blood Oath and dynastic skills. The "
                "Wise Man’s Mask completes the set.",
                ("er:weapon:41510000", "er:skill:5360", "er:npc:141600", "er:protector:5110000",
                 "er:protector:5110100", "er:protector:5111100", "er:protector:5110200",
                 "er:protector:5110300"),
            ),
            Chapter(
                "保藏库的卷轴与书信", "The Scroll and Letters in the Storehouse",
                "支线指引把安帕赫放在一楼、弗蕾亚放在七楼。秘密仪式卷轴关系到蒙格遗体的去向，给弗蕾亚的信则是另一件要转交的物品。",
                "The quest guide places Ansbach on the first floor and Freyja on the seventh. The Secret Rite "
                "Scroll concerns the fate of Mohg’s remains. The Letter for Freyja is a separate delivery.",
                ("er:goods:2008014", "er:goods:2008015", "er:goods:2008030", "er:npc:141700",
                 "er:place:210101", "er:place:210103"),
            ),
            Chapter(
                "逆刺、血指猎人与鸦山的杀手", "Reduvia, the Bloody Finger Hunter and Ravenmount",
                "尤拉的支线在蒙流洞窟附近遇到涅利乌斯，在学院桥上追击鸦山的杀手。逆刺能连续放出血刃。潜雾猛禽则是在受击时跃起的战技。",
                "Yura’s guide points to Nerijus near Murkwater Cave and the Ravenmount Assassin on the "
                "academy bridge. Reduvia can send out successive blood blades. Raptor of the Mists launches "
                "the user upward when struck.",
                ("er:weapon:1040000", "er:skill:1016", "er:npc:134300", "er:place:31000", "er:npc:131800",
                 "er:npc:134000", "er:gem:80200", "er:skill:802"),
            ),
            Chapter(
                "长牙与尤拉的突刺", "Nagakiba and Yura’s Piercing Fang",
                "长牙的默认战技栏记作居合。另有署名尤拉的战技突刺，可以穿过防御。查看两招对应的战灰，能分清拔刀斩与直线突进。",
                "Nagakiba lists Unsheathe as its default skill. Yura’s Piercing Fang can bypass a guard. "
                "Compare the two Ashes of War to distinguish the quick draw from the forward thrust.",
                ("er:weapon:9010000", "er:skill:114", "er:gem:11400", "er:skill:102", "er:gem:10200"),
            ),
            Chapter(
                "血指猎人尤拉的浪人套装", "The Bloody Finger Hunter’s Ronin Set",
                "铁笠帽和浪人防具记下了血指猎人尤拉的身份。想给长牙腾出装备重量，可对照两件铠甲，普通款重8.5，轻装重7.6。",
                "The Iron Kasa and Ronin gear tell the story of Yura, the hunter of Bloody Fingers. To save "
                "equip load for Nagakiba, compare the regular armor at 8.5 weight with the altered version at 7.6.",
                ("er:protector:150000", "er:protector:150100", "er:protector:151100", "er:protector:150200",
                 "er:protector:150300"),
            ),
            Chapter(
                "艾琉诺拉的双头刀与老翁的尸山血海", "Eleonora’s Poleblade and Okina’s Rivers of Blood",
                "艾琉诺拉的双头刀可从玛莉卡第二教堂查起。血刃乱舞再次发动会追击再拉开距离。老翁的尸山血海自带尸横遍野，再次发动会延长连击。",
                "Look for Eleonora’s Poleblade at the Second Church of Marika. Repeating Bloodblade Dance "
                "adds a follow-up and creates distance. Repeating Corpse Piler on Okina’s Rivers of Blood "
                "extends the combo.",
                ("er:weapon:10050000", "er:skill:1179", "er:npc:132700", "er:place:6300301",
                 "er:weapon:9040000", "er:skill:1177", "er:npc:135500", "er:protector:872000"),
            ),
            Chapter(
                "大卢恩、血指与咒血壶", "The Great Rune, Invasions and Cursed-Blood Pots",
                "蒙格的大卢恩能赐福召唤的灵魂，入侵时另有大卢恩幻影。想让灵魂集中攻击敌人，可用咒血壶标记。仪式壶里放两份蘑菇、一份野兽血液和一朵血蔷薇。",
                "Mohg’s Great Rune blesses summoned spirits and gives invaders a Phantom Great Rune. Mark a "
                "foe with a Cursed-Blood Pot to draw spirits to it. Fill a Ritual Pot with two Mushrooms, one "
                "Beast Blood and one Bloodrose.",
                ("er:goods:195", "er:place:34140", "er:goods:190", "er:goods:135", "er:goods:630",
                 "er:goods:9306", "er:goods:9501", "er:goods:20760", "er:goods:15030", "er:goods:20723"),
            ),
            Chapter(
                "血蔷薇油脂与出血箭矢", "Bloodrose Grease and Bloodbone Ammunition",
                "流浪战士笔记第6册中，一朵血蔷薇配根脂制油脂，附绳版另加绳索。换三根细小兽骨可做十支箭，附箭羽另加拨风羽毛，弩箭只需两根骨。",
                "Nomadic Warrior’s Cookbook [6] pairs a Bloodrose with Root Resin for grease. Add String for "
                "the quick version. Three Thin Beast Bones make ten arrows and a Flight Pinion adds "
                "fletching. Ten bolts take two bones.",
                ("er:goods:9302", "er:goods:1440", "er:goods:1540", "er:goods:20775", "er:goods:15400",
                 "er:weapon:50310000", "er:weapon:50300000", "er:weapon:52150000", "er:goods:15340",
                 "er:goods:15060"),
            ),
            Chapter(
                "苍蝇壶与大苍蝇壶", "Swarm Pots and Hefty Fly Pots",
                "流浪战士笔记第24册用龟裂壶、和血排泄物与蘑菇做苍蝇壶，附绳版向后投。大维壶师笔记第10册用大龟裂壶做大苍蝇壶，需苍蝇霉和鲜血孤挺花各两份。",
                "Nomadic Warrior’s Cookbook [24] pairs a Mushroom and Blood-Tainted Excrement in a Cracked "
                "Pot. The roped version goes behind you. Greater Potentate’s Cookbook [10] uses two Fly Mold "
                "and two Sanguine Amaryllis in a Hefty Cracked Pot.",
                ("er:goods:340", "er:goods:470", "er:goods:9391", "er:goods:9500", "er:goods:20831",
                 "er:goods:2000340", "er:goods:2009315", "er:goods:2009500", "er:goods:2015040",
                 "er:goods:2020012"),
            ),
            Chapter(
                "血怪圣矛与血怪咒术师", "The Bloodfiends’ Sacred Spear and Hexer",
                "同样借助无形之母的力量，血怪圣矛用的是血怪授血，可在敌人周围连续引爆血焰。血怪咒术师消耗血量召唤。神圣血肉暂时提高物理攻击力与感应，周围出血时再提高攻击力。",
                "The Bloodfiend’s Sacred Spear uses Bloodfiends’ Bloodboon to trigger repeated blasts around "
                "a foe. The hexer costs HP to summon. Sacred Bloody Flesh boosts physical attack and Arcane, "
                "with another attack boost on nearby blood loss.",
                ("er:weapon:16550000", "er:skill:5560", "er:goods:2201000", "er:npc:905081430",
                 "er:goods:2001210"),
            ),
            Chapter(
                "血怪手臂与叉矛", "Bloodfiend’s Arm and Fork",
                "血怪手臂的重攻击会泼血，自带忍耐。叉矛命中可累积出血，自带野蛮咆哮。两者都可更换战灰，和自带固定战技的血怪圣矛分开看。",
                "Bloodfiend’s Arm splashes blood on heavy attacks and comes with Endure. The fork builds "
                "blood loss on hit and starts with Barbaric Roar. Both allow skill changes, unlike the sacred "
                "spear’s fixed skill.",
                ("er:weapon:12530000", "er:skill:700", "er:gem:70000", "er:weapon:16540000", "er:skill:650",
                 "er:gem:65000"),
            ),
            Chapter(
                "王朝兵器的失色强化", "Somber Upgrades for Dynastic Weapons",
                "花束、鲜血旋流、蒙格温圣矛、黑曜薄刀和安帕赫的长弓都用失色锻造石。逆刺、尸山血海、艾琉诺拉的双头刀、血怪圣矛与龙飨印记也走这条路线，最高＋10。",
                "Use Somber stones for the bouquet, Bloody Helice, Mohgwyn’s Sacred Spear, Obsidian Lamina "
                "and Ansbach’s Longbow. Reduvia, Rivers of Blood, Eleonora’s Poleblade, Bloodfiend’s Sacred "
                "Spear and the Dragon Communion Seal share the +10 cap.",
                ("er:goods:10160", "er:goods:10161", "er:goods:10162", "er:goods:10163", "er:goods:10164",
                 "er:goods:10165", "er:goods:10166", "er:goods:10167", "er:goods:10200", "er:goods:10168"),
            ),
            Chapter(
                "长牙与血怪兵器的普通强化", "Regular Stones for Nagakiba and Bloodfiend Weapons",
                "长牙、血怪手臂与血怪叉矛用普通锻造石，编号每升一档，强化上限再提高三级。到＋24以后，用古龙岩锻造石升至＋25。",
                "Nagakiba, Bloodfiend’s Arm and Bloodfiend’s Fork use regular Smithing Stones. Each grade "
                "covers three levels. From +24, finish with an Ancient Dragon Smithing Stone for +25.",
                ("er:goods:10100", "er:goods:10101", "er:goods:10102", "er:goods:10103", "er:goods:10104",
                 "er:goods:10105", "er:goods:10106", "er:goods:10107", "er:goods:10140"),
            ),
        ),
    ),
    Collection(
        "messmer-fire-knights", "火焰骑士武器与梅瑟莫战技", "Fire Knight Weapons and Messmer’s Skills",
        "火焰穿刺能接重攻击，火焰枪可蓄力远射。带翼蛇头盔能强化这两招。",
        "Follow Flame Skewer with a heavy attack or charge Flame Spear for range. The Fire Knight’s Seal "
        "boosts Messmer’s fire incantations, while the Winged Serpent Helm strengthens the knights’ skills.",
        (
            Chapter(
                "昆兰的大剑与火焰骑士大剑", "Queelign’s Greatsword and the Fire Knight’s Greatsword",
                "昆兰的大剑归重刺剑，自带贯穿，要求14力气。火焰骑士大剑归特大剑，自带箭步（上砍），要求22力气。两把都要18灵巧、12信仰。",
                "Queelign’s Greatsword is a heavy thrusting sword with Impaling Thrust and needs 14 Strength. "
                "The Fire Knight’s Greatsword is a colossal sword with Stamp (Upward Cut) and needs 22. Both "
                "require 18 Dexterity and 12 Faith.",
                ("er:weapon:6500000", "er:skill:101", "er:gem:10100", "er:weapon:4520000", "er:skill:106",
                 "er:gem:10600"),
            ),
            Chapter(
                "火焰骑士短剑与两种焰术战灰", "The Dagger and Two Flame Art Ashes",
                "短剑归匕首，自带碎步。火焰穿刺可接重攻击，火焰枪蓄力后射程更远。两把大剑的适配列表都有这两枚战灰，短剑只列火焰枪。",
                "The shortsword is a dagger with Quickstep. Follow Flame Skewer with a heavy attack or charge "
                "Flame Spear for range. Both greatswords list both ashes as compatible. The dagger lists only "
                "Flame Spear of the two.",
                ("er:weapon:1510000", "er:skill:800", "er:gem:80000", "er:gem:414000", "er:skill:4140",
                 "er:gem:417000", "er:skill:4170", "er:goods:8590", "er:goods:8971"),
            ),
            Chapter(
                "昆兰的两次入侵与祈祷厅钥匙", "Queelign’s Invasions and the Prayer Room Key",
                "支线指引提到贝瑞特民宅小祭坛和幽影亚坛圣战教堂两处入侵。圣战徽章在打倒敌人后提升攻击力。祈祷厅钥匙开的是幽影城教区内的门。",
                "The quest guide points to invasions near the Small Private Altar in Belurat and the Church "
                "of the Crusade in Scadu Altus. The Crusade Insignia raises attack power after a kill. The "
                "key opens the Prayer Room in the Church District.",
                ("er:accessory:8050", "er:npc:141300", "er:place:20000", "er:place:200002",
                 "er:goods:2008601", "er:place:6904700", "er:goods:2008036", "er:place:21000",
                 "er:place:21001"),
            ),
            Chapter(
                "两种覆眼膜与火焰骑士骨灰", "The Two Irises and Fire Knight Ashes",
                "按支线指引，给昆兰赐福覆眼膜对应他的骨灰，黑暗覆眼膜对应他的大剑，只能选一条。昆兰受召后立刻参战，希德会挥舞大剑并施放火焰祷告。",
                "The guide presents a choice for Queelign. The Iris of Grace leads to his ashes, the Iris of "
                "Occultation to his sword. Summoned Queelign immediately joins the fight. Hilde wields a "
                "greatsword and casts fire incantations.",
                ("er:goods:2218000", "er:goods:2002120", "er:goods:2002130", "er:goods:2203000"),
            ),
            Chapter(
                "火焰蛇、火焰雨与梅瑟莫的火球", "Fire Serpent, Rain of Fire and Messmer’s Orb",
                "火焰蛇要16信仰、11专注值，蜿蜒向前。萨赞的火焰雨要52信仰、27专注值，从目标上方落下。"
                "梅瑟莫的火球要60信仰、31专注值，飞向目标再引爆。三招都能蓄力。",
                "Fire Serpent winds forward at 16 Faith for 11 FP. Salza’s Rain of Fire falls from above at "
                "52 Faith for 27 FP. Messmer’s Orb carries you to the target before bursting at 60 Faith for "
                "31 FP. All three can be charged.",
                ("er:goods:2007800", "er:goods:2007810", "er:goods:2007820"),
            ),
            Chapter(
                "先放火焰蛇，再换专用圣印记", "Casting Fire Serpent Before Switching Seals",
                "只有4力气、16信仰时，用指头圣印记就能放火焰蛇。想换火焰骑士圣印记还差信仰，"
                "可戴双指的传说，或把信仰瘤结晶露滴调入灵药暂时补足。想再记下梅瑟莫的火球，"
                "要多留两格，可用记忆石或诺克史黛拉之月增加空格。",
                "Cast Fire Serpent with a Finger Seal at 4 Strength and 16 Faith. If you need more Faith for "
                "the Fire Knight’s Seal, equip the Two Fingers Heirloom or mix the Faith-knot Crystal Tear "
                "into your flask for a temporary boost. To fit Messmer’s Orb as well, make room for two "
                "extra slots with Memory Stones or Moon of Nokstella.",
                ("er:weapon:34000000", "er:accessory:1090", "er:goods:11024", "er:goods:10030",
                 "er:accessory:1140"),
            ),
            Chapter(
                "圣印记与火焰骑士套装", "The Seal and Fire Knight Set",
                "圣印记要8力气、23信仰，和带披风的火焰骑士铠甲一样，能强化梅瑟莫之火的祷告。普通头盔略增血量、精力与装备重量上限。轻装铠甲另列。",
                "The seal needs 8 Strength and 23 Faith. Like the caped Fire Knight Armor, it boosts "
                "Messmer’s fire incantations. The regular helm slightly raises maximum HP, stamina and equip "
                "load. Compare the altered armor separately.",
                ("er:weapon:34510000", "er:skill:10", "er:protector:5180100", "er:protector:5181100",
                 "er:protector:5180000", "er:protector:5180200", "er:protector:5180300"),
            ),
            Chapter(
                "库德、温戈与萨赞的头部防具", "Helms of Kood and Wego, and Salza’s Hood",
                "库德的带翼蛇头盔强化火焰骑士战技，温戈的死亡面具头盔减少召唤灵魂时的专注值消耗。萨赞风帽提升的是智力，施放火焰雨仍要满足信仰要求。",
                "Kood’s Winged Serpent Helm boosts Fire Knight skills. Wego’s Death Mask Helm lowers the FP "
                "cost of summoning spirits. Salza’s Hood raises Intelligence, so check the Faith requirement "
                "separately for Rain of Fire.",
                ("er:protector:5183000", "er:protector:5182000", "er:protector:5184000"),
            ),
            Chapter(
                "穿刺者的追忆与投矛动作", "The Impaler’s Remembrance and Spear Throws",
                "在暗室击败梅瑟莫后，可拿穿刺者的追忆找恩雅换穿刺者矛或梅瑟莫的火球。矛要14力气、35灵巧、"
                "18信仰，重攻击、冲刺重攻击和骑马重攻击都能投掷，蓄力能引出火焰。梅瑟莫的强攻最多能再接两次追击。",
                "After defeating Messmer in the Dark Chamber, trade his remembrance with Enia for the spear "
                "or the orb. The spear needs 14 Strength, 35 Dexterity and 18 Faith. Heavy attacks throw it "
                "on foot, at a run or on horseback. Charge to add flames. Messmer’s Assault allows two more "
                "activations after the opening combo.",
                ("er:goods:2002901", "er:weapon:17500000", "er:skill:5190", "er:npc:905130000",
                 "er:place:210100", "er:npc:110200"),
            ),
            Chapter(
                "梅瑟莫的头盔与铠甲", "Messmer’s Helm and Armor",
                "普通头盔和轻装头盔都略微强化梅瑟莫之火的祷告与火焰骑士的战技。剩下三个部位可按重量和减伤选择。",
                "Both versions of Messmer’s Helm give a small boost to his fire incantations and to Fire "
                "Knight skills. Compare weight and damage negation for the armor, gauntlets and greaves.",
                ("er:protector:5220000", "er:protector:5221000", "er:protector:5220100",
                 "er:protector:5220200", "er:protector:5220300"),
            ),
            Chapter(
                "梅瑟莫的火种与封印之树", "Messmer’s Kindling and the Sealing Tree",
                "火种用来烧毁劳弗古遗迹的封印之树。可对照古遗迹十字记号旁的信和地图定位。另有玛莉卡为梅瑟莫制作的赐福，能恢复血量并治愈异常状态。",
                "The kindling burns the sealing tree in the Ancient Ruins of Rauh. Compare the Ancient Ruins "
                "Cross Message with the map. Marika’s blessing, made for Messmer, restores HP and cures "
                "status ailments.",
                ("er:goods:2008021", "er:goods:2008028", "er:goods:2008603", "er:place:69400",
                 "er:goods:2000900"),
            ),
            Chapter(
                "蛇连枷与蛇徽章盾", "Serpent Flail and Serpent Crest Shield",
                "蛇连枷要24灵巧、21信仰。发动专用战技后，用重攻击等砸地动作引爆火焰。蛇徽章盾要12力气，擅长抵挡火焰，自带无战技。",
                "The Serpent Flail needs 24 Dexterity and 21 Faith. After Flare, O Serpent, ground strikes "
                "such as heavy attacks cause explosions. The Serpent Crest Shield needs 12 Strength, resists "
                "fire well and comes with No Skill.",
                ("er:weapon:13500000", "er:skill:5500", "er:weapon:31520000", "er:gem:30900"),
            ),
            Chapter(
                "梅瑟莫士兵的斧、矛与盾", "Messmer Soldiers’ Axe, Spear and Shield",
                "士兵斧自带战吼，蓄力攻击威力强。士兵矛自带贯穿，蓄力后能连击。圆盾自带无战技。想同时召来持斧与持矛的士兵，可用梅瑟莫士兵的骨灰。",
                "The axe comes with War Cry and hits hard when charged. The spear has Impaling Thrust and a "
                "multi-hit charged attack. The shield has No Skill. Messmer Soldier Ashes summon an axe "
                "wielder and a spearman together.",
                ("er:weapon:14520000", "er:skill:651", "er:gem:65100", "er:weapon:17510000",
                 "er:weapon:31500000", "er:goods:2207000"),
            ),
            Chapter(
                "梅瑟莫士兵与普通士兵的防具", "Messmer Soldier and Common Soldier Armor",
                "梅瑟莫士兵铠甲分为普通与轻装两款。沾满烟灰的士兵头盔与士兵软铠甲属于另一套，查找配对的臂甲和腿甲时留意名称。",
                "Messmer Soldier Armor has regular and altered versions. The soot-stained Common Soldier Helm "
                "goes with the cloth armor. Check the set name when matching the gauntlets and greaves.",
                ("er:protector:5140000", "er:protector:5140100", "er:protector:5141100",
                 "er:protector:5140200", "er:protector:5140300", "er:protector:5240000",
                 "er:protector:5240100", "er:protector:5240200", "er:protector:5240300"),
            ),
            Chapter(
                "黑骑士的双头剑、大锤与大盾", "Black Steel Twinblade, Greathammer and Greatshield",
                "黑铁双头剑自带回旋斩，黑铁大锤自带忍耐，防御反击时还能释放祷告力量。两件兵器都能从附加圣属性攻击力中获益。黑铁大盾要35力气，自带盾牌冲击。",
                "The twinblade starts with Spinning Slash. The greathammer comes with Endure and releases "
                "sacred power on guard counters. Both benefit from added holy damage. The greatshield "
                "requires 35 Strength and has Shield Bash.",
                ("er:weapon:10510000", "er:skill:103", "er:gem:10300", "er:weapon:12520000", "er:skill:700",
                 "er:gem:70000", "er:weapon:32500000", "er:skill:300", "er:gem:30000"),
            ),
            Chapter(
                "黑骑士套装与熔炉百相之羽", "Black Knight Set and Crucible Wings",
                "黑骑士是梅瑟莫军的主力。艾瑞德的战灰可装在黑铁双头剑上，展翼突击会变成回旋攻击。另可查迦鲁及黑骑士的四件防具。",
                "The Black Knights form the core of Messmer’s army. Fit Edredd’s Ash of War to the Black "
                "Steel Twinblade to turn the winged charge into a spinning attack. Garrew and the four armor "
                "pieces have their own entries.",
                ("er:gem:200100", "er:skill:2001", "er:npc:905840500", "er:npc:905840501",
                 "er:protector:5150000", "er:protector:5150100", "er:protector:5150200",
                 "er:protector:5150300"),
            ),
            Chapter(
                "黑骑士骨灰与灵魂强化", "Black Knight Ashes and Spirit Strengthening",
                "安卓斯与手持双头剑的修都能使出熔炉的力量。在幽影之地还可用灵灰加强庇佑，铃兰结晶露滴则暂时增强灵魂攻击。",
                "Andreas and the twinblade-wielding Huw both use Crucible powers. Revered Spirit Ash "
                "increases the blessing in the Realm of Shadow. The Glovewort Crystal Tear temporarily boosts "
                "spirit attacks.",
                ("er:goods:2208000", "er:goods:2209000", "er:goods:8158", "er:goods:2010100",
                 "er:goods:2009161", "er:goods:2011060"),
            ),
            Chapter(
                "蕾菈娜的对剑与架式", "Rellana’s Twin Blades and Stance",
                "双手共持时左手会多一把带火的直剑。月与火的架式接轻攻击能连续放出光波，接重攻击则用火横扫。装备蕾菈娜的浮雕坠饰后，维持架式片刻再出招可增伤。",
                "Two-handing the Twin Blades puts a fiery straight sword in your left hand. Follow "
                "Moon-and-Fire Stance with a light attack for waves of light or a heavy attack for a sweep of "
                "flame. With Rellana’s Cameo, hold the stance before striking for more damage.",
                ("er:weapon:67520000", "er:skill:5170", "er:accessory:8220"),
            ),
            Chapter(
                "双月骑士的追忆与防具", "The Twin Moon Knight’s Remembrance and Armor",
                "双月骑士的追忆可换对剑或蕾菈娜的双月，后者需要72智力。头盔上的黑发是姐姐蕾娜菈在蕾菈娜跟随梅瑟莫之后送给她的。",
                "Trade the Twin Moon Knight’s remembrance for the blades or Rellana’s Twin Moons, a sorcery "
                "requiring 72 Intelligence. The black hair on her helm was a gift from her sister Rennala "
                "after Rellana chose to follow Messmer.",
                ("er:goods:2002903", "er:goods:2004320", "er:npc:905300000", "er:protector:5260000",
                 "er:protector:5260100", "er:protector:5260200", "er:protector:5260300"),
            ),
            Chapter(
                "盖乌斯的剑型长矛与重力旋刺", "Gaius’s Sword Lance and Spinning Gravity Thrust",
                "盖乌斯的剑型长矛适合骑战，需21力气、11灵巧。基础战技为贯穿，也可装配重力旋刺，旋身突进后再发动一次能追加突刺。",
                "Gaius’s Sword Lance excels on horseback and needs 21 Strength and 11 Dexterity. Its base "
                "skill is Impaling Thrust. It also accepts Spinning Gravity Thrust, which you can repeat for "
                "a second lunge.",
                ("er:weapon:3500000", "er:gem:400000", "er:skill:4000"),
            ),
            Chapter(
                "山猪骑士的追忆与盖乌斯套装", "The Wild Boar Rider’s Remembrance and Gaius’s Set",
                "盖乌斯是梅瑟莫的将领和朋友。山猪骑士的追忆可换岩块刀刃，需48智力，蓄力能让岩刃出现三次。套装里还有盖乌斯本人无法穿戴的腿甲。",
                "Gaius served as Messmer’s commander and was also his friend. Trade the Wild Boar Rider’s "
                "remembrance for Blades of Stone. This sorcery needs 48 Intelligence and strikes three times "
                "when charged. The set includes greaves Gaius himself could not wear.",
                ("er:goods:2002900", "er:goods:2004700", "er:npc:905000000", "er:protector:3010000",
                 "er:protector:3010100", "er:protector:3010200", "er:protector:3010300"),
            ),
            Chapter(
                "火焰骑士笔记第一册与火油脂", "Fire Knight’s Cookbook [1] and Greases",
                "梅瑟莫火油脂用一份瘤脂和一只黑火蝶。再加一条绳索能做快速涂抹的附绳版本，持续时间较短。使用前先确认武器能涂油脂。",
                "One Knot Resin and one Black Pyrefly make Messmerfire Grease. Add String for a drawstring "
                "version that goes on faster but wears off sooner. Check that the weapon accepts grease.",
                ("er:goods:2001400", "er:goods:2001500", "er:goods:2009327", "er:goods:2020004",
                 "er:goods:2020006", "er:goods:15400", "er:goods:8500"),
            ),
            Chapter(
                "火焰骑士与考古学者的余火配方", "Ember Recipes from Fire Knights and Antiquity Scholars",
                "火焰骑士笔记第二册用三份梅瑟莫的余火做蜷曲火焰，命中时形成小火蛇。考古学者笔记第一册则用一份余火、两份劳弗巢穴和一份野兽角做火精灵石。",
                "Fire Knight’s Cookbook [2] uses three Embers of Messmer for a Fire Coil that forms a small "
                "fire serpent on impact. Antiquity Scholar’s Cookbook [1] pairs one ember with two Rauh "
                "Burrows and a Beast Horn for a Fire Spritestone.",
                ("er:goods:2003180", "er:goods:2009340", "er:goods:2020030", "er:goods:2003190",
                 "er:goods:2009341", "er:goods:2020029", "er:goods:2015000"),
            ),
            Chapter(
                "黑火蝶与余火做成的两种大壶", "Hefty Pots Made with Pyreflies or Embers",
                "大火焰壶用三份红肉蘑菇和两只黑火蝶。大燃炉壶只要两份红肉蘑菇，另加两份梅瑟莫的余火和一个燃炉面具，投出后卷起火焰漩涡。",
                "Make a Hefty Fire Pot with three Redflesh Mushrooms and two Black Pyreflies. A Hefty Furnace "
                "Pot takes two mushrooms, two Embers of Messmer and one Furnace Visage to create a vortex of fire.",
                ("er:goods:2000300", "er:goods:2009309", "er:goods:2000680", "er:goods:2009323",
                 "er:goods:2009500", "er:goods:2020002", "er:goods:2020035"),
            ),
            Chapter(
                "火焰增伤、蓄力与战技消耗", "Fire Damage, Charging and Skill Costs",
                "火对蝎提高火属性攻击力但降低减伤率，带火破露滴可临时增强火攻。蓄力看葛孚雷的肖像，增强战技看壶的碎片，降低战技消耗看卡利亚徽章，增强祷告看立誓布。",
                "Fire Scorpion Charm trades defense for stronger fire attacks. The cracked tear gives a "
                "temporary boost. Compare Godfrey Icon for charging, jar shards for skill damage, Carian "
                "Filigreed Crest for skill FP costs and Canvas Talismans for incantations.",
                ("er:accessory:2020", "er:goods:11028", "er:goods:250", "er:accessory:3090",
                 "er:accessory:1230", "er:accessory:1231", "er:accessory:6020", "er:accessory:3040",
                 "er:accessory:3050"),
            ),
            Chapter(
                "抗火护符与腌制肝", "Flamedrake Talismans and Pickled Liver",
                "要常驻火属性减伤，可对照火龙徽护符各档。黑火蝶还可配三颗拉答果实、一份野兽肝和一份蝎子肝，做成临时提升火属性减伤率的抗火腌制肝。",
                "Compare Flamedrake Talisman ranks for sustained fire protection. For a temporary boost, make "
                "Fireproof Pickled Liver from a Black Pyrefly, three Rada Fruit, a Beast Liver and a Scorpion "
                "Liver.",
                ("er:accessory:4020", "er:accessory:4021", "er:accessory:4022", "er:accessory:7100",
                 "er:goods:2001130", "er:goods:2009303", "er:goods:2020001", "er:goods:15010",
                 "er:goods:2015030"),
            ),
            Chapter(
                "火焰骑士兵器与圣印记的锻造石", "Smithing Stones for Fire Knight Weapons and Seal",
                "昆兰的大剑、火焰骑士大剑、短剑和圣印记都可升至＋25。普通锻造石每档覆盖三级，升到＋24后换古龙岩锻造石。",
                "Queelign’s Greatsword, the Fire Knight’s Greatsword, Shortsword and Seal all reach +25. Each "
                "numbered Smithing Stone covers three levels. After +24, use an Ancient Dragon Smithing Stone.",
                ("er:goods:10100", "er:goods:10101", "er:goods:10102", "er:goods:10103", "er:goods:10104",
                 "er:goods:10105", "er:goods:10106", "er:goods:10107", "er:goods:10140"),
            ),
            Chapter(
                "穿刺者矛、蛇连枷与对剑的失色强化", "Somber Stones for the Spear, Flail and Twin Blades",
                "穿刺者矛、蛇连枷和蕾菈娜的对剑都能强化至＋10。前九级逐级用对应编号的失色锻造石，最后一级用古龙岩失色锻造石。",
                "The Spear of the Impaler, Serpent Flail and Rellana’s Twin Blades all reach +10. Use the "
                "numbered Somber stones through +9, then a Somber Ancient Dragon Smithing Stone.",
                ("er:goods:10160", "er:goods:10161", "er:goods:10162", "er:goods:10163", "er:goods:10164",
                 "er:goods:10165", "er:goods:10166", "er:goods:10167", "er:goods:10200", "er:goods:10168"),
            ),
            Chapter(
                "梅瑟莫士兵与墓地铃兰", "Messmer Soldiers and Grave Glovewort",
                "调灵要区分普通骨灰和有名字的骨灰。梅瑟莫士兵这一类普通骨灰用墓地铃兰，编号对应目标等级。升到＋10需大朵墓地铃兰。",
                "For ordinary ashes such as the Messmer Soldier Ashes, match the Grave Glovewort number to "
                "the next level. The final step to +10 takes Great Grave Glovewort.",
                ("er:goods:10900", "er:goods:10901", "er:goods:10902", "er:goods:10903", "er:goods:10904",
                 "er:goods:10905", "er:goods:10906", "er:goods:10907", "er:goods:10908", "er:goods:10909"),
            ),
            Chapter(
                "火焰骑士、黑骑士与灵依墓地铃兰", "Ghost Glovewort for Fire Knights and Black Knights",
                "昆兰、希德、安卓斯和修都以自己的名字受召。这类骨灰用灵依墓地铃兰逐级强化，最后一级需要大朵灵依墓地铃兰。",
                "Queelign, Hilde, Andreas and Huw are summoned by name. Tune renowned ashes with the numbered "
                "Ghost Gloveworts, then use Great Ghost Glovewort to reach +10.",
                ("er:goods:10910", "er:goods:10911", "er:goods:10912", "er:goods:10913", "er:goods:10914",
                 "er:goods:10915", "er:goods:10916", "er:goods:10917", "er:goods:10918", "er:goods:10919"),
            ),
        ),
    ),
)
