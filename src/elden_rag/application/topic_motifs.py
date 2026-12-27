"""Thematic reading paths through the original game's canonical articles."""

from .topic_collection_model import Chapter, Collection


MOTIFS: tuple[Collection, ...] = (
    Collection(
        "ancient-dragon-lightning", "古龙的雷，王城的祷告", "Ancient Dragons and the Lightning of Leyndell",
        "同样叫雷枪，为什么有的能掷向远处，有的却要刺进脚下的地面？",
        "Why do some lightning spears fly at a distant foe while others plunge into the ground at your feet?",
        (
            Chapter(
                "把红雷掷出去", "Hurling Red Lightning",
                "古兰桑克斯的雷电本身就是兵器。投出红雷的动作藏在它的专属战技里，还可以蓄力。",
                "The Bolt of Gransax is a weapon in its own right. Its unique skill lets you charge the throw "
                "before loosing a bolt of red lightning.",
                ("er:weapon:16090000", "er:skill:1049"),
            ),
            Chapter(
                "王城传下的雷法", "The Dragon Cult of Leyndell",
                "王城的龙信仰祷告能把雷化作枪、从天上引落，或让它缠上右手的武器。碎石圣印记正能强化这一派祷告。",
                "The Dragon Cult Prayerbook teaches you to cast a spear, call down a bolt or electrify a weapon. "
                "The Gravel Stone Seal names the tradition it strengthens.",
                ("er:goods:8864", "er:goods:6900", "er:goods:6930", "er:goods:6960", "er:weapon:34030000"),
            ),
            Chapter(
                "法姆·亚兹拉的旧卷", "A Prayerbook in Farum Azula",
                "循着古龙祷告书的拾取线索来到法姆·亚兹拉。这里的红雷能劈向四周，也能凝成刺向地面的长枪。",
                "The Ancient Dragon Prayerbook is found in Farum Azula. Its red lightning can strike all around "
                "the caster or take the form of a spear driven into the ground.",
                ("er:place:13000", "er:goods:8865", "er:goods:6910", "er:goods:6940"),
            ),
            Chapter(
                "死龙留下的雷", "The Lichdragon’s Legacy",
                "死龙的追忆可以换来弗尔桑克斯接连刺下的雷枪，也能换来死亡雷击。两道祷告的信仰需求只差一点。",
                "Trade the Lichdragon’s remembrance for Fortissax’s successive spear strikes or for Death Lightning. "
                "A single point of Faith separates their requirements.",
                ("er:npc:904510000", "er:goods:2960", "er:goods:6941", "er:goods:5040"),
            ),
        ),
    ),
    Collection(
        "carian-glintblades", "卡利亚辉剑的出手时机", "When Carian Glintblades Strike",
        "有的剑在头顶等候，有的自行迎敌，还有的随施法者的手臂横扫出去。",
        "Some blades wait overhead, some seek out nearby foes, and others sweep with the caster’s arm.",
        (
            Chapter(
                "悬剑何时飞出", "Blades Held in Reserve",
                "魔法辉剑和魔法三辉剑都要等上片刻。换成卡利亚圆阵或巨剑阵，附近有没有敌人就成了关键。",
                "Magic Glintblade and Glintblade Trio fire after a delay. With Carian Phalanx and Greatblade "
                "Phalanx, watch what happens when an enemy comes close.",
                ("er:goods:4390", "er:goods:2004310", "er:goods:4301", "er:goods:4302", "er:weapon:33170000"),
            ),
            Chapter(
                "圆阵之后的突刺", "The Thrust After the Phalanx",
                "王室卷轴里记着辉剑圆阵这门魔法。要找放出辉剑后接上的那记突刺，得读同名战技和战灰。",
                "The Royal House Scroll unlocks the Glintblade Phalanx sorcery. For the thrust that can follow "
                "the blades, look to the skill and its Ash of War.",
                ("er:goods:8851", "er:goods:4300", "er:skill:200", "er:gem:20000"),
            ),
            Chapter(
                "握在手里的魔法剑", "A Sword in the Caster’s Hand",
                "辉剑杖和辉石杖只差一个字，强化的魔法却分成了辉剑与剑术。迅剑和大剑都能横扫，"
                "贯刺则直指前方，拾取线索还指向卡利亚城寨。",
                "The two Carian staves distinguish glintblades from sword sorcery. Slicer and Greatsword sweep "
                "across, while Piercer thrusts straight ahead. Its trail leads to Caria Manor.",
                ("er:weapon:33210000", "er:goods:4440", "er:goods:4430", "er:goods:4450", "er:place:6202600"),
            ),
        ),
    ),
    Collection(
        "godskin-black-flame", "神皮使徒的黑焰", "Black Flame of the Godskins",
        "从祷告书追到盖利德神授塔地底，看黑焰怎样缠住刀刃、卷成漩涡，又随大剑劈落。",
        "From a prayerbook to the depths of Caelid’s Divine Tower, follow black flame as it clings to a blade, "
        "spirals into a vortex and falls with a greatsword.",
        (
            Chapter(
                "掌中火与刃上火", "Flame in Hand and on Steel",
                "神皮祷告书把黑焰和黑焰刀刃写在一起。前者击中后仍会灼烧，后者给右手武器裹上黑焰。"
                "狩猎神祇圣印记又把这门祷告连回了使徒。",
                "The Godskin Prayerbook pairs a flame that keeps burning after impact with one that coats a "
                "right-hand weapon. The Godslayer’s Seal ties these incantations to the apostles.",
                ("er:goods:8857", "er:goods:6210", "er:goods:6250", "er:weapon:34010000"),
            ),
            Chapter(
                "唤灵洞窟里的名字", "Names in Spiritcaller Cave",
                "神皮使徒和神皮贵族的名字都出现在唤灵洞窟。神皮襁褓上的线索，还能把时间拨回使徒诞生时。",
                "Both the Apostle and the Noble have ties to Spiritcaller Cave. The Godskin Swaddling Cloth "
                "offers a glimpse of how an apostle’s story begins.",
                ("er:place:31220", "er:npc:903560000", "er:npc:903570000", "er:accessory:5040"),
            ),
            Chapter(
                "黑焰怎样转起来", "A Vortex and a Sweep",
                "神皮剥制剑自带黑焰漩涡，也有能赋予这门战技的战灰。对照横扫黑焰，看看兵器的旋转和祷告的横扫。",
                "The Godskin Peeler comes with Black Flame Tornado, a skill also available as an Ash of War. "
                "Compare the weapon’s spin with the broad sweep of Scouring Black Flame.",
                ("er:weapon:10010000", "er:skill:221", "er:gem:22100", "er:goods:6230"),
            ),
            Chapter(
                "塔底的女王黑焰", "The Queen’s Flame Beneath the Tower",
                "狩猎神祇大剑的拾取线索指向神授塔地底。剥制剑的战技能换，大剑上的女王黑焰却与剑身分不开。",
                "The trail of the Godslayer’s Greatsword leads beneath the Divine Tower. The Peeler’s skill "
                "can be replaced, but the Queen’s Black Flame is bound to this greatsword.",
                ("er:place:341301", "er:weapon:4070000", "er:skill:1170"),
            ),
        ),
    ),
    Collection(
        "gravity-and-stars", "重力与群星", "Gravity and the Stars",
        "重力能让对手近在眼前，也能把人弹飞，而拉塔恩学习它的缘由却和一匹瘦马有关。",
        "Gravity can pull a foe within reach or fling them away. For Radahn, the reason to study it was a "
        "scrawny horse.",
        (
            Chapter(
                "白王引，黑王推", "The Alabaster Pull and the Onyx Push",
                "白王剑和黑王大剑都借地面发出重力波。一次把敌人拉到身前，另一次把他们弹开。",
                "Both lords drive their blades into the ground. The Alabaster Lord’s wave draws enemies in, "
                "while the Onyx Lord’s sends them flying.",
                ("er:weapon:3070000", "er:skill:1040", "er:weapon:8010000", "er:skill:1041"),
            ),
            Chapter(
                "让石头离地", "Stones in Flight",
                "陨石杖强化重力魔法，岩石球能掀起地上的石块。随身带的重力石也有讲究，块状会爆开，扇形则放出冲击波。",
                "The Meteorite Staff strengthens gravity sorcery. Rock Sling tears stones from the earth. "
                "A Gravity Stone Chunk explodes, while a Gravity Stone Fan sends out a spreading shockwave.",
                ("er:weapon:33250000", "er:goods:4710", "er:goods:3070", "er:goods:3060"),
            ),
            Chapter(
                "将军和他的马", "The General and His Horse",
                "魔法「碎星」里，年轻的拉塔恩已经想要挑战群星。追忆里，他惦记的却是能否继续和坐骑一起上路。",
                "In Collapsing Stars, the young Radahn is ready to challenge the stars. His remembrance reveals "
                "how much it meant to him to keep riding his horse.",
                ("er:goods:4721", "er:npc:904730000", "er:goods:2951"),
            ),
            Chapter(
                "大剑的引力，大弓的骤雨", "A Greatsword’s Pull, a Greatbow’s Rain",
                "碎星的追忆能换来大剑或大弓。唤星先把敌人拉近，还能接着出手。拉塔恩的骤雨则让箭从敌人上方落下。",
                "The remembrance offers a greatsword or a greatbow. Starcaller Cry pulls foes in for a follow-up, "
                "while Radahn’s Rain sends arrows down from overhead.",
                ("er:weapon:4050000", "er:skill:1032", "er:weapon:42000000", "er:skill:1169"),
            ),
        ),
    ),
    Collection(
        "frenzied-flame", "癫火与寻灯人", "The Frenzied Flame and the Lightseeker",
        "海妲靠葡萄寻找灯火，癫火的祷告却让黄火从眼中迸出。",
        "Hyetta seeks a light with the help of grapes. In the incantations of frenzy, yellow flame pours "
        "from the eyes.",
        (
            Chapter(
                "海妲要的葡萄", "The Grapes Hyetta Seeks",
                "把夏玻利利葡萄与指痕葡萄放在一起，看看哪一颗留下了维克的痕迹，再沿海妲的旅程走到癫火封印。",
                "Compare the Shabriri Grape with the Fingerprint Grape. Which one bears a trace of Vyke? "
                "Follow Hyetta’s journey to the Frenzied Flame Proscription.",
                ("er:goods:1240", "er:goods:8126", "er:npc:131010", "er:place:350004"),
            ),
            Chapter(
                "目光里的火", "Fire in the Eyes",
                "从海妲的支线读到癫火圣印记。再看它强化的祷告，癫火蓄力后烧得更宽，划空癫火却把火焰凝在一处。",
                "Hyetta’s quest leads to the Frenzied Flame Seal. Among the incantations it boosts, charging "
                "The Flame of Frenzy widens its reach, while Frenzied Burst concentrates the flame.",
                ("er:weapon:34090000", "er:goods:7310", "er:goods:7320"),
            ),
            Chapter(
                "站在癫火石旁", "Beside a Frenzyflame Stone",
                "夏玻利利的嘶吼会让周围的人累积发狂。癫火石能否让你恢复血量，取决于你是否身怀癫火。"
                "发狂苔药则能缓解累积。",
                "Shabriri’s howl builds madness nearby. Whether a Frenzyflame Stone heals you depends on "
                "whether you bear the flame. Clarifying Boluses reduce madness buildup.",
                ("er:goods:7330", "er:goods:3311", "er:goods:960"),
            ),
            Chapter(
                "米德拉的火与剑", "Midra’s Flame and Sword",
                "米德拉府邸的故事延续到了追忆里。选永罚大剑，还是选让癫火从头部喷涌而出的祷告？",
                "The trail from Midra’s Manse leads to a remembrance offering the Greatsword of Damnation or "
                "an incantation that sends flame streaming from the caster’s head.",
                ("er:place:28000", "er:npc:905051000", "er:goods:2002908", "er:weapon:3510000", "er:goods:2007300"),
            ),
        ),
    ),
    Collection(
        "aspects-of-the-crucible", "熔炉百相", "Aspects of the Crucible",
        "从肩上生出的角，到骑士披挂上的树形纹样，熔炉的痕迹既能用祷告唤出，也能穿在身上。",
        "From a horn sprouting at the shoulder to the tree on a knight’s armor, signs of the Crucible can be "
        "summoned in prayer or worn into battle.",
        (
            Chapter(
                "肩上的角与盾上的角", "A Horn on the Shoulder, a Horn on the Shield",
                "百相之角从肩头刺出，百相之尾则向前横扫。熔炉角盾把角安在盾面上，用它冲撞时使的是盾牌冲击。",
                "Horns thrust from the shoulder and Tail sweeps across the front. The Crucible Hornshield "
                "puts a horn on the shield itself and drives it forward with Shield Bash.",
                ("er:goods:7510", "er:goods:7500", "er:weapon:32030000", "er:skill:300"),
            ),
            Chapter(
                "斧形与树形", "Axe and Tree",
                "斧形铠指向奥陶琵斯，树形铠指向志留亚。两件铠甲都强化熔炉百相祷告，再看看各自的骑士握着什么兵器。",
                "The Axe Armor names Ordovis and the Tree Armor names Siluria. Both strengthen Crucible "
                "incantations. Compare the weapons these knights carry.",
                ("er:protector:570100", "er:npc:902500300", "er:weapon:3060000",
                 "er:protector:571100", "er:npc:902500600", "er:weapon:17020000"),
            ),
            Chapter(
                "护符上的羽与鳞", "Feathers and Scales",
                "羽护符让翻滚更容易避开攻击，代价是受伤更重。鳞护符减轻的则是致命一击的损伤。",
                "The feather makes it easier to dodge by rolling at the cost of taking more damage. "
                "The scale softens critical hits specifically.",
                ("er:accessory:4070", "er:accessory:4060"),
            ),
            Chapter(
                "背上生针，胸前开花", "Thorns, Blooms and Wings",
                "背后的针和胸前的花都由祷告唤出。展翼突击的百相之羽走的是另一条路，战灰能把这门战技交给合适的武器。",
                "Incantations bring forth thorns on the back and a bloom on the chest. The winged charge is "
                "a skill that an Ash of War can grant to compatible weapons.",
                ("er:goods:2006650", "er:goods:2006660", "er:skill:2001", "er:gem:200100"),
            ),
        ),
    ),
    Collection(
        "saint-trinas-sleep", "托莉娜的梦有多深？", "How Deep Is St. Trina’s Sleep?",
        "从剑尖的紫雾到壶里的睡莲，托莉娜的故事里藏着催眠与永眠的区别。",
        "From the violet mist of a sword to the lilies in a pot, St. Trina’s story turns on the difference "
        "between sleep and eternal sleep.",
        (
            Chapter(
                "从剑锋飘出的雾", "Mist from a Blade",
                "托莉娜剑和暗剑都能向前放出紫雾。读到各自的专属战技时，留意雾里带来的是催眠还是永眠。",
                "Both the Sword of St. Trina and the Velvet Sword release violet mist ahead of the wielder. "
                "Their unique skills reveal which mist brings eternal sleep.",
                ("er:weapon:2190000", "er:skill:1023", "er:weapon:2510000", "er:skill:5110"),
            ),
            Chapter(
                "睡莲装进了哪只壶", "Which Lily Goes in Which Pot?",
                "催眠壶的配方用到托莉娜睡莲。换成永眠壶，再看材料里的睡莲，花瓣的颜色已经深了。",
                "A Sleep Pot calls for Trina’s Lily. Look at the recipe for an Eternal Sleep Pot and the "
                "petals have turned a much deeper purple.",
                ("er:goods:20651", "er:goods:640", "er:goods:2020014", "er:goods:2000740"),
            ),
            Chapter(
                "花园里的声音", "A Voice in the Garden",
                "跟着休里耶来到深紫花园，听听他为何如此在意托莉娜的声音。还有一朵与她同名的花，可以戴在头上。",
                "Follow Thiollier to the Garden of Deep Purple and discover why St. Trina’s voice matters "
                "so much to him. A blossom bearing her name can even be worn in your hair.",
                ("er:npc:141900", "er:place:220000", "er:npc:140500", "er:protector:5300000"),
            ),
            Chapter(
                "入眠的那一刻", "The Moment Sleep Takes Hold",
                "托莉娜的微笑在周围有人陷入催眠时提升攻击力。休里耶的暗针则把机会留给追击，"
                "看看永恒沉眠怎样对付已经睡着的敌人。",
                "St. Trina’s Smile raises attack power when sleep takes hold nearby. Thiollier’s Hidden Needle "
                "rewards a follow-up against a sleeping foe with its skill, Sleep Evermore.",
                ("er:accessory:8160", "er:weapon:21500000", "er:skill:5210"),
            ),
        ),
    ),
    Collection(
        "warrior-jars", "战士壶的礼物", "Gifts from the Warrior Jars",
        "有的壶戴在头上，有的壶被扔出去，还有的壶一心想成为战士，独自踏上旅程。",
        "Some jars sit on your head, some fly through the air, and some set out into the world determined "
        "to become warriors.",
        (
            Chapter(
                "帮战士壶脱困", "A Warrior in a Tight Spot",
                "亚历山大的壶头罩能提升投掷壶的威力。等到他自己在利耶尼亚动弹不得时，派上用场的却是油壶。",
                "Alexander’s jar helm makes throwing pots more powerful. When the warrior himself gets stuck "
                "in Liurnia, an Oil Pot comes in handy.",
                ("er:protector:1120000", "er:npc:122000", "er:goods:380"),
            ),
            Chapter(
                "小壶看中的双手", "The Hands Jarburg Needs",
                "小壶挑选维壶师时，先看的是手。再读狄亚罗斯守护壶村的经历，想想这位骑士为何能让小壶信服。",
                "Jar-Bairn looks at a would-be potentate’s hands. Read how Diallos defended Jarburg and "
                "consider what the little jar saw in this knight.",
                ("er:place:620060", "er:npc:122600", "er:npc:131400", "er:protector:651000"),
            ),
            Chapter(
                "壶里留下了什么", "What the Jar Leaves Behind",
                "亚历山大的碎片能强化战技，交给小壶的却是壶里的内容物。再看小壶留下的友好壶，"
                "故事又绕回了投掷壶。",
                "The Shard of Alexander strengthens skills. It’s the warrior’s innards that pass to Jar-Bairn. "
                "The little jar’s parting gift, the Companion Jar, brings us back to throwing pots.",
                ("er:accessory:1231", "er:goods:8222", "er:accessory:2210"),
            ),
        ),
    ),
)
