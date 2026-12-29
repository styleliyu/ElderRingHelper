"""The two blessings at sites of grace in the Realm of Shadow."""

from .topic_collection_model import Chapter, Collection


BLESSINGS: tuple[Collection, ...] = (
    Collection(
        "scadutree-blessing", "幽影树碎片与幽影树庇佑", "Scadutree Fragments and the Scadutree Blessing",
        "在幽影之地，自己打不动敌人、挨一下又掉很多血，可以先找幽影树碎片。除了玛莉卡教堂，米凯拉的十字记号和一些顶着壶的敌人也值得留意。",
        "If you deal little damage and take heavy hits in the Realm of Shadow, look for Scadutree Fragments. "
        "Check churches of Marika, Miquella’s crosses and enemies carrying pots on their heads.",
        (
            Chapter(
                "捡到碎片，回赐福强化自己", "Spend Fragments at a Site of Grace",
                "在赐福打开「幽影之地的庇佑」，选择「幽影树庇佑」。看清这次需要的碎片数再确认。"
                "庇佑能提高自己的攻击力和减伤率，离开幽影之地就不生效。想加强受召唤的灵魂和托雷特，另选「灵灰庇佑」。",
                "At a site of grace, open Shadow Realm Blessing and choose Scadutree Blessing. Check the cost "
                "before confirming. This boosts your attack power and damage negation only in the Realm of Shadow. "
                "Choose Revered Spirit Ash Blessing for summoned spirits and Torrent.",
                (
                    "er:goods:2010000", "er:goods:2009160", "er:mechanic:vanilla-scadutree-blessing",
                    "er:goods:9100",
                ),
            ),
            Chapter(
                "墓地平原先看三处十字记号", "Three Crosses in Gravesite Plain",
                "在墓地平原，三叉口、正门前方和通柱坡的十字记号旁都能捡到碎片。手里有「十字记号地图」或「新的十字记号地图」时，"
                "可以用它们找米凯拉留下的黄金十字记号。到场后，记得查看记号旁的拾取物。",
                "Look beside Three-Path Cross, Main Gate Cross and Pillar Path Cross in Gravesite Plain. "
                "Cross Map and New Cross Map point out Miquella’s golden crosses. When you reach one of these "
                "three, check the ground beside it for a fragment.",
                (
                    "er:place:68000", "er:place:680002", "er:place:680003", "er:place:681001",
                    "er:goods:2008007", "er:goods:2008012",
                ),
            ),
            Chapter(
                "火吻废墟和崖上墓地，留意顶壶的敌人", "Pot Carriers near the Ruins and the Cliffs",
                "火吻废墟东边、崖上道路的终点西南方的墓地，都有顶着壶的敌人能掉落幽影树碎片。"
                "如果只在墓碑之间找地上的拾取物，容易漏掉这两处。",
                "Check east of Scorched Ruins and the graveyard southwest of Cliffroad Terminus. At both "
                "locations a pot carrier can drop a Scadutree Fragment, so check the enemies as well as the ground.",
                ("er:place:680001", "er:place:680004"),
            ),
            Chapter(
                "贝瑞特和恩希斯城，城里也有十字记号", "Crosses inside Belurat and Castle Ensis",
                "「塔之镇」贝瑞特内的十字记号旁能找到碎片。到了恩希斯城，城前营地有碎片可捡，城内关卡的十字记号旁也有。"
                "若已经捡到「恩希斯城十字记号旁的信」，再确认关卡的碎片有没有拾取。",
                "Look beside the cross inside Belurat, Tower Settlement. At Castle Ensis, check the encampment "
                "outside the castle and the cross at Castle Ensis Checkpoint. If you picked up Castle Cross "
                "Message there, check whether you also collected the fragment.",
                (
                    "er:place:20000", "er:place:68200", "er:place:682000", "er:goods:2008027",
                ),
            ),
            Chapter(
                "幽影亚坛，穆斯废墟有三种线索", "Three Leads around Moorth Ruins",
                "到穆斯废墟，先检查十字记号，另有顶壶的敌人会掉碎片。废墟北边的池塘也值得找，留意池塘北端的雕像。"
                "在幽影亚坛别处，可查看大道旁的十字记号和远望幽影树的十字记号。",
                "At Moorth Ruins, check the cross and look for a pot carrier with a fragment. Another pickup "
                "is by the statue at the north end of the pond north of the ruins. Elsewhere in Scadu Altus, "
                "check Highroad Cross and Scaduview Cross.",
                (
                    "er:place:69000", "er:place:690002", "er:place:690000", "er:place:690011",
                ),
            ),
            Chapter(
                "圣战教堂、营地雕像和谷底的祭坛", "Churches, a Camp Statue and an Altar",
                "圣战教堂有碎片可捡，幽影城南边营地里的玛莉卡雕像旁也有。"
                "若已经到了谷底森林，可找赐福「废弃教堂」，检查附近的祭坛。",
                "Check the Church of the Crusade and the statue of Marika in the camp south of Shadow Keep. "
                "In the Abyssal Woods, look at the altar by the Church Ruins site of grace.",
                ("er:place:6904700", "er:place:21000", "er:place:68600", "er:place:686004"),
            ),
            Chapter(
                "幽影城，保藏库和教区分开查", "Storehouse and Church District Pickups",
                "在物种保藏库，四楼的十字记号旁能找到信和碎片。已经到暗室门前的，附近还有碎片可找。"
                "若正在探索幽影城的教区，留意沉水礼拜堂一带。",
                "In the Specimen Storehouse, check the fourth-floor cross for a fragment and Storehouse Cross "
                "Message. Look near Dark Chamber Entrance for another fragment. For the Church District, "
                "check around Sunken Chapel.",
                (
                    "er:place:21010", "er:place:210102", "er:goods:2008030", "er:place:210104",
                    "er:place:21001", "er:place:210007",
                ),
            ),
            Chapter(
                "幽影城后门与老将盖乌斯战后", "Shadow Keep’s Back Gate and Commander Gaius",
                "来到幽影城（后门）附近可检查地上的拾取物。打倒老将盖乌斯后，战场后方的区域还有多枚碎片需要拾取。"
                "离开前先收好，再到赐福看能否继续加强庇佑。",
                "Look for a pickup near Shadow Keep, Back Gate. After defeating Commander Gaius, check the "
                "area beyond the battlefield for several fragments. Collect them before returning to a grace "
                "to check your next blessing upgrade.",
                ("er:place:692001", "er:npc:905000000"),
            ),
            Chapter(
                "青蓝海岸与石棺大洞各有一处十字记号", "Two Crosses on the Coast and in the Fissure",
                "海岸上可去青蓝海岸的十字记号旁捡碎片。进入石棺大洞后，另有大洞的十字记号。"
                "两处都查过了，还可留意艾拉克河下游和尖刺山（中段）附近的拾取物。",
                "Look beside Cerulean Coast Cross on the coast, then check Fissure Cross in Stone Coffin "
                "Fissure. There are also pickups near Ellac River Downstream and Jagged Peak Mountainside.",
                (
                    "er:place:68300", "er:place:683005", "er:place:22000", "er:place:220002",
                    "er:place:683000", "er:place:685001",
                ),
            ),
            Chapter(
                "劳弗古遗迹的十字记号与大楼梯", "The Cross and Grand Stairway in Rauh",
                "在劳弗古遗迹（东方）附近找十字记号，留意碎片和「古遗迹十字记号旁的信」。"
                "古遗迹（大楼梯）一带可查楼梯上方的神殿，神殿镇废墟附近也有碎片可捡。",
                "Near Rauh Ancient Ruins, East, look by the cross for a fragment and Ancient Ruins Cross "
                "Message. Check the temple at the top of the Grand Stairway and the area around Temple Town "
                "Ruins for other pickups.",
                ("er:place:694001", "er:goods:2008028", "er:place:694004", "er:place:690013"),
            ),
            Chapter(
                "艾尼尔·伊利姆，螺旋塔与净身厅前室", "Spiral Rise and Cleansing Chamber Anteroom",
                "到艾尼尔·伊利姆后，可在螺旋塔附近检查十字记号，在净身厅前室附近检查祭坛。"
                "准备继续挑战前，先回赐福确认碎片够不够再升一级。",
                "In Enir-Ilim, check the cross near Spiral Rise and the altar near Cleansing Chamber Anteroom. "
                "Before the next fight, check at a site of grace if you have enough for another level.",
                ("er:place:20010", "er:place:200104", "er:place:200105"),
            ),
        ),
    ),
    Collection(
        "revered-spirit-ash", "灵灰庇佑能强化谁", "Revered Spirit Ash for Summons and Torrent",
        "想让召来的同伴和托雷特在幽影之地更耐打，先去村落和城镇找灵灰。在赐福用灵灰强化庇佑，战斗时用骨灰召唤灵魂。",
        "To help summoned allies and Torrent survive in the Realm of Shadow, look for Revered Spirit Ash "
        "in towns and villages. Spend it at a grace. An individual warrior’s ashes let you summon that ally.",
        (
            Chapter(
                "灵灰用在哪，谁能受益", "Who Receives the Blessing",
                "在赐福打开「幽影之地的庇佑」，选择「灵灰庇佑」，按提示消耗灵灰。"
                "庇佑能加强受召唤灵魂和灵马的攻击力与减伤率，只有在幽影之地才有效。自己挨打掉血太多，另看「幽影树庇佑」。",
                "At a site of grace, open Shadow Realm Blessing, choose Revered Spirit Ash Blessing and spend "
                "the amount shown. This raises attack power and damage negation for summoned spirits and your "
                "steed only in the Realm of Shadow. For your own protection, use Scadutree Blessing.",
                (
                    "er:goods:2010100", "er:goods:2009161", "er:mechanic:vanilla-revered-spirit-ash",
                ),
            ),
            Chapter(
                "在村落里找受供奉的角人", "What to Look For in a Settlement",
                "找灵灰时，留意供奉着角人遗体的地方。墓地平原的置病村有一处雕像，崖上道路的终点以东、"
                "艾拉克河洞窟以东的雕像旁也能捡到灵灰。火吻废墟东南边则可检查俯瞰瀑布的地方。",
                "Watch for shrines to deceased hornsent. In Gravesite Plain, check the statue in Abandoned "
                "Ailing Village and those east of Cliffroad Terminus and east of Ellac River Cave. Southeast "
                "of Scorched Ruins, look for a spot overlooking the waterfall.",
                (
                    "er:place:68000", "er:place:6804400", "er:place:680004", "er:place:681000",
                    "er:place:680001",
                ),
            ),
            Chapter(
                "贝瑞特，雕像旁能捡，桥上也有敌人会掉", "Statues and a Pot Carrier in Belurat",
                "在「塔之镇」贝瑞特，可在入口大厅和树旁的两处雕像前找灵灰。桥上还有顶着壶的敌人会掉灵灰。"
                "打倒神兽舞狮后，别漏看神兽舞台之后的雕像。",
                "In Belurat, Tower Settlement, check the entrance hall statue and the statue by a tree. "
                "A pot carrier on a bridge can also drop Revered Spirit Ash. After the Divine Beast Dancing "
                "Lion fight, look for the statue beyond the Theatre of the Divine Beast.",
                ("er:place:20000", "er:npc:905210000", "er:place:200000"),
            ),
            Chapter(
                "波尼村找灵灰，波尼监牢找米拉", "Bonny Village for Ash and Bonny Gaol for Meera",
                "波尼村附近和安堤废墟能捡到强化庇佑用的灵灰。若想多一个能召唤的同伴，去波尼监牢挑战头目可获得咒剑士米拉。"
                "米拉挥动圆刀，现身就会投入战斗。",
                "Look near Bonny Village and in the Ruins of Unte for Revered Spirit Ash. To add a summon "
                "to your roster, defeat the boss of Bonny Gaol for Curseblade Meera. She attacks as soon as "
                "she appears, wielding circling blades.",
                ("er:place:690003", "er:place:6905300", "er:place:41010", "er:goods:2200000"),
            ),
            Chapter(
                "保藏库七楼，灵灰和希德都能找", "Two Kinds of Ash in the Storehouse",
                "保藏库（七楼）和保藏库（内区）附近都有灵灰。在七楼一带还可找「火焰骑士」希德。"
                "想让同伴挥大剑、用火焰祷告，就在能召唤的地方使用希德的骨灰。灵灰留到赐福再用。",
                "Look near Storehouse, Seventh Floor and Storehouse, Back Section for Revered Spirit Ash. "
                "The seventh floor also holds Fire Knight Hilde’s ashes. Use Hilde’s ashes where summoning "
                "is available for an ally with a greatsword and fire incantations. Save Revered Spirit Ash for a grace.",
                (
                    "er:place:21010", "er:place:210103", "er:place:210106", "er:goods:2203000",
                ),
            ),
            Chapter(
                "劳弗古遗迹，找神殿雕像或留意敌人掉落", "Shrine and Enemy Drops in Rauh",
                "古遗迹（大楼梯）上方的神殿旁可找雕像。劳弗古遗迹（东方）与花蕾教堂（正门口）附近有敌人会掉灵灰。"
                "若是在高架桥的小塔附近捡到蜘蛛蝎的骨灰，那是会在远处现身、用毒尾攻击的召唤同伴。",
                "Check the statue beside the temple above the Grand Stairway. Enemies near Rauh Ancient Ruins, "
                "East and Church of the Bud, Main Entrance can drop Revered Spirit Ash. Spider Scorpion Ashes "
                "near Viaduct Minor Tower summon an ally that appears at a distance and strikes with a venomous tail.",
                (
                    "er:place:694004", "er:place:694001", "er:place:694003", "er:place:694000",
                    "er:goods:2204000",
                ),
            ),
            Chapter(
                "米德拉府邸，大厅和吊灯都要看", "The Hall and Chandelier in Midra’s Manse",
                "府邸大厅附近的大个子拷问官能掉灵灰。到了二楼小房间，留意附近的吊灯，上面也有灵灰可拾取。",
                "A large inquisitor near Manse Hall can drop Revered Spirit Ash. Near the Second Floor Chamber, "
                "look for another pickup on a chandelier.",
                ("er:place:28000", "er:place:280001", "er:place:280003"),
            ),
            Chapter(
                "神之门的拷问官和螺旋塔的骨灰", "Inquisitors at the Gate and near Spiral Rise",
                "艾尼尔·伊利姆的神之门附近有大个子拷问官能掉灵灰。想召唤拷问官，在螺旋塔附近找「拷问官的骨灰」，"
                "能召出两名同伴，一人负责回血，一人会强化自身攻击。想要拿大曲剑的重装同伴，同一带也能找角战士的骨灰。",
                "A large inquisitor near the Gate of Divinity in Enir-Ilim can drop Revered Spirit Ash. For "
                "Inquisitor Ashes, look near Spiral Rise. One of the pair heals and the other boosts their own "
                "attacks. Horned Warrior Ashes in the same area summon an armored fighter with a curved greatsword.",
                (
                    "er:place:20010", "er:place:200100", "er:place:200104", "er:goods:2205000",
                    "er:goods:2214000",
                ),
            ),
            Chapter(
                "加强了庇佑，为什么还不能召唤", "When You Still Cannot Summon",
                "先确认有召魂铃和想用的骨灰。靠近还魂碑，画面左侧出现碑文图案时再试。"
                "同一时间只能召唤一种灵魂，多人联机时无法使用。通常要有足够的专注值，仿身泪滴则会消耗血量。",
                "Check that you have the Spirit Calling Bell and the ashes you want. Look for the monument icon "
                "on the left near a rebirth monument. You can summon one kind at a time, outside multiplayer. "
                "Most summons cost FP. Mimic Tear Ashes cost HP.",
                (
                    "er:goods:8158", "er:goods:9111", "er:goods:9127", "er:goods:207000",
                ),
            ),
            Chapter(
                "想单独强化一份骨灰，就看调灵", "Improving One Summon through Spirit Tuning",
                "如果目标是提升某一份骨灰的强化等级，解锁调灵后到圆桌厅堂找罗德莉卡，也就是初见时的「颓丧的女性」。选中那份骨灰，"
                "按调灵要求准备墓地铃兰或灵依墓地铃兰。手头的灵灰仍用在赐福里的庇佑选单。",
                "To improve a particular summon, visit Roderika at Roundtable Hold after unlocking "
                "spirit tuning. She first appears as the Heartbroken Maiden. "
                "Select the ashes and check whether the upgrade requires Grave Glovewort or Ghost Glovewort. "
                "Spend Revered Spirit Ash through the blessing menu at a grace.",
                (
                    "er:mechanic:vanilla-spirit-summoning", "er:npc:132000", "er:place:11100",
                    "er:goods:10900", "er:goods:10910",
                ),
            ),
            Chapter(
                "只骑托雷特，也用得上灵灰", "The Blessing Also Helps Torrent",
                "即便不带骨灰出战，托雷特在幽影之地也能受益。想加强灵马的减伤率，回赐福用灵灰。"
                "想让托雷特恢复血量，可在骑乘时喂罗亚果干。若已战死，再吹灵马哨笛召回需要消耗一次红露滴圣杯瓶。",
                "Torrent benefits in the Realm of Shadow even if you bring no spirit ashes. Spend Revered Spirit "
                "Ash at a grace for better damage negation. Feed Torrent a Rowa Raisin while riding to heal. "
                "If he dies, calling him back with the Spectral Steed Whistle costs one Crimson Flask charge.",
                ("er:goods:130", "er:goods:9109", "er:goods:810", "er:goods:1001"),
            ),
        ),
    ),
)
