"""Giantsflame incantations and the cost of casting thorn sorceries."""

from .topic_collection_model import Chapter, Collection


_SMITHING_STONES = (
    "er:goods:10100", "er:goods:10101", "er:goods:10102", "er:goods:10103", "er:goods:10104", "er:goods:10105",
    "er:goods:10106", "er:goods:10107", "er:goods:10140",
)

_SOMBER_STONES = (
    "er:goods:10160", "er:goods:10161", "er:goods:10162", "er:goods:10163", "er:goods:10164", "er:goods:10165",
    "er:goods:10166", "er:goods:10167", "er:goods:10200", "er:goods:10168",
)


FIRE_THORNS: tuple[Collection, ...] = (
    Collection(
        "giantsflame-incantations", "巨人火焰与火焰祷告", "Giantsflame and Fire Incantations",
        "贴身用燃火，隔开几步改投火球。学完巨人祷告书里的两招，一格记忆能带成片的小火球，两格能换成一颗大火球。遇到包围，还可以用火焰巨人的追忆换来身边的火柱。",
        "Use Catch Flame up close and sling fireballs from farther back. The Giant's Prayerbook offers a "
        "spread of fireballs for one slot or a single large one for two. Trade the Fire Giant's remembrance "
        "for pillars of flame when enemies close in around you.",
        (
            Chapter(
                "先备圣印记，在赐福记忆祷告", "Equip a Seal and Memorize an Incantation",
                "预言家开局有指头圣印记和燃火，信仰 16。密使也带这枚印记，信仰 14。其他出身可以到圆桌厅堂花 800 卢恩向孪生老妪买印记，需力气 4、信仰 10。到赐福记忆祷告后，用拿印记的那只手施放。",
                "Prophets start with a Finger Seal, Catch Flame and 16 Faith. Confessors have the same "
                "seal and 14 Faith. The Twin Maiden Husks at Roundtable Hold sell it for 800 runes. It "
                "needs 4 Strength and 10 Faith. Memorize the spell at a site of grace and cast with the seal.",
                (
                    "er:class:3005", "er:class:3006", "er:weapon:34000000", "er:place:11100",
                    "er:npc:160000", "er:goods:9101",
                ),
            ),
            Chapter(
                "燃火接在动作后，投火打远处", "Catch Flame or Flame Sling",
                "圣职人员柯林卖燃火和投火，分别要 600 和 800 卢恩。两招各占一格。燃火只需信仰 8，能接在其他动作后，花 10 点专注值、17 点精力。投火需信仰 10，花 11 点专注值、22 点精力。蓄力后火球更强，精力消耗升到 29。",
                "Brother Corhyn sells Catch Flame for 600 runes and Flame Sling for 800. Each takes one "
                "slot. Catch Flame follows other actions at 8 Faith, 10 FP and 17 stamina. Flame Sling "
                "needs 10 Faith, 11 FP and 22 stamina. Charging strengthens the fireball and takes 29 stamina.",
                ("er:goods:6000", "er:goods:6010", "er:npc:135100"),
            ),
            Chapter(
                "找火焰习武修士祷告书学两招", "Two Spells from the Fire Monks' Prayerbook",
                "在湖之利耶尼亚的眠狼的破屋一带找火焰习武修士祷告书。把书交给柯林，或带到结缘教堂交给「结缘牧师」米利耶。学「火焰啊！」要 6000 卢恩，学「火焰啊，喷发吧」要 5500 卢恩，各占一格。",
                "Look for the Fire Monks' Prayerbook near the Slumbering Wolf's Shack in Liurnia. Give it "
                "to Corhyn or to Miriel, Pastor of Vows, at the Church of Vows. O, Flame! costs 6,000 runes "
                "to learn and Surge, O Flame! costs 5,500. Each takes one slot.",
                ("er:goods:8855", "er:place:62000", "er:place:620030", "er:place:620039", "er:npc:133000"),
            ),
            Chapter(
                "近身蓄力还是朝前持续喷火", "A Charged Burst or a Stream of Fire",
                "信仰 16 时可用「火焰啊！」从手中放火，花 16 点专注值、24 点精力。蓄力能增强威力，精力消耗升到 31。信仰 9 就能用「火焰啊，喷发吧」向前喷火，起手花 1 点专注值、2 点精力，按住还会继续消耗。",
                "At 16 Faith, O, Flame! releases a burst from your hand for 16 FP and 24 stamina. Charging "
                "makes it stronger and uses 31 stamina. Surge, O Flame! needs 9 Faith and starts at 1 FP "
                "and 2 stamina. Holding the stream drains more.",
                ("er:goods:6001", "er:goods:6220"),
            ),
            Chapter(
                "让火焰向前卷过去", "Send a Spiral of Fire Ahead",
                "在盖利德的奇列姆废墟一带找「火焰啊，缠绕吧」。它占一格，信仰 13 时花 19 点专注值、26 点精力，向前放出持续燃烧的火焰。前方有几名敌人时可以蓄力，扩大范围并增强威力，精力消耗为 34。",
                "Look around Caelem Ruins in Caelid for Whirl, O Flame! This one-slot spell sends fire "
                "forward for 19 FP and 26 stamina at 13 Faith. Charge it for more power and wider coverage "
                "against a group ahead, at a cost of 34 stamina.",
                ("er:goods:6030", "er:place:64000", "er:place:640005"),
            ),
            Chapter(
                "巨人祷告书先学哪一道", "Picking a Spell from the Giant's Prayerbook",
                "拾取巨人祷告书后，也能交给柯林或米利耶。信仰 28、只剩一格时，花 10000 卢恩学「火焰啊，倾注吧」。能留两格、信仰到了 30，可花 13000 卢恩学「感受巨人火焰吧」。想把两道都记下就要留三格，空格不够可找记忆石或戴诺克史黛拉之月。",
                "Give the Giant's Prayerbook to Corhyn or Miriel. At 28 Faith with one slot free, learn "
                "Flame, Fall Upon Them for 10,000 runes. With 30 Faith and two slots, Giantsflame Take "
                "Thee costs 13,000 runes. Both need three slots in total. A Memory Stone or the Moon of "
                "Nokstella can give you more room.",
                ("er:goods:8856", "er:goods:10030", "er:accessory:1140"),
            ),
            Chapter(
                "一格投出多颗火球，两格掷出一颗大火球", "A Volley or a Single Giant Fireball",
                "「火焰啊，倾注吧」向前撒出多颗火球，消耗 16 点专注值，直接施放花 10 点精力，蓄力花 13 点。「感受巨人火焰吧」集中掷出一颗大火球，消耗 30 点专注值，精力分别为 34 和 44。两招都能蓄力增伤。",
                "Flame, Fall Upon Them throws several fireballs for 16 FP and 10 stamina, or 13 stamina "
                "when charged. Giantsflame Take Thee throws a single huge fireball for 30 FP and 34 "
                "stamina, rising to 44 stamina when charged. Charging either increases damage.",
                ("er:goods:6020", "er:goods:6100"),
            ),
            Chapter(
                "恶神火焰会缓慢追敌", "Flame of the Fell God Follows Its Target",
                "在湖之利耶尼亚击败「盗火」亚当可得恶神火焰。信仰 41、两格记忆，施放要 34 点专注值和 42 点精力。火球缓慢追向目标，爆炸后还会点燃周围地面。想等火球逼近再接下一招，先给自己留下翻滚的精力。",
                "Defeat Adan, Thief of Fire, in Liurnia for Flame of the Fell God. It takes 41 Faith, two "
                "slots, 34 FP and 42 stamina. The orb slowly follows its target, then explodes and sets the "
                "ground alight. Keep some stamina for a dodge while it approaches.",
                ("er:goods:6110", "er:npc:135600"),
            ),
            Chapter(
                "巨人圣印记要多少信仰", "When You Can Use the Giant's Seal",
                "到巨人山顶的巨人战争的英雄墓地找巨人圣印记。它要力气 4、信仰 14，能强化巨人火焰祷告。密使起初的信仰就够拿印记，但要掷巨人火球仍要满足祷告的要求。差一点信仰时，可去利耶尼亚大道北方一带找双指的传说。",
                "Find the Giant's Seal in the Giant-Conquering Hero's Grave in the Mountaintops. It boosts "
                "Giantsflame incantations and needs 4 Strength and 14 Faith. A Confessor meets the seal's "
                "requirements at the start. The fireballs still need more Faith. Look near Liurnia Highway "
                "North for the Two Fingers Heirloom if you are just short.",
                (
                    "er:weapon:34020000", "er:place:65000", "er:place:30170", "er:accessory:1090",
                    "er:place:620036",
                ),
            ),
            Chapter(
                "用火焰巨人的追忆换火柱", "Trade the Fire Giant's Remembrance for Pillars of Flame",
                "击败火焰巨人后，拿一份火焰巨人的追忆找「解指」恩雅换「火焰啊，吞噬一切！」。信仰 27 时留一格，在自己四周升起火柱。直接放用 26 点专注值、36 点精力。蓄力能增加火柱数量，消耗也变成 30 点专注值、47 点精力。",
                "Defeat the Fire Giant and trade one remembrance to Finger Reader Enia for Burn, O Flame! "
                "It takes 27 Faith and one slot. Pillars rise around you for 26 FP and 36 stamina. Charging "
                "adds more pillars and takes 30 FP and 47 stamina.",
                ("er:npc:904760000", "er:goods:2961", "er:npc:110200", "er:goods:6120"),
            ),
            Chapter(
                "想用鞭子横扫，追忆也能换巨人红发鞭", "The Other Trade Is the Giant's Red Braid",
                "同一份追忆也可以加 10000 卢恩换巨人红发鞭。用鞭要力气 18、灵巧 12、信仰 21。自带战技火焰舞花 25 点专注值，能接连横扫。走这条路可以省下记忆空格，手里要换成鞭子。",
                "One remembrance and 10,000 runes buy the Giant's Red Braid instead. Wield it at 18 Strength, "
                "12 Dexterity and 21 Faith. Its Flame Dance skill costs 25 FP for a series of wide sweeps. "
                "Use the whip to keep a memory slot free.",
                ("er:weapon:20060000", "er:skill:1045"),
            ),
            Chapter(
                "尊容烛台用战技接连喷火", "Repeat Surge of Faith with the Cranial Vessel Candlestand",
                "巨人战争的英雄墓地还有尊容烛台。力气 26、灵巧 8、信仰 22 时可以挥动它。自带的信仰喷发起手要 15 点专注值，想再喷一次可追加输入，再留 15 点。想减少战技的专注值消耗，可以戴卡利亚徽章。",
                "The Giant-Conquering Hero's Grave also holds the Cranial Vessel Candlestand. It needs 26 "
                "Strength, 8 Dexterity and 22 Faith. Surge of Faith takes 15 FP to start. Press again and "
                "allow another 15 FP for the follow-up. The Carian Filigreed Crest cuts skill costs.",
                ("er:weapon:12170000", "er:skill:1000", "er:accessory:6020"),
            ),
            Chapter(
                "火焰重罪会让自己持续燃烧", "Fire's Deadly Sin Leaves You Burning",
                "拾取的火焰重罪占一格，信仰 19 时花 26 点专注值、28 点精力，点燃自身和周围。蓄力会增强威力，精力消耗升到 36。火还会留在身上，靠近的人物也会受波及。想站远处出手时，换回投火。",
                "Fire's Deadly Sin takes one slot, 19 Faith, 26 FP and 28 stamina. Charging raises the "
                "power and costs 36 stamina. You and the area around you ignite. The flames linger on your "
                "body and threaten anyone who comes close. Use Flame Sling to keep your distance.",
                ("er:goods:7900",),
            ),
            Chapter(
                "加火攻和防火分别用哪一道", "Boost Your Attacks or Guard Against Fire",
                "「火焰啊，赐予我力量！」提高自身物理和火属性攻击力，需信仰 15、专注值 28、精力 16。想抵挡敌人的火攻，可在巨人战争的英雄墓地找「火焰的庇佑啊」，需信仰 24、专注值 30、精力 20。两道各占一格。",
                "Flame, Grant Me Strength boosts your physical and fire attack power for 28 FP and 16 "
                "stamina at 15 Faith. Find Flame, Protect Me in the Giant-Conquering Hero's Grave for fire "
                "defense at 24 Faith, 30 FP and 20 stamina. Each takes one slot.",
                ("er:goods:6050", "er:goods:6060"),
            ),
            Chapter(
                "信仰还低时怎么防火", "Fire Defense at Lower Faith",
                "信仰 10 时可花 3000 卢恩向柯林学火防护。它占一格，花 20 点专注值和 13 点精力，提高自身的火属性减伤率。如果想把空格留给火球，去宁姆格福的近林洞窟挑战首领，取火龙徽护符。",
                "Corhyn sells Flame Fortification for 3,000 runes. It takes one slot, 10 Faith, 20 FP "
                "and 13 stamina to raise fire damage negation. For a free spell slot, challenge the boss "
                "at Groveside Cave in Limgrave for the Flamedrake Talisman.",
                ("er:goods:6450", "er:accessory:4020", "er:place:61000", "er:place:31030"),
            ),
            Chapter(
                "火焰的疗愈啊能解毒和猩红腐败", "Clear Poison and Scarlet Rot",
                "在利耶尼亚的东边台地附近找「火焰的疗愈啊」。它要信仰 12、记忆一格，施放花 14 点专注值和 10 点精力。中毒或猩红腐败的量表还在涨时能减轻累积，已经发作也能治愈。血量偏低时另外备好红露滴圣杯瓶。",
                "Look near the Eastern Tableland in Liurnia for Flame, Cleanse Me. It takes one slot, "
                "12 Faith, 14 FP and 10 stamina. It reduces poison and scarlet rot buildup and cures "
                "either condition after it takes hold. Keep a Crimson Flask for lost HP.",
                ("er:goods:6040", "er:place:620049", "er:goods:1001"),
            ),
            Chapter(
                "蓄力火球与快速施放怎么选护符", "Talismans for Charged Casts or Speed",
                "常蓄力掷火球，可以戴葛孚雷的肖像增强蓄力祷告。更在意能否赶在敌人贴身前出手，可在魔法学院雷亚卢卡利亚的讨论室一带找拉达冈的肖像，缩短咏唱时间。",
                "Godfrey Icon strengthens charged incantations. If an enemy tends to reach you before you "
                "can cast, look around the Debate Parlor at Raya Lucaria Academy for Radagon Icon to "
                "shorten casting time.",
                ("er:accessory:3090", "er:accessory:3070", "er:place:14000", "er:place:140001"),
            ),
            Chapter(
                "加强攻击祷告还是加强火攻", "Incantation Power or Fire Attack Power",
                "在瑟利亚结晶坑道一带找信徒的立誓布，或选群聚信徒的立誓布，提升攻击祷告的威力。也会换鞭子或烛台打火伤时，可改用火对蝎提高火攻。它会降低减伤率，打算贴身接招时要考虑这个代价。",
                "Look around Sellia Crystal Tunnel for the Faithful's Canvas Talisman, or choose the "
                "Flock's Canvas Talisman to strengthen offensive incantations. The Fire Scorpion Charm "
                "boosts fire attack power even when you switch to a fiery weapon, at the cost of lower "
                "damage negation in close combat.",
                ("er:accessory:3040", "er:accessory:3050", "er:place:32080", "er:accessory:2020"),
            ),
            Chapter(
                "灵药补信仰还是火攻", "Faith or Fire Power in the Flask",
                "在赐福调配灵药圣杯瓶。还差信仰才用得上祷告，可去啜泣半岛的巡礼教堂一带找信仰瘤结晶露滴。已经够用，想暂时提高火攻，可在盖利德挑战腐败化身，拿带火破露滴。",
                "Mix the Flask of Wondrous Physick at a site of grace. For temporary Faith, look near the "
                "Church of Pilgrimage on the Weeping Peninsula for the Faith-knot Crystal Tear. For fire "
                "attack power, defeat a Putrid Avatar in Caelid for the Flame-Shrouding Cracked Tear.",
                (
                    "er:goods:250", "er:goods:9115", "er:goods:11024", "er:place:61002", "er:place:611012",
                    "er:goods:11028",
                ),
            ),
            Chapter(
                "连续喷火，给专注值和精力都留余量", "Sustain Fire Without Running Out of Stamina",
                "祷告粪金龟能省专注值，代价是挨打更疼。蓝露滴圣杯瓶能补回专注值，想增加每口的恢复量，可在利耶尼亚的书斋入口一带找蓝种子护符。精力来不及回，试试绿龟护符或在灵药里调入涌绿结晶露滴。",
                "The Incantation Scarab cuts FP costs but increases damage taken. Use a Cerulean Flask to "
                "recover FP and look near Study Hall Entrance in Liurnia for the Cerulean Seed Talisman "
                "to restore more per sip. For faster stamina recovery try the Green Turtle Talisman or "
                "Greenburst Crystal Tear.",
                (
                    "er:protector:1901000", "er:goods:1051", "er:accessory:5010", "er:place:341100",
                    "er:accessory:1150", "er:goods:11010",
                ),
            ),
            Chapter(
                "没有记忆空格时制作巨人火火焰壶", "Craft a Giantsflame Fire Pot to Save a Slot",
                "向「流浪商人」咖列买工具皮袋。找到武器工匠的制作笔记【７】后，备一个空的仪式壶和两朵火焰花，就能做一份巨人火火焰壶。投壶也要花 10 点专注值，威力受信仰影响。",
                "Buy a Crafting Kit from Merchant Kalé. With Armorer's Cookbook [7], an empty Ritual Pot "
                "and two Fire Blossoms, craft one Giantsflame Fire Pot. Throwing it costs 10 FP and its "
                "power scales with Faith.",
                (
                    "er:goods:302", "er:goods:9325", "er:goods:9501", "er:goods:20682", "er:goods:8500",
                    "er:npc:180000", "er:goods:9113",
                ),
            ),
            Chapter(
                "请火焰习武修士一起作战", "Call a Fire Monk into Battle",
                "巨人山顶地下墓地的宝箱里有火焰习武修士的骨灰。修士耐火，也会用火焰祷告。准备召魂铃和 85 点专注值，在画面左侧出现碑文图案时召唤。联机时无法召唤灵魂，同一时间只能用一种骨灰。",
                "A chest in Giants' Mountaintop Catacombs holds the Fire Monk Ashes. The monk resists fire "
                "and casts fire incantations. Bring a Spirit Calling Bell and 85 FP. Summon when the "
                "monument icon appears on the left. Only one spirit group can be active, and multiplayer "
                "disables spirit summoning.",
                ("er:goods:227000", "er:place:30180", "er:goods:8158", "er:goods:9111"),
            ),
            Chapter(
                "两枚圣印记用普通锻造石", "Regular Stones for Both Seals",
                "指头圣印记和巨人圣印记都能升到 +25。锻造石【１】至【８】每个编号负责三级，到 +24 后再用古龙岩锻造石。升级印记后仍要单独满足祷告的信仰要求。",
                "The Finger Seal and Giant's Seal both reach +25. Each Smithing Stone grade from [1] to "
                "[8] covers three levels. Use an Ancient Dragon Smithing Stone after +24. You still need "
                "enough Faith for each spell.",
                _SMITHING_STONES,
            ),
            Chapter(
                "巨人红发鞭和尊容烛台另备失色锻造石", "Somber Stones for the Braid and Candlestand",
                "巨人红发鞭和尊容烛台从 +1 到 +9 各用对应编号的失色锻造石。要升到 +10，用古龙岩失色锻造石。一起练印记和兵器时，两种石头分开备。",
                "The Giant's Red Braid and Cranial Vessel Candlestand take the matching Somber Smithing "
                "Stone for each level from +1 to +9. A Somber Ancient Dragon Smithing Stone finishes "
                "either weapon at +10. Keep the regular stones for your seal.",
                _SOMBER_STONES,
            ),
        ),
    ),
    Collection(
        "thorn-sorceries", "荆棘魔法与施法代价", "Thorn Sorceries and Casting Costs",
        "敌人逼近就用罪恶荆棘扫向四周，隔着一段距离用责罚荆棘从脚边追打。到了幽影之地，还能用翻滚撞人或从地面连续出刺。四招都看信仰，用法杖施展，也都会伤到自己。",
        "Use Briars of Sin against enemies closing in and Briars of Punishment to strike from below at "
        "range. In the Realm of Shadow you can roll into enemies or send thorns through the ground. All "
        "four sorceries require Faith, use a staff and wound the caster.",
        (
            Chapter(
                "先看信仰，再挑能拿的法杖", "Check Faith and Equip a Staff",
                "预言家起初有力气 11、信仰 16，已经够拿力气 8、信仰 12 的罪人杖，离施展这四道魔法还差些信仰。罪人杖由敌人掉落，以信仰提高魔法威力，还能强化荆棘魔法。在赐福记忆好魔法，换到持杖的手施放。",
                "A Prophet starts with 11 Strength and 16 Faith. That clears the Staff of the Guilty's "
                "8 Strength and 12 Faith requirements, though the spells need more Faith. The staff drops "
                "from enemies, scales sorceries with Faith and boosts thorn magic. Memorize a spell at a "
                "site of grace and cast with the staff.",
                ("er:class:3005", "er:weapon:33260000", "er:goods:9101"),
            ),
            Chapter(
                "责罚荆棘从敌人脚边出手", "Strike Underfoot with Briars of Punishment",
                "拾取责罚荆棘后，信仰 21 就能施放。这招占一格，花 9 点专注值、22 点精力。施法时会伤到自己，荆棘沿地面钻到敌人脚边。能接着施放，连续追打时也要看自己的血量和精力。",
                "Briars of Punishment is a pickup and the first of the two base-game spells you can use "
                "at 21 Faith. It takes one slot, 9 FP and 22 stamina. It wounds you and sends thorns "
                "along the ground to your target's feet. Watch HP and stamina on repeat casts.",
                ("er:goods:4910",),
            ),
            Chapter(
                "罪恶荆棘在身边最多连放三次", "Up to Three Casts of Briars of Sin",
                "到湖之利耶尼亚的画家的破屋一带找掉落罪恶荆棘的敌人。信仰 24 时用一格记忆，花 6 点专注值、26 点精力，在自己四周展开荆棘。这招比责罚荆棘省专注值，却更费精力。敌人退开时就能停手，不必放满三次。",
                "Look for an enemy drop around the Artist's Shack in Liurnia. Briars of Sin needs one slot "
                "and 24 Faith. It wounds you and surrounds you with thorns for 6 FP and 26 stamina. This "
                "uses less FP but more stamina than Briars of Punishment. Stop short of three casts if "
                "the enemy backs away.",
                ("er:goods:4900", "er:place:62000", "er:place:620032"),
            ),
            Chapter(
                "棘刺上身后靠翻滚接触敌人", "Roll into Enemies with Mantle of Thorns",
                "在幽影之地找棘刺上身，可从幽影城正门一带查起。它只需信仰 20，占一格，花 9 点专注值和 22 点精力。施法时先伤到自己，让刺缠住全身。接着要翻滚碰到敌人才能靠刺打伤对方，记得给翻滚留精力。",
                "Look around Shadow Keep Main Gate for Mantle of Thorns. It takes one slot, 20 Faith, 9 FP and 22 "
                "stamina. Casting wounds you and covers your body in thorns. Roll into an enemy to deal "
                "contact damage, so save stamina for the roll itself.",
                ("er:goods:2004900", "er:place:210002"),
            ),
            Chapter(
                "拒绝的刺适合隔开距离连续施放", "Cast Impenetrable Thorns from a Distance",
                "到幽影城的保藏库（四楼）一带找拒绝的刺。信仰 24，记忆一格，施放要 15 点专注值和 22 点精力。它会伤到自己，从地面唤出尖刺，还能接着施放。若想留出更多专注值，又需要沿地追击，可以换责罚荆棘。",
                "Look near Storehouse, Fourth Floor in Shadow Keep for Impenetrable Thorns. At 24 Faith it "
                "takes one slot, 15 FP and 22 stamina. It wounds you, raises spikes from the ground and "
                "can be cast again. Briars of Punishment offers a lower FP cost for ground attacks.",
                ("er:goods:2004910", "er:place:210102"),
            ),
            Chapter(
                "只有两格记忆时怎么配", "Choose a Pair for Two Memory Slots",
                "信仰 24 时，本篇可用责罚荆棘打远处，敌人贴身就换罪恶荆棘。到了幽影之地，想把近身那格留给翻滚，就换棘刺上身。四招全带要四格。改宗塔一带能找到记忆石，也可装备诺克史黛拉之月增加空格。",
                "At 24 Faith pair Briars of Punishment at range with Briars of Sin up close. In the Realm "
                "of Shadow, swap the close-range spell for Mantle of Thorns if you like to roll into "
                "enemies. All four take four slots. Look around the Converted Tower for a Memory Stone or "
                "equip the Moon of Nokstella for more slots.",
                ("er:goods:10030", "er:place:620052", "er:accessory:1140"),
            ),
            Chapter(
                "手头只有观星杖或辉石杖", "Casting with an Astrologer's Staff or Glintstone Staff",
                "观星者开局带观星杖，力气 7、智力 16 就能用，起初的信仰却只有 7。辉石杖的要求是力气 6、智力 10，在宁姆格福的驿站街遗迹地下室一带有敌人掉落。无论拿哪把杖，都要另看荆棘魔法的信仰要求。",
                "Astrologers start with the Astrologer's Staff, which takes 7 Strength and 16 Intelligence, "
                "but only 7 Faith. A Glintstone Staff needs 6 Strength and 10 Intelligence and drops from "
                "enemies around Waypoint Ruins Cellar in Limgrave. With either staff, meet the thorn "
                "spell's separate Faith requirement.",
                ("er:class:3004", "er:weapon:33130000", "er:weapon:33000000", "er:place:610018"),
            ),
            Chapter(
                "想兼用回复祷告，可以换无上远方杖", "Use One Staff for Sorceries and Healing",
                "在幽影之地击败「指头之母」梅蒂尔，拿指头之母的追忆向「解指」恩雅换无上远方杖。这把杖要力气 7、智力 25、信仰 25。用它放完荆棘魔法，切到记好的恢复祷告，手里的杖可以继续用。",
                "Defeat Metyr, Mother of Fingers, and trade her remembrance to Finger Reader Enia for the "
                "Staff of the Great Beyond. It needs 7 Strength, 25 Intelligence and 25 Faith. Switch "
                "from a thorn sorcery to a memorized healing incantation and keep the same staff in hand.",
                ("er:npc:905200000", "er:goods:2002909", "er:npc:110200", "er:weapon:33510000"),
            ),
            Chapter(
                "阿尔佩利希的尖帽改轻装后还强化荆棘吗", "Alberich's Two Pointed Hats",
                "在王城罗德尔的城寨一楼附近找阿尔佩利希的防具。尖帽重 1.7，轻装尖帽重 1，两件都能强化荆棘魔法。想腾出一点装备重量，可以先从帽子下手。持有裁缝工具后能在赐福修改部分防具。",
                "Look near Fortified Manor, First Floor in Leyndell for Alberich's gear. The Pointed Hat "
                "weighs 1.7 and the altered version weighs 1. Both strengthen thorn sorceries. Try the "
                "lighter hat to save weight. Tailoring Tools let you alter eligible armor at sites of grace.",
                (
                    "er:place:11000", "er:place:110008", "er:protector:120000", "er:protector:121000",
                    "er:goods:8163",
                ),
            ),
            Chapter(
                "上衣和臂甲选哪件", "Which Robe and Bracers to Wear",
                "阿尔佩利希上衣重 4.1，臂甲重 1.4，都能强化荆棘魔法。上衣改轻装后重 3.2，和重 2.5 的长裤一样，没列出荆棘加成。想保留上衣的效果，换装时看清名称后有没有「轻装」。",
                "Alberich's Robe weighs 4.1 and the Bracers weigh 1.4. Both boost thorn sorceries. The "
                "altered robe weighs 3.2 and the trousers weigh 2.5. Neither lists a thorn bonus. Check "
                "the robe's name when changing gear if you want to keep that effect.",
                ("er:protector:120100", "er:protector:120200", "er:protector:121100", "er:protector:120300"),
            ),
            Chapter(
                "缺信仰、缺威力还是来不及念完", "Faith, Sorcery Power or Casting Speed",
                "信仰还没到门槛，可选双指的传说。已经能施放，想提高魔法威力，可用魔法师球护符或魔法师块护符。想缩短咏唱则用拉达冈的肖像。魔法师球护符和拉达冈的肖像都可在魔法学院雷亚卢卡利亚的讨论室周边寻找。",
                "Try the Two Fingers Heirloom to meet a Faith requirement. Choose the Graven-School "
                "Talisman or Graven-Mass Talisman for sorcery power, or Radagon Icon for casting speed. "
                "Look around the Debate Parlor at Raya Lucaria Academy for Graven-School and Radagon Icon.",
                (
                    "er:accessory:1090", "er:accessory:3000", "er:accessory:3001", "er:accessory:3070",
                    "er:place:14000", "er:place:140001",
                ),
            ),
            Chapter(
                "省专注值时别忘了施法会自伤", "The Cost of Saving FP",
                "源辉石刀能减少施法消耗，却会压低血量上限。另一种办法是在雷亚卢卡利亚大书库一带找辉石粪金龟，节省魔法消耗，代价是承受更多伤害。它也会占用尖帽的位置。要保留尖帽和血量上限，可以戴蓝琥珀链坠提高专注值上限。",
                "The Primal Glintstone Blade saves FP at the cost of maximum HP. The Glintstone Scarab "
                "near Raya Lucaria Grand Library reduces sorcery costs but increases damage taken and "
                "occupies the hat slot. A Cerulean Amber Medallion raises maximum FP instead.",
                ("er:accessory:3080", "er:protector:1902000", "er:place:140000", "er:accessory:1010"),
            ),
            Chapter(
                "连续施法前先留一口红瓶", "Keep a Crimson Flask Charge in Reserve",
                "自伤后用红露滴圣杯瓶回血，专注值见底时用蓝露滴圣杯瓶。红种子护符和蓝种子护符分别提高两种瓶子的恢复量。想找红种子护符可去尊贵者的英雄墓地一带，蓝种子护符则在利耶尼亚的书斋入口一带找。",
                "Use a Crimson Flask to restore HP lost to casting and a Cerulean Flask for FP. Crimson "
                "and Cerulean Seed Talismans boost the corresponding flask's recovery. Look near Sainted "
                "Hero's Grave for the former and Study Hall Entrance in Liurnia for the latter.",
                (
                    "er:goods:1001", "er:goods:1051", "er:accessory:5000", "er:accessory:5010",
                    "er:place:30080", "er:place:341100",
                ),
            ),
            Chapter(
                "赶路时慢慢回血或回蓝", "Recover Between Encounters",
                "在王城的神授桥一带找恩惠露滴护符，让血量慢慢恢复。到了幽影之地，还可以在墓地平原一带找恩惠蓝露滴护符，缓慢回专注值。近身连放罪恶荆棘后精力吃紧，考虑换上绿龟护符加快精力恢复。",
                "Look near the Divine Bridge in Leyndell for the Blessed Dew Talisman to recover HP "
                "gradually. In the Realm of Shadow, look around Gravesite Plain for the Blessed Blue Dew "
                "Talisman to replenish FP. The Green Turtle Talisman speeds stamina recovery after "
                "repeated casts of Briars of Sin.",
                ("er:accessory:5020", "er:place:110009", "er:accessory:8000", "er:place:68000", "er:accessory:1150"),
            ),
            Chapter(
                "用一格记忆换取回复手段", "Reserve a Slot for Healing",
                "预言家开局带恢复和指头圣印记。印记要力气 4、信仰 10。用罪人杖放完荆棘后，切到印记施展祷告。信仰 12 时，恢复花 32 点专注值、35 点精力，给自己和附近同伴回血。只想自己持续回血，可选野兽活力，用 18 点专注值、10 点精力。两招各占一格。",
                "Prophets start with Heal and a Finger Seal, which takes 4 Strength and 10 Faith. Switch "
                "from the Staff of the Guilty to the seal for incantations. At 12 Faith, Heal restores HP "
                "to you and nearby allies for 32 FP and 35 stamina. Bestial Vitality regenerates your own "
                "HP for 18 FP and 10 stamina. Each takes one slot.",
                ("er:weapon:34000000", "er:goods:6421", "er:goods:6840"),
            ),
            Chapter(
                "不占记忆空格的灵药", "Healing Without a Memory Slot",
                "在赐福给灵药圣杯瓶调入涌红结晶露滴，可以让血量缓慢回升。担心施法后血量太低，可考虑红泡状露滴，作用期间濒死时能自动回血一次。想靠信仰瘤结晶露滴达到施法要求，要留意它只暂时提升信仰。",
                "Mix the Crimsonburst Crystal Tear into the Flask of Wondrous Physick at a site of grace "
                "for gradual healing. The Crimson Bubbletear restores HP once when near death during its "
                "effect. The Faith-knot Crystal Tear can help meet a spell requirement temporarily.",
                ("er:goods:250", "er:goods:9115", "er:goods:11009", "er:goods:11007", "er:goods:11024"),
            ),
            Chapter(
                "自己掉血和周围发生出血怎么分", "HP Loss and a Blood Loss Trigger",
                "罪人杖的 45 点出血累积量属于杖身，不能拿来计算每道魔法的累积量。白面具和鲜血君王的欢愉要等周围发生出血才提高攻击力。看到自己的血条因施法缩短，还不能据此判断这两件装备已经生效。",
                "The Staff of the Guilty's 45 blood loss buildup belongs to the weapon. It gives no "
                "per-spell buildup value. White Mask and Lord of Blood's Exultation require blood loss "
                "nearby to boost attack power. Losing HP to a cast alone does not confirm that trigger.",
                ("er:protector:680000", "er:accessory:2160"),
            ),
            Chapter(
                "出血量表上涨时用苔药还是祷告", "Treat Blood Loss Buildup",
                "自己的出血量表上涨时，用出血苔药减轻累积，史东薇尔城的城墙塔一带能捡到。带了圣印记，也可以留一格给野兽健壮，信仰 9 时花 10 点专注值和 10 点精力，减轻出血与冻伤累积。想补回施法损失的血量则用红瓶。",
                "Use Stanching Boluses when your own blood loss gauge rises. Look around Rampart Tower in "
                "Stormveil Castle. With a seal and one slot, Bestial Constitution at 9 Faith costs 10 FP "
                "and 10 stamina to reduce blood loss and frost buildup. Use a Crimson Flask for lost HP.",
                ("er:goods:910", "er:place:10000", "er:place:100005", "er:goods:6850"),
            ),
            Chapter(
                "出门前做一份出血苔药", "Craft Stanching Boluses",
                "有工具皮袋和流浪战士的制作笔记【７】后，备赫帕草、洞窟苔藓和章鱼卵各一份，能做一份出血苔药。这样可以把原本准备给野兽健壮的那一格留给荆棘魔法。",
                "With a Crafting Kit and Nomadic Warrior's Cookbook [7], combine one Herba, one Cave Moss "
                "and one Land Octopus Ovary for a serving of Stanching Boluses. That frees the slot you "
                "would otherwise use for Bestial Constitution.",
                ("er:goods:8500", "er:goods:9305", "er:goods:20690", "er:goods:20840", "er:goods:15140"),
            ),
            Chapter(
                "只想翻滚撞人，铁棘防具也能办到", "Roll Damage from Briar Armor",
                "铁棘头盔、铠甲、臂甲和腿甲都能在翻滚接触敌人时造成伤害。想保留阿尔佩利希尖帽、上衣和臂甲，可以只换上重 7.3 的铁棘腿甲。铁棘铠甲重 11.8，改轻装后重 10.7，仍有翻滚伤害。用防具就能省下棘刺上身的施法代价。",
                "The Briar Helm, Armor, Gauntlets and Greaves all deal damage on rolling contact. Keep "
                "Alberich's hat, robe and bracers by equipping only the 7.3-weight Briar Greaves. Altering "
                "the armor cuts its weight from 11.8 to 10.7 and retains roll damage. This approach avoids "
                "the cost of casting Mantle of Thorns.",
                (
                    "er:protector:210000", "er:protector:210100", "er:protector:210200", "er:protector:210300",
                    "er:protector:211100",
                ),
            ),
            Chapter(
                "想直接滚出去，用熔炉百相之针", "Roll Forward with Aspects of the Crucible: Thorns",
                "击败幽影城的黄金河马能拿到祷告「熔炉百相之针」。用圣印记施放，要信仰 27、一格记忆和 14 点专注值。出招时直接滚动，花 29 点精力。蓄力能多滚几次，精力消耗升到 38。棘刺上身则是在施法后自己翻滚。",
                "Defeat the Golden Hippopotamus in Shadow Keep for Aspects of the Crucible: Thorns. Cast "
                "this incantation with a seal at 27 Faith, one slot and 14 FP. It sends you rolling for "
                "29 stamina. Charge for more rolls at 38 stamina. With Mantle of Thorns you roll manually "
                "after the cast.",
                ("er:goods:2006650", "er:npc:905010000"),
            ),
            Chapter(
                "想靠兵器累积出血，试试荆棘鞭和罪人盾", "Blood Loss with a Whip or Shield",
                "荆棘鞭由敌人掉落，需力气 8、灵巧 16，战技是踢击。罪人盾在啜泣半岛的巡礼教堂一带拾取，只需力气 8。这两件初始出血累积量都是 50。想举盾进攻，可用罪人盾自带的盾牌冲击，消耗 10 点专注值。",
                "The Thorned Whip drops from enemies and needs 8 Strength and 16 Dexterity. It comes with "
                "Kick. Pick up the Shield of the Guilty near the Church of Pilgrimage on the Weeping "
                "Peninsula at 8 Strength. Both start with 50 buildup. Use the shield's Bash for 10 FP.",
                (
                    "er:weapon:20020000", "er:skill:503", "er:weapon:31170000", "er:place:611012",
                    "er:skill:300",
                ),
            ),
            Chapter(
                "罪人杖用普通锻造石", "Regular Stones for the Staff of the Guilty",
                "罪人杖、观星杖、辉石杖和指头圣印记都用普通锻造石，荆棘鞭和罪人盾也一样。锻造石【１】到【８】各管三级，先升至 +24，再用古龙岩锻造石升到 +25。",
                "The Staff of the Guilty, Astrologer's Staff, Glintstone Staff, Finger Seal, Thorned Whip "
                "and Shield of the Guilty take regular Smithing Stones. Each grade from [1] to [8] covers "
                "three levels up to +24. An Ancient Dragon Smithing Stone takes them to +25.",
                _SMITHING_STONES,
            ),
            Chapter(
                "无上远方杖用失色锻造石", "Somber Stones for the Staff of the Great Beyond",
                "如果换成能兼用魔法和祷告的无上远方杖，强化材料也要换。从 +1 到 +9 逐级用对应编号的失色锻造石，最后用古龙岩失色锻造石升到 +10。",
                "Switching to the Staff of the Great Beyond changes the upgrade materials. Use the "
                "matching Somber Smithing Stone for each level from +1 to +9, then a Somber Ancient "
                "Dragon Smithing Stone for +10.",
                _SOMBER_STONES,
            ),
        ),
    ),
)
