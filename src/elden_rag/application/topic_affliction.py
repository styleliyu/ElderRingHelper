"""Reading paths through scarlet rot, poison and frostbite."""

from .topic_collection_model import Chapter, Collection


_SMITHING_STONES = (
    "er:goods:10100", "er:goods:10101", "er:goods:10102", "er:goods:10103", "er:goods:10104", "er:goods:10105",
    "er:goods:10106", "er:goods:10107", "er:goods:10140",
)

_SOMBER_STONES = (
    "er:goods:10160", "er:goods:10161", "er:goods:10162", "er:goods:10163", "er:goods:10164", "er:goods:10165",
    "er:goods:10166", "er:goods:10167", "er:goods:10200", "er:goods:10168",
)

_POT_GEAR = Chapter(
    "投壶的护符和头罩", "Gear for Throwing Pots",
    "想提高投壶威力，护符栏可留给友好壶，头部可选壶头罩。DLC 的大壶头罩还能提升大壶的威力。选装备时要分清投壶威力和异常积累。",
    "Use a talisman slot for Companion Jar or wear the Jar on your head to boost throwing pot power. The DLC's "
    "Greatjar also covers hefty pots. Keep pot power and status buildup separate when comparing gear.",
    ("er:accessory:2210", "er:protector:1120000", "er:protector:5320000"),
)

_SPIRIT_SUPPORT = Chapter(
    "普通骨灰调灵用的墓地铃兰", "Grave Glovewort for Regular Spirit Ashes",
    "单人游玩时带上召魂铃，在还魂碑附近看到碑文图案就能召唤，一次只能选一种灵魂。调灵时，普通骨灰按下一级的编号用墓地铃兰，到了 +9 再用大朵墓地铃兰升到 +10。",
    "In solo play, look for the monument icon and use the Spirit Calling Bell to summon one kind of spirit at a "
    "time. For regular ashes, match the Grave Glovewort number to the next level. At +9, use Great Grave "
    "Glovewort for +10.",
    (
        "er:goods:10900", "er:goods:10901", "er:goods:10902", "er:goods:10903", "er:goods:10904", "er:goods:10905",
        "er:goods:10906", "er:goods:10907", "er:goods:10908", "er:goods:10909",
    ),
)

_STATUS_SKILLS = Chapter(
    "降低敌人抵抗与清除目标状态", "Lowering Resistance and Clearing a Target's Status",
    "灭洛斯剑的咆哮会降低周围敌人的异常抵抗，适合在积累前用。想让异常状态继续生效，追击时就要留意 DLC 里蕾妲的剑，「贯刺针」会把命中目标的异常状态和特殊效果一起清掉。",
    "Open with Shriek of Milos on the Sword of Milos to lower nearby enemies' status resistance. Watch your "
    "follow-up with Leda's Sword in the DLC. Needle Piercer clears both ailments and special effects from the "
    "target it strikes.",
    ("er:weapon:3160000", "er:skill:1015", "er:weapon:67510000", "er:skill:5010"),
)

_IMMUNITY_ARMOR = Chapter(
    "蘑菇防具与免疫力盾牌", "Mushroom Armor and Shields for Immunity",
    "蘑菇身体、腕部和腿部的毒与腐败抵抗分别为 102、34 和 63。蘑菇头部重 2.2，两项抵抗各 44，蘑菇王冠重 9.1，各 46。调香师盾能提升免疫力，旋角盾还兼顾健壮度和理智度。",
    "Mushroom Body, Arms and Legs give 102, 34 and 63 resistance to both poison and rot. Mushroom Head weighs 2.2 "
    "for 44 of each, compared with the crown's 9.1 for 46. Perfumer's Shield raises Immunity, while Spiralhorn "
    "Shield also helps Robustness and Focus.",
    (
        "er:protector:1130100", "er:protector:1130000", "er:protector:1130200", "er:protector:1130300",
        "er:weapon:30010000", "er:weapon:30190000",
    ),
)

_IMMUNITY_MEAT = Chapter(
    "免疫肉干的两种做法", "Two Cuts of Immunizing Cured Meat",
    "每份用 3 颗罗亚果实、大蜻蜓头部和火星蝶各 1 个，再选肉片或白色肉片。白肉干提升的免疫力较少，持续更久，适合走一段长路。",
    "Start with 3 Rowa Fruit, a Great Dragonfly Head and a Smoldering Butterfly. Choose a Sliver of Meat for a "
    "stronger Immunity boost or a Strip of White Flesh for one that lasts longer.",
    (
        "er:goods:1110", "er:goods:1310", "er:goods:9331", "er:goods:20720", "er:goods:15000", "er:goods:15160",
        "er:goods:15110", "er:goods:20802",
    ),
)

_DAPPLED_MEAT = Chapter(
    "同时防几种异常的斑斓肉干", "Dappled Cured Meat for Mixed Hazards",
    "要同时抵抗毒、腐败和冻伤，斑斓肉干能一起提高免疫力、健壮度和理智度。用 5 颗黄金罗亚果实、芽角和蜕生蝶各 1 个配肉片，换白色肉片能延长效果。",
    "Dappled Cured Meat raises Immunity, Robustness and Focus together. Combine 5 Golden Rowa, a Budding Horn and "
    "a Nascent Butterfly with meat. Use white flesh for a longer, milder boost.",
    ("er:goods:1140", "er:goods:1340", "er:goods:9327", "er:goods:20721", "er:goods:15050", "er:goods:20800"),
)

_IRONJAR = Chapter(
    "铁壶香药的材料和代价", "Ironjar Aromatic and Its Trade-Offs",
    "调香瓶里放 2 朵亚塔斯花、1 个洞窟苔藓的花苞和 3 个活壶碎片。铁壶香药要消耗专注值，能暂时提高抵抗力和强韧度，代价是行动变慢，也更怕雷。",
    "Use a Perfume Bottle with 2 Altus Blooms, 1 Budding Cave Moss and 3 Living Jar Shards. Ironjar Aromatic "
    "costs FP and temporarily boosts resistance and poise, but slows you down and leaves you more vulnerable to "
    "lightning.",
    ("er:goods:3520", "er:goods:9386", "er:goods:9510", "er:goods:20681", "er:goods:20841", "er:goods:15410"),
)

_GENERAL_CURES = Chapter(
    "灵药、祷告与应急恢复", "Physick, Regression and Emergency Healing",
    "斑斓硬露滴调进灵药，喝下能解除异常并暂时提高抵抗力。「回归性原理」需要 37 智力，连特殊效果也会清除。DLC 的玛莉卡的赐福能解异常并回满血。",
    "Mix the Speckled Hardtear into your Physick to clear ailments and temporarily raise resistances. Law of "
    "Regression needs 37 Intelligence and strips special effects too. The DLC's Blessing of Marika clears "
    "ailments and fully restores HP.",
    ("er:goods:11006", "er:goods:250", "er:goods:6730", "er:goods:2000900"),
)

_GUARD = Chapter(
    "盾牌、龙雷与再次中招", "Blocking Buildup and Resisting Repeat Exposure",
    "「不变盾牌」需智力、信仰各 19，强化左手盾牌对异常的防御。「龙雷庇佑」需信仰 21，提高自身异常抵抗，却会降低雷属性减伤率。DLC 的疾病护符在中招后才暂时提高对同一种异常的抵抗力。",
    "With 19 Intelligence and 19 Faith, Immutable Shield improves status protection on a left-hand shield. "
    "Dragonbolt Blessing raises resistance but lowers lightning negation. The DLC's Ailment Talisman briefly "
    "protects against the same ailment after it strikes.",
    ("er:goods:6740", "er:goods:6971", "er:accessory:8120"),
)

_IMMUNITY_CHARMS = Chapter(
    "防毒和腐败的护符", "Talismans for Poison and Rot",
    "免疫角饰品专门提高免疫力，可以同时抵抗毒和腐败。斑斓项链还提高健壮度和理智度，两种护符的 +2 版都在 DLC。",
    "Immunizing Horn Charm raises Immunity against both poison and rot. Mottled Necklace covers Robustness and "
    "Focus as well. Both lines have a +2 version in the DLC.",
    (
        "er:accessory:1170", "er:accessory:1171", "er:accessory:7050", "er:accessory:1200", "er:accessory:1201",
        "er:accessory:7080",
    ),
)

_BREATH_TOOLS = Chapter(
    "龙心脏、印记与变身", "Hearts, Seals and Dragon Form",
    "龙心脏献给祭坛，龙飨印记强化龙飨祷告，需信仰、感应各 10，用失色锻造石升到 +10。DLC 的岩石心脏要卸下防具再用，变龙后再次使用能暂时强化龙飨，直到死亡才恢复人形。",
    "Offer Dragon Hearts at the altar. The Dragon Communion Seal boosts communion spells, needs 10 Faith "
    "and 10 Arcane and takes somber stones to +10. In "
    "the DLC, remove your armor to use the Rock Heart. Use it again as a dragon for a temporary boost, but the "
    "transformation lasts until death.",
    ("er:weapon:34080000", "er:goods:10060", "er:goods:2002010"),
)


