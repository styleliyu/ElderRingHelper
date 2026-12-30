# 原版专题导航与复核

[返回 Wiki 总纲](README.md) · [来源边界](SOURCES.md) · [数据口径](DATA.md)

**[原版在线专题](https://rag.still-fantasy.com/ui/?dataset=eldenring#/topic/collections)共 95 篇**，含 81 篇玩法、10 篇主题阅读、4 篇本篇传说收集。追忆兑换表、支线分歧与错过是本机独立索引，另计。下方专题链接可在线打开。两张独立索引使用本机完整库，路径相对于本机阅读页。各批次见[历史基线](#历史基线)。

想把盾掷出去，可以从[盾牌进攻与投掷](https://rag.still-fantasy.com/ui/?dataset=eldenring#/topic/collections?set=shield-offense)找到[流纹盾](https://rag.still-fantasy.com/ui/?dataset=eldenring#/entry/er%3Aweapon%3A30510000)。在词条里打开[流纹武器投掷技巧](https://rag.still-fantasy.com/ui/?dataset=eldenring#/topic/collections?set=throwing-blades&pick=er%3Aweapon%3A30510000)，可对照流纹盾的「飞盘投掷」与流纹斧的跳投。

## 怎样找专题

- [原版首页](https://rag.still-fantasy.com/ui/?dataset=eldenring#/home)的「玩法精选」从可读分组取代表篇目，每页最多三篇。可换到近战兵器、主题阅读或收集一览等分组，翻页后点「本组目录」继续看这一类。追忆兑换表与人物支线按本机索引可用情况单列。多库首页须包含原版，返回时保留来时选库。
- 在首页输入「伤龙斩」可以同时找战技和《大刀与伤龙斩》。专题建议只从当前可见目录的标题、明确别名和标题词组中选取，最多两篇。在本机原版单库勾选部分清单后，首页的「继续收集」可直达首个未勾项。
- 点「全部专题」进入[专题目录](https://rag.still-fantasy.com/ui/?dataset=eldenring#/topic/collections)。可见作者稿件超过四篇时，目录显示搜索框和分类按钮。可按标题、导语、章节名和章节导读查找。本机完整库还可用同版主条名查询。用空格分开多个词时须在同一篇命中，明确的完整主条名各自要在篇内出现。只命中一个具体主条时，点卡片可直接定位。两张索引按标题匹配。选择分类可进一步缩小范围，点「全部」清除关键词和分类。空分类不设按钮。
- [本机原版单库搜索](../../../web/src/search/topic-shortcut.ts)可用「风暴流」「防反流」「法杖怎么选」「发狂怎么解」等问法找专题。「黑焰专题」保留神皮主题阅读，「黑焰祷告专题」进入祷告玩法。普通搜索同时包含本篇和 DLC、未限定词条类型且只命中一篇时，才显示对应的作者专题链接。仅搜名称或按外观搜索时不显示。
- [专题正文](../../../web/src/topics/collections.ts)有多个章节时，可用「在本专题内查找」搜词条，也可选择章节。若全篇有词条名包含关键词，只显示名称命中的词条。否则查章节名和章节导读，显示命中章节下的词条。同时收录本篇和 DLC 词条时可筛范围，有多类词条时可筛类别，箭和弩箭同归「弹药」。有获取记录时也可按方式筛选。条件可以叠加，点「重置」只清空筛选。
- 在本机原版正文展开「清单进度」，可逐条勾选、只看未勾项。进度按版次、专题和主条分别保留，不会添加收藏，也不表示游戏里已经取得。收藏页的「专题清单进度」只列本版有勾选的专题，可直达第一个未勾主条，全部勾完仍能回看。
- 点名称打开词条，也可先预览。玩法篇末的「换个打法」只列同一分类下的其他可见玩法。[页首返回](../../../web/src/topics/page.ts)按来路回到词条、搜索、目录或上一专题，无来路时回首页。从目录进入时只保留一个目录入口。同版返回可恢复筛选、位置和焦点，等待期间主动移走的焦点不会被抢回。

[首页与目录卡片](../../../web/src/home/topics.ts)整张可点，玩法和主题卡附导语，传说名单标「本篇」。[代表图标](../../../web/src/topics/playstyles.ts)取自本专题指定的主条，按同版摘要加载，不依赖第一节的首条。指定主条不在该篇时保留文字入口。图标不单独跳转，也不参与读屏命名。卡片、相关专题和词条内的专题链接不附装饰箭头，返回和上一组、下一组等有方向的操作保留箭头。

## 81 篇玩法导航

[玩法清单](../../../src/elden_rag/application/topic_playstyles.py)按[前端的九个分类](../../../web/src/topics/playstyles.ts)排列。中文筛选按钮依次为近战、战技、异常、远攻、道具、法术、强化、负重、挑战。

| 分类 | 本机专题 | 代表图标 | 可以查什么 |
| --- | --- | --- | --- |
| 近战兵器 | [盾牌进攻与投掷](https://rag.still-fantasy.com/ui/?dataset=eldenring#/topic/collections?set=shield-offense) | 流纹盾 | 举盾撞人、边防边刺或掷盾远攻 |
| 近战兵器 | [软鞭与变形兵器](https://rag.still-fantasy.com/ui/?dataset=eldenring#/topic/collections?set=whip-tricks) | 巨人红发鞭 | 对比火焰舞的横扫和流体锤的下砸 |
| 近战兵器 | [石鞘剑的光暗转换](https://rag.still-fantasy.com/ui/?dataset=eldenring#/topic/collections?set=sheathed-swords) | 石鞘剑 | 光明剑加强圣攻，黑暗剑削弱敌方圣防 |
| 近战兵器 | [双头剑与多段连击](https://rag.still-fantasy.com/ui/?dataset=eldenring#/topic/collections?set=twinblades) | 双头剑 | 血刃乱舞连斩后撤，艾珀莉亚持续命中蓄光 |
| 近战兵器 | [反手剑与死角一击](https://rag.still-fantasy.com/ui/?dataset=eldenring#/topic/collections?set=backhand-blades) | 反手剑 | 死角一击绕过防御，迅斩蓄力突进 |
| 近战兵器 | [兽爪钩爪与突进](https://rag.still-fantasy.com/ui/?dataset=eldenring#/topic/collections?set=beast-claws) | 野兽爪 | 近身扑抓、快速追击或投出黑夜爪 |
| 近战兵器 | [刀与居合](https://rag.still-fantasy.com/ui/?dataset=eldenring#/topic/collections?set=katanas) | 打刀 | 辨认自带居合的刀和可更换的战灰 |
| 近战兵器 | [大刀与伤龙斩](https://rag.still-fantasy.com/ui/?dataset=eldenring#/topic/collections?set=great-katanas) | 猎龙大刀 | 比较蓄力跃斩与连续横扫 |
| 近战兵器 | [轻大剑与单翼架式](https://rag.still-fantasy.com/ui/?dataset=eldenring#/topic/collections?set=light-greatswords) | 仕女剑 | 用单翼架式接三连斩或跳跃突刺 |
| 近战兵器 | [大剑与狮子斩](https://rag.still-fantasy.com/ui/?dataset=eldenring#/topic/collections?set=greatswords-lions-claw) | 大剑 | 区分大剑自带的狮子斩与巨剑可换的战灰 |
| 近战兵器 | [刺剑与贯穿](https://rag.still-fantasy.com/ui/?dataset=eldenring#/topic/collections?set=thrusting-swords) | 细剑 | 查贯穿的适用兵器，分清固定招式和可换战灰 |
| 近战兵器 | [战斧与蓄力重击](https://rag.still-fantasy.com/ui/?dataset=eldenring#/topic/collections?set=charged-axes) | 巨斧 | 查战斧的蓄力用法、斧护符与大刺破露滴 |
| 近战兵器 | [长矛与突击](https://rag.still-fantasy.com/ui/?dataset=eldenring#/topic/collections?set=spears-charge-forth) | 长矛 | 按矛和大矛查看突击的战灰限制 |
| 近战兵器 | [锤与大锤的祈祷一击](https://rag.still-fantasy.com/ui/?dataset=eldenring#/topic/collections?set=hammers-prayerful-strike) | 巨星锤 | 比较巨星锤和大角槌的回血条件 |
| 近战兵器 | [戟与回旋斩](https://rag.still-fantasy.com/ui/?dataset=eldenring#/topic/collections?set=halberds-spinning-slash) | 剑刃戟 | 分清回旋斩与回旋击的追击，辨别固定战技的戟 |
| 近战兵器 | [特大剑与狩猎巨人](https://rag.still-fantasy.com/ui/?dataset=eldenring#/topic/collections?set=colossal-swords-giant-hunt) | 双手巨剑 | 比较五把可换狩猎巨人的特大剑和自带固定追击的武器 |
| 近战兵器 | [特大武器与主教冲锋](https://rag.still-fantasy.com/ui/?dataset=eldenring#/topic/collections?set=colossal-weapons-prelates-charge) | 主教大火槌 | 从冲锋衔接震地，辨认能用普通锻造石但战技固定的兵器 |
| 近战兵器 | [镰刀绕防与剑舞](https://rag.still-fantasy.com/ui/?dataset=eldenring#/topic/collections?set=reapers-sword-dance) | 大镰刀 | 用大镰刀绕防，分清两种光环和展翼镰刀的限制 |
| 近战兵器 | [连枷与回旋锁链](https://rag.still-fantasy.com/ui/?dataset=eldenring#/topic/collections?set=flails-spinning-chain) | 连枷 | 比较回旋锁链、格挡限制与追忆兑换选项 |
| 近战兵器 | [直剑与准备架式](https://rag.still-fantasy.com/ui/?dataset=eldenring#/topic/collections?set=straight-swords-square-off) | 长剑 | 从轻重两种攻击到盾牌搭配，对照固定战技和可换战灰的直剑。 |
| 近战兵器 | [曲剑与连续攻击](https://rag.still-fantasy.com/ui/?dataset=eldenring#/topic/collections?set=curved-swords-successive-hits) | 流水曲剑 | 按曲剑动作和战技选连续攻击装备，另列容易混淆的大曲剑。 |
| 近战兵器 | [短剑与致命一击](https://rag.still-fantasy.com/ui/?dataset=eldenring#/topic/collections?set=daggers-critical-hits) | 慈悲短剑 | 区分短剑类与同名直剑，对照处决装备、左手匕首和胁差。 |
| 战技与身法 | [风暴战技](https://rag.still-fantasy.com/ui/?dataset=eldenring#/topic/collections?set=storm-skills) | 战灰：唤起风暴 | 风暴刃远射，风暴足解围 |
| 战技与身法 | [咆哮战技与重攻击](https://rag.still-fantasy.com/ui/?dataset=eldenring#/topic/collections?set=roars-and-cries) | 战灰：野蛮咆哮 | 战吼让重攻击突进，野蛮咆哮让重攻击连击 |
| 战技与身法 | [拳脚格斗与踢击](https://rag.still-fantasy.com/ui/?dataset=eldenring#/topic/collections?set=kicks-and-fists) | 战灰：落叶旋风脚 | 格斗术自带发劲，也可换成连环旋踢 |
| 战技与身法 | [弹反与处决](https://rag.still-fantasy.com/ui/?dataset=eldenring#/topic/collections?set=parry-counters) | 小圆盾 | 小圆盾格挡出手快，黄金格挡可隔开一段距离 |
| 战技与身法 | [防御反击与盾刺](https://rag.still-fantasy.com/ui/?dataset=eldenring#/topic/collections?set=guard-counters) | 黑铁大锤 | 挡下攻击后接重击，或举盾用矛刺击 |
| 战技与身法 | [跳跃攻击与跳劈](https://rag.still-fantasy.com/ui/?dataset=eldenring#/topic/collections?set=jump-attacks) | 猛禽黑羽 | 用胸甲或钩爪护符加强跳跃攻击 |
| 异常状态 | [猩红腐败武器与祷告](https://rag.still-fantasy.com/ui/?dataset=eldenring#/topic/collections?set=scarlet-rot) | 猩红艾奥尼亚 | 近身用蚁刺细剑，远处用腐败壶或吐息 |
| 异常状态 | [中毒武器与追击战技](https://rag.still-fantasy.com/ui/?dataset=eldenring#/topic/collections?set=poison-in-bloom) | 毒雾 | 比较双吻毒蛾与双刺毒花的追击条件 |
| 异常状态 | [冻伤武器与冰系魔法](https://rag.still-fantasy.com/ui/?dataset=eldenring#/topic/collections?set=frostbite) | 萨米尔冰风暴 | 区分弯刀自带战技和可蓄力的同名魔法 |
| 异常状态 | [出血武器与切腹战灰](https://rag.still-fantasy.com/ui/?dataset=eldenring#/topic/collections?set=blood-loss) | 战灰：切腹 | 打刀换上切腹，或保留居合并选血属性 |
| 远攻与投掷 | [弓弩与箭矢制作](https://rag.still-fantasy.com/ui/?dataset=eldenring#/topic/collections?set=bows-and-crossbows) | 短弓 | 比较兽骨箭和兽骨弩箭的用料 |
| 远攻与投掷 | [流纹武器投掷技巧](https://rag.still-fantasy.com/ui/?dataset=eldenring#/topic/collections?set=throwing-blades) | 战灰：多重投掷 | 短剑连掷、斧头跳投与盾牌飞掷 |
| 远攻与投掷 | [大弓、弩炮与重型弹药](https://rag.still-fantasy.com/ui/?dataset=eldenring#/topic/collections?set=greatbows-and-ballistae) | 壶大炮 | 贯穿射击可穿透一列敌人，拉巴斯大炮让弩炮箭追踪目标 |
| 远攻与投掷 | [箭矢制作与附箭羽](https://rag.still-fantasy.com/ui/?dataset=eldenring#/topic/collections?set=arrow-fletching) | 兽骨箭（附箭羽） | 从成品回查制作笔记、用量和附羽款 |
| 远攻与投掷 | [弩箭制作与连弩备弹](https://rag.still-fantasy.com/ui/?dataset=eldenring#/topic/collections?set=crossbow-bolts) | 兽骨弩箭 | 对照弩箭、弩炮箭、每批产量和店售补给 |
| 道具与召唤 | [调香瓶武器与香药制作](https://rag.still-fantasy.com/ui/?dataset=eldenring#/topic/collections?set=perfume-bottles) | 火花调香瓶 | 反复挥洒的瓶装武器与消耗香药的配方 |
| 道具与召唤 | [骨灰召唤与强化](https://rag.still-fantasy.com/ui/?dataset=eldenring#/topic/collections?set=spirit-summons) | 离群野狼的骨灰 | 按前排防守、远射和牵制选骨灰，再查调灵材料 |
| 道具与召唤 | [投掷壶制作与使用](https://rag.still-fantasy.com/ui/?dataset=eldenring#/topic/collections?set=explosive-pots) | 火焰壶 | 按容器找配方，附绳壶可以投向身后 |
| 道具与召唤 | [武器油脂与附魔](https://rag.still-fantasy.com/ui/?dataset=eldenring#/topic/collections?set=weapon-greases) | 火油脂 | 查普通油脂、附绳款和盾牌油脂的条件与配方 |
| 道具与召唤 | [飞刀、扇形暗器与廓尔喀弯刀](https://rag.still-fantasy.com/ui/?dataset=eldenring#/topic/collections?set=throwing-daggers) | 兽骨飞刀 | 对照制作飞刀和其他投掷道具的取得方式 |
| 道具与召唤 | [解异常苔药与抗性装备](https://rag.still-fantasy.com/ui/?dataset=eldenring#/topic/collections?set=status-boluses) | 腐败苔药 | 区分降低异常量表、解除已发作状态和提高抗性 |
| 道具与召唤 | [肉干、腌制肝与属性防护](https://rag.still-fantasy.com/ui/?dataset=eldenring#/topic/collections?set=defensive-provisions) | 珍珠腌制肝 | 区分肝脏的属性减伤与肉干提高的异常抵抗 |
| 道具与召唤 | [金银鸟爪、卢恩与观察力](https://rag.still-fantasy.com/ui/?dataset=eldenring#/topic/collections?set=pickled-fowl-feet) | 腌制黄金鸟爪 | 分清击败后增加卢恩、命中获卢恩与提高观察力 |
| 魔法与祷告 | [指头魔法与指头武器](https://rag.still-fantasy.com/ui/?dataset=eldenring#/topic/collections?set=finger-sorceries) | 辉石繁指爪 | 辉石指爪远射，守护指头拨开来箭 |
| 魔法与祷告 | [龙飨祷告与龙心脏](https://rag.still-fantasy.com/ui/?dataset=eldenring#/topic/collections?set=dragon-communion) | 龙焰 | 龙心脏换祷告，龙飨印记加强吐息 |
| 魔法与祷告 | [箭雨、星雨与火焰雨](https://rag.still-fantasy.com/ui/?dataset=eldenring#/topic/collections?set=raining-magic) | 创星雨 | 创星雨持续落下，流星雨追踪目标 |
| 魔法与祷告 | [黑夜魔法与隐身](https://rag.still-fantasy.com/ui/?dataset=eldenring#/topic/collections?set=night-sorceries) | 黑夜彗星 | 奇袭魔砾从背后出手，化为无形隐匿身影 |
| 魔法与祷告 | [熔岩魔法与火山官邸](https://rag.still-fantasy.com/ui/?dataset=eldenring#/topic/collections?set=magma-sorceries) | 熔岩球 | 熔岩球命中即爆，滚烫熔岩延迟爆炸 |
| 魔法与祷告 | [黄金律法基本主义祷告](https://rag.still-fantasy.com/ui/?dataset=eldenring#/topic/collections?set=golden-order) | 拉达冈的光环 | 对比折返的光环与向四周展开的光环 |
| 魔法与祷告 | [圣属性与死诞者克制](https://rag.still-fantasy.com/ui/?dataset=eldenring#/topic/collections?set=holy-undead) | 黄金墓碑 | 区分圣属性伤害与阻止死诞者复活的手段 |
| 魔法与祷告 | [灵火与死亡魔法](https://rag.still-fantasy.com/ui/?dataset=eldenring#/topic/collections?set=ghostflame) | 迸发灵火 | 对照迸发灵火与灵火吐息的能力要求 |
| 魔法与祷告 | [野兽祷告与死根](https://rag.still-fantasy.com/ui/?dataset=eldenring#/topic/collections?set=bestial-incantations) | 兽石 | 查死根、野兽祷告和爪痕圣印记，不推断交付次序 |
| 魔法与祷告 | [辉石魔法与学院卷轴](https://rag.still-fantasy.com/ui/?dataset=eldenring#/topic/collections?set=glintstone-sorceries) | 辉石魔砾 | 按卷轴和施法要求选辉石魔法 |
| 魔法与祷告 | [结晶人魔法与结晶杖](https://rag.still-fantasy.com/ui/?dataset=eldenring#/topic/collections?set=crystalian-sorceries) | 爆散结晶 | 核对结晶人魔法与适用法杖 |
| 魔法与祷告 | [满月魔法与暗月大剑](https://rag.still-fantasy.com/ui/?dataset=eldenring#/topic/collections?set=full-moon-sorceries) | 菈妮的暗月 | 区分满月魔法、暗月大剑的战技与同名法术 |
| 魔法与祷告 | [恢复祷告与持续回血](https://rag.still-fantasy.com/ui/?dataset=eldenring#/topic/collections?set=healing-incantations) | 恢复 | 比较范围恢复、持续回血与施法条件 |
| 魔法与祷告 | [黄金树立誓与强化祷告](https://rag.still-fantasy.com/ui/?dataset=eldenring#/topic/collections?set=golden-vow) | 黄金树立誓（祷告） | 分开看祷告、战技、战灰和道具的使用方式 |
| 魔法与祷告 | [法杖与魔法加成](https://rag.still-fantasy.com/ui/?dataset=eldenring#/topic/collections?set=sorcery-staves) | 陨石杖 | 按需求与流派挑选法杖，分清卡利亚辉剑杖和卡利亚辉石杖 |
| 魔法与祷告 | [圣印记与祷告加成](https://rag.still-fantasy.com/ui/?dataset=eldenring#/topic/collections?set=sacred-seals) | 指头圣印记 | 按祷告种类、属性门槛和强化材料选择圣印记 |
| 魔法与祷告 | [癫火祷告与发狂](https://rag.still-fantasy.com/ui/?dataset=eldenring#/topic/collections?set=frenzy-incantations) | 划空癫火 | 区分施法者与受影响对象，按发狂累积、触发条件、理智和补给选装备。 |
| 魔法与祷告 | [黑焰祷告与狩猎神祇](https://rag.still-fantasy.com/ui/?dataset=eldenring#/topic/collections?set=black-flame-incantations) | 黑焰刀刃 | 区分祷告、附魔与战技，对照自带黑焰漩涡的武器和可装战灰的兵器。 |
| 魔法与祷告 | [巨人火焰与火焰祷告](https://rag.still-fantasy.com/ui/?dataset=eldenring#/topic/collections?set=giantsflame-incantations) | 感受巨人火焰吧 | 从祷告书与追忆兑换找招式，核对记忆格、信仰与圣印记。 |
| 魔法与祷告 | [荆棘魔法与施法代价](https://rag.still-fantasy.com/ui/?dataset=eldenring#/topic/collections?set=thorn-sorceries) | 罪恶荆棘 | 按本篇和幽影之地对照四道荆棘魔法的门槛、消耗和施法代价。 |
| 强化与调配 | [灵药调配与结晶露滴](https://rag.still-fantasy.com/ui/?dataset=eldenring#/topic/collections?set=crystal-tears) | 灵药圣杯瓶 | 红蓝露滴恢复血量与专注值，油光露滴配合火攻 |
| 强化与调配 | [砥石刀与质变选择](https://rag.still-fantasy.com/ui/?dataset=eldenring#/topic/collections?set=whetblades) | 砥石小刀 | 按战灰查属性，区分火焰与焰术 |
| 强化与调配 | [锻造石与矿工铃珠](https://rag.still-fantasy.com/ui/?dataset=eldenring#/topic/collections?set=smithing-bells) | 锻造石矿工的铃珠【１】 | 分清普通与失色强化路线，按等级找铃珠 |
| 强化与调配 | [墓地铃兰与灵依墓地铃兰](https://rag.still-fantasy.com/ui/?dataset=eldenring#/topic/collections?set=gloveworts) | 墓地铃兰【１】 | 按骨灰种类选铃兰和铃珠 |
| 强化与调配 | [黄金种子与圣杯露滴](https://rag.still-fantasy.com/ui/?dataset=eldenring#/topic/collections?set=flask-upgrades) | 黄金种子 | 区分提高使用次数和每次恢复量的材料 |
| 强化与调配 | [记忆石与法术槽位](https://rag.still-fantasy.com/ui/?dataset=eldenring#/topic/collections?set=memory-slots) | 记忆石 | 扩充记忆空格并查询占用多格的法术 |
| 强化与调配 | [幽影树碎片与幽影树庇佑](https://rag.still-fantasy.com/ui/?dataset=eldenring#/topic/collections?set=scadutree-blessing) | 幽影树碎片 | 在赐福强化角色，按区域查阅碎片线索和生效范围。 |
| 强化与调配 | [灵灰庇佑能强化谁](https://rag.still-fantasy.com/ui/?dataset=eldenring#/topic/collections?set=revered-spirit-ash) | 灵灰 | 对照灵魂与灵马的强化条件，区分灵灰庇佑和用铃兰强化骨灰。 |
| 负重与生存 | [装备重量与翻滚](https://rag.still-fantasy.com/ui/?dataset=eldenring#/topic/collections?set=equip-load) | 大壶众武护符 | 比较提高负重上限和更换轻装的选择 |
| 负重与生存 | [韧性护符与重甲](https://rag.still-fantasy.com/ui/?dataset=eldenring#/topic/collections?set=poise) | 大山羊护符 | 按重量和强韧度选配重甲与护符 |
| 负重与生存 | [精力恢复与减耗](https://rag.still-fantasy.com/ui/?dataset=eldenring#/topic/collections?set=stamina) | 双首龟护符 | 区分回精速度、精力上限与防御消耗 |
| 负重与生存 | [龙徽护符怎么选](https://rag.still-fantasy.com/ui/?dataset=eldenring#/topic/collections?set=dragoncrest-talismans) | 龙徽大盾护符 | 按物理或属性伤害选减伤护符，区分格挡耗精和受击减伤 |
| 负重与生存 | [异常抵抗护符、盾牌与防具](https://rag.still-fantasy.com/ui/?dataset=eldenring#/topic/collections?set=status-resistance-gear) | 斑斓项链 | 按免疫力、健壮度、理智度和抗死度选择防具与护符 |
| 挑战玩法 | [雷电羊球与翻滚攻击](https://rag.still-fantasy.com/ui/?dataset=eldenring#/topic/collections?set=lightning-ram) | 雷电羊球 | 战技带电连滚，铁棘防具让普通翻滚也能伤敌 |
| 挑战玩法 | [自伤战技与低血量增益](https://rag.still-fantasy.com/ui/?dataset=eldenring#/topic/collections?set=self-damage) | 切腹 | 比较切腹强化、低血量增伤和王骸套装回血 |
| 挑战玩法 | [后撤步攻击与闪避战技](https://rag.still-fantasy.com/ui/?dataset=eldenring#/topic/collections?set=backstep-attacks) | 回击交错树 | 熔炉薄翼护符改善后跃闪避，回击交错树强化后跃攻击 |

## 主题阅读与收集一览

目录中的「主题」可按人物、阵营或装备找线索。例如，战士壶篇讲亚历山大和壶村，投掷壶篇讲容器、制作和投法。查传说物品可选「收集」。名单只认本篇正文的类别与指定档位，其他文字提及“传说”不计，也不读取玩家存档。

| 主题阅读 | 代表图标 |
| --- | --- |
| [古龙雷电祷告与武器](https://rag.still-fantasy.com/ui/?dataset=eldenring#/topic/collections?set=ancient-dragon-lightning) | 古龙雷枪 |
| [卡利亚辉剑与剑术魔法](https://rag.still-fantasy.com/ui/?dataset=eldenring#/topic/collections?set=carian-glintblades) | 魔法辉剑 |
| [神皮黑焰祷告与武器](https://rag.still-fantasy.com/ui/?dataset=eldenring#/topic/collections?set=godskin-black-flame) | 黑焰 |
| [重力魔法与碎星武器](https://rag.still-fantasy.com/ui/?dataset=eldenring#/topic/collections?set=gravity-and-stars) | 岩石球 |
| [癫火祷告与海妲支线](https://rag.still-fantasy.com/ui/?dataset=eldenring#/topic/collections?set=frenzied-flame) | 癫火 |
| [熔炉百相与熔炉骑士装备](https://rag.still-fantasy.com/ui/?dataset=eldenring#/topic/collections?set=aspects-of-the-crucible) | 熔炉百相之角 |
| [托莉娜的催眠与永眠](https://rag.still-fantasy.com/ui/?dataset=eldenring#/topic/collections?set=saint-trinas-sleep) | 托莉娜睡莲 |
| [战士壶亚历山大与壶村](https://rag.still-fantasy.com/ui/?dataset=eldenring#/topic/collections?set=warrior-jars) | 壶头罩 |
| [蒙格温王朝的出血武器与祷告](https://rag.still-fantasy.com/ui/?dataset=eldenring#/topic/collections?set=mohgwyn-bloodboon) | 蒙格温圣矛 |
| [火焰骑士武器与梅瑟莫战技](https://rag.still-fantasy.com/ui/?dataset=eldenring#/topic/collections?set=messmer-fire-knights) | 火焰骑士大剑 |

| 收集一览 | 代表图标 | 本篇名单 |
| --- | --- | ---: |
| [传说武器](https://rag.still-fantasy.com/ui/?dataset=eldenring#/topic/collections?set=legendary-armaments) | 暗月大剑 | 9 件 |
| [传说护符](https://rag.still-fantasy.com/ui/?dataset=eldenring#/topic/collections?set=legendary-talismans) | 龙徽大盾护符 | 8 件 |
| [传说魔法与祷告](https://rag.still-fantasy.com/ui/?dataset=eldenring#/topic/collections?set=legendary-spells) | 彗星亚兹勒 | 7 件 |
| [传说骨灰](https://rag.still-fantasy.com/ui/?dataset=eldenring#/topic/collections?set=legendary-spirit-ashes) | “黑刀”狄希 | 6 件 |

## 作者清单与版本口径

下表按 2026-12-29 的工作树稿件静态统计。[版本清单](../../../config/rag/catalog-release.json)中 `player-v5.eldenring` 的检索库为 `p1-d2fe4baf7e0b5b1e`，详情库为 `p5-41657e2e69d7897f`。实际可见范围仍以当前版次的权限检查为准。

| 作者清单 | 篇数 | 章节 | 引用次数 | 不同主条编号 |
| --- | ---: | ---: | ---: | ---: |
| [玩法导航](../../../src/elden_rag/application/topic_playstyles.py) | 81 | 1,658 | 8,675 | 2,534 |
| [主题阅读](../../../src/elden_rag/application/topic_motifs.py) | 10 | 238 | 1,548 | 1,159 |
| [收集一览](../../../src/elden_rag/application/topic_legendaries.py) | 4 | 13 | 30 | 30 |
| 合计（主条跨篇去重） | 95 | 1,909 | 10,253 | 2,814 |

每个 `chapters[].entries` 成员计一次引用，中英文共用同一组编号。同篇不重复，跨篇可复用。例如流纹盾同时出现在盾牌进攻、流纹投掷、弹反、防御反击和锻造石等篇目。玩法与主题的 `target=0` 表示按题选读，不承诺穷尽。传说名单的 `target` 必须等于该篇主条数。本篇与 DLC 以同版词条摘要的 `is_dlc` 为准，不从编号推断。

## 同节阅读

从[公开专题目录](https://rag.still-fantasy.com/ui/?dataset=eldenring#/topic/collections)进入提供目录导读的原版词条，可在导读下方按章节顺序继续阅读。例如[希德的骨灰](https://rag.still-fantasy.com/ui/?dataset=eldenring#/entry/er%3Agoods%3A2203000)在火焰骑士篇与昆兰的骨灰、两种覆眼膜同节，[王室卷轴](https://rag.still-fantasy.com/ui/?dataset=eldenring#/entry/er%3Agoods%3A8851)在卡利亚篇与卡利亚迅剑、卡利亚大剑和卡利亚贯刺同节。同节只表示导读关联。例如王室卷轴收录辉剑圆阵与卡利亚迅剑，同节的卡利亚大剑和卡利亚贯刺另有来源。掉落、兑换和装备关系也要另查依据。

按来源与目标主条编号组成的有序对去重并排除自身，95 篇稿件可组成 31,182 对同节关系。实际链接仍须通过同版可见性和摘要检查。[交互页](../../../web/src/entry-detail/topic-links.ts)直接展示前两篇入口，从第三篇起收进「更多相关专题」。公开阅读中，带 `catalog_navigation` 的词条才附章节导读与同节链接。若同节摘要缺失，收起该组链接，保留导读。核对名称、类别与顺序时可参考[静态页回归](../../../tests/rag/interfaces/test_seo_entry_reading.py)和[交互页回归](../../../web/src/entry-detail/topic-links.test.ts)。

## 历史基线

- [v0.9.0 交付时](../../releases/v0.9.0/EXECUTION.md)为 12 篇、43 组、145 次引用、144 个不同主条。
- 此后本机 14 篇阶段为 51 组、184 次引用、183 个不同主条，其中本篇 145 个、DLC 38 个。当时只有古兰桑克斯的雷电跨篇重复。每条可直达 1 至 5 个同节主条，共 550 条路径，与 689 条同类推荐重合 29 条，新增 521 条。此前有 154 个主条无法通过同类推荐读到同节内容，其中 5 个没有同类推荐。
- 14 篇阶段曾用 Chromium 检查 320 像素中文、1440 像素英文共 366 个交互页及 1,100 条链接，抽测触摸预览、进入词条和返回原位。常用场景见[浏览器复验](../../../scripts/smoke_wiki_public_reading.py)。这批记录仅覆盖当时的 14 篇。
- 后续本机 32 篇阶段含 18 篇玩法、10 篇主题、4 篇传说收集，共 122 组、427 次引用、411 个不同主条（本篇 305 个、DLC 106 个），可组成 1,196 对同节关系，每个主条有 1 至 8 个同节主条。

- 交接提交 `4812187` 时的 59 篇作者稿共 1,196 章、6,782 次引用、2,560 个不同主条编号，可组成 23,886 对同节关系。

## 主题阅读的复核示例

- [蒙格温王朝的出血武器与祷告](https://rag.still-fantasy.com/ui/?dataset=eldenring#/topic/collections?set=mohgwyn-bloodboon)中，梵雷的花束归在锤类，圣矛归在大矛类，都自带出血积累。自带战技分别为鲜血征收和授血仪式。鲜血君王的追忆可换蒙格温圣矛或祷告授血。立誓布、勋章的线索在湖之利耶尼亚，鲜血君王的欢愉指向王城。王朝庙入口、中段和神人坠眠之茧各有独立地点归属。
- [火焰骑士武器与梅瑟莫战技](https://rag.still-fantasy.com/ui/?dataset=eldenring#/topic/collections?set=messmer-fire-knights)中，昆兰的大剑属于重刺剑，火焰骑士大剑属于特大剑。昆兰的人物和骨灰同名，按主条和类别分别打开。火焰穿刺见于昆兰支线第 2 步的双语指引，缺少已核实的发放条件。火焰枪战灰另有指向幽影城的获取记录。穿刺者的追忆可换「穿刺者矛」或祷告「梅瑟莫的火球」。前者归在大矛类，自带战技「梅瑟莫的强攻」。

[实库回归](../../../tests/rag/application/test_topic_motifs.py)分别读取同版目录分类、装备数值、默认战技、追忆兑换的双向记录、支线文本和地点关系。仅有同名战灰和战技时不推断具体武器能否安装。概述与双语导读、地点参照、任务文字和确切发放条件需分开核实。

## 独立索引

本机可查的两张索引独立计数，均不计入作者稿件总数。追忆兑换表（`#/topic/remembrances`）归入「收集一览」，排在传说名单前，用接肢的追忆作图标。支线分歧与错过（`#/topic/quest-choices`）归入「支线查阅」，筛选按钮为「支线」，用文字入口。兑换表列出有材料依据的 25 份追忆，能直达正文的奖励和仍缺独立记录的定制组合分开计数。玩家是否已满足兑换条件仍须在游戏里核实。

| 数据索引 | `total` 分组数 | `article_total` 去重主条 | `relation_total` 关系数 |
| --- | ---: | ---: | ---: |
| 追忆兑换表 | 25 份追忆 | 50 个奖励主条 | 50 个追忆与奖励主条组合 |
| 支线分歧与错过 | 17 个任务起点 | 14 位角色主条 | 35 条互斥或失败转移 |

## 首页与专题页怎样取数

### 公开阅读

原版具备 `capabilities.reading_collections` 且未启用 `wiki_topics` 时，公开首页、目录和词条反向链接使用 `GET /v1/reading/collections`。检索与详情须同时符合核准版次及文件身份。三类作者专题都须逐篇检查，任一成员不再是同版可列出、可链接的主条，整篇隐藏。响应仅含资料库与版次、专题标识、项目撰写的双语标题与导读、分组、目标数和主条编号。题材可以涉及兑换或支线，公开入口不提供本机兑换表、支线分歧索引或逐件获取记录。

### 本机完整阅读

原版具备 `capabilities.wiki_topics` 且通过本机访问检查时，按下表取数。两张独立索引先用 `client.wikiTopics(signal)` 取摘要，再用返回的 `build_id` 调用 `client.readTopic(id, build_id, signal)`。作者专题从 `client.wikiCollections` 取目录，词条摘要和获取记录须匹配目录版次。切换库或详情版次后舍弃旧结果。模型及校验见 [wiki-topics.ts](../../../web/src/api/wiki-topics.ts)。

| GET 路径 | 返回内容 |
| --- | --- |
| `/v1/topics` | `dataset_id`、详情 `build_id`、按下列顺序排列的两张摘要卡。每张只含 `id`、`availability` 和表中的三个计数，不携带正文或证据原件。 |
| `/v1/topics/remembrances` | 版次、`id=remembrances`、状态、三个计数和完整的 `items[].rewards[].acquisitions[]`。 |
| `/v1/topics/quest-choices` | 版次、`id=quest-choices`、状态、三个计数和完整的 `items[]`，每组含角色、任务、`source` 和 `choices[].target`。 |
| `/v1/topics/quest-choices/items` | 逐条区分获取复核奖励和 Tracker 攻略关联，支持按物品回看步骤和分歧。仅限同版可见且可反查的主条。 |
| `/v1/topics/collections/directory` | 本机原版目录中可见主条的编号和名称，供按关键词交集找专题。与当前目录版次不符时停用主条匹配。 |
| `/v1/topics/collections` | 同版可见的双语导读、`slug`、`target` 和有序章节。每章只列有效主条编号，封面与行内图标复用同版批量摘要。 |
| `/v1/topics/collections/{slug}/acquisitions` | 玩法、主题阅读和传说收集均可按篇请求，须通过同版目录检查并启用 `map_routes` 和详情读取。按章节顺序返回主条、获取方式、地区和获取编号。未知标识或无权限返回 404。 |

公开与本机的两个 `collections` 目录端点都允许单个可选参数 `article`。例如 `?article=er%3Aweapon%3A30510000` 只取含流纹盾的可见专题，供词条反查。重复传参、附加参数或编号格式不符会被拒绝。其余本机专题端点不接受查询参数。

[专题阅读页](../../../web/src/topics/collections.ts)把 `set` 和可选的 `pick` 放在网址的 `#` 之后，分别标识专题和选中主条。作者专题的目录与篇内筛选条件随[同版历史记录](../../../web/src/topics/position.ts)恢复，不写进分享链接。[词条摘要](../../../web/src/api/client.ts)按编号去重，每批最多 100 条，分批回传的资料库与版次都须匹配。

[逐件获取](../../../src/elden_rag/application/topic_collections.py)核对同版正文、记录归属和获取方式。玩法和主题阅读可含战技等没有获取记录的主条，也接受经核对的制作配方编号。其他形态的记录、无编号的未知线索和缺少获取证据的支线推导不生成直达链接。地点提及不能单独证明发放条件。四个传说系列此前核对的 30 件物品有 35 条记录，仅限这四篇。

有记录时，行内列第一条的地区和方式。配方显示「制作」，其余显示「获取」，均定位到同版正文的对应记录。没有可用记录时，玩法和主题条目仍显示类别，传说名单收到空记录时显示「获取方式待补」。公开阅读或本机获取记录批读失败时，仍可读导言、查看类别和打开词条，不显示「制作」或「获取」链接。

[玩法稿件复核](../../../tests/rag/application/test_topic_playstyles.py)检查分组顺序、双语导读、同篇去重和具体词条关系。[接口实库回归](../../../tests/rag/interfaces/test_topic_collections_current.py)用 `ELDEN_RAG_MAP_TEST_ROOT` 指定同版原版双库，可对照目录、主条和逐件获取记录。[公开阅读回归](../../../tests/rag/interfaces/test_reading_collections.py)单独检查目录准入和私有接口隔离。

### 本机索引状态与访问检查

- `available` 表示至少有一个可读组。只有经过筛查的记录才进入计数。
- `empty` 表示已执行读取，结果中没有合格组。无法据此断定游戏里没有相应内容。
- `no_data` 表示该专题缺少可用能力，或目录计算时该专题的读取失败。后两种状态三个计数均为零，详情的 `items` 为空。单个专题读取失败不影响另一张卡。直接读取遇到存储异常或快照变化时返回 503。
- [接口](../../../src/elden_rag/interfaces/wiki_topics.py) 复用 [本机词条访问检查](../../../src/elden_rag/interfaces/entry_access.py)。每次请求检查回环客户端、主机和来源，拒绝代理转发、公网配置、其他库及未批准组合。检索与详情均须符合固定版次和摘要，详情还须引用同一检索基线。无访问资格返回 404，多余参数返回 422，详情服务未就绪返回 503。成功与上述错误均为 `private, no-store`。
- [读取器](../../../src/elden_rag/application/wiki_topics.py) 在单个应用内按同一目录对象、详情仓库、版次、摘要和已验证文件身份复用结果。追忆依赖 `map_routes`，支线依赖 `quest_rewards` 和支线展示开关。每次命中前再次检查能力和专题用途。缓存仅适用于只读快照，不能原地改库或用换文件替代重新挂载。

## 追忆兑换如何从 55 行得到 50 项

| 核对层 | 已验证的范围与差异 |
| --- | --- |
| 两份原版数据库 | 按当前构建读取 `acquisitions.acquisition_type = remembrance_exchange`，各有 55 条原始行。两端记录描述同一批获取关系，不相加。 |
| 材料与商店 | 从 25 个追忆实体反查 51 个材料组，再查到 56 条使用这些组的商品。以登记的本机参数和 `b8173e6` 表快照交叉核对。独立的 `OpenTranspositionShop` 区间为 101898 至 101949，实际库存为 101898 至 101948 共 51 行，末号 101949 无商品。51 条均有同一开店者的商户记录。 |
| 排除 5 行 | 9000000 至 9000004 复用了追忆材料组，已落入 55 行，却没有对应的开店区间或商户记录。全部排除，不据此宣称这五把武器可用追忆兑换。 |
| 单列 1 项 | 商店 101932 有售卖依据，装备类型为 5，指向一项定制组合。当前普通获取映射仅覆盖类型 0 至 4，55 行中没有这一条，不能构造获取编号。 |
| 可回跳的成品 | 原始 55 行扣除 5 行，和独立核对的 51 个库存扣除 1 个未映射组合，均得到同一组 50 个获取锚点。 |

[商店证据筛查](../../../src/elden_rag/storage/topic_remembrances.py) 绑定原版参数修订、表修订、用途声明、源记录序号、实际库存范围、材料与费用证据。复用 `is_remembrance_exchange(row)` 时须传入保留来源和要求的原始行，并由调用方检查原版、同版和访问权限。专题另查同版来源登记和两端实体。[分组投影](../../../src/elden_rag/application/topic_remembrances.py) 要求材料本身是可见追忆主条，奖励按主条折叠，保留每个实际成员、获取编号和整组要求。材料、价格或其他条件不能完整解释时整行排除。

- 15 份本篇追忆对应 30 个奖励，10 份 DLC 追忆对应 20 个奖励。按主条类型分为武器 27、祷告 12、魔法 5、战灰 3、护符 2、其他物品 1。范围读取各自主条的 `base`、`dlc` 或 `unknown`，不靠编号猜测。
- 23 组各 2 个成品，`er:goods:2002907` 有 3 个。`er:goods:2002900` 有 1 个成品，另有 `pending_custom_rewards=1`。其余组该字段为 0。待补数只来自有独立核对依据的未映射组合，不通过“每份都应有两件”推算。
- 101932 的材料组 900054 与同店 101933 的材料组 900055 均要求 `er:goods:2002900`。本版另核对定制参数、组件实体、商户来源登记、同材料的 101933 获取锚点及详情构建摘要。只有证据仍匹配且 101932 未映射时才列待补。基础武器和战灰均不作为该组合的独立兑换选项。待补项不进入三个计数，也没有假造的链接。
- 50 个锚点都需对应追忆 1 份，其中 10 项另付卢恩。`requirements[]` 的 `entity_id` 或 `currency=runes` 二选一，`quantity` 保留原数。用 `acquisitions[].member_id` 进入获取章节并按 `acquisition_id` 定位。同组若有多个成员锚点，费用逐个跟随所属锚点，不累加。

## 支线分歧与错过如何回到正文

「步骤物品一览」支持查名称和来源、跳到具体步骤或前序风险。原版现有 7 步共 10 条结构化记录，其中 2 条有独立获取依据，另外 8 条只标为攻略关联物品。正文提及不计入这份索引。

[批量查询](../../../src/elden_rag/storage/topic_quest_choices.py) 只读同一详情版次的可见 `exclusive` 和 `failure`。任务、角色关联、起止步骤及转移均须可见，条件须属于起点，字段证据须能回到本版登记的获准来源。跨任务、缺失端点、重复转移编号、无证据或无可见角色的关系不进入索引。不会从相邻步骤、同名角色或普通转移补一条推测路线。

| 任务范围 | 按任务与起点分组 | 互斥 | 可能错过 |
| --- | ---: | ---: | ---: |
| 本篇 `base_game` | 8 | 10 | 4 |
| DLC `dlc` | 9 | 20 | 1 |

[分组投影](../../../src/elden_rag/application/topic_quest_choices.py) 按 `(quest_id, from_stage_id)` 分组。13 条任务共 17 个起点，其中 1 组关联两位角色，转移只计一次。角色用 `characters[].entity_id` 识别主条并去重，用 `characters[].member_id` 进入支线正文，再按 `quest_id` 和 `source.stage_id` 或 `choices[].target.stage_id` 定位。当前 14 位角色的成员均能回到确切正文，其中 1 位的主条没有该支线，若跳主条会遗漏一条失败路径。成员正文无法定位时须排除相关入口并记录缺口，不能在页面临时拼出步骤。

当前 35 条转移均有双语标签。44 个不同步骤均有双语标题、回顾和下一步，其中 24 个有双语预警。双语字段缺失时为 `null`，不据此推断安全或无风险。步骤文字的 `evidence_level` 为 `guide`，转移为 `reviewed_derivation`，所有步骤的 `script_verification_status` 均为 `unverified`。依据仅覆盖 [已登记的 QuestPath 英中来源、Tracker](../../../config/quest_sources.json) 和本地人工映射。不能据此宣称脚本已证实、判断玩家存档状态或承诺所有失败条件都已收录。

## 更新与撤回

1. 先复核[使用边界](SOURCES.md)，按拟使用版次比对两份数据库的构建号、摘要、基线、来源登记、修订和用途。新增输入或改变用途须重新人工核准。任何测试结果均不授予使用权。
2. 专题增删或改名时，同步标题与章节、[分组和代表图标](../../../web/src/topics/playstyles.ts)、[首页精选](../../../web/src/home/topics.ts)和[搜索入口](../../../web/src/search/topic-shortcut.ts)。核对旧链接仍指向正确专题，图标属于该篇且可用，目录与篇内筛选、换个打法、词条回跳和公开阅读各自符合权限。
3. 追忆更新时从材料组和开店区间两侧独立重算差集，再核对商户、参数、费用和获取编号。若新增定制映射，先取得真实完整成品与获取锚点，更新已绑定的判定和用例，确认同一组合不会同时计入待补与成品。
4. 支线更新时比对原始可见转移与索引，逐个检查成员正文中的任务、起点、目标和转移编号。复核被排除项的来源、可见性及脚本依据。旧的来源名单和版本不得自动沿用到新资料。
5. 权限撤回或证据失效时先停用受影响能力或卸下该版。经授权的维护流程重建并重新挂载后，核对摘要和详情同步移除失效项、旧版响应被拒绝、其他专题仍可独立读取。清理对应私有缓存，不将报告、原始正文或本机路径加入仓库。

## 离线回归

在仓库根目录运行。实库用例复用地图审计的 `ELDEN_RAG_MAP_TEST_ROOT`，指向获准原版 `rag` 与 `detail` 的共同父目录，另需本机已核准的开店表及参数。未设置时跳过实库用例，不能将合成回归记为实库验证。玩法用例只在同版图片清单存在时检查章首图像，代表图标还需按卡片指定的主条另核。

```powershell
uv run --offline --no-sync python -B -m pytest -q `
  tests/rag/storage/test_topic_remembrances.py tests/rag/storage/test_topic_quest_choices.py `
  tests/rag/application/test_topic_remembrances.py tests/rag/application/test_topic_quest_choices.py `
  tests/rag/application/test_topic_playstyles.py tests/rag/application/test_topic_legendaries.py `
  tests/rag/application/test_topic_motifs.py tests/rag/interfaces/test_topic_collections_current.py `
  tests/rag/interfaces/test_reading_collections.py `
  tests/rag/interfaces/test_wiki_topics.py tests/rag/interfaces/test_wiki_topics_current.py `
  tests/rag/interfaces/test_quest_rewards.py tests/rag/storage/test_remembrance_visibility.py `
  tests/rag/test_architecture_boundaries.py --tb=short
npm --prefix web run typecheck
npm --prefix web test -- --run src/api/wiki-topics.test.ts src/api/quest-rewards.test.ts src/api/client.test.ts --maxWorkers=2
npm --prefix web test -- --run src/home/page.test.ts src/topics/collections.test.ts src/search/topic-shortcut.test.ts src/entry-detail/topic-links.test.ts --maxWorkers=1
```

[商店交叉核验](../../../tests/rag/storage/test_topic_remembrances.py) 从本地表核对范围和差集。[支线复核](../../../tests/rag/application/test_topic_quest_choices.py) 比对同版转移与确切成员。[接口实库回归](../../../tests/rag/interfaces/test_wiki_topics_current.py) 使用内存测试客户端逐一检查 50 个获取锚点和 14 位角色的全部相关步骤。逐项详情检查只发生在核验中。接口运行时批量读取两组索引，不打开原始输入文件。
