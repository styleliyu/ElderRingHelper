"""Normalize explicit comparisons, leaving names and descriptive questions intact."""
from __future__ import annotations

import re
from collections.abc import Collection


_ATTRIBUTES = {
    "strength": "力量", "dexterity": "灵巧", "intelligence": "智力",
    "faith": "信仰", "arcane": "感应", "str": "力量", "dex": "灵巧",
    "int": "智力", "fai": "信仰", "arc": "感应",
}
_COSTS = {"stamina": "精力消耗", "fp": "专注值消耗", "focus points": "专注值消耗"}
ENGLISH_STATUSES = {
    "blood loss": "出血", "bleed": "出血", "hemorrhage": "出血", "haemorrhage": "出血",
    "frostbite": "冻伤", "frost": "冻伤", "poison": "中毒",
    "scarlet rot": "猩红腐败", "sleep": "催眠", "madness": "发狂", "death blight": "死诞",
}
_ENGLISH_STATS = {
    **_ATTRIBUTES, **ENGLISH_STATUSES,
    "weight": "重量", "weigh": "重量", "weighing": "重量", "weighs": "重量",
    "stamina cost": "精力消耗", "fp cost": "专注值消耗",
}
_ENGLISH_BOUNDS = {
    "less than": "<", "under": "<", "below": "<", "lower than": "<",
    "more than": ">", "over": ">", "above": ">", "greater than": ">",
    "higher than": ">", "at most": "<=", "no more than": "<=", "up to": "<=",
    "at least": ">=", "no less than": ">=", "equal to": "=", "exactly": "=",
    "fewer than": "<", "no fewer than": ">=", "no higher than": "<=", "no lower than": ">=",
    "less than or equal to": "<=", "greater than or equal to": ">=",
    "at or below": "<=", "at or above": ">=",
    "between": "介于", "lighter than": "重量<", "heavier than": "重量>",
    "no heavier than": "重量<=", "no lighter than": "重量>=",
}
_SLOT_PARTS = {
    "head": "头部", "chest": "胸部", "body": "身体", "torso": "躯干",
    "arm": "臂部", "arms": "臂部", "hand": "手部", "hands": "手部",
    "leg": "腿部", "legs": "腿部",
}
_ENGLISH_NOUNS = {
    "weapon": "武器", "shield": "盾牌", "talisman": "护符", "armor": "防具",
    "armour": "防具", "helm": "头盔", "helmet": "头盔", "headgear": "头部", "headpiece": "头部",
    "chestplate": "胸甲", "chest plate": "胸甲", "breastplate": "胸甲", "cuirass": "胸甲",
    "gauntlet": "臂甲", "glove": "手套", "bracer": "护臂", "armguard": "护臂", "vambrace": "护臂",
    "greave": "护腿", "legging": "腿甲", "legwear": "腿部", "boot": "足部", "sabaton": "足部",
    **{f"{part} {term}": slot for part, slot in _SLOT_PARTS.items()
       for term in ("armor", "armour", "piece", "slot")},
    "consumable": "消耗品", "material": "材料", "crafting material": "制作材料",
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
    "great bow": "大弓", "long bow": "长弓", "cross-bow": "弩", "cross bow": "弩",
    "great shield": "大盾", "great sword": "大剑", "light great sword": "轻大剑",
    "curved great sword": "大曲剑", "great axe": "大斧", "hand-to-hand art": "格斗术",
    "staff": "法杖", "staves": "法杖", "glintstone staves": "法杖",
}


def _alternatives(terms: dict[str, str]) -> str:
    return "|".join(map(re.escape, sorted(terms, key=len, reverse=True)))


