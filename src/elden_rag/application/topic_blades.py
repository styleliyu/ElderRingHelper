"""Katanas, great katanas and light greatswords, grouped by skill and upgrade path."""

from .topic_collection_model import Chapter, Collection


_SMITHING_STONES = (
    "er:goods:10100", "er:goods:10101", "er:goods:10102", "er:goods:10103", "er:goods:10104",
    "er:goods:10105", "er:goods:10106", "er:goods:10107", "er:goods:10140",
)
_SOMBER_STONES = (
    "er:goods:10160", "er:goods:10161", "er:goods:10162", "er:goods:10163", "er:goods:10164",
    "er:goods:10165", "er:goods:10166", "er:goods:10167", "er:goods:10200", "er:goods:10168",
)
_BELLS = Chapter(
    "矿工铃珠能补哪些石头", "Restocking Stones with Miners’ Bell Bearings",
    "把铃珠交给孪生老妪。锻造石矿工的铃珠【１】到【４】每颗解锁两档锻造石。失色石矿工的铃珠前四颗也各管两档，第五颗解锁失色锻造石【９】。升满级的古龙岩材料要另找。",
    "Give the bearings to the Twin Maiden Husks. The first four bearings in each series unlock two stone "
    "grades apiece. The fifth Somberstone Miner’s Bell Bearing unlocks Somber Smithing Stone [9]. The final "
    "ancient dragon stones come from other sources.",
    (
        "er:goods:8951", "er:goods:8952", "er:goods:8953", "er:goods:8954", "er:goods:8955",
        "er:goods:8956", "er:goods:8957", "er:goods:8958", "er:goods:8959", "er:npc:160000",
    ),
)


