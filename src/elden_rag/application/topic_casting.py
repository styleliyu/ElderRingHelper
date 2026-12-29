"""Reading paths for night and magma sorceries and Golden Order incantations."""

from .topic_collection_model import Chapter, Collection


CASTING: tuple[Collection, ...] = (
    Collection(
        "night-sorceries", "黑夜魔法与隐身", "Night Sorceries and Concealment",
        "黑夜彗星可蓄力，也能边走边连发。奇袭魔砾从背后出手，化为无形让人和坐骑更难被发现，刺客步法则能消去脚步声。",
        "Charge Night Comet or cast Ambush Shard to hit from behind. Unseen Form makes both rider and mount harder "
        "to see, while Assassin's Approach silences footsteps.",
        (
            Chapter(
                "黑夜彗星、黑夜魔砾与背后奇袭", "Night Comet, Night Shard and Ambush Shard",
                "智力 18 的黑夜魔砾能接在其他动作后，消耗 7 点专注值。智力 23 可用奇袭魔砾从背后连打，38 可用黑夜彗星蓄力远射。奇袭魔砾可在玛莉卡第四教堂附近找。",
                "Night Shard makes a quick follow-up for 7 FP at 18 Intelligence. At 23, Ambush Shard from near "
                "the Fourth Church of Marika strikes from behind. Night Comet needs 38, allows repeated casts on "
                "the move and gains power when charged.",
                ("er:goods:4620", "er:goods:4610", "er:goods:4600", "er:place:611000"),
            ),
            Chapter(
                "丧失杖与辉石杖的装备要求", "Staff of Loss or Glintstone Staff",
                "瑟利亚镇楼梯下方一带的丧失杖偏重隐形魔法，要求力气 6、灵巧 12、智力 14。若智力只有 12，力气到 6 就能拿普通辉石杖施展无形刀刃。",
                "Look near Sellia Under-Stair for the Staff of Loss, which favors invisibility sorceries and "
                "requires 6 Strength, 12 Dexterity and 14 Intelligence. To try Unseen Blade at 12 Intelligence, a "
                "Glintstone Staff needs just 6 Strength and 10 Intelligence.",
                ("er:weapon:33280000", "er:place:640017", "er:weapon:33000000", "er:skill:10"),
            ),
            Chapter(
                "格威的破屋与瑟利亚封印", "Gowry's Shack and the Seals of Sellia",
                "在格威的破屋接下寻找纯净金针的请求，去艾奥尼亚沼泽找老将欧尼尔。格威给的「瑟利亚镇的秘密」提示你点亮高塔上的三座烛台，解开镇里的封印。",
                "Visit Gowry's Shack for the request to recover the Unalloyed Gold Needle, then look for Commander "
                "O'Neil in the Swamp of Aeonia. Gowry's note, Sellia's Secret, points to the three braziers on the "
                "towers that break the seals.",
                (
                    "er:goods:8978", "er:npc:134900", "er:place:6400601", "er:goods:8196", "er:npc:903050600",
                    "er:place:64002", "er:place:6403300",
                ),
            ),
            Chapter(
                "格威出售的魔法", "Gowry's Shop after Helping Millicent",
                "把修好的针带给腐败病教堂的米莉森，等她去过破屋再找格威。他出售辉石流星、黑夜魔砾和黑夜女巫烟雾，日后拿到格威的铃珠可交给孪生老妪。",
                "Give the repaired needle to Millicent at the Church of the Plague. After her visit to the shack, "
                "Gowry sells Glintstone Stars, Night Shard and Night Maiden's Mist. If you later find his Bell "
                "Bearing, take it to the Twin Maiden Husks.",
                ("er:goods:4040", "er:npc:134800", "er:place:640018", "er:goods:8944", "er:npc:160000"),
            ),
            Chapter(
                "黑夜女巫烟雾与亘古黑暗", "Damaging Mist and Spell Diversion",
                "格威卖的黑夜魔砾要 4000 卢恩，黑夜女巫烟雾要 5000。银雾要智力 14，施法者碰到也会受伤。艾奥尼亚中心地附近的亘古黑暗要智力 35，能吸引魔法和祷告。",
                "Gowry charges 4,000 runes for Night Shard and 5,000 for Night Maiden's Mist, a sorcery at 14 "
                "Intelligence that can hurt its caster. Look near the Heart of Aeonia for Eternal Darkness, which "
                "draws in sorceries and incantations at 35 Intelligence.",
                ("er:goods:6500", "er:goods:4650", "er:place:640007"),
            ),
            Chapter(
                "无形刀刃与化为无形", "Concealing a Weapon or a Mounted Rider",
                "无形刀刃要智力 12，能藏起右手武器。化为无形要智力 16，让自己和坐骑更难被发现。两道都能边走边用，海市蜃楼的谜题指向同名魔法师塔。",
                "Unseen Blade hides your right-hand weapon at 12 Intelligence. At 16, Unseen Form makes you and "
                "your mount harder to spot. Both can be cast while walking. The Mirage Riddle points to Mirage "
                "Rise.",
                ("er:goods:4660", "er:goods:4670", "er:goods:8660", "er:place:6301700"),
            ),
            Chapter(
                "米丽安的消失与现身方向", "Reappearing after Miriam's Vanishing",
                "「大祭司」尤弥尔在幽影之地出售米丽安的消失，售价 10000 卢恩。智力 26 就能花 9 点专注值藏进辉石烟雾，还能控制现身的方向。",
                "Count Ymir, High Priest, sells Miriam's Vanishing for 10,000 runes in the Realm of Shadow. At 26 "
                "Intelligence, spend 9 FP to vanish in glintstone mist and choose whether to reappear ahead, "
                "behind or to either side.",
                ("er:goods:2004300", "er:npc:142000", "er:place:690006"),
            ),
            Chapter(
                "刺客步法消音，黑暗藏身", "Quiet Steps and Cover from the Assassin's Prayerbook",
                "把大赐福附近的刺客祷告书交给结缘牧师米利耶，两道祷告都能蹲着施展。刺客步法要信仰 10，能消去脚步声、减轻落下损伤。黑暗要信仰 18，用暗幕遮住身影。",
                "Look near the Table of Lost Grace for the Assassin's Prayerbook and take it to Miriel, Pastor of "
                "Vows. Cast either prayer from a crouch with a seal. Assassin's Approach silences steps and "
                "softens falls at 10 Faith, while Darkness conceals you at 18.",
                (
                    "er:goods:8859", "er:place:111000", "er:npc:133000", "er:place:620039", "er:goods:6510",
                    "er:goods:6530", "er:weapon:34000000",
                ),
            ),
            Chapter(
                "潜行时怎样换用魔法和祷告", "Switching Spells While Sneaking",
                "在赐福记忆法术。用辉石杖施展化为无形，换指头圣印记施展刺客步法。后者要力气 4、信仰 10。若想用一根杖兼顾两类法术，无上远方杖要力气 7、智力和信仰各 25。",
                "Memorize spells at a site of grace. Cast Unseen Form with a staff and Assassin's Approach "
                "with the Finger Seal at 4 Strength and 10 Faith. The Staff of the Great Beyond casts both "
                "at 7 Strength, 25 Intelligence and 25 Faith.",
                ("er:goods:9101", "er:weapon:33510000"),
            ),
            Chapter(
                "给潜行祷告留出专注值", "FP for Stealth Incantations",
                "刺客步法消耗 15 点专注值，黑暗消耗 24 点。祷告粪金龟能省下部分消耗，但会增加承伤。想在潜行途中慢慢恢复专注值，可换上恩惠蓝露滴护符。",
                "Assassin's Approach costs 15 FP and Darkness costs 24. The Incantation Scarab saves FP at "
                "the cost of taking more damage. The Blessed Blue Dew Talisman gradually restores FP while "
                "you sneak.",
                ("er:protector:1901000", "er:accessory:8000"),
            ),
            Chapter(
                "蹲着施展毒雾和蝇群", "Casting Poison Mist and Swarm of Flies While Crouched",
                "毒雾祷告要信仰 12，蝇群要信仰 11、感应 16，两道都能蹲着施展，后者还能累积出血。毒雾战灰则要挥动武器，出招后毒会在兵器上停留片刻。",
                "Poison Mist takes 12 Faith and Swarm of Flies takes 11 Faith and 16 Arcane. Both can be cast "
                "while crouching, and the flies build up blood loss. The Poisonous Mist skill swings a weapon and "
                "leaves it coated in poison for a while.",
                ("er:goods:7220", "er:goods:7210", "er:gem:22800", "er:skill:228"),
            ),
            Chapter(
                "隐身面纱与消音装备", "Concealing Veil and Quiet Gear",
                "贤者的洞窟一带可找隐身面纱，远离敌人再蹲下就能隐藏身形。克雷普的小瓶子能消去自身声响，黑刀铠甲的普通款能减轻脚步声。",
                "Look around Sage's Cave for the Concealing Veil and crouch at a distance to hide. Crepus's Vial "
                "silences the wearer, while the standard Black Knife Armor muffles footsteps. Check that detail "
                "before choosing the altered armor.",
                (
                    "er:accessory:6010", "er:place:31190", "er:goods:9103", "er:accessory:6000",
                    "er:protector:180100", "er:protector:181100",
                ),
            ),
            Chapter(
                "用柔软棉花减轻落地声", "Making Soft Cotton for Quiet Landings",
                "柔软棉花同时减轻落下损伤、落地声和脚步声。备好工具皮袋，按流浪战士的制作笔记【７】用 3 颗罗亚果实和 1 只火星蝶做一份。",
                "Soft Cotton reduces fall damage, landing noise and footsteps. With the Crafting Kit and Nomadic "
                "Warrior's Cookbook [7], combine 3 Rowa Fruit with 1 Smoldering Butterfly for one use.",
                ("er:goods:2100", "er:goods:8500", "er:goods:9305", "er:goods:20720", "er:goods:20802"),
            ),
            Chapter(
                "拟态成物件或伪装成其他玩家", "Mimicry, Trick-Mirrors and Revealing Disguises",
                "城墙塔附近的拟态面纱能花专注值把自己变成物件，回归性原理能破除拟态。联机时想换外观，勾指伪装镜让你看起来像主人，主人伪装镜则让你看起来像协助者。",
                "Mimic's Veil near Rampart Tower spends FP to disguise you as an object. Law of Regression dispels "
                "mimicry. In multiplayer, the Furled Finger's Trick-Mirror makes you look like the host and the "
                "Host's Trick-Mirror makes you look like a cooperator.",
                ("er:goods:3040", "er:place:100005", "er:goods:6730", "er:accessory:6080", "er:accessory:6090"),
            ),
            Chapter(
                "哨兵火把破隐，喟叹头颅藏身", "A Torch to Reveal and a Visage to Hide",
                "遁世商人的哨兵火把能照出用面纱藏身的刺客。幽影之地的喟叹监牢附近有喟叹头颅，发动幸福遮眼能暂时让人难以看清你。",
                "A Hermit Merchant sells the Sentry's Torch, which reveals assassins hidden by a veil. The "
                "Lamenting Visage near Lamenter's Gaol in the Realm of Shadow does the opposite. Its Blindfold of "
                "Happiness skill briefly makes you hard to see.",
                (
                    "er:weapon:24070000", "er:skill:117", "er:npc:180109", "er:goods:8705", "er:npc:902100300",
                    "er:weapon:24510000", "er:skill:5460", "er:place:41020",
                ),
            ),
            Chapter(
                "用暗杀办法隐身消音", "Assassin's Gambit for Sight and Sound",
                "暗杀办法以自伤为代价，让身影难以辨认并消去脚步声。贝纳尔这枚战灰售价 6500 卢恩，用砥石小刀可以把短剑自带的踢击换成它。",
                "Assassin's Gambit costs some HP to obscure your outline and silence your steps. Bernahl's Ash of "
                "War costs 6,500 runes. Use the Whetstone Knife to replace Kick on a Short Sword with it.",
                (
                    "er:gem:60200", "er:skill:602", "er:weapon:2010000", "er:skill:503", "er:goods:8590",
                    "er:gem:50300", "er:npc:132600", "er:npc:160900",
                ),
            ),
            Chapter(
                "猎犬步法和潜雾猛禽", "A Vanishing Step or a Leap on Contact",
                "猎犬弯爪自带猎犬步法，锁定目标后能绕着它闪身移动。学院正门口附近的潜雾猛禽会先压低身形，受攻击时才向上跃起。",
                "Bloodhound Claws come with Bloodhound's Step, a brief disappearance that lets you circle a locked "
                "target. Raptor of the Mists, found near the Main Academy Gate, drops you low and launches you "
                "upward if an attack connects.",
                (
                    "er:weapon:22020000", "er:skill:801", "er:gem:80100", "er:gem:80200", "er:skill:802",
                    "er:place:620005",
                ),
            ),
            Chapter(
                "诱敌幻影与白影诱惑的时机", "Shadow Bait and White Shadow's Lure in Combat",
                "信仰 13 能施展诱敌幻影，在战斗中引开人形敌人，线索在地底大道旁。白影诱惑适合交战前引开人形敌人，对亚人则开战后也有效。",
                "Shadow Bait needs 13 Faith and draws attacks from human foes even in combat. Use the White "
                "Shadow's Lure skill before a fight to distract human enemies. Demi-humans can still take the bait "
                "mid-fight.",
                ("er:goods:6520", "er:place:350001", "er:gem:85000", "er:skill:850"),
            ),
            Chapter(
                "诱敌壶与引兽壶的用料", "Lures for Humans and Beasts",
                "诱敌壶用 1 份白金凝血和 5 片人骨碎片，适合引开还没开战的人形敌人。引兽壶换用 1 份野兽血液和 2 根粗大兽骨，交战中的野兽也会受诱，两种都要仪式壶和专注值。",
                "An Alluring Pot uses 1 Albinauric Bloodclot and 5 Human Bone Shards to lure human foes before "
                "combat. A Beastlure Pot uses 1 Beast Blood and 2 Hefty Beast Bones and works on beasts even "
                "during battle. Both require a Ritual Pot and FP.",
                (
                    "er:goods:390", "er:goods:9312", "er:goods:15420", "er:goods:15100", "er:goods:391",
                    "er:goods:9383", "er:goods:15030", "er:goods:15341", "er:goods:9501",
                ),
            ),
            Chapter(
                "夜与火之剑的轻重攻击", "Two Follow-Ups for the Sword of Night and Flame",
                "夜与火之剑要求力气和灵巧各 12，智力和信仰各 24。摆出夜与火的架式后，轻攻击向前放出魔力，重攻击让火焰扫过前方，卡利亚徽章能减少战技的专注值消耗。",
                "The Sword of Night and Flame requires 12 Strength, 12 Dexterity, 24 Intelligence and 24 Faith. "
                "From its stance, a light attack fires magic ahead and a heavy attack sweeps fire ahead. The "
                "Carian Filigreed Crest reduces skill FP costs.",
                ("er:weapon:2140000", "er:skill:1019", "er:accessory:6020"),
            ),
            Chapter(
                "黑夜剑士的刀、爪与盾", "Blade, Claws and Shield of Night",
                "约兰的黑夜刀和安娜的黑夜爪都要灵巧 20，夜暗斩击能突破防御，爪能投掷。波尼监牢一带的黑夜盾要灵巧 15，刚挡下攻击就用黑夜式奉还，威力更高。",
                "In the Realm of Shadow, Jolán's Sword of Night and Anna's Claws of Night both need 20 Dexterity. "
                "Witching Hour Slash gets through a guard, while the claws can be thrown. The Shield of Night near "
                "Bonny Gaol needs 15 Dexterity and its skill gains power just after a block.",
                (
                    "er:weapon:9500000", "er:skill:5260", "er:npc:140900", "er:weapon:22500000", "er:skill:4030",
                    "er:npc:140904", "er:weapon:21550000", "er:skill:5440", "er:place:41010", "er:gem:403000",
                ),
            ),
            Chapter(
                "给约兰哪种覆眼膜", "Choosing an Iris for Jolán",
                "想拿黑夜刀，在尤弥尔支线末尾把黑暗覆眼膜交给约兰。交赐福覆眼膜则能得到她的骨灰，之后还能通过安娜的傀儡让两人一同出战。",
                "At the end of Ymir's quest, give Jolán the Iris of Occultation for the Sword of Night. The Iris "
                "of Grace gives you her ashes and opens the option of joining her with Anna's puppet for a paired "
                "summon.",
                ("er:goods:2002130", "er:goods:2002120", "er:goods:2219000", "er:goods:2220000"),
            ),
            Chapter(
                "智力装备与记忆空格", "Meeting Intelligence and Memory Requirements",
                "观星少女的传说和萨赞风帽能补智力，双贤辉石头罩大幅提高智力，但会降低血量和精力。无形刀刃和化为无形各占一格，记忆石和诺克史黛拉之月能增加记忆空格。",
                "Raise Intelligence with the Stargazer Heirloom or Salza's Hood. The Twinsage Glintstone Crown "
                "gives a larger boost at the cost of HP and stamina. Unseen Blade and Unseen Form take a slot "
                "each, so consider a Memory Stone or the Moon of Nokstella.",
                (
                    "er:accessory:1080", "er:protector:5184000", "er:protector:830000", "er:goods:10030",
                    "er:accessory:1140",
                ),
            ),
            Chapter(
                "黑夜彗星的蓄力与魔力增幅", "Charging Night Comet and Boosting Magic",
                "葛孚雷的肖像增强蓄力施法，魔法师球护符和魔法师块护符增强魔法。站在魔法之境的法阵内能提高威力，魔力对蝎则以减伤率换取魔力攻击力。",
                "Godfrey Icon rewards charging Night Comet. The two Graven talismans boost sorceries more broadly. "
                "Terra Magica needs you inside its sigil, while the Magic Scorpion Charm boosts magic attacks at "
                "the cost of damage negation.",
                (
                    "er:accessory:3090", "er:accessory:3000", "er:accessory:3001", "er:goods:4130",
                    "er:accessory:2000",
                ),
            ),
            Chapter(
                "缩短咏唱和节省专注值", "Casting Speed and FP Costs",
                "拉达冈的肖像和亲爱的星尘缩短咏唱，星尘会增加承伤。源辉石刀和辉石粪金龟能节省专注值，代价分别是降低血量上限和增加承伤。",
                "Radagon Icon and Beloved Stardust shorten casting time, but Stardust increases damage taken. For "
                "repeated casts, Primal Glintstone Blade trades maximum HP for lower FP costs, while the "
                "Glintstone Scarab trades defense.",
                ("er:accessory:3070", "er:accessory:8190", "er:accessory:3080", "er:protector:1902000"),
            ),
            Chapter(
                "灵药里的智力、魔力和专注值", "Physick for Intelligence, Magic Attacks or FP",
                "智力瘤结晶露滴暂时补智力，带魔力破露滴增强魔力攻击。黑夜彗星每发要 21 点专注值，调入蓝秘密露滴后能短时间免除消耗。",
                "Mix in the Intelligence-knot Crystal Tear to meet a requirement, or the Magic-Shrouding Cracked "
                "Tear for stronger magic attacks. Night Comet normally costs 21 FP per cast. The Cerulean Hidden "
                "Tear briefly removes that cost.",
                ("er:goods:250", "er:goods:11023", "er:goods:11029", "er:goods:11025"),
            ),
            Chapter(
                "丧失杖的普通强化", "Upgrading the Staff of Loss",
                "丧失杖、辉石杖和指头圣印记用普通锻造石，每档提升三级。锻造石【８】能升到 +24，最后用古龙岩锻造石升到 +25。无上远方杖另用失色锻造石，最高 +10。",
                "The Staff of Loss, Glintstone Staff and Finger Seal use regular stones. The Staff of the Great "
                "Beyond takes somber stones to +10. For regular upgrades, each grade covers three levels. "
                "Smithing Stone [8] gets you to +24. An Ancient Dragon Smithing Stone finishes the job at +25.",
                (
                    "er:goods:10100", "er:goods:10101", "er:goods:10102", "er:goods:10103", "er:goods:10104",
                    "er:goods:10105", "er:goods:10106", "er:goods:10107", "er:goods:10140",
                ),
            ),
            Chapter(
                "黑夜刀与夜与火之剑的失色强化", "Somber Upgrades for the Weapons of Night",
                "黑夜刀、黑夜爪、黑夜盾和夜与火之剑的强化上限都是 +10。前九级按目标等级找同编号失色锻造石，最后一级用古龙岩失色锻造石。",
                "The Sword, Claws and Shield of Night and the Sword of Night and Flame all reach +10. Use the "
                "matching numbered Somber Smithing Stone through +9 and a Somber Ancient Dragon Smithing Stone for "
                "the last level.",
                (
                    "er:goods:10160", "er:goods:10161", "er:goods:10162", "er:goods:10163", "er:goods:10164",
                    "er:goods:10165", "er:goods:10166", "er:goods:10167", "er:goods:10200", "er:goods:10168",
                ),
            ),
        ),
    ),
    Collection(
        "magma-sorceries", "熔岩魔法与火山官邸", "Magma Sorceries and Volcano Manor",
        "熔岩球命中就炸，滚烫熔岩蓄力后炸得更晚。帮贝纳尔能学到格密尔之怒，替帕奇完成委托能拿到熔岩烛台鞭。",
        "Magma Shot bursts on impact, while Roiling Magma lets you delay the blast. Volcano Manor contracts lead "
        "to magma sorceries and a whip that leaves a pool of magma around you.",
        (
            Chapter(
                "命中就炸或延迟爆炸", "An Immediate or Delayed Blast",
                "熔岩球要智力 19、信仰 10，命中就炸，蓄力能增强威力。匠人的破屋附近有滚烫熔岩，要求智力 21、信仰 12，蓄力时爆炸更强也更晚。",
                "Magma Shot bursts on impact at 19 Intelligence and 10 Faith. Charging adds power. Look near the "
                "Craftsman's Shack for Roiling Magma, which requires 21 Intelligence and 12 Faith and rewards "
                "charging with a stronger, later blast.",
                ("er:goods:4800", "er:goods:4820", "er:place:631006"),
            ),
            Chapter(
                "向四周喷发或沿轨迹连爆", "Eruptions Around You or Along a Trail",
                "格密尔之怒要智力 28、信仰 15，蓄力能延长四周的熔岩喷发。拉卡德的怨魂沿飞行轨迹接连爆炸，要智力 40、信仰 18 和两个记忆空格。",
                "Gelmir's Fury erupts around you at 28 Intelligence and 15 Faith, with a longer eruption when "
                "charged. Rykard's Rancor leaves a trail of delayed blasts at 40 Intelligence and 18 Faith. It "
                "takes two slots, one more than the other three sorceries.",
                ("er:goods:4810", "er:goods:4830", "er:goods:10030"),
            ),
            Chapter(
                "格密尔辉石杖与无上远方杖", "A Magma Staff or One That Also Casts Incantations",
                "格密尔辉石杖强化熔岩魔法，要求力气 6、智力和信仰各 14。幽影之地的无上远方杖要力气 7、智力和信仰各 25，一根杖就能兼用魔法和祷告。",
                "The Gelmir Glintstone Staff boosts magma sorceries and requires 6 Strength, 14 Intelligence and "
                "14 Faith. At 7 Strength, 25 Intelligence and 25 Faith, the Staff of the Great Beyond from the "
                "Realm of Shadow can cast both sorceries and incantations.",
                ("er:weapon:33050000", "er:weapon:33510000", "er:goods:2002909", "er:skill:10"),
            ),
            Chapter(
                "信仰还不到 14 时怎么放熔岩球", "Casting Magma Shot Below 14 Faith",
                "智力 19、信仰 10 已能学用熔岩球。拿不起格密尔辉石杖时，力气 6、智力 10 的辉石杖就能施展。熔岩球和滚烫熔岩各占一格，想一起带上可用诺克史黛拉之月增加空格。",
                "Magma Shot needs 19 Intelligence and 10 Faith. Before you meet the Gelmir staff's Faith "
                "requirement, the Glintstone Staff works at 6 Strength and 10 Intelligence. Magma Shot and "
                "Roiling Magma take a slot each. Moon of Nokstella adds slots.",
                ("er:weapon:33000000", "er:accessory:1140", "er:goods:9101"),
            ),
            Chapter(
                "菈雅的项链与官邸邀请函", "Rya's Necklace and the Invitation",
                "从流氓手里取回菈雅的项链，交还给她就能拿到火山官邸的邀请函。到了亚坛高原再找到菈雅，可以请她带路进官邸。",
                "Recover Rya's Necklace from Blackguard and return it to Rya for the Volcano Manor Invitation. "
                "Find her again on Altus Plateau and she can take you to the manor.",
                ("er:goods:8136", "er:npc:133100", "er:npc:131300", "er:goods:8137", "er:place:16000"),
            ),
            Chapter(
                "塔妮丝的第一封信与熔岩球", "Tanith's First Contract and Magma Shot",
                "加入火山官邸，用客房钥匙进门取信。去宁姆格福击败信上点名的「古老骑士」伊修托邦，向塔妮丝复命可得熔岩球。",
                "Join Volcano Manor and use the Drawing-Room Key to reach the first letter. Defeat Old Knight "
                "Istvan in Limgrave and report back to Tanith for Magma Shot.",
                ("er:goods:8127", "er:goods:8134", "er:npc:130000", "er:npc:134500", "er:place:6108701"),
            ),
            Chapter(
                "莱利和尤诺的两份委托", "The Contracts for Rileigh and Juno",
                "击败莱利后向塔妮丝复命，能拿到自带二连斩的蛇骨刀。鲜红书信的目标是巨人山顶的尤诺·霍斯劳，报酬是打倒敌人后能回血的掠夺浮雕坠饰。",
                "The contract for Rileigh the Idle rewards you with the Serpentbone Blade and its Double Slash "
                "skill. The Red Letter names Juno Hoslow in the Mountaintops of the Giants. Report back for the "
                "Taker's Cameo, which restores HP on kills.",
                (
                    "er:weapon:9080000", "er:skill:112", "er:gem:11200", "er:npc:134600", "er:place:6308700",
                    "er:goods:8133", "er:npc:134700", "er:place:6508701", "er:accessory:5030",
                ),
            ),
            Chapter(
                "与贝纳尔联手取得格密尔之怒", "Helping Bernahl for Gelmir's Fury",
                "「给贝纳尔的信」指定了两名目标。在王城罗德尔与贝纳尔联手击败巴格莱姆和维赫勒，再回官邸向他领取格密尔之怒。",
                "The Letter to Bernahl names two targets on a single contract. Help him defeat Vargram the Raging "
                "Wolf and Errant Sorcerer Wilhelm in Leyndell, then return to Bernahl at the manor for Gelmir's "
                "Fury.",
                (
                    "er:goods:8173", "er:npc:132600", "er:npc:136000", "er:npc:138000", "er:place:110070",
                    "er:place:11000",
                ),
            ),
            Chapter(
                "帕奇的报酬与熔岩海", "Collecting the Magma Whip from Patches",
                "「给帕奇的信」指定了「大角」忒拉格斯，复命后记得再向帕奇讨报酬。熔岩烛台鞭要力气 8、灵巧 16、信仰 18，持续发动熔岩海就能挥鞭铺开熔岩。",
                "Take on Great Horned Tragoth for Patches, report back and ask him again for payment. The Magma "
                "Whip Candlestick needs 8 Strength, 16 Dexterity and 18 Faith. Hold Sea of Magma to keep swinging "
                "the whip and spreading magma around you.",
                (
                    "er:goods:8167", "er:npc:130900", "er:npc:134400", "er:place:392070", "er:weapon:20030000",
                    "er:skill:1006",
                ),
            ),
            Chapter(
                "蛇的羊膜与菈雅的选择", "Rya, the Serpent's Amnion and the Tonic",
                "把艾格蕾教堂附近的蛇的羊膜交给菈雅，可向塔妮丝取得遗忘秘药。想读泽菈雅丝的信，就留下秘药，等拉卡德倒下后再去找菈雅。",
                "Give Rya the Serpent's Amnion from near the Temple of Eiglay to pursue the Tonic of Forgetfulness "
                "with Tanith. For Zorayas's Letter, keep the tonic and return to Rya after defeating Rykard.",
                ("er:goods:8129", "er:place:160001", "er:goods:8128", "er:goods:8221"),
            ),
            Chapter(
                "狩猎大蛇和拉卡德的追忆", "Serpent-Hunter and Rykard's Remembrance",
                "在官邸找到大蛇狩猎矛，对上大蛇时战技会伸出光刃，再次发动能接第二次突刺。击败拉卡德后，拿亵渎君王的追忆向恩雅换拉卡德的怨魂或亵渎圣剑。",
                "Look for Serpent-Hunter at the manor. Against a great serpent, Great-Serpent Hunt extends a blade "
                "of light and allows a second thrust. Trade Rykard's remembrance with Enia for Rykard's Rancor or "
                "the Blasphemous Blade.",
                (
                    "er:goods:2953", "er:weapon:17030000", "er:skill:1188", "er:npc:904710001", "er:npc:110200",
                    "er:weapon:3140000", "er:skill:1014",
                ),
            ),
            Chapter(
                "贝纳尔的权杖和亵渎兽爪", "Bernahl's Scepter and the Blasphemous Claw",
                "在逐渐崩毁的法姆·亚兹拉击败入侵的贝纳尔，可得吞世权杖和亵渎兽爪。权杖能吸血，兽爪能拨开玛利喀斯的黑剑力量。",
                "Defeating the invading Bernahl in Crumbling Farum Azula yields the Devourer's Scepter and the "
                "Blasphemous Claw. The scepter drains HP, while the claw can deflect the power of Maliketh's Black "
                "Blade.",
                ("er:goods:2080", "er:place:13000", "er:weapon:12200000", "er:skill:1183"),
            ),
            Chapter(
                "掠夺火焰与打倒敌人回血", "Draining HP on a Hit or a Kill",
                "掠夺火焰向前夺取血量，吞世权杖从四周敌人身上吸血。想靠打倒敌人回血，可用蛇神弯刀，或在复原并装备拉卡德的大卢恩后使用卢恩弯弧。",
                "Taker's Flames drains HP in front of the Blasphemous Blade, while Devourer's Scepter draws from "
                "enemies around you. For HP on kills, try the Serpent-God's Curved Sword or use a Rune Arc with "
                "Rykard's restored Great Rune equipped.",
                ("er:weapon:7110000", "er:skill:103", "er:gem:10300", "er:goods:194", "er:goods:190"),
            ),
            Chapter(
                "熔岩刀与土龙鳞剑的追击", "Following Up with a Magma Blade or Scalesword",
                "熔岩刀要力气 9、灵巧 15、信仰 16，泼洒熔岩能在旋身斩之后追击。土龙鳞剑要力气 24、灵巧 15、信仰 18，用熔岩断首砸下后再出招可以拉近距离。",
                "Magma Blade requires 9 Strength, 15 Dexterity and 16 Faith and can follow up the spin of Magma "
                "Shower. Magma Wyrm's Scalesword needs 24 Strength, 15 Dexterity and 18 Faith. Repeat Magma "
                "Guillotine after the slam to close in.",
                ("er:weapon:7050000", "er:skill:1172", "er:weapon:8040000", "er:skill:1176"),
            ),
            Chapter(
                "熔岩火浆战灰适用的重兵器", "Fitting Eruption to a Heavy Weapon",
                "贝纳尔的熔岩火浆战灰卖 8000 卢恩。把武器砸向地面再拔起，熔岩就会喷出。大型、特大型的剑、斧、槌都可选，巨剑、巨斧和大棍棒都能装。",
                "Bernahl's Eruption costs 8,000 runes. Slam a weapon down and pull it free to send magma up. This "
                "Fire Ash of War fits large and colossal swords, axes and hammers, including the Greatsword, "
                "Greataxe and Large Club.",
                (
                    "er:gem:20700", "er:skill:207", "er:weapon:4000000", "er:weapon:15000000",
                    "er:weapon:12000000", "er:npc:160900",
                ),
            ),
            Chapter(
                "更换战技和复制熔岩火浆", "Changing Skills and Copying an Ash",
                "用砥石小刀在赐福换掉巨剑的箭步或巨斧、大棍棒的野蛮咆哮。灼热砥石刀能增加火焰、焰术选项，要在两件兵器上保留同一招，可带失力战灰找修古复制。",
                "The Greatsword starts with Stamp (Upward Cut), the Greataxe and Large Club with Barbaric Roar. "
                "Change skills with the Whetstone Knife at a grace, use the Red-Hot Whetblade for compatible Fire "
                "and Flame Art affinities, or take Lost Ashes of War to Hewg for a copy.",
                (
                    "er:goods:8590", "er:skill:106", "er:gem:10600", "er:skill:650", "er:gem:65000",
                    "er:goods:8971", "er:goods:10070", "er:npc:121300",
                ),
            ),
            Chapter(
                "召唤挥熔岩鞭的蛇人", "Summoning a Whip-Wielding Man-Serpent",
                "蛇人的骨灰能召来挥熔岩鞭的同伴。等召唤标志出现再用召魂铃，专注值不够可用星光碎片慢慢恢复。",
                "Man-Serpent Ashes bring a spirit armed with a magma whip into battle. Look for the summoning icon "
                "and save FP for the Spirit Calling Bell. Starlight Shards gradually restore FP.",
                ("er:goods:229000", "er:goods:8158", "er:goods:1290"),
            ),
            Chapter(
                "龙飨祷告的两种熔岩吐息", "Breathing Magma with a Sacred Seal",
                "大龙飨教堂的熔岩吐息要信仰 14、感应 10，席欧朵利克的熔岩则要信仰 21、感应 14。两道都能追加一口，属于龙飨祷告，想强化它们可用龙飨印记。",
                "Magma Breath at the Cathedral of Dragon Communion needs 14 Faith and 10 Arcane. Theodorix's Magma "
                "takes 21 Faith and 14 Arcane. Both allow a follow-up breath and belong to the incantations "
                "boosted by the Dragon Communion Seal.",
                (
                    "er:goods:7010", "er:goods:7011", "er:weapon:34080000", "er:goods:10060", "er:place:640002",
                    "er:npc:904911600",
                ),
            ),
            Chapter(
                "熔岩吐息的圣印记与立誓布", "Seals and Canvas Talismans for Magma Breath",
                "龙飨印记要信仰和感应各 10，用失色锻造石强化。想增强吐息的祷告威力可选立誓布。熔岩吐息和席欧朵利克的熔岩各占一格，起手分别要 30 和 45 点专注值。",
                "The Dragon Communion Seal needs 10 Faith and 10 Arcane and takes Somber Smithing Stones. "
                "Canvas talismans boost incantations. Magma Breath and Theodorix's Magma take one slot each "
                "and cost 30 and 45 FP to start.",
                ("er:accessory:3040", "er:accessory:3050"),
            ),
            Chapter(
                "狂龙护符、火对蝎与火焰增幅", "Boosting Magma or Fire Damage",
                "幽影之地的狂龙护符专门增强熔岩，线索在惩罚要塞后方。火对蝎提高火属性攻击却降低减伤率，信仰 15 的「火焰啊，赐予我力量！」则同时提高物理和火属性攻击。",
                "Look behind the Fort of Reprimand in the Realm of Shadow for the Talisman of the Dread, which "
                "boosts magma. The Fire Scorpion Charm trades defense for fire damage. At 15 Faith, Flame, Grant "
                "Me Strength boosts both physical and fire attacks.",
                (
                    "er:accessory:8170", "er:place:690010", "er:accessory:2020", "er:goods:6050",
                    "er:weapon:34000000",
                ),
            ),
            Chapter(
                "火山壶与附绳火山壶", "Volcano Pots with and without String",
                "在格密尔火山采 2 颗火山石，用龟裂壶就能做出暂时留住热气的火山壶。流浪战士的制作笔记【２０】还记着附绳做法，每壶多用 1 条绳索。",
                "Gather 2 Volcanic Stones on Mt. Gelmir and use a Cracked Pot to make a Volcano Pot that leaves a "
                "pocket of hot air. Nomadic Warrior's Cookbook [20] also lists a roped version that costs 1 extra "
                "String.",
                (
                    "er:goods:600", "er:goods:490", "er:goods:9323", "er:goods:20850", "er:goods:15400",
                    "er:goods:9500", "er:goods:8500", "er:place:63001",
                ),
            ),
            Chapter(
                "幽影之地的大火山壶", "Hefty Volcano Pots in the Realm of Shadow",
                "大火山壶要用大龟裂壶，热气会留在原地，接触时造成火属性伤害。大维壶师的制作笔记【１３】这份配方用 3 朵红肉蘑菇和 2 颗燃气石，不用火山石。",
                "The Hefty Volcano Pot uses a Hefty Cracked Pot and leaves lingering heat that deals fire damage "
                "on contact. Greater Potentate's Cookbook [13] calls for 3 Redflesh Mushrooms and 2 Gas Stones. "
                "Save your Volcanic Stones for the smaller pots.",
                (
                    "er:goods:2000600", "er:goods:2009500", "er:goods:2009320", "er:goods:2020002",
                    "er:goods:2020020",
                ),
            ),
            Chapter(
                "油壶、附绳油壶与大油壶", "Oiling a Target before Using Fire",
                "油污会让敌人受到更多火属性伤害，用 1 朵稠液蘑菇做油壶，再加 1 条绳索就能向身后投掷。大油壶能进一步提高火焰伤害，每壶用 3 朵白肉蘑菇和 3 份玉露。",
                "Oil makes targets take more fire damage. Use 1 Melted Mushroom for an Oil Pot or add 1 String to "
                "throw it behind you. A Hefty Oil Pot makes fire hurt even more and costs 3 Whiteflesh Mushrooms "
                "and 3 Dewgems.",
                (
                    "er:goods:380", "er:goods:450", "er:goods:9310", "er:goods:20761", "er:goods:2000380",
                    "er:goods:2009319", "er:goods:2020003", "er:goods:2020005",
                ),
            ),
            Chapter(
                "投掷壶、魔法和战技的增幅装备", "Choosing Gear for Pots, Sorceries or Skills",
                "友好壶和壶头罩增强投掷壶，大壶头罩还能增强大壶。两种魔法师护符提升魔法威力，战士壶碎片和亚历山大的碎片提升战技攻击力。",
                "Companion Jar and Jar boost throwing pots, and Greatjar explicitly covers hefty pots too. Compare "
                "the two Graven talismans for magma sorceries with Warrior Jar Shard and Shard of Alexander for "
                "skills such as Sea of Magma.",
                (
                    "er:accessory:2210", "er:protector:1120000", "er:protector:5320000", "er:accessory:3000",
                    "er:accessory:3001", "er:accessory:1230", "er:accessory:1231",
                ),
            ),
            Chapter(
                "补智力和信仰的护符与灵药", "Meeting Intelligence and Faith Requirements",
                "观星少女的传说补智力，双指的传说补信仰，对应的瘤结晶露滴也能暂时补足这两项。带火破露滴可增强火攻，油光露滴会让周围敌人沾油。",
                "Stargazer Heirloom and Two Fingers Heirloom raise Intelligence and Faith respectively, with the "
                "matching knot tears offering temporary boosts. Once you meet the requirements, consider the "
                "Flame-Shrouding Cracked Tear for offense or the Oil-Soaked Tear to coat nearby enemies.",
                (
                    "er:accessory:1080", "er:accessory:1090", "er:goods:11023", "er:goods:11024", "er:goods:250",
                    "er:goods:11028", "er:goods:2011040",
                ),
            ),
            Chapter(
                "蓄力、咏唱和专注值消耗", "Charging, Casting Speed and FP",
                "葛孚雷的肖像增强蓄力，拉达冈的肖像和亲爱的星尘缩短咏唱，星尘会增加承伤。源辉石刀牺牲血量上限节省施法消耗，卡利亚徽章省的是战技消耗。",
                "Godfrey Icon favors charged Magma Shots. Radagon Icon and Beloved Stardust speed up casting, but "
                "Stardust increases damage taken. Primal Glintstone Blade saves FP on spells at the cost of "
                "maximum HP, while the Carian Filigreed Crest saves FP on skills.",
                (
                    "er:accessory:3090", "er:accessory:3070", "er:accessory:8190", "er:accessory:3080",
                    "er:accessory:6020",
                ),
            ),
            Chapter(
                "格密尔辉石杖的普通强化", "Upgrading the Gelmir Glintstone Staff",
                "格密尔辉石杖、辉石杖和指头圣印记用普通锻造石，每档提升三级。锻造石【８】用到 +24，再用古龙岩锻造石升到 +25。",
                "The Gelmir Glintstone Staff, Glintstone Staff and Finger Seal use regular stones, three levels per "
                "grade. Smithing Stone [8] takes them to +24, followed by an Ancient Dragon Smithing Stone at +25.",
                (
                    "er:goods:10100", "er:goods:10101", "er:goods:10102", "er:goods:10103", "er:goods:10104",
                    "er:goods:10105", "er:goods:10106", "er:goods:10107", "er:goods:10140",
                ),
            ),
            Chapter(
                "熔岩兵器与亵渎圣剑的失色强化", "Somber Upgrades for Magma Weapons",
                "无上远方杖、龙飨印记和熔岩刀、熔岩烛台鞭、土龙鳞剑、亵渎圣剑都走失色强化。前九级用对应编号的失色锻造石，升到 +10 需要古龙岩失色锻造石。",
                "The Staff of the Great Beyond, Dragon Communion Seal, Magma Blade, Magma Whip Candlestick, "
                "Magma Wyrm's Scalesword and Blasphemous Blade follow the "
                "somber path. Use the numbered stones through +9 and a Somber Ancient Dragon Smithing Stone at "
                "+10.",
                (
                    "er:goods:10160", "er:goods:10161", "er:goods:10162", "er:goods:10163", "er:goods:10164",
                    "er:goods:10165", "er:goods:10166", "er:goods:10167", "er:goods:10200", "er:goods:10168",
                ),
            ),
        ),
    ),
    Collection(
        "golden-order", "黄金律法基本主义祷告", "Golden Order Fundamentalist Incantations",
        "光环飞出后会折返，拉达冈的光环向四周展开。圣律剑刃让死诞者无法复活，回归性原理能揭开王城雕像的秘密。",
        "Discus of Light returns to you, while Radagon's Rings of Light spread out around you. Order's Blade helps "
        "hunt Those Who Live in Death. Law of Regression reveals the secret of a statue in Leyndell.",
        (
            Chapter(
                "折返的光环与向外扩散的光环", "Returning Discs or Rings Around You",
                "智力和信仰各 13 能用光环，每发消耗 3 点专注值。两项各到 23 能用化三光环，两道都能连放并折返。拉达冈的光环要两项各 31，蓄力能扩大攻击范围。",
                "At 13 Intelligence and 13 Faith, Discus of Light costs just 3 FP. Triple Rings of Light needs 23 "
                "in each. Both return and allow repeated casts. At 31 in each, charge Radagon's Rings of Light to "
                "reach farther around you.",
                ("er:goods:6710", "er:goods:6700", "er:goods:6701"),
            ),
            Chapter(
                "指头圣印记和黄金律法圣印记", "Finger Seal or Golden Order Seal",
                "指头圣印记只要求力气 4、信仰 10。小黄金树教堂附近的黄金律法圣印记要求智力和信仰各 17，祷告威力受这两项加成，还能强化基本主义祷告。",
                "When you first meet the requirements for Discus of Light, the Finger Seal only asks for 4 "
                "Strength and 10 Faith. Look near the Minor Erdtree Church for the Golden Order Seal. It scales "
                "with both Intelligence and Faith, needs 17 of each and boosts fundamentalist incantations.",
                ("er:weapon:34060000", "er:weapon:34000000", "er:place:630002", "er:skill:10"),
            ),
            Chapter(
                "只加智力也能用的两道祷告", "Casting the Two Laws with Intelligence Alone",
                "因果性原理和回归性原理只要求智力，仍要用能施展祷告的装备。信仰不够拿指头圣印记时，可选没有能力门槛的癫火圣印记。它用失色锻造石强化，专长是癫火祷告。",
                "Law of Causality and Law of Regression require only Intelligence, but still need an "
                "incantation tool. Below the Finger Seal's Faith requirement, the Frenzied Flame Seal has "
                "no attribute requirements. It takes Somber Smithing Stones and specializes in frenzy.",
                ("er:goods:9101", "er:weapon:34090000"),
            ),
            Chapter(
                "柯林的光环和祈祷室的化三光环", "Finding Corhyn and Goldmask for Discus of Light",
                "在亚坛高原找到金面具，把他的位置告诉柯林。等两人在桥上会合，柯林就会以 11000 卢恩出售光环，化三光环则在祈祷室附近。",
                "Find Goldmask on Altus Plateau and tell Brother Corhyn where he is. When they meet on the bridge, "
                "Corhyn offers Discus of Light for 11,000 runes. Look near the Prayer Room for Triple Rings of "
                "Light.",
                ("er:goods:8943", "er:npc:135100", "er:npc:111200", "er:place:630007", "er:place:150001"),
            ),
            Chapter(
                "黄金律法原本交给谁", "Who Can Teach from the Golden Order Principia",
                "在王城黄金树大教堂上层寻找黄金律法原本，交给柯林或结缘教堂的米利耶。学拉达冈的光环要 7500 卢恩，学回归性原理要 10000。",
                "Look above the Erdtree Sanctuary in Leyndell for the Golden Order Principia. Give it to Corhyn or "
                "Miriel at the Church of Vows to learn Radagon's Rings of Light for 7,500 runes or Law of "
                "Regression for 10,000.",
                ("er:goods:8862", "er:place:110001", "er:npc:133000", "er:place:620039"),
            ),
            Chapter(
                "回归性原理与王城的雕像", "Law of Regression at the Statue in Leyndell",
                "回归性原理要求智力 37，消耗 55 点专注值，能消除特殊效果、揭开拟态。在王城拉达冈的雕像前用圣印记施展，再把发现告诉金面具。「黄金律法全貌」只是动作。",
                "Law of Regression requires 37 Intelligence and no Faith of its own. Bring a seal you can use and "
                "55 FP. It dispels special effects and reveals disguises. Cast it at Radagon's statue in Leyndell, "
                "then report your discovery to Goldmask. Golden Order Totality is a gesture.",
                ("er:goods:6730", "er:place:11000", "er:npc:902190000", "er:goods:3040", "er:goods:9048"),
            ),
            Chapter(
                "光耀金面具与完美律法的修复卢恩", "The Radiant Gold Mask and Goldmask's Quest",
                "光耀金面具能强化黄金律法祷告，可在移送罪人之路（路旁）附近找。向金面具揭开雕像的秘密后，到巨人山顶观星废墟附近与他会合，支线末尾可在灰城寻找完美律法的修复卢恩。",
                "Look near the Road of Iniquity Side Path for the Radiant Gold Mask to boost Golden Order "
                "incantations. After revealing the statue's secret, follow Goldmask toward Stargazers' Ruins in "
                "the Mountaintops and later look for the Mending Rune of Perfect Order in the Ashen Capital.",
                (
                    "er:protector:1040000", "er:place:630006", "er:place:6500501", "er:place:11050",
                    "er:goods:8182", "er:protector:1040100", "er:protector:1040200", "er:protector:1040300",
                ),
            ),
            Chapter(
                "因果性原理的自动反击", "Law of Causality for an Automatic Counter",
                "因果性原理要求智力 29，消耗 22 点专注值，受攻击达到一定程度后自动反击。孪生老妪上架这道祷告后，在大赐福花 5000 卢恩就能买到。",
                "Law of Causality needs 29 Intelligence, costs 22 FP and counters automatically after enough hits. "
                "Check the Table of Lost Grace. When the Twin Maiden Husks stock it, it costs 5,000 runes.",
                ("er:goods:6760", "er:place:111000", "er:npc:160000"),
            ),
            Chapter(
                "不变盾牌强化哪些防御", "What Immutable Shield Protects Against",
                "柯林卖的不变盾牌要智力和信仰各 19，能提高左手盾牌对属性攻击和异常状态的防护，物理减伤率不变。黄金树大盾的黄金式奉还则能挡下法术并反击。",
                "Corhyn's Immutable Shield needs 19 Intelligence and 19 Faith. It improves a left-hand shield "
                "against elemental damage and status effects while leaving physical negation unchanged. For a "
                "counter to spells, the Erdtree Greatshield offers Golden Retaliation.",
                ("er:goods:6740", "er:weapon:31130000", "er:weapon:32080000", "er:skill:1196"),
            ),
            Chapter(
                "拿死根拜访「狩猎死亡」Ｄ", "Following Deathroot to D, Hunter of the Dead",
                "在水唤村击败提比亚的唤声船，带着死根找「狩猎死亡」Ｄ。循他的指引去野兽神殿，把死根交给古兰格，再回圆桌厅堂找 D 学祷告。",
                "Defeat the Tibia Mariner in Summonwater Village and show the Deathroot to D, Hunter of the Dead. "
                "Follow his directions to the Bestial Sanctum, give the root to Gurranq and return to D at "
                "Roundtable Hold for lessons.",
                (
                    "er:goods:2090", "er:npc:904950600", "er:place:6100504", "er:npc:131900", "er:npc:120200",
                    "er:place:640025",
                ),
            ),
            Chapter(
                "圣律剑刃与纠死圣律", "Order's Blade and Litany of Proper Death",
                "圣律剑刃卖 3000 卢恩，智力和信仰各 13 能给右手武器附上圣属性。纠死圣律卖 2500 卢恩，两项各要 17，能攻击周围一圈。死诞者被这两招击败都不会复活。",
                "D teaches Order's Blade for 3,000 runes. It adds holy damage to a right-hand weapon at 13 "
                "Intelligence and 13 Faith. Litany of Proper Death costs 2,500 and strikes around you at 17 in "
                "each. Both keep Those Who Live in Death from rising again when defeated.",
                ("er:goods:6770", "er:goods:6750", "er:goods:8915"),
            ),
            Chapter(
                "D 的孪生铠甲交给谁", "Who Takes D's Twinned Armor",
                "把圆桌厅堂取得的孪生铠甲原样带去希芙拉导水桥。收下铠甲的「觐见死亡」Ｄ是教你圣律剑刃的「狩猎死亡」Ｄ的兄弟。",
                "Keep the Twinned Armor you recover at Roundtable Hold unaltered and take it to Siofra Aqueduct. "
                "The recipient is D, Beholder of Death, the brother of the hunter who teaches Order's Blade.",
                (
                    "er:protector:600100", "er:protector:601100", "er:protector:600000", "er:protector:600200",
                    "er:protector:600300", "er:npc:131910", "er:place:6654602",
                ),
            ),
            Chapter(
                "圣律疗愈与抗死度", "Order Healing and Death Blight Resistance",
                "希芙拉河岸边附近的圣律疗愈能减轻死亡量表的累积，要求智力和信仰各 11。死王子的脓疮与死王子的恶性脓疮能提高抗死度，后者提升更多。",
                "Look near Siofra River Bank for Order Healing, which reduces Death Blight buildup at 11 "
                "Intelligence and 11 Faith. To raise Vitality before exposure, compare the Prince of Death's "
                "Pustule with the Prince of Death's Cyst.",
                ("er:goods:6780", "er:place:120203", "er:accessory:1190", "er:accessory:1191"),
            ),
            Chapter(
                "相迭光环与灵魂光环", "Multilayered Ring or Rings of Spectral Light",
                "石棺大洞一带的相迭光环属于米凯拉信徒的另一套祷告，信仰 36 可用，蓄力能让连续伤害维持更久。卡罗隐藏墓地附近的灵魂光环是魔法，要求智力 24、信仰 18，能累积冻伤。",
                "In the Realm of Shadow, Multilayered Ring of Light near the Stone Coffin Fissure comes from a "
                "separate tradition. Charge it at 36 Faith for a longer string of hits. Rings of Spectral Light "
                "near Charo's Hidden Grave is a frost-building sorcery at 24 Intelligence and 18 Faith.",
                ("er:goods:2006710", "er:place:22000", "er:goods:2005000", "er:place:68400"),
            ),
            Chapter(
                "落叶圣印记与无上远方杖", "Dryleaf Seal and a Staff for Both Kinds of Spells",
                "隐者河下游附近的落叶圣印记强化黄金光环祷告，要求力气 8、信仰 27。无上远方杖要力气 7、智力和信仰各 25，能兼用祷告和灵魂光环，螺旋塔附近的守墓鸟头盔能增强灵魂光环。",
                "Look near Recluses' River Downstream for the Dryleaf Seal, which boosts golden ring incantations "
                "and needs 8 Strength and 27 Faith. The Staff of the Great Beyond lets you alternate between "
                "prayers and spectral rings at 7 Strength, 25 Intelligence and 25 Faith. The Gravebird Helm near "
                "Spiral Rise boosts Rings of Spectral Light.",
                (
                    "er:weapon:34500000", "er:place:690018", "er:weapon:33510000", "er:goods:2002909",
                    "er:protector:5230000", "er:place:200104",
                ),
            ),
            Chapter(
                "光环镰刀与神圣光环战灰", "Halo Scythe or Sacred Ring of Light",
                "光环镰刀要求力气 13、灵巧 16、信仰 15，自带能连放的米凯拉的光环。艾奥尼亚中心地附近的神圣光环战灰可替换短矛的贯穿，但不能装在大矛上。",
                "The Halo Scythe needs 13 Strength, 16 Dexterity and 15 Faith to fire Miquella's Ring of Light in "
                "succession. For a Short Spear, replace Impaling Thrust with Sacred Ring of Light from near the "
                "Heart of Aeonia. Great spears are excluded.",
                (
                    "er:weapon:19020000", "er:skill:1051", "er:gem:22200", "er:skill:222", "er:place:640007",
                    "er:weapon:16000000", "er:skill:101", "er:gem:10100",
                ),
            ),
            Chapter(
                "武器上的圣律与共享圣律", "Sacred Order for One Weapon or a Group",
                "大树矛自带圣律，想换到别的近战兵器上可以去弃置棺材一带找同名战灰。黑夜骑兵的共享圣律还能给身边同伴的武器附加神圣性，两招都适合对付死诞者。",
                "Treespear comes with Sacred Order. Look around the Abandoned Coffin for the Ash of War to use the "
                "skill on other melee weapons. Shared Order from the Night's Cavalry also blesses nearby allies' "
                "weapons. Both help against Those Who Live in Death.",
                (
                    "er:weapon:17070000", "er:skill:604", "er:gem:60400", "er:place:630008", "er:gem:60500",
                    "er:skill:605", "er:npc:903150600",
                ),
            ),
            Chapter(
                "紧密孪生剑与黄金墓碑", "A Holy Projectile or a Blessing for Allies",
                "紧密孪生剑和米凯拉骑士剑自带神圣刀刃，发射黄金刀刃后，武器会暂时附带圣属性攻击力。亚雷萨英雄墓地附近的黄金墓碑能用哀悼墓碑给周围同伴附上圣律力量。",
                "Inseparable Sword and Miquellan Knight's Sword have Sacred Blade, which fires a golden projectile "
                "and leaves holy power on the weapon. For a blessing that includes allies, use Last Rites on the "
                "Golden Epitaph found near Auriza Hero's Grave.",
                (
                    "er:weapon:2090000", "er:weapon:2200000", "er:skill:201", "er:gem:20100", "er:weapon:2070000",
                    "er:skill:1053", "er:place:30100",
                ),
            ),
            Chapter(
                "黄金律法大剑的光波与连枷的反击", "A Second Activation on the Greatsword or Flail",
                "安身洞窟附近的黄金律法大剑能引发爆炸，再发动战技会放出光波。连枷的因果之怒在光环寄宿后受伤越多，第二次出手越强。破碎金面具增强因果类祷告和战技。",
                "Look around the Cave of the Forlorn for the Golden Order Greatsword. Establish Order creates an "
                "explosion, then a wave of gold on a second use. The Golden Order Flail's Causality's Wrath gains "
                "power from damage taken before you trigger its ring again. Broken Gold Mask boosts incantations "
                "and skills of causality.",
                (
                    "er:weapon:3170000", "er:skill:1022", "er:place:31120", "er:weapon:13510000", "er:skill:1201",
                    "er:protector:5340000",
                ),
            ),
            Chapter(
                "换战灰和选择神圣属性", "Changing Skills and Choosing Sacred Affinity",
                "用砥石小刀在赐福更换战灰，神圣砥石刀能为合适的兵器和战灰增加神圣、雷电选项。要复制共享圣律，可带失力战灰找铁匠修古。",
                "Use the Whetstone Knife to change skills at a site of grace. The Sanctified Whetblade adds Sacred "
                "and Lightning options to compatible setups. For another copy of Shared Order, take Lost Ashes of "
                "War to Smithing Master Hewg.",
                ("er:goods:8590", "er:goods:8972", "er:goods:10070", "er:npc:121300"),
            ),
            Chapter(
                "圣水壶与附绳圣水壶", "Holy Water Pots to Throw Ahead or Behind",
                "传道士的制作笔记【１】里，圣水壶用龟裂壶、1 朵蘑菇和 1 朵褪色金轮草。另加 1 条绳索就能向身后投掷，两种都消耗专注值，被它们打倒的死诞者不会复活。",
                "Missionary's Cookbook [1] lists Holy Water Pots made with a Cracked Pot, 1 Mushroom and 1 "
                "Tarnished Golden Sunflower. Add 1 String for a backward throw. Both versions cost FP and keep "
                "Those Who Live in Death from rising again on defeat.",
                (
                    "er:goods:350", "er:goods:510", "er:goods:9361", "er:goods:20760", "er:goods:20685",
                    "er:goods:15400", "er:goods:9500", "er:goods:8500",
                ),
            ),
            Chapter(
                "圣律壶的配方与消耗", "Sacred Order Pots Need Ritual Pots",
                "圣律壶用仪式壶制作，能造成大幅圣属性伤害，投掷时消耗专注值。传道士的制作笔记【５】这份配方要 2 朵蘑菇、1 朵金轮草和 1 只黄金百足。",
                "For a stronger holy attack, make a Sacred Order Pot using a Ritual Pot and Missionary's Cookbook "
                "[5]. Each takes 2 Mushrooms, 1 Golden Sunflower and 1 Golden Centipede, and throwing it still "
                "costs FP.",
                ("er:goods:351", "er:goods:9501", "er:goods:9363", "er:goods:20683", "er:goods:20820"),
            ),
            Chapter(
                "黄金百足留给死亡苔药", "Saving Golden Centipedes for Rejuvenating Boluses",
                "没带圣律疗愈也能用死亡苔药减轻死亡量表的累积。按传道士的制作笔记【７】留 1 只黄金百足，另备 2 份夜露赫帕草和 1 份洞窟苔藓的结晶。",
                "Rejuvenating Boluses reduce Death Blight buildup without memorizing Order Healing. Missionary's "
                "Cookbook [7] calls for 1 Golden Centipede, 2 Dewkissed Herba and 1 Crystal Cave Moss.",
                ("er:goods:950", "er:goods:9423", "er:goods:20710", "er:goods:20842"),
            ),
            Chapter(
                "圣油脂与快速涂抹的附绳配方", "Holy Grease and the Quicker Drawstring Version",
                "圣油脂能给可涂油的兵器附上圣属性，配方在传道士的制作笔记【４】。根脂和金轮草各用一份，再添 1 条绳索就能做出涂抹更快的附绳圣油脂。",
                "Missionary's Cookbook [4] lists Holy Grease for weapons that accept coatings. Use 1 Root Resin "
                "and 1 Golden Sunflower, or add 1 String for Drawstring Holy Grease, which is quicker to apply.",
                ("er:goods:1430", "er:goods:1530", "er:goods:9364", "er:goods:20775"),
            ),
            Chapter(
                "补智力和信仰的护符与头冠", "Raising Intelligence and Faith",
                "观星少女的传说补智力，双指的传说补信仰。玛莉卡的两种烙印能同时提高这两项但会增加承伤，头部可以选兼顾智力、信仰和感应的光芒头冠。",
                "Stargazer Heirloom raises Intelligence and Two Fingers Heirloom raises Faith. Marika's Scarseal "
                "and Soreseal boost both at the cost of taking more damage. The Circlet of Light also raises "
                "Intelligence, Faith and Arcane.",
                (
                    "er:accessory:1080", "er:accessory:1090", "er:accessory:1220", "er:accessory:1221",
                    "er:protector:5272000",
                ),
            ),
            Chapter(
                "祷告威力、蓄力与圣属性伤害", "Incantation Power, Charging and Holy Damage",
                "信徒的立誓布和群聚信徒的立誓布增强祷告，葛孚雷的肖像侧重蓄力招式。想强化圣属性攻击可用圣对蝎，但会降低减伤率，武器战技则另有战士壶碎片和亚历山大的碎片。",
                "The two Canvas talismans boost incantations and Godfrey Icon favors charged attacks. Sacred "
                "Scorpion Charm trades defense for holy damage, while Warrior Jar Shard and Shard of Alexander "
                "improve weapon skills.",
                (
                    "er:accessory:3040", "er:accessory:3050", "er:accessory:3090", "er:accessory:2030",
                    "er:accessory:1230", "er:accessory:1231",
                ),
            ),
            Chapter(
                "回归性原理的智力门槛与灵药", "A Physick for Law of Regression",
                "差一点智力才能施展回归性原理时，可调入智力瘤结晶露滴。信仰瘤结晶露滴暂时补信仰，带圣破露滴则增强圣属性攻击。",
                "Mix in the Intelligence-knot Crystal Tear if you fall short of the requirement for Law of "
                "Regression. The Faith-knot Crystal Tear helps with Faith requirements, while the Holy-Shrouding "
                "Cracked Tear temporarily strengthens holy attacks.",
                ("er:goods:250", "er:goods:11023", "er:goods:11024", "er:goods:11031"),
            ),
            Chapter(
                "光环的记忆空格、咏唱和消耗", "Memory, Casting Speed and FP for Repeated Rings",
                "光环、化三光环和拉达冈的光环各占一格，记忆石和诺克史黛拉之月能增加空格。拉达冈的肖像能缩短咏唱，祷告粪金龟和源辉石刀能节省专注值，代价分别是增加承伤和降低血量上限。",
                "Each of the three base game ring incantations takes one slot. Memory Stones and the Moon of "
                "Nokstella add more, while Radagon Icon speeds casting. To save FP, the Incantation Scarab "
                "increases damage taken and Primal Glintstone Blade reduces maximum HP.",
                (
                    "er:goods:10030", "er:accessory:1140", "er:accessory:3070", "er:protector:1901000",
                    "er:accessory:3080",
                ),
            ),
            Chapter(
                "指头圣印记与落叶圣印记的普通强化", "Regular Upgrades for the Finger and Dryleaf Seals",
                "指头圣印记和落叶圣印记用普通锻造石，锻造石【８】能把它们升到 +24。最后一级用古龙岩锻造石，升到 +25。",
                "Finger Seal and Dryleaf Seal use regular Smithing Stones through grade [8] at +24. Use an Ancient "
                "Dragon Smithing Stone to reach +25.",
                (
                    "er:goods:10100", "er:goods:10101", "er:goods:10102", "er:goods:10103", "er:goods:10104",
                    "er:goods:10105", "er:goods:10106", "er:goods:10107", "er:goods:10140",
                ),
            ),
            Chapter(
                "黄金律法圣印记的失色强化", "Somber Upgrades for the Golden Order Seal",
                "黄金律法圣印记、癫火圣印记、无上远方杖、黄金律法大剑和光环镰刀都能升到 +10。前九级用对应编号的失色锻造石，最后一级用古龙岩失色锻造石。",
                "The Golden Order and Frenzied Flame seals, Staff of the Great Beyond, Golden Order Greatsword "
                "and Halo Scythe all reach +10. Use numbered Somber "
                "Smithing Stones for the first nine levels and a Somber Ancient Dragon Smithing Stone for the last "
                "one.",
                (
                    "er:goods:10160", "er:goods:10161", "er:goods:10162", "er:goods:10163", "er:goods:10164",
                    "er:goods:10165", "er:goods:10166", "er:goods:10167", "er:goods:10200", "er:goods:10168",
                ),
            ),
        ),
    ),
)
