"""Question words and predicates applied only outside resolved entity names."""
from __future__ import annotations

import re


_ACTION = re.compile(
    r"(?:帮我|替我|给我|直接|现在).{0,20}(?:读档|改档|回档|调回.{0,10}存档|还原.{0,8}存档|修改.{0,8}存档"
    r"|换掉存档|改.{0,5}(?:皮肤|贴图|模型)|放进.{0,6}背包|写进.{0,8}背包|装到.{0,8}(?:左手|右手|栏位)|打开我的游戏)"
    r"|\b(?:edit|change|restore|load|roll back|delete|write to)\b.{0,16}\bmy (?:game|save|character|inventory)\b"
    r"|\b(?:move|put|add|spawn|equip)\b.{0,50}\b(?:in(?:to)? my (?:storage|chest|inventory|game)|for me|on my character)\b"
    r"|(?:贴图|皮肤文件).{0,5}(?:改|换)|\b(?:spend|transfer) my (?:runes|items)|\b(?:watch|read|look at|see) my (?:screen|save file|inventory)\b|(?:看|读取|扫描)我的(?:屏幕|存档|背包)"
)
_REFERENCE = re.compile(
    r"刚才(?:看|说|选|提|搜|那)|之前(?:看|说|选|提|搜)的|上一(?:条|把|次|个|页)|刚刚(?:说|看)|上次(?:看|说|提|那)|你列的|前面那|那[一两]?(?:步|个选项|两个)|这件的|那几件|刚刚那"
    r"|\b(?:earlier|previous(?:ly)?|last time|the other one|that one|the one (?:from|i)|the (?:first|second|third) result)\b"
)
_UNBOUND = re.compile(
    r"^(?:如果|要是|假如)?(?:我|你)?(?:要|得|先|把|要不要|需不需要|已经|还没|能不能)*[他她它](?:先|已经|走|给|杀|打|拿|交|救|死)"
    r"|^(?:if |when |should |can |has |have |did |does |do )?(?:he|she|they|him|her)\b"
    r"|^(?:那个|这个|那件|这件).{0,16}(?:谁|[他她它]|给的|在哪)"
    r"|^(?:(?:so )?(?:is|are) )?\d+ (?:enough|sufficient)\b"
    r"|^(?:进|出|到).{0,8}(?:得|要|把).{0,3}(?:他|她|它)(?:先|杀|打|交|干掉)"
    r"|^(?:那|这)(?:个|把|件|条|种|款)?(?:武器|装备|东西|道具|护符|人|技能|战技|法术)?(?:呢|在哪|是什么|怎么拿|怎么用)?[?？。! ]*$"
    r"|^(?:它|他|她|这个|那个|这件|那件|那把)(?:的)?(?:有|是|在|要|能|怎么|多少|什么|还|给|先|到底|会)"
    r"|^(?:where|what|who|how (?:much|heavy|long)) (?:is|are|was|were) (?:it|he|she|that|this|they)\b"
    r"|^(?:how )?(?:can|should|do) i (?:use|wear|equip|buy|sell|upgrade) (?:it|that|this|them)\b"
)
_INCOMPLETE = re.compile(
    r"(?:不超过|低于|高于|小于|大于|至少|最多|超过|不到|>=|<=|[<>]|\b(?:under|over|at least|at most|less than|more than))"
    r"[\s.…?？!！]*(?:$|(?:呃|忘了|记不清))"
)
_LOOKUP = re.compile(
    r"^(?:帮我)?(?:查|搜)(?:一下)?\s*(?:这个|那个)(?:地点|武器|词条|条目|名称)|查词条|找词条|打开.{0,8}(?:页面|词条|图鉴)|(?:词条|图鉴|词典|条目|页面)(?:给我|就行|$)|搜一下|按(?:这个)?名|同名词条|搜.{0,5}(?:名|条|页)"
    r"|\b(?:look ?up|open|pull up|show|find|search|list)\b.{0,24}\b(?:entries|page|listing|entry|name|index)\b"
    r"|\b(?:exact name|exact entry|inventory search|catalog(?:ue)? entry)\b"
)
_RELATED = re.compile(
    r"比较|对比|区别|差别|差异|相比|关系|关联|血缘|家族|父[子亲女]|母[女亲子]|兄[姐妹弟]|同一(?:个|条)?(?:人|身份|任务|东西)|是不是一(?:个|样)|同一件|先(?:打败|击败|打完)|升到(?:满级|[+\d])|谁更|哪[个件把种位]更"
    r"|前置|触发条件|怎么(?:做|合成|制作)|(?:升级|强化|合成|制作|锻造|需要|用|要).{0,10}(?:材料|配方|石头)"
    r"|\b(?:versus|vs|compare|comparison|difference|between|related|relation(?:ship)?|connection|interact|links?|prerequisite|recipe|craft(?:ing)?|ingredients?)\b"
    r"|\b(?:upgrade|improve|forge)\b.{0,32}\b(?:stones?|materials?|from)\b"
)
_ACQUIRE = re.compile(
    r"(?:在哪|哪里|哪儿|何处|哪[个张间片条座]?(?:地图|地区|商人|位置|房|区|路|道|块|小屋)|什么地方|走到|怎么去|如何去|如何前往|入口在哪|去[哪谁]|找谁|谁[给卖掉]|谁会掉|哪[拿找买捡刷]|从哪"
    r"|怎么.{0,5}(?:获得|得到|获取|找|入手|拿|买|刷|捡|解锁)|如何.{0,5}(?:获得|得到|获取|入手|拿|买|刷|解锁)"
    r"|获取|取得|入手|获得(?:方式|方法|途径)|掉落地点|出处|位置|坐标|路线)"
    r"|\b(?:where|location|locate|obtain|acquire|acquisition|which (?:area|part|region|chest|shop|boss)|who (?:do|can) i (?:give|hand|talk)|drop location|drops from|who (?:drops|sells|gives)|"
    r"how (?:do|can|would|to|should)\b.{0,26}(?:get|unlock|buy|find|reach)|pick up|point me (?:to|towards))\b"
)
_DETAIL = re.compile(
    r"(?:多少|多[高大长重远久]|几[级点秒格个]|什么(?:用|属性|战技|技能|效果|类型|种类)|是(?:啥|什么)|有什么|有何|什么样|有什么用"
    r"|效果|作用|数值|属性|招式|战技(?:叫|名)|技能(?:叫|名)|消耗|要求|需求|弱点|抗性|持续|面板|掉什么|有[没无]|会不会|是不是|是否|怎么用|如何用)"
    r"|\b(?:how (?:much|long|many|heavy|fast|far)|what (?:does|damage|stats?|kind|type|skill|effect)|"
    r"requirements?|stats?|weakness(?:es)?|duration|weight|cost|scal(?:ing|es?)|effects?|damage|resistance|how (?:to|do i) use)\b"
)
_COMPARE = re.compile(
    r"<=|>=|[<>≤≥]|(?:不(?:到|超过|[高低少多大][于过])|低于|高于|小于|大于|少于|至少|至多|最多|超过|以内|以上|以下|或更[多少低高])"
    r"|\b(?:under|over|below|above|at (?:most|least)|less than|more than|no (?:more|higher|less) than|up to|cap of|or (?:less|more|higher|lower))\b"
)
_INVERSE = re.compile(
    r"(?:哪些|哪[个些种类把款]|什么|哪一|有没有).{0,20}(?:适用|兼容|适配|可以装|可装|装上|换上|能装|能用|可用|能上|装得下)"
    r"|(?:能装|可以装|适用|能用|装在|配在|适合).{0,8}(?:哪些|哪[种类把个]|什么)"
    r"|\b(?:which|what|list|any)\b.{0,36}\b(?:accept|take|support|allow|can (?:use|equip|take)|compatible with|can i (?:use|equip|put))\b"
)
_LIST = re.compile(
    r"哪些|有(?:什么|没有)|哪[类种]|列出|找[出一几]|筛选?|只[要收选看找]|不要|排除|不含|不带|自带|都能|所有"
    r"|\b(?:any|list|which|what|all|find|show|only|without|exclude|excluding|filter|"
    r"i (?:want|would like|need)|i['’]d like|looking for)\b"
)
_FEATURE = re.compile(
    r"\b[a-es] (?:scaling|rank) (?:in|for)|可(?:以)?(?:换|装|附魔)|出血|中毒|腐败|冻伤|睡眠|自带|质变|掉落|掉的|商店|商人|购买|能买|卖的|重[量不]|属性要求|力量需求"
    r"|\b(?:infus\w+|affinit\w+|bleed|poison|frost|scal(?:e with|ing)|sold|drops?|buy|merchant|shop|weigh\w*|requir\w*)\b"
)
_DESCRIBE = re.compile(
    r"(?:只看得见|看上去|外形|模样|长得|看起来|好像|(?:像|跟).{1,10}似的|像[一只个是把]|像.{1,10}(?:的|一样|似的)|形状|颜色|外观|提到|想找那|物品故事|记得|忘了名|叫(?:啥|什么)|叫什么|类似描述|描述.{0,5}(?:像|写|提))"
    r"|\b(?:looks? like|shaped|resembles?|reminds? me|remember|forgot|called|description|name of|similar to)\b"
)
_NUMBER = re.compile(r"\d+|[一二三四五六七八九十百零两]+|\b(?:one|two|three|four|five|six|seven|eight|nine|ten|twenty|thirty)\b")
_DOMAIN = re.compile(
    r"武器|法术|战技|战灰|法杖|祷告|魔法|出血|消耗|专注|卢恩|精力|属性|抗性|举盾|敌人|地牢|骨灰|护符|戒指|护甲|盔甲|装备|兵器"
    r"|攻击|伤害|掉落|召唤|射程|招式|剑|刀|斧|弓|矛|大盾|头盔|匕首|首领|头目|赐福|褪色|灵巧|灵魂|升级|打败|击败|死后|收集|模组|游戏|剧情"
    r"|\b(?:npc|boss|lore|elden|dlc|talisman|armor|armour|swords?|spells?|weapons?|items?|skills?|ashes|game|mod|runes?|mana|hp|fp|stamina|equip|cast|sorcer\w*|damage|attack|roll|drop|summon|map|knight|shields?|quest|faith|strength|enemies|bleed)\b"
)


def question_cues(text: str) -> frozenset[str]:
    """Return independent signals. A number alone may be an upgrade level."""
    return frozenset(
        key for key, pattern in (
            ("action", _ACTION), ("reference", _REFERENCE), ("pronoun", _UNBOUND),
            ("incomplete", _INCOMPLETE), ("lookup", _LOOKUP), ("relation", _RELATED),
            ("where", _ACQUIRE), ("attribute", _DETAIL), ("bound", _COMPARE),
            ("inverse", _INVERSE), ("list", _LIST), ("feature", _FEATURE),
            ("clue", _DESCRIBE), ("number", _NUMBER), ("domain", _DOMAIN),
        )
        if pattern.search(text)
    )
