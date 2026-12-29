"""Making arrows and stocking crossbows, with great arrows and ballista bolts kept separate."""

from .topic_collection_model import Chapter, Collection


AMMUNITION: tuple[Collection, ...] = (
    Collection(
        "arrow-fletching", "箭矢制作与附箭羽", "Crafting and Fletching Arrows",
        "给小弓或长弓备 20 支箭，近射和远射各半，只需 6 份细小兽骨和 1 根拨风羽毛。换大弓要改用粗大兽骨。",
        "Pack 10 plain and 10 fletched arrows for a light bow or bow with 6 Thin Beast Bones and "
        "1 Flight Pinion. For a greatbow, switch to Hefty Beast Bone.",
        (
            Chapter(
                "先做 10 支兽骨箭，远射再加羽毛", "Your First Ten Bone Arrows",
                "在宁姆格福找咖列买工具皮袋和流浪战士的制作笔记【１】，笔记标价 500 卢恩。脱离战斗后打开制作选单，"
                "3 份细小兽骨做 10 支。选「附箭羽」多用 1 根拨风羽毛，仍出 10 支，能射得更远。",
                "Look for the Crafting Kit and Nomadic Warrior’s Cookbook [1] at Kalé’s shop in Limgrave. "
                "The book costs 500 runes. Outside combat, open Item Crafting and use 3 Thin Beast Bones for "
                "10 arrows. Choose the fletched recipe and add 1 Flight Pinion for 10 longer-range arrows.",
                (
                    "er:weapon:50110000", "er:weapon:50030000", "er:goods:9300", "er:goods:15340",
                    "er:goods:15060", "er:goods:8500", "er:goods:9113", "er:npc:180000",
                ),
            ),
            Chapter(
                "两格箭分开装，远处用羽箭", "Keeping Fletched Arrows in a Second Slot",
                "短弓、长弓都能用这两种箭。「箭１」放普通款，「箭２」放附箭羽款，按对应攻击键决定射哪种。"
                "想瞄准远处的目标，双手共持弓再精密射击。远箭护符能延长射程。",
                "With a Shortbow or Longbow, put plain arrows in slot 1 and fletched arrows in slot 2. "
                "Use the attack input for the slot you want. Two-hand the bow for precision aiming. "
                "Arrow’s Reach Talisman extends bow range.",
                ("er:weapon:40000000", "er:weapon:41000000", "er:goods:9102", "er:accessory:2100"),
            ),
            Chapter(
                "缺骨头时，买箭还是买材料", "Buying Arrows or Buying Bones",
                "打野兽有机会拿细小兽骨，打鸟有机会拿拨风羽毛。把兽骨贩子的铃珠交给孪生老妪后，细小兽骨每份 150 卢恩。"
                "若全靠买骨头，10 支兽骨箭光骨头就花 450。店里若有普通「箭矢」，每支 20，10 支只要 200。",
                "Hunt beasts for bones and birds for pinions. Give the Bone Peddler’s Bell Bearing to the "
                "Twin Maiden Husks. At 150 runes per Thin Beast Bone, the bones for 10 Bone Arrows cost 450. "
                "Where stocked, regular Arrows cost 20 each, or 200 for 10.",
                ("er:goods:8945", "er:npc:160000", "er:goods:9134"),
            ),
            Chapter(
                "风暴羽毛兽骨箭用风暴鹰羽毛", "Stormwing Bone Arrows Take Stormhawk Feathers",
                "想让敌人失去平衡，在史东薇尔城的升降机旁房间一带找流浪战士的制作笔记【１０】。"
                "3 份细小兽骨加 1 根风暴鹰羽毛做 10 支。打风暴鹰有机会拿羽毛，葛托克的店里若有货，每根 500 卢恩。",
                "For stagger, look near Liftside Chamber in Stormveil for Nomadic Warrior’s Cookbook [10]. "
                "Use 3 Thin Beast Bones and 1 Stormhawk Feather for 10 arrows. Hunt stormhawks for the feather "
                "or check Gostoc’s stock at 500 runes each.",
                ("er:weapon:50190000", "er:goods:9303", "er:goods:15430", "er:place:100006", "er:npc:130200"),
            ),
            Chapter(
                "兽骨火箭，先留火星蝶", "Firebone Arrows and Smoldering Butterflies",
                "在宁姆格福可花 600 卢恩买武器工匠的制作笔记【２】。野火旁找火星蝶，1 只配 3 份细小兽骨做 10 支，"
                "远射版再加 1 根拨风羽毛。缺蝶时也可买现成的火箭。",
                "Armorer’s Cookbook [2] is sold in Limgrave for 600 runes. Find Smoldering Butterflies near "
                "fires. Use 1 with 3 Thin Beast Bones for 10 arrows, plus 1 Flight Pinion for the fletched "
                "batch. Ready-made Fire Arrows are another shop option.",
                ("er:weapon:50140000", "er:weapon:50130000", "er:goods:9321", "er:goods:20802", "er:place:61000"),
            ),
            Chapter(
                "兽骨雷箭，落雷处采花", "Lightningbone Arrows from Fulgurbloom",
                "在威达姆地下墓地附近找古龙信徒的制作笔记【１】。雷电花长在落雷处，1 朵加 3 份细小兽骨可做 10 支。"
                "想从远处先射一箭，再加 1 根拨风羽毛做附箭羽款。",
                "Look near Wyndham Catacombs for Ancient Dragon Apostle’s Cookbook [1]. Gather Fulgurbloom "
                "where lightning strikes. Combine 1 with 3 Thin Beast Bones for 10 arrows. Add 1 Flight Pinion "
                "for a longer opening shot.",
                ("er:weapon:50210000", "er:weapon:50200000", "er:goods:9400", "er:goods:20652", "er:place:30070"),
            ),
            Chapter(
                "角弓配兽骨魔力箭", "Magicbone Arrows for the Horn Bow",
                "角弓适合配魔力箭。在学院讨论室附近找辉石工匠的制作笔记【５】，到利耶尼亚湖找辉石萤火虫。"
                "2 只加 3 份细小兽骨做 10 支，附箭羽款另加 1 根拨风羽毛。店售宿灵箭也能打魔力伤害。",
                "Pair a Horn Bow with magic arrows. Find Glintstone Craftsman’s Cookbook [5] near the Debate "
                "Parlor. Use 2 Glintstone Fireflies from Liurnia’s lake and 3 Thin Beast Bones for 10 arrows. "
                "Add 1 Flight Pinion for fletching. Shops also carry magic-damaging Dwelling Arrows.",
                (
                    "er:weapon:50270000", "er:weapon:50260000", "er:goods:9342", "er:goods:20812",
                    "er:weapon:41020000", "er:place:140001",
                ),
            ),
            Chapter(
                "黄金树弓配兽骨圣箭", "Haligbone Arrows for the Erdtree Bow",
                "在小黄金树教堂附近找传道士的制作笔记【４】。备 3 份细小兽骨和 2 株金轮草做 10 支，附箭羽款另加 1 根拨风羽毛。"
                "金轮草可在小黄金树附近采。想用黄金树弓打圣属性伤害，也可买黄金箭。",
                "Look near Minor Erdtree Church for Missionary’s Cookbook [4]. Combine 3 Thin Beast Bones "
                "with 2 Golden Sunflowers from around Minor Erdtrees for 10 arrows. Add 1 Flight Pinion for "
                "fletching. Shops also sell Golden Arrows for holy damage with the Erdtree Bow.",
                (
                    "er:weapon:50290000", "er:weapon:50280000", "er:goods:9364", "er:goods:20683",
                    "er:weapon:41030000", "er:place:630002",
                ),
            ),
            Chapter(
                "蛇弓配兽骨毒箭", "Poisonbone Arrows for the Serpent Bow",
                "蛇弓能给箭附毒。想专打中毒，在宁姆格福买流浪战士的制作笔记【３】，标价 500 卢恩。"
                "3 份细小兽骨和 1 朵毒花做 10 支，附箭羽款另加 1 根拨风羽毛。缺毒花时可找店售飞蛇毒箭。",
                "The Serpent Bow adds poison. For poison arrows, buy Nomadic Warrior’s Cookbook [3] in "
                "Limgrave for 500 runes. Use 3 Thin Beast Bones and 1 Poisonbloom for 10, plus 1 Flight "
                "Pinion for fletching. Look for Serpent Arrows in shops if you run out of flowers.",
                ("er:weapon:50160000", "er:weapon:50150000", "er:goods:9301", "er:goods:20650", "er:weapon:41040000"),
            ),
            Chapter(
                "连续射击备两批出血箭", "Packing Bloodbone Arrows for Barrage",
                "想用黑弓的连续射击累积出血，先拿流浪战士的制作笔记【６】。每 10 支用 3 份细小兽骨和 1 朵血蔷薇。"
                "若 20 支都要附箭羽，一共备 6 份细小兽骨、2 朵血蔷薇和 2 根拨风羽毛。",
                "Use Nomadic Warrior’s Cookbook [6] to stock the Black Bow for Barrage. Each batch of 10 "
                "takes 3 Thin Beast Bones and 1 Bloodrose. For 20 fletched arrows, pack 6 Thin Beast Bones, "
                "2 Bloodroses and 2 Flight Pinions.",
                (
                    "er:weapon:50310000", "er:weapon:50300000", "er:goods:9302", "er:goods:20723",
                    "er:weapon:41070000", "er:skill:401",
                ),
            ),
            Chapter(
                "兽骨结冰箭要 3 颗冰结晶木芽", "Coldbone Arrows Take Three Rimed Crystal Buds",
                "想累积冻伤，可在利耶尼亚找毕迪，留意标价 2500 卢恩的辉石工匠的制作笔记【７】。"
                "3 份细小兽骨和 3 颗冰结晶木芽做 10 支，附箭羽款另加 1 根拨风羽毛。通往城寨的道路一带有木芽线索。",
                "For frostbite, check Pidia’s stock in Liurnia for Glintstone Craftsman’s Cookbook [7] at "
                "2,500 runes. Use 3 Thin Beast Bones and 3 Rimed Crystal Buds for 10 arrows. Add 1 Flight "
                "Pinion for fletching. Look for buds near Road to the Manor.",
                (
                    "er:weapon:50330000", "er:weapon:50320000", "er:goods:9347", "er:goods:20751",
                    "er:npc:121700", "er:place:620023",
                ),
            ),
            Chapter(
                "兽骨催眠箭与店售托莉娜箭", "Sleepbone Arrows or St. Trina’s Arrows",
                "魔法学院雷亚卢卡利亚一带有售法力斯的制作笔记【２】，标价 3500 卢恩。3 份细小兽骨加 1 朵托莉娜睡莲做 10 支，"
                "附箭羽款另加 1 根拨风羽毛。想省下睡莲，现成的托莉娜箭每支 160 卢恩，商店限量出售。",
                "Look around the Academy of Raya Lucaria for Fevor’s Cookbook [2] at 3,500 runes. "
                "Use 3 Thin Beast Bones and 1 Trina’s Lily for 10 arrows, plus 1 Flight Pinion for fletching. "
                "To save your lilies, check for limited stocks of St. Trina’s Arrows at 160 runes apiece.",
                ("er:weapon:50180000", "er:weapon:50170000", "er:goods:9422", "er:goods:20651", "er:place:14000"),
            ),
            Chapter(
                "兽骨腐败箭，采蝶或买蝶", "Finding Aeonian Butterflies for Rotbone Arrows",
                "在盖利德留意流浪战士的制作笔记【１５】，标价 4000 卢恩。艾奥尼亚沼泽能找到艾奥尼亚蝶，店里也有限量出售。"
                "1 只配 3 份细小兽骨能做 10 支，附箭羽款另加 1 根拨风羽毛。",
                "Check shops in Caelid for Nomadic Warrior’s Cookbook [15] at 4,000 runes. Gather Aeonian "
                "Butterflies in the Swamp of Aeonia or buy a limited supply. Use 1 with 3 Thin Beast Bones "
                "for 10 arrows. Add 1 Flight Pinion for fletching.",
                (
                    "er:weapon:50350000", "er:weapon:50340000", "er:goods:9390", "er:goods:20801",
                    "er:place:64000", "er:place:64002",
                ),
            ),
            Chapter(
                "诱惑箭要瞄准想引敌过去的地方", "Placing a Decoy with Piquebone Arrows",
                "在青蓝海岸西边找守墓者的制作笔记【１】。3 份细小兽骨、2 份凝固融泥和 1 片人骨碎片做 10 支，附箭羽款另加 1 根拨风羽毛。"
                "落点的白影能引开还没交战的人形敌人，亚人在交战中也会受引诱。",
                "Look near Cerulean Coast West for Grave Keeper’s Cookbook [1]. Use 3 Thin Beast Bones, "
                "2 Congealed Putrescence and 1 Human Bone Shard for 10 arrows. Add 1 Flight Pinion for "
                "fletching. The decoy at impact lures human foes outside combat and demi-humans even in combat.",
                (
                    "er:weapon:50550000", "er:weapon:50540000", "er:goods:2009344", "er:goods:2020026",
                    "er:goods:15100", "er:place:683002",
                ),
            ),
            Chapter(
                "想看落点做虹彩石箭", "Marking an Impact with Color",
                "按流浪战士的制作笔记【７】，用 3 份细小兽骨和 3 块遗迹石做 10 支虹彩石箭，命中时会显色。"
                "天降遗迹残骸旁能捡到遗迹石，交出锻造石矿工的铃珠【４】也能向孪生老妪补购。",
                "Nomadic Warrior’s Cookbook [7] turns 3 Thin Beast Bones and 3 Ruin Fragments into 10 "
                "Rainbow Stone Arrows that show a color on impact. Gather fragments around fallen ruins or "
                "bring Smithing-Stone Miner’s Bell Bearing [4] to the Twin Maiden Husks to buy them.",
                ("er:weapon:50220000", "er:goods:9305", "er:goods:1760", "er:goods:8954"),
            ),
            Chapter(
                "想听落点做碎片生音箭", "Making Noise on Impact",
                "在湖之利耶尼亚可买流浪战士的制作笔记【１１】，标价 1500 卢恩。用 3 份细小兽骨和 2 块崩解结晶做 10 支碎片生音箭。"
                "缺崩解结晶时去结晶坑道找，或交出失色石矿工的铃珠【２】补购。",
                "Buy Nomadic Warrior’s Cookbook [11] in Liurnia for 1,500 runes. Combine 3 Thin Beast Bones "
                "and 2 Cracked Crystals for 10 Shattershard Arrows. Search crystal tunnels for the crystals "
                "or turn in Somberstone Miner’s Bell Bearing [2] to buy them.",
                ("er:weapon:50230000", "er:goods:9322", "er:goods:20780", "er:goods:8956", "er:place:62000"),
            ),
            Chapter(
                "换大弓，改做每批 5 支的兽骨大箭", "Switching to a Greatbow",
                "大弓、狮子大弓用大箭。湖之利耶尼亚有售流浪战士的制作笔记【１３】，标价 2000 卢恩。"
                "1 根粗大兽骨出 5 支，附箭羽款另加 1 根拨风羽毛。要做 10 支附箭羽款，备 2 根粗大兽骨和 2 根羽毛。也可直接买大箭。",
                "A Greatbow or Lion Greatbow takes great arrows. Buy Nomadic Warrior’s Cookbook [13] in "
                "Liurnia for 2,000 runes. One Hefty Beast Bone makes 5. For 10 fletched great arrows, use "
                "2 Hefty Beast Bones and 2 Flight Pinions. Ready-made Great Arrows are also sold in shops.",
                (
                    "er:weapon:51060000", "er:weapon:51050000", "er:goods:9308", "er:goods:15341",
                    "er:weapon:42040000", "er:weapon:42000000",
                ),
            ),
        ),
    ),
    Collection(
        "crossbow-bolts", "弩箭制作与连弩备弹", "Crafting Bolts for Repeating Crossbows",
        "滑轮弩一扣就连发，连射弩靠战技，多击发弩一齐散射。做 30 支普通兽骨弩箭要 6 份细小兽骨，换成诱惑弩箭，这些骨头只够做 15 支，还要另备融泥和人骨碎片。",
        "A Pulley Crossbow fires a burst, a Repeating Crossbow uses a skill and a Spread Crossbow fires "
        "a volley. Six Thin Beast Bones supply 30 Bone Bolts or, with decoy ingredients, 15 Piquebone Bolts.",
        (
            Chapter(
                "轻弩和连弩都能用的兽骨弩箭", "Bone Bolts for Light and Repeating Crossbows",
                "在宁姆格福找咖列买工具皮袋和流浪战士的制作笔记【１】，笔记标价 500 卢恩。脱离战斗后用 2 份细小兽骨做 10 支，"
                "不用羽毛。轻弩、重弩、滑轮弩都能装，弩炮另用大号弹药。",
                "Check Kalé’s stock in Limgrave for a Crafting Kit and Nomadic Warrior’s Cookbook [1]. "
                "The book costs 500 runes. Outside combat, turn 2 Thin Beast Bones into 10 bolts without "
                "feathers. Light, Heavy and Pulley Crossbows all take these. Ballistae use larger ammunition.",
                (
                    "er:weapon:52090000", "er:goods:9300", "er:goods:15340", "er:goods:8500",
                    "er:goods:9113", "er:npc:180000", "er:weapon:43020000", "er:weapon:43030000",
                ),
            ),
            Chapter(
                "滑轮弩一扣连发，出发前备几批", "Stocking a Pulley Crossbow",
                "在格密尔火山的匠人的破屋一带找滑轮弩。扣一次就会接连发射，消耗得快。先备 3 批普通兽骨弩箭，"
                "6 份细小兽骨能做 30 支。若把最后一批换成毒弩箭，再备 1 朵毒花和流浪战士的制作笔记【３】。",
                "Look near Craftsman’s Shack on Mt. Gelmir for the Pulley Crossbow. Each trigger pull fires "
                "a burst. Pack 6 Thin Beast Bones for 3 batches of 10. To make the last 10 poisonous, add "
                "1 Poisonbloom and bring Nomadic Warrior’s Cookbook [3].",
                ("er:weapon:43050000", "er:place:631006", "er:place:63001"),
            ),
            Chapter(
                "连射弩要先摆架式，多击发弩同时散射", "Repeating Fire or a Spread of Bolts",
                "幽影之地的连射弩可在穆斯大道（南方）一带找。发动「连射弩的射击」摆出架式，再转动手把连续射击。"
                "想同时向前方散射，去「城的前方」一带找多击发弩。两把都装弩箭。",
                "Near Moorth Highway, South, look for the Repeating Crossbow. Activate Repeating Fire, "
                "take the stance and turn the crank for a stream of bolts. For a simultaneous spread, "
                "look around Castle Front for the Spread Crossbow. Both take crossbow bolts.",
                (
                    "er:weapon:43500000", "er:skill:5340", "er:place:690008",
                    "er:weapon:43510000", "er:place:681003",
                ),
            ),
            Chapter(
                "补 30 支弩箭要花多少卢恩", "Pricing a Restock of 30 Bolts",
                "普通「弩箭」每支 40 卢恩，买 30 支花 1200。把兽骨贩子的铃珠交给孪生老妪后，细小兽骨每份 150，"
                "买 6 份花 900，够做 30 支兽骨弩箭。这里只算补货，工具皮袋和笔记另计。",
                "A regular Bolt costs 40 runes, or 1,200 for 30. Give the Bone Peddler’s Bell Bearing to "
                "the Twin Maiden Husks. At 150 runes each, 6 Thin Beast Bones cost 900 and yield 30 Bone "
                "Bolts. These restocking costs exclude the kit and cookbook.",
                ("er:goods:8945", "er:npc:160000", "er:place:11100"),
            ),
            Chapter(
                "兽骨毒弩箭，10 支用 1 朵毒花", "Poisonbone Bolts with One Poisonbloom",
                "在宁姆格福可花 500 卢恩买流浪战士的制作笔记【３】。到有毒的土地找毒花，1 朵加 2 份细小兽骨做 10 支。"
                "若打算给滑轮弩备 30 支，留好 3 朵毒花和 6 份细小兽骨。",
                "Buy Nomadic Warrior’s Cookbook [3] in Limgrave for 500 runes. Find Poisonbloom on poisoned "
                "ground. Use 1 with 2 Thin Beast Bones for 10 bolts. For 30 poison bolts on a Pulley "
                "Crossbow, set aside 3 flowers and 6 Thin Beast Bones.",
                ("er:weapon:52140000", "er:goods:9301", "er:goods:20650", "er:place:61000"),
            ),
            Chapter(
                "兽骨出血弩箭与倒刺弩箭", "Bloodbone Bolts or Burred Bolts",
                "要累积出血，按流浪战士的制作笔记【６】，用 2 份细小兽骨和 1 朵血蔷薇做 10 支。"
                "没带血蔷薇时，店售倒刺弩箭也能打出血，每支标价 200 卢恩。",
                "For bleed, combine 2 Thin Beast Bones and 1 Bloodrose with Nomadic Warrior’s Cookbook [6] "
                "for 10 Bloodbone Bolts. If you run out of flowers, check shops for Burred Bolts at 200 runes each.",
                ("er:weapon:52150000", "er:goods:9302", "er:goods:20723"),
            ),
            Chapter(
                "兽骨催眠弩箭，先数睡莲", "Counting Lilies for Sleepbone Bolts",
                "魔法学院雷亚卢卡利亚一带有售法力斯的制作笔记【２】，标价 3500 卢恩。"
                "1 朵托莉娜睡莲加 2 份细小兽骨能做 10 支。睡莲有店售记录，每朵 1000 卢恩，数量有限。",
                "Look around the Academy of Raya Lucaria for Fevor’s Cookbook [2] at 3,500 runes. "
                "Use 1 Trina’s Lily and 2 Thin Beast Bones for 10 Sleepbone Bolts. Shops have limited "
                "supplies of the lily at 1,000 runes each.",
                ("er:weapon:52180000", "er:goods:9422", "er:goods:20651", "er:place:14000"),
            ),
            Chapter(
                "兽骨腐败弩箭，缺蝶去沼泽找", "Rotbone Bolts from Aeonian Butterflies",
                "在盖利德可花 4000 卢恩买流浪战士的制作笔记【１５】。用 2 份细小兽骨和 1 只艾奥尼亚蝶做 10 支。"
                "蝶可在艾奥尼亚沼泽找，也有商人限量出售，每只 1500 卢恩。想从远处射击可用克雷普的黑键。",
                "Look in Caelid for Nomadic Warrior’s Cookbook [15] at 4,000 runes. Combine 2 Thin Beast "
                "Bones and 1 Aeonian Butterfly for 10 bolts. Search the Swamp of Aeonia or buy a limited "
                "supply of butterflies at 1,500 runes each. Crepus’s Black-Key Crossbow offers long range.",
                (
                    "er:weapon:52170000", "er:goods:9390", "er:goods:20801", "er:place:64000",
                    "er:place:64002", "er:weapon:43110000",
                ),
            ),
            Chapter(
                "兽骨结冰弩箭，20 支用 6 颗木芽", "Coldbone Bolts for Frostbite",
                "在利耶尼亚找毕迪，留意标价 2500 卢恩的辉石工匠的制作笔记【７】。"
                "每 10 支用 2 份细小兽骨和 3 颗冰结晶木芽。做 20 支就备 4 份骨头和 6 颗木芽，命中有魔力伤害并累积冻伤。",
                "Check Pidia’s shop in Liurnia for Glintstone Craftsman’s Cookbook [7] at 2,500 runes. "
                "Use 2 Thin Beast Bones and 3 Rimed Crystal Buds for 10, or 4 bones and 6 buds for 20. "
                "Coldbone Bolts deal magic damage and build frostbite.",
                ("er:weapon:52160000", "er:goods:9347", "er:goods:20751", "er:npc:121700"),
            ),
            Chapter(
                "圆月弩配兽骨魔力弩箭", "Magicbone Bolts for the Full Moon Crossbow",
                "在杜鹃教堂附近找圆月弩，讨论室附近找辉石工匠的制作笔记【５】。圆月弩适合配魔力弩箭，"
                "2 只辉石萤火虫和 2 份细小兽骨做 10 支。想买现成的魔力弹药，可找每支 120 卢恩的流星弩箭。",
                "Look near the Church of the Cuckoo for the Full Moon Crossbow and the Debate Parlor for "
                "Glintstone Craftsman’s Cookbook [5]. Pair it with magic bolts. Use 2 Glintstone Fireflies and "
                "2 Thin Beast Bones for 10, or look for Meteor Bolts at 120 runes each.",
                (
                    "er:weapon:52120000", "er:goods:9342", "er:goods:20812",
                    "er:weapon:43060000", "er:place:140002", "er:place:140001",
                ),
            ),
            Chapter(
                "兽骨火弩箭、猛火弩箭与爆炸弩箭", "Crafted Fire Bolts and Explosive Alternatives",
                "武器工匠的制作笔记【２】在宁姆格福标价 600 卢恩。用 2 份细小兽骨和 1 只火星蝶做 10 支兽骨火弩箭。"
                "想直接买火属性弹药，猛火弩箭每支 120 卢恩，能在命中时炸开的爆炸弩箭每支 160。",
                "Armorer’s Cookbook [2] costs 600 runes in Limgrave. Use 2 Thin Beast Bones and 1 Smoldering "
                "Butterfly for 10 Firebone Bolts. For ready-made fire damage, check shops for Flaming Bolts "
                "at 120 runes each or Explosive Bolts at 160 for a blast on impact.",
                ("er:weapon:52100000", "er:goods:9321", "er:goods:20802"),
            ),
            Chapter(
                "兽骨雷弩箭与雷电弩箭", "Lightningbone Bolts and Lightning Bolts",
                "威达姆地下墓地附近有古龙信徒的制作笔记【１】。在落雷处采 1 朵雷电花，配 2 份细小兽骨做 10 支。"
                "买现成的雷电弩箭每支 160 卢恩，名称多一个「大」字的雷电大弩箭给弩炮用。",
                "Look near Wyndham Catacombs for Ancient Dragon Apostle’s Cookbook [1]. Gather 1 Fulgurbloom "
                "where lightning strikes and add 2 Thin Beast Bones for 10. Shops sell Lightning Bolts at "
                "160 runes each. Lightning Greatbolts belong in a ballista.",
                ("er:weapon:52110000", "er:goods:9400", "er:goods:20652", "er:place:30070"),
            ),
            Chapter(
                "兽骨圣弩箭与黄金弩箭", "Haligbone Bolts and Golden Bolts",
                "在小黄金树教堂附近找传道士的制作笔记【４】。2 份细小兽骨加 2 株金轮草做 10 支。"
                "金轮草可在小黄金树附近采，店里也有限量供应。想直接买圣属性成品，可留意每支 120 卢恩的黄金弩箭。",
                "Look near Minor Erdtree Church for Missionary’s Cookbook [4]. Combine 2 Thin Beast Bones "
                "and 2 Golden Sunflowers for 10 bolts. Gather flowers near Minor Erdtrees or buy a limited "
                "supply. Another shop option for holy damage is the Golden Bolt at 120 runes each.",
                ("er:weapon:52130000", "er:goods:9364", "er:goods:20683", "er:place:630002"),
            ),
            Chapter(
                "诱惑弩箭每批只有 5 支", "Piquebone Bolts Come in Fives",
                "到青蓝海岸西边找守墓者的制作笔记【１】。2 份细小兽骨、2 份凝固融泥和 1 片人骨碎片做 5 支。"
                "要备 10 支就翻倍，准备 4 份骨头、4 份融泥和 2 片人骨碎片。",
                "Find Grave Keeper’s Cookbook [1] near Cerulean Coast West. Use 2 Thin Beast Bones, "
                "2 Congealed Putrescence and 1 Human Bone Shard for 5 bolts. For 10, bring 4 bones, "
                "4 Congealed Putrescence and 2 shards.",
                ("er:weapon:52520000", "er:goods:2009344", "er:goods:2020026", "er:goods:15100", "er:place:683002"),
            ),
            Chapter(
                "找融泥和人骨碎片，朝空地放诱饵", "Gathering Decoy Materials and Placing the Lure",
                "石棺大洞和大洞中段附近有凝固融泥，打倒死诞者有机会取得人骨碎片。"
                "把诱惑弩箭射到希望敌人靠近的地方。白影能吸引尚未交战的人形敌人，亚人开战后也会受引诱。",
                "Look near Stone Coffin Fissure and Fissure Waypoint for Congealed Putrescence. Those Who "
                "Live in Death can drop Human Bone Shards. Aim where you want the decoy. It attracts human "
                "foes outside combat and demi-humans even during a fight.",
                ("er:place:22000", "er:place:220003"),
            ),
            Chapter(
                "携带型弩炮和壶大炮用兽骨弩炮箭", "Ballista Bolts for the Hand Ballista and Jar Cannon",
                "到湖之利耶尼亚买流浪战士的制作笔记【１３】，标价 2000 卢恩。1 根粗大兽骨做 5 支兽骨弩炮箭，"
                "无需羽毛。兽骨贩子的铃珠也能补粗大兽骨。商店里的成品「弩炮箭」每支 300 卢恩。",
                "Buy Nomadic Warrior’s Cookbook [13] in Liurnia for 2,000 runes. One Hefty Beast Bone "
                "makes 5 Bone Ballista Bolts without feathers. The Bone Peddler’s Bell Bearing also supplies "
                "hefty bones. Ready-made Ballista Bolts cost 300 runes each.",
                (
                    "er:weapon:53030000", "er:goods:9308", "er:goods:15341",
                    "er:weapon:44000000", "er:weapon:44010000", "er:place:62000",
                ),
            ),
            Chapter(
                "拉巴斯大炮的魔力大弩箭", "Magic Greatbolts for Rabbath’s Cannon",
                "拉巴斯大炮能让射出的大弩箭追踪目标。把魔法技师的铃珠交给孪生老妪，可补购拉巴斯大弩箭，"
                "每支 800 卢恩，能炸出魔力伤害。给连射弩补货时要选普通尺寸的弩箭。",
                "Rabbath’s Cannon makes greatbolts home in on targets. Give the Spellmachinist’s Bell "
                "Bearing to the Twin Maiden Husks for Rabbath’s Greatbolts at 800 runes each. They explode "
                "for magic damage. For a Repeating Crossbow, buy standard-sized bolts.",
                ("er:weapon:44500000", "er:goods:2008908"),
            ),
        ),
    ),
)
