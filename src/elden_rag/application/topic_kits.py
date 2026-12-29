"""Mixing the Physick, choosing affinities and restocking smithing stones."""

from .topic_collection_model import Chapter, Collection


KITS: tuple[Collection, ...] = (
    Collection(
        "crystal-tears", "灵药调配与结晶露滴", "Mixing the Wondrous Physick with Crystal Tears",
        "红、蓝结晶露滴合用，一口各补半管血和专注值。近身火攻可搭配带火破露滴与油光露滴。",
        "Mix two Crystal Tears in the Flask of Wondrous Physick at a site of grace. Pair Crimson and Cerulean "
        "Crystal Tears to restore both HP and FP, or prepare for the next fight with protection and a stronger "
        "attack.",
        (
            Chapter(
                "灵药圣杯瓶的获取与补充", "Finding, Mixing and Refilling the Physick",
                "“流浪商人”咖列卖的文件要 200 卢恩，线索指向雾林北方的玛莉卡第三教堂。小黄金树附近能找到结晶露滴。在赐福选两块调配，喝空后在赐福休息就能补满。",
                "Merchant Kalé’s 200-rune note points to the Third Church of Marika north of Mistwood. Start "
                "there for the flask and look near Minor Erdtrees for tears. Mix two at a site of grace. Rest at "
                "a grace to refill the flask after drinking.",
                (
                    "er:goods:250", "er:goods:8702", "er:place:610003", "er:place:610013", "er:goods:9115",
                    "er:npc:180000",
                ),
            ),
            Chapter(
                "立即回复、持续回血与血量上限", "Instant Healing, Regeneration and Maximum HP",
                "红结晶露滴恢复血量上限的一半，蓝结晶露滴恢复专注值上限的一半。开战前喝，漫红结晶露滴能暂时提高血量上限，涌红结晶露滴能持续回血。",
                "Crimson Crystal Tear restores half your maximum HP. Cerulean Crystal Tear restores half your "
                "maximum FP. For a drink before combat, Crimsonspill Crystal Tear temporarily raises maximum HP "
                "and Crimsonburst Crystal Tear restores HP over time.",
                ("er:goods:11002", "er:goods:11004", "er:goods:11000", "er:goods:11009"),
            ),
            Chapter(
                "精力上限、恢复速度与短时免消耗", "Stamina Recovery and Temporary Cost Reductions",
                "漫绿结晶露滴提高精力上限，涌绿结晶露滴加快精力恢复。想连续出招，绿秘密露滴短暂免去精力消耗，蓝秘密露滴短暂免去专注值消耗。",
                "Greenspill Crystal Tear raises maximum stamina. Greenburst Crystal Tear speeds recovery. The "
                "Realm of Shadow’s Viridian Hidden Tear briefly removes stamina costs. To cast spells without "
                "spending FP for a short time, choose Cerulean Hidden Tear.",
                ("er:goods:11001", "er:goods:11010", "er:goods:2011000", "er:goods:11025"),
            ),
            Chapter(
                "单次减伤、濒死回血与持续减伤", "A Heavy Hit, Low HP or Repeated Damage",
                "珍珠泡状露滴能大幅减轻一次伤害，红泡状露滴在濒死时自动回血一次。珍珠硬露滴能持续提高减伤率。巨人墓碑附近的红漩泡状露滴能短暂把非物理伤害转成回血。",
                "Opaline Bubbletear greatly softens one hit. Crimson Bubbletear heals you once when HP is "
                "critically low. Opaline Hardtear boosts damage negation over time. Look near Giants' Gravepost "
                "for Crimsonwhorl Bubbletear, which briefly converts nonphysical damage into HP.",
                ("er:goods:11008", "er:goods:11007", "er:goods:11011", "er:goods:11020", "er:place:650005"),
            ),
            Chapter(
                "翻滚、负重与瞬间防御", "Rolls, Equip Load and Timed Guards",
                "羽毛结晶露滴减轻负重，铅化硬露滴提高强韧度。艾奥尼亚沼泽（南岸）附近的风结晶露滴强化翻滚，也会增加所受伤害。反弹硬露滴提高刚摆出防御架式时的减伤率和防御强度，挡住攻击还能强化防御反击。"
                "曲剑护符也能强化这一击。",
                "Winged Crystal Tear lightens your load. Windy Crystal Tear near Southern Aeonia Swamp Bank "
                "improves rolls but increases damage taken. Leaden Hardtear raises poise. With Deflecting "
                "Hardtear, a well-timed guard improves damage negation, guard boost and the ensuing guard "
                "counter. Curved Sword Talisman also boosts guard counters.",
                (
                    "er:goods:11012", "er:goods:11015", "er:place:640016", "er:goods:11018", "er:goods:2011070",
                    "er:accessory:2200",
                ),
            ),
            Chapter(
                "蓄力、连击与打破架势", "Charged Attacks, Successive Hits and Stance Breaks",
                "大刺破露滴强化蓄力攻击，连刺破露滴在连续命中时提高攻击力。任挑一种搭配岩刺破露滴，能让敌人更容易失去平衡。",
                "Spiked Cracked Tear boosts charged attacks. Thorny Cracked Tear raises attack power as you land "
                "successive hits. Pair either with Stonebarb Cracked Tear to make it easier to break a foe’s "
                "stance.",
                ("er:goods:11014", "er:goods:11013", "er:goods:11026"),
            ),
            Chapter(
                "临时提高力气、灵巧、智力或信仰", "Temporary Attribute Boosts",
                "拿新兵器差一点力气或灵巧，可用力气瘤或灵巧瘤结晶露滴临时补足。智力瘤与信仰瘤结晶露滴分别提高智力和信仰，后者可在巡礼教堂附近找。",
                "Check which requirement you fall short of before trying a weapon or spell. Each knot crystal "
                "tear temporarily raises its named attribute, either Strength, Dexterity, Intelligence or Faith. "
                "Look near the Church of Pilgrimage for the Faith-knot Crystal Tear.",
                ("er:goods:11021", "er:goods:11022", "er:goods:11023", "er:goods:11024", "er:place:611012"),
            ),
            Chapter(
                "火、魔力、雷电与圣属性增伤", "Fire, Magic, Lightning and Holy Attacks",
                "带火、带魔力、带雷和带圣破露滴分别提高对应属性的攻击力。贴身用火时可搭配油光露滴，让周围敌人沾油，受到更多火属性伤害。",
                "Match your damage type with the Flame-, Magic-, Lightning- or Holy-Shrouding Cracked Tear. For "
                "a close-range fire attack, pair the Flame-Shrouding Cracked Tear with Oil-Soaked Tear. It coats "
                "nearby enemies in oil so they take more fire damage.",
                ("er:goods:11028", "er:goods:11029", "er:goods:11030", "er:goods:11031", "er:goods:2011040"),
            ),
            Chapter(
                "攻击回复与耗血增伤", "Recovery on Hit and Trading HP for Power",
                "幽影之地的夺红破露滴靠攻击回血，夺蓝破露滴靠攻击恢复专注值。吸血破露滴会持续扣血，换来更高的攻击力。",
                "The Realm of Shadow’s Crimson-Sapping and Cerulean-Sapping Cracked Tears reward attacks with HP "
                "and FP respectively. Watch the cost of Bloodsucking Cracked Tear. It raises attack power while "
                "steadily draining your HP.",
                ("er:goods:2011020", "er:goods:2011030", "er:goods:2011050"),
            ),
            Chapter(
                "同伴回血与召唤灵魂增伤", "Healing Allies and Strengthening Spirits",
                "涌红枯露滴持续治疗周围同伴，对自己无效。用召魂铃和骨灰唤出的灵魂，可借铃兰结晶露滴提高攻击力。",
                "Crimsonburst Dried Tear gradually heals nearby allies. Bring a separate heal for yourself. "
                "Glovewort Crystal Tear boosts the attack power of spirits you summon with the Spirit Calling "
                "Bell and ashes.",
                ("er:goods:2011010", "er:goods:2011060", "er:goods:8158"),
            ),
            Chapter(
                "解除异常状态与净化蒙格的诅咒", "Clearing Ailments and Purifying Mohg’s Curse",
                "斑斓硬露滴能解除异常状态并暂时提高抵抗力。要净化“鲜血君王”蒙格的诅咒，在灵药中加入净血结晶露滴。",
                "Speckled Hardtear clears status ailments and temporarily raises resistances. For the curse of "
                "Mohg, Lord of Blood, reserve a slot in your mix for the Purifying Crystal Tear.",
                ("er:goods:11006", "er:goods:11027", "er:npc:904800000"),
            ),
            Chapter(
                "细枝保留卢恩与爆裂自伤", "Protecting Runes and the Risk of Self-Destruction",
                "细枝破露滴生效期间，死亡也能保住卢恩。牺牲细枝有相似作用，但触发后护符会消失。爆裂结晶露滴会引发自爆。",
                "Twiggy Cracked Tear prevents rune loss on death while active. The Sacrificial Twig talisman "
                "also saves your runes but is consumed in the process. Check before mixing in a Ruptured Crystal "
                "Tear. It makes you explode.",
                ("er:goods:11019", "er:accessory:6070", "er:goods:11016"),
            ),
            Chapter(
                "燃炉魔像与大燃炉壶", "Furnace Golems in the Realm of Shadow",
                "幽影之地的露滴聚在燃炉魔像底部。燃炉工匠的笔记提到了燃炉和壶火，大维壶师的制作笔记【２】给出大燃炉壶的配方。用大龟裂壶装红肉蘑菇和梅瑟莫的余火各两份、燃炉面具一份。",
                "Look to the base of Furnace Golems for clues to the tears of the Realm of Shadow. The Furnace "
                "Keeper's Note warns about mixing the fire of a pot into a lit furnace. To make a Hefty Furnace "
                "Pot, use a Hefty Cracked Pot, two Redflesh Mushrooms, two Embers of Messmer and one Furnace "
                "Visage.",
                (
                    "er:goods:2008025", "er:goods:2000680", "er:goods:2009323", "er:goods:2009500",
                    "er:goods:2020002", "er:goods:2020030", "er:goods:2020035",
                ),
            ),
            Chapter(
                "大龟裂壶用完了怎么办", "Restocking Hefty Furnace Pots",
                "工具皮袋能打开制作选单。若材料齐了却做不了，先看大龟裂壶是否装了别的东西。投出后可再装。"
                "想多备几个，在贝瑞特监牢附近找空壶。把蘑菇贩子的铃珠【１】交给孪生老妪可补购红肉蘑菇。",
                "Open Item Crafting with the Crafting Kit. If your Hefty Cracked Pots are full, throw one to "
                "free the container. Look near Belurat Gaol for more pots. Give Mushroom-Seller’s Bell Bearing [1] "
                "to the Twin Maiden Husks for Redflesh Mushrooms.",
                (
                    "er:goods:8500", "er:goods:9113", "er:goods:9135", "er:place:41000",
                    "er:goods:2008903", "er:npc:160000",
                ),
            ),
            Chapter(
                "红蓝圣杯瓶的次数与恢复量", "Uses and Potency of the Crimson and Cerulean Flasks",
                "在赐福用黄金种子增加红蓝圣杯瓶的使用次数，用圣杯露滴提高每口的恢复量。红露滴圣杯瓶补血，蓝露滴圣杯瓶补专注值。",
                "At a site of grace, use Golden Seeds to add charges to your Crimson and Cerulean flasks. Sacred "
                "Tears increase how much each drink restores. Save the Crystal Tears above for mixing your "
                "Wondrous Physick.",
                ("er:goods:10020", "er:goods:10010", "er:goods:1001", "er:goods:1051"),
            ),
        ),
    ),
    Collection(
        "whetblades", "砥石刀与质变选择", "Whetblades and Weapon Affinities",
        "厚重偏力气，锋利偏灵巧。灼热砥石刀能解锁火焰和焰术两种质变。",
        "Use the Whetstone Knife at a site of grace to change Ashes of War. Whetblades add affinity choices. "
        "Compare them on the same Longsword, then pick an Ash and a weapon that work together.",
        (
            Chapter(
                "砥石小刀与战灰复制", "Changing Skills and Affinities at a Grace",
                "拿到砥石小刀，就能在赐福给适用武器换战灰、选属性。若孪生老妪的店里有售，小刀标价 500 卢恩。一把武器同时只能用一个战技，战灰可以移除。要给两件兵器用同一招，可带失力战灰找铁匠修古复制。",
                "If the Twin Maiden Husks stock the Whetstone Knife, it costs 500 runes. At a grace, fit an Ash "
                "to a compatible weapon and pick an affinity. A weapon holds one skill at a time. Remove the Ash "
                "to switch, or take Lost Ashes of War to Smithing Master Hewg for a second copy.",
                (
                    "er:goods:8590", "er:goods:9116", "er:goods:9136", "er:goods:10070", "er:npc:121300",
                    "er:npc:160000",
                ),
            ),
            Chapter(
                "长剑能换战灰，石鞘剑战技固定", "Two Swords with Square Off",
                "长剑和石鞘剑都自带准备架式。长剑能换成风暴刃，也能改质变。石鞘剑保留准备架式，只有标准属性。",
                "The Longsword and Stone-Sheathed Sword both start with Square Off. The Longsword accepts new "
                "Ashes and affinities. The Stone-Sheathed Sword has a fixed skill and stays Standard. Compare "
                "affinities on a +25 Longsword below. Ashes are grouped by their own affinity. Check the weapon "
                "type before fitting one.",
                ("er:weapon:2000000", "er:weapon:2540000", "er:skill:115"),
            ),
            Chapter(
                "铁制砥石刀与厚重、锋利、优质", "Iron Whetblade for Heavy, Keen and Quality",
                "铁制砥石刀可在城墙塔附近找。长剑 +25 选厚重偏力气，锋利偏灵巧，优质让两项加成相等。碎星的传说补力气，义手剑士的传说补灵巧。",
                "Look near Rampart Tower for the Iron Whetblade. Compared with a Standard Longsword, Heavy "
                "favors Strength and Keen favors Dexterity. Quality gives both equal scaling. The Starscourge "
                "Heirloom boosts Strength and the Prosthesis-Wearer Heirloom boosts Dexterity.",
                ("er:goods:8970", "er:place:100005", "er:accessory:1060", "er:accessory:1070"),
            ),
            Chapter(
                "灼热砥石刀与火焰、焰术", "Red-Hot Whetblade and Fire Affinity",
                "红狮子城（广场）附近的灼热砥石刀，能让物理或火系列战灰多选火焰、焰术。火焰长剑偏向力气。熔岩火浆能留下熔岩，炎击可接重攻击，红狮子火焰能扫过前方。",
                "Look near Redmane Castle Plaza for the Red-Hot Whetblade. It adds Fire and Flame Art to "
                "physical and fire Ashes. Fire favors Strength on the Longsword. Eruption leaves magma, Flaming "
                "Strike has a strong attack follow-up and Flame of the Redmanes spreads fire ahead.",
                ("er:goods:8971", "er:place:640010", "er:gem:20700", "er:gem:21400", "er:gem:50500"),
            ),
            Chapter(
                "神圣砥石刀与神圣、雷电", "Sanctified Whetblade and Lightning Affinity",
                "神圣砥石刀可在城寨一楼附近找。配物理或黄金系列战灰能选神圣和雷电。雷电长剑偏灵巧。落雷能隔空连打，雷击斩、瞬雷和雷电羊球适合贴近敌人。",
                "Look near Fortified Manor, First Floor for the Sanctified Whetblade. It offers Sacred and "
                "Lightning with physical or golden Ashes. A Lightning Longsword favors Dexterity. Call down "
                "Thunderbolt repeatedly from afar or close in with Lightning Slash, Blinkbolt or Lightning Ram.",
                ("er:goods:8972", "er:place:110008", "er:gem:21600", "er:gem:21700", "er:gem:413000", "er:gem:50400"),
            ),
            Chapter(
                "雷电质变和雷击斩怎么区分", "Lightning Affinity and Lightning Slash",
                "想改变雷电长剑的补正，回赐福查看战灰和质变选项。只想在交手时让武器暂时带雷，可看雷击斩的下劈，"
                "或用圣印记施放祷告「雷武器」。能否附魔要看当前武器。",
                "To change scaling on a Lightning Longsword, check the affinity choices at a grace. "
                "For temporary lightning damage, compare the chop of Lightning Slash with Electrify Armament, "
                "cast with a sacred seal on a compatible weapon.",
                ("er:skill:217", "er:goods:6960", "er:weapon:34000000"),
            ),
            Chapter(
                "辉石砥石刀与魔力、寒冷", "Glintstone Whetblade and Magic Affinity",
                "校舍内的教室附近有辉石砥石刀的线索。物理或魔法系列战灰可多选魔力、寒冷。魔力长剑偏智力。辉剑圆阵和辉石魔砾能接重攻击突刺，重力能把周围敌人拉近。",
                "Seek the Glintstone Whetblade near Schoolhouse Classroom. It adds Magic and Cold to physical "
                "and magic Ashes. A Magic Longsword favors Intelligence. Follow Glintblade Phalanx or Glintstone "
                "Pebble with a strong thrust. Gravitas pulls nearby foes closer.",
                ("er:goods:8973", "er:place:140003", "er:gem:20000", "er:gem:20300", "er:gem:20900"),
            ),
            Chapter(
                "漆黑砥石刀与毒、血、神秘", "Black Whetblade for Poison, Blood and Occult",
                "黑夜神域附近的漆黑砥石刀，可让物理或神秘系列战灰多选毒、血、神秘。霍斯劳花瓣鞭 +25 的基础出血累积量，标准为 55，血质变为 82，毒质变有 50 出血和 95 "
                "毒。神秘质变偏感应，可用外在神祇的传说补足。",
                "Look near Night’s Sacred Ground for the Black Whetblade. It adds Poison, Blood and Occult to "
                "physical and occult Ashes. At +25, Hoslow’s Petal Whip has 55 base blood loss buildup on "
                "Standard and 82 on Blood. Poison gives 50 blood loss and 95 poison. Occult favors Arcane.",
                ("er:goods:8974", "er:place:120208", "er:weapon:20050000", "er:accessory:8020"),
            ),
            Chapter(
                "厚重战灰的跳斩和箭步", "Heavy Ashes for Leaps and Stamps",
                "狮子斩跃起劈下，勇猛狮子斩还能再接一击。两种箭步都能接重攻击，一种上砍，一种回旋横扫。盲击能持续挥打，重力旋刺能旋身突进。",
                "Lion’s Claw leaps into a downward blow. Savage Lion’s Claw can follow up. Use a strong attack "
                "after either Stamp to cut upward or sweep around you. Wild Strikes keeps swinging, while "
                "Spinning Gravity Thrust drives you forward in a spin.",
                ("er:gem:10000", "er:gem:415000", "er:gem:10600", "er:gem:10700", "er:gem:11000", "er:gem:400000"),
            ),
            Chapter(
                "厚重战灰的破防和震地", "Heavy Ashes for Guards and Ground Shocks",
                "踢击能撼动举盾的敌人，岩石剑让攻击更容易打破架势。撼地可接重攻击，荷莱·露的撼地能再敲一次，坠落震击会跃起再落地。",
                "Kick knocks a guarding foe off balance. Cragblade helps later blows break a stance. Follow "
                "Earthshaker with a strong attack, strike the ground twice with Hoarah Loux’s Earthshaker or "
                "jump into the impact with Ground Slam.",
                ("er:gem:50300", "er:gem:60700", "er:gem:21200", "er:gem:50900", "er:gem:50600"),
            ),
            Chapter(
                "厚重战灰的咆哮和忍耐", "Heavy Ashes for Roaring and Enduring Hits",
                "野蛮咆哮和战吼都会改变重攻击，战吼还能向前突进。夸耀咆哮兼顾攻防和精力恢复。山妖咆哮用冲击波震开周围敌人，忍耐帮助自己在受击时站稳。",
                "Barbaric Roar and War Cry change your strong attacks. War Cry adds a forward rush. Braggart’s "
                "Roar helps with attack, defense and stamina recovery. Troll’s Roar sends a shock wave around "
                "you. Endure helps you stand firm through a hit.",
                ("er:gem:65000", "er:gem:65100", "er:gem:65400", "er:gem:65300", "er:gem:70000"),
            ),
            Chapter(
                "锋利战灰的突刺与连斩", "Keen Ashes for Thrusts and Slashes",
                "贯穿和突刺能对付举盾的敌人。连击能接连刺出，回旋斩、二连斩和剑舞能连续挥砍。打刀自带居合，收刀后用轻攻击或重攻击选择出刀方向。",
                "Use Impaling Thrust or Piercing Fang against guards. Repeating Thrust strings jabs together. "
                "Spinning Slash, Double Slash and Sword Dance have further slashes. The Uchigatana starts with "
                "Unsheathe. Choose a light or strong attack to change the cut.",
                (
                    "er:gem:10100", "er:gem:10200", "er:gem:10900", "er:gem:10300", "er:gem:11200", "er:gem:12400",
                    "er:weapon:9000000", "er:gem:11400",
                ),
            ),
            Chapter(
                "锋利战灰的投掷与爪击", "Keen Ashes for Throwing Blades and Beast Claws",
                "流纹短剑自带贯穿投掷，也能换成多重投掷，向前散射。能给武器附加属性攻击力的战灰无法装在这把短剑上。野兽爪自带野兽爪击，换成野兽突袭后能快速移动，再接重攻击。",
                "The Smithscript Dagger starts with Piercing Throw. Switch to Scattershot Throw to spread blades "
                "ahead. The dagger excludes skills that add elemental attack power. Beast Claw comes with "
                "Savage Claws. Raging Beast lets you move quickly before following "
                "up with a strong attack.",
                (
                    "er:weapon:63500000", "er:gem:402000", "er:gem:403000", "er:weapon:68500000", "er:gem:407000",
                    "er:gem:406000",
                ),
            ),
            Chapter(
                "锋利战灰的反手剑与大刀招式", "Keen Ashes for Backhand Blades and Great Katanas",
                "反手剑原有的死角一击能绕过防御，换成迅斩可以蓄力。大刀的起手战技是大上段，摆好架式后能选单次下劈或连续斩击。",
                "The Backhand Blade starts with Blind Spot to slip around a guard. Swap to Swift Slash for a "
                "chargeable attack. The Great Katana starts with Overhead Stance, which offers a single downward "
                "cut or a series of slashes.",
                ("er:weapon:64500000", "er:gem:409000", "er:gem:410000", "er:weapon:66500000", "er:gem:411000"),
            ),
            Chapter(
                "锋利战灰的步法和远攻", "Keen Ashes for Evasion and Ranged Attacks",
                "碎步能迅速绕到侧面，猎犬步法方便拉开距离再贴近。用潜雾猛禽迎上攻击能借势腾空，野兽咆哮能打到远处。",
                "Use Quickstep to move to the side or Bloodhound’s Step to open or close a gap. Time Raptor of "
                "the Mists with a hit to rise into the air. Beast’s Roar lets you attack from farther away.",
                ("er:gem:80000", "er:gem:80100", "er:gem:80200", "er:gem:65200"),
            ),
            Chapter(
                "优质战灰的架式和突击", "Quality Ashes for Stances and Charges",
                "准备架式接重攻击是向前突刺。仕女剑能装单翼架式，接重攻击则跃起下刺。突击和回旋击都能按住延长动作，狩猎巨人从下方刺起，幻影共击可跟着幻影追击。",
                "A strong attack from Square Off drives you forward. Put Wing Stance on Milady and the strong "
                "attack leaps into a downward thrust. Hold Charge Forth or Spinning Strikes to extend the move. "
                "Giant Hunt strikes upward, and Phantom Slash lets you follow the phantom’s attack.",
                (
                    "er:gem:11500", "er:gem:412000", "er:weapon:67500000", "er:gem:10500", "er:gem:11100",
                    "er:gem:11600", "er:gem:22500",
                ),
            ),
            Chapter(
                "优质战灰的风暴与下一击强化", "Quality Ashes for Storms and a Stronger Next Hit",
                "风暴刃和真空斩能隔空攻击，前者还能连发。风暴足和唤起风暴适合解围，风暴袭击能跃向对手。决心和侍王骑士的决心都能强化下一击。",
                "Storm Blade and Vacuum Slice reach beyond the blade. Storm Blade can fire repeatedly. Use Storm "
                "Stomp or Stormcaller when surrounded, or leap in with Storm Assault. For a stronger next hit, "
                "compare Determination with Royal Knight’s Resolve.",
                (
                    "er:gem:21000", "er:gem:22000", "er:gem:50200", "er:gem:12300", "er:gem:12200", "er:gem:60000",
                    "er:gem:60100",
                ),
            ),
            Chapter(
                "焰术战灰与信仰加成", "Flame Art Ashes and Faith Scaling",
                "同样打出火属性伤害，焰术长剑的主要加成来自信仰。主教冲锋能一路向前推，黑焰漩涡能持续旋转。火焰穿刺可接重攻击，火焰枪蓄力后能打得更远。",
                "A Flame Art Longsword also deals fire damage, with Faith as its main scaling attribute. Drive "
                "forward with Prelate’s Charge or keep spinning with Black Flame Tornado. Flame Skewer has a "
                "strong attack follow-up. Charge Flame Spear for extra reach.",
                ("er:gem:11300", "er:gem:22100", "er:gem:414000", "er:gem:417000"),
            ),
            Chapter(
                "神圣战灰的远攻与近身冲击", "Sacred Ashes for Projectiles and Close Combat",
                "神圣长剑主要靠信仰加成。神圣刀刃挥出光刃，神圣光环能连续发出。近身有黄金大地和黄金坠落震击，熔炉百相之羽能飞身突刺，祈祷一击命中时还能给周围同伴回血。",
                "The Sacred Longsword scales mainly with Faith. Sacred Blade fires a blade of light and Sacred "
                "Ring of Light can fire repeatedly. Golden Land and Golden Slam hit up close. Sprout wings for a "
                "flying thrust or hit with Prayerful Strike to heal nearby allies.",
                ("er:gem:20100", "er:gem:22200", "er:gem:21300", "er:gem:50700", "er:gem:200100", "er:gem:20800"),
            ),
            Chapter(
                "神圣战灰的防御与同伴增益", "Sacred Ashes for Defense and Allies",
                "黄金树立誓提升周围同伴的攻击和防御。对付死诞者，可用圣律强化自身，或用共享圣律照顾同伴。举盾时，黄金格挡能隔开一点距离出手，无敌看准受击一瞬，圣域则在脚边持续回血。",
                "Golden Vow raises attack and defense for nearby allies. Against Those Who Live in Death, choose "
                "Sacred Order for yourself or Shared Order for the group. On a shield, Golden Parry adds reach, "
                "Vow of the Indomitable rewards precise timing and Holy Ground heals in one spot.",
                ("er:gem:60300", "er:gem:60400", "er:gem:60500", "er:gem:30700", "er:gem:70100", "er:gem:70200"),
            ),
            Chapter(
                "魔力战灰的蓄力剑与范围攻击", "Magic Ashes for Charged Blades and Area Attacks",
                "卡利亚大剑、伟哉卡利亚和尊矣卡利亚都能蓄力，尊矣卡利亚还能接第二击。罗蕾塔的斩击适合快速切入，转啊转让兵器在身前旋转，黑暗波动从身边向外扩散。",
                "Carian Greatsword, Carian Grandeur and Carian Sovereignty all charge up. Carian Sovereignty "
                "also offers a follow-up. Loretta’s Slash closes in quickly, Spinning Weapon spins in front of "
                "you and Waves of Darkness spreads outward.",
                ("er:gem:21900", "er:gem:21800", "er:gem:418000", "er:gem:11800", "er:gem:12000", "er:gem:50800"),
            ),
            Chapter(
                "小圆盾的魔力格挡战灰", "Magic Ashes for Shields",
                "小圆盾自带小圆盾格挡。遇到魔法和祷告，可换卡利亚式奉还把法术化成辉剑，或用托普斯的力场将法术拨开。",
                "The Buckler starts with Buckler Parry. To answer sorceries and incantations, fit Carian "
                "Retaliation to turn incoming spells into glintblades or use Thops’s Barrier to deflect them.",
                ("er:weapon:30000000", "er:gem:30500", "er:gem:31000", "er:skill:303"),
            ),
            Chapter(
                "寒冷战灰与冻伤累积", "Cold Ashes and Frost Buildup",
                "寒冷长剑 +25 有 105 点基础冻伤累积量。冰枪朝前射出，寒气冻雾把雾留在近处。冻霜踏地能铺开寒气，神兽冻霜踏地还能蓄力。唤起灵火则可用重攻击接招。",
                "A +25 Cold Longsword has 105 base frost buildup. Ice Spear fires ahead and Chilling Mist leaves "
                "a cloud nearby. Hoarfrost Stomp spreads frost, and Divine Beast Frost Stomp can be charged. "
                "Ghostflame Call has a strong attack follow-up.",
                ("er:gem:20200", "er:gem:22700", "er:gem:50100", "er:gem:416000", "er:gem:422000"),
            ),
            Chapter(
                "血质变与出血战灰", "Blood Ashes for Healing and Blood Loss",
                "长剑原本没有出血累积量，血质变 +25 时基础累积量为 82。鲜血征收靠连刺回血，鲜血斩击用自己的血挥斩。血刃能连续发出，切腹会强化攻击力和出血效果。",
                "Blood Tax restores HP with repeated thrusts. Bloody Slash draws on your own blood. Blood Blade "
                "fires repeatedly, while Seppuku boosts attack power and blood loss buildup. A Standard "
                "Longsword has no blood loss buildup. Blood affinity gives it 82 at +25.",
                ("er:gem:10800", "er:gem:20400", "er:gem:22400", "er:gem:60600"),
            ),
            Chapter(
                "毒质变与中毒追击", "Poison Ashes for Inflicting and Exploiting Poison",
                "毒长剑 +25 的基础毒累积量为 95。毒雾能在前方散布毒气。双吻毒蛾能追击已经中毒的敌人，双刺毒花还能追击陷入腐败的敌人。",
                "A +25 Poison Longsword has 95 base poison buildup. Poisonous Mist spreads a cloud ahead. Poison "
                "Moth Flight rewards striking a poisoned foe. The Poison Flower Blooms Twice also works against "
                "a foe suffering from rot.",
                ("er:gem:22800", "er:gem:11900", "er:gem:505000"),
            ),
            Chapter(
                "神秘战灰的感应加成与潜行", "Occult Ashes for Arcane Scaling and Stealth",
                "神秘长剑靠感应加成，本身没有出血累积量。夺命拳能吸取血量，幻影枪适合投向远处。悲恸惨叫在低血量时增伤更多，暗杀办法与白影诱惑则分别用来隐匿和引敌。",
                "An Occult Longsword scales with Arcane and has no innate blood loss buildup. Lifesteal Fist "
                "drains HP and Spectral Lance reaches distant targets. Shriek of Sorrow gives more attack power "
                "at low HP. Use Assassin’s Gambit for stealth or White Shadow’s Lure to draw attention.",
                ("er:gem:20500", "er:gem:22600", "er:gem:419000", "er:gem:60200", "er:gem:85000"),
            ),
            Chapter(
                "不自带质变的盾牌战灰", "Shield Ashes without an Innate Affinity",
                "决斗盾自带盾牌攻击，可换盾牌冲击，边防御边撞人。按住突进冲击能冲得更远。左手盾装无战技可直接发动右手战技。格挡和风暴障壁适用于小盾、中盾，铁壁盾防侧重加强防御。",
                "These Ashes offer no extra affinity of their own. The Dueling Shield starts with Shield Strike. "
                "Try Shield Bash for a guarded ram or hold Shield Crash to travel farther. No Skill leaves the "
                "right-hand skill available. Check the shield type before choosing Parry, Storm Wall or "
                "Barricade Shield.",
                (
                    "er:weapon:62500000", "er:gem:800000", "er:gem:30000", "er:gem:30800", "er:gem:30900",
                    "er:gem:30200", "er:gem:30600", "er:gem:30100",
                ),
            ),
            Chapter(
                "不自带质变的弓类战灰", "Bow Ashes without an Innate Affinity",
                "连续射击接连放箭，贯穿射击能射穿目标，拉满弓偏重单箭威力。宿灵射击会追踪目标，对空射击从上方袭击，箭雨覆盖一片区域。埃贡的猎龙专供大弓。",
                "Barrage fires in quick succession, Through and Through pierces targets and Mighty Shot "
                "emphasizes one arrow. Enchanted Shot tracks a target, Sky Shot attacks from above and Rain of "
                "Arrows covers an area. For a greatbow, look at Igon’s Drake Hunt.",
                (
                    "er:gem:40100", "er:gem:40000", "er:gem:40600", "er:gem:40200", "er:gem:40400", "er:gem:40500",
                    "er:gem:548000",
                ),
            ),
            Chapter(
                "不自带质变的格斗术和调香瓶战灰", "Hand-to-Hand and Perfume Ashes without an Innate Affinity",
                "落叶格斗术自带能蓄力的发劲，换上落叶旋风脚就能连续踢击。调香瓶的四面火花香以自己为中心，串联火花香向前延伸。",
                "Dryleaf Arts starts with the chargeable Palm Blast. Switch to Dryleaf Whirlwind for a series of "
                "kicks. For perfume bottles, Wall of Sparks surrounds you and Rolling Sparks extends ahead. "
                "These Ashes supply a move without adding an affinity.",
                ("er:weapon:60500000", "er:gem:401000", "er:gem:200000", "er:gem:404000", "er:gem:405000"),
            ),
        ),
    ),
    Collection(
        "smithing-bells", "锻造石与矿工铃珠", "Smithing Stones and Miners’ Bell Bearings",
        "长剑用锻造石升到 +25，猎犬长牙用失色锻造石升到 +10。交出矿工铃珠可解锁购买。",
        "The Longsword takes Smithing Stones and Bloodhound's Fang takes Somber Smithing Stones. Check the grade "
        "for your next upgrade and bring the matching bell bearing to the Twin Maiden Husks to restock.",
        (
            Chapter(
                "普通 +1 至 +6 与雷亚卢卡利亚结晶坑道", "Regular +1 to +6 and the First Bell Bearing",
                "长剑升 +1 至 +3 用锻造石【１】，+4 至 +6 用【２】。到雷亚卢卡利亚结晶坑道找锻造石矿工的铃珠【１】，交给孪生老妪就能买这两档石头和崩裂辉石。",
                "The Longsword uses Smithing Stone [1] for +1 to +3 and [2] for +4 to +6. Look for "
                "Smithing-Stone Miner’s Bell Bearing [1] in Raya Lucaria Crystal Tunnel. Give it to the Twin "
                "Maiden Husks to buy both grades and Glintstone Scrap.",
                (
                    "er:goods:8951", "er:goods:10100", "er:goods:10101", "er:weapon:2000000", "er:npc:160000",
                    "er:place:32020", "er:goods:3050",
                ),
            ),
            Chapter(
                "锻造台、铁匠与两条强化路线", "Smithing Table, Smiths and Upgrade Paths",
                "在锻造台强化武器要花锻造石和卢恩。锻造台不能再升时，可找铁匠修古继续强化。普通路线最高 +25，猎犬长牙走失色路线，最高 +10。",
                "Bring stones and runes to the smithing table. Smithing Master Hewg can take your weapon "
                "further. Check the stone type first. Regular upgrades go up to +25. Bloodhound’s Fang uses "
                "Somber stones and tops out at +10.",
                ("er:goods:9131", "er:npc:160200", "er:npc:121300", "er:weapon:8030000"),
            ),
            Chapter(
                "普通 +7 至 +12 与封印坑道", "Regular +7 to +12 and the Sealed Tunnel",
                "普通武器升 +7 至 +9 用锻造石【３】，升 +10 至 +12 用【４】。在封印坑道找锻造石矿工的铃珠【２】，交出后能买这两档石头和爆炸石。",
                "Look in the Sealed Tunnel for Smithing-Stone Miner’s Bell Bearing [2]. It unlocks Smithing "
                "Stones [3] and [4] along with Explosive Stone. Use [3] for +7 to +9 and [4] for +10 to +12 on "
                "the regular path.",
                ("er:goods:8952", "er:goods:10102", "er:goods:10103", "er:place:34120", "er:goods:1830"),
            ),
            Chapter(
                "普通 +13 至 +18 与萨米尔废墟", "Regular +13 to +18 and Zamor Ruins",
                "升 +13 至 +15 用锻造石【５】，升 +16 至 +18 用【６】。在萨米尔废墟附近找锻造石矿工的铃珠【３】，带回给孪生老妪就能买这两档。",
                "Smithing Stone [5] covers +13 to +15 and [6] covers +16 to +18. To restock both, look near "
                "Zamor Ruins for Smithing-Stone Miner’s Bell Bearing [3] and take it to the Twin Maiden Husks.",
                ("er:goods:8953", "er:goods:10104", "er:goods:10105", "er:place:650001"),
            ),
            Chapter(
                "普通 +19 至 +24 与法姆·亚兹拉", "Regular +19 to +24 in Farum Azula",
                "升 +19 至 +21 用锻造石【７】，升 +22 至 +24 用【８】。锻造石矿工的铃珠【４】是逐渐崩毁的法姆·亚兹拉一带的首领奖励，交出后能买这两档石头和遗迹石。",
                "Look for Smithing-Stone Miner’s Bell Bearing [4] among boss rewards in Crumbling Farum Azula. "
                "It unlocks Smithing Stones [7] and [8] plus Ruin Fragment. Use [7] for +19 to +21 and [8] for "
                "+22 to +24.",
                ("er:goods:8954", "er:goods:10106", "er:goods:10107", "er:place:13000", "er:goods:1760"),
            ),
            Chapter(
                "普通 +25 的古龙岩锻造石", "Ancient Dragon Smithing Stone for Regular +25",
                "从 +24 升到 +25 要换古龙岩锻造石。安歇教堂和圣树镇（广场）附近都有拾取线索，耶罗·亚尼斯坑道也能找。若门卫葛托克的店里有售，标价是 20000 卢恩。",
                "For the step from +24 to +25, switch to an Ancient Dragon Smithing Stone. Look around the "
                "Church of Repose or Haligtree Town Plaza, or check Yelough Anix Tunnel. If the stone is "
                "available in Gatekeeper Gostoc’s shop, it costs 20,000 runes.",
                ("er:goods:10140", "er:place:650006", "er:place:150008", "er:place:32110", "er:npc:130200"),
            ),
            Chapter(
                "幽影之地的普通强化材料", "Regular Upgrades in the Realm of Shadow",
                "决斗盾和流纹短剑都能用普通锻造石升到 +24。最后一级的古龙岩锻造石，可在通柱坡中段、泰乌尔锻造遗迹或尖刺山（山顶）附近找。",
                "The Dueling Shield and Smithscript Dagger both reach +25 on the regular path. Look for an "
                "Ancient Dragon Smithing Stone near Pillar Path Waypoint or Taylew’s Ruined Forge. Another lead "
                "is near Jagged Peak Summit.",
                ("er:weapon:62500000", "er:weapon:63500000", "er:place:681002", "er:place:42030", "er:place:685002"),
            ),
            Chapter(
                "失色 +1、+2 与瑟利亚结晶坑道", "Somber +1 to +2 at Sellia Crystal Tunnel",
                "失色锻造石的编号对应强化等级。瑟利亚结晶坑道有失色石矿工的铃珠【１】的线索。交给孪生老妪后，能买失色锻造石【１】、【２】和崩裂辉石。",
                "Somber stone numbers match the upgrade level. Start your search for Somberstone Miner’s Bell "
                "Bearing [1] at Sellia Crystal Tunnel. Give it to the Twin Maiden Husks to buy Somber Smithing "
                "Stones [1] and [2] and Glintstone Scrap.",
                ("er:goods:8955", "er:goods:10160", "er:goods:10161", "er:place:32080"),
            ),
            Chapter(
                "失色 +3、+4 与铁匠伊吉", "Somber +3 to +4 and Smithing Master Iji",
                "亚坛坑道一带能找到失色石矿工的铃珠【２】。交出后能买失色锻造石【３】、【４】和崩解结晶。铁匠伊吉也卖这两档锻造石，标价分别是 4000 和 6000 卢恩。",
                "Look around Altus Tunnel for Somberstone Miner’s Bell Bearing [2]. Hand it over for access to "
                "Somber Smithing Stones [3] and [4] and Cracked Crystal. Check Smithing Master Iji’s stock as "
                "well. His prices for the two stone grades are 4,000 and 6,000 runes respectively.",
                (
                    "er:goods:8956", "er:goods:10162", "er:goods:10163", "er:place:32050", "er:goods:20780",
                    "er:npc:122400",
                ),
            ),
            Chapter(
                "失色 +5、+6 与玛莉卡第一教堂", "Somber +5 to +6 near the First Church of Marika",
                "在玛莉卡第一教堂附近找失色石矿工的铃珠【３】。交给孪生老妪就能买失色锻造石【５】和【６】，从 +4 连升到 +6。",
                "Look near the First Church of Marika for Somberstone Miner’s Bell Bearing [3]. Give it to the "
                "Twin Maiden Husks to buy Somber Smithing Stone [5] for the step from +4 to +5 and [6] for the "
                "next upgrade.",
                ("er:goods:8957", "er:goods:10164", "er:goods:10165", "er:place:650004"),
            ),
            Chapter(
                "失色 +7、+8 与龙卷旁露台", "Somber +7 to +8 near Tempest-Facing Balcony",
                "需要失色锻造石【７】和【８】，可在龙卷旁露台附近找失色石矿工的铃珠【４】。交给孪生老妪后还可购买制作道具用的神殿石。",
                "For Somber Smithing Stones [7] and [8], seek Somberstone Miner’s Bell Bearing [4] near "
                "Tempest-Facing Balcony. The same bearing also adds Sanctuary Stone, a crafting material, to the "
                "Twin Maiden Husks’ wares.",
                ("er:goods:8958", "er:goods:10166", "er:goods:10167", "er:place:130005", "er:goods:20795"),
            ),
            Chapter(
                "失色 +9 与大桥侧边", "Somber +9 at the Great Bridge",
                "在赐福「大桥侧边」附近找失色石矿工的铃珠【５】。交出后能买失色锻造石【９】，把特殊武器从 +8 升到 +9。升 +10 要另找古龙岩失色锻造石。",
                "Look near the grace called Beside the Great Bridge for Somberstone Miner’s Bell Bearing [5]. It "
                "adds Somber Smithing Stone [9] to the shop for the step from +8 to +9. The final upgrade needs "
                "a Somber Ancient Dragon Smithing Stone.",
                ("er:goods:8959", "er:goods:10200", "er:place:130010"),
            ),
            Chapter(
                "失色 +10 的古龙岩失色锻造石", "Somber Ancient Dragon Smithing Stone for +10",
                "畸齿软鞭和黑夜盾升 +10 都需要古龙岩失色锻造石。本篇可在祈祷室附近找，幽影之地可留意艾拉克河洞窟、螺旋塔或尖刺山（中段）附近。",
                "The Tooth Whip and Shield of Night both take a Somber Ancient Dragon Smithing Stone to go from "
                "+9 to +10. Look near the Prayer Room in the base game. In the Realm of Shadow, check around "
                "Ellac River Cave, Spiral Rise or Jagged Peak Mountainside.",
                (
                    "er:goods:10168", "er:weapon:20500000", "er:weapon:21550000", "er:place:150001",
                    "er:place:681000", "er:place:200104", "er:place:685001",
                ),
            ),
            Chapter(
                "矿工铃珠补的石头能做什么", "Crafting with Stones from the Bell Bearings",
                "在制作选单里，１块遗迹石能做１颗虹彩石，放在岔路当记号。"
                "流浪战士的制作笔记【１１】能把３块崩解结晶做成５把结晶飞刀，消耗专注值打出魔力伤害。",
                "Use the Crafting Kit to turn 1 Ruin Fragment into a Rainbow Stone for marking a fork. "
                "Nomadic Warrior’s Cookbook [11] turns 3 Cracked Crystals into 5 Crystal Darts. "
                "They cost FP to throw and deal magic damage.",
                ("er:goods:8500", "er:goods:9113", "er:goods:2020", "er:goods:1740", "er:goods:9322"),
            ),
            Chapter(
                "用神殿石做温热石", "Turning Sanctuary Stones into Warming Stones",
                "失色石矿工的铃珠【４】能补神殿石。拿到流浪战士的制作笔记【１９】后，用神殿石、落叶花和火星蝶各１份做温热石。使用时消耗专注值，站在附近能持续回血。",
                "Somberstone Miner’s Bell Bearing [4] supplies Sanctuary Stones. With Nomadic Warrior’s Cookbook "
                "[19], combine 1 Sanctuary Stone, 1 Erdleaf Flower and 1 Smoldering Butterfly. Spend FP to "
                "place a Warming Stone, then stay near it to recover HP over time.",
                ("er:goods:3310", "er:goods:9307", "er:goods:20680", "er:goods:20802"),
            ),
            Chapter(
                "固定战技的不同路线与陨石杖", "Fixed Skills and Weapons That Cannot Be Upgraded",
                "流纹盾和石鞘剑的战技都固定，流纹盾能沿普通路线升到 +25，石鞘剑走失色路线到 +10。陨石杖无法强化。",
                "A fixed skill alone won’t tell you which stone to buy. The Smithscript Shield and "
                "Stone-Sheathed Sword both have fixed skills. The shield reaches +25 on the regular path, the "
                "sword reaches +10 on the Somber path, and the Meteorite Staff cannot be upgraded at all.",
                ("er:weapon:30510000", "er:weapon:2540000", "er:weapon:33250000"),
            ),
        ),
    ),
)
