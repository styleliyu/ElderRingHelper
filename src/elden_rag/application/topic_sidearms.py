"""Straight sword stances, curved sword combos and critical hits with daggers."""

from .topic_collection_model import Chapter, Collection


_SMITHING_STONES = (
    "er:goods:10100", "er:goods:10101", "er:goods:10102", "er:goods:10103", "er:goods:10104",
    "er:goods:10105", "er:goods:10106", "er:goods:10107", "er:goods:10140",
)
_SOMBER_STONES = (
    "er:goods:10160", "er:goods:10161", "er:goods:10162", "er:goods:10163", "er:goods:10164",
    "er:goods:10165", "er:goods:10166", "er:goods:10167", "er:goods:10200", "er:goods:10168",
)


SIDEARMS: tuple[Collection, ...] = (
    Collection(
        "straight-swords-square-off", "直剑与准备架式", "Straight Swords and Square Off",
        "长剑、阔剑和君王军直剑都能摆出准备架式。对手正防御，接轻攻击从下方斩开。还隔着一段距离，接重攻击冲上去刺。两种出手共用一个战技。",
        "Longsword, Broadsword and Lordsworn’s Straight Sword start with Square Off. Choose a light "
        "attack to cut up through a guard or a heavy attack to rush forward and thrust.",
        (
            Chapter(
                "10 力气、10 灵巧就能试两种出招", "Two Attacks at 10 Strength and 10 Dexterity",
                "找孪生老妪花 1000 卢恩买长剑，或用敌人掉落的君王军直剑。两把都重 3.5。按住战技把剑横在身前，"
                "接轻攻击向上斩开防御，接重攻击往前突刺。想平时也能大幅横扫，重 4 的阔剑同样自带准备架式，售价 1800 卢恩。",
                "Buy Longsword from the Twin Maiden Husks for 1,000 runes or get Lordsworn’s Straight "
                "Sword as an enemy drop. Both weigh 3.5. Hold the skill, then press light to cut through "
                "a guard or heavy to lunge. Broadsword weighs 4, costs 1,800 runes and offers wide sweeps "
                "alongside Square Off.",
                (
                    "er:weapon:2000000", "er:skill:115", "er:npc:160000",
                    "er:weapon:2040000", "er:weapon:2020000",
                ),
            ),
            Chapter(
                "力气只有 7 或 8 怎么选", "Starting at 7 or 8 Strength",
                "老旧直剑需 7 力气、10 灵巧，重 3。手杖剑和权贵细身剑都需 8 力气、11 灵巧，分别重 2.5 和 3.5。"
                "三把都自带准备架式。手杖剑可在黄金树大教堂一带拾取，另外两把来自敌人掉落。",
                "Weathered Straight Sword takes 7 Strength and 10 Dexterity and weighs 3. Cane Sword "
                "and Noble’s Slender Sword take 8 and 11 and weigh 2.5 and 3.5 respectively. Each has "
                "Square Off. Look near Erdtree Sanctuary for Cane Sword. The other two drop from enemies.",
                ("er:weapon:2050000", "er:weapon:2210000", "er:weapon:2230000"),
            ),
            Chapter(
                "名字叫短剑，也能装准备架式", "Short Sword Can Take Square Off",
                "商人卖 600 卢恩的「短剑」归在直剑类，需 8 力气、10 灵巧，原本会踢击。战鹰爪形剑需 10 力气、16 灵巧，原本会回旋斩。"
                "在希芙拉河岸边一带找到准备架式战灰后，拿砥石小刀到赐福，给其中一把换上。",
                "The 600-rune Short Sword is a straight sword. It takes 8 Strength and 10 Dexterity "
                "and starts with Kick. Warhawk’s Talon takes 10 and 16 and starts with Spinning Slash. "
                "Look around Siofra River Bank for the Square Off Ash. Use a Whetstone Knife at a grace "
                "to fit it to either blade.",
                (
                    "er:weapon:2010000", "er:skill:503", "er:weapon:2240000", "er:skill:103",
                    "er:gem:11500", "er:goods:8590",
                ),
            ),
            Chapter(
                "左手拿盾，右手仍能摆架式", "Keeping Square Off with a Shield",
                "长剑配铁圆盾时，盾只需 8 力气，重 3，自带无战技。这样按战技就能用右手长剑的准备架式。"
                "想保留惯用的盾，若它能换战灰，可以花 600 卢恩买无战技装给盾。也可以改成双手共持直剑再摆架式。",
                "Iron Roundshield weighs 3, takes 8 Strength and starts with No Skill, leaving Square "
                "Off on your right-hand Longsword available. The No Skill Ash costs 600 runes for "
                "another compatible shield. You can also two-hand the sword before taking your stance.",
                ("er:weapon:30120000", "er:skill:10", "er:gem:30900", "er:goods:9140"),
            ),
            Chapter(
                "摆好架式后要不要等", "When to Hold the Stance",
                "想利用蕾菈娜的浮雕坠饰，摆好架式后维持片刻再接轻攻击或重攻击。坠饰可在城主的房间附近寻找。"
                "习惯摆好立刻出手，可用亚历山大的碎片强化战技攻击。经常用战技，卡利亚徽章能减少专注值消耗。",
                "For Rellana’s Cameo, hold your stance for a moment before choosing light or heavy. "
                "Look near the Castle-Lord’s Chamber for it. If you tend to attack immediately, Shard "
                "of Alexander boosts skill damage. Carian Filigreed Crest lowers skill FP costs.",
                ("er:accessory:8220", "er:accessory:1231", "er:accessory:6020"),
            ),
            Chapter(
                "保留准备架式，改变直剑属性", "Change Affinity While Keeping Square Off",
                "给长剑装准备架式战灰，可以保留原来的两种出招并选优质属性。铁制砥石刀能再加厚重和锋利。"
                "若想一把长剑累积冻伤，另一把战鹰爪形剑累积出血，分别用辉石砥石刀选寒冷、漆黑砥石刀选血。两把同时装同一枚战灰，可带失力战灰找铁匠修古复制。",
                "Fit the Square Off Ash to Longsword to keep both attacks and select Quality. Iron "
                "Whetblade adds Heavy and Keen. For a Cold Longsword and a Blood Warhawk’s Talon use "
                "Glintstone and Black Whetblades respectively. Take Lost Ashes of War to Smithing "
                "Master Hewg for a second copy of the Ash.",
                (
                    "er:goods:8970", "er:goods:8973", "er:goods:8974", "er:goods:9136",
                    "er:goods:10070", "er:npc:121300",
                ),
            ),
            Chapter(
                "想用直剑刺穿防御", "Two Thrusts Against a Guard",
                "准备架式负责破防的是轻攻击。想用一记直刺对付持盾敌人，长剑和权贵细身剑都能改装售价 1000 卢恩的贯穿，跨步刺开防御。"
                "还可以换突刺，平举后刺出对手无法防住的一击。换上其中一招就会替掉准备架式。",
                "The light branch of Square Off breaks a guard. Longsword and Noble’s Slender Sword "
                "also take the 1,000-rune Impaling Thrust Ash for a stepping guard piercer. Piercing "
                "Fang levels the blade and delivers an unblockable thrust. Either replaces Square Off.",
                ("er:gem:10100", "er:skill:101", "er:gem:10200", "er:skill:102", "er:goods:9116"),
            ),
            Chapter(
                "石鞘剑会摆架式，献剑后换招", "Square Off Before the Altar Offering",
                "石鞘剑需 16 力气、8 灵巧，准备架式固定。献剑后，光明剑和黑暗剑都需 14 力气、11 灵巧、24 信仰。"
                "光明剑放出光线后暂时提高自己的圣属性攻击力，黑暗剑横扫后暂时降低对手的圣属性减伤率。两把都装不了准备架式。",
                "Stone-Sheathed Sword takes 16 Strength and 8 Dexterity and has fixed Square Off. "
                "After the offering, both swords take 14 Strength, 11 Dexterity and 24 Faith. Sword "
                "of Light raises your holy attack after its rays. Sword of Darkness lowers the enemy’s "
                "holy negation. Neither accepts Square Off.",
                ("er:weapon:2540000", "er:weapon:2550000", "er:skill:5020", "er:weapon:2560000", "er:skill:5030"),
            ),
            Chapter(
                "夜与火的架式怎样选轻重攻击", "The Two Branches of Night-and-Flame Stance",
                "卡利亚城寨的夜与火之剑需力气、灵巧各 12，智力、信仰各 24。按住它的固定战技，轻攻击放黑夜彗星，重攻击用火焰横扫前方。"
                "若只想给阔剑添一招远攻，可花 1800 卢恩买风暴刃，换上后能连续向前放出风刃。",
                "Sword of Night and Flame from Caria Manor takes 12 Strength, 12 Dexterity, "
                "24 Intelligence and 24 Faith. Hold the skill and press light for Night Comet or "
                "heavy for a fire sweep. To give Broadsword a repeatable ranged attack, fit the "
                "1,800-rune Storm Blade Ash.",
                ("er:weapon:2140000", "er:skill:1019", "er:gem:21000", "er:skill:210"),
            ),
            Chapter(
                "两把魔力直剑，蓄力下劈还是放砾追刺", "A Charged Slam or a Pebble and Thrust",
                "卡利亚骑士剑需力气、灵巧各 10，智力 18。伟哉卡利亚可蓄力两段，化出魔力大剑下劈。"
                "拉兹利辉石剑需 8 力气、9 灵巧、13 智力，放出辉石魔砾后接重攻击突刺。两把剑战技固定，长剑可用对应战灰试这两招。",
                "Carian Knight’s Sword takes 10 Strength, 10 Dexterity and 18 Intelligence. Charge "
                "Carian Grandeur through two stages for a magic slam. Lazuli Glintstone Sword takes "
                "8 Strength, 9 Dexterity and 13 Intelligence. Follow Glintstone Pebble with a heavy "
                "thrust. Both skills are fixed. Longsword accepts either Ash.",
                (
                    "er:weapon:2180000", "er:skill:218", "er:gem:21800",
                    "er:weapon:2250000", "er:skill:203", "er:gem:20300",
                ),
            ),
            Chapter(
                "同样会回旋斩，哪把能换架式", "Three Sources of Spinning Slash",
                "结晶剑和腐败结晶剑都需 13 力气、10 灵巧、15 智力，重 4.5。前者可在白金村一带找，后者可在艾布雷菲尔城墙内部一带找，还能累积猩红腐败。"
                "两把都固定回旋斩，再按战技能追击。想在回旋斩和准备架式之间切换，可用战鹰爪形剑，或花 1200 卢恩买回旋斩战灰装给长剑。",
                "Crystal Sword and Rotten Crystal Sword weigh 4.5 and require 13 Strength, 10 Dexterity "
                "and 15 Intelligence. Look around Village of the Albinaurics for the first and Elphael "
                "Inner Wall for the second, which builds rot. Both have fixed Spinning Slash. Use "
                "Warhawk’s Talon to switch skills, or buy the 1,200-rune Spinning Slash Ash for Longsword.",
                ("er:weapon:2150000", "er:weapon:2260000", "er:gem:10300"),
            ),
            Chapter(
                "两把托莉娜剑的烟雾", "Two Mists of St. Trina",
                "托莉娜剑和托莉娜暗剑同需 10 力气、12 灵巧、14 智力。重 3 的托莉娜剑用催眠烟雾向前散出淡紫色雾气。"
                "重 2.5 的托莉娜暗剑用永眠烟雾，能引发永眠。两种烟雾各自固定，找暗剑可从大洞的十字记号一带开始。",
                "Both swords take 10 Strength, 12 Dexterity and 14 Intelligence. Sword of St. Trina "
                "weighs 3 and spreads Mists of Slumber. Velvet Sword of St. Trina weighs 2.5 and "
                "spreads Mists of Eternal Sleep. Each mist is fixed. Look near Fissure Cross for "
                "the velvet sword.",
                ("er:weapon:2190000", "er:skill:1023", "er:weapon:2510000", "er:skill:5110"),
            ),
            Chapter(
                "双剑贴身连斩，还是把剑旋出去", "Twin Cuts or a Spinning Blade at Range",
                "首领奖励仪式直剑需 10 力气、14 灵巧。双手共持后各握一把，发动黄金剑技附圣，效果期间重攻击变成双剑连击。"
                "欧赫宝剑需 12 力气、18 灵巧、15 感应。欧赫剑舞能把旋转的剑送向前方，蓄力后飞得更远、转得更久。",
                "Ornamental Straight Sword is a boss reward taking 10 Strength and 14 Dexterity. "
                "Two-hand it for a pair. Golden Tempering adds holy damage and turns heavies into "
                "paired combos. Regalia of Eochaid takes 12 Strength, 18 Dexterity and 15 Arcane. "
                "Charge Eochaid’s Dancing Blade for more distance and spin time.",
                ("er:weapon:2060000", "er:skill:1052", "er:weapon:2220000", "er:skill:1012"),
            ),
            Chapter(
                "圣属性直剑怎样对付防御和死诞者", "Holy Swords Against Guards and Those Who Live in Death",
                "秘文剑只需 20 信仰，剑身不会被盾牌弹开。不可挡之刃会延长剑身，横斩也无法用防御挡住。"
                "对付死诞者可去亚雷萨英雄墓地一带找黄金墓碑，需 12 力气、10 灵巧、14 信仰。哀悼墓碑能给自己和附近同伴附加圣律力量。",
                "Coded Sword needs only 20 Faith and does not bounce off shields. Unblockable Blade "
                "extends it for a cut that ignores guards. Look near Auriza Hero’s Grave for Golden "
                "Epitaph at 12 Strength, 10 Dexterity and 14 Faith. Last Rites helps you and nearby "
                "allies fight Those Who Live in Death.",
                ("er:weapon:2110000", "er:skill:1054", "er:weapon:2070000", "er:skill:1053"),
            ),
            Chapter(
                "放出神圣刀刃，还是保留架式附圣", "Sacred Blade or Square Off with Sacred Affinity",
                "米凯拉骑士剑需 11 力气、11 灵巧、16 信仰。固定的神圣刀刃会射出金色刀刃，暂时给剑附圣。"
                "君王军直剑也能换上神圣刀刃战灰。若想保留准备架式，可在赋予准备架式时用神圣砥石刀选神圣属性，仍能接上斩或突刺。",
                "Miquellan Knight’s Sword takes 11 Strength, 11 Dexterity and 16 Faith. Its fixed "
                "Sacred Blade fires a golden projectile and temporarily adds holy damage. Lordsworn’s "
                "Straight Sword takes the Ash. For a holy sword with both stance attacks, fit Square "
                "Off and select Sacred with a Sanctified Whetblade.",
                ("er:weapon:2200000", "er:skill:201", "er:gem:20100", "er:goods:8972"),
            ),
            Chapter(
                "哪些直剑能换战灰并升至 +25", "Straight Swords That Take Ashes and Reach +25",
                "长剑、短剑、阔剑、君王军直剑、老旧直剑、手杖剑、权贵细身剑和战鹰爪形剑都能换战灰。"
                "强化用锻造石【１】到【８】升至 +24，最后一级用古龙岩锻造石。",
                "Longsword, Short Sword, Broadsword, Lordsworn’s Straight Sword, Weathered Straight "
                "Sword, Cane Sword, Noble’s Slender Sword and Warhawk’s Talon take Ashes. Use Smithing "
                "Stones [1] through [8] to +24 and an Ancient Dragon Smithing Stone for the final level.",
                _SMITHING_STONES,
            ),
            Chapter(
                "同样用准备架式，石鞘剑改用失色石", "Somber Stones for Stone-Sheathed Sword",
                "石鞘剑虽有准备架式，强化却跟夜与火之剑、秘文剑和两把托莉娜剑一样。用失色锻造石【１】到【９】逐级强化，"
                "再用古龙岩失色锻造石升到 +10。挑材料时先看武器，光看战技名容易拿错。",
                "Stone-Sheathed Sword shares its skill with Longsword but takes the same stones as "
                "Sword of Night and Flame, Coded Sword and both swords of St. Trina. Use Somber "
                "Smithing Stones [1] through [9], then a Somber Ancient Dragon Smithing Stone for +10.",
                _SOMBER_STONES,
            ),
        ),
    ),
    Collection(
        "curved-swords-successive-hits", "曲剑与连续攻击", "Curved Swords and Successive Attacks",
        "流水曲剑按重攻击就会连斩。换二连斩可用战技追加两轮，换盲击能按住持续挥砍。想两手各拿一把，还能选共持后成对的镰型刀或拉纳舞蹈剑。",
        "Use a heavy on Flowing Curved Sword for a combo. Double Slash takes up to two follow-ups "
        "and Wild Strikes keeps swinging while held. Two-hand Falx or Dancing Blade of Ranah for "
        "a pair of blades.",
        (
            Chapter(
                "流水曲剑的重攻击和回旋斩", "Heavy Combos and Spinning Slash",
                "拾取的流水曲剑需 9 力气、17 灵巧。想使出舞步般的连斩，直接按重攻击。想围着自己旋身挥刀，发动自带的回旋斩，再按一次战技追击。"
                "灵巧只有 13 时，可找孪生老妪花 600 卢恩买短弯刀，需 7 力气，也自带回旋斩。",
                "Flowing Curved Sword is a pickup needing 9 Strength and 17 Dexterity. Press heavy "
                "for a dancing combo or use Spinning Slash and press the skill again to follow up. "
                "At 7 Strength and 13 Dexterity you can buy Scimitar from the Twin Maiden Husks for "
                "600 runes. It also has Spinning Slash.",
                ("er:weapon:7060000", "er:skill:103", "er:weapon:7140000", "er:npc:160000"),
            ),
            Chapter(
                "同为 13 灵巧，挑哪把练二连斩", "Double Slash at 13 Dexterity",
                "赛施尔长刀、弯刃大刀、山贼弯刀分别需 7、9、11 力气。赛施尔长刀在大道下的洞窟一带能找到，另外两把可从敌人身上取得。"
                "三把都能装二连斩，在瑟利亚镇后侧一带可找这枚战灰。压低身形交错斩出后，再按战技最多追击两次。",
                "Shamshir, Falchion and Bandit’s Curved Sword take 7, 9 and 11 Strength respectively. "
                "Look around Highroad Cave for Shamshir. The others drop from enemies. All three take "
                "Double Slash, found near Sellia Backstreets. Follow the crossing cuts with up to two "
                "more skill inputs.",
                (
                    "er:weapon:7030000", "er:weapon:7000000", "er:weapon:7040000",
                    "er:gem:11200", "er:skill:112",
                ),
            ),
            Chapter(
                "巨型刀也能用曲剑的剑舞", "Sword Dance on Grossmesser",
                "巨型刀需 14 力气、12 灵巧，名字虽大，归在曲剑类。兽人弯刀需 13 力气、11 灵巧。"
                "两把都可从敌人身上取得，也都能把回旋斩换成剑舞。先边前进边连续上砍，再按战技下劈。剑舞和二连斩都能选锋利属性。",
                "Grossmesser is a curved sword taking 14 Strength and 12 Dexterity. Beastman’s Curved "
                "Sword takes 13 and 11. Both are enemy drops and take Sword Dance in place of Spinning "
                "Slash. Advance with rising cuts and press the skill again for a downward slash. "
                "Sword Dance and Double Slash both offer Keen.",
                ("er:weapon:7150000", "er:weapon:7010000", "er:gem:12400", "er:skill:124"),
            ),
            Chapter(
                "螳臂刀伸长刀刃，盲击持续挥刀", "A Longer Heavy or Sustained Wild Strikes",
                "螳臂刀需 10 力气、12 灵巧。直接按重攻击会弹出折叠刀刃，斩得更远。想按住战技一直挥刀，可在风暴山丘的破屋附近找盲击战灰。"
                "螳臂刀和流水曲剑都能装，持续挥砍后还能接轻攻击或重攻击，普通重攻击各自的特点也还在。",
                "Mantis Blade takes 10 Strength and 12 Dexterity. Press heavy to unfold the blade for "
                "extra reach. Look near Stormhill Shack for Wild Strikes. Fit it to Mantis Blade or "
                "Flowing Curved Sword, hold the skill to keep swinging and finish with light or heavy. "
                "Each keeps its own normal heavy attack.",
                ("er:weapon:7120000", "er:gem:11000", "er:skill:110"),
            ),
            Chapter(
                "钩剑绕防，日蚀钩剑引爆火焰", "Reaching Around a Guard or Igniting Death Flare",
                "钩剑售价 2500 卢恩，需 9 力气、19 灵巧，弯刃能绕过武器防御。可把回旋斩换成格挡，找准对手近身攻击的时机拨开来招。"
                "日蚀教堂附近的日蚀钩剑需 10 力气、25 灵巧、30 信仰，固定死亡闪焰，再按战技才会下砍引爆。",
                "Shotel costs 2,500 runes and takes 9 Strength and 19 Dexterity. Its blade reaches "
                "around a guard. Swap Spinning Slash for Parry to deflect a close attack. Eclipse "
                "Shotel near the Church of the Eclipse takes 10 Strength, 25 Dexterity and 30 Faith. "
                "Use its fixed Death Flare again to slash down and detonate.",
                ("er:weapon:7020000", "er:gem:30200", "er:skill:302", "er:weapon:7100000", "er:skill:1174"),
            ),
            Chapter(
                "剥尸曲剑怎样再添一种异常", "A Second Ailment on Scavenger’s Curved Sword",
                "剥尸曲剑需 9 力气、14 灵巧，本身就能累积出血。用砥石小刀在赐福装二连斩，配辉石砥石刀选寒冷，或配漆黑砥石刀选毒，"
                "能在出血之外再累积冻伤或中毒。山贼弯刀想靠武器累积出血，装二连斩时可用漆黑砥石刀选血属性。",
                "Scavenger’s Curved Sword takes 9 Strength and 14 Dexterity and builds blood loss. "
                "Use the Whetstone Knife at a grace to fit Double Slash. Choose Cold with a Glintstone "
                "Whetblade or Poison with a Black Whetblade to add a second ailment. For blood loss on "
                "Bandit’s Curved Sword, choose Blood with the Black Whetblade.",
                ("er:weapon:7080000", "er:goods:8590", "er:goods:8973", "er:goods:8974"),
            ),
            Chapter(
                "切腹、连斩和出血是三件事", "Seppuku, Successive Hits and Blood Loss",
                "剥尸曲剑和山贼弯刀都能换切腹，以自伤为代价提高攻击力，也让武器更容易引发出血。这样会替掉二连斩。"
                "在留水洞窟击败首领可得带翼剑徽章，接连命中就能增伤。白面具和鲜血君王的欢愉则要等附近发生出血才生效。",
                "Both swords take Seppuku in place of Double Slash. It costs HP to raise attack and "
                "improve blood loss buildup. Winged Sword Insignia from the boss around Stillwater Cave rewards successive hits. White Mask "
                "and Lord of Blood’s Exultation require blood loss nearby.",
                (
                    "er:gem:60600", "er:skill:606", "er:accessory:2080",
                    "er:protector:680000", "er:accessory:2160",
                ),
            ),
            Chapter(
                "什么时候能回血，哪一刀能增伤", "Healing on a Kill, Healing on Hits",
                "古遗迹断崖一带的蛇神弯刀需 13 力气、9 灵巧，要打倒敌人才回血。想靠连续命中回血，可戴神皮襁褓。"
                "想加强一套连击的最后一下，选双头剑护符。腐败翼剑徽章靠接连攻击增伤，米莉森的义手还能补灵巧。",
                "Serpent-God’s Curved Sword near Ruin-Strewn Precipice takes 13 Strength and 9 Dexterity "
                "and heals on kills. Godskin Swaddling Cloth heals on successive hits. Twinblade "
                "Talisman favors the last hit in a chain. Rotten Winged Sword Insignia rewards successive "
                "attacks. Millicent’s Prosthesis also adds Dexterity.",
                (
                    "er:weapon:7110000", "er:accessory:5040", "er:accessory:2120",
                    "er:accessory:2081", "er:accessory:1250",
                ),
            ),
            Chapter(
                "成对的镰型刀和大曲剑猎犬长牙", "Paired Falx and the Curved Greatsword Bloodhound’s Fang",
                "镰型刀需 12 力气、15 灵巧，双手共持后左右各持一刀。复仇之刃按住能冲得更远，挥刀后接重攻击连续砍。"
                "猎犬长牙归在大曲剑类，需 18 力气、17 灵巧。猎犬剑技上砍后先退开，再按重攻击才会踏步追上去。两把的战技都固定。",
                "Falx takes 12 Strength and 15 Dexterity. Two-hand it for a pair. Hold Revenger’s "
                "Blade for a longer dash, then press heavy for a flurry. Bloodhound’s Fang is a curved "
                "greatsword needing 18 Strength and 17 Dexterity. Bloodhound’s Finesse cuts up and "
                "retreats. Press heavy to pursue. Both skills are fixed.",
                ("er:weapon:7510000", "er:skill:5100", "er:weapon:8030000", "er:skill:1175"),
            ),
            Chapter(
                "拉纳舞蹈剑用重攻击还是按住战技", "Heavy Attack or Hold Unending Dance",
                "拉纳舞蹈剑需 9 力气、20 灵巧，共持会变成双剑。按重攻击就能打出舞蹈连击，按住无尽之舞则能持续斩击，直到精力耗尽。"
                "舞娘风帽、连身裙、臂甲和长裤都能强化跳舞时的攻击，连身裙也有轻装款。",
                "Dancing Blade of Ranah needs 9 Strength and 20 Dexterity. Two-hand it for twin "
                "blades. Press heavy for a dancing combo or hold Unending Dance while stamina lasts. "
                "The Dancer’s Hood, Dress, Bracer and Trousers enhance dancing attacks. The altered "
                "dress does too.",
                (
                    "er:weapon:7520000", "er:skill:5090", "er:protector:5080000", "er:protector:5080100",
                    "er:protector:5081100", "er:protector:5080200", "er:protector:5080300",
                ),
            ),
            Chapter(
                "连斩时怎么安排精力和灵药", "Stamina and Physick for Longer Combos",
                "挥刀后想更快回满精力，可选绿龟护符或双首龟护符。准备长时间连攻，可在灵药圣杯瓶里调入绿秘密露滴，暂时免去精力消耗。"
                "想靠连续命中提高攻击力，可调入连刺破露滴。用战技耗费的专注值另由卡利亚徽章节省。",
                "Green Turtle Talisman or Two-Headed Turtle Talisman speeds stamina recovery. Mix "
                "Viridian Hidden Tear into your Physick to remove stamina costs briefly. Thorny "
                "Cracked Tear boosts attack through successive hits. Carian Filigreed Crest saves "
                "FP on skills.",
                (
                    "er:accessory:1150", "er:accessory:7030", "er:goods:250",
                    "er:goods:2011000", "er:goods:11013", "er:accessory:6020",
                ),
            ),
            Chapter(
                "把旋身追击换成熔岩或怨魂", "Follow a Spin with Magma or Spirits",
                "敌人掉落的熔岩刀需 9 力气、15 灵巧、16 信仰。泼洒熔岩边转身砍边洒出熔岩。"
                "青蓝海岸一带的灵魂剑需 8 力气，灵巧、智力各 16。怨魂斩旋身时会叫出追敌的怨魂。两种战技都能再按一次追击，也都不能换成二连斩。",
                "Magma Blade is an enemy drop needing 9 Strength, 15 Dexterity and 16 Faith. Magma "
                "Shower spills lava during a spin. Spirit Sword near the Cerulean Coast takes 8 "
                "Strength and 16 each in Dexterity and Intelligence. Rancor Slash calls pursuing "
                "spirits. Press either skill again to follow up. Both are fixed.",
                ("er:weapon:7050000", "er:skill:1172", "er:weapon:7500000", "er:skill:5250"),
            ),
            Chapter(
                "流体化横扫，角降临从地面刺起", "A Wide Sweep or Horns from the Ground",
                "诺克斯流体剑是瑟利亚镇后侧一带的首领奖励，需 8 力气、15 灵巧。流体化能让剑像软鞭一样横扫。"
                "角战士曲剑需 11 力气、14 灵巧、14 信仰，发动角降临把剑插向地面，再由角刺向上攻击。两把都要用各自的固定战技。",
                "Nox Flowing Sword is a boss reward around Sellia Backstreets at 8 Strength and "
                "15 Dexterity. Flowing Form sweeps like a whip. Horned Warrior’s Sword needs 11 "
                "Strength, 14 Dexterity and 14 Faith. Horn Calling plants the sword and brings "
                "horns up from the ground. Both skills are fixed.",
                ("er:weapon:2080000", "er:skill:1018", "er:weapon:7530000", "er:skill:5530"),
            ),
            Chapter(
                "艾丝缇薄翼的重攻击和星云", "Heavy Waves and Nebula on Wing of Astel",
                "在安瑟尔河下游一带找艾丝缇薄翼，重 2.5，需 7 力气、17 灵巧、20 智力。重攻击会放出魔力光波，战技星云则在前方留下稍后爆炸的星云。"
                "想让短弯刀也能隔空连续出手，可把回旋斩换成风暴刃。",
                "Look around Ainsel River Downstream for Wing of Astel. It weighs 2.5 and requires "
                "7 Strength, 17 Dexterity and 20 Intelligence. Heavies release magic waves. Nebula "
                "leaves a cloud ahead that explodes after a delay. For repeatable ranged attacks "
                "on Scimitar, trade Spinning Slash for Storm Blade.",
                ("er:weapon:7070000", "er:skill:1047", "er:gem:21000", "er:skill:210"),
            ),
            Chapter(
                "给两把曲剑选不同的战灰", "Different Ashes on Two Curved Swords",
                "想把短弯刀留给二连斩，山贼弯刀用盲击，两把都能用铁制砥石刀选厚重、锋利或优质。"
                "若两把都想装剑舞，可带失力战灰找铁匠修古复制。两把剑各装一枚，还能分别选择属性。",
                "Try Double Slash on Scimitar and Wild Strikes on Bandit’s Curved Sword. An Iron "
                "Whetblade offers Heavy, Keen or Quality. For Sword Dance on both, take Lost Ashes "
                "of War to Smithing Master Hewg. Choose each blade’s affinity separately.",
                ("er:goods:8970", "er:goods:10070", "er:npc:121300"),
            ),
            Chapter(
                "自带回旋斩的曲剑怎样强化", "Upgrading Curved Swords with Spinning Slash",
                "本文里自带回旋斩的曲剑都能换成二连斩、剑舞或盲击，也能换格挡。无论是短弯刀、流水曲剑，还是较重的巨型刀、山贼弯刀，"
                "都用锻造石【１】到【８】升至 +24，再用古龙岩锻造石升至 +25。",
                "The curved swords here with native Spinning Slash take Double Slash, Sword Dance, "
                "Wild Strikes or Parry. From Scimitar and Flowing Curved Sword to the heavier Grossmesser "
                "and Bandit’s Curved Sword, use Smithing Stones [1] to [8] for +24 and an Ancient Dragon "
                "Smithing Stone for +25.",
                _SMITHING_STONES,
            ),
            Chapter(
                "给成对曲剑和专用战技留失色石", "Somber Stones for Paired Blades and Fixed Skills",
                "镰型刀、拉纳舞蹈剑、角战士曲剑、熔岩刀、艾丝缇薄翼、灵魂剑、日蚀钩剑和诺克斯流体剑都用失色锻造石【１】到【９】逐级强化，最后用古龙岩失色锻造石升至 +10。",
                "Falx, Dancing Blade of Ranah, Horned Warrior’s Sword, Magma Blade, Wing of Astel, "
                "Spirit Sword, Eclipse Shotel and Nox Flowing Sword take Somber Smithing Stones [1] "
                "through [9] and a Somber Ancient Dragon Smithing Stone for +10.",
                _SOMBER_STONES,
            ),
        ),
    ),
    Collection(
        "daggers-critical-hits", "短剑与致命一击", "Daggers and Critical Hits",
        "把慈悲短剑放在顺手的武器栏。先用蓄力攻击、跳跃攻击或格挡让敌人失去平衡，再看有没有机会靠近打出致命一击。想强化这一刀，和想靠这一刀回血，用的护符不同。",
        "Keep Miséricorde in an accessible weapon slot. Look for a critical opening after a charged "
        "attack, a jumping attack or a parry breaks the enemy’s stance. Choose a talisman for a "
        "stronger critical or for healing when it lands.",
        (
            Chapter(
                "先让敌人失去平衡，再换慈悲短剑", "Break Stance and Switch to Miséricorde",
                "城墙塔附近能找到慈悲短剑，需 7 力气、12 灵巧，重 2，擅长致命一击。可以把它放在右手的第二个武器栏。"
                "主武器的蓄力攻击或跳跃攻击让敌人失去平衡后，切到慈悲短剑，趁有机会时贴近出手。",
                "Look near Rampart Tower for Miséricorde. It weighs 2, needs 7 Strength and 12 Dexterity "
                "and excels at critical hits. Put it in a second right-hand slot. When a charged or "
                "jumping attack with your main weapon breaks stance, switch to the dagger and close "
                "in for a critical if there is an opening.",
                ("er:weapon:1030000", "er:goods:9104", "er:goods:9140"),
            ),
            Chapter(
                "在商店找匕首，别认错短剑", "Dagger and Short Sword Are Different Weapons",
                "孪生老妪卖的匕首只要 400 卢恩，需 5 力气、9 灵巧，重 1.5。它和慈悲短剑都自带碎步，也都适合打致命一击。"
                "另一件名叫「短剑」的武器要 8 力气、10 灵巧，归在直剑类，拿到时的战技是踢击。",
                "Buy Dagger from the Twin Maiden Husks for 400 runes. It takes 5 Strength and "
                "9 Dexterity and weighs 1.5. Like Miséricorde it starts with Quickstep and suits "
                "critical hits. Short Sword is a straight sword requiring 8 Strength and 10 Dexterity. "
                "It starts with Kick.",
                ("er:weapon:1000000", "er:npc:160000", "er:skill:800", "er:weapon:2010000", "er:skill:503"),
            ),
            Chapter(
                "碎步绕身，格挡抓近身时机", "Circling with Quickstep or Timing a Parry",
                "锁定敌人后用碎步，能以对方为中心移动。想一步移得更远，匕首和慈悲短剑都能换猎犬步法。"
                "想在近身时拨开来招，花 600 卢恩买格挡战灰，拿砥石小刀到赐福换上。格挡让敌人失去平衡后才有机会接致命一击。",
                "Lock on before using Quickstep to circle a target. Both daggers take Bloodhound’s "
                "Step for a longer move. For close attacks, buy the Parry Ash for 600 runes and use "
                "a Whetstone Knife at a grace to fit it. A parry that knocks the enemy off balance "
                "can open a critical hit.",
                ("er:gem:80100", "er:skill:801", "er:gem:30200", "er:skill:302", "er:goods:8590"),
            ),
            Chapter(
                "格挡匕首和左手匕首怎样配", "Parrying Dagger and Main-gauche",
                "格挡匕首售价 1600 卢恩，需 5 力气、14 灵巧。正门广场一带能找到左手匕首，需 7 力气、15 灵巧。两把拿到就能格挡。"
                "左手拿左手匕首，右手配细剑等刺剑，能用特别的二刀流。细剑本身需 7 力气、12 灵巧，归在刺剑类。",
                "Parrying Dagger costs 1,600 runes and takes 5 Strength and 14 Dexterity. Main-gauche "
                "near Main Gate Plaza takes 7 and 15. Both have Parry. Pair Main-gauche on the left "
                "with a thrusting sword on the right for a distinct dual-wield style. Rapier takes "
                "7 Strength and 12 Dexterity.",
                ("er:weapon:1020000", "er:weapon:1500000", "er:weapon:5020000"),
            ),
            Chapter(
                "胁差放左手时怎样配刀", "Wakizashi in the Left Hand",
                "牢狱洞窟一带的胁差归在短剑类，需 9 力气、13 灵巧，能累积出血。可以把胁差放左手，右手拿需 11 力气、15 灵巧的打刀。"
                "想让左手负责格挡，给胁差换掉碎步。打刀本身能用居合，不能装格挡战灰。",
                "Wakizashi near Gaol Cave is a dagger requiring 9 Strength and 13 Dexterity. It "
                "builds blood loss. Hold it on the left with Uchigatana on the right at 11 Strength "
                "and 15 Dexterity. Replace Quickstep on Wakizashi for a left-hand parry. Uchigatana "
                "starts with Unsheathe and cannot take Parry.",
                ("er:weapon:1100000", "er:weapon:9000000", "er:skill:114"),
            ),
            Chapter(
                "提高这一刀，还是强化下一轮", "Boost the Critical or What Comes After",
                "想直接提高致命一击的威力，在牢镇教堂一带找短剑护符。火吻废墟附近的介错刀虽然叫刀，实际要装在护符栏，"
                "打出致命一击之后才提升攻击力。若想用处决补给，染红凶刀恢复血量，染蓝凶刀恢复专注值。",
                "Look around Prison Town Church for Dagger Talisman to boost the critical itself. "
                "Blade of Mercy near Scorched Ruins goes in a talisman slot and raises attack after "
                "a critical. For recovery on a critical, Assassin’s Crimson Dagger restores HP and "
                "Assassin’s Cerulean Dagger restores FP.",
                ("er:accessory:2090", "er:accessory:8230", "er:accessory:5050", "er:accessory:5060"),
            ),
            Chapter(
                "留着碎步，怎样悄悄接近敌人", "Approaching Quietly While Keeping Quickstep",
                "蹲进草丛更难被发现，远离敌人再蹲下还可利用隐身面纱。普通款黑刀铠甲能减轻脚步声，这两件都不用占掉短剑的战技。"
                "若愿意换招，花 6500 卢恩买暗杀办法装给慈悲短剑。发动时会自伤，随后脚步无声，身影也更难辨认。接近后仍要找出手的机会。",
                "Crouch in grass to stay hidden. Concealing Veil works when crouching away from foes. "
                "Unaltered Black Knife Armor muffles footsteps. Both leave Quickstep available. "
                "The 6,500-rune Assassin’s Gambit Ash fits Miséricorde. It costs HP to silence your "
                "steps and obscure your outline. Look for an opening as you approach.",
                ("er:goods:9103", "er:accessory:6010", "er:protector:180100", "er:gem:60200", "er:skill:602"),
            ),
            Chapter(
                "对手举着武器防御时", "When the Enemy Guards with a Weapon",
                "庆典小镰刀是短剑，需 6 力气、11 灵巧，来自敌人掉落。它能绕过武器防御，命中还会拿到少量卢恩。"
                "想正面突破防御，匕首或慈悲短剑可换售价 1000 卢恩的贯穿，跨步刺出。想帮主武器打破平衡，可把岩刺破露滴调进灵药圣杯瓶。",
                "Celebrant’s Sickle is a dagger dropped by enemies. It takes 6 Strength and 11 "
                "Dexterity, reaches around a weapon guard and earns a few runes on hit. For a frontal "
                "guard piercer, fit the 1,000-rune Impaling Thrust Ash to Dagger or Miséricorde. "
                "Mix Stonebarb Cracked Tear into your Physick to help break stance.",
                (
                    "er:weapon:1060000", "er:gem:10100", "er:skill:101",
                    "er:goods:11026", "er:goods:250",
                ),
            ),
            Chapter(
                "出血短刀要碎步还是连刺", "Quickstep or Repeated Thrusts on Bleeding Daggers",
                "单刃小刀和染血短刀都需 12 灵巧，力气分别需 6 和 9。两把都是敌人掉落，和胁差一样自带碎步、能累积出血。"
                "想主动连刺，可以换连击。想边刺边夺取血量，可到通往王朝的崖上道路一带找鲜血征收。两招都从旋身开始，只能选一招装在同一把短剑上。",
                "Great Knife and Bloodstained Dagger need 12 Dexterity and 6 or 9 Strength respectively. "
                "Both drop from enemies. Like Wakizashi they start with Quickstep and build blood "
                "loss. Replace it with Repeating Thrust for a flurry or Blood Tax for thrusts that "
                "drain HP. Look near Palace Approach Ledge-Road for Blood Tax.",
                (
                    "er:weapon:1090000", "er:weapon:1140000", "er:gem:10900", "er:skill:109",
                    "er:gem:10800", "er:skill:108", "er:goods:9116",
                ),
            ),
            Chapter(
                "保留出血，给连刺再加冻伤", "Keeping Blood Loss While Adding Frost",
                "单刃小刀、染血短刀和胁差装连击时，战灰本身能选锋利。带辉石砥石刀改选寒冷，可同时累积出血和冻伤。"
                "带漆黑砥石刀选毒，可同时累积出血和中毒。想靠近身连刺累积猩红腐败，大回廊一带的蝎尾针需 6 力气、12 灵巧，连击固定。",
                "Repeating Thrust offers Keen on Great Knife, Bloodstained Dagger and Wakizashi. "
                "A Glintstone Whetblade adds Cold and a Black Whetblade adds Poison. Both options "
                "keep blood loss. For rot, look near the Grand Cloister for Scorpion’s Stinger at "
                "6 Strength and 12 Dexterity. Its Repeating Thrust is fixed.",
                ("er:goods:8973", "er:goods:8974", "er:weapon:1080000"),
            ),
            Chapter(
                "逆刺的血刃和另装的血刃", "Reduvia Blood Blade and the Blood Blade Ash",
                "逆刺需 5 力气、13 灵巧、13 感应，可从蒙流洞窟一带找起。逆刺血刃能接连放出引发出血的刀刃，战技固定。"
                "匕首和慈悲短剑可装的是血刃战灰，用自己的血发动，也能连发。若打算等敌人失衡再换短剑处决，出手前要留意自身血量。",
                "Look near Murkwater Cave for Reduvia at 5 Strength, 13 Dexterity and 13 Arcane. "
                "Its fixed Reduvia Blood Blade repeatedly launches blades that build blood loss. "
                "Dagger and Miséricorde take the separate Blood Blade Ash. It can also fire repeatedly "
                "but uses your own blood. Watch your HP before closing in.",
                ("er:weapon:1040000", "er:skill:1016", "er:gem:22400", "er:skill:224"),
            ),
            Chapter(
                "辉石克力士先放魔砾，再追刺", "A Magic Dart and a Thrust",
                "辉石克力士需 5 力气、12 灵巧、16 智力。固定战技先放辉石魔砾，蓄力时变成辉石彗砾，两种出手后都能接重攻击踏步突刺。"
                "想把放砾接突刺的打法用在慈悲短剑上，可花 1500 卢恩买辉石魔砾战灰。还可换辉剑圆阵，让辉剑自动出击后接重攻击。",
                "Glintstone Kris takes 5 Strength, 12 Dexterity and 16 Intelligence. Charge the "
                "pebble into a Glintstone Dart or release early, then press heavy to lunge. For a "
                "pebble and thrust on Miséricorde, buy the Glintstone Pebble Ash for 1,500 runes. "
                "Glintblade Phalanx also allows a heavy thrust after summoning the blades.",
                (
                    "er:weapon:1070000", "er:skill:1017", "er:gem:20300", "er:skill:203",
                    "er:gem:20000", "er:skill:200",
                ),
            ),
            Chapter(
                "黄铜短刀与火焰骑士短剑", "Erdsteel Dagger and Fire Knight’s Shortsword",
                "黄铜短刀需 7 力气、12 灵巧、14 信仰，攻击力随信仰提升。可从肯尼斯·海德的任务或王城底层教堂一带找起。"
                "火焰骑士短剑需 8 力气、13 灵巧、12 信仰，敌人掉落，额外附火能增强威力。两把都能把碎步换成格挡。",
                "Erdsteel Dagger takes 7 Strength, 12 Dexterity and 14 Faith and benefits from Faith. "
                "Look into Kenneth Haight’s quest or search near Lower Capital Church. Fire Knight’s "
                "Shortsword drops from enemies, needs 8 Strength, 13 Dexterity and 12 Faith and benefits "
                "from added fire. Both can trade Quickstep for Parry.",
                ("er:weapon:1150000", "er:npc:132100", "er:weapon:1510000"),
            ),
            Chapter(
                "想给短剑附火还是把火焰射出去", "Coat a Dagger in Fire or Fire a Projectile",
                "火焰骑士短剑装炎击时，先向前喷火，再按重攻击跨步横扫并让短剑附火。想隔开距离，换火焰枪，蓄力后射得更远。"
                "炎击提供火焰属性，火焰枪提供焰术属性。想留着连击这类物理战灰，也能用灼热砥石刀选火焰或焰术。",
                "Fit Flaming Strike to Fire Knight’s Shortsword and follow the burst with a heavy "
                "sweep to coat the blade. For range, charge Flame Spear. The first Ash offers Fire "
                "and the second offers Flame Art. A Red-Hot Whetblade offers both with a physical "
                "Ash such as Repeating Thrust.",
                ("er:gem:21400", "er:skill:214", "er:gem:417000", "er:skill:4170", "er:goods:8971"),
            ),
            Chapter(
                "黑刀与使命短刀放出的刀刃", "The Blades of Death and Gold",
                "黑刀是黑刀刺客的首领奖励，需 8 力气、12 灵巧、18 信仰。死亡刀刃命中后会削减敌人的血量上限，并在一段时间内持续扣血。"
                "使命短刀需 6 力气、13 灵巧、15 信仰。黄金刀刃让人跃起，放出造成圣属性伤害的刀刃。两把都不能改用格挡。",
                "Black Knife is a Black Knife Assassin boss reward at 8 Strength, 12 Dexterity and "
                "18 Faith. Blade of Death reduces maximum HP and drains HP over time. Blade of Calling "
                "needs 6 Strength, 13 Dexterity and 15 Faith. Blade of Gold leaps and fires a holy "
                "blade. Neither dagger accepts Parry.",
                ("er:weapon:1010000", "er:skill:1036", "er:weapon:1160000", "er:skill:1037"),
            ),
            Chapter(
                "固定碎步的五指剑还能配祷告", "Cinquedea and Bestial Incantations",
                "野兽神殿一带的五指剑需 10 力气、10 灵巧，碎步固定，还能增强野兽祷告。"
                "想在短剑以外备一手兽石，另需 10 信仰。用需 4 力气、10 信仰的爪痕圣印记施放，其他动作后也能迅速接着放出石片。",
                "Cinquedea near the Bestial Sanctum takes 10 Strength and 10 Dexterity. It keeps "
                "Quickstep and strengthens bestial incantations. At 10 Faith you can add Bestial "
                "Sling for a quick spray of stones after another action. Cast with the Clawmark Seal "
                "at 4 Strength and 10 Faith.",
                ("er:weapon:1110000", "er:goods:6800", "er:weapon:34040000"),
            ),
            Chapter(
                "一把留给格挡，一把留给碎步", "Parry on One Dagger and Quickstep on Another",
                "左手拿格挡匕首，右手拿慈悲短剑，想用右手的碎步时先双手共持慈悲短剑。要把格挡匕首或左手匕首改为绕身移动，可花 800 卢恩买碎步战灰。"
                "若想让两把短剑同时用猎犬步法，可带失力战灰请铁匠修古复制。",
                "Hold Parrying Dagger on the left and Miséricorde on the right. Two-hand Miséricorde "
                "to use Quickstep. To put Quickstep on Parrying Dagger or Main-gauche, buy the "
                "800-rune Ash. For Bloodhound’s Step on two daggers, bring Lost Ashes of War to "
                "Smithing Master Hewg for a copy.",
                ("er:gem:80000", "er:goods:10070", "er:npc:121300"),
            ),
            Chapter(
                "固定碎步也能用普通锻造石", "Regular Smithing Stones with Fixed Quickstep",
                "雷亚卢卡利亚结晶坑道的结晶小刀需 8 力气、12 灵巧、9 智力。白金村一带的象牙小镰刀需 6 力气、11 灵巧、13 智力。"
                "两把都不能换掉碎步，却和匕首、慈悲短剑、左手匕首一样，用锻造石【１】到【８】升至 +24，再用古龙岩锻造石升至 +25。",
                "Crystal Knife in Raya Lucaria Crystal Tunnel needs 8 Strength, 12 Dexterity and "
                "9 Intelligence. Ivory Sickle near Village of the Albinaurics takes 6, 11 and 13. "
                "Both keep Quickstep. Like Dagger, Miséricorde and Main-gauche, they take Smithing "
                "Stones [1] to [8] for +24 and an Ancient Dragon Smithing Stone for +25.",
                ("er:weapon:1050000", "er:weapon:1130000", *_SMITHING_STONES),
            ),
            Chapter(
                "五指剑和哪些短剑共用失色石", "Somber Upgrades for Cinquedea and Other Daggers",
                "五指剑和结晶小刀的战技相同，强化材料却不同。给五指剑、辉石克力士、蝎尾针、逆刺、黑刀或使命短刀强化时，"
                "按等级准备失色锻造石【１】到【９】，最后用古龙岩失色锻造石升到 +10。",
                "Cinquedea shares Crystal Knife’s skill and uses different stones. Cinquedea, Glintstone "
                "Kris, Scorpion’s Stinger, Reduvia, Black Knife and Blade of Calling take Somber "
                "Smithing Stones [1] through [9], then a Somber Ancient Dragon Smithing Stone for +10.",
                _SOMBER_STONES,
            ),
        ),
    ),
)