_EN_STAT = re.compile(
    rf"\b({_alternatives(_ENGLISH_STATS)})\b"
    r"(?:\s+(?:requirements?|required|build[ -]?up|cost))?(?:\s+(?:is|of))?"
    r"(?=\s*(?:[<>≤≥=]|介于|\d))", re.IGNORECASE,
)
_EN_BOUND = re.compile(rf"\b({_alternatives(_ENGLISH_BOUNDS)})\s+(?=-?\d)", re.IGNORECASE)
_NUMBER = r"-?[0-9]+(?:\.[0-9]+)?"
_BOUND = rf"(?:介于\s*{_NUMBER}(?:\s+points?)?\s+and\s+{_NUMBER}|(?:[<>]=?|[≤≥=])\s*{_NUMBER})"
_POINTS_OF = r"\s*(?:points?(?:\s+of)?\s+)?"
_TRAILING_BOUND = re.compile(
    rf"(?<![\d.<>≤≥=])({_NUMBER})(?:\s+(?:points?|units?))?"
    rf"(\s+(?:{_alternatives(_COSTS)}|{_alternatives(_ATTRIBUTES)}))?"
    r"\s+or\s+(less|fewer|more)\b", re.I,
)
_POST_ATTRIBUTE = re.compile(
    rf"(?:\b(?:needs?|needing|requires?|requiring)\s+)?({_BOUND}){_POINTS_OF}({_alternatives(_ATTRIBUTES)})\b"
    r"(?!\s*(?:[<>≤≥=]|介于)|\s+(?:scaling|bonus|damage|gain|resistance|recovery)\b)", re.I,
)
_POST_COST = re.compile(
    rf"\b(?:costs?|costing|consumes?|consuming)\s+({_BOUND}){_POINTS_OF}({_alternatives(_COSTS)})\b"
    r"(?!\s+(?:recovery|regeneration|reduction)\b)", re.I,
)
_POST_STATUS = re.compile(
    rf"(?:\b(?:inflicts?|causes?|applies|apply)\s+)?({_BOUND})\s+({_alternatives(ENGLISH_STATUSES)})"
    r"\s+build[ -]?up\b(?!\s*(?:[<>≤≥=]|介于))", re.I,
)
_POST_WEIGHT = re.compile(
    rf"({_BOUND})\s+(?:in\s+)?weight\b(?!\s*(?:[<>≤≥=]|介于)|\s+(?:reduction|bonus|gain)\b)", re.I,
)
_EN_NOUN = re.compile(rf"\b({_alternatives(_ENGLISH_NOUNS)})(s|es)?\b", re.IGNORECASE)
_PART = rf"\b(?:{_alternatives(_SLOT_PARTS)})\b"
_PARTS = rf"{_PART}(?:\s*(?:,\s*(?:and|or|和|或)?|and|or|和|或|&|/)\s*{_PART})*"
_PART_TOKEN = re.compile(_PART, re.I)
_SHARED_SLOT = re.compile(
    rf"(?P<before>{_PARTS})\s+(?:armou?r(?:\s+(?:pieces?|slots?))?|pieces?|slots?)\b"
    rf"|\barmou?r\s+for\s+(?:the\s+)?(?P<after>{_PARTS})", re.I,
)
_ATTRIBUTE_BONUS = re.compile(rf"(?:{_alternatives(_ATTRIBUTES)}|hp|fp|stamina)\b", re.I)
_CN_BUILDUP = re.compile(
    r"(流血|出血|冰冻|冻伤|中毒|猩红腐败|催眠|睡眠|发狂|癫狂|死诞)\s*(?:积累|累积|累计)(?:值|量)?"
)
_CN_STAT = "|".join(dict.fromkeys(_ATTRIBUTES.values()))
_CN_REQUIREMENT = re.compile(
    rf"({_CN_STAT})\s*(?:需要|需求|要求)(?:值|点数)?|(?:所需|要求|需求)\s*({_CN_STAT})(?:值)?"
)
_CN_COST = re.compile(r"(专注值|精力|耐力|fp)\s*消耗(?:量|值)?|消耗\s*(专注值|精力|耐力|fp)", re.I)
_EN_REQUEST = re.compile(
    r"^\s*(?:please\s+)?(?:(?:can|could|would)\s+you\s+(?:please\s+)?"
    r"(?:show|recommend|list|find|suggest|give)|(?:i(?:\s+am|['’]m)\s+)?looking\s+for|"
    r"are there|is there|do you have|how about|"
    r"i\s+(?:want|need|would like)(?:\s+to\s+(?:find|see))?|recommend|suggest)\b", re.I,
)
_BASE_GAME = re.compile(r"\bbase[ -]game\b", re.I)
_SCOPE_FRAME = re.compile(
    rf"\bonly\s+(?:in\s+)?(?:the\s+)?(?:{_BASE_GAME.pattern}|dlc\b)"
    rf"|{_BASE_GAME.pattern}(?:[ -]only\b)?|\bdlc[ -]only\b", re.I,
)
_FILLER = re.compile(
    r"^\s*(?:请问|请|麻烦)?(?:能|可以)?\s*(?:帮我|帮忙|给我|我想|想)?"
    r"(?:查找|寻找|找找|找|推荐|搜索|列出|列|筛选出?|查|来)(?:一下|下)?"
    r"(?:一些|几个|几种|[几一]?[把柄面件套个根张支款]|[几一][顶双副]|些)?"
    r"|^\s*(?:请问\s*)?(?:都?有哪些|哪些|有(?=\s)|哪几[把柄面件套个根张支款种顶双副])"
    r"|(?:都?有哪些)?[吧呢吗嘛](?=[?？。,， ]*$)"
    r"|(?:(?:只看|仅看|仅限|仅|只要)\s*)?(?:本体|原版|黄金树幽影|(?<![a-z])dlc(?![a-z]))(?:限定|里|中|内)?(?:有哪些)?"
    r"|(?<![a-z])(?:默认\s*)?(?:pve|pvp)(?![a-z])|默认数值|共享数值|\b(?:using )?shared stats?\b"
    r"|\b(?:please|show|list|find|me|any|all|which|what|are|is|the|with|on|that|have|has|at|in|for|a|an)\b",
    re.IGNORECASE,
)