BLADES: tuple[Collection, ...] = (
    Collection(
        "katanas", "刀与居合", "Katanas and Unsheathe",
        "打刀和长牙都能收刀后接轻、重攻击。想把拔刀斩送到远处，可选名刀月隐。想用刀穿过防御，可换突刺或用黑夜刀。",
        "Uchigatana and Nagakiba can draw into a light or heavy attack. Moonveil extends the cut with a "
        "wave. Piercing Fang or Sword of Night can get through a guard.",
        (
            Chapter(
                "打刀与长牙的居合", "Unsheathe with Uchigatana and Nagakiba",
                "打刀要 11 力气、15 灵巧，可在死亡降临的地下墓地附近找。长牙要 18 力气、22 灵巧，刀身更长。两把刀的默认战技都是居合，收刀摆好架式，接轻攻击或重攻击拔刀快斩。",
                "Find the Uchigatana near Deathtouched Catacombs. It needs 11 Strength and 15 Dexterity. "
                "The longer Nagakiba needs 18 and 22. Both have Unsheathe as their default skill. Sheathe "
                "the blade and use a light or heavy attack for a quick draw.",
                (
                    "er:weapon:9000000", "er:weapon:9010000", "er:skill:114", "er:gem:11400",
                    "er:place:30110",
                ),
            ),
            Chapter(
                "尤拉的长牙与破防突刺", "Yura’s Nagakiba and Piercing Fang",
                "按尤拉的支线指引，在玛莉卡第二教堂与他交谈可获得长牙。想对付举盾的敌人，打刀和长牙都能换上突刺或贯穿。突刺直取防御后的目标，贯穿则先蓄力再向前刺出。",
                "Yura’s quest points to a conversation at the Second Church of Marika for the Nagakiba. "
                "Both katanas can take Piercing Fang or Impaling Thrust to pierce guards. The latter builds "
                "power before the thrust.",
                (
                    "er:gem:10200", "er:skill:102", "er:npc:131800", "er:place:6300301", "er:gem:10100",
                    "er:skill:101",
                ),
            ),
            Chapter(
                "保留居合与更换属性", "Keeping Unsheathe and Choosing an Affinity",
                "居合战灰的拾取线索在宁姆格福驿站街遗迹的地下室一带。拿到砥石小刀后可在赐福装战灰。铁制砥石刀可选厚重偏力气、锋利偏灵巧，或优质兼顾两者。复制战灰要带失力战灰找铁匠修古。",
                "Look for the Unsheathe Ash near Waypoint Ruins Cellar in Limgrave. A Whetstone Knife lets "
                "you fit Ashes at a grace. The Iron Whetblade offers Heavy for Strength, Keen for Dexterity "
                "and Quality for equal scaling in both. Hewg can duplicate an Ash with Lost Ashes of War.",
                ("er:goods:8590", "er:goods:8970", "er:place:610018", "er:goods:10070", "er:npc:121300"),
            ),
            Chapter(
                "左手持盾时怎么拔刀", "Drawing with a Shield in Hand",
                "拿打刀配左手黄铜盾，盾上原本就是无战技，可以直接使出居合。若换了带格挡的盾，想保留弹反就双手共持刀再拔刀，想一直单手用居合则给可换招的盾装无战技。",
                "A Brass Shield starts with No Skill, leaving Unsheathe available on the right. With a Parry "
                "shield, two-hand the katana to draw without losing the parry setup, or fit No Skill on a "
                "compatible shield to draw one-handed.",
                ("er:weapon:31130000", "er:skill:10", "er:gem:30900", "er:skill:302", "er:goods:9140"),
            ),
            Chapter(
                "名刀月隐的拔刀光波", "Moonveil’s Transient Moonlight",
                "想在拔刀时打到刀尖以外，可在盖尔坑道找名刀月隐。它需 12 力气、18 灵巧、23 智力。隙间月影和居合一样能接轻、重攻击，还会放出光波。智力差一点可带观星少女的传说。",
                "Moonveil at Gael Tunnel needs 12 Strength, 18 Dexterity and 23 Intelligence. Transient "
                "Moonlight sends a wave beyond the blade on either draw attack. Stargazer Heirloom helps "
                "meet the Intelligence requirement.",
                ("er:weapon:9060000", "er:skill:1178", "er:place:32070", "er:accessory:1080"),
            ),
            Chapter(
                "连星剑的追击与铁陨石刀的牵引", "Star-Lined Sword and Meteoric Ore Blade",
                "击败“亚人女王”玛丽戈可得连星剑。它要 10 力气、23 灵巧、21 智力，翁吉的连星最多能追击两次。铁陨石刀要 15 力气、14 灵巧、18 智力。它的重力能拉近周围敌人，打刀和长牙也能装同名战灰。",
                "Defeat Demi-Human Queen Marigga for the Star-Lined Sword. It needs 10 Strength, 23 "
                "Dexterity and 21 Intelligence. Onze’s Line of Stars has two follow-ups. Meteoric Ore Blade "
                "needs 15 Strength, 14 Dexterity and 18 Intelligence. Its Gravitas pulls foes in and is "
                "also an Ash for Uchigatana and Nagakiba.",
                (
                    "er:weapon:2520000", "er:skill:5040", "er:npc:905730600", "er:weapon:9030000",
                    "er:skill:209", "er:gem:20900",
                ),
            ),
            Chapter(
                "玛莲妮亚的义手刀与水鸟乱舞", "Hand of Malenia and Waterfowl Dance",
                "用腐败女神的追忆可换玛莲妮亚的义手刀，需 16 力气、48 灵巧。水鸟乱舞跃起连斩，落招后还能再发动两次追击。灵巧不够时可用义手剑士的传说，或调配灵巧瘤结晶露滴暂时补足。",
                "Trade the Remembrance of the Rot Goddess for the Hand of Malenia. It requires 16 Strength "
                "and 48 Dexterity. Waterfowl Dance starts with a leaping flurry and allows two follow-ups. "
                "Prosthesis-Wearer Heirloom or Dexterity-knot Crystal Tear can help with Dexterity.",
                (
                    "er:weapon:9020000", "er:skill:1028", "er:goods:2954", "er:npc:902120000",
                    "er:accessory:1070", "er:goods:11022",
                ),
            ),
            Chapter(
                "尸山血海与出血增伤", "Rivers of Blood and Blood Loss",
                "老翁的尸山血海需 12 力气、18 灵巧、20 感应，刀身兼有物理和火属性攻击。再次发动尸横遍野能延长连击。缺感应可带外在神祇的传说，附近有人出血时白面具和鲜血君王的欢愉都能提高攻击力。",
                "Okina’s Rivers of Blood needs 12 Strength, 18 Dexterity and 20 Arcane. It deals physical "
                "and fire damage. Repeat Corpse Piler for more bloody slashes. Outer God Heirloom adds "
                "Arcane. White Mask and Lord of Blood’s Exultation reward blood loss nearby.",
                (
                    "er:weapon:9040000", "er:skill:1177", "er:npc:135500", "er:accessory:8020",
                    "er:protector:680000", "er:accessory:2160",
                ),
            ),
            Chapter(
                "切腹、血刃与血属性", "Seppuku, Blood Blade and Blood Affinity",
                "打刀和长牙都能用切腹消耗血量强化刀刃，或用血刃隔空累积出血。想保留居合，可用漆黑砥石刀配合居合战灰选血属性。两把刀升至 +25 时，出血基础累积量从标准的 45 变为血属性的 82。",
                "Uchigatana and Nagakiba can spend HP on Seppuku or build blood loss at range with Blood "
                "Blade. Use the Black Whetblade with the Unsheathe Ash to keep the draw and choose Blood. "
                "At +25 both blades have 45 base bleed buildup on Standard and 82 on Blood.",
                ("er:gem:60600", "er:skill:606", "er:gem:22400", "er:skill:224", "er:goods:8974"),
            ),
            Chapter(
                "打刀换连斩还是换步法", "Following Up or Repositioning",
                "对手总退到刀尖外，打刀和长牙都能换剑舞，旋身贴近后再发动可接下劈。只想绕到对手身边，可换碎步，锁定后侧移。要跨过更远的距离则选猎犬步法。三招都会换掉居合。",
                "Sword Dance closes the gap with rising cuts and can finish with a downward slash. For "
                "movement alone, lock on and circle with Quickstep or travel farther with Bloodhound’s Step. "
                "Each replaces Unsheathe on either katana.",
                (
                    "er:gem:12400", "er:skill:124", "er:gem:80000", "er:skill:800",
                    "er:gem:80100", "er:skill:801",
                ),
            ),
            Chapter(
                "蛇骨刀的剧毒与二连斩", "Serpentbone Blade and Double Slash",
                "火山官邸一带能找到蛇骨刀的线索。它要 11 力气、22 灵巧，带 66 点中毒累积，二连斩固定。低身连斩后至多能接两次追击。想让出血刀也用这招，可给打刀或长牙装二连斩战灰。",
                "Follow the Volcano Manor lead for Serpentbone Blade. It needs 11 Strength and 22 Dexterity "
                "and has 66 poison buildup. Its fixed Double Slash allows two follow-ups. Fit the matching "
                "Ash on Uchigatana or Nagakiba to use the move on a bleed weapon.",
                ("er:weapon:9080000", "er:skill:112", "er:gem:11200", "er:place:16000"),
            ),
            Chapter(
                "龙鳞刀的冰雷剑", "Dragonscale Blade and Ice Lightning Sword",
                "龙人士兵的奖励龙鳞刀只需 12 力气、20 灵巧。冰雷剑引雷下劈，之后刀身仍缠绕冰雷。若想给打刀或长牙留下寒气，可改装寒气冻雾，在挥刀时铺开冷雾。",
                "Dragonscale Blade is a Dragonkin Soldier reward requiring 12 Strength and 20 Dexterity. "
                "Ice Lightning Sword leaves the blade charged after the downward strike. Chilling Mist "
                "gives Uchigatana or Nagakiba a frosty coating and releases a cloud.",
                ("er:weapon:9070000", "er:skill:1043", "er:npc:904650600", "er:gem:22700", "er:skill:227"),
            ),
            Chapter(
                "黑夜刀与约兰的覆眼膜选择", "Sword of Night and Jolán’s Irises",
                "黑夜刀需 11 力气、20 灵巧。夜暗斩击能蓄力，连续的无形斩击无法用防御挡下。按约兰的支线指引，在玛努斯·美特大教堂给她黑暗覆眼膜可得刀，给赐福覆眼膜则可得她的骨灰。",
                "Sword of Night requires 11 Strength and 20 Dexterity. Witching Hour Slash can be charged "
                "and bypasses guards. Jolán’s quest at the Cathedral of Manus Metyr links the Iris of "
                "Occultation to the sword and the Iris of Grace to her spirit ashes.",
                (
                    "er:weapon:9500000", "er:skill:5260", "er:npc:140900", "er:place:690006",
                    "er:goods:2002130", "er:goods:2002120", "er:goods:2219000",
                ),
            ),
            Chapter(
                "拔刀蓄势与连斩配装", "Drawing from Stance or Chaining Hits",
                "维持架式一段时间再拔刀，蕾菈娜的浮雕坠饰能加强接下来的一击。想连斩时逐渐提高攻击力，可选带翼剑徽章、腐败翼剑徽章或米莉森的义手。想把连续命中换成回血可选神皮襁褓。",
                "Rellana’s Cameo rewards holding a stance before striking. The Winged Sword Insignias and "
                "Millicent’s Prosthesis raise attack power with successive hits. Godskin Swaddling Cloth "
                "turns repeated hits into healing instead.",
                (
                    "er:accessory:8220", "er:accessory:2080", "er:accessory:2081", "er:accessory:1250",
                    "er:accessory:5040",
                ),
            ),
            Chapter(
                "夜暗斩击的蓄力与拔刀消耗", "Charging Witching Hour Slash and Paying for Draws",
                "用黑夜刀等空当蓄满夜暗斩击，可选葛孚雷的肖像。居合靠维持架式再接攻击，适合浮雕坠饰。想让攻击类战技直接增伤可带亚历山大的碎片，频繁拔刀缺专注值则换卡利亚徽章。",
                "Godfrey Icon suits a charged Witching Hour Slash. With Unsheathe, hold the stance before "
                "drawing for the Cameo. Shard of Alexander boosts damaging skills, while Carian Filigreed "
                "Crest saves FP on repeated draws.",
                ("er:accessory:3090", "er:accessory:1231", "er:accessory:6020"),
            ),
            Chapter(
                "锻造石强化的三把刀", "Katanas That Use Smithing Stones",
                "打刀、长牙和蛇骨刀都能用锻造石升到 +25。蛇骨刀虽走普通强化路线，却不能换战灰或质变。锻造石【１】至【８】每档管三级，+24 之后用古龙岩锻造石。",
                "Uchigatana, Nagakiba and Serpentbone Blade reach +25 with Smithing Stones. Serpentbone "
                "Blade keeps its skill and affinity. Each grade from 1 to 8 covers three levels. An Ancient "
                "Dragon Smithing Stone takes the blade past +24.",
                _SMITHING_STONES,
            ),
            Chapter(
                "失色锻造石强化的刀", "Katanas That Use Somber Smithing Stones",
                "名刀月隐、铁陨石刀、连星剑、玛莲妮亚的义手刀、尸山血海、龙鳞刀和黑夜刀都保留各自战技。失色锻造石的编号对应 +1 到 +9，升 +10 用古龙岩失色锻造石。",
                "Moonveil, Meteoric Ore Blade, Star-Lined Sword, Hand of Malenia, Rivers of Blood, "
                "Dragonscale Blade and Sword of Night keep their skills. Match Somber Smithing Stones to "
                "levels +1 through +9. Finish at +10 with a Somber Ancient Dragon Smithing Stone.",
                _SOMBER_STONES,
            ),
            _BELLS,
        ),
    ),
    Collection(
        "great-katanas", "大刀与伤龙斩", "Great Katanas and Dragonwound Slash",
        "猎龙大刀能蓄力跃斩，罗刹大刀能连续横扫。想自己换战灰，大刀和芦苇大刀都能把大上段换成箭步或重力旋刺。",
        "Charge Dragonwound Slash for a leaping cut or use Rakshasa’s Great Katana for repeated sweeps. "
        "Great Katana and Reed Great Katana can swap Overhead Stance for Stamp or Spinning Gravity Thrust.",
        (
            Chapter(
                "猎龙大刀与伤龙斩的蓄力", "Charging Dragonwound Slash",
                "猎龙大刀要 15 力气、20 灵巧，对龙有额外伤害。伤龙斩跳至高处再下劈，蓄力能把剑气打向前方。想拿这把刀，可去龙洞找古龙人。",
                "Dragon-Hunter’s Great Katana requires 15 Strength and 20 Dexterity and deals extra damage "
                "to dragons. Dragonwound Slash cuts down from the top of a leap. Charge it to send a wave "
                "forward. Seek the Ancient Dragon-Man in Dragon’s Pit.",
                ("er:weapon:66510000", "er:skill:5000", "er:place:43010", "er:npc:140700"),
            ),
            Chapter(
                "大刀、芦苇大刀与大上段", "Great Katana, Reed Great Katana and Overhead Stance",
                "大刀需 14 力气、18 灵巧，重 9。芦苇大刀需 11 力气、16 灵巧，重 10，拾取线索在法洛斯要塞附近。两把都自带大上段，举刀后接轻攻击会踏前下劈，接重攻击会连续下劈。",
                "Great Katana needs 14 Strength and 18 Dexterity and weighs 9. Reed Great Katana weighs 10 "
                "and needs 11 Strength and 16 Dexterity. Look near Fort Faroth. Both start with Overhead "
                "Stance. Light attack steps into a chop and heavy attack chains chops.",
                (
                    "er:weapon:66500000", "er:weapon:66530000", "er:skill:4110", "er:gem:411000",
                    "er:place:640021",
                ),
            ),
            Chapter(
                "罗刹大刀的割草与反击风险", "Rakshasa’s Great Katana and Weed Cutter",
                "罗刹大刀需 12 力气、27 灵巧。反复发动割草能左右扫斩，直到精力耗尽。出刀时挨打不易硬直，但受到的伤害也会增加。要留出翻滚的余力，可以提早停手。",
                "Rakshasa’s Great Katana needs 12 Strength and 27 Dexterity. Repeat Weed Cutter to keep "
                "sweeping until stamina runs out. Attacks resist interruption but leave you taking more "
                "damage. Stop early to save stamina for a roll.",
                ("er:weapon:66520000", "er:skill:5450", "er:npc:142300"),
            ),
            Chapter(
                "罗刹防具的伤害取舍", "Rakshasa Armor and Incoming Damage",
                "罗刹头盔、铠甲、臂甲和腿甲都能提高造成的伤害，代价是自己也会受更多伤害。常靠割草硬接敌人反击时，穿戴前要把这份风险算进去。",
                "Each piece of Rakshasa’s armor raises outgoing damage at the cost of taking more damage. "
                "This trade matters if you often keep swinging through counterattacks with Weed Cutter.",
                (
                    "er:protector:5160000", "er:protector:5160100", "er:protector:5160200",
                    "er:protector:5160300",
                ),
            ),
            Chapter(
                "保留大上段与更换战灰", "Keeping Overhead Stance or Changing Ashes",
                "大刀和芦苇大刀都能换战灰，猎龙大刀和罗刹大刀的战技固定。砥石小刀用来在赐福换招。大上段战灰自带锋利属性，铁制砥石刀还能选厚重或优质。力气或灵巧不足可分别用碎星的传说、义手剑士的传说补足。",
                "Great Katana and Reed Great Katana accept Ashes. Dragon-Hunter’s and Rakshasa’s keep their "
                "unique skills. Overhead Stance offers Keen. Use the Whetstone Knife at a grace and the "
                "Iron Whetblade to choose Heavy for Strength or Quality for both physical stats. "
                "Starscourge Heirloom adds Strength and Prosthesis-Wearer Heirloom adds Dexterity.",
                ("er:goods:8590", "er:goods:8970", "er:accessory:1060", "er:accessory:1070"),
            ),
            Chapter(
                "大上段等出手，勇猛狮子斩接追击", "Holding Overhead Stance or Flipping Forward",
                "想等敌人靠近再下劈，维持大上段片刻，让蕾菈娜的浮雕坠饰强化接招。想主动翻身劈过去，大刀和芦苇大刀都能改用狮子斩。换勇猛狮子斩时，第一击后再发动一次才能接第二轮。",
                "Hold Overhead Stance for Rellana’s Cameo while the enemy approaches. To close in yourself, "
                "fit Lion’s Claw on the Great Katana or Reed Great Katana. With Savage Lion’s Claw, use the "
                "skill again after the first strike for a follow-up.",
                ("er:accessory:8220", "er:gem:10000", "er:skill:100", "er:gem:415000", "er:skill:4150"),
            ),
            Chapter(
                "箭步上砍与回旋斩", "Stamp with an Upward Cut or Sweep",
                "给大刀或芦苇大刀装箭步，压低身体稳住架式后接重攻击。想从下方挑起敌人就选上砍，身边有多个目标则选回旋斩，横扫的范围更合适。",
                "On either customizable great katana, use Stamp to brace and follow with a heavy attack. "
                "Choose Upward Cut to strike from below or Sweep to hit enemies around you.",
                ("er:gem:10600", "er:skill:106", "er:gem:10700", "er:skill:107"),
            ),
            Chapter(
                "狩猎巨人与重力旋刺", "Giant Hunt and Spinning Gravity Thrust",
                "面对高大的敌人，狩猎巨人能压低身体踏出一步，再向上突刺。想朝前连续出手，可以给同一把刀换上重力旋刺，旋转着刺出后再发动一次追刺。",
                "Giant Hunt steps in low and thrusts upward at a tall enemy. For a forward follow-up, "
                "switch to Spinning Gravity Thrust. Use it again after the first spinning lunge for a "
                "second thrust.",
                ("er:gem:11600", "er:skill:116", "er:gem:400000", "er:skill:4000"),
            ),
            Chapter(
                "用突刺破盾，还是用盲击连砍", "Getting Through a Guard or Trading Blows",
                "对付持盾目标，可把大上段换成贯穿或突刺，前者蓄势踏前，后者能刺过防御。想留在原地连续挥刀，大刀和芦苇大刀也都能用盲击，持续发动后接轻攻击或重攻击收尾。",
                "Impaling Thrust winds up and steps through a guard. Piercing Fang bypasses the guard. To "
                "keep swinging in place, either customizable great katana can use Wild Strikes and finish "
                "with a light or heavy attack.",
                (
                    "er:gem:10100", "er:skill:101", "er:gem:10200", "er:skill:102",
                    "er:gem:11000", "er:skill:110",
                ),
            ),
            Chapter(
                "出血与冻伤的质变选择", "Blood or Cold Affinity",
                "这几把大刀本身都有 55 点出血累积。大刀和芦苇大刀升到 +25 后，选血属性的基础出血累积是 100。换成寒冷则保留 50 点出血，另有 127 点冻伤。切腹和寒气冻雾也都能装在这两把刀上。",
                "All four start with 55 bleed buildup. At +25, Great Katana and Reed Great Katana have 100 "
                "base bleed buildup on Blood. Cold keeps 50 bleed and adds 127 frost. Both weapons can take "
                "Seppuku or Chilling Mist.",
                (
                    "er:gem:60600", "er:skill:606", "er:goods:8974", "er:gem:22700", "er:skill:227",
                    "er:goods:8973",
                ),
            ),
            Chapter(
                "伤龙油脂的材料与用法", "Making Dragonwound Grease",
                "想保留大上段对付龙，可以给能涂油脂的刀涂上伤龙油脂。古龙信徒的制作笔记【３】收录配方，做一份需要根脂、野兽血液和碎石各一份。猎龙大刀本身就有对龙增伤，不能涂油脂。",
                "Use Dragonwound Grease on a buffable blade to keep Overhead Stance against dragons. "
                "Ancient Dragon Apostle’s Cookbook [3] lists the recipe. One batch takes one Root Resin, "
                "one Beast Blood and one Gravel Stone. Dragon-Hunter’s Great Katana has its own dragon "
                "bonus and cannot take grease.",
                (
                    "er:goods:1480", "er:goods:9403", "er:goods:8500", "er:goods:20775", "er:goods:15030",
                    "er:goods:20855",
                ),
            ),
            Chapter(
                "蓄力下斩、双手共持与战技消耗", "Charged Skills, Two-Handing and FP Costs",
                "常用蓄力战技可选葛孚雷的肖像。双手共持时想加强普通武器攻击，可用双手剑护符。想提高战技伤害可带亚历山大的碎片，想多用几次战技则带卡利亚徽章。",
                "Godfrey Icon strengthens charged skills. Two-Handed Sword Talisman favors regular attacks "
                "made with both hands on the weapon. Shard of Alexander boosts damaging skills and Carian "
                "Filigreed Crest cuts their FP cost.",
                ("er:accessory:3090", "er:accessory:8040", "er:accessory:1231", "er:accessory:6020"),
            ),
            Chapter(
                "连斩的精力上限与恢复", "Stamina for Repeated Cuts",
                "割草时总在半途耗尽精力，可用绿琥珀链坠或漫绿结晶露滴提高上限。若是停刀后恢复太慢，可改用绿龟护符、双首龟护符或涌绿结晶露滴。",
                "Viridian Amber Medallion and Greenspill Crystal Tear increase the stamina available for a "
                "long sweep. For faster recovery between attacks, choose a turtle talisman or Greenburst "
                "Crystal Tear.",
                (
                    "er:accessory:1020", "er:goods:11001", "er:accessory:1150", "er:accessory:7030",
                    "er:goods:11010",
                ),
            ),
            Chapter(
                "大刀与芦苇大刀升到 +25", "Great Katana and Reed Great Katana to +25",
                "两把能换战灰的大刀都走普通强化路线。每档锻造石对应三级，【１】用到 +3，【８】用到 +24，最后一级需要古龙岩锻造石。",
                "Both customizable great katanas use Smithing Stones. Each grade covers three levels, from "
                "[1] up to +3 through [8] up to +24. Finish with an Ancient Dragon Smithing Stone.",
                _SMITHING_STONES,
            ),
            Chapter(
                "猎龙大刀与罗刹大刀升到 +10", "Dragon-Hunter’s and Rakshasa’s Great Katanas to +10",
                "猎龙大刀和罗刹大刀用失色锻造石【１】至【９】，再用古龙岩失色锻造石升到 +10。满级时猎龙大刀的力气和灵巧补正相同，罗刹大刀的灵巧补正更高。",
                "Match Somber Smithing Stones [1] through [9] to the upgrade level and use a Somber Ancient "
                "Dragon Smithing Stone for +10. At this level Dragon-Hunter’s scales equally with Strength "
                "and Dexterity. Rakshasa’s favors Dexterity.",
                _SOMBER_STONES,
            ),
            _BELLS,
        ),
    ),
    Collection(
        "light-greatswords", "轻大剑与单翼架式", "Light Greatswords and Wing Stance",
        "仕女剑和伊德斯剑装上单翼架式，轻攻击出三连斩，重攻击出跳刺。想切换辉石光波和火焰横扫，可选蕾菈娜的对剑。",
        "Wing Stance gives Milady and Idus Sword three quick cuts on light attack or a jumping thrust on "
        "heavy attack. Rellana’s Twin Blades switch between glintstone waves and sweeping fire.",
        (
            Chapter(
                "单翼架式的三连斩与跳刺", "Milady and Wing Stance",
                "仕女剑要 12 力气、17 灵巧，可在恩希斯城（关卡）附近找。它自带贯穿，想换成单翼架式可去城主的房间附近找战灰。摆好架式后接轻攻击能快速三连斩，接重攻击会跃起下刺。",
                "Look near Castle Ensis Checkpoint for Milady. It needs 12 Strength and 17 Dexterity. "
                "Replace its Impaling Thrust with Wing Stance from near the Castle-Lord’s Chamber. From "
                "stance, use a light attack for three quick slashes or a heavy attack for a jumping thrust.",
                (
                    "er:weapon:67500000", "er:gem:412000", "er:skill:4120", "er:place:682000",
                    "er:place:682001",
                ),
            ),
            Chapter(
                "伊德斯剑与贯穿", "Idus Sword and Impaling Thrust",
                "伊德斯剑的拾取线索在利耶尼亚湖（湖边）附近。它只要 10 力气、15 灵巧，重 7，比仕女剑重 0.5。两把剑都能用原有的贯穿刺向举盾的敌人，也都能换上单翼架式。",
                "Look near Liurnia Lake Shore for Idus Sword. It needs 10 Strength and 15 Dexterity and "
                "weighs 7, half a unit more than Milady. Both swords have Impaling Thrust for attacking "
                "guards and can switch to Wing Stance.",
                ("er:weapon:67530000", "er:skill:101", "er:gem:10100", "er:place:620001"),
            ),
            Chapter(
                "单翼架式的质变与战灰复制", "Wing Stance Affinities and Duplication",
                "单翼架式战灰用于轻大剑，自带优质属性。用砥石小刀在赐福装上，拿到铁制砥石刀还能改选锋利，偏重灵巧。想让仕女剑和伊德斯剑同时保留单翼架式，可带失力战灰去找铁匠修古复制。",
                "Wing Stance is a Quality Ash for light greatswords. Use the Whetstone Knife at a grace and "
                "the Iron Whetblade for Keen if you favor Dexterity. Take Lost Ashes of War to Hewg to put "
                "Wing Stance on both swords at once.",
                ("er:goods:8590", "er:goods:8970", "er:goods:10070", "er:npc:121300"),
            ),
            Chapter(
                "蕾菈娜的浮雕坠饰与战技消耗", "Rellana’s Cameo and Skill Costs",
                "蕾菈娜的浮雕坠饰也能在城主的房间附近找，维持架式一段时间才会强化接下来的攻击。习惯起手就出招可选亚历山大的碎片加强战技，或用卡利亚徽章省下专注值。",
                "Rellana’s Cameo is also near the Castle-Lord’s Chamber. Hold a stance for a while to boost "
                "the next attack. For quick releases, Shard of Alexander boosts skill damage and Carian "
                "Filigreed Crest saves FP.",
                ("er:accessory:8220", "er:accessory:1231", "er:accessory:6020"),
            ),
            Chapter(
                "月与火的架式如何切换光波与火焰", "Rellana’s Twin Blades and Moon-and-Fire Stance",
                "蕾菈娜的对剑要 13 力气，灵巧、智力、信仰各 16。双手共持时左手也会持剑。月与火的架式接轻攻击放出辉石光波，还能追击两次。接重攻击则用火焰横扫。智力或信仰不足可分别用观星少女的传说、双指的传说补足。",
                "Rellana’s Twin Blades need 13 Strength and 16 each in Dexterity, Intelligence and Faith. "
                "Two-hand them to draw the second sword. In Moon-and-Fire Stance, light attacks send out "
                "glintstone waves with up to two follow-ups. A heavy attack sweeps flames around you. "
                "Stargazer and Two Fingers Heirlooms help with Intelligence and Faith.",
                ("er:weapon:67520000", "er:skill:5170", "er:accessory:1080", "er:accessory:1090"),
            ),
            Chapter(
                "双月骑士的追忆兑换", "Trading the Twin Moon Knight’s Remembrance",
                "击败恩希斯城的蕾菈娜后，可用双月骑士的追忆换对剑或魔法「蕾菈娜的双月」。想用月与火的架式就选对剑，双月是另行施放的魔法。",
                "Rellana at Castle Ensis awards the Remembrance of the Twin Moon Knight. Exchange it for "
                "the paired blades to use Moon-and-Fire Stance, or choose Rellana’s Twin Moons as a "
                "separate sorcery.",
                ("er:goods:2002903", "er:goods:2004320", "er:npc:905300000", "er:place:68200"),
            ),
            Chapter(
                "蕾妲的剑与贯刺针", "Leda’s Sword and Needle Piercer",
                "蕾妲的剑需 11 力气、22 灵巧、19 信仰，自带圣属性攻击，拾取线索在神之门一带。固定战技贯刺针能消除目标的特殊效果，也会清除异常状态。若要保留对手身上的异常，出招前要留意。",
                "Leda’s Sword near the Gate of Divinity needs 11 Strength, 22 Dexterity and 19 Faith. It "
                "deals holy damage. Its fixed Needle Piercer strips special effects and status ailments "
                "from pierced targets, so time it carefully if you want an ailment to last.",
                ("er:weapon:67510000", "er:skill:5010", "er:npc:141800", "er:place:200100"),
            ),
            Chapter(
                "连续突刺与反击", "Repeated Thrusts and Counters",
                "仕女剑和伊德斯剑都能把贯穿换成突刺或连击。突刺能穿过防御，连击旋身后接连刺出。趁敌人出手时以突刺属性反击，可用矛护符提高反击伤害。",
                "Milady and Idus Sword can swap Impaling Thrust for Piercing Fang to bypass guards or "
                "Repeating Thrust to spin into a series of thrusts. Spear Talisman strengthens piercing "
                "counters during an enemy attack.",
                ("er:gem:10200", "er:skill:102", "er:gem:10900", "er:skill:109", "er:accessory:2060"),
            ),
            Chapter(
                "剑舞、二连斩与连续命中", "Sword Dance, Double Slash and Successive Hits",
                "想主动贴近敌人，剑舞能旋身上砍，再次发动会下劈。想接连出刀，二连斩能追加两次追击。两枚战灰都能给仕女剑和伊德斯剑使用，连续命中时带翼剑徽章或连刺破露滴能提高攻击力。",
                "Sword Dance closes in with rising cuts and a downward follow-up. Double Slash can continue "
                "twice after its first pair of cuts. Both Ashes fit Milady and Idus Sword. Winged Sword "
                "Insignia or Thorny Cracked Tear boosts successive attacks.",
                (
                    "er:gem:12400", "er:skill:124", "er:gem:11200", "er:skill:112", "er:accessory:2080",
                    "er:accessory:2081", "er:goods:11013",
                ),
            ),
            Chapter(
                "先放辉剑，再接重攻击突刺", "Following Glintstone Skills with a Thrust",
                "仕女剑和伊德斯剑可把单翼架式换成辉剑圆阵，让辉剑自动飞向敌人，或换辉石魔砾自己先射一发。两招发动后都能按重攻击踏前突刺。想保留单翼架式，可用手杖另施同名魔法，追刺则要用战技版。",
                "Fit Glintblade Phalanx for blades that fire automatically or Glintstone Pebble for a direct "
                "shot. Both skills let Milady or Idus Sword follow with a heavy thrust. Casting the spells "
                "with a staff keeps Wing Stance but does not give the skill follow-up.",
                (
                    "er:gem:20000", "er:skill:200", "er:gem:20300", "er:skill:203",
                    "er:goods:4300", "er:goods:4000", "er:weapon:33000000",
                ),
            ),
            Chapter(
                "保留单翼架式，改用寒冷或血属性", "Cold or Blood with Wing Stance",
                "仕女剑和伊德斯剑原本都不带出血。想把三连斩用于累积异常，可以用辉石砥石刀选寒冷，或用漆黑砥石刀选血属性。两把剑升至 +25 时，寒冷的基础冻伤累积为 105，血属性的基础出血累积为 82。若想直接换招，可选寒气冻雾或切腹。",
                "Neither Milady nor Idus Sword starts with bleed. Use the Glintstone Whetblade for Cold or "
                "the Black Whetblade for Blood to build status with the flurry. At +25 both weapons have "
                "105 base frost buildup on Cold or 82 base bleed buildup on Blood. Chilling Mist and "
                "Seppuku are alternatives to the stance.",
                (
                    "er:goods:8973", "er:goods:8974", "er:gem:22700", "er:skill:227", "er:gem:60600",
                    "er:skill:606",
                ),
            ),
            Chapter(
                "轻大剑的两种火焰突刺", "Two Fire Skills for Light Greatswords",
                "对手在近处，给仕女剑或伊德斯剑装火焰穿刺，向前出刺后按重攻击补一团火焰。离得远可用火焰枪，蓄力能让火焰射得更远。要用蕾菈娜的火焰横扫，仍得换回她的对剑。",
                "Use Flame Skewer on Milady or Idus Sword and press heavy after the thrust for a burst of "
                "fire. Charge Flame Spear to reach farther. For the sweeping flame attack of Moon-and-Fire "
                "Stance, switch back to Rellana’s Twin Blades.",
                ("er:gem:414000", "er:skill:4140", "er:gem:417000", "er:skill:4170"),
            ),
            Chapter(
                "对剑的魔力与火焰、蕾妲的圣属性", "Magic, Fire and Holy Damage",
                "用灵药配合对剑时，带魔力破露滴提高魔力攻击，带火破露滴提高火属性攻击。换成蕾妲的剑可选带圣破露滴。灵药圣杯瓶一次只调配两块露滴。",
                "Magic-Shrouding and Flame-Shrouding Cracked Tears boost the corresponding damage types on "
                "the twin blades. For Leda’s Sword consider Holy-Shrouding Cracked Tear. The Flask of "
                "Wondrous Physick holds a mix of two tears.",
                ("er:goods:250", "er:goods:11029", "er:goods:11028", "er:goods:11031"),
            ),
            Chapter(
                "仕女剑与伊德斯剑升到 +25", "Milady and Idus Sword to +25",
                "仕女剑和伊德斯剑用锻造石【１】至【８】升到 +24，每三级换一档。古龙岩锻造石负责最后一级。升到 +25 后，两把剑选优质时力气和灵巧补正相同，选锋利时灵巧补正更高。",
                "Use Smithing Stones [1] through [8] for Milady and Idus Sword up to +24, moving up a grade "
                "every three levels. Finish with an Ancient Dragon Smithing Stone. At +25 Quality balances "
                "Strength and Dexterity while Keen favors Dexterity.",
                _SMITHING_STONES,
            ),
            Chapter(
                "蕾妲的剑与蕾菈娜的对剑升到 +10", "Leda’s Sword and Rellana’s Twin Blades to +10",
                "蕾妲的剑和蕾菈娜的对剑都不能改装单翼架式。强化时用对应编号的失色锻造石升到 +9，古龙岩失色锻造石升到 +10。满级时蕾妲的剑偏灵巧，对剑则同时有力气、灵巧、智力和信仰补正。",
                "Leda’s Sword and Rellana’s Twin Blades cannot take Wing Stance. Use matching Somber "
                "Smithing Stones to +9 and a Somber Ancient Dragon Smithing Stone for +10. Leda’s Sword "
                "favors Dexterity. The paired blades scale with Strength, Dexterity, Intelligence and "
                "Faith.",
                _SOMBER_STONES,
            ),
            _BELLS,
        ),
    ),
)
