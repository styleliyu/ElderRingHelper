"""Frenzied flame, madness management and godslayer incantations."""

from .topic_collection_model import Chapter, Collection


_SMITHING_STONES = (
    "er:goods:10100", "er:goods:10101", "er:goods:10102", "er:goods:10103", "er:goods:10104", "er:goods:10105",
    "er:goods:10106", "er:goods:10107", "er:goods:10140",
)

_SOMBER_STONES = (
    "er:goods:10160", "er:goods:10161", "er:goods:10162", "er:goods:10163", "er:goods:10164", "er:goods:10165",
    "er:goods:10166", "er:goods:10167", "er:goods:10200", "er:goods:10168",
)


FAITH_STYLES: tuple[Collection, ...] = (
    Collection(
        "frenzy-incantations", "癫火祷告与发狂", "Frenzied Flame Incantations and Madness",
        "远处单个敌人用划空癫火，近身抓褪色者用发狂扩散。出手前也看看自己的发狂量表。想稳住连续施法的节奏，可以先补理智，等量表升高再用发狂苔药。",
        "Use Frenzied Burst for a distant target or Inescapable Frenzy to grab a Tarnished up close. Check "
        "your own madness gauge before casting again. Raise Focus beforehand and use Clarifying Boluses as "
        "buildup rises.",
        (
            Chapter(
                "一格起步，先试癫火", "Start With One Slot",
                "到啜泣半岛的病村外一带找「癫火」，在赐福记忆。预言家开局有指头圣印记，信仰 16 正好够用。其他出身拿这枚印记需力气 4、信仰 10。癫火消耗 16 点专注值，蓄力能扩大散射范围。敌人会受伤，自己也会累积发狂。",
                "Look near Ailing Village Outskirts on the Weeping Peninsula and memorize The Flame of "
                "Frenzy at a site of grace. Prophets start with a Finger Seal and the required 16 Faith. The "
                "seal takes 4 Strength and 10 Faith. The spell costs 16 FP and spreads wider when charged. "
                "It damages enemies and builds madness in the caster too.",
                (
                    "er:goods:7310", "er:place:611004", "er:class:3005", "er:weapon:34000000", "er:goods:9101",
                    "er:place:61002",
                ),
            ),
            Chapter(
                "发狂扩散能抓住谁", "Who Can Be Grabbed",
                "把火焰伤害和异常状态分开看。发狂只对褪色者有效。信仰 21、专注值 22 的发狂扩散只能近身抓住褪色者，施法者也会累积发狂。找这道祷告，可留意从弃置恶兆的地底往癫火封印下行的石棺平台。",
                "Fire can deal damage even when madness will not take hold. Madness affects only Tarnished. "
                "Inescapable Frenzy needs 21 Faith and 22 FP, grabs a Tarnished at close range and builds "
                "madness in the caster too. Look on the coffin platforms descending from the Subterranean "
                "Shunning-Grounds toward the Frenzied Flame Proscription.",
                ("er:goods:7300", "er:place:35000", "er:place:350004"),
            ),
            Chapter(
                "远处单个目标用划空癫火", "Frenzied Burst at Range",
                "信仰 22 时，给划空癫火留一格和 24 点专注值。瞄准远处单个目标，蓄力能提高威力、突破防御。常等到蓄满再放，可用葛孚雷的肖像加强蓄力祷告。若想缩短咏唱，可换拉达冈的肖像。找祷告可从利耶尼亚的群集灵庙一带查起。",
                "Reserve one slot and 24 FP for Frenzied Burst at 22 Faith. Aim at one distant target and "
                "charge to hit harder and pierce defenses. Godfrey Icon strengthens charged casts. Radagon "
                "Icon shortens casting time. Look around the Mausoleum Compound in Liurnia for the spell.",
                ("er:goods:7320", "er:accessory:3090", "er:accessory:3070", "er:place:620041"),
            ),
            Chapter(
                "夏玻利利的嘶吼会把攻击引向自己", "Howl of Shabriri Draws Attacks",
                "夏玻利利的嘶吼要信仰 33，消耗 21 点专注值。吼声会让自己与周围人物都累积发狂，之后还更容易受到敌人攻击。如果只想替同伴引开敌人，可把记忆空格留给别的祷告，改戴夏玻利利之祸。",
                "Howl of Shabriri costs 21 FP at 33 Faith. It builds madness in you and those around you, "
                "then makes you a more likely target. To draw attacks away from an ally while keeping the "
                "spell slot free, equip Shabriri's Woe.",
                ("er:goods:7330", "er:accessory:6050"),
            ),
            Chapter(
                "持续喷火选难耐癫火还是米德拉的癫火", "Choosing a Sustained Flame",
                "两道都能边走边放，起手都要 22 点专注值，持续施放还会消耗。化圣雪原的难耐癫火要信仰 31、一格记忆，起手消耗 40 点精力。米德拉的癫火要信仰 41、两格记忆，起手消耗 20 点精力。准备翻滚时要留意剩余精力。",
                "Both let you walk while casting, cost 22 FP to start and consume more as you continue. "
                "Unendurable Frenzy from the Consecrated Snowfield takes 31 Faith, one slot and 40 initial "
                "stamina. Midra's Flame of Frenzy takes 41 Faith, two slots and 20 initial stamina. Leave "
                "enough stamina to roll.",
                ("er:goods:7311", "er:goods:2007300", "er:place:65002"),
            ),
            Chapter(
                "追忆换祷告还是永罚大剑", "Trading the Lord of Frenzied Flame's Remembrance",
                "在米德拉府邸击败「癫火之王」米德拉，拿追忆找「解指」恩雅。想持续喷火就换米德拉的癫火。另一件奖励永罚大剑要力气 20、灵巧 15、信仰 20，自带黄金穿刺，武器面板没有发狂累积。",
                "Defeat Midra, Lord of Frenzied Flame in Midra's Manse and take his remembrance to Finger "
                "Reader Enia. Choose Midra's Flame of Frenzy for sustained fire. The Greatsword of Damnation "
                "needs 20 Strength, 15 Dexterity and 20 Faith. It has Golden Crux and no innate madness "
                "buildup.",
                (
                    "er:goods:2002908", "er:npc:905051000", "er:npc:110200", "er:place:28000",
                    "er:weapon:3510000", "er:skill:5220",
                ),
            ),
            Chapter(
                "换癫火圣印记后还要看信仰", "What the Frenzied Flame Seal Changes",
                "海妲支线可得癫火圣印记。它没有能力门槛，重量为零，能强化癫火祷告。法术本身的信仰要求照旧。印记在未强化时显示的 55 是用它直接击打的发狂累积，不能照搬到每发祷告上。差一点信仰可选双指的传说或信仰瘤结晶露滴。",
                "Hyetta's quest offers the weightless Frenzied Flame Seal. It boosts frenzy incantations and "
                "has no stat requirements. Each spell still needs its own Faith. The seal's 55 madness at +0 "
                "is for direct weapon hits. For a little more Faith, consider Two Fingers Heirloom or the "
                "Faith-knot Crystal Tear.",
                ("er:weapon:34090000", "er:npc:131010", "er:accessory:1090", "er:goods:11024"),
            ),
            Chapter(
                "黑头罩看自己，老翁的欢愉看周围", "Your Own Madness or Madness Nearby",
                "黑头罩重 2.7，自己发狂时才会提高攻击力。老翁的欢愉重 0.9，占一个护符栏，触发条件是周围有人发狂。量表上涨和真正发狂是两件事。若打算把自己的量表压低，换头盔时就不必为黑头罩留位置。",
                "Black Dumpling weighs 2.7 and increases attack power when you suffer madness. Aged One's "
                "Exultation weighs 0.9, takes a talisman slot and triggers when madness occurs nearby. "
                "Buildup alone does not trigger either. If you keep your own gauge low, consider another "
                "headpiece.",
                ("er:protector:2020000", "er:accessory:8060"),
            ),
            Chapter(
                "癫狂皮手套能突刺，也看周围是否发狂", "Madding Hand at Close Range",
                "癫狂皮手套是一件重 1 的拳类武器，力气和灵巧各要 8，还要智力 13、信仰 20。周围有人发狂时，它能提高攻击力。专用战技贯穿癫狂手花 13 点专注值向前突刺，能大量累积发狂。手套本身在未强化时的累积为 55。",
                "Madding Hand is a fist weapon weighing 1. It needs 8 Strength, 8 Dexterity, 13 Intelligence "
                "and 20 Faith. It raises attack power when madness occurs nearby. Madding Spear-Hand Strike "
                "costs 13 FP and inflicts heavy buildup with a thrust. The weapon itself lists 55 madness at "
                "+0.",
                ("er:weapon:21530000", "er:skill:5320"),
            ),
            Chapter(
                "维克的战矛突进时也会让自己累积发狂", "Vyke's War Spear and Self-Buildup",
                "在镇静教堂附近找「烧灼指痕」维克，战矛和指痕葡萄都与这次遭遇有关。持矛需力气 16、灵巧 20、信仰 18。癫火突击消耗 14 点专注值，跳起下刺后引发爆炸，自己也会累积发狂。量表快满时先停手。",
                "Look for Festering Fingerprint Vyke near the Church of Inhibition for the spear and "
                "Fingerprint Grape. The spear takes 16 Strength, 20 Dexterity and 18 Faith. Frenzyflame "
                "Thrust costs 14 FP, leaps forward and explodes on impact. It builds madness in you too, so "
                "check your gauge first.",
                ("er:weapon:17050000", "er:skill:1050", "er:npc:130400", "er:goods:8126", "er:place:620055"),
            ),
            Chapter(
                "娜娜亚烛火能持续向身边散火", "Sustained Fire With Nanaya's Torch",
                "在米德拉府邸的二楼小房间附近找娜娜亚烛火。火把要力气和灵巧各 10、智力 14、信仰 16。按住战技「弱小王的癫火」可以持续散火，自己和周围人物都会累积发狂。火把和维克的战矛在未强化时，武器发狂累积都是 65。",
                "Look near the Second Floor Chamber in Midra's Manse. Nanaya's Torch needs 10 Strength, 10 "
                "Dexterity, 14 Intelligence and 16 Faith. Hold Feeble Lord's Frenzied Flame to scatter fire "
                "and build madness in yourself and those nearby. The torch and Vyke's spear each list 65 "
                "madness at +0.",
                ("er:weapon:24500000", "er:skill:5330", "er:place:280003"),
            ),
            Chapter(
                "癫火调香瓶近身怎样用", "Frenzyflame Perfume Bottle Up Close",
                "在谷底森林的废弃教堂一带找这把重 1 的武器。它要力气 3、灵巧 10、智力和信仰各 12。未强化时火攻击力 112，发狂累积 60。敌人举盾挡住攻势时，可用自带的踢击破防。调香师护符可用来提高调香术的威力。",
                "Look near the Church Ruins in the Abyssal Woods. This weapon weighs 1 and needs 3 Strength, "
                "10 Dexterity, 12 Intelligence and 12 Faith. At +0, it lists 112 fire attack and 60 madness. "
                "Use its Kick to break a guard. Perfumer's Talisman enhances perfuming arts.",
                ("er:weapon:61520000", "er:skill:503", "er:accessory:2220", "er:place:68600", "er:place:686004"),
            ),
            Chapter(
                "指纹石盾用盾牌冲击还是突进冲击", "Shield Bash or Shield Crash",
                "通往癫火封印的下行路上还能找指纹石盾。盾重 29，要力气 48，未强化时直接攻击的发狂累积为 70。自带的盾牌冲击消耗 10 点专注值。想边防御边推得更远，可在近黄金树的山丘一带找突进冲击战灰，起手要 12 点。担心超重可选大壶众武护符。",
                "Look for the Fingerprint Stone Shield on the descent to the Proscription. It weighs 29, "
                "requires 48 Strength and lists 70 madness on weapon hits at +0. Its Shield Bash costs 10 "
                "FP. For a longer guarded advance, look near Erdtree-Gazing Hill for Shield Crash. It takes "
                "12 FP to start. Great-Jar's Arsenal raises equip load.",
                (
                    "er:weapon:32130000", "er:skill:300", "er:gem:30800", "er:skill:308", "er:place:630000",
                    "er:accessory:1032",
                ),
            ),
            Chapter(
                "轻盾补理智，怎样留住右手战技", "Light Shields for Focus and Right-Hand Skills",
                "只想提高理智，可选三面重 2 的小盾。力气 8 能拿裂缝盾或巡礼教堂一带的罪人盾。再有灵巧 10，可去遗迹迷宫附近找旋角盾，兼顾免疫力和健壮度。想直接使用右手战技，可用砥石小刀给盾装上「无战技」。",
                "Three small shields weighing 2 raise Focus. At 8 Strength try the Rift Shield or the Shield "
                "of the Guilty from around the Church of Pilgrimage. With 10 Dexterity too, look near Ruined "
                "Labyrinth for the Spiralhorn Shield to help Immunity and Robustness as well. Put No Skill "
                "on the shield with a Whetstone Knife to use your right-hand skill.",
                (
                    "er:weapon:30110000", "er:weapon:31170000", "er:weapon:30190000", "er:place:611012",
                    "er:place:620040", "er:gem:30900", "er:skill:10", "er:goods:8590",
                ),
            ),
            Chapter(
                "防发狂，头部防具先看理智", "Comparing Headgear for Focus",
                "流浪商人帽子重 3，理智为 31。指痕头盔重 4.6，理智为 5。黑头罩的理智为 0。若想节省祷告消耗，祷告粪金龟的理智为 27，但会让自己受到更多伤害。老翁面具能补灵巧，也有降低理智的代价。",
                "Nomadic Merchant's Chapeau weighs 3 and has 31 Focus. The Fingerprint Helm weighs 4.6 and "
                "has 5. Black Dumpling has 0. The Incantation Scarab has 27 and reduces casting costs, at "
                "the expense of taking more damage. Okina Mask raises Dexterity but lowers Focus.",
                ("er:protector:250000", "er:protector:950000", "er:protector:1901000", "er:protector:872000"),
            ),
            Chapter(
                "防发狂与催眠，选理智角饰品还是斑斓项链", "Raising Focus Before Combat",
                "常被发狂或催眠打断，可从三款理智角饰品中选一件。还想补免疫力和健壮度，可换斑斓项链。临时应对多种异常时，可在灵药圣杯瓶里调入斑斓硬露滴。已经积起的发狂量表另用苔药或镇定处理。",
                "Choose a Clarifying Horn Charm for resistance to madness and sleep. A Mottled Necklace also "
                "helps Immunity and Robustness. For temporary protection against several ailments, mix a "
                "Speckled Hardtear into the Flask of Wondrous Physick. Use boluses or Lucidity for existing "
                "buildup.",
                (
                    "er:accessory:1180", "er:accessory:1181", "er:accessory:7060", "er:accessory:1200",
                    "er:accessory:1201", "er:accessory:7080", "er:goods:11006", "er:goods:250",
                ),
            ),
            Chapter(
                "发狂苔药留在量表快满时用", "Boluses Before the Gauge Fills",
                "在癫火村外一带找罹病者的制作笔记【１】和耶罗眼珠。备好工具皮袋，每份发狂苔药要夜露赫帕草 2 株、洞窟苔藓的结晶和耶罗眼珠各 1 份。它能减轻已经累积的发狂，留意量表，别等发狂后才吃。",
                "Look around Frenzied Flame Village Outskirts for Frenzied's Cookbook [1] and the Eye of "
                "Yelough. With a Crafting Kit, combine two Dewkissed Herba, one Crystal Cave Moss and one "
                "Eye of Yelough per Clarifying Bolus. Use it to lower buildup before the gauge fills.",
                (
                    "er:goods:960", "er:goods:9440", "er:goods:8500", "er:goods:20710", "er:goods:20842",
                    "er:goods:20740", "er:place:620054",
                ),
            ),
            Chapter(
                "耶罗眼珠留给苔药还是肉干", "Saving an Eye of Yelough for Cured Meat",
                "手头还有耶罗眼珠，可在化圣雪原找流浪战士的制作笔记【２３】。理智肉干用罗亚原种果实 5 颗、眠卵、耶罗眼珠和肉片各 1 份。换白色肉片做理智白肉干，提升较小，维持更久。若只剩一颗眼珠，先看是否需要补做苔药。",
                "Find Nomadic Warrior's Cookbook [23] in the Consecrated Snowfield. Clarifying Cured Meat "
                "takes five Rimed Rowa, one Slumbering Egg, one Eye of Yelough and one Sliver of Meat. Use a "
                "Strip of White Flesh for a smaller, longer-lasting boost. If you have one eye left, check "
                "your bolus supply first.",
                (
                    "er:goods:9309", "er:goods:1130", "er:goods:1330", "er:goods:20722", "er:goods:15120",
                    "er:goods:15000", "er:goods:15160",
                ),
            ),
            Chapter(
                "不带苔药时，用镇定减轻量表", "Lucidity as an Alternative to Boluses",
                "在书斋入口一带找魔法「镇定」。它需要智力 17、专注值 10，占一格，能边走边减轻发狂与催眠的累积。力气 6 就能配辉石杖。想省掉换杖的动作，力气 7、智力和信仰各 25 时，可用无上远方杖兼放镇定和癫火。",
                "Look near Study Hall Entrance for Lucidity. This one-slot sorcery takes 17 Intelligence and "
                "10 FP and reduces madness and sleep buildup while moving. A Glintstone Staff works at 6 "
                "Strength. At 7 Strength, 25 Intelligence and 25 Faith, the Staff of the Great Beyond casts "
                "both Lucidity and The Flame of Frenzy.",
                ("er:goods:4480", "er:weapon:33000000", "er:weapon:33510000", "er:place:341100"),
            ),
            Chapter(
                "一旦发狂，红瓶和蓝瓶各补什么", "Recovering After Madness",
                "一旦发狂，血量和专注值都会受损。用红露滴圣杯瓶回血，用蓝露滴圣杯瓶补专注值。若准备连续施法，在赐福多分几次给蓝瓶。红种子护符提高红瓶恢复量，蓝种子护符提高蓝瓶恢复量。",
                "Madness costs both HP and FP. Drink from the Crimson flask for HP and the Cerulean flask "
                "for FP. Allocate more Cerulean uses at a site of grace for sustained casting. The Crimson "
                "Seed Talisman improves the red flask and the Cerulean Seed Talisman improves the blue one.",
                ("er:goods:1001", "er:goods:1051", "er:accessory:5000", "er:accessory:5010"),
            ),
            Chapter(
                "用龟裂壶往前扔，系上绳索往后扔", "Throwing a Frenzied Flame Pot Ahead or Behind",
                "到水帘瀑布一带找发狂工匠的制作笔记【１】。备一个空龟裂壶，用白肉蘑菇和灯笼虫各 1 份做癫火壶，投向面前的目标。想边撤边扔向身后，另加 1 条绳索做附绳癫火壶。",
                "Look near Divided Falls for Mad Craftsman's Cookbook [1]. Use an empty Cracked Pot, one "
                "Whiteflesh Mushroom and one Winter-Lantern Fly for a forward throw. Add one String to make "
                "a Roped Frenzied Flame Pot for throwing behind you as you retreat.",
                (
                    "er:goods:2009325", "er:goods:2000710", "er:goods:2000760", "er:goods:9500",
                    "er:goods:2020003", "er:goods:2020016", "er:goods:15400", "er:place:686001",
                ),
            ),
            Chapter(
                "换大癫火壶，需要哪本笔记", "Switching to Hefty Frenzied Flame Pots",
                "在谷底森林一带找发狂工匠的制作笔记【２】学做大癫火壶。它要空的大龟裂壶、白肉蘑菇 3 份和灯笼虫 2 只，能大幅累积发狂。想提高投掷壶的威力，可选友好壶或壶头罩。大壶头罩重 12.3，换装前先看负重。",
                "Mad Craftsman's Cookbook [2] near the Abyssal Woods teaches the Hefty Frenzied Flame Pot. "
                "It delivers heavy madness buildup and uses an empty Hefty Cracked Pot, three Whiteflesh "
                "Mushrooms and two Winter-Lantern Flies. Try Companion Jar or the Jar helm for throws. Check "
                "equip load before using the Greatjar helm, which weighs 12.3.",
                (
                    "er:goods:2009317", "er:goods:2000620", "er:goods:2009500", "er:accessory:2210",
                    "er:protector:1120000", "er:protector:5320000",
                ),
            ),
            Chapter(
                "在地面放迸发癫火，留好专注值", "Setting Surging Frenzied Flame on the Ground",
                "发狂工匠的制作笔记【３】和膨胀葡萄都能从米德拉府邸的府邸大厅一带找起。用 1 份灵墓碑石和 1 颗膨胀葡萄做迸发癫火。它摆在脚下散火，使用时还要消耗专注值。背包里有成品也要看蓝条。",
                "Look near Manse Hall for Mad Craftsman's Cookbook [3] and Swollen Grapes. Combine one "
                "Spiritgrave Stone with one Swollen Grape. Surging Frenzied Flame scatters fire where you "
                "place it on the ground and costs FP to use, so check your gauge even with one ready.",
                (
                    "er:goods:2009338", "er:goods:2003160", "er:goods:2020028", "er:goods:2020017",
                    "er:place:280001",
                ),
            ),
            Chapter(
                "癫火石会给谁回血", "Who Heals Near a Frenzyflame Stone",
                "弃置恶兆的大教堂附近有罹病者的制作笔记【２】。黄色余火和神殿石各 1 份能做癫火石，放置会消耗专注值。靠近它的人只有身怀癫火才能持续回血，其他人反而会累积发狂。要给一般同伴补血，可改带温热石。",
                "Find Frenzied's Cookbook [2] near the Cathedral of the Forsaken. A Frenzyflame Stone takes "
                "one Yellow Ember and one Sanctuary Stone and costs FP to use. It heals nearby bearers of "
                "the frenzied flame. Others build up madness. Bring a Warming Stone for companions who do "
                "not bear the flame.",
                ("er:goods:9441", "er:goods:3311", "er:goods:20845", "er:goods:20795", "er:place:350000"),
            ),
            Chapter(
                "神殿石也能做温热石", "Another Use for Sanctuary Stones",
                "若同伴身上没有癫火，留一块神殿石，配落叶花和火星蝶各 1 份做温热石。配方见流浪战士的制作笔记【１９】。温热石也会消耗专注值，让附近的人持续回血。",
                "For companions who do not bear the flame, save one Sanctuary Stone and add one Erdleaf "
                "Flower and one Smoldering Butterfly. Nomadic Warrior's Cookbook [19] teaches the Warming "
                "Stone recipe. The stone uses FP and restores HP over time to those nearby.",
                ("er:goods:3310", "er:goods:9307", "er:goods:20680", "er:goods:20802"),
            ),
            Chapter(
                "常用祷告、战技和火攻怎么选护符", "Talismans for Incantations, Skills or Fire",
                "想提高攻击祷告威力，看信徒的立誓布和群聚信徒的立誓布。倚重战矛或手套的战技，可用亚历山大的碎片加强战技，或用卡利亚徽章节省战技消耗。火对蝎提高火攻击力，也会降低物理减伤率。",
                "Try Faithful's Canvas Talisman or Flock's Canvas Talisman for offensive incantations. For "
                "the spear or hand skill, use Shard of Alexander for damage or Carian Filigreed Crest for FP "
                "savings. Fire Scorpion Charm raises fire attack at the cost of physical damage negation.",
                (
                    "er:accessory:3040", "er:accessory:3050", "er:accessory:1231", "er:accessory:6020",
                    "er:accessory:2020",
                ),
            ),
            Chapter(
                "普通锻造石留给哪些装备", "Regular Stones for Seals, Shields and Perfume",
                "指头圣印记、辉石杖、指纹石盾、裂缝盾、旋角盾、罪人盾和癫火调香瓶都用普通锻造石。【１】至【８】每档覆盖三级，强化到 +24 后再用古龙岩锻造石升到 +25。",
                "The Finger Seal, Glintstone Staff, Fingerprint Stone Shield, Rift Shield, Spiralhorn "
                "Shield, Shield of the Guilty and Frenzyflame Perfume Bottle take regular Smithing Stones. "
                "Each grade from [1] to [8] covers three levels. Use an Ancient Dragon Smithing Stone for "
                "+25.",
                _SMITHING_STONES,
            ),
            Chapter(
                "失色锻造石留给哪些装备", "Somber Stones for the Frenzied Flame Seal and Weapons",
                "癫火圣印记、无上远方杖、维克的战矛、娜娜亚烛火、癫狂皮手套和永罚大剑都用失色锻造石。从 +1 到 +9 按目标等级找对应编号，最后用古龙岩失色锻造石升到 +10。",
                "The Frenzied Flame Seal, Staff of the Great Beyond, Vyke's War Spear, Nanaya's Torch, "
                "Madding Hand and Greatsword of Damnation take Somber Smithing Stones. Match grades [1] "
                "through [9] to each upgrade level, then use a Somber Ancient Dragon Smithing Stone for +10.",
                _SOMBER_STONES,
            ),
        ),
    ),
    Collection(
        "black-flame-incantations", "黑焰祷告与狩猎神祇", "Black Flame and Godslayer Incantations",
        "信仰 17 就能给右手的短矛附上黑焰。到 20 可远投黑焰，28 能向前横扫。想把记忆空格留给别的祷告，可用自带黑焰漩涡的神皮剥制剑，或给手边合适的长柄兵器换战灰。",
        "Buff a Short Spear with Black Flame Blade at 17 Faith. Throw Black Flame at 20 or sweep a group at "
        "28. To keep spell slots free, use Black Flame Tornado on the Godskin Peeler or equip its Ash of War "
        "on a suitable polearm.",
        (
            Chapter(
                "预言家用短矛，先把信仰升到 17", "Start With the Prophet's Short Spear",
                "预言家开局有短矛、指头圣印记和 16 信仰。短矛要力气和灵巧各 10，印记要力气 4、信仰 10。升 1 点信仰就达到黑焰刀刃的门槛。其他出身可在圆桌厅堂找孪生老妪，短矛 600 卢恩，指头圣印记 800 卢恩。",
                "Prophets start with a Short Spear, Finger Seal and 16 Faith. The spear takes 10 Strength "
                "and Dexterity, the seal 4 Strength and 10 Faith. Add one Faith for Black Flame Blade. Other "
                "classes can buy the spear for 600 runes and the seal for 800 from the Twin Maiden Husks at "
                "Roundtable Hold.",
                ("er:class:3005", "er:weapon:16000000", "er:weapon:34000000", "er:npc:160000", "er:place:11100"),
            ),
            Chapter(
                "一本神皮祷告书，先学附魔还是投火", "Which Prayerbook Spell to Buy First",
                "在史东薇尔城的城墙塔一带找神皮祷告书，交给结缘教堂的米利耶。常拿兵器贴身打，花 6000 卢恩学黑焰刀刃。想隔着距离投火，花 7500 卢恩学黑焰。两道各占一格，买好后还要在赐福记忆。",
                "Look around Rampart Tower in Stormveil Castle for the Godskin Prayerbook. Give it to Miriel "
                "at the Church of Vows. Spend 6,000 runes on Black Flame Blade for melee or 7,500 on Black "
                "Flame for ranged attacks. Memorize the spells at a site of grace. Each needs one slot.",
                (
                    "er:goods:8857", "er:place:10000", "er:place:100005", "er:npc:133000", "er:place:620039",
                    "er:goods:9101",
                ),
            ),
            Chapter(
                "黑焰刀刃接在其他动作之后", "Weaving Black Flame Blade Into Melee",
                "左手拿印记，右手拿标准短矛。信仰 17 时，花 15 点专注值和 10 点精力给右手武器缠上黑焰。它能紧接其他动作施放，附魔时间短，贴近敌人再用。命中后敌人还会持续掉血。换过质变的兵器要先确认还能附魔。",
                "Hold a seal on the left and a standard Short Spear on the right. At 17 Faith, spend 15 FP "
                "and 10 stamina to buff the weapon. Cast right after another action once in reach. The buff "
                "is brief and hits keep draining HP. Check that your weapon still accepts buffs if you "
                "change its affinity.",
                ("er:goods:6250", "er:skill:10"),
            ),
            Chapter(
                "保留贯穿，还是改用炎击", "Keep Impaling Thrust or Switch to Flaming Strike",
                "短矛自带贯穿，印记的「无战技」能让你直接用右手的贯穿，花 9 点专注值向前破防。若换成炎击战灰，先花 4 点喷火，再用重攻击花 10 点横扫并给兵器附火。这套战技不占记忆空格。",
                "The Short Spear comes with Impaling Thrust. No Skill on the seal lets you use that "
                "right-hand thrust for 9 FP against a guard. Switch to Flaming Strike for a 4 FP burst and a "
                "10 FP strong-attack follow-up that sweeps and coats the weapon in fire. The skill takes no "
                "spell slots.",
                ("er:skill:101", "er:gem:21400", "er:skill:214"),
            ),
            Chapter(
                "单发黑焰要不要蓄力", "Black Flame for a Single Target",
                "黑焰要信仰 20、专注值 18。直接投掷消耗 25 点精力，蓄力施放消耗 33 点。蓄力能提高威力，让火球命中后爆炸。命中后的黑焰还会继续削减血量。常蓄力可选葛孚雷的肖像，想尽快出手可选拉达冈的肖像。",
                "Black Flame needs 20 Faith and 18 FP. A normal throw takes 25 stamina and a charged one "
                "takes 33. Charge for a stronger projectile that explodes on impact. The flame keeps "
                "draining HP after a hit. Try Godfrey Icon for charged casts or Radagon Icon for faster "
                "casting.",
                ("er:goods:6210", "er:accessory:3090", "er:accessory:3070"),
            ),
            Chapter(
                "信仰 27 换狩猎神祇圣印记", "Switching to the Godslayer's Seal",
                "在史东薇尔城找神皮祷告书时，也可在城墙塔一带找狩猎神祇圣印记。它重 1.5，要力气 4、信仰 27，能强化狩猎神祇的祷告。想从黑焰换到横扫黑焰，还要再加 1 点信仰。差一点信仰可选双指的传说或信仰瘤结晶露滴。",
                "Look for the Godslayer's Seal around Rampart Tower while seeking the prayerbook. It weighs "
                "1.5 and boosts godslayer incantations at 4 Strength and 27 Faith. Scouring Black Flame "
                "needs one more point of Faith. Try Two Fingers Heirloom or the Faith-knot Crystal Tear to "
                "reach a requirement.",
                ("er:weapon:34010000", "er:accessory:1090", "er:goods:11024"),
            ),
            Chapter(
                "风车村拿横扫黑焰和神皮剥制剑", "Scouring Black Flame and the Godskin Peeler",
                "在亚坛高原的风车村多明努拉击败神皮使徒，可得横扫黑焰和神皮剥制剑。横扫黑焰要信仰 28、专注值 21，能朝前铺开火焰，蓄力后范围更大。剥制剑只要力气 17、灵巧 22，想近战就用它自带的黑焰漩涡。",
                "Defeat the Godskin Apostle at Dominula, Windmill Village in Altus for Scouring Black Flame "
                "and the Godskin Peeler. Cast a fan of flame ahead at 28 Faith for 21 FP, or charge to cover "
                "more ground. The Peeler requires 17 Strength and 22 Dexterity and comes with Black Flame "
                "Tornado.",
                ("er:goods:6230", "er:weapon:10010000", "er:place:6300700", "er:place:630013"),
            ),
            Chapter(
                "被围住用黑焰仪式，连续进攻用神皮襁褓", "Black Flame Ritual and Godskin Swaddling Cloth",
                "唤灵洞窟的首领奖励里有黑焰仪式和神皮襁褓。仪式需信仰 42、专注值 30，占一格，围着自己放出一圈黑焰，蓄力可扩大火圈。神皮襁褓要靠连续攻击回血，拿剥制剑时可把它留给近身连击。",
                "The boss encounter in Spiritcaller Cave rewards Black Flame Ritual and Godskin Swaddling "
                "Cloth. The one-slot ritual costs 30 FP at 42 Faith and surrounds you with black flame. "
                "Charge to widen the circle. The talisman restores HP on successive attacks, an option for "
                "melee strings with the Peeler.",
                ("er:goods:6240", "er:accessory:5040", "er:place:31220"),
            ),
            Chapter(
                "火山官邸拿贵族气场和神皮缝针", "Noble Presence and the Godskin Stitcher",
                "在火山官邸的艾格蕾教堂一带击败神皮贵族，可得贵族气场和神皮缝针。信仰 26 时花 20 点专注值，用腹部的冲击波弹开周围敌人，蓄力可增强。想专门加强贵族气场可穿神皮贵族长袍，长袍重 6.3。",
                "Defeat the Godskin Noble near the Temple of Eiglay in Volcano Manor for Noble Presence and "
                "the Godskin Stitcher. At 26 Faith, spend 20 FP to repel surrounding foes with a shockwave "
                "from the belly. Charge to strengthen it. The Godskin Noble Robe weighs 6.3 and enhances "
                "Noble Presence.",
                (
                    "er:goods:6270", "er:weapon:6010000", "er:npc:903570000", "er:place:16000",
                    "er:place:160001", "er:protector:530100",
                ),
            ),
            Chapter(
                "神皮缝针能附魔，也能打突刺反击", "Buffing the Stitcher for Thrust Counters",
                "神皮缝针是重刺剑，重 7，需要力气 14、灵巧 17。想用黑焰刀刃，可保留标准属性和原有的贯穿，再把信仰补到 17。抓敌人出招的时机突刺，矛护符能增强这类反击。贯穿也有单独的战灰。想改用黑焰漩涡，可换剥制剑或下文的长柄兵器。",
                "The Godskin Stitcher weighs 7 and takes 14 Strength and 17 Dexterity. Keep the standard "
                "affinity and add 17 Faith for Black Flame Blade. Spear Talisman boosts thrust counters. "
                "Impaling Thrust also has a separate Ash of War. For Black Flame Tornado, use the Peeler or "
                "a compatible polearm.",
                ("er:gem:10100", "er:accessory:2060"),
            ),
            Chapter(
                "黑焰庇佑减少物理伤害，也会少回血", "The Healing Cost of Black Flame's Protection",
                "黑焰庇佑用一格记忆，需信仰 30、专注值 30。它提高自己的物理减伤率，也会减少各种方式的回血量。计划频繁喝红瓶时，可改用龙徽大盾护符防物理伤害。红种子护符专门提高红露滴圣杯瓶的恢复量。",
                "Black Flame's Protection uses one slot, 30 Faith and 30 FP. It raises physical damage "
                "negation but reduces healing from all sources. For a fight with frequent flask use, "
                "consider Dragoncrest Greatshield Talisman for physical defense. Crimson Seed Talisman "
                "improves healing from the Crimson flask.",
                ("er:goods:6260", "er:accessory:4003", "er:accessory:5000", "er:goods:1001"),
            ),
            Chapter(
                "两格记忆怎样兼顾近战与远攻", "Planning Two Spell Slots",
                "信仰 20 时，一格带黑焰刀刃贴身打，一格留黑焰远投。信仰 28 时，若前方总是同时出现几个敌人，可把远投换成横扫黑焰。想同时带上黑焰仪式，信仰要到 42，记忆石或诺克史黛拉之月能再添空格。",
                "At 20 Faith, use one slot for Black Flame Blade in melee and the other for ranged Black "
                "Flame. At 28 Faith, swap the ranged slot to Scouring Black Flame for groups ahead. To add "
                "Black Flame Ritual, reach 42 Faith and expand your slots with Memory Stones or Moon of "
                "Nokstella.",
                ("er:goods:10030", "er:accessory:1140"),
            ),
            Chapter(
                "狩猎神祇大剑的女王黑焰要不要追斩", "Following Up With the Queen's Black Flame",
                "到盖利德神授塔地底找狩猎神祇大剑，留意守在那里的神皮使徒。它重 17.5，要求力气 20、灵巧 22、信仰 20。固定战技「女王黑焰」起手花 15 点专注值，敌人还在范围内时可再花 15 点追斩。命中后黑焰会持续削减血量。",
                "Watch for the Godskin Apostle in the basement of the Divine Tower of Caelid when looking "
                "for the Godslayer's Greatsword. It weighs 17.5 and takes 20 Strength, 22 Dexterity and 20 "
                "Faith. Its fixed skill, the Queen's Black Flame, costs 15 FP for the slash and 15 more for "
                "the follow-up. The flame keeps draining HP.",
                ("er:weapon:4070000", "er:skill:1170", "er:place:341301", "er:npc:903560000"),
            ),
            Chapter(
                "黑焰漩涡要装战灰吗", "When You Need the Black Flame Tornado Ash",
                "神皮剥制剑拿到就有黑焰漩涡。发动花 30 点专注值，转动兵器后向地面下刺，按住战技可在转动时卷起黑焰。想把这招装到其他兵器上，去逐渐崩毁的法姆·亚兹拉击败神皮双人组，再用砥石小刀装上掉落的战灰。",
                "The Peeler already has Black Flame Tornado. Spend 30 FP to spin the weapon and plunge it "
                "into the ground. Hold the skill to raise black flame as you spin. For another weapon, "
                "defeat the Godskin Duo in Crumbling Farum Azula for the Ash of War and use the Whetstone "
                "Knife to apply it to a compatible armament.",
                ("er:skill:221", "er:gem:22100", "er:npc:903575000", "er:place:13000", "er:goods:8590"),
            ),
            Chapter(
                "短矛改战技，火焰和焰术怎么选", "Fire or Flame Art on a Short Spear",
                "短矛能把贯穿换成黑焰漩涡，战灰自带焰术选项。以未强化的短矛为例，火焰质变偏力气，焰术质变偏信仰。想增加火焰和焰术的选择，可到红狮子城广场附近找灼热砥石刀。若还想施展黑焰刀刃，先保留可附魔的标准属性。",
                "Replace Impaling Thrust on the Short Spear with Black Flame Tornado for a Flame Art option. "
                "At +0 the Short Spear favors Strength with Fire and Faith with Flame Art. Look near Redmane "
                "Castle Plaza for the Red-Hot Whetblade to expand those choices. Keep the buffable standard "
                "affinity if you plan to cast Black Flame Blade.",
                ("er:goods:8971", "er:place:640010"),
            ),
            Chapter(
                "矛与长矛，按力气和灵巧换上漩涡", "Spear Options for Black Flame Tornado",
                "从力气 10、灵巧 10 的短矛换起。铁制矛要力气 13、灵巧 11，阔头枪要 15 和 12，矛要 12 和 15。力气 20、灵巧 14 可选长矛。它们都能装黑焰漩涡，装上后会换掉原有的贯穿或突击。",
                "Start with the Short Spear at 10 Strength and 10 Dexterity. For Strength and Dexterity "
                "respectively, the Iron Spear takes 13 and 11, Partisan 15 and 12, Spear 12 and 15, and Pike "
                "20 and 14. Black Flame Tornado replaces their Impaling Thrust or Charge Forth.",
                (
                    "er:weapon:16150000", "er:weapon:16050000", "er:weapon:16010000", "er:weapon:16070000",
                    "er:skill:105",
                ),
            ),
            Chapter(
                "三把带出血累积的矛", "Spears With Innate Blood Loss",
                "十字刀、棘刺棍和血怪叉矛都能装黑焰漩涡。标准属性未强化时，三把武器的出血累积都是 50。十字刀要力气 16、灵巧 20，棘刺棍要 14 和 16，血怪叉矛要力气 14、灵巧 8、感应 13。改质变后另看武器面板。",
                "Cross-Naginata, Spiked Spear and Bloodfiend's Fork can take Black Flame Tornado. Each lists "
                "50 blood loss at standard +0. The first takes 16 Strength and 20 Dexterity, the second 14 "
                "and 16. The fork needs 14 Strength, 8 Dexterity and 13 Arcane. Check the weapon again after "
                "changing affinity.",
                ("er:weapon:16110000", "er:weapon:16140000", "er:weapon:16540000"),
            ),
            Chapter(
                "力气不高，试钉耙或迅矛", "Options With Low Strength Requirements",
                "庆典肋骨钉耙只要力气 8、灵巧 14，重 5。迅矛只重 3，力气要 10，灵巧却要 26。钉耙原有野蛮咆哮，迅矛原有贯穿，两者都能改装黑焰漩涡。",
                "The Celebrant's Rib-Rake weighs 5 and takes just 8 Strength and 14 Dexterity. The Swift "
                "Spear weighs 3, but needs 10 Strength and 26 Dexterity. Swap Barbaric Roar on the rake or "
                "Impaling Thrust on the spear for Black Flame Tornado.",
                ("er:weapon:16060000", "er:weapon:16520000", "er:skill:650"),
            ),
            Chapter(
                "流纹矛能装漩涡，能不能再附魔", "Ashes and Weapon Buffs on the Smithscript Spear",
                "流纹矛要力气 9、灵巧 12、智力和信仰各 11。它能装黑焰漩涡，也能用重攻击投掷，但不能用黑焰刀刃附魔。想要能换漩涡又能在标准属性下附魔的矛，可试泥人鱼叉，力气和智力各要 12、灵巧 10。",
                "The Smithscript Spear takes 9 Strength, 12 Dexterity, 11 Intelligence and 11 Faith. It "
                "accepts Black Flame Tornado and has a strong-attack throw, but cannot take Black Flame "
                "Blade. For a spear that accepts the ash and can be buffed at standard affinity, try "
                "Clayman's Harpoon at 12 Strength, 10 Dexterity and 12 Intelligence.",
                ("er:weapon:16500000", "er:weapon:16030000"),
            ),
            Chapter(
                "大矛从骑兵长矛和梅瑟莫士兵矛里挑", "Lance or Messmer Soldier's Spear",
                "骑兵长矛重 9，需要力气 20、灵巧 14，原有突击。梅瑟莫士兵矛重 8.5，需要力气 19、灵巧 16，原有贯穿。两把大矛都能换黑焰漩涡。想从长矛换成骑兵长矛，力气和灵巧要求都不变。",
                "The Lance weighs 9, takes 20 Strength and 14 Dexterity and has Charge Forth. Messmer "
                "Soldier's Spear weighs 8.5 and needs 19 Strength and 16 Dexterity and comes with Impaling "
                "Thrust. Both great spears accept Black Flame Tornado. Switching from Pike to Lance keeps "
                "the same stat requirements.",
                ("er:weapon:17060000", "er:weapon:17510000"),
            ),
            Chapter(
                "灵巧 12 到 13 可选的戟", "Halberds at 12 or 13 Dexterity",
                "灵巧 12 时，力气 14 能选戟或失乡骑士戟，两把都重 8。力气 15 时可换重 7 的琉森戟。若力气只有 13，灵巧也有 13 可拿同样重 7 的昆虫剑刃戟。它们都能换上黑焰漩涡。",
                "At 12 Dexterity, the Halberd and Banished Knight's Halberd both take 14 Strength and weigh "
                "8. At 15 Strength, try the Lucerne at weight 7. With 13 Strength and 13 Dexterity, Pest's "
                "Glaive also weighs 7. All four take Black Flame Tornado.",
                ("er:weapon:18000000", "er:weapon:18030000", "er:weapon:18020000", "er:weapon:18010000"),
            ),
            Chapter(
                "原有回旋斩的戟怎样换招", "Switching From Spinning Slash",
                "剑刃戟需要力气 18、灵巧 15。灵巧到 16，可按力气选恶兵钩剑或守卫剑枪，前者要 14，后者要 17。三把都能把回旋斩换成黑焰漩涡。若灵巧只有 10，力气到 26 可用黑夜骑兵剑刃戟或石像鬼戟，两者都重 12。",
                "The Glaive needs 18 Strength and 15 Dexterity. At 16 Dexterity, try the Vulgar Militia "
                "Shotel at 14 Strength or Guardian's Swordspear at 17. All can trade Spinning Slash for "
                "Black Flame Tornado. With 26 Strength and just 10 Dexterity, the Nightrider Glaive and "
                "Gargoyle's Halberd also qualify. Both weigh 12.",
                (
                    "er:weapon:18090000", "er:weapon:18130000", "er:weapon:18110000", "er:weapon:18050000",
                    "er:weapon:18150000", "er:skill:103",
                ),
            ),
            Chapter(
                "恶兵锯齿刀与两把大镰刀", "Vulgar Militia Saw and Two Scythes",
                "这三件都能装黑焰漩涡，标准属性未强化时的出血累积都是 55。灵巧 13 时，力气 15 可用恶兵锯齿刀，17 可用墓地大镰刀。若力气、灵巧各 14，可去断崖下的地下墓地找大镰刀。",
                "All three accept Black Flame Tornado and list 55 blood loss at standard +0. With 13 "
                "Dexterity, try the Vulgar Militia Saw at 15 Strength or Grave Scythe at 17. With 14 "
                "Strength and 14 Dexterity, look in Cliffbottom Catacombs for the Scythe.",
                ("er:weapon:18070000", "er:weapon:19010000", "er:weapon:19000000", "er:place:30060"),
            ),
            Chapter(
                "四把能改装漩涡的双头剑", "Four Twinblades That Can Take the Ash",
                "灵巧 18 时，双头剑要力气 10，骑士双头剑要力气 16。若力气 18、灵巧 15，能用石像鬼双头剑，另有信仰 13 还能选黑铁双头剑。四把都能把回旋斩换成黑焰漩涡。想加强连击的最后一击可选双头剑护符。",
                "At 18 Dexterity, the Twinblade takes 10 Strength and Twinned Knight Swords take 16. With 18 "
                "Strength and 15 Dexterity, use Gargoyle's Twinblade or add 13 Faith for the Black Steel "
                "Twinblade. All four can replace Spinning Slash with Black Flame Tornado. Twinblade Talisman "
                "boosts the last hit of a combo.",
                (
                    "er:weapon:10000000", "er:weapon:10030000", "er:weapon:10080000", "er:weapon:10510000",
                    "er:accessory:2120",
                ),
            ),
            Chapter(
                "祷告和战技各用哪类护符", "Incantation or Skill Talismans",
                "常用黑焰、横扫黑焰等攻击祷告，可选信徒的立誓布或群聚信徒的立誓布。主要靠黑焰漩涡、女王黑焰进攻，战士壶碎片和亚历山大的碎片能加强战技。若想把专注值留给追斩或下一次施法，卡利亚徽章能降低战技消耗。",
                "For offensive spells like Black Flame and Scouring Black Flame, try Faithful's Canvas "
                "Talisman or Flock's Canvas Talisman. Warrior Jar Shard and Shard of Alexander boost weapon "
                "skills such as Black Flame Tornado and the Queen's Black Flame. Carian Filigreed Crest cuts "
                "skill costs to leave FP for another action.",
                (
                    "er:accessory:3040", "er:accessory:3050", "er:accessory:1230", "er:accessory:1231",
                    "er:accessory:6020",
                ),
            ),
            Chapter(
                "连击想回血还是提高攻击力", "Healing or Damage From Repeated Attacks",
                "拿剥制剑连续攻击时，想回血可选神皮襁褓。想靠连击提高攻击力，可选带翼剑徽章、腐败翼剑徽章或米莉森的义手。义手还能补灵巧。也可以把连刺破露滴调进灵药，给护符栏留出位置。",
                "For a string of melee hits with the Peeler, Godskin Swaddling Cloth restores HP. Winged "
                "Sword Insignia, Rotten Winged Sword Insignia and Millicent's Prosthesis reward successive "
                "hits with attack power. The prosthesis also raises Dexterity. Thorny Cracked Tear is a "
                "flask option that leaves a talisman slot free.",
                ("er:accessory:2080", "er:accessory:2081", "er:accessory:1250", "er:goods:11013"),
            ),
            Chapter(
                "火攻、物理防御和记忆空格怎么取舍", "Balancing Fire Attack, Defense and Spell Slots",
                "信仰 15 时，用 28 点专注值施展「火焰啊，赐予我力量！」能提高自己的物理和火属性攻击力。想省记忆空格，可在灵药圣杯瓶里调入带火破露滴，暂时提高火攻。改戴火对蝎也能提高火攻，代价是减伤率下降。",
                "Flame, Grant Me Strength raises your physical and fire attack for 28 FP at 15 Faith. To "
                "keep a spell slot free, mix Flame-Shrouding Cracked Tear into the Flask of Wondrous Physick "
                "for a temporary fire boost. Fire Scorpion Charm also raises fire attack but lowers damage "
                "negation.",
                ("er:goods:6050", "er:goods:250", "er:goods:11028", "er:accessory:2020"),
            ),
            Chapter(
                "不带圣印记时，火油脂能做什么", "Adding Fire Without a Seal",
                "想给可涂油的兵器加火攻，可在蒙流洞窟一带找武器工匠的制作笔记【１】。有工具皮袋后，用根脂与火星蝶各 1 份做火油脂，再多 1 条绳索可做附绳款，涂得快、持续较短。要靠黑焰命中后继续削血，仍选黑焰刀刃。",
                "Look near Murkwater Cave for Armorer's Cookbook [1]. With a Crafting Kit, combine one Root "
                "Resin and one Smoldering Butterfly for Fire Grease on a suitable weapon. Add one String for "
                "a faster, shorter-lived drawstring version. For the lingering HP drain of black flame, "
                "choose Black Flame Blade.",
                (
                    "er:goods:8500", "er:goods:9320", "er:place:31000", "er:goods:1400", "er:goods:1500",
                    "er:goods:20775", "er:goods:20802", "er:goods:15400",
                ),
            ),
            Chapter(
                "黑火蝶做的是梅瑟莫火油脂", "Black Pyrefly and Messmerfire Grease",
                "在幽影之地捡到黑火蝶，可到穆斯废墟一带找火焰骑士的制作笔记【１】。一份瘤脂配一只黑火蝶能做梅瑟莫火油脂，附绳款再加一条绳索。这两种油脂给兵器增加火属性攻击力。要学黑焰刀刃，找的是神皮祷告书。",
                "In the Realm of Shadow, look near Moorth Ruins for Fire Knight's Cookbook [1]. One Knot "
                "Resin and one Black Pyrefly make Messmerfire Grease. Add one String for Drawstring "
                "Messmerfire Grease. These give a weapon fire attack. To learn Black Flame Blade, seek the "
                "Godskin Prayerbook.",
                (
                    "er:goods:2009327", "er:place:690002", "er:goods:2001400", "er:goods:2001500",
                    "er:goods:2020004", "er:goods:2020006",
                ),
            ),
            Chapter(
                "连续挥剑或施法，怎样补精力", "Recovering Stamina Between Attacks",
                "需要加快精力恢复时，常驻可选绿龟护符或双首龟护符。想把护符栏留给战技，可用腌制龟颈肉。向宁姆格福的流浪民族商人花 500 卢恩买流浪战士的制作笔记【３】，每份用罗亚果实 3 颗、龟颈肉块和赫帕草各 1 份。",
                "Try Green Turtle Talisman or Two-Headed Turtle Talisman to speed stamina recovery. To save "
                "a talisman slot for skills, buy Nomadic Warrior's Cookbook [3] from a nomadic merchant in "
                "Limgrave for 500 runes. Pickled Turtle Neck takes three Rowa Fruit, one Turtle Neck Meat "
                "and one Herba.",
                (
                    "er:accessory:1150", "er:accessory:7030", "er:goods:1100", "er:goods:9301",
                    "er:goods:20720", "er:goods:15090", "er:goods:20690",
                ),
            ),
            Chapter(
                "两枚印记和漩涡兵器用普通锻造石", "Regular Stones for Seals and Tornado Weapons",
                "指头圣印记、狩猎神祇圣印记、神皮缝针、神皮剥制剑，以及前面列出的 30 件能装黑焰漩涡战灰的兵器，都能升到 +25。锻造石【１】至【８】每档管三级，升到 +24 后用古龙岩锻造石。",
                "Both seals, the Godskin Stitcher, the Peeler and the weapons listed for the Black Flame "
                "Tornado ash take regular Smithing Stones. Each grade from [1] through [8] covers three "
                "levels. Finish with an Ancient Dragon Smithing Stone to go from +24 to +25.",
                _SMITHING_STONES,
            ),
            Chapter(
                "狩猎神祇大剑另用失色锻造石", "Somber Stones for the Godslayer's Greatsword",
                "给狩猎神祇大剑升级，每一级从 +1 到 +9 都要找对应编号的失色锻造石。最后一级用古龙岩失色锻造石升到 +10。也在用狩猎神祇圣印记的话，记得另备普通锻造石。",
                "Match the Somber Smithing Stone number to each level from +1 to +9 on the Godslayer's "
                "Greatsword. A Somber Ancient Dragon Smithing Stone takes it to +10. Keep regular stones for "
                "the Godslayer's Seal if you use both.",
                _SOMBER_STONES,
            ),
        ),
    ),
)
