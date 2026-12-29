"""Thematic reading paths through the original game's canonical articles."""

from .topic_collection_model import Chapter, Collection


TRADITIONS: tuple[Collection, ...] = (
    Collection(
        "ancient-dragon-lightning", "古龙雷电祷告与武器", "Ancient Dragon Lightning Incantations and Weapons",
        "雷电枪适合远投，古龙雷枪适合近身下刺。灵巧高也能用古兰桑克斯的雷电掷出红雷。",
        "Lightning Spear strikes at range, the ancient dragons’ spear plunges down close, and the Bolt of Gransax "
        "hurls red lightning.",
        (
            Chapter(
                "龙信仰祷告书与碎石圣印记", "Dragon Cult Prayerbook and Gravel Stone Seal",
                "力气4、信仰10就能拿指头圣印记。信仰到15可用雷武器给右手可附魔的兵器附雷，17可蓄力投出雷电枪，"
                "18可换碎石圣印记加强龙信仰祷告，24可连续施放精准雷击。",
                "With 4 Strength, start with the Finger Seal at 10 Faith. At 15, Electrify Armament coats an "
                "eligible right-hand weapon. At 17, charge Lightning Spear. Switch to the Gravel Stone Seal "
                "at 18 to boost Dragon Cult incantations. At 24, chain Honed Bolt.",
                (
                    "er:goods:8864", "er:goods:6960", "er:goods:6900", "er:goods:6930", "er:weapon:34030000",
                    "er:weapon:34000000", "er:npc:135100", "er:npc:133000",
                ),
            ),
            Chapter(
                "雷击、带电与骑士雷电枪", "Lightning Strike, Electrocharge and Knight’s Lightning Spear",
                "雷击沿前方落下多道闪电。敌人贴身时，带电会间歇向周围放电。骑士雷电枪需36信仰，投枪时还有额外雷枪追击。克里斯托福也会召雷助战。",
                "Lightning Strike sends bolts across the ground ahead. Electrocharge pulses around you at close "
                "range. At 36 Faith, Knight’s Lightning Spear adds follow-up spears to the throw. Kristoff can call "
                "down lightning as a spirit ally.",
                ("er:goods:6920", "er:goods:2006920", "er:goods:2006900", "er:goods:256000"),
            ),
            Chapter(
                "古龙雷击、雷枪与兰斯桑克斯的刀", "Ancient Dragons’ Red Lightning and Glaive",
                "法姆·亚兹拉的古龙祷告书收录两招。古龙雷击要26信仰，向四周落雷。古龙雷枪要32信仰，朝地面下刺。想横扫前方，可改用40信仰的兰斯桑克斯的刀。",
                "The Ancient Dragon Prayerbook in Farum Azula covers two attacks. Call down strikes around you at 26 "
                "Faith or plunge a spear into the ground at 32. Lansseax’s Glaive sweeps across the front at 40 "
                "Faith.",
                (
                    "er:goods:8865", "er:goods:6910", "er:goods:6940", "er:goods:6950", "er:npc:904510600",
                    "er:place:13000",
                ),
            ),
            Chapter(
                "死龙追忆的两种祷告", "The Lichdragon’s Two Incantations",
                "菲雅的故事牵出死龙弗尔桑克斯。用追忆换的雷枪连刺两次，需要46信仰和一个记忆空格。死亡雷击在周围降雷，需要47信仰和两个空格。",
                "Fia’s story leads to Fortissax. His remembrance offers two successive spear strikes for 46 Faith "
                "and one memory slot, or Death Lightning around the caster for 47 Faith and two slots.",
                (
                    "er:goods:2960", "er:goods:6941", "er:goods:5040", "er:npc:904510000", "er:npc:132200",
                    "er:npc:110200",
                ),
            ),
            Chapter(
                "维克的龙雷与龙雷庇佑", "Vyke’s Dragonbolt and Dragonbolt Blessing",
                "维克的龙雷给右手武器附雷并提高装备重量上限。龙雷庇佑能弹开部分攻击、提高异常状态抗性。两者都会降低雷减伤率，对付雷电敌人时要当心。",
                "Vyke’s Dragonbolt electrifies the right-hand weapon and raises maximum equip load. Dragonbolt "
                "Blessing helps deflect attacks and improves status resistance. Both leave you more vulnerable to "
                "lightning.",
                ("er:goods:6970", "er:goods:6971", "er:npc:900000521", "er:npc:130400"),
            ),
            Chapter(
                "龙人士兵的冰雷与两把冰雷武器", "Dragonkin Soldiers and Frozen Lightning",
                "冰雷枪需要34信仰，向前铺开冰雷。龙鳞刀用冰雷剑强化刀身。龙戟自带的回旋斩能引出冰雷，同名通用战灰只提供斩击。两把武器的基础攻击都只有物理伤害。",
                "Frozen Lightning Spear spreads ice lightning ahead at 34 Faith. The Dragonscale Blade uses Ice "
                "Lightning Sword. The halberd’s own Spinning Slash adds ice lightning to the standard move. Both "
                "weapons start with physical attack alone.",
                (
                    "er:goods:6921", "er:npc:904650000", "er:npc:904650600", "er:weapon:9070000", "er:skill:1043",
                    "er:weapon:18140000", "er:skill:103", "er:gem:10300",
                ),
            ),
            Chapter(
                "古兰桑克斯的投枪与龙王岩剑", "Bolt of Gransax and Dragon King’s Cragblade",
                "古兰桑克斯的雷电要20力气、40灵巧，战技古雷电枪能蓄力远投。龙王的追忆加20000卢恩可换龙王岩剑，"
                "要18力气、37灵巧，雷云化身能冲向目标。若改换普拉顿桑克斯的凋亡，空中吐息要36信仰、三个记忆空格和62专注值。",
                "The Bolt of Gransax requires 20 Strength and 40 Dexterity for a chargeable ranged throw. The "
                "Dragonlord’s remembrance plus 20,000 runes buys the Cragblade. At 18 Strength and 37 Dexterity, "
                "close the gap with Thundercloud Form. Alternatively, Placidusax’s Ruin takes 36 Faith, three "
                "slots and 62 FP for a breath attack in the air.",
                (
                    "er:weapon:16090000", "er:skill:1049", "er:weapon:6040000", "er:skill:1026", "er:goods:2958",
                    "er:goods:7050", "er:npc:904520000",
                ),
            ),
            Chapter(
                "龙装大树守卫的大龙爪与龙爪盾", "Dragon Greatclaw and Dragonclaw Shield",
                "大龙爪需要30力气，配忍耐迎击。龙爪盾需要28力气，可用盾牌冲击边防边撞。两者基础攻击都带雷。另列两招对应的战灰，给其他适配武器或盾牌使用。",
                "The Dragon Greatclaw needs 30 Strength and comes with Endure. The Dragonclaw Shield needs 28 and "
                "lets you guard as you bash. Both have innate lightning attack. Each skill also has an Ash of War "
                "for other compatible armaments.",
                (
                    "er:weapon:23060000", "er:skill:700", "er:gem:70000", "er:weapon:32040000", "er:skill:300",
                    "er:gem:30000", "er:npc:903250600",
                ),
            ),
            Chapter(
                "异形龙防具与雷电骨灰", "Malformed Dragon Armour and Lightning Spirits",
                "异形龙铠重16，龙爪盾重13.5，两件合计29.5。想要雷电近战支援，也可以用亚兹拉的兽人的骨灰，召唤手持雷电武器的同伴。",
                "The Malformed Dragon Armor weighs 16 and the Dragonclaw Shield 13.5, for a combined 29.5. For "
                "close-range lightning support, Azula Beastman Ashes summon allies armed with lightning weapons.",
                (
                    "er:protector:260100", "er:protector:260000", "er:protector:260200", "er:protector:260300",
                    "er:goods:230000",
                ),
            ),
            Chapter(
                "风暴鹰斧与老将的义足", "Stormhawk Axe and Veteran’s Prosthesis",
                "风暴鹰斧靠雷电风暴在身边卷起雷电，基础攻击只有物理。老将的义足重4，平时就带雷攻，风暴踢击还能接跳跃攻击。",
                "The Stormhawk Axe starts with physical damage and calls up lightning with Thunderstorm. The "
                "Veteran’s Prosthesis weighs 4 and has innate lightning attack. Storm Kick can follow the initial "
                "strike with a leap.",
                (
                    "er:weapon:14140000", "er:skill:1186", "er:npc:133400", "er:goods:259000", "er:weapon:21120000",
                    "er:skill:1190", "er:npc:903050500",
                ),
            ),
            Chapter(
                "重力雷电与星兽半颚的攻击属性", "Gravity Bolt and the Fallingstar Beast Jaw",
                "重力雷电能连续打击远处目标。选雷属性武器时要看面板，星兽半颚的基础攻击是物理131、魔力85，雷攻击力为零。",
                "Gravity Bolt can strike a distant target repeatedly. Check the weapon’s damage types when building "
                "for lightning. The Fallingstar Beast Jaw starts with 131 physical attack, 85 magic and zero "
                "lightning.",
                ("er:weapon:23080000", "er:skill:1194", "er:npc:904680603"),
            ),
            Chapter(
                "落雷、雷击斩与移动战灰", "Thunderbolt, Lightning Slash and Mobile Skills",
                "落雷从远处劈向目标，雷击斩近身斩下后让武器暂时带雷。雷电羊球能连续翻滚，瞬雷能快速突进。每种战技旁都列出对应战灰，换装前先看适用武器。",
                "Thunderbolt strikes a distant target. Lightning Slash leaves the weapon electrified after a close "
                "hit. Lightning Ram lets you keep rolling, while Blinkbolt makes a quick dash. Check the paired Ash "
                "of War for compatible weapons.",
                (
                    "er:gem:21600", "er:skill:216", "er:gem:21700", "er:skill:217", "er:gem:50400", "er:skill:504",
                    "er:gem:413000", "er:skill:4130",
                ),
            ),
            Chapter(
                "死骑士的两种瞬雷与防具", "Death Knight Axes and Armour",
                "对斧重5.5，瞬雷后接回旋连击。长柄斧重11.5，突进后可跃起劈下。两把斧头各有专属战技，死骑士防具还能加强龙信仰祷告与战技。",
                "The twin axes weigh 5.5 and follow Blinkbolt with a spinning attack. The longhaft axe weighs 11.5 "
                "and can leap into a downward chop. Each has its own skill. Death Knight armour boosts Dragon Cult "
                "incantations and skills.",
                (
                    "er:weapon:14510000", "er:skill:5130", "er:weapon:15500000", "er:skill:5140",
                    "er:npc:905070400", "er:protector:5200000", "er:protector:5200100", "er:protector:5200200",
                    "er:protector:5200300",
                ),
            ),
            Chapter(
                "龙飨女巫、花岩槌与古龙恩泽", "The Priestess, Flowerstone Gavel and Ancient Dragon’s Blessing",
                "花岩槌的花之龙雷能降低目标的雷减伤率。古龙恩泽用于自保，芙柔桑克斯的龙雷需52信仰，可保护附近同伴。卸下防具用女巫心脏变身后，再用心脏能强化龙信仰祷告。",
                "Flower Dragonbolt lowers a target’s lightning defence. Ancient Dragon’s Blessing protects you, "
                "while Florissax’s Dragonbolt also helps nearby allies at 52 Faith. Remove armour to transform with "
                "the Priestess Heart, then use it again to boost Dragon Cult incantations.",
                (
                    "er:weapon:11500000", "er:skill:5380", "er:npc:140600", "er:goods:2002100", "er:goods:2006910",
                    "er:goods:2002020", "er:goods:2215000",
                ),
            ),
            Chapter(
                "贝勒的心脏与龙飨祷告", "Bayle’s Heart and Dragon Communion",
                "在龙飨大祭坛用贝勒的心脏选祷告。贝勒的残虐要49感应，咆哮攻击四周。贝勒的焰雷要53感应，"
                "用龙爪砸下。两招各占两格。若用龙飨印记，除感应外还要10信仰。",
                "Offer the Heart of Bayle at the Grand Altar of Dragon Communion. Bayle’s Tyranny unleashes a "
                "roar at 49 Arcane. Bayle’s Flame Lightning slams down a claw at 53. Both take two slots. "
                "The Dragon Communion Seal also requires 10 Faith.",
                (
                    "er:goods:2008011", "er:goods:2007000", "er:goods:2007010", "er:weapon:34080000",
                    "er:npc:905120000", "er:npc:905370600",
                ),
            ),
            Chapter(
                "普通龙心脏与一格吐息", "Dragon Hearts and Single-Slot Breaths",
                "手里只有普通龙心脏时，可先到龙飨教堂或大龙飨教堂查看祭坛。信仰15、感应12就能施放龙焰或龙冰，"
                "各占一格，起手分别用28和36专注值。两招都能蓄力延长吐息。",
                "Take ordinary Dragon Hearts to the Church or Cathedral of Dragon Communion. At 15 Faith and "
                "12 Arcane, Dragonfire and Dragonice each take one slot and start at 28 and 36 FP respectively. "
                "Charge either breath to sustain it.",
                ("er:goods:10060", "er:goods:7000", "er:goods:7020", "er:place:610008", "er:place:640002"),
            ),
            Chapter(
                "龙飨女巫的支线与岩石心脏", "The Priestess’s Quest and the Rock Heart",
                "追查女巫的不同结局时，可对照黑色浓浆和休里耶的秘药。女巫心脏加强龙信仰祷告，岩石心脏则加强龙飨祷告。想用贝勒的祷告时，应看后者和感应需求。",
                "Black Syrup and Thiollier’s Concoction are clues to the priestess’s different outcomes. The "
                "Priestess Heart boosts Dragon Cult incantations. The Rock Heart boosts Dragon Communion "
                "incantations, the group to check for Bayle’s Arcane-based spells.",
                (
                    "er:goods:2002010", "er:goods:2008202", "er:goods:2002140", "er:goods:2008019", "er:npc:141900",
                    "er:accessory:8020", "er:place:684000",
                ),
            ),
            Chapter(
                "猎龙大刀、龙洞与埃贡的召唤记号", "Dragon-Hunter’s Great Katana, Dragon’s Pit and Igon’s Sign",
                "从龙洞与古龙人查找猎龙大刀。它需要15力气、20灵巧，伤龙斩能蓄力。向尖刺山顶追击贝勒时，埃贡的勾指能让他的召唤记号出现。",
                "Look up Dragon’s Pit and the Ancient Dragon-Man for the great katana. It needs 15 Strength and 20 "
                "Dexterity and can charge Dragonwound Slash. Igon’s Furled Finger reveals his summon sign for the "
                "fight with Bayle on Jagged Peak.",
                (
                    "er:weapon:66510000", "er:skill:5000", "er:place:43010", "er:npc:140700", "er:npc:140300",
                    "er:goods:2008003", "er:place:68500", "er:npc:905580600", "er:place:685002",
                ),
            ),
            Chapter(
                "埃贡的大弓、贯穿射击与猎龙战灰", "Igon’s Greatbow, Through and Through and Drake Hunt",
                "埃贡的大弓需23力气、16灵巧，重12.5。贯穿射击侧重贯穿目标，埃贡的猎龙则以咆哮加强射击。一根粗大兽骨可做五支大箭，附箭羽版再加一根拨风羽毛。",
                "Igon’s Greatbow needs 23 Strength and 16 Dexterity and weighs 12.5. Through and Through pierces "
                "targets, while Igon’s Drake Hunt adds a roar to power up the shot. One Hefty Beast Bone makes five "
                "great arrows. Add a Flight Pinion to fletch them.",
                (
                    "er:weapon:42500000", "er:skill:400", "er:gem:40000", "er:skill:4210", "er:gem:548000",
                    "er:goods:9308", "er:weapon:51060000", "er:weapon:51050000", "er:goods:15341", "er:goods:15060",
                ),
            ),
            Chapter(
                "埃贡的防具与铃珠", "Igon’s Armour and Bell Bearing",
                "埃贡铠甲由普通款换成轻装款，重量从8降到7.7，头盔从3.3降到3。背大弓时可先从这两处减轻负重，另有臂甲与腰巾可搭配。",
                "Altering Igon’s armour cuts its weight from 8 to 7.7. His helm drops from 3.3 to 3. Lighten those "
                "two pieces to make room for a greatbow before adding the gauntlets and loincloth.",
                (
                    "er:protector:5100100", "er:protector:5101100", "er:protector:5100000", "er:protector:5101000",
                    "er:protector:5100200", "er:protector:5100300", "er:goods:2008907",
                ),
            ),
            Chapter(
                "龙骑士头盔与铠甲的轻装款", "Lighter Drake Knight Helm and Armour",
                "龙骑士铠甲从9.2减到8.3，头盔从4减到3.6。两件都换成轻装款可省下1.3的重量，仍能保留臂甲和腿甲。",
                "The Drake Knight chest piece drops from 9.2 to 8.3 and the helm from 4 to 3.6. Altering both saves "
                "1.3 in equip load while keeping the gauntlets and greaves.",
                (
                    "er:protector:60100", "er:protector:61100", "er:protector:60000", "er:protector:61000",
                    "er:protector:60200", "er:protector:60300",
                ),
            ),
            Chapter(
                "伤龙油脂、龙飨油脂与龙飨鱼叉", "Dragonwound Grease, Dragon Communion Grease and Harpoons",
                "伤龙油脂用根脂、野兽血液、碎石各一份。龙飨油脂用瘤脂和尖锐碎石各一份。远处对龙投掷的鱼叉，每支要两块尖锐碎石、一根粗大兽骨和两条绳索。",
                "Dragonwound Grease uses one each of Root Resin, Beast Blood and Gravel Stone. Dragon Communion "
                "Grease uses one Knot Resin and one Sharp Gravel Stone. For a harpoon to throw at dragons, use two "
                "Sharp Gravel Stones, one Hefty Beast Bone and two strings.",
                (
                    "er:goods:9403", "er:goods:1480", "er:goods:15030", "er:goods:2009331", "er:goods:2001480",
                    "er:goods:2001710", "er:goods:2020034",
                ),
            ),
            Chapter(
                "龙飨肉块与逆鳞肉块", "Dragon Communion Flesh and Dragonscale Flesh",
                "两种肉块都能提升生命力、耐力、力气和灵巧，但血量会慢慢减少。做一份龙飨肉块需要五颗拉答果实和野兽肉块、尖锐碎石、龙热花各一份。",
                "Both raise Vigor, Endurance, Strength and Dexterity while gradually draining HP. Dragon Communion "
                "Flesh takes five Rada Fruits, one Lump of Flesh, one Sharp Gravel Stone and one Dragon’s "
                "Calorbloom.",
                ("er:goods:2009307", "er:goods:2001100", "er:goods:2001105", "er:goods:15020", "er:goods:2020023"),
            ),
            Chapter(
                "雷电调香瓶与火花战灰", "Lightning Perfume Bottle and Spark Skills",
                "雷电调香瓶重1，需要16灵巧、14信仰，基础雷攻击力为118。贴身踢击可破防。另看调香瓶战灰，四面火花香在身边散开，串联火花香向前连续爆开。",
                "The Lightning Perfume Bottle weighs 1, needs 16 Dexterity and 14 Faith, and starts with 118 "
                "lightning attack. Kick can break a guard. For perfume skills, Wall of Sparks covers your "
                "surroundings, while Rolling Sparks sets off explosions ahead.",
                (
                    "er:weapon:61530000", "er:skill:503", "er:gem:50300", "er:skill:4040", "er:gem:404000",
                    "er:skill:4050", "er:gem:405000", "er:accessory:2220",
                ),
            ),
            Chapter(
                "雷伤、蓄力与战技消耗", "Lightning Damage, Charged Attacks and Skill Cost",
                "雷对蝎能提高雷攻击力，但会降低物理减伤率。带雷破露滴提供临时增益。常用蓄力招式可选葛孚雷的肖像，频繁使用战技可用卡利亚徽章节约专注值。",
                "The Lightning Scorpion Charm boosts lightning at the cost of physical defence. The "
                "Lightning-Shrouding Cracked Tear gives a temporary boost. Godfrey Icon favours charged spells and "
                "skills, while the Carian Filigreed Crest cuts skill FP costs.",
                (
                    "er:accessory:2010", "er:goods:11030", "er:accessory:3090", "er:accessory:6020",
                    "er:accessory:1230", "er:accessory:1231",
                ),
            ),
            Chapter(
                "祷告威力、信仰与施法速度", "Incantation Power, Faith and Casting Speed",
                "两种立誓布加强祷告。信仰不足时可选双指的传说或调配信仰瘤结晶露滴。拉达冈的肖像缩短施法时间，亲爱的星尘提速的代价是受到更多伤害。",
                "The Canvas Talismans boost incantations. Two Fingers Heirloom or the Faith-knot Crystal Tear can "
                "help meet a Faith requirement. Radagon Icon shortens casting time. Beloved Stardust speeds up "
                "casting but increases damage taken.",
                (
                    "er:accessory:3040", "er:accessory:3050", "er:accessory:1090", "er:goods:11024",
                    "er:accessory:3070", "er:accessory:8190",
                ),
            ),
            Chapter(
                "雷属性质变与武器强化", "Lightning Affinity and Weapon Upgrades",
                "换战灰要用砥石小刀。取得神圣砥石刀后，适配的战灰可选雷电质变。普通武器最后一级用古龙岩锻造石升至＋25，特殊武器用古龙岩失色锻造石升至＋10。",
                "Use the Whetstone Knife to change Ashes of War. The Sanctified Whetblade adds Lightning affinity to "
                "compatible choices. The final upgrade takes an Ancient Dragon Smithing Stone for regular weapons at "
                "+25 or its somber counterpart for special weapons at +10.",
                ("er:goods:8590", "er:goods:8972", "er:goods:10140", "er:goods:10168"),
            ),
            Chapter(
                "雷油脂与龙雷油脂", "Lightning Grease and Dragonbolt Grease",
                "雷油脂用根脂和雷电花各一份，龙雷油脂改用瘤脂和黄雷电花。各自再加一条绳索就能做附绳版，便于交战时快速涂抹。",
                "Lightning Grease takes one Root Resin and one Fulgurbloom. Dragonbolt Grease uses Knot Resin and "
                "Yellow Fulgurbloom instead. Add a string to either recipe for a drawstring version that goes on "
                "quickly in combat.",
                (
                    "er:goods:9400", "er:goods:1410", "er:goods:1510", "er:goods:20775", "er:goods:20652",
                    "er:goods:15400", "er:goods:2009328", "er:goods:2001410", "er:goods:2001510",
                    "er:goods:2020004",
                ),
            ),
            Chapter(
                "兽骨雷箭与弩箭", "Lightningbone Arrows and Bolts",
                "每批十支都要一朵雷电花。弓箭用三根细小兽骨，附箭羽版另加一根拨风羽毛。弩箭只用两根细小兽骨。",
                "A batch of ten takes one Fulgurbloom. Arrows use three Thin Beast Bones, plus a Flight Pinion for "
                "the fletched version. Crossbow bolts use only two bones.",
                ("er:weapon:50210000", "er:weapon:50200000", "er:weapon:52110000", "er:goods:15340"),
            ),
            Chapter(
                "雷电壶、附绳雷电壶与古龙雷电壶", "Lightning Pots, Roped Pots and Ancient Dragonbolt Pots",
                "龟裂壶里放一份蘑菇和一朵雷电花就能做雷电壶，加绳索可向身后投掷。古龙雷电壶要用仪式壶，材料是两份蘑菇、一朵雷电花和一块碎石。",
                "A Lightning Pot takes a Cracked Pot, a mushroom and a Fulgurbloom. Add string to throw it behind "
                "you. An Ancient Dragonbolt Pot uses a Ritual Pot, two mushrooms, a Fulgurbloom and a Gravel Stone.",
                (
                    "er:goods:9401", "er:goods:320", "er:goods:420", "er:goods:9500", "er:goods:20760",
                    "er:goods:9402", "er:goods:321", "er:goods:9501", "er:goods:20855",
                ),
            ),
            Chapter(
                "红雷壶与两种大壶", "Red Lightning Pots and Hefty Pots",
                "红雷壶用仪式壶装红肉蘑菇和红雷花各一份。大龟裂壶要放三份红肉蘑菇，再加两朵黄雷电花做大雷电壶，或两朵红雷花做大红雷壶。",
                "A Red Lightning Pot uses a Ritual Pot with one Redflesh Mushroom and one Red Fulgurbloom. A Hefty "
                "Cracked Pot takes three mushrooms and two blooms. Choose yellow for Hefty Lightning Pots or red for "
                "Hefty Red Lightning Pots.",
                (
                    "er:goods:2009324", "er:goods:2000700", "er:goods:2009311", "er:goods:2000320",
                    "er:goods:2009322", "er:goods:2000690", "er:goods:2009500", "er:goods:2020002",
                    "er:goods:2020008", "er:goods:2020032",
                ),
            ),
            Chapter(
                "投壶护符与头罩", "Talismans and Headgear for Throwing Pots",
                "友好壶是护符，壶头罩和大壶头罩占用头部防具栏。常带雷电壶作远程补充时，可从这两个装备栏提高投壶威力。",
                "Companion Jar uses a talisman slot. Jar and Greatjar occupy the head slot. These give you two ways "
                "to improve throwing pot damage when you carry lightning pots for ranged attacks.",
                ("er:accessory:2210", "er:protector:1120000", "er:protector:5320000"),
            ),
            Chapter(
                "雷防护与雷龙徽护符", "Lightning Fortification and Boltdrake Talismans",
                "雷防护只要10信仰。黄金雷防护要24信仰，还能保护附近同伴。没有空余记忆空格时，可按手头的强化等级选雷龙徽护符。",
                "Lightning Fortification needs only 10 Faith. Golden Lightning Fortification needs 24 and also "
                "protects nearby allies. If your memory slots are full, equip the best Boltdrake Talisman you have.",
                (
                    "er:goods:6470", "er:goods:7903", "er:accessory:4030", "er:accessory:4031", "er:accessory:4032",
                    "er:accessory:7110",
                ),
            ),
            Chapter(
                "龙塔盾、龙爪盾与珍珠龙徽护符", "Dragon Shields and Pearldrake Talismans",
                "龙塔盾重16.5，基础防御时的雷减伤率为55。龙爪盾重13.5，雷减伤率为76。遇到多种属性攻击时，可以选珍珠龙徽护符，一并提高物理以外的减伤率。",
                "The Dragon Towershield weighs 16.5 and starts with 55 lightning damage negation while guarding. The "
                "Dragonclaw Shield weighs 13.5 and has 76. For a mix of incoming elements, a Pearldrake Talisman "
                "improves non-physical damage negation.",
                (
                    "er:weapon:32000000", "er:accessory:4050", "er:accessory:4051", "er:accessory:4052",
                    "er:accessory:7130",
                ),
            ),
            Chapter(
                "抗雷肝脏干与抗雷腌制肝", "Lightningproof Dried and Pickled Livers",
                "抗雷肝脏干用三颗罗亚果实、一份野兽肝和一朵雷电花。腌制版改用三颗拉答果实、一份野兽肝、一份蝎子肝和一朵黄雷电花。",
                "For a dried liver, use three Rowa Fruits, one Beast Liver and one Fulgurbloom. The pickled version "
                "takes three Rada Fruits, one Beast Liver, one Scorpion Liver and one Yellow Fulgurbloom.",
                (
                    "er:goods:1170", "er:goods:20720", "er:goods:15010", "er:goods:2009304", "er:goods:2001140",
                    "er:goods:2020001", "er:goods:2015030",
                ),
            ),
        ),
    ),
    Collection(
        "carian-glintblades", "卡利亚辉剑与剑术魔法", "Carian Glintblades and Sword Sorceries",
        "魔法辉剑延迟发射，辉剑圆阵迎敌齐射，卡利亚迅剑贴身连斩。",
        "Magic Glintblade fires after a delay, Glintblade Phalanx attacks approaching foes, and Carian Slicer chains "
        "quick cuts at close range.",
        (
            Chapter(
                "魔法辉剑、魔法三辉剑与辉剑杖", "Magic Glintblade, Glintblade Trio and Their Staff",
                "有6力气、14智力时，就能拿辉石杖花12专注值布下魔法辉剑。灵巧到12、智力到22可换卡利亚辉剑杖加强辉剑魔法。"
                "魔法三辉剑要28智力、19专注值，也能先布置再出剑。",
                "With 6 Strength and 14 Intelligence, a Glintstone Staff can cast Magic Glintblade for 12 FP. "
                "At 12 Dexterity and 22 Intelligence the Carian Glintblade Staff boosts these sorceries. Glintblade Trio also "
                "lets you move before the blades fire, at 28 Intelligence and 19 FP.",
                ("er:goods:4390", "er:goods:2004310", "er:weapon:33170000", "er:weapon:33000000"),
            ),
            Chapter(
                "辉剑圆阵、卡利亚圆阵与巨剑阵", "Glintblade, Carian and Greatblade Phalanxes",
                "辉剑圆阵要22智力，适合提前布阵等敌人靠近。卡利亚圆阵增加剑数，要34智力。巨剑阵换成大剑，要29智力，每次消耗30专注值。",
                "Glintblade Phalanx needs 22 Intelligence and waits for an enemy to approach. Carian Phalanx adds "
                "more blades at 34 Intelligence. Greatblade Phalanx uses larger swords at 29 Intelligence and costs "
                "30 FP.",
                ("er:goods:4300", "er:goods:4301", "er:goods:4302"),
            ),
            Chapter(
                "王室卷轴与近身剑术魔法", "Royal House Scroll and Melee Sorceries",
                "王室卷轴收录辉剑圆阵和卡利亚迅剑。迅剑要14智力，每次只花4专注值，适合连斩。"
                "另学的卡利亚大剑要24智力、12专注值，横扫前方。卡利亚贯刺要27智力、17专注值，可蓄力直刺。"
                "想加强这类剑术魔法，卡利亚辉石杖要6力气、8灵巧、24智力。",
                "The Royal House Scroll covers Glintblade Phalanx and Carian Slicer. At 14 Intelligence, "
                "Slicer chains cuts for 4 FP each. Learn Carian Greatsword separately for a sweep at 24 "
                "Intelligence and 12 FP, or charge Carian Piercer at 27 Intelligence and 17 FP. The Carian "
                "Glintstone Staff boosts sword sorceries at 6 Strength, 8 Dexterity and 24 Intelligence.",
                (
                    "er:goods:8851", "er:goods:4440", "er:goods:4430", "er:goods:4450", "er:weapon:33210000",
                    "er:npc:131600", "er:npc:133000",
                ),
            ),
            Chapter(
                "亚杜拉的月光剑与冰冷魔法", "Adula’s Moonblade and Cold Sorceries",
                "亚杜拉的月光剑要32智力，一次横扫还能送出冰冷剑气。远处单个目标可用辉石冰块，想在一片区域累积冻伤可用冰雾。雪魔女尖帽能强化冰冷魔法。",
                "At 32 Intelligence, Adula’s Moonblade sends an icy wave beyond the sweep. Glintstone Icecrag "
                "targets a distant foe, while Freezing Mist builds frostbite across an area. The Snow Witch Hat "
                "boosts cold sorceries.",
                (
                    "er:goods:4431", "er:npc:904502601", "er:goods:4400", "er:goods:4420", "er:protector:1010000",
                    "er:protector:1010100", "er:protector:1010300", "er:protector:1011100",
                ),
            ),
            Chapter(
                "辉剑圆阵战灰与罗杰尔刺剑", "Glintblade Phalanx on Weapons and Rogier’s Rapier",
                "战技版辉剑圆阵出剑后能按重攻击衔接突刺。罗杰尔刺剑需要8力气、17灵巧，能更换战灰。"
                "想在施法间隙连续突刺可选连击，想连刺时回血可换鲜血征收。",
                "Follow the Glintblade Phalanx skill with a heavy thrust. Rogier’s Rapier needs 8 Strength "
                "and 17 Dexterity. Between spells, use Repeating Thrust for several stabs or switch to Blood Tax "
                "to recover HP as you strike.",
                (
                    "er:gem:20000", "er:skill:200", "er:weapon:5030000", "er:skill:109", "er:gem:10900",
                    "er:npc:132500", "er:gem:10800", "er:skill:108",
                ),
            ),
            Chapter(
                "魔法剑士防具与战技加成", "Spellblade Attire and Skill Damage",
                "罗杰尔的魔法剑士防具有助于加强辉石魔法类战技。旅行装有普通与轻装两款，尖帽、手套和长裤也能单独搭配，适合以武器战技为主的魔法剑士。",
                "Rogier’s Spellblade set boosts glintstone sorcery skills. The travelling attire comes in standard "
                "and altered forms. Mix the hat, gloves and trousers into an outfit built around weapon skills.",
                (
                    "er:protector:130100", "er:protector:131100", "er:protector:130000", "er:protector:130200",
                    "er:protector:130300",
                ),
            ),
            Chapter(
                "骑士剑与三种蓄力大剑战技", "Knight’s Sword and Three Charged Sword Skills",
                "卡利亚骑士剑要18智力，自带伟哉卡利亚，能分段蓄力劈下。卡利亚大剑另有战灰版，可蓄力横扫。尊矣卡利亚先下劈，再次发动还能补横扫。",
                "The Carian Knight’s Sword needs 18 Intelligence and comes with Carian Grandeur, a downward cut with "
                "multiple charge levels. The Carian Greatsword skill charges a sweep. Carian Sovereignty opens with "
                "a chop and can follow with a sweep.",
                (
                    "er:weapon:2180000", "er:skill:218", "er:gem:21800", "er:skill:219", "er:gem:21900",
                    "er:skill:4180", "er:gem:418000",
                ),
            ),
            Chapter(
                "卡利亚魔法剑与两把特大剑", "Carian Sorcery Sword and Two Colossal Swords",
                "卡利亚魔法剑要16智力，用重攻击施放魔法，战技是贯穿。穆利缇尔的骑士剑和山妖骑士剑都要20力气、18智力，前者唤出巨剑阵，后者用山妖咆哮震开近敌。",
                "The Carian Sorcery Sword needs 16 Intelligence. Its heavy attack casts sorceries and its skill is "
                "Impaling Thrust. Both colossal swords need 20 Strength and 18 Intelligence. Moonrithyll’s summons "
                "Tremendous Phalanx, while the Troll Knight’s Sword uses Troll’s Roar.",
                (
                    "er:weapon:2530000", "er:skill:101", "er:gem:10100", "er:weapon:4540000", "er:skill:5550",
                    "er:npc:143200", "er:weapon:4110000", "er:skill:653", "er:gem:65300", "er:npc:904600520",
                ),
            ),
            Chapter(
                "卡利亚式奉还与盾牌反击", "Carian Retaliation and Shield Attacks",
                "魔法版卡利亚式奉还要17智力，消去来袭魔法或祷告并转成辉剑。战灰版装在适配盾牌上。卡利亚突刺盾重10.5，想持盾进攻可用它的盾牌攻击。",
                "Carian Retaliation costs 8 FP at 17 Intelligence and turns incoming spells into glintblades. Its "
                "Ash of War goes on compatible shields. For a more aggressive guard, the Carian Thrusting Shield "
                "weighs 10.5 and comes with Shield Strike.",
                (
                    "er:goods:4640", "er:skill:305", "er:gem:30500", "er:weapon:31190000", "er:weapon:62510000",
                    "er:skill:8000", "er:gem:800000",
                ),
            ),
            Chapter(
                "穆格拉姆与卡利亚骑士防具", "Moongrum and Carian Knight Armour",
                "卡利亚骑士盾和卡利亚突刺盾都需15智力，前者重4.5，后者重10.5。搭配穆格拉姆一系的骑士防具时，把铠甲从普通款换成轻装款可将重量从10.4减到9.7。",
                "Both Carian shields require 15 Intelligence. The Knight’s Shield weighs 4.5 and the Thrusting "
                "Shield weighs 10.5. For a set like Moongrum’s, altering the chest piece cuts its weight from 10.4 "
                "to 9.7.",
                (
                    "er:protector:980100", "er:protector:981100", "er:protector:980000", "er:protector:980200",
                    "er:protector:980300", "er:npc:135900",
                ),
            ),
            Chapter(
                "剑士盾牌的魔力减伤率", "Magic Defence for Sword Users",
                "卡利亚骑士盾的基础魔力减伤率为71，卡利亚突刺盾为64。侧重抵挡魔法时也能比较狼徽章盾的63、杜鹃大盾的70和白银盾的89。白银盾重3.5，只要10智力。",
                "Base magic damage negation while guarding is 71 on the Carian Knight’s Shield and 64 on the "
                "Thrusting Shield. The Wolf Crest Shield has 63, the Cuckoo Greatshield 70 and the Silver "
                "Mirrorshield 89. The last weighs 3.5 and needs only 10 Intelligence.",
                ("er:weapon:31510000", "er:weapon:32250000", "er:weapon:31060000"),
            ),
            Chapter(
                "米凯拉骑士剑与神圣刀刃", "Miquellan Knight’s Sword and Sacred Blade",
                "米凯拉骑士剑参照卡利亚骑士剑制成，使用条件换成11力气、11灵巧和16信仰。它自带神圣刀刃，发射圣属性攻击后还能让剑身暂时带有圣属性。",
                "Modelled on the Carian Knight’s Sword, the Miquellan Knight’s Sword needs 11 Strength, 11 Dexterity "
                "and 16 Faith. Its Sacred Blade skill fires a holy projectile and temporarily imbues the blade with "
                "holy damage.",
                ("er:weapon:2200000", "er:skill:201", "er:gem:20100"),
            ),
            Chapter(
                "米丽安、书斋与移位魔法", "Miriam, the Study Hall and Repositioning",
                "卡利亚颠倒像能改变书斋的结构。天降魔力能从空中洒下魔力弹。米丽安的消失需26智力、9专注值，施法者能短暂消失再现身。镇定能减轻催眠与发狂累积。",
                "The Carian Inverted Statue changes the layout of the Study Hall. Magic Downpour rains projectiles "
                "from above. Miriam’s Vanishing lets you disappear and reappear for 9 FP at 26 Intelligence. "
                "Lucidity reduces sleep and madness buildup.",
                (
                    "er:goods:8111", "er:place:34110", "er:npc:135200", "er:goods:4370", "er:goods:2004300",
                    "er:goods:4480",
                ),
            ),
            Chapter(
                "魔法教授大帽子与隐匿面具", "Preceptor’s Big Hat and Mask of Confidence",
                "魔法教授大帽子重3.6，提升集中力，但会降低精力。需要连续挥剑时要留意这个代价。隐匿面具重3.3，提升的是感应。两件都能与魔法教授长袍搭配。",
                "The Preceptor’s Big Hat weighs 3.6 and raises Mind at the cost of stamina, a trade to consider when "
                "chaining sword attacks. The Mask of Confidence weighs 3.3 and raises Arcane. Either pairs with the "
                "Preceptor’s Long Gown.",
                (
                    "er:protector:910000", "er:protector:911000", "er:protector:910100", "er:protector:910200",
                    "er:protector:910300",
                ),
            ),
            Chapter(
                "城寨人物、魔力附加与法阵", "Caria Manor, Armament Buffs and Terra Magica",
                "卡利亚城寨一带可查毕迪、赛尔维斯和伊吉。魔力武器给右手武器附魔，魔力盾牌强化左手盾，两者只要12智力。魔法之境需20智力，留在法阵中可提高魔力攻击力。",
                "Pidia, Seluvis and Iji are connected to Caria Manor. At 12 Intelligence, Scholar’s Armament "
                "enchants the right-hand weapon and Scholar’s Shield reinforces the left-hand shield. Terra Magica "
                "needs 20 Intelligence and raises magic attack inside its sigil.",
                (
                    "er:goods:4460", "er:goods:4470", "er:goods:4130", "er:place:6202600", "er:npc:121700",
                    "er:npc:130700", "er:npc:122400",
                ),
            ),
            Chapter(
                "辉石魔砾与辉石剑的突刺", "Glintstone Pebble and Thrusting Follow-ups",
                "辉石魔砾能用法杖施放，拉兹利辉石剑则自带同名战技，射出魔砾后还能接突刺。辉石克力士的辉石彗砾可以蓄力，也能衔接突刺。",
                "Cast Glintstone Pebble with a staff or use the Lazuli Glintstone Sword’s skill and follow the shot "
                "with a thrust. The Glintstone Kris offers a chargeable Glintstone Dart with its own thrusting "
                "follow-up.",
                (
                    "er:goods:4000", "er:weapon:2250000", "er:skill:203", "er:gem:20300", "er:weapon:1070000",
                    "er:skill:1017", "er:protector:832000", "er:protector:2030000",
                ),
            ),
            Chapter(
                "罗蕾塔的魔法弓与战镰", "Loretta’s Greatbow Sorceries and War Sickle",
                "罗蕾塔的大弓要26智力，适合远距离蓄力射击。罗蕾塔的绝招要46智力，一次射出四箭。近身可持战镰跃起斩击，另有同名战灰供适配武器使用。",
                "Loretta’s Greatbow charges a long-range shot at 26 Intelligence. Loretta’s Mastery fires four "
                "arrows at 46. Her War Sickle carries a leaping slash, also available as an Ash of War for "
                "compatible weapons.",
                (
                    "er:goods:4380", "er:goods:4381", "er:weapon:18100000", "er:skill:118", "er:gem:11800",
                    "er:npc:903253500", "er:npc:903252000",
                ),
            ),
            Chapter(
                "罗蕾塔的禁卫骑士防具", "Loretta’s Royal Knight Set",
                "禁卫骑士铠甲重15.5，轻装款重15。头盔、臂甲和腿甲共重21.4，想再带战镰和法杖时，可以先算好两种铠甲各自留出的重量。",
                "Royal Knight Armor weighs 15.5, or 15 when altered. The helm, gauntlets and greaves add another "
                "21.4. Compare the two totals before adding Loretta’s sickle and a staff.",
                (
                    "er:protector:280100", "er:protector:281100", "er:protector:280000", "er:protector:280200",
                    "er:protector:280300",
                ),
            ),
            Chapter(
                "圆月弩与兽骨魔力弩箭", "Full Moon Crossbow and Magicbone Bolts",
                "圆月弩只要14智力，基础物理和魔力攻击力各50。两根细小兽骨和两只辉石萤火虫能做十支兽骨魔力弩箭。敌人近身举盾时，可以用踢击破防。",
                "The Full Moon Crossbow needs 14 Intelligence and starts with 50 physical and 50 magic attack. Two "
                "Thin Beast Bones and two Glintstone Fireflies make ten Magicbone Bolts. Kick helps break the guard "
                "of a shielded foe at close range.",
                (
                    "er:weapon:43060000", "er:weapon:52120000", "er:goods:15340", "er:goods:20812", "er:skill:503",
                    "er:gem:50300",
                ),
            ),
            Chapter(
                "蕾娜菈的满月、权杖与王冠", "Rennala’s Full Moon, Sceptre and Crown",
                "满月女王的追忆可换满月魔法或卡利亚权杖。施放满月要70智力和两个空格。权杖要60智力，能强化满月魔法，近身可用转啊转。女王弯月冠能提高智力。",
                "Rennala’s remembrance offers her Full Moon or the Carian Regal Scepter. The spell takes 70 "
                "Intelligence and two slots. The scepter needs 60, boosts full moon sorceries and has Spinning "
                "Weapon for close combat. The Queen’s Crescent Crown raises Intelligence.",
                (
                    "er:goods:2959", "er:npc:120000", "er:goods:4360", "er:weapon:33090000", "er:skill:120",
                    "er:gem:12000", "er:protector:510000", "er:protector:510100", "er:protector:510200",
                    "er:protector:510300",
                ),
            ),
            Chapter(
                "菈妮的暗月与暗月大剑", "Ranni’s Dark Moon and Dark Moon Greatsword",
                "菈妮的暗月要68智力，能降低目标的魔力减伤率。暗月大剑要38智力，发动月光剑后可蓄力重攻击放出剑气。娇小菈妮、王室钥匙和暗月戒指是这段支线的关键物品。",
                "Ranni’s Dark Moon needs 68 Intelligence and lowers the target’s magic defence. At 38 Intelligence, "
                "use Moonlight Greatsword and charge a heavy attack to release a wave. Miniature Ranni, the "
                "Discarded Palace Key and the Dark Moon Ring mark stages of her quest.",
                (
                    "er:goods:4361", "er:npc:110600", "er:weapon:3090000", "er:skill:1008", "er:goods:8146",
                    "er:goods:8199", "er:goods:8121",
                ),
            ),
            Chapter(
                "布莱泽的王室巨剑与狼袭", "Blaidd’s Royal Greatsword and Wolf’s Assault",
                "王室巨剑重20，需26力气、18灵巧和22智力。狼袭跃起刺下，落地后引发冰冷爆炸。布莱泽铠甲轻装后从13.7减到12.5，黑狼面具可配出狼首外观。",
                "The Royal Greatsword weighs 20 and needs 26 Strength, 18 Dexterity and 22 Intelligence. Wolf’s "
                "Assault leaps into a plunge followed by an icy blast. Altering Blaidd’s chest piece cuts its weight "
                "from 13.7 to 12.5. The Black Wolf Mask supplies the wolf’s head.",
                (
                    "er:weapon:4060000", "er:skill:1025", "er:npc:121600", "er:protector:170000",
                    "er:protector:170100", "er:protector:171100", "er:protector:170200", "er:protector:170300",
                ),
            ),
            Chapter(
                "结冰武器、冰枪与结冰针", "Frozen Armament, Ice Spear and Frozen Needle",
                "结冰武器要15智力，给右手武器附加冻伤。长柄武器可查冰枪战灰的适用范围。结冰针能用重攻击射出冰刃，冰纹铁盾则可在防御端补足冻伤抗性。",
                "Frozen Armament gives a right-hand weapon frost buildup at 15 Intelligence. Check Ice Spear for "
                "compatible polearms. Frozen Needle fires ice with a heavy attack, and the Ice Crest Shield improves "
                "frost resistance.",
                ("er:goods:4490", "er:skill:202", "er:gem:20200", "er:weapon:5050000", "er:weapon:30140000"),
            ),
            Chapter(
                "蕾菈娜的双月与对剑", "Rellana’s Twin Moons and Twin Blades",
                "双月骑士的追忆可换双月或对剑。双月要72智力，占两个记忆空格。对剑只需智力、信仰各16，月与火的架式能接魔力剑气或火焰攻击。",
                "Trade the Twin Moon Knight’s remembrance for her spell or paired blades. Twin Moons takes 72 "
                "Intelligence and two slots. The blades need 16 Intelligence and 16 Faith. Moon-and-Fire Stance "
                "offers magic waves or an attack with fire.",
                (
                    "er:goods:2002903", "er:npc:905300000", "er:npc:110200", "er:goods:2004320",
                    "er:weapon:67520000", "er:skill:5170", "er:protector:5260000", "er:protector:5260100",
                    "er:protector:5260200", "er:protector:5260300",
                ),
            ),
            Chapter(
                "浮雕坠饰、夜与火之剑与名刀月隐", "Rellana’s Cameo, Sword of Night and Flame and Moonveil",
                "蕾菈娜的浮雕坠饰适合保持架式后再出招。夜与火之剑要智力、信仰各24，能选魔力光束或火焰横扫。名刀月隐需23智力，收刀后用隙间月影放出剑气。",
                "Rellana’s Cameo rewards holding a stance before attacking. The Sword of Night and Flame needs 24 "
                "Intelligence and 24 Faith for a beam or a fiery sweep. Moonveil needs 23 Intelligence and releases "
                "a wave from the sheath with Transient Moonlight.",
                ("er:accessory:8220", "er:weapon:2140000", "er:skill:1019", "er:weapon:9060000", "er:skill:1178"),
            ),
            Chapter(
                "魔力油脂与结冰油脂", "Magic Grease and Freezing Grease",
                "根脂加结晶木芽做魔力油脂，换成冰结晶木芽就能做结冰油脂。魔力油脂再加绳索做成附绳版，交战时涂抹更快。",
                "Mix Root Resin with a Crystal Bud for Magic Grease or a Rimed Crystal Bud for Freezing Grease. Add "
                "string to Magic Grease for quicker use in combat.",
                (
                    "er:goods:9342", "er:goods:1420", "er:goods:1520", "er:goods:20775", "er:goods:20750",
                    "er:goods:15400", "er:goods:9345", "er:goods:1470", "er:goods:20751",
                ),
            ),
            Chapter(
                "王室魔力油脂与辉石砥石刀", "Royal Magic Grease and the Glintstone Whetblade",
                "王室魔力油脂用瘤脂和辉石块萤火虫各一份，再加绳索做附绳版。换战灰时用辉石砥石刀可为适配武器选魔力或寒冷质变。普通武器和特殊武器升到最后一级需要不同的古龙岩锻造石。",
                "Royal Magic Grease takes a Knot Resin and a Glintslab Firefly. Add string for the drawstring "
                "version. The Glintstone Whetblade offers Magic or Cold where compatible. Choose the regular or "
                "somber Ancient Dragon Smithing Stone to match your weapon’s final upgrade.",
                (
                    "er:goods:2009329", "er:goods:2001420", "er:goods:2001520", "er:goods:2020004",
                    "er:goods:2020007", "er:goods:8590", "er:goods:8973", "er:goods:10140", "er:goods:10168",
                ),
            ),
            Chapter(
                "卡利亚结冰壶与大结冰壶", "Carian Freezing Pots and Hefty Freezing Pots",
                "结冰壶用仪式壶和两枚冰结晶木芽，适合在魔法之外补充冻伤累积。大结冰壶换成大龟裂壶，材料是三份白肉蘑菇和三只结冻蛆虫。",
                "For frost buildup alongside your spells, make a Freezing Pot with a Ritual Pot and two Rimed "
                "Crystal Buds. The hefty version takes a Hefty Cracked Pot, three Whiteflesh Mushrooms and three "
                "Frozen Maggots.",
                (
                    "er:goods:9346", "er:goods:360", "er:goods:9501", "er:goods:2009316", "er:goods:2000360",
                    "er:goods:2009500", "er:goods:2020003", "er:goods:2020013",
                ),
            ),
            Chapter(
                "法杖选择、魔法威力与智力", "Staff Choices, Sorcery Power and Intelligence",
                "魔法师球护符和魔法师块护符加强魔法。观星少女的传说和智力瘤结晶露滴能补智力。亚兹勒的辉石杖侧重提速，卢瑟特的辉石杖侧重威力，两者都会增加专注值消耗。",
                "The Graven-School and Graven-Mass Talismans strengthen sorceries. Stargazer Heirloom and the "
                "Intelligence-knot Crystal Tear help meet Intelligence requirements. Azur’s staff favours speed and "
                "Lusat’s favours power, both at an extra FP cost.",
                (
                    "er:accessory:3000", "er:accessory:3001", "er:accessory:1080", "er:goods:11023",
                    "er:weapon:33230000", "er:weapon:33240000",
                ),
            ),
            Chapter(
                "魔力伤害、战技消耗与蓄力", "Magic Damage, Skill Cost and Charging",
                "魔力对蝎提高魔力攻击力，但降低物理减伤率。带魔力破露滴提供临时加成。常用蓄力魔法或战技可选葛孚雷的肖像，频繁用战技可选卡利亚徽章节约专注值。",
                "Magic Scorpion Charm raises magic attack at the cost of physical defence. The Magic-Shrouding "
                "Cracked Tear gives a temporary boost. Godfrey Icon favours charged sorceries and skills. The Carian "
                "Filigreed Crest reduces FP spent on skills.",
                (
                    "er:accessory:2000", "er:goods:11029", "er:accessory:3090", "er:accessory:6020",
                    "er:accessory:1230", "er:accessory:1231",
                ),
            ),
            Chapter(
                "施法速度、记忆空格与专注值", "Casting Speed, Memory Slots and FP",
                "拉达冈的肖像缩短施法时间。亲爱的星尘也能提速，但会增加所受伤害。两格的月亮魔法挤占位置时可用诺克史黛拉之月，恩惠蓝露滴护符则会缓慢回复专注值。",
                "Radagon Icon shortens casting time. Beloved Stardust also speeds up casting but increases damage "
                "taken. Moon of Nokstella makes room for two-slot moon spells, while the Blessed Blue Dew Talisman "
                "gradually restores FP.",
                (
                    "er:accessory:3070", "er:accessory:8190", "er:accessory:1140", "er:accessory:8000",
                    "er:goods:11025",
                ),
            ),
        ),
    ),
    Collection(
        "godskin-black-flame", "神皮黑焰祷告与武器", "Godskin Black Flame Incantations and Weapons",
        "黑焰刀刃给右手武器附火，神皮剥制剑能在近身时卷起黑焰漩涡。",
        "Black Flame keeps burning after impact, Black Flame Blade coats a right-hand weapon, and the Godskin Peeler "
        "whips up a vortex at close range.",
        (
            Chapter(
                "神皮祷告书、黑焰与黑焰刀刃", "Godskin Prayerbook, Black Flame and Black Flame Blade",
                "学完祷告书里的祷告，先在赐福记忆。有4力气、17信仰就能左手拿指头圣印记，花15专注值用黑焰刀刃给右手可附魔的武器短暂附火。"
                "黑焰要20信仰、18专注值，蓄力后命中会爆炸。信仰到27可换狩猎神祇圣印记，加强神皮使徒的祷告。",
                "Memorize the prayerbook spells at a grace. At 4 Strength and 17 Faith, use a Finger Seal on "
                "the left to cast Black Flame Blade for 15 FP on an eligible right-hand weapon. Black Flame "
                "needs 20 Faith and 18 FP. Charge it for an explosion on impact. At 27 Faith, the Godslayer’s "
                "Seal boosts Godskin Apostle incantations.",
                (
                    "er:goods:8857", "er:goods:6210", "er:goods:6250", "er:weapon:34010000", "er:npc:133000",
                    "er:npc:135100", "er:weapon:34000000", "er:goods:9101",
                ),
            ),
            Chapter(
                "横扫黑焰、黑焰仪式与黑焰庇佑", "Scouring Black Flame, Black Flame Ritual and Protection",
                "横扫黑焰要28信仰，向前铺开。黑焰仪式要42信仰，在身边围成火圈。两者蓄力都能扩大范围。黑焰庇佑要30信仰，能提高物理减伤率，但会削弱回血效果。",
                "Scouring Black Flame spreads ahead at 28 Faith. Black Flame Ritual surrounds you with a ring of "
                "fire at 42. Charging either widens its reach. Black Flame’s Protection needs 30 Faith and trades "
                "some healing effectiveness for physical defence.",
                ("er:goods:6230", "er:goods:6240", "er:goods:6260", "er:npc:132400"),
            ),
            Chapter(
                "神皮剥制剑与黑焰漩涡", "Godskin Peeler and Black Flame Tornado",
                "神皮剥制剑要17力气、22灵巧。按住战技可以持续旋转武器，再把黑焰卷向周围。"
                "若只有10力气、18灵巧，可用黑焰漩涡战灰把普通双头剑的回旋斩换成这招。"
                "想给剥制剑附火，可改装炎击，先向前喷火再接重攻击横扫。",
                "The Godskin Peeler needs 17 Strength and 22 Dexterity. Hold the skill to spin before "
                "unleashing the vortex. At 10 Strength and 18 Dexterity, replace Spinning Slash on a regular "
                "Twinblade with the Black Flame Tornado Ash of War. To coat the Peeler in fire, fit Flaming "
                "Strike and follow the burst with a heavy sweep.",
                ("er:weapon:10010000", "er:skill:221", "er:gem:22100", "er:weapon:10000000",
                 "er:skill:103", "er:gem:10300", "er:gem:21400", "er:skill:214"),
            ),
            Chapter(
                "神皮缝针、贯穿与刺击反击", "Godskin Stitcher, Impaling Thrust and Counters",
                "神皮缝针重7，需要14力气、17灵巧。贯穿适合向前直刺破防，想给其他武器换上这招可查对应战灰。抓住对手出招的时机刺击，可用矛护符加强反击。",
                "The Godskin Stitcher weighs 7 and needs 14 Strength and 17 Dexterity. Impaling Thrust drives "
                "through a guard and is available separately as an Ash of War. Spear Talisman rewards a thrust timed "
                "to counter an enemy attack.",
                ("er:weapon:6010000", "er:skill:101", "er:gem:10100", "er:accessory:2060"),
            ),
            Chapter(
                "狩猎神祇大剑与女王黑焰", "Godslayer’s Greatsword and The Queen’s Black Flame",
                "大剑的拾取线索指向盖利德神授塔地底。它重17.5，需要20力气、22灵巧和20信仰。专属战技女王黑焰可再发动一次追斩，命中后继续削减血量。",
                "Look beneath the Divine Tower of Caelid for the greatsword. It weighs 17.5 and requires 20 "
                "Strength, 22 Dexterity and 20 Faith. Its unique skill allows a second slash, and the flame keeps "
                "draining HP after a hit.",
                ("er:weapon:4070000", "er:skill:1170", "er:place:341301"),
            ),
            Chapter(
                "贵族气场与神皮贵族防具", "Noble Presence and Godskin Noble Armour",
                "贵族气场要26信仰，花20专注值从腹部放出冲击波，蓄力可加强威力。神皮贵族长袍专门强化这道祷告，风帽、手环和长裤可另行搭配。",
                "Noble Presence releases a shockwave from the belly for 20 FP at 26 Faith. Charge it for a stronger "
                "hit. The Godskin Noble Robe boosts this incantation, leaving the hood, bracelets and trousers open "
                "to other choices.",
                (
                    "er:goods:6270", "er:protector:530100", "er:protector:530000", "er:protector:530200",
                    "er:protector:530300", "er:npc:903570000",
                ),
            ),
            Chapter(
                "神皮使徒、双人组与唤灵洞窟", "Godskin Apostle, Godskin Duo and Spiritcaller Cave",
                "唤灵洞窟里的使徒和贵族与唤灵蜗牛有关，神皮双人组另有独立词条。想搭配使徒的长袍和风帽，可逐件比较手环与长裤的重量和减伤率。",
                "Spiritcaller Cave connects the Apostle and Noble to a Spiritcaller Snail. The Godskin Duo is a "
                "separate encounter. For an Apostle outfit, compare the weight and protection of the bracelets and "
                "trousers alongside the robe and hood.",
                (
                    "er:protector:520100", "er:protector:520000", "er:protector:520200", "er:protector:520300",
                    "er:npc:903560000", "er:npc:903575000", "er:npc:904140300", "er:place:31220",
                ),
            ),
            Chapter(
                "黑焰习武修士亚蒙与修士防具", "Blackflame Monk Amon and Monk Armour",
                "想召唤擅使黑焰的同伴，可选亚蒙的骨灰。修士穿的是铠甲，和使徒、贵族的长袍分属不同套装，换装时可逐件核对重量。",
                "Choose Amon’s spirit ashes for a companion who wields black flame. The monks wear armour distinct "
                "from the Apostle and Noble robes. Check the weight of each piece before swapping sets.",
                (
                    "er:goods:228000", "er:protector:351100", "er:protector:351000", "er:protector:351200",
                    "er:protector:351300",
                ),
            ),
            Chapter(
                "神皮襁褓、连击回血与攻击增益", "Godskin Swaddling Cloth and Successive Hits",
                "神皮襁褓让连续攻击恢复血量。剥制剑连攻时，带翼剑徽章、腐败翼剑徽章、米莉森的义手和连刺破露滴都能靠连续命中提高攻击力。双头剑护符则加强连击的最后一击。",
                "Godskin Swaddling Cloth restores HP on successive attacks. For repeated hits with the Peeler, the "
                "two Winged Sword Insignias, Millicent’s Prosthesis and Thorny Cracked Tear reward sustained attacks "
                "with more power. Twinblade Talisman favours the final hit of a chain.",
                (
                    "er:accessory:5040", "er:accessory:2080", "er:accessory:2081", "er:accessory:1250",
                    "er:goods:11013", "er:accessory:2120",
                ),
            ),
            Chapter(
                "火攻击、战技与双手持握", "Fire Damage, Skills and Two-Handed Attacks",
                "祷告「火焰啊，赐予我力量！」需要15信仰，可同时提高物理和火攻击力。火对蝎会牺牲物理减伤率，带火破露滴可临时补强火攻。壶碎片强化战技，双手剑护符适合双手持握武器攻击。",
                "Flame, Grant Me Strength boosts physical and fire attack at 15 Faith. Fire Scorpion Charm costs "
                "some physical defence. The Flame-Shrouding Cracked Tear adds temporary fire power. Jar shards boost "
                "skills, and the Two-Handed Sword Talisman favours two-handed attacks.",
                (
                    "er:goods:6050", "er:accessory:2020", "er:goods:11028", "er:accessory:1230",
                    "er:accessory:1231", "er:accessory:6020", "er:accessory:8040",
                ),
            ),
            Chapter(
                "祷告强度、蓄力与施法速度", "Incantation Strength, Charging and Cast Speed",
                "两款立誓布能强化祷告。常蓄力横扫黑焰可用葛孚雷的肖像，想缩短施法时间可用拉达冈的肖像。亲爱的星尘也能提速，但会增加受到的伤害。",
                "Either Canvas Talisman strengthens incantations. Godfrey Icon suits a charged Scouring Black Flame, "
                "while Radagon Icon shortens casting time. Beloved Stardust also speeds up casting at the cost of "
                "taking more damage.",
                (
                    "er:accessory:3040", "er:accessory:3050", "er:accessory:3090", "er:accessory:3070",
                    "er:accessory:8190",
                ),
            ),
            Chapter(
                "白金之子头罩与红露滴恢复量", "Albinauric Mask and Crimson Flask Healing",
                "白金之子头罩的造型参考了神皮，能提升感应，却会减少红露滴圣杯瓶的恢复量。黑焰庇佑也有恢复方面的代价。需要加强红露滴补给时，可比较两款红种子护符。",
                "The Albinauric Mask borrows from the godskins. It raises Arcane but reduces healing from the Flask "
                "of Crimson Tears. Black Flame’s Protection also has a healing cost. Compare the two Crimson Seed "
                "Talismans for more healing per flask.",
                ("er:protector:1060000", "er:goods:1000", "er:accessory:5000", "er:accessory:7140"),
            ),
            Chapter(
                "信仰门槛与专注值补给", "Faith Requirements and FP Supply",
                "双指的传说和信仰瘤结晶露滴能帮助达到信仰门槛。祷告粪金龟节约专注值，但会增加所受伤害。长时间探索可换恩惠蓝露滴护符，让专注值慢慢恢复。",
                "Two Fingers Heirloom and the Faith-knot Crystal Tear can help meet a Faith requirement. The "
                "Incantation Scarab saves FP but increases damage taken. Blessed Blue Dew Talisman slowly restores "
                "FP while exploring.",
                (
                    "er:accessory:1090", "er:goods:11024", "er:protector:1901000", "er:accessory:8000",
                    "er:goods:11025",
                ),
            ),
            Chapter(
                "黄金树立誓的祷告、战灰与配方", "Golden Vow as an Incantation, Skill or Crafted Item",
                "黄金树立誓能同时加强自己和附近同伴的攻防。祷告要25信仰，适配武器可改装同名战灰。幽影之地还有随身道具版，一份赐福骨片和两朵影轮草就能制作。",
                "Golden Vow improves attack and defence for you and nearby allies. The incantation needs 25 Faith, "
                "and compatible weapons can take the Ash of War. In the Realm of Shadow, one Blessed Bone Shard and "
                "two Shadow Sunflowers make the consumable version.",
                (
                    "er:goods:6600", "er:skill:603", "er:gem:60300", "er:goods:2003170", "er:goods:2009339",
                    "er:goods:2020031", "er:goods:2020009",
                ),
            ),
            Chapter(
                "火焰质变与普通、失色强化", "Fire Affinities and Regular or Somber Upgrades",
                "剥制剑和缝针可换战灰。配合灼热砥石刀，可在适配时选火焰或焰术质变。普通武器最后用古龙岩锻造石升到＋25，特殊武器用古龙岩失色锻造石升到＋10。",
                "The Peeler and Stitcher accept Ashes of War. The Red-Hot Whetblade offers Fire or Flame Art where "
                "compatible. A regular weapon finishes at +25 with an Ancient Dragon Smithing Stone, a special "
                "weapon at +10 with a Somber Ancient Dragon Smithing Stone.",
                (
                    "er:goods:8590", "er:goods:8971", "er:goods:10107", "er:goods:10140", "er:goods:10200",
                    "er:goods:10168",
                ),
            ),
            Chapter(
                "黑剑与女王黑焰的区别", "Black Blade and the Queen’s Black Flame",
                "黑剑的追忆能换玛利喀斯的黑剑或黑剑祷告。武器战技命定之死和占两个记忆空格的黑剑祷告都能暂时压低血量上限。这和女王黑焰命中后的持续灼烧有别。",
                "The Black Blade remembrance offers Maliketh’s weapon or the two-slot Black Blade incantation. Both "
                "Destined Death and the spell temporarily reduce maximum HP. The Queen’s Black Flame continues to "
                "burn after the slash.",
                ("er:goods:2956", "er:weapon:4020000", "er:skill:1038", "er:goods:7530", "er:npc:110200"),
            ),
        ),
    ),
    Collection(
        "gravity-and-stars", "重力魔法与碎星武器", "Gravity Sorceries and Starscourge Weapons",
        "陨石杖能强化岩石球，碎星大剑能把敌人拉到身边再接重击。",
        "The Meteorite Staff boosts Rock Sling, the Alabaster Lord’s Sword pulls foes in, and the Starscourge "
        "Greatsword adds a slam.",
        (
            Chapter(
                "陨石杖、岩石球与重力石", "Meteorite Staff, Rock Sling and Gravity Stones",
                "陨石杖和岩石球都需要18智力。法杖能加强重力魔法，自身无法强化。没有装备法杖时，扇形重力石能扫过前方，块状重力石则会爆炸，两者都要消耗专注值。",
                "The Meteorite Staff and Rock Sling both need 18 Intelligence. The staff boosts gravity sorceries "
                "but cannot be upgraded. Without a staff, use a Gravity Stone Fan to cover an arc or a Gravity Stone "
                "Chunk for an explosion. Both cost FP.",
                ("er:weapon:33250000", "er:goods:4710", "er:goods:3060", "er:goods:3070"),
            ),
            Chapter(
                "重力球、碎星与引力球", "Gravity Well, Collapsing Stars and Gravitational Missile",
                "还差一点智力才能拿陨石杖时，6力气、17智力就能用辉石杖施放重力球，花12专注值拉近目标。"
                "碎星以多发重力弹牵引，引力球则先吸引附近敌人再爆炸。后两招都要36智力、18专注值，各占一个记忆空格。",
                "One point short of the Meteorite Staff? At 6 Strength and 17 Intelligence, use a Glintstone "
                "Staff to pull a target with Gravity Well for 12 FP. Collapsing Stars fires several pulling "
                "projectiles. Gravitational Missile draws enemies in before exploding. Both advanced spells "
                "need 36 Intelligence, 18 FP and one slot.",
                ("er:goods:4720", "er:goods:4721", "er:goods:2004710", "er:weapon:33000000"),
            ),
            Chapter(
                "陨石与艾丝缇陨石", "Meteorite and Meteorite of Astel",
                "两道魔法都能持续召下陨石。陨石需要30智力、一个记忆空格，起手消耗30专注值。艾丝缇陨石需要55智力、两个空格，起手消耗60专注值。",
                "Both spells sustain a shower of meteorites. Meteorite needs 30 Intelligence and one memory slot, "
                "with an initial cost of 30 FP. Meteorite of Astel needs 55 Intelligence, two slots and 60 FP to "
                "start.",
                ("er:goods:4700", "er:goods:4701", "er:npc:904620320"),
            ),
            Chapter(
                "带上两种陨石魔法要留几格", "Making Room for Both Meteorite Spells",
                "同时记忆两种陨石魔法要留三格。空格不足，可找孪生老妪花3000卢恩买记忆石，或戴诺克史黛拉之月。"
                "若已记下艾丝缇陨石却凑不够起手的60专注值，蓝琥珀链坠提高上限，蓝露滴圣杯瓶补回消耗。",
                "Memorizing both meteorite spells takes three slots. Buy a Memory Stone from the Twin Maiden Husks "
                "for 3,000 runes or equip Moon of Nokstella. To reach the 60 FP needed to start Meteorite of Astel, "
                "raise maximum FP with the Cerulean Amber Medallion or refill with a Cerulean flask.",
                ("er:goods:10030", "er:npc:160000", "er:accessory:1140", "er:accessory:1010", "er:goods:1051"),
            ),
            Chapter(
                "山猪骑士的追忆与岩块刀刃", "Remembrance of the Wild Boar Rider and Blades of Stone",
                "盖乌斯的追忆可换岩块刀刃。施法要48智力、18专注值和两个记忆空格，从地面唤出岩刃，蓄力后能连续发动三次。盖乌斯的盔甲、臂甲和腿甲可分开核对负重。",
                "Gaius’s remembrance can be exchanged for Blades of Stone. At 48 Intelligence, 18 FP and two memory slots, "
                "it raises blades from the ground. Charge it for three successive eruptions. Check the weight of "
                "Gaius’s armour pieces separately.",
                (
                    "er:goods:2002900", "er:goods:2004700", "er:npc:905000000", "er:protector:3010000",
                    "er:protector:3010100", "er:protector:3010200", "er:protector:3010300",
                ),
            ),
            Chapter(
                "剑型长矛与重力旋刺战灰", "Sword Lance and Spinning Gravity Thrust",
                "剑型长矛重9，需要21力气、11灵巧，可以更换战灰。贯穿是向前直刺，重力旋刺则让人浮起后旋转突进，再次发动还能追击。",
                "The Sword Lance weighs 9, requires 21 Strength and 11 Dexterity, and takes Ashes of War. Impaling "
                "Thrust goes straight ahead. Spinning Gravity Thrust lifts you into a spinning lunge and allows a "
                "follow-up.",
                ("er:weapon:3500000", "er:skill:4000", "er:gem:400000"),
            ),
            Chapter(
                "白王剑的牵引与黑王大剑的击退", "Alabaster Pull and Onyx Repulsion",
                "白王剑要18智力，白王引力波把周围敌人拉到身边。黑王大剑要16智力、20力气，黑王推力波把近敌弹开。被围时可按想要的距离选剑。",
                "The Alabaster Lord’s Sword needs 18 Intelligence and draws nearby foes within reach. The Onyx "
                "Lord’s Greatsword needs 16 Intelligence and 20 Strength. Its wave repels enemies to make room when "
                "surrounded.",
                ("er:weapon:3070000", "er:skill:1040", "er:weapon:8010000", "er:skill:1041", "er:npc:903600320"),
            ),
            Chapter(
                "铁陨石刀、重力与岩石剑", "Meteoric Ore Blade, Gravitas and Cragblade",
                "铁陨石刀需18智力，自带能拉近敌人的重力。想把这招装在别的武器上可用同名战灰。岩石剑把岩石附在武器上，增强攻击，也更容易让敌人失去平衡。",
                "The Meteoric Ore Blade needs 18 Intelligence and comes with Gravitas to pull enemies in. Its Ash of "
                "War brings that move to other compatible weapons. Cragblade coats a weapon in rock for stronger "
                "hits that break stances more easily.",
                ("er:weapon:9030000", "er:skill:209", "er:gem:20900", "er:skill:607", "er:gem:60700"),
            ),
            Chapter(
                "星兽半颚与遗迹大剑", "Fallingstar Beast Jaw and Ruins Greatsword",
                "星兽半颚需34力气、20智力，重力雷电能连续引雷打击远敌。遗迹大剑需50力气、16智力，崩坏波沿地面向前。两把武器的基础攻击都由物理和魔力组成。",
                "The Fallingstar Beast Jaw needs 34 Strength and 20 Intelligence. Gravity Bolt can strike at range "
                "repeatedly. The Ruins Greatsword needs 50 Strength and 16 Intelligence and sends Wave of "
                "Destruction along the ground. Both start with physical and magic attack.",
                (
                    "er:weapon:23080000", "er:skill:1194", "er:npc:904680320", "er:npc:904680603",
                    "er:weapon:4080000", "er:skill:1033",
                ),
            ),
            Chapter(
                "古铁陨石大剑与白光突袭", "Ancient Meteoric Ore Greatsword and White Light Charge",
                "古铁陨石锻造遗迹的大剑重22，门槛是35力气、10灵巧、19感应。白光突袭先向前冲刺，再次发动能引爆白光。",
                "The greatsword from the Ruined Forge of Starfall Past weighs 22 and requires 35 Strength, 10 "
                "Dexterity and 19 Arcane. White Light Charge rushes forward, then a second input releases an "
                "explosion of light.",
                ("er:weapon:4500000", "er:skill:5240", "er:place:42020"),
            ),
            Chapter(
                "黑暗弃子的追忆、星云与黑暗波动", "Astel’s Remembrance, Nebula and Waves of Darkness",
                "黑暗弃子的追忆加10000卢恩可换弃子的繁星，重5.5，要8力气、22灵巧和22智力。若想用更轻的星云武器，"
                "艾丝缇薄翼重2.5，要7力气、17灵巧、20智力。追忆也可改换黑暗波动战灰，向周围释放波动后可接重攻击。",
                "Trade Astel’s remembrance plus 10,000 runes for Bastard’s Stars. The flail weighs 5.5 and "
                "needs 8 Strength, 22 Dexterity and 22 Intelligence. Wing of Astel also has Nebula, weighs "
                "2.5 and needs 7 Strength, 17 Dexterity and 20 Intelligence. The other trade is Waves of "
                "Darkness, an Ash of War with a heavy follow-up after the waves spread.",
                (
                    "er:goods:2964", "er:npc:904620001", "er:weapon:13030000", "er:weapon:7070000", "er:skill:1047",
                    "er:gem:50800", "er:skill:508",
                ),
            ),
            Chapter(
                "重力石补给与空中敌人", "Gravity Stone Supplies and Flying Targets",
                "关于重力的文件提示可以把空中敌人拉向地面。想补充两种重力石，可查铃珠猎人和重力贩子的铃珠，交出铃珠后再购买。",
                "The note on gravity explains how to bring flying enemies down. For more of both gravity stones, "
                "look up the Bell Bearing Hunter and the Gravity Stone Peddler’s Bell Bearing. Hand in the bearing "
                "to buy fresh supplies.",
                ("er:goods:8710", "er:goods:8948", "er:npc:903100600"),
            ),
            Chapter(
                "陨石武器的刺击选择", "Thrusting Attacks with Meteorite Weapons",
                "泥人鱼叉用陨石碎片制成，需12力气、10灵巧和12智力。它自带贯穿，基础物理攻击力99、魔力攻击力64。想把贯穿用在别的武器上，可以查同名战灰。",
                "The Clayman’s Harpoon uses a meteorite fragment and needs 12 Strength, 10 Dexterity and 12 "
                "Intelligence. It starts with Impaling Thrust, 99 physical attack and 64 magic attack. The separate "
                "Ash of War gives compatible weapons the same thrust.",
                ("er:weapon:16030000", "er:skill:101", "er:gem:10100"),
            ),
            Chapter(
                "碎星追忆的双剑与大弓", "Starscourge Greatsword and Lion Greatbow",
                "碎星的追忆可换两种武器。碎星大剑要38力气、12灵巧、15智力，唤星先拉近敌人，再次发动向下重砸。狮子大弓要22力气、18灵巧，用拉塔恩的骤雨覆盖远处目标。",
                "Radahn’s remembrance offers two weapons. The Starscourge Greatsword needs 38 Strength, 12 Dexterity and 15 "
                "Intelligence. Starcaller Cry draws enemies in before an optional slam. The Lion Greatbow needs 22 "
                "Strength and 18 Dexterity and showers a distant target with Radahn’s Rain.",
                (
                    "er:goods:2951", "er:npc:904730000", "er:npc:110200", "er:weapon:4050000", "er:skill:1032",
                    "er:weapon:42000000", "er:skill:1169",
                ),
            ),
            Chapter(
                "大箭配方、射程与箭雨战灰", "Greatarrow Recipes, Range and Rain of Arrows",
                "一根粗大兽骨能做五支兽骨大箭，附箭羽版再加一根拨风羽毛。远箭护符延长射程，硬箭护符提高箭矢攻击力，远硬箭护符兼顾两者。另有箭雨战灰给适配的弓使用。",
                "One Hefty Beast Bone makes five Bone Great Arrows. Add a Flight Pinion to fletch them. Arrow’s "
                "Reach extends range, Arrow’s Sting boosts arrow damage and Arrow’s Soaring Sting does both. Rain of "
                "Arrows is a separate Ash of War for compatible bows.",
                (
                    "er:goods:9308", "er:weapon:51060000", "er:weapon:51050000", "er:goods:15341", "er:goods:15060",
                    "er:accessory:2100", "er:accessory:2150", "er:accessory:8070", "er:skill:406", "er:gem:40600",
                ),
            ),
            Chapter(
                "碎星的传说、大卢恩与狮子铠甲", "Starscourge Heirloom, Great Rune and Lion Armour",
                "碎星的传说提高力气，有助于拿起重武器。装备生效的拉塔恩大卢恩后，使用卢恩弯弧能提高血量、专注值和精力上限。狮子铠甲改成轻装后，重量从17.5降到16.4。",
                "Starscourge Heirloom raises Strength for heavy weapons. With Radahn’s restored Great Rune equipped, "
                "use a Rune Arc to raise maximum HP, FP and stamina. Altering the Lion Armor reduces its weight from "
                "17.5 to 16.4.",
                (
                    "er:accessory:1060", "er:goods:192", "er:goods:190", "er:protector:470000",
                    "er:protector:470100", "er:protector:471100", "er:protector:470200", "er:protector:470300",
                ),
            ),
            Chapter(
                "红狮子城、杰廉与参战骨灰", "Redmane Castle, Jerren and Spirit Ashes",
                "杰廉主持红狮子城的战斗祭典。召唤红狮子骑士奥加可以得到重力大弓支援，拉塔恩士兵的骨灰则召来士兵助战。想持盾迎敌，红狮子大盾需要30力气。",
                "Jerren presides over the festival at Redmane Castle. Summon Redmane Knight Ogha for support with a "
                "gravity greatbow or use Radahn Soldier Ashes for soldiers on the field. The Redmane Greatshield "
                "needs 30 Strength.",
                ("er:goods:257000", "er:goods:253000", "er:npc:131200", "er:place:6402800", "er:weapon:32230000"),
            ),
            Chapter(
                "祭典主持人杰廉的奇异骑士防具", "Jerren’s Eccentric Set",
                "杰廉的奇异骑士风帽有两种外观，重量都是4。加上重10.6的铠甲、重2.9的腕套和重5.1的长裤，整套共重22.6，更换风帽外观不会减轻负重。",
                "Both forms of Jerren’s Eccentric Hood weigh 4. Add 10.6 for the armour, 2.9 for the manchettes and "
                "5.1 for the breeches. The set weighs 22.6 with either hood.",
                (
                    "er:protector:940000", "er:protector:941000", "er:protector:940100", "er:protector:940200",
                    "er:protector:940300",
                ),
            ),
            Chapter(
                "红狮子军的焰形大剑与近战战灰", "Redmane Flamberge and Melee Skills",
                "焰形大剑要15力气、14灵巧，基础出血累积为55。箭步能接上砍，回旋斩则能连续旋身挥砍。两种战灰都有各自的适用武器，弗蕾亚的大剑自带回旋斩。",
                "The Flamberge needs 15 Strength and 14 Dexterity and starts with 55 bleed buildup. Stamp leads into "
                "an upward cut, while Spinning Slash chains turns and cuts. Check each Ash for compatible weapons. "
                "Freyja’s Greatsword starts with Spinning Slash.",
                ("er:weapon:3050000", "er:skill:106", "er:gem:10600", "er:skill:103", "er:gem:10300"),
            ),
            Chapter(
                "红狮子士兵与骑士的防具", "Redmane Soldier and Knight Armour",
                "拉塔恩士兵的红狮子筒形外衣重10.6，红狮子骑士铠甲重11.8，骑士轻装铠甲重10.8。先按负重选上衣，再搭配头盔、臂甲与腿甲。",
                "The Redmane Surcoat weighs 10.6. The knight’s chest piece weighs 11.8, or 10.8 when altered. Choose "
                "the chest piece to fit your equip load before adding the helm, gauntlets and greaves.",
                (
                    "er:protector:1730100", "er:protector:1730000", "er:protector:1730200", "er:protector:1730300",
                    "er:protector:1800100", "er:protector:1801100", "er:protector:1800000", "er:protector:1800200",
                    "er:protector:1800300",
                ),
            ),
            Chapter(
                "弗蕾亚的大剑、黄金狮子盾与狮子斩", "Freyja’s Greatsword, Golden Lion Shield and Lion’s Claw",
                "弗蕾亚的大剑需25力气，能加强红狮子军的战技。狮子斩翻身劈下，勇猛狮子斩可追加攻击。黄金狮子盾只需11力气，自带咆哮冲击。安帕赫的信与弗蕾亚的支线有关。",
                "Freyja’s Greatsword requires 25 Strength and strengthens Redmane skills. Lion’s Claw somersaults "
                "into a chop, while Savage Lion’s Claw allows another attack. The Golden Lion Shield needs 11 "
                "Strength and comes with Roaring Bash. Ansbach’s letter is a lead in Freyja’s quest.",
                (
                    "er:weapon:8510000", "er:npc:141700", "er:goods:2008015", "er:npc:141600", "er:weapon:31530000",
                    "er:skill:5480", "er:skill:100", "er:gem:10000", "er:skill:4150", "er:gem:415000",
                ),
            ),
            Chapter(
                "弗蕾亚的防具与装备重量", "Freyja’s Armour and Equip Load",
                "弗蕾亚的大剑重14，黄金狮子盾重5.5。准备一起装备时，先给武器留出19.5的重量，再比较弗蕾亚铠甲的普通和轻装款。",
                "Freyja’s Greatsword weighs 14 and the Golden Lion Shield weighs 5.5. If you plan to carry both, "
                "allow 19.5 for the pair before choosing between the standard and altered chest pieces.",
                (
                    "er:protector:5120100", "er:protector:5121100", "er:protector:5120000", "er:protector:5120200",
                    "er:protector:5120300",
                ),
            ),
            Chapter(
                "红狮子火焰战灰与火焰壶", "Flame of the Redmanes and Redmane Fire Pots",
                "红狮子火焰能从武器前方放出火焰。想保留原战技，可另备红狮子火焰壶远投。用仪式壶装两份蘑菇、一只火星蝶和一颗古牙就能制作。",
                "Flame of the Redmanes sends fire out in front of the weapon. To keep your current skill and throw "
                "fire instead, make a Redmane Fire Pot in a Ritual Pot with two mushrooms, a Smoldering Butterfly "
                "and an Old Fang.",
                (
                    "er:gem:50500", "er:skill:505", "er:goods:9326", "er:goods:301", "er:goods:9501",
                    "er:goods:20760", "er:goods:20802", "er:goods:15040",
                ),
            ),
            Chapter(
                "拉塔恩大剑的王与光两款", "Greatswords of Radahn, Lord and Light",
                "神祇与王的追忆可换两种大剑，都需32力气、24灵巧、15智力。王款用约定之王接续斩击，光款用光速斩蓄力追击。追忆还可换米凯拉的光，这是需要72信仰的祷告。",
                "Both greatswords require 32 Strength, 24 Dexterity and 15 Intelligence. The Lord version chains "
                "attacks with Promised Consort. The Light version charges Lightspeed Slash. The same remembrance "
                "also offers Light of Miquella, an incantation requiring 72 Faith.",
                (
                    "er:goods:2002907", "er:weapon:4530000", "er:skill:5150", "er:weapon:4550000", "er:skill:5580",
                    "er:goods:2006700",
                ),
            ),
            Chapter(
                "年少狮子防具与重武器搭配", "Young Lion Armour with Heavy Weapons",
                "两把追忆大剑各重19，比重20的碎星大剑轻1。年少狮子铠甲重15，轻装款重13.7。配合轻装款可为其他装备再腾出1.3的重量。",
                "Each of the two greatswords weighs 19, one less than the Starscourge Greatsword. Young Lion’s Armor "
                "weighs 15, or 13.7 when altered. The lighter version leaves 1.3 more for other gear.",
                (
                    "er:protector:5270100", "er:protector:5271100", "er:protector:5270000", "er:protector:5270200",
                    "er:protector:5270300",
                ),
            ),
            Chapter(
                "智力、魔法威力与施法消耗", "Intelligence, Sorcery Strength and FP",
                "观星少女的传说和智力瘤结晶露滴可补智力。两种魔法师护符增强魔法。连续召唤陨石耗费专注值，可用蓝秘密露滴暂时免除消耗，或带恩惠蓝露滴护符缓慢回复。",
                "Stargazer Heirloom and the Intelligence-knot Crystal Tear help meet Intelligence requirements. The "
                "Graven Talismans boost sorcery power. For a sustained meteor shower, Cerulean Hidden Tear briefly "
                "removes FP costs, while Blessed Blue Dew Talisman restores FP gradually.",
                (
                    "er:accessory:1080", "er:goods:11023", "er:accessory:3000", "er:accessory:3001",
                    "er:goods:11025", "er:accessory:8000",
                ),
            ),
            Chapter(
                "战技威力、质变与强化材料", "Skill Damage, Affinities and Upgrade Materials",
                "壶碎片加强攻击类战技，卡利亚徽章能降低战技消耗。更换战灰时可用辉石砥石刀为适配武器选择魔力或寒冷。最后一级强化按武器种类分别使用普通或失色的古龙岩锻造石。",
                "Jar shards strengthen damaging skills and the Carian Filigreed Crest lowers skill costs. The "
                "Glintstone Whetblade offers Magic or Cold affinity on compatible weapons. Match the final upgrade "
                "stone to the weapon’s regular or somber upgrade path.",
                (
                    "er:accessory:1230", "er:accessory:1231", "er:accessory:6020", "er:goods:8590", "er:goods:8973",
                    "er:goods:10140", "er:goods:10168",
                ),
            ),
        ),
    ),
    Collection(
        "frenzied-flame", "癫火祷告与海妲支线", "Frenzied Flame Incantations and Hyetta’s Quest",
        "给海妲送葡萄推进支线。她交付的癫火圣印记能强化癫火祷告。",
        "Hyetta seeks two kinds of grapes, and her seal boosts the close-range Flame of Frenzy and the long-range "
        "Frenzied Burst.",
        (
            Chapter(
                "伊蕾娜的信与海妲要的葡萄", "Irina’s Letter and the Grapes Hyetta Seeks",
                "伊蕾娜的信要交给摩恩城主艾德格。海妲在傍湖断崖、受净化的废墟和门前镇大桥寻找夏玻利利葡萄。还缺葡萄时，可查复仇者的破屋。",
                "Irina’s Letter is for Edgar at Castle Morne. Hyetta asks for Shabriri Grapes at the Lake-Facing "
                "Cliffs, the Purified Ruins and Gate Town Bridge. If you need another grape, check Revenger’s Shack.",
                (
                    "er:goods:1240", "er:npc:131010", "er:goods:8131", "er:npc:131000", "er:npc:131100",
                    "er:place:6112500", "er:place:620000", "er:place:6200500", "er:place:620037", "er:place:620033",
                ),
            ),
            Chapter(
                "指痕葡萄与烧灼指痕的维克", "Fingerprint Grape and Festering Fingerprint Vyke",
                "海妲后来要的指痕葡萄和先前的夏玻利利葡萄是两种物品。追查指痕葡萄时，可对照镇静教堂、维克与他的指头女巫，交付线索则在彼鲁姆教堂。",
                "The Fingerprint Grape Hyetta later seeks is distinct from the earlier Shabriri Grapes. Follow the "
                "connection between the Church of Inhibition, Vyke and his Finger Maiden for the grape. Bellum "
                "Church is the landmark for giving it to Hyetta.",
                ("er:goods:8126", "er:npc:130400", "er:npc:133600", "er:place:620055", "er:place:620011"),
            ),
            Chapter(
                "癫火村与灯塔附近的发狂防护", "Madness Protection near Frenzied Flame Village",
                "从癫火村外辨认村庄与癫火灯塔的位置。靠近灯塔要留意发狂累积，出发前可先提高理智，量表升高时再用发狂苔药。",
                "Use the village outskirts to locate Frenzied Flame Village and its tower. Watch the madness gauge "
                "near the tower. Raise Focus before approaching and use Clarifying Boluses if buildup gets high.",
                ("er:goods:8715", "er:place:620054", "er:place:6200701", "er:place:6200801"),
            ),
            Chapter(
                "王城地底、癫火封印与圣印记", "Below the Capital, the Proscription and the Seal",
                "从弃置恶兆的地底和大教堂追查癫火封印。三指门前涉及卸下防具的选择，接受癫火会影响结局。海妲的癫火圣印记重量为零，能强化癫火祷告。印记面板上的55是武器的发狂累积。",
                "Look below the capital for the cathedral and the Proscription. Remove armour at the door to meet "
                "the Three Fingers. Accepting the flame affects the ending. Hyetta’s weightless seal boosts frenzy "
                "spells. Its 55 madness buildup applies to weapon hits.",
                (
                    "er:weapon:34090000", "er:goods:8717", "er:place:35000", "er:place:350000", "er:place:350004",
                    "er:goods:8716",
                ),
            ),
            Chapter(
                "癫火、划空癫火与难耐癫火", "The Flame of Frenzy, Frenzied Burst and Unendurable Frenzy",
                "癫火要16信仰、16专注值，蓄力可扩大散射范围。划空癫火要22信仰、24专注值，适合瞄准远处单个目标。"
                "难耐癫火要31信仰，起手22专注值，能持续喷火。施放时也要留意自己的发狂量表。",
                "The Flame of Frenzy needs 16 Faith and 16 FP and spreads wider when charged. Frenzied Burst "
                "targets a distant foe at 22 Faith for 24 FP. At 31 Faith, Unendurable Frenzy starts a "
                "sustained stream of fire for 22 FP. Watch your own madness gauge as you cast.",
                ("er:goods:7310", "er:goods:7320", "er:goods:7311"),
            ),
            Chapter(
                "见三指前先试癫火祷告", "Casting Frenzy Spells Before Meeting the Three Fingers",
                "有4力气、16信仰就能用指头圣印记施放癫火。海妲的癫火圣印记没有能力门槛，"
                "换上后仍要满足每道祷告的信仰要求。指头圣印记用普通锻造石，癫火圣印记用失色锻造石。",
                "Try The Flame of Frenzy with a Finger Seal at 4 Strength and 16 Faith. Hyetta’s Frenzied Flame "
                "Seal has no attribute requirements of its own. Each spell still requires Faith. Upgrade the "
                "Finger Seal with regular Smithing Stones and Hyetta’s seal with Somber stones.",
                ("er:weapon:34000000", "er:goods:9101"),
            ),
            Chapter(
                "发狂扩散、夏玻利利的嘶吼与引敌", "Inescapable Frenzy, Howl of Shabriri and Drawing Attention",
                "发狂扩散要21信仰，只能抓取褪色者。夏玻利利的嘶吼要33信仰，影响周围并更容易招来攻击。想一直吸引敌人注意可装备夏玻利利之祸。",
                "Inescapable Frenzy needs 21 Faith and can only grab Tarnished. Howl of Shabriri needs 33 Faith, "
                "affects those nearby and draws attacks. Shabriri’s Woe keeps enemy attention on its wearer.",
                ("er:goods:7300", "er:goods:7330", "er:accessory:6050", "er:npc:131801"),
            ),
            Chapter(
                "尤拉、夏玻利利与浪人防具", "Yura, Shabriri and the Ronin Set",
                "铁笠帽和浪人铠甲是辨认尤拉与夏玻利利这段关联的线索。浪人铠甲重8.5，轻装款重7.6，搭配臂甲和腿甲时可以省下0.9的重量。",
                "The Iron Kasa and Ronin’s Armour help trace the link between Yura and Shabriri. The standard chest "
                "piece weighs 8.5. The altered version weighs 7.6, leaving another 0.9 for the gauntlets and "
                "greaves.",
                (
                    "er:protector:150000", "er:npc:131800", "er:protector:150100", "er:protector:151100",
                    "er:protector:150200", "er:protector:150300",
                ),
            ),
            Chapter(
                "维克的战矛、龙雷与指痕防具", "Vyke’s War Spear, Dragonbolt and Fingerprint Armour",
                "维克的战矛需要16力气、20灵巧、18信仰，基础发狂累积为65。癫火突击跃起下刺，连使用者也会累积发狂。龙枪维克另有需要23信仰的龙雷祷告，作用是给武器附雷和提高装备重量上限。",
                "Vyke’s War Spear needs 16 Strength, 20 Dexterity and 18 Faith and starts with 65 madness buildup. "
                "Frenzyflame Thrust plunges from a leap and builds madness even in the wielder. Vyke the "
                "Dragonspear’s separate 23-Faith Dragonbolt electrifies a weapon and raises maximum equip load.",
                (
                    "er:weapon:17050000", "er:skill:1050", "er:npc:900000521", "er:goods:6970",
                    "er:protector:950000", "er:protector:950100", "er:protector:951100", "er:protector:950200",
                    "er:protector:950300",
                ),
            ),
            Chapter(
                "指纹石盾与盾牌冲击", "Fingerprint Stone Shield and Shield Bash",
                "指纹石盾需要48力气，重29。用盾直接攻击时，基础发狂累积为70。它自带盾牌冲击，能边防边撞。想减轻重盾对负重的压力，可以从三款众武护符里选一款。",
                "The Fingerprint Stone Shield needs 48 Strength and weighs 29. Its base madness buildup is 70 for a "
                "direct shield hit. Shield Bash lets you ram while guarding. Choose an Arsenal Charm or Great-Jar’s "
                "Arsenal for more equip load.",
                (
                    "er:weapon:32130000", "er:skill:300", "er:gem:30000", "er:accessory:1030", "er:accessory:1031",
                    "er:accessory:1032",
                ),
            ),
            Chapter(
                "火纹木盾与格挡战灰", "Flame Crest Wooden Shield and Parry",
                "火纹木盾重3.5，需要8力气，自带格挡。它的基础攻击只有物理，面板没有发狂累积。想给其他适配盾牌换上格挡，可单独查这枚战灰。",
                "The Flame Crest Wooden Shield weighs 3.5, needs 8 Strength and comes with Parry. Its base attack is "
                "purely physical with no madness buildup. The separate Ash of War lets other compatible shields use "
                "Parry.",
                ("er:weapon:31260000", "er:skill:302", "er:gem:30200"),
            ),
            Chapter(
                "癫狂皮手套、贯穿癫狂手与老翁的欢愉", "Madding Hand, Spear-Hand Strike and Aged One’s Exultation",
                "癫狂皮手套重1，需要13智力、20信仰，基础发狂累积为55。贯穿癫狂手用近身突刺累积发狂。手套和老翁的欢愉都能在附近发生发狂时提高攻击力。",
                "The Madding Hand weighs 1, needs 13 Intelligence and 20 Faith and starts with 55 madness buildup. "
                "Its Spear-Hand Strike builds madness with a close thrust. Both the weapon and Aged One’s Exultation "
                "raise attack power when madness occurs nearby.",
                ("er:weapon:21530000", "er:skill:5320", "er:accessory:8060", "er:npc:142900"),
            ),
            Chapter(
                "黑头罩与降低理智的头部防具", "Black Dumpling and Headgear That Lowers Focus",
                "黑头罩要自己发狂才会提高攻击力，老翁的欢愉则看附近是否发生发狂。老翁面具和咒剑士面具提升灵巧，角战士头盔提升力气，神兽和神鸟头具兼顾两项，但这些加点头具会降低理智。",
                "Black Dumpling boosts attack when you suffer madness yourself. Aged One’s Exultation also reacts to "
                "madness nearby. Okina and Curseblade masks raise Dexterity, the Horned Warrior Helm raises Strength "
                "and the Divine Beast and Divine Bird pieces raise both. These stat boosts cost Focus.",
                (
                    "er:protector:2020000", "er:protector:872000", "er:protector:5210000", "er:protector:5250000",
                    "er:protector:5252000", "er:protector:5253000", "er:protector:5290000",
                ),
            ),
            Chapter(
                "娜娜亚烛火与癫火调香瓶", "Nanaya’s Torch and Frenzyflame Perfume Bottle",
                "娜娜亚烛火要14智力、16信仰，弱小王的癫火能持续向周围喷火。癫火调香瓶重1，智力和信仰各要12。两件武器的基础发狂累积分别是65和60。",
                "Nanaya’s Torch needs 14 Intelligence and 16 Faith to sustain the Feeble Lord’s Frenzied Flame "
                "around you. The perfume bottle weighs 1 and needs 12 in each stat. Their base madness buildup "
                "values are 65 and 60 respectively.",
                ("er:weapon:24500000", "er:skill:5330", "er:weapon:61520000"),
            ),
            Chapter(
                "调香瓶的踢击与火花战灰", "Kick and Perfume Bottle Skills",
                "癫火调香瓶的基础火攻击力为112，近身可用踢击破防。调香瓶类战灰另有两种攻击方式，四面火花香用于围攻时向身边散出火花，串联火花香向前连续引爆。",
                "The Frenzyflame Perfume Bottle starts at 112 fire attack with Kick to break guards. Two separate "
                "perfume Ashes offer different patterns. Wall of Sparks covers the area around you, while Rolling "
                "Sparks sets off explosions ahead.",
                (
                    "er:skill:503", "er:gem:50300", "er:skill:4040", "er:gem:404000", "er:skill:4050",
                    "er:gem:405000", "er:accessory:2220",
                ),
            ),
            Chapter(
                "谷底森林、米德拉府邸与追忆", "Abyssal Woods, Midra’s Manse and His Remembrance",
                "谷底地图可帮助辨认米德拉府邸与书库。追忆可换米德拉的癫火，从头部持续喷火，要41信仰、两个记忆空格，起手用22专注值。"
                "另一选择是自带黄金穿刺的永罚大剑，要20力气、15灵巧、20信仰，基础物理攻击力123、圣攻击力79，没有发狂累积。",
                "The Abyss map helps locate Midra’s Manse and its library. Trade the remembrance for Midra’s spell "
                "to stream flame from your head at 41 Faith, two slots and 22 starting FP, or for the Greatsword "
                "of Damnation with Golden Crux. At 20 Strength, 15 Dexterity and 20 Faith, the sword has 123 "
                "base physical and 79 holy attack with no innate madness buildup.",
                (
                    "er:goods:2002908", "er:npc:905051000", "er:npc:110200", "er:goods:2007300",
                    "er:weapon:3510000", "er:skill:5220", "er:goods:2008604", "er:place:68600", "er:place:28000",
                    "er:place:280002",
                ),
            ),
            Chapter(
                "米凯拉的针与受赐癫火后的选择", "Miquella’s Needle after Accepting the Flame",
                "纯净金针和米凯拉的针各有用途。前者牵涉米莉森与玛莲妮亚，后者可压制受赐的癫火。使用地点受限，要留意文件里关于时间与风暴的提示，再查龙王普拉顿桑克斯。",
                "The Unalloyed Gold Needle connects Millicent and Malenia. Miquella’s Needle can subdue an inherited "
                "frenzied flame. Its use is restricted to the storm beyond time. Read the note and look up "
                "Dragonlord Placidusax for that setting.",
                (
                    "er:goods:2190", "er:goods:8714", "er:goods:8196", "er:npc:134800", "er:npc:902120000",
                    "er:npc:904520000",
                ),
            ),
            Chapter(
                "流浪民族的骨灰与商人防具", "Nomad Ashes and Merchant Clothing",
                "流浪民族的骨灰能召唤喷出癫火的灵魂。想了解商人与癫火的关系，可从商人上衣读起，上衣重7.2，轻装款重6.1，帽子和长裤可另行搭配。",
                "Nomad Ashes summon a spirit that spews frenzied flame. The merchant’s finery gives context for the "
                "nomads’ link to the flame. The chest piece weighs 7.2, or 6.1 when altered. A hat and trousers "
                "complete the set.",
                (
                    "er:goods:205000", "er:npc:180101", "er:protector:250100", "er:protector:251100",
                    "er:protector:250000", "er:protector:250300",
                ),
            ),
            Chapter(
                "癫火石与迸发癫火", "Frenzyflame Stone and Surging Frenzied Flame",
                "一份黄色余火和一块神殿石能做癫火石，持续给受赐癫火者回血，未受赐者靠近会累积发狂。迸发癫火则用灵墓碑石和膨胀葡萄各一份，在地面引出火焰。",
                "One Yellow Ember and one Sanctuary Stone make a Frenzyflame Stone. It heals those who inherited the "
                "flame and builds madness in others nearby. To erupt flames from the ground, make Surging Frenzied "
                "Flame with a Spiritgrave Stone and a Swollen Grape.",
                (
                    "er:goods:9441", "er:goods:3311", "er:goods:20845", "er:goods:20795", "er:goods:2009338",
                    "er:goods:2003160", "er:goods:2020028", "er:goods:2020017",
                ),
            ),
            Chapter(
                "癫火壶、附绳癫火壶与大癫火壶", "Frenzied Flame Pots, Roped Pots and Hefty Pots",
                "龟裂壶装一份白肉蘑菇和一只灯笼虫能做癫火壶。再加一条绳索可做向身后投掷的附绳版。大癫火壶要用大龟裂壶、三份白肉蘑菇和两只灯笼虫。",
                "Fill a Cracked Pot with one Whiteflesh Mushroom and one Winter-Lantern Fly. Add string for a roped "
                "pot to throw behind you. The hefty recipe takes a Hefty Cracked Pot, three mushrooms and two flies.",
                (
                    "er:goods:2009325", "er:goods:2000710", "er:goods:2000760", "er:goods:9500", "er:goods:2020003",
                    "er:goods:2020016", "er:goods:15400", "er:goods:2009317", "er:goods:2000620",
                    "er:goods:2009500",
                ),
            ),
            Chapter(
                "发狂苔药与镇定魔法", "Clarifying Boluses and Lucidity",
                "发狂苔药可减少已经累积的发狂，每份要两株夜露赫帕草、一份洞窟苔藓的结晶和一颗耶罗眼珠。"
                "有6力气、17智力时，可空出一个记忆格学镇定，换上辉石杖花10专注值施放，兼顾催眠与发狂。",
                "Clarifying Boluses reduce existing madness buildup. Use two Dewkissed Herba, one Crystal Cave Moss "
                "and one Eye of Yelough. At 6 Strength and 17 Intelligence, equip a Glintstone Staff to cast "
                "Lucidity. It takes one slot and 10 FP to reduce both sleep and madness buildup.",
                (
                    "er:goods:9440", "er:goods:960", "er:goods:20710", "er:goods:20842", "er:goods:20740",
                    "er:goods:4480", "er:weapon:33000000",
                ),
            ),
            Chapter(
                "理智角饰品、斑斓项链与盾牌", "Clarifying Horn Charms, Mottled Necklaces and Shields",
                "专防发狂和催眠可选理智角饰品，还要顾及其他抗性可选斑斓项链。裂缝盾、旋角盾和罪人盾都能补理智，各重2。斑斓硬露滴可在交战前临时提升抗性。",
                "Choose a Clarifying Horn Charm for Focus against madness and sleep or a Mottled Necklace for "
                "broader resistance. The Rift Shield, Spiralhorn Shield and Shield of the Guilty each weigh 2 and "
                "raise Focus. Speckled Hardtear gives a temporary resistance boost.",
                (
                    "er:accessory:1180", "er:accessory:1181", "er:accessory:7060", "er:accessory:1200",
                    "er:accessory:1201", "er:accessory:7080", "er:weapon:30110000", "er:weapon:30190000",
                    "er:weapon:31170000", "er:goods:11006",
                ),
            ),
            Chapter(
                "理智肉干与理智白肉干", "Clarifying Cured Meat and White Cured Meat",
                "想在进入危险区域前提高理智，两种肉干都要五颗罗亚原种果实、一颗眠卵和一颗耶罗眼珠。普通版加一份肉片，白肉干加一份白色肉片。",
                "To raise Focus before entering danger, start with five Rimed Rowa, one Slumbering Egg and one Eye "
                "of Yelough. Add a Sliver of Meat for Clarifying Cured Meat or a Strip of White Flesh for the white "
                "version.",
                (
                    "er:goods:9309", "er:goods:1130", "er:goods:1330", "er:goods:20722", "er:goods:15120",
                    "er:goods:15000", "er:goods:15160",
                ),
            ),
            Chapter(
                "斑斓肉干与斑斓白肉干", "Dappled Cured Meat and White Cured Meat",
                "需要兼顾免疫力、健壮度和理智时，可改做斑斓肉干。用五颗黄金罗亚果实、一枚芽角和一只蜕生蝶，再按要做的种类加入肉片或白色肉片。",
                "For Immunity, Robustness and Focus together, make Dappled Cured Meat. Combine five Golden Rowa, a "
                "Budding Horn and a Nascent Butterfly with a Sliver of Meat or a Strip of White Flesh for the white "
                "version.",
                (
                    "er:goods:9327", "er:goods:1140", "er:goods:1340", "er:goods:20721", "er:goods:15050",
                    "er:goods:20800",
                ),
            ),
            Chapter(
                "火攻、投壶与战技搭配", "Fire Attack, Throwing Pots and Skills",
                "火对蝎提高火攻击力，但会降低物理减伤率。带火破露滴的加成有时间限制。想加强投壶可选友好壶和壶头罩，常用武器战技可选亚历山大的碎片或卡利亚徽章。",
                "Fire Scorpion Charm raises fire attack at the expense of physical defence. Flame-Shrouding Cracked "
                "Tear gives a temporary boost. Pair Companion Jar with pot headgear for throws, or choose Shard of "
                "Alexander or Carian Filigreed Crest for weapon skills.",
                (
                    "er:accessory:2020", "er:goods:11028", "er:goods:6050", "er:accessory:2210",
                    "er:protector:1120000", "er:protector:5320000", "er:accessory:1231", "er:accessory:6020",
                ),
            ),
            Chapter(
                "祷告强度、信仰与持续施法", "Incantation Strength, Faith and Sustained Casting",
                "两种立誓布提高祷告威力，双指的传说和信仰瘤结晶露滴可补信仰。需要持续施法时，蓝秘密露滴能让专注值暂时不消耗，恩惠蓝露滴护符则适合战斗间隙慢慢回复。",
                "The Canvas Talismans strengthen incantations. Two Fingers Heirloom and the Faith-knot Crystal Tear "
                "help meet Faith requirements. Cerulean Hidden Tear briefly removes FP costs during sustained "
                "casting. Blessed Blue Dew Talisman restores FP gradually between fights.",
                (
                    "er:accessory:3040", "er:accessory:3050", "er:accessory:1090", "er:goods:11024",
                    "er:goods:11025", "er:accessory:8000", "er:accessory:3070", "er:accessory:3090",
                ),
            ),
        ),
    ),
)
