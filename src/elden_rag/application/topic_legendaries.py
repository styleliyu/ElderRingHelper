"""Base-game collections, grouped for reading and counted by distinct catalog entry."""

from .topic_collection_model import Chapter, Collection


LEGENDARIES: tuple[Collection, ...] = (
    Collection(
        "legendary-armaments", "传说武器", "Legendary Armaments",
        "暗月大剑能放出月光波，古兰桑克斯的雷电能投出红雷。",
        "Look closely at these blades and spearheads and you can still make out a royal gift, "
        "a fallen ruin and a dragon’s weapon.",
        (
            Chapter(
                "卡利亚的痕迹", "Echoes of Caria",
                "这九件武器的战技都固定。暗月大剑需 16 力气、11 灵巧、38 智力，先发动月光剑，再蓄力重攻击放出月光波。"
                "黄金律法大剑需 16 力气、21 灵巧、28 信仰，高举黄金律法引爆金光，再按战技发出光波。"
                "夜与火之剑需力气、灵巧各 12，智力、信仰各 24。摆出夜与火的架式后，轻攻击放黑夜彗星，重攻击用火焰横扫。",
                "The Dark Moon Greatsword is a Carian queen’s gift to her consort. Look for traces of Rennala’s gift "
                "in Radagon’s golden blade, then turn to the treasure of Caria Manor.",
                ("er:weapon:3090000", "er:weapon:3170000", "er:weapon:2140000"),
            ),
            Chapter(
                "城堡里的旧怨", "Old Grudges",
                "击败摩恩城的狮子混种可得剑骸大剑，需 40 力气、14 灵巧。复仇誓言暂时提高所有能力值，立誓瞬间还会提高强韧度。"
                "玛雷家行刑剑也需 14 灵巧，另需 24 力气、23 感应。蓄力发动欧赫剑舞，剑会飞得更远、旋转得更久。",
                "A single grudge binds the many blades of Castle Morne’s greatsword. House Marais lost "
                "its executioner’s sword to the very man it was meant to kill.",
                ("er:weapon:4100000", "er:weapon:3150000"),
            ),
            Chapter(
                "残垣与龙枪", "Rubble and a Dragon’s Spear",
                "遗迹大剑是首领奖励，需 50 力气、16 智力。发动崩坏波，砸地后重力波会沿地面前进。"
                "古兰桑克斯的雷电在王城罗德尔拾取，需 20 力气、40 灵巧。古雷电枪能掷出红雷，蓄力可提高威力。",
                "The Ruins Greatsword was once part of a structure in the sky. The Bolt of Gransax is just "
                "a sliver of the weapon the ancient dragon wielded.",
                ("er:weapon:4080000", "er:weapon:16090000"),
            ),
            Chapter(
                "日蚀与吞世蛇", "The Eclipse and the Serpent",
                "在索尔城的日蚀教堂附近找日蚀钩剑，需 10 力气、25 灵巧、30 信仰。先用死亡闪焰点燃钩剑，再按战技下劈引爆。"
                "吞世权杖需 24 力气、20 灵巧、25 信仰。发动吞世将权杖立在地上，能从周围敌人身上吸取血量。",
                "Trace the curve of the shotel to find a darkened sun. On the scepter, a serpent swallows the world.",
                ("er:weapon:7100000", "er:weapon:12200000"),
            ),
        ),
        target=9,
    ),
    Collection(
        "legendary-talismans", "传说护符", "Legendary Talismans",
        "拉达冈的肖像缩短咏唱，葛孚雷的肖像增强蓄力法术和战技。",
        "A portrait can quicken a spell, while a soreseal makes you stronger at the cost of taking harder hits.",
        (
            Chapter(
                "出手前后", "Before and After the Cast",
                "在魔法学院讨论室附近找拉达冈的肖像，能缩短魔法和祷告的咏唱时间。"
                "葛孚雷的肖像要在魔法、祷告或战技蓄力出手时才增伤。想让魔法和祷告的效果维持更久，可选古王护符。",
                "Radagon’s portrait speeds up casting. Godfrey’s strengthens charged spells and skills. "
                "The Old Lord’s Talisman extends the time a spell stays in effect.",
                ("er:accessory:3070", "er:accessory:3090", "er:accessory:3060"),
            ),
            Chapter(
                "烙印的代价", "The Price of a Soreseal",
                "同一人的普通烙印和糜烂烙印只能选一枚装备，收集要认准「糜烂」。拉达冈的糜烂烙印给生命力、耐力、力气、灵巧各加 5 点，"
                "玛莉卡的糜烂烙印给集中力、智力、信仰、感应各加 5 点。两枚都能补能力门槛，也都会增加承伤。",
                "Strength and Dexterity are among Radagon’s gifts, Intelligence and Faith among Marika’s. "
                "Both soreseals increase the damage you take.",
                ("er:accessory:1051", "er:accessory:1221"),
            ),
            Chapter(
                "负重、记忆与防护", "Load, Memory and Protection",
                "黄金树的恩惠要找灰城罗德尔的＋２，能提高血量、精力和装备重量上限。"
                "腾出一个护符栏戴上诺克史黛拉之月，可多用两个记忆空格。想提高物理减伤率，认准龙徽大盾护符，别和龙徽盾护符＋２混淆。",
                "Look for the +2 version of Erdtree’s Favor to carry heavier gear. The Moon of Nokstella "
                "adds memory slots, and the Dragoncrest Greatshield Talisman softens physical blows.",
                ("er:accessory:1042", "er:accessory:1140", "er:accessory:4003"),
            ),
        ),
        target=8,
    ),
    Collection(
        "legendary-spells", "传说魔法与祷告", "Legendary Sorceries and Incantations",
        "彗星亚兹勒持续放射，毁灭流星追踪敌人，桂奥尔的咆哮削弱敌方攻防。",
        "Lusat saw a cluster of stars die, while an ancient incantation tells of a golden star that carried a beast.",
        (
            Chapter(
                "起源魔法的轨迹", "Paths of the Primeval Current",
                "三道一起记忆要留六格。彗星亚兹勒需 60 智力，占三格，起手消耗 40 点专注值，按住可持续放射。"
                "毁灭流星需 43 智力，占一格，流星会追踪目标。创星雨需 52 智力，占两格，在星云下持续落雨。后两道都能边走边施展，也能蓄力增伤。",
                "Azur’s comet streams on as you cast. Lusat’s stars chase their target. "
                "For Founding Rain of Stars, look up at the cloud gathering overhead.",
                ("er:goods:4200", "er:goods:4220", "er:goods:4210"),
            ),
            Chapter(
                "暗月与黄金流星", "Dark Moon, Golden Star",
                "两道法术各占两格。菈妮的暗月是魔法，需 68 智力，用手杖施展。暗月能消去碰到的魔法，命中后暂时降低目标的魔力减伤率。"
                "艾尔登流星是祷告，需 50 信仰，用圣印记施展，放出金色流星攻击四周。",
                "Ranni first met the dark moon as a child beside her mother. Her moon takes the form of a sorcery. "
                "The golden star belongs to an incantation of the Erdtree.",
                ("er:goods:4361", "er:goods:6720"),
            ),
            Chapter(
                "神火与龙吼", "Divine Fire and a Dragon’s Roar",
                "两道祷告各占两格。击败「盗火」亚当可得恶神火焰，需 41 信仰，火球缓慢追敌，爆炸后点燃四周。"
                "桂奥尔的咆哮开放兑换后，到盖利德的大龙飨教堂用 3 颗龙心脏换取。施展需 28 信仰、17 感应，能削弱周围敌人的攻防。",
                "The Fell God’s fireball closes in before it bursts. Greyoll’s roar weakens both the attack "
                "and defense of nearby enemies.",
                ("er:goods:6110", "er:goods:7090"),
            ),
        ),
        target=7,
    ),
    Collection(
        "legendary-spirit-ashes", "传说骨灰", "Legendary Spirit Ashes",
        "仿身泪滴会化成你的模样，召唤时消耗血量。",
        "One spirit stands guard even in death, while another borrows your face when summoned.",
        (
            Chapter(
                "以命相护，借血现身", "A Life Given, a Face Borrowed",
                "带着召魂铃，在还魂碑附近看到画面左侧的碑文图案后再用骨灰。召唤「黑刀」狄希要 132 点专注值。"
                "仿身泪滴的骨灰可在黑夜神域附近拾取，召唤它要扣 660 点血量，不耗专注值。出手前先看自己还剩多少血。",
                "Black Knife Tiche gave her life to protect her mother. The Mimic Tear takes your shape "
                "and costs you HP to summon.",
                ("er:goods:200000", "er:goods:207000"),
            ),
            Chapter(
                "雷霆与箭雨", "Thunder and a Rain of Arrows",
                "两份骨灰都是首领奖励，同一时间只能召唤一种灵魂。克里斯托福要 108 点专注值，会用落雷迎敌。"
                "奥加要 106 点专注值，召唤后立即参战。想让他用大弓降下重力箭雨，等他现身后再咆哮，他只会回应一次。",
                "Kristoff calls down lightning. Ogha can answer a battle cry with a rain of gravity arrows "
                "from his greatbow, but only once.",
                ("er:goods:256000", "er:goods:257000"),
            ),
            Chapter(
                "归途与守候", "The Long Road and the Vigil",
                "曾将玛莲妮亚带回圣树的芬雷，召唤要 127 点专注值，骨灰可在圣树的排水通道附近拾取。"
                "露缇尔的骨灰是首领奖励，召唤要 104 点专注值。她能近身挥矛，也能投出幻影枪。",
                "Finlay carried the sleeping Malenia back to the Haligtree. Lhutel kept watch over "
                "a soulless demigod even after her own death.",
                ("er:goods:223000", "er:goods:258000"),
            ),
        ),
        target=6,
    ),
)
