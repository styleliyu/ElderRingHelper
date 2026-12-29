"""Challenge runs built around rolls, spending HP and evasive attacks."""

from .topic_collection_model import Chapter, Collection


CHALLENGES: tuple[Collection, ...] = (
    Collection(
        "lightning-ram", "雷电羊球与翻滚攻击", "Lightning Ram and Rolling Attacks",
        "雷电羊球能带电连续翻滚。穿上铁棘防具，普通翻滚也能撞伤敌人。",
        "Lightning Ram sends you rolling forward in a coat of lightning. For damage on contact during a "
        "dodge roll, try Briar armor or Mantle of Thorns. For a strike after the roll, look to the "
        "Retaliatory Crossed-Tree.",
        (
            Chapter(
                "雷电羊球的装配与连滚", "Equipping Lightning Ram",
                "拾取雷电羊球战灰后，用砥石小刀在赐福替换适用近战武器的原战技。按战技键先发出羊叫，再带电向前滚，继续发动就能连滚。只按闪避使出的是普通翻滚。",
                "Use the Whetstone Knife at a site of grace to put Lightning Ram on a compatible melee "
                "weapon. A bleat signals the start of a rolling charge you can repeat. The skill takes "
                "the place of the weapon’s previous one.",
                ("er:skill:504", "er:gem:50400", "er:goods:8590", "er:goods:9116", "er:goods:9129"),
            ),
            Chapter(
                "搏击手套、铁球拳套与晨星拳套", "Caestus, Iron Ball and Star Fist",
                "这三副拳套都能把短暂减伤的忍耐换成雷电羊球。灵巧都需8点，力气依次要8、11、12点。晨星拳套的拳击还能累积出血。",
                "All three fists can swap the brief protection of Endure for Lightning Ram. Each needs 8 "
                "Dexterity. Caestus needs 8 Strength, Iron Ball 11 and Star Fist 12. Star Fist also "
                "builds blood loss on punches.",
                ("er:weapon:21000000", "er:weapon:21070000", "er:weapon:21080000", "er:skill:700",
                 "er:gem:70000"),
            ),
            Chapter(
                "落叶格斗术与丹恩流踢击术", "Dryleaf Arts and Dane’s Footwork",
                "两门格斗术重量都只有1，力气与灵巧各需8点。偏爱踢击可选丹恩流。两者都能把自带的发劲换成雷电羊球。",
                "For a lighter load, Dryleaf Arts and the kick-focused Dane’s Footwork each weigh 1 and "
                "need 8 Strength and 8 Dexterity. Both can trade the chargeable Palm Blast for Lightning Ram.",
                ("er:weapon:60500000", "er:weapon:60510000", "er:skill:4010", "er:gem:401000"),
            ),
            Chapter(
                "拿爪或刀时能不能连滚", "Rolling with Claws or a Blade",
                "钩爪重 2，能把碎步换成雷电羊球。猎犬弯爪重 3，换招会让出猎犬步法。若想拿刀，打刀也能把居合换成雷电羊球。猎犬长牙保留专用的猎犬剑技，不能用同一枚战灰改成连滚。",
                "Hookclaws weigh 2 and can trade Quickstep for Lightning Ram. Bloodhound Claws weigh 3 "
                "and give up Bloodhound’s Step. Uchigatana can replace Unsheathe with the roll. "
                "Bloodhound’s Fang keeps Bloodhound’s Finesse and cannot take this Ash.",
                (
                    "er:weapon:22000000", "er:skill:800", "er:weapon:22020000", "er:skill:801",
                    "er:weapon:9000000", "er:skill:114", "er:weapon:8030000", "er:skill:1175",
                ),
            ),
            Chapter(
                "雷电属性与复制战灰", "Lightning Affinity and Duplicating Ashes",
                "雷电羊球自带雷电属性选项。王城城寨一楼附近的神圣砥石刀还可给物理或黄金系战灰增加雷电选项。想让两把武器都能用雷电羊球，带失力战灰找修古复制。",
                "Lightning Ram itself offers Lightning affinity. Look near Fortified Manor, First Floor "
                "for the Sanctified Whetblade to add Lightning to physical or golden ashes. To keep "
                "Lightning Ram on two weapons, bring Lost Ashes of War to Hewg for a copy.",
                ("er:goods:8972", "er:place:110008", "er:goods:10070", "er:npc:121300"),
            ),
            Chapter(
                "雷属性与战技增伤", "Lightning and Skill Damage",
                "威达姆地下墓地附近的雷对蝎提升雷攻，但降低减伤率。带雷破露滴能暂时增强雷攻。战士壶碎片和亚历山大的碎片都强化战技，后者增幅更大。",
                "Look near Wyndham Catacombs for the Lightning Scorpion Charm, which trades damage "
                "negation for stronger lightning attacks. The Lightning-Shrouding Cracked Tear gives a "
                "temporary boost. For skill damage, the Shard of Alexander beats the Warrior Jar Shard.",
                ("er:accessory:2010", "er:place:30070", "er:goods:11030", "er:goods:250", "er:goods:9115",
                 "er:accessory:1230", "er:accessory:1231"),
            ),
            Chapter(
                "节省战技消耗的专注值", "FP for Repeated Charges",
                "铁匠伊吉出售的卡利亚徽章能减少战技消耗。宁姆格福神授塔桥附近的战灰粪金龟也能节省专注值，但会增加受到的伤害。恩惠蓝露滴护符缓慢恢复专注值，蓝秘密露滴则短暂免除消耗。",
                "Check with Iji for the Carian Filigreed Crest to cut skill FP costs. The Ash-of-War "
                "Scarab near Limgrave Tower Bridge also saves FP but increases damage taken. Blessed "
                "Blue Dew restores FP slowly. The Cerulean Hidden Tear briefly removes FP costs.",
                ("er:accessory:6020", "er:npc:122400", "er:protector:1900000", "er:place:341000",
                 "er:accessory:8000", "er:goods:11025"),
            ),
            Chapter(
                "蓝秘密露滴和绿秘密露滴怎么选", "Choosing the Cerulean or Viridian Hidden Tear",
                "雷电羊球靠发动战技连滚，专注值不足时用蓝秘密露滴。若是连续翻滚闪避后精力不够，用绿秘密露滴短暂免去精力消耗。跑图途中可带祖灵角，打倒敌人时补回专注值，单靠撞中敌人不会触发。",
                "Lightning Ram uses FP as a skill. Pick Cerulean Hidden Tear for FP costs, or Viridian "
                "Hidden Tear to remove stamina costs briefly during repeated dodges. Ancestral Spirit’s "
                "Horn restores FP on a kill. Simply hitting the target will not trigger it.",
                ("er:goods:2011000", "er:accessory:6110"),
            ),
            Chapter(
                "铁棘套装的翻滚碰撞", "Rolling into Foes in the Briar Set",
                "日荫城艾隆梅尔的铁棘头盔、铠甲、臂甲和腿甲都能在翻滚碰撞时伤敌。铠甲改成轻装后仍有此效果，重量从11.8降至10.7。",
                "Elemer of the Briar wears this set at the Shaded Castle. The helm, armor, gauntlets and "
                "greaves each deal damage on contact during a dodge roll. Altering the armor preserves "
                "that effect and cuts its weight from 11.8 to 10.7.",
                ("er:protector:210100", "er:protector:211100", "er:protector:210000", "er:protector:210200",
                 "er:protector:210300", "er:npc:903100500", "er:place:6302700"),
            ),
            Chapter(
                "持铁棘大盾发动雷电羊球", "The Briar Greatshield and Off-Hand Skills",
                "铁棘大盾需21力气，自带盾牌冲击。给盾装上无战技，持盾时就能发动另一手的雷电羊球。",
                "The Briar Greatshield needs 21 Strength and comes with Shield Bash. Give the shield No "
                "Skill to use Lightning Ram from the other hand while carrying it. A shield bash and "
                "rolling into a foe in Briar armor are separate moves.",
                ("er:weapon:32050000", "er:skill:300", "er:gem:30000", "er:skill:10", "er:gem:30900"),
            ),
            Chapter(
                "棘刺上身与熔炉百相之针", "Mantle of Thorns and Aspects of the Crucible",
                "幽影城正门附近的棘刺上身需20信仰，用法杖施展会自伤，随后可翻滚撞人。黄金河马的熔炉百相之针需27信仰，用圣印记施展时直接滚动，蓄力能多滚几次。",
                "Look near Shadow Keep Main Gate for Mantle of Thorns. Cast it with a staff at 20 Faith "
                "to hurt yourself and deal damage on dodge rolls. The Golden Hippopotamus’s Thorns "
                "incantation needs a seal and 27 Faith. Charge it to roll more times.",
                ("er:goods:2004900", "er:weapon:33260000", "er:place:210002", "er:goods:2006650",
                 "er:weapon:34000000", "er:npc:905010000"),
            ),
            Chapter(
                "翻滚后攻击与冲刺攻击", "Attacking After a Roll or During a Dash",
                "回击交错树强化翻滚或后跃之后的攻击，贯刺交错树强化冲刺攻击。蕾妲铠甲对这三种攻击都略有加成。",
                "Retaliatory Crossed-Tree strengthens attacks after a roll or backstep. Lacerating "
                "Crossed-Tree favors dash attacks. Leda’s Armor gives a small boost to all three. For a "
                "rolling challenge, plan the swing that follows your dodge.",
                ("er:accessory:8130", "er:protector:5000100", "er:accessory:8140", "er:goods:9138"),
            ),
            Chapter(
                "强化翻滚的代价", "Roll Evasion and Damage Taken",
                "亚雷萨英雄墓地附近的熔炉羽护符能改善翻滚闪避。风结晶露滴短暂生效，熔炉全护符则连后跃一起改善。三者都会增加受到的伤害。",
                "Look near Auriza Hero’s Grave for the Crucible Feather Talisman to improve roll "
                "evasion. The Windy Crystal Tear offers a temporary effect. The Talisman of All "
                "Crucibles also improves backsteps. All three increase damage taken.",
                ("er:accessory:4070", "er:place:30100", "er:goods:11015", "er:accessory:8240"),
            ),
            Chapter(
                "铁棘防具的配重", "Fitting the Briar Set",
                "铁棘铠甲配大盾偏重，可用众武护符、众武护符＋１或大壶众武护符提高装备重量上限。羽毛结晶露滴能暂时减轻装备重量。",
                "To carry a greatshield with the Briar Armor, compare the equip load increases from "
                "Arsenal Charm, its +1 variant and Great-Jar’s Arsenal. To lighten your equipment "
                "temporarily, mix the Winged Crystal Tear into your Physick.",
                ("er:accessory:1030", "er:accessory:1031", "er:accessory:1032", "er:goods:11012"),
            ),
            Chapter(
                "翻滚间隙恢复精力", "Recovering Stamina Between Rolls",
                "绿龟护符能加快精力恢复，双首龟护符提升更大。大乌龟壳也能加快恢复，自带铁壁盾防。涌绿结晶露滴则在短时间内加快恢复。",
                "Rolls cost stamina. The Green Turtle Talisman speeds recovery, and the Two-Headed "
                "Turtle Talisman gives a larger boost. The Great Turtle Shell aids recovery and has "
                "Barricade Shield. For a temporary boost, mix in the Greenburst Crystal Tear.",
                ("er:accessory:1150", "er:accessory:7030", "er:weapon:31140000", "er:skill:301",
                 "er:gem:30100", "er:goods:11010"),
            ),
            Chapter(
                "腌制龟颈肉的两份配方", "Two Pickled Turtle Neck Recipes",
                "备好工具皮袋，两种腌肉各要一份龟颈肉块。流浪战士的制作笔记【３】另用三颗罗亚果实和一份赫帕草。想更快恢复精力，可按集物虫的制作笔记【６】另加三颗拉答果实、蝎子肝和玉露各一份，做成腌制老龟颈肉。",
                "Both dishes speed stamina recovery. Nomadic Warrior’s Cookbook [3] adds three Rowa "
                "Fruit and one Herba to Turtle Neck Meat. For the stronger version in Forager Brood "
                "Cookbook [6], add three Rada Fruit, a Scorpion Liver and a Dewgem to the meat.",
                ("er:goods:1100", "er:goods:9301", "er:goods:15090", "er:goods:20720", "er:goods:20690",
                 "er:goods:2001170", "er:goods:2009301", "er:goods:2020001", "er:goods:2015030",
                 "er:goods:2020005", "er:goods:8500"),
            ),
        ),
    ),
    Collection(
        "self-damage", "自伤战技与低血量增益", "Self-Damaging Skills and Low-HP Boosts",
        "切腹用自己的血强化武器。血量低时，红羽七刃剑提高攻击力，王骸套装缓慢回血。",
        "Seppuku strengthens your weapon with your own blood. Blood Blade sends it flying in repeated "
        "attacks. For a counter at low HP, try Shriek of Sorrow or the Red-Feathered Branchsword and "
        "keep a way to heal.",
        (
            Chapter(
                "切腹能装在哪些武器上", "Seppuku and Eligible Weapons",
                "切腹提高攻击力，强化出血效果，适用于剑和可突刺的长柄武器，排除小型与特大型武器。打刀的居合、血怪叉矛的野蛮咆哮都能换成切腹。",
                "Seppuku raises attack power and blood loss buildup. It fits swords and thrusting "
                "polearms except small and colossal weapons. The Uchigatana can trade Unsheathe for it, "
                "and the Bloodfiend’s Fork can replace Barbaric Roar.",
                ("er:skill:606", "er:gem:60600", "er:weapon:9000000", "er:skill:114", "er:gem:11400",
                 "er:weapon:16540000", "er:skill:650", "er:gem:65000"),
            ),
            Chapter(
                "鲜血斩击、血刃与逆刺", "Bloody Slash, Blood Blade and Reduvia",
                "鲜血斩击用自己的血覆剑横扫。血刃会先自伤，再射出引发出血的刀刃，可连续发动。蒙流洞窟附近的涅利乌斯使用逆刺，逆刺血刃用的是刀锋上已有的血。",
                "Bloody Slash coats the sword in your blood for a wide cut. Blood Blade wounds you to "
                "fire a blade that builds blood loss and can be fired repeatedly. Reduvia’s skill draws "
                "on blood already on its edge. Look for Nerijus near Murkwater Cave.",
                ("er:skill:204", "er:gem:20400", "er:skill:224", "er:gem:22400", "er:weapon:1040000",
                 "er:skill:1016", "er:place:31000", "er:npc:134300"),
            ),
            Chapter(
                "暗杀办法与刺客步法", "Assassin’s Gambit and Assassin’s Approach",
                "暗杀办法战灰可购买，发动时以自伤换取静步和隐蔽。若想保留武器战技，可把刺客祷告书交给祷告老师，学会刺客步法后在赐福记忆，用圣印记施放。它需 10 信仰，能消去脚步声、减轻坠落伤害和落地声响。",
                "Assassin’s Gambit costs HP to silence footsteps and obscure your figure. For quiet "
                "movement, give the Assassin’s Prayerbook to an incantation teacher. Assassin’s Approach "
                "requires 10 Faith and also reduces fall damage and landing noise.",
                ("er:skill:602", "er:gem:60200", "er:goods:6510", "er:goods:8859", "er:weapon:34000000",
                 "er:skill:10"),
            ),
            Chapter(
                "长剑与刺剑的战灰选择", "Trying the Skills on One Sword",
                "长剑要10力气、10灵巧，刺剑要11力气、13灵巧。在赐福用砥石小刀，可将原有的准备架式或贯穿换成切腹、鲜血斩击、血刃或暗杀办法，每把剑只能选一招。",
                "The Longsword needs 10 Strength and 10 Dexterity. The Estoc needs 11 and 13 "
                "respectively. With the Whetstone Knife, either can take Seppuku, Bloody Slash, Blood "
                "Blade or Assassin’s Gambit at a site of grace. Choose one to replace Square Off or "
                "Impaling Thrust.",
                ("er:weapon:2000000", "er:skill:115", "er:gem:11500", "er:weapon:5000000", "er:skill:101",
                 "er:gem:10100", "er:goods:8590", "er:goods:9116"),
            ),
            Chapter(
                "匕首、大剑和巨剑能换哪些自伤招式", "Self-Damaging Skills by Blade Size",
                "想保留轻装，匕首可以把碎步换成血刃、鲜血斩击或暗杀办法，不能装切腹。大剑能把狮子斩换成切腹或鲜血斩击，不能装血刃或暗杀办法。巨剑不能用这四招，已处于低血量时仍可换悲恸惨叫。",
                "Dagger can replace Quickstep with Blood Blade, Bloody Slash or Assassin’s Gambit, but "
                "not Seppuku. Claymore can swap Lion’s Claw for Seppuku or Bloody Slash, but not Blood "
                "Blade or Assassin’s Gambit. Greatsword takes none of the four. It can use Shriek of Sorrow.",
                (
                    "er:weapon:1000000", "er:skill:800", "er:weapon:3180000", "er:skill:100",
                    "er:weapon:4000000",
                ),
            ),
            Chapter(
                "血与神秘属性的选择", "Blood and Occult Affinities",
                "切腹、鲜血斩击和血刃提供血属性，暗杀办法和悲恸惨叫提供神秘属性。黑夜神域附近的漆黑砥石刀为物理或神秘系战灰增加毒、血和神秘选项。修古能用失力战灰复制战灰。",
                "Seppuku, Bloody Slash and Blood Blade offer Blood. Assassin’s Gambit and Shriek of "
                "Sorrow offer Occult. The Black Whetblade near Night’s Sacred Ground adds Poison, Blood "
                "and Occult to physical or occult ashes. Hewg can copy an ash with Lost Ashes of War.",
                ("er:goods:8974", "er:place:120208", "er:goods:10070", "er:npc:121300"),
            ),
            Chapter(
                "悲恸惨叫的低血量加成", "Shriek of Sorrow at Low HP",
                "悲恸惨叫能让附近敌人硬直。血量越低，攻击力提升越大。可在贝瑞特的民宅小祭坛附近找这枚战灰。长剑与刺剑都能装，可给一把装切腹，另一把装惨叫。",
                "Shriek of Sorrow makes nearby foes flinch and raises attack power more as your HP "
                "falls. Look near the Small Private Altar in Belurat. Both the Longsword and Estoc can "
                "take the ash. Put it on a second weapon to keep Seppuku on the first.",
                ("er:skill:4190", "er:gem:419000", "er:place:20000", "er:place:200002"),
            ),
            Chapter(
                "红羽、蓝羽与双鸟鸢形盾", "Attack and Defense at Low HP",
                "低血量时，红羽七刃剑提高攻击力，蓝羽七刃剑提高防御力。红羽可在利耶尼亚远眺岛一带寻找，蓝羽的线索是宁姆格福的死之鸟。双鸟鸢形盾需12力气，低血量时略增攻防。",
                "For attack power, look near Scenic Isle for the Red-Feathered Branchsword. For defense, "
                "seek the Blue-Feathered Branchsword from a Deathbird in Limgrave. The Twinbird Kite "
                "Shield needs 12 Strength, boosts both slightly at low HP and has No Skill.",
                ("er:accessory:2040", "er:place:620003", "er:accessory:4080", "er:npc:904980601",
                 "er:weapon:31090000"),
            ),
            Chapter(
                "满血护符和低血护符何时生效", "Full HP and Low HP Are Different Triggers",
                "献斗剑护符和献斗盾护符分别在满血时增攻、增防。自伤后血量没回满，这两个效果就用不上。若血量还没低到能触发七刃剑，也别指望它立刻接手。悲恸惨叫需要主动发动，出血增益另看附近是否发生出血。",
                "Ritual Sword and Ritual Shield Talismans require full HP for attack and defense. Losing "
                "HP ends that condition and may still leave you above the Branchswords’ low-HP range. "
                "Shriek of Sorrow requires a skill activation. Blood loss nearby is another trigger.",
                ("er:accessory:2050", "er:accessory:4090"),
            ),
            Chapter(
                "王骸套装的回血条件", "Royal Remains and Gradual Healing",
                "恩夏的王骸头盔、铠甲、臂甲和腿甲都只在低血量时缓慢回血。恩惠露滴护符则在血量回升后仍能继续恢复。",
                "Ensha’s Royal Remains helm, armor, gauntlets and greaves each provide slow healing only "
                "at low HP. To keep healing as HP rises, consider the Blessed Dew Talisman.",
                ("er:protector:690100", "er:protector:690000", "er:protector:690200", "er:protector:690300",
                 "er:npc:133900", "er:accessory:5020"),
            ),
            Chapter(
                "以出血触发的增益", "Boosts Triggered by Nearby Blood Loss",
                "白面具和鲜血君王的欢愉都要周围有人出血才会增伤。神圣血肉能暂时提升物理攻击力和感应，附近出血时再提高攻击力。",
                "White Mask and Lord of Blood’s Exultation raise attack power when blood loss occurs "
                "nearby. Sacred Bloody Flesh temporarily boosts physical attack and Arcane, with an "
                "extra boost on nearby blood loss. Watch for a bleed event as well as your HP gauge.",
                ("er:protector:680000", "er:accessory:2160", "er:goods:2001210"),
            ),
            Chapter(
                "消耗血量的荆棘魔法", "Thorn Sorceries That Cost HP",
                "罪恶荆棘需24信仰，能在身边连放三次。责罚荆棘需21信仰，沿地面攻向敌人。棘刺上身需20信仰，靠翻滚撞人。保藏库四楼附近的拒绝的刺需24信仰，能连续从地面唤出刺。",
                "At 24 Faith, cast Briars of Sin around you up to three times in succession. Briars of "
                "Punishment travels along the ground at 21 Faith. Mantle of Thorns needs 20 for damage "
                "on rolls. Look near Storehouse, Fourth Floor for Impenetrable Thorns, which needs 24.",
                ("er:goods:4900", "er:goods:4910", "er:goods:2004900", "er:goods:2004910",
                 "er:place:210102"),
            ),
            Chapter(
                "罪人杖与阿尔佩利希的防具", "Staff of the Guilty and Alberich’s Gear",
                "罪人杖用信仰提升魔法威力，还能强化荆棘魔法。阿尔佩利希的两种尖帽、普通上衣和臂甲也有荆棘加成。轻装上衣和长裤未注明这项效果。",
                "The Staff of the Guilty scales sorceries with Faith and boosts thorn sorcery. Both "
                "versions of Alberich’s hat, the regular robe and the bracers list a thorn bonus. The "
                "altered robe and trousers lack that description.",
                ("er:weapon:33260000", "er:npc:138500", "er:protector:120000", "er:protector:121000",
                 "er:protector:120100", "er:protector:121100", "er:protector:120200", "er:protector:120300"),
            ),
            Chapter(
                "龙飨肉块与逆鳞肉块", "Dragon Communion Flesh and Dragonscale Flesh",
                "两种肉都提升生命力、耐力、力气与灵巧，同时缓慢扣血。埃贡笔记第2册用五颗拉答果实，野兽肉块、尖锐碎石和龙热花各一份制作龙飨肉块。",
                "Both raise Vigor, Endurance, Strength and Dexterity while slowly draining HP. Igon’s "
                "Cookbook [2] makes Dragon Communion Flesh from five Rada Fruit, a Lump of Flesh, a "
                "Sharp Gravel Stone and a Dragon’s Calorbloom.",
                ("er:goods:2001100", "er:goods:2001105", "er:goods:2009307", "er:goods:2020001",
                 "er:goods:15020", "er:goods:2020034", "er:goods:2020023", "er:goods:8500"),
            ),
            Chapter(
                "指纹秘药的属性与配方", "Fingerprint Nostrum and Its Recipe",
                "指纹秘药提升集中力、智力、信仰和感应，代价是缓慢扣血。指头追寻者笔记第2册用三份玉露，野兽角、珍珠色鳞片和拟态指头各一份。",
                "Fingerprint Nostrum raises Mind, Intelligence, Faith and Arcane while slowly draining "
                "HP. Finger-Weaver’s Cookbook [2] calls for three Dewgems, one Beast Horn, one "
                "Pearlescent Scale and one Finger Mimic.",
                ("er:goods:2001110", "er:goods:2009308", "er:goods:2020005", "er:goods:2015000",
                 "er:goods:2015020", "er:goods:2020024"),
            ),
            Chapter(
                "消耗血量的骨灰", "Summons That Spend HP",
                "带着召魂铃，在还魂碑附近看到画面左侧的碑文图案后再用骨灰。多人联机时不能召唤，同一时间只能选一种。这几份都消耗血量。仿身泪滴模仿你，血怪咒术师施放血焰，其余三种成群出现，特攻先锋群的小壶爆炸也会伤到我方。",
                "With the Spirit Calling Bell, watch for the monument icon. Summon one kind at a time "
                "outside multiplayer. These spirits cost HP. Mimic Tear copies you and Bloodfiend Hexer casts "
                "bloodflame. For a group, choose Land Squirts, Miranda Sprouts or Soldjars of Fortune. "
                "Watch your distance from the jars as their explosions can hurt allies.",
                ("er:goods:207000", "er:goods:2201000", "er:goods:244000", "er:goods:245000",
                 "er:goods:246000", "er:goods:8158", "er:goods:9111"),
            ),
            Chapter(
                "吸血破露滴与濒死回复", "Bloodsucking Cracked Tear and Emergency Healing",
                "在赐福可给灵药调入两种露滴。吸血破露滴以持续扣血换取增伤。红泡状露滴能在有效期内濒死时自动回血一次。夺红破露滴靠攻击回血，涌红结晶露滴则缓慢回血。",
                "Mix two tears at a site of grace. Bloodsucking boosts attack at a steady HP cost. "
                "Crimson Bubbletear heals once near death while active. Crimson-Sapping rewards attacks "
                "with HP, while Crimsonburst restores it gradually.",
                ("er:goods:2011050", "er:goods:250", "er:goods:9115", "er:goods:11007", "er:goods:2011020",
                 "er:goods:11009"),
            ),
            Chapter(
                "连击、处决和打倒敌人分别怎么回血", "Healing on Combos, Critical Hits or Kills",
                "敌人还撑得住一轮连击时，神皮襁褓能靠连续攻击回血。打出致命一击时可用染红凶刀。若能不断打倒小怪，可换掠夺浮雕坠饰，蛇神弯刀和大角槌也能在打倒敌人时回血。想维持低血增益，记得留意回复后的血量。",
                "Godskin Swaddling Cloth heals on successive attacks and Assassin’s Crimson Dagger on "
                "critical hits. Taker’s Cameo, Serpent-God’s Curved Sword and Greathorn Hammer reward "
                "kills. Watch your HP after healing if you rely on low-HP bonuses.",
                (
                    "er:accessory:5040", "er:accessory:5050", "er:accessory:5030",
                    "er:weapon:7110000", "er:weapon:12010000",
                ),
            ),
            Chapter(
                "命中回血的战技", "Skills That Heal on Hit",
                "梵雷的花束自带鲜血征收，能连刺回血。想给打刀也用这招，可用战灰替换切腹。攀附手骨的夺命拳只对人形肉身的敌人有效。巨星锤平时命中就能少量回血，把忍耐换成祈祷一击后，战技命中还能为附近队友回血。",
                "Varré’s Bouquet uses Blood Tax to drain HP with successive thrusts. Clinging Bone’s "
                "Lifesteal Fist works only against foes with human bodies. Prayerful Strike can heal "
                "nearby allies on a hit and fits Great Stars.",
                ("er:weapon:11060000", "er:skill:108", "er:gem:10800", "er:weapon:21110000", "er:skill:205",
                 "er:gem:20500", "er:skill:208", "er:gem:20800", "er:weapon:12180000", "er:skill:700"),
            ),
        ),
    ),
    Collection(
        "backstep-attacks", "后撤步攻击与闪避战技", "Backstep Attacks and Evasive Skills",
        "回击交错树强化后跃后的攻击，熔炉薄翼护符改善后跃时的闪避。",
        "A backstep creates room for a counter. Retaliatory Crossed-Tree boosts the attack that follows. "
        "The Fine Crucible Feather Talisman improves the dodge itself. For a retreat built into a slash, "
        "start with Bloodhound’s Fang.",
        (
            Chapter(
                "后跃、翻滚与冲刺攻击", "Backsteps, Rolls and Dash Attacks",
                "不输入方向时闪避会后跃，带方向则翻滚，两者都消耗精力。回击交错树强化后跃或翻滚后的攻击，贯刺交错树强化冲刺攻击。蕾妲铠甲对三种攻击都有少量加成。",
                "Dodge without a direction to backstep, or with a direction to roll. Both cost stamina. "
                "Retaliatory Crossed-Tree boosts attacks after either dodge. Lacerating Crossed-Tree "
                "boosts dash attacks. Leda’s Armor gives a small bonus to all three attacks.",
                ("er:accessory:8130", "er:goods:9138", "er:accessory:8140", "er:protector:5000100"),
            ),
            Chapter(
                "角人的迅斩与贯刺交错树", "Hornsent’s Swift Slash or Lacerating Crossed-Tree",
                "燃烧的船只旁，选金色记号帮角人，能得迅斩与蕾妲的卢恩。选红色帮蕾妲杀死角人，之后找她领取贯刺交错树。首次进入梅瑟莫的首领房后，这对记号会消失。",
                "At the earlier choice by the burning boats, help Hornsent via the gold sign for Swift "
                "Slash and Leda’s Rune. The red sign helps Leda kill Hornsent. Speak to her afterward "
                "for Lacerating Crossed-Tree. Both signs disappear on first entering Messmer’s boss room.",
                ("er:gem:410000", "er:npc:141400", "er:goods:2002950", "er:place:210104", "er:place:210100"),
            ),
            Chapter(
                "回击交错树与安帕赫的结局", "Retaliatory Crossed-Tree and Ansbach’s Fate",
                "把秘密仪式卷轴交给安帕赫并办完他在幽影城的事务后，保藏库一楼会出现记号。选红色帮蕾妲杀死安帕赫会结束他的支线。回大道旁的十字记号找蕾妲，能领到回击交错树。",
                "Leda’s quest guide calls for giving Ansbach the Secret Rite Scroll and finishing his "
                "business in Shadow Keep. Taking Leda’s side at the red sign on the Storehouse first "
                "floor ends Ansbach’s story. Return to Leda at Highroad Cross for Retaliatory Crossed-Tree.",
                ("er:goods:2008014", "er:npc:141600", "er:npc:141800", "er:place:21000", "er:place:210101",
                 "er:place:690000"),
            ),
            Chapter(
                "蕾妲铠甲与贯刺针", "Leda’s Armor and Needle Piercer",
                "在艾尼尔·伊利姆的净身厅前室战胜蕾妲一行，可取得她的铠甲与剑。铠甲略微强化后跃攻击，剑自带的贯刺针会清除目标的特殊效果与异常状态。",
                "The quest guide places Leda’s armor and sword after the fight with her allies at the "
                "Cleansing Chamber Anteroom in Enir-Ilim. The armor boosts backstep attacks. The sword’s "
                "Needle Piercer clears special effects and status ailments from the target.",
                ("er:weapon:67510000", "er:skill:5010", "er:place:20010", "er:place:200105"),
            ),
            Chapter(
                "强化后跃与翻滚的熔炉护符", "Fine and Regular Crucible Feather Talismans",
                "劳弗古遗迹东方附近的熔炉薄翼护符改善后跃，熔炉羽护符改善翻滚。大楼梯一带的熔炉全护符兼顾两者。三种护符都会增加受到的伤害。",
                "For backsteps, look near Rauh Ancient Ruins, East for the Fine Crucible Feather "
                "Talisman. The regular Feather favors rolls. The Talisman of All Crucibles near the "
                "Grand Stairway helps both. All three increase damage taken.",
                ("er:accessory:8010", "er:place:694001", "er:accessory:4070", "er:accessory:8240",
                 "er:place:694004"),
            ),
            Chapter(
                "碎步与猎犬步法", "Quickstep and Bloodhound’s Step",
                "碎步战灰可以购买，猎犬步法战灰的线索是盖利德的黑夜骑兵。锁定敌人后，两招都能绕着目标移动，猎犬步法更快、更远，还会短暂隐去身影。用砥石小刀换招会替换原战技。",
                "Both skills circle a locked-on foe. Bloodhound’s Step moves faster and farther than "
                "Quickstep and briefly hides you. Look for its ash on a Night’s Cavalry in Caelid. When "
                "changing skills with the Whetstone Knife, the new one replaces the old one.",
                ("er:skill:800", "er:gem:80000", "er:skill:801", "er:gem:80100", "er:npc:903150600",
                 "er:place:64000", "er:goods:8590", "er:goods:9116"),
            ),
            Chapter(
                "同一把匕首，主动绕身还是等来招", "Circling or Waiting for a Hit with a Dagger",
                "匕首自带碎步，锁定后可主动绕到侧面。想拉开距离能换猎犬步法，想迎着攻击腾空可换潜雾猛禽，想直冲上前则换瞬雷。每次只能装一招。若想让匕首和钩爪同时保留同一枚战灰，可用失力战灰找修古复制。",
                "Dagger starts with Quickstep to circle a locked target. Swap to Bloodhound’s Step for "
                "distance, Raptor of the Mists to rise when struck, or Blinkbolt to rush straight ahead. "
                "Fit one at a time. Hewg can duplicate an Ash with Lost Ashes of War for your Hookclaws.",
                ("er:goods:10070", "er:npc:121300", "er:goods:9129"),
            ),
            Chapter(
                "猎犬弯爪与猎犬长牙", "Bloodhound Claws and Bloodhound’s Fang",
                "火山官邸附近的猎犬弯爪自带猎犬步法。到无主猎犬的封印监牢击败达瑞威尔，可得猎犬长牙。这把刀需18力气、17灵巧，猎犬剑技能边上砍边撤，接重攻击再踏步追上。",
                "Bloodhound Claws near Volcano Manor start with Bloodhound’s Step. For a slash that "
                "creates space, seek Darriwil in the Forlorn Hound Evergaol. His Fang needs 18 Strength "
                "and 17 Dexterity. Follow the retreating uppercut with a heavy attack to close in again.",
                ("er:weapon:22020000", "er:place:16000", "er:weapon:8030000", "er:skill:1175",
                 "er:npc:904290520", "er:place:6100900"),
            ),
            Chapter(
                "鲜血旋流与黑曜薄刀", "Bloody Helice and Obsidian Lamina",
                "两把都需17感应。鲜血旋流的王朝剑技闪避后接两次重攻击，依次突刺、横扫。黑曜薄刀的王朝镰技能向左右或后方闪，接重攻击向前上砍，再按一次会下砍后撤。",
                "Both need 17 Arcane. Evade with Dynast’s Finesse on Bloody Helice, then use two heavy "
                "attacks for a thrust and a sweep. Dynastic Sickleplay on Obsidian Lamina dodges "
                "sideways or back. The first heavy advances with a rising cut, the next cuts down and "
                "retreats.",
                ("er:weapon:6000000", "er:skill:1171", "er:weapon:19500000", "er:skill:5120"),
            ),
            Chapter(
                "双头刀的血刃乱舞", "Disengaging with Bloodblade Dance",
                "艾琉诺拉的双头刀能用血刃乱舞起跳连击，再发动一次会追击后拉开距离。尤拉的支线中可在亚坛高原的玛莉卡第二教堂迎战她。",
                "For an attack that ends with a retreat, try Eleonora’s Poleblade. Bloodblade Dance "
                "opens with a leaping combo. Activate it again to strike and pull away. Yura’s quest "
                "points to the Second Church of Marika on Altus Plateau.",
                ("er:weapon:10050000", "er:skill:1179", "er:npc:132700", "er:place:6300301"),
            ),
            Chapter(
                "潜雾猛禽的受击起跳", "Raptor of the Mists and Its Rising Dodge",
                "从学院正门口沿桥往北，找尤拉的红色记号迎战鸦山的杀手。潜雾猛禽会先压低身形，受到攻击时振翅跃起。钩爪护符与猛禽黑羽都能强化跳跃攻击。",
                "Follow the bridge north from the Main Academy Gate to Yura’s red sign and fight the "
                "Ravenmount Assassin. Raptor of the Mists starts with a crouch and launches you upward "
                "when struck. For jump attacks, compare the Claw Talisman and Raptor’s Black Feathers.",
                ("er:skill:802", "er:gem:80200", "er:npc:131800", "er:npc:134000", "er:place:620005",
                 "er:accessory:2180", "er:protector:930100"),
            ),
            Chapter(
                "野兽爪的四向踏步", "Directional Steps with Beast Claw",
                "野兽爪需13力气、11灵巧，自带野兽爪击。装上野兽突袭，可往前后左右踏步后跃起挥爪，接重攻击还能追击。战灰在玛努斯·美特大教堂一带。",
                "Beast Claw needs 13 Strength and 11 Dexterity and starts with Savage Claws. Fit Raging "
                "Beast to step forward, back or sideways before leaping at your foe. Follow with a heavy "
                "attack. Look near the Cathedral of Manus Metyr for the ash.",
                ("er:weapon:68500000", "er:skill:4070", "er:gem:407000", "er:skill:4060", "er:gem:406000",
                 "er:place:690006"),
            ),
            Chapter(
                "反手剑的侧踏与前冲", "Sidestepping or Lunging with Backhand Blades",
                "这三把反手剑自带死角一击，可向左或向右踏步绕过防御。换成迅斩则向前突进，蓄力能增伤并延长步幅。古铁陨石锻造遗迹附近的流纹圆刃刀还能用重攻击沿弧线掷出。",
                "All three blades start with Blind Spot. Step left or right to slip past a guard. Swap "
                "to Swift Slash for a forward step that gains power and range when charged. The "
                "Smithscript Cirque near the Ruined Forge of Starfall Past also throws in an arc on a "
                "heavy attack.",
                ("er:weapon:64500000", "er:weapon:64510000", "er:weapon:64530000", "er:skill:4090",
                 "er:gem:409000", "er:skill:4100", "er:place:42020"),
            ),
            Chapter(
                "咒剑士圆刃刀和红熊爪能换步法吗", "Two Fixed Skills to Check Before Swapping",
                "咒剑士圆刃刀自带灾厄之舞，第二次发动接下压踢，不能换成迅斩。红熊爪的红熊猎法最多可追加两次撕抓，不能换野兽突袭。想自己选踏步方向，分别改拿反手剑用死角一击，或给野兽爪装野兽突袭。",
                "Curseblade’s Cirque repeats Deadly Dance for a downward kick and cannot take Swift Slash. "
                "Red Bear’s Claw allows two follow-ups to Red Bear Hunt and cannot take Raging Beast. "
                "For directional steps use Blind Spot on Backhand Blade or Raging Beast on Beast Claw.",
                ("er:weapon:64520000", "er:skill:5350", "er:weapon:68510000", "er:skill:4080"),
            ),
            Chapter(
                "瞬雷与死骑士的两种追击", "Blinkbolt and the Death Knight’s Follow-Ups",
                "雾谷地下墓地附近的瞬雷战灰能让人化雷前冲。死骑士的两种专用瞬雷能接重攻击，对斧接回旋斩，长柄斧接跳跃斩。",
                "The Blinkbolt ash near Fog Rift Catacombs turns you into lightning for a forward dash. "
                "For a heavy follow-up, compare the Death Knight’s weapons. The Twin Axes spin into a "
                "slash, while the Longhaft Axe leads into a jumping cut.",
                ("er:gem:413000", "er:skill:4130", "er:place:40000", "er:weapon:14510000", "er:skill:5130",
                 "er:weapon:15500000", "er:skill:5140"),
            ),
            Chapter(
                "持盾时选无敌或无战技", "Two Ways to Use a Shield",
                "裂缝盾只需8力气，自带格挡。玛努斯·瑟利斯大教堂一带的战灰「无敌」能让人举盾短暂无伤。给盾装「无战技」，则能持盾发动另一手的碎步或猎犬步法。",
                "The Rift Shield needs just 8 Strength and starts with Parry. For brief invulnerability, "
                "fit Vow of the Indomitable from the area around the Cathedral of Manus Celes. Choose No "
                "Skill on the shield to use Quickstep or Bloodhound’s Step in the other hand.",
                ("er:weapon:30110000", "er:skill:302", "er:gem:30200", "er:skill:701", "er:gem:70100",
                 "er:place:621001", "er:skill:10", "er:gem:30900"),
            ),
            Chapter(
                "诱敌红布的转身反击", "Muleta’s Evasive Counter",
                "里翁提耶的大剑能举起红布诱敌，接轻攻击或重攻击转身闪避并还击，重攻击还能蓄力。这把剑的取得途径尚未确认。",
                "Leontiel’s Greatsword describes another counter. Raise the cloth to draw a strike, then "
                "use a light or heavy attack to dodge and turn on the attacker. The heavy option can be "
                "charged. How to obtain the sword remains unconfirmed.",
                ("er:skill:1200", "er:weapon:3560000", "er:npc:147000"),
            ),
            Chapter(
                "可把碎步换成猎犬步法的短剑", "Daggers with Replaceable Quickstep",
                "匕首只需5力气、9灵巧。庆典小镰刀能绕过防御，慈悲短剑需12灵巧。黄铜短刀和火焰骑士短剑分别要求14和12信仰。",
                "The Dagger needs just 5 Strength and 9 Dexterity. Celebrant’s Sickle slips past guards "
                "and Miséricorde needs 12 Dexterity. The Erdsteel Dagger and Fire Knight’s Shortsword "
                "also require 14 and 12 Faith respectively. Each can trade Quickstep for Bloodhound’s Step.",
                ("er:weapon:1000000", "er:weapon:1060000", "er:weapon:1030000", "er:weapon:1150000",
                 "er:weapon:1510000"),
            ),
            Chapter(
                "带出血的碎步短刀", "Quickstep Blades with Blood Loss",
                "单刃小刀、染血短刀与胁差都带碎步，未强化时出血累积均为38。单刃小刀最轻，重1.5。胁差重3，需13灵巧。",
                "Great Knife, Bloodstained Dagger and Wakizashi start with Quickstep and 38 base blood "
                "loss buildup. Great Knife is the lightest at 1.5 weight. Wakizashi weighs 3 and needs "
                "13 Dexterity.",
                ("er:weapon:1090000", "er:weapon:1140000", "er:weapon:1100000"),
            ),
            Chapter(
                "碎步固定的短剑", "Daggers with Fixed Quickstep",
                "结晶小刀和象牙小镰刀分别需要9和13智力。五指剑要10力气、10灵巧，还能增强野兽祷告。这三把都不能更换碎步。",
                "Crystal Knife needs 9 Intelligence and Ivory Sickle needs 13. Cinquedea needs 10 "
                "Strength and 10 Dexterity and boosts bestial incantations. All three have fixed "
                "Quickstep. Choose a different weapon to experiment with ashes.",
                ("er:weapon:1050000", "er:weapon:1130000", "er:weapon:1110000"),
            ),
            Chapter(
                "自带碎步的手斧与钩爪", "Axes and Claws with Quickstep",
                "手斧需8灵巧，带出血的分岔手斧需14灵巧。城墙塔附近的钩爪和贤者的洞窟附近的猛禽钩爪也要14灵巧。想用毒可到废弃洞窟一带找毒蛇牙。",
                "Hand Axe needs 8 Dexterity, while the bleeding Forked Hatchet needs 14. Hookclaws near "
                "Rampart Tower and Raptor Talons near Sage’s Cave also need 14. For poison, look near "
                "the Abandoned Cave for Venomous Fang.",
                ("er:weapon:14020000", "er:weapon:14010000", "er:weapon:22000000", "er:place:100005",
                 "er:weapon:22030000", "er:place:31190", "er:weapon:22010000", "er:place:31200"),
            ),
            Chapter(
                "连续闪避的精力与专注值", "Stamina and FP for Repeated Dodges",
                "绿龟护符与双首龟护符加快精力恢复。调配灵药时，漫绿结晶露滴提高精力上限，涌绿结晶露滴加快恢复，绿秘密露滴短暂免去精力消耗。卡利亚徽章则能减少战技的专注值消耗。",
                "For frequent backsteps, either Turtle Talisman speeds stamina recovery. In a Physick, "
                "Greenspill raises maximum stamina, Greenburst speeds recovery and the Viridian Hidden "
                "Tear briefly removes stamina costs. For skills, the Carian Filigreed Crest saves FP.",
                ("er:accessory:1150", "er:accessory:7030", "er:goods:250", "er:goods:11001",
                 "er:goods:11010", "er:goods:2011000", "er:accessory:6020"),
            ),
        ),
    ),
)