_CASTING_COSTS = Chapter(
    "给祷告留出记忆和专注值", "Slots and FP for Incantations",
    "在赐福记忆祷告。空格不够可找记忆石或装备诺克史黛拉之月。拉达冈的肖像缩短咏唱，祷告粪金龟能减少专注值消耗，代价是挨打更疼。",
    "Memorize incantations at a site of grace. Memory Stones and the Moon of Nokstella add slots. Radagon "
    "Icon shortens casting time. The Incantation Scarab cuts FP costs but raises damage taken.",
    ("er:goods:9101", "er:goods:10030", "er:accessory:1140", "er:accessory:3070", "er:protector:1901000"),
)

_BREATH_GEAR = Chapter(
    "补足吐息要求和增强祷告", "Meeting Breath Requirements and Boosting Incantations",
    "信仰差一点用双指的传说，感应差一点用外在神祇的传说。想增强祷告威力，可选信徒的立誓布或群聚信徒的立誓布。比较异常积累时，别把祷告增伤算进去。",
    "Use the Two Fingers Heirloom for Faith and the Outer God Heirloom for Arcane. The Faithful's and "
    "Flock's Canvas Talismans increase incantation power. Keep that separate from status buildup.",
    ("er:accessory:1090", "er:accessory:8020", "er:accessory:3040", "er:accessory:3050"),
)