def plural_class_spans(text: str) -> tuple[tuple[int, int], ...]:
    """A plural noun such as 'Great Katanas' is not a singular proper name."""
    return tuple(m.span() for m in _EN_NOUN.finditer(text)
                 if m[2] or m[1].casefold() in {"staves", "glintstone staves", "sorceries", "spirit ashes"})


def starts_class_name(text: str, position: int) -> bool:
    """Preserve the adjectives in class names like Heavy Thrusting Swords and Sacred Seals."""
    return _EN_NOUN.match(text, position) is not None


def has_english_target(text: str, targets: Collection[str]) -> bool:
    return any(_ENGLISH_NOUNS[m[1].casefold()] in targets for m in _EN_NOUN.finditer(text))


def adjacent_english_equipment(before: str, after: str, targets: Collection[str]) -> bool:
    if _ATTRIBUTE_BONUS.match(after):
        return False
    right = _EN_NOUN.match(after)
    if right and _ENGLISH_NOUNS[right[1].casefold()] in targets:
        return True
    return any(m.end() == len(before) and _ENGLISH_NOUNS[m[1].casefold()] in targets
               for m in _EN_NOUN.finditer(before))


def starts_english_comparison(text: str) -> bool:
    return _EN_BOUND.match(text.lstrip()) is not None


def normalize_comparisons(text: str) -> str:
    if re.search(r"\d", text):
        text = _CN_REQUIREMENT.sub(lambda m: (m[1] or m[2]) + "需求", text)
        text = _CN_COST.sub(lambda m: (m[1] or m[2]).casefold() + "消耗", text)
    text = _CN_BUILDUP.sub(
        lambda m: {"流血": "出血", "冰冻": "冻伤"}.get(m[1], m[1]) + "积累", text,
    )
    text = re.sub(r"(?<!不)(?<!别)(?<!不要)(?<!不能)超过(?=\s*\d)", "大于", text)
    text = re.sub(r"(?:不到|少于|不足)(?=\s*\d)", "小于", text)
    text = re.sub(r"多于(?=\s*\d)", "大于", text)
    text = re.sub(r"(大|高|小|低)于或?等于(?=\s*\d)", lambda m: ">=" if m[1] in "大高" else "<=", text)
    if not re.search(r"[a-zA-Z]", text):
        return text
    text = _EN_BOUND.sub(lambda m: _ENGLISH_BOUNDS[m[1].casefold()], text)
    text = _TRAILING_BOUND.sub(
        lambda m: (">=" if m[3].casefold() == "more" else "<=") + m[1] + (m[2] or ""), text,
    )
    text = _POST_ATTRIBUTE.sub(lambda m: _ATTRIBUTES[m[2].casefold()] + m[1], text)
    text = _POST_COST.sub(lambda m: _COSTS[m[2].casefold()] + m[1], text)
    text = _POST_STATUS.sub(lambda m: ENGLISH_STATUSES[m[2].casefold()] + "积累" + m[1], text)
    text = _POST_WEIGHT.sub(lambda m: "重量" + m[1], text)
    text = _EN_STAT.sub(lambda m: _ENGLISH_STATS[m[1].casefold()], text)
    if re.search(r"\d", text):
        text = re.sub(r"\b(and|or)\b", lambda m: "和" if m[1].casefold() == "and" else "或", text, flags=re.I)
    return text


def condition_residue(text: str) -> str:
    """Remove only the question frame from an already recognized filter."""
    text = _SHARED_SLOT.sub(
        lambda m: _PART_TOKEN.sub(lambda t: _SLOT_PARTS[t[0].casefold()], m["before"] or m["after"]), text,
    )
    text = _EN_NOUN.sub(lambda m: _ENGLISH_NOUNS[m[1].casefold()], _SCOPE_FRAME.sub(" ", text))
    text = _EN_REQUEST.sub(" ", text)
    text = _FILLER.sub(" ", text)
    return re.sub(r"类(?:武器|盾牌)", "", text).strip(" ，,、。；;?？")
