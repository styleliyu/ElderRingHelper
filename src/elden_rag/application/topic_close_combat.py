"""Close combat choices for greatswords, thrusting swords and charged axe attacks."""

from .topic_collection_model import Chapter, Collection


CLOSE_COMBAT: tuple[Collection, ...] = (
    Collection(
        "greatswords-lions-claw", "大剑与狮子斩", "Greatswords and Lion’s Claw",
        "大剑拿到手就能用狮子斩。想换成更重的巨剑，得先换掉箭步。想翻身劈下后再补一击，选勇猛狮子斩。",
        "The Claymore starts with Lion’s Claw. On the heavier Greatsword, replace Stamp first. "
        "For a second blow after the flip, choose Savage Lion’s Claw.",
        (
            Chapter(
                "大剑自带，巨剑要换战灰", "Native on the Claymore, an Ash on the Greatsword",
                "大剑重 9，需 16 力气、13 灵巧，发动狮子斩就会向前翻身下劈。巨剑重 23，需 31 力气、12 灵巧，原本会箭步（上砍）。想要同样的翻身下劈，可给巨剑装狮子斩战灰。",
                "Claymore weighs 9 and needs 16 Strength and 13 Dexterity. Use its skill for a forward flip "
                "and slam. Greatsword weighs 23 and needs 31 Strength and 12 Dexterity. Replace its Stamp "
                "(Upward Cut) with the Lion’s Claw Ash for the same attack.",
                (
                    "er:weapon:3180000", "er:skill:100", "er:weapon:4000000", "er:skill:106",
                    "er:gem:10000", "er:goods:9129",
                ),
            ),
            Chapter(
                "勇猛狮子斩什么时候追击", "When to Follow Up with Savage Lion’s Claw",
                "大剑和巨剑都能装勇猛狮子斩。第一击落地后看敌人是否还在面前，有空当再按一次战技追加敲击。只够打一击时就停手，把精力留给闪避。绿龟护符或双首龟护符能让精力恢复得更快。",
                "Both swords accept Savage Lion’s Claw. Check the target after landing. If there is time "
                "and the enemy is still in front of you, use the skill again. Otherwise save stamina to "
                "dodge. Green Turtle Talisman or Two-Headed Turtle Talisman speeds recovery.",
                ("er:gem:415000", "er:skill:4150", "er:accessory:1150", "er:accessory:7030"),
            ),
            Chapter(
                "想保留箭步时怎么出招", "The Heavy Follow-Up to Stamp",
                "混种大剑和君王军大剑都要 16 力气、10 灵巧，能改用两种狮子斩。保留箭步时，先发动战技稳住身形，再按重攻击上挑。想横扫周围敌人，可换箭步（回旋斩），同样用重攻击接招。",
                "Bastard Sword and Lordsworn’s Greatsword need 16 Strength and 10 Dexterity and take either "
                "Lion’s Claw. With Stamp, brace first and press heavy to cut upward. Fit Stamp (Sweep) for a "
                "wide follow-up using the same input.",
                ("er:weapon:3000000", "er:weapon:3030000", "er:gem:10600", "er:gem:10700", "er:skill:107"),
            ),
            Chapter(
                "灵巧不够时换哪把大剑", "Greatswords for Lower Dexterity",
                "只有 9 灵巧时，可用需要 17 力气的失乡骑士大剑。10 灵巧能选 18 力气的铁制大剑，12 灵巧能选 16 力气的骑士大剑。三把都能把箭步换成狮子斩或勇猛狮子斩。差一点灵巧也可带义手剑士的传说。",
                "At 9 Dexterity, Banished Knight’s Greatsword needs 17 Strength. At 10, Iron Greatsword "
                "takes 18. At 12, Knight’s Greatsword takes 16. All three can trade Stamp for either claw "
                "skill. Prosthesis-Wearer Heirloom helps with Dexterity.",
                ("er:weapon:3080000", "er:weapon:3020000", "er:weapon:3040000", "er:accessory:1070"),
            ),
            Chapter(
                "能累积出血的两把大剑", "Two Blades with Blood Loss",
                "分岔大剑需 14 力气、16 灵巧，焰形大剑需 15 力气、14 灵巧。两把剑本身就有出血累积，可以直接把箭步换成狮子斩。白面具和鲜血君王的欢愉要等附近实际发生出血才会增伤。",
                "Forked Greatsword needs 14 Strength and 16 Dexterity, Flamberge 15 and 14. Both build "
                "blood loss and can replace Stamp with Lion’s Claw. White Mask and Lord of Blood’s "
                "Exultation reward blood loss occurring nearby.",
                ("er:weapon:3010000", "er:weapon:3050000", "er:protector:680000", "er:accessory:2160"),
            ),
            Chapter(
                "换完狮子斩还能不能远攻", "Keeping a Ranged Attack",
                "大蜥蜴大剑用重攻击射出舌头，换掉箭步仍有这一招。石像鬼大剑靠战技真空斩放出真空刃，改用狮子斩就得放弃它。若更想在远处出手，大剑也能换上真空斩战灰。",
                "Lizard Greatsword fires its forked tongue with a heavy attack, so replacing Stamp leaves "
                "that move intact. Gargoyle’s Greatsword fires a blade with its skill Vacuum Slice, which "
                "Lion’s Claw replaces. Claymore can take the Vacuum Slice Ash too.",
                ("er:weapon:3520000", "er:weapon:3190000", "er:skill:220", "er:gem:22000"),
            ),
            Chapter(
                "火焰骑士大剑的火焰追击", "Fire Knight’s Greatsword and Flame Follow-Ups",
                "火焰骑士大剑需 22 力气、18 灵巧、12 信仰。它能装两种狮子斩，额外附火也有优势。要改用火焰穿刺，突进后按重攻击释放火焰。想先从远处出手，可用蓄力的火焰枪。",
                "Fire Knight’s Greatsword needs 22 Strength, 18 Dexterity and 12 Faith. It takes either claw "
                "skill and benefits from added fire damage. With Flame Skewer, follow the thrust with a "
                "heavy attack for fire. Charge Flame Spear to attack from farther away.",
                (
                    "er:weapon:4520000", "er:gem:414000", "er:skill:4140",
                    "er:gem:417000", "er:skill:4170",
                ),
            ),
            Chapter(
                "王室巨剑和孤牢大剑的固定追击", "Fixed Skills on Royal Greatsword and Greatsword of Solitude",
                "王室巨剑的狼袭也会翻身跃起，落地刺剑后拔剑引发寒气爆炸。孤牢大剑的孤月斩先放光波，再按重攻击向前追击。两把剑的战技都固定，想练狮子斩要另换一把剑。",
                "Wolf’s Assault on Royal Greatsword flips forward, plants the blade and triggers a frost "
                "blast as it comes out. Greatsword of Solitude sends out a wave with Solitary Moon Slash. "
                "Press heavy to pursue. Both skills are fixed.",
                ("er:weapon:4060000", "er:skill:1025", "er:weapon:3550000", "er:skill:5430"),
            ),
            Chapter(
                "厚重属性与战灰复制", "Heavy Affinity and Duplicating an Ash",
                "拿到砥石小刀后可在赐福换招。两枚狮子斩战灰都带厚重属性，偏向力气。想试锋利或优质可用铁制砥石刀。若要让两把原本不会狮子斩的剑同时装上同一招，可带失力战灰找铁匠修古复制。",
                "Use the Whetstone Knife at a grace. Both Ashes offer Heavy for Strength. An Iron Whetblade "
                "adds Keen and Quality. To give the same move to two swords that lack it, bring Lost Ashes "
                "of War to Smithing Master Hewg for a copy.",
                ("er:goods:8590", "er:goods:8970", "er:goods:9136", "er:goods:10070", "er:npc:121300"),
            ),
            Chapter(
                "左手拿盾，右手用狮子斩", "Using Lion’s Claw with a Shield",
                "想举盾等敌人收招再反攻，左手可拿无战技的黄铜盾。它和大剑都需要 16 力气。若惯用的盾能换战灰，可给盾装无战技，把发动战技的机会留给右手。也可以双手共持大剑再出招。",
                "Brass Shield and Claymore both require 16 Strength. The shield starts with No Skill, leaving "
                "Lion’s Claw available on the right. Equip No Skill on a compatible shield for the same "
                "setup, or two-hand the sword before using its skill.",
                ("er:weapon:31130000", "er:skill:10", "er:gem:30900", "er:goods:9140"),
            ),
            Chapter(
                "战技、普通跳劈和破势怎么配", "Skill Damage, Jump Attacks and Stance Breaks",
                "用狮子斩可选亚历山大的碎片增伤，或用卡利亚徽章省专注值。自己跳起再按重攻击时，可选钩爪护符或猛禽黑羽。想保留狮子斩又更容易打破平衡，可把岩刺破露滴调入灵药。",
                "For Lion’s Claw, Shard of Alexander boosts damage and Carian Filigreed Crest saves FP. "
                "For a manual jumping heavy, consider Claw Talisman or Raptor’s Black Feathers. Mix "
                "Stonebarb Cracked Tear into the Physick for stance damage while keeping Lion’s Claw.",
                (
                    "er:accessory:1231", "er:accessory:6020", "er:accessory:2180",
                    "er:protector:930100", "er:goods:11026", "er:goods:250", "er:goods:9104",
                ),
            ),
        ),
    ),
    Collection(
        "thrusting-swords", "刺剑与贯穿", "Thrusting Swords and Impaling Thrust",
        "细剑能举盾出刺，也能用贯穿迎击持盾敌人。想改用连击可换战灰，想让重攻击射出冰刃或施放魔法则要换剑。",
        "Use a Rapier behind a shield or drive Impaling Thrust through an enemy guard. Swap Ashes for "
        "a flurry, or switch swords to fire ice or cast sorceries with a heavy attack.",
        (
            Chapter(
                "先拿细剑试盾刺与贯穿", "Shield Pokes and Impaling Thrust with a Rapier",
                "细剑只需 7 力气、12 灵巧。左手拿盾时，能一边防御一边用右手的细剑刺击。对手也举盾时，改用自带的贯穿，蓄势后向前跨步刺出。要直接用右手战技，可在左手拿无战技的铁圆盾，需 8 力气。",
                "Rapier takes 7 Strength and 12 Dexterity and can poke from behind a shield. Against an "
                "enemy guard, use its native Impaling Thrust to wind up and step in. An Iron Roundshield "
                "requires 8 Strength and starts with No Skill, leaving the right-hand skill available.",
                ("er:weapon:5020000", "er:skill:101", "er:weapon:30120000", "er:skill:10", "er:gem:30900"),
            ),
            Chapter(
                "贯穿和突刺怎么选", "Impaling Thrust or Piercing Fang",
                "刺剑和尊腐骑士剑都需 11 力气、13 灵巧，权贵刺剑只需 9 力气、10 灵巧。三把都自带贯穿。想把向前跨步的破盾招换成对手无法防住的一刺，可装突刺战灰。两枚战灰都能选锋利属性。",
                "Estoc and Cleanrot Knight’s Sword need 11 Strength and 13 Dexterity, Noble’s Estoc 9 "
                "and 10. All start with Impaling Thrust. Replace the stepping guard piercer with Piercing "
                "Fang for an unblockable thrust. Both Ashes offer Keen.",
                (
                    "er:weapon:5000000", "er:weapon:5010000", "er:weapon:5060000",
                    "er:gem:10100", "er:gem:10200", "er:skill:102",
                ),
            ),
            Chapter(
                "趁对手出手刺回去，还是挡住再反击", "Pierce Counters and Guard Counters",
                "趁敌人攻击时用突刺属性打出反击，可带矛护符。等盾挡下来招后立刻按重攻击，打出的是防御反击，可带曲剑护符。若对面一直在挡，想多消耗对方的精力，可选大槌护符。",
                "Spear Talisman rewards piercing counters during an enemy attack. Press heavy just after "
                "blocking for a guard counter, which benefits from Curved Sword Talisman. Hammer Talisman "
                "drains more stamina when the enemy blocks.",
                ("er:accessory:2060", "er:accessory:2200", "er:accessory:2070", "er:goods:9106", "er:goods:9112"),
            ),
            Chapter(
                "罗杰尔刺剑的连击与回血追刺", "Rogier’s Rapier and Blood Tax",
                "罗杰尔刺剑需 8 力气、17 灵巧，自带连击。想换回单次破盾可装贯穿，想连刺时吸取血量可装鲜血征收。普通细剑也能装连击或鲜血征收。能让几刺接连命中时，可配带翼剑徽章或连刺破露滴。",
                "Rogier’s Rapier needs 8 Strength and 17 Dexterity and starts with Repeating Thrust. Fit "
                "Impaling Thrust for a single guard piercer or Blood Tax to steal HP. Rapier takes both "
                "flurries too. Winged Sword Insignia or Thorny Cracked Tear rewards successive hits.",
                (
                    "er:weapon:5030000", "er:skill:109", "er:gem:10900", "er:gem:10800", "er:skill:108",
                    "er:accessory:2080", "er:goods:11013",
                ),
            ),
            Chapter(
                "蚁刺细剑先累积腐败，再追击", "Setting Up a Follow-Up with Antspur Rapier",
                "蚁刺细剑需 10 力气、20 灵巧，本身就能累积猩红腐败。若把贯穿换成双刺毒花，等对手真正陷入腐败或中毒再用战技追击。附近发生这两种异常时，腐败眷属的欢愉和蘑菇王冠能提高攻击力。",
                "Antspur Rapier needs 10 Strength and 20 Dexterity and builds scarlet rot. Replace Impaling "
                "Thrust with The Poison Flower Blooms Twice and wait for rot or poison to take hold before "
                "following up. Kindred of Rot’s Exultation and Mushroom Crown reward either nearby.",
                (
                    "er:weapon:5040000", "er:gem:505000", "er:skill:5050",
                    "er:accessory:2170", "er:protector:2010000",
                ),
            ),
            Chapter(
                "结冰针的冰刃与寒气冻雾", "Frozen Needle or Chilling Mist",
                "结冰针需 11 力气、18 灵巧，能累积冻伤。想远攻按重攻击射出冰刃，想近身破盾用固定的贯穿。若想主动铺开寒雾，可改拿普通刺剑，把贯穿换成寒气冻雾，出手后剑上还会暂时附上寒气。",
                "Frozen Needle takes 11 Strength and 18 Dexterity and builds frostbite. Use a heavy attack "
                "to fire ice or its fixed Impaling Thrust to pierce a guard. For a cloud of frost, equip "
                "Chilling Mist on Estoc. The blade stays cold for a while after the swing.",
                ("er:weapon:5050000", "er:gem:22700", "er:skill:227"),
            ),
            Chapter(
                "卡利亚魔法剑的重攻击能施法", "Casting with Carian Sorcery Sword",
                "卡利亚魔法剑需 10 力气、19 灵巧、16 智力。它保留固定的贯穿，重攻击可以施放辉石魔法。若想在细剑上先射辉石魔砾再按重攻击追刺，应装同名战灰，追刺是战技的后续动作。",
                "Carian Sorcery Sword needs 10 Strength, 19 Dexterity and 16 Intelligence. Impaling Thrust "
                "is fixed and a heavy attack casts glintstone sorceries. For a shot followed by a heavy "
                "thrust on Rapier, use the Glintstone Pebble Ash. The follow-up belongs to the skill.",
                ("er:weapon:2530000", "er:goods:4000", "er:gem:20300", "er:skill:203"),
            ),
            Chapter(
                "从细剑换成大重剑或神皮缝针", "Moving Up to Great Épée or Godskin Stitcher",
                "大重剑需 15 力气、16 灵巧，能举盾出刺。神皮缝针需 14 力气、17 灵巧。两把重刺剑都能把贯穿换成狩猎巨人，先压低身体再向上挑。若想追着敌人旋身连刺，可换重力旋刺，发动后再按一次追击。",
                "Great Épée needs 15 Strength and 16 Dexterity and can poke behind a shield. Godskin Stitcher "
                "needs 14 and 17. Trade Impaling Thrust on either for Giant Hunt’s rising stab or Spinning "
                "Gravity Thrust. Repeat the latter for a second charge.",
                (
                    "er:weapon:6020000", "er:weapon:6010000", "er:gem:11600", "er:skill:116",
                    "er:gem:400000", "er:skill:4000",
                ),
            ),
            Chapter(
                "昆兰的大剑和剑型长矛", "Queelign’s Greatsword and Sword Lance",
                "想用重刺剑出火，昆兰的大剑要 14 力气、18 灵巧、12 信仰，剑型长矛要 21 力气、11 灵巧。两把都能装火焰穿刺或火焰枪。前者突进后按重攻击补火，后者蓄力能让火焰飞得更远。",
                "Queelign’s Greatsword takes 14 Strength, 18 Dexterity and 12 Faith. Sword Lance takes "
                "21 Strength and 11 Dexterity. Both accept Flame Skewer for a burst of fire on a heavy "
                "follow-up or Flame Spear for a longer shot when charged.",
                (
                    "er:weapon:6500000", "er:weapon:3500000", "er:gem:414000", "er:skill:4140",
                    "er:gem:417000", "er:skill:4170",
                ),
            ),
            Chapter(
                "鲜血旋流后撤，龙王岩剑向前飞", "Retreating with Bloody Helice or Flying In with Dragon King’s Cragblade",
                "鲜血旋流需 16 力气、19 灵巧、17 感应，能累积出血。王朝剑技先后撤，接重攻击向前突刺，再接重攻击横扫。龙王岩剑需 18 力气、37 灵巧，雷云化身能飞向敌人，按住战技能飞得更远。两把剑都不能改成贯穿。",
                "Bloody Helice requires 16 Strength, 19 Dexterity and 17 Arcane and builds blood loss. Dynast’s Finesse retreats. Press "
                "heavy to thrust, then heavy again to sweep. Dragon King’s Cragblade needs 18 Strength and 37 Dexterity. "
                "Hold Thundercloud Form to fly farther. Neither sword accepts Impaling Thrust.",
                (
                    "er:weapon:6000000", "er:skill:1171", "er:weapon:6040000", "er:skill:1026",
                ),
            ),
            Chapter(
                "想用刺剑弹反时", "Parrying with a Thrusting Sword",
                "细剑、刺剑和罗杰尔刺剑都能改装格挡，用来拨开近战来招。大重剑和神皮缝针不能装这枚战灰，想兼顾弹反可另备小圆盾。拨开攻击后，若敌人失去平衡，可上前打致命一击。",
                "Rapier, Estoc and Rogier’s Rapier take the Parry Ash. Great Épée and Godskin Stitcher "
                "do not. Carry a Buckler for Buckler Parry with either heavy sword. When the enemy loses "
                "balance, move in for a critical hit.",
                ("er:gem:30200", "er:skill:302", "er:weapon:30000000", "er:skill:303", "er:goods:9104"),
            ),
            Chapter(
                "保留贯穿，改选血或寒冷属性", "Keeping Impaling Thrust with Blood or Cold",
                "给罗杰尔刺剑在赐福装贯穿，需要砥石小刀。要同时改成血属性可用漆黑砥石刀，想改寒冷则用辉石砥石刀。若要两把剑同时用同一枚战灰，可带失力战灰找修古复制。",
                "Fit Impaling Thrust on Rogier’s Rapier at a grace with the Whetstone Knife. Use the Black "
                "Whetblade for Blood or the Glintstone Whetblade for Cold. To use one Ash on two swords "
                "at once, have Hewg duplicate it with Lost Ashes of War.",
                ("er:goods:8590", "er:goods:8974", "er:goods:8973", "er:goods:10070", "er:npc:121300"),
            ),
        ),
    ),
    Collection(
        "charged-axes", "战斧与蓄力重击", "Axes and Charged Heavy Attacks",
        "战斧起步，巨斧蓄力，斗士大斧用忍耐等出手机会。想让下一斧更重、打破平衡或接上处决，各有不同的战灰和护符。",
        "Start with a Battle Axe, charge a Greataxe or brace with Endure on a Duelist Greataxe. "
        "Choose an Ash or talisman for the next blow, a stance break or a critical hit.",
        (
            Chapter(
                "先用战斧分清蓄力和盲击", "Charged Heavies and Wild Strikes",
                "战斧重 4.5，需 12 力气、8 灵巧。等敌人收招时按住重攻击蓄力，松开后挥出一斧。想接连挥砍则按住自带的盲击，最后接轻攻击或重攻击收尾。铁柴刀也自带盲击，需 15 力气、7 灵巧。",
                "Battle Axe weighs 4.5 and takes 12 Strength and 8 Dexterity. Hold heavy during an opening "
                "and release for one charged blow. For a flurry, hold Wild Strikes and finish with a light "
                "or heavy attack. Iron Cleaver also starts with this skill at 15 Strength and 7 Dexterity.",
                ("er:weapon:14000000", "er:skill:110", "er:weapon:14040000", "er:gem:11000"),
            ),
            Chapter(
                "从梅瑟莫士兵斧换到巨斧", "From Messmer Soldier’s Axe to Greataxe",
                "梅瑟莫士兵斧重 5.5，需 14 力气、10 灵巧。巨斧重 13，需 30 力气、8 灵巧。两把都擅长蓄力重击。换巨斧时，力气不足可用碎星的传说或力气瘤结晶露滴，穿上重甲后负重吃紧可换大壶众武护符。",
                "Messmer Soldier’s Axe weighs 5.5 and needs 14 Strength and 10 Dexterity. Greataxe weighs "
                "13 and takes 30 and 8. Both excel at charged attacks. Starscourge Heirloom or Strength-knot "
                "Crystal Tear helps with Strength, and Great-Jar’s Arsenal raises maximum equip load.",
                (
                    "er:weapon:14520000", "er:weapon:15000000", "er:accessory:1060",
                    "er:goods:11021", "er:accessory:1032",
                ),
            ),
            Chapter(
                "蓄力增伤和打破平衡选哪种露滴", "Spiked or Stonebarb Cracked Tear",
                "斧护符和大刺破露滴强化蓄力攻击。若目标是让敌人失去平衡，灵药里可放岩刺破露滴。两种露滴能各占一格。换成按住战技蓄力的招式时，另看葛孚雷的肖像。",
                "Axe Talisman and Spiked Cracked Tear boost charged attacks. Use Stonebarb Cracked Tear "
                "to break stance. The two tears can fill the two Physick slots. For skills that charge "
                "by holding the skill button, look to Godfrey Icon.",
                (
                    "er:accessory:2130", "er:goods:11014", "er:goods:11026", "er:goods:250",
                    "er:goods:9115", "er:accessory:3090",
                ),
            ),
            Chapter(
                "下一斧用决心，多次命中用岩石剑", "One Blow with Determination or Several with Cragblade",
                "战斧和巨斧都能装决心或侍王骑士的决心，后者强化下一击的幅度更大。想把增伤留给蓄力重击，就别先补一记轻攻击。若准备连续出手，换成岩石剑能提高攻击力，也更容易打破平衡。",
                "Battle Axe and Greataxe take Determination or the stronger Royal Knight’s Resolve. Save "
                "the next hit for your charged heavy by skipping the light opener. For several attacks, "
                "Cragblade improves attack power and helps break stance.",
                (
                    "er:gem:60000", "er:skill:600", "er:gem:60100", "er:skill:601",
                    "er:gem:60700", "er:skill:607",
                ),
            ),
            Chapter(
                "斗士大斧何时发动忍耐", "Timing Endure on Duelist Greataxe",
                "斗士大斧重 20，需 30 力气、10 灵巧。自带的忍耐只短暂提高强韧度并减轻伤害，等敌人将要出手再用。想继续拿轻一些的战斧或巨斧，也能换忍耐战灰。要直接提高强韧度可选大山羊护符。",
                "Duelist Greataxe weighs 20 and takes 30 Strength and 10 Dexterity. Its Endure briefly "
                "raises poise and reduces damage, so time it close to the incoming hit. Battle Axe and "
                "Greataxe can take the same Ash. Bull-Goat’s Talisman adds poise.",
                ("er:weapon:23040000", "er:skill:700", "er:gem:70000", "er:accessory:1210"),
            ),
            Chapter(
                "重攻击突然变成突进或连击", "When a Heavy Becomes a Rush or a Combo",
                "梅瑟莫士兵斧发动战吼后，重攻击会向前突进。巨斧发动野蛮咆哮后，重攻击会变成连击。想先熟悉原本的蓄力动作，可等咆哮效果结束再试。这两把斧头也能用战灰互换这两招。",
                "War Cry turns the heavy attack of Messmer Soldier’s Axe into a rush. Barbaric Roar gives "
                "Greataxe a heavy combo. Let the effect expire to try the original charged attack. The two "
                "axes can trade these moves with Ashes of War.",
                ("er:skill:651", "er:gem:65100", "er:skill:650", "er:gem:65000"),
            ),
            Chapter(
                "高地斧与葛孚雷的王斧", "Highland Axe or Axe of Godfrey",
                "高地斧能强化咆哮，需 12 力气、9 灵巧，自带战吼。想让重攻击变成前踏斩击，拿荷莱·露的追忆换葛孚雷的王斧，需 42 力气、14 灵巧。它的王者嘶吼固定，踏地的冲击波能穿过防御。",
                "Highland Axe boosts roars, takes 12 Strength and 9 Dexterity and starts with War Cry. "
                "Trade the Remembrance of Hoarah Loux for Axe of Godfrey at 42 Strength and 14 Dexterity. "
                "Its fixed Regal Roar sends out an unblockable shockwave and changes heavies to stepping cuts.",
                ("er:weapon:14100000", "er:weapon:23050000", "er:goods:2957", "er:skill:1031"),
            ),
            Chapter(
                "举盾的敌人和正在出招的敌人", "Attacking a Block or Interrupting a Swing",
                "锈蚀船锚需 26 力气、9 灵巧，锚爪能打出突刺属性。趁敌人挥动兵器时用突刺属性反击，选矛护符。若对手一直举盾，想让他挡下攻击时多耗精力，改用大槌护符。",
                "Rusted Anchor takes 26 Strength and 9 Dexterity and deals piercing damage. Spear Talisman "
                "boosts piercing counters against an attacking enemy. If the target keeps blocking, Hammer "
                "Talisman increases the stamina cost of those blocks.",
                ("er:weapon:15060000", "er:accessory:2060", "er:accessory:2070"),
            ),
            Chapter(
                "腐败大斧和双刺毒花的时机", "Timing The Poison Flower Blooms Twice",
                "腐败大斧和斗士大斧同样重 20，也要 30 力气、10 灵巧。腐败大斧能累积猩红腐败，若把忍耐换成双刺毒花，先用斧头打到敌人陷入腐败再追击。对手已中毒时也能用这招追击。",
                "Rotten Greataxe matches Duelist Greataxe at 20 weight, 30 Strength and 10 Dexterity. It "
                "builds scarlet rot. If you replace Endure with The Poison Flower Blooms Twice, wait for "
                "rot to take hold before using the skill. Poison also enables the follow-up.",
                ("er:weapon:23150000", "er:gem:505000", "er:skill:5050"),
            ),
            Chapter(
                "两把肢解菜刀怎样回血", "Two Cleavers That Restore HP",
                "肢解菜刀和波尼肢解菜刀都需 16 力气、20 灵巧，命中能恢复少量血量。普通款能把野蛮咆哮换成盲击，方便连续命中。波尼款保留专用战技磨刀，能提高恢复量。",
                "Butchering Knife and Bonny Butchering Knife need 16 Strength and 20 Dexterity and return "
                "a little HP on hit. Replace Barbaric Roar on the first with Wild Strikes for repeated "
                "hits. The Bonny version keeps Hone Blade, which improves healing.",
                ("er:weapon:15120000", "er:weapon:15510000", "er:skill:5520"),
            ),
            Chapter(
                "重击破势后用斩身大柴刀处决", "Following a Stance Break with Executioner’s Greataxe",
                "斩身大柴刀需要 34 力气、8 灵巧，擅长致命一击。敌人被蓄力重击打得失去平衡时，抓住空当上前处决。短剑护符加强处决本身，介错刀则在处决后提高攻击力。",
                "Executioner’s Greataxe needs 34 Strength and 8 Dexterity and excels at critical hits. "
                "Move in for one after a charged heavy breaks stance. Dagger Talisman boosts the critical "
                "hit itself. Blade of Mercy raises attack power afterward.",
                ("er:weapon:15080000", "er:goods:9104", "er:accessory:2090", "er:accessory:8230"),
            ),
            Chapter(
                "双手共持和两轮攻击之间的回气", "Two-Handing and Recovering Between Swings",
                "双手共持挥斧时可带双手剑护符强化武器攻击。打完一轮总要等精力恢复，可选双首龟护符或涌绿结晶露滴。愿意换掉当前战技时，战斧和巨斧都能装夸耀咆哮，同时强化攻防和精力恢复。",
                "Two-Handed Sword Talisman boosts weapon attacks while two-handing an axe. For quicker "
                "stamina recovery, try Two-Headed Turtle Talisman or Greenburst Crystal Tear. Battle Axe "
                "and Greataxe can also use Braggart’s Roar for attack, defense and stamina recovery.",
                (
                    "er:accessory:8040", "er:goods:9140", "er:accessory:7030", "er:goods:11010",
                    "er:gem:65400", "er:skill:654",
                ),
            ),
            Chapter(
                "保留盲击，换成厚重属性", "Keeping Wild Strikes with Heavy Affinity",
                "想在战斧上保留盲击又偏重力气，可带砥石小刀在赐福装盲击战灰，选它自带的厚重属性。拿到铁制砥石刀后还能选锋利或优质。若想同时给巨斧也装这枚战灰，可带失力战灰找修古复制。",
                "Fit the Wild Strikes Ash at a grace with the Whetstone Knife and choose Heavy to favor "
                "Strength on Battle Axe. Iron Whetblade adds Keen and Quality. Bring Lost Ashes of War to "
                "Hewg if you want a second copy on Greataxe.",
                ("er:goods:8590", "er:goods:8970", "er:goods:9116", "er:goods:10070", "er:npc:121300"),
            ),
        ),
    ),
)
