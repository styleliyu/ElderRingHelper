"""Full moon swordplay, group healing and protective incantations."""

from .topic_collection_model import Chapter, Collection


_SMITHING_STONES = (
    "er:goods:10100", "er:goods:10101", "er:goods:10102", "er:goods:10103", "er:goods:10104", "er:goods:10105",
    "er:goods:10106", "er:goods:10107", "er:goods:10140",
)

_SOMBER_STONES = (
    "er:goods:10160", "er:goods:10161", "er:goods:10162", "er:goods:10163", "er:goods:10164", "er:goods:10165",
    "er:goods:10166", "er:goods:10167", "er:goods:10200", "er:goods:10168",
)


MAGIC_BUILDS: tuple[Collection, ...] = (
    Collection(
        "full-moon-sorceries", "满月魔法与暗月大剑", "Full Moon Sorceries and the Dark Moon Greatsword",
        "先用菈妮的暗月或蕾娜菈的满月降低敌人的魔力减伤率，再换暗月大剑放出月光波。智力还不到 68 时，也能用大剑配亚杜拉的月光剑。",
        "Open with Ranni's Dark Moon or Rennala's Full Moon to lower magic negation, then send out a wave "
        "from the Dark Moon Greatsword. Below 68 Intelligence, try the greatsword with Adula's Moonblade.",
        (
            Chapter(
                "菈妮的暗月和蕾娜菈的满月怎么选", "Ranni's Dark Moon or Rennala's Full Moon",
                "两道魔法各占两格，都能消去途中触碰的魔法，命中后暂时降低对手的魔力减伤率。菈妮的暗月要智力 68、专注值 57。蕾娜菈的满月要智力 70，每次只用 47 点专注值。",
                "Each moon takes two slots, dispels sorceries it touches and temporarily lowers magic "
                "negation on a hit. Ranni's Dark Moon takes 68 Intelligence and 57 FP. Rennala's Full Moon "
                "needs 70 Intelligence but costs only 47 FP.",
                ("er:goods:4361", "er:goods:4360"),
            ),
            Chapter(
                "暗月大剑怎样放出月光波", "Sending Waves from the Dark Moon Greatsword",
                "暗月大剑需力气 16、灵巧 11、智力 38。先发动专用战技「月光剑」，让剑身缠上寒气、提高魔力攻击力，再蓄力重攻击放出月光波。这套动作不占记忆空格。",
                "The sword needs 16 Strength, 11 Dexterity and 38 Intelligence. Activate its unique "
                "Moonlight Greatsword skill to add frost and boost magic attack power. Charge a heavy "
                "attack to release a wave. No spell slot is needed.",
                ("er:weapon:3090000", "er:skill:1008"),
            ),
            Chapter(
                "智力 38 时搭配哪道魔法", "Pairing a Sorcery with the Sword at 38 Intelligence",
                "亚杜拉的月光剑是用手杖施展的一格魔法，需智力 32、专注值 22。它能横扫并射出寒气刀刃。卡利亚辉石杖强化卡利亚剑魔法，要力气 6、灵巧 8、智力 24。",
                "Adula's Moonblade is a one-slot sorcery. At 32 Intelligence, spend 22 FP to sweep a "
                "magical blade and launch a cold projectile. The Carian Glintstone Staff boosts Carian "
                "sword sorceries at 6 Strength, 8 Dexterity and 24 Intelligence.",
                ("er:goods:4431", "er:weapon:33210000", "er:npc:904502601"),
            ),
            Chapter(
                "拿起卡利亚权杖后还差多少智力", "Equipping the Scepter Before Casting a Moon",
                "卡利亚权杖要力气 8、灵巧 10、智力 60，能强化满月魔法。刚够拿权杖时，离暗月还差 8 点智力，离满月还差 10 点。若先换了魔法，达到施法要求后也能用学院辉石杖，它只需力气 6、智力 28。",
                "The Carian Regal Scepter boosts full moon sorceries at 8 Strength, 10 Dexterity and 60 "
                "Intelligence. At that point you are still 8 Intelligence short of Dark Moon and 10 short "
                "of Full Moon. If you choose the spell first, the Academy Glintstone Staff requires 6 "
                "Strength and 28 Intelligence.",
                ("er:weapon:33090000", "er:weapon:33200000"),
            ),
            Chapter(
                "拿手杖时怎样保留大剑战技", "Keeping the Greatsword Skill Available",
                "右手拿大剑、左手拿学院辉石杖时，杖上的「无战技」能让你直接用右手的月光剑。卡利亚权杖自带「转啊转」，能旋转杖身迎击近敌。想用剑技时，先确认当前战技显示的是哪一招。",
                "Put the greatsword on the right and the Academy Glintstone Staff on the left. No Skill "
                "lets you use the sword skill. The Carian Regal Scepter has its own Spinning Weapon for "
                "close quarters. Check the active skill before trying to fire a wave.",
                ("er:skill:10", "er:skill:120"),
            ),
            Chapter(
                "满月女王的追忆换魔法还是权杖", "Trading the Full Moon Queen's Remembrance",
                "打败魔法学院的「满月女王」蕾娜菈后，拿追忆找「解指」恩雅。想学蕾娜菈的满月就换魔法。已有菈妮的暗月，想强化满月魔法就选卡利亚权杖。",
                "After defeating Rennala at Raya Lucaria Academy, take her remembrance to Finger Reader "
                "Enia. Choose Rennala's Full Moon to learn the spell. If you already cast Ranni's Dark "
                "Moon, consider the scepter for its full moon bonus.",
                ("er:goods:2959", "er:npc:120000", "er:place:14000", "er:npc:110200"),
            ),
            Chapter(
                "菈妮的王室钥匙与暗月戒指", "Ranni's Key and the Dark Moon Ring",
                "查菈妮留下的线索时，可从菈妮魔法师塔和安瑟尔河的娇小菈妮读起。拿到被丢弃的王室钥匙后，去雷亚卢卡利亚大书库找装着暗月戒指的宝箱。",
                "Follow Ranni's story from her rise to Miniature Ranni in Ainsel River. Once you have the "
                "Discarded Palace Key, look for the chest holding the Dark Moon Ring in the Raya Lucaria "
                "Grand Library.",
                (
                    "er:npc:110600", "er:place:620043", "er:goods:8146", "er:place:12012", "er:goods:8199",
                    "er:place:140000", "er:goods:8121",
                ),
            ),
            Chapter(
                "到月光祭坛找暗月大剑", "The Greatsword on the Moonlight Altar",
                "暗月大剑的获取线索在月光祭坛一带的玛努斯·瑟利斯大教堂。大剑自带的月光剑直接用战技发动。要施展菈妮的暗月，还得单独学会并记忆这道魔法。",
                "For the sword, look near the Cathedral of Manus Celes on the Moonlight Altar. The weapon "
                "comes with Moonlight Greatsword. Casting Ranni's Dark Moon still requires memorizing the "
                "separate sorcery.",
                ("er:place:62002", "er:place:621001"),
            ),
            Chapter(
                "近身施展蕾菈娜的双月", "Rellana's Twin Moons at Close Range",
                "幽影之地的「蕾菈娜的双月」要智力 72，消耗 47 点专注值，占两格。施法时两轮月亮先后落向地面。对手还在远处时，前面两道飞向目标的月亮更适合起手。",
                "Rellana's Twin Moons in the Realm of Shadow takes 72 Intelligence, 47 FP and two slots. "
                "The moons slam into the ground in succession. At a distance, try one of the two moons "
                "that travel toward your target.",
                ("er:goods:2004320", "er:npc:905300000", "er:place:682002"),
            ),
            Chapter(
                "双月骑士的追忆也能换对剑", "The Other Reward from the Twin Moon Knight",
                "在恩希斯城取得的「双月骑士的追忆」可换双月或蕾菈娜的对剑。对剑要力气 13，灵巧、智力、信仰各 16。摆出月与火的架式，轻攻击放出魔力光波，重攻击用火焰横扫。",
                "The Twin Moon Knight's remembrance from Castle Ensis offers the spell or Rellana's Twin "
                "Blades. The paired swords take 13 Strength and 16 each in Dexterity, Intelligence and "
                "Faith. Follow Moon-and-Fire Stance with a light attack for magic waves or a heavy attack "
                "for fire.",
                ("er:goods:2002903", "er:place:68200", "er:weapon:67520000", "er:skill:5170"),
            ),
            Chapter(
                "三格记忆怎样分给远射和近战", "A Three-Slot Spell Loadout",
                "在赐福给满月或暗月留两格，余下一格带亚杜拉的月光剑。若想省专注值，也可改带智力 15、每发 12 点专注值的辉石冰块。要把三种月亮都带上，需六格。",
                "Reserve two slots for a moon at a site of grace and one for Adula's Moonblade. For "
                "cheaper shots, try Glintstone Icecrag at 15 Intelligence and 12 FP. Carrying all three "
                "moon spells takes six slots.",
                ("er:goods:9101", "er:goods:10030", "er:accessory:1140", "er:goods:4400"),
            ),
            Chapter(
                "智力差一点时的头冠与灵药", "Meeting a Moon's Intelligence Requirement",
                "女王弯月冠和观星少女的传说能提高智力。双贤辉石头罩也能补智力，代价是血量和精力下降。只想暂时补足门槛，可把智力瘤结晶露滴调进灵药。",
                "The Queen's Crescent Crown and Stargazer Heirloom raise Intelligence. The Twinsage "
                "Glintstone Crown also raises it at a cost to HP and stamina. For a temporary boost, mix "
                "the Intelligence-knot Crystal Tear into your Physick.",
                (
                    "er:protector:510000", "er:accessory:1080", "er:protector:830000", "er:goods:250",
                    "er:goods:11023",
                ),
            ),
            Chapter(
                "法阵和灵药怎样增强魔力攻击", "Terra Magica and Magic Damage",
                "魔法之境要智力 20、专注值 20，在法阵内能提高魔法威力。想兼顾剑上的魔力攻击，可选带魔力破露滴。魔力对蝎也能提高魔力攻击力，但会降低减伤率。",
                "Terra Magica takes 20 Intelligence and 20 FP and boosts sorceries cast inside the circle. "
                "The Magic-Shrouding Cracked Tear also suits the sword's magic attack. The Magic Scorpion "
                "Charm trades defense for magic attack power.",
                ("er:goods:4130", "er:goods:11029", "er:accessory:2000"),
            ),
            Chapter(
                "魔法师护符和雪魔女尖帽", "Graven Talismans and the Snow Witch Hat",
                "想提高魔法威力，可以在魔法师球和魔法师块护符之间选。常用辉石冰块时，雪魔女尖帽能强化冰冷魔法。暗月大剑上的月光剑属于战技，选装备时要和手杖施展的魔法分开。",
                "Choose a Graven-School or Graven-Mass Talisman for sorcery power. The Snow Witch Hat "
                "boosts cold sorceries such as Glintstone Icecrag. Keep the greatsword's Moonlight "
                "Greatsword skill separate from spells when choosing gear.",
                ("er:accessory:3000", "er:accessory:3001", "er:protector:1010000"),
            ),
            Chapter(
                "施法和用剑技各怎么省专注值", "Saving FP on Spells or on the Sword Skill",
                "常用满月魔法，可用拉达冈的肖像缩短咏唱，或用源辉石刀降低施法消耗，代价是血量上限下降。若主要靠大剑，卡利亚徽章减少的是发动战技时的专注值消耗。",
                "Radagon Icon shortens spell casts. Primal Glintstone Blade reduces spell costs but lowers "
                "maximum HP. If the sword is your main attack, Carian Filigreed Crest saves FP when "
                "activating its skill.",
                ("er:accessory:3070", "er:accessory:3080", "er:accessory:6020"),
            ),
            Chapter(
                "权杖和两把剑的失色强化", "Somber Stones for the Scepter and Swords",
                "暗月大剑、卡利亚权杖、蕾菈娜的对剑都能升到 +10。失色锻造石【１】至【９】逐级使用，最后一级需要古龙岩失色锻造石。",
                "The Dark Moon Greatsword, Carian Regal Scepter and Rellana's Twin Blades reach +10. Use "
                "the matching Somber Smithing Stone through +9, then a Somber Ancient Dragon Smithing "
                "Stone.",
                _SOMBER_STONES,
            ),
            Chapter(
                "两根辉石杖的普通强化", "Regular Stones for Two Glintstone Staves",
                "卡利亚辉石杖与学院辉石杖用普通锻造石。每档覆盖三级，用到锻造石【８】可升至 +24，最后用古龙岩锻造石升到 +25。",
                "The Carian Glintstone Staff and Academy Glintstone Staff use regular Smithing Stones. "
                "Each grade covers three levels through +24. Finish with an Ancient Dragon Smithing Stone "
                "for +25.",
                _SMITHING_STONES,
            ),
        ),
    ),
    Collection(
        "healing-incantations", "恢复祷告与持续回血", "Healing Incantations and HP Regeneration",
        "自己受伤时可以边走边用紧急恢复。队友在身边，用恢复或大恢复一起补血。队友离得远，换远方之恢复。要守住一处，还可在脚下展开圣域。",
        "Use Urgent Heal on the move, Heal or Great Heal for a group nearby, and Heal from Afar for a "
        "distant ally. When holding a position, set up Holy Ground.",
        (
            Chapter(
                "边走边用紧急恢复", "Urgent Heal on the Move",
                "在赐福给紧急恢复留一格。信仰 8 时，花 16 点专注值就能边走边回少量血。指头圣印记另要力气 4、信仰 10。信仰刚到 8 时，也可用没有能力门槛的癫火圣印记。",
                "Urgent Heal takes one slot and 16 FP at 8 Faith. Cast it while walking for a small heal. "
                "The Finger Seal needs 4 Strength and 10 Faith. At 8 Faith, the Frenzied Flame Seal has no "
                "attribute requirements.",
                ("er:goods:6420", "er:weapon:34000000", "er:weapon:34090000", "er:goods:9101"),
            ),
            Chapter(
                "队友在身边时用恢复或大恢复", "Heal and Great Heal for a Group",
                "自己和身边同伴都缺血时，两道祷告都能照顾到。信仰 12 可以用恢复，每次要 32 点专注值。到信仰 15 可改用大恢复，消耗 45 点。两道都只占一格。",
                "Both spells heal you and nearby allies. Heal costs 32 FP at 12 Faith. Great Heal costs 45 "
                "FP at 15 Faith. Either fits in a single slot.",
                ("er:goods:6421", "er:goods:6422"),
            ),
            Chapter(
                "同样花 45 点，队友离得远怎么办", "Healing a Distant Ally for 45 FP",
                "幽影之地的远方之恢复与大恢复都消耗 45 点专注值。远方之恢复要信仰 18、占一格，能把赐福送向远处，治疗命中处的同伴。可从幽影亚坛的隐者河上游一带查起。",
                "Heal from Afar in the Realm of Shadow costs the same 45 FP as Great Heal. At 18 Faith it "
                "takes one slot and sends healing toward distant allies, taking effect on impact. Look "
                "near Recluses' River Upstream in Scadu Altus.",
                ("er:goods:2006400", "er:place:690017", "er:place:69000"),
            ),
            Chapter(
                "王之恢复补血，王之疗愈解毒", "Lord's Heal and Lord's Aid",
                "王之恢复要信仰 20、专注值 55，为自己和附近同伴补血。王之疗愈要信仰 12、专注值 12，可处理自己和同伴的中毒，也能减轻出血与催眠量表的积累。",
                "Lord's Heal restores HP to you and nearby allies for 55 FP at 20 Faith. Lord's Aid costs "
                "12 FP at 12 Faith. Use it to cure poison and reduce blood loss and sleep buildup for the "
                "group.",
                ("er:goods:6423", "er:goods:6441"),
            ),
            Chapter(
                "找双指祷告书和指头圣印记", "Finding the Prayerbook and Finger Seal",
                "在王城的城寨一楼附近找双指祷告书，交给结缘教堂的米利耶后可学王之恢复与王之疗愈。缺施法用的指头圣印记，可去圆桌厅堂找孪生老妪。",
                "Look for the Two Fingers' Prayerbook near Fortified Manor, First Floor. Give it to Miriel "
                "at the Church of Vows to study Lord's Heal and Lord's Aid. The Twin Maiden Husks at "
                "Roundtable Hold sell the Finger Seal.",
                (
                    "er:goods:8858", "er:place:110008", "er:npc:133000", "er:place:620039", "er:place:11100",
                    "er:npc:160000",
                ),
            ),
            Chapter(
                "赶路时选野兽活力或恩惠赐福", "Regeneration for Yourself or Your Party",
                "独自赶路时，信仰 12 就能花 18 点专注值施展野兽活力，持续回血。准备和队友一起出发，可到米利耶处学恩惠赐福，信仰 24 时用 30 点专注值，让自己和附近同伴慢慢回血。",
                "For solo travel, Bestial Vitality restores HP over time for 18 FP at 12 Faith. For a "
                "party, learn Blessing's Boon from Miriel. It costs 30 FP at 24 Faith and gradually heals "
                "you and nearby allies.",
                ("er:goods:6840", "er:goods:6430"),
            ),
            Chapter(
                "黄金树恩惠和黄金树恢复差在哪里", "Blessing of the Erdtree and Erdtree Heal",
                "黄金树恩惠需信仰 38、专注值 60，给自己和附近同伴持续回血。若想一次补回更多血量，黄金树恢复需信仰 42、专注值 65。两道各占一格。",
                "Blessing of the Erdtree gradually heals you and nearby allies for 60 FP at 38 Faith. For "
                "a large direct heal, Erdtree Heal takes 65 FP at 42 Faith. Each needs one slot.",
                ("er:goods:6431", "er:goods:6424"),
            ),
            Chapter(
                "女王闺阁在王城和灰城各找哪一道", "Two Visits to the Queen's Bedchamber",
                "两道黄金树祷告的线索都指向女王闺阁附近。找黄金树恩惠看王城罗德尔，找黄金树恢复看灰城罗德尔。先确认眼前的罗德尔处在哪一阶段。",
                "Both spells have leads near the Queen's Bedchamber. Look for Blessing of the Erdtree in "
                "Leyndell, Royal Capital and Erdtree Heal in Leyndell, Ashen Capital. Check which version "
                "of the capital you are exploring.",
                ("er:place:110007", "er:place:11000", "er:place:11050"),
            ),
            Chapter(
                "用小黄金树守住一处", "Holding Ground with Minor Erdtree",
                "幽影之地的祷告「小黄金树」要信仰 70、两格记忆和 30 点专注值。在地面召出小树，持续治疗周围同伴。找这道祷告可从隐匿之地的桥边查起。",
                "Minor Erdtree in the Realm of Shadow requires 70 Faith, two slots and 30 FP. Summon the "
                "tree to heal allies in its vicinity over time. Look in the area around Hinterland Bridge.",
                ("er:goods:2006670", "er:place:693002"),
            ),
            Chapter(
                "黄金树圣印记的信仰门槛", "The Erdtree Seal's Faith Requirement",
                "黄金树圣印记要求信仰 40。信仰刚到 38 时，已能用指头圣印记施展黄金树恩惠。双指的传说或信仰瘤结晶露滴可补信仰。找黄金树圣印记可留意牢镇教堂一带。",
                "The Erdtree Seal needs 40 Faith. At 38 Faith, you can already cast Blessing of the "
                "Erdtree with a Finger Seal. The Two Fingers Heirloom or Faith-knot Crystal Tear raises "
                "Faith. Look near Prison Town Church for the Erdtree Seal.",
                ("er:weapon:34070000", "er:accessory:1090", "er:goods:11024", "er:place:160003"),
            ),
            Chapter(
                "两格记忆怎样留给治疗", "A Two-Slot Healing Loadout",
                "一格带大恢复应急，一格带恩惠赐福持续回血。要再加两格的小黄金树，可借记忆石或诺克史黛拉之月扩充。拉达冈的肖像缩短咏唱，祷告粪金龟节省专注值，但会增加承伤。",
                "Pair Great Heal for emergencies with Blessing's Boon for regeneration. Memory Stones and "
                "the Moon of Nokstella help fit the two-slot Minor Erdtree as well. Radagon Icon speeds "
                "casts. The Incantation Scarab trades defense for lower FP costs.",
                ("er:goods:10030", "er:accessory:1140", "er:accessory:3070", "er:protector:1901000"),
            ),
            Chapter(
                "黄铜盾装圣域，神圣绘画盾随身回血", "Holy Ground or the Icon Shield",
                "力气 16 时，可用砥石小刀给黄铜盾装上圣域。发动战技后，范围内的同伴能持续回血并提高防御力。力气到 22 还可选神圣绘画盾，拿着它慢慢回血，盾上自带无战技。",
                "At 16 Strength, fit Holy Ground to a Brass Shield with the Whetstone Knife. Its area "
                "heals allies and increases defense. At 22 Strength, the Icon Shield instead gives gradual "
                "healing while held and comes with No Skill.",
                (
                    "er:weapon:31130000", "er:gem:70200", "er:skill:702", "er:goods:8590",
                    "er:weapon:32140000", "er:skill:10",
                ),
            ),
            Chapter(
                "祈祷一击要打中敌人", "Prayerful Strike Needs a Hit",
                "锤矛和巨星锤都能装祈祷一击，战技打中敌人后自己和身边同伴才能回血。锤矛要力气 12、灵巧 7。巨星锤要力气 22、灵巧 12，平时攻击命中也能给自己回一点血。",
                "Prayerful Strike on a Mace or Great Stars heals you and nearby allies when it connects. "
                "The Mace needs 12 Strength and 7 Dexterity. Great Stars needs 22 and 12. Its regular hits "
                "also restore a little HP to the wielder.",
                ("er:gem:20800", "er:skill:208", "er:weapon:11000000", "er:weapon:12180000"),
            ),
            Chapter(
                "戴护符回血要满足什么条件", "When Healing Talismans Trigger",
                "恩惠露滴护符能慢慢回血，可从神授桥一带查起。掠夺浮雕坠饰要打倒敌人，神皮襁褓看连续攻击，染红凶刀看致命一击。若缺的是专注值，则看恩惠蓝露滴护符。",
                "Look near Divine Bridge for the Blessed Dew Talisman for passive HP recovery. Taker's "
                "Cameo rewards kills, Godskin Swaddling Cloth successive attacks and Assassin's Crimson "
                "Dagger critical hits. Blessed Blue Dew Talisman restores FP instead.",
                (
                    "er:accessory:5020", "er:place:110009", "er:accessory:5030", "er:accessory:5040",
                    "er:accessory:5050", "er:accessory:8000",
                ),
            ),
            Chapter(
                "涌红结晶露滴与涌红枯露滴给谁回血", "Which Crimsonburst Tear Heals Whom",
                "想让自己慢慢回血，在灵药圣杯瓶里选涌红结晶露滴。幽影之地的涌红枯露滴只治疗周围同伴，对自己无效。想直接补血则可选红结晶露滴。",
                "For personal regeneration, mix the Crimsonburst Crystal Tear into your Physick. The DLC "
                "Crimsonburst Dried Tear only heals nearby allies and has no effect on you. Use a Crimson "
                "Crystal Tear for immediate healing.",
                ("er:goods:250", "er:goods:11009", "er:goods:2011010", "er:goods:11002"),
            ),
            Chapter(
                "红蓝圣杯瓶怎样留给施法", "Dividing Flasks Between HP and FP",
                "在赐福用黄金种子增加圣杯瓶使用次数，用圣杯露滴提高恢复量，再给治疗祷告留几次蓝瓶。红种子护符增强红瓶回血，蓝种子护符增强蓝瓶回复专注值。",
                "At a site of grace, use Golden Seeds for more charges and Sacred Tears for greater "
                "recovery. Save some charges for FP. The Crimson Seed Talisman boosts HP from crimson "
                "flasks and the Cerulean Seed Talisman boosts FP from cerulean flasks.",
                (
                    "er:goods:1001", "er:goods:1051", "er:accessory:5000", "er:accessory:5010",
                    "er:goods:10010", "er:goods:10020",
                ),
            ),
            Chapter(
                "温热石和暖阳石的两套材料", "Making Warming Stones and Sunwarmth Stones",
                "备好工具皮袋。流浪战士的第十九本笔记教做温热石，用落叶花、火星蝶、神殿石各 1 份。战场神父的第四本笔记教做暖阳石，改用灵墓碑石、黑火蝶、赐福骨片各 1 份。两种石头都要花专注值，在石头附近可以持续回血。",
                "With the Crafting Kit, use Nomadic Warrior's Cookbook [19] for a Warming Stone from one "
                "Erdleaf Flower, Smoldering Butterfly and Sanctuary Stone. Battlefield Priest's Cookbook "
                "[4] uses one each of Spiritgrave Stone, Black Pyrefly and Blessed Bone Shard for a "
                "Sunwarmth Stone. Both spend FP and heal nearby.",
                (
                    "er:goods:8500", "er:goods:3310", "er:goods:9307", "er:goods:20680", "er:goods:20802",
                    "er:goods:20795", "er:goods:2003310", "er:goods:2009343", "er:goods:2020028",
                    "er:goods:2020006", "er:goods:2020031",
                ),
            ),
            Chapter(
                "癫火石的发狂风险", "The Risk of Frenzyflame Stones",
                "癫火石用 1 颗神殿石和 1 份黄色余火，配方见罹病者的第二本笔记。身怀癫火的人靠近它可以回血，身上没有癫火的人却会累积发狂。给一般队友补血时选温热石。",
                "Frenzyflame Stones use a Sanctuary Stone and a Yellow Ember from the recipe in Frenzied's "
                "Cookbook [2]. Those touched by the flame of frenzy can heal nearby. Others build madness. "
                "For a general party heal, choose a Warming Stone.",
                ("er:goods:3311", "er:goods:9441", "er:goods:20845"),
            ),
            Chapter(
                "指头圣印记、锤和盾的普通锻造石", "Regular Upgrades for the Finger Seal, Hammers and Shield",
                "指头圣印记、锤矛、巨星锤和黄铜盾都用普通锻造石。锻造石【１】到【８】每档管三级，到 +24 后用古龙岩锻造石升到 +25。",
                "The Finger Seal, Mace, Great Stars and Brass Shield use regular Smithing Stones. Each "
                "grade covers three levels through +24. An Ancient Dragon Smithing Stone takes them to "
                "+25.",
                _SMITHING_STONES,
            ),
            Chapter(
                "黄金树圣印记和神圣绘画盾的失色锻造石", "Somber Upgrades for Seals and the Icon Shield",
                "黄金树圣印记、癫火圣印记和神圣绘画盾都走失色强化。前九级按目标等级找同编号的失色锻造石，最后用古龙岩失色锻造石升到 +10。",
                "The Erdtree Seal, Frenzied Flame Seal and Icon Shield use the matching numbered Somber "
                "Smithing Stones through +9, then a Somber Ancient Dragon Smithing Stone for +10.",
                _SOMBER_STONES,
            ),
        ),
    ),
    Collection(
        "golden-vow", "黄金树立誓与强化祷告", "Golden Vow and Protective Incantations",
        "要保留武器原有的战技，可以记忆黄金树立誓。信仰还不到 25，改用短剑上的战技或幽影之地的道具。出发前再看敌人用什么攻击，选一门合适的防护祷告。",
        "Cast Golden Vow to keep your weapon skill. Below 25 Faith, try the skill on a Short Sword or a "
        "crafted vow from the Realm of Shadow. Choose a defensive incantation for the attacks you expect.",
        (
            Chapter(
                "留一格给黄金树立誓", "One Spell Slot for Golden Vow",
                "在赐福记忆黄金树立誓，信仰 25 时用圣印记施展，消耗 47 点专注值。和同伴站在一起再施法，让自己和周围同伴都提高攻击力与防御力，武器上的战技也能保留。",
                "Memorize Golden Vow at a site of grace. Casting it with a sacred seal takes 25 Faith and "
                "47 FP. Gather your party first so the attack and defense boost reaches nearby allies. You "
                "can keep your weapon skill.",
                ("er:goods:6600", "er:goods:9101"),
            ),
            Chapter(
                "哪枚圣印记能施展立誓", "Choosing a Seal for the Vow",
                "有力气 4、信仰 10 就能装备指头圣印记，信仰到 25 即可用它施展黄金树立誓。黄金树圣印记本身要信仰 40。若差一点信仰，可选双指的传说、圣树骑士头盔或信仰瘤结晶露滴。",
                "The Finger Seal needs 4 Strength and 10 Faith and works once you meet Golden Vow's "
                "requirements. The Erdtree Seal itself needs 40 Faith. For extra Faith, try the Two "
                "Fingers Heirloom, Haligtree Knight Helm or Faith-knot Crystal Tear.",
                (
                    "er:weapon:34000000", "er:weapon:34070000", "er:accessory:1090", "er:protector:1820000",
                    "er:goods:11024",
                ),
            ),
            Chapter(
                "把黄金树立誓装在备用短剑上", "Putting Golden Vow on a Spare Short Sword",
                "短剑只要力气 8、灵巧 10。用砥石小刀装上黄金树立誓战灰，会替换这把短剑原有的踢击。发动同名战技就能为自己和附近同伴提高攻防，无需占用记忆空格，也不用拿圣印记。",
                "A Short Sword needs 8 Strength and 10 Dexterity. With the Whetstone Knife, apply the "
                "Golden Vow Ash of War in place of Kick. Use the skill to boost attack and defense for "
                "yourself and nearby allies without a spell slot or seal.",
                ("er:gem:60300", "er:skill:603", "er:weapon:2010000", "er:skill:503", "er:goods:8590"),
            ),
            Chapter(
                "黄金戟自带立誓", "Golden Vow on the Golden Halberd",
                "在宁姆格福击败大树守卫可得黄金戟。它自带黄金树立誓，战技不能替换。单手用戟要力气 30、灵巧 14、信仰 12。只想借用立誓战技时，也可以选择上一节的短剑。",
                "The Tree Sentinel in Limgrave drops the Golden Halberd. Golden Vow is its fixed skill. "
                "One-handed use needs 30 Strength, 14 Dexterity and 12 Faith. The Short Sword above has "
                "lighter requirements if you only want the skill.",
                ("er:weapon:18080000", "er:npc:903251600", "er:place:61000"),
            ),
            Chapter(
                "祷告和战灰分别去哪里找", "Finding the Incantation and the Ash of War",
                "想记忆祷告，去格密尔火山的第一休息站一带查找。想给兵器装战技，查宁姆格福圣人桥一带的战灰掉落。两种都叫黄金树立誓，捡到后可先看物品类别。",
                "For the incantation, look in the area around First Mt. Gelmir Campsite. For the Ash of "
                "War, check enemy drops around Saintsbridge in Limgrave. Both have the same name, so check "
                "the item type.",
                ("er:place:63001", "er:place:631002", "er:place:610015"),
            ),
            Chapter(
                "用赐福骨片和影轮草做立誓道具", "Crafting a Vow with Blessed Bone Shards",
                "幽影之地还有消耗品版黄金树立誓。在「古遗迹下方」一带找战场神父的第三本笔记，备好工具皮袋，用 1 片赐福骨片和 2 朵影轮草做一份。它省下法术空格和战技位置，使用时仍要花专注值。",
                "Look near Ancient Ruins Base for Battlefield Priest's Cookbook [3]. With the Crafting "
                "Kit, use one Blessed Bone Shard and two Shadow Sunflowers per Golden Vow item. It spares "
                "your spell and skill slots but still consumes FP.",
                (
                    "er:goods:2003170", "er:goods:2009339", "er:place:690012", "er:goods:8500",
                    "er:goods:2020031", "er:goods:2020009",
                ),
            ),
            Chapter(
                "赐福骨片和成品的拾取线索", "Looking for Shards and Ready-Made Vows",
                "想多做几份，可在惩罚要塞或幽影城保藏库内区一带找赐福骨片。若缺笔记和材料，幽影城正门广场一带也有立誓道具的拾取线索。",
                "For more Blessed Bone Shards, look around the Fort of Reprimand or the Storehouse, Inner "
                "Section in Shadow Keep. For ready-made vows, check the area around Main Gate Plaza.",
                ("er:place:690009", "er:place:210106", "er:place:210001"),
            ),
            Chapter(
                "没有圣印记时怎样提高攻防", "Alternatives Without a Sacred Seal",
                "老将的军旗要力气 24、灵巧 14，专用战技归于麾下能提升自己和附近同伴的攻防。水母盾要力气 20、灵巧 14，共鸣愤怒侧重提高自己的攻击力。要帮队友也加防御，优先看军旗。",
                "Commander's Standard needs 24 Strength and 14 Dexterity. Rallying Standard boosts attack "
                "and defense for you and nearby allies. Jellyfish Shield takes 20 Strength and 14 "
                "Dexterity. Its Contagious Fury focuses on your own attack power.",
                ("er:weapon:18040000", "er:skill:1010", "er:weapon:32120000", "er:skill:1197"),
            ),
            Chapter(
                "提高自己的物理攻击和火攻", "Boosting Your Physical and Fire Attacks",
                "「火焰啊，赐予我力量！」要信仰 15、专注值 28，占一格，提高自身物理和火属性攻击力。若只想临时增强火攻，可在灵药里调入带火破露滴。对手用火攻击时，换看火防护。",
                "Flame, Grant Me Strength takes 15 Faith, 28 FP and one slot and raises your physical and "
                "fire attack power. A Flame-Shrouding Cracked Tear offers a temporary fire boost. To "
                "defend against fire, look at Flame Fortification instead.",
                ("er:goods:6050", "er:goods:250", "er:goods:11028"),
            ),
            Chapter(
                "信仰 10 时按属性选防护", "Four Fortifications at 10 Faith",
                "火防护、魔力防护、雷防护、圣防护都只要信仰 10，各占一格，消耗 20 点专注值。根据来招的伤害属性选用，例如防魔力伤害选魔力防护。圣防护的获取线索在灵庙原野洞窟附近。",
                "Flame, Magic, Lightning and Divine Fortification each take 10 Faith, one slot and 20 FP. "
                "Match the fortification to the damage type. Look near Tombsward Cave for Divine "
                "Fortification.",
                ("er:goods:6450", "er:goods:6460", "er:goods:6470", "er:goods:6480", "er:place:31020"),
            ),
            Chapter(
                "火焰的庇佑啊与两道群体防护", "Personal and Group Protection at 24 Faith",
                "「火焰的庇佑啊」、黄金魔力防护和黄金雷防护都要信仰 24、专注值 30，各占一格。前者提高自身火属性减伤率，后两道还能保护附近同伴，分别抵挡魔力与雷属性伤害。",
                "Flame, Protect Me, Barrier of Gold and Golden Lightning Fortification each take 24 Faith, "
                "one slot and 30 FP. The fire spell protects you. The magic and lightning options also "
                "protect nearby allies.",
                ("er:goods:6060", "er:goods:6330", "er:goods:7903"),
            ),
            Chapter(
                "三道防护祷告的获取线索", "Where to Look for the Three Defenses",
                "找「火焰的庇佑啊」可从巨人山顶查起。黄金魔力防护的线索在王城东边城墙一带。黄金雷防护则看渐毁野兽墓附近。",
                "Look in the Mountaintops of the Giants for Flame, Protect Me. For Barrier of Gold, check "
                "near East Capital Rampart. For Golden Lightning Fortification, look near Crumbling Beast "
                "Grave in Crumbling Farum Azula.",
                ("er:place:65000", "er:place:110002", "er:place:130003"),
            ),
            Chapter(
                "王之圣防护和黄金树庇佑", "Holy Protection or Broad Elemental Protection",
                "只怕圣属性伤害时，王之圣防护要信仰 27。遇到多种属性攻击时，信仰 35 可选黄金树庇佑，它提高物理以外各属性的减伤率。两道都消耗 30 点专注值，能保护自己和周围同伴。",
                "Lord's Divine Fortification targets holy damage at 27 Faith. Protection of the Erdtree "
                "covers nonphysical damage types at 35 Faith. Both cost 30 FP and protect you and nearby "
                "allies.",
                ("er:goods:6490", "er:goods:6340"),
            ),
            Chapter(
                "黑焰庇佑会减少回血量", "The Healing Cost of Black Flame's Protection",
                "黑焰庇佑要信仰 30、专注值 30，提高自身物理减伤率，同时减少受到的回血效果。若打算频繁治疗，也可把护符栏留给龙徽大盾护符来抵挡物理攻击。",
                "Black Flame's Protection costs 30 FP at 30 Faith. It raises physical damage negation but "
                "reduces healing received. If you expect to heal frequently, consider the Dragoncrest "
                "Greatshield Talisman for physical defense.",
                ("er:goods:6260", "er:accessory:4003"),
            ),
            Chapter(
                "龙雷庇佑和芙柔桑克斯的龙雷", "Dragonbolt Blessing and Dragonbolt of Florissax",
                "龙雷庇佑要信仰 21、专注值 20，能提高异常抵抗，却会降低雷属性减伤率。芙柔桑克斯的龙雷要信仰 52、专注值 35，能为自己和周围同伴提高包括物理在内的减伤率，防御时也有帮助。",
                "Dragonbolt Blessing costs 20 FP at 21 Faith and raises status resistance at a cost to "
                "lightning negation. Dragonbolt of Florissax takes 52 Faith and 35 FP. It improves "
                "negation, including physical, for you and nearby allies and also helps while guarding.",
                ("er:goods:6971", "er:goods:2006910", "er:npc:140600"),
            ),
            Chapter(
                "强化左手盾牌的祷告和油脂", "A Spell or Grease for the Left-Hand Shield",
                "不变盾牌要智力和信仰各 19、专注值 15。左手拿盾，右手拿圣印记。它能加强盾牌对非物理攻击和异常状态的防御。若盾牌能上油，也可用坚盾油脂提高减伤率和防御强度。",
                "Immutable Shield takes 19 Intelligence, 19 Faith and 15 FP. With the seal on the right, "
                "reinforce a left-hand shield against nonphysical attacks and ailments. On shields that "
                "accept coatings, Shield Grease improves damage negation and guard boost.",
                ("er:goods:6740", "er:goods:1690"),
            ),
            Chapter(
                "制作坚盾油脂和振奋香", "Making Shield Grease and Uplifting Aromatic",
                "辉石工匠的第四本笔记教做坚盾油脂，用根脂、结晶木芽和银色泪滴空壳各 1 份。为同伴准备振奋香也要留 1 个银色泪滴空壳，再备调香瓶、亚塔斯花、洞窟苔藓的花苞和亚缇莉亚叶各 1 份。",
                "For Shield Grease, Glintstone Craftsman's Cookbook [4] calls for one Root Resin, Crystal "
                "Bud and Silver Tear Husk. Save another husk for Uplifting Aromatic along with a Perfume "
                "Bottle and one each of Altus Bloom, Budding Cave Moss and Arteria Leaf.",
                (
                    "er:goods:9340", "er:goods:20775", "er:goods:20750", "er:goods:20825", "er:goods:9384",
                    "er:goods:9510", "er:goods:20681", "er:goods:20841", "er:goods:20691",
                ),
            ),
            Chapter(
                "振奋香、珍珠泡状露滴与珍珠硬露滴", "A Single Hit or Continued Protection",
                "按调香师的第一本笔记做出的振奋香会消耗专注值，能提升自己与周围同伴的攻击力，还能大幅减轻一次来袭伤害。调配自己的灵药时，珍珠泡状露滴侧重一次防护，珍珠硬露滴则暂时提高减伤率。",
                "Uplifting Aromatic from Perfumer's Cookbook [1] spends FP to boost attack for you and "
                "nearby allies and greatly reduce damage from one hit. For your own Physick, Opaline "
                "Bubbletear protects against one hit and Opaline Hardtear temporarily raises damage "
                "negation.",
                ("er:goods:3500", "er:goods:11008", "er:goods:11011"),
            ),
            Chapter(
                "施法和用战技立誓的消耗", "Managing Costs for Spells and Skills",
                "黄金树立誓和一门防护祷告一起记忆要留两格。想多带几种防护，可找记忆石。源辉石刀减少施法消耗，却会降低血量上限。若用的是战技版立誓，可选卡利亚徽章减少战技消耗。",
                "Reserve two slots for Golden Vow and one of these fortifications. Memory Stones let you "
                "carry more choices. Primal Glintstone Blade cuts spell costs at a cost to maximum HP. For "
                "the weapon skill, Carian Filigreed Crest reduces skill FP costs.",
                ("er:goods:10030", "er:accessory:3080", "er:accessory:6020"),
            ),
            Chapter(
                "短剑和指头圣印记的锻造石", "Regular Stones for the Short Sword and Finger Seal",
                "短剑和指头圣印记用普通锻造石。锻造石【１】至【８】每档覆盖三级，升到 +24 后，再用古龙岩锻造石升到 +25。",
                "The Short Sword and Finger Seal use regular stones. Each grade covers three levels "
                "through +24, followed by an Ancient Dragon Smithing Stone for +25.",
                _SMITHING_STONES,
            ),
            Chapter(
                "黄金戟、军旗和水母盾的失色锻造石", "Somber Stones for the Halberd, Standard and Shield",
                "黄金戟、老将的军旗、水母盾和黄金树圣印记都能升到 +10。前九级用同编号的失色锻造石，最后一级用古龙岩失色锻造石。",
                "The Golden Halberd, Commander's Standard, Jellyfish Shield and Erdtree Seal reach +10. "
                "Match the Somber Smithing Stone number to each level through +9, then finish with a "
                "Somber Ancient Dragon Smithing Stone.",
                _SOMBER_STONES,
            ),
        ),
    ),
)
