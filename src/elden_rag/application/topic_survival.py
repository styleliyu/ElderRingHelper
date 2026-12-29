"""Equipment choices for rolling, poise and stamina in the Lands Between and the Realm of Shadow."""

from .topic_collection_model import Chapter, Collection


SURVIVAL: tuple[Collection, ...] = (
    Collection(
        "equip-load", "装备重量与翻滚", "Equip Load and Rolling",
        "换上大盾后翻滚变重了？先看装备重量占上限的比例，再决定换护符、改轻装，还是换一面轻盾。",
        "Rolling more slowly with a greatshield? Check how much of your maximum load you use before "
        "changing talismans, altering armor or switching shields.",
        (
            Chapter(
                "保留重甲，先换众武护符", "Keep Your Armor with an Arsenal Charm",
                "装备重量按占上限的比例分轻、中、重、过重四档。三款众武护符都重 1.5，提升上限的效果以大壶众武护符最强，"
                "其次是众武护符＋１，最后是普通版。可在亚坛坑道找＋１，换上后看状态栏是否变轻。",
                "Check your load tier after equipping a charm. Light, medium, heavy and overloaded depend on "
                "the share of capacity used. All three charms weigh 1.5. Great-Jar’s Arsenal raises capacity "
                "the most, followed by Arsenal Charm +1 in Altus Tunnel, then the base charm.",
                (
                    "er:accessory:1032", "er:accessory:1031", "er:accessory:1030", "er:place:32050",
                    "er:mechanic:vanilla-equip-load",
                ),
            ),
            Chapter(
                "还想多留一些血量和精力", "More HP and Stamina Alongside Load",
                "黄金树的恩惠、＋１和＋２都重 1.5，同时提高血量、精力和装备重量上限，＋２提升最多。护符栏已有安排时，"
                "可试试重 4 的火焰骑士头盔，也能小幅提升这三项。",
                "All three versions of Erdtree’s Favor weigh 1.5 and raise maximum HP, stamina and equip load. "
                "The +2 version gives the largest boost. If your talisman slots are full, the Fire Knight "
                "Helm weighs 4 and gives a small boost to all three.",
                ("er:accessory:1040", "er:accessory:1041", "er:accessory:1042", "er:protector:5180000"),
            ),
            Chapter(
                "靠耐力提高上限", "Raising Capacity Through Endurance",
                "耐力同时影响精力与装备重量上限。小恶魔头罩（狼）能加耐力，但自身重 8.1。亚罗塔斯辉石头罩只重 3，"
                "还能提升智力，代价是降低专注值。拉达冈的两款烙印也加耐力，却会让你受到更多伤害。",
                "Endurance raises stamina and equip load. The Imp Head (Wolf) boosts Endurance but weighs 8.1. "
                "The Hierodas Glintstone Crown weighs 3 and boosts both Endurance and Intelligence at the "
                "cost of FP. Radagon’s Scarseal and Soreseal also raise Endurance but increase damage taken.",
                ("er:protector:1084000", "er:protector:990000", "er:accessory:1050", "er:accessory:1051"),
            ),
            Chapter(
                "差一点就能换档时，先看胸甲", "Trim Weight from the Chest Piece",
                "拿到裁缝工具后可在赐福修改防具。聚兽铠甲改轻装后从 17.5 降到 16.4，强韧度仍为 34。"
                "老将铠甲改轻装能从 18.9 降到 17.2，强韧度也从 38 降到 35。",
                "Use Tailoring Tools at a site of grace. Altering Beast Champion Armor cuts its weight from "
                "17.5 to 16.4 while keeping 34 poise. Altering Veteran’s Armor saves more weight, from "
                "18.9 to 17.2, but drops poise from 38 to 35.",
                (
                    "er:protector:720100", "er:protector:721100", "er:protector:780100",
                    "er:protector:781100", "er:goods:8163",
                ),
            ),
            Chapter(
                "换盾能省多少重量", "What a Lighter Shield Costs",
                "指纹石盾重 29，换黄金大盾就能减掉 12，防御强度从 77 降到 72。再换成重 7 的黄铜盾，防御强度为 61。"
                "三面盾在标准＋０时的物理减伤率都是 100。",
                "Going from the Fingerprint Stone Shield to the Golden Greatshield saves 12 weight, down "
                "from 29, and drops guard boost from 77 to 72. The Brass Shield weighs 7 with 61 guard "
                "boost. All three have 100 physical damage negation on Standard at +0.",
                ("er:weapon:32130000", "er:weapon:32260000", "er:weapon:31130000"),
            ),
            Chapter(
                "从黄铜盾换到铁圆盾能省多少重量", "Saving Weight in the Off Hand",
                "黄铜盾换铁圆盾，重量从 7 降到 3，力气要求从 16 降到 8。两面都自带无战技，仍能直接用右手的招式。大乌龟壳重 5.5，需 14 力气，还能加快精力恢复，但要把铁壁盾防换成无战技，才能照样持盾用右手战技。",
                "Switch from Brass Shield to Iron Roundshield to go from 7 weight to 3 and 16 Strength to "
                "8. Both leave the right-hand skill available. Great Turtle Shell weighs 5.5, requires 14 "
                "Strength and speeds stamina recovery. Swap Barricade Shield for No Skill to keep using "
                "your right-hand skill.",
                (
                    "er:weapon:30120000", "er:weapon:31140000", "er:skill:301",
                    "er:skill:10", "er:gem:30900",
                ),
            ),
            Chapter(
                "想留一件近战武器，最轻能选什么", "A Light Backup Weapon",
                "秘文帕塔剑重 0，却要 30 信仰，不能换战灰。力气和灵巧各有 8 点时，可用重 1 的落叶格斗术，保留能蓄力的发劲。想保留碎步，可备重 1.5 的匕首，需 5 力气、9 灵巧。",
                "Cipher Pata weighs zero but needs 30 Faith and has a fixed skill. At 8 Strength and "
                "8 Dexterity, Dryleaf Arts weighs 1 and starts with the chargeable Palm Blast. For "
                "Quickstep, Dagger weighs 1.5 and needs 5 Strength and 9 Dexterity.",
                (
                    "er:weapon:21130000", "er:weapon:60500000", "er:skill:4010",
                    "er:weapon:1000000", "er:skill:800",
                ),
            ),
            Chapter(
                "临时减重或提高上限", "Temporary Relief for a Heavy Load",
                "羽毛结晶露滴调入灵药后能暂时减轻装备重量。信仰达到 23，右手武器又能附魔时，可用维克的龙雷提高重量上限、"
                "为武器附加雷属性攻击力。它消耗 35 专注值，还会降低自身的雷减伤率。",
                "Mix the Winged Crystal Tear into your Physick to lighten your load temporarily. With 23 Faith "
                "and an enchantable right-hand weapon, Vyke’s Dragonbolt raises capacity and adds lightning "
                "attack power. It costs 35 FP and lowers your lightning damage negation.",
                ("er:goods:11012", "er:goods:250", "er:goods:6970"),
            ),
            Chapter(
                "维克的龙雷需要哪些准备", "Preparing Vyke’s Dragonbolt",
                "先在赐福记忆祷告，左手拿圣印记，右手留给能附魔的武器。指头圣印记本身只需 4 力气、10 信仰，重 1.5，也要算进负重。信仰差一点可选双指的传说。若只在喝灵药后才换档，效果结束时要再看一次负重。",
                "Memorize the incantation at a grace. Use a seal on the left and a buffable weapon on "
                "the right. Finger Seal requires 4 Strength and 10 Faith and adds 1.5 weight. Two Fingers "
                "Heirloom raises Faith. If a Physick changes your load tier, check again when it wears off.",
                ("er:weapon:34000000", "er:accessory:1090", "er:goods:9115"),
            ),
            Chapter(
                "轻装进攻与重装防守", "Light for Offense, Heavy for Defense",
                "蓝色舞娘重 0.9，装备越轻，攻击力越高，可去大道下的洞窟找。想保留重装可考虑铜绿圆碟，装备越重，"
                "防御力越高。圆碟自身就重 4.5，戴上前给它留出余量。",
                "Look in Highroad Cave for the Blue Dancer Charm. It weighs 0.9 and rewards lighter gear "
                "with more attack power. The Verdigris Discus gives more defense with heavier gear. "
                "Budget another 4.5 weight for the discus itself.",
                ("er:accessory:2110", "er:place:31170", "er:accessory:8210"),
            ),
            Chapter(
                "翻滚和后跃分别怎么强化", "Choosing Between Rolls and Backsteps",
                "熔炉羽护符强化翻滚，熔炉薄翼护符强化后跃，熔炉全护符兼顾两者。只想临时强化翻滚，可把风结晶露滴调进灵药。"
                "这几种选择都会增加受到的伤害，翻滚和后跃也都要留精力。",
                "The Crucible Feather Talisman improves rolls, the Fine Crucible Feather Talisman improves "
                "backsteps, and the Talisman of All Crucibles covers both. The Windy Crystal Tear improves "
                "rolls temporarily. Each option increases damage taken. Both evasive moves cost stamina.",
                (
                    "er:accessory:4070", "er:accessory:8010", "er:accessory:8240",
                    "er:goods:11015", "er:goods:9138",
                ),
            ),
            Chapter(
                "滚过敌人后接一击", "Attacking Out of a Dodge",
                "想在翻滚或后跃后立刻反击，选回击交错树。重 10.6 的蕾妲铠甲也会略微强化这两种追击，还能强化冲刺攻击。"
                "如果通常是跑过去出手，可把护符换成贯刺交错树。",
                "Retaliatory Crossed-Tree boosts attacks after a roll or backstep. Leda’s Armor weighs 10.6 "
                "and slightly boosts both follow-ups as well as dash attacks. If you usually run in to "
                "strike, try Lacerating Crossed-Tree for dash attacks.",
                ("er:accessory:8130", "er:protector:5000100", "er:accessory:8140"),
            ),
            Chapter(
                "用翻滚本身撞伤敌人", "Dealing Damage on Contact",
                "铁棘头盔、铠甲、臂甲和腿甲都有翻滚碰伤敌人的效果。铁棘铠甲改轻装后仍保留这一效果，重量从 11.8 降到 10.7。"
                "不想换甲也可用棘刺上身，需 20 信仰，施法时会伤到自己。",
                "All four Briar pieces deal damage when you roll into a foe. The altered chest keeps the "
                "effect while dropping from 11.8 to 10.7 weight. To keep your own armor, cast Mantle of "
                "Thorns with 20 Faith. The spell hurts you on casting.",
                (
                    "er:protector:210000", "er:protector:210100", "er:protector:211100",
                    "er:protector:210200", "er:protector:210300", "er:goods:2004900",
                ),
            ),
        ),
    ),
    Collection(
        "poise", "韧性护符与重甲", "Poise Talismans and Heavy Armor",
        "只在喝瓶时被打断，可以换护符。想穿重甲近身作战，先比整套的重量和强韧度，再挑能减重的单件。",
        "If drinking a flask leaves you exposed, try a talisman. For close combat in heavy armor, compare "
        "set weights and poise, then look for individual pieces that lighten the load.",
        (
            Chapter(
                "平时用大山羊，喝瓶用王受赐", "Everyday Poise or Protection While Drinking",
                "大山羊护符重 0.5，戴上就能提高强韧度，可在龙墓洞窟找。王受赐护符重 3，专门提高使用露滴圣杯瓶时的强韧度。"
                "常在出招时被打断，优先考虑前者。",
                "The Bull-Goat’s Talisman weighs 0.5 and raises poise while equipped. Look in Dragonbarrow Cave. "
                "The Talisman of Lord’s Bestowal weighs 3 and raises poise while drinking a flask of tears. "
                "Choose the former if attacks keep getting interrupted.",
                ("er:accessory:1210", "er:accessory:8200", "er:place:31100"),
            ),
            Chapter(
                "大山羊和铜绿，逐件互换", "Swapping Bull-Goat and Verdigris Pieces",
                "两套的头盔、铠甲、臂甲、腿甲分别提供 15、47、10、28 强韧度，四件相加都是 100。"
                "大山羊全套重 63，铜绿重 61.6。只换胸甲就能省 0.6，两件的物理减伤率同为 20.4。",
                "Both sets give 15 poise from the helm, 47 from the chest, 10 from the gauntlets and 28 "
                "from the greaves, for 100 total. Bull-Goat weighs 63 and Verdigris 61.6. Switching just "
                "the chest saves 0.6 weight and keeps 20.4 physical damage negation.",
                (
                    "er:protector:140000", "er:protector:140100", "er:protector:140200", "er:protector:140300",
                    "er:protector:5010000", "er:protector:5010100", "er:protector:5010200", "er:protector:5010300",
                ),
            ),
            Chapter(
                "火焰主教防火，孤牢减重", "Fire Prelate for Fire, Solitude for Weight",
                "火焰主教与孤牢四件各有 96 强韧度，重量分别为 58.8 和 57.1。遇到火焰攻击，优先留火焰主教铠甲，"
                "它的火减伤率为 19.8，孤牢铠甲为 14.5。两件胸甲各有 45 强韧度。",
                "Both full sets give 96 poise. Fire Prelate weighs 58.8 and Solitude 57.1. Against fire, "
                "keep the Fire Prelate Armor for 19.8 fire damage negation compared with 14.5 on the "
                "Armor of Solitude. Either chest piece gives 45 poise.",
                (
                    "er:protector:360000", "er:protector:360100", "er:protector:360200", "er:protector:360300",
                    "er:protector:5130000", "er:protector:5130100", "er:protector:5130200", "er:protector:5130300",
                ),
            ),
            Chapter(
                "胸甲改轻装后和忌讳铠甲怎么选", "Altered Chests and Omen Armor",
                "火焰主教与孤牢的轻装胸甲都保留 43 强韧度，分别重 23.6 和 23.2。忌讳铠甲同样有 43，重 23.1，"
                "三件里最轻。若连头、手、腿都换成忌讳，整套重 55，强韧度合计 91。",
                "The altered Fire Prelate and Solitude chests each give 43 poise and weigh 23.6 and 23.2 "
                "respectively. Omen Armor gives the same poise for 23.1 weight. With the matching helm, "
                "gauntlets and greaves, the Omen set weighs 55 for 91 poise.",
                (
                    "er:protector:361100", "er:protector:5131100", "er:protector:970100",
                    "er:protector:970000", "er:protector:970200", "er:protector:970300",
                ),
            ),
            Chapter(
                "再减一点，换莱恩尼尔", "Saving More Weight with Lionel’s Set",
                "从忌讳换成莱恩尼尔全套，重量降到 50.5，强韧度合计 86。想再省 1 点重量，可以把莱恩尼尔铠甲换成轻装，"
                "胸甲的强韧度从 40 降到 38。",
                "Switching from Omen to Lionel’s set brings the total to 50.5 weight and 86 poise. "
                "The altered version of Lionel’s Armor saves another 1 weight at the cost of 2 poise, "
                "dropping from 40 to 38 on the chest.",
                (
                    "er:protector:640000", "er:protector:640100", "er:protector:640200",
                    "er:protector:640300", "er:protector:641100",
                ),
            ),
            Chapter(
                "同重的大树守卫与老将", "Tree Sentinel and Veteran at the Same Weight",
                "两套都重 45，大树守卫的强韧度合计 82，老将为 80，差在胸甲和腿甲各 1 点。"
                "两款轻装胸甲都是 35 强韧度。想再减重选老将，重 17.2，大树守卫轻装重 18.1。",
                "Both sets weigh 45. Tree Sentinel gives 82 poise and Veteran’s gives 80, with a one-point "
                "difference on the chest and another on the legs. Both altered chests give 35 poise. "
                "Veteran’s weighs 17.2 against 18.1 for Tree Sentinel.",
                (
                    "er:protector:270000", "er:protector:270100", "er:protector:270200", "er:protector:270300",
                    "er:protector:780000", "er:protector:780100", "er:protector:780200", "er:protector:780300",
                    "er:protector:271100", "er:protector:781100",
                ),
            ),
            Chapter(
                "只换臂甲，保留 10 点强韧度", "Keep 10 Poise on Your Hands",
                "钢铁套装重 43.8，四件共 77 强韧度。只把大山羊臂甲换成钢铁臂甲，重量就能从 8.8 降到 6.1，"
                "强韧度仍为 10。需要防雷时要留意，臂甲的雷减伤率也从 3.7 降到 1.7。",
                "The Steel set weighs 43.8 for 77 poise. Replacing Bull-Goat Gauntlets with Steel Gauntlets "
                "cuts the weight on your hands from 8.8 to 6.1 and keeps 10 poise. Against lightning, "
                "consider the drop in lightning damage negation from 3.7 to 1.7.",
                ("er:protector:5370200", "er:protector:5370000", "er:protector:5370100", "er:protector:5370300"),
            ),
            Chapter(
                "把重量留给胸甲", "Spend More of Your Load on the Chest",
                "盖乌斯套装重 44.3，共 75 强韧度。胸甲以 20.1 重量提供 38 强韧度，腿甲以 8.9 重量提供 17。"
                "想保留大山羊铠甲又背不动全套，单把大山羊腿甲换成盖乌斯腿甲能省 7.5 重量，少 11 强韧度。",
                "Gaius’s set weighs 44.3 for 75 poise. The chest weighs 20.1 for 38 poise and the greaves "
                "weigh 8.9 for 17. To keep the Bull-Goat chest, swap only its matching greaves for Gaius’s. "
                "You save 7.5 weight and give up 11 poise.",
                ("er:protector:3010100", "er:protector:3010300", "er:protector:3010000", "er:protector:3010200"),
            ),
            Chapter(
                "穿重甲后翻滚吃力怎么办", "Making Room for Heavy Armor",
                "大山羊护符提高强韧度，装备重量上限要靠其他手段补。想保留整套重甲可换大壶众武护符。只打算临时穿上，可在赐福把羽毛结晶露滴调入灵药减重，另一格留给提高强韧度的铅化硬露滴。",
                "Bull-Goat’s Talisman raises poise. For more equip load, try Great-Jar’s Arsenal. To "
                "wear a heavy set temporarily, mix Winged Crystal Tear for lighter gear and Leaden "
                "Hardtear for poise in the two Physick slots at a grace.",
                ("er:accessory:1032", "er:goods:11012", "er:goods:9115"),
            ),
            Chapter(
                "进场前喝灵药，还是用床帘恩泽", "Physick or Baldachin’s Blessing",
                "铅化硬露滴调入灵药后能暂时提升强韧度。想把灵药留给别的效果，可以消耗专注值使用床帘恩泽。"
                "透光床帘恩泽的提升持续得更久。",
                "Mix the Leaden Hardtear into your Physick for a temporary poise boost. To save your "
                "Physick slots for other effects, spend FP on Baldachin’s Blessing. Radiant Baldachin’s "
                "Blessing lasts longer than the regular version.",
                ("er:goods:11018", "er:goods:250", "er:goods:3360", "er:goods:3361"),
            ),
            Chapter(
                "站稳时用忍耐，慎用铁壶香药", "Endure and the Cost of Ironjar Aromatic",
                "巨星锤和黑铁大锤自带忍耐，可瞬间提高强韧度，生效时也能减轻伤害。铁壶香药还能提高抵抗力，"
                "但会让行动变慢、雷电更难抵御。需要频繁追击或躲雷时，优先用忍耐。",
                "Great Stars and the Black Steel Greathammer start with Endure, which raises poise and "
                "reduces incoming damage briefly. Ironjar Aromatic also raises resistances but slows you "
                "down and makes you more vulnerable to lightning. Favor Endure when you need to chase or dodge.",
                ("er:weapon:12180000", "er:weapon:12520000", "er:gem:70000", "er:skill:700", "er:goods:3520"),
            ),
            Chapter(
                "铁壶香药怎么调", "Making Ironjar Aromatic",
                "备好工具皮袋和调香瓶，按调香师的制作笔记【３】，用 2 朵亚塔斯花、1 份洞窟苔藓的花苞和 3 片活壶碎片调一瓶。使用时还会消耗专注值，准备紧接着放战技时记得留出余量。",
                "With a Crafting Kit and Perfume Bottle, follow Perfumer’s Cookbook [3]. Mix two Altus "
                "Blooms, one Budding Cave Moss and three Living Jar Shards per bottle. Using the aromatic "
                "costs FP. Leave some for your next skill.",
                (
                    "er:goods:8500", "er:goods:9510", "er:goods:9386", "er:goods:20681",
                    "er:goods:20841", "er:goods:15410",
                ),
            ),
            Chapter(
                "把忍耐装到轻武器上", "Taking Endure to a Lighter Weapon",
                "只想短暂站稳，不必一直带着大锤。搏击手套重 1.5，需力气、灵巧各 8，拿到就有忍耐。已有匕首时，可购买忍耐战灰，在赐福用砥石小刀替换碎步。要在两件武器上都装战灰，可用失力战灰找修古复制。",
                "For brief poise without a greathammer, Caestus weighs 1.5, needs 8 Strength and Dexterity "
                "and starts with Endure. On Dagger, use the Whetstone Knife at a grace to replace Quickstep "
                "with Endure. Hewg can duplicate an Ash with Lost Ashes of War for a second weapon.",
                (
                    "er:weapon:21000000", "er:weapon:1000000", "er:skill:800",
                    "er:goods:8590", "er:goods:10070", "er:npc:121300",
                ),
            ),
            Chapter(
                "箭步接重攻击，或用剑骸大剑立誓", "Stamp Follow-Ups and Oath of Vengeance",
                "混种大剑自带箭步（上砍），压低身形时瞬间提高强韧度，再接重攻击向上砍。想横扫就换箭步（回旋斩）。"
                "剑骸大剑需 40 力气、14 灵巧，复仇誓言固定。立誓后所有能力值会暂时提高，额外强韧度只在立誓瞬间生效。",
                "The Bastard Sword starts with Stamp (Upward Cut). Brace for a momentary poise boost, then use "
                "a heavy attack to slash upwards. Switch to Stamp (Sweep) for a wide swing. The Grafted "
                "Blade Greatsword needs 40 Strength and 14 Dexterity. Its fixed Oath of Vengeance raises "
                "all attributes temporarily and grants poise "
                "at the instant of the oath.",
                (
                    "er:weapon:3000000", "er:skill:106", "er:gem:10600", "er:skill:107",
                    "er:gem:10700", "er:weapon:4100000", "er:skill:1042",
                ),
            ),
        ),
    ),
    Collection(
        "stamina", "精力恢复与减耗", "Stamina Recovery and Cost",
        "停手后回得慢就换龟护符，一轮连击没打完就空槽可换绿琥珀链坠。举盾时总被打破防御，还要看防御强度。",
        "Try a turtle talisman for slow recovery, a Viridian Amber Medallion for longer combos, or "
        "more guard boost if repeated blocks leave you open.",
        (
            Chapter(
                "两轮攻势之间加快恢复", "Recover Between Attacks",
                "双首龟护符重 1，提升精力恢复速度的效果比绿龟护符更强。想把重量压得更低，原版绿龟护符重 0.7。"
                "常在一轮进攻后等精力回满，优先考虑这两款。",
                "The Two-Headed Turtle Talisman weighs 1 and speeds up stamina recovery more than the "
                "Green Turtle Talisman. The base game’s Green Turtle weighs just 0.7 if you need the "
                "lighter option. Both help when you spend time waiting between combos.",
                ("er:accessory:7030", "er:accessory:1150"),
            ),
            Chapter(
                "大乌龟壳回精力，黄铜盾挡物理", "Great Turtle Shell or Brass Shield",
                "大乌龟壳重 5.5，需 14 力气，能加快精力恢复，还自带铁壁盾防。标准＋０时物理减伤率为 94，防御强度为 54。"
                "黄铜盾重 7，需 16 力气，两项分别为 100 和 61，适合连续挡物理攻击。",
                "The Great Turtle Shell weighs 5.5, needs 14 Strength, speeds recovery and comes with "
                "Barricade Shield. Its physical damage negation and guard boost are 94 and 54 on Standard "
                "at +0. The Brass Shield weighs 7, needs 16 Strength and gives 100 and 61 for repeated blocks.",
                ("er:weapon:31140000", "er:skill:301", "er:gem:30100", "er:weapon:31130000"),
            ),
            Chapter(
                "把护符栏留给别的用途", "Free Up a Talisman Slot with Turtle Neck Meat",
                "两种腌肉都用 1 份龟颈肉块。流浪战士的制作笔记【３】配 3 颗罗亚果实、1 份赫帕草。"
                "集物虫的制作笔记【６】配 3 颗拉答果实、蝎子肝和玉露各 1 份，做出的腌制老龟颈肉能让精力恢复得更快。",
                "Start with one Turtle Neck Meat. Nomadic Warrior’s Cookbook [3] adds three Rowa Fruit and "
                "one Herba. For faster recovery, use Forager Brood Cookbook [6] with three Rada Fruit, "
                "one Scorpion Liver and one Dewgem to make Well-Pickled Turtle Neck.",
                (
                    "er:goods:1100", "er:goods:9301", "er:goods:15090", "er:goods:20720", "er:goods:20690",
                    "er:goods:2001170", "er:goods:2009301", "er:goods:2020001", "er:goods:2015030",
                    "er:goods:2020005",
                ),
            ),
            Chapter(
                "用夸耀咆哮兼顾攻防", "Braggart’s Roar for Attack, Defense and Recovery",
                "斗技锤和腐败斗技锤都自带夸耀咆哮，能提高精力恢复速度、攻击力和防御力。两把锤都需 26 力气、8 灵巧，"
                "后者标准＋０时还有 65 猩红腐败累积。若想保留自己惯用的武器，先看能否装同名战灰。",
                "Both Battle Hammers start with Braggart’s Roar for faster recovery and better attack and "
                "defense. Both need 26 Strength and 8 Dexterity. The Rotten Battle Hammer also has 65 rot "
                "buildup on Standard at +0. Check compatibility before fitting the Ash to another weapon.",
                ("er:weapon:12020000", "er:weapon:12210000", "er:gem:65400", "er:skill:654"),
            ),
            Chapter(
                "短剑能装夸耀咆哮，匕首不能", "Short Sword Can Take Braggart’s Roar, Dagger Cannot",
                "名叫「短剑」的武器属于直剑，在赐福可用砥石小刀把踢击换成夸耀咆哮。匕首、细剑和软鞭不能换这招。用这些武器又想加快精力恢复，可以保留原战技，改吃腌制龟颈肉或戴龟护符。",
                "Short Sword is a straight sword. Use the Whetstone Knife at a grace to replace Kick with "
                "Braggart’s Roar. Dagger, Rapier and Whip cannot take this Ash. Keep their skills and "
                "use Pickled Turtle Neck or a turtle talisman for stamina recovery.",
                (
                    "er:weapon:2010000", "er:skill:503", "er:goods:8590", "er:weapon:1000000",
                    "er:weapon:5020000", "er:weapon:20000000",
                ),
            ),
            Chapter(
                "一轮打不完，换绿琥珀链坠", "Raise the Stamina Ceiling",
                "绿琥珀链坠提高精力上限。普通版、＋１、＋２都重 0.3，提升幅度逐级增加。"
                "幽影之地的＋３提升最多，重 0.6，可在驱暗地下墓地找。",
                "Viridian Amber Medallions raise maximum stamina. The base, +1 and +2 versions each weigh "
                "0.3 and give progressively larger boosts. The +3 version weighs 0.6 and offers the largest "
                "increase. Look for it in Darklight Catacombs.",
                ("er:accessory:1020", "er:accessory:1021", "er:accessory:1022", "er:accessory:7020", "er:place:40020"),
            ),
            Chapter(
                "还要留出穿甲的余量", "Leave Room for Armor",
                "想一次提高精力、血量和装备重量上限，可从黄金树的恩惠、＋１和＋２中选。"
                "不想占护符栏，火焰骑士头盔也能小幅提高这三项。用卢恩弯弧激活已装备的拉塔恩大卢恩，则能同时提高血量、专注值和精力上限。",
                "Each version of Erdtree’s Favor raises maximum stamina, HP and equip load. The Fire Knight "
                "Helm gives a smaller boost to those three without using a talisman slot. For HP, FP and "
                "stamina instead, equip Radahn’s Great Rune and activate it with a Rune Arc.",
                (
                    "er:accessory:1040", "er:accessory:1041", "er:accessory:1042", "er:protector:5180000",
                    "er:goods:192", "er:goods:190",
                ),
            ),
            Chapter(
                "临时提高上限、加快恢复或免去消耗", "Capacity, Recovery or Zero Cost",
                "在赐福调配灵药时可选两种露滴。漫绿结晶露滴提高精力上限，涌绿结晶露滴加快恢复。"
                "想集中打一轮长连击，换上绿秘密露滴，短时间内所有精力消耗都会归零。",
                "Mix two tears at a site of grace. The Greenspill Crystal Tear raises maximum stamina and "
                "the Greenburst Crystal Tear speeds recovery. For one long burst of attacks, consider the "
                "Viridian Hidden Tear, which briefly eliminates all stamina costs.",
                ("er:goods:11001", "er:goods:11010", "er:goods:2011000", "er:goods:250", "er:goods:9115"),
            ),
            Chapter(
                "持续进攻也要给翻滚留精力", "Leave Stamina for a Roll",
                "拉纳舞蹈剑的无尽之舞可以持续发动，融泥大柴刀的回旋断首可以反复追击，都能打到精力耗尽。"
                "翻滚和后跃也会消耗精力，及时收招才能闪避。想临时提高攻击力和精力上限，可用狂热香药，但会受到更多伤害。",
                "Keep dancing with the Dancing Blade of Ranah or repeat Spinning Guillotine with the "
                "Putrescence Cleaver while stamina lasts. Stop early enough to roll or backstep. Bloodboil "
                "Aromatic temporarily raises attack power and maximum stamina but increases damage taken.",
                (
                    "er:weapon:7520000", "er:skill:5090", "er:weapon:8500000", "er:skill:5080",
                    "er:goods:9138", "er:goods:3550",
                ),
            ),
            Chapter(
                "狂热香药的配方和代价", "Making Bloodboil Aromatic",
                "有工具皮袋和调香瓶后，按调香师的制作笔记【２】备 2 朵亚塔斯花、1 份洞窟苔藓的花苞、1 份章鱼卵和 1 片亚缇莉亚叶。使用时消耗专注值。若只想多几分精力，又不想增加受到的伤害，可改用漫绿结晶露滴。",
                "With a Crafting Kit and Perfume Bottle, follow Perfumer’s Cookbook [2]. Use two Altus "
                "Blooms, one Budding Cave Moss, one Land Octopus Ovary and one Arteria Leaf. It costs FP "
                "to use. Greenspill Crystal Tear adds stamina without the damage penalty.",
                (
                    "er:goods:8500", "er:goods:9510", "er:goods:9385", "er:goods:20681",
                    "er:goods:20841", "er:goods:15140", "er:goods:20691",
                ),
            ),
            Chapter(
                "挡几下就失去平衡", "When Repeated Blocks Break Your Guard",
                "防御会消耗精力，耗尽就会失去平衡。大盾护符能提高防御强度，坚盾油脂可涂在左手盾牌上，"
                "暂时提高防御强度与各项减伤率。若精力还有余量，却挡不住属性伤害，可换珍珠盾护符提高非物理减伤率。",
                "Blocking costs stamina and running out breaks your guard. The Greatshield Talisman raises "
                "guard boost. Apply Shield Grease to a left-hand shield for temporary guard boost and damage "
                "negation. If elemental damage leaks through with stamina to spare, try the Pearl Shield Talisman.",
                ("er:accessory:4100", "er:goods:1690", "er:accessory:8090", "er:goods:9112"),
            ),
            Chapter(
                "不换盾上战技，先备坚盾油脂", "Making Shield Grease to Keep a Shield Skill",
                "想保留原战技又临时增强防御，可给能涂油的左手盾用坚盾油脂。辉石工匠的制作笔记【４】收录配方，做一份用根脂、银色泪滴空壳、结晶木芽各一份。若想靠战技强化盾牌，再考虑铁壁盾防。",
                "For temporary guard boost without changing a skill, apply Shield Grease to a compatible "
                "left-hand shield. Glintstone Craftsman’s Cookbook [4] calls for one Root Resin, one "
                "Silver Tear Husk and one Crystal Bud. Barricade Shield takes the skill slot instead.",
                ("er:goods:9340", "er:goods:20775", "er:goods:20825", "er:goods:20750"),
            ),
            Chapter(
                "三面大盾的防御强度", "Guard Boost on Three Greatshields",
                "标准＋０时，黄金大盾重 17，需 34 力气，防御强度为 72。指纹石盾重 29，需 48 力气，防御强度为 77。"
                "力气达到 49 时还可选铜绿大盾，重 28，防御强度为 82。",
                "On Standard at +0, the Golden Greatshield weighs 17 and needs 34 Strength for 72 guard "
                "boost. The Fingerprint Stone Shield weighs 29 and needs 48 Strength for 77. At 49 Strength "
                "you can use the Verdigris Greatshield, which weighs 28 and gives 82 guard boost.",
                ("er:weapon:32260000", "er:weapon:32130000", "er:weapon:32520000"),
            ),
            Chapter(
                "哪些盾能换铁壁盾防", "Which Shields Can Take Barricade Shield?",
                "黄铜盾和黄金大盾原本都是无战技，指纹石盾自带盾牌冲击。三面盾都能改装铁壁盾防，遇到强攻时主动发动。想持盾使用右手战技，可给指纹石盾换无战技。铜绿大盾的穆尔的突击固定，不能照这样换。",
                "Brass Shield and Golden Greatshield start with No Skill. Fingerprint Stone Shield starts "
                "with Shield Bash. All three can take Barricade Shield. To use the right-hand skill with "
                "Fingerprint Stone Shield, fit No Skill. Verdigris Greatshield keeps Moore’s Charge.",
                ("er:skill:10", "er:gem:30900", "er:skill:300", "er:skill:5230"),
            ),
            Chapter(
                "看准来招再举盾", "Time the Block for a Stronger Counter",
                "反弹硬露滴只在刚摆出防御架式的瞬间提高减伤率和防御强度。等攻击快要命中再举盾，"
                "抓准时机防住后立刻接重攻击，还能打出更强的防御反击。",
                "The Deflecting Hardtear improves damage negation and guard boost at the instant you raise "
                "your guard. Block just as the blow lands, then follow immediately with a heavy attack for "
                "a stronger guard counter.",
                ("er:goods:2011070", "er:goods:9106"),
            ),
            Chapter(
                "换头罩后精力变少了", "Check Your Headgear for Stamina Penalties",
                "卡勒罗斯辉石头罩加智力，魔女辉石头罩加智力和感应，魔法教授大帽子加集中力，代价都是降低精力。"
                "双贤辉石头罩大幅提高智力，同时降低血量和精力。换装后少打一击时，先看头罩的取舍。",
                "Karolos raises Intelligence, the Witch’s crown raises Intelligence and Arcane, and the "
                "Preceptor’s Big Hat raises Focus. All three lower stamina. The Twinsage crown grants a "
                "larger Intelligence boost but lowers both HP and stamina.",
                ("er:protector:833000", "er:protector:834000", "er:protector:910000", "er:protector:830000"),
            ),
            Chapter(
                "让持盾的对手更快耗尽精力", "Wear Down an Opponent’s Guard",
                "大槌护符在你攻击防御中的敌人时，让对方消耗更多精力。想拖慢对手恢复，可用畸齿软鞭的专用战技痛击。"
                "这把鞭子重 3，需 10 力气、24 灵巧。",
                "The Hammer Talisman drains more of an opponent’s stamina when you hit their guard. To "
                "slow their recovery, try Painful Strike on the Tooth Whip. It weighs 3 and needs "
                "10 Strength and 24 Dexterity.",
                ("er:accessory:2070", "er:weapon:20500000", "er:skill:5420"),
            ),
        ),
    ),
)
