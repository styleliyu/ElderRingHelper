"""Base-game collections, grouped for reading and counted by distinct catalog entry."""

from .topic_collection_model import Chapter, Collection


LEGENDARIES: tuple[Collection, ...] = (
    Collection(
        "legendary-armaments", "传说武器", "Legendary Armaments",
        "顺着剑刃和枪尖的轮廓，能认出王室的赠礼、坠落的残垣，甚至古龙的兵器。",
        "Look closely at these blades and spearheads and you can still make out a royal gift, "
        "a fallen ruin and a dragon’s weapon.",
        (
            Chapter(
                "卡利亚的痕迹", "Echoes of Caria",
                "卡利亚女王会赠剑给伴侣，暗月大剑就是一例。黄金律法大剑上还留着蕾娜菈赠剑的痕迹，"
                "夜与火之剑则是卡利亚城寨的珍宝。",
                "The Dark Moon Greatsword is a Carian queen’s gift to her consort. Look for traces of Rennala’s gift "
                "in Radagon’s golden blade, then turn to the treasure of Caria Manor.",
                ("er:weapon:3090000", "er:weapon:3170000", "er:weapon:2140000"),
            ),
            Chapter(
                "城堡里的旧怨", "Old Grudges",
                "摩恩城的剑骸大剑把许多剑刃和一桩旧怨接在了一起。日荫城领主家的行刑剑，偏偏被等着受刑的人抢走了。",
                "A single grudge binds the many blades of Castle Morne’s greatsword. House Marais lost "
                "its executioner’s sword to the very man it was meant to kill.",
                ("er:weapon:4100000", "er:weapon:3150000"),
            ),
            Chapter(
                "残垣与龙枪", "Rubble and a Dragon’s Spear",
                "遗迹大剑曾是空中遗迹的一角。古兰桑克斯的雷电也是从更大的兵器上削下来的，"
                "原先挥动它的是一条古龙。",
                "The Ruins Greatsword was once part of a structure in the sky. The Bolt of Gransax is just "
                "a sliver of the weapon the ancient dragon wielded.",
                ("er:weapon:4080000", "er:weapon:16090000"),
            ),
            Chapter(
                "日蚀与吞世蛇", "The Eclipse and the Serpent",
                "沿着钩剑的弧线找一轮失色的太阳，再看权杖上的蛇，它正把整个世界吞下。",
                "Trace the curve of the shotel to find a darkened sun. On the scepter, a serpent swallows the world.",
                ("er:weapon:7100000", "er:weapon:12200000"),
            ),
        ),
        target=9,
    ),
    Collection(
        "legendary-talismans", "传说护符", "Legendary Talismans",
        "一张肖像能缩短咏唱，一枚烙印却让你在变强的同时更怕挨打。",
        "A portrait can quicken a spell, while a soreseal makes you stronger at the cost of taking harder hits.",
        (
            Chapter(
                "出手前后", "Before and After the Cast",
                "拉达冈的肖像缩短咏唱时间，葛孚雷的肖像增强蓄力施展的法术和战技。"
                "古王护符则让法术的效果持续得更久。",
                "Radagon’s portrait speeds up casting. Godfrey’s strengthens charged spells and skills. "
                "The Old Lord’s Talisman extends the time a spell stays in effect.",
                ("er:accessory:3070", "er:accessory:3090", "er:accessory:3060"),
            ),
            Chapter(
                "烙印的代价", "The Price of a Soreseal",
                "拉达冈的糜烂烙印提高力气、灵巧等能力，玛莉卡的那枚偏向智力和信仰。"
                "无论戴上哪一枚，受到的伤害都会增加。",
                "Strength and Dexterity are among Radagon’s gifts, Intelligence and Faith among Marika’s. "
                "Both soreseals increase the damage you take.",
                ("er:accessory:1051", "er:accessory:1221"),
            ),
            Chapter(
                "负重、记忆与防护", "Load, Memory and Protection",
                "黄金树的恩惠认准＋２，它能让你穿戴更重的装备。诺克史黛拉之月增加记忆空格，"
                "龙徽大盾护符则帮你抵挡物理打击。",
                "Look for the +2 version of Erdtree’s Favor to carry heavier gear. The Moon of Nokstella "
                "adds memory slots, and the Dragoncrest Greatshield Talisman softens physical blows.",
                ("er:accessory:1042", "er:accessory:1140", "er:accessory:4003"),
            ),
        ),
        target=8,
    ),
    Collection(
        "legendary-spells", "传说魔法与祷告", "Legendary Sorceries and Incantations",
        "卢瑟特目睹了星团的终结，古老的祷告却讲起一头随黄金流星而来的兽。",
        "Lusat saw a cluster of stars die, while an ancient incantation tells of a golden star that carried a beast.",
        (
            Chapter(
                "起源魔法的轨迹", "Paths of the Primeval Current",
                "亚兹勒的彗星能持续放射，卢瑟特的流星会追着目标飞。施展创星雨时，记得抬头看星光从哪片云里落下。",
                "Azur’s comet streams on as you cast. Lusat’s stars chase their target. "
                "For Founding Rain of Stars, look up at the cloud gathering overhead.",
                ("er:goods:4200", "er:goods:4220", "er:goods:4210"),
            ),
            Chapter(
                "暗月与黄金流星", "Dark Moon, Golden Star",
                "菈妮年幼时随母亲遇见了暗月。这轮月亮成了魔法，而另一道划过天空的金光，藏在黄金树的祷告里。",
                "Ranni first met the dark moon as a child beside her mother. Her moon takes the form of a sorcery. "
                "The golden star belongs to an incantation of the Erdtree.",
                ("er:goods:4361", "er:goods:6720"),
            ),
            Chapter(
                "神火与龙吼", "Divine Fire and a Dragon’s Roar",
                "恶神火焰缓缓逼近目标，随后炸开。桂奥尔的咆哮则让附近敌人的攻击力和防御力一同降低。",
                "The Fell God’s fireball closes in before it bursts. Greyoll’s roar weakens both the attack "
                "and defense of nearby enemies.",
                ("er:goods:6110", "er:goods:7090"),
            ),
        ),
        target=7,
    ),
    Collection(
        "legendary-spirit-ashes", "传说骨灰", "Legendary Spirit Ashes",
        "有的灵魂死后仍在站岗，有的却在现身的那一刻借走了你的模样。",
        "One spirit stands guard even in death, while another borrows your face when summoned.",
        (
            Chapter(
                "以命相护，借血现身", "A Life Given, a Face Borrowed",
                "黑刀狄希为保护母亲而死。仿身泪滴借你的模样现身，召唤它时花的也是你的血量。",
                "Black Knife Tiche gave her life to protect her mother. The Mimic Tear takes your shape "
                "and costs you HP to summon.",
                ("er:goods:200000", "er:goods:207000"),
            ),
            Chapter(
                "雷霆与箭雨", "Thunder and a Rain of Arrows",
                "克里斯托福以雷霆迎敌。奥加能拉开大弓，用重力箭雨回应咆哮，但这样的机会只有一次。",
                "Kristoff calls down lightning. Ogha can answer a battle cry with a rain of gravity arrows "
                "from his greatbow, but only once.",
                ("er:goods:256000", "er:goods:257000"),
            ),
            Chapter(
                "归途与守候", "The Long Road and the Vigil",
                "芬雷把沉眠的玛莲妮亚带回圣树。露缇尔死后仍守护着失去灵魂的半神。",
                "Finlay carried the sleeping Malenia back to the Haligtree. Lhutel kept watch over "
                "a soulless demigod even after her own death.",
                ("er:goods:223000", "er:goods:258000"),
            ),
        ),
        target=6,
    ),
)
