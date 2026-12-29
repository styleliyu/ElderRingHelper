"""Colossal blades, charging weapons, reapers and flails in the original game."""

from .topic_collection_model import Chapter, Collection


_SMITHING_STONES = (
    "er:goods:10100", "er:goods:10101", "er:goods:10102", "er:goods:10103", "er:goods:10104",
    "er:goods:10105", "er:goods:10106", "er:goods:10107", "er:goods:10140",
)
_SOMBER_STONES = (
    "er:goods:10160", "er:goods:10161", "er:goods:10162", "er:goods:10163", "er:goods:10164",
    "er:goods:10165", "er:goods:10166", "er:goods:10167", "er:goods:10200", "er:goods:10168",
)


HEAVY_ARMS: tuple[Collection, ...] = (
    Collection(
        "colossal-swords-giant-hunt", "特大剑与狩猎巨人", "Colossal Swords and Giant Hunt",
        "双手巨剑自带的箭步要接重攻击才会上砍。换成狩猎巨人，发动战技就能踏步上刺。想刺出后再追加一招，还能选重力旋刺或古铁陨石大剑。",
        "Follow Stamp on the Zweihander with a heavy for an upward cut. Switch to Giant Hunt for a "
        "stepping upward thrust in one input. Spinning Gravity Thrust and Ancient Meteoric Ore "
        "Greatsword offer different follow-ups.",
        (
            Chapter(
                "双手巨剑怎么换成上刺", "Giving Zweihander an Upward Thrust",
                "3500 卢恩能买双手巨剑，重 15.5，需 19 力气、11 灵巧。原有的箭步（上砍）先稳住身形，接重攻击才会挥剑上砍。"
                "拿到砥石小刀和狩猎巨人战灰后，在赐福换招。面对高大的敌人，发动战技就会压低身体，向前踏出一步往上刺。",
                "Zweihander costs 3,500 runes, weighs 15.5 and takes 19 Strength and 11 Dexterity. "
                "Its Stamp (Upward Cut) braces first and needs a heavy follow-up. Use a Whetstone Knife "
                "at a grace to fit Giant Hunt. The skill drops low and steps into an upward thrust.",
                (
                    "er:weapon:4040000", "er:skill:106", "er:gem:11600", "er:skill:116",
                    "er:goods:8590",
                ),
            ),
            Chapter(
                "巨剑和看门犬大剑怎样选", "Greatsword or Watchdog’s Greatsword",
                "在奇列姆废墟一带找巨剑，需 31 力气、12 灵巧，重 23。敌人掉落的看门犬大剑需 30 力气、10 灵巧，重 22。"
                "两把都能把箭步换成狩猎巨人。它的战灰提供优质属性，有铁制砥石刀还可以选厚重或锋利。",
                "Look around Caelem Ruins for Greatsword, weighing 23 with requirements of 31 Strength "
                "and 12 Dexterity. Watchdog’s Greatsword is an enemy drop weighing 22 and takes 30 and "
                "10. Both can trade Stamp for Giant Hunt. Its Ash offers Quality. An Iron Whetblade adds "
                "Heavy and Keen.",
                ("er:weapon:4000000", "er:weapon:4010000", "er:goods:8970", "er:goods:9136"),
            ),
            Chapter(
                "双手握剑时怎么防守", "Guarding with Both Hands on the Sword",
                "双手共持时力气按 1.5 倍计算，攻击也较不容易被盾牌弹开。想用剑防御，可比较未强化时的物理减伤率，双手巨剑为 67，巨剑为 84。"
                "挡下攻击仍要花精力，防住后立刻按重攻击能打出防御反击，可配曲剑护符。",
                "Two-handing counts Strength at 1.5 times its value and helps prevent attacks bouncing "
                "off shields. At base level Zweihander has 67 physical guard negation and Greatsword "
                "has 84. Guarding costs stamina. Press heavy right after a block for a guard counter "
                "and pair it with Curved Sword Talisman.",
                ("er:goods:9140", "er:goods:9112", "er:goods:9106", "er:accessory:2200"),
            ),
            Chapter(
                "上砍改横扫，或者连续突刺", "A Sweep or a Second Thrust",
                "双手巨剑、巨剑和看门犬大剑都能换箭步（回旋斩）。仍是箭步后按重攻击，剑改为向周围横扫。"
                "想把两次攻击都用来突进，改装重力旋刺，浮起后旋身刺出，再按战技补一次突刺。两枚战灰都提供厚重属性。",
                "Zweihander, Greatsword and Watchdog’s Greatsword take Stamp (Sweep). Brace, then "
                "press heavy for a sweeping cut. Spinning Gravity Thrust lifts you into a spinning "
                "thrust and takes another skill input for a second thrust. Both Ashes offer Heavy.",
                ("er:gem:10700", "er:skill:107", "er:gem:400000", "er:skill:4000"),
            ),
            Chapter(
                "两把山妖剑只有一把能换招", "Which Troll Sword Takes Giant Hunt",
                "山妖黄金剑需 29 力气、10 灵巧。山妖骑士剑需 20 力气、14 灵巧、18 智力。都能用山妖咆哮震开周围敌人，再按重攻击往下砸。"
                "想把咆哮换成狩猎巨人，选山妖黄金剑。山妖骑士剑的咆哮固定。",
                "Troll’s Golden Sword takes 29 Strength and 10 Dexterity. Troll Knight’s Sword takes "
                "20 Strength, 14 Dexterity and 18 Intelligence. Follow Troll’s Roar on either with a "
                "heavy slam. The golden sword can trade the roar for Giant Hunt. The knight’s sword "
                "keeps its roar.",
                ("er:weapon:4030000", "er:weapon:4110000", "er:skill:653"),
            ),
            Chapter(
                "巨剑阵放出辉剑后还能突刺", "Same Requirements, a Thrust After the Skill",
                "穆利缇尔的骑士剑和山妖骑士剑的能力要求相同，连重量也都是 18。前者固定巨剑阵，唤出一圈会飞向附近敌人的魔力辉剑。"
                "接重攻击时自己也会跨步刺出。",
                "Moonrithyll’s Knight Sword shares Troll Knight’s Sword’s requirements and weight of "
                "18. Its fixed Tremendous Phalanx summons a ring of blades that seek nearby foes. "
                "Press heavy after the skill to step in with a thrust of your own.",
                ("er:weapon:4540000", "er:skill:5550"),
            ),
            Chapter(
                "火焰骑士大剑怎样留出火焰追击", "A Fiery Follow-Up on Fire Knight’s Greatsword",
                "火焰骑士大剑需 22 力气、18 灵巧、12 信仰，本身带火，额外附火还有加成。它能装狩猎巨人。"
                "想突刺后再喷出火焰，换火焰穿刺并接重攻击。想从远处出手，换火焰枪，蓄力能让火焰飞得更远、威力更高。",
                "Fire Knight’s Greatsword needs 22 Strength, 18 Dexterity and 12 Faith. It deals fire "
                "damage and benefits from added fire. It takes Giant Hunt, Flame Skewer for a thrust "
                "and a fiery heavy follow-up, or Flame Spear for a projectile that gains range and "
                "power when charged.",
                ("er:weapon:4520000", "er:gem:414000", "er:skill:4140", "er:gem:417000", "er:skill:4170"),
            ),
            Chapter(
                "保留狩猎巨人也能选火属性", "Fire Affinities While Keeping Giant Hunt",
                "给火焰骑士大剑装狩猎巨人时，用灼热砥石刀可选火焰或焰术。换成火焰穿刺或火焰枪，两枚战灰本身都能选焰术。"
                "要强化战技攻击可选亚历山大的碎片，专注值吃紧可用卡利亚徽章。",
                "A Red-Hot Whetblade lets Fire Knight’s Greatsword take Fire or Flame Art with Giant "
                "Hunt. Flame Skewer and Flame Spear already offer Flame Art. Shard of Alexander boosts "
                "skill damage. Carian Filigreed Crest cuts skill FP costs.",
                ("er:goods:8971", "er:accessory:1231", "er:accessory:6020"),
            ),
            Chapter(
                "白光突袭和狼袭何时引爆", "When White Light Charge and Wolf’s Assault Explode",
                "古铁陨石大剑需 35 力气、10 灵巧、19 感应。白光突袭先向前贯刺，再按战技引爆白光。"
                "王室巨剑需 26 力气、18 灵巧、22 智力。狼袭从空中把剑插入地面，拔剑时就会引爆寒气。两把剑的战技都固定。",
                "Ancient Meteoric Ore Greatsword needs 35 Strength, 10 Dexterity and 19 Arcane. Use "
                "White Light Charge a second time after the thrust for a blast. Royal Greatsword takes "
                "26 Strength, 18 Dexterity and 22 Intelligence. Wolf’s Assault triggers frost when you "
                "pull the blade free. Both skills are fixed.",
                ("er:weapon:4500000", "er:skill:5240", "er:weapon:4060000", "er:skill:1025"),
            ),
            Chapter(
                "对手在远处，拉近还是送出重力波", "Pull Foes In or Send a Wave Out",
                "用碎星的追忆换碎星大剑，需 38 力气、12 灵巧、15 智力。发动唤星用双剑拉近敌人，再按战技砸下。"
                "首领奖励遗迹大剑需 50 力气、16 智力，崩坏波沿地面向前传。双手巨剑可改装真空斩，隔空放出剑气。",
                "Trade Remembrance of the Starscourge for Starscourge Greatsword at 38 Strength, "
                "12 Dexterity and 15 Intelligence. Starcaller Cry pulls foes in. Press again to slam. "
                "Ruins Greatsword takes 50 Strength and 16 Intelligence for a ground wave with Wave of "
                "Destruction. Zweihander takes Vacuum Slice for a flying blade.",
                (
                    "er:goods:2951", "er:weapon:4050000", "er:skill:1032", "er:weapon:4080000",
                    "er:skill:1033", "er:gem:22000", "er:skill:220",
                ),
            ),
            Chapter(
                "拉塔恩的大剑选王还是光", "Choosing Between Radahn’s Lord and Light Swords",
                "神祇与王的追忆能换两种拉塔恩的大剑，都需 32 力气、24 灵巧、15 智力。"
                "选「王」用约定之王，光柱伴随连斩，再按战技能追击两次。选「光」用光速斩，跃起下劈后有光追击，蓄力还能增加威力和追击次数。",
                "Both Greatswords of Radahn from Remembrance of a God and a Lord take 32 Strength, "
                "24 Dexterity and 15 Intelligence. Choose Lord for Promised Consort and up to two more "
                "skill inputs. Choose Light for a leaping Lightspeed Slash. Charge it for greater power "
                "and more follow-up strikes of light.",
                ("er:goods:2002907", "er:weapon:4530000", "er:skill:5150", "er:weapon:4550000", "er:skill:5580"),
            ),
            Chapter(
                "两把需要 20 信仰的特大剑", "Two Blades for 20 Faith",
                "狩猎神祇大剑另需 20 力气、22 灵巧。女王黑焰斩出后能再按战技追击，黑焰会持续削减血量。"
                "用黑剑的追忆换玛利喀斯的黑剑，另需 34 力气、12 灵巧。命定之死将剑刺向地面，放出的刀刃还能削减敌人的血量上限。",
                "Godslayer’s Greatsword also needs 20 Strength and 22 Dexterity. Use The Queen’s Black "
                "Flame again to follow up. The flames drain HP over time. Trade Remembrance of the Black "
                "Blade for Maliketh’s Black Blade at 34 Strength and 12 Dexterity. The blades from "
                "Destined Death also cut maximum HP.",
                ("er:weapon:4070000", "er:skill:1170", "er:goods:2956", "er:weapon:4020000", "er:skill:1038"),
            ),
            Chapter(
                "五把能换狩猎巨人的剑怎样强化", "Upgrading Five Swords That Take Giant Hunt",
                "双手巨剑、巨剑、看门犬大剑、山妖黄金剑和火焰骑士大剑都用锻造石【１】到【８】升至 +24，最后用古龙岩锻造石升至 +25。"
                "想让其中两把同时装狩猎巨人，可带失力战灰找铁匠修古复制。",
                "Zweihander, Greatsword, Watchdog’s Greatsword, Troll’s Golden Sword and Fire Knight’s "
                "Greatsword take Smithing Stones [1] through [8] to +24 and an Ancient Dragon Smithing "
                "Stone to +25. Bring Lost Ashes of War to Smithing Master Hewg for a second copy of "
                "Giant Hunt.",
                ("er:goods:10070", "er:npc:121300", *_SMITHING_STONES),
            ),
            Chapter(
                "剑骸大剑的誓言和失色强化", "The Oath and Somber Upgrades",
                "打败摩恩城的狮子混种可得剑骸大剑，需 40 力气、14 灵巧。复仇誓言暂时提升所有能力值，立誓瞬间还会提高强韧度。"
                "它和碎星大剑、遗迹大剑、两种拉塔恩的大剑一样，用失色锻造石【１】到【９】逐级强化，再用古龙岩失色锻造石升至 +10。",
                "Defeat the Leonine Misbegotten at Castle Morne for Grafted Blade Greatsword. It takes "
                "40 Strength and 14 Dexterity. Oath of Vengeance raises attributes and briefly boosts "
                "poise as you swear. Like Starscourge, Ruins and both Radahn swords, use Somber Smithing "
                "Stones [1] to [9] and a Somber Ancient Dragon Smithing Stone for +10.",
                ("er:weapon:4100000", "er:skill:1042", *_SOMBER_STONES),
            ),
        ),
    ),
    Collection(
        "colossal-weapons-prelates-charge", "特大武器与主教冲锋", "Colossal Weapons and Prelate’s Charge",
        "主教大火槌一砸地就能推着火焰前进。换成粉碎巨人槌或斗士大斧要先装战灰。遇到举盾的敌人，还能换葛孚雷的王斧，用踏地的冲击波越过防御。",
        "Prelate’s Inferno Crozier drives flames forward from the first slam. Giant-Crusher and "
        "Duelist Greataxe need the Ash first. Axe of Godfrey offers a stomp whose shockwave gets "
        "past a guard.",
        (
            Chapter(
                "按住主教冲锋还是按重攻击", "Hold Prelate’s Charge or Use a Heavy",
                "主教大火槌是敌人掉落的特大武器，重 23.5，需 45 力气、8 灵巧。直接按战技把槌头砸向地面，火焰升起后按住就能继续往前推。"
                "想把敌人打到空中，用大火槌本身的重攻击。",
                "Prelate’s Inferno Crozier is an enemy drop weighing 23.5. It takes 45 Strength and "
                "8 Dexterity. Use the skill to slam the head down and hold it to drive forward through "
                "the flames. The crozier’s own heavy attack can launch enemies.",
                ("er:weapon:23000000", "er:skill:113"),
            ),
            Chapter(
                "粉碎巨人槌怎样换掉忍耐", "Replacing Endure on Giant-Crusher",
                "粉碎巨人槌可从宝箱取得，需 60 力气，重 26.5。原有的忍耐能短暂提高强韧度并减轻伤害。"
                "拾取主教冲锋战灰后，拿砥石小刀到赐福替换忍耐。若加上这把槌后装备太重，可用大壶众武护符提高负重上限。",
                "Giant-Crusher comes from a chest, weighs 26.5 and takes 60 Strength. Endure briefly "
                "boosts poise and reduces incoming damage. Pick up the Prelate’s Charge Ash and use "
                "a Whetstone Knife at a grace to replace Endure. Great-Jar’s Arsenal raises your "
                "equip load limit.",
                (
                    "er:weapon:23110000", "er:skill:700", "er:gem:11300", "er:goods:8590",
                    "er:accessory:1032",
                ),
            ),
            Chapter(
                "30 力气也能带着火焰冲锋", "Charging at 30 Strength",
                "斗士大斧和腐败大斧都需 30 力气、10 灵巧，各重 20。两把都能把忍耐换成主教冲锋。"
                "斗士大斧擅长蓄力攻击，想加强这一击可戴斧护符。想在攻击时累积猩红腐败，选腐败大斧。",
                "Duelist Greataxe and Rotten Greataxe weigh 20 each and take 30 Strength and 10 "
                "Dexterity. Both can trade Endure for Prelate’s Charge. Pair Duelist Greataxe’s "
                "strong charged attacks with Axe Talisman or take Rotten Greataxe for scarlet rot.",
                ("er:weapon:23040000", "er:weapon:23150000", "er:accessory:2130"),
            ),
            Chapter(
                "主教冲锋能选哪些属性", "Affinity Choices for Prelate’s Charge",
                "主教冲锋战灰提供焰术属性。想保留冲锋改用火焰属性，准备灼热砥石刀。想试厚重、锋利或优质，准备铁制砥石刀。"
                "需要暂时加强火属性攻击时，可把带火破露滴调进灵药圣杯瓶。火对蝎也能增火伤，但会降低自己的减伤率。",
                "Prelate’s Charge offers Flame Art. A Red-Hot Whetblade adds Fire and an Iron Whetblade "
                "offers Heavy, Keen and Quality. Mix Flame-Shrouding Cracked Tear into your Physick for "
                "a temporary fire boost. Fire Scorpion Charm boosts fire at the cost of damage negation.",
                (
                    "er:goods:8971", "er:goods:8970", "er:goods:9136", "er:goods:11028",
                    "er:goods:250", "er:accessory:2020",
                ),
            ),
            Chapter(
                "腐败大斧怎样再加一种异常", "Adding a Second Ailment to Rotten Greataxe",
                "想给腐败大斧加上冻伤，换成寒气冻雾并选寒冷属性，仍保留猩红腐败。想兼顾中毒，可选毒属性的双刺毒花。"
                "敌人已经中毒或腐败时，再用双刺毒花追击。附近有人陷入这两种异常时，腐败眷属的欢愉也能提高攻击力。",
                "Switch Rotten Greataxe to Cold with Chilling Mist to add frost while keeping rot. "
                "For poison alongside rot, use The Poison Flower Blooms Twice with Poison affinity. "
                "Use it to follow up on a poisoned or rotting foe. Kindred of Rot’s Exultation rewards "
                "poisoning or rot nearby.",
                (
                    "er:gem:22700", "er:skill:227", "er:gem:505000", "er:skill:5050",
                    "er:accessory:2170",
                ),
            ),
            Chapter(
                "血怪手臂的血从哪里来", "What Makes Bloodfiend’s Arm Spray Blood",
                "血怪手臂需 28 力气、11 灵巧、16 感应，能从敌人身上取得。重攻击喷血是武器本身的动作，把忍耐换成主教冲锋也能用。"
                "若想选血属性，可换用撼地等物理战灰并带上漆黑砥石刀。附近实际发生出血后，鲜血君王的欢愉才会增伤。",
                "Bloodfiend’s Arm is an enemy drop needing 28 Strength, 11 Dexterity and 16 Arcane. "
                "Its heavy sprays blood even after swapping Endure for Prelate’s Charge. For Blood "
                "affinity, fit a physical Ash such as Earthshaker with a Black Whetblade. Lord of "
                "Blood’s Exultation requires blood loss nearby.",
                ("er:weapon:12530000", "er:gem:21200", "er:skill:212", "er:goods:8974", "er:accessory:2160"),
            ),
            Chapter(
                "魔像戟的突击和刺轮的推进", "The Golem’s Thrust and Ghiza’s Wheel",
                "魔像守卫掉落的魔像戟需 36 力气、14 灵巧。原有的突击按住会冲得更远，最后向前刺出。想改用冲击波，可换撼地，接重攻击横扫。"
                "基萨的刺轮需 28 力气、18 灵巧，固定战技旋转刺轮能按住维持转动，边走边推向敌人，刀刃会累积出血。",
                "Golem’s Halberd drops from golems and needs 36 Strength and 14 Dexterity. Hold Charge "
                "Forth for a longer rush and thrust, or fit Earthshaker and press heavy for a sweep. "
                "Ghiza’s Wheel takes 28 Strength and 18 Dexterity. Hold its fixed Spinning Wheel while "
                "moving in with the bleeding blades.",
                ("er:weapon:23120000", "er:skill:105", "er:weapon:23100000", "er:skill:1039"),
            ),
            Chapter(
                "对手举盾时用哪种踏地", "A Shockwave That Gets Past Guards",
                "荷莱·露的追忆能换葛孚雷的王斧，需 42 力气、14 灵巧。王者嘶吼提高攻击力，踏地的冲击波无法防御，效果期间重攻击改为踏步斩。"
                "想继续拿粉碎巨人槌，可用荷莱·露的追忆加 15000 卢恩换「荷莱·露的撼地」战灰，双手砸地后再按战技补一下。",
                "Trade Remembrance of Hoarah Loux for Axe of Godfrey at 42 Strength and 14 Dexterity. "
                "Regal Roar boosts attack, sends out an unblockable stomp shockwave and changes heavies "
                "to stepping cuts. For Giant-Crusher, the alternative costs the remembrance and 15,000 "
                "runes. Press Hoarah Loux’s Earthshaker again for a second slam.",
                (
                    "er:goods:2957", "er:weapon:23050000", "er:skill:1031",
                    "er:gem:50900", "er:skill:509",
                ),
            ),
            Chapter(
                "旧亚坛坑道里的两把固定战技武器", "Two Fixed Skills in Old Altus Tunnel",
                "旧亚坛坑道的首领奖励巨型棍棒需 35 力气。黄金大地引爆金光后接重攻击能横扫。坑道里还能拾取山妖大槌，需 28 力气、8 灵巧、10 信仰。"
                "它的山妖咆哮接重攻击会下砸。两把都不能换主教冲锋，反过来主教大火槌能装这两种战灰。",
                "Great Club is a boss reward in Old Altus Tunnel and needs 35 Strength. Press heavy "
                "after Golden Land for a sweep. Pick up Troll’s Hammer there at 28 Strength, 8 Dexterity "
                "and 10 Faith. Its Troll’s Roar takes a heavy slam. Neither can take Prelate’s Charge. "
                "The crozier accepts both of their Ashes.",
                (
                    "er:weapon:23020000", "er:skill:213", "er:weapon:23130000", "er:skill:653",
                    "er:gem:21300", "er:gem:65300",
                ),
            ),
            Chapter(
                "黄金树坠落震击和黄金坠落震击", "Erdtree Slam and Golden Slam",
                "化身仪式杖和腐败仪式杖都需 34 力气、8 灵巧。前者另需 24 信仰，后者能累积猩红腐败。"
                "两把杖的黄金树坠落震击固定，向前跃起再落地震出金色冲击波。想用斗士大斧或主教大火槌跳起震地，找的是黄金坠落震击战灰。",
                "Staff of the Avatar and Rotten Staff take 34 Strength and 8 Dexterity. The former "
                "also needs 24 Faith. The latter builds rot. Both have fixed Erdtree Slam for a leap "
                "and golden shockwave. For a leaping slam on Duelist Greataxe or Prelate’s Inferno "
                "Crozier, fit the Golden Slam Ash.",
                ("er:weapon:23070000", "er:weapon:23140000", "er:skill:1193", "er:gem:50700", "er:skill:507"),
            ),
            Chapter(
                "同需 34 力气，魔法球还是重力雷电", "Magic Orbs or Gravity Bolts at 34 Strength",
                "看门犬锡杖可在绝路地下墓地一带拾取，另需 10 灵巧，发动锡杖魔法会出现自动追敌的魔法球。"
                "星兽半颚另需 12 灵巧、20 智力，重力雷电能在远处连续引雷。两者都靠固定战技出手，想少花专注值可用卡利亚徽章。",
                "Look around Road’s End Catacombs for Watchdog’s Staff. It also needs 10 Dexterity "
                "and launches homing orbs with Sorcery of the Crozier. Fallingstar Beast Jaw needs "
                "12 Dexterity and 20 Intelligence for repeatable ranged Gravity Bolts. Both skills "
                "are fixed. Carian Filigreed Crest saves FP.",
                ("er:weapon:23010000", "er:skill:1192", "er:weapon:23080000", "er:skill:1194", "er:accessory:6020"),
            ),
            Chapter(
                "砸地后拔出铁砧，或蓄力转槌", "Pull Up the Anvil or Charge a Vortex",
                "铁砧大锤需 39 力气、10 灵巧、11 智力、20 信仰。锻造术之矛先砸地，拔起铁砧时地面才会冒出群矛。"
                "泥盆亚的大槌需 30 力气、13 灵巧、19 信仰。泥盆亚的漩涡旋转槌头再砸下，蓄力可加强这一下，可配葛孚雷的肖像。",
                "Anvil Hammer needs 39 Strength, 10 Dexterity, 11 Intelligence and 20 Faith. Smithing "
                "Art Spears brings spears up as the anvil leaves the ground. Devonia’s Hammer takes "
                "30 Strength, 13 Dexterity and 19 Faith. Charge Devonia’s Vortex for a stronger spinning "
                "slam and consider Godfrey Icon.",
                ("er:weapon:12510000", "er:skill:5280", "er:weapon:23500000", "er:skill:5180", "er:accessory:3090"),
            ),
            Chapter(
                "两份追忆，连续敲击还是蓄势爆炸", "Two Remembrances, Repeated Slams or a Blast",
                "影轮草的追忆能换影轮草大花，需 24 力气、8 灵巧、25 信仰。影轮草头槌能再按战技追击两次。"
                "指头之母的追忆能换凝望指头，需 20 力气、8 灵巧、20 智力、14 信仰。发动叩头之怒后会爆炸，按住能积蓄更多怒气。",
                "Shadow Sunflower Blossom costs the Remembrance of the Shadow Sunflower and takes "
                "24 Strength, 8 Dexterity and 25 Faith. Repeat its headbutt up to twice. Remembrance "
                "of the Mother of Fingers buys Gazing Finger at 20 Strength, 8 Dexterity, 20 Intelligence "
                "and 14 Faith. Hold Kowtower’s Resentment to build anger before the blast.",
                (
                    "er:goods:2002902", "er:weapon:23510000", "er:skill:5160",
                    "er:goods:2002909", "er:weapon:23520000", "er:skill:5390",
                ),
            ),
            Chapter(
                "普通锻造石也能强化固定战技武器", "Fixed Skills on Regular Stone Weapons",
                "主教大火槌、粉碎巨人槌、斗士大斧、腐败大斧、血怪手臂和魔像戟都能换战灰。"
                "巨型棍棒、山妖大槌的战技固定，强化材料却和前面六把相同。锻造石【１】到【８】升至 +24，古龙岩锻造石升至 +25。",
                "Prelate’s Inferno Crozier, Giant-Crusher, Duelist Greataxe, Rotten Greataxe, "
                "Bloodfiend’s Arm and Golem’s Halberd take Ashes. Great Club and Troll’s Hammer have "
                "fixed skills but share their upgrade path. Smithing Stones [1] through [8] reach +24. "
                "An Ancient Dragon Smithing Stone finishes +25.",
                _SMITHING_STONES,
            ),
            Chapter(
                "大龙爪的忍耐不能换", "Dragon Greatclaw Keeps Endure",
                "大龙爪需 30 力气、14 灵巧，和粉碎巨人槌一样自带忍耐，但不能改成主教冲锋。"
                "众使者的扇形笛子需 28 力气、12 灵巧、24 信仰，神谕大泡泡会慢慢飘向目标。两把用失色锻造石【１】到【９】，最后用古龙岩失色锻造石升到 +10。",
                "Dragon Greatclaw takes 30 Strength and 14 Dexterity. Its Endure is fixed. Envoy’s "
                "Greathorn takes 28 Strength, 12 Dexterity and 24 Faith and sends a slow Great Oracular "
                "Bubble toward the target. Both use Somber Smithing Stones [1] through [9] and a Somber "
                "Ancient Dragon Smithing Stone for +10.",
                ("er:weapon:23060000", "er:weapon:23030000", "er:skill:1005", *_SOMBER_STONES),
            ),
        ),
    ),
    Collection(
        "reapers-sword-dance", "镰刀绕防与剑舞", "Reapers, Guards and Sword Dance",
        "大镰刀弯曲的刀刃能绕过武器防御。换上剑舞可以边上砍边接近目标。想在挥镰后退开，黑曜薄刀则能连用两次重攻击，最后一刀接后撤。",
        "Scythe can reach around a weapon guard. Fit Sword Dance to advance with rising cuts. "
        "For a retreat after the last cut, follow Obsidian Lamina’s skill with two heavy attacks.",
        (
            Chapter(
                "捡到大镰刀先试回旋斩", "Start with Spinning Slash on Scythe",
                "在断崖下的地下墓地一带能拾取大镰刀，重 7.5，力气和灵巧各需 14。弯刃能绕过对手用武器架起的防御，斩击也能累积出血。"
                "自带的回旋斩用战技起手，旋身斩过后再按一次战技追击。",
                "Look around Cliffbottom Catacombs for Scythe. It weighs 7.5 and takes 14 Strength "
                "and 14 Dexterity. The curved blade can reach around a weapon guard and build blood "
                "loss. Use Spinning Slash to turn into a cut and press the skill again to follow up.",
                ("er:weapon:19000000", "er:skill:103"),
            ),
            Chapter(
                "墓地大镰刀也能换剑舞", "Fitting Sword Dance to Grave Scythe",
                "墓地大镰刀由敌人掉落，重 9.5，需 17 力气、13 灵巧。它和大镰刀都能把回旋斩换成剑舞。"
                "拿砥石小刀到赐福装上剑舞战灰，可选锋利属性。发动时快速向前，连续旋身上砍，想改为下劈就再按一次战技。",
                "Grave Scythe is an enemy drop weighing 9.5 and needs 17 Strength and 13 Dexterity. "
                "Both scythes can trade Spinning Slash for Sword Dance. Fit the Ash at a grace with "
                "a Whetstone Knife. It offers Keen. Advance with rising cuts and press the skill again "
                "to slash down.",
                ("er:weapon:19010000", "er:gem:12400", "er:skill:124", "er:goods:8590"),
            ),
            Chapter(
                "对手举盾时还能换踢击", "Another Option Against Shields",
                "对手正举盾防御时，踢击能让他失去平衡。大镰刀和墓地大镰刀都能装这枚售价 800 卢恩的战灰，装上后会占用剑舞的位置。"
                "想继续用剑舞，可带大槌护符，让对手挡下攻击时多消耗精力。",
                "Kick can stagger a guarding enemy. Both Scythe and Grave Scythe take the 800-rune "
                "Ash, which replaces Sword Dance. To keep Sword Dance, consider Hammer Talisman. "
                "It drains more stamina when the opponent blocks an attack.",
                ("er:gem:50300", "er:skill:503", "er:goods:9116", "er:accessory:2070"),
            ),
            Chapter(
                "保留剑舞，给镰刀再加冻伤或中毒", "Keeping Sword Dance with Frost or Poison",
                "给大镰刀或墓地大镰刀装剑舞时，用辉石砥石刀选寒冷，能同时累积出血和冻伤。用漆黑砥石刀选毒，能同时累积出血和中毒。"
                "想改用厚重或优质属性，可换铁制砥石刀来选。",
                "Keep Sword Dance on Scythe or Grave Scythe and use a Glintstone Whetblade to select "
                "Cold for frost alongside blood loss. A Black Whetblade offers Poison alongside blood "
                "loss. Use an Iron Whetblade for Heavy or Quality.",
                ("er:goods:8973", "er:goods:8974", "er:goods:8970", "er:goods:9136"),
            ),
            Chapter(
                "连斩和出血各看什么条件", "Successive Hits and Blood Loss",
                "这五把镰刀本身都能累积出血。白面具和鲜血君王的欢愉要等附近发生出血才会增伤。"
                "想靠接连命中提高攻击力，可装备带翼剑徽章。用大镰刀或墓地大镰刀时，还能把剑舞换成二连斩，交错斩过后可再按战技追击两次。",
                "All five reapers here build blood loss. White Mask and Lord of Blood’s Exultation "
                "need blood loss nearby. Winged Sword Insignia rewards successive hits. Scythe and "
                "Grave Scythe can also switch to Double Slash. Follow the crossing cuts with up to "
                "two more skill inputs.",
                (
                    "er:protector:680000", "er:accessory:2160", "er:accessory:2080",
                    "er:gem:11200", "er:skill:112",
                ),
            ),
            Chapter(
                "幻影共击往前冲，黑焰漩涡在身边转", "Rush with a Phantom or Spin Up Black Flame",
                "大镰刀和墓地大镰刀都能用幻影共击，召出幻影一起突进上砍，再按战技追击，可选优质属性。"
                "想围着自己转动长柄，改用焰术属性的黑焰漩涡。按住战技，武器还在旋转时就能卷起黑焰，最后再刺向地面。",
                "Both scythes accept the Quality Ash Phantom Slash. Rush forward with the phantom "
                "for a rising cut and use the skill again to follow up. For Flame Art, fit Black "
                "Flame Tornado. Hold the skill to raise a vortex as you spin the weapon before "
                "planting it in the ground.",
                ("er:gem:22500", "er:skill:225", "er:gem:22100", "er:skill:221"),
            ),
            Chapter(
                "光环镰刀和神圣光环战灰怎么选", "Halo Scythe or the Sacred Ring of Light Ash",
                "敌人掉落的光环镰刀需 13 力气、16 灵巧、15 信仰，固定战技米凯拉的光环可以连续向前放出光环。"
                "手里只有大镰刀或墓地大镰刀，可到艾奥尼亚中心地附近找神圣光环战灰。它也能连发，并提供神圣属性。",
                "Halo Scythe drops from enemies, takes 13 Strength, 16 Dexterity and 15 Faith and "
                "has the repeatable fixed skill Miquella’s Ring of Light. For Scythe or Grave "
                "Scythe, look near the Heart of Aeonia for the Sacred Ring of Light Ash. It offers "
                "Sacred affinity and can also fire repeatedly.",
                ("er:weapon:19020000", "er:skill:1051", "er:gem:22200", "er:skill:222"),
            ),
            Chapter(
                "展翼镰刀能妨碍圣杯瓶恢复", "Interfering with Flask Recovery",
                "展翼镰刀可以拾取，需 16 力气、16 灵巧、24 信仰，和光环镰刀一样带圣属性攻击。"
                "它的固定战技天使羽翼让镰刃在跃起时发光，落下的一斩能妨碍圣杯瓶的恢复。要继续从远处发射光环，就得换回光环镰刀或另一把装了神圣光环的镰刀。",
                "Winged Scythe is a pickup requiring 16 Strength, 16 Dexterity and 24 Faith. It "
                "deals holy damage like Halo Scythe. Its fixed Angel’s Wings leaps into a glowing "
                "slash that hinders flask recovery. For ranged rings, switch back to Halo Scythe or "
                "a scythe with Sacred Ring of Light.",
                ("er:weapon:19060000", "er:skill:1189"),
            ),
            Chapter(
                "黑曜薄刀先闪避，再按两次重攻击", "Dodge First, Then Two Heavies on Obsidian Lamina",
                "黑曜薄刀归在镰刀类，重 6.5，需 12 力气、25 灵巧、17 感应。固定战技王朝镰技能向左、向右或向后闪避。"
                "闪开后按重攻击往前上砍，再按重攻击下砍并退开。只想拉开距离时，先停在第一步。",
                "Obsidian Lamina is a reaper weighing 6.5. It takes 12 Strength, 25 Dexterity and "
                "17 Arcane. Its fixed Dynastic Sickleplay dodges left, right or back. Stop there "
                "for distance, press heavy to advance into a rising cut or follow with a second "
                "heavy for a downward cut and retreat.",
                ("er:weapon:19500000", "er:skill:5120"),
            ),
            Chapter(
                "想让两把镰刀都装剑舞", "Sword Dance on Both Scythes",
                "带失力战灰找铁匠修古复制剑舞，就能给大镰刀和墓地大镰刀各装一枚，分别选择属性。"
                "两把镰刀都用锻造石【１】到【８】升至 +24，再用古龙岩锻造石升至 +25。",
                "Bring Lost Ashes of War to Smithing Master Hewg for a copy of Sword Dance. Fit one "
                "to each scythe and choose their affinities separately. Both take Smithing Stones "
                "[1] through [8] to reach +24 and an Ancient Dragon Smithing Stone for +25.",
                ("er:goods:10070", "er:npc:121300", *_SMITHING_STONES),
            ),
            Chapter(
                "三把固定战技镰刀共用失色石", "Somber Upgrades for Three Fixed Skills",
                "光环镰刀、展翼镰刀、黑曜薄刀都不能装剑舞。强化时用失色锻造石【１】到【９】各升一级，古龙岩失色锻造石用在最后一级，升满为 +10。",
                "Halo Scythe, Winged Scythe and Obsidian Lamina keep their own skills. Upgrade them "
                "with Somber Smithing Stones [1] through [9], one grade per level, followed by a Somber "
                "Ancient Dragon Smithing Stone at +10.",
                _SOMBER_STONES,
            ),
        ),
    ),
    Collection(
        "flails-spinning-chain", "连枷与回旋锁链", "Flails and Spinning Chain",
        "连枷能蓄力甩动刺球，也能发动回旋锁链，再接轻攻击或重攻击。想按住战技连续挥打可换盲击，想让整把连枷浮在身前旋转可换转啊转。",
        "Charge a Flail’s heavy to spin the ball, or use Spinning Chain and choose a light or heavy "
        "finish. Compare that native skill with sustained Wild Strikes and the floating Spinning Weapon.",
        (
            Chapter(
                "先分清蓄力和回旋锁链", "Charging a Heavy or Using Spinning Chain",
                "在亚基尔湖北方一带找连枷，需 10 力气、18 灵巧，重 5。按住重攻击蓄力，带刺的球体会不断旋转。"
                "想自己选收招方式，先按战技发动回旋锁链，等刺球转起来再按轻攻击或重攻击。",
                "Look near Agheel Lake North for Flail. It weighs 5 and takes 10 Strength and "
                "18 Dexterity. Hold a heavy attack to spin the spiked ball while charging. For a "
                "choice of finishes, use Spinning Chain first and follow with light or heavy.",
                ("er:weapon:13010000", "er:skill:125"),
            ),
            Chapter(
                "对手用格挡还是一直举盾", "Parrying and Holding a Guard",
                "普通连枷的攻击不会被格挡战技拨开。对手若一直举盾，仍要考虑怎样消耗他的精力。"
                "想留着回旋锁链，可以带大槌护符，让他挡下攻击时多耗精力。也可以改装踢击，趁他防御时抬脚踢开架势。",
                "The Parry skill cannot deflect a Flail attack. Against a held guard, use Hammer "
                "Talisman to drain more stamina on blocked hits while keeping Spinning Chain. Or "
                "fit Kick and use it while the opponent is guarding to knock them off balance.",
                ("er:skill:302", "er:accessory:2070", "er:gem:50300", "er:skill:503"),
            ),
            Chapter(
                "灵巧 12、18、24 分别能用哪把", "Choosing at 12, 18 or 24 Dexterity",
                "铁块连枷由敌人掉落，需 18 力气、12 灵巧，重 8。普通连枷需 18 灵巧。首领奖励黑夜骑兵连枷重 6，"
                "和普通连枷一样只需 10 力气，但灵巧要 24。三把都自带回旋锁链和出血累积。差一点灵巧可带义手剑士的传说。",
                "Chainlink Flail drops from enemies, weighs 8 and takes 18 Strength and 12 Dexterity. "
                "Flail needs 18 Dexterity. Nightrider Flail is a boss reward weighing 6 and takes "
                "10 Strength and 24 Dexterity. All three have Spinning Chain and blood loss buildup. "
                "Prosthesis-Wearer Heirloom helps with Dexterity.",
                ("er:weapon:13040000", "er:weapon:13000000", "er:accessory:1070"),
            ),
            Chapter(
                "右手甩连枷，左手拿哪面盾", "A Shield That Leaves Spinning Chain Available",
                "左手拿自带无战技的铁圆盾，需 8 力气，重 3。想换黄铜盾则需 16 力气，重 7。"
                "两面盾都能把战技留给右手的连枷。惯用的盾若能换战灰，也可花 600 卢恩买无战技战灰装给盾。",
                "Iron Roundshield weighs 3 and takes 8 Strength. Brass Shield weighs 7 and takes "
                "16 Strength. Both start with No Skill, leaving Spinning Chain available on the right. "
                "For another compatible shield, buy the No Skill Ash for 600 runes and apply it to "
                "the shield.",
                ("er:weapon:30120000", "er:weapon:31130000", "er:skill:10", "er:gem:30900"),
            ),
            Chapter(
                "换成盲击还能选轻重追击吗", "Choosing a Finisher After Wild Strikes",
                "连枷、铁块连枷和黑夜骑兵连枷都能装盲击。在风暴山丘的破屋一带找到这枚战灰后，用砥石小刀在赐福换招。"
                "按住盲击能连续挥动整把连枷，也能接轻攻击或重攻击。每把武器只留一招，装上盲击会替换回旋锁链。",
                "Flail, Chainlink Flail and Nightrider Flail take Wild Strikes. Look near Stormhill "
                "Shack for the Ash and use a Whetstone Knife at a grace. Hold to swing the whole "
                "flail repeatedly and finish with light or heavy. Each weapon has one skill, so "
                "Wild Strikes replaces Spinning Chain.",
                ("er:gem:11000", "er:skill:110", "er:goods:8590", "er:goods:9116"),
            ),
            Chapter(
                "转啊转和唤起风暴怎么接", "Spinning Weapon and Stormcaller",
                "花 1000 卢恩能向魔法师罗杰尔买转啊转，三把能换招的连枷都能装。战技让武器浮在身前高速旋转，碰到敌人会连续打击，可选魔力属性。"
                "想扫到身边的敌人，换成优质属性的唤起风暴，起手后可再按战技追击两次。",
                "Buy Spinning Weapon from Sorcerer Rogier for 1,000 runes. It takes Magic affinity "
                "and spins any of the three customizable flails in front of you, hitting on contact. "
                "For a storm around you, fit the Quality Ash Stormcaller and use the skill up to "
                "twice more.",
                ("er:npc:132500", "er:gem:12000", "er:skill:120", "er:gem:12300", "er:skill:123"),
            ),
            Chapter(
                "想留住出血，再加冻伤或中毒", "Keeping Blood Loss and Adding Frost or Poison",
                "三把连枷用盲击都能选厚重属性。想再加冻伤，用辉石砥石刀选寒冷。想再加中毒，用漆黑砥石刀选毒。"
                "两种质变都保留原有的出血累积。鲜血君王的欢愉要等附近发生出血才会增伤，神皮襁褓则靠连续攻击回血。",
                "Wild Strikes offers Heavy on all three flails. With the same skill, use a Glintstone "
                "Whetblade for Cold or a Black Whetblade for Poison. Both keep blood loss buildup. "
                "Lord of Blood’s Exultation needs nearby blood loss. Godskin Swaddling Cloth heals "
                "on successive attacks.",
                ("er:goods:8973", "er:goods:8974", "er:accessory:2160", "er:accessory:5040"),
            ),
            Chapter(
                "先喷火再横扫，或先引雷再下砸", "Flames into a Sweep or Lightning into a Slam",
                "连枷、铁块连枷和黑夜骑兵连枷都能换炎击或雷击斩。炎击向前放火后，要接重攻击才会跨步横扫并给武器附火。"
                "雷击斩先把雷引到武器上，再往下砸，雷电会暂时留在武器上。两枚战灰分别提供火焰和雷电属性。",
                "All three flails can use Flaming Strike or Lightning Slash. After the burst of fire, "
                "press heavy to sweep forward and coat the weapon in flames. Lightning Slash draws "
                "lightning into the weapon, slams it down and leaves it charged briefly. The Ashes "
                "offer Fire and Lightning respectively.",
                ("er:gem:21400", "er:skill:214", "er:gem:21700", "er:skill:217"),
            ),
            Chapter(
                "蛇连枷先点火，再让蛇头砸地", "Ignite Serpent Flail Before Striking the Ground",
                "蛇连枷需 10 力气、24 灵巧、21 信仰，前两项和黑夜骑兵连枷相同。固定战技「蛇啊，燃烧吧」暂时提高火属性攻击力。"
                "趁火焰还在，用重攻击等能把蛇头砸向地面的招式触发爆炸。想直接强化战技伤害，可选亚历山大的碎片。",
                "Serpent Flail shares Nightrider Flail’s 10 Strength and 24 Dexterity but also needs "
                "21 Faith. Its fixed Flare, O Serpent increases fire damage briefly. Use a heavy or "
                "another ground strike while active to trigger an explosion. Shard of Alexander "
                "boosts skill damage.",
                ("er:weapon:13500000", "er:skill:5500", "er:accessory:1231"),
            ),
            Chapter(
                "家族头连枷追敌，弃子的繁星延迟爆炸", "Homing Spirits or a Delayed Nebula",
                "家族头连枷是贤者的洞窟一带的首领奖励，需 8 力气、18 灵巧、16 智力。发动家族怨魂，轻摇头颅唤出一群追敌的怨魂。"
                "弃子的繁星也需 8 力气，灵巧和智力各需 22。固定战技星云先横扫，留下的黑暗星云稍后才会炸开。",
                "Family Heads is a boss reward around Sage’s Cave and takes 8 Strength, 18 Dexterity "
                "and 16 Intelligence. Familial Rancor calls up pursuing spirits. Bastard’s Stars "
                "takes 8 Strength and 22 each in Dexterity and Intelligence. Its fixed Nebula leaves "
                "a cloud after the sweep that explodes a moment later.",
                ("er:weapon:13020000", "er:skill:1184", "er:weapon:13030000", "er:skill:1047"),
            ),
            Chapter(
                "黑暗弃子的追忆要选连枷还是战灰", "Which Naturalborn Reward Gives the Flail",
                "想要弃子的繁星，准备黑暗弃子的追忆和 10000 卢恩，兑换时选武器。另一项是同价的黑暗波动战灰，"
                "能在身边引发三道波动，再接重攻击横扫。它能装给粉碎巨人槌等特大武器，不能装给连枷。",
                "Spend Remembrance of the Naturalborn and 10,000 runes on the weapon for Bastard’s "
                "Stars. The other reward at the same price is Waves of Darkness. It sends out three "
                "waves and takes a heavy sweep afterward. The Ash fits colossal weapons such as Giant-Crusher "
                "and cannot go on these flails.",
                ("er:goods:2964", "er:gem:50800", "er:skill:508"),
            ),
            Chapter(
                "黄金律法连枷的获取仍待确认", "Golden Order Flail Has No Confirmed Source",
                "黄金律法连枷的因果之怒分两步，先让光环寄宿在身上，再按战技释放。两次发动之间受到的伤害越多，光环的攻击越强。"
                "这把连枷尚无可确认的获取途径，准备装备时可先选前面有获取线索的连枷。",
                "Golden Order Flail’s Causality’s Wrath draws in a ring and releases it on the next "
                "skill input. Damage taken in between strengthens the attack. There is no confirmed "
                "source for this flail here. Plan around a flail with a known source.",
                ("er:weapon:13510000", "er:skill:1201"),
            ),
            Chapter(
                "回旋锁链的三把连枷用普通锻造石", "Regular Stones for the Spinning Chain Trio",
                "连枷、铁块连枷和黑夜骑兵连枷都用锻造石【１】到【８】强化至 +24，最后用古龙岩锻造石升到 +25。"
                "想同时备着回旋锁链和盲击，给其中一把装盲击，另一把保留原有战技即可。",
                "Flail, Chainlink Flail and Nightrider Flail take Smithing Stones [1] through [8] "
                "to +24 and an Ancient Dragon Smithing Stone to +25. Keep one flail with Spinning "
                "Chain and put the Wild Strikes Ash on a second one to alternate between them.",
                _SMITHING_STONES,
            ),
            Chapter(
                "三种固定战技的失色强化", "Somber Stones for Three Fixed Skills",
                "家族头连枷、弃子的繁星和蛇连枷都不能改成回旋锁链。失色锻造石【１】到【９】各升一级，再用古龙岩失色锻造石强化到 +10。",
                "Family Heads, Bastard’s Stars and Serpent Flail cannot switch to Spinning Chain. "
                "Use Somber Smithing Stones [1] through [9] for one level apiece and a Somber "
                "Ancient Dragon Smithing Stone to finish at +10.",
                _SOMBER_STONES,
            ),
        ),
    ),
)
