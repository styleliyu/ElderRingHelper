"""Recognize acquisition clauses before resolving target names and classes."""
from __future__ import annotations

import re


_TRADER = r"(?:(?:the|an?) )?(?:merchants?|vendors?|shops?|stores?|shopkeepers?)"
_FOE = r"(?:(?:the|an?) )?(?:enemies|enemy|mobs?|monsters?)"
_ABILITY = r"(?:可以|能够?|可)?"
_METHODS = {
    "merchant": (
        rf"{_ABILITY}(?:从|向|在)?(?:商人|商店|店铺)(?:处|那里|里|中)?"
        r"(?:有售|(?:在|会|能|可以|可)?(?:出售|售卖|贩卖|卖出?|买到|购[买入得]))|"
        rf"{_ABILITY}(?:从|向)?商人(?:处|那里)|(?:就)?{_ABILITY}(?:买到|买得到|购[买入得])|"
        r"(?:就)?(?:可以|能|可)买(?=的|哪|吗|[?？,， ]|$)|"
        r"售卖|出售|贩卖|有售|(?<!变)卖(?=的)|"
        rf"\b(?:(?:(?:do|does) )?{_TRADER} (?:sells?|offers?|stock(?:s)?)|"
        rf"(?:sold|bought|purchasable|(?:available )?for sale|buy|purchased?)"
        rf"(?: (?:by|at|from|in) {_TRADER})?|from {_TRADER})\b"
    ),
    "enemy_drop": (
        rf"{_ABILITY}(?:击败|打败|从)?(?:敌人|小怪|怪物)(?:后|身上)?(?:会|能|可以)?"
        rf"(?:掉落|刷到|刷出(?:来)?|掉(?=的|哪些|什么|[?？]|$))|{_ABILITY}(?:打怪|刷怪)(?:掉落?|刷到)|"
        rf"\b(?:(?:(?:do|does) )?{_FOE} (?:can )?drops?|"
        rf"(?:dropped by|(?:can )?drops? from) {_FOE})\b"
    ),
    "boss_reward": r"(?:首领|头目|boss)(?:战)?(?:的)?奖励|\bboss rewards?\b",
    "chest": (
        r"(?:打开|开)?(?:宝箱(?!怪)|箱子)(?:里|中)?(?:获得|开出(?:来)?)?|"
        r"\b(?:(?:looted )?from (?:an? |the )?)?chests?\b"
        r"(?!\s+(?:(?:and|or)\s+\w+\s+)?(?:armou?r|pieces?|plates?|slots?|monsters?)\b)"
    ),
    "pickup": (
        rf"(?:地上|地面上?)?{_ABILITY}(?:拾取|捡到|捡取|捡(?=的))|"
        r"\b(?:(?:ground )?pickups?|pick(?:ed)? up)\b"
    ),
    "quest_reward": (
        r"(?:完成)?(?:支线任务|任务|支线)(?:后)?(?:的)?(?:奖励|给的)|"
        r"\b(?:quest rewards?|rewards? for completing (?:a )?quests?)\b"
    ),
    "remembrance_exchange": (
        rf"{_ABILITY}(?:用|以)?追忆(?:交换|兑换|换取)|"
        r"\b(?:remembrance exchanges?|(?:by )?(?:exchanging|trading in) (?:a )?remembrances?)\b"
    ),
}
METHODS = frozenset(_METHODS)
METHOD = re.compile("|".join(f"(?P<{name}>{pattern})" for name, pattern in _METHODS.items()), re.I)
DIRECTIONS = re.compile(
    r"哪里|哪儿|何处|在哪|从哪|找谁|哪(?:位|家|个)(?:商人|商店)|怎么|如何|怎样|\b(?:where|how)\b", re.I,
)
ACQUISITION = re.compile(
    r"获得|获取|捡到|拿到|入手|找得到|买到|掉落|出售|"
    r"\b(?:obtain(?:ed|able)?|acquire[ds]?|get|available|found|buy|sold)\b", re.I,
)
_OFF_TOPIC = re.compile(
    r"剧情|故事|背景设定|为什么|为何|配装|加点|流派|掉落率|掉率|概率|机制|卖给商人|"
    r"\b(?:lore|story|backstory|why|builds?|drop (?:rates?|chances?)|mechanics?)\b", re.I,
)
_OTHER_COST = re.compile(
    r"(?:升级|强化|修理)(?:(?!售价|价格|商店|购买|买到)[^,，。]){0,26}(?:卢恩|盧恩)|"
    r"(?:掉落|奖励)(?:了|多少|约)?\s*[\d,零〇一二两三四五六七八九十百千万]*\s*(?:卢恩|盧恩)|"
    r"\b(?:upgrad(?:e[sd]?|ing)|level(?:l?ing)? up|repair(?:s|ing)?)\b"
    r"(?:(?!sold|price|purchased?|buy)[^,.]){0,38}\brunes?\b|"
    r"\b(?:drops?|rewards?) (?:[\d,]+ )?runes?\b|\brunes? (?:to|for) (?:upgrade|upgrading|level)\b", re.I,
)
_NEGATIVE = re.compile(
    r"(?:不能|无法|不会|没有|无需|不必|不需|并非|排除|(?<!解)除了?|不是|不要|不想要?|未|不|非|别)"
    r"(?:去|向|从|在|位于|靠|通过|由|经由|用|需要)?(?:商人|商店|店铺)?(?:的|里|中|处)?$|"
    r"\b(?:not|cannot|never|no|without|except(?: for)?|exclud(?:e|ing)|outside(?: of)?|"
    r"(?:ca|do|does|is|are|could)n['’]t)"
    r"(?: (?:be|have to|from|by|in|at|the|available|obtained|via|a|any|ones|those)){0,4}$|"
    r"\b(?:(?:do not|don['’]t) (?:show|list|include)|other than)\b[^,;.]{0,50}$", re.I,
)
_UNSUPPORTED = re.compile(
    r"无(?:需)?前置|没有前置|不需要前置|前置(?:条件|要求)?(?:为|是|[:：])|"
    r"(?:击败|打倒|完成).{1,35}(?:之后|以后|才能|方可)|"
    r"\b(?:(?:without|no|do not require|don['’]t require) (?:(?:any|a|the) )?prerequisites?|"
    r"(?:after|without) (?:defeating|killing|completing)|"
    r"if [^,.;]{1,30}quest (?:is|has been) completed)\b", re.I,
)
_ROUTE_FRAME = re.compile(
    rf"{_ABILITY}(?:获得|获取|拿到|入手|找得到)|{_ABILITY}(?:在|从|向|通过|来自)(?=\s)|"
    r"\b(?:(?:i can|can i|could i|can you|you can)(?: (?:get|obtain|find|acquire))?|can be|"
    r"(?:available|acquired|obtained|found|obtainable)(?: (?:as|by|from))?|from)\b", re.I,
)
_SHOP_FRAME = re.compile(
    rf"{_ABILITY}(?:在|从|向)?(?:商店|店铺)(?:里|中)?|"
    rf"\b(?:at |in |from )?{_TRADER}\b(?!['’])", re.I,
)


def off_topic(text: str) -> bool:
    return bool(_OFF_TOPIC.search(text) or _OTHER_COST.search(text))


def excluded(prefix: str, suffix: str) -> bool:
    return bool(_NEGATIVE.search(" ".join(prefix.split())) or re.match(r"\s*(?:以外|之外|除外)", suffix))


def unsupported_prerequisite(text: str) -> bool:
    return _UNSUPPORTED.search(text) is not None


def remove_frame(text: str, *, merchant: bool) -> str:
    if merchant:
        text = _SHOP_FRAME.sub(" ", text)
    text = _ROUTE_FRAME.sub(" ", text)
    text = re.sub(r"(?<=\s)(?:里|内|上|中)(?=的|\s|[?？]|$)", " ", text)
    return re.sub(r"\band\b(?=\s*(?:with\s*)?[?？. ]*$)", " ", text, flags=re.I)
