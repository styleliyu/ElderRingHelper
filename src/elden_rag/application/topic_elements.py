"""Weapon choices, counters to Those Who Live in Death, and ghostflame paths."""

from .topic_collection_model import Chapter, Collection


_SMITHING_STONES = (
    "er:goods:10100", "er:goods:10101", "er:goods:10102", "er:goods:10103", "er:goods:10104", "er:goods:10105",
    "er:goods:10106", "er:goods:10107", "er:goods:10140",
)

_SOMBER_STONES = (
    "er:goods:10160", "er:goods:10161", "er:goods:10162", "er:goods:10163", "er:goods:10164", "er:goods:10165",
    "er:goods:10166", "er:goods:10167", "er:goods:10200", "er:goods:10168",
)

_CASTING_GEAR = Chapter(
    "魔法和祷告各用哪些护符", "Talismans for Each Kind of Spell",
    "用手杖施展魔法时，可选魔法师球或魔法师块护符。想提高祷告威力，可选信徒的立誓布或群聚信徒的立誓布。两类法术都能用拉达冈的肖像缩短咏唱。",
    "Try the Graven-School or Graven-Mass Talisman for sorceries and the Faithful's or Flock's Canvas "
    "Talisman for incantations. Radagon Icon shortens casting time for both.",
    (
        "er:accessory:3000", "er:accessory:3001", "er:accessory:3040", "er:accessory:3050",
        "er:accessory:3070",
    ),
)


_DEATH_CURES = Chapter(
    "圣律疗愈与死亡苔药", "Order Healing or Rejuvenating Boluses",
    "圣律疗愈占一格，消耗 15 点专注值。没有空格时，备好传道士的第七本笔记，用 2 株夜露赫帕草、1 份洞窟苔藓的结晶和 1 只黄金百足制作死亡苔药。两种方法都要在死亡量表蓄满前用。",
    "Order Healing uses one slot and 15 FP. For a spare cure, Missionary's Cookbook [7] uses two Dewkissed "
    "Herba, one Crystal Cave Moss and one Golden Centipede for Rejuvenating Boluses. Use either before the "
    "death blight gauge fills.",
    ("er:goods:950", "er:goods:9423", "er:goods:20710", "er:goods:20842", "er:goods:20820", "er:goods:8500"),
)


