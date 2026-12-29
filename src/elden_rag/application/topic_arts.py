"""Reading paths through weapon skills and the moves that follow them."""

from .topic_collection_model import Chapter, Collection


ARTS: tuple[Collection, ...] = (
    Collection(
        "storm-skills", "风暴战技", "Storm Skills",
        "风暴刃能隔空连发，风暴袭击能向前跃刺，被围时可用风暴足解围。",
        "Storm Blade sends out repeated gusts. Storm Stomp stirs the wind at your feet. Compare their reach with "
        "unique weapon skills and spells, then choose gear that strengthens storms.",
        (
            Chapter(
                "史东薇尔的进攻战技", "Stormveil’s Offensive Skills",
                "风暴刃能向前连续放出风刃。风暴袭击会跃向敌人，落下突刺后再卷起风暴。敌人围上来时，风暴足踏地就能出招。要多扫几圈，选唤起风暴，起手后再次发动，最多能追击两次。",
                "Storm Blade sends the wind ahead. Storm Assault carries you into a plunging thrust. At close "
                "quarters, stamp once for Storm Stomp or use Stormcaller for up to two follow-up swings.",
                ("er:skill:210", "er:skill:122", "er:skill:502", "er:skill:123", "er:place:10000"),
            ),
            Chapter(
                "近战战灰与适用武器", "Melee Ashes and Weapon Choices",
                "风暴刃适用于剑类，排除特大型武器和双头剑。风暴袭击能装在可突刺的长柄武器、重刺剑和双头剑上。唤起风暴适合能斩击的剑、斧、槌和长柄武器，排除小型与特大型武器。"
                "风暴足战灰可在宁姆格福的关卡前方一带寻找。",
                "Storm Blade suits swords except colossal weapons and twinblades. Storm Assault fits thrusting "
                "polearms, heavy thrusting swords and twinblades. Stormcaller fits slashing swords, axes, hammers "
                "and polearms, excluding small and colossal weapons. Look around Gatefront in Limgrave for Storm "
                "Stomp.",
                ("er:gem:21000", "er:gem:12200", "er:gem:12300", "er:gem:50200", "er:place:610009"),
            ),
            Chapter(
                "从风暴刃换到风暴袭击", "Switching from Storm Blade to Storm Assault",
                "风暴刃战灰有商店出售，风暴袭击和唤起风暴可拾取。长剑能把准备架式换成风暴刃或唤起风暴。想在同一把武器上试远射和跃刺，可拿大重剑，把贯穿换成风暴刃或风暴袭击。每次只能保留一招。",
                "Storm Blade is sold as an Ash. Storm Assault and Stormcaller are pickups. Longsword can "
                "trade Square Off for Storm Blade or Stormcaller. To try a ranged gust and a leaping thrust "
                "on the same weapon, replace Impaling Thrust on Great Épée with Storm Blade or Storm Assault, "
                "one at a time.",
                ("er:weapon:2000000", "er:skill:115", "er:weapon:6020000", "er:skill:101"),
            ),
            Chapter(
                "双头剑和巨剑能用哪些风暴招式", "Storm Skills on Twinblade and Greatsword",
                "双头剑能把回旋斩换成风暴袭击、唤起风暴或风暴足，不能装风暴刃。想用更重的巨剑，这四枚战灰里可选风暴足。风暴鹰斧用自己的雷电风暴，不能照这两把剑的方式换招。",
                "Twinblade can trade Spinning Slash for Storm Assault, Stormcaller or Storm Stomp. It "
                "cannot take Storm Blade. Of these four Ashes, Greatsword takes Storm Stomp alone. "
                "Stormhawk Axe keeps its own Thunderstorm.",
                ("er:weapon:10000000", "er:skill:103", "er:weapon:4000000"),
            ),
            Chapter(
                "盾牌战灰与格挡", "Shield Ashes and Parries",
                "风暴障壁能装在小盾和中盾上。与普通格挡相比，它还能借挥盾时卷起的风拨偏来箭。",
                "Storm Wall fits small and medium shields. It can parry up close and adds an answer to incoming "
                "arrows by sweeping them aside.",
                ("er:gem:30600", "er:skill:306", "er:gem:30200", "er:skill:302"),
            ),
            Chapter(
                "装上风暴障壁后，右手战技怎么用", "Using a Right-Hand Skill with Storm Wall Equipped",
                "铁圆盾和黄铜盾本来都是无战技。左手盾改装风暴障壁后，想临时改用右手风暴刃，可双手共持右手武器。若要一直持盾放风刃，就把盾换回无战技。黄金狮子盾的咆哮冲击固定，不能改装风暴障壁。",
                "Iron Roundshield and Brass Shield start with No Skill. After fitting Storm Wall, two-hand "
                "your right weapon to use Storm Blade. Restore No Skill to use the blade with the shield "
                "out. Golden Lion Shield has a fixed Roaring Bash and cannot take Storm Wall.",
                (
                    "er:weapon:30120000", "er:weapon:31130000", "er:skill:10", "er:gem:30900",
                    "er:goods:9140", "er:weapon:31530000", "er:skill:5480",
                ),
            ),
            Chapter(
                "风暴战灰的属性与复制", "Affinities and Duplicating Ashes",
                "风暴刃、风暴袭击、唤起风暴和风暴足都能赋予优质属性，风暴障壁不附加属性。拿到砥石小刀后能在赐福换战灰，要在两件兵器上保留同一招，可找铁匠修古用失力战灰复制。",
                "Storm Blade, Storm Assault, Stormcaller and Storm Stomp offer Quality. Storm Wall adds no "
                "affinity. Use the Whetstone Knife at a site of grace to change skills, or take Lost Ashes of War "
                "to Smithing Master Hewg to duplicate an Ash.",
                ("er:goods:8590", "er:goods:9116", "er:goods:9136", "er:goods:10070", "er:npc:121300"),
            ),
            Chapter(
                "雷电风暴与风暴踢击", "Thunderstorm and Storm Kick",
                "风暴鹰斧需 19 力气、15 灵巧，雷电风暴能接两次旋身追击，风停后斧刃仍短暂带雷。老将的义足套在拳上，风暴踢击后接重攻击，才会带雷跃起。",
                "The Stormhawk Axe needs 19 Strength and 15 Dexterity. Thunderstorm allows two spinning follow-ups "
                "and leaves lightning on the edge. The Veteran's Prosthesis fits over a fist. Follow Storm Kick "
                "with a heavy attack for a lightning-charged leap.",
                ("er:weapon:14140000", "er:skill:1186", "er:weapon:21120000", "er:skill:1190"),
            ),
            Chapter(
                "萨米尔弯刀与角战士大曲剑", "Curved Swords of Zamor and the Horned Warriors",
                "萨米尔弯刀插地，在身边卷起冰风暴。角战士大曲剑的角降临之风暴能横扫后再追击两次，名字相近的角战士曲剑则用角降临从地面刺出角刺。",
                "The Zamor Curved Sword raises an ice storm around you. The Horned Warrior's Greatsword sweeps "
                "with a storm and allows two follow-ups. The smaller Horned Warrior's Sword calls up spikes from "
                "the ground instead.",
                (
                    "er:weapon:8050000", "er:skill:1168", "er:weapon:8520000",
                    "er:skill:5540", "er:weapon:7530000", "er:skill:5530",
                ),
            ),
            Chapter(
                "强化风暴的护符与头具", "Storm Talisman and Headgear",
                "狂怒神兽直接强化风暴。神兽头部和神兽头盔还提高力气与灵巧，代价是理智度降低，露滴圣杯瓶的恢复量也会减少。",
                "Enraged Divine Beast strengthens storms. The Divine Beast Head and Divine Beast Helm also raise "
                "Strength and Dexterity at the cost of Focus and less healing from the Flask of Crimson Tears.",
                ("er:accessory:8180", "er:protector:5290000", "er:protector:5252000"),
            ),
            Chapter(
                "舞狮追忆与冻霜踏地", "Dancing Lion Remembrance and Frost Stomps",
                "舞狮的追忆可以换狂怒神兽，也能换神兽冻霜踏地战灰。冻壳斧自带的是冻霜踏地，神兽这一招则能蓄力，向前铺开更大范围的冻霜。",
                "Trade the Remembrance of the Dancing Lion for Enraged Divine Beast or the Divine Beast Frost "
                "Stomp Ash of War. The Icerind Hatchet comes with Hoarfrost Stomp. Charge the beast’s version to "
                "spread frost farther ahead.",
                (
                    "er:goods:2002905", "er:npc:905210000", "er:gem:416000", "er:skill:4160",
                    "er:weapon:14080000", "er:skill:501", "er:gem:50100",
                ),
            ),
            Chapter(
                "魔法萨米尔冰风暴", "Zamor Ice Storm Sorcery",
                "在巨人山顶的萨米尔废墟一带可以找同名魔法。它需要 36 智力、消耗 17 专注值，蓄力可提高威力。魔法师球护符与魔法师块护符都用于增强魔法。",
                "Look near Zamor Ruins in the Mountaintops for the sorcery. It requires 36 Intelligence, costs 17 "
                "FP and can be charged for more power. The two Graven talismans boost sorceries.",
                ("er:goods:4410", "er:place:650001", "er:accessory:3000", "er:accessory:3001"),
            ),
            Chapter(
                "祷告神兽龙卷风", "Divine Beast Tornado Incantation",
                "神兽龙卷风需要 28 信仰、消耗 24 专注值，旋身后向前放出龙卷风，能蓄力增强。两种立誓布都强化祷告，兼修萨米尔冰风暴可看能施展魔法和祷告的无上远方杖。",
                "Divine Beast Tornado requires 28 Faith and costs 24 FP. Spin to launch a tornado ahead or charge "
                "it for more power. The Canvas talismans boost incantations. The Staff of the Great Beyond casts "
                "both incantations and sorceries.",
                ("er:goods:2007730", "er:accessory:3040", "er:accessory:3050", "er:weapon:33510000"),
            ),
            Chapter(
                "冰风暴和龙卷风要拿什么施放", "Choosing a Catalyst for Ice Storm or Tornado",
                "只用萨米尔冰风暴可拿观星杖，只用神兽龙卷风可拿指头圣印记。无上远方杖要 7 力气、25 智力、25 信仰。要用同一根杖施放这两招，还得把智力补到 36、信仰补到 28。差一点可分别用观星少女的传说和双指的传说。",
                "Use Astrologer’s Staff for Zamor Ice Storm or Finger Seal for Divine Beast Tornado. "
                "Staff of the Great Beyond takes 7 Strength, 25 Intelligence and 25 Faith. To cast both "
                "spells with it, reach 36 Intelligence and 28 Faith. Stargazer Heirloom and Two Fingers "
                "Heirloom help with those attributes.",
                ("er:weapon:33130000", "er:weapon:34000000", "er:accessory:1080", "er:accessory:1090"),
            ),
            Chapter(
                "风暴羽毛兽骨箭的配方", "Crafting Stormwing Bone Arrows",
                "在史东薇尔城的升降机旁房间附近找流浪战士的制作笔记【１０】。备好工具皮袋，用 3 份细小兽骨和 1 根风暴鹰羽毛，一次能做 10 支箭。",
                "Look near the Liftside Chamber in Stormveil Castle for Nomadic Warrior's Cookbook [10]. With a "
                "Crafting Kit, 3 Thin Beast Bones and 1 Stormhawk Feather make 10 arrows.",
                (
                    "er:weapon:50190000", "er:goods:9303", "er:goods:15340",
                    "er:goods:15430", "er:goods:8500", "er:place:100006",
                ),
            ),
            Chapter(
                "会用风暴的灵魂与战鹰", "Storm Wielders and Warhawks",
                "涅斐丽·露的傀儡能用双斧施展雷电风暴，风暴鹰汀涅则以鸣叫鼓舞同伴。战鹰的骨灰能召来装着薄刀的鹰，风暴鹰古王却不会回应召唤。",
                "The Nepheli Loux Puppet wields Thunderstorm with two axes. Stormhawk Deenh rallies allies with a "
                "cry. Warhawk Ashes summon a bird with blades for talons, while the Stormhawk King refuses all "
                "summons.",
                ("er:goods:259000", "er:goods:238000", "er:goods:237000", "er:goods:8194"),
            ),
            Chapter(
                "风暴王的双翼与角战士", "The Storm King's Wings and the Horned Warrior",
                "奥雷格与英格威尔都曾是风暴王的双翼，如今分作两份骨灰。想看用大曲剑施展角降临的灵魂，可读角战士的骨灰。",
                "Oleg and Engvall were each known as one of the Storm King's wings. Each has his own spirit ashes. "
                "For a spirit that channels horns through a curved greatsword, see the Horned Warrior Ashes.",
                ("er:goods:201000", "er:goods:202000", "er:goods:2214000"),
            ),
            Chapter(
                "战技威力与专注值消耗", "Skill Damage and FP Costs",
                "战士壶碎片和亚历山大的碎片能加强战技攻击，卡利亚徽章能减少发动战技消耗的专注值。战灰粪金龟也能省下专注值，但会增加所受伤害。葛孚雷的肖像用于蓄力施放的魔法、祷告与战技。",
                "Warrior Jar Shard and Shard of Alexander boost skill attacks. Carian Filigreed Crest cuts skill "
                "FP costs. The Ash-of-War Scarab saves FP but increases damage taken. Godfrey Icon rewards "
                "charging spells and skills.",
                (
                    "er:accessory:1230", "er:accessory:1231", "er:accessory:6020",
                    "er:protector:1900000", "er:accessory:3090",
                ),
            ),
            Chapter(
                "漩涡与风暴的区别", "Vortices and Storms",
                "志留亚的树矛蓄力后能把风流漩涡射出去，神皮剥制剑旋转时卷起的是黑焰。仅凭旋转动作或招式译名，不能断定风暴装备也能强化它们。",
                "Siluria’s Tree can launch a vortex of wind when charged. The Godskin Peeler spins up black flame. "
                "A spinning animation or a name like Black Flame Tornado alone does not establish a storm bonus.",
                ("er:weapon:17020000", "er:skill:1009", "er:weapon:10010000", "er:skill:221", "er:gem:22100"),
            ),
        ),
    ),
    Collection(
        "roars-and-cries", "咆哮战技与重攻击", "Roar Skills and Heavy Attacks",
        "战吼让重攻击向前突进，野蛮咆哮把重攻击变成连击。",
        "War Cry turns heavy attacks into charges. Barbaric Roar turns them into combos. Compare their Ashes of "
        "War and weapons, then explore roar gear and beast incantations.",
        (
            Chapter(
                "改变重攻击的战灰", "Ashes That Change Heavy Attacks",
                "战吼和野蛮咆哮都能提升攻击力。效果持续时，前者让重攻击带人冲向对手，后者让一记重攻击打出连招。战吼战灰可在商店购买，野蛮咆哮战灰可拾取，两者都能赋予厚重属性。",
                "War Cry and Barbaric Roar both raise attack power. While active, one sends you charging with a "
                "heavy attack and the other starts a flurry. War Cry is sold and Barbaric Roar is a pickup. "
                "Both Ashes offer the Heavy affinity.",
                ("er:gem:65100", "er:skill:651", "er:gem:65000", "er:skill:650"),
            ),
            Chapter(
                "咆哮战灰的武器限制", "Which Weapons Take Roar Ashes",
                "战吼、野蛮咆哮与夸耀咆哮都不能装在软鞭上。山妖咆哮则挑大型或特大型的剑、斧、槌。持砥石小刀可在赐福替换战技，想让两件武器保留同一招，可找修古复制战灰。",
                "War Cry, Barbaric Roar and Braggart's Roar do not fit whips. Troll's Roar calls for large or "
                "colossal swords, axes or hammers. Change an Ash at a site of grace with the Whetstone Knife or "
                "have Hewg duplicate it for another weapon.",
                ("er:goods:8590", "er:goods:9116", "er:goods:10070", "er:npc:121300"),
            ),
            Chapter(
                "短剑和匕首的咆哮选择", "Roars on a Short Sword or Dagger",
                "名为「短剑」的直剑原本会踢击，能换战吼、野蛮咆哮或夸耀咆哮。匕首和软鞭不能装这三招，但都能改用野兽咆哮隔空攻击，或用悲恸惨叫震慑近处的敌人。",
                "The Short Sword is a straight sword. Trade Kick for War Cry, Barbaric Roar or Braggart’s "
                "Roar. Dagger and Whip cannot use these three, but either can use Beast’s Roar at range "
                "or Shriek of Sorrow up close.",
                ("er:weapon:2010000", "er:skill:503", "er:weapon:1000000", "er:weapon:20000000"),
            ),
            Chapter(
                "同一把大剑，三种重攻击", "Three Heavy Follow-Ups on a Claymore",
                "大剑能把狮子斩换成战吼、野蛮咆哮或山妖咆哮。前两招发动后，效果持续期间的重攻击分别是突进和连击。山妖咆哮要在震开敌人后接重攻击，才会向下砸。普通长剑也能换前两招，不能装山妖咆哮。",
                "Replace Lion’s Claw on Claymore with War Cry for rushing heavies or Barbaric Roar for "
                "combos while the buff lasts. With Troll’s Roar, press heavy after the shockwave for a "
                "slam. Longsword takes the first two but cannot use Troll’s Roar.",
                ("er:weapon:3180000", "er:skill:100", "er:weapon:2000000"),
            ),
            Chapter(
                "自带战吼的斧与大斧", "Axes and Greataxes with War Cry",
                "城墙塔附近的高地斧只需 12 力气、9 灵巧，还能强化咆哮。梅瑟莫士兵斧擅长蓄力攻击，斩身大柴刀擅长致命一击。两把石像鬼大斧里，黑斧带圣属性且战技固定。",
                "The Highland Axe near Rampart Tower requires 12 Strength and 9 Dexterity and boosts roars. The "
                "Messmer Soldier's Axe favors charged attacks and the Executioner's Greataxe favors critical hits. "
                "Of the two Gargoyle axes, the Black Axe deals holy damage and has a fixed skill.",
                (
                    "er:weapon:14100000", "er:place:100005", "er:weapon:14520000",
                    "er:weapon:15010000", "er:weapon:15030000",
                    "er:weapon:15050000", "er:weapon:15080000", "er:weapon:15130000", "er:weapon:15140000",
                ),
            ),
            Chapter(
                "自带野蛮咆哮的锤与大槌", "Hammers and Great Hammers with Barbaric Roar",
                "棍棒只需 10 力气，砌石槌则需 31。要积累出血可以看兽牙棒，想在打倒敌人时回血看大角槌，庆典大头盖骨命中后还能拿到少量卢恩。",
                "The Club needs just 10 Strength, the Brick Hammer 31. The Spiked Club builds blood loss, the "
                "Greathorn Hammer restores HP on a kill, and the Celebrant's Skull earns a few runes on hit.",
                (
                    "er:weapon:11010000", "er:weapon:11030000", "er:weapon:11070000", "er:weapon:12000000",
                    "er:weapon:12080000", "er:weapon:12190000", "er:weapon:12010000", "er:weapon:12130000",
                ),
            ),
            Chapter(
                "自带野蛮咆哮的大斧与矛", "Greataxes and Spears with Barbaric Roar",
                "巨斧需要 30 力气，锈蚀船锚需要 26，锚爪打出突刺伤害。肢解菜刀命中能回血，庆典肋骨钉耙命中给卢恩，血怪叉矛能引发出血。",
                "The Greataxe needs 30 Strength and the Rusted Anchor 26. The anchor deals pierce damage. On hit, "
                "the Butchering Knife restores HP and the Celebrant's Rib-Rake earns runes. Bloodfiend's Fork "
                "builds blood loss.",
                (
                    "er:weapon:15000000", "er:weapon:15060000", "er:weapon:15120000",
                    "er:weapon:16060000", "er:weapon:16540000",
                ),
            ),
            Chapter(
                "夸耀咆哮与斗技锤", "Braggart's Roar and Battle Hammers",
                "夸耀咆哮兼顾攻击、防御和精力恢复。两把斗技锤都需要 26 力气和 8 灵巧，腐败斗技锤在未强化、未质变时还有 65 点猩红腐败累积。",
                "Braggart's Roar raises attack, defense and stamina recovery. Both Battle Hammers require 26 "
                "Strength and 8 Dexterity. The unmodified Rotten Battle Hammer starts with 65 scarlet rot buildup.",
                ("er:weapon:12020000", "er:weapon:12210000", "er:skill:654", "er:gem:65400"),
            ),
            Chapter(
                "山妖咆哮的重击追击", "Troll's Roar and Its Follow-Up",
                "山妖咆哮先用冲击波震开身边的敌人，再接重攻击向下猛砸。旧亚坛坑道的山妖大槌和山妖骑士剑都固定这招，山妖黄金剑则能更换战技。",
                "Troll's Roar sends nearby foes flying. Follow with a heavy attack to slam down. The Troll's "
                "Hammer in Old Altus Tunnel and the Troll Knight's Sword have fixed skills, while the Troll's "
                "Golden Sword allows a swap.",
                (
                    "er:gem:65300", "er:skill:653", "er:weapon:23130000",
                    "er:place:32040", "er:weapon:4110000", "er:weapon:4030000",
                ),
            ),
            Chapter(
                "野兽咆哮与悲恸惨叫", "Beast's Roar and Shriek of Sorrow",
                "野兽咆哮把声音化作飞向敌人的球体，和出连击的野蛮咆哮只差一个字。悲恸惨叫让身边敌人硬直，自己的血量越低，攻击力提升越多。",
                "Beast's Roar sends a ball of sound at a distant foe. Shriek of Sorrow staggers nearby enemies and "
                "raises your attack power. The lower your HP, the greater the boost.",
                ("er:gem:65200", "er:skill:652", "er:gem:419000", "er:skill:4190"),
            ),
            Chapter(
                "野兽咆哮的死根线索", "Following Deathroot to Beast's Roar",
                "想找野兽咆哮战灰，可以翻到野兽神殿古兰格支线中第四个死根那一步。靠近死根时，野兽眼眸会颤动。",
                "For a lead on Beast's Roar, see the fourth Deathroot step in Gurranq’s quest at the Bestial "
                "Sanctum. The Beast Eye quivers near Deathroot.",
                ("er:goods:2090", "er:goods:8979", "er:npc:120200", "er:place:640025"),
            ),
            Chapter(
                "王斧的踏前斩与灭洛斯剑的连击", "Regal Roar and Shriek of Milos",
                "葛孚雷的王斧需要 42 力气和 14 灵巧。王者嘶吼踏地时的冲击波无法防御，之后重攻击会踏前斩击。灭洛斯的狂嚎则削弱周围敌人的减伤率和异常状态抵抗力，同时把重攻击变为连击。",
                "The Axe of Godfrey requires 42 Strength and 14 Dexterity. Regal Roar opens with an unblockable "
                "shockwave and turns heavy attacks into advancing slashes. Shriek of Milos reduces nearby foes’ "
                "damage negation and status resistance while giving the sword a heavy combo.",
                ("er:weapon:23050000", "er:skill:1031", "er:weapon:3160000", "er:skill:1015"),
            ),
            Chapter(
                "王斧和撼地战灰的兑换", "Choosing a Reward from Hoarah Loux",
                "要用王者嘶吼，拿荷莱·露的追忆换葛孚雷的王斧。想保留原来的武器、用双臂震地，同一份追忆加 15000 卢恩还能选荷莱·露的撼地战灰，发动后可以再砸一次。",
                "Choose the Axe of Godfrey from the Remembrance of Hoarah Loux for Regal Roar. To keep a "
                "compatible weapon and slam the ground with both arms, spend the remembrance and 15,000 runes on "
                "Hoarah Loux's Earthshaker instead. The slam can be repeated once.",
                ("er:goods:2957", "er:gem:50900", "er:skill:509"),
            ),
            Chapter(
                "重力拉近与举盾推击", "Pulling with Gravity and Pushing with a Shield",
                "碎星的追忆能换碎星大剑。唤星先伴着嘶吼拉近敌人，再次发动才用双剑敲下。黄金狮子盾的咆哮冲击方向相反，举盾防御的同时向前推击。",
                "Trade the Remembrance of the Starscourge for the Starscourge Greatsword. Starcaller Cry draws "
                "foes in, then a second use brings the swords down. Roaring Bash on the Golden Lion Shield pushes "
                "forward while you guard.",
                ("er:weapon:4050000", "er:skill:1032", "er:goods:2951", "er:weapon:31530000", "er:skill:5480"),
            ),
            Chapter(
                "埃贡的猎龙与大弓射击", "Igon's Drake Hunt and Greatbow Shots",
                "要找咆哮后拧弦放箭的招式，查大弓战灰「埃贡的猎龙」。埃贡的大弓要求 23 力气、16 灵巧，自带的是让大箭旋转穿过敌人的贯穿射击。只看武器名容易把两招弄混。",
                "Igon's Drake Hunt is a greatbow Ash of War. The archer roars while twisting the string for a "
                "powerful shot. Igon's Greatbow itself comes with Through and Through, which spins a greatarrow to "
                "pierce enemies.",
                ("er:gem:548000", "er:skill:4210", "er:weapon:42500000", "er:skill:400", "er:npc:140300"),
            ),
            Chapter(
                "没有埃贡的大弓也能用贯穿射击", "Through and Through on Other Greatbows",
                "只想把大箭射穿一列敌人，可拿大弓、魔像大弓或黄金树大弓，三把都自带贯穿射击。普通大弓需力气、灵巧各 20，魔像大弓需 24 力气、18 灵巧，黄金树大弓另有 14 信仰的要求。埃贡的猎龙是另一招。",
                "For a shot through a line of enemies, Greatbow, Golem Greatbow and Erdtree Greatbow "
                "all start with Through and Through. Greatbow takes 20 Strength and Dexterity, Golem "
                "Greatbow 24 and 18. Erdtree Greatbow also requires 14 Faith. Igon’s Drake Hunt is a "
                "separate skill.",
                ("er:weapon:42040000", "er:weapon:42010000", "er:weapon:42030000", "er:gem:40000"),
            ),
            Chapter(
                "咆哮链坠、蓄力与破防", "Roars, Charged Attacks and Stance Breaks",
                "宁姆格福坑道的首领奖励咆哮链坠能强化咆哮与吐息。要加强蓄力攻击，可选斧护符或在灵药里加入大刺破露滴。想更容易打破平衡则看岩刺破露滴。",
                "The Roar Medallion from the Limgrave Tunnels boss strengthens roars and breath attacks. The Axe "
                "Talisman and Spiked Cracked Tear boost charged attacks. Mix the Stonebarb Cracked Tear into your "
                "Physick to break stances more easily.",
                (
                    "er:accessory:2190", "er:place:32010", "er:accessory:2130",
                    "er:goods:11014", "er:goods:11026", "er:goods:251",
                ),
            ),
            Chapter(
                "大红熊的咆哮与毛皮", "The Red Bears’ Roar and Pelt",
                "鲁格利亚的咆哮需要 14 信仰，消耗 17 专注值，蓄力后威力更强。强化熊飨祷告的毛皮来自另一头大红熊拉鲁瓦。",
                "Roar of Rugalea requires 14 Faith, costs 17 FP and grows stronger when charged. The pelt that "
                "boosts Bear Communion comes from a different great red bear, Ralva.",
                ("er:goods:2006800", "er:npc:905820600", "er:protector:5020000", "er:npc:905820601"),
            ),
            Chapter(
                "龙飨祷告与两种心脏", "Dragon Roars and Their Offerings",
                "桂奥尔的咆哮需要 28 信仰、17 感应，能降低周围敌人的攻防，可从盖利德的大龙飨教堂找起。贝勒的残虐需要 49 感应，借吼声向四周喷发火焰。去龙飨大祭坛时，留意贝勒的心脏与普通龙心脏的区别。",
                "Look to the Cathedral of Dragon Communion in Caelid for Greyoll's Roar. It needs 28 Faith and 17 "
                "Arcane and lowers nearby foes’ attack and defense. Bayle's Tyranny needs 49 Arcane and erupts in "
                "flames around you. At the Grand Altar, distinguish the Heart of Bayle from a regular Dragon Heart.",
                (
                    "er:goods:7090", "er:goods:10060", "er:place:640002",
                    "er:goods:2007000", "er:goods:2008011", "er:place:684000",
                ),
            ),
            Chapter(
                "龙飨印记与岩石心脏", "Dragon Communion Seal and Rock Heart",
                "龙飨印记能强化龙飨祷告。岩石心脏要卸下防具才能化龙，变身后再次使用能暂时强化龙飨祷告，直到死亡才会恢复人身。",
                "The Dragon Communion Seal boosts Dragon Communion incantations. Remove your armor to transform "
                "with the Rock Heart. Use it again for a temporary boost to those incantations. The transformation "
                "itself lasts until death.",
                ("er:weapon:34080000", "er:goods:2002010"),
            ),
            Chapter(
                "夏玻利利的嘶吼与发狂", "Howl of Shabriri and Madness",
                "夏玻利利的嘶吼需要 33 信仰，让自己与身边的人都累积发狂。癫火圣印记强化这一系祷告。老翁的欢愉在附近有人发狂时增攻，黑头罩则要自己发狂。",
                "Howl of Shabriri requires 33 Faith and builds madness in you and those nearby. The Frenzied Flame "
                "Seal boosts this school. Aged One's Exultation rewards nearby madness, while Black Dumpling "
                "requires madness in the wearer.",
                ("er:goods:7330", "er:weapon:34090000", "er:accessory:8060", "er:protector:2020000"),
            ),
            Chapter(
                "能咆哮或回应咆哮的灵魂", "Spirits That Roar or Answer a Roar",
                "凯丹佣兵用咆哮提振自己的攻击力，食粪者的傀儡会喊出诅咒。奥加则能回应咆哮，从空中降下重力箭雨，这样的回应只有一次。",
                "The Kaiden Sellsword roars to raise his attack power. The Dung Eater Puppet bellows a curse. "
                "Redmane Knight Ogha can answer a roar with a rain of gravity arrows, but only once.",
                ("er:goods:231000", "er:goods:260000", "er:goods:257000"),
            ),
        ),
    ),
    Collection(
        "kicks-and-fists", "拳脚格斗与踢击", "Hand-to-Hand Arts and Kicks",
        "落叶格斗术和丹恩流踢击术都自带发劲，换上落叶旋风脚就能连环旋踢。",
        "Fist weapons can build blood loss or even launch a fist. Dryleaf Arts and Dane's Footwork both start with "
        "Palm Blast. Swap to Dryleaf Whirlwind for spinning kicks.",
        (
            Chapter(
                "两门格斗术与发劲", "Hand-to-Hand Arts and Palm Blast",
                "落叶格斗术掌脚并用，丹恩流踢击术以腿法为主。两者都只需 8 力气和 8 灵巧，重量均为 1。默认战技发劲是能蓄力的掌击，也有同名战灰。",
                "Dryleaf Arts mixes palms and kicks. Dane's Footwork favors kicks. Both require 8 Strength and 8 "
                "Dexterity, weigh 1 and come with the chargeable Palm Blast. The skill has its own Ash of War.",
                ("er:weapon:60500000", "er:weapon:60510000", "er:skill:4010", "er:gem:401000"),
            ),
            Chapter(
                "丹恩的切磋与落叶旋风脚", "Sparring with Dane and Dryleaf Whirlwind",
                "修士的信就在大道旁的十字记号附近，见到丹恩可留意「期待切磋」动作。两门格斗术都能改用落叶旋风脚，凌空连踢后再向下劈落。战灰的线索在劳弗古遗迹（东方）。",
                "The Monk's Missive near Highroad Cross points you toward a sparring partner. Look for the May the "
                "Best Win gesture when meeting Dane. Both arts can take Dryleaf Whirlwind, a series of spinning "
                "kicks ending in a downward strike. Look near Rauh Ancient Ruins, East for the Ash.",
                (
                    "er:gem:200000", "er:skill:2000", "er:place:694001", "er:npc:142500",
                    "er:goods:2008029", "er:goods:2009001", "er:place:690000",
                ),
            ),
            Chapter(
                "拳套能不能换成落叶旋风脚", "Can a Fist Weapon Use Dryleaf Whirlwind?",
                "要在发劲和落叶旋风脚之间换招，选落叶格斗术或丹恩流踢击术。搏击手套和晨星拳套能把忍耐换成踢击或夺命拳，却不能换成这两门格斗术的掌击和旋踢。左手盾占用战技时，可双手共持右手武器再出招。",
                "Dryleaf Arts and Dane’s Footwork can switch between Palm Blast and Dryleaf Whirlwind. "
                "Caestus and Star Fist can trade Endure for Kick or Lifesteal Fist, but neither takes "
                "those two hand-to-hand moves. If the shield skill takes priority, two-hand the weapon "
                "to use its skill.",
                ("er:goods:9129", "er:goods:9140"),
            ),
            Chapter(
                "踢击、踏地与腿甲", "Kicks, Stomps and Greaves",
                "踢击适合让防御中的对手失去平衡。神鸟战士腿甲提升踢击威力，裂石护符还兼顾踏地类招式，在波尼村附近有拾取线索。",
                "Kick can throw a guarding foe off balance. Divine Bird Warrior Greaves boost kicks. The Shattered "
                "Stone Talisman covers both kicks and stomps. Look for it near Bonny Village.",
                ("er:gem:50300", "er:skill:503", "er:protector:5253300", "er:accessory:8030", "er:place:690003"),
            ),
            Chapter(
                "搏击手套与铁球拳套", "Caestus and Iron Ball Variants",
                "搏击手套双手共持时左右手各戴一只。这几件拳套都自带忍耐，能短暂提高强韧度、减轻伤害。棘刺搏击手套和晨星拳套在未强化、未质变时都有 45 点出血累积，前者重量 2，后者重量 3。",
                "Two-hand a Caestus to wear one on each hand. These fists come with Endure for a brief boost to "
                "poise and damage reduction. The unmodified Spiked Caestus and Star Fist each have 45 blood loss "
                "buildup. They weigh 2 and 3 respectively.",
                (
                    "er:weapon:21000000", "er:weapon:21010000", "er:weapon:21070000",
                    "er:weapon:21080000", "er:skill:700", "er:gem:70000",
                ),
            ),
            Chapter(
                "能射出拳头的魔像", "Launching a Golem Fist",
                "魔像拳头同样自带忍耐，射出整只拳头要用重攻击。它需要 24 力气、8 灵巧、11 智力和 11 信仰。骨灰里的锻造魔像泰乌尔也能把拳头当作远程武器。",
                "Golem Fist also comes with Endure. Use a heavy attack to launch the fist. It requires 24 "
                "Strength, 8 Dexterity, 11 Intelligence and 11 Faith. The spirit of Taylew the Golem Smith can fire his fists "
                "too.",
                ("er:weapon:21540000", "er:goods:2212000"),
            ),
            Chapter(
                "拳剑、帕塔剑与贯穿", "Katar, Pata and Impaling Thrust",
                "拳剑和帕塔剑都自带贯穿，能迎着盾牌跨步突刺。秘文帕塔剑需要 30 信仰，重量为零，它的不可挡之刃是向前贯刺，秘文剑的同名战技则是横斩。",
                "Katar and Pata use Impaling Thrust to drive through a guard. Cipher Pata weighs nothing and needs "
                "30 Faith. Its Unblockable Blade thrusts forward, while the skill of the same name on the Coded "
                "Sword sweeps across.",
                (
                    "er:weapon:21100000", "er:weapon:21510000", "er:skill:101", "er:gem:10100",
                    "er:weapon:21130000", "er:skill:1054", "er:weapon:2110000",
                ),
            ),
            Chapter(
                "攀附手骨与夺命拳", "Clinging Bone and Lifesteal Fist",
                "攀附手骨的夺命拳只能从有着人类身体的敌人身上夺取血量。盖利德有同名战灰，能让可更换战技的拳套和两门格斗术用上这一拳。",
                "Clinging Bone’s Lifesteal Fist drains health only from foes of human build. Its Ash of War is "
                "found in Caelid and works with the customizable fist weapons and both hand-to-hand arts.",
                ("er:weapon:21110000", "er:skill:205", "er:gem:20500"),
            ),
            Chapter(
                "也能用夺命拳的爪", "Claws That Take Lifesteal Fist",
                "这几件爪也能换上夺命拳。钩爪能引发出血，毒蛇牙带剧毒，猎犬弯爪能绕过防御，猛禽钩爪擅长空中攻击。野兽爪则自成一类。",
                "These claws also accept Lifesteal Fist. Hookclaws cause bleeding, Venomous Fang carries deadly "
                "poison, Bloodhound Claws reach around a guard, and Raptor Talons favor aerial attacks. Beast Claw "
                "belongs to a separate weapon class.",
                (
                    "er:weapon:22000000", "er:weapon:22010000", "er:weapon:22020000",
                    "er:weapon:22030000", "er:weapon:68500000",
                ),
            ),
            Chapter(
                "接肢飞龙与老将的义足", "Grafted Dragon and Veteran's Prosthesis",
                "用接肢的追忆和 2000 卢恩可换接肢飞龙。它无法双手共持，战技会向前洒下龙焰。老将的义足套在拳上，风暴踢击后接重攻击才能带雷跃起。",
                "Trade the Remembrance of the Grafted and 2,000 runes for the Grafted Dragon. It cannot be "
                "two-handed and its skill rains fire ahead. The Veteran's Prosthesis fits over your fist. Follow "
                "Storm Kick with a heavy attack for a lightning-charged leap.",
                ("er:weapon:21060000", "er:skill:1011", "er:goods:2950", "er:weapon:21120000", "er:skill:1190"),
            ),
            Chapter(
                "毒皮手套与癫狂皮手套", "Poisoned Hand and Madding Hand",
                "两只手套都用指尖突刺。毒皮手套的贯穿毒手积累剧毒，癫狂皮手套的贯穿癫狂手积累发狂。周围有人陷入各自对应的异常状态时，手套还能提升攻击力。",
                "Both hands strike with the fingertips. Poisoned Hand builds deadly poison with its thrust, while "
                "Madding Hand builds madness. Each raises attack power when its corresponding status takes hold "
                "nearby.",
                ("er:weapon:21520000", "er:skill:5310", "er:weapon:21530000", "er:skill:5320"),
            ),
            Chapter(
                "休里耶的暗针与永眠", "Thiollier's Hidden Needle and Sleep Evermore",
                "休里耶的暗针只重 0.5，需 10 力气、22 灵巧、15 智力。对手陷入催眠或永眠时，用永恒沉眠追击能造成大量伤害。托莉娜的微笑以附近出现催眠为增攻条件。",
                "Thiollier's Hidden Needle weighs 0.5 and needs 10 Strength, 22 Dexterity and 15 Intelligence. "
                "Use Sleep Evermore for heavy follow-up damage against "
                "foes already asleep or in eternal sleep. St. Trina's Smile raises attack power when sleep occurs "
                "nearby.",
                ("er:weapon:21500000", "er:skill:5210", "er:accessory:8160"),
            ),
            Chapter(
                "给永恒沉眠准备催眠壶或永眠壶", "Setting Up Sleep Evermore with Pots",
                "有工具皮袋后可做投掷壶。催眠壶用龟裂壶装，按法力斯的制作笔记【１】准备蘑菇、托莉娜睡莲各一份。永眠壶改用仪式壶，按托莉娜信徒的制作笔记【１】准备白肉蘑菇、深紫睡莲各一份。等敌人睡着再用暗针追击。",
                "Wait for sleep to take hold before following up with the needle. Fevor’s Cookbook [1] "
                "uses a Mushroom and a Trina’s Lily in a Cracked Pot. For Eternal Sleep Pot, St. Trina "
                "Disciple’s Cookbook [1] uses a Whiteflesh Mushroom and a Deep-Purple Lily in a Ritual Pot.",
                (
                    "er:goods:8500", "er:goods:640", "er:goods:9500", "er:goods:9420", "er:goods:20760",
                    "er:goods:20651", "er:goods:2000740", "er:goods:9501", "er:goods:2009326",
                    "er:goods:2020003", "er:goods:2020014",
                ),
            ),
            Chapter(
                "自带踢击的直剑与锤", "Short Sword and Hammers with Kick",
                "短剑需要 8 力气和 10 灵巧，锤矛需要 12 力气和 7 灵巧。想在踢开防御后补上突刺伤害可看战镐，想积累出血可看晨星锤。",
                "The Short Sword needs 8 Strength and 10 Dexterity, the Mace 12 and 7. For a follow-up after a "
                "kick, the Warpick deals pierce damage and the Morning Star builds blood loss.",
                (
                    "er:weapon:2010000", "er:weapon:11000000", "er:weapon:11040000", "er:weapon:11050000",
                    "er:weapon:11080000", "er:weapon:11090000", "er:weapon:11140000",
                ),
            ),
            Chapter(
                "自带踢击的软鞭", "Whips with Kick",
                "软鞭剑既能挥扫也能突刺。荆棘鞭和霍斯劳花瓣鞭在未强化、未质变时分别有 50 和 55 点出血累积，需要的灵巧分别是 16 和 20。",
                "Urumi can lash or thrust. The Thorned Whip starts with 50 blood loss buildup and requires 16 "
                "Dexterity. Hoslow's Petal Whip starts with 55 and requires 20.",
                ("er:weapon:20000000", "er:weapon:20070000", "er:weapon:20020000", "er:weapon:20050000"),
            ),
            Chapter(
                "自带踢击的调香瓶", "Perfume Bottles with Kick",
                "火花和雷电调香瓶分别撒出火花和雷电。寒气调香瓶与癫火调香瓶的普通初始档分别有 60 点冻伤和 60 点发狂累积。这里的踢击是固定战技。",
                "Firespark and Lightning Perfume Bottles scatter sparks and lightning. At base level the Chilling "
                "bottle has 60 frost buildup and the Frenzyflame bottle has 60 madness buildup. These four have "
                "Kick as a fixed skill.",
                ("er:weapon:61500000", "er:weapon:61530000", "er:weapon:61510000", "er:weapon:61520000"),
            ),
            Chapter(
                "自带踢击的弩", "Crossbows with Kick",
                "这些弩的近身战技固定为踢击，远射方式各有差别。滑轮弩连续发射，多击发弩让多支弩箭散开，克雷普的黑键则擅长远距离狙击。",
                "These crossbows have Kick as a fixed close-range skill. The Pulley Crossbow fires in succession, "
                "the Spread Crossbow scatters several bolts at once, and Crepus's Black-Key Crossbow favors long "
                "shots.",
                (
                    "er:weapon:43000000", "er:weapon:43020000", "er:weapon:43030000", "er:weapon:43080000",
                    "er:weapon:43050000", "er:weapon:43510000", "er:weapon:43060000", "er:weapon:43110000",
                ),
            ),
            Chapter(
                "自带踢击的弩炮", "Ballistae with Kick",
                "携带型弩炮、壶大炮和拉巴斯大炮都发射大弩箭。壶大炮威力高但装填慢，拉巴斯大炮能给大弩箭附加魔力并让它追踪目标。",
                "The Hand Ballista, Jar Cannon and Rabbath's Cannon use greatbolts. The Jar Cannon hits hard but "
                "reloads slowly. Rabbath's Cannon adds magic damage and gives its shots a homing effect.",
                ("er:weapon:44000000", "er:weapon:44010000", "er:weapon:44500000"),
            ),
            Chapter(
                "带踢击的追击与足下毒刺", "A Kicking Follow-Up and Thorns Underfoot",
                "咒剑士圆刃刀的灾厄之舞要再次发动才接下压踢。双刺毒花从脚底长出腐败棘刺，对已中毒或陷入猩红腐败的敌人追击时伤害更高。",
                "Use Deadly Dance on the Curseblade's Cirque a second time to finish with a downward kick. The "
                "Poison Flower Blooms Twice strikes with thorns underfoot and rewards a follow-up against a "
                "poisoned or rotting foe.",
                ("er:weapon:64520000", "er:skill:5350", "er:gem:505000", "er:skill:5050"),
            ),
            Chapter(
                "更换拳套战技与复制战灰", "Changing Fist Skills and Duplicating Ashes",
                "自带忍耐、贯穿或发劲的拳套与格斗术可以换战技，每件武器一次保留一招。用砥石小刀在赐福更换，想让两件武器用上同一种战灰，可把失力战灰交给铁匠修古复制。",
                "Fists and hand-to-hand arts that start with Endure, Impaling Thrust or Palm Blast can change "
                "skills, one at a time. Use the Whetstone Knife at a site of grace. Take Lost Ashes of War to "
                "Smithing Master Hewg to make a second copy.",
                ("er:goods:8590", "er:goods:9116", "er:goods:10070", "er:npc:121300"),
            ),
            Chapter(
                "砥石刀与属性选择", "Whetblades and Affinities",
                "铁制砥石刀增加厚重、锋利和优质。搭配合适的战灰，灼热砥石刀提供火焰与焰术，神圣砥石刀提供神圣与雷电，辉石砥石刀提供魔力与寒冷，漆黑砥石刀提供毒、血与神秘。",
                "The Iron Whetblade adds Heavy, Keen and Quality. With a suitable Ash, Red-Hot adds Fire and Flame "
                "Art, Sanctified adds Sacred and Lightning, Glintstone adds Magic and Cold, and Black adds Poison, "
                "Blood and Occult.",
                (
                    "er:goods:8970", "er:goods:8971", "er:goods:8972",
                    "er:goods:8973", "er:goods:8974", "er:goods:9136",
                ),
            ),
            Chapter(
                "拳套与格斗术共用的踏地战灰", "Stomp Ashes for Fists and Hand-to-Hand Arts",
                "想在身边卷起风暴可用风暴足。冻霜踏地能积累冻伤，神兽冻霜踏地则可以蓄力扩大前方范围。后者的战灰可用舞狮的追忆兑换。",
                "Storm Stomp raises a gust around you. Hoarfrost Stomp builds frostbite, while Divine Beast Frost "
                "Stomp can be charged to spread frost farther ahead. Trade the Remembrance of the Dancing Lion for "
                "the latter Ash.",
                (
                    "er:gem:50200", "er:skill:502", "er:gem:50100", "er:skill:501",
                    "er:gem:416000", "er:skill:4160", "er:goods:2002905",
                ),
            ),
            Chapter(
                "共用战灰中的闪避和突进", "Shared Ashes for Evasion and Closing In",
                "碎步与猎犬步法都能在锁定时绕着对手移动。想直接前冲用瞬雷，想等对手出招后跃起可用潜雾猛禽。",
                "Quickstep and Bloodhound's Step let you circle a locked target. Blinkbolt rushes straight ahead. "
                "Raptor of the Mists sends you airborne if a blow comes as you crouch.",
                (
                    "er:gem:80000", "er:skill:800", "er:gem:80100", "er:skill:801",
                    "er:gem:413000", "er:skill:4130", "er:gem:80200", "er:skill:802",
                ),
            ),
            Chapter(
                "共用战灰中的咆哮与惨叫", "Shared Roars and Shrieks",
                "战吼让重攻击变成突进，野蛮咆哮改成连击。夸耀咆哮兼顾攻防和精力恢复，野兽咆哮能隔空打人，悲恸惨叫在自己血量越少时增攻越多。",
                "War Cry turns heavy attacks into charges and Barbaric Roar turns them into combos. Braggart's "
                "Roar boosts attack, defense and stamina recovery. Beast's Roar hits at range. Shriek of Sorrow "
                "gives a larger attack boost at lower HP.",
                (
                    "er:gem:65100", "er:skill:651", "er:gem:65000", "er:skill:650", "er:gem:65400",
                    "er:skill:654", "er:gem:65200", "er:skill:652", "er:gem:419000", "er:skill:4190",
                ),
            ),
            Chapter(
                "共用战灰中的震击与撼地", "Shared Slams and Shockwaves",
                "坠落震击和黄金坠落震击都要跃起后坐落在地，后者放出金色冲击波。荷莱·露的撼地改用双臂砸地，可以再砸一次。兑换这枚战灰需要荷莱·露的追忆和 15000 卢恩。",
                "Ground Slam and Golden Slam turn a leaping body drop into a shockwave. Hoarah Loux's Earthshaker "
                "uses both arms and can strike twice. Its Ash costs the Remembrance of Hoarah Loux and 15,000 "
                "runes.",
                (
                    "er:gem:50600", "er:skill:506", "er:gem:50700", "er:skill:507",
                    "er:gem:50900", "er:skill:509", "er:goods:2957",
                ),
            ),
            Chapter(
                "共用战灰中的火焰、翻滚与诱敌", "Shared Fire, Rolling and Lure Skills",
                "红狮子火焰能烧向前方一大片，雷电羊球能带电向前连滚。想把人形敌人引向白影，趁对方还没进入战斗时用白影诱惑。对上亚人，已经交手也能引诱。",
                "Flame of the Redmanes spreads fire ahead. Lightning Ram lets you keep rolling. White Shadow's "
                "Lure draws human foes before a fight and can lure demi-humans even during combat.",
                ("er:gem:50500", "er:skill:505", "er:gem:50400", "er:skill:504", "er:gem:85000", "er:skill:850"),
            ),
            Chapter(
                "拳套可选的格挡、炎击与落雷", "Parry, Flaming Strike and Thunderbolt for Fists",
                "可换战技的拳套能用格挡拨开近身攻击。炎击后接重攻击能让武器缠火，落雷则能连续施放。两门格斗术的可选战灰中都没有这三种。",
                "On customizable fists, Parry turns aside a close attack, a heavy follow-up to Flaming Strike "
                "coats the weapon in fire, and Thunderbolt can be repeated. Neither hand-to-hand art lists these "
                "three Ashes.",
                ("er:gem:30200", "er:skill:302", "er:gem:21400", "er:skill:214", "er:gem:21600", "er:skill:216"),
            ),
            Chapter(
                "拳套的一击强化与破防", "Boosting a Single Blow or Breaking Stance",
                "决心与侍王骑士的决心都强化下一击。想在提升攻击力的同时更容易让敌人失去平衡，拳套可选岩石剑。",
                "Determination and Royal Knight's Resolve strengthen the next blow. For higher attack power and an "
                "easier time breaking stance, customizable fist weapons can take Cragblade.",
                ("er:gem:60000", "er:skill:600", "er:gem:60100", "er:skill:601", "er:gem:60700", "er:skill:607"),
            ),
            Chapter(
                "立誓与对付死诞者的战灰", "A Shared Vow and Ashes Against Those Who Live in Death",
                "可换战技的拳套和格斗术都能用黄金树立誓提高自己与同伴的攻防。拳套还可选圣律和共享圣律对付死诞者，后者也照顾附近同伴的武器。",
                "Golden Vow works on both customizable fists and hand-to-hand arts to strengthen your party’s "
                "attack and defense. Fists also take Sacred Order and Shared Order against Those Who Live in "
                "Death. Shared Order extends to allies’ weapons.",
                ("er:gem:60300", "er:skill:603", "er:gem:60400", "er:skill:604", "er:gem:60500", "er:skill:605"),
            ),
            Chapter(
                "连续出拳的护符与露滴", "Talismans and Tears for Successive Hits",
                "带翼剑徽章、腐败翼剑徽章与米莉森的义手都奖励连续命中，义手还提升灵巧。想在连打中回血可看神皮襁褓，只想加强连段最后一下可看双头剑护符。连刺破露滴则用灵药调配。",
                "Both Winged Sword Insignias and Millicent's Prosthesis reward successive hits. The prosthesis "
                "adds Dexterity. Godskin Swaddling Cloth restores HP during combos and the Twinblade Talisman "
                "boosts the last strike. Mix the Thorny Cracked Tear into your Physick for another successive-hit "
                "option.",
                (
                    "er:accessory:2080", "er:accessory:2081", "er:accessory:1250", "er:accessory:5040",
                    "er:accessory:2120", "er:goods:11013", "er:goods:251",
                ),
            ),
            Chapter(
                "轻装、蓄力和破坏平衡", "Light Equipment, Charging and Stance Breaks",
                "蓝色舞娘偏向轻装，斧护符和大刺破露滴加强蓄力攻击。想更容易打破平衡可选岩刺破露滴。蓄力发动战技时再看葛孚雷的肖像。",
                "Blue Dancer Charm rewards low equip weight. The Axe Talisman and Spiked Cracked Tear boost "
                "charged attacks. The Stonebarb Cracked Tear helps break stance. For charging skills, look to "
                "Godfrey Icon.",
                (
                    "er:accessory:2110", "er:accessory:2130", "er:goods:11014",
                    "er:goods:11026", "er:goods:9104", "er:accessory:3090",
                ),
            ),
            Chapter(
                "出血、中毒和发狂后的增攻", "Attack Boosts from Bleeding, Poison and Madness",
                "白面具与鲜血君王的欢愉看附近出血，蘑菇王冠和腐败眷属的欢愉看附近中毒或腐败。老翁的欢愉在附近有人发狂时增攻，黑头罩则要自己发狂。",
                "White Mask and Lord of Blood's Exultation respond to nearby blood loss. Mushroom Crown and "
                "Kindred of Rot's Exultation respond to poison or rot. Aged One's Exultation rewards nearby "
                "madness, while Black Dumpling requires madness in the wearer.",
                (
                    "er:protector:680000", "er:accessory:2160", "er:protector:2010000",
                    "er:accessory:2170", "er:accessory:8060", "er:protector:2020000",
                ),
            ),
            Chapter(
                "丹恩的服装与落叶圣印记", "Dane’s Clothes and the Dryleaf Seal",
                "丹恩帽子配落叶派腕套和长靴，长袍另有轻装款。落叶圣印记强化的是黄金光环一类的祷告，想提高踢击威力可回看神鸟战士腿甲。",
                "Dane's Hat goes with the Dryleaf Arm Wraps and Cuissardes. The robe also has an altered version. "
                "The Dryleaf Seal strengthens incantations of golden rings of light. For kicks, look back to the "
                "Divine Bird Warrior Greaves.",
                (
                    "er:protector:3000000", "er:protector:3000100", "er:protector:3001100",
                    "er:protector:3000200", "er:protector:3000300", "er:weapon:34500000",
                ),
            ),
        ),
    ),
)
