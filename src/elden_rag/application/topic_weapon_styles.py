"""Spear rushes, healing hammer strikes and spinning halberd attacks."""

from .topic_collection_model import Chapter, Collection


_SMITHING_STONES = (
    "er:goods:10100", "er:goods:10101", "er:goods:10102", "er:goods:10103", "er:goods:10104",
    "er:goods:10105", "er:goods:10106", "er:goods:10107", "er:goods:10140",
)
_SOMBER_STONES = (
    "er:goods:10160", "er:goods:10161", "er:goods:10162", "er:goods:10163", "er:goods:10164",
    "er:goods:10165", "er:goods:10166", "er:goods:10167", "er:goods:10200", "er:goods:10168",
)


WEAPON_STYLES: tuple[Collection, ...] = (
    Collection(
        "spears-charge-forth", "长矛与突击", "Spears and Charge Forth",
        "长矛与骑兵长矛都能架好武器向前冲，按住战技能冲得更远。两把武器的能力要求相同，想把突击换成幻影共击时，就得看手里拿的是矛还是大矛。",
        "Pike and Lance share requirements and both rush farther when you hold Charge Forth. "
        "Their weapon classes matter when you want to switch to Phantom Slash.",
        (
            Chapter(
                "点按和按住突击有什么区别", "Holding Charge Forth",
                "长矛需 20 力气、14 灵巧，重 7.5，拾取后就能用突击。发动时先把矛架在腰间，冲到尽头才刺出。近处点按，隔得远就按住战技延长冲刺距离。",
                "Pike weighs 7.5 and needs 20 Strength and 14 Dexterity. It comes with Charge Forth. "
                "Brace the spear at your waist, rush forward and thrust at the end. Tap for a short run "
                "or hold the skill to cover more ground.",
                ("er:weapon:16070000", "er:skill:105"),
            ),
            Chapter(
                "同一招，选矛还是大矛", "A Spear or a Great Spear",
                "铁制矛只需 13 力气、11 灵巧，重 4.5，可从敌人身上取得。骑兵长矛重 9，与长矛同需 20 力气、14 灵巧。两把都自带突击，铁制矛和长矛归在矛类，骑兵长矛则属于大矛。",
                "Iron Spear is an enemy drop weighing 4.5 with requirements of 13 Strength and 11 Dexterity. "
                "Lance weighs 9 and shares the Pike’s 20 Strength and 14 Dexterity. Both start with "
                "Charge Forth. Iron Spear and Pike are spears, while Lance is a great spear.",
                ("er:weapon:16150000", "er:weapon:17060000"),
            ),
            Chapter(
                "给短矛换上突击", "Fitting Charge Forth to Short Spear",
                "短矛可以购买，只需 10 力气、10 灵巧。自带的贯穿能跨步刺破防御。想改为向前冲刺，拾取突击战灰后，用砥石小刀在赐福替换贯穿，可选优质属性。短矛的重攻击仍能连续刺击。",
                "Short Spear is sold in shops and takes 10 Strength and 10 Dexterity. It starts with Impaling Thrust for "
                "piercing a guard. Pick up the Charge Forth Ash and use a Whetstone Knife at a grace to "
                "swap skills. Quality is available. The heavy attack still delivers multiple thrusts.",
                ("er:weapon:16000000", "er:skill:101", "er:gem:10500", "er:goods:8590"),
            ),
            Chapter(
                "连刺从哪里来", "Which Input Gives Repeated Attacks",
                "迅矛需 10 力气、26 灵巧，擅长快速连攻。梅瑟莫士兵矛需 19 力气、16 灵巧，要蓄力攻击才会打出一串连击。两把都能把贯穿换成突击。想把连刺放在战技上，可改装连击，先转身再接连刺出。",
                "Swift Spear takes 10 Strength and 26 Dexterity for fast successive attacks. Messmer "
                "Soldier’s Spear takes 19 and 16 and delivers a series on a charged attack. Both can "
                "trade Impaling Thrust for Charge Forth, or use Repeating Thrust for a spin and flurry.",
                ("er:weapon:16520000", "er:weapon:17510000", "er:gem:10900", "er:skill:109"),
            ),
            Chapter(
                "大矛也能换的两种起手", "Two Openers That Work on Great Spears",
                "长矛和骑兵长矛都能装狩猎巨人或风暴袭击。想从下往上刺，选狩猎巨人，压低身体再踏步上挑。想往前跳再往下刺，选风暴袭击，落下的一刺还会卷起风暴。",
                "Pike and Lance both take Giant Hunt and Storm Assault. Use Giant Hunt for a low stance "
                "and an upward thrust as you step in. Storm Assault leaps forward, drives the point "
                "down and raises a storm after the thrust.",
                ("er:gem:11600", "er:skill:116", "er:gem:12200", "er:skill:122"),
            ),
            Chapter(
                "想接幻影共击就留一把矛", "Keep a Spear for Phantom Slash",
                "长矛和铁制矛能换幻影共击，与幻影一起向前上砍，再按战技可追击。也能换回旋击，按住持续旋转武器，接轻攻击或重攻击收招。这两枚战灰都不能装给骑兵长矛或梅瑟莫士兵矛。",
                "Pike and Iron Spear take Phantom Slash. Rush in with the phantom for a rising cut, then "
                "use the skill again to follow up. Or hold Spinning Strikes and finish with light or "
                "heavy. Lance and Messmer Soldier’s Spear take neither Ash.",
                ("er:gem:22500", "er:skill:225", "er:gem:11100", "er:skill:111"),
            ),
            Chapter(
                "突刺反击与出血分开配", "Thrust Counters and Blood Loss",
                "十字刀需 16 力气、20 灵巧，能斩也能刺。血怪叉矛需 14 力气、8 灵巧、13 感应。两把都有出血累积，也都能装突击。矛护符强化突刺反击，鲜血君王的欢愉则要等附近发生出血才会增伤。",
                "Cross-Naginata takes 16 Strength and 20 Dexterity for cuts and thrusts. Bloodfiend’s "
                "Fork needs 14 Strength, 8 Dexterity and 13 Arcane. Both build blood loss and take "
                "Charge Forth. Spear Talisman rewards thrust counters. Lord of Blood’s Exultation needs "
                "blood loss nearby.",
                ("er:weapon:16110000", "er:weapon:16540000", "er:accessory:2060", "er:accessory:2160"),
            ),
            Chapter(
                "保留突击也能投矛", "Throwing a Spear While Keeping Charge Forth",
                "拾取的流纹矛需 9 力气、12 灵巧，智力和信仰各 11。它能装突击，用重攻击、冲刺重攻击或骑马重攻击投矛。想加强投掷可带锻造术护符。会给武器附加属性攻击力的战技受限，选战灰时要留意。",
                "Smithscript Spear requires 9 Strength, 12 Dexterity, 11 Intelligence and 11 Faith. "
                "Fit Charge Forth and use a regular, running or mounted heavy to throw it. Smithing "
                "Talisman boosts throws. Ashes whose skills add elemental damage to the weapon are restricted.",
                ("er:weapon:16500000", "er:accessory:8110"),
            ),
            Chapter(
                "隔着一段距离出手", "Launching Ice or Lightning",
                "长矛和骑兵长矛换上冰枪后，先旋转武器，再向前刺出冰枪。古兰桑克斯的雷电需 20 力气、40 灵巧，固定战技古雷电枪能掷出红色雷电。这里蓄力能提高威力，突击按住则是为了跑得更远。",
                "Fit Ice Spear to Pike or Lance to spin the weapon and fire ice with a thrust. Bolt "
                "of Gransax requires 20 Strength and 40 Dexterity. Charging its fixed Ancient Lightning "
                "Spear increases the power of the red bolt. Holding Charge Forth extends the run.",
                ("er:gem:20200", "er:skill:202", "er:weapon:16090000", "er:skill:1049"),
            ),
            Chapter(
                "同样的能力要求，不同的固定战技", "Matching Requirements, Different Fixed Skills",
                "结晶矛和腐败结晶矛都需 10 力气、16 灵巧、16 智力。结晶矛固定贯穿，腐败结晶矛固定突击，还能累积猩红腐败。想保留突击又累积出血，可选首领奖励拷问烛台，需 18 力气、15 灵巧、16 信仰。",
                "Crystal Spear and Rotten Crystal Spear require 10 Strength, 16 Dexterity and 16 Intelligence. "
                "The first has Impaling Thrust. The second has Charge Forth and scarlet rot. For fixed "
                "Charge Forth and blood loss, the boss reward Inquisitor’s Girandole takes 18 Strength, "
                "15 Dexterity and 16 Faith.",
                ("er:weapon:16020000", "er:weapon:16160000", "er:weapon:16130000"),
            ),
            Chapter(
                "两把大矛各有专用突进", "Two Great Spears with Unique Attacks",
                "维克的战矛需 16 力气、20 灵巧、18 信仰。癫火突击向前跳刺引爆癫火，自己也会累积发狂。用穿刺者的追忆换来的穿刺者矛需 14 力气、35 灵巧、18 信仰。梅瑟莫的强攻能再接两次战技，最后从周围刺出群矛。",
                "Vyke’s War Spear needs 16 Strength, 20 Dexterity and 18 Faith. Frenzyflame Thrust "
                "leaps into an explosion and builds madness on you too. Trade Remembrance of the Impaler "
                "for Spear of the Impaler. It needs 14 Strength, 35 Dexterity and 18 Faith. Use Messmer’s Assault "
                "twice more to bring up spears all around.",
                ("er:weapon:17050000", "er:skill:1050", "er:goods:2002901", "er:weapon:17500000", "er:skill:5190"),
            ),
            Chapter(
                "烛台棒和长矛都能升到 +25", "Torchpole and Pike Both Reach +25",
                "烛台棒需 14 力气、15 灵巧，突击固定。它和可换战灰的长矛、骑兵长矛、流纹矛都用锻造石【１】到【８】升至 +24，最后用古龙岩锻造石升至 +25。",
                "Torchpole needs 14 Strength and 15 Dexterity and has fixed Charge Forth. Like Pike, "
                "Lance and Smithscript Spear, it uses Smithing Stones [1] through [8] to reach +24, "
                "then an Ancient Dragon Smithing Stone for +25.",
                ("er:weapon:16080000", *_SMITHING_STONES),
            ),
            Chapter(
                "拷问烛台用哪种石头", "Upgrading Inquisitor’s Girandole",
                "拷问烛台、两把结晶矛、古兰桑克斯的雷电、维克的战矛和穿刺者矛走失色强化。失色锻造石【１】到【９】各升一级，最后一级用古龙岩失色锻造石，升满为 +10。",
                "Inquisitor’s Girandole, both crystal spears, Bolt of Gransax, Vyke’s War Spear and "
                "Spear of the Impaler use Somber Smithing Stones [1] through [9], one grade per level. "
                "A Somber Ancient Dragon Smithing Stone finishes the weapon at +10.",
                _SOMBER_STONES,
            ),
        ),
    ),
    Collection(
        "hammers-prayerful-strike", "锤与大锤的祈祷一击", "Hammers and Prayerful Strike",
        "巨星锤打中就能回一点血，大角槌要打倒敌人才回血。想连身边的同伴一起治疗，可以给这两把大锤换上祈祷一击，让落锤那一下打中敌人。",
        "Great Stars restores a little HP on hit. Greathorn Hammer needs a kill. Put Prayerful Strike "
        "on either great hammer and land the blow to heal nearby allies too.",
        (
            Chapter(
                "巨星锤怎么换出回血的一击", "Putting Prayerful Strike on Great Stars",
                "拾取的巨星锤重 10，需 22 力气、12 灵巧，自带忍耐，发动后短暂提高强韧度并减轻所受伤害。拾取祈祷一击战灰后，可用砥石小刀在赐福替换忍耐。举锤祈祷后往下敲，命中敌人才能给自己和附近同伴回血。",
                "Great Stars weighs 10 and requires 22 Strength and 12 Dexterity. Endure briefly raises "
                "poise and reduces damage taken. Pick up the Prayerful Strike Ash and use a Whetstone Knife "
                "at a grace to replace Endure. Raise the hammer and slam it down. The blow must hit an enemy "
                "to heal you and nearby allies.",
                (
                    "er:weapon:12180000", "er:skill:700", "er:gem:20800", "er:skill:208",
                    "er:goods:8590",
                ),
            ),
            Chapter(
                "大角槌要打倒敌人", "Greathorn Hammer Heals on a Kill",
                "大角槌需 22 力气、10 灵巧，可以从敌人身上取得。它本身的回血要等敌人倒下。保留野蛮咆哮时，吼叫能提高攻击力，效果期间重攻击变成连击。换成祈祷一击后，战技命中就能治疗，不必等这一锤打倒敌人。",
                "Greathorn Hammer is an enemy drop needing 22 Strength and 10 Dexterity. Its own healing "
                "requires a kill. Barbaric Roar raises attack and turns heavies into combos while active. "
                "Swap in Prayerful Strike to heal on a skill hit even if the enemy survives.",
                ("er:weapon:12010000", "er:skill:650"),
            ),
            Chapter(
                "力气不够时先买把锤", "Lower-Strength Hammers from Shops",
                "600 卢恩能买棍棒，只需 10 力气，自带野蛮咆哮。800 卢恩能买锤矛，需 12 力气、7 灵巧，自带踢击，适合对付正在防御的敌人。两把都能装祈祷一击，也能用忍耐战灰试试巨星锤原本的战技。",
                "Club costs 600 runes, needs 10 Strength and starts with Barbaric Roar. Mace costs 800 "
                "runes, takes 12 Strength and 7 Dexterity, and has Kick for guarding enemies. Both take "
                "Prayerful Strike or the Endure Ash if you want the original Great Stars skill.",
                ("er:weapon:11010000", "er:weapon:11000000", "er:skill:503", "er:gem:70000"),
            ),
            Chapter(
                "晨星锤和战镐怎么选", "Morning Star or Warpick",
                "晨星锤需 12 力气、8 灵巧，和巨星锤一样能累积出血。战镐需 11 力气、9 灵巧，锤头能打出突刺攻击。两把都能把踢击换成祈祷一击。鲜血君王的欢愉看附近有没有发生出血，矛护符则看有没有打出突刺反击。",
                "Morning Star takes 12 Strength and 8 Dexterity and builds blood loss like Great Stars. "
                "Warpick takes 11 and 9 and deals piercing damage. Both can trade Kick for Prayerful "
                "Strike. Lord of Blood’s Exultation needs nearby blood loss. Spear Talisman rewards "
                "piercing counterattacks.",
                ("er:weapon:11050000", "er:weapon:11040000", "er:accessory:2160", "er:accessory:2060"),
            ),
            Chapter(
                "连续挥锤和命中回血", "Sustained Swings and Repeated Hits",
                "想让巨星锤接连挥动，可换上盲击。按住战技连续挥锤，再按轻攻击或重攻击追加一击。巨星锤每次命中的少量回复来自锤本身。换成同样能装盲击的晨星锤，也能带神皮襁褓靠连续攻击回血。",
                "Hold Wild Strikes on Great Stars to keep swinging, then finish with a light or heavy "
                "attack. Its small heal on each hit comes from the hammer itself. Morning Star also "
                "takes Wild Strikes. Wear Godskin Swaddling Cloth for healing on successive attacks.",
                ("er:gem:11000", "er:skill:110", "er:accessory:5040"),
            ),
            Chapter(
                "山妖咆哮要用大锤", "Following Troll’s Roar with a Heavy",
                "拾取的巨型锤矛需 28 力气，重 11.5。它和巨星锤都能把忍耐换成山妖咆哮。先吼出冲击波，再按重攻击往下敲。锤矛和晨星锤能装祈祷一击，却装不了这枚咆哮战灰。",
                "Great Mace weighs 11.5 and requires 28 Strength. Like Great Stars it can trade Endure "
                "for Troll’s Roar. Send out a shockwave and follow with a heavy attack to slam the "
                "hammer down. Mace and Morning Star can take Prayerful Strike but lack this roar option.",
                ("er:weapon:12060000", "er:gem:65300", "er:skill:653"),
            ),
            Chapter(
                "敲盾和打破平衡怎么配", "Attacking a Guard and Breaking Stance",
                "对方举盾时，大槌护符能让防御这次攻击的敌人多耗精力。想让敌人更容易失去平衡，可给锤矛或巨型锤矛换岩石剑，同时提高攻击力。想把战技留给祈祷一击，可以在灵药圣杯瓶里调入岩刺破露滴，暂时帮助破势。",
                "Hammer Talisman drains more stamina when an enemy blocks your attack. Fit Cragblade "
                "to Mace or Great Mace for higher attack power and easier stance breaks. To keep "
                "Prayerful Strike, mix Stonebarb Cracked Tear into the Flask of Wondrous Physick for "
                "temporary help with stance breaks.",
                (
                    "er:accessory:2070", "er:gem:60700", "er:skill:607",
                    "er:goods:11026", "er:goods:250",
                ),
            ),
            Chapter(
                "黑铁大锤的圣属性与防御反击", "Holy Damage and Black Steel Greathammer",
                "黑铁大锤需 25 力气、11 灵巧、17 信仰，额外附圣能增强威力。祈祷一击战灰能选神圣属性。想从远处放出金色刀刃并暂时附圣，可以改装神圣刀刃。用这把大锤防御反击还能释放祷告的力量，可配曲剑护符。",
                "Black Steel Greathammer needs 25 Strength, 11 Dexterity and 17 Faith and benefits from "
                "added holy damage. Prayerful Strike offers Sacred affinity. Sacred Blade fires a golden "
                "projectile and adds holy damage temporarily. The hammer’s guard counters release a prayer and "
                "pair with Curved Sword Talisman.",
                ("er:weapon:12520000", "er:gem:20100", "er:skill:201", "er:accessory:2200"),
            ),
            Chapter(
                "按圣属性还是按战技配护符", "Boosting Holy Damage or Skills",
                "选神圣属性后，想提高圣属性攻击力，可在灵药里加入带圣破露滴。圣对蝎也能提高圣属性攻击力，代价是自身减伤率下降。要提高战技伤害可用亚历山大的碎片，想少花专注值则用卡利亚徽章。",
                "For a Sacred weapon, mix Holy-Shrouding Cracked Tear into your Physick for a temporary "
                "holy boost. Sacred Scorpion Charm raises holy damage at the cost of damage negation. "
                "Use Shard of Alexander for skill damage or Carian Filigreed Crest for lower skill FP costs.",
                ("er:goods:11031", "er:accessory:2030", "er:accessory:1231", "er:accessory:6020"),
            ),
            Chapter(
                "两把斗技锤，哪把能累积腐败", "Which Battle Hammer Builds Rot",
                "斗技锤和腐败斗技锤同需 26 力气、8 灵巧，都自带夸耀咆哮，能提高攻防和精力恢复速度。两把都能换祈祷一击。想靠锤本身累积猩红腐败就选腐败斗技锤，附近发生中毒或腐败时，腐败眷属的欢愉才会增伤。",
                "Battle Hammer and Rotten Battle Hammer take 26 Strength and 8 Dexterity. Both can "
                "trade Braggart’s Roar, which improves attack, defense and stamina recovery, for Prayerful "
                "Strike. Choose the rotten hammer for rot buildup. Kindred of Rot’s Exultation needs "
                "poisoning or rot nearby.",
                ("er:weapon:12020000", "er:weapon:12210000", "er:skill:654", "er:accessory:2170"),
            ),
            Chapter(
                "流纹大槌用重攻击投掷", "Throwing Smithscript Greathammer",
                "流纹大槌需 20 力气、10 灵巧，智力和信仰各 11。能把忍耐换成祈祷一击。想投掷就用重攻击或冲刺重攻击，旋身后把大槌甩出去，可配锻造术护符。选战灰时避开会给武器附加属性攻击力的战技。",
                "Smithscript Greathammer needs 20 Strength, 10 Dexterity, 11 Intelligence and 11 Faith. "
                "It can swap Endure for Prayerful Strike. Use a regular or running heavy for a spinning "
                "throw and consider Smithing Talisman. Avoid Ashes whose skills add elemental damage to "
                "the weapon.",
                ("er:weapon:12500000", "er:accessory:8110"),
            ),
            Chapter(
                "两把自带吸血战技的锤", "Two Fixed Skills That Drain HP",
                "梵雷的花束需 8 力气、16 灵巧、24 感应。鲜血征收先旋身再连刺，从命中的目标身上夺取血量。吞世权杖需 24 力气、20 灵巧、25 信仰，发动吞世把权杖立在地上，从四周敌人身上吸取血量。两把都不能换祈祷一击。",
                "Varré’s Bouquet needs 8 Strength, 16 Dexterity and 24 Arcane. Blood Tax spins into "
                "thrusts that drain HP on hit. Devourer’s Scepter takes 24 Strength, 20 Dexterity and "
                "25 Faith. Plant it with Devourer of Worlds to drain nearby foes. Both skills are fixed.",
                ("er:weapon:11060000", "er:skill:108", "er:weapon:12200000", "er:skill:1183"),
            ),
            Chapter(
                "让两把锤都用祈祷一击", "Keeping Prayerful Strike on Two Hammers",
                "想让锤矛和巨星锤都装着祈祷一击，可带失力战灰找铁匠修古复制。两把武器分别强化，和黑铁大锤、流纹大槌一样，用锻造石【１】到【８】升至 +24，再用古龙岩锻造石升到 +25。",
                "Bring Lost Ashes of War to Smithing Master Hewg for a copy of Prayerful Strike to keep "
                "on both Mace and Great Stars. Upgrade each separately. Like Black Steel Greathammer and "
                "Smithscript Greathammer they use Smithing Stones [1] to [8] for +24, then an Ancient "
                "Dragon Smithing Stone for +25.",
                ("er:goods:10070", "er:npc:121300", *_SMITHING_STONES),
            ),
            Chapter(
                "玛莉卡的石槌跳起再敲", "Marika’s Hammer and Its Leaping Slam",
                "艾尔登的追忆能换玛莉卡的石槌，需 20 力气、12 灵巧、19 信仰。固定战技黄金碎击从空中落锤。它和梵雷的花束、吞世权杖都用失色锻造石【１】到【９】逐级强化，最后用古龙岩失色锻造石升到 +10。",
                "Trade Elden Remembrance for Marika’s Hammer. It needs 20 Strength, 12 Dexterity and "
                "19 Faith and has the fixed leaping slam Gold Breaker. Like Varré’s Bouquet and "
                "Devourer’s Scepter it uses Somber Smithing Stones [1] through [9] followed by a Somber "
                "Ancient Dragon Smithing Stone for +10.",
                ("er:goods:2963", "er:weapon:11150000", "er:skill:1029", *_SOMBER_STONES),
            ),
        ),
    ),
    Collection(
        "halberds-spinning-slash", "戟与回旋斩", "Halberds and Spinning Slash",
        "剑刃戟的回旋斩要再按一次战技才会追击。想持续转动武器、再选轻重攻击收招，找的是回旋击。龙戟也会回旋斩，却不能像剑刃戟那样换招。",
        "Use Spinning Slash again on a Glaive for a follow-up. For a sustained spin and a choice of light "
        "or heavy finish, fit Spinning Strikes. Dragon Halberd has Spinning Slash and keeps it permanently.",
        (
            Chapter(
                "剑刃戟拿到就能转身斩", "Spinning Slash on a Glaive",
                "剑刃戟可从敌人身上取得，需 18 力气、15 灵巧，重 10。发动回旋斩时身体跟着刀刃一起回转，想再砍一刀就再按一次战技。黑夜骑兵剑刃戟也自带这招，是首领奖励，重 12，需 26 力气、10 灵巧。",
                "Glaive is an enemy drop weighing 10. It takes 18 Strength and 15 Dexterity. Turn with "
                "the blade on Spinning Slash and press the skill again to follow up. Nightrider Glaive, "
                "a boss reward weighing 12, starts with the same skill at 26 Strength and 10 Dexterity.",
                ("er:weapon:18090000", "er:skill:103", "er:weapon:18050000"),
            ),
            Chapter(
                "买来的戟怎么换掉突击", "Replacing Charge Forth on a Halberd",
                "戟售价 1200 卢恩，需 14 力气、12 灵巧。它和同样要求的失乡骑士戟原本会突击。想换回旋斩，可另花 1200 卢恩买战灰，拿到砥石小刀后在赐福装上。战灰提供锋利属性，铁制砥石刀还能追加厚重和优质选项。",
                "Halberd costs 1,200 runes. It and Banished Knight’s Halberd need 14 Strength and "
                "12 Dexterity and start with Charge Forth. Buy the Spinning Slash Ash for another 1,200 "
                "runes and fit it at a grace with a Whetstone Knife. It offers Keen. An Iron Whetblade "
                "adds Heavy and Quality.",
                (
                    "er:weapon:18000000", "er:weapon:18030000", "er:skill:105", "er:gem:10300",
                    "er:goods:8590", "er:goods:8970",
                ),
            ),
            Chapter(
                "回旋击要按住，收招分轻重", "Hold Spinning Strikes, Then Choose a Finish",
                "给剑刃戟或戟装回旋击战灰，可选优质属性。按住战技让武器持续转动，这时还能拨开飞来的箭。想接最后一下，就在旋转时按轻攻击或重攻击。要用再次发动战技的追击，就换回回旋斩。",
                "Glaive and Halberd can take the Quality Ash Spinning Strikes. Hold the skill to keep the "
                "weapon spinning and deflect arrows. Press light or heavy during the spin for a finisher. "
                "Return to Spinning Slash if you prefer a second skill input.",
                ("er:gem:11100", "er:skill:111"),
            ),
            Chapter(
                "想拿轻一点的戟", "Lighter Halberds",
                "昆虫剑刃戟重 7，力气和灵巧各需 13，自带回旋斩，还会稍微提高物理以外的减伤率。琉森戟可通过拾取获得，也重 7，需 15 力气、12 灵巧，以突刺为主，能从侧面绕过防御。它自带突击，可改用回旋斩或回旋击。",
                "Pest’s Glaive weighs 7, takes 13 Strength and 13 Dexterity, comes with Spinning Slash "
                "and slightly improves nonphysical damage negation. Lucerne also weighs 7, needs 15 and "
                "12 and can thrust around a guard. Replace its Charge Forth with either spinning Ash.",
                ("er:weapon:18010000", "er:weapon:18020000"),
            ),
            Chapter(
                "守卫剑枪和两把恶兵武器", "Guardian’s Swordspear and the Vulgar Militia Pair",
                "守卫剑枪需 17 力气、16 灵巧，灵巧对攻击力影响较大。恶兵锯齿刀需 15 力气、13 灵巧，能累积出血。恶兵钩剑需 14 力气、16 灵巧，能绕过防御。三把都自带回旋斩，想改成按住持续转动都能装回旋击。",
                "Guardian’s Swordspear takes 17 Strength and 16 Dexterity and benefits strongly from "
                "Dexterity. Vulgar Militia Saw takes 15 and 13 and builds blood loss. Vulgar Militia "
                "Shotel takes 14 and 16 and can reach around a guard. All three can trade their native "
                "Spinning Slash for Spinning Strikes.",
                ("er:weapon:18110000", "er:weapon:18070000", "er:weapon:18130000"),
            ),
            Chapter(
                "边转边往前走，选哪一招", "Closing In with a Spinning Attack",
                "剑刃戟和守卫剑枪都能换剑舞或幻影共击。剑舞向前连着旋身上砍，再按战技转为下砍。幻影共击会叫出幻影，一起突进上砍，也能再按战技追击。",
                "Glaive and Guardian’s Swordspear take Sword Dance and Phantom Slash. Sword Dance "
                "advances with spinning upward cuts and follows with a downward cut on a second input. "
                "Phantom Slash rushes in beside a phantom for a rising cut and also takes a follow-up.",
                ("er:gem:12400", "er:skill:124", "er:gem:22500", "er:skill:225"),
            ),
            Chapter(
                "围着自己卷起风暴或黑焰", "Raising a Storm or a Black Flame Vortex",
                "黑夜骑兵剑刃戟和戟都能换唤起风暴或黑焰漩涡。唤起风暴在身边卷起风暴，能再按战技追击两次。黑焰漩涡先转动武器再往地上刺，按住战技，旋转过程中就能卷起黑焰。",
                "Nightrider Glaive and Halberd take Stormcaller and Black Flame Tornado. Stormcaller "
                "raises a storm around you and allows two more skill inputs. Black Flame Tornado spins "
                "the weapon and plants it in the ground. Hold the skill to raise flames during the spin.",
                ("er:gem:12300", "er:skill:123", "er:gem:22100", "er:skill:221"),
            ),
            Chapter(
                "战技伤害和连续命中分开配", "Skill Damage and Successive Hits",
                "用回旋斩追击时，亚历山大的碎片能提高战技伤害，卡利亚徽章能减少战技消耗的专注值。想靠连续命中提高攻击力，可装备带翼剑徽章，或把连刺破露滴调进灵药圣杯瓶。后两种都要接连打中敌人。",
                "Shard of Alexander boosts skill damage, while Carian Filigreed Crest cuts skill FP "
                "costs. For attack power from successive hits, wear Winged Sword Insignia or mix "
                "Thorny Cracked Tear into the Flask of Wondrous Physick. Both depend on landing hits "
                "in succession.",
                (
                    "er:accessory:1231", "er:accessory:6020", "er:accessory:2080",
                    "er:goods:11013", "er:goods:250",
                ),
            ),
            Chapter(
                "石像鬼戟和黑戟能不能换招", "Which Gargoyle Halberd Takes Ashes",
                "石像鬼戟和石像鬼黑戟都需 26 力气、10 灵巧，重 12，都有回旋斩。拾取的石像鬼戟能换回旋击。首领奖励石像鬼黑戟还需 22 信仰，带圣属性攻击力，回旋斩固定。",
                "Gargoyle’s Halberd and Gargoyle’s Black Halberd weigh 12, need 26 Strength and "
                "10 Dexterity and start with Spinning Slash. The former is a pickup and accepts Spinning "
                "Strikes. The latter is a boss reward that also needs 22 Faith, deals holy damage and "
                "has a fixed skill.",
                ("er:weapon:18150000", "er:weapon:18160000"),
            ),
            Chapter(
                "龙戟的冰雷能不能移到别的戟上", "Ice Lightning on Dragon Halberd",
                "首领奖励龙戟需 22 力气、10 灵巧，武器带有冰雷之力，回旋斩固定。给普通戟装回旋斩战灰，只是换到旋身斩击和追击。要用龙戟的冰雷，就得拿龙戟本身。",
                "Dragon Halberd is a boss reward requiring 22 Strength and 10 Dexterity. Its Spinning "
                "Slash is fixed. The Ash gives a regular Halberd the spinning cut and follow-up. The "
                "ice lightning belongs to Dragon Halberd itself.",
                ("er:weapon:18140000",),
            ),
            Chapter(
                "跳斩与追踪怨魂", "A Leaping Slash or Pursuing Spirits",
                "罗蕾塔的战镰需 20 力气、15 灵巧、20 智力。固定的罗蕾塔的斩击向前跃起，以辉石魔力斩下。想给剑刃戟用这招，可装同名战灰。灵魂剑刃戟需 14 力气、17 灵巧、16 智力，固定的怨魂斩会在旋身时唤出追敌的怨魂，再按战技可追击。",
                "Loretta’s War Sickle takes 20 Strength, 15 Dexterity and 20 Intelligence. Its fixed "
                "Loretta’s Slash leaps into a magic cut. Glaive accepts the Ash of that name. Spirit "
                "Glaive takes 14 Strength, 17 Dexterity and 16 Intelligence. Its fixed Rancor Slash "
                "summons pursuing spirits as you turn. Press the skill again to follow up.",
                ("er:weapon:18100000", "er:skill:118", "er:gem:11800", "er:weapon:18500000", "er:skill:5250"),
            ),
            Chapter(
                "花蕾刀的两次挥斩", "Two Sweeps with Poleblade of the Bud",
                "用花蕾圣女的追忆换花蕾刀，需 14 力气、22 灵巧、20 感应。武器本身能累积猩红腐败，固定战技萝蜜娜的解厄伴着腐败蝴蝶大幅挥斩两次。想用腐败眷属的欢愉增伤，要等附近实际发生中毒或腐败。",
                "Trade Remembrance of the Saint of the Bud for Poleblade of the Bud. It needs 14 Strength, "
                "22 Dexterity and 20 Arcane and builds scarlet rot. Its fixed Romina’s Purification "
                "sweeps twice amid butterflies. Kindred of Rot’s Exultation needs poisoning or rot nearby.",
                ("er:goods:2002904", "er:weapon:18510000", "er:skill:5300", "er:accessory:2170"),
            ),
            Chapter(
                "残缺波纹戟的回旋斩固定，也能升到 +25", "A Fixed Spin on a +25 Halberd",
                "残缺波纹戟需 12 力气、12 灵巧、20 感应，提升感应能增加攻击力。它不能换战灰，却和戟、剑刃戟、石像鬼戟一样，用锻造石【１】到【８】升至 +24，再用古龙岩锻造石升至 +25。",
                "Ripple Crescent Halberd needs 12 Strength, 12 Dexterity and 20 Arcane and scales with "
                "Arcane. Its skill is fixed. Like Halberd, Glaive and Gargoyle’s Halberd it uses Smithing "
                "Stones [1] through [8] to reach +24 and an Ancient Dragon Smithing Stone for +25.",
                ("er:weapon:18060000", *_SMITHING_STONES),
            ),
            Chapter(
                "哪些戟要留失色锻造石", "Saving Somber Stones",
                "龙戟、石像鬼黑戟、罗蕾塔的战镰、灵魂剑刃戟和花蕾刀都用失色锻造石【１】到【９】逐级强化。最后升到 +10 的材料是古龙岩失色锻造石。",
                "Dragon Halberd, Gargoyle’s Black Halberd, Loretta’s War Sickle, Spirit Glaive and "
                "Poleblade of the Bud use Somber Smithing Stones [1] to [9], one grade per level. Finish "
                "at +10 with a Somber Ancient Dragon Smithing Stone.",
                _SOMBER_STONES,
            ),
        ),
    ),
)
