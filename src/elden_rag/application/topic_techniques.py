"""Reading paths for parries, guarding and attacks from the air."""

from .topic_collection_model import Chapter, Collection


TECHNIQUES: tuple[Collection, ...] = (
    Collection(
        "parry-counters", "弹反与处决", "Parries and Critical Hits",
        "小圆盾格挡出手快，黄金格挡能隔开一段距离。敌人失衡后可用慈悲短剑处决。",
        "Buckler Parry starts quickly. Golden Parry gives you more reach. Time the deflection against a "
        "melee attack and watch for a stance break before moving in with the Miséricorde.",
        (
            Chapter(
                "小圆盾格挡的时机", "Timing a Buckler Parry",
                "盗贼开局就有小圆盾，门卫葛托克也卖，标价 1500 卢恩。它需 8 力气、13 灵巧。等近战攻击将至再发动小圆盾格挡。换上普通格挡战灰就会失去原招出手快的优势。",
                "The Bandit starts with a Buckler. Gatekeeper Gostoc sells one for 1,500 runes. It needs 8 "
                "Strength and 13 Dexterity. Time Buckler Parry to meet a melee strike. You can fit the "
                "ordinary Parry Ash, but you give up the quicker startup.",
                ("er:weapon:30000000", "er:skill:303", "er:skill:302", "er:class:3003", "er:npc:130200"),
            ),
            Chapter(
                "格挡匕首与左手匕首", "Parrying Dagger and Main-gauche",
                "两把短剑都自带格挡。格挡匕首只需 5 力气、14 灵巧。左手匕首可在正门广场一带寻找，左手拿它，右手配细剑等刺剑，能使出独特的二刀流。",
                "Both daggers come with Parry. The Parrying Dagger takes 5 Strength and 14 Dexterity. Look "
                "near Main Gate Plaza for the Main-gauche. Wield it on the left with a thrusting sword such "
                "as the Rapier on the right for a special paired moveset.",
                ("er:weapon:1020000", "er:weapon:1500000", "er:weapon:5020000", "er:place:210001"),
            ),
            Chapter(
                "失衡后的处决武器", "Weapons for the Critical Opening",
                "拨开来招后，趁敌人失去平衡时上前处决。匕首重 1.5，城墙塔附近的慈悲短剑重 2，两把都擅长致命一击。已有 34 力气、8 灵巧，也可以选斩身大柴刀。",
                "Watch for the opening when the enemy’s stance breaks. The Dagger weighs 1.5 and the "
                "Miséricorde near Rampart Tower weighs 2. Both excel at critical hits. With 34 Strength and "
                "8 Dexterity, the Executioner’s Greataxe offers a heavier option.",
                (
                    "er:weapon:1030000", "er:weapon:1000000", "er:weapon:15080000", "er:goods:9104",
                    "er:place:100005",
                ),
            ),
            Chapter(
                "处决增伤、回血与恢复专注值", "Critical Damage, HP and FP",
                "短剑护符强化致命一击本身，介错刀则在得手后提高攻击力。要靠处决补给，缺血量选染红凶刀，缺专注值选染蓝凶刀。找短剑护符可从牢镇教堂一带查起，介错刀在火吻废墟附近。",
                "The Dagger Talisman near Prison Town Church boosts the critical hit itself. The Blade of "
                "Mercy near Scorched Ruins raises attack power afterwards. The Assassin’s Crimson Dagger "
                "restores HP on a critical hit, while the Cerulean one restores FP.",
                (
                    "er:accessory:2090", "er:accessory:8230", "er:accessory:5050", "er:accessory:5060",
                    "er:place:160003", "er:place:680001",
                ),
            ),
            Chapter(
                "哪些攻击不能弹反", "Attacks That Resist a Parry",
                "格挡战技弹不开连枷的攻击。软鞭同样不能被弹反，还能绕过防御，但用它无法使出致命一击。担心自己被处决时，熔炉鳞护符能减轻这类伤害。熔炉全护符也有此效用，代价是平时更容易受伤。",
                "Flail attacks cannot be parried. The Whip gets past both parries and guards, but cannot "
                "deliver critical hits. The Crucible Scale Talisman reduces incoming critical damage. The "
                "Talisman of All Crucibles offers that benefit at the cost of taking more damage overall.",
                ("er:weapon:13010000", "er:weapon:20000000", "er:accessory:4060", "er:accessory:8240"),
            ),
            Chapter(
                "弹不开时改用重击破势", "Breaking Stance When a Parry Fails",
                "遇到弹不开的招式，可以拉开距离等破绽，用锤矛或巨型锤矛打蓄力重击。两把锤都能装岩石剑，增强攻击和破势能力。想保留原战技可改喝调入岩刺破露滴的灵药，等敌人失去平衡再上前处决。",
                "If a move resists parrying, wait for an opening and charge a heavy hit with the Mace or "
                "Great Mace. Both accept Cragblade for attack power and stance damage. A Physick with "
                "Stonebarb Cracked Tear lets you keep the current skill. Close in once the enemy staggers.",
                (
                    "er:weapon:11000000", "er:weapon:12060000", "er:gem:60700", "er:skill:607",
                    "er:goods:11026", "er:goods:250",
                ),
            ),
            Chapter(
                "换上格挡战灰", "Equipping the Parry Ash",
                "格挡战灰标价 600 卢恩，本身不附加属性。拿到砥石小刀后在赐福为合适的武器换招，原有战技会被替换。两把武器都想用这招，可请铁匠修古用失力战灰复制。",
                "The Parry Ash costs 600 runes and adds no affinity. With the Whetstone Knife, apply it at a "
                "site of grace to replace a compatible weapon’s skill. For a second copy, take Lost Ashes of "
                "War to Smithing Master Hewg.",
                ("er:gem:30200", "er:goods:8590", "er:goods:9116", "er:goods:10070", "er:npc:121300"),
            ),
            Chapter(
                "黄金格挡与风暴障壁", "Golden Parry and Storm Wall",
                "两种战灰都适用于能换招的小盾和中盾。想在稍远处拨开来招，选带神圣属性的黄金格挡。要兼顾来箭，风暴障壁能把箭拨偏，也能贴身弹反。",
                "Both Ashes fit small and medium shields that take new skills. Golden Parry offers Sacred "
                "affinity and reaches a little farther. Storm Wall can turn aside arrows as well as parry "
                "melee attacks.",
                ("er:gem:30700", "er:skill:307", "er:gem:30600", "er:skill:306"),
            ),
            Chapter(
                "用盾挡魔法与祷告", "Shield Parries Against Spells",
                "托普斯的力场能拨开魔法和祷告，卡利亚式奉还还能把来袭法术化成浮空辉剑。两种战灰都能用于近战格挡，适合能换战灰的小盾和中盾。仆人毕迪出售卡利亚式奉还战灰，标价 3000 卢恩。",
                "Thops’s Barrier deflects sorceries and incantations. Carian Retaliation converts incoming "
                "spells into glintblades. Both Ashes retain a melee parry on compatible small and medium "
                "shields. Pidia sells the Carian Retaliation Ash for 3,000 runes.",
                ("er:gem:31000", "er:skill:309", "er:gem:30500", "er:skill:305", "er:npc:121700"),
            ),
            Chapter(
                "同名魔法与守护指头", "Sorceries That Deflect Attacks",
                "用手杖消解法术，卡利亚式奉还需要 17 智力。托普斯的力场需要 18 智力，可以持续施展。守护指头需要 36 智力，能在周身挡开法术和箭，还可以蓄力。",
                "With a staff, cast Carian Retaliation at 17 Intelligence or sustain Thops’s Barrier at 18. "
                "At 36 Intelligence, Cherishing Fingers surrounds you with a defense against spells and "
                "arrows. Charge it for a stronger effect.",
                ("er:goods:4640", "er:goods:4630", "er:goods:2007420"),
            ),
            Chapter(
                "留着盾上的格挡，另备手杖", "Keeping Parry and Carrying a Staff",
                "盾上的格挡不想换掉，可另备手杖施放前面的魔法。辉石杖需 6 力气、10 智力，观星杖需 7 力气、16 智力。能拿手杖还要满足所选魔法的智力要求，差一点可用观星少女的传说或智力瘤结晶露滴。",
                "Keep Parry on the shield and carry a staff for the spells above. Glintstone Staff takes "
                "6 Strength and 10 Intelligence, Astrologer’s Staff 7 and 16. Check the spell’s Intelligence "
                "requirement too. Stargazer Heirloom or Intelligence-knot Crystal Tear can help.",
                ("er:weapon:33000000", "er:weapon:33130000", "er:accessory:1080", "er:goods:11023"),
            ),
            Chapter(
                "黄金式奉还与拨箭", "Returning Magic and Deflecting Arrows",
                "想用大盾还击法术，黄金树大盾自带黄金式奉还，能消去魔法、祷告并以黄金力量反击。用长柄武器对付来箭可选回旋击，转动时能拨箭，战灰不适用于大矛。",
                "The Erdtree Greatshield’s Golden Retaliation dispels sorceries and incantations and fires "
                "back with golden power. To sweep arrows aside while spinning a polearm, use Spinning "
                "Strikes. Its Ash excludes great spears.",
                ("er:weapon:32080000", "er:skill:1196", "er:gem:11100", "er:skill:111"),
            ),
            Chapter(
                "玛利喀斯的黑剑", "Deflecting the Black Blade",
                "对付玛利喀斯，亵渎兽爪是专门拨开黑剑力量的道具。想自己挥动黑剑，可用黑剑的追忆兑换玛利喀斯的黑剑，它的专用战技是命定之死。",
                "Against Maliketh, the Blasphemous Claw can deflect the power of the Black Blade. To wield "
                "the blade yourself, trade the Remembrance of the Black Blade for Maliketh’s Black Blade "
                "with its unique skill, Destined Death.",
                ("er:goods:2080", "er:goods:2956", "er:weapon:4020000", "er:skill:1038"),
            ),
            Chapter(
                "开局自带格挡的木盾", "Starting Wooden Shields with Parry",
                "预言家的半坏木盾重 1，武士的红棘木盾和观星者的圣句木盾重 1.5，剑士的铁铆钉木盾重 2。都只需 8 力气，标准未强化时，物理减伤率依次为 74、81、82、86。",
                "The Prophet’s Rickety Shield weighs 1, the Samurai’s Red Thorn Roundshield and Astrologer’s "
                "Scripture Wooden Shield weigh 1.5, and the Warrior’s Riveted Wooden Shield weighs 2. All "
                "need 8 Strength. At Standard +0 their physical damage negation is 74, 81, 82 and 86 "
                "respectively.",
                (
                    "er:weapon:30030000", "er:class:3005", "er:weapon:30070000", "er:class:3007",
                    "er:weapon:30080000", "er:class:3004", "er:weapon:30090000", "er:class:3001",
                ),
            ),
            Chapter(
                "自带格挡的小盾与抗性", "Small Shields with Parry and Resistances",
                "囚犯的裂缝盾提升理智度，调香师盾提高免疫力，旋角盾能稍微提升免疫力、健壮度和理智度。想多挡些圣属性伤害，可选金黄铁盾，未强化时圣属性减伤率为 51。",
                "The Prisoner’s Rift Shield raises Focus. The Perfumer’s Shield raises Immunity. The "
                "Spiralhorn Shield gives a small boost to Immunity, Robustness and Focus. For holy damage, "
                "the Gilded Iron Shield starts with 51 holy negation.",
                (
                    "er:weapon:30110000", "er:class:3008", "er:weapon:30010000", "er:weapon:30190000",
                    "er:weapon:30130000",
                ),
            ),
            Chapter(
                "自带格挡的轻型中盾", "Medium Shields with Parry at 8 Strength",
                "勇者开局的大皮盾重 3。太阳城盾和三面纹章木盾都重 3.5，圆盾重 4。它们只需 8 力气，要在这组里多挡雷电，烛树纹木盾的基础雷减伤率为 50。",
                "The Hero’s Large Leather Shield weighs 3. The Sun Realm Shield and the three crested wooden "
                "shields weigh 3.5, while the Round Shield weighs 4. Each needs 8 Strength. For lightning, "
                "the Candletree Wooden Shield starts with 50 negation.",
                (
                    "er:weapon:31230000", "er:class:3002", "er:weapon:31050000", "er:weapon:31250000",
                    "er:weapon:31260000", "er:weapon:31270000", "er:weapon:31070000",
                ),
            ),
            Chapter(
                "自带格挡的熨斗形盾", "Heater Shields with Parry",
                "流浪骑士的熨斗形盾和密使的蓝纹熨斗形盾都能直接格挡。这组盾都重 3.5，需 10 力气，基础物理减伤率为 100。兽纹偏魔力，红纹偏火，蓝纹偏圣，逆鹰纹的这三项都是 49。",
                "The Vagabond’s Heater Shield and the Confessor’s Blue Crest Heater Shield start with Parry. "
                "These shields weigh 3.5, need 10 Strength and start at 100 physical negation. Beast Crest "
                "favors magic, Red Crest fire and Blue Crest holy. Inverted Hawk has 49 for each of those "
                "three.",
                (
                    "er:weapon:31330000", "er:class:3000", "er:weapon:31300000", "er:class:3006",
                    "er:weapon:31280000", "er:weapon:31290000", "er:weapon:31320000",
                ),
            ),
            Chapter(
                "白金盾与自带格挡的鸢形盾", "Albinauric and Kite Shields with Parry",
                "白金盾需 11 力气，基础魔力减伤率为 66。力气到 12，蝎纹鸢形盾和蓝金鸢形盾都能用，两者基础物理减伤率均为 100。后者重 5，比前者多 0.5，火减伤率从 46 增至 53。",
                "The Albinauric Shield requires 11 Strength and starts at 66 magic negation. At 12 Strength, "
                "both the Scorpion Kite Shield and Blue-Gold Kite Shield offer 100 physical negation. The "
                "latter weighs 5, half a unit more, for 53 fire negation instead of 46.",
                ("er:weapon:31040000", "er:weapon:31080000", "er:weapon:31100000"),
            ),
            Chapter(
                "从无战技换成格挡的小盾", "Small Shields That Start with No Skill",
                "这几面盾起初会让另一手的战技生效，需要换战灰才能弹反。8 力气可用蛇人盾、蓝白木盾或铁圆盾。冰纹铁盾需 9 力气，基础魔力减伤率为 57。枷锁盾需 10 力气，还能提高抗死度。",
                "These shields initially leave the other hand’s skill active. Apply a parry Ash to change "
                "that. At 8 Strength try the Man-Serpent’s Shield, Blue-White Wooden Shield or Iron "
                "Roundshield. Ice Crest needs 9 and starts at 57 magic negation. The Pillory Shield needs 10 "
                "and raises Vitality.",
                (
                    "er:weapon:30020000", "er:weapon:30100000", "er:weapon:30120000", "er:weapon:30140000",
                    "er:weapon:30040000", "er:skill:10", "er:gem:30900",
                ),
            ),
            Chapter(
                "可换格挡的皮盾与木盾", "Fitting Parry to Leather and Wood",
                "侵蚀皮盾和黑皮盾都重 3，分别需 8 和 10 力气。能再多背一点，马纹木盾和侵蚀木盾也只需 8 力气。兽人壶盾重 5，基础雷减伤率为 60。这些中盾都要另装格挡。",
                "The Marred Leather Shield and Black Leather Shield weigh 3 and need 8 and 10 Strength "
                "respectively. The heavier Horse Crest Wooden Shield and Marred Wooden Shield both need 8. "
                "The Beastman’s Jar-Shield weighs 5 with 60 base lightning negation. Each needs an Ash to "
                "parry.",
                (
                    "er:weapon:31010000", "er:weapon:31340000", "er:weapon:31240000", "er:weapon:31020000",
                    "er:weapon:30060000",
                ),
            ),
            Chapter(
                "可换格挡的金属中盾", "Metal Shields That Can Take Parry",
                "想兼顾弹反和挡刀，这组中盾基础物理减伤率都是 100，要另装格挡。日蚀纹熨斗形盾需 10 力气，鸢形盾和双鸟鸢形盾需 12。失乡骑士盾与黄铜盾分别需 14 和 16，卡利亚骑士盾还要 "
                "15 智力。",
                "These shields start with 100 physical negation and can take a parry Ash. Eclipse Crest "
                "Heater Shield needs 10 Strength, Kite Shield and Twinbird Kite Shield 12, Banished Knight’s "
                "Shield 14 and Brass Shield 16. The Carian Knight’s Shield also requires 15 Intelligence.",
                (
                    "er:weapon:31310000", "er:weapon:31000000", "er:weapon:31090000", "er:weapon:31030000",
                    "er:weapon:31130000", "er:weapon:31190000",
                ),
            ),
            Chapter(
                "追求轻量、抗魔或抗火的中盾", "Light Weight, Magic or Fire Defense",
                "银槽盾重 3，需 9 力气、12 灵巧。梅瑟莫士兵盾只需 10 力气。狼徽章盾的基础魔力减伤率为 63，蛇徽章盾的火减伤率为 63。它们都自带无战技，可以改装格挡。",
                "The Silver Grooved Shield weighs 3 and needs 9 Strength and 12 Dexterity. The Messmer "
                "Soldier Shield only needs 10 Strength. Wolf Crest starts at 63 magic negation and Serpent "
                "Crest at 63 fire negation. Each starts with No Skill and can take Parry.",
                ("er:weapon:31540000", "er:weapon:31500000", "er:weapon:31510000", "er:weapon:31520000"),
            ),
            Chapter(
                "盾牌冲击或铁壁盾防换格挡", "Trading Shield Bash or Barricade Shield for Parry",
                "罪人盾自带盾牌冲击，大乌龟壳自带铁壁盾防，也能加快精力恢复。两面盾都可改装格挡，但原来的撞击或临时强化就要让出战技位置。",
                "The Shield of the Guilty comes with Shield Bash. The Great Turtle Shell starts with "
                "Barricade Shield and helps stamina recover. Either can take Parry in place of its starting "
                "skill, giving up the bash or temporary shield reinforcement.",
                (
                    "er:weapon:31170000", "er:skill:300", "er:gem:30000", "er:weapon:31140000", "er:skill:301",
                    "er:gem:30100",
                ),
            ),
            Chapter(
                "不能换格挡的小盾与中盾", "Small and Medium Shields with Fixed Skills",
                "挑盾不能只看大小。黑夜盾、熏烧盾、盘蛇盾和流纹盾都不能换上格挡。中盾里的黄金狮子盾同样如此，白银盾即使标着无战技，也不能装格挡战灰。",
                "Size alone does not decide whether a shield can take Parry. The Shield of Night, Smoldering "
                "Shield, Coil Shield and Smithscript Shield have fixed skills. So does the Golden Lion "
                "Shield. Even the Silver Mirrorshield’s No Skill slot is fixed.",
                (
                    "er:weapon:21550000", "er:weapon:30150000", "er:weapon:30200000", "er:weapon:30510000",
                    "er:weapon:31530000", "er:weapon:31060000",
                ),
            ),
            Chapter(
                "把碎步换成格挡的短剑", "Swapping Quickstep for Parry on Daggers",
                "单刃小刀、染血短刀和胁差自带碎步，基础出血累积量都是 38。庆典小镰刀命中能拿少量卢恩，黄铜短刀和火焰骑士短剑分别需 14 和 12 "
                "信仰。它们和前面的匕首、慈悲短剑都可把碎步换成格挡。",
                "The Great Knife, Bloodstained Dagger and Wakizashi start with 38 blood loss buildup. The "
                "Celebrant’s Sickle earns a few runes on hit. The Erdsteel Dagger and Fire Knight’s "
                "Shortsword need 14 and 12 Faith respectively. Like the Dagger and Miséricorde, all can "
                "replace Quickstep with Parry.",
                (
                    "er:weapon:1090000", "er:weapon:1140000", "er:weapon:1100000", "er:weapon:1060000",
                    "er:weapon:1150000", "er:weapon:1510000", "er:skill:800", "er:gem:80000",
                ),
            ),
            Chapter(
                "投掷短剑的战技选择", "A Parry on a Throwing Blade",
                "流纹短剑的普通攻击会把短剑掷出去。自带的贯穿投掷能射得更远，还会穿过敌人。改用格挡战灰前，先看自己更需要远处贯穿还是近身弹反。",
                "The Smithscript Dagger throws a blade on normal attacks. Its starting skill, Piercing "
                "Throw, extends the range and pierces foes. Decide whether to keep that ranged option or "
                "replace it with Parry for melee.",
                ("er:weapon:63500000", "er:skill:4020", "er:gem:402000"),
            ),
            Chapter(
                "可装格挡的刺剑", "Thrusting Swords That Take Parry",
                "刺剑、尊腐骑士剑、权贵刺剑和前面的细剑自带贯穿。蚁刺细剑也带贯穿，基础猩红腐败累积量为 55。罗杰尔刺剑则自带连击。换成格挡前，要留意会失去哪一种突刺。",
                "The Estoc, Cleanrot Knight’s Sword, Noble’s Estoc and Rapier come with Impaling Thrust. The "
                "Antspur Rapier adds 55 base scarlet rot buildup. Rogier’s Rapier starts with Repeating "
                "Thrust. Fitting Parry replaces the thrusting skill.",
                (
                    "er:weapon:5000000", "er:weapon:5010000", "er:weapon:5060000", "er:weapon:5040000",
                    "er:weapon:5030000", "er:skill:101", "er:gem:10100", "er:skill:109", "er:gem:10900",
                ),
            ),
            Chapter(
                "从回旋斩换成格挡的曲剑", "Trading Spinning Slash for Parry",
                "这些曲剑都能把回旋斩换成格挡。短弯刀和赛施尔长刀都需 7 力气、13 灵巧，弯刃大刀和山贼弯刀分别需 9 和 11 力气。兽人弯刀需要 13 力气、11 灵巧，巨型刀需要 14 "
                "力气、12 灵巧。",
                "These curved swords can replace Spinning Slash with Parry. The Scimitar and Shamshir take 7 "
                "Strength and 13 Dexterity. The Falchion and Bandit’s Curved Sword need 9 and 11 Strength. "
                "The Beastman’s Curved Sword takes 13 Strength and 11 Dexterity, the Grossmesser 14 and 12.",
                (
                    "er:weapon:7140000", "er:weapon:7030000", "er:weapon:7000000", "er:weapon:7040000",
                    "er:weapon:7010000", "er:weapon:7150000", "er:skill:103", "er:gem:10300",
                ),
            ),
            Chapter(
                "可装格挡的特色曲剑", "Curved Swords with Distinct Attacks",
                "想用曲剑弹反，又讲究重攻击的手感，可以比较流水曲剑的舞步连击和螳臂刀的伸刃斩。钩剑能绕过防御，剥尸曲剑有 45 基础出血累积量，蛇神弯刀能在打倒敌人后回血。",
                "For a curved sword that takes Parry, compare the Flowing Curved Sword’s dancing heavy "
                "attacks with the Mantis Blade’s extending edge. The Shotel slips past guards, the "
                "Scavenger’s Curved Sword has 45 base blood loss buildup and the Serpent-God’s Curved Sword "
                "heals on a kill.",
                (
                    "er:weapon:7060000", "er:weapon:7120000", "er:weapon:7020000", "er:weapon:7080000",
                    "er:weapon:7110000",
                ),
            ),
            Chapter(
                "拳套的忍耐与格挡", "Fist Weapons with Endure or Parry",
                "搏击手套、棘刺搏击手套、铁球拳套和晨星拳套都可把忍耐换成格挡。棘刺搏击手套和晨星拳套的基础出血累积量同为 45。想让重攻击打得更远，还可选能射出拳头的魔像拳头。",
                "The Caestus, Spiked Caestus, Iron Ball and Star Fist can trade Endure for Parry. The Spiked "
                "Caestus and Star Fist both start with 45 blood loss buildup. The Golem Fist can make the "
                "same swap and launches its fist on a heavy attack.",
                (
                    "er:weapon:21000000", "er:weapon:21010000", "er:weapon:21070000", "er:weapon:21080000",
                    "er:weapon:21540000", "er:skill:700", "er:gem:70000",
                ),
            ),
            Chapter(
                "拳剑、帕塔剑与钩爪换招", "Fist Blades and Claws That Take Parry",
                "拳剑、帕塔剑可把贯穿换成格挡。钩爪、猛禽钩爪和毒蛇牙要换掉碎步，猎犬弯爪则要换掉猎犬步法。毒蛇牙有 72 基础中毒累积量，另外三副爪的基础出血累积量都是 60。",
                "Parry replaces Impaling Thrust on the Katar and Pata, Quickstep on Hookclaws, Raptor Talons "
                "and Venomous Fang, or Bloodhound’s Step on Bloodhound Claws. Venomous Fang has 72 base "
                "poison buildup. The other three claws start at 60 blood loss buildup.",
                (
                    "er:weapon:21100000", "er:weapon:21510000", "er:weapon:22000000", "er:weapon:22030000",
                    "er:weapon:22010000", "er:weapon:22020000", "er:skill:801", "er:gem:80100",
                ),
            ),
        ),
    ),
    Collection(
        "guard-counters", "防御反击与盾刺", "Guard Counters and Shield Pokes",
        "用黑铁大锤防住后接重攻击，能释放祷告的力量。用刺剑或矛可举盾刺击。",
        "The Black Steel Greathammer releases a burst of power on a guard counter. Block a blow and answer "
        "with a heavy attack, or take the initiative with a Rapier or Spear while keeping your shield up.",
        (
            Chapter(
                "挡住后接重攻击", "A Heavy Attack After Blocking",
                "防住来招后立刻按重攻击，就能使出防御反击，容易打得敌人失去平衡。黑铁大锤需 25 力气、11 灵巧、17 信仰，反击时能释放祷告的力量。想强化防反，可在城墙塔附近找曲剑护符。",
                "Press heavy attack immediately after blocking a hit. The counter can break the enemy’s "
                "stance. The Black Steel Greathammer needs 25 Strength, 11 Dexterity and 17 Faith and "
                "releases a burst on a guard counter. Look near Rampart Tower for the Curved Sword Talisman "
                "to boost counters.",
                (
                    "er:weapon:12520000", "er:goods:9106", "er:accessory:2200", "er:goods:9104",
                    "er:place:100005",
                ),
            ),
            Chapter(
                "黑铁大锤的忍耐与圣属性", "Endure or Holy Damage on the Hammer",
                "黑铁大锤自带忍耐，短时间内能提高强韧度、减轻伤害。附加圣属性攻击力对这把锤子格外有效。拿到砥石小刀后可在赐福换上神圣刀刃，挥出金色刀光后，锤上还会暂时保留圣属性攻击力。",
                "The hammer starts with Endure for brief poise and damage reduction. It benefits especially "
                "from added holy power. Use the Whetstone Knife at a site of grace to switch to Sacred "
                "Blade. The skill launches a golden blade and briefly adds holy damage to the hammer.",
                (
                    "er:gem:20100", "er:skill:201", "er:skill:700", "er:gem:70000", "er:goods:8590",
                    "er:goods:9116",
                ),
            ),
            Chapter(
                "持盾防御时用细剑、大重剑或矛", "Thrusting Behind a Raised Shield",
                "细剑、大重剑和矛都能在持盾防御时攻击，不用等敌人先打。细剑只需 7 力气、12 灵巧，孪生老妪处售价 1000 卢恩。大重剑需 15 力气、16 "
                "灵巧，可在亚基尔湖南方一带找。想拉开距离用矛。",
                "The Rapier, Great Épée and Spear can attack while guarding with a shield. The Rapier needs "
                "7 Strength and 12 Dexterity and costs 1,000 runes at the Twin Maiden Husks. Look near "
                "Agheel Lake South for the Great Épée at 15 Strength and 16 Dexterity. Pick the Spear for "
                "reach.",
                (
                    "er:weapon:5020000", "er:weapon:6020000", "er:weapon:16010000", "er:npc:160000",
                    "er:place:610005",
                ),
            ),
            Chapter(
                "盾刺、突刺反击与破盾", "Shield Pokes, Pierce Counters and Breaking Guards",
                "矛护符强化突刺特有的反击，曲剑护符才针对防御反击。上面的细剑、大重剑和矛自带贯穿，能向前跨步突破防御，也能改装无法防住的突刺。想让举盾的对手多耗精力，可用大槌护符。",
                "The Spear Talisman boosts piercing counters. The Curved Sword Talisman targets guard "
                "counters. The three weapons above start with Impaling Thrust to pierce guards, or can take "
                "the unblockable Piercing Fang. The Hammer Talisman drains more of a blocking foe’s stamina.",
                (
                    "er:accessory:2060", "er:skill:101", "er:gem:10100", "er:skill:102", "er:gem:10200",
                    "er:accessory:2070",
                ),
            ),
            Chapter(
                "盾刺之外，何时改用连刺", "Choosing a Flurry After a Shield Poke",
                "对手还在进攻时，先持盾用矛刺击。等对手露出破绽，再用战技连击或鲜血征收接连突刺，后者命中还能吸取血量。矛、细剑和大重剑都能换这两招，左手盾要给右手留出战技。",
                "Poke with the Spear behind your shield. Once the enemy leaves an opening, use Repeating "
                "Thrust or Blood Tax, which also steals HP on hit. Rapier, Great Épée and Spear accept "
                "both skills. Leave the right-hand skill available on your shield setup.",
                ("er:gem:10900", "er:skill:109", "er:gem:10800", "er:skill:108"),
            ),
            Chapter(
                "能边打边防的突刺盾", "Thrusting Shields That Guard as They Attack",
                "突刺盾在攻击的同时也能防御。决斗盾重 9，需 15 力气、14 灵巧。献斗突刺盾只需 13 力气、12 灵巧。卡利亚突刺盾需 17 力气、13 灵巧、15 智力，基础魔力减伤率有 "
                "64，可在保藏库（四楼）附近找。",
                "Thrusting shields guard as they attack. The Dueling Shield weighs 9 and needs 15 Strength "
                "and 14 Dexterity. The Ritual Thrusting Shield takes 13 and 12. The Carian Thrusting Shield "
                "requires 17 Strength, 13 Dexterity and 15 Intelligence and starts at 64 magic negation. "
                "Look near Storehouse, Fourth Floor.",
                ("er:weapon:62500000", "er:weapon:62520000", "er:weapon:62510000", "er:place:210102"),
            ),
            Chapter(
                "盾牌追击与带盾冲撞", "Shield Follow-ups and Guarded Charges",
                "突刺盾自带盾牌攻击，重复发动最多可接三次追击。想在防御中贴近敌人，可把它换成盾牌冲击，用身体重量向前撞，或选突进冲击，双手共持盾牌，按住冲得更远。",
                "All three thrusting shields start with Shield Strike. Repeat it for up to three follow-ups. "
                "To close the gap while guarding, swap to Shield Bash for a bodyweight ram or Shield Crash "
                "for a two-handed charge. Hold Shield Crash to travel farther.",
                (
                    "er:gem:800000", "er:skill:8000", "er:gem:30000", "er:skill:300", "er:gem:30800",
                    "er:skill:308",
                ),
            ),
            Chapter(
                "反弹硬露滴与瞬间防御", "Deflecting Hardtear and Timed Guards",
                "在赐福把反弹硬露滴调入灵药。喝下后，摆出防御架式的瞬间会提高减伤率和防御强度。看准来招，在这一瞬间防住，还能强化防反。另一格可放岩刺破露滴，帮助打破敌人的平衡。",
                "Mix the Deflecting Hardtear into your Physick at a site of grace. After drinking, raise "
                "your guard just as a hit lands for better damage negation and guard boost. A successful "
                "timed block also strengthens the counter. Try the Stonebarb Cracked Tear in the other slot "
                "to help break stances.",
                ("er:goods:2011070", "er:goods:250", "er:goods:9115", "er:goods:11026"),
            ),
            Chapter(
                "防反破势后换慈悲短剑", "Switching to Misericorde After a Guard Counter",
                "防反打得敌人失去平衡时，想补致命一击可切到慈悲短剑，需 7 力气、12 灵巧。曲剑护符强化前面的防反，短剑护符强化后面的处决。想用处决回血选染红凶刀，想恢复专注值选染蓝凶刀。",
                "After a guard counter breaks stance, switch to Misericorde at 7 Strength and 12 Dexterity. "
                "Curved Sword Talisman boosts the counter, Dagger Talisman the critical hit. Assassin’s "
                "Crimson Dagger returns HP on a critical hit and the Cerulean Dagger returns FP.",
                (
                    "er:weapon:1030000", "er:goods:9140", "er:accessory:2090", "er:accessory:5050",
                    "er:accessory:5060",
                ),
            ),
            Chapter(
                "防御强度与非物理减伤", "Guard Boost and Elemental Damage",
                "左手武器和双手共持的武器都能防御。挡下攻击会耗精力，耗尽就会失去平衡。想提高防御强度，在近黄金树的山丘一带找大盾护符。防御时仍吃到属性伤害，可在古遗迹下方附近找珍珠盾护符。",
                "Guard with a left-hand armament or a weapon held in both hands. Blocking costs stamina, and "
                "running out breaks your stance. Look near Erdtree-Gazing Hill for the Greatshield Talisman "
                "to improve guard boost. The Pearl Shield Talisman near Ancient Ruins Base reduces "
                "nonphysical damage while guarding.",
                (
                    "er:accessory:4100", "er:accessory:8090", "er:goods:9112", "er:place:630000",
                    "er:place:690012",
                ),
            ),
            Chapter(
                "保留右手战技或强化盾牌", "Keeping the Right-Hand Skill or Reinforcing the Shield",
                "左手盾用无战技，就能直接发动右手战技。想把战技留给防御，选能短时强化盾牌的铁壁盾防。大乌龟壳自带这招，还能加快精力恢复。改装格挡则要迎着近战攻击出手。",
                "Use No Skill on the left shield to call up the right-hand skill. For a tougher guard, "
                "choose Barricade Shield instead. The Great Turtle Shell starts with it and speeds stamina "
                "recovery. Parry has different timing. Use it as a melee attack arrives, before it hits your "
                "guard.",
                (
                    "er:weapon:31140000", "er:skill:301", "er:gem:30100", "er:skill:10", "er:gem:30900",
                    "er:skill:302", "er:gem:30200",
                ),
            ),
            Chapter(
                "魔力盾牌与不变盾牌", "Scholar’s Shield and Immutable Shield",
                "两种法术都作用于左手盾牌。用手杖施展的魔力盾牌需 12 智力、30 专注值，可以走动施展。用圣印记施展的不变盾牌需 19 智力和 19 信仰，消耗 15 "
                "专注值，强化属性与异常状态防护，不增加物理减伤率。",
                "Both spells work on the left-hand shield. Cast Scholar’s Shield with a staff for 30 FP at "
                "12 Intelligence, even while walking. Cast Immutable Shield with a sacred seal for 15 FP at "
                "19 Intelligence and 19 Faith. It improves elemental and status protection without "
                "increasing physical negation.",
                ("er:goods:4470", "er:goods:6740", "er:weapon:33000000", "er:weapon:34000000"),
            ),
            Chapter(
                "坚盾油脂的制作", "Making Shield Grease",
                "备好工具皮袋，查辉石工匠的制作笔记【４】。根脂、结晶木芽和银色泪滴空壳各一份能做一份坚盾油脂。涂在能上油的左手盾牌上，暂时提升各项减伤率和防御强度。",
                "With a Crafting Kit and Glintstone Craftsman’s Cookbook [4], combine one Root Resin, one "
                "Crystal Bud and one Silver Tear Husk to make one Shield Grease. Coat a compatible left-hand "
                "shield to raise damage negation across the board and improve guard boost for a time.",
                (
                    "er:goods:1690", "er:goods:9340", "er:goods:8500", "er:goods:20775", "er:goods:20750",
                    "er:goods:20825",
                ),
            ),
            Chapter(
                "古龙恩泽与队友减伤", "Dragon Blessings for You and Allies",
                "龙飨女巫的古龙恩泽消耗专注值，能提高自身减伤率，举盾时也有帮助。要照顾身边的队友，芙柔桑克斯的龙雷需要 52 信仰、35 专注值，受雷电环绕的同伴也能获得防御时的减伤。",
                "The Dragon Communion Priestess’s Ancient Dragon’s Blessing spends FP to improve your damage "
                "negation, including while guarding. Dragonbolt of Florissax needs 52 Faith and 35 FP. "
                "Allies nearby who receive its red lightning also gain protection when they guard.",
                ("er:goods:2002100", "er:goods:2006910", "er:npc:140600"),
            ),
            Chapter(
                "精力上限与恢复速度", "Stamina Capacity and Recovery",
                "连续防御时若常耗尽精力，可用绿琥珀链坠提高上限，或在灵药里放漫绿结晶露滴。想缩短两轮攻防之间的等待，改选涌绿结晶露滴、绿龟护符或双首龟护符来加快恢复。",
                "If a few blocks empty your stamina bar, raise its limit with a Viridian Amber Medallion or "
                "a Greenspill Crystal Tear in your Physick. For faster recovery between exchanges, try the "
                "Greenburst Crystal Tear, Green Turtle Talisman or Two-Headed Turtle Talisman.",
                (
                    "er:accessory:1020", "er:accessory:1021", "er:accessory:1022", "er:accessory:7020",
                    "er:goods:11001", "er:goods:11010", "er:accessory:1150", "er:accessory:7030",
                ),
            ),
            Chapter(
                "两种腌制龟颈肉", "Pickled Turtle Neck Recipes",
                "要临时加快精力恢复，两种做法各需一块龟颈肉。按流浪战士的制作笔记【３】，加三颗罗亚果实和一份赫帕草。想让精力恢复得更快，照集物虫的制作笔记【６】把配料换成三颗拉答果实、"
                "一个蝎子肝和一份玉露。",
                "Both stamina recovery recipes use one Turtle Neck Meat. Nomadic Warrior’s Cookbook [3] adds "
                "three Rowa Fruit and one Herba. For the stronger version in Forager Brood Cookbook [6], use "
                "three Rada Fruit, one Scorpion Liver and one Dewgem with the meat.",
                (
                    "er:goods:1100", "er:goods:9301", "er:goods:15090", "er:goods:20720", "er:goods:20690",
                    "er:goods:2001170", "er:goods:2009301", "er:goods:2020001", "er:goods:2015030",
                    "er:goods:2020005",
                ),
            ),
            Chapter(
                "搭配盾刺的熨斗形盾", "Heater Shields for a Light Shield Poke",
                "这组中盾都重 3.5，需 10 力气，标准未强化时物理减伤率为 100。想举盾用细剑，还要直接发动贯穿，可选自带无战技的日蚀纹熨斗形盾，配好两件只需 10 力气、12 "
                "灵巧。其余几面盾默认是格挡。",
                "These shields weigh 3.5, need 10 Strength and offer 100 physical negation at Standard +0. "
                "Try the Eclipse Crest Heater Shield with a Rapier at 10 Strength and 12 Dexterity. Its No "
                "Skill slot keeps Impaling Thrust ready. The others start with Parry.",
                (
                    "er:weapon:31310000", "er:weapon:31330000", "er:weapon:31280000", "er:weapon:31290000",
                    "er:weapon:31300000", "er:weapon:31320000",
                ),
            ),
            Chapter(
                "起步中盾的重量与防御强度", "Choosing a Medium Shield by Weight and Guard Boost",
                "以未强化的盾牌为例，银槽盾重 3，防御强度为 50。梅瑟莫士兵盾重 5，防御强度为 59。想要更高的防御强度，失乡骑士盾重 6、强度 60，黄铜盾重 7、强度 61。",
                "Shield values here use the unupgraded base stats. The Silver Grooved Shield weighs 3 with "
                "50 guard boost. The Messmer Soldier Shield weighs 5 with 59. For more guard boost, the "
                "Banished Knight’s Shield weighs 6 with 60 and the Brass Shield weighs 7 with 61.",
                ("er:weapon:31540000", "er:weapon:31500000", "er:weapon:31030000", "er:weapon:31130000"),
            ),
            Chapter(
                "魔力、火与雷减伤的中盾", "Medium Shields Against Magic, Fire or Lightning",
                "主要防魔法，可比较白金盾、卡利亚骑士盾和白银盾，魔力减伤率依次为 66、71、89，后两面另有智力门槛。狼徽章盾挡魔力、蛇徽章盾挡火，减伤率各为 63。要防雷，兽人壶盾的雷减伤率为 "
                "60。",
                "For magic, compare the Albinauric Shield at 66, Carian Knight’s Shield at 71 and Silver "
                "Mirrorshield at 89. The latter two also need Intelligence. Wolf Crest offers 63 magic "
                "negation and Serpent Crest 63 fire. For lightning, the Beastman’s Jar-Shield offers 60.",
                (
                    "er:weapon:31040000", "er:weapon:31190000", "er:weapon:31060000", "er:weapon:31510000",
                    "er:weapon:31520000", "er:weapon:30060000",
                ),
            ),
            Chapter(
                "鸢形盾与低血量增益", "Kite Shields and the Low-HP Bonus",
                "这几面鸢形盾都需 12 力气，物理减伤率为 100。自带无战技的鸢形盾和双鸟鸢形盾重 4.5，双鸟在血量偏低时还能略微提升攻防。蝎纹鸢形盾和蓝金鸢形盾自带格挡，防御强度分别为 57 "
                "和 58。",
                "All four kite shields require 12 Strength and have 100 physical negation. The Kite Shield "
                "and Twinbird Kite Shield weigh 4.5 and start with No Skill. Twinbird gives a small boost to "
                "attack and defense at low HP. The Scorpion and Blue-Gold models start with Parry and have "
                "57 and 58 guard boost.",
                ("er:weapon:31000000", "er:weapon:31090000", "er:weapon:31080000", "er:weapon:31100000"),
            ),
            Chapter(
                "皮盾、圆盾和木盾能挡多少", "Leather, Round and Wooden Shields",
                "负重只剩 3 时，侵蚀皮盾、大皮盾和黑皮盾的物理减伤率依次是 90、91、93。能背到 3.5，可看鹰纹木盾的 95。更在意防御强度，侵蚀木盾为 52，圆盾为 51。",
                "With 3 weight to spare, the Marred Leather Shield, Large Leather Shield and Black Leather "
                "Shield offer 90, 91 and 93 physical negation. At 3.5 weight the Hawk Crest Wooden Shield "
                "reaches 95. For guard boost, compare the Marred Wooden Shield at 52 with the Round Shield "
                "at 51.",
                (
                    "er:weapon:31010000", "er:weapon:31230000", "er:weapon:31340000", "er:weapon:31270000",
                    "er:weapon:31020000", "er:weapon:31070000",
                ),
            ),
            Chapter(
                "轻型中盾上的战技选择", "Skills on Lighter Medium Shields",
                "马纹木盾、烛树纹木盾、火纹木盾和太阳城盾都重 3.5，只需 8 力气。马纹木盾保留右手战技。其余三面自带格挡，想多挡雷可看烛树纹，想挡圣属性则看火纹或太阳城盾。",
                "The Horse Crest, Candletree and Flame Crest Wooden Shields and the Sun Realm Shield weigh "
                "3.5 and need 8 Strength. Horse Crest keeps the right-hand skill available. The other three "
                "have Parry. Favor Candletree for lightning, or Flame Crest and Sun Realm for holy damage.",
                ("er:weapon:31240000", "er:weapon:31250000", "er:weapon:31260000", "er:weapon:31050000"),
            ),
            Chapter(
                "轻装小盾的取舍", "Small Shields for a Light Load",
                "半坏木盾只重 1。重 1.5 的调香师盾、红棘木盾和圣句木盾分别有 45、47、47 防御强度。同样重 1.5 的小圆盾需要 13 灵巧，长处是发动更快的小圆盾格挡。",
                "The Rickety Shield weighs just 1. At 1.5 weight, the Perfumer’s Shield, Red Thorn "
                "Roundshield and Scripture Wooden Shield have 45, 47 and 47 guard boost. The Buckler also "
                "weighs 1.5. It takes 13 Dexterity and offers the faster Buckler Parry.",
                (
                    "er:weapon:30030000", "er:weapon:30010000", "er:weapon:30070000", "er:weapon:30080000",
                    "er:weapon:30000000", "er:skill:303",
                ),
            ),
            Chapter(
                "可保留右手战技的小盾", "Small Shields That Leave the Weapon Skill Ready",
                "蛇人盾与蓝白木盾都重 2，前者的火减伤率为 48，后者的魔力减伤率为 45。铁圆盾和冰纹铁盾都重 3，防御强度为 51。枷锁盾更重一些，还能提高抗死度。这组小盾默认都没有自己的战技。",
                "These shields all start with No Skill. At weight 2, the Man-Serpent’s Shield has 48 fire "
                "negation and the Blue-White Wooden Shield 45 magic. The Iron Roundshield and Ice Crest "
                "Shield weigh 3 with 51 guard boost. The slightly heavier Pillory Shield raises Vitality.",
                (
                    "er:weapon:30020000", "er:weapon:30100000", "er:weapon:30120000", "er:weapon:30140000",
                    "er:weapon:30040000",
                ),
            ),
            Chapter(
                "兼顾抗性和格挡的小盾", "Small Shields for Resistances or Guard Boost",
                "裂缝盾提高理智度。旋角盾稍微提高免疫力、健壮度和理智度。两者都重 2，防御强度分别是 47、44。同重量的铁铆钉木盾有 49，重 3 的金黄铁盾有 51。它们都能直接用格挡。",
                "The Rift Shield raises Focus. The Spiralhorn Shield gives smaller boosts to Immunity, "
                "Robustness and Focus. Both weigh 2 with 47 and 44 guard boost respectively. The Riveted "
                "Wooden Shield offers 49 at weight 2 and the Gilded Iron Shield 51 at weight 3. Each starts "
                "with Parry.",
                ("er:weapon:30110000", "er:weapon:30190000", "er:weapon:30090000", "er:weapon:30130000"),
            ),
            Chapter(
                "挡下攻击后用黑夜式奉还", "Revenge of the Night After a Block",
                "黑夜盾一挡住攻击就发动黑夜式奉还，能借力加重还击。要用这个效果，按战技键，和防反用的重攻击分开。想挡下法术再还击，可选自带黄金式奉还的黄金树大盾。",
                "Use Revenge of the Night just after blocking to power up the Shield of Night’s response. "
                "Press the skill button for this move. A heavy attack triggers the regular guard counter. To "
                "return sorceries and incantations, the Erdtree Greatshield has Golden Retaliation.",
                ("er:weapon:21550000", "er:skill:5440", "er:weapon:32080000", "er:skill:1196"),
            ),
            Chapter(
                "带盾前冲与远处出手", "Pushing Back or Attacking at Range",
                "黄金狮子盾的咆哮冲击能在防御姿势下推开一片敌人。想留出距离，盘蛇盾用毒蛇咬杀让蛇头伸出，流纹盾能把盾投出去。这些是各自固定的战技。",
                "The Golden Lion Shield’s Roaring Bash pushes enemies back over a wide area from a guarded "
                "stance. For reach, the Coil Shield extends its snake with Viper Bite and the Smithscript "
                "Shield can be thrown with Discus Hurl. Their skills are fixed.",
                (
                    "er:weapon:31530000", "er:skill:5480", "er:weapon:30200000", "er:skill:1007",
                    "er:weapon:30510000", "er:skill:5370",
                ),
            ),
            Chapter(
                "低力气需求的大盾", "Greatshields at Lower Strength",
                "木制大盾只需 14 力气，防御强度为 62。君王军大盾需 16 力气，防御强度为 63。水母盾重 8，可用共鸣愤怒提高攻击力。神圣绘画盾重 9，能缓慢回血。兽纹黄金盾需 24 "
                "力气，物理减伤率为 100。",
                "The Wooden Greatshield takes 14 Strength for 62 guard boost. The Lordsworn’s Shield needs "
                "16 for 63. The Jellyfish Shield weighs 8 and offers Contagious Fury to raise attack power. "
                "The Icon Shield weighs 9 and slowly restores HP. Golden Beast Crest takes 24 Strength for "
                "100 physical negation.",
                (
                    "er:weapon:32290000", "er:weapon:32300000", "er:weapon:32120000", "er:skill:1197",
                    "er:weapon:32140000", "er:weapon:32090000",
                ),
            ),
            Chapter(
                "塔盾的属性取舍", "Choosing a Tower Shield by Damage Type",
                "同样需要 30 力气，城寨塔盾擅长挡魔力和火，交错树塔盾偏火和圣，逆鹰塔盾偏魔力和圣，这些强项的减伤率都是 66。龙塔盾多重 1，火减伤率为 67。四面都自带盾牌冲击。",
                "At 30 Strength, the Manor Towershield offers 66 against magic and fire, Crossed-Tree 66 "
                "against fire and holy, and Inverted Hawk 66 against magic and holy. The Dragon Towershield "
                "weighs one more and has 67 fire negation. All four come with Shield Bash.",
                ("er:weapon:32190000", "er:weapon:32200000", "er:weapon:32210000", "er:weapon:32000000"),
            ),
            Chapter(
                "挡魔法、火和圣属性的大盾", "Greatshields for Magic, Fire and Holy Damage",
                "日蚀纹大盾和杜鹃大盾都需 32 力气，魔力减伤率分别为 72 和 70。红狮子大盾需 30 力气，火减伤率为 70。要挡圣属性，圣树纹大盾有 79，黑铁大盾有 84，分别需要 36 "
                "和 35 力气。",
                "At 32 Strength, the Eclipse Crest Greatshield offers 72 magic negation and the Cuckoo "
                "Greatshield 70. The Redmane Greatshield needs 30 Strength for 70 fire negation. For holy "
                "damage, compare Haligtree Crest at 79 and 36 Strength with the Black Steel Greatshield at "
                "84 and 35 Strength.",
                (
                    "er:weapon:32240000", "er:weapon:32250000", "er:weapon:32230000", "er:weapon:32280000",
                    "er:weapon:32500000",
                ),
            ),
            Chapter(
                "无战技大盾的力气门槛", "Heavy Shields That Keep the Weapon Skill",
                "名门大盾需 32 力气，黄金大盾需 34，金黄大盾需 36。三者都能让右手直接发动战技。若看重防御强度，黄金大盾有 72，另两面都是 71。",
                "The Distinguished Greatshield needs 32 Strength, the Golden Greatshield 34 and the Gilded "
                "Greatshield 36. All three leave the right-hand skill ready. For guard boost the Golden "
                "Greatshield has 72, compared with 71 on the other two.",
                ("er:weapon:32020000", "er:weapon:32260000", "er:weapon:32270000"),
            ),
            Chapter(
                "盾牌冲击的出血、毒与属性伤害", "Shield Bash with Buildup or Elemental Damage",
                "靠盾牌冲击还手，罪人盾有 50 出血累积量，铁棘大盾和钉墙盾各有 70，蚂蚁头盾则有 90 毒累积量。熏烧盾的攻击带火，龙爪盾带雷，熔炉角盾以物理伤害为主。",
                "For Shield Bash, the Shield of the Guilty has 50 blood loss buildup, the Briar Greatshield "
                "and Spiked Palisade Shield 70 each, and Ant’s Skull Plate 90 poison buildup. The Smoldering "
                "Shield adds fire, the Dragonclaw Shield lightning and the Crucible Hornshield deals "
                "physical damage.",
                (
                    "er:weapon:31170000", "er:weapon:32050000", "er:weapon:32170000", "er:weapon:32220000",
                    "er:weapon:30150000", "er:weapon:32040000", "er:weapon:32030000",
                ),
            ),
            Chapter(
                "高力气大盾的防御强度", "Guard Boost on High-Strength Greatshields",
                "独眼盾和颜面盾的防御强度为 69 和 75，前者用火焰唾球，后者能持续喷火。指纹石盾需 48 力气，强度 77，能换突进冲击。铜绿大盾需 49 力气，强度 "
                "82，自带穆尔的突击，按住能冲得更远。",
                "The One-Eyed Shield offers 69 guard boost and fires an explosive shot. The Visage Shield "
                "has 75 and can sustain a jet of fire. Fingerprint Stone Shield needs 48 Strength for 77 and "
                "can take Shield Crash. The Verdigris Greatshield needs 49 for 82. Hold Moore’s Charge to "
                "travel farther.",
                (
                    "er:weapon:32150000", "er:skill:1001", "er:weapon:32160000", "er:skill:1002",
                    "er:weapon:32130000", "er:weapon:32520000", "er:skill:5230",
                ),
            ),
            Chapter(
                "临时无敌与持续防护", "Brief Invulnerability or Lasting Protection",
                "黄铜盾和黑铁大盾都能换上无敌或圣域。无敌适合迎着来招短暂避伤。要和队友守住一处，用圣域留下持续回血、提高防御力的区域。",
                "The Brass Shield and Black Steel Greatshield can take Vow of the Indomitable or Holy "
                "Ground. Time the first for brief invulnerability. To hold a position together, use Holy "
                "Ground to heal allies in the area and raise their defense.",
                ("er:gem:70100", "er:skill:701", "er:gem:70200", "er:skill:702"),
            ),
        ),
    ),
    Collection(
        "jump-attacks", "跳跃攻击与跳劈", "Jump Attacks and Leaping Slashes",
        "跳起后接重攻击更容易打破敌人的平衡。钩爪护符和猛禽黑羽能强化跳攻。",
        "Jump and press heavy attack to help break an enemy’s stance. The Claw Talisman and Raptor’s Black "
        "Feathers strengthen jump attacks. For a forward flip into a slam, compare Lion’s Claw and Savage "
        "Lion’s Claw.",
        (
            Chapter(
                "强化跳攻的胸甲与护符", "Chest Armor and a Talisman for Jump Attacks",
                "猛禽黑羽和守墓鸟黑羽铠甲都强化跳跃攻击。前者重 7.7，在贤者的洞窟一带找，后者重 7.4，可从峡谷北方查起。要保留原来的胸甲，也可以在城墙塔附近找钩爪护符。",
                "Raptor’s Black Feathers and Gravebird’s Blackquill Armor both boost jump attacks. Find the "
                "first near Sage’s Cave at weight 7.7 and the second near Ravine North at 7.4. To keep your "
                "current armor, look for the Claw Talisman near Rampart Tower.",
                (
                    "er:protector:930100", "er:protector:5230100", "er:accessory:2180", "er:place:31190",
                    "er:place:690014", "er:place:100005",
                ),
            ),
            Chapter(
                "跳劈破势与高处落下攻击", "Breaking Stance and Plunging from Above",
                "跳起后按重攻击，敌人失去平衡就有机会接致命一击，短剑护符能强化这一击。商人卖的文件还提到火焰战车的弱点。若能从上方落下，瞄准车顶烟孔攻击。",
                "Use a jumping heavy attack to break stance, then look for a critical hit. The Dagger "
                "Talisman strengthens that critical hit. For Flame Chariots, the merchant’s note suggests "
                "finding higher ground and aiming a plunging attack at the vent on top.",
                ("er:goods:9104", "er:accessory:2090", "er:goods:8707"),
            ),
            Chapter(
                "跳劈破势后的两种处决武器", "Two Critical Weapons After a Jumping Heavy",
                "想在跳劈后换轻武器处决，可备一把慈悲短剑。已有 34 力气、8 灵巧，可直接用斩身大柴刀跳劈，敌人失去平衡后继续用它打致命一击。若准备接着进攻，介错刀会在处决后提高攻击力。",
                "Keep Misericorde handy for a light critical weapon. At 34 Strength and 8 Dexterity, use "
                "Executioner’s Greataxe for both the jumping heavy and the critical hit after a stance "
                "break. Blade of Mercy raises attack power after the critical hit.",
                ("er:weapon:1030000", "er:weapon:15080000", "er:goods:9140", "er:accessory:8230"),
            ),
            Chapter(
                "猎犬长牙与猛禽钩爪", "Bloodhound’s Fang or Raptor Talons",
                "两件武器都擅长空中攻击。打倒「猎犬骑士」达瑞威尔可拿猎犬长牙，需要 18 力气、17 灵巧，重 11.5。轻装可在贤者的洞窟一带找猛禽钩爪，只需 6 力气、14 灵巧，重 1.5。",
                "Both weapons excel in the air. Defeat Bloodhound Knight Darriwil for Bloodhound’s Fang. It "
                "weighs 11.5 and needs 18 Strength and 17 Dexterity. For a lighter option, look near Sage’s "
                "Cave for Raptor Talons at weight 1.5, 6 Strength and 14 Dexterity.",
                ("er:weapon:8030000", "er:npc:904290520", "er:weapon:22030000"),
            ),
            Chapter(
                "后翻追击与受击起跳", "Backflips and Leaping Away from a Hit",
                "猎犬剑技先上砍后翻，再按重攻击才会向前追击。猛禽钩爪自带碎步，也可在学院正门口一带找潜雾猛禽战灰来换招。用潜雾猛禽压低身形，受到攻击就会展翼跃起。",
                "Bloodhound’s Finesse cuts upward into a backflip. Press heavy attack afterwards to chase. "
                "Raptor Talons start with Quickstep. For a reactive leap, replace it with Raptor of the "
                "Mists, found around Main Academy Gate. An incoming hit triggers the wings as you crouch.",
                (
                    "er:gem:80200", "er:skill:802", "er:place:620005", "er:skill:1175", "er:skill:800",
                    "er:gem:80000",
                ),
            ),
            Chapter(
                "流纹斧的跳跃投掷", "Throwing the Smithscript Axe in Midair",
                "在泰乌尔锻造遗迹一带找流纹斧。重攻击和跳跃重攻击都能把斧子掷出，流纹大槌则用重攻击或冲刺重攻击投掷。想增强投掷武器时的攻击，可选锻造术护符。",
                "Look for the Smithscript Axe near Taylew’s Ruined Forge. Throw it with a heavy attack on "
                "the ground or in the air. The Smithscript Greathammer uses a heavy or running heavy attack "
                "instead. The Smithing Talisman strengthens weapon throws.",
                ("er:weapon:14500000", "er:weapon:12500000", "er:accessory:8110", "er:place:42030"),
            ),
            Chapter(
                "跳劈前强化下一击", "Preparing the Next Hit",
                "猛禽钩爪和大剑都可装决心或侍王骑士的决心。用战技强化下一击，再把这一击留给跳劈。侍王骑士的决心提升幅度更大。有了砥石小刀，就能在赐福换战灰。",
                "Raptor Talons and the Claymore can take Determination or Royal Knight’s Resolve. Use the "
                "skill, then spend the boosted hit on a jumping heavy attack. Royal Knight’s Resolve gives "
                "the larger boost. Change skills at a site of grace with the Whetstone Knife.",
                (
                    "er:gem:60000", "er:skill:600", "er:gem:60100", "er:skill:601", "er:goods:8590",
                    "er:goods:9116",
                ),
            ),
            Chapter(
                "岩石剑与破势灵药", "Cragblade and Stance-Breaking Physick",
                "想让跳劈更容易打破平衡，可给大剑换上岩石剑，强化攻击力和破势能力。灵药里选岩刺破露滴也能帮助破势。名字相近的大刺破露滴和斧护符强化的是蓄力攻击。",
                "Put Cragblade on the Claymore to increase attack power and make it easier to break stance. "
                "Stonebarb Cracked Tear in your Physick also helps break stance. The similarly named Spiked "
                "Cracked Tear and the Axe Talisman boost charged attacks.",
                (
                    "er:gem:60700", "er:skill:607", "er:goods:11026", "er:goods:250", "er:goods:9115",
                    "er:goods:11014", "er:accessory:2130",
                ),
            ),
            Chapter(
                "狮子斩与勇猛狮子斩", "Lion’s Claw and Savage Lion’s Claw",
                "大剑需要 16 力气、13 灵巧，自带狮子斩，发动战技就会翻身前劈。想再砸一次，可在大桥北方一带找勇猛狮子斩，换上后重复发动即可追击。两种战灰都能装在黑铁大锤上。",
                "The Claymore takes 16 Strength and 13 Dexterity. Its Lion’s Claw carries you into a forward "
                "flip and slam. For a second blow, look near Greatbridge, North for Savage Lion’s Claw and "
                "repeat the skill after equipping it. The Black Steel Greathammer accepts either Ash.",
                (
                    "er:weapon:3180000", "er:skill:100", "er:gem:10000", "er:gem:415000", "er:skill:4150",
                    "er:place:680005", "er:weapon:12520000",
                ),
            ),
            Chapter(
                "换成巨剑或锤矛起跳", "Leaping with a Greatsword or Mace",
                "想练翻身下劈，锤矛只要 12 力气、7 灵巧，混种大剑要 16 力气、10 灵巧，巨剑则要 31 力气、12 灵巧。三件都能装两种狮子斩。战技直接起跳，想使普通跳劈则先跳再按重攻击。",
                "Mace needs 12 Strength and 7 Dexterity, Bastard Sword 16 and 10, and Greatsword 31 and 12. "
                "All three accept both Lion’s Claw skills. The skill starts its own leap. For an ordinary "
                "jumping heavy, jump first and then press heavy attack.",
                ("er:weapon:11000000", "er:weapon:3000000", "er:weapon:4000000"),
            ),
            Chapter(
                "猎龙大刀与光速斩的蓄力", "Charging Dragonwound Slash or Lightspeed Slash",
                "在龙洞一带找猎龙大刀。伤龙斩跳到最高处再劈下，蓄力还能将气向前释放。用神祇与王的追忆换拉塔恩的大剑（光），光速斩会在下劈后接连追击，蓄力能增伤并增加追击次数。",
                "Seek the Dragon-Hunter’s Great Katana around Dragon’s Pit. Dragonwound Slash cuts down at "
                "the peak of the leap. Charge it to send out a wave. Trade the Remembrance of a God and a "
                "Lord for the Greatsword of Radahn (Light). Charging Lightspeed Slash strengthens the blow "
                "and adds follow-up hits.",
                (
                    "er:weapon:66510000", "er:skill:5000", "er:place:43010", "er:weapon:4550000",
                    "er:skill:5580", "er:goods:2002907",
                ),
            ),
            Chapter(
                "王室巨剑的寒气与土龙鳞剑的熔岩", "Wolf’s Assault and Magma Guillotine",
                "王室巨剑需 26 力气、18 灵巧、22 智力。狼袭会翻身插剑，拔剑时才引发寒气爆炸。土龙鳞剑需 24 力气、15 灵巧、18 信仰，熔岩断首落地时就引爆熔岩，还能再次发动追击。",
                "Wolf’s Assault on the Royal Greatsword plants the blade, then detonates frost as you pull "
                "it free. It takes 26 Strength, 18 Dexterity and 22 Intelligence. Magma Wyrm’s Scalesword "
                "takes 24 Strength, 15 Dexterity and 18 Faith. Magma Guillotine erupts on impact and can "
                "follow up.",
                ("er:weapon:4060000", "er:skill:1025", "er:weapon:8040000", "er:skill:1176"),
            ),
            Chapter(
                "罗蕾塔的斩击与天使羽翼", "Loretta’s Slash and Angel’s Wings",
                "罗蕾塔的战镰自带罗蕾塔的斩击，前跳时灌入魔力再向下斩。想换武器使这招，同名战灰适用于长柄武器和双头剑。展翼镰刀的天使羽翼则能妨碍敌人用圣杯瓶恢复。",
                "Loretta’s War Sickle comes with Loretta’s Slash, a forward leap into a magic-infused cut. "
                "The matching Ash fits compatible polearms and twinblades. The Winged Scythe’s Angel’s Wings "
                "can hinder an enemy’s recovery from flasks.",
                ("er:weapon:18100000", "er:skill:118", "er:gem:11800", "er:weapon:19060000", "er:skill:1189"),
            ),
            Chapter(
                "单翼架式的跳刺", "The Leaping Thrust from Wing Stance",
                "仕女剑和伊德斯剑都能把贯穿换成单翼架式。摆好架式，轻攻击出三连斩，重攻击才是跳刺。战灰可在城主的房间附近找。若习惯维持架式一段时间再出手，可考虑蕾菈娜的浮雕坠饰。",
                "Replace Impaling Thrust on Milady or the Idus Sword with Wing Stance. From the stance, use "
                "light attack for three cuts or heavy attack for a leaping thrust. Look near the "
                "Castle-Lord’s Chamber for the Ash. Rellana’s Cameo rewards holding the stance before "
                "attacking.",
                (
                    "er:gem:412000", "er:skill:4120", "er:weapon:67500000", "er:weapon:67530000",
                    "er:skill:101", "er:gem:10100", "er:place:682001", "er:accessory:8220",
                ),
            ),
            Chapter(
                "风暴袭击与熔炉百相之羽", "Storm Assault or a Winged Charge",
                "风暴袭击可在通城隧道一带找，向前跃刺后还会卷起风暴。双头剑能用这招，也能换上熔炉百相之羽，把原本的展翼突进变成回旋攻击。",
                "Look near Castleward Tunnel for Storm Assault. Leap forward, plunge the weapon down and "
                "stir up a storm on impact. The Twinblade also takes the Ash that grants golden wings. On "
                "this weapon, the winged charge becomes a spinning attack.",
                (
                    "er:gem:12200", "er:skill:122", "er:place:100002", "er:weapon:10000000", "er:gem:200100",
                    "er:skill:2001",
                ),
            ),
            Chapter(
                "重力旋刺与癫火突击", "Spinning Gravity Thrust and Frenzyflame Thrust",
                "大剑能换上重力旋刺，先悬空再旋身刺出，重复发动能再刺一次。维克的战矛自带癫火突击，前跳刺地引发爆炸，自己也会累积发狂。",
                "Equip Spinning Gravity Thrust on the Claymore to hang in the air and drill forward. Repeat "
                "for another thrust. Vyke’s War Spear comes with Frenzyflame Thrust, a leaping plunge that "
                "detonates on impact and also builds madness on the wielder.",
                ("er:gem:400000", "er:skill:4000", "er:weapon:17050000", "er:skill:1050"),
            ),
            Chapter(
                "黄金穿刺与黄金碎击", "Golden Crux and Gold Breaker",
                "用癫火之王的追忆换永罚大剑，黄金穿刺从上方刺下。没能贯穿敌人时，再次发动可在周围展开倒刺。想从空中直接砸下，用艾尔登的追忆换玛莉卡的石槌，发动黄金碎击。",
                "Trade the Remembrance of the Lord of Frenzied Flame for the Greatsword of Damnation. Golden "
                "Crux strikes from above. If it fails to skewer the target, repeat to spread barbs around "
                "you. For an overhead slam, trade the Elden Remembrance for Marika’s Hammer and use Gold "
                "Breaker.",
                (
                    "er:weapon:3510000", "er:skill:5220", "er:goods:2002908", "er:weapon:11150000",
                    "er:skill:1029", "er:goods:2963",
                ),
            ),
            Chapter(
                "坠落震击与黄金冲击波", "Ground Slam and Golden Shockwaves",
                "坠落震击向前跳起后坐地，落点会出现冲击波。黄金坠落震击会打出黄金冲击波。前一种战灰带厚重属性，后一种带神圣属性，大剑和猛禽钩爪都能选用。",
                "Ground Slam leaps forward and lands seat-first in a shockwave. Golden Slam sends out a "
                "golden wave. The first Ash offers Heavy affinity and the second Sacred. Both the Claymore "
                "and Raptor Talons can take either.",
                ("er:gem:50600", "er:skill:506", "er:gem:50700", "er:skill:507"),
            ),
            Chapter(
                "自带黄金树坠落震击的仪式杖", "Colossal Weapons with Erdtree Slam",
                "化身仪式杖和腐败仪式杖都需要 34 力气、8 灵巧，自带黄金树坠落震击。前者还需 24 信仰，后者重 18，基础猩红腐败累积量为 75。",
                "The Staff of the Avatar and Rotten Staff both need 34 Strength and 8 Dexterity and come "
                "with Erdtree Slam. The first also requires 24 Faith. The Rotten Staff weighs 18 and starts "
                "with 75 scarlet rot buildup.",
                ("er:weapon:23070000", "er:weapon:23140000", "er:skill:1193"),
            ),
            Chapter(
                "先用战技再接雷电跳斩", "Lightning Follow-ups with a Heavy Attack",
                "老将的义足先用风暴踢击在原地卷风，再接重攻击跃起带雷斩击。死骑士长柄斧则先化为雷电向前移动，再接重攻击使出跳跃斩。找这把长柄斧可从蝎河地下墓地一带查起。",
                "Storm Kick on the Veteran’s Prosthesis starts with a storm at your feet. Follow with a "
                "heavy attack to leap with lightning. The Death Knight’s Longhaft Axe dashes forward as "
                "lightning before its heavy follow-up delivers a leaping slash. Look around Scorpion River "
                "Catacombs for the axe.",
                (
                    "er:weapon:21120000", "er:skill:1190", "er:weapon:15500000", "er:skill:5140",
                    "er:place:40010",
                ),
            ),
            Chapter(
                "回旋断首的两种追击", "Two Follow-ups to Spinning Guillotine",
                "用融泥的追忆换来的融泥大柴刀需要 28 力气、10 灵巧、15 感应。使出回旋断首后，重复发动能消耗精力连续敲击，改按重攻击则会跳起回旋。",
                "Trade the Remembrance of Putrescence for the Putrescence Cleaver. It needs 28 Strength, 10 "
                "Dexterity and 15 Arcane. Repeat Spinning Guillotine to keep chopping while stamina lasts, "
                "or press heavy attack after the first blow for a leap into a spin.",
                ("er:weapon:8500000", "er:skill:5080", "er:goods:2002910"),
            ),
            Chapter(
                "腾空连斩与退身", "Aerial Flurries and Retreats",
                "用腐败女神的追忆换玛莲妮亚的义手刀，需 16 力气、48 灵巧。水鸟乱舞单脚跃起连斩，再次发动最多能追击两次。艾琉诺拉的双头刀也能跃起连斩，血刃乱舞追击后会拉开距离。",
                "Trade the Remembrance of the Rot Goddess for the Hand of Malenia. It takes 16 Strength and "
                "48 Dexterity. Waterfowl Dance leaps into a flurry with up to two follow-ups. Eleonora’s "
                "Poleblade also opens Bloodblade Dance with a leap, but its follow-up creates distance.",
                ("er:weapon:9020000", "er:skill:1028", "er:goods:2954", "er:weapon:10050000", "er:skill:1179"),
            ),
            Chapter(
                "野兽爪的起跳方向", "Directing a Beast Claw Leap",
                "野兽爪自带野兽爪击，压低身体后跃起撕抓。若想先选踏步方向，在玛努斯·美特大教堂一带找野兽突袭，换上后可向前后左右踏步再扑击，还能接重攻击。红熊爪的红熊猎法不能更换。",
                "The Beast Claw comes with Savage Claws for a low crouch into a pounce. Find Raging Beast "
                "around the Cathedral of Manus Metyr to step forward, back or sideways before leaping, then "
                "follow with a heavy attack. The Red Bear’s Claw has a fixed skill, Red Bear Hunt.",
                (
                    "er:weapon:68500000", "er:skill:4070", "er:gem:407000", "er:gem:406000", "er:skill:4060",
                    "er:place:690006", "er:weapon:68510000", "er:skill:4080",
                ),
            ),
            Chapter(
                "反手剑从侧面切入", "Sidestepping a Guard with Backhand Blades",
                "对手一直举盾，可用死角一击从侧面贴近，往左或往右绕开防御。反手剑、流纹圆刃刀和逆刃曲剑都自带这招。这里看的是从哪一侧切入，无需先按跳跃。",
                "Against a raised shield, use Blind Spot to dart in from the left or right and slip past the "
                "guard. The Backhand Blade, Smithscript Cirque and Reverse-Bladed Sword all come with this "
                "skill. Choose the side as you use it, without a separate jump input.",
                (
                    "er:weapon:64500000", "er:weapon:64510000", "er:weapon:64530000", "er:skill:4090",
                    "er:gem:409000",
                ),
            ),
            Chapter(
                "落叶旋风脚的腾空下踢", "Rising Kicks with Dryleaf Whirlwind",
                "落叶格斗术和丹恩流踢击术都需 8 力气、8 灵巧，自带发劲。想回旋踢起再向下劈落，可在劳弗古遗迹（东方）一带找落叶旋风脚战灰。裂石护符和神鸟战士腿甲都能强化踢击。",
                "Dryleaf Arts and Dane’s Footwork both need 8 Strength and 8 Dexterity and start with Palm "
                "Blast. Look near Rauh Ancient Ruins, East for Dryleaf Whirlwind to rise on spinning kicks "
                "and finish with a downward blow. The Shattered Stone Talisman and Divine Bird Warrior "
                "Greaves boost kicks.",
                (
                    "er:gem:200000", "er:skill:2000", "er:weapon:60500000", "er:weapon:60510000",
                    "er:skill:4010", "er:gem:401000", "er:place:694001", "er:accessory:8030",
                    "er:protector:5253300",
                ),
            ),
            Chapter(
                "黄金刀刃与黑剑祷告", "Blade of Gold and the Black Blade Incantation",
                "用使命短刀发动黄金刀刃，能跃起射出圣属性刀光。祷告黑剑要用黑剑的追忆兑换，需要 46 信仰、26 专注值，施展时会向前跳斩并释放光波，还能追击一次。",
                "The Blade of Calling’s Blade of Gold launches a holy projectile from a leap. Trade the "
                "Remembrance of the Black Blade for the Black Blade incantation. At 46 Faith and 26 FP it "
                "carries you into a leaping slash and releases a wave of light, with one follow-up available.",
                ("er:weapon:1160000", "er:skill:1037", "er:goods:7530", "er:goods:2956"),
            ),
            Chapter(
                "跳起后施放的龙飨吐息", "Dragon Communion Breaths in Midair",
                "这些龙飨祷告都需 23 信仰、15 感应，可在跳跃中施放，蓄力能延长吐息。亚基尔的火焰、史玛拉格的辉石和灵火吐息各需 36 专注值。玻列琉斯的冰雾与艾格基斯的腐败各需 "
                "48。龙飨印记能强化龙飨祷告。",
                "At 23 Faith and 15 Arcane, cast these in midair and charge for a longer breath. Agheel’s "
                "Flame, Smarag’s Glintstone Breath and Ghostflame Breath cost 36 FP each. Borealis’s Mist "
                "and Ekzykes’s Decay cost 48. The Dragon Communion Seal boosts these incantations.",
                (
                    "er:weapon:34080000", "er:goods:7001", "er:goods:7041", "er:goods:2007020",
                    "er:goods:7021", "er:goods:7031",
                ),
            ),
            Chapter(
                "龙心脏与吐息的祭坛", "Where to Look for Dragon Breaths",
                "龙心脏是龙飨仪式用的供品。找寒冰、腐败和辉石吐息，可到盖利德的大龙飨教堂查看。想换成灵火吐息，则去幽影之地的龙飨大祭坛。",
                "Dragon Hearts are offerings for Dragon Communion. Check the Cathedral of Dragon Communion "
                "in Caelid for the icy, scarlet rot and glintstone breaths. For Ghostflame Breath, visit the "
                "Grand Altar of Dragon Communion in the Realm of Shadow.",
                ("er:goods:10060", "er:place:640002", "er:place:684000"),
            ),
            Chapter(
                "龙王的空中吐息与雷云突刺", "The Dragonlord’s Breath or a Lightning Dive",
                "龙王的追忆可换普拉顿桑克斯的凋亡，需 36 信仰、62 专注值，能在跳跃中喷出金色吐息。想持剑飞向敌人，可用同一份追忆另加 20000 卢恩改换龙王岩剑，按住雷云化身能飞得更远。",
                "The Remembrance of the Dragonlord can buy Placidusax’s Ruin. Cast its golden breath "
                "mid-jump at 36 Faith and 62 FP. Alternatively, spend the remembrance and 20,000 runes on "
                "the Dragon King’s Cragblade. Hold Thundercloud Form to fly farther before diving in.",
                ("er:goods:2958", "er:goods:7050", "er:weapon:6040000", "er:skill:1026"),
            ),
            Chapter(
                "跳劈战技的伤害与专注值", "Damage and FP for Leaping Skills",
                "靠战技跳劈时，战士壶碎片能提高战技攻击力，亚历山大的碎片提升幅度更大。常用蓄力战技可考虑葛孚雷的肖像。常因专注值不足停手，可用卡利亚徽章降低战技消耗。",
                "For leaping skills, the Warrior Jar Shard raises skill attack power and the Shard of "
                "Alexander gives a larger boost. Consider the Godfrey Icon for charged skills. If FP runs "
                "low first, the Carian Filigreed Crest reduces the cost of using skills.",
                (
                    "er:accessory:1230", "er:accessory:1231", "er:accessory:3090", "er:accessory:6020",
                    "er:goods:9129",
                ),
            ),
        ),
    ),
)