AFFLICTION: tuple[Collection, ...] = (
    Collection(
        "scarlet-rot", "猩红腐败武器与祷告", "Scarlet Rot Weapons and Incantations",
        "近身用蚁刺细剑穿盾，远处用腐败壶或腐败吐息累积猩红腐败。",
        "The Antspur Rapier builds scarlet rot and can pierce a guard. Rot Pots and Rotten Breath let you inflict "
        "rot from farther away, draining an enemy's HP over time.",
        (
            Chapter(
                "刺剑和短剑的腐败积累", "Rot Buildup on a Rapier and a Dagger",
                "标准 +0 时，蚁刺细剑的腐败积累为 55，自带的「贯穿」能突破防御。大回廊附近的蝎尾针是短剑，积累为 50，「连击」能接连刺出。",
                "At standard +0, the Antspur Rapier has 55 rot buildup and comes with the guard-piercing Impaling "
                "Thrust. Scorpion's Stinger, a dagger near the Grand Cloister, has 50 and delivers a flurry with "
                "Repeating Thrust.",
                ("er:weapon:5040000", "er:skill:101", "er:weapon:1080000", "er:skill:109", "er:place:120108"),
            ),
            Chapter(
                "腐败结晶剑、矛和手杖", "Rotten Crystal Sword, Spear and Staff",
                "腐败结晶剑的「回旋斩」能追击，腐败结晶矛的「突击」能延长冲刺距离。标准 +0 时，剑、矛、杖的腐败积累依次为 50、55、50。腐败结晶杖没有战技，能强化结晶人魔法，杖身的积累值不能套到法术上。"
                "",
                "Follow up with Spinning Slash on the sword or hold Charge Forth on the spear to cover more "
                "ground. At standard +0 the sword, spear and staff list 50, 55 and 50 rot buildup. The staff has "
                "no skill and boosts Crystalian sorceries, but its buildup value is for the weapon itself.",
                (
                    "er:weapon:2260000", "er:skill:103", "er:weapon:16160000", "er:skill:105", "er:weapon:33270000",
                    "er:skill:10",
                ),
            ),
            Chapter(
                "腐败结晶杖能强化哪些魔法", "Sorceries for the Rotten Crystal Staff",
                "腐败结晶杖和结晶杖都要力气 8、智力 48，都用失色锻造石。配套的爆散结晶朝前散开，飞散结晶从上方洒下，奔放结晶适合持续发射。要散播猩红腐败，可另选腐败蝶或猩红艾奥尼亚。",
                "Both crystal staves need 8 Strength and 48 Intelligence and use somber stones. Shattering "
                "Crystal scatters ahead, Crystal Release showers shards from above and Crystal Torrent "
                "sustains a barrage. For scarlet rot, see the incantations below.",
                ("er:weapon:33040000", "er:goods:4500", "er:goods:4510", "er:goods:4520"),
            ),
            Chapter(
                "斗技锤、大斧与仪式杖", "Hammer, Greataxe and Rotten Staff",
                "腐败斗技锤和腐败大斧的标准 +0 积累都是 65。锤的「夸耀咆哮」提升攻防和精力恢复，大斧的「忍耐」适合顶住来招。腐败仪式杖要 34 力气，积累为 75，自带跳起后落地震击的战技。",
                "The Rotten Battle Hammer and Rotten Greataxe both list 65 rot at standard +0. Braggart's Roar on "
                "the hammer boosts attack, defense and stamina recovery. Endure on the axe helps absorb a blow. "
                "The Rotten Staff requires 34 Strength, has 75 buildup and comes with Erdtree Slam.",
                (
                    "er:weapon:12210000", "er:skill:654", "er:weapon:23150000", "er:skill:700", "er:weapon:23140000",
                    "er:skill:1193",
                ),
            ),
            Chapter(
                "花蕾刀和两门追忆祷告", "Poleblade of the Bud and Remembrance Incantations",
                "花蕾圣女的追忆可以换花蕾刀或「腐败蝶」。前者标准 +0 积累 55，专用战技「萝蜜娜的解厄」连斩两次。想用祷告散播腐败，「腐败蝶」需要 33 信仰和 1 格记忆，"
                "腐败女神的追忆换来的「猩红艾奥尼亚」需要 35 信仰和 3 格。",
                "In the DLC, trade the Remembrance of the Saint of the Bud for the poleblade or Rotten "
                "Butterflies. The blade has 55 rot at standard +0 and swings twice with Romina's Purification. "
                "The spell needs 33 Faith and 1 slot. Scarlet Aeonia from the Remembrance of the Rot Goddess "
                "needs 35 Faith and 3 slots.",
                (
                    "er:weapon:18510000", "er:skill:5300", "er:goods:2002904", "er:goods:2007200", "er:goods:2954",
                    "er:goods:7240",
                ),
            ),
            Chapter(
                "腐败蝶与猩红艾奥尼亚用哪枚印记", "Seals for Rotten Butterflies and Scarlet Aeonia",
                "两招起手都用 48 点专注值。指头圣印记只需力气 4、信仰 10，能用普通锻造石强化。信仰到 40 还可选黄金树圣印记，强化要备失色锻造石。",
                "Both spells cost 48 FP to cast. The Finger Seal needs 4 Strength and 10 Faith and uses "
                "regular Smithing Stones. At 40 Faith, the Erdtree Seal is another option and takes somber "
                "stones.",
                ("er:weapon:34000000", "er:weapon:34070000"),
            ),
            Chapter(
                "腐败眷属的虫丝与虫丝枪", "Pest Threads and Pest-Thread Spears",
                "若想换成丝线远攻，本篇的虫丝要信仰 11、专注值 19，幽影之地的虫丝枪要信仰 26、专注值 28，还能蓄力。两道各占一格。要召同伴则看腐败眷属的骨灰，选招时要另看能否累积腐败。",
                "For a ranged alternative, Pest Threads costs 19 FP at 11 Faith. The DLC's Pest-Thread "
                "Spears costs 28 FP at 26 Faith and can be charged. Each takes one slot. For a summon, see "
                "Kindred of Rot Ashes. Check rot buildup separately.",
                ("er:goods:7200", "er:goods:2007210", "er:goods:224000"),
            ),
            Chapter(
                "两种腐败龙息的施放条件", "Choosing a Rot Breath",
                "盖利德的大龙飨教堂有两门腐败祷告。「腐败吐息」需 15 信仰、12 感应，「艾格基斯的腐败」需 23 信仰、15 感应。两者都能蓄力延长吐息，后者还可以在跳跃时施放。",
                "At the Cathedral of Dragon Communion in Caelid, Rotten Breath needs 15 Faith and 12 Arcane, "
                "while Ekzykes's Decay needs 23 Faith and 15 Arcane. Charge either for a longer breath. You can "
                "also cast Ekzykes's Decay in midair.",
                ("er:goods:7030", "er:goods:7031", "er:place:640002"),
            ),
            _BREATH_TOOLS,
            _BREATH_GEAR,
            _CASTING_COSTS,
            Chapter(
                "保留腐败的毒与寒冷质变", "Adding Poison or Cold While Keeping Rot",
                "用砥石小刀在赐福装上合适的战灰，漆黑砥石刀可增加毒选项，辉石砥石刀可增加寒冷选项。蚁刺细剑在 +0 改成其中任一种，腐败积累从 55 变为 50，另有 66 的中毒或冻伤积累。",
                "Use the Whetstone Knife at a site of grace. With a suitable Ash of War, the Black Whetblade adds "
                "Poison as an option and the Glintstone Whetblade adds Cold. Either choice on a +0 Antspur Rapier "
                "reduces rot buildup from 55 to 50 and adds 66 poison or frost buildup.",
                ("er:goods:8590", "er:goods:8974", "er:goods:8973"),
            ),
            Chapter(
                "腐败棘刺和异常触发的增攻", "Rot Thorns and Attack Boosts",
                "DLC 峡谷北方附近的「双刺毒花」战灰赋予毒属性，战技却从脚底刺出腐败棘刺。追击已中毒或腐败的敌人能造成重创，附近有人陷入任一状态也能触发腐败眷属的欢愉和蘑菇王冠的增攻效果。",
                "Near Ravine North in the DLC, The Poison Flower Blooms Twice gives Poison affinity and strikes "
                "with thorns of rot. Its follow-up punishes a poisoned or rotting foe. Either condition occurring "
                "nearby can trigger the attack boosts of Kindred of Rot's Exultation and Mushroom Crown.",
                ("er:gem:505000", "er:skill:5050", "er:place:690014", "er:accessory:2170", "er:protector:2010000"),
            ),
            Chapter(
                "腐败油脂和附绳油脂", "Rot Grease and Drawstring Rot Grease",
                "拿到工具皮袋后，按流浪战士的制作笔记【２２】用 1 份根脂和 1 只艾奥尼亚蝶制作腐败油脂。能涂油的武器临战再抹，配方中多加 1 条绳索就能更快涂好，持续时间也更短。",
                "With a Crafting Kit and Nomadic Warrior's Cookbook [22], combine 1 Root Resin and 1 Aeonian "
                "Butterfly for Rot Grease. Apply it to a weapon that takes grease. Adding 1 String makes the "
                "drawstring version, quicker to apply but shorter lived.",
                (
                    "er:goods:1490", "er:goods:1590", "er:goods:9389", "er:goods:8500", "er:goods:20775",
                    "er:goods:20801", "er:goods:15400",
                ),
            ),
            Chapter(
                "腐败壶与大腐败壶", "Rot Pots and Hefty Rot Pots",
                "流浪战士的制作笔记【２２】也教做腐败壶。用仪式壶装 2 个毒霉蘑菇、2 朵变色落叶花和 1 只艾奥尼亚蝶。DLC 的大腐败壶改用大龟裂壶，苍蝇霉和猩红花蕾各要 2 个，能大量累积腐败。",
                "Nomadic Warrior's Cookbook [22] also covers Rot Pots. Fill a Ritual Pot with 2 Toxic Mushrooms, "
                "2 Faded Erdleaf Flowers and 1 Aeonian Butterfly. For heavier buildup in the DLC, the Hefty Rot "
                "Pot uses a Hefty Cracked Pot, 2 Fly Mold and 2 Scarlet Buds.",
                (
                    "er:goods:670", "er:goods:9501", "er:goods:20770", "er:goods:20660", "er:goods:2000670",
                    "er:goods:2009500", "er:goods:2009314", "er:goods:2015040", "er:goods:2020011",
                ),
            ),
            _POT_GEAR,
            Chapter(
                "兽骨腐败箭与弩箭", "Rotbone Arrows and Bolts",
                "1 只艾奥尼亚蝶配 3 根细小兽骨可做 10 支箭，附箭羽版再加 1 根拨风羽毛，两者腐败积累都是 50。改用弩，每 10 支只需 2 根细小兽骨和 1 只蝶，积累为 55。",
                "Craft 10 arrows with 1 Aeonian Butterfly and 3 Thin Beast Bones. Adding a Flight Pinion makes "
                "the fletched version. Both arrows have 50 rot buildup. For 10 bolts, use 2 bones and 1 butterfly "
                "for 55 buildup per bolt.",
                (
                    "er:weapon:50350000", "er:weapon:50340000", "er:weapon:52170000", "er:goods:9390",
                    "er:goods:15340", "er:goods:15060",
                ),
            ),
            Chapter(
                "腐败野狗与灵魂增益", "Rotten Stray and Spirit Boosts",
                "腐败野狗体型小、动作快，牙齿上带着腐败毒素。DLC 的铃兰结晶露滴加入灵药后能暂时提高灵魂攻击力，在赐福消耗灵灰取得的庇佑则只在幽影之地有效。",
                "The small, quick Rotten Stray carries rot in its teeth. In the DLC, add the Glovewort Crystal "
                "Tear to your Physick for a temporary boost to spirit attacks. Spend Revered Spirit Ash at a site "
                "of grace for a blessing that only applies in the Realm of Shadow.",
                ("er:goods:235000", "er:goods:8158", "er:goods:2011060", "er:goods:2010100"),
            ),
            _SPIRIT_SUPPORT,
            _STATUS_SKILLS,
            Chapter(
                "腐败苔药与火焰祷告", "Preserving Boluses and Flame, Cleanse Me",
                "腐败苔药能削减积累，也能治愈已经发作的腐败。每份用 2 株夜露赫帕草、1 份洞窟苔藓的结晶和 1 个圣血木芽。信仰达到 12 也能施放「火焰的疗愈啊」同时应付毒和腐败，自己会受一点灼伤。",
                "Preserving Boluses reduce buildup and cure rot. Use 2 Dewkissed Herba, 1 Crystal Cave Moss and 1 "
                "Sacramental Bud per dose. With 12 Faith, Flame, Cleanse Me handles both poison and rot at the "
                "cost of a slight burn.",
                (
                    "er:goods:940", "er:goods:9330", "er:goods:20710", "er:goods:20842", "er:goods:20753",
                    "er:goods:6040",
                ),
            ),
            _IMMUNITY_CHARMS,
            _IMMUNITY_ARMOR,
            _IMMUNITY_MEAT,
            _DAPPLED_MEAT,
            Chapter(
                "蚂蚁头盾、龙雷与再次中招", "Ant's Skull Plate and Repeat Exposure",
                "蚂蚁头盾能提高免疫力，盾本身的攻击积累的是毒。智力、信仰各 19 可用「不变盾牌」强化左手盾的异常防御。「龙雷庇佑」需信仰 21，提高异常抵抗却削弱防雷，DLC "
                "的疾病护符则在中招后暂时提高对同一异常的抵抗力。",
                "The Ant's Skull Plate raises Immunity but builds poison when used to attack. At 19 Intelligence "
                "and 19 Faith, Immutable Shield improves status protection on a left-hand shield. Dragonbolt "
                "Blessing raises resistance at the cost of lightning protection. The DLC's Ailment Talisman "
                "briefly raises resistance to an ailment after it strikes.",
                ("er:weapon:32220000", "er:goods:6740", "er:goods:6971", "er:accessory:8120"),
            ),
            _GENERAL_CURES,
            _IRONJAR,
            Chapter(
                "常用制作材料的铃珠", "Bell Bearings for Rot Supplies",
                "把兽骨贩子和兽肉贩子的铃珠交给孪生老妪，可买细小兽骨和肉片。DLC 的蘑菇贩子的铃珠【２】可补给毒霉蘑菇，另三枚铃珠可补给根脂、绳索和苍蝇霉。",
                "Offer the Bone Peddler's and Meat Peddler's Bell Bearings to the Twin Maiden Husks to buy bones "
                "and meat. The DLC's Mushroom-Seller's Bell Bearing [2] adds Toxic Mushrooms. The other three "
                "bearings add Root Resin, String and Fly Mold.",
                (
                    "er:goods:8945", "er:goods:8946", "er:goods:2008904", "er:goods:2008905", "er:goods:2008909",
                    "er:goods:2008906", "er:npc:160000",
                ),
            ),
            Chapter(
                "蚁刺细剑、斗技锤与大斧的锻造石", "Smithing Stones for the Rapier, Hammer and Axe",
                "蚁刺细剑、腐败斗技锤和腐败大斧都能强化到 +25。锻造石【１】至【８】每档可升 3 级，到 +24 后用古龙岩锻造石。三把武器保留标准属性时，从 +0 到 +25 的腐败积累值不变。",
                "The Antspur Rapier, Rotten Battle Hammer and Rotten Greataxe reach +25. Each Smithing Stone tier "
                "covers 3 levels through +24, then an Ancient Dragon Smithing Stone finishes the job. Their "
                "standard rot buildup is the same at +0 and +25.",
                _SMITHING_STONES,
            ),
            Chapter(
                "蝎尾针、结晶武器和花蕾刀的失色锻造石", "Somber Stones for the Dagger, Crystal Arms and Poleblade",
                "蝎尾针、腐败结晶剑、矛、杖，以及结晶杖、黄金树圣印记、腐败仪式杖和花蕾刀都强化到 +10。失色锻造石的编号对应强化等级，+9 后再用古龙岩失色锻造石。",
                "Scorpion's Stinger, the three Rotten Crystal weapons, Crystal Staff, Erdtree Seal, Rotten Staff and Poleblade of the "
                "Bud reach +10. Match the Somber Smithing Stone number to the desired level through +9, then use "
                "a Somber Ancient Dragon Smithing Stone.",
                _SOMBER_STONES,
            ),
        ),
    ),
    Collection(
        "poison-in-bloom", "中毒武器与追击战技", "Poison Weapons and Follow-Up Skills",
        "双吻毒蛾能追击中毒的目标，双刺毒花还能追击染上猩红腐败的敌人。",
        "Poison Mist can poison a foe and drain HP over time. Poison Moth Flight punishes a poisoned target, "
        "while The Poison Flower Blooms Twice can also punish one suffering from scarlet rot.",
        (
            Chapter(
                "蛇骨刀、毒蛇牙与畸齿软鞭", "Serpentbone Blade, Venomous Fang and Tooth Whip",
                "三件武器都带剧毒，标准 +0 的中毒积累依次为 66、72 和 66。蛇骨刀的「二连斩」可继续追击，毒蛇牙的「碎步」便于绕身。DLC 的畸齿软鞭能用「痛击」暂时拖慢敌人恢复精力的速度。",
                "These three weapons carry deadly poison. At standard +0 they list 66, 72 and 66 poison buildup "
                "respectively. Double Slash chains into more cuts, Quickstep lets you circle a target and the DLC "
                "whip's Painful Strike slows stamina recovery.",
                (
                    "er:weapon:9080000", "er:skill:112", "er:weapon:22010000", "er:skill:800", "er:weapon:20500000",
                    "er:skill:5420",
                ),
            ),
            Chapter(
                "毒皮手套与剧毒调香瓶", "Poisoned Hand and Deadly Poison Perfume Bottle",
                "DLC 的毒皮手套需 28 感应，标准 +0 中毒积累为 60。「贯穿毒手」能一口气积累大量剧毒，附近有人中毒还会提升手套持有者的攻击力。剧毒调香瓶需 18 感应，积累为 66，"
                "「释放剧毒」适合大范围撒粉。",
                "In the DLC, the Poisoned Hand needs 28 Arcane and has 60 poison buildup at standard +0. Poison "
                "Spear-Hand Strike piles on deadly poison, and nearby poisoning boosts the wielder's attack. The "
                "bottle needs 18 Arcane, has 66 buildup and spreads powder over a wide area with Deadly Poison "
                "Spray.",
                ("er:weapon:21520000", "er:skill:5310", "er:weapon:61540000", "er:skill:5490"),
            ),
            Chapter(
                "带毒的盾牌和盾技", "Poison Shields and Their Skills",
                "盘蛇盾重 1.5，标准 +0 中毒积累为 72，能用「毒蛇咬杀」伸出铜蛇。蚂蚁头盾需 28 力气，积累为 90，自带「盾牌冲击」，举盾撞人时仍能防御。盘蛇盾能抵御毒性，蚂蚁头盾还提高免疫力。",
                "The Coil Shield weighs 1.5, lists 72 poison buildup at standard +0 and extends its bronze snake "
                "with Viper Bite. The Ant's Skull Plate needs 28 Strength, has 90 buildup and guards during "
                "Shield Bash. The former resists poison, while the latter raises Immunity.",
                ("er:weapon:30200000", "er:skill:1007", "er:weapon:32220000", "er:skill:300"),
            ),
            Chapter(
                "毒雾祷告、战灰与毒刃", "Poison Mist, Poisonous Mist and Poison Armament",
                "信仰 12 就能一边蹲着一边施放祷告「毒雾」。盖利德大道南方附近的同名战灰能让武器斩出毒雾，斩后刃上仍有毒。只想给右手可附魔的武器上毒，信仰 10 就能边走边用「毒刃」。",
                "At 12 Faith, cast Poison Mist even while crouching. The Poisonous Mist Ash of War near Caelid "
                "Highway South grants a slash that leaves poison on the weapon. With 10 Faith, cast Poison "
                "Armament while moving to coat an enchantable right-hand weapon.",
                ("er:goods:7220", "er:gem:22800", "er:skill:228", "er:place:640019", "er:goods:7230"),
            ),
            Chapter(
                "毒刃和毒雾用哪枚圣印记", "A Seal for Poison Armament and Poison Mist",
                "力气 4、信仰 10 就能左手拿指头圣印记，给右手可附魔的武器施展毒刃，消耗 15 点专注值。到信仰 12，另留一格给毒雾，消耗 18 点。差一点信仰时，可用双指的传说或信仰瘤结晶露滴。",
                "At 4 Strength and 10 Faith, hold the Finger Seal in your left hand and cast Poison "
                "Armament on an enchantable right-hand weapon for 15 FP. At 12 Faith, add Poison Mist for "
                "another slot and 18 FP. The Two Fingers Heirloom and Faith-knot Crystal Tear raise Faith.",
                ("er:weapon:34000000", "er:accessory:1090", "er:goods:11024"),
            ),
            _CASTING_COSTS,
            Chapter(
                "双吻毒蛾与中毒增攻", "Poison Moth Flight and Attack Boosts",
                "双吻毒蛾适用于小型和中型剑类，双头剑除外。让敌人先中毒，涂毒斩击的追击才有重创的机会。腐败眷属的欢愉和蘑菇王冠看的是周围人物中毒或腐败，生肉丸能补血，却会让自己中毒。",
                "Poison Moth Flight suits small and medium swords except twinblades. Land its follow-up on an "
                "already poisoned foe for a heavy hit. Kindred of Rot's Exultation and Mushroom Crown respond to "
                "poison or rot nearby. Even a Raw Meat Dumpling poisons you as it restores HP.",
                ("er:gem:11900", "er:skill:119", "er:accessory:2170", "er:protector:2010000", "er:goods:1235"),
            ),
            Chapter(
                "双刺毒花的腐败棘刺", "Rot Thorns on The Poison Flower Blooms Twice",
                "DLC 的峡谷北方附近能找到「双刺毒花」战灰。它给近战武器提供毒属性，战技却从脚底刺出猩红腐败的棘刺。目标已中毒或染上腐败，都能让追击打出重创。",
                "Look near Ravine North in the DLC for The Poison Flower Blooms Twice. The ash offers Poison "
                "affinity for melee weapons, while the skill drives thorns of scarlet rot from your foot. The "
                "follow-up punishes targets suffering from either condition.",
                ("er:gem:505000", "er:skill:5050", "er:place:690014"),
            ),
            Chapter(
                "毒质变与保留腐败的武器", "Poison Affinity on Weapons with Rot",
                "用砥石小刀装战灰时，漆黑砥石刀能给物理、神秘系列的战灰增加毒选项。毒属性 +0 的蚁刺细剑有中毒 66、腐败 50，腐败斗技锤和腐败大斧都保留腐败 65，中毒分别为 80 和 96。",
                "The Black Whetblade adds Poison to the choices for physical and occult ashes. A +0 Poison "
                "Antspur Rapier has 66 poison and 50 rot buildup. At the same level and affinity the Rotten "
                "Battle Hammer and Rotten Greataxe both keep 65 rot and gain 80 and 96 poison respectively.",
                ("er:goods:8590", "er:goods:8974", "er:weapon:5040000", "er:weapon:12210000", "er:weapon:23150000"),
            ),
            Chapter(
                "蛇弓、兽骨毒箭和毒弩箭", "Serpent Bow, Poisonbone Arrows and Bolts",
                "蛇弓本身能给箭加毒，自带「拉满弓」能突破防御。每 10 支兽骨毒箭用 1 朵毒花和 3 根细小兽骨，附箭羽版多用 1 根拨风羽毛，两版积累都是 60。毒弩箭只要 2 根骨和 1 朵花，积累为 "
                "66。",
                "The Serpent Bow adds poison to arrows and comes with the guard-piercing Mighty Shot. Use 1 "
                "Poisonbloom and 3 Thin Beast Bones for 10 arrows, plus 1 Flight Pinion for fletching. Both "
                "versions list 60 poison buildup. A batch of 10 bolts uses 2 bones and 1 bloom for 66 buildup "
                "each.",
                (
                    "er:weapon:41040000", "er:skill:402", "er:weapon:50160000", "er:weapon:50150000",
                    "er:weapon:52140000", "er:goods:9301", "er:goods:15340", "er:goods:15060", "er:goods:20650",
                ),
            ),
            Chapter(
                "中毒油脂与附绳油脂", "Poison Grease and Drawstring Poison Grease",
                "有工具皮袋和流浪战士的制作笔记【８】，就能用 1 份根脂和 1 朵毒花做油脂，给能涂油的武器暂时加毒。多用 1 条绳索的附绳版抹得更快，效果也结束得更早。",
                "Use a Crafting Kit and Nomadic Warrior's Cookbook [8] to turn 1 Root Resin and 1 Poisonbloom "
                "into a temporary coating for a weapon that takes grease. Add 1 String for a faster application "
                "and shorter duration.",
                (
                    "er:goods:1460", "er:goods:1560", "er:goods:9388", "er:goods:8500", "er:goods:20775",
                    "er:goods:15400",
                ),
            ),
            Chapter(
                "毒壶、飞刀与毒石", "Poison Pots, Darts and Stones",
                "按流浪战士的制作笔记【１４】，1 朵毒花配 2 根细小兽骨能做 5 把飞刀，配 1 个毒霉蘑菇则做成毒壶。毒壶要用龟裂壶，加绳后能向身后投掷。毒石和毒石块也能丢出累积中毒。遇见陆生海鞘，"
                "毒能引爆它们。",
                "Nomadic Warrior's Cookbook [14] pairs 1 Poisonbloom with 2 Thin Beast Bones for 5 darts, or with "
                "1 Toxic Mushroom in a Cracked Pot for a Poison Pot. Add string to throw behind you. Poisoned "
                "Stones and Poisoned Stone Clumps also build poison. Poisoning a Land Squirt makes it explode.",
                (
                    "er:goods:370", "er:goods:440", "er:goods:9500", "er:goods:20770", "er:goods:1720",
                    "er:goods:9387", "er:goods:1840", "er:goods:1841", "er:goods:8709",
                ),
            ),
            Chapter(
                "粪便壶的剧毒风险", "Deadly Poison from Fetid Pots",
                "蘑菇和金色排泄物各 1 个装进龟裂壶，就能制作粪便壶。附绳版适合边退边往后丢，普通版和附绳版拿在手里都会让自己逐渐累积剧毒。",
                "A Fetid Pot takes 1 Mushroom and 1 Gold-Tinged Excrement in a Cracked Pot. Add string to throw "
                "it behind you as you retreat. Holding either version also builds deadly poison on you.",
                ("er:goods:330", "er:goods:430", "er:goods:9380", "er:goods:20760", "er:goods:20830"),
            ),
            Chapter(
                "大毒壶与大粪便壶", "Hefty Poison and Fetid Pots",
                "DLC 的两款大壶都用大龟裂壶和 2 份苍蝇霉。加 2 个毒苔藓虫做大毒壶，加 3 份和角排泄物做大粪便壶。后者能大量累积剧毒，拿在手里自己也会受影响。",
                "Both DLC recipes start with a Hefty Cracked Pot and 2 Fly Mold. Add 2 Toxic Mosslings for a "
                "Hefty Poison Pot or 3 Horn-Strewn Excrement for a Hefty Fetid Pot. The latter causes heavy "
                "deadly poison buildup and exposes its holder too.",
                (
                    "er:goods:2000370", "er:goods:2009313", "er:goods:2020010", "er:goods:2000330",
                    "er:goods:2009318", "er:goods:2020019", "er:goods:2009500", "er:goods:2015040",
                ),
            ),
            _POT_GEAR,
            Chapter(
                "毒发喷雾与调香材料", "Poison Spraymist and Perfume Ingredients",
                "制作毒发喷雾要用调香瓶，亚塔斯花、米兰达花粉、毒花各 1 份。使用时消耗专注值，能向前吐出毒粉雾。调香师护符加强调香术的威力，别把它算成额外的中毒积累。",
                "To make Poison Spraymist, fill a Perfume Bottle with 1 Altus Bloom, 1 Miranda Powder and 1 "
                "Poisonbloom. Spend FP to blow out a cloud of poison. Perfumer's Talisman boosts perfuming power, "
                "which is separate from poison buildup.",
                (
                    "er:goods:3580", "er:goods:9385", "er:goods:9510", "er:goods:20681", "er:goods:15150",
                    "er:accessory:2220",
                ),
            ),
            Chapter(
                "喷毒、撒粉与尾刺的骨灰", "Venom, Pollen and Stinging Spirits",
                "灵魂水母喷毒，陆生海鞘和小米兰达消耗血量召唤，分别喷毒液和撒花粉。DLC 的蜘蛛蝎用毒尾，人形苍蝇中有一只从后方吐毒。铃兰结晶露滴暂时提升灵魂攻击，灵灰庇佑只在幽影之地生效。",
                "The Spirit Jellyfish spits venom. Land Squirts spray toxic fluid and Miranda Sprouts release "
                "pollen. Both cost HP to summon. The DLC adds venomous Spider Scorpions and Man-Flies that spit "
                "poison from the rear. The Glovewort Crystal Tear briefly boosts spirit attacks. Revered Spirit "
                "Ash Blessing only works in the Realm of Shadow.",
                (
                    "er:goods:236000", "er:goods:244000", "er:goods:245000", "er:goods:2204000", "er:goods:2211000",
                    "er:goods:8158", "er:goods:2011060", "er:goods:2010100",
                ),
            ),
            _SPIRIT_SUPPORT,
            _STATUS_SKILLS,
            Chapter(
                "中毒苔药、肥皂与补给", "Neutralizing Boluses, Soap and Restocking",
                "赫帕草、洞窟苔藓和大蜻蜓头部各 1 份可做中毒苔药，能减轻积累并解毒。2 个稠液蘑菇做出的肥皂只能略减中毒积累。把苔药贩子的铃珠交给孪生老妪，也能买中毒苔药。",
                "Use 1 Herba, 1 Cave Moss and 1 Great Dragonfly Head for Neutralizing Boluses to reduce buildup "
                "and cure poison. Soap made with 2 Melted Mushrooms only trims buildup. Offer the Medicine "
                "Peddler's Bell Bearing to the Twin Maiden Husks to buy the boluses.",
                (
                    "er:goods:900", "er:goods:9321", "er:goods:20690", "er:goods:20840", "er:goods:2120",
                    "er:goods:9310", "er:goods:20761", "er:goods:8947",
                ),
            ),
            Chapter(
                "只够放一次祷告时怎么选", "Choosing a Cure When FP Is Low",
                "蓝露滴圣杯瓶能补充专注值，恩惠蓝露滴护符能慢慢恢复。手上只剩 7 点时，还能用疗愈毒性自救。要兼顾附近队友，王之疗愈用 12 点。自己又中毒又染上猩红腐败时，留 14 点给火焰的疗愈啊。三招各占一格。",
                "With only 7 FP left, cast Cure Poison on yourself. Lord's Aid costs 12 FP and includes "
                "nearby allies. If you have both poison and rot, save 14 FP for Flame, Cleanse Me. Each "
                "spell takes one slot.",
                ("er:goods:1051", "er:accessory:8000"),
            ),
            Chapter(
                "自己解毒与替同伴解毒", "Curing Yourself or Nearby Allies",
                "「疗愈毒性」需 10 信仰，能边走边解毒。信仰 12 时，「王之疗愈」也能为附近同伴解毒，「火焰的疗愈啊」则能同时处理自身的中毒和腐败，代价是轻微灼伤。",
                "At 10 Faith, Cure Poison works on the move. At 12 Faith, Lord's Aid cures nearby allies too. "
                "Flame, Cleanse Me has the same requirement and clears both poison and rot from you at the cost "
                "of a slight burn.",
                ("er:goods:6440", "er:goods:6441", "er:goods:6040"),
            ),
            _IMMUNITY_CHARMS,
            _IMMUNITY_ARMOR,
            _IMMUNITY_MEAT,
            _DAPPLED_MEAT,
            _GUARD,
            _GENERAL_CURES,
            Chapter(
                "铁壶香药的防护与代价", "Trading Mobility for Ironjar Protection",
                "用调香瓶装 2 朵亚塔斯花、1 个洞窟苔藓的花苞和 3 个活壶碎片，做出铁壶香药。消耗专注值能暂时提高抵抗力和强韧度，但动作变慢，也更容易受雷伤。",
                "Use a Perfume Bottle with 2 Altus Blooms, 1 Budding Cave Moss and 3 Living Jar Shards for "
                "Ironjar Aromatic. Spend FP to boost resistance and poise for a while at the cost of movement "
                "speed and lightning protection.",
                ("er:goods:3520", "er:goods:9386", "er:goods:20841", "er:goods:15410"),
            ),
            Chapter(
                "毒箭、油脂和投壶材料的铃珠", "Bell Bearings for Poison Supplies",
                "想常备箭和肉干，可把兽骨、兽肉贩子的铃珠交给孪生老妪。DLC 里两枚蘑菇贩子的铃珠分别补给蘑菇和毒霉蘑菇，树脂、绳索和霉菌贩子的铃珠也能补齐根脂、绳索和苍蝇霉。",
                "Give the Bone and Meat Peddlers' Bell Bearings to the Twin Maiden Husks to restock bones and "
                "meat. In the DLC, the two Mushroom-Seller's bearings add Mushrooms and Toxic Mushrooms "
                "respectively. Other bearings supply Root Resin, String and Fly Mold.",
                (
                    "er:goods:8945", "er:goods:8946", "er:goods:2008903", "er:goods:2008904", "er:goods:2008905",
                    "er:goods:2008909", "er:goods:2008906", "er:npc:160000",
                ),
            ),
            Chapter(
                "蛇骨刀和毒蛇牙的锻造石", "Smithing Stones for the Blade and Claws",
                "指头圣印记、蛇骨刀和毒蛇牙都能用锻造石逐步强化到 +24，再用古龙岩锻造石升到 +25。毒蛇牙保留标准属性时中毒积累为 72，改成毒属性后，+0 为 66，+25 为 95。",
                "Use Smithing Stones on the Finger Seal, Serpentbone Blade and Venomous Fang through +24, then an Ancient "
                "Dragon Smithing Stone for +25. Venomous Fang has 72 poison buildup on Standard. With Poison "
                "affinity it has 66 at +0 and 95 at +25.",
                _SMITHING_STONES,
            ),
            Chapter(
                "蛇弓、盾牌与剧毒武器的失色锻造石", "Somber Stones for the Bow, Shields and DLC Weapons",
                "蛇弓、盘蛇盾、蚂蚁头盾以及 DLC 的畸齿软鞭、毒皮手套和剧毒调香瓶都强化到 +10。前 9 级按目标等级选同编号的失色锻造石，最后一级用古龙岩失色锻造石。",
                "The Serpent Bow, Coil Shield, Ant's Skull Plate and the DLC's Tooth Whip, Poisoned Hand and "
                "Deadly Poison Perfume Bottle reach +10. Match the Somber Smithing Stone number to the next level "
                "through +9 and finish with a Somber Ancient Dragon Smithing Stone.",
                _SOMBER_STONES,
            ),
        ),
    ),
    Collection(
        "frostbite", "冻伤武器与冰系魔法", "Frostbite Weapons and Ice Sorceries",
        "冻壳斧能踏地放出寒气，辉石冰块能移动连发。冻伤会让敌人暂时受到更多伤害。",
        "The Icerind Hatchet spreads frost with Hoarfrost Stomp. Glintstone Icecrag lets you keep firing as you "
        "move. Frostbite deals damage when it sets in and makes subsequent hits hurt more for a while.",
        (
            Chapter(
                "冻壳斧与结冰针", "Icerind Hatchet and Frozen Needle",
                "湖之利耶尼亚的教堂区附近能找到冻壳斧，标准 +0 冻伤积累为 65，自带「冻霜踏地」。结冰针的积累为 60，自带「贯穿」，重攻击还能射出冰制剑身，剑身随即重新凝结。",
                "Look near the Temple Quarter in Liurnia for the Icerind Hatchet. It has 65 frost buildup at "
                "standard +0 and comes with Hoarfrost Stomp. The Frozen Needle has 60 and comes with Impaling "
                "Thrust. Its heavy attack launches an ice blade that immediately forms again.",
                ("er:weapon:14080000", "er:skill:501", "er:place:620056", "er:weapon:5050000", "er:skill:101"),
            ),
            Chapter(
                "萨米尔冰风暴的战技与魔法", "Zamor Ice Storm as a Skill and a Sorcery",
                "萨米尔弯刀的标准 +0 冻伤积累为 65，自带战技把弯刀刺进地面，在身边卷起寒风。萨米尔废墟附近的同名魔法需要 36 智力，用手杖刺地，还能蓄力增强威力。",
                "The Zamor Curved Sword has 65 frost buildup at standard +0. Its skill plunges the blade into the "
                "ground to raise a storm around you. The sorcery near Zamor Ruins needs 36 Intelligence, uses a "
                "staff and can be charged for more power.",
                ("er:weapon:8050000", "er:skill:1168", "er:goods:4410", "er:place:650001"),
            ),
            Chapter(
                "暗月大剑与王室巨剑的寒气", "Frost on the Dark Moon and Royal Greatswords",
                "暗月大剑在标准 +0 就有 55 冻伤积累，发动「月光剑」后剑身缠绕寒气，蓄力攻击能放出月光波。王室巨剑靠专用战技「狼袭」卷起寒气，跳刺入地后拔剑引爆。",
                "The Dark Moon Greatsword starts with 55 frost buildup at standard +0. Moonlight Greatsword coats "
                "its blade in frost and lets charged attacks launch moonlight waves. On the Royal Greatsword, use "
                "Wolf's Assault to leap, plunge the blade into the ground and pull it free in a burst of cold.",
                ("er:weapon:3090000", "er:skill:1008", "er:weapon:4060000", "er:skill:1025"),
            ),
            Chapter(
                "灵火火把、死亡钩棒与赫芬尖塔剑", "Ghostflame Torch, Death's Poker and Helphen's Steeple",
                "灵火火把和死亡钩棒在标准 +0 都有 65 冻伤积累。火把自带向前突刺的「火把攻击」，钩棒的「点燃灵火」接轻攻击让火沿地面延伸，接重攻击则引爆。赫芬尖塔剑用「毁灭灵火」暂时让剑刃缠上灵火。",
                "The Ghostflame Torch and Death's Poker both have 65 frost buildup at standard +0. Torch Attack "
                "thrusts forward. After Ghostflame Ignition, a light attack sends flame along the ground and a "
                "heavy attack detonates it. Helphen's Steeple coats its blade with Ruinous Ghostflame.",
                (
                    "er:weapon:24050000", "er:skill:117", "er:weapon:3200000", "er:skill:1048", "er:weapon:3130000",
                    "er:skill:1021",
                ),
            ),
            Chapter(
                "融泥大柴刀与融泥漩", "Putrescence Cleaver and Vortex of Putrescence",
                "DLC 里用「融泥的追忆」可换融泥大柴刀或魔法「融泥漩」。刀的标准 +0 冻伤积累为 55，「回旋断首」在精力足够时可以反复追击。魔法需要 32 智力、26 信仰和 2 格记忆，"
                "漩涡命中时会散出灵火。",
                "Trade the DLC's Remembrance of Putrescence for the cleaver or the sorcery. The cleaver has 55 "
                "frost buildup at standard +0. Repeat Spinning Guillotine while stamina lasts. The spell takes 32 "
                "Intelligence, 26 Faith and 2 slots, scattering ghostflame on impact.",
                ("er:weapon:8500000", "er:skill:5080", "er:goods:2002910", "er:goods:2006200"),
            ),
            Chapter(
                "寒气调香瓶与两种火花香", "Chilling Perfume Bottle and Spark Skills",
                "DLC 的寒气调香瓶攻击时撒出冷粉，标准 +0 冻伤积累为 60，默认战技是「踢击」。调香瓶类的「四面火花香」向四周散开，能蓄力扩大范围，「串联火花香」则沿前方依次引爆。火花性质随瓶种变化，"
                "调香师护符强化调香术的威力。",
                "The DLC's Chilling Perfume Bottle releases cold powder, has 60 frost buildup at standard +0 and "
                "starts with Kick. For perfume bottles, charge Wall of Sparks to widen the burst around you or "
                "use Rolling Sparks for a line of blasts ahead. The bottle determines the nature of the sparks. "
                "Perfumer's Talisman boosts perfuming power.",
                (
                    "er:weapon:61510000", "er:skill:503", "er:gem:404000", "er:skill:4040", "er:gem:405000",
                    "er:skill:4050", "er:accessory:2220",
                ),
            ),
            Chapter(
                "冻霜踏地、神兽冻霜踏地与冰枪", "Two Frost Stomps and Ice Spear",
                "想把冻壳斧的招式用在别的近战武器上，可以找「冻霜踏地」战灰。DLC 里用「舞狮的追忆」可换「神兽冻霜踏地」，蓄力能提高威力并扩大范围。「冰枪」改为向前突刺发射，适合可突刺的长柄武器和双头剑。",
                "Look for the Hoarfrost Stomp ash to use the hatchet's move on another eligible melee weapon. The "
                "DLC's Remembrance of the Dancing Lion offers Divine Beast Frost Stomp, which gains power and "
                "reach when charged. Ice Spear fires from a thrust with a thrusting polearm or twinblade.",
                (
                    "er:gem:50100", "er:gem:416000", "er:skill:4160", "er:goods:2002905", "er:gem:20200",
                    "er:skill:202",
                ),
            ),
            Chapter(
                "寒气冻雾、冰雾与唤起灵火", "Chilling Mist, Freezing Mist and Ghostflame Call",
                "「寒气冻雾」斩出一片雾，武器上还会短暂保留寒气。想边走边施法，21 智力就能用「冰雾」，蓄力可扩大范围。DLC 的寒冷战灰「唤起灵火」则用轻、重攻击分别放出地面灵火和爆炸。",
                "Chilling Mist leaves frost on the weapon after a sweeping slash. For a mobile cast, Freezing "
                "Mist takes 21 Intelligence and can be charged to widen the cloud. The DLC's Ghostflame Call is a "
                "Cold ash. Follow up with a light attack for ground fire or a heavy attack for an explosion.",
                ("er:gem:22700", "er:skill:227", "er:goods:4420", "er:gem:422000", "er:skill:4220"),
            ),
            Chapter(
                "寒冷质变保留的毒与腐败", "Cold Affinity with Poison or Rot",
                "在赐福用砥石小刀配合辉石砥石刀，物理、魔法系列战灰可增加寒冷选项。寒冷 +0 的毒蛇牙有冻伤 66、中毒 66。蚁刺细剑、腐败斗技锤、腐败大斧的冻伤积累分别为 66、80、96，仍保留腐败 "
                "50、65、65。",
                "At a site of grace, the Glintstone Whetblade adds Cold to the choices for physical and magic "
                "ashes. At Cold +0, Venomous Fang has 66 frost and 66 poison. The Antspur Rapier, Rotten Battle "
                "Hammer and Rotten Greataxe have 66, 80 and 96 frost, keeping 50, 65 and 65 rot respectively.",
                (
                    "er:goods:8590", "er:goods:8973", "er:weapon:22010000", "er:weapon:5040000",
                    "er:weapon:12210000", "er:weapon:23150000",
                ),
            ),
            Chapter(
                "结冰武器与结冰油脂", "Frozen Armament and Freezing Grease",
                "「结冰武器」需 15 智力，能边走边给右手可附魔的兵器添上冻伤效果。武器能涂油时，也可用 1 份根脂和 1 个冰结晶木芽制作结冰油脂，临时抹在武器上。",
                "With 15 Intelligence, cast Frozen Armament on an enchantable right-hand weapon while moving. For "
                "a weapon that takes grease, combine 1 Root Resin and 1 Rimed Crystal Bud to make Freezing Grease "
                "for a temporary coating.",
                (
                    "er:goods:4490", "er:goods:1470", "er:goods:9345", "er:goods:20775", "er:goods:20751",
                    "er:goods:8500",
                ),
            ),
            Chapter(
                "冰块、月光剑与暗月魔法", "Icecrag, Moonblade and Dark Moon",
                "辉石冰块需要 15 智力，能边走边连发。亚杜拉的月光剑需要 32 智力，横扫时还会放出寒气刀刃。菈妮的暗月要 68 智力和 2 格记忆，能消去碰到的魔法，并暂时降低目标的魔力减伤率。",
                "Glintstone Icecrag needs 15 Intelligence and can be cast repeatedly on the move. At 32 "
                "Intelligence, Adula's Moonblade sends out a blade of frost as you sweep. Ranni's Dark Moon takes "
                "68 Intelligence and 2 slots, dispels sorceries it touches and temporarily lowers the target's "
                "magic damage negation.",
                ("er:goods:4400", "er:goods:4431", "er:goods:4361"),
            ),
            Chapter(
                "灵魂光环与地面灵火", "Rings of Spectral Light and Ground Bursts",
                "DLC 的「灵魂光环」需要 24 智力、18 信仰，能同时造成魔力伤害和冻伤积累。守墓鸟头盔能强化这门魔法。要在自己周围引爆灵火可用「迸发灵火」，想把灵火送到落点则能蓄力投出「融泥块」。",
                "Rings of Spectral Light needs 24 Intelligence and 18 Faith. This DLC sorcery deals magic damage "
                "and builds frost, and the Gravebird Helm boosts it specifically. Explosive Ghostflame erupts "
                "around the caster. Charge Mass of Putrescence to deliver a burst at the point of impact.",
                ("er:goods:2005000", "er:protector:5230000", "er:goods:5010", "er:goods:2006210"),
            ),
            Chapter(
                "冰雷刀戟与冰雷枪祷告", "Ice Lightning on Blades and Spears",
                "龙鳞刀的「冰雷剑」一斩后，冰雷还会留在刀上。龙戟也带冰雷之力，默认战技是「回旋斩」。想从远处落雷，信仰 34 的「冰雷枪」会在刺地后朝前方释放落雷。",
                "The Dragonscale Blade keeps its ice lightning coating after Ice Lightning Sword strikes. The "
                "Dragon Halberd also carries ice lightning and comes with Spinning Slash. At 34 Faith, Frozen "
                "Lightning Spear strikes the ground before sending lightning forward.",
                ("er:weapon:9070000", "er:skill:1043", "er:weapon:18140000", "er:skill:103", "er:goods:6921"),
            ),
            Chapter(
                "龙冰、玻列琉斯的冰雾与灵火吐息", "Dragonice, Borealis's Mist and Ghostflame Breath",
                "盖利德的大龙飨教堂有「龙冰」和「玻列琉斯的冰雾」，前者需 15 信仰、12 感应，后者需 23 信仰、15 感应。DLC 龙飨大祭坛的「灵火吐息」与后者要求相同。三者都能蓄力延长吐息，"
                "后两者可在跳跃时施放。",
                "At the Cathedral of Dragon Communion in Caelid, Dragonice needs 15 Faith and 12 Arcane. "
                "Borealis's Mist and the DLC's Ghostflame Breath from the Grand Altar of Dragon Communion each "
                "need 23 Faith and 15 Arcane. Charge any of them for a longer breath. The latter two also work in "
                "midair.",
                ("er:goods:7020", "er:goods:7021", "er:place:640002", "er:goods:2007020", "er:place:684000"),
            ),
            _BREATH_TOOLS,
            Chapter(
                "雪魔女尖帽与魔法流派的手杖", "Cold Sorcery and Staff Specialties",
                "雪魔女尖帽能强化冰冷魔法。换手杖时要看魔法的流派，卡利亚辉石杖加强卡利亚剑魔法，卡利亚权杖加强满月魔法，死王子杖则强化死亡魔法，威力受智力和信仰影响。",
                "The Snow Witch Hat boosts cold sorceries. For your casting tool, check the school as well. The "
                "Carian Glintstone Staff favors Carian sword sorcery, the Carian Regal Scepter favors full moon "
                "sorcery and the Prince of Death's Staff boosts death sorcery and scales with Intelligence and "
                "Faith.",
                ("er:protector:1010000", "er:weapon:33210000", "er:weapon:33090000", "er:weapon:33180000"),
            ),
            Chapter(
                "智力 15 时怎么放辉石冰块", "Casting Glintstone Icecrag at 15 Intelligence",
                "力气 6、智力 10 的辉石杖就能用来放辉石冰块和结冰武器，两道魔法都要智力 15。差一点智力可选观星少女的传说或智力瘤结晶露滴。卡利亚辉石杖要力气 6、灵巧 8、智力 24，卡利亚权杖要力气 8、灵巧 10、智力 60。",
                "The Glintstone Staff needs 6 Strength and 10 Intelligence. At 15 Intelligence it can cast "
                "both Glintstone Icecrag and Frozen Armament. The Carian Glintstone Staff needs 6 Strength, "
                "8 Dexterity and 24 Intelligence. The Carian Regal Scepter needs 8, 10 and 60 respectively.",
                ("er:weapon:33000000", "er:accessory:1080", "er:goods:11023"),
            ),
            Chapter(
                "冰冷魔法的增伤与灵火的门槛", "Sorcery Boosts and Ghostflame Requirements",
                "魔法师球与魔法师块护符增强魔法威力，带魔力破露滴增强魔力攻击。想改用死亡魔法，死王子杖要力气 6、智力和信仰各 18。融泥块要智力 28、信仰 22，迸发灵火则要智力 42、信仰 30。",
                "Graven talismans raise sorcery power. For death sorceries the Prince of Death's Staff "
                "needs 6 Strength, 18 Intelligence and 18 Faith. Mass of Putrescence needs 28 Intelligence "
                "and 22 Faith. Explosive Ghostflame needs 42 and 30.",
                ("er:accessory:3000", "er:accessory:3001", "er:goods:11029"),
            ),
            Chapter(
                "冰雷枪与野兽健壮的圣印记", "Seals for Frozen Lightning Spear and Bestial Constitution",
                "用碎石圣印记施展冰雷枪，印记要力气 4、信仰 18，祷告还要信仰 34。只想用信仰 9 的野兽健壮，爪痕圣印记却要力气 4、信仰 10。若信仰还差一点，可用没有能力要求的癫火圣印记。",
                "The Gravel Stone Seal takes 4 Strength and 18 Faith, while Frozen Lightning Spear needs 34 "
                "Faith. Bestial Constitution needs 9 Faith, but the Clawmark Seal needs 4 Strength and 10 "
                "Faith. The Frenzied Flame Seal has no attribute requirements.",
                ("er:weapon:34030000", "er:weapon:34040000", "er:weapon:34090000"),
            ),
            _BREATH_GEAR,
            _CASTING_COSTS,
            Chapter(
                "结冰壶和大结冰壶", "Freezing Pots and Hefty Freezing Pots",
                "普通结冰壶占用仪式壶，冰结晶木芽要 2 个。DLC 的大结冰壶用大龟裂壶，白肉蘑菇和结冻蛆虫各需 3 个，适合一次大量累积冻伤。",
                "A Freezing Pot uses a Ritual Pot and 2 Rimed Crystal Buds. For heavier frost buildup, fill a "
                "Hefty Cracked Pot in the DLC with 3 Whiteflesh Mushrooms and 3 Frozen Maggots.",
                (
                    "er:goods:360", "er:goods:9501", "er:goods:9346", "er:goods:2000360", "er:goods:2009500",
                    "er:goods:2009316", "er:goods:2020003", "er:goods:2020013",
                ),
            ),
            _POT_GEAR,
            Chapter(
                "兽骨结冰箭与弩箭", "Coldbone Arrows and Bolts",
                "制作 10 支结冰箭或弩箭都要 3 个冰结晶木芽。箭用 3 根细小兽骨，附箭羽版另加 1 根拨风羽毛，两版冻伤积累都是 60。弩箭只用 2 根骨，积累为 65。",
                "A batch of 10 Coldbone Arrows or Bolts uses 3 Rimed Crystal Buds. Arrows need 3 Thin Beast "
                "Bones, plus 1 Flight Pinion for fletching. Both arrow types list 60 frost buildup. Bolts use 2 "
                "bones and have 65 buildup.",
                (
                    "er:weapon:50330000", "er:weapon:50320000", "er:weapon:52160000", "er:goods:9347",
                    "er:goods:15340", "er:goods:15060",
                ),
            ),
            Chapter(
                "寒冷吐息与灵火骨灰", "Spirits with Cold Breath or Ghostflame",
                "白金之子吐出寒气，操弓士兵齐射寒冷的灵火箭。大盾士兵能牵制敌人并投掷灵火，DLC 的守墓鸟会从空中喷出灵火。铃兰结晶露滴能暂时提升灵魂攻击，灵灰庇佑只在幽影之地生效。",
                "Albinaurics breathe cold air and Archers fire volleys of cold ghostflame arrows. Greatshield "
                "Soldiers pin down enemies and hurl ghostflame. The DLC's Gravebird breathes it from the air. The "
                "Glovewort Crystal Tear briefly boosts spirit attacks. Revered Spirit Ash Blessing works only in "
                "the Realm of Shadow.",
                (
                    "er:goods:211000", "er:goods:249000", "er:goods:248000", "er:goods:2202000", "er:goods:8158",
                    "er:goods:2011060", "er:goods:2010100",
                ),
            ),
            _SPIRIT_SUPPORT,
            _STATUS_SKILLS,
            Chapter(
                "野兽健壮与冻伤苔药", "Bestial Constitution and Thawfrost Boluses",
                "9 信仰就能用「野兽健壮」削减冻伤积累。已经冻伤时，冻伤苔药还能治愈状态。按流浪战士的制作笔记【１６】，每份需要赫帕草、洞窟苔藓和蟹卵各 1 份。",
                "With 9 Faith, Bestial Constitution reduces frost buildup. Thawfrost Boluses also cure frostbite "
                "once it sets in. Nomadic Warrior's Cookbook [16] calls for one portion each of Herba, Cave Moss "
                "and Crab Eggs per dose.",
                (
                    "er:goods:6850", "er:goods:920", "er:goods:9329", "er:goods:20690", "er:goods:20840",
                    "er:goods:15130",
                ),
            ),
            Chapter(
                "健壮角饰品和斑斓项链", "Stalwart Horn Charm and Mottled Necklace",
                "健壮度能抵抗冻伤和出血，想单独加强这两项可用健壮角饰品。斑斓项链还兼顾免疫力和理智度，两种护符都有本篇的 +1 版和 DLC 的 +2 版。",
                "Robustness helps resist both frostbite and blood loss. Choose the Stalwart Horn Charm to focus "
                "on those or the Mottled Necklace for Immunity and Focus as well. Each has a +1 version in the "
                "base game and a +2 version in the DLC.",
                (
                    "er:accessory:1160", "er:accessory:1161", "er:accessory:7040", "er:accessory:1200",
                    "er:accessory:1201", "er:accessory:7080",
                ),
            ),
            Chapter(
                "防冻伤的盾牌", "Shields for Frost Resistance",
                "冰纹铁盾和熏烧盾都能抵抗冻伤，熏烧盾打人时还带火属性。想用中盾可选黑皮盾。旋角盾则能一起提高健壮度、免疫力和理智度。",
                "The Ice Crest Shield and Smoldering Shield resist frostbite, and the latter also deals fire "
                "damage when swung. The Black Leather Shield is a medium option. Spiralhorn Shield improves "
                "Robustness, Immunity and Focus together.",
                ("er:weapon:30140000", "er:weapon:30150000", "er:weapon:31340000", "er:weapon:30190000"),
            ),
            Chapter(
                "苍银防具和毛皮铠甲", "Blue Silver Mail and Fur-Lined Armor",
                "苍银防具兼顾魔力和冻伤防护，苍银铠甲改轻装后重量从 9.2 降到 8.5，冻伤抵抗从 60 降到 52。带毛皮的凯丹铠甲和布莱泽铠甲分别有 55 和 76 点冻伤抵抗。",
                "Blue Silver armor protects against both magic and frostbite. Altering the chest piece drops its "
                "weight from 9.2 to 8.5 and its frost resistance from 60 to 52. Fur-lined Kaiden Armor and "
                "Blaidd's Armor offer 55 and 76 frost resistance respectively.",
                (
                    "er:protector:240100", "er:protector:241100", "er:protector:240000", "er:protector:240200",
                    "er:protector:240300", "er:protector:50100", "er:protector:170100",
                ),
            ),
            Chapter(
                "重甲各部位的冻伤抵抗", "Frost Resistance on Heavy Armor",
                "拉塔恩狮子铠甲和莱恩尼尔铠甲都有 99 点冻伤抵抗，前者重 17.5，后者重 21.2。DLC 的铜绿铠甲为 97，另三个部位中，头盔、臂甲和腿甲分别给 46、36 和 66。",
                "Radahn's Lion Armor and Lionel's Armor both give 99 frost resistance, weighing 17.5 and 21.2 "
                "respectively. The DLC's Verdigris Armor gives 97. The helm, gauntlets and greaves give 46, 36 "
                "and 66.",
                (
                    "er:protector:470100", "er:protector:640100", "er:protector:5010100", "er:protector:5010000",
                    "er:protector:5010200", "er:protector:5010300",
                ),
            ),
            Chapter(
                "健壮肉干和白肉干", "Invigorating Cured Meat and White Cured Meat",
                "每份健壮肉干需要黄金罗亚果实 3 颗、蟹卵和章鱼卵各 1 份，再配肉片。用白色肉片做出的白肉干提升的健壮度稍低，但能维持更久。",
                "Combine 3 Golden Rowa, one portion each of Crab Eggs and Land Octopus Ovary, and a Sliver of "
                "Meat. Substituting a Strip of White Flesh gives a smaller boost to Robustness that lasts longer.",
                (
                    "er:goods:1120", "er:goods:1320", "er:goods:9311", "er:goods:15000", "er:goods:15160",
                    "er:goods:15140",
                ),
            ),
            _DAPPLED_MEAT,
            _GUARD,
            _GENERAL_CURES,
            _IRONJAR,
            Chapter(
                "苔药、肉干和投掷材料的铃珠", "Bell Bearings for Boluses and Crafting Supplies",
                "把苔药、兽骨和兽肉贩子的铃珠交给孪生老妪，能补给冻伤苔药、细小兽骨和肉片。DLC 的树脂贩子和蘑菇贩子【２】的铃珠可再补根脂和白肉蘑菇。",
                "Offer the Medicine, Bone and Meat Peddlers' Bell Bearings to the Twin Maiden Husks to buy "
                "Thawfrost Boluses, Thin Beast Bones and Slivers of Meat. The DLC's Greasemonger's and "
                "Mushroom-Seller's [2] bearings add Root Resin and Whiteflesh Mushrooms.",
                (
                    "er:goods:8947", "er:goods:8945", "er:goods:8946", "er:goods:2008905", "er:goods:2008904",
                    "er:npc:160000",
                ),
            ),
            Chapter(
                "火把和寒气调香瓶的锻造石", "Smithing Stones for the Torch and Perfume Bottle",
                "辉石杖、卡利亚辉石杖、死王子杖、碎石圣印记和爪痕圣印记都用普通锻造石。灵火火把和寒气调香瓶在标准 +0 和 +25 的冻伤积累相同，分别为 65 和 60。锻造石【１】至【８】每档可升 3 级，到了 +24 要用古龙岩锻造石再升一级。",
                "The Glintstone Staff, Carian Glintstone Staff, Prince of Death's Staff, Gravel Stone Seal and "
                "Clawmark Seal use regular stones. The Ghostflame Torch and Chilling Perfume Bottle have the same frost buildup at standard +0 and "
                "+25, at 65 and 60 respectively. Each Smithing Stone tier covers 3 levels through +24. Finish "
                "with an Ancient Dragon Smithing Stone.",
                _SMITHING_STONES,
            ),
            Chapter(
                "冻壳斧、结冰针和大剑的失色锻造石", "Somber Stones for Ice Weapons",
                "卡利亚权杖、癫火圣印记、冻壳斧、结冰针、萨米尔弯刀、暗月大剑、死亡钩棒和融泥大柴刀的强化上限都是 +10。前 9 级用同编号的失色锻造石，最后用古龙岩失色锻造石。",
                "The Carian Regal Scepter, Frenzied Flame Seal, Icerind Hatchet, Frozen Needle, Zamor Curved Sword, "
                "Dark Moon Greatsword, Death's Poker and "
                "Putrescence Cleaver reach +10. Use the matching Somber Smithing Stone for each level through +9, "
                "then a Somber Ancient Dragon Smithing Stone.",
                _SOMBER_STONES,
            ),
        ),
    ),
)
