"""Reading paths through shield attacks, flexible weapons and the stone sheath."""

from .topic_collection_model import Chapter, Collection


MELEE: tuple[Collection, ...] = (
    Collection(
        "shield-offense", "盾牌进攻与投掷", "Shield Attacks and Throws",
        "钉墙盾能举盾撞人，突刺盾能边防边刺，流纹盾能掷向远处。",
        "Bash while guarding with the Spiked Palisade Shield or hurl the Smithscript Shield. Compare attacks and "
        "starting skills first. Base figures use Standard affinity at +0.",
        (
            Chapter(
                "盾牌冲击、突进冲击和盾牌攻击", "Shield Bash, Shield Crash and Shield Strike",
                "钉墙盾自带盾牌冲击，举盾向前撞时仍能防御。换成突进冲击，按住就能冲得更远。要连着打，选盾牌攻击，出手后再按一次接追击。",
                "The Spiked Palisade Shield starts with Shield Bash, a guarded ram. Switch to Shield Crash and "
                "hold the input to cover more ground. With Shield Strike, press again for a follow-up.",
                (
                    "er:weapon:32170000", "er:gem:30000", "er:skill:300", "er:gem:30800", "er:skill:308",
                    "er:gem:800000", "er:skill:8000",
                ),
            ),
            Chapter(
                "自带盾牌冲击的出血盾", "Blood Loss with Shield Bash",
                "钉墙盾的拾取线索在奇列姆废墟一带，出血累积量和铁棘大盾同为 70。想减轻负重，罪人盾只重 2，需要力气 8，出血累积量为 50。",
                "Look around Caelem Ruins for the Spiked Palisade Shield. It shares a base blood loss buildup of "
                "70 with the Briar Greatshield. The Shield of the Guilty weighs just 2, needs 8 Strength and "
                "builds up 50 blood loss.",
                ("er:weapon:32050000", "er:weapon:31170000", "er:place:640005"),
            ),
            Chapter(
                "自带盾牌冲击的毒盾和癫火盾", "Shield Bash with Poison or Madness",
                "蚂蚁头盾的毒累积量为 90，盾牌冲击固定。指纹石盾的发狂累积量为 70，能换成突进冲击，但需要力气 48。附近出现中毒或腐败时用腐败眷属的欢愉，出现发狂时用老翁的欢愉来提升攻击力。",
                "Ant's Skull Plate has 90 poison buildup and a fixed Shield Bash. The Fingerprint Stone Shield "
                "has 70 madness buildup and needs 48 Strength to wield. It can take Shield Crash. Kindred of "
                "Rot's Exultation raises attack power when poison or rot occurs nearby. Aged One's Exultation "
                "responds to madness.",
                ("er:weapon:32220000", "er:weapon:32130000", "er:accessory:2170", "er:accessory:8060"),
            ),
            Chapter(
                "自带盾牌冲击的火焰、雷电和角刺", "Fire, Lightning and Horns",
                "熏烧盾的攻击带火，龙爪盾的攻击带雷，熔炉角盾则以物理攻击为主。它们都自带盾牌冲击，想换战灰时要另选盾牌。",
                "The Smoldering Shield adds fire damage, the Dragonclaw Shield adds lightning and the Crucible "
                "Hornshield deals physical damage. All three have a fixed Shield Bash.",
                ("er:weapon:30150000", "er:weapon:32040000", "er:weapon:32030000"),
            ),
            Chapter(
                "自带盾牌冲击的塔盾和大盾", "Tower Shields and Greatshields with Shield Bash",
                "君王军大盾只需要力气 16。力气到 30 就能考虑龙塔盾、城寨塔盾、交错树塔盾和逆鹰塔盾，四面盾的基础物理减伤率都是 100。黑铁大盾另需力气 35。",
                "The Lordsworn's Shield needs just 16 Strength. At 30, the Dragon Towershield, Manor "
                "Towershield, Crossed-Tree Towershield and Inverted Hawk Towershield all offer 100 physical "
                "damage negation. The Black Steel Greatshield needs 35.",
                (
                    "er:weapon:32300000", "er:weapon:32000000", "er:weapon:32190000", "er:weapon:32200000",
                    "er:weapon:32210000", "er:weapon:32500000",
                ),
            ),
            Chapter(
                "突刺盾的攻防动作", "Attacking Behind a Thrusting Shield",
                "突刺盾能在攻击时防御，默认战技都是盾牌攻击。决斗盾需力气 15、灵巧 14，卡利亚突刺盾带魔力攻击，需力气 17、灵巧 13、智力 "
                "15。找后者可从保藏库（四楼）附近开始，献斗突刺盾只作参数对照，获取途径待核实。",
                "Thrusting shields guard as they attack and start with Shield Strike. The Dueling Shield needs "
                "15 Strength and 14 Dexterity. The Carian Thrusting Shield adds magic damage and needs 17 "
                "Strength, 13 Dexterity and 15 Intelligence. Look near Storehouse, Fourth Floor for it. The "
                "Ritual Thrusting Shield is here for comparison. Its acquisition is unconfirmed.",
                ("er:weapon:62500000", "er:weapon:62510000", "er:weapon:62520000", "er:place:210102"),
            ),
            Chapter(
                "举盾出刺和挡下攻击后防反", "Poking with the Other Hand or Countering a Block",
                "左手用盾、右手持细剑、大重剑或矛，也能在防御时出刺。想让盾本身撞人就用盾牌冲击，想用右手打防御反击则等来招被挡下，立刻按重攻击。连续攻防前先留好防御所需的精力。",
                "With a shield on the left, a Rapier, Great Épée or Spear can poke from behind it. Use "
                "Shield Bash to strike with the shield itself. For a right-hand guard counter, press heavy "
                "just after blocking a hit. Save stamina for the next block.",
                (
                    "er:weapon:5020000", "er:weapon:6020000", "er:weapon:16010000",
                    "er:goods:9112", "er:goods:9106",
                ),
            ),
            Chapter(
                "专用盾技的冲锋与咆哮", "Moore’s Charge and Roaring Bash",
                "铜绿大盾需要力气 49，穆尔的突击能边防御边突进，对周围造成魔力伤害。黄金狮子盾只需力气 11，咆哮冲击能在防御时震得对手失去平衡。",
                "The Verdigris Greatshield needs 49 Strength. Moore's Charge guards as you advance and deals "
                "magic damage around you. The Golden Lion Shield needs just 11 Strength and uses Roaring Bash to "
                "knock foes off balance while guarding.",
                ("er:weapon:32520000", "er:skill:5230", "er:weapon:31530000", "er:skill:5480"),
            ),
            Chapter(
                "专用盾技的毒蛇与飞盘", "Viper Bite and Discus Hurl",
                "盘蛇盾重 1.5，毒累积量为 72，可在火山洞窟一带找。发动毒蛇咬杀，盾上的蛇会伸长身子咬人。要把整面盾扔出去，可去泰乌尔锻造遗迹附近找流纹盾，用飞盘投掷让盾旋转着飞向目标。",
                "The Coil Shield weighs 1.5 and has 72 poison buildup. Look near Volcano Cave. Viper Bite sends "
                "its snake lunging forward. For a spinning throw, seek the Smithscript Shield near Taylew's "
                "Ruined Forge and use Discus Hurl.",
                (
                    "er:weapon:30200000", "er:skill:1007", "er:place:31090", "er:weapon:30510000", "er:skill:5370",
                    "er:place:42030",
                ),
            ),
            Chapter(
                "专用盾技的火球和火舌", "A Fireball or a Jet of Flame",
                "独眼盾需要力气 36，火焰唾球能射出火球。颜面盾需要力气 44，按住火焰舌柱可以持续喷火，拾取线索也在奇列姆废墟一带。",
                "The One-Eyed Shield needs 36 Strength and fires a fireball with Flame Spit. The Visage Shield "
                "needs 44 Strength. Hold Tongues of Fire for a steady jet. Its trail also leads to Caelem Ruins.",
                ("er:weapon:32150000", "er:skill:1001", "er:weapon:32160000", "er:skill:1002"),
            ),
            Chapter(
                "专用盾技的两种奉还", "Two Ways to Return an Attack",
                "黄金树大盾的黄金式奉还针对魔法和祷告。用黑夜盾防住攻击，立刻发动黑夜式奉还就能提升威力。黑夜盾的线索在波尼监牢一带。",
                "Golden Retaliation on the Erdtree Greatshield answers sorceries and incantations. With the "
                "Shield of Night, use Revenge of the Night immediately after blocking a hit for a stronger "
                "response. Look for the shield near Bonny Gaol.",
                ("er:weapon:32080000", "er:skill:1196", "er:weapon:21550000", "er:skill:5440", "er:place:41010"),
            ),
            Chapter(
                "水母盾增伤和无战技切换", "Boosting Power or Using the Other Hand",
                "水母盾用共鸣愤怒提升攻击力。想让左手持盾时也能直接发动右手兵器的战技，可以在允许更换的盾上选无战技。",
                "Contagious Fury on the Jellyfish Shield raises attack power. To keep a shield in your left hand "
                "and use the skill on your right-hand weapon, choose No Skill on a shield that allows it.",
                ("er:weapon:32120000", "er:skill:1197", "er:gem:30900", "er:skill:10"),
            ),
            Chapter(
                "盾牌战灰的防御与反击", "Guarding and Countering with Shield Ashes",
                "大乌龟壳自带铁壁盾防，还能加快精力恢复。铁壁盾防短时强化盾牌，无敌适合掐准受击一瞬，圣域则在脚下留下能回血、提高防御力的区域。",
                "The Great Turtle Shell comes with Barricade Shield and speeds up stamina recovery. Barricade "
                "Shield briefly strengthens your guard. Time Vow of the Indomitable for impact, or use Holy "
                "Ground to restore HP and bolster defense in one spot.",
                (
                    "er:weapon:31140000", "er:gem:30100", "er:skill:301", "er:gem:70100", "er:skill:701",
                    "er:gem:70200", "er:skill:702",
                ),
            ),
            Chapter(
                "小盾与中盾的格挡战灰", "Parries for Small and Medium Shields",
                "小圆盾有自己的小圆盾格挡。普通格挡要贴近敌人，黄金格挡可以拉开一点距离。风暴障壁还能拨开飞箭。换装前先看盾牌的战灰栏。",
                "The Buckler has its own Buckler Parry. A regular Parry works up close, while Golden Parry gives "
                "you some extra reach. Storm Wall can also turn aside arrows. Check the shield’s available Ashes "
                "before switching.",
                (
                    "er:weapon:30000000", "er:skill:303", "er:gem:30200", "er:skill:302", "er:gem:30700",
                    "er:skill:307", "er:gem:30600", "er:skill:306",
                ),
            ),
            Chapter(
                "小盾与中盾的法术应对", "Answering Spells with a Small or Medium Shield",
                "遇到魔法或祷告，卡利亚式奉还能把来袭法术化作辉剑。托普斯的力场则用屏障拨开法术。两种战灰都保留了格挡动作。",
                "Carian Retaliation turns incoming sorceries and incantations into glintblades. Thops's Barrier "
                "deflects spells instead. Both Ashes keep a parry available.",
                ("er:gem:30500", "er:skill:305", "er:gem:31000", "er:skill:309"),
            ),
            Chapter(
                "可改盾击的出血小盾和中盾", "Adding a Bash to a Bleed Shield",
                "旋角盾原本用格挡，侵蚀皮盾和侵蚀木盾原本没有战技，都能换上盾牌冲击或突进冲击。基础出血累积量依次为 45、50 和 50。附近发生出血时，鲜血君王的欢愉能提高攻击力。",
                "The Spiralhorn Shield starts with Parry. The two Marred shields start with No Skill. All three "
                "accept Shield Bash and Shield Crash, with base blood loss buildup of 45, 50 and 50 "
                "respectively. Lord of Blood's Exultation rewards blood loss nearby.",
                ("er:weapon:30190000", "er:weapon:31010000", "er:weapon:31020000", "er:accessory:2160"),
            ),
            Chapter(
                "可改盾击的格挡小盾", "Small Shields That Start with Parry",
                "这组小盾都能把格挡换成盾牌冲击，力气要求都是 8。半坏木盾只重 1，金黄铁盾重 3，基础防御强度从前者的 46 提高到后者的 51。",
                "These small shields all need 8 Strength and let you swap Parry for Shield Bash. The Rickety "
                "Shield weighs just 1 with 46 guard boost. The Gilded Iron Shield weighs 3 and offers 51.",
                (
                    "er:weapon:30030000", "er:weapon:30010000", "er:weapon:30070000", "er:weapon:30080000",
                    "er:weapon:30090000", "er:weapon:30110000", "er:weapon:30130000",
                ),
            ),
            Chapter(
                "可改盾击的无战技小盾", "Small Shields That Start with No Skill",
                "保留无战技可以把出招机会留给右手，换上盾牌冲击则能主动近身。蛇人盾和蓝白木盾都重 2。铁圆盾和冰纹铁盾重 3，基础防御强度同为 51。",
                "Keep No Skill for the weapon in your right hand or fit Shield Bash for close combat. The "
                "Man-Serpent's Shield and Blue-White Wooden Shield weigh 2 each. The Iron Roundshield and Ice "
                "Crest Shield weigh 3 and have 51 guard boost.",
                (
                    "er:weapon:30020000", "er:weapon:30100000", "er:weapon:30120000", "er:weapon:30140000",
                    "er:weapon:30040000",
                ),
            ),
            Chapter(
                "轻型格挡中盾改盾击", "Lighter Medium Shields with Parry",
                "这组中盾需要力气 8，想从格挡转成盾牌冲击不用换盾。大皮盾重 3，烛树纹、火纹和鹰纹木盾重 3.5，三面木盾中鹰纹木盾的基础物理减伤率最高，达到 95。",
                "These medium shields need 8 Strength and can trade Parry for Shield Bash. The Large Leather "
                "Shield weighs 3. Among the three 3.5-weight wooden shields here, the Hawk Crest Wooden Shield "
                "leads on physical damage negation at 95.",
                (
                    "er:weapon:31230000", "er:weapon:31250000", "er:weapon:31260000", "er:weapon:31270000",
                    "er:weapon:31050000", "er:weapon:31070000",
                ),
            ),
            Chapter(
                "物理减伤率 100 的格挡中盾", "Parrying Shields with Full Physical Negation",
                "这组中盾的基础物理减伤率都是 100，也都能改用盾牌冲击。熨斗形盾及这里的纹章款只需力气 10。需要更高防御强度时，可以比较白金盾、蝎纹鸢形盾和蓝金鸢形盾。",
                "Each starts with 100 physical damage negation and can take Shield Bash. The Heater Shield and "
                "its crested variants here need only 10 Strength. For more guard boost, compare the Albinauric "
                "Shield, Scorpion Kite Shield and Blue-Gold Kite Shield.",
                (
                    "er:weapon:31330000", "er:weapon:31280000", "er:weapon:31290000", "er:weapon:31300000",
                    "er:weapon:31320000", "er:weapon:31040000", "er:weapon:31080000", "er:weapon:31100000",
                ),
            ),
            Chapter(
                "无战技中盾的重量与需求", "Weight and Requirements for Medium Shields with No Skill",
                "改用盾牌冲击前先看负重。银槽盾重 3，需要灵巧 12。日蚀纹熨斗形盾重 3.5，基础物理减伤率已有 100。黄铜盾重 7，但防御强度有 61。卡利亚骑士盾还需智力 15。",
                "Check weight before adding Shield Bash. The Silver Grooved Shield weighs 3 and needs 12 "
                "Dexterity. The Eclipse Crest Heater Shield weighs 3.5 with 100 physical negation. The Brass "
                "Shield weighs 7 but offers 61 guard boost. The Carian Knight's Shield also needs 15 "
                "Intelligence.",
                (
                    "er:weapon:31310000", "er:weapon:31130000", "er:weapon:31190000", "er:weapon:30060000",
                    "er:weapon:31000000", "er:weapon:31030000", "er:weapon:31090000", "er:weapon:31240000",
                    "er:weapon:31340000", "er:weapon:31540000",
                ),
            ),
            Chapter(
                "可改盾击的幽影之地中盾", "Medium Shields from the Realm of Shadow",
                "这几面中盾原本都没有战技，能换盾牌冲击、突进冲击或盾牌攻击。梅瑟莫士兵盾重 5，和重 6 的狼徽章盾一样，基础防御强度为 59。蛇徽章盾也重 6，防御强度高 1 点。",
                "These shields start with No Skill and take Shield Bash, Shield Crash or Shield Strike. The "
                "Messmer Soldier Shield weighs 5 and matches the Wolf Crest Shield at 59 guard boost. The Wolf "
                "Crest Shield and Serpent Crest Shield both weigh 6, with one more point of guard boost on the "
                "latter.",
                ("er:weapon:31500000", "er:weapon:31510000", "er:weapon:31520000"),
            ),
            Chapter(
                "可改盾击的无战技大盾", "Greatshields That Can Take Shield Bash",
                "想装突进冲击又不想占太多负重，可从重 8 的木制大盾看起。它的基础物理减伤率为 91，同组其他大盾都是 100。比较黄金大盾和金黄大盾时，留意力气需求分别为 34 和 36。",
                "For a lighter Shield Crash setup, start with the Wooden Greatshield at weight 8. It has 91 base "
                "physical damage negation, compared with 100 on the rest here. The Golden Greatshield needs 34 "
                "Strength and the Gilded Greatshield needs 36.",
                (
                    "er:weapon:32290000", "er:weapon:32090000", "er:weapon:32230000", "er:weapon:32020000",
                    "er:weapon:32240000", "er:weapon:32250000", "er:weapon:32260000", "er:weapon:32270000",
                    "er:weapon:32280000",
                ),
            ),
            Chapter(
                "固定无战技的盾与防御反击", "Guard Counters with the Silver Mirrorshield and Icon Shield",
                "白银盾和神圣绘画盾的无战技固定，后者还会恢复血量。用右手兵器打防御反击时，曲剑护符能强化这一击，反弹硬露滴则奖励恰好迎上攻击的防御。",
                "The Silver Mirrorshield and Icon Shield are locked to No Skill. The latter restores HP. The "
                "Curved Sword Talisman boosts guard counters with your weapon, and the Deflecting Hardtear "
                "rewards a guard timed just as a hit lands.",
                ("er:weapon:31060000", "er:weapon:32140000", "er:accessory:2200", "er:goods:2011070"),
            ),
            Chapter(
                "突刺盾的破防和突进战灰", "Thrusting Shields for Breaking Guards",
                "下面几组战灰按突刺盾的适配范围来选。对手举盾时可用贯穿或突刺。想冲得更远就按住突击，想从下往上刺则选狩猎巨人。",
                "The next groups of Ashes are options for thrusting shields. Use Impaling Thrust or Piercing "
                "Fang against guards. Hold Charge Forth to close a longer gap or strike upward with Giant Hunt.",
                (
                    "er:gem:10100", "er:skill:101", "er:gem:10200", "er:skill:102", "er:gem:10500", "er:skill:105",
                    "er:gem:11600", "er:skill:116",
                ),
            ),
            Chapter(
                "突刺盾的连刺和下刺", "Thrusting Shields for Repeated and Plunging Attacks",
                "连击能接连突刺，鲜血征收还会回收血量。转啊转让兵器在身前旋转，风暴袭击则先借风跃起，再从上方刺下。",
                "Repeating Thrust strings several jabs together, while Blood Tax also restores HP. Spinning "
                "Weapon spins the weapon in front of you. Storm Assault lifts you into the air for a plunging "
                "thrust.",
                (
                    "er:gem:10900", "er:skill:109", "er:gem:10800", "er:skill:108", "er:gem:12000", "er:skill:120",
                    "er:gem:12200", "er:skill:122",
                ),
            ),
            Chapter(
                "突刺盾的魔力追击", "Magic Follow-Ups on Thrusting Shields",
                "辉剑圆阵和辉石魔砾都能接重攻击，跟上一记带魔力的突刺。对手散在身边时，重力能把他们拉近。",
                "Glintblade Phalanx and Glintstone Pebble both lead into a magic thrust with a strong attack. "
                "Use Gravitas to pull scattered foes closer.",
                ("er:gem:20000", "er:skill:200", "er:gem:20300", "er:skill:203", "er:gem:20900", "er:skill:209"),
            ),
            Chapter(
                "突刺盾的圣光与火焰", "Holy and Fire Attacks on Thrusting Shields",
                "神圣刀刃挥出光刃，还会给兵器附上圣属性。炎击和火焰穿刺都能接重攻击，想蓄力把火焰打向远处则选火焰枪。",
                "Sacred Blade launches a blade of light and adds holy damage to your weapon. Flaming Strike and "
                "Flame Skewer both have strong attack follow-ups. Charge Flame Spear to send fire farther ahead.",
                (
                    "er:gem:20100", "er:skill:201", "er:gem:21400", "er:skill:214", "er:gem:414000", "er:skill:4140",
                    "er:gem:417000", "er:skill:4170",
                ),
            ),
            Chapter(
                "突刺盾的冻雾、毒与失衡", "Mist, Poison and Stance Damage on Thrusting Shields",
                "寒气冻雾和毒雾能在前方留下一团雾。遇到已经中毒或腐败的敌人，双刺毒花能打出额外伤害。想更快让敌人失去平衡，可选岩石剑。",
                "Chilling Mist and Poisonous Mist leave a cloud in front of you. The Poison Flower Blooms Twice "
                "deals extra damage to a poisoned or rotting foe. Cragblade makes it easier to break an enemy’s "
                "stance.",
                (
                    "er:gem:22700", "er:skill:227", "er:gem:22800", "er:skill:228", "er:gem:505000", "er:skill:5050",
                    "er:gem:60700", "er:skill:607",
                ),
            ),
            Chapter(
                "突刺盾的雷击和火焰横扫", "Lightning and Sweeping Fire on Thrusting Shields",
                "落雷能从远处接连发动。瞬雷向前突进，雷电羊球能连续翻滚撞人。要同时打到前方多个敌人，可用红狮子火焰。",
                "Call down Thunderbolt repeatedly at range, rush forward with Blinkbolt or roll into enemies "
                "with Lightning Ram. Flame of the Redmanes spreads fire across a group in front of you.",
                (
                    "er:gem:21600", "er:skill:216", "er:gem:413000", "er:skill:4130", "er:gem:50400", "er:skill:504",
                    "er:gem:50500", "er:skill:505",
                ),
            ),
            Chapter(
                "突刺盾的踏地和踢击", "Stomps and Kicks on Thrusting Shields",
                "风暴足在脚下掀起气流。冻霜踏地把寒气铺向前方，神兽冻霜踏地还能蓄力。踢击适合对付举盾的敌人，裂石护符能强化踢击和踏地。",
                "Storm Stomp whips up wind at your feet. Hoarfrost Stomp spreads frost ahead, and Divine Beast "
                "Frost Stomp can be charged. Kick puts a guard off balance. The Shattered Stone Talisman "
                "strengthens kicks and stomps.",
                (
                    "er:gem:50200", "er:skill:502", "er:gem:50100", "er:skill:501", "er:gem:416000", "er:skill:4160",
                    "er:gem:50300", "er:skill:503", "er:accessory:8030",
                ),
            ),
            Chapter(
                "突刺盾的震地与咆哮", "Slams and Roars on Thrusting Shields",
                "坠落震击和黄金坠落震击都靠落地震开周围，荷莱·露的撼地则能再接一击。野兽咆哮能打到远处，悲恸惨叫在血量低时能给自己更强的攻击增益。",
                "Ground Slam and Golden Slam send out a shock as you land. Hoarah Loux's Earthshaker can strike "
                "twice. Beast's Roar reaches distant targets, while Shriek of Sorrow gives a bigger boost to "
                "your attack power when HP is low.",
                (
                    "er:gem:50600", "er:skill:506", "er:gem:50700", "er:skill:507", "er:gem:50900", "er:skill:509",
                    "er:gem:65200", "er:skill:652", "er:gem:419000", "er:skill:4190",
                ),
            ),
            Chapter(
                "突刺盾的单次强化和同伴增益", "Boosting a Hit or the Party with a Thrusting Shield",
                "决心或侍王骑士的决心能强化下一击。黄金树立誓兼顾同伴的攻防。对付死诞者时，圣律强化自己的兵器，共享圣律还能让同伴受益。",
                "Choose Determination or Royal Knight's Resolve for a single stronger hit. Golden Vow helps the "
                "party attack and defend. Against Those Who Live in Death, use Sacred Order on your own weapon "
                "or Shared Order to help allies too.",
                (
                    "er:gem:60000", "er:skill:600", "er:gem:60100", "er:skill:601", "er:gem:60300", "er:skill:603",
                    "er:gem:60400", "er:skill:604", "er:gem:60500", "er:skill:605",
                ),
            ),
            Chapter(
                "突刺盾的闪避和引敌", "Dodging and Drawing Foes with a Thrusting Shield",
                "碎步和猎犬步法方便绕到侧边，潜雾猛禽能借敌人的攻击跃起。想站稳挨过一击可选忍耐，需要引开人类敌人则用白影诱惑。",
                "Use Quickstep or Bloodhound’s Step to slip to one side. Raptor of the Mists sends you skyward "
                "when struck. Endure helps you stand your ground, while White Shadow's Lure distracts human foes.",
                (
                    "er:gem:80000", "er:skill:800", "er:gem:80100", "er:skill:801", "er:gem:80200", "er:skill:802",
                    "er:gem:70000", "er:skill:700", "er:gem:85000", "er:skill:850",
                ),
            ),
            Chapter(
                "防御强度、突刺反击和削精力", "Guard Boost, Thrust Counters and Stamina Damage",
                "大盾护符提高防御强度，珍珠盾护符偏重防御时的非物理减伤。重装可看铜绿圆碟。矛护符强化突刺反击，大槌护符则让举盾的对手付出更多精力。",
                "The Greatshield Talisman improves guard boost. The Pearl Shield Talisman helps block "
                "nonphysical damage. Verdigris Discus favors a heavy load. The Spear Talisman boosts thrust "
                "counters, while the Hammer Talisman costs a guarding foe more stamina.",
                (
                    "er:accessory:4100", "er:accessory:8090", "er:accessory:8210", "er:accessory:2060",
                    "er:accessory:2070",
                ),
            ),
            Chapter(
                "投掷、喷火和战技消耗", "Throws, Fire and Skill Costs",
                "锻造术护符强化投掷攻击。偏爱火球或火舌，可用带火破露滴提高火属性攻击力，火对蝎则要牺牲减伤率。两种壶碎片强化战技攻击，卡利亚徽章能省专注值。",
                "The Smithing Talisman enhances throwing attacks. For fireballs or jets of flame, the "
                "Flame-Shrouding Cracked Tear boosts fire attack power. The Fire Scorpion Charm trades "
                "protection for firepower. The two jar shards boost skill damage, while the Carian Filigreed "
                "Crest cuts FP costs.",
                (
                    "er:accessory:8110", "er:goods:11028", "er:accessory:2020", "er:accessory:1230",
                    "er:accessory:1231", "er:accessory:6020",
                ),
            ),
            Chapter(
                "持盾时的精力上限与恢复", "Stamina Capacity and Recovery",
                "一连挡下几击就耗尽精力，可用绿琥珀链坠系列提高上限。想在两次交锋之间更快回满，绿龟护符和双首龟护符加快的是恢复速度。",
                "If a string of blocks empties your stamina bar, the Viridian Amber Medallions raise its "
                "maximum. For a faster refill between exchanges, try the Green Turtle Talisman or the Two-Headed "
                "Turtle Talisman.",
                (
                    "er:accessory:1020", "er:accessory:1021", "er:accessory:1022", "er:accessory:7020",
                    "er:accessory:1150", "er:accessory:7030",
                ),
            ),
            Chapter(
                "防御后还要留力追击", "Saving Stamina for a Follow-up",
                "突进冲击推得越远，越要留意下次防御还剩多少精力。可在灵药圣杯瓶里放漫绿结晶露滴提高精力上限，或放涌绿结晶露滴加快恢复。打算精准防御后反击时，记得给反弹硬露滴留一格。",
                "Check how much stamina remains for a block after Shield Crash. Greenspill Crystal Tear "
                "raises the limit and Greenburst Crystal Tear speeds recovery. Save a slot in the Flask of "
                "Wondrous Physick for Deflecting Hardtear if you plan to time your guards.",
                ("er:goods:250", "er:goods:11001", "er:goods:11010", "er:goods:9115"),
            ),
            Chapter(
                "左手盾的魔法、祷告和坚盾油脂", "Spells and Grease for a Left-Hand Shield",
                "能附魔的左手盾可用魔力盾牌抵挡魔力，或用不变盾牌应对物理以外的属性与异常状态。坚盾油脂兼顾防御强度与魔力减伤，按辉石工匠的制作笔记【４】，用根脂、银色泪滴空壳和结晶木芽各一份制作。",
                "On a left-hand shield that accepts buffs, use Scholar's Shield against magic or Immutable "
                "Shield against nonphysical damage and ailments. Shield Grease improves guard boost and magic "
                "negation. Glintstone Craftsman's Cookbook [4] calls for one each of Root Resin, Silver Tear "
                "Husk and Crystal Bud.",
                (
                    "er:goods:1690", "er:goods:4470", "er:goods:6740", "er:goods:9340", "er:goods:20775",
                    "er:goods:20825", "er:goods:20750", "er:goods:8500",
                ),
            ),
            Chapter(
                "更换盾牌战灰与质变", "Changing a Shield’s Ash and Affinity",
                "有了砥石小刀，可在赐福给允许改装的盾换战灰。铁制砥石刀提供更多物理质变，灼热和神圣砥石刀可选火焰或雷电等属性，辉石与漆黑砥石刀可选寒冷或血等质变。实际选项随战灰而变。",
                "A Whetstone Knife lets you change Ashes on compatible shields at a site of grace. Iron adds "
                "physical affinities. Red-Hot and Sanctified Whetblades offer choices such as Fire and "
                "Lightning, while Glintstone and Black open up Cold and Blood. The Ash determines which options "
                "appear.",
                (
                    "er:goods:8590", "er:goods:8970", "er:goods:8971", "er:goods:8972", "er:goods:8973",
                    "er:goods:8974",
                ),
            ),
            Chapter(
                "普通锻造石与强化到 +25 的盾", "Smithing Stones for Shields That Reach +25",
                "钉墙盾和突刺盾都能强化到 +25，战技固定的流纹盾和熏烧盾也走这条路线。锻造石【１】到【８】每档负责三级，升到 +24 后用古龙岩锻造石完成最后一级。",
                "The Spiked Palisade Shield and thrusting shields reach +25. So do the Smithscript Shield and "
                "Smoldering Shield despite their fixed skills. Smithing Stones [1] through [8] cover three "
                "levels apiece. From +24, use an Ancient Dragon Smithing Stone.",
                (
                    "er:goods:10100", "er:goods:10101", "er:goods:10102", "er:goods:10103", "er:goods:10104",
                    "er:goods:10105", "er:goods:10106", "er:goods:10107", "er:goods:10140",
                ),
            ),
            Chapter(
                "失色锻造石与强化到 +10 的盾", "Somber Smithing Stones for Shields That Reach +10",
                "盘蛇盾、黑夜盾、白银盾、水母盾、黄金狮子盾、熔炉角盾、龙爪盾、黄金树大盾、神圣绘画盾、独眼盾、颜面盾、蚂蚁头盾和铜绿大盾用失色锻造石【１】到【９】，升 +10 时用古龙岩失色锻造石。",
                "Use Somber Smithing Stones [1] through [9] and a Somber Ancient Dragon Smithing Stone for +10. "
                "This path covers the Coil Shield, Shield of Night, Silver Mirrorshield, Jellyfish Shield, "
                "Golden Lion Shield, Crucible Hornshield, Dragonclaw Shield, Erdtree Greatshield, Icon Shield, "
                "One-Eyed Shield, Visage Shield, Ant's Skull Plate and Verdigris Greatshield.",
                (
                    "er:goods:10160", "er:goods:10161", "er:goods:10162", "er:goods:10163", "er:goods:10164",
                    "er:goods:10165", "er:goods:10166", "er:goods:10167", "er:goods:10200", "er:goods:10168",
                ),
            ),
            Chapter(
                "换盾后补买锻造石", "Restocking Stones for Another Shield",
                "把两种矿工的铃珠交给孪生老妪就能补买对应的锻造石。每套的前四颗依次解锁【１】与【２】至【７】与【８】，失色石矿工的铃珠【５】再解锁失色锻造石【９】。",
                "Give the miners’ bell bearings to the Twin Maiden Husks to buy stones for a new shield. The "
                "first four bearings in each series unlock pairs of grades from [1] and [2] through [7] and [8]. "
                "Somberstone Miner's Bell Bearing [5] adds Somber Smithing Stone [9].",
                (
                    "er:goods:8951", "er:goods:8952", "er:goods:8953", "er:goods:8954", "er:goods:8955",
                    "er:goods:8956", "er:goods:8957", "er:goods:8958", "er:goods:8959", "er:npc:160000",
                ),
            ),
        ),
    ),
    Collection(
        "whip-tricks", "软鞭与变形兵器", "Whips and Transforming Weapons",
        "软鞭剑能刺穿敌人，霍斯劳花瓣鞭能累积出血。诺克斯流体锤能像鞭子一样横扫，接着向下砸。",
        "The Urumi can pierce and Hoslow's Petal Whip builds up blood loss. Compare whips by moves and status "
        "effects, then try the Nox weapons that bend into lashes.",
        (
            Chapter(
                "软鞭和能刺的软鞭剑", "Whip and Urumi",
                "软鞭重 2，需要力气 8、灵巧 14，能在城墙监牢旁一带找到。想打出致命一击得换件兵器。软鞭剑需要力气 10、灵巧 19，能挥斩也能刺穿敌人，可从卡利亚城寨（正门）附近找起。",
                "The Whip weighs 2 and needs 8 Strength and 14 Dexterity. Look near the grace called Beside the "
                "Rampart Gaol. Keep another weapon handy for critical hits, which the Whip cannot land. The "
                "Urumi can cut or pierce, needs 10 Strength and 19 Dexterity, and can be found near Main Caria "
                "Manor Gate.",
                ("er:weapon:20000000", "er:weapon:20070000", "er:place:611010", "er:place:620024"),
            ),
            Chapter(
                "软鞭打出空当后换短剑", "Switching from a Whip to a Critical Hit",
                "普通软鞭能绕开防御，敌人也无法用格挡战技弹开它。若对手已经失去平衡，想上前打致命一击，可预先在另一武器栏放慈悲短剑，切过去再出手。短剑护符强化的是这一下。",
                "A Whip gets around a guard and resists parries. For a critical hit after a stance break, "
                "keep Misericorde in a second weapon slot and switch to it before striking. Dagger Talisman "
                "boosts the critical hit.",
                ("er:weapon:1030000", "er:skill:302", "er:accessory:2090", "er:goods:9104", "er:goods:9140"),
            ),
            Chapter(
                "出血鞭的需求和累积量", "Blood Loss and Attribute Requirements",
                "未强化的标准荆棘鞭需要力气 8、灵巧 16，出血累积量为 50。霍斯劳花瓣鞭需要力气 10、灵巧 20，累积量为 55。附近发生出血时，白面具和鲜血君王的欢愉都能提升攻击力。",
                "At +0 with Standard affinity, the Thorned Whip needs 8 Strength and 16 Dexterity and builds up "
                "50 blood loss. Hoslow's Petal Whip needs 10 and 20 respectively and builds up 55. White Mask "
                "and Lord of Blood's Exultation both reward blood loss nearby.",
                ("er:weapon:20050000", "er:weapon:20020000", "er:protector:680000", "er:accessory:2160"),
            ),
            Chapter(
                "霍斯劳家族与花瓣鞭线索", "The Hoslows and the Petal Whip",
                "小壶的支线把花瓣鞭和骑士狄亚罗斯联系在一起。想找另一位霍斯劳，可读鲜红书信，对照信中目标尤诺·霍斯劳的名字找地图上的委托标记。",
                "Jar-Bairn’s quest guide mentions the Petal Whip alongside Diallos. The Red Letter names another "
                "Hoslow, Juno, as the target of a Volcano Manor request. His name also marks the request on the "
                "map.",
                ("er:goods:8133", "er:npc:134700", "er:place:6508701", "er:npc:131400", "er:npc:122600"),
            ),
            Chapter(
                "火焰横扫和熔岩覆盖", "Flame Sweeps and Magma Pools",
                "用火焰巨人的追忆和 10000 卢恩可换巨人红发鞭，以火焰舞接连横扫。熔岩烛台鞭需要信仰 18，按住熔岩海能持续挥鞭，在身边洒下熔岩。",
                "Trade the Remembrance of the Fire Giant and 10,000 runes for the Giant's Red Braid and its "
                "sweeping Flame Dance. The Magma Whip Candlestick needs 18 Faith. Hold Sea of Magma to keep "
                "swinging and scatter magma around you.",
                ("er:weapon:20060000", "er:skill:1045", "er:goods:2961", "er:weapon:20030000", "er:skill:1006"),
            ),
            Chapter(
                "帕奇的委托与火焰配套", "Patches’ Request and Fire Boosts",
                "找熔岩烛台鞭可先看帕奇在火山官邸的支线，「给帕奇的信」指向“大角”忒拉格斯，可对照他的委托标记。偏重熔岩时看狂龙护符，想提高火属性攻击力可调配带火破露滴，火对蝎则要牺牲减伤率。",
                "For the candlestick, follow Patches’ lead at Volcano Manor. The Letter to Patches names Great "
                "Horned Tragoth. Check the request marker bearing his name. The Talisman of the Dread boosts "
                "magma. The Flame-Shrouding Cracked Tear boosts fire attacks, while the Fire Scorpion Charm "
                "trades protection for firepower.",
                (
                    "er:goods:8167", "er:npc:130900", "er:place:16000", "er:npc:134400", "er:place:392070",
                    "er:accessory:8170", "er:goods:11028", "er:accessory:2020",
                ),
            ),
            Chapter(
                "畸齿软鞭的毒和痛击", "Tooth Whip and Painful Strike",
                "在幽影之地的隐者河下游一带找畸齿软鞭。它需要灵巧 24，未强化时毒累积量为 66，痛击还能暂时减缓对手的精力恢复。蘑菇王冠和腐败眷属的欢愉看的是附近是否发生中毒或腐败。",
                "Look for the Tooth Whip near Recluses' River Downstream. It needs 24 Dexterity and has 66 "
                "poison buildup at +0. Painful Strike briefly slows the target’s stamina recovery. Mushroom "
                "Crown and Kindred of Rot's Exultation react to poisoning or rot nearby.",
                (
                    "er:weapon:20500000", "er:skill:5420", "er:place:690018", "er:protector:2010000",
                    "er:accessory:2170",
                ),
            ),
            Chapter(
                "变形兵器的横扫与下砸", "A Curved Sword and a Hammer That Bend",
                "诺克斯流体剑需要灵巧 15，流体化时剑身能像鞭子一样横扫。诺克斯流体锤需要力气 17，同名战技在横扫后还有一下重砸，可在黑夜神域一带找这把锤子。",
                "The Nox Flowing Sword needs 15 Dexterity. Flowing Form turns its blade into a sweeping lash. "
                "The Nox Flowing Hammer needs 17 Strength and adds a downward slam. Look for it near Night's "
                "Sacred Ground.",
                ("er:weapon:2080000", "er:weapon:11120000", "er:skill:1018", "er:place:120208"),
            ),
            Chapter(
                "可换战技的鞭子和踢击", "Whips with Replaceable Skills",
                "软鞭、软鞭剑、荆棘鞭和霍斯劳花瓣鞭原本就会踢击，无需先找战灰。踢击能打乱举盾敌人的架势，裂石护符强化踢击与踏地。下面的换技选择都针对这四件。",
                "The Whip, Urumi, Thorned Whip and Hoslow's Petal Whip start with Kick, so you can break a guard "
                "without first finding its Ash. The Shattered Stone Talisman boosts kicks and stomps. The skill "
                "swaps below apply to these four whips.",
                ("er:gem:50300", "er:skill:503", "er:accessory:8030"),
            ),
            Chapter(
                "换技与质变工具", "Tools for Skills and Affinities",
                "砥石小刀让你在赐福换战灰。铁制砥石刀增加物理质变选择，灼热、神圣、辉石和漆黑砥石刀分别拓展火与焰术、雷与神圣、魔力与寒冷、毒与血及神秘。能选哪些还要看战灰。",
                "Use the Whetstone Knife at a grace. Iron adds physical affinities, Red-Hot adds Fire and Flame "
                "Art, Sanctified adds Lightning and Sacred, Glintstone adds Magic and Cold, and Black adds "
                "Poison, Blood and Occult. The Ash still limits your choices.",
                (
                    "er:goods:8590", "er:goods:8970", "er:goods:8971", "er:goods:8972", "er:goods:8973",
                    "er:goods:8974",
                ),
            ),
            Chapter(
                "出血、毒与寒冷质变", "Blood, Poison or Cold Affinity",
                "霍斯劳花瓣鞭 +25 的基础出血累积量，标准为 55，血质变为 82。毒和寒冷都保留 50 出血，分别再加 95 毒或 105 冻伤。下列护符可分别补力气、灵巧或感应。",
                "At +25, Hoslow's Petal Whip has 55 base blood loss buildup with Standard and 82 with Blood. "
                "Poison and Cold keep 50 blood loss and add 95 poison or 105 frost respectively. The heirlooms "
                "below raise Strength, Dexterity or Arcane.",
                ("er:accessory:1060", "er:accessory:1070", "er:accessory:8020"),
            ),
            Chapter(
                "步法、潜雾和忍耐", "Footwork, Evasion and Poise",
                "碎步适合绕到侧面，猎犬步法能迅速拉开或缩短距离。想借来袭的一击腾空可试潜雾猛禽，要站住硬接则看忍耐。",
                "Circle a foe with Quickstep or change the gap with Bloodhound's Step. Raptor of the Mists uses "
                "an incoming hit to lift you into the air. Endure helps you stand your ground.",
                (
                    "er:gem:80000", "er:skill:800", "er:gem:80100", "er:skill:801", "er:gem:80200", "er:skill:802",
                    "er:gem:70000", "er:skill:700",
                ),
            ),
            Chapter(
                "踏地、冻伤和毒腐追击", "Stomps, Frostbite and a Poison Follow-Up",
                "风暴足在脚边起风，冻霜踏地把寒气铺开，神兽冻霜踏地还能蓄力。若对手已经中毒或腐败，可改用双刺毒花追击，另看狂怒神兽对风暴的强化。",
                "Storm Stomp stirs the air at your feet. Hoarfrost Stomp spreads frost and Divine Beast Frost "
                "Stomp can be charged. Against a poisoned or rotting target, try The Poison Flower Blooms Twice. "
                "Enraged Divine Beast strengthens storms.",
                (
                    "er:gem:50200", "er:skill:502", "er:gem:50100", "er:skill:501", "er:gem:416000", "er:skill:4160",
                    "er:gem:505000", "er:skill:5050", "er:accessory:8180",
                ),
            ),
            Chapter(
                "远处落雷和近身雷击", "Lightning at Range and Up Close",
                "落雷可以接连发动。想主动靠近时，瞬雷向前突进，雷电羊球能接着翻滚撞人。面对前方一片敌人，还可以用红狮子火焰铺开火势。",
                "Thunderbolt lets you call down repeated strikes. Blinkbolt closes the gap in a flash and "
                "Lightning Ram can keep rolling into foes. Flame of the Redmanes spreads fire across the space "
                "ahead.",
                (
                    "er:gem:21600", "er:skill:216", "er:gem:413000", "er:skill:4130", "er:gem:50400", "er:skill:504",
                    "er:gem:50500", "er:skill:505",
                ),
            ),
            Chapter(
                "跃起震地和贴身撼地", "Leaping Slams and Shockwaves",
                "坠落震击和黄金坠落震击都能跳向前方，以落地的冲击打到周围。荷莱·露的撼地直接敲击地面，还能再接一击。",
                "Ground Slam and Golden Slam take you forward before the impact catches nearby foes. Hoarah "
                "Loux's Earthshaker pounds the ground where you stand and allows a second blow.",
                ("er:gem:50600", "er:skill:506", "er:gem:50700", "er:skill:507", "er:gem:50900", "er:skill:509"),
            ),
            Chapter(
                "单次强化和团队增益", "One Big Hit or a Group Buff",
                "决心和侍王骑士的决心把威力留给下一击。黄金树立誓兼顾同伴的攻防，圣律和共享圣律则适合对付死诞者，后者还能照顾身边同伴。",
                "Determination and Royal Knight's Resolve build up your next hit. Golden Vow bolsters attack and "
                "defense for your group. Sacred Order and Shared Order help against Those Who Live in Death, "
                "with the latter extending to allies.",
                (
                    "er:gem:60000", "er:skill:600", "er:gem:60100", "er:skill:601", "er:gem:60300", "er:skill:603",
                    "er:gem:60400", "er:skill:604", "er:gem:60500", "er:skill:605",
                ),
            ),
            Chapter(
                "咆哮与引敌", "Roars and Lures",
                "野兽咆哮把声音打向远处，悲恸惨叫在血量低时提供更强的攻击增益。想引走人类敌人的注意力可用白影诱惑。咆哮链坠则用来强化咆哮。",
                "Beast’s Roar projects your voice at a distant target. Shriek of Sorrow gives a larger attack "
                "boost at low HP. White Shadow’s Lure distracts human foes, and the Roar Medallion strengthens "
                "roars.",
                (
                    "er:gem:65200", "er:skill:652", "er:gem:419000", "er:skill:4190", "er:gem:85000", "er:skill:850",
                    "er:accessory:2190",
                ),
            ),
            Chapter(
                "连续攻击和蓄力攻击", "Successive Hits or Charged Attacks",
                "连续命中时，两种带翼剑徽章和米莉森的义手能强化攻击，神皮襁褓能回血。双头剑护符看连击的最后一下，斧护符看蓄力攻击，调配灵药时也有对应的连刺和大刺破露滴。",
                "The Winged Sword Insignia, its rotten counterpart and Millicent's Prosthesis reward successive "
                "hits with more power. Godskin Swaddling Cloth restores HP on successive hits. Twinblade "
                "Talisman favors the last hit and Axe Talisman favors charged attacks. For a Physick, compare "
                "Thorny and Spiked Cracked Tears.",
                (
                    "er:accessory:2080", "er:accessory:2081", "er:accessory:1250", "er:accessory:5040",
                    "er:accessory:2120", "er:accessory:2130", "er:goods:11013", "er:goods:11014", "er:goods:250",
                ),
            ),
            Chapter(
                "给踏地蓄力还是给鞭子蓄力", "Charging a Stomp or a Whip Attack",
                "希望冻霜铺得更宽，可给软鞭换神兽冻霜踏地，按住战技蓄力。想加强这种蓄力战技可带葛孚雷的肖像。若习惯按住重攻击蓄力，再挥鞭出手，就选斧护符或大刺破露滴。",
                "Charge Divine Beast Frost Stomp to spread frost across a wider area. Godfrey Icon is for "
                "charged skills like this one. If you hold the heavy attack button for a whip strike instead, "
                "look to Axe Talisman or Spiked Cracked Tear.",
                ("er:accessory:3090",),
            ),
            Chapter(
                "战技消耗和贴身换招", "Skill Costs and Stamina",
                "频繁用战技时，卡利亚徽章能省专注值。战士壶碎片和亚历山大的碎片侧重战技攻击力，绿龟护符和双首龟护符则加快精力恢复，方便收鞭后再出手。",
                "Carian Filigreed Crest cuts FP costs for skills. Warrior Jar Shard and Shard of Alexander favor "
                "skill damage. The Green Turtle and Two-Headed Turtle Talismans help recover stamina between "
                "swings.",
                (
                    "er:accessory:6020", "er:accessory:1230", "er:accessory:1231", "er:accessory:1150",
                    "er:accessory:7030",
                ),
            ),
            Chapter(
                "出血和中毒油脂配方", "Blood and Poison Grease Recipes",
                "给能涂油的武器备一份根脂，添血蔷薇做出血油脂，换毒花做中毒油脂。要做附绳版，两种配方都再添一根绳索。制作方法分别见流浪战士的制作笔记【６】和【８】。",
                "For a weapon that accepts grease, mix one Root Resin with a Bloodrose for Blood Grease or a "
                "Poisonbloom for Poison Grease. Add one String for either drawstring version. See Nomadic "
                "Warrior's Cookbooks [6] and [8] respectively.",
                (
                    "er:goods:1440", "er:goods:1540", "er:goods:1460", "er:goods:1560", "er:goods:20775",
                    "er:goods:20723", "er:goods:20650", "er:goods:15400", "er:goods:9302", "er:goods:9388",
                ),
            ),
            Chapter(
                "右手附魔和结冰油脂", "Right-Hand Buffs and Freezing Grease",
                "右手持能附魔的鞭子时，血焰刀刃让出血在命中后继续累积，毒刃和结冰武器分别附毒和冻伤。也可备好工具皮袋，按辉石工匠的制作笔记【２】，用根脂和冰结晶木芽各一份制作结冰油脂。",
                "On a right-hand whip that accepts buffs, Bloodflame Blade keeps blood loss building after a "
                "hit. Poison Armament adds poison and Frozen Armament adds frost. With a Crafting Kit and "
                "Glintstone Craftsman's Cookbook [2], make Freezing Grease from one Root Resin and one Rimed "
                "Crystal Bud.",
                (
                    "er:goods:1470", "er:goods:20751", "er:goods:9345", "er:goods:8500", "er:goods:6320",
                    "er:goods:7230", "er:goods:4490",
                ),
            ),
            Chapter(
                "普通锻造石与可换技的鞭子", "Regular Stones for Customizable Whips",
                "自带踢击的四把鞭子都能强化到 +25。普通锻造石从【１】到【８】，每一档把强化上限再推高三级，到 +24 后，最后一级用古龙岩锻造石。",
                "The four whips that start with Kick reach +25. Each tier of Smithing Stone from [1] through [8] "
                "covers three levels, up to +24. Save an Ancient Dragon Smithing Stone for the final step.",
                (
                    "er:goods:10100", "er:goods:10101", "er:goods:10102", "er:goods:10103", "er:goods:10104",
                    "er:goods:10105", "er:goods:10106", "er:goods:10107", "er:goods:10140",
                ),
            ),
            Chapter(
                "失色锻造石与专用战技兵器", "Somber Stones for Unique Skills",
                "熔岩烛台鞭、巨人红发鞭、畸齿软鞭和两件诺克斯流体兵器的强化上限都是 +10。失色锻造石的编号对应 +1 到 +9，最后一级用古龙岩失色锻造石。",
                "The Magma Whip Candlestick, Giant's Red Braid, Tooth Whip and both Nox weapons reach +10. "
                "Somber Smithing Stone numbers match levels +1 through +9. A Somber Ancient Dragon Smithing "
                "Stone covers +10.",
                (
                    "er:goods:10160", "er:goods:10161", "er:goods:10162", "er:goods:10163", "er:goods:10164",
                    "er:goods:10165", "er:goods:10166", "er:goods:10167", "er:goods:10200", "er:goods:10168",
                ),
            ),
            Chapter(
                "补充两种锻造石的铃珠", "Bell Bearings for Both Stone Types",
                "把矿工的铃珠交给孪生老妪。普通与失色两套的前四颗分别补齐石头【１】至【８】，每颗管相邻两档。需要失色锻造石【９】时，再找失色石矿工的铃珠【５】。",
                "Give the miners’ bell bearings to the Twin Maiden Husks. In either series, each of the first "
                "four adds a pair of stone tiers from [1] through [8]. Somberstone Miner's Bell Bearing [5] adds "
                "Somber Smithing Stone [9].",
                (
                    "er:goods:8951", "er:goods:8952", "er:goods:8953", "er:goods:8954", "er:goods:8955",
                    "er:goods:8956", "er:goods:8957", "er:goods:8958", "er:goods:8959", "er:npc:160000",
                ),
            ),
        ),
    ),
    Collection(
        "sheathed-swords", "石鞘剑的光暗转换", "Changing the Stone-Sheathed Sword into Light or Darkness",
        "光明剑增强自身圣属性攻击，黑暗剑削弱敌人的圣属性防护。献剑后还能互换。",
        "Offer the Stone-Sheathed Sword to light or darkness. Use the skill on the Sword of Light to boost your "
        "holy attacks or the one on the Sword of Darkness to weaken enemy defenses against them. You can switch "
        "between the two swords.",
        (
            Chapter(
                "石鞘剑的拾取线索", "Where to Look for the Stone-Sheathed Sword",
                "在幽影之地找石鞘剑，可以从雾谷地下墓地或城底积水处附近查起。这两处是找剑的地标，到了祭坛先看提示要献上哪一把剑。",
                "Look for the Stone-Sheathed Sword around Fog Rift Catacombs or near Castle Watering Hole in the "
                "Realm of Shadow. Use these as landmarks. At an altar, check which sword the offering prompt "
                "names.",
                ("er:weapon:2540000", "er:place:40000", "er:place:690016"),
            ),
            Chapter(
                "石鞘剑的准备架式", "Square Off with the Blade Still Sheathed",
                "石鞘剑重 5，需要力气 16、灵巧 8，自带准备架式，战技固定。同名战灰可给别的适用直剑练这套动作。接轻攻击向上斩开防御，接重攻击向前突刺。蕾菈娜的浮雕坠饰适合摆好架式、稍等再出手。",
                "The Stone-Sheathed Sword weighs 5 and needs 16 Strength and 8 Dexterity. Square Off is fixed. "
                "Try its Ash on another compatible straight sword. A light attack cuts up through a guard, while "
                "a strong attack thrusts forward. Rellana's Cameo rewards holding the stance before striking.",
                ("er:gem:11500", "er:skill:115", "er:accessory:8220"),
            ),
            Chapter(
                "献剑之后还想用准备架式", "Keeping Square Off After an Offering",
                "可备一把长剑，它本身就会准备架式。若想给短剑或战鹰爪形剑用这套上斩和突刺，在赐福用砥石小刀把踢击或回旋斩换成准备架式。光明剑和黑暗剑都保留各自的专用战技。",
                "Keep a Longsword for its native Square Off. At a grace, use the Whetstone Knife to replace "
                "Kick on a Short Sword or Spinning Slash on a Warhawk’s Talon with Square Off. The Sword of "
                "Light and Sword of Darkness each keep their own skill.",
                (
                    "er:weapon:2000000", "er:weapon:2010000", "er:weapon:2240000",
                    "er:skill:503", "er:skill:103", "er:goods:8590",
                ),
            ),
            Chapter(
                "献给光明与光明剑的增益", "Offering a Sword to Light",
                "想换光明剑，石鞘剑和黑暗剑都能献给光明。战技「光明」让光线扫过周围，短时间内提升自己的圣属性攻击力。找光明剑时，可从劳弗下方的峡谷北方一带查起。",
                "Offer the Stone-Sheathed Sword or the Sword of Darkness to light for the Sword of Light. Its "
                "skill, Light, sweeps rays around you and briefly boosts your holy attack power. One lead for "
                "this sword is near Ravine North in Rauh Base.",
                ("er:weapon:2550000", "er:skill:5020", "er:place:690014", "er:place:69001"),
            ),
            Chapter(
                "献给黑暗与黑暗剑的减益", "Offering a Sword to Darkness",
                "把石鞘剑或光明剑献给黑暗就能换成黑暗剑。雾谷地下墓地一带也有这把剑的线索。战技「黑暗」暂时降低敌人的圣属性减伤率，本篇的同名祷告则能隐去身影。",
                "Offer the Stone-Sheathed Sword or the Sword of Light to darkness for the Sword of Darkness. Its "
                "trail also leads to Fog Rift Catacombs. The skill Darkness briefly reduces enemies’ holy damage "
                "negation. The base game incantation with the same name conceals you.",
                ("er:weapon:2560000", "er:skill:5030", "er:goods:6530"),
            ),
            Chapter(
                "换剑前的力气、灵巧和信仰", "Requirements for Light and Darkness",
                "光明剑和黑暗剑都重 4，需要力气 14、灵巧 11、信仰 24。比起石鞘剑，力气少用 2 点，灵巧多要 3 "
                "点，还得备好信仰。碎星的传说、义手剑士的传说和双指的传说分别补这三项，临时试招也可用瘤结晶露滴。",
                "Both swords weigh 4 and need 14 Strength, 11 Dexterity and 24 Faith. That’s 2 less Strength and "
                "3 more Dexterity than the sheathed sword, plus a Faith requirement. The Starscourge, "
                "Prosthesis-Wearer and Two Fingers Heirlooms raise those stats respectively. Try a knot crystal "
                "tear for a temporary boost.",
                (
                    "er:accessory:1060", "er:accessory:1070", "er:accessory:1090", "er:goods:11021", "er:goods:11022",
                    "er:goods:11024",
                ),
            ),
            Chapter(
                "物理攻击与圣属性攻击", "Physical and Holy Attack Power",
                "未强化时，石鞘剑的基础物理攻击力是 89，光明剑和黑暗剑则是物理与圣属性各 93。要强化圣属性攻击，可在灵药圣杯瓶里调入带圣破露滴，或用圣对蝎换取攻击力，代价是减伤率下降。",
                "At +0 the Stone-Sheathed Sword has 89 base physical attack power. The other two each start at "
                "93 physical and 93 holy. Mix the Holy-Shrouding Cracked Tear into your Flask of Wondrous "
                "Physick to enhance holy attacks, or trade some protection for power with the Sacred Scorpion "
                "Charm.",
                ("er:accessory:2030", "er:goods:11031", "er:goods:250"),
            ),
            Chapter(
                "黑暗剑削弱圣防后用什么追击", "Following Up After Darkness",
                "敌人的圣属性减伤率降低后，可以直接用黑暗剑继续砍。若敌人退远，可给备用长剑装神圣刀刃，挥出光刃后剑身也会暂时带圣属性。要换成光明剑的自我强化，需另作献剑选择。",
                "After lowering holy damage negation, keep attacking with the Sword of Darkness. For a "
                "retreating target, fit Sacred Blade to a spare Longsword. It sends out a blade of light "
                "and temporarily adds holy damage. Switching to Light requires another offering.",
                ("er:gem:20100", "er:skill:201"),
            ),
            Chapter(
                "战技伤害与专注值消耗", "Skill Damage and FP Costs",
                "常用准备架式突刺或挥剑放出光暗时，战士壶碎片和亚历山大的碎片都能强化战技攻击。若想少耗专注值，改看卡利亚徽章。",
                "For the thrust from Square Off or an attack with Light or Darkness, the Warrior Jar Shard and "
                "Shard of Alexander enhance skill damage. The Carian Filigreed Crest helps if you need to save "
                "FP.",
                ("er:accessory:1230", "er:accessory:1231", "er:accessory:6020"),
            ),
            Chapter(
                "三把剑的失色锻造石", "Somber Smithing Stones for All Three Swords",
                "三把剑都用失色锻造石【１】到【９】，最后用古龙岩失色锻造石升到 +10。按词条舍去小数，此时石鞘剑的基础物理攻击力为 218，光明剑与黑暗剑的基础物理和圣属性攻击力各为 227。",
                "Each sword uses Somber Smithing Stones [1] through [9] and a Somber Ancient Dragon Smithing "
                "Stone for +10. At +10, rounding down as in the entries, the sheathed sword has 218 base "
                "physical attack power. The Sword of Light and Sword of Darkness each have 227 physical and 227 "
                "holy.",
                (
                    "er:goods:10160", "er:goods:10161", "er:goods:10162", "er:goods:10163", "er:goods:10164",
                    "er:goods:10165", "er:goods:10166", "er:goods:10167", "er:goods:10200", "er:goods:10168",
                ),
            ),
            Chapter(
                "失色石矿工的铃珠与补给", "Buying Somber Stones with Bell Bearings",
                "把失色石矿工的铃珠交给孪生老妪，可按缺少的石头选铃珠。前四颗依次解锁【１】与【２】、【３】与【４】、【５】与【６】、【７】与【８】，第五颗解锁失色锻造石【９】。",
                "Bring Somberstone Miner's Bell Bearings to the Twin Maiden Husks. Match the bearing to the "
                "grade you need. The first four unlock [1] and [2], [3] and [4], [5] and [6], then [7] and [8]. "
                "The fifth unlocks Somber Smithing Stone [9].",
                (
                    "er:goods:8955", "er:goods:8956", "er:goods:8957", "er:goods:8958", "er:goods:8959",
                    "er:npc:160000",
                ),
            ),
        ),
    ),
)
