"""Normalize explicit comparisons, leaving names and descriptive questions intact."""
from __future__ import annotations

import re
from collections.abc import Collection


_ENGLISH_STATS = {
    "weight": "重量", "weighing": "重量", "weighs": "重量",
    "stamina cost": "精力消耗", "fp cost": "专注值消耗",
    "strength": "力量", "dexterity": "灵巧", "intelligence": "智力",
    "faith": "信仰", "arcane": "感应", "str": "力量", "dex": "灵巧",
    "int": "智力", "fai": "信仰", "arc": "感应",
    "blood loss": "出血", "bleed": "出血", "hemorrhage": "出血",
    "frostbite": "冻伤", "frost": "冻伤", "poison": "中毒",
    "scarlet rot": "猩红腐败", "sleep": "催眠", "madness": "发狂", "death blight": "死诞",
}
_ENGLISH_BOUNDS = {
    "less than": "<", "under": "<", "below": "<", "lower than": "<",
    "more than": ">", "over": ">", "above": ">", "greater than": ">",
    "higher than": ">", "at most": "<=", "no more than": "<=", "up to": "<=",
    "at least": ">=", "no less than": ">=", "equal to": "=", "exactly": "=",
    "between": "介于",
}
_ENGLISH_NOUNS = {
    "weapon": "武器", "shield": "盾牌", "talisman": "护符", "armor": "防具",
    "incantation": "祷告", "sorcery": "魔法", "sorceries": "魔法", "spirit ashes": "骨灰",
    "dagger": "短剑", "straight sword": "直剑", "greatsword": "大剑", "colossal sword": "特大剑",
    "curved sword": "曲剑", "curved greatsword": "大曲剑", "katana": "刀", "twinblade": "双头剑",
    "thrusting sword": "刺剑", "heavy thrusting sword": "重刺剑", "axe": "斧", "greataxe": "大斧",
    "hammer": "锤", "great hammer": "大锤", "flail": "连枷", "spear": "矛", "great spear": "大矛",
    "halberd": "戟", "reaper": "镰刀", "fist": "拳头", "claw": "钩爪", "whip": "软鞭",
    "colossal weapon": "特大武器", "light bow": "小弓", "longbow": "长弓", "bow": "弓",
    "greatbow": "大弓", "crossbow": "弩", "ballista": "弩炮", "glintstone staff": "法杖",
    "sacred seal": "圣印记", "small shield": "小盾", "medium shield": "中盾",
    "greatshield": "大盾", "torch": "火把", "hand-to-hand": "格斗术", "perfume bottle": "调香瓶",
    "thrusting shield": "突刺盾", "throwing blade": "投掷剑", "backhand blade": "反手剑",
    "light greatsword": "轻大剑", "great katana": "大刀", "beast claw": "兽爪",
}


def _alternatives(terms: dict[str, str]) -> str:
    return "|".join(map(re.escape, sorted(terms, key=len, reverse=True)))


_EN_STAT = re.compile(
    rf"\b({_alternatives(_ENGLISH_STATS)})\b"
    r"(?:\s+(?:requirements?|required|build[ -]?up|cost))?(?:\s+(?:is|of))?"
    r"(?=\s*(?:[<>≤≥=]|介于|\d))", re.IGNORECASE,
)
_EN_BOUND = re.compile(rf"\b({_alternatives(_ENGLISH_BOUNDS)})\s+(?=-?\d)", re.IGNORECASE)
_EN_NOUN = re.compile(rf"\b({_alternatives(_ENGLISH_NOUNS)})(s|es)?\b", re.IGNORECASE)
_CN_BUILDUP = re.compile(r"(流血|出血|冰冻|冻伤|中毒|猩红腐败|催眠|睡眠|发狂|癫狂|死诞)(?:积累|累积|累计)")
_FILLER = re.compile(
    r"^\s*(?:请)?(?:帮我|给我|我想|麻烦)?(?:查找|寻找|找|推荐|搜索|查)(?:一)?[把柄面件套个根张支]?"
    r"|(?:本体|原版|黄金树幽影|(?<![a-z])(?:dlc|pve|pvp)(?![a-z])|默认数值|共享数值)"
    r"|\b(?:please|show|list|find|me|any|all|which|what|are|the|with|on|that|have|has|at|in|for|a|an)\b",
    re.IGNORECASE,
)


def plural_class_spans(text: str) -> tuple[tuple[int, int], ...]:
    """A plural noun such as 'Great Katanas' is not a singular proper name."""
    return tuple(m.span() for m in _EN_NOUN.finditer(text) if m[2])


def has_english_target(text: str, targets: Collection[str]) -> bool:
    return any(_ENGLISH_NOUNS[m[1].casefold()] in targets for m in _EN_NOUN.finditer(text))


def starts_english_comparison(text: str) -> bool:
    return _EN_BOUND.match(text.lstrip()) is not None


def normalize_comparisons(text: str) -> str:
    text = _CN_BUILDUP.sub(
        lambda m: {"流血": "出血", "冰冻": "冻伤"}.get(m[1], m[1]) + "积累", text,
    )
    text = re.sub(r"(?<!不)(?<!别)(?<!不要)(?<!不能)超过(?=\s*\d)", "大于", text)
    text = re.sub(r"不到(?=\s*\d)", "小于", text)
    if not re.search(r"[a-zA-Z]", text):
        return text
    text = _EN_BOUND.sub(lambda m: _ENGLISH_BOUNDS[m[1].casefold()], text)
    text = _EN_STAT.sub(lambda m: _ENGLISH_STATS[m[1].casefold()], text)
    if re.search(r"\d", text):
        text = re.sub(r"\b(and|or)\b", lambda m: "和" if m[1].casefold() == "and" else "或", text, flags=re.I)
    return text


def condition_residue(text: str) -> str:
    """Remove only the question frame from an already recognized filter."""
    text = _EN_NOUN.sub(lambda m: _ENGLISH_NOUNS[m[1].casefold()], text)
    text = _FILLER.sub(" ", text)
    return re.sub(r"类(?:武器|盾牌)", "", text).strip(" ，,、。；;?？")