ELEMENTS: tuple[Collection, ...] = (
    Collection(
        "blood-loss", "出血武器与切腹战灰", "Bleed Weapons and Seppuku",
        "打刀、剥尸曲剑和十字刀都自带出血，装上切腹能进一步强化。想留住居合也能选血属性，想靠命中回血则可换鲜血征收。",
        "Uchigatana, Scavenger’s Curved Sword and Cross-Naginata already inflict blood loss. Add Seppuku to "
        "boost it, keep a stance skill or opt for blood projectiles and healing thrusts.",
        (
            Chapter(
                "切腹和血属性", "Seppuku and Blood Affinity",
                "拿到砥石小刀后，在赐福用切腹换掉原战技。切腹可赋予血属性，发动时刺伤自己，提高攻击力和出血效果。可装在剑类和能突刺的长柄武器上，小型、特大型除外。",
                "Use the Whetstone Knife at a site of grace to replace a skill. Seppuku offers Blood "
                "affinity and wounds you to boost attack and blood loss. It fits swords and thrusting "
                "polearms except small and colossal weapons.",
                ("er:gem:60600", "er:skill:606", "er:goods:8590", "er:goods:9116", "er:goods:9136"),
            ),
            Chapter(
                "能装切腹的刀与曲剑", "Katanas and Curved Swords for Seppuku",
                "打刀可在死亡降临的地下墓地附近找到，需力气11、灵巧15。长牙需力气18、灵巧22。两把都能用居合，剥尸曲剑则能用回旋斩追击。三把都自带45出血累积量。",
                "All three have 45 blood loss buildup. Scavenger’s Curved Sword needs 9 Strength and 14 "
                "Dexterity and can repeat Spinning Slash. Uchigatana needs 11 and 15, Nagakiba 18 and 22. "
                "Both can follow Unsheathe with a light or heavy attack.",
                ("er:weapon:9000000", "er:weapon:9010000", "er:weapon:7080000", "er:skill:114", "er:skill:103"),
            ),
            Chapter(
                "能装切腹的大剑与大刀", "Greatswords and Great Katanas for Seppuku",
                "这四把的出血累积量都是55。分岔大剑、焰形大剑用箭步稳住身形，接重攻击上砍。大刀、芦苇大刀的大上段接轻攻击会踏步下砍，接重攻击则连续下砍。",
                "All four have 55 buildup. Forked Greatsword and Flamberge can follow Stamp with a rising "
                "heavy attack. The great katanas can follow Overhead Stance with a stepping light cut or "
                "repeated heavy cuts.",
                (
                    "er:weapon:3010000", "er:weapon:3050000", "er:weapon:66500000", "er:weapon:66530000",
                    "er:skill:106", "er:skill:4110",
                ),
            ),
            Chapter(
                "能装切腹的长柄武器", "Polearms for Seppuku",
                "十字刀和棘刺棍自带贯穿，适合对付举盾的敌人。恶兵锯齿刀靠回旋斩追击，血怪叉矛需感应13，野蛮咆哮能把重攻击变成连击。",
                "Cross-Naginata and Spiked Spear come with Impaling Thrust against guards. Vulgar Militia "
                "Saw can repeat Spinning Slash. Bloodfiend’s Fork needs 13 Arcane and turns heavy attacks "
                "into combos with Barbaric Roar.",
                (
                    "er:weapon:16110000", "er:weapon:16140000", "er:weapon:18070000", "er:weapon:16540000",
                    "er:skill:101", "er:skill:650",
                ),
            ),
            Chapter(
                "鲜血斩击、血刃与鲜血征收", "Blood Blades and Healing Thrusts",
                "非特大型剑可用鲜血斩击大范围挥斩。小型、中型剑能用血刃自伤后连续远攻。可突刺的非特大型武器能装鲜血征收，连刺命中回血。梵雷的花束自带这招。",
                "Bloody Slash sweeps wide with non-colossal swords. Blood Blade wounds you to fire repeated "
                "blades from small or medium swords. Blood Tax heals on successive thrusts with non-colossal "
                "thrusting weapons. Varré’s Bouquet has it built in.",
                (
                    "er:gem:20400", "er:skill:204", "er:gem:22400", "er:skill:224", "er:gem:10800", "er:skill:108",
                    "er:weapon:11060000",
                ),
            ),
            Chapter(
                "居合与碎步选血属性", "Blood Affinity with Other Skills",
                "黑夜神域附近可找到漆黑砥石刀，给合适的物理、神秘系战灰增加血属性选项。想留住居合或碎步，可装同名战灰再选血属性。"
                "未强化的剥尸曲剑改成血属性，出血累积量从45升到57，物理攻击力从105降到85。",
                "The Black Whetblade adds Blood to compatible physical and occult Ashes. Apply the Unsheathe "
                "or Quickstep Ash to keep the move while choosing Blood.",
                ("er:goods:8974", "er:gem:11400", "er:gem:80000"),
            ),
            Chapter(
                "碎步短刀与逆刺", "Quickstep Daggers and Reduvia",
                "单刃小刀、胁差和染血短刀都有38出血累积量，锁定后用碎步能绕敌移动。逆刺需感应13，出血累积量为50，还能连续放出逆刺血刃。",
                "Great Knife, Wakizashi and Bloodstained Dagger have 38 buildup and Quickstep to circle a "
                "locked target. Reduvia needs 13 Arcane, has 50 buildup and fires successive blood blades.",
                (
                    "er:weapon:1090000", "er:weapon:1100000", "er:weapon:1140000", "er:skill:800",
                    "er:weapon:1040000", "er:skill:1016",
                ),
            ),
            Chapter(
                "尸山血海与艾琉诺拉的双头刀", "Rivers of Blood and Eleonora’s Poleblade",
                "两把都兼有物理和火属性伤害。尸山血海需感应20，尸横遍野能追加交叉连斩。双头刀需感应19，血刃乱舞再次发动会在追击后拉开距离。",
                "Both deal physical and fire damage. Rivers of Blood needs 20 Arcane and can extend Corpse "
                "Piler. Eleonora’s Poleblade needs 19 Arcane and ends its Bloodblade Dance follow-up by "
                "pulling away.",
                ("er:weapon:9040000", "er:skill:1177", "er:weapon:10050000", "er:skill:1179"),
            ),
            Chapter(
                "水鸟乱舞与夜暗斩击", "Chained Cuts and Guard Bypass",
                "玛莲妮亚的义手刀需灵巧48，水鸟乱舞能追击两次。连星剑的两次追击逐次增强。敌人一直举盾时，黑夜刀的夜暗斩击无法防御，还能蓄力。",
                "Hand of Malenia needs 48 Dexterity and allows two Waterfowl Dance follow-ups. Star-Lined "
                "Sword’s two follow-ups grow stronger. Sword of Night has a chargeable, unblockable slash.",
                (
                    "er:weapon:9020000", "er:skill:1028", "er:weapon:2520000", "er:skill:5040",
                    "er:weapon:9500000", "er:skill:5260",
                ),
            ),
            Chapter(
                "铁陨石刀与名刀月隐", "Meteoric Ore Blade and Moonveil",
                "两把刀的出血累积量都是50。铁陨石刀需智力18，能用重力把敌人拉近。名刀月隐需智力23，摆好架式接轻攻击或重攻击都能斩出光波。",
                "Both have 50 buildup. Meteoric Ore Blade needs 18 Intelligence and pulls enemies in with "
                "Gravitas. Moonveil needs 23 and sends out waves with either stance follow-up.",
                ("er:weapon:9030000", "er:skill:209", "er:weapon:9060000", "er:skill:1178"),
            ),
            Chapter(
                "猎龙大刀与罗刹大刀", "Dragon-Hunter’s and Rakshasa’s Great Katanas",
                "伤龙斩跳起下劈，蓄力还能放出剑气。罗刹大刀的割草可以反复挥砍到精力耗尽，出招时不易硬直，挨打也更痛。",
                "Charge Dragonwound Slash to send out energy with the plunging cut. Rakshasa’s Weed Cutter "
                "can continue until stamina runs out. Attacking resists interruption but increases damage taken.",
                ("er:weapon:66510000", "er:skill:5000", "er:weapon:66520000", "er:skill:5450"),
            ),
            Chapter(
                "王朝剑技与王朝镰技", "Two Heavy Follow-ups after Dodging",
                "鲜血旋流和黑曜薄刀都需感应17。王朝剑技闪开后接重攻击前刺，再接重攻击横扫。王朝镰技能向左、右或后方闪避，两次重攻击分别上砍、下砍后撤。",
                "Both need 17 Arcane. Bloody Helice dodges into a heavy thrust and a second heavy sweep. "
                "Obsidian Lamina can dodge sideways or back, then rise and cut down while retreating with "
                "two heavy attacks.",
                ("er:weapon:6000000", "er:skill:1171", "er:weapon:19500000", "er:skill:5120"),
            ),
            Chapter(
                "猎犬长牙与蒙葛特咒剑", "Closing In or Backing Out",
                "猎犬长牙上砍后会退开，接重攻击才向前追击。蒙葛特咒剑先冲近下砍，剑光稍后爆出火焰，再次发动还能追击。",
                "Bloodhound’s Fang retreats on the rising slash and closes in with a heavy follow-up. "
                "Morgott’s Cursed Sword rushes in and leaves a delayed fiery blast. Repeat the skill to "
                "follow up.",
                ("er:weapon:8030000", "er:skill:1175", "er:weapon:8100000", "er:skill:1027"),
            ),
            Chapter(
                "镰型刀冲刺与圆刃刀旋踢", "Paired Rush and Spinning Kick",
                "镰型刀的复仇之刃按住能冲得更远，再接重攻击连续挥砍。咒剑士圆刃刀的灾厄之舞旋身斩击后，再次发动能接下压踢。",
                "Hold Revenger’s Blade on Falx to rush farther and follow with a heavy flurry. Repeat Deadly "
                "Dance on Curseblade’s Cirque for a downward kick after the spinning cuts.",
                ("er:weapon:7510000", "er:skill:5100", "er:weapon:64520000", "er:skill:5350"),
            ),
            Chapter(
                "狂嚎、盲击与旋转刺轮", "Shriek, Wild Strikes and Spinning Wheel",
                "灭洛斯剑的狂嚎能降低周围敌人的减伤率和异常状态抵抗力。恶兆猎人大柴刀按住盲击能持续挥砍，再接轻、重攻击追击。基萨的刺轮还能边转边向前推。",
                "Shriek of Milos lowers nearby foes’ damage negation and status resistance. Hold Wild "
                "Strikes on Great Omenkiller Cleaver, then follow with a light or heavy attack. Push Ghiza’s "
                "Wheel forward as it spins.",
                (
                    "er:weapon:3160000", "er:skill:1015", "er:weapon:15020000", "er:skill:110",
                    "er:weapon:23100000", "er:skill:1039",
                ),
            ),
            Chapter(
                "手斧喷火与烛台突击", "Flame Sweeps and Charging Thrusts",
                "三把的出血累积量都是50。分岔手斧用碎步贴身，分岔舌手斧横扫喷火后地面还会燃烧。拷问烛台兼有火属性伤害，按住突击能冲得更远。",
                "All three have 50 buildup. Forked Hatchet has Quickstep. Forked-Tongue Hatchet leaves "
                "burning ground. Inquisitor’s Girandole deals fire damage and can extend Charge Forth by "
                "holding the skill.",
                (
                    "er:weapon:14010000", "er:weapon:14540000", "er:skill:5570", "er:weapon:16130000",
                    "er:skill:105",
                ),
            ),
            Chapter(
                "血怪圣矛与蒙格温圣矛", "Blood Spears and Bloodfiend’s Arm",
                "血怪圣矛能在敌人周围引爆血焰，蒙格温圣矛每次上刺都会爆炸，血焰还会留在矛上。两招都能连用三次。血怪手臂靠重攻击喷血，武器本身没有标出出血累积量。",
                "Bloodfiend’s Sacred Spear bursts around enemies. Mohgwyn’s Sacred Spear erupts with each "
                "thrust and retains bloodflame. Both skills allow three uses. Bloodfiend’s Arm sprays blood "
                "on heavy attacks and has no innate buildup listed.",
                (
                    "er:weapon:16550000", "er:skill:5560", "er:weapon:17010000", "er:skill:1034",
                    "er:weapon:12530000",
                ),
            ),
            Chapter(
                "带出血的圣属性长兵器", "Holy Weapons with Bleed",
                "三把的出血累积量都是55。按住倒刺杖矛的战技能连发黄金弯弧，光环镰刀可反复放出光环。展翼镰刀跳起下斩，还能妨碍对方用圣杯瓶恢复。",
                "All three have 55 buildup. Hold the Barbed Staff-Spear skill for golden arcs or repeat Halo "
                "Scythe’s rings. Winged Scythe’s leaping cut interferes with flask recovery.",
                (
                    "er:weapon:17520000", "er:skill:5470", "er:weapon:19020000", "er:skill:1051",
                    "er:weapon:19060000", "er:skill:1189",
                ),
            ),
            Chapter(
                "镰刀绕防与鞭子踢击", "Scythes and Whips against Guards",
                "大镰刀的斩击能绕过武器防御，和墓地大镰刀一样自带回旋斩。荆棘鞭需灵巧16，霍斯劳花瓣鞭需20，两把都能用踢击让防御中的敌人失衡。",
                "Scythe can reach around a guard and shares Spinning Slash with Grave Scythe. Thorned Whip "
                "needs 16 Dexterity and Hoslow’s Petal Whip 20. Both come with Kick to upset guards.",
                (
                    "er:weapon:19000000", "er:weapon:19010000", "er:weapon:20020000", "er:weapon:20050000",
                    "er:skill:503",
                ),
            ),
            Chapter(
                "晨星锤、兽牙棒与巨星锤", "Morning Star, Spiked Club and Great Stars",
                "晨星锤和兽牙棒都需力气12，灵巧分别要8和7。晨星锤自带踢击，兽牙棒能咆哮强化重攻击。力气22、灵巧12可用巨星锤，攻击命中能少量回血。",
                "Morning Star and Spiked Club require 12 Strength and offer Kick or Barbaric Roar. Great "
                "Stars needs 22 Strength and 12 Dexterity and restores a little HP on hit.",
                ("er:weapon:11050000", "er:weapon:11070000", "er:weapon:12180000"),
            ),
            Chapter(
                "连枷的力气与灵巧需求", "Flail Requirements",
                "三把连枷的出血累积量都是50，发动回旋锁链后都能接轻攻击或重攻击。连枷和黑夜骑兵连枷分别需灵巧18和24。铁块连枷只需灵巧12，力气要18。",
                "All three flails have 50 buildup and can follow Spinning Chain with a light or heavy "
                "attack. Flail needs 18 Dexterity, Nightrider Flail 24. Chainlink Flail needs 12 Dexterity "
                "and 18 Strength.",
                ("er:weapon:13010000", "er:weapon:13000000", "er:weapon:13040000", "er:skill:125"),
            ),
            Chapter(
                "拳套与兽爪", "Fists and Beast Claws",
                "棘刺搏击手套和晨星拳套能用忍耐短暂减伤。想跳起扑击可用野兽爪，想连续追击可用红熊爪，红熊猎法最多能追加两次。",
                "Spiked Caestus and Star Fist can briefly reduce incoming damage with Endure. Beast Claw "
                "leaps into an attack. Red Bear’s Claw allows two follow-ups with Red Bear Hunt.",
                (
                    "er:weapon:21010000", "er:weapon:21080000", "er:skill:700", "er:weapon:68500000",
                    "er:skill:4070", "er:weapon:68510000", "er:skill:4080",
                ),
            ),
            Chapter(
                "钩爪绕防、跳攻和投掷", "Claws for Guards, Leaps and Throws",
                "钩爪、猎犬弯爪和猛禽钩爪的出血累积量都是60。猎犬弯爪能绕过防御，猛禽钩爪擅长空中攻击。黑夜爪的重攻击能同时掷出三支爪刃。",
                "Hookclaws, Bloodhound Claws and Raptor Talons have 60 buildup. Bloodhound Claws reach "
                "around guards and Raptor Talons favor aerial attacks. Claws of Night throws three blades "
                "with a heavy attack.",
                ("er:weapon:22000000", "er:weapon:22020000", "er:weapon:22030000", "er:weapon:22500000"),
            ),
            Chapter(
                "带刺盾牌与盾牌冲击", "Bleed Shields and Shield Bash",
                "旋角盾能提升免疫力、健壮度和理智度。侵蚀皮盾、侵蚀木盾默认无战技。想举盾前冲可选罪人盾、铁棘大盾或钉墙盾，两面大盾的出血累积量都是70。",
                "Spiralhorn Shield raises Immunity, Robustness and Focus. The two marred shields have No "
                "Skill. Shield of the Guilty, Briar Greatshield and Spiked Palisade Shield come with Shield "
                "Bash. Both greatshields have 70 buildup.",
                (
                    "er:weapon:30190000", "er:weapon:31010000", "er:weapon:31020000", "er:weapon:31170000",
                    "er:weapon:32050000", "er:weapon:32170000", "er:skill:300",
                ),
            ),
            Chapter(
                "罪人杖与鲜血荆棘", "Staff of the Guilty and Blood Thorns",
                "罪人杖的45出血累积量属于杖身。施法靠信仰加成，能强化荆棘魔法。罪恶荆棘在身边展开，最多连用三次。责罚荆棘沿地面从敌人脚下窜出。两招都会伤到自己。",
                "The staff itself has 45 buildup. Its sorceries scale with Faith and it boosts thorn "
                "sorceries. Briars of Sin surrounds you up to three times. Briars of Punishment travels "
                "along the ground. Both wound the caster.",
                ("er:weapon:33260000", "er:goods:4900", "er:goods:4910"),
            ),
            Chapter(
                "荆棘魔法的信仰要求与防具", "Faith and Gear for Thorn Sorceries",
                "罪人杖要力气 8、信仰 12。用它施展责罚荆棘要信仰 21，罪恶荆棘要 24。阿尔佩利希的两种尖帽、普通上衣和臂甲能强化荆棘魔法，轻装上衣与长裤没有注明这项加成。",
                "The Staff of the Guilty requires 8 Strength and 12 Faith. Briars of Punishment needs 21 "
                "Faith and Briars of Sin 24. Both of Alberich's hats, his regular robe and his bracers list "
                "a thorn bonus. His altered robe and trousers do not list one.",
                (
                    "er:protector:120000", "er:protector:121000", "er:protector:120100",
                    "er:protector:121100", "er:protector:120200", "er:protector:120300",
                ),
            ),
            Chapter(
                "拒绝的刺与棘刺上身", "Impenetrable Thorns and Mantle of Thorns",
                "幽影之地的两道魔法各占一格。信仰 20 时，棘刺上身让你翻滚时撞伤敌人。到 24 可用拒绝的刺从地面连续出刺，线索在保藏库四楼一带。别把两招都当成武器的出血附魔。",
                "Both DLC sorceries take one slot. With 20 Faith, Mantle of Thorns damages enemies on "
                "rolls. At 24, Impenetrable Thorns sends spikes through the ground. Look near Storehouse, "
                "Fourth Floor. Neither spell coats your weapon.",
                ("er:goods:2004910", "er:goods:2004900", "er:place:210102"),
            ),
            Chapter(
                "周围出血时提高攻击力", "Attack Boosts on Blood Loss",
                "周围有人出血时，白面具和鲜血君王的欢愉都能提高攻击力。神圣血肉吃下就会暂时提高物理攻击力和感应，附近发生出血时攻击力还会提高。",
                "White Mask and Lord of Blood’s Exultation raise attack when blood loss occurs nearby. "
                "Sacred Bloody Flesh temporarily raises physical attack and Arcane, with an extra attack "
                "boost on nearby blood loss.",
                ("er:accessory:2160", "er:protector:680000", "er:goods:2001210"),
            ),
            Chapter(
                "出血油脂与血焰刀刃", "Blood Grease and Bloodflame Blade",
                "流浪战士的制作笔记【６】能解锁出血油脂，根脂和血蔷薇各用一个。加一条绳索做成附绳版，涂得快、持续短。血焰刀刃需信仰12、感应10，能让右手武器命中后短暂继续累积出血。",
                "Nomadic Warrior’s Cookbook [6] unlocks Blood Grease from one Root Resin and one Bloodrose. "
                "Add String for a faster, shorter coating. Bloodflame Blade needs 12 Faith and 10 Arcane and "
                "causes brief buildup after right-hand weapon hits.",
                (
                    "er:goods:9302", "er:goods:1440", "er:goods:1540", "er:goods:20775", "er:goods:20723",
                    "er:goods:15400", "er:goods:6320",
                ),
            ),
            Chapter(
                "出血箭、弩箭与飞刀", "Bloodbone Arrows, Bolts and Kukri",
                "流浪战士的制作笔记【６】也能解锁兽骨出血箭和弩箭。每批十支用一朵血蔷薇，箭用三份细小兽骨，弩箭只用两份。附箭羽版另加拨风羽毛。不带弓弩也能掷廓尔喀弯刀，出手较慢。",
                "The same cookbook unlocks bloodbone ammunition. Ten arrows take one Bloodrose and three "
                "Thin Beast Bones, ten bolts just two bones and one rose. Add a Flight Pinion for fletching. "
                "Kukri is a slower thrown option.",
                (
                    "er:weapon:50310000", "er:weapon:50300000", "er:weapon:52150000", "er:goods:15340",
                    "er:goods:15060", "er:goods:1730",
                ),
            ),
            Chapter(
                "做苍蝇壶先备哪种壶", "Containers for Fly Pots",
                "拿到工具皮袋后，给苍蝇壶和附绳苍蝇壶留出龟裂壶，给大苍蝇壶留出大龟裂壶。投出后空壶可以再用，下一次制作仍需另备材料。",
                "With the Crafting Kit, reserve Cracked Pots for Swarm Pots and Roped Fly Pots, and Hefty "
                "Cracked Pots for Hefty Fly Pots. The containers are reusable. Gather fresh ingredients to "
                "refill them.",
                ("er:goods:8500", "er:goods:9500", "er:goods:2009500"),
            ),
            Chapter(
                "苍蝇壶、附绳壶与大苍蝇壶", "Swarm Pots and Hefty Fly Pots",
                "流浪战士的制作笔记【２４】解锁苍蝇壶，蘑菇与和血排泄物各用一份。再加绳索可做成往后投的附绳版。大维壶师的制作笔记【１０】解锁大苍蝇壶，苍蝇霉、鲜血孤挺花各用两份。",
                "Nomadic Warrior’s Cookbook [24] uses one Mushroom and one Blood-Tainted Excrement for a "
                "Swarm Pot. Add String to throw backward. Greater Potentate’s Cookbook [10] uses two Fly "
                "Mold and two Sanguine Amaryllis for a Hefty Fly Pot.",
                (
                    "er:goods:340", "er:goods:470", "er:goods:9391", "er:goods:20760", "er:goods:20831",
                    "er:goods:2000340", "er:goods:2009315", "er:goods:2015040", "er:goods:2020012",
                ),
            ),
            Chapter(
                "血焰刀刃用哪枚圣印记", "Casting Bloodflame Blade",
                "右手拿能附魔的武器，左手拿圣印记。指头圣印记要力气 4、信仰 10，龙飨印记要信仰和感应各 10。血焰刀刃占一格，用 20 点专注值。龙飨印记的流派加成只看龙飨祷告。",
                "Keep an enchantable weapon on the right and a seal on the left. The Finger Seal needs 4 "
                "Strength and 10 Faith. The Dragon Communion Seal needs 10 Faith and Arcane and specializes "
                "in Dragon Communion. Bloodflame Blade takes one slot and 20 FP.",
                ("er:weapon:34000000", "er:weapon:34080000", "er:goods:9101"),
            ),
            Chapter(
                "血焰祷告的信仰与感应", "Faith and Arcane for Blood Incantations",
                "血焰爪痕需要信仰 13、感应 15。鲜血君王的追忆可换授血，要求提高到信仰 14、感应 17。安帕赫的狂刃则要信仰 19、感应 27。双指的传说补信仰，外在神祇的传说补感应。",
                "Bloodflame Talons takes 13 Faith and 15 Arcane. Bloodboon from the Remembrance of the "
                "Blood Lord needs 14 and 17. Furious Blade of Ansbach needs 19 and 27. The Two Fingers "
                "Heirloom raises Faith, the Outer God Heirloom Arcane.",
                ("er:goods:2955", "er:accessory:1090", "er:accessory:8020"),
            ),
            _CASTING_GEAR,
            Chapter(
                "蝇群与血焰祷告", "Swarm of Flies and Bloodflame",
                "信仰11、感应16能用蝇群远攻，每次用14专注值。近身可用血焰爪痕连续引爆，或用安帕赫的狂刃冲近敌人，蓄力能增加斩击次数。授血则能边走边向前喷洒血焰。",
                "Swarm of Flies needs 11 Faith and 16 Arcane and costs 14 FP. Repeat Bloodflame Talons up "
                "close or charge Furious Blade of Ansbach for extra cuts as you close in. Bloodboon sprays "
                "bloodflame while moving.",
                ("er:goods:7210", "er:goods:6300", "er:goods:2006300", "er:goods:6310"),
            ),
            Chapter(
                "减少自己的出血积累", "Clearing Your Own Blood Loss Gauge",
                "野兽健壮消耗 10 点专注值，要求信仰 9，记得另看圣印记的要求。健壮角饰品能提高抵抗力。也可按流浪战士的第七本笔记，用赫帕草、洞窟苔藓和章鱼卵各 1 份制作出血苔药。",
                "Bestial Constitution costs 10 FP at 9 Faith. Check your seal's requirements too. Stalwart "
                "Horn Charms raise robustness. Nomadic Warrior's Cookbook [7] uses one each of Herba, Cave "
                "Moss and Land Octopus Ovary for Stanching Boluses.",
                (
                    "er:goods:6850", "er:accessory:1160", "er:accessory:1161", "er:accessory:7040",
                    "er:goods:910", "er:goods:9305", "er:goods:20690", "er:goods:20840", "er:goods:15140",
                ),
            ),
            Chapter(
                "罪人杖与打刀的锻造石", "Standard Upgrades for Staff and Katana",
                "罪人杖、指头圣印记和打刀用普通锻造石。每档覆盖三级，锻造石【８】用到 +24，再用古龙岩锻造石升到 +25。",
                "Use regular Smithing Stones for the Staff of the Guilty, Finger Seal and Uchigatana. Each "
                "grade covers three levels through +24. Use an Ancient Dragon Smithing Stone for +25.",
                _SMITHING_STONES,
            ),
            Chapter(
                "龙飨印记与尸山血海的失色锻造石", "Somber Upgrades for the Seal and Rivers of Blood",
                "龙飨印记和尸山血海都走失色强化，前九级按目标等级找同编号的失色锻造石。从 +9 升到 +10 用古龙岩失色锻造石。",
                "The Dragon Communion Seal and Rivers of Blood use the matching numbered Somber Smithing "
                "Stone through +9. The final step to +10 takes a Somber Ancient Dragon Smithing Stone.",
                _SOMBER_STONES,
            ),
        ),
        target=0,
    ),
    Collection(
        "holy-undead", "圣属性与死诞者克制", "Holy Damage and Those Who Live in Death",
        "要阻止死诞者复活，可用圣律剑刃、纠死圣律、圣水壶或圣律壶完成击杀。单凭武器的圣属性攻击力，无法判断它能否阻止复活。",
        "To prevent revival, finish Those Who Live in Death with Order’s Blade, Litany of Proper Death, Holy "
        "Water Pots or Sacred Order Pots. Holy damage alone does not guarantee this effect.",
        (
            Chapter(
                "黄金墓碑与紧密孪生剑", "Golden Epitaph and the Inseparable Sword",
                "亚雷萨英雄墓地附近可找到黄金墓碑，需力气12、灵巧10、信仰14。哀悼墓碑让附近队友也获得圣律力量，对死诞者尤其有效。紧密孪生剑需力气和灵巧各18、信仰20，能用神圣刀刃放出剑光。",
                "Golden Epitaph needs 12 Strength, 10 Dexterity and 14 Faith. Last Rites aids nearby allies "
                "and excels against Those Who Live in Death. Inseparable Sword needs 18 Strength and "
                "Dexterity and 20 Faith and fires a blade of gold with Sacred Blade.",
                ("er:weapon:2070000", "er:skill:1053", "er:weapon:2090000", "er:skill:201"),
            ),
            Chapter(
                "圣律与共享圣律", "Sacred Order and Shared Order",
                "两种战灰都能装在可换战技的近战武器上，对死诞者增伤。圣律强化手中武器，大树矛自带这招。共享圣律还会强化附近队友的武器。",
                "Both Ashes fit customizable melee weapons and deal extra damage to Those Who Live in Death. "
                "Sacred Order blesses your weapon and comes on Treespear. Shared Order also blesses nearby "
                "allies’ weapons.",
                ("er:gem:60400", "er:skill:604", "er:weapon:17070000", "er:gem:60500", "er:skill:605"),
            ),
            Chapter(
                "阻止复活的两种祷告", "Incantations That Prevent Revival",
                "“狩猎死亡”Ｄ以3000卢恩出售圣律剑刃，智力、信仰各13可强化右手武器。纠死圣律售价2500卢恩，两项各需17，能攻击四周。用这两招击杀的死诞者不会复活。",
                "Learn both from D, Hunter of the Dead. Order’s Blade enchants the right-hand weapon for 22 "
                "FP at 13 Intelligence and Faith. Litany of Proper Death hits around you for 17 FP at 17 in "
                "both. Either can prevent revival on a kill.",
                ("er:goods:6770", "er:goods:6750", "er:npc:131900"),
            ),
            Chapter(
                "智力和信仰各 13 时的圣印记", "A Seal for Order's Blade at 13 Intelligence and Faith",
                "力气到 4 就能用指头圣印记施展圣律剑刃，右手拿能附魔的兵器。智力和信仰都到 17 后，可换上黄金律法圣印记施展纠死圣律。差一点智力或信仰时，可分别用观星少女的传说或双指的传说补足。",
                "At 13 Intelligence and Faith, use the Finger Seal with 4 Strength and an enchantable "
                "right-hand weapon. At 17 in both attributes you can equip the Golden Order Seal and cast "
                "Litany of Proper Death.",
                (
                    "er:weapon:34000000", "er:goods:9101", "er:place:630002", "er:accessory:1080",
                    "er:accessory:1090",
                ),
            ),
            Chapter(
                "圣水壶与向后投掷", "Holy Water Pots and Backward Throws",
                "传道士的制作笔记【１】解锁两种圣水壶。备好龟裂壶，用蘑菇、褪色金轮草各一个。加一条绳索就能做成向后丢的附绳版。两种都消耗专注值，击杀死诞者能阻止复活。",
                "Missionary’s Cookbook [1] unlocks both pots. Use a Cracked Pot with one Mushroom and one "
                "Tarnished Golden Sunflower. Add String for a backward throw. Both cost FP and prevent "
                "revival on a kill.",
                (
                    "er:goods:350", "er:goods:510", "er:goods:9361", "er:goods:9500", "er:goods:20760",
                    "er:goods:20685", "er:goods:15400",
                ),
            ),
            Chapter(
                "圣律壶与黄金百足", "Sacred Order Pots and Golden Centipedes",
                "圣律壶用仪式壶，消耗专注值造成大幅圣属性伤害，击杀死诞者也能阻止复活。传道士的制作笔记【５】解锁配方，需两个蘑菇、一株金轮草和一只黄金百足。教堂旁可找黄金百足。",
                "Sacred Order Pots use a Ritual Pot and FP for heavy holy damage and prevent revival on a "
                "kill. Missionary’s Cookbook [5] unlocks the recipe with two Mushrooms, one Golden Sunflower "
                "and one Golden Centipede. Look near churches for centipedes.",
                ("er:goods:351", "er:goods:9363", "er:goods:9501", "er:goods:20683"),
            ),
            Chapter(
                "艾珀莉亚与黑铁武器", "Euporia and Black Steel Weapons",
                "艾珀莉亚击伤死诞者不会恢复光辉。对其他敌人积攒的光辉越多，漩涡越强，发动后光辉就会耗尽。黑铁双头剑和黑铁大锤附加圣属性时有额外加成，大锤还能在防御反击时释放祷告力量。",
                "Striking Those Who Live in Death does not restore Euporia’s luster. More luster makes its "
                "vortex stronger and the skill spends it all. Both Black Steel weapons benefit from added "
                "holy damage. The greathammer releases power on guard counters.",
                ("er:weapon:10500000", "er:skill:5270", "er:weapon:10510000", "er:weapon:12520000"),
            ),
            Chapter(
                "神圣砥石刀与神圣刀刃", "Sacred Affinity and Sacred Blade",
                "城寨一楼附近可找到神圣砥石刀，让合适的物理、黄金系战灰也能选神圣属性。神圣刀刃可装在软鞭、拳头、钩爪以外的近战武器上，放出剑光后仍有短暂圣属性加成。米凯拉骑士剑自带这招。",
                "Use the Whetstone Knife at a site of grace. The Sanctified Whetblade adds Sacred to "
                "compatible physical and golden Ashes. Sacred Blade leaves a brief holy buff after firing. "
                "It excludes whips, fists and claws and comes on Miquellan Knight’s Sword.",
                ("er:goods:8972", "er:goods:8590", "er:gem:20100", "er:weapon:2200000"),
            ),
            Chapter(
                "长柄光环与双头剑突击", "Polearm Rings and Twinblade Charges",
                "大矛以外的长柄武器能用神圣光环连续远攻。熔炉百相之羽适用于剑和可突刺的长柄武器，特大型除外。装在双头剑上，飞身突击就会变成回旋攻击。",
                "Sacred Ring of Light fires repeatedly from polearms except great spears. Crucible Wings "
                "fits swords and thrusting polearms except colossal weapons. Twinblades turn the aerial "
                "charge into a spin.",
                ("er:gem:22200", "er:skill:222", "er:gem:200100", "er:skill:2001"),
            ),
            Chapter(
                "斧槌回血与黄金大地", "Healing Strikes and Golden Land",
                "斧、槌用祈祷一击命中能给周围队友回血。大斧、大槌、大矛和特大型武器可用黄金大地，引爆后接重攻击横扫。力气35就能挥动自带黄金大地的巨型棍棒。",
                "Prayerful Strike heals nearby allies on a hit with axes or hammers. Golden Land fits "
                "greataxes, great hammers, great spears and colossal weapons. Follow its blast with a heavy "
                "sweep. Great Club has it built in at 35 Strength.",
                ("er:gem:20800", "er:skill:208", "er:gem:21300", "er:skill:213", "er:weapon:23020000"),
            ),
            Chapter(
                "跳落震击与地面兽爪", "Leaping Slams and Ground Claws",
                "黄金坠落震击能装在近战武器上，向前跳落时引发冲击波。化身仪式杖自带黄金树坠落震击。兽爪大锤敲地掀起五道兽爪，影轮草大花砸下后还能再追击两次。",
                "Golden Slam gives melee weapons a leaping shockwave. Staff of the Avatar has Erdtree Slam. "
                "Beastclaw Greathammer tears up the ground with five claws. Shadow Sunflower Blossom allows "
                "two more slams.",
                (
                    "er:gem:50700", "er:skill:507", "er:weapon:23070000", "er:skill:1193", "er:weapon:12150000",
                    "er:skill:1044", "er:weapon:23510000", "er:skill:5160",
                ),
            ),
            Chapter(
                "黄金格挡、无敌与圣域", "Golden Parry, Invulnerability and Holy Ground",
                "小盾和中盾能用黄金格挡隔开一点距离弹开攻击。各类盾牌都能装无敌或圣域，前者短暂无敌，后者让范围内的队友持续回血、提高防御。黄金树大盾能以黄金式奉还反击魔法和祷告。",
                "Golden Parry works at a distance on small and medium shields. Other shield options include "
                "brief invulnerability or Holy Ground for healing and defense. Erdtree Greatshield can "
                "return spells with Golden Retaliation.",
                (
                    "er:gem:30700", "er:skill:307", "er:gem:70100", "er:skill:701", "er:gem:70200", "er:skill:702",
                    "er:weapon:32080000", "er:skill:1196",
                ),
            ),
            Chapter(
                "黄金树立誓与双剑连击", "Golden Vow and Paired Sword Combos",
                "黄金树立誓能提高自己和附近队友的攻击力、防御力。黄金戟自带这招，需力气30、灵巧14、信仰12。仪式直剑的黄金剑技给两把剑附加圣属性，生效时重攻击改为双剑连击。",
                "Golden Vow boosts attack and defense for you and nearby allies. Golden Halberd comes with "
                "it and needs 30 Strength, 14 Dexterity and 12 Faith. Golden Tempering adds holy damage to "
                "Ornamental Straight Sword and enables paired heavy combos.",
                ("er:gem:60300", "er:skill:603", "er:weapon:18080000", "er:weapon:2060000", "er:skill:1052"),
            ),
            Chapter(
                "黄金树立誓的祷告与道具", "Golden Vow as an Incantation or Item",
                "想保留武器原有的战技，可在赐福记忆同名祷告，需信仰 25、一格记忆和 47 点专注值。幽影之地还有道具版，按战场神父的第三本笔记，用 1 片赐福骨片和 2 朵影轮草制作。",
                "To keep your weapon skill, memorize Golden Vow at a site of grace. The incantation takes "
                "25 Faith, one slot and 47 FP. The DLC item in Battlefield Priest's Cookbook [3] uses one "
                "Blessed Bone Shard and two Shadow Sunflowers.",
                (
                    "er:goods:6600", "er:goods:2003170", "er:goods:2009339", "er:goods:2020031",
                ),
            ),
            Chapter(
                "增强圣伤与削弱圣防", "Boosting Holy Damage and Lowering Defenses",
                "光明剑提升自己的圣属性攻击力，黑暗剑降低敌人的圣属性减伤率。百智权杖会连自己的魔力、圣属性减伤率一起降低。圣对蝎提高圣伤也会降低减伤率，带圣破露滴可调进灵药暂时提高圣伤。",
                "Sword of Light boosts your holy attack. Sword of Darkness lowers enemy holy negation. "
                "Knowledge Above All lowers magic and holy negation even for you. Sacred Scorpion Charm "
                "trades defense for holy attack. The cracked tear gives a temporary boost.",
                (
                    "er:weapon:2550000", "er:skill:5020", "er:weapon:2560000", "er:skill:5030",
                    "er:weapon:11110000", "er:skill:1182", "er:accessory:2030", "er:goods:11031", "er:goods:250",
                ),
            ),
            Chapter(
                "秘文剑与秘文帕塔剑", "Coded Sword and Cipher Pata",
                "两把都只造成圣属性伤害，战技同名，动作却不同。信仰20可用秘文剑延长剑身大范围横斩，信仰30可用秘文帕塔剑向前突刺，两招都无法防御。",
                "Both deal purely holy damage. Unblockable Blade extends the Coded Sword for a wide sweep at "
                "20 Faith. Cipher Pata needs 30 Faith and lunges with a thrust. Both bypass guards.",
                ("er:weapon:2110000", "er:weapon:21130000", "er:skill:1054"),
            ),
            Chapter(
                "黑刀、使命短刀与哨兵火把", "Black Knife, Blade of Calling and Sentry’s Torch",
                "哨兵火把能照出隐藏身影的刺客。使命短刀跃起放出圣属性刀刃。黑刀射出死亡刀刃，玛利喀斯的黑剑插地形成刀阵，后两招都能削减血量上限并让对手持续掉血。",
                "Sentry’s Torch reveals hidden assassins. Blade of Calling fires a holy blade in midair. "
                "Black Knife’s projectile and Maliketh’s ground attack reduce maximum HP and drain health.",
                (
                    "er:weapon:1010000", "er:skill:1036", "er:weapon:4020000", "er:skill:1038",
                    "er:weapon:1160000", "er:skill:1037", "er:weapon:24070000", "er:goods:8705",
                ),
            ),
            Chapter(
                "黄金律法大剑与神躯化剑", "Greatsword Waves and Hammer Leaps",
                "黄金律法大剑先引爆，再次发动才放出光波。神躯化剑一挥就能让波动向前呈扇形扩散。玛莉卡的石槌跳起向下猛砸。黄金律法连枷发动因果之怒后，受伤越多，第二次发动威力越大。其获取途径尚未确认。",
                "Golden Order Greatsword releases a wave on the second input after a blast. Sacred Relic "
                "Sword sweeps a wide fan. Marika’s Hammer leaps into a slam. Golden Order Flail’s skill "
                "grows with damage taken. Its acquisition is unconfirmed.",
                (
                    "er:weapon:3170000", "er:skill:1022", "er:weapon:3100000", "er:skill:1020",
                    "er:weapon:11150000", "er:skill:1029", "er:weapon:13510000", "er:skill:1201",
                ),
            ),
            Chapter(
                "石像鬼的黑色武器", "Gargoyle Black Weapons",
                "四把都需信仰22。黑剑能向前放出尸蜡刀刃，黑双头剑和黑戟的回旋斩可再接一击。黑斧用战吼提高攻击力，重攻击也会变成突进攻击。",
                "All four need 22 Faith. Blackblade fires Corpse Wax Cutter. Black Blades and Black Halberd "
                "can repeat Spinning Slash. Black Axe uses War Cry to boost attack and turn heavy attacks "
                "into lunges.",
                (
                    "er:weapon:3210000", "er:skill:1167", "er:weapon:10090000", "er:weapon:18160000",
                    "er:skill:103", "er:weapon:15140000", "er:skill:651",
                ),
            ),
            Chapter(
                "众使者的三种泡泡", "Envoy Bubbles",
                "众使者的笛子吹出一颗缓慢飞向目标的泡泡，长笛子让大量泡泡向目标落下，扇形笛子吹出大泡泡。扇形笛子需力气28、灵巧12、信仰24。",
                "Envoy’s Horn sends a slow bubble toward the target. Long Horn rains down many bubbles. "
                "Greathorn fires a large one and needs 28 Strength, 12 Dexterity and 24 Faith.",
                (
                    "er:weapon:11100000", "er:skill:1003", "er:weapon:12160000", "er:skill:1004",
                    "er:weapon:23030000", "er:skill:1005",
                ),
            ),
            Chapter(
                "熔炉骑士的蓄力漩涡", "Charged Crucible Vortices",
                "奥陶琵斯大剑、泥盆亚的大槌都能蓄力增强砸地威力，大槌还会引发冲击。志留亚的树矛蓄力后能向前放出风流漩涡，把敌人弹飞。",
                "Charge Ordovis’s Greatsword or Devonia’s Hammer for stronger ground slams, with an impact "
                "wave from the hammer. Siluria’s Tree can launch a charged vortex that knocks enemies away.",
                (
                    "er:weapon:3060000", "er:skill:1198", "er:weapon:23500000", "er:skill:5180",
                    "er:weapon:17020000", "er:skill:1009",
                ),
            ),
            Chapter(
                "矛阵、弯弧与光环镰刀", "Golden Spears, Arcs and Scythes",
                "尊腐骑士矛能在前方展开黄金矛阵。倒刺杖矛按住战技能连续射出弯弧，光环镰刀能反复放出光环。展翼镰刀的天使羽翼能干扰圣杯瓶恢复。后三把还自带出血。",
                "Cleanrot Spear forms a golden phalanx ahead. Hold Barbed Staff-Spear for arcs, repeat Halo "
                "Scythe for rings or use Winged Scythe to interfere with flask healing. These last three "
                "also inflict bleed.",
                (
                    "er:weapon:16040000", "er:skill:1187", "er:weapon:17520000", "er:skill:5470",
                    "er:weapon:19020000", "er:skill:1051", "er:weapon:19060000", "er:skill:1189",
                ),
            ),
            Chapter(
                "倒刺追击与金针消除效果", "Barbed Follow-ups and Dispelling Needles",
                "永罚大剑跳起下刺，没贯穿敌人时可再次发动，在身边展开倒刺。蕾妲的剑能放出十根金针，消除目标的特殊效果，也会清掉所有异常状态。",
                "Greatsword of Damnation can spread barbs on a second input if the plunge fails to impale. "
                "Leda’s Sword fires ten needles that clear special effects and all status ailments from the "
                "target.",
                ("er:weapon:3510000", "er:skill:5220", "er:weapon:67510000", "er:skill:5010"),
            ),
            Chapter(
                "黄金律法圣印记与光环祷告", "Golden Order Seal and Rings of Light",
                "黄金律法圣印记需智力、信仰各17，能强化基本主义祷告。黄金树圣印记需信仰40。光耀金面具能强化黄金律法祷告。光环用3专注值，化三光环用23，两招都会飞回。拉达冈的光环蓄力可扩大范围。",
                "Golden Order Seal scales with Intelligence and Faith and boosts fundamentalist "
                "incantations. Radiant Gold Mask also favors Golden Order spells. Discus costs 3 FP and "
                "Triple Rings 23. Both return. Charge Radagon’s Rings for a wider area.",
                (
                    "er:weapon:34060000", "er:weapon:34070000", "er:protector:1040000", "er:goods:6700",
                    "er:goods:6701", "er:goods:6710",
                ),
            ),
            Chapter(
                "折返光环与持续切割的光环", "Returning Discs and Repeated Hits",
                "光环、化三光环和拉达冈的光环分别要求智力和信仰各 13、23、31。幽影之地的相迭光环只要求信仰 36，蓄力能让它打得更久。落叶圣印记强化黄金光环祷告，要力气 8、信仰 27。",
                "Discus of Light, Triple Rings of Light and Radagon's Rings of Light require 13, 23 and 31 "
                "in both Intelligence and Faith. Multilayered Ring of Light needs 36 Faith. Charge it to "
                "prolong the hits. The Dryleaf Seal boosts rings of light and requires 8 Strength and 27 "
                "Faith.",
                ("er:goods:2006710", "er:weapon:34500000", "er:place:22000", "er:accessory:3090"),
            ),
            Chapter(
                "黑剑、艾尔登流星与米凯拉的光", "Black Blade, Elden Stars and Light of Miquella",
                "这三道祷告各占两格。信仰 46 可用黑剑的追忆换来的黑剑，50 可用艾尔登流星，72 可用神祇与王的追忆换来的米凯拉的光。光芒头冠能强化米凯拉的光。想阻止死诞者复活，优先看前面的圣律剑刃和纠死圣律。",
                "Allow two slots each for Black Blade at 46 Faith, Elden Stars at 50 and Light of Miquella "
                "at 72. The first and last are remembrance spells. Circlet of Light boosts Light of "
                "Miquella. For preventing revival, see the earlier Order incantations.",
                (
                    "er:goods:7530", "er:goods:2956", "er:goods:6720", "er:goods:2006700", "er:goods:2002907",
                    "er:protector:5272000", "er:goods:10030", "er:accessory:1140",
                ),
            ),
            Chapter(
                "怎样增强祷告和缩短咏唱", "Incantation Power and Cast Time",
                "信徒的立誓布和群聚信徒的立誓布提高祷告威力。战斗中想更快施展纠死圣律，可用拉达冈的肖像缩短咏唱。",
                "The Faithful's and Flock's Canvas Talismans boost incantations. For quicker casts of "
                "Litany of Proper Death, use Radagon Icon.",
                ("er:accessory:3040", "er:accessory:3050", "er:accessory:3070"),
            ),
            Chapter(
                "死亡闪焰与圣律疗愈", "Death Flare and Order Healing",
                "日蚀钩剑有圣属性攻击力，战技死亡闪焰还能引发死亡，再次发动会下砍引爆。自己的死亡量表升高时，智力、信仰各11可用圣律疗愈减轻累积。",
                "Eclipse Shotel has holy attack and its Death Flare can inflict Death Blight. Repeat for an "
                "exploding cut. Order Healing reduces your own buildup at 11 Intelligence and Faith.",
                ("er:weapon:7100000", "er:skill:1174", "er:goods:6780"),
            ),
            _DEATH_CURES,
            Chapter(
                "黄金树弓与兽骨圣箭", "Erdtree Bows and Holybone Arrows",
                "黄金树弓和大弓都需信仰14，分别适合圣属性箭和大箭。传道士的制作笔记【４】解锁兽骨圣箭和弩箭。做十支用两株金轮草，箭需三份细小兽骨，弩箭需两份，附箭羽版再加拨风羽毛。",
                "Both Erdtree bows need 14 Faith and favor holy arrows or greatarrows respectively. "
                "Missionary’s Cookbook [4] unlocks holybone ammo. Ten use two Golden Sunflowers and three "
                "Thin Beast Bones for arrows or two for bolts. Add a Flight Pinion for fletching.",
                (
                    "er:weapon:41030000", "er:weapon:42030000", "er:goods:9364", "er:weapon:50290000",
                    "er:weapon:50280000", "er:weapon:52130000", "er:goods:15340", "er:goods:15060",
                ),
            ),
            Chapter(
                "圣油脂与黄金油脂", "Holy and Golden Grease",
                "圣油脂也出自传道士的制作笔记【４】，用根脂、金轮草各一个。战场神父的制作笔记【１】解锁更强的黄金油脂，改用瘤脂和影轮草各一个。两种都能加绳索制成涂得快、持续短的附绳版。",
                "Missionary’s Cookbook [4] also unlocks Holy Grease using Root Resin and a Golden Sunflower. "
                "Battlefield Priest’s Cookbook [1] uses Knot Resin and a Shadow Sunflower for stronger "
                "Golden Grease. Add String to either for a faster, shorter coating.",
                (
                    "er:goods:1430", "er:goods:1530", "er:goods:20775", "er:goods:2009330", "er:goods:2001430",
                    "er:goods:2001530", "er:goods:2020004", "er:goods:2020009",
                ),
            ),
            Chapter(
                "抵挡圣属性伤害", "Defending against Holy Damage",
                "圣防护需信仰10，王之圣防护需信仰27，还能保护周围队友。想靠护符提高圣属性减伤率，可选圣龙徽护符及其强化版，幽影之地的金黄色编发提升幅度更大。",
                "Divine Fortification needs 10 Faith. Lord’s Divine Fortification needs 27 and helps nearby "
                "allies. Haligdrake Talismans raise holy negation, with Golden Braid offering a greater boost.",
                (
                    "er:goods:6480", "er:goods:6490", "er:accessory:4040", "er:accessory:4041",
                    "er:accessory:4042", "er:accessory:7120",
                ),
            ),
            Chapter(
                "抗圣肝脏干与抗圣腌制肝", "Holyproof Dried and Pickled Liver",
                "两种都能暂时减轻圣属性伤害，各用一份野兽肝。传道士的制作笔记【６】解锁肝脏干，另需五颗黄金罗亚果实、三株金轮草。"
                "集物虫的制作笔记【４】解锁效果更强的腌制肝，另需三颗拉答果实、一个蝎子肝和一株影轮草。",
                "Both use one Beast Liver for temporary holy defense. Missionary’s Cookbook [6] adds five "
                "Golden Rowa and three Golden Sunflowers. Forager Brood Cookbook [4] gives stronger "
                "protection with three Rada Fruit, one Scorpion Liver and one Shadow Sunflower.",
                (
                    "er:goods:1180", "er:goods:9313", "er:goods:15010", "er:goods:20721", "er:goods:2001150",
                    "er:goods:2009305", "er:goods:2020001", "er:goods:2015030",
                ),
            ),
            Chapter(
                "指头圣印记与落叶圣印记的锻造石", "Smithing Stones for the Finger and Dryleaf Seals",
                "指头圣印记、落叶圣印记和黑铁大锤用普通锻造石。锻造石【１】到【８】每档管三级，到 +24 后用古龙岩锻造石升到 +25。",
                "The Finger Seal, Dryleaf Seal and Black Steel Greathammer use regular Smithing Stones. "
                "Grades 1 to 8 cover three levels each. Use an Ancient Dragon Smithing Stone to go from +24 "
                "to +25.",
                _SMITHING_STONES,
            ),
            Chapter(
                "黄金律法圣印记与黄金树圣印记的失色锻造石", "Somber Stones for the Golden Order and Erdtree Seals",
                "黄金律法圣印记、黄金树圣印记和黄金墓碑都能升到 +10。前九级用对应编号的失色锻造石，最后一级用古龙岩失色锻造石。",
                "The Golden Order Seal, Erdtree Seal and Golden Epitaph reach +10. Match the Somber "
                "Smithing Stone number to the next level through +9 and finish with a Somber Ancient Dragon "
                "Smithing Stone.",
                _SOMBER_STONES,
            ),
        ),
        target=0,
    ),
    Collection(
        "ghostflame", "灵火与死亡魔法", "Ghostflame and Death Sorceries",
        "近战用死亡钩棒点燃灵火，远攻可用怨魂追敌或让融泥落地起火。手杖施展的死亡魔法多要兼顾智力和信仰，灵火吐息则需要信仰和感应。",
        "At 11 Intelligence, Death’s Poker sends ghostflame along the ground with a light follow-up. Use a "
        "heavy follow-up for an explosion, or cast Explosive Ghostflame with a staff.",
        (
            Chapter(
                "迸发灵火与施法手杖", "Explosive Ghostflame and Casting Staves",
                "击败化圣雪原的死亡仪式鸟可获得迸发灵火。智力42、信仰30时，消耗29专注值插杖引爆四周。死王子杖以智力和信仰加成，强化死亡魔法。想兼用祷告可选无上远方杖。",
                "Defeat the Death Rite Bird in the Consecrated Snowfield for Explosive Ghostflame. It costs "
                "29 FP at 42 Intelligence and 30 Faith. Prince of Death’s Staff scales with both and boosts "
                "death sorceries. Staff of the Great Beyond also casts incantations.",
                ("er:goods:5010", "er:weapon:33180000", "er:weapon:33510000", "er:npc:904980600"),
            ),
            Chapter(
                "智力或信仰不足 25 时怎么选杖", "Staves Below 25 Intelligence and Faith",
                "死王子杖要求力气 6、智力和信仰各 18。若刚达到召唤怨魂的智力 16、信仰 14，力气 6 就能用辉石杖施展。要改用无上远方杖兼顾祷告，则要力气 7、智力和信仰各 25。",
                "The Prince of Death's Staff needs 6 Strength and 18 Intelligence and Faith. At "
                "Rancorcall's 16 Intelligence and 14 Faith, use the Glintstone Staff with 6 Strength. The "
                "Staff of the Great Beyond casts both kinds of spell at 7 Strength and 25 in both casting "
                "attributes.",
                ("er:weapon:33000000", "er:goods:9101", "er:accessory:1080", "er:accessory:1090"),
            ),
            Chapter(
                "死亡钩棒与灵火火把", "Death’s Poker Follow-ups",
                "盖利德的死亡仪式鸟会掉落死亡钩棒。持用需力气15、灵巧17、智力11，点燃灵火后接轻攻击让火沿地面延伸，接重攻击引爆。灵火火把需智力14，和钩棒一样自带65冻伤累积量。",
                "The Death Rite Bird in Caelid drops Death’s Poker. It needs 15 Strength, 17 Dexterity and "
                "11 Intelligence and has 65 frost buildup. Follow Ghostflame Ignition with a light attack "
                "for a trail or a heavy attack for a blast.",
                ("er:weapon:3200000", "er:skill:1048", "er:weapon:24050000"),
            ),
            Chapter(
                "把唤起灵火装上剑或矛", "Ghostflame Call on Swords and Spears",
                "幽影之地的死亡仪式鸟会掉落唤起灵火。战灰可赋予寒冷属性，接轻攻击放出地火，接重攻击引爆。长剑、打刀、长矛都能装，小型武器、双头剑和反手剑除外。",
                "Ghostflame Call offers Cold affinity and the same light trail or heavy blast. Longsword, "
                "Uchigatana and Pike can take it. Small weapons, twinblades and backhand blades are excluded.",
                ("er:gem:422000", "er:skill:4220", "er:weapon:2000000", "er:weapon:9000000", "er:weapon:16070000"),
            ),
            Chapter(
                "赫芬尖塔剑与死亡仪式矛", "Helphen’s Steeple and Death Ritual Spear",
                "赫芬尖塔剑需智力22，毁灭灵火能让剑身缠上造成魔力伤害的灵火。死亡仪式矛需智力18，唤矛仪式会从空中降下成片灵矛。",
                "Helphen’s Steeple needs 22 Intelligence and coats its blade with magic-damaging ghostflame. "
                "Death Ritual Spear needs 18 and calls down spears from above.",
                ("er:weapon:3130000", "er:skill:1021", "er:weapon:16120000", "er:skill:1024"),
            ),
            Chapter(
                "召唤怨魂与古老死亡怨魂", "Rancorcall and Ancient Death Rancor",
                "召唤怨魂需智力16、信仰14，每次用12专注值。古老死亡怨魂需智力34、信仰24，用21专注值召出更多怨魂。两招都会追踪敌人，蓄力可增强威力，葛孚雷的肖像还能强化蓄力施法。",
                "Rancorcall needs 16 Intelligence and 14 Faith for 12 FP. Ancient Death Rancor needs 34 "
                "Intelligence and 24 Faith for 21 FP and summons more spirits. Both track enemies and gain "
                "power when charged.",
                ("er:goods:5000", "er:goods:5001", "er:accessory:3090"),
            ),
            Chapter(
                "灵魂光环与守墓鸟头盔", "Rings of Spectral Light and Gravebird Helm",
                "卡罗隐藏墓地附近可找到灵魂光环。智力24、信仰18可用，消耗14专注值。光环造成魔力伤害并累积冻伤，蓄力可增强威力。守墓鸟头盔专门强化这招，黑羽铠甲强化的是跳跃攻击。",
                "Find Rings of Spectral Light near Charo’s Hidden Grave. It costs 14 FP at 24 Intelligence "
                "and 18 Faith. Charge the rings for more power. They deal magic damage and build frost. "
                "Gravebird Helm boosts them. The Blackquill Armor boosts jump attacks.",
                ("er:goods:2005000", "er:protector:5230000", "er:protector:5230100"),
            ),
            Chapter(
                "融泥块与融泥漩", "Mass and Vortex of Putrescence",
                "两招都在命中后向周围放出灵火。大洞中段附近可找到融泥块，需智力28、信仰22，消耗41专注值，能蓄力增强威力。融泥漩需智力32、信仰26，用29专注值放出多个漩涡。",
                "Both release ghostflame on impact. Mass needs 28 Intelligence and 22 Faith and costs 41 FP "
                "for a chargeable lump. Vortex needs 32 Intelligence and 26 Faith and sends out multiple "
                "swirls for 29 FP.",
                ("er:goods:2006210", "er:goods:2006200", "er:place:220003"),
            ),
            Chapter(
                "融泥骑士的追忆换什么", "Putrescent Knight’s Remembrance",
                "一份融泥的追忆可换融泥漩或融泥大柴刀。大柴刀需力气28、灵巧10、感应15，自带55冻伤累积量。回旋断首有精力就能继续追击，接重攻击则会跳起回旋。",
                "One Remembrance of Putrescence buys Vortex or Putrescence Cleaver. The cleaver needs 28 "
                "Strength, 10 Dexterity and 15 Arcane and has 55 frost buildup. Repeat Spinning Guillotine "
                "while stamina lasts or follow with a heavy leaping spin.",
                ("er:weapon:8500000", "er:skill:5080", "er:goods:2002910", "er:npc:905020000"),
            ),
            Chapter(
                "提比亚的唤声与罗泽司的斧", "Tibia’s Summons and Rosus’ Axe",
                "魔法提比亚的唤声需智力28、信仰20，用17专注值召出三名迷途者，从远处攻击。罗泽司的斧需力气18、灵巧10、智力18，战技能叫来三名死者配合挥斧攻击。",
                "Tibia’s Summons needs 28 Intelligence and 20 Faith and calls three lost souls for 17 FP. "
                "Rosus’ Axe needs 18 Strength, 10 Dexterity and 18 Intelligence and summons three dead to "
                "strike alongside you.",
                ("er:goods:5030", "er:weapon:14120000", "er:skill:1185"),
            ),
            Chapter(
                "制作提比亚的唤声", "Crafting Call of Tibia",
                "道具版提比亚的唤声消耗专注值，在命中处召出一位迷途者，回旋横扫三次。取得提比亚的制作笔记后，用一个守墓者头盖骨、三只墓地铃虫和一块人骨碎片制作。石棺旁能找到铃虫。",
                "The crafted Call of Tibia spends FP to summon one spirit that sweeps three times at the "
                "impact point. Tibia’s Cookbook unlocks it with one Grave Keeper’s Brainpan, three Grave "
                "Crickets and one Human Bone Shard. Look for crickets near coffins.",
                ("er:goods:2003150", "er:goods:2009337", "er:goods:2020018", "er:goods:2020022", "er:goods:15100"),
            ),
            Chapter(
                "菲雅烟雾与死亡雷击", "Fia’s Mist and Death Lightning",
                "菲雅烟雾只对褪色者有效，需智力23、信仰18，能边走边施展，蓄力扩大范围。死亡雷击是信仰47的祷告，用死龙的追忆交换，蓄力能延长落雷时间。两招都会累积死亡量表。",
                "Fia’s Mist only affects Tarnished. It needs 23 Intelligence and 18 Faith, works while "
                "walking and spreads wider when charged. Trade the Lichdragon remembrance for Death "
                "Lightning, a 47 Faith incantation. Charging prolongs the storm. Both build Death Blight.",
                ("er:goods:5020", "er:goods:5040", "er:goods:2960"),
            ),
            Chapter(
                "日蚀钩剑与死亡防护", "Eclipse Shotel and Death Blight Defense",
                "日蚀钩剑需灵巧25、信仰30。死亡闪焰能给武器缠上死王子的火焰，引发死亡，再次发动可下砍引爆。自己死亡量表升高时，智力、信仰各11就能用圣律疗愈减轻累积。",
                "Eclipse Shotel needs 25 Dexterity and 30 Faith. Death Flare imbues the weapon with Death "
                "Blight and can explode on a second input. Order Healing reduces your own buildup at 11 "
                "Intelligence and Faith.",
                ("er:weapon:7100000", "er:skill:1174", "er:goods:6780"),
            ),
            _DEATH_CURES,
            Chapter(
                "圣律疗愈的印记与抗死度", "A Seal for Order Healing and Protection from Blight",
                "智力和信仰各 11 时，用力气 4、信仰 10 的指头圣印记就能施展圣律疗愈。想先提高抗死度，可选死王子的脓疮或死王子的恶性脓疮。",
                "At 11 Intelligence and Faith, cast Order Healing with a Finger Seal, which needs 4 "
                "Strength and 10 Faith. The Prince of Death's Pustule and Prince of Death's Cyst raise "
                "vitality.",
                ("er:weapon:34000000", "er:accessory:1190", "er:accessory:1191"),
            ),
            Chapter(
                "龙飨祷告的灵火吐息", "Ghostflame Breath and Dragon Communion",
                "灵火吐息可在龙飨大祭坛获得，需要信仰23、感应15，消耗36专注值。跳跃时也能喷吐，蓄力可延长吐息时间。龙飨印记能强化这类祷告。",
                "Ghostflame Breath is available at the Grand Altar of Dragon Communion. It needs 23 Faith "
                "and 15 Arcane and costs 36 FP. Cast while jumping or charge for a longer breath. Dragon "
                "Communion Seal boosts these incantations.",
                ("er:goods:2007020", "er:weapon:34080000", "er:npc:163000", "er:npc:905860600"),
            ),
            Chapter(
                "灵火吐息与死亡雷击用哪枚印记", "Seals for Ghostflame Breath and Death Lightning",
                "龙心脏用来换龙飨祷告，龙飨印记需要信仰、感应各 10。想切到死亡雷击，碎石圣印记要求力气 4、信仰 18，强化的是王城古龙信仰祷告。死亡雷击占两格，与一格的灵火吐息合带要留三格。",
                "Offer Dragon Hearts for communion incantations. Their seal needs 10 Faith and Arcane. The "
                "Gravel Stone Seal boosts Dragon Cult incantations at 4 Strength and 18 Faith. Reserve "
                "three slots for Death Lightning and Ghostflame Breath together.",
                ("er:goods:10060", "er:weapon:34030000", "er:goods:10030", "er:accessory:1140"),
            ),
            Chapter(
                "融泥漩和灵火吐息的记忆安排", "Combining Vortex and Breath",
                "融泥漩要两格，迸发灵火和灵火吐息各要一格。三招一起带共用四格。蓝露滴圣杯瓶与恩惠蓝露滴护符能补专注值。源辉石刀减少施法消耗，但会降低血量上限。",
                "Vortex of Putrescence takes two slots. Explosive Ghostflame and Ghostflame Breath take one "
                "each, for four in all. A Cerulean Flask or Blessed Blue Dew Talisman restores FP. "
                "Primal Glintstone Blade cuts spell FP costs in exchange for maximum "
                "HP.",
                ("er:accessory:3080", "er:goods:1051", "er:accessory:8000"),
            ),
            _CASTING_GEAR,
            Chapter(
                "守墓鸟与坠鹰军团骨灰", "Gravebird and Fallen Hawks Ashes",
                "守墓鸟会飞起喷吐灵火。五名大盾士兵能牵制敌人，从后方投出灵火。三名操弓士兵会相互发信号，一起射出寒冷的灵火箭。",
                "Gravebird flies and breathes ghostflame. Five greatshield soldiers pin enemies down and "
                "throw ghostflame from the rear. Three archers signal each other to fire volleys of cold "
                "ghostflame arrows.",
                ("er:goods:2202000", "er:goods:248000", "er:goods:249000"),
            ),
            Chapter(
                "怨魂壶与大怨魂壶", "Rancor Pots and Hefty Rancor Pots",
                "两种壶都消耗专注值，怨魂会追敌。流浪战士的制作笔记【９】解锁怨魂壶，龟裂壶里放两朵墓地紫花和一块人骨碎片。大维壶师的制作笔记【１４】解锁大怨魂壶，大龟裂壶里放三份白肉蘑菇和两朵灵火花。",
                "Both cost FP and release tracking spirits. Nomadic Warrior’s Cookbook [9] uses a Cracked "
                "Pot, two Grave Violets and one Human Bone Shard. Greater Potentate’s Cookbook [14] uses a "
                "Hefty Cracked Pot, three Whiteflesh Mushrooms and two Ghostflame Blooms.",
                (
                    "er:goods:650", "er:goods:9343", "er:goods:9500", "er:goods:20654", "er:goods:2000650",
                    "er:goods:2009321", "er:goods:2009500", "er:goods:2020003", "er:goods:2020021",
                ),
            ),
            Chapter(
                "连枷、剑戟与弓的怨魂战技", "Rancor Skills on Flail, Sword, Glaive and Bow",
                "家族头连枷摇出追敌的怨魂群。灵魂剑和灵魂剑刃戟边旋身斩击边召出怨魂，再次发动还可追击。骸骨弓的怨魂射击能连续发射追踪箭。",
                "Family Heads calls tracking spirits. Spirit Sword and Spirit Glaive summon spirits while "
                "spinning and can follow with another strike. Bone Bow’s Rancor Shot fires successive homing "
                "arrows.",
                (
                    "er:weapon:13020000", "er:skill:1184", "er:weapon:7500000", "er:weapon:18500000",
                    "er:skill:5250", "er:weapon:40500000", "er:skill:5600",
                ),
            ),
            Chapter(
                "拉卡德的怨魂与守护灵", "Rykard’s Rancor and Watchful Spirit",
                "拉卡德的怨魂需智力40、信仰18，沿飞行轨迹延迟爆炸。守护灵是信仰26的祷告，会跟着施法者多次放出怨魂。编绳长袍能强化守护灵和带角幼子像召出的怨魂。",
                "Rykard’s Rancor needs 40 Intelligence and 18 Faith and leaves delayed explosions. Watchful "
                "Spirit is a 26 Faith incantation that follows you and repeatedly fires spirits. Braided "
                "Cord Robe strengthens it and Horned Bairn’s spirits.",
                ("er:goods:4830", "er:goods:2007600", "er:goods:2003130", "er:protector:5070100"),
            ),
            Chapter(
                "召咒魂铃与恶兆幼子像", "Wraith Calling Bell and Omen Bairns",
                "召咒魂铃能连续摇动，用专注值召来徘徊的咒魂。恶兆幼子像释放追踪敌人的咒魂，王室恶兆幼子像能一次释放更多。",
                "Spend FP to ring Wraith Calling Bell repeatedly for wandering wraiths. Omen Bairn sends out "
                "tracking wraiths, and Regal Omen Bairn releases more at once.",
                ("er:goods:3080", "er:goods:3010", "er:goods:3011"),
            ),
            Chapter(
                "死之鸟装备与低血量护符", "Deathbird Gear and Low-HP Talismans",
                "活祭品斧能在打倒敌人时少量恢复专注值。血量偏低时，双鸟鸢形盾会略微提高攻击和防御。红羽七刃剑侧重攻击，蓝羽七刃剑侧重防御。",
                "Sacrificial Axe restores a little FP on kills. At low HP, Twinbird Kite Shield slightly "
                "raises attack and defense. Red-Feathered Branchsword raises attack and Blue-Feathered "
                "Branchsword raises defense.",
                ("er:weapon:14110000", "er:weapon:31090000", "er:accessory:2040", "er:accessory:4080"),
            ),
            Chapter(
                "死王子杖与灵火火把的锻造石", "Smithing Stones for the Prince of Death's Staff and Torch",
                "死王子杖、辉石杖、指头圣印记、碎石圣印记和灵火火把都用普通锻造石。每档覆盖三级，锻造石【８】升到 +24，古龙岩锻造石升到 +25。",
                "The Prince of Death's Staff, Glintstone Staff, Finger Seal, Gravel Stone Seal and Ghostflame Torch use "
                "regular Smithing Stones. Each grade covers three levels up to +24. Finish with an Ancient "
                "Dragon Smithing Stone at +25.",
                _SMITHING_STONES,
            ),
            Chapter(
                "无上远方杖与死亡钩棒的失色锻造石", "Somber Stones for the Staff of the Great Beyond and Death's Poker",
                "无上远方杖、龙飨印记和死亡钩棒都用失色锻造石。+1 到 +9 各有对应编号，最后用古龙岩失色锻造石升到 +10。",
                "The Staff of the Great Beyond, Dragon Communion Seal and Death's Poker take numbered "
                "Somber Smithing Stones for +1 to +9 and a Somber Ancient Dragon Smithing Stone for +10.",
                _SOMBER_STONES,
            ),
        ),
        target=0,
    ),
)
