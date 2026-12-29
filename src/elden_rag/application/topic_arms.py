"""Weapon choices, skills and equipment for twinblades, backhand blades and claws."""

from .topic_collection_model import Chapter, Collection


ARMS: tuple[Collection, ...] = (
    Collection(
        "twinblades", "双头剑与多段连击", "Twinblades and Multi-Hit Combos",
        "双手共持双头剑能让两端轮番出招。想连斩后撤可用艾琉诺拉的双头刀，能持续贴住敌人则适合用艾珀莉亚蓄积光辉。",
        "Wield a twinblade in both hands to alternate its two ends. Eleonora’s Poleblade can retreat after a flurry, "
        "while Euporia rewards sustained contact with renewed lustre.",
        (
            Chapter(
                "双头剑与骑士双头剑的起手", "Twinblade and Twinned Knight Swords",
                "两把都要 18 灵巧。双头剑需 10 力气，重 7，骑士双头剑需 16 力气，重 8。双手共持能让两端接连命中，自带的回旋斩可以换掉。灵巧不够可带义手剑士的传说。",
                "Both need 18 Dexterity. The Twinblade requires 10 Strength and weighs 7. Twinned Knight Swords "
                "require 16 Strength and weigh 8. Either works in one hand. Use both hands to bring each end of the "
                "blade into the attack.",
                ("er:weapon:10000000", "er:weapon:10030000", "er:goods:9140", "er:accessory:1070", "er:goods:11022"),
            ),
            Chapter(
                "回旋斩与石像鬼的两把双头剑", "Spinning Slash and the Gargoyle’s Twinblades",
                "回旋斩横扫身边，再次发动能追斩。石像鬼的两把双头剑都要 18 力气、15 灵巧。石像鬼双头剑能换战灰。石像鬼黑双头剑还要 22 信仰，自带圣攻击，回旋斩固定。",
                "Use Spinning Slash again for a follow-up sweep. Both gargoyle weapons need 18 Strength and 15 "
                "Dexterity. The ordinary version and the two starting blades can replace this skill. The Black "
                "Blades also need 22 Faith, deal holy damage and keep Spinning Slash permanently.",
                (
                    "er:weapon:10080000", "er:weapon:10090000", "er:skill:103", "er:gem:10300", "er:npc:904770001",
                    "er:npc:904770600",
                ),
            ),
            Chapter(
                "神皮剥制剑与黑焰漩涡", "Godskin Peeler and Black Flame Tornado",
                "神皮剥制剑需 17 力气、22 灵巧。按住黑焰漩涡能持续转动武器，收招时刺向地面。这招可以换掉，也能用同名战灰装到普通双头剑上。",
                "The Godskin Peeler needs 17 Strength and 22 Dexterity. Hold Black Flame Tornado to keep spinning "
                "the weapon before driving it into the ground. The Peeler can change skills, and the Ash also fits "
                "the standard Twinblade.",
                ("er:weapon:10010000", "er:skill:221", "er:gem:22100", "er:npc:903560000", "er:npc:903575000"),
            ),
            Chapter(
                "艾琉诺拉的双头刀与血刃乱舞", "Eleonora’s Poleblade and Bloodblade Dance",
                "双头刀需 12 力气、21 灵巧、19 感应，物理与火攻击力各 72，出血累积 55。专属战技血刃乱舞跃入连斩，再次发动能边追击边拉开距离。感应不够可带外在神祇的传说。",
                "The Poleblade needs 12 Strength, 21 Dexterity and 19 Arcane. It has 72 physical and 72 fire attack "
                "with 55 bleed buildup. Its unique Bloodblade Dance leaps into a flurry. Use it again to strike as "
                "you withdraw.",
                ("er:weapon:10050000", "er:skill:1179", "er:npc:132700", "er:accessory:8020"),
            ),
            Chapter(
                "黑铁双头剑的圣属性搭配", "Holy Damage on the Black Steel Twinblade",
                "黑铁双头剑需 18 力气、15 灵巧、13 信仰。它自带圣攻击，额外附加圣攻击时效果更强。可将回旋斩换成神圣刀刃，远攻后暂时强化剑身，或用神圣砥石刀为适配的战灰选神圣属性。",
                "The Black Steel Twinblade needs 18 Strength, 15 Dexterity and 13 Faith and has innate holy damage. "
                "Swap Spinning Slash for Sacred Blade to launch a holy projectile and temporarily empower the "
                "weapon. The Sanctified Whetblade offers Sacred affinity with compatible skills.",
                (
                    "er:weapon:10510000", "er:skill:201", "er:gem:20100", "er:goods:8972", "er:accessory:1090",
                    "er:goods:11024",
                ),
            ),
            Chapter(
                "艾珀莉亚的光辉与漩涡", "Euporia’s Lustre and Vortex",
                "艾珀莉亚需 16 力气、16 灵巧、24 信仰。伤害敌人能恢复剑身的光辉，死诞者除外。艾珀莉亚漩涡会消耗光辉来加强身前的连击。带圣破露滴能增强圣攻击，圣对蝎也能增伤，但会降低减伤率。",
                "Euporia requires 16 Strength, 16 Dexterity and 24 Faith. Damaging enemies restores its lustre, "
                "except against Those Who Live in Death. The unique vortex cuts repeatedly in front of you and "
                "spends the restored lustre for more power.",
                ("er:weapon:10500000", "er:skill:5270", "er:accessory:2030", "er:goods:11031"),
            ),
            Chapter(
                "二连斩、剑舞与连续突刺", "Double Slash, Sword Dance and Thrusts",
                "二连斩压低身体出刀，第一轮之后还能追击两次。剑舞旋身连斩后可补下劈。想旋身连续突刺可选连击，想边刺边回血则用鲜血征收。",
                "Double Slash starts low and allows two more inputs. Sword Dance follows spinning cuts with a "
                "downward slash. Choose Repeating Thrust for a straight flurry or Blood Tax to take back HP as you "
                "stab.",
                (
                    "er:skill:112", "er:gem:11200", "er:skill:124", "er:gem:12400", "er:skill:109", "er:gem:10900",
                    "er:skill:108", "er:gem:10800",
                ),
            ),
            Chapter(
                "转动双头剑还是向前破盾", "Spinning in Place or Piercing a Guard",
                "想连着打面前的敌人，双头剑和骑士双头剑都能把回旋斩换成转啊转。遇到正面举盾的对手，可换贯穿蓄势踏前，或换无法防住的突刺。趁对手出招用突刺属性反击时，矛护符能提高伤害。",
                "Fit Spinning Weapon on Twinblade or Twinned Knight Swords for repeated hits directly ahead. "
                "Against a guard, step in with Impaling Thrust or use the unblockable Piercing Fang. Spear "
                "Talisman helps when a piercing hit catches an enemy mid-attack.",
                (
                    "er:gem:12000", "er:skill:120", "er:gem:10100", "er:skill:101",
                    "er:gem:10200", "er:skill:102", "er:accessory:2060",
                ),
            ),
            Chapter(
                "熔炉百相之羽与幻影共击", "Crucible Wings and Phantom Slash",
                "熔炉百相之羽装在双头剑上，飞起后会使出回旋攻击。幻影共击让幻影和本人接连进攻，还能追加追击。想在原地应付围攻，可用唤起风暴连续卷起旋风。",
                "Aspects of the Crucible: Wings gives a twinblade a spinning attack in flight. Phantom Slash sends a "
                "phantom into the attack with you and allows a follow-up. Stormcaller covers your surroundings with "
                "successive gusts.",
                ("er:skill:2001", "er:gem:200100", "er:skill:225", "er:gem:22500", "er:skill:123", "er:gem:12300"),
            ),
            Chapter(
                "突击、风暴袭击与跃斩", "Charge Forth, Storm Assault and Leaping Slashes",
                "突击沿直线冲向敌人，风暴袭击跃起后向下突刺。罗蕾塔的斩击用魔力强化跳斩。狮子斩翻身劈下，勇猛狮子斩能追加一轮攻击。",
                "Charge Forth rushes straight ahead. Storm Assault leaps into a plunging thrust, while Loretta’s "
                "Slash delivers a magic-infused leaping cut. Lion’s Claw flips into a chop and Savage Lion’s Claw "
                "allows a further attack.",
                (
                    "er:skill:105", "er:gem:10500", "er:skill:122", "er:gem:12200", "er:skill:118", "er:gem:11800",
                    "er:skill:100", "er:gem:10000", "er:skill:4150", "er:gem:415000",
                ),
            ),
            Chapter(
                "狩猎巨人、冰枪与寒气冻雾", "Giant Hunt, Ice Spear and Chilling Mist",
                "对付体型大的敌人，狩猎巨人能压低身形向上突刺。隔开一段距离可用冰枪，贴身则可用寒气冻雾放出雾气并给武器添上寒气。辉石砥石刀能让适配的战灰选用寒冷属性。",
                "Giant Hunt thrusts upward at large foes. Ice Spear strikes from a distance, while Chilling Mist "
                "spreads mist and coats the blade in frost. The Glintstone Whetblade adds Cold to compatible Ashes.",
                (
                    "er:skill:116", "er:gem:11600", "er:skill:202", "er:gem:20200", "er:skill:227", "er:gem:22700",
                    "er:goods:8973",
                ),
            ),
            Chapter(
                "先喷火再横扫，或引雷下劈", "Opening with Fire or Lightning",
                "想让神皮剥制剑先打出一片火焰再横扫，可把黑焰漩涡换成炎击，起手后按重攻击给剑身附火。改用雷击斩，下劈之后剑上会暂时带电。石像鬼双头剑也能换这两招，石像鬼黑双头剑不能。",
                "Swap Black Flame Tornado on Godskin Peeler for Flaming Strike. Press heavy after the burst "
                "to sweep and coat the weapon in fire. Lightning Slash leaves lightning on the blade after "
                "the downward cut. Gargoyle’s Twinblade accepts both, but Gargoyle’s Black Blades is fixed.",
                ("er:gem:21400", "er:skill:214", "er:gem:21700", "er:skill:217"),
            ),
            Chapter(
                "换战灰、复制与质变", "Changing Skills, Duplicating Ashes and Affinities",
                "取得砥石小刀后可在赐福为能换招的武器装战灰。铁制砥石刀可选厚重、锋利或优质。想让两把武器同时保留同一战灰，可带失力战灰找铁匠修古复制。",
                "With the Whetstone Knife, change Ashes on compatible weapons at a site of grace. The Iron Whetblade "
                "adds Heavy, Keen and Quality. To keep a skill on two weapons, bring a Lost Ash of War to Smithing "
                "Master Hewg for duplication.",
                (
                    "er:goods:8590", "er:goods:9116", "er:goods:9136", "er:goods:8970", "er:goods:10070",
                    "er:npc:121300",
                ),
            ),
            Chapter(
                "艾珀莉亚遇上死诞者", "When Euporia Cannot Build Lustre",
                "打死诞者时，艾珀莉亚无法靠命中恢复光辉，专用漩涡也换不掉。想换战灰针对这类敌人，可改拿黑铁双头剑，装圣律强化自己，或用共享圣律同时照顾附近同伴。",
                "Euporia cannot regain lustre from Those Who Live in Death, and its Vortex is fixed. "
                "Switch to the Black Steel Twinblade for Sacred Order on your weapon or Shared Order to "
                "help nearby allies as well.",
                ("er:gem:60400", "er:skill:604", "er:gem:60500", "er:skill:605"),
            ),
            Chapter(
                "切腹、血刃与出血增益", "Seppuku, Blood Blade and Blood Loss",
                "切腹让武器攻击更强、更容易打出出血，血刃则能隔空累积出血。两招都能装在普通双头剑上。附近发生出血时，白面具和鲜血君王的欢愉都能提高攻击力。",
                "Seppuku spends HP to strengthen your weapon. Blood Blade sends a cutting projectile to build bleed "
                "at range. Both fit the standard Twinblade. White Mask and Lord of Blood’s Exultation raise attack "
                "power when blood loss occurs nearby.",
                (
                    "er:gem:60600", "er:skill:606", "er:gem:22400", "er:skill:224", "er:goods:8974",
                    "er:protector:680000", "er:accessory:2160",
                ),
            ),
            Chapter(
                "血焰刀刃与出血油脂", "Bloodflame Blade and Blood Grease",
                "保留原战技也能给可附魔的右手武器加出血。血焰刀刃要 12 信仰、10 感应，消耗 20 专注值。出血油脂用根脂、血蔷薇各一份，另加一条绳索就能做快速涂抹的附绳版。",
                "Keep the skill and buff a compatible right-hand weapon. Bloodflame Blade costs 20 FP at 12 Faith "
                "and 10 Arcane. Blood Grease uses a Root Resin and a Bloodrose. Add a string for the faster "
                "drawstring version.",
                (
                    "er:goods:6320", "er:goods:9302", "er:goods:1440", "er:goods:1540", "er:goods:20775",
                    "er:goods:20723", "er:goods:15400",
                ),
            ),
            Chapter(
                "连击增伤、末击与回血", "Successive Hits, Finishers and Healing",
                "双头剑护符强化连续攻击的最后一击。经常打几下就得闪避，可选随连续命中提高攻击力的带翼剑徽章、米莉森的义手或连刺破露滴。神皮襁褓则把连击换成回血。",
                "Twinblade Talisman strengthens the final hit of a chain. If you often have to dodge before the "
                "finisher, the Winged Sword Insignias, Millicent’s Prosthesis and Thorny Cracked Tear reward "
                "successive hits. Godskin Swaddling Cloth restores HP through repeated attacks.",
                (
                    "er:accessory:2120", "er:accessory:2080", "er:accessory:2081", "er:accessory:1250",
                    "er:goods:11013", "er:accessory:5040",
                ),
            ),
            Chapter(
                "双手共持、跳跃攻击与战技", "Two-Handed Swings, Jump Attacks and Skills",
                "双手剑护符强化双手共持时的武器攻击。跳起开打可选钩爪护符、猛禽黑羽或守墓鸟黑羽铠甲。主攻战技可用壶碎片增强伤害，或用卡利亚徽章减少消耗。",
                "Two-Handed Sword Talisman strengthens weapon attacks with both hands on the weapon. Claw Talisman, "
                "Raptor’s Black Feathers and Gravebird’s Blackquill Armor favour jumping attacks. Jar shards "
                "strengthen damaging skills and Carian Filigreed Crest cuts their FP cost.",
                (
                    "er:accessory:8040", "er:accessory:2180", "er:protector:930100", "er:protector:5230100",
                    "er:accessory:1230", "er:accessory:1231", "er:accessory:6020",
                ),
            ),
            Chapter(
                "连攻时的精力上限与恢复", "Stamina Capacity and Recovery During Combos",
                "想延长一轮攻势，可用绿琥珀链坠或漫绿结晶露滴提高精力上限。需要频繁停手回精力时，绿龟护符、双首龟护符和涌绿结晶露滴能加快恢复。",
                "Use a Viridian Amber Medallion or Greenspill Crystal Tear to increase maximum stamina for longer "
                "chains. For shorter breaks between attacks, Green Turtle Talisman, Two-Headed Turtle Talisman and "
                "Greenburst Crystal Tear speed up recovery.",
                (
                    "er:accessory:1020", "er:accessory:1021", "er:accessory:1022", "er:accessory:7020",
                    "er:goods:11001", "er:accessory:1150", "er:accessory:7030", "er:goods:11010",
                ),
            ),
            Chapter(
                "两种腌制龟颈肉的材料", "Pickled Turtle Neck Recipes",
                "腌制龟颈肉可暂时加快精力恢复，用三颗罗亚果实、一份龟颈肉块和一株赫帕草。腌制老龟颈肉也要龟颈肉块，另用三颗拉答果实、蝎子肝和玉露各一份。",
                "Pickled Turtle Neck improves stamina recovery. Use three Rowa Fruits, one Turtle Neck Meat and one "
                "Herba. For Well-Pickled Turtle Neck use the meat with three Rada Fruits, one Scorpion Liver and one "
                "Dewgem.",
                (
                    "er:goods:9301", "er:goods:1100", "er:goods:20720", "er:goods:15090", "er:goods:20690",
                    "er:goods:2009301", "er:goods:2001170", "er:goods:2020001", "er:goods:2015030",
                    "er:goods:2020005",
                ),
            ),
            Chapter(
                "普通与失色锻造石", "Regular and Somber Smithing Stones",
                "普通武器用一号锻造石能升到＋3，八号升到＋24，最后用古龙岩锻造石升到＋25。特殊武器用一号失色锻造石升到＋1，九号升到＋9，最后用古龙岩失色锻造石升到＋10。",
                "Smithing Stone [1] takes a regular weapon to +3. An Ancient Dragon Smithing Stone finishes it at "
                "+25. For special weapons, Somber Smithing Stones [1] and [9] give +1 and +9, and a Somber Ancient "
                "Dragon Smithing Stone gives +10.",
                (
                    "er:goods:9131", "er:goods:10100", "er:goods:10107", "er:goods:10140", "er:goods:10160",
                    "er:goods:10200", "er:goods:10168",
                ),
            ),
        ),
    ),
    Collection(
        "backhand-blades", "反手剑与死角一击", "Backhand Blades and Blind Spot",
        "死角一击能从侧面绕过防御，迅斩能蓄力拉长突进距离。想保留远攻可选流纹圆刃刀，贴身连斩带踢击则选咒剑士圆刃刀。",
        "Blind Spot slips past a guard from the side. Charge Swift Slash for more reach. Smithscript Cirque offers a "
        "throw, while Curseblade’s Cirque follows its spinning cuts with a kick.",
        (
            Chapter(
                "反手剑与逆刃曲剑的门槛", "Backhand Blade and Reverse-Bladed Sword",
                "反手剑要 10 力气、13 灵巧，重 2。逆刃曲剑只要 9 力气、11 灵巧，重 3，旋身斩击之外还能突刺。两把都自带死角一击，可以换战灰。双手共持时两手各握一把。",
                "Backhand Blade needs 10 Strength and 13 Dexterity and weighs 2. Reverse-Bladed Sword needs 9 "
                "Strength and 11 Dexterity and weighs 3, with thrusts alongside its spinning cuts. Both start with "
                "Blind Spot and accept other skills.",
                ("er:weapon:64500000", "er:weapon:64530000", "er:goods:9140", "er:accessory:1070", "er:goods:11022"),
            ),
            Chapter(
                "死角一击绕防与迅斩追敌", "Blind Spot for Guards and Swift Slash for Pursuit",
                "敌人正面架盾时，用死角一击压低身体，向侧面踏出后攻击防御死角。敌人退开时可用角人的迅斩，蓄力能提高威力并延长踏步距离。两枚战灰都适用于可换招的反手剑，能赋予锋利属性。",
                "Against a raised shield, Blind Spot takes a low step to the side and strikes past the guard. Charge "
                "Swift Slash to reach a retreating foe with a stronger cut. Both Ashes give Keen affinity to "
                "compatible backhand blades.",
                ("er:skill:4090", "er:gem:409000", "er:skill:4100", "er:gem:410000", "er:npc:141400"),
            ),
            Chapter(
                "追上敌人前要不要蓄力", "Charging Before Closing the Gap",
                "迅斩要按住战技才会蓄力，追得更远时可配葛孚雷的肖像。若只是想顶住来招再贴身连砍，反手剑和逆刃曲剑都能把迅斩换成忍耐，换取短暂的强韧度和减伤。",
                "Hold Swift Slash to charge the dash for extra reach and consider Godfrey Icon for charged "
                "skills. To take a hit and keep cutting at close range, Backhand Blade and Reverse-Bladed "
                "Sword can trade Swift Slash for Endure’s brief poise and damage reduction.",
                ("er:accessory:3090", "er:gem:70000", "er:skill:700"),
            ),
            Chapter(
                "流纹圆刃刀的重攻击与战灰限制", "Smithscript Cirque Throws and Skill Limits",
                "流纹圆刃刀需要 9 力气、14 灵巧，智力和信仰各 11。智力或信仰不足，可分别用观星少女的传说或双指的传说补足。重攻击能投出圆刃刀，可配锻造术护符。自带的死角一击能换成迅斩，但不能装靠战技给武器附加属性攻击力的战灰。",
                "Smithscript Cirque needs 9 Strength, 14 Dexterity, 11 Intelligence and 11 Faith. Throw it with a "
                "heavy attack and use the Smithing Talisman for thrown attacks. You can replace Blind Spot with "
                "Swift Slash, but cannot fit Ashes whose skills add elemental attack to the weapon.",
                ("er:weapon:64510000", "er:accessory:8110", "er:accessory:1080", "er:accessory:1090"),
            ),
            Chapter(
                "咒剑士圆刃刀的灾厄之舞", "Curseblade’s Cirque and Deadly Dance",
                "咒剑士圆刃刀要 9 力气、22 灵巧，重 4.5，出血累积 45。专属战技灾厄之舞用旋身快斩起手，再次发动能接踢击。这把武器不能换战灰。咒剑士面具能提升灵巧，代价是理智降低，露滴圣杯瓶的恢复量也会减少。",
                "Curseblade’s Cirque needs 9 Strength and 22 Dexterity, weighs 4.5 and has 45 bleed buildup. Its "
                "fixed Deadly Dance opens with spinning slashes. Use it again for a kick. Choose another backhand "
                "blade for Blind Spot or Swift Slash.",
                (
                    "er:weapon:64520000", "er:skill:5350", "er:protector:5210000", "er:npc:905040400",
                    "er:goods:2200000",
                ),
            ),
            Chapter(
                "滑步、远闪与受击腾空", "Quick Steps, Longer Dodges and Mist Raven",
                "把普通反手剑的死角一击换成碎步，锁定后能绕着敌人移动。猎犬步法能跨出更远，瞬雷能低身疾进。潜雾猛禽要在来袭前压低身子，抓准时机就能腾空。",
                "Quickstep lets you circle a locked target and choose when to strike. Bloodhound’s Step covers more "
                "ground, while Blinkbolt makes a low dash. Time Raptor of the Mists just before a hit to rise into "
                "the air.",
                (
                    "er:skill:800", "er:gem:80000", "er:skill:801", "er:gem:80100", "er:skill:4130",
                    "er:gem:413000", "er:skill:802", "er:gem:80200",
                ),
            ),
            Chapter(
                "冲刺、翻滚和后跃后的攻击", "Attacking after a Dash, Roll or Backstep",
                "贯刺交错树强化冲刺攻击，回击交错树强化翻滚或后跃后接出的攻击。蕾妲铠甲兼顾这几种动作。熔炉薄翼护符能强化后跃，但会增加受到的伤害。",
                "Lacerating Crossed-Tree boosts dash attacks. Retaliatory Crossed-Tree boosts attacks after a roll "
                "or backstep. Leda’s Armor covers both patterns. Fine Crucible Feather Talisman improves backsteps "
                "at the cost of taking more damage.",
                (
                    "er:accessory:8140", "er:accessory:8130", "er:protector:5000100", "er:accessory:8010",
                    "er:goods:9138",
                ),
            ),
            Chapter(
                "旋身连斩与近距离牵引", "Spinning Cuts and Close-Range Pulls",
                "普通反手剑能用回旋斩横扫，或用剑舞向前连斩，追加输入还能向下劈。想让周围敌人靠近可换重力，贴在身前连续攻击则可用转啊转。",
                "The standard Backhand Blade can sweep with Spinning Slash or advance with Sword Dance and follow "
                "with a downward cut. Gravitas pulls nearby foes in. Spinning Weapon keeps striking in front of you.",
                (
                    "er:skill:103", "er:gem:10300", "er:skill:124", "er:gem:12400", "er:skill:209", "er:gem:20900",
                    "er:skill:120", "er:gem:12000",
                ),
            ),
            Chapter(
                "突进够不着时用落雷或冻霜", "Thunderbolt or Frost Beyond Blade Reach",
                "不想冲进人群，可给反手剑或逆刃曲剑换落雷，隔开距离接连引雷。敌人逼近时，冻霜踏地能把寒气铺到前方。若有时间蓄力，神兽冻霜踏地能覆盖更宽的范围。",
                "Backhand Blade and Reverse-Bladed Sword can call down repeated Thunderbolts from a distance. "
                "For enemies closing in, Hoarfrost Stomp spreads frost ahead. Charge Divine Beast Frost "
                "Stomp if you have time to cover a wider area.",
                (
                    "er:gem:21600", "er:skill:216", "er:gem:50100", "er:skill:501",
                    "er:gem:416000", "er:skill:4160",
                ),
            ),
            Chapter(
                "双吻毒蛾与双刺毒花的追击条件", "Poison Moth Flight and The Poison Flower Blooms Twice",
                "双吻毒蛾可对已中毒的目标追加伤害。双刺毒花也能对猩红腐败目标追击。附近出现中毒或腐败时，腐败眷属的欢愉和蘑菇王冠能提高攻击力。",
                "Poison Moth Flight deals extra damage to a poisoned target. The Poison Flower Blooms Twice can also "
                "exploit scarlet rot. Kindred of Rot’s Exultation and Mushroom Crown raise attack power when poison "
                "or rot occurs nearby.",
                (
                    "er:skill:119", "er:gem:11900", "er:skill:5050", "er:gem:505000", "er:accessory:2170",
                    "er:protector:2010000",
                ),
            ),
            Chapter(
                "中毒油脂与附绳中毒油脂", "Poison Grease and Drawstring Poison Grease",
                "想保留死角一击，可以给能涂油的反手剑暂时附毒。中毒油脂用一份根脂和一朵毒花，加一条绳索能做附绳版，适合在敌人退开时快速涂抹。",
                "Keep Blind Spot and apply poison to a blade that accepts grease. Mix one Root Resin and one "
                "Poisonbloom. Add a string to make the drawstring version for quicker use when an enemy backs off.",
                (
                    "er:goods:9388", "er:goods:1460", "er:goods:1560", "er:goods:20775", "er:goods:20650",
                    "er:goods:15400",
                ),
            ),
            Chapter(
                "血刃与出血增伤", "Blood Blade and Blood Loss Bonuses",
                "普通反手剑换上血刃，能从远处累积出血。咒剑士圆刃刀本身就有出血累积，能保留灾厄之舞。白面具和鲜血君王的欢愉要等附近发生出血才会增伤。",
                "Put Blood Blade on the standard Backhand Blade to build bleed with a projectile. Curseblade’s "
                "Cirque already builds bleed with its own moves. White Mask and Lord of Blood’s Exultation trigger "
                "when blood loss occurs nearby.",
                ("er:skill:224", "er:gem:22400", "er:protector:680000", "er:accessory:2160"),
            ),
            Chapter(
                "战灰更换、属性与复制", "Changing Skills, Affinities and Duplication",
                "带砥石小刀在赐福更换战灰。铁制砥石刀能为适配战灰增加厚重、锋利和优质选择，漆黑砥石刀提供毒、血和神秘。两把武器要同时用同一枚战灰，可找修古用失力战灰复制。",
                "Change Ashes at a site of grace with the Whetstone Knife. The Iron Whetblade adds Heavy, Keen and "
                "Quality where compatible. The Black Whetblade adds Poison, Blood and Occult. Bring a Lost Ash of "
                "War to Hewg to duplicate a skill for two weapons.",
                (
                    "er:goods:8590", "er:goods:9116", "er:goods:9136", "er:goods:8970", "er:goods:8974",
                    "er:goods:10070", "er:npc:121300",
                ),
            ),
            Chapter(
                "轻装与连续命中的攻击增益", "Light Equipment and Successive Hits",
                "反手剑和流纹圆刃刀都重 2，全身装备越轻，蓝色舞娘提供的攻击加成越高。贴身连续命中可用两种翼剑徽章、米莉森的义手或连刺破露滴提高攻击力，需要边打边回血则选神皮襁褓。",
                "Backhand Blade and Smithscript Cirque each weigh 2, making them easy to pair with Blue Dancer Charm "
                "on a light setup. The Winged Sword Insignias, Millicent’s Prosthesis and Thorny Cracked Tear boost "
                "successive hits. Godskin Swaddling Cloth restores HP.",
                (
                    "er:accessory:2110", "er:accessory:2080", "er:accessory:2081", "er:accessory:1250",
                    "er:goods:11013", "er:accessory:5040",
                ),
            ),
            Chapter(
                "战技伤害与连续追击的消耗", "Skill Damage and the Cost of Pursuit",
                "卡利亚徽章能减少战技消耗的专注值，壶碎片能提高攻击类战技的威力。连续追击耗尽精力时，绿龟护符、双首龟护符和涌绿结晶露滴能缩短恢复时间。",
                "Carian Filigreed Crest reduces the FP cost of skills. Jar shards enhance damaging skills. Green "
                "Turtle Talisman, Two-Headed Turtle Talisman and Greenburst Crystal Tear speed up stamina recovery "
                "between pursuits.",
                (
                    "er:accessory:6020", "er:accessory:1230", "er:accessory:1231", "er:accessory:1150",
                    "er:accessory:7030", "er:goods:11010",
                ),
            ),
            Chapter(
                "锻造石的起步与最后一级", "First and Final Upgrades",
                "普通武器从一号锻造石起步，八号能升到＋24，最后一级用古龙岩锻造石。特殊武器用失色锻造石，九号能升到＋9，古龙岩失色锻造石升到＋10。",
                "Regular weapons start with Smithing Stone [1] and reach +24 with [8]. Finish with an Ancient Dragon "
                "Smithing Stone. Special weapons reach +9 with Somber Smithing Stone [9] and +10 with a Somber "
                "Ancient Dragon Smithing Stone.",
                (
                    "er:goods:9131", "er:goods:10100", "er:goods:10107", "er:goods:10140", "er:goods:10160",
                    "er:goods:10200", "er:goods:10168",
                ),
            ),
        ),
    ),
    Collection(
        "beast-claws", "兽爪钩爪与突进", "Beast Claws, Claws and Lunging Attacks",
        "野兽爪能扑向敌人连抓，猎犬弯爪擅长快速贴身，黑夜爪能投掷追击。毒蛇牙适合改用剧毒消耗敌人。",
        "Beast Claw closes in with a flurry, Bloodhound Claws offer quick footwork and Claws of Night can reach a "
        "fleeing foe with a throw. Venomous Fang offers deadly poison.",
        (
            Chapter(
                "野兽爪与野兽爪击", "Beast Claw and Savage Claws",
                "野兽爪需 13 力气、11 灵巧，重 3，出血累积 45。自带的野兽爪击会压低身体跳起，接连挥爪撕抓。它可以换招，对应战灰限兽爪类使用。",
                "Beast Claw needs 13 Strength and 11 Dexterity, weighs 3 and has 45 bleed buildup. Savage Claws "
                "starts low and leaps into a flurry. You can replace it, and its Ash is specific to beast claws.",
                ("er:weapon:68500000", "er:skill:4070", "er:gem:407000", "er:npc:143100"),
            ),
            Chapter(
                "野兽突袭的方向与重攻击追击", "Directing Raging Beast and Following Up",
                "野兽爪换上野兽突袭后，可以指定踏步方向，扑向敌人后接重攻击补抓。想让这一轮连攻逐步增伤，可把连刺破露滴调入灵药。普通钩爪不能装野兽突袭。",
                "Raging Beast lets you choose the direction of the step on Beast Claw. Follow the lunge with a heavy "
                "attack for another swipe. Thorny Cracked Tear rewards successive hits. Hookclaws cannot equip "
                "Raging Beast.",
                ("er:gem:406000", "er:skill:4060", "er:goods:11013"),
            ),
            Chapter(
                "红熊爪与红熊猎法", "Red Bear’s Claw and Red Bear Hunt",
                "红熊爪需 20 力气、10 灵巧，重 4，出血累积也是 45。固定战技红熊猎法能撕出真空刃，起手之后最多还能追击两次。力气不足可配碎星的传说。要换成野兽突袭就得改用野兽爪。",
                "Red Bear’s Claw needs 20 Strength and 10 Dexterity, weighs 4 and also has 45 bleed buildup. Its "
                "fixed Red Bear Hunt tears the air and allows up to two follow-ups. Use Beast Claw instead if you "
                "want Raging Beast.",
                ("er:weapon:68510000", "er:skill:4080", "er:npc:142100", "er:accessory:1060", "er:goods:11021"),
            ),
            Chapter(
                "红熊的狮牙头盔与铁铆钉防具", "Red Bear’s Fang Helm and Iron Rivet Set",
                "狮牙头盔重 2.7，铁铆钉上衣、臂甲和腿甲合计 15.7。整套配红熊爪共重 22.4，想留出副武器的重量，可以换掉重 7.1 的上衣。",
                "Fang Helm weighs 2.7. The Iron Rivet chest, arms and legs add 15.7. With Red Bear’s Claw the total "
                "is 22.4. The 7.1 chest piece is the biggest place to save weight for a second weapon.",
                ("er:protector:5021000", "er:protector:5020100", "er:protector:5020200", "er:protector:5020300"),
            ),
            Chapter(
                "钩爪的双手攻击与碎步", "Paired Hookclaws and Quickstep",
                "钩爪需 8 力气、14 灵巧，重 2，出血累积 60。双手共持时两手各戴一副爪。锁定敌人后用碎步绕到侧面，就能接上近身连抓。",
                "Hookclaws need 8 Strength and 14 Dexterity, weigh 2 and have 60 bleed buildup. Wielding them with "
                "both hands puts a claw on each hand. Lock on and Quickstep to the side for a close flurry.",
                ("er:weapon:22000000", "er:skill:800", "er:gem:80000", "er:goods:9140"),
            ),
            Chapter(
                "猎犬弯爪与猎犬步法", "Bloodhound Claws and Bloodhound’s Step",
                "猎犬弯爪需要 10 力气、15 灵巧，出血累积 60，弯曲的爪刃能绕过防御。自带的猎犬步法比碎步移动更远。想用轻一些的钩爪，也能把猎犬步法战灰装上去。",
                "Bloodhound Claws require 10 Strength and 15 Dexterity, build 60 bleed and curl around a guard. "
                "Bloodhound’s Step travels farther than Quickstep. The Ash also fits the lighter Hookclaws.",
                ("er:weapon:22020000", "er:skill:801", "er:gem:80100", "er:npc:904290310", "er:goods:239000"),
            ),
            Chapter(
                "猛禽钩爪的跳跃与蓄力攻击", "Raptor Talons in the Air and on the Ground",
                "猛禽钩爪重 1.5，需 6 力气、14 灵巧，出血累积 60，自带碎步。跳跃攻击可配钩爪护符和猛禽黑羽，也能把上衣换成重 7.4 的守墓鸟黑羽铠甲。改用蓄力攻击时，斧护符和大刺破露滴更合适。",
                "Raptor Talons weigh 1.5 and need 6 Strength and 14 Dexterity. For jumping attacks, pair Claw "
                "Talisman with Raptor’s Black Feathers or the 7.4 Gravebird’s Blackquill Armor. Use Axe Talisman and "
                "Spiked Cracked Tear for charged attacks.",
                (
                    "er:weapon:22030000", "er:accessory:2180", "er:protector:930100", "er:protector:5230100",
                    "er:accessory:2130", "er:goods:11014",
                ),
            ),
            Chapter(
                "毒蛇牙的剧毒与双刺毒花", "Venomous Fang and The Poison Flower Blooms Twice",
                "毒蛇牙需要力气、灵巧各 9，中毒累积 72，能让敌人陷入剧毒。自带碎步可以换成双刺毒花，对已中毒或猩红腐败的目标追加伤害。附近发生这两种异常时，蘑菇王冠和腐败眷属的欢愉能增伤。",
                "Venomous Fang needs 9 Strength and 9 Dexterity and inflicts deadly poison with 72 poison buildup. "
                "Replace Quickstep with The Poison Flower Blooms Twice for extra damage against poisoned or rotting "
                "targets. Mushroom Crown and Kindred of Rot’s Exultation respond to either ailment nearby.",
                (
                    "er:weapon:22010000", "er:skill:5050", "er:gem:505000", "er:protector:2010000",
                    "er:accessory:2170",
                ),
            ),
            Chapter(
                "黑夜爪的重攻击与多重投掷", "Claws of Night and Scattershot Throw",
                "黑夜爪需 8 力气、20 灵巧，物理攻击力 79、魔力攻击力 51，出血累积 45。攻击无法被完全防住。重攻击能把爪投出去，固定战技多重投掷可同时掷出多枚爪刃。同名战灰用于投掷剑，不能装到其他钩爪上。",
                "Claws of Night need 8 Strength and 20 Dexterity and have 79 physical attack, 51 magic and 45 bleed "
                "buildup. A heavy attack throws the claws. The fixed skill throws several at once. The separate "
                "Scattershot Throw Ash is for throwing blades and cannot be fitted to claws.",
                (
                    "er:weapon:22500000", "er:skill:4030", "er:gem:403000", "er:npc:140904", "er:goods:2220000",
                    "er:accessory:8110",
                ),
            ),
            Chapter(
                "格挡、贯穿与夺命拳的适配区别", "Parry, Impaling Thrust and Lifesteal Fist",
                "钩爪、毒蛇牙、猎犬弯爪和猛禽钩爪都能换格挡或贯穿。抓准时机格挡能让敌人失去平衡，贯穿则用突刺突破防御。野兽爪和这四把爪都能装夺命拳，抓取回血只对人类敌人有效。",
                "Hookclaws, Venomous Fang, Bloodhound Claws and Raptor Talons can take Parry or Impaling Thrust. "
                "Time a parry against a swing or thrust through a guard. All four and Beast Claw can use Lifesteal "
                "Fist to drain HP from eligible human foes.",
                (
                    "er:skill:302", "er:gem:30200", "er:skill:101", "er:gem:10100", "er:skill:205", "er:gem:20500",
                    "er:goods:9104",
                ),
            ),
            Chapter(
                "强化下一爪，还是保留野兽突袭", "Setting Up a Claw Strike",
                "想把威力集中在下一击，野兽爪和猛禽钩爪都能用决心或侍王骑士的决心。若想靠多次爪击打得敌人失去平衡，可换岩石剑。想保留野兽突袭，则把岩刺破露滴调进灵药，留出战技位置。",
                "Beast Claw and Raptor Talons can use Determination or Royal Knight’s Resolve for the next "
                "hit. For stance damage over several swipes, try Cragblade. To keep Raging Beast on Beast "
                "Claw, mix Stonebarb Cracked Tear into the Physick instead.",
                (
                    "er:gem:60000", "er:skill:600", "er:gem:60100", "er:skill:601",
                    "er:gem:60700", "er:skill:607", "er:goods:11026", "er:goods:250",
                ),
            ),
            Chapter(
                "瞬雷、潜雾猛禽与忍耐", "Blinkbolt, Raptor of the Mists and Endure",
                "想主动突进可用瞬雷，快速压低身体向前移动。潜雾猛禽能在受击瞬间腾空，适合等对手先出招。想留在原地继续攻击，可用忍耐短暂提高强韧度并减轻伤害。",
                "Blinkbolt takes you forward in a low dash. Raptor of the Mists rises into the air as an attack "
                "lands. If you want to hold your ground, Endure briefly raises poise and reduces incoming damage.",
                ("er:skill:4130", "er:gem:413000", "er:skill:802", "er:gem:80200", "er:skill:700", "er:gem:70000"),
            ),
            Chapter(
                "从扑抓换成踏地或火焰横扫", "Swapping a Pounce for a Stomp or Sweep",
                "野兽爪和钩爪都能换冻霜踏地，先把寒气铺向身前。要贴近敌人再扫开一片，可选炎击，喷火后接重攻击横扫，爪刃也会暂时带火。红熊爪和黑夜爪的战技固定，不能这样换。",
                "Beast Claw and Hookclaws both take Hoarfrost Stomp to spread frost ahead. Up close, use "
                "Flaming Strike and follow with a heavy sweep that coats the claws in fire. Red Bear’s Claw "
                "and Claws of Night have fixed skills.",
                ("er:gem:50100", "er:skill:501", "er:gem:21400", "er:skill:214"),
            ),
            Chapter(
                "咆哮强化与远程声波", "Roar Buffs and Ranged Attacks",
                "战吼和野蛮咆哮能提高攻击力，并改变重攻击动作。夸耀咆哮兼顾攻防和精力恢复。敌人退出爪击距离时，野兽咆哮可以从远处攻击，咆哮链坠能增强咆哮威力。",
                "War Cry and Barbaric Roar raise attack power and change heavy attacks. Braggart’s Roar helps "
                "attack, defence and stamina recovery. Beast’s Roar gives you a ranged attack when an enemy moves "
                "beyond claw reach.",
                (
                    "er:skill:651", "er:gem:65100", "er:skill:650", "er:gem:65000", "er:skill:654", "er:gem:65400",
                    "er:skill:652", "er:gem:65200", "er:accessory:2190",
                ),
            ),
            Chapter(
                "战灰更换与普通、特殊武器强化", "Ash Changes and Upgrades",
                "用砥石小刀在赐福换招，红熊爪和黑夜爪保留固定战技。想让两件能换招的武器共用一种战灰，可请修古用失力战灰复制。普通武器与特殊武器分别用两种古龙岩锻造石完成最后一级强化。",
                "Use the Whetstone Knife at a site of grace. Red Bear’s Claw and Claws of Night keep their fixed "
                "skills. Hewg can duplicate an Ash with a Lost Ash of War. Regular and special weapons use different "
                "Ancient Dragon Smithing Stones for the final upgrade.",
                (
                    "er:goods:8590", "er:goods:9116", "er:goods:10070", "er:npc:121300", "er:goods:9131",
                    "er:goods:10100", "er:goods:10140", "er:goods:10160", "er:goods:10168",
                ),
            ),
            Chapter(
                "血焰刀刃与毒、血质变", "Bleed, Poison and Weapon Buffs",
                "血焰刀刃需要 12 信仰、10 感应，可给能附魔的右手爪刃附上血焰。附近发生出血时，白面具和鲜血君王的欢愉能提高攻击力。用漆黑砥石刀搭配合适的战灰，还能选毒、血或神秘属性。",
                "On an affinity that accepts buffs, use Bloodflame Blade on Beast Claw or Hookclaws for a bleed "
                "setup. It takes 12 Faith and 10 Arcane. The Black Whetblade offers Poison, Blood or Occult where "
                "compatible.",
                ("er:goods:6320", "er:goods:8974", "er:goods:9136", "er:protector:680000", "er:accessory:2160"),
            ),
            Chapter(
                "出血油脂与中毒油脂的配方", "Blood Grease and Poison Grease Recipes",
                "一份根脂加一朵血蔷薇能做出血油脂，换成一朵毒花就能做中毒油脂。两种配方都可以另加一条绳索做附绳版，适合给能涂油的武器快速补上效果。",
                "One Root Resin and one Bloodrose make Blood Grease. Swap the Bloodrose for a Poisonbloom to make "
                "Poison Grease. Add a string to either recipe for faster application on a weapon that accepts "
                "grease.",
                (
                    "er:goods:9302", "er:goods:1440", "er:goods:1540", "er:goods:9388", "er:goods:1460",
                    "er:goods:1560", "er:goods:20775", "er:goods:20723", "er:goods:20650", "er:goods:15400",
                ),
            ),
            Chapter(
                "连续抓击的增伤与回血", "Successive Swipes and Healing",
                "贴身连抓时，可选带翼剑徽章、腐败翼剑徽章或米莉森的义手提高攻击力。想靠连续抓击回血可选神皮襁褓。主打战技可选战士壶碎片或亚历山大的碎片增强攻击，也可用卡利亚徽章节省专注值。",
                "Winged Sword Insignia, Rotten Winged Sword Insignia and Millicent’s Prosthesis reward successive "
                "hits. Godskin Swaddling Cloth restores HP. For frequent skills, pick Shard of Alexander for attack "
                "power or Carian Filigreed Crest to save FP.",
                (
                    "er:accessory:2080", "er:accessory:2081", "er:accessory:1250", "er:accessory:5040",
                    "er:accessory:1230", "er:accessory:1231", "er:accessory:6020",
                ),
            ),
            Chapter(
                "冲刺、翻滚与精力恢复", "Dash Attacks, Rolls and Stamina Recovery",
                "冲刺接爪击可用贯刺交错树。翻滚或后跃后马上出手，可用回击交错树。蕾妲铠甲同时强化这几种攻击，频繁追击可用绿龟护符、双首龟护符或涌绿结晶露滴加快精力恢复。",
                "Lacerating Crossed-Tree boosts dash attacks. Retaliatory Crossed-Tree favours an attack after a "
                "roll or backstep. Leda’s Armor helps both. The turtle talismans and Greenburst Crystal Tear improve "
                "stamina recovery during a pursuit.",
                (
                    "er:accessory:8140", "er:accessory:8130", "er:protector:5000100", "er:accessory:1150",
                    "er:accessory:7030", "er:goods:11010",
                ),
            ),
            Chapter(
                "兽爪祷告与兽爪大锤", "Beast Claw Incantations and the Beastclaw Greathammer",
                "兽爪祷告能撕裂地面，要 8 信仰、10 专注值。古兰格的兽爪打向四周，要 15 信仰、21 专注值。爪痕圣印记能强化这两招，自身要 4 力气、10 信仰。兽爪大锤需 20 力气、10 灵巧、18 信仰，固定战技兽王爪能用锤击撕裂地面。",
                "For a ranged claw attack, cast Beast Claw at 8 Faith for 10 FP. Gurranq’s Beast Claw strikes all "
                "around you at 15 Faith for 21 FP. Both are cast with a sacred seal. Clawmark Seal boosts them and "
                "needs 4 Strength and 10 Faith. The Beastclaw Greathammer requires 20 Strength, 10 Dexterity and 18 "
                "Faith. Its ground slam, Regal Beastclaw, is fixed.",
                (
                    "er:goods:6820", "er:goods:6830", "er:weapon:34040000", "er:npc:120200", "er:weapon:12150000",
                    "er:skill:1044",
                ),
            ),
        ),
    ),
)
