"""Reading paths through bows, returning weapons and heavy ammunition."""

from .topic_collection_model import Chapter, Collection


RANGED: tuple[Collection, ...] = (
    Collection(
        "bows-and-crossbows", "弓弩与箭矢制作", "Bows, Crossbows and Ammunition Crafting",
        "短弓能连射，滑轮弩能一扣连发。做兽骨弩箭比做同量兽骨箭省骨头，还不用羽毛。",
        "The Shortbow fires in quick succession and the Pulley Crossbow fires a burst per trigger pull. Light "
        "bows and bows take arrows. Crossbows take bolts. Compare recipes by effect, ingredients, yield and cookbook.",
        (
            Chapter(
                "小弓的连续射击", "Light Bows with Barrage",
                "短弓、混种小弓、红木短弓和竖琴弓都自带连续射击。短弓只要 8 力气、10 灵巧。混种小弓要 16 力气，红木短弓要 16 灵巧，竖琴弓两项各要 9。",
                "The Shortbow, Misbegotten Shortbow, Red Branch Shortbow and Harp Bow all come with Barrage. "
                "The Shortbow needs just 8 Strength and 10 Dexterity. The Misbegotten needs 16 Strength, the "
                "Red Branch needs 16 Dexterity and the Harp Bow needs 9 of each.",
                (
                    "er:weapon:40000000", "er:weapon:40010000", "er:weapon:40020000", "er:weapon:40030000",
                    "er:skill:401", "er:gem:40100",
                ),
            ),
            Chapter(
                "复合弓蓄势，骸骨弓追踪", "Mighty Shot and Rancor Shot",
                "想用小弓打出有力的一箭，复合弓自带拉满弓，力气、灵巧各要 15。DLC 的骸骨弓能用怨魂射击连续放箭，箭会追踪敌人。",
                "The Composite Bow brings Mighty Shot to a light bow and requires 15 Strength and 15 Dexterity. "
                "The Bone Bow in the DLC uses Rancor Shot to loose a string of arrows that home in on enemies.",
                ("er:weapon:40050000", "er:weapon:40500000", "er:skill:5600"),
            ),
            Chapter(
                "长弓、白金弓和滑轮弓的射程与需求", "Longbow, Albinauric Bow and Pulley Bow",
                "这三把弓都自带拉满弓。圆桌厅堂出售的长弓要 14 灵巧，白金弓要 18。看重射程可以试试滑轮弓，力气和灵巧各要 11。",
                "All three come with Mighty Shot. The Longbow sold at Roundtable Hold requires 14 Dexterity and "
                "the Albinauric Bow needs 18. For long shots, consider the Pulley Bow at 11 Strength and 11 "
                "Dexterity.",
                (
                    "er:weapon:41000000", "er:weapon:41010000", "er:weapon:41060000", "er:skill:402",
                    "er:gem:40200", "er:place:11100",
                ),
            ),
            Chapter(
                "角弓的魔力、黄金树弓的圣属性和蛇弓的毒", "Magic, Holy Damage and Poison on Bows",
                "角弓要 12 智力，能给箭附加魔力。黄金树弓要 14 信仰，可配圣属性的黄金箭。蛇弓要 11 感应，想积毒可比较飞蛇毒箭和自制的兽骨毒箭。",
                "The Horn Bow adds magic and needs 12 Intelligence. The Erdtree Bow needs 14 Faith and pairs "
                "with the Golden Arrow for holy damage. The Serpent Bow needs 11 Arcane. For poison, compare "
                "the Serpent Arrow with a crafted Poisonbone Arrow.",
                ("er:weapon:41020000", "er:weapon:41030000", "er:weapon:41040000"),
            ),
            Chapter(
                "黑弓连射与安帕赫的扇形射击", "Black Bow and Ansbach’s Longbow",
                "黑弓归在长弓里，却自带小弓常用的连续射击，要 20 灵巧。DLC 的安帕赫的长弓要 43 灵巧，专属战技扇形射击能同时射出八支箭。",
                "The Black Bow is a bow with Barrage and requires 20 Dexterity. Ansbach’s Longbow in the DLC "
                "needs 43 Dexterity. Its unique skill, Fan Shot, sends eight arrows out in a spread.",
                ("er:weapon:41070000", "er:weapon:41510000", "er:skill:5360"),
            ),
            Chapter(
                "士兵弩、轻弩、重弩和钢弩", "Soldier’s Crossbow, Light Crossbow, Heavy Crossbow and Arbalest",
                "士兵弩要 10 力气，轻弩要 12，重弩要 14，钢弩要 18。四把弩都自带踢击，能让举盾的敌人失去平衡。踢击的战灰用于近战武器。",
                "Strength requirements climb from 10 for the Soldier’s Crossbow to 12 for the Light Crossbow, "
                "14 for the Heavy Crossbow and 18 for the Arbalest. All four start with Kick to break a guard. "
                "The Kick ash is for melee weapons.",
                (
                    "er:weapon:43000000", "er:weapon:43020000", "er:weapon:43030000", "er:weapon:43080000",
                    "er:skill:503", "er:gem:50300",
                ),
            ),
            Chapter(
                "狙击、魔力与滑轮连发", "Sniping, Magic and Bursts",
                "远处的单个目标可以交给克雷普的黑键。圆月弩需要 14 智力，兼有物理与魔力攻击。格密尔火山能找到滑轮弩，扣一次弩机就能连发。",
                "Crepus’s Black-Key Crossbow suits a distant target. The Full Moon Crossbow needs 14 "
                "Intelligence and deals physical and magic damage. The Pulley Crossbow found on Mt. Gelmir "
                "fires a burst with a single pull.",
                ("er:weapon:43110000", "er:weapon:43060000", "er:weapon:43050000", "er:place:63001"),
            ),
            Chapter(
                "DLC 的连射弩与多击发弩", "Repeating Crossbow and Spread Crossbow",
                "连射弩要 13 力气、15 灵巧，专属战技「连射弩的射击」让弩箭接连飞出。多击发弩要 11 力气、17 灵巧，能同时发射多支弩箭，原配战技仍是踢击。",
                "The Repeating Crossbow needs 13 Strength and 15 Dexterity. Use Repeating Fire to shoot bolts "
                "in succession. The Spread Crossbow needs 11 Strength and 17 Dexterity, fires several bolts at "
                "once and comes with Kick.",
                ("er:weapon:43500000", "er:skill:5340", "er:weapon:43510000"),
            ),
            Chapter(
                "弓用战灰的适用范围与落点", "Bow Ashes of War and Arrow Trajectories",
                "连续射击的战灰用于小弓，拉满弓、宿灵射击和对空射击的战灰适用于能装战灰的小弓和长弓。宿灵射击会追踪，对空射击从上方落箭，箭雨能让多支箭落下，也有大弓可用。",
                "The Barrage ash is for light bows. Mighty Shot, Enchanted Shot and Sky Shot fit compatible "
                "light bows and bows. Enchanted Shot tracks a target and Sky Shot drops an arrow from above. "
                "Rain of Arrows brings down several arrows and also works on compatible greatbows.",
                ("er:gem:40400", "er:skill:404", "er:gem:40500", "er:skill:405", "er:gem:40600", "er:skill:406"),
            ),
            Chapter(
                "弓弩护符与精密射击", "Range, Attack Power and Precision Aiming",
                "远箭护符延长弓的射程，硬箭护符提高箭与弩箭的攻击力。DLC 的远硬箭护符兼顾两者，狙击弓护符强化精密射击。用弓时可以装备两种箭，按攻击方式切换。",
                "Arrow’s Reach extends bow range and Arrow’s Sting boosts arrow and bolt attack power. The DLC "
                "adds Arrow’s Soaring Sting for both benefits and the Sharpshot Talisman for precision aiming. "
                "With a bow, equip two arrow types and choose between them as you shoot.",
                (
                    "er:accessory:2100", "er:accessory:2150", "er:accessory:8070", "er:accessory:8150",
                    "er:goods:9102",
                ),
            ),
            Chapter(
                "兽骨箭、附箭羽和兽骨弩箭的基础配方", "Basic Bone Arrows, Fletching and Bone Bolts",
                "在宁姆格福找咖列买工具皮袋和流浪战士的制作笔记【１】。脱离战斗后，用 3 份细小兽骨做 10 支兽骨箭，多加 1 根拨风羽毛能射得更远。10 支兽骨弩箭用 2 "
                "份骨头。现成的箭矢、弩箭和君王军弩箭也能作日常补给。",
                "Buy the Crafting Kit and Nomadic Warrior’s Cookbook [1] from Kalé in Limgrave. Outside combat, 3 Thin "
                "Beast Bones make 10 Bone Arrows. Add 1 Flight Pinion for extra range. Ten Bone Bolts take 2 "
                "bones. Compare with the Arrow, Bolt and Lordsworn’s Bolt for everyday use.",
                (
                    "er:weapon:50110000", "er:weapon:50030000", "er:weapon:52090000", "er:goods:15340",
                    "er:goods:15060", "er:goods:9300", "er:goods:8500", "er:goods:9113", "er:npc:180000",
                ),
            ),
            Chapter(
                "兽骨贩子的铃珠与细小兽骨补给", "Restocking Thin Beast Bones",
                "宁姆格福的铃珠猎人会掉落兽骨贩子的铃珠。把它交给孪生老妪，就能补购细小兽骨。按一批来算，下面的兽骨箭用 3 份，附箭羽版再加 1 根拨风羽毛，兽骨弩箭只用 2 份骨头。",
                "The Bell Bearing Hunter in Limgrave drops the Bone Peddler’s Bell Bearing. Give it to the Twin "
                "Maiden Husks to stock Thin Beast Bones. Budget 3 per batch of bone arrows, plus 1 Flight "
                "Pinion for fletching, or 2 bones per batch of bone bolts.",
                ("er:goods:8945", "er:npc:903100600", "er:npc:160000"),
            ),
            Chapter(
                "兽骨火箭与火弩箭的火星蝶", "Firebone Arrows and Bolts",
                "武器工匠的制作笔记【２】里，三种火属性配方每 10 支都在基础材料上多用 1 只火星蝶。两种箭的火属性攻击力是 93，弩箭是 "
                "78。弓还可选火箭，弩可选猛火弩箭，想在命中时引发爆炸可比较调香弩箭和爆炸弩箭。",
                "Armorer’s Cookbook [2] adds 1 Smoldering Butterfly per 10 to the basic recipes. Fire attack "
                "power is 93 for either arrow and 78 for bolts. Compare the Fire Arrow and Flaming Bolt, or try "
                "the Perfumer’s Bolt and Explosive Bolt for a blast on impact.",
                (
                    "er:weapon:50140000", "er:weapon:50130000", "er:weapon:52100000", "er:goods:20802",
                    "er:goods:9321",
                ),
            ),
            Chapter(
                "雷箭和雷弩箭的雷电花", "Lightningbone Arrows and Bolts",
                "古龙信徒的制作笔记【１】记有雷属性的三种配方。每批 10 支要另加 1 朵雷电花。兽骨雷箭的雷属性攻击力是 93，兽骨雷弩箭是 78，用弩还可对照雷电弩箭。",
                "Ancient Dragon Apostle’s Cookbook [1] lists three lightning recipes. Add 1 Fulgurbloom per "
                "batch of 10. Lightningbone Arrows have 93 lightning attack power and Lightningbone Bolts have "
                "78. The Lightning Bolt is another crossbow option.",
                (
                    "er:weapon:50210000", "er:weapon:50200000", "er:weapon:52110000", "er:goods:20652",
                    "er:goods:9400",
                ),
            ),
            Chapter(
                "兽骨魔力箭与魔力弩箭的辉石萤火虫", "Magicbone Arrows and Bolts",
                "辉石工匠的制作笔记【５】里，每 10 支要多用 2 只辉石萤火虫。两种箭的魔力攻击力是 93，弩箭是 78。宿灵箭和流星弩箭也能造成魔力伤害，灵火箭还能累积冻伤。",
                "Glintstone Craftsman’s Cookbook [5] adds 2 Glintstone Fireflies per 10. Magic attack power is "
                "93 for either arrow and 78 for bolts. The Dwelling Arrow and Meteor Bolt also deal magic "
                "damage. The Spiritflame Arrow adds frost buildup.",
                (
                    "er:weapon:50270000", "er:weapon:50260000", "er:weapon:52120000", "er:goods:20812",
                    "er:goods:9342",
                ),
            ),
            Chapter(
                "圣箭和圣弩箭的金轮草", "Haligbone Arrows and Bolts",
                "传道士的制作笔记【４】列出的三种圣属性配方，每批 10 支各要多备 2 株金轮草。两种兽骨圣箭的圣属性攻击力都是 93，兽骨圣弩箭是 78，也可与黄金弩箭比较。",
                "Missionary’s Cookbook [4] lists three holy recipes. Each batch of 10 takes 2 Golden Sunflowers "
                "in addition to the basic materials. Both Haligbone Arrows have 93 holy attack power. The "
                "Haligbone Bolt has 78 and can be compared with the Golden Bolt.",
                (
                    "er:weapon:50290000", "er:weapon:50280000", "er:weapon:52130000", "er:goods:20683",
                    "er:goods:9364",
                ),
            ),
            Chapter(
                "毒箭和毒弩箭的毒花与积累量", "Poisonbone Arrows and Bolts",
                "流浪战士的制作笔记【３】列出三种毒弹药。每 10 支在基础材料外加 1 朵毒花。兽骨毒箭和附箭羽版的毒积累都是 60，兽骨毒弩箭是 66。",
                "Nomadic Warrior’s Cookbook [3] lists three poison recipes. Add 1 Poisonbloom per 10 to the "
                "basic ingredients. Both plain and fletched Poisonbone Arrows have 60 poison buildup. "
                "Poisonbone Bolts have 66.",
                (
                    "er:weapon:50160000", "er:weapon:50150000", "er:weapon:52140000", "er:goods:20650",
                    "er:goods:9301",
                ),
            ),
            Chapter(
                "出血箭、出血弩箭与倒刺弩箭", "Bloodbone Arrows, Bloodbone Bolts and Burred Bolts",
                "流浪战士的制作笔记【６】里，每批 10 支多用 1 朵血蔷薇。两种兽骨出血箭的出血积累都是 55，兽骨出血弩箭是 50。用弩打出血也可以选倒刺弩箭。",
                "Nomadic Warrior’s Cookbook [6] calls for 1 extra Bloodrose per 10. Blood loss buildup is 55 on "
                "either Bloodbone Arrow and 50 on a Bloodbone Bolt. The Burred Bolt is another crossbow option "
                "for blood loss.",
                (
                    "er:weapon:50310000", "er:weapon:50300000", "er:weapon:52150000", "er:goods:20723",
                    "er:goods:9302",
                ),
            ),
            Chapter(
                "结冰箭与结冰弩箭的冰结晶木芽", "Coldbone Arrows and Bolts",
                "辉石工匠的制作笔记【７】里，每 10 支另用 3 个冰结晶木芽。两种兽骨结冰箭的冻伤积累是 60，兽骨结冰弩箭是 65。这三种弹药还带有魔力攻击力。",
                "Glintstone Craftsman’s Cookbook [7] adds 3 Rimed Crystal Buds per 10. Frost buildup is 60 on "
                "either Coldbone Arrow and 65 on a Coldbone Bolt. All three also deal magic damage.",
                (
                    "er:weapon:50330000", "er:weapon:50320000", "er:weapon:52160000", "er:goods:20751",
                    "er:goods:9347",
                ),
            ),
            Chapter(
                "催眠箭、催眠弩箭与托莉娜箭", "Sleepbone Arrows, Sleepbone Bolts and St. Trina’s Arrow",
                "法力斯的制作笔记【２】里，每批 10 支另用 1 朵托莉娜睡莲。兽骨催眠箭无论是否附箭羽，催眠积累都是 84，兽骨催眠弩箭是 90。用弓还可选择托莉娜箭。",
                "Fevor’s Cookbook [2] adds 1 Trina’s Lily per 10. Sleepbone Arrows have 84 sleep buildup with "
                "or without fletching. A Sleepbone Bolt has 90. Bows can also fire St. Trina’s Arrow.",
                (
                    "er:weapon:50180000", "er:weapon:50170000", "er:weapon:52180000", "er:goods:20651",
                    "er:goods:9422",
                ),
            ),
            Chapter(
                "猩红腐败箭、腐败弩箭与黑键木桩", "Rotbone Arrows, Rotbone Bolts and Black-Key Bolts",
                "流浪战士的制作笔记【１５】记有腐败配方。基础材料加 1 只艾奥尼亚蝶可做 10 支，两种兽骨腐败箭的猩红腐败积累都是 50，兽骨腐败弩箭是 55。黑键木桩也能让目标累积猩红腐败。",
                "Nomadic Warrior’s Cookbook [15] adds 1 Aeonian Butterfly per 10. Both Rotbone Arrows have 50 "
                "scarlet rot buildup and the Rotbone Bolt has 55. The Black-Key Bolt also inflicts scarlet rot "
                "buildup.",
                (
                    "er:weapon:50350000", "er:weapon:50340000", "er:weapon:52170000", "er:goods:20801",
                    "er:goods:9390",
                ),
            ),
            Chapter(
                "诱惑箭和诱惑弩箭的用途与产量", "Piquebone Ammunition for Drawing Attention",
                "想吸引敌人注意，可看 DLC 的守墓者的制作笔记【１】。兽骨诱惑箭和诱惑弩箭每批在基础材料外都要 2 份凝固融泥和 1 个人骨碎片。普通箭和附箭羽版一次各做 10 支，弩箭一次只有 5 支。",
                "To draw an enemy’s attention, see the Piquebone recipes in the DLC’s Grave Keeper’s Cookbook "
                "[1]. Add 2 Congealed Putrescence and 1 Human Bone Shard to the usual materials. Each arrow "
                "recipe yields 10, but the bolt recipe yields only 5.",
                (
                    "er:weapon:50550000", "er:weapon:50540000", "er:weapon:52520000", "er:goods:2020026",
                    "er:goods:15100", "er:goods:2009344",
                ),
            ),
            Chapter(
                "风暴羽毛兽骨箭的失衡效果", "Stormwing Bone Arrows for Staggering Enemies",
                "想让敌人更容易失去平衡，可按流浪战士的制作笔记【１０】制作风暴羽毛兽骨箭。3 份细小兽骨和 1 根风暴鹰羽毛能做 10 支，物理攻击力为 58，普通兽骨箭是 42。",
                "Stormwing Bone Arrows make it easier to stagger an enemy. Nomadic Warrior’s Cookbook [10] "
                "calls for 3 Thin Beast Bones and 1 Stormhawk Feather for 10. They have 58 physical attack "
                "power compared with 42 on a plain Bone Arrow.",
                ("er:weapon:50190000", "er:goods:15430", "er:goods:9303"),
            ),
            Chapter(
                "虹彩石箭和碎片生音箭的落点提示", "Rainbow Stone Arrows and Shattershard Arrows",
                "两种箭每 10 支都要 3 份细小兽骨。流浪战士的制作笔记【７】用 3 块遗迹石做虹彩石箭，命中时会显出颜色。按【１１】再配 2 块崩解结晶做碎片生音箭，命中时会发出声响。",
                "Both recipes start with 3 Thin Beast Bones for 10 arrows. Nomadic Warrior’s Cookbook [7] adds "
                "3 Ruin Fragments for Rainbow Stone Arrows that show a color on impact. Book [11] adds 2 "
                "Cracked Crystals for Shattershard Arrows that make a noise when they hit.",
                (
                    "er:weapon:50220000", "er:goods:1760", "er:goods:9305", "er:weapon:50230000",
                    "er:goods:20780", "er:goods:9322",
                ),
            ),
            Chapter(
                "战灰、砥石小刀与强化入口", "Changing Skills and Strengthening Weapons",
                "拿到砥石小刀后，可在赐福为合适的武器换战灰。先分清武器原配的战技与战灰标明的适用类别。要提高武器的强化等级，再看锻造台所需的石头。",
                "Use the Whetstone Knife at a Site of Grace to change an eligible weapon’s Ash of War. Check "
                "the ash’s weapon class separately from the skill a weapon starts with. For upgrades, check the "
                "stone required at the smithing table.",
                ("er:goods:8590", "er:goods:9129", "er:goods:9116", "er:goods:9131"),
            ),
            Chapter(
                "弓弩战技的威力和专注值消耗", "Skill Power and FP Costs for Bows and Crossbows",
                "常用连续射击或拉满弓，想提高战技攻击力可以比较战士壶碎片和亚历山大的碎片。想让专注值用得更久，卡利亚徽章能减少战技消耗。",
                "If you rely on Barrage or Mighty Shot, compare the Warrior Jar Shard and Shard of Alexander "
                "for skill power. Carian Filigreed Crest reduces the FP cost of skills so you can use them more "
                "often.",
                ("er:accessory:1230", "er:accessory:1231", "er:accessory:6020"),
            ),
            Chapter(
                "普通武器的锻造石与强化等级", "Smithing Stones for Regular Armaments",
                "强化弓弩时先看需要哪类石头。用普通锻造石的武器，每换一个编号就能再强化 3 级，从锻造石【１】的 +3 到【８】的 +24。最后升到 +25 需要古龙岩锻造石。",
                "Check which stone your bow or crossbow takes. Each grade of regular Smithing Stone covers "
                "three levels, from +3 with [1] to +24 with [8]. An Ancient Dragon Smithing Stone takes a "
                "regular weapon to +25.",
                (
                    "er:goods:10100", "er:goods:10101", "er:goods:10102", "er:goods:10103", "er:goods:10104",
                    "er:goods:10105", "er:goods:10106", "er:goods:10107", "er:goods:10140",
                ),
            ),
            Chapter(
                "特殊武器的失色锻造石与强化等级", "Somber Smithing Stones for Special Armaments",
                "如果强化栏要求失色锻造石，编号就和要升到的等级一致。【１】升到 +1，【９】升到 +9，再用古龙岩失色锻造石升到 +10。",
                "When the upgrade calls for a Somber Smithing Stone, match its number to the next level. Use "
                "[1] for +1 through [9] for +9, then a Somber Ancient Dragon Smithing Stone for +10.",
                (
                    "er:goods:10160", "er:goods:10161", "er:goods:10162", "er:goods:10163", "er:goods:10164",
                    "er:goods:10165", "er:goods:10166", "er:goods:10167", "er:goods:10200", "er:goods:10168",
                ),
            ),
            Chapter(
                "补购锻造石与失色锻造石的矿工铃珠", "Miner’s Bell Bearings for Restocking Stones",
                "两类矿工铃珠的【１】到【４】各让孪生老妪补入连续两级石头，从 1、2 号到 7、8 号。失色石矿工的铃珠【５】另补 9 "
                "号失色锻造石。要做特殊箭，锻造石矿工的铃珠【４】还补入遗迹石，失色石矿工的铃珠【２】补入崩解结晶。",
                "For both stone types, give the Twin Maiden Husks bearings [1] to [4] for two grades each, from "
                "grades 1 and 2 to 7 and 8. Somberstone Miner’s Bell Bearing [5] adds grade 9. For utility "
                "arrows, Smithing-Stone Miner’s Bell Bearing [4] also adds Ruin Fragments and Somberstone "
                "Miner’s Bell Bearing [2] adds Cracked Crystals.",
                (
                    "er:goods:8951", "er:goods:8952", "er:goods:8953", "er:goods:8954", "er:goods:8955",
                    "er:goods:8956", "er:goods:8957", "er:goods:8958", "er:goods:8959",
                ),
            ),
        ),
    ),
    Collection(
        "throwing-blades", "流纹武器投掷技巧", "Throwing Smithscript Weapons",
        "流纹短剑出手即投，流纹斧能跳投，流纹盾靠战技「飞盘投掷」出手。",
        "The Smithscript Dagger flies with every attack, the Axe can be thrown mid-jump and the Shield uses "
        "Discus Hurl. All six Smithscript armaments are from the DLC and require 11 Intelligence and 11 Faith.",
        (
            Chapter(
                "流纹短剑与贯穿投掷", "Smithscript Dagger and Piercing Throw",
                "熔岩管锻造遗迹里的流纹短剑只要 5 力气、11 灵巧。每次攻击都会把刀掷出去，随即又有一把回到手里。敌人排成一列时，用原配的贯穿投掷可以一刀穿过多个目标。",
                "The Smithscript Dagger at Ruined Forge Lava Intake needs 5 Strength and 11 Dexterity. Every "
                "attack throws it and another appears in your hand. Its starting skill, Piercing Throw, can hit "
                "several enemies lined up in a row.",
                ("er:weapon:63500000", "er:skill:4020", "er:gem:402000", "er:place:42000"),
            ),
            Chapter(
                "多重投掷战灰与黑夜爪", "Scattershot Throw and Claws of Night",
                "给流纹短剑换上多重投掷，双手能同时掷出多把刀，再按一次还能接着投。贯穿投掷和多重投掷两种战灰都用于投掷剑。黑夜爪自带同名的多重投掷，重攻击也能把爪掷出去。",
                "Fit Scattershot Throw to the dagger to release blades from both hands, then press again for a "
                "second volley. Both this ash and Piercing Throw are for throwing blades. Claws of Night have "
                "their own Scattershot skill and can launch the claws with a heavy attack.",
                ("er:gem:403000", "er:skill:4030", "er:weapon:22500000"),
            ),
            Chapter(
                "流纹矛的重攻击、贯穿与幻影枪", "Smithscript Spear, Impaling Thrust and Spectral Lance",
                "流纹矛要 9 力气、12 灵巧，原地、冲刺和骑马时都能用重攻击掷矛。近身对付举盾的敌人，可以用原配的贯穿。想让战技也能远投，可以换上幻影枪，掷出一支幻影长枪。",
                "The Smithscript Spear needs 9 Strength and 12 Dexterity. Throw it with a regular, running or mounted "
                "heavy attack. Keep Impaling Thrust to pierce a guard up close, or switch to Spectral Lance to "
                "hurl a phantom spear with the skill button.",
                (
                    "er:weapon:16500000", "er:skill:101", "er:gem:10100", "er:gem:22600", "er:skill:226",
                    "er:goods:130", "er:goods:9109",
                ),
            ),
            Chapter(
                "流纹圆刃刀的投掷与死角一击", "Smithscript Cirque and Blind Spot",
                "流纹圆刃刀要 9 力气、14 灵巧。用重攻击把圆刃刀掷出去，靠近后再用自带的死角一击绕到敌人侧面，避开正面的防御。",
                "The Smithscript Cirque needs 9 Strength and 14 Dexterity. Throw it with a heavy attack. Once "
                "close, use its starting skill, Blind Spot, to strike from the side and get around a frontal guard.",
                ("er:weapon:64510000", "er:skill:4090", "er:gem:409000"),
            ),
            Chapter(
                "流纹斧的跳跃重攻击与盲击", "Smithscript Axe, Jumping Throws and Wild Strikes",
                "流纹斧要 13 力气、10 灵巧。站着使出重攻击能掷斧，跳起使出重攻击也能掷斧。落地后敌人还在身边，就按住原配战技盲击连续挥砍。",
                "The Smithscript Axe needs 13 Strength and 10 Dexterity. Throw it with a standing or jumping "
                "heavy attack. If the enemy is still close when you land, hold the skill button for a series of "
                "swings with Wild Strikes.",
                ("er:weapon:14500000", "er:skill:110", "er:gem:11000"),
            ),
            Chapter(
                "流纹大槌的冲刺重攻击与忍耐", "Smithscript Greathammer, Running Throws and Endure",
                "流纹大槌和斧头一样要 10 灵巧，力气要求则提高到 20。用重攻击或冲刺重攻击掷槌。原配战技忍耐能暂时提高强韧度、减轻受到的伤害。",
                "The Smithscript Greathammer shares the axe’s 10 Dexterity requirement but needs 20 Strength. A "
                "regular or running heavy attack throws the hammer. Its starting skill, Endure, briefly raises "
                "poise and reduces incoming damage.",
                ("er:weapon:12500000", "er:skill:700", "er:gem:70000"),
            ),
            Chapter(
                "流纹盾的飞盘投掷与泰乌尔锻造遗迹", "Discus Hurl and Taylew’s Ruined Forge",
                "流纹盾和流纹斧、流纹大槌都能在泰乌尔锻造遗迹找到。这面小盾要 10 力气、15 灵巧。按战技键发动飞盘投掷，盾会先在空中旋转，短暂停留后飞向敌人。",
                "Taylew’s Ruined Forge holds the Smithscript Shield, Axe and Greathammer. The small shield "
                "needs 10 Strength and 15 Dexterity. Use its unique skill, Discus Hurl, and the shield spins in "
                "midair for a moment before flying at the enemy.",
                ("er:weapon:30510000", "er:skill:5370", "er:place:42030"),
            ),
            Chapter(
                "锻造术护符与投掷壶专用装备", "Smithing Talisman and Gear for Throwing Pots",
                "古铁陨石锻造遗迹里能找到流纹矛、流纹圆刃刀和锻造术护符。锻造术护符强化投掷武器的攻击。友好壶、壶头罩和大壶头罩增强的是投掷壶，选装备时要分清两类投掷。",
                "Look for the Smithscript Spear, Smithscript Cirque and Smithing Talisman at Ruined Forge of "
                "Starfall Past. The Smithing Talisman strengthens throwing weapon attacks. Companion Jar and "
                "the two helms, Jar and Greatjar, boost throwing pots.",
                (
                    "er:accessory:8110", "er:place:42020", "er:accessory:2210", "er:protector:1120000",
                    "er:protector:5320000",
                ),
            ),
            Chapter(
                "蓄力、跳跃和冲刺攻击护符", "Talismans for Charged, Jumping and Running Attacks",
                "蓄力攻击看斧护符，跳跃攻击看钩爪护符，冲刺攻击看贯刺交错树。挑这类护符时先看出手动作，例如拿着斧头也要蓄力攻击，才能满足斧护符的条件。",
                "The Axe Talisman boosts charged attacks, the Claw Talisman boosts jumping attacks and the "
                "Lacerating Crossed-Tree boosts running attacks. Even with an axe in hand, the Axe Talisman "
                "calls for a charged attack.",
                ("er:accessory:2130", "er:accessory:2180", "er:accessory:8140"),
            ),
            Chapter(
                "战技攻击力和专注值消耗", "Skill Damage and FP Cost",
                "常用贯穿投掷或飞盘投掷时，想提高战技攻击力可以比较战士壶碎片和亚历山大的碎片。要省下施放战技的专注值，选卡利亚徽章。重攻击投掷和发动战技要分开看。",
                "For skills such as Piercing Throw and Discus Hurl, compare the Warrior Jar Shard and Shard of "
                "Alexander for skill power. Carian Filigreed Crest reduces the FP spent on skills. Throwing "
                "with a heavy attack uses a different input.",
                ("er:accessory:1230", "er:accessory:1231", "er:accessory:6020"),
            ),
            Chapter(
                "流纹装备以外的远程重攻击", "Heavy Attacks Beyond the Smithscript Family",
                "穿刺者的追忆能换穿刺者矛。它的重攻击和冲刺重攻击都能掷矛，蓄力还能引出火焰，专属战技另叫梅瑟莫的强攻。喜欢近身拳法也可以试试魔像拳头，重攻击能把拳头打出去。",
                "Trade the Remembrance of the Impaler for the Spear of the Impaler. Throw it with a regular or "
                "running heavy attack and charge the throw for fire. Messmer’s Assault is its separate skill. "
                "The Golem Fist also launches its fist on a heavy attack.",
                ("er:weapon:17500000", "er:goods:2002901", "er:skill:5190", "er:weapon:21540000"),
            ),
            Chapter(
                "更换战灰与保留投掷动作", "Changing Ashes and Keeping Throws",
                "带上砥石小刀，在赐福为流纹短剑、矛、圆刃刀、斧和大槌换战灰，原有投掷动作会保留。这五件武器都不能装靠战技给武器附加属性攻击力的战灰。流纹盾的飞盘投掷是固定战技，无法更换。",
                "With the Whetstone Knife at a Site of Grace, choose compatible ashes for the Smithscript "
                "Dagger, Spear, Cirque, Axe and Greathammer. Their throwing attacks belong to the weapons "
                "themselves. All five exclude skills that coat the weapon with elemental damage. "
                "The shield’s Discus Hurl is fixed.",
                ("er:goods:8590", "er:goods:9116", "er:goods:9129", "er:goods:9136"),
            ),
            Chapter(
                "砥石刀与属性选择", "Whetblades and Affinity Options",
                "铁制砥石刀提供厚重、锋利、优质，灼热对应火焰和焰术，神圣对应雷电和神圣，辉石对应魔力和寒冷，漆黑对应毒、血和神秘。能选哪些属性，还要看武器和战灰。",
                "Iron offers Heavy, Keen and Quality. Red-Hot offers Fire and Flame Art, Sanctified offers "
                "Lightning and Sacred, Glintstone offers Magic and Cold, and Black offers Poison, Blood and "
                "Occult. The options depend on the weapon and ash.",
                ("er:goods:8970", "er:goods:8971", "er:goods:8972", "er:goods:8973", "er:goods:8974"),
            ),
            Chapter(
                "强化材料的起点和上限", "Choosing Upgrade Stones",
                "先查武器强化时需要的石头。普通锻造石从【１】开始，最后用古龙岩锻造石升到 +25。失色锻造石也从【１】开始，最后用古龙岩失色锻造石升到 +10。",
                "Check the stone your weapon requires. The regular path begins with Smithing Stone [1] and ends "
                "with an Ancient Dragon Smithing Stone at +25. The somber path starts with Somber Smithing "
                "Stone [1] and ends with a Somber Ancient Dragon Smithing Stone at +10.",
                ("er:goods:10100", "er:goods:10140", "er:goods:10160", "er:goods:10168", "er:goods:9131"),
            ),
        ),
    ),
    Collection(
        "greatbows-and-ballistae", "大弓、弩炮与重型弹药", "Greatbows, Ballistae and Heavy Ammunition",
        "大弓的贯穿射击能打穿一列敌人，拉巴斯大炮能让弩炮箭追踪目标。",
        "A greatbow with Through and Through can pierce a line of enemies. Rabbath’s Cannon makes its bolts "
        "track a target. Hefty Beast Bones supply both Bone Great Arrows and Bone Ballista Bolts.",
        (
            Chapter(
                "大弓、魔像大弓与黄金树大弓", "Greatbow, Golem Greatbow and Erdtree Greatbow",
                "三把都自带贯穿射击。大弓要求力气和灵巧各 20，魔像大弓要 24 力气、18 灵巧。黄金树大弓还要 14 信仰，带圣属性。搭配的黄金大箭能提高周围我方人物的攻击力。",
                "All three start with Through and Through. The Greatbow needs 20 Strength and 20 Dexterity, the "
                "Golem Greatbow 24 and 18 respectively. The Erdtree Greatbow also needs 14 Faith and deals holy "
                "damage. A Golden Great Arrow boosts nearby allies’ attack power.",
                ("er:weapon:42040000", "er:weapon:42010000", "er:weapon:42030000"),
            ),
            Chapter(
                "狮子大弓与拉塔恩的骤雨", "Lion Greatbow and Radahn’s Rain",
                "碎星的追忆可以换狮子大弓，装备需要 22 力气、18 灵巧。它能搭配拉塔恩的矛，专属战技拉塔恩的骤雨能让箭从敌人上方落下。",
                "Trade the Remembrance of the Starscourge for the Lion Greatbow. It needs 22 Strength and 18 "
                "Dexterity and pairs with Radahn’s Spear. Its unique skill, Radahn’s Rain, brings arrows down "
                "on enemies from above.",
                ("er:weapon:42000000", "er:skill:1169", "er:goods:2951"),
            ),
            Chapter(
                "埃贡的大弓、鱼叉与猎龙战灰", "Igon’s Greatbow, Harpoon and Drake Hunt",
                "DLC 的埃贡的大弓要 23 力气、16 灵巧，搭配埃贡的鱼叉能提升威力。把埃贡的铃珠交给孪生老妪可补购这种大箭。弓自带贯穿射击，也可用战灰「埃贡的猎龙」在咆哮中射出强力一箭。",
                "Igon’s Greatbow in the DLC needs 23 Strength and 16 Dexterity and boosts Igon’s Harpoon. Its "
                "base skill is Through and Through. The separate greatbow Ash of War, Igon’s Drake Hunt, pairs "
                "a roar with a powerful shot. Give Igon’s Bell Bearing to the Twin Maiden Husks to restock his harpoons.",
                ("er:weapon:42500000", "er:gem:548000", "er:skill:4210", "er:goods:2008907"),
            ),
            Chapter(
                "龙飨鱼叉用手投，埃贡的鱼叉用弓射", "Throwing a Dragon Communion Harpoon",
                "手里没有大弓也能投龙飨鱼叉，对龙还有额外伤害。在龙飨大祭坛一带找埃贡的制作笔记【１】，用 1 根粗大兽骨、2 块尖锐碎石和 2 根绳索做 1 支。",
                "Throw a Dragon Communion Harpoon by hand for extra damage against dragons. Look near the Grand "
                "Altar of Dragon Communion for Igon’s Cookbook [1]. One harpoon takes 1 Hefty Beast Bone, "
                "2 Sharp Gravel Stones and 2 String.",
                (
                    "er:goods:2001710", "er:goods:2009331", "er:place:684000", "er:goods:2020034",
                    "er:goods:15400",
                ),
            ),
            Chapter(
                "大弓战灰的贯穿与箭雨", "Greatbow Ashes for Piercing Shots and Arrow Rain",
                "敌人排成一线时，贯穿射击能让大箭穿过前排。想让多支箭从空中落下，可查看箭雨。前者的战灰限大弓，后者也适用于能换战灰的小弓和长弓。",
                "Through and Through pierces the front rank when enemies line up. Rain of Arrows drops several "
                "arrows from above. The first ash is for greatbows, while the second also fits compatible light "
                "bows and bows.",
                ("er:gem:40000", "er:skill:400", "er:gem:40600", "er:skill:406"),
            ),
            Chapter(
                "携带型弩炮和壶大炮的装填", "Hand Ballista and Jar Cannon",
                "携带型弩炮要 30 力气、14 灵巧，壶大炮要 34 力气、12 灵巧。火山洞窟的首领奖励里有壶大炮，它靠爆炸把弩炮箭轰出去，再装一发得花些时间。",
                "The Hand Ballista needs 30 Strength and 14 Dexterity. The Jar Cannon needs 34 Strength and 12 "
                "Dexterity. A reward for defeating the boss of Volcano Cave, the cannon launches a bolt by "
                "explosion and takes time to reload.",
                ("er:weapon:44000000", "er:weapon:44010000", "er:place:31090"),
            ),
            Chapter(
                "拉巴斯大炮的追踪与魔法技师的铃珠", "Rabbath’s Cannon and Homing Shots",
                "幽影亚坛的拉巴斯大炮需要 28 力气、16 灵巧，能让弩炮箭附带魔力并追踪目标。想让弹药爆炸造成魔力伤害，可查魔法技师的铃珠给孪生老妪增添的拉巴斯大弩箭。",
                "Rabbath’s Cannon in Scadu Altus needs 28 Strength and 16 Dexterity. It gives bolts magic "
                "damage and homing. For a magical explosion, look for Rabbath’s Greatbolt among the goods the "
                "Spellmachinist’s Bell Bearing adds to the Twin Maiden Husks’ stock.",
                ("er:weapon:44500000", "er:goods:2008908", "er:place:69000"),
            ),
            Chapter(
                "兽骨大箭与附箭羽配方", "Bone Great Arrows and Fletching",
                "湖之利耶尼亚的商人出售流浪战士的制作笔记【１３】。1 根粗大兽骨做 5 支兽骨大箭，多用 1 根拨风羽毛能射得更远，两种物理攻击力都是 "
                "95。除了大箭，想让目标失衡可选魔像大箭，想打魔力伤害可选魔像魔力箭。",
                "A merchant in Liurnia sells Nomadic Warrior’s Cookbook [13]. One Hefty Beast Bone makes 5 Bone "
                "Great Arrows. Add 1 Flight Pinion for range. Both have 95 physical attack power. Alternatives "
                "to the Great Arrow include the Golem’s Great Arrow for stagger and the Golem’s Magic Arrow for "
                "magic damage.",
                ("er:weapon:51060000", "er:weapon:51050000", "er:goods:15341", "er:goods:15060", "er:goods:9308"),
            ),
            Chapter(
                "兽骨弩炮箭与雷电、爆炸弹药", "Bone Ballista Bolts and Elemental Alternatives",
                "同一本笔记里的兽骨弩炮箭，1 根粗大兽骨能做 5 支，物理攻击力为 158。带工具皮袋，脱离战斗后就能补做。除了弩炮箭，想打雷电伤害可选雷电大弩箭，想用爆炸打火属性伤害可选爆炸大弩箭。",
                "The same cookbook lists Bone Ballista Bolts. One Hefty Beast Bone makes 5 bolts with 158 "
                "physical attack power. Use the Crafting Kit outside combat to restock. Compare the Ballista "
                "Bolt with the Lightning Greatbolt for lightning damage or the Explosive Greatbolt for a fiery blast.",
                ("er:weapon:53030000", "er:goods:8500", "er:goods:9113"),
            ),
            Chapter(
                "补购粗大兽骨的铃珠", "Restocking Hefty Beast Bones",
                "宁姆格福的铃珠猎人会掉落兽骨贩子的铃珠。交给孪生老妪后，可买到粗大兽骨和细小兽骨。做兽骨大箭或兽骨弩炮箭要选粗大兽骨，一根就够一批。",
                "Give the Bone Peddler’s Bell Bearing from the Bell Bearing Hunter in Limgrave to the Twin "
                "Maiden Husks. They will stock both sizes of bone. Choose Hefty Beast Bone for great arrows or "
                "ballista bolts. One bone supplies a batch of either.",
                ("er:goods:8945", "er:npc:903100600", "er:npc:160000"),
            ),
            Chapter(
                "近身踢击与战灰限制", "Kick and the Limits of Ashes of War",
                "这三种弩炮都自带踢击，近身遇到举盾的敌人可以用它破防。踢击的战灰用于近战武器。拿砥石小刀到赐福换战灰时，要看武器本身能否更换。",
                "All three ballistae come with Kick to break a guard at close range. The Kick ash is for melee "
                "weapons. When using the Whetstone Knife at a Site of Grace, check whether the armament allows "
                "a skill change.",
                ("er:skill:503", "er:gem:50300", "er:goods:8590", "er:goods:9116"),
            ),
            Chapter(
                "射程、箭的攻击力与瞄准护符", "Range, Projectile Power and Aiming Talismans",
                "远箭护符侧重弓的射程，硬箭护符侧重箭与弩箭的攻击力。DLC 的远硬箭护符兼顾两项。狙击弓护符则在精密射击时提高攻击力。",
                "Arrow’s Reach extends bow range and Arrow’s Sting increases arrow and bolt attack power. The "
                "DLC’s Arrow’s Soaring Sting combines both. The Sharpshot Talisman increases attack power when "
                "you use precision aiming.",
                (
                    "er:accessory:2100", "er:accessory:2150", "er:accessory:8070", "er:accessory:8150",
                    "er:goods:9102",
                ),
            ),
            Chapter(
                "大弓战技的攻击力和消耗", "Skill Power and FP Costs for Greatbows",
                "频繁使用贯穿射击或拉塔恩的骤雨时，卡利亚徽章能减少战技的专注值消耗。想提高战技攻击力，可在战士壶碎片和亚历山大的碎片之间选择。",
                "For frequent use of Through and Through or Radahn’s Rain, Carian Filigreed Crest lowers skill "
                "FP costs. For greater skill power, compare the Warrior Jar Shard with the Shard of Alexander.",
                ("er:accessory:6020", "er:accessory:1230", "er:accessory:1231"),
            ),
            Chapter(
                "大弓与弩炮的强化材料", "Upgrade Stones for Greatbows and Ballistae",
                "强化大弓和弩炮前，先看武器需要哪种锻造石。普通锻造石【１】能强化到 +3，失色锻造石【１】能强化到 +1。用到对应的古龙岩锻造石时，两条路线分别能升到 +25 和 +10。",
                "Check which stones your greatbow or ballista needs. Smithing Stone [1] covers the first three "
                "levels. Somber Smithing Stone [1] covers the first level. The matching ancient dragon stones "
                "take those paths to +25 and +10 respectively.",
                ("er:goods:10100", "er:goods:10140", "er:goods:10160", "er:goods:10168", "er:goods:9131"),
            ),
        ),
    ),
)
