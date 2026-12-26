"""Lexical clues for independently sourced, bilingual gameplay guides."""
from __future__ import annotations

from functools import lru_cache
import re
from typing import NamedTuple

from elden_rag.retrieval.guide_evidence import ENGLISH_NUMBERS, GuideRequirements
from elden_rag.retrieval.guide_owner import guide_owner


_WORD = re.compile(r"[a-z0-9]+(?:'[a-z]+)?")
_LEVEL = re.compile(r"(?<![a-z0-9])(?:level|lv(?:l)?\.?)\s*(\d{1,3})(?![a-z0-9]|\.\d)")
_PLACE_QUESTION = re.compile(
    r"(?:请问\s*)?([a-z][a-z0-9'’ .-]{1,120})\s*"
    r"(?:在(?:哪里|哪儿?|什么地方)|怎么(?:去|走|到达)|如何(?:前往|到达)|(?:具体)?(?:位置|地点))[?？。]?$",
    re.I,
)
_ROUTE_TAIL = re.compile(
    r"(?:领取|领奖|奖励|兑换|购买|掉落|获得|获取|拾取|取得|入手|交付|领取奖励)\s*"
    r"(?:的)?(?:地点|位置|方式|方法|路线|途径|条件|来源)(?:是什么)?[?？。]?$"
)
_STOP = frozenset("""
a about after all also am an and any are around as at be been before being by can could did do does
each for from game get gets give gives got had has have how if in into is it its just know like me my
now of on one or our out put same should some something still than that the their them then there
these they thing this those to up us use used using was were what when where which while who why
will with would you your i please tell show help find want need looking called lets let make makes
elden ring mod player guide item items weapon weapons skill skills
he she him her his hers we whose myself yourself someone everybody other either both together another
two three four only so such again ever really instead here more too doing through but
without none no not even anything every until though over once
""".split())
# General combat words help order related results but carry little identity on their own.
_BROAD = frozenset("""
attack attacks hit hits heavy light move moves moving long pair paired combo damage fighting fight
enemy enemies class boss effect effects cast casting open first second third new next good better
charged charge changes change changing form forms switching switches switch animation animations
quest quests table slot slots reward rewards test demo clip showcase moveset perk perks opposite
extra build builds unlock unlocks early later multiple different single type types each general
level levels tier tiers claim collect receive
""".split())
_MEASUREMENT_WORDS = ENGLISH_NUMBERS | frozenset("""
fp hp fps percent frame second safe invulnerable range distance boost bonus add increase extra
raise enhance buff potency
cost spend consume require drain allows include power exact number total
""".split())
_CONCEPTS = (
    ("str", "strength"), ("dex", "dexterity"), ("int", "intelligence"),
    ("fai", "faith"), ("arc", "arcane"), ("vig", "vigor", "vigour"), ("mnd", "mind"),
    ("hp", "health"), ("fp", "focus"), ("armor", "armour"),
    ("hemorrhage", "haemorrhage", "bleed", "bleeding", "blood"),
    ("poison", "poisoning"), ("frost", "frostbite"), ("parry", "parrying", "parries"),
    ("purchase", "buy", "bought"), ("merchant", "vendor", "shop"),
    ("bonus", "bonuses", "boost", "buff", "raise", "increase", "enhance"),
    ("pool", "pools", "puddle", "puddles"),
    ("lift", "elevator"), ("stairs", "stair", "staircase", "steps"),
    ("painting", "portrait", "artwork"), ("incantation", "prayer"),
    ("pull", "drag", "yank", "draw"), ("short", "stubby"),
    ("dark", "darkness"), ("night", "nighttime"), ("summon", "summoning"),
    ("permanent", "permanently", "perpetual", "persistent", "forever", "always"),
    ("quick", "quicker", "fast", "faster", "speed"),
    ("backstep", "backward", "backwards"), ("crouch", "duck"),
    ("jump", "leap", "hop"), ("dodge", "evade", "avoid"),
    ("strike", "swing", "blow"), ("land", "landing", "impact"),
    ("fire", "flame", "burn"), ("ground", "earth"), ("rupture", "crack", "fracture"),
    ("axe", "axes", "ax"), ("knife", "knives"), ("staff", "staves"),
    ("offhand", "left"), ("stab", "backstab"), ("guard", "block"),
    ("drain", "absorb", "steal"), ("cost", "spend", "spent"),
    ("expansion", "dlc"), ("collect", "collectible", "collectable"),
    ("fragment", "shard"), ("bar", "hud", "interface"), ("stay", "keep"),
    ("visible", "display"), ("equip", "wear"), ("outfit", "clothes", "clothing"),
)
_EQUIVALENT = {term: group for group in _CONCEPTS for term in group}


def english_clues(query: str) -> tuple[str, ...]:
    """Preserve mixed-script identifiers and single-name corrections."""
    place = None
    if re.search(r"[\u3400-\u9fff]", query):
        # Only a trailing location question may be removed from a Latin place name.
        if not (place := _PLACE_QUESTION.fullmatch(query)):
            return ()
        query = place[1]
    words = _WORD.findall(_LEVEL.sub(r"level \1", query.casefold().replace("’", "'")))
    if not any(word.isalpha() for word in words):
        return ()
    if len(words) < 2 and (not place or len(words[0]) < 4 or words[0] in _BROAD):
        return ()
    terms = []
    seen = set()
    for token in words:
        word = token.removesuffix("'s")
        if word in _STOP or "'" in word or len(word) < 2 or word.isdecimal():
            continue
        forms = _alternatives(word)
        if forms.isdisjoint(seen):
            terms.append(word)
        seen.update(forms)
    return tuple(terms)


def _forms(term: str) -> tuple[str, ...]:
    if term.endswith("ies") and len(term) > 4:
        return (term, term[:-3] + "y")
    if ((term.endswith("ing") and len(term) > 5)
            or (term.endswith("ed") and len(term) > 4 and not term.endswith("eed"))):
        root = term[:-3] if term.endswith("ing") else term[:-2]
        return (term, root, root[:-1] if root[-1] == root[-2] else root + "e")
    if term.endswith(("ches", "shes", "xes", "sses")):
        return (term, term[:-2])
    if term.endswith("s") and not term.endswith(("ss", "us")) and len(term) > 3:
        return (term, term[:-1])
    return (term,)


def _alternatives(word: str) -> set[str]:
    return {term for base in _forms(word) for term in _EQUIVALENT.get(base, (base,))}


def lexical_query(clues: tuple[str, ...]) -> str:
    """Expand only the FTS query. Keep the original sentence for semantic retrieval."""
    return " ".join(dict.fromkeys(form for clue in clues for form in sorted(_alternatives(clue))))


@lru_cache(maxsize=512)
def _passage_forms(text: str) -> frozenset[str]:
    return frozenset(
        form for word in _WORD.findall(text.replace("’", "'")) for form in _forms(word.removesuffix("'s"))
    )


_Forms = tuple[tuple[str, frozenset[str]], ...]


def _english_forms(clues: tuple[str, ...]) -> _Forms:
    return tuple((clue, frozenset(_alternatives(clue))) for clue in clues)


def english_hits(clues: tuple[str, ...], text: str, *, forms: _Forms | None = None) -> frozenset[str]:
    words = _passage_forms(text)
    terms = _english_forms(clues) if forms is None else forms
    return frozenset(clue for clue, alternatives in terms if not words.isdisjoint(alternatives))


def supports_english(
    clues: tuple[str, ...], text: str, *, requirements: GuideRequirements | None = None,
    forms: _Forms | None = None,
) -> bool:
    hits = english_hits(clues, text, forms=forms)
    if not hits or (requirements and not requirements.matches(text)):
        return False
    meaningful = hits - _BROAD
    distinct = set(clues) - _BROAD
    if requirements and requirements.measured:
        subjects = {word for word in distinct if _MEASUREMENT_WORDS.isdisjoint(_forms(word))}
        return not subjects or not subjects.isdisjoint(hits)
    return bool(meaningful) and (len(meaningful) >= 2 or len(distinct) == 1)


_FILLER = frozenset('''
这个 那个 哪个 有个 这种 那种 哪种 有种 一种 一把 一件 一张 一个 一套 一枚 一次 一下
什么 怎么 怎样 能否 可以 是谁 哪里 在哪 找到 拿到 我想 麻烦 请问 游戏 自己 时候
还有 就是 需要 直接 通过 关于 以及 想要 有没有 能够 想问 东西 里面 之后 之前
如何 哪把 哪件 哪枚 啥叫 为啥 还是 哪些 是啥 不是 出来 作者 视频 演示 合集
地点 位置 途径 方法 方式 路线 奖励 领奖 领取 获取 获得 入手
'''.split())

_ZH_CONCEPTS = (
    ("重击", "强攻击", "重砸", "猛击"), ("轻击", "弱攻击", "普攻"),
    ("吸血", "吸取生命", "汲取生命", "偷取生命"), ("举盾", "带盾", "持盾"),
    ("格挡", "防御", "格住", "挡住", "盾挡"), ("突刺", "突戳", "戳", "刺击"),
    ("弹掉", "弹开", "弹反", "弹回"), ("击飞", "打飞", "挑飞"),
    ("蹲下", "下蹲", "蹲在", "压低身"), ("后跳", "后撤", "后小跳", "向后跃", "往后"),
    ("主手", "右手", "主剑"), ("副手", "左手", "另一只手", "另一手"),
    ("召唤", "叫出", "唤出", "召出"), ("远大", "巨大", "大得多", "大很多"),
    ("战技键", "技能键", "战技按钮"), ("触媒", "法杖", "施法媒介"),
    ("施放", "释放法术", "施法", "法术"), ("累积", "积累", "积攒", "叠加"),
    ("火属性伤害", "火伤", "火焰伤害"), ("毒血", "带毒的血", "有毒的血", "毒液"),
    ("跳起", "跳跃", "跃起", "飞跃"), ("落点", "落地", "着地"),
    ("留火", "燃烧", "着火", "起火", "在烧", "烧起来"),
    ("清营", "营地", "营寨", "营区"), ("刷怪", "刷不出", "刷装备", "掉落", "不掉装备"),
    ("单挑", "决斗", "对决"), ("圆桌", "大赐福"), ("头目", "首领", "boss"),
    ("买", "购入", "购买", "出售"), ("骑马", "马背", "马战", "骑乘"),
    ("耗蓝", "消耗专注值", "耗费专注值", "消耗蓝量"), ("蓝量", "专注值", "法力", "点蓝"),
    ("hud", "状态条", "血条", "界面", "状态栏"), ("按钮", "按键", "键位"),
    ("坠子", "吊坠", "坠饰", "挂坠"), ("隐身", "消失", "隐形"),
    ("受击", "挨打", "被打", "受创", "被击中", "受到攻击"), ("反击", "还击", "反打", "回击"),
    ("画作", "绘画", "画像", "油画"), ("升降机", "电梯"), ("阶梯", "台阶", "楼梯"),
)
_MEDIA = re.compile(r"视频|合集|演示|实录|展示|出场|登场|录像|片段|剪辑|指南")
_WEAPON_MARKERS = ("剑", "刀", "斧", "锤", "弓", "弩", "盾", "枪", "矛", "杖", "镰", "匕首")
_METRIC = re.compile(r"[点蓝消耗专注值精力法生命血伤害攻击射程提升加帧秒费时长量距离\d]+")


def _concepts(query: str) -> frozenset[int]:
    return frozenset(i for i, words in enumerate(_ZH_CONCEPTS) if any(w in query for w in words))


@lru_cache(maxsize=512)
def _passage_concepts(text: str) -> frozenset[int]:
    return _concepts(text)


class GuideQuery(NamedTuple):
    """Immutable request-local interpretation shared by candidate passages."""

    query: str
    requirements: GuideRequirements
    forms: _Forms
    concepts: frozenset[int]
    levels: frozenset[str] = frozenset()

    @classmethod
    def prepare(cls, query: str, english: tuple[str, ...]) -> GuideQuery:
        levels = frozenset(_LEVEL.findall(query))
        return cls(query, GuideRequirements.parse(query), _english_forms(english),
                   frozenset() if english else _concepts(query), levels)

    def level_evidence(self, texts: tuple[str, ...]) -> tuple[str, ...]:
        """A numbered level must be explicit. Prices, upgrades and versions do not qualify."""
        if not self.levels:
            return texts
        return tuple(
            _LEVEL.sub(r"level \1", text)
            for text in texts if self.levels.issubset(_LEVEL.findall(text))
        )


def chinese_question(query: str) -> bool:
    # Short Latin abbreviations such as NPC often occur inside Chinese questions.
    if len(re.findall(r"[\u3400-\u9fff]", query)) < 5:
        return False
    if re.search(r"怎么|如何|什么|哪|怎样|为啥|为什么|啥|谁|能否|有没有|[吗呢么][?？]?$", query):
        return True
    tail = _ROUTE_TAIL.search(query)
    return bool(tail and len(query[:tail.start()].strip()) >= 2)


_LOOKUP_EN = frozenset("""
acquire acquisition bought buy buying can cost crafting description details drop dropped drops
directions entrance equipped equipment farm farming learn location obtain obtained obtaining price purchase recipe
requirement requirements sell sells sold source stats traded upgrade version
""".split())
_LOOKUP_ZH = re.compile(
    r"能不能|请问|麻烦|告诉我|请帮我|我想知道|到底|具体|详细|关于|怎么|如何|哪里|哪儿|什么|哪些|"
    r"获得|得到|获取|购买|入手|途径|方法|地点|地方|位置|入口|路线|掉落|用途|效果|战技|技能|武器|物品|装备|"
    r"需求|属性|等级|面板|强化|成本|价格|资料|介绍|说明|信息|版本|一下|有没有|能否|是否"
)


def has_other_guide_clues(query: str, spans: tuple[tuple[int, int], ...]) -> bool:
    """Keep descriptive evidence when an exact mention is only one clue in the question."""
    if not spans:
        return False
    rest = query
    for start, end in sorted(spans, reverse=True):
        rest = rest[:start] + " " + rest[end:]
    if chinese_question(query):
        words = _LOOKUP_ZH.sub("", rest)
        substantive = re.sub(r"[^\u3400-\u9fff]|[的一了着过是为有能会可让从到于以而与及在对用把将被给这那种个件吗呢么啊吧我想]", "", words)
        return len(set(substantive)) >= 6
    return len(set(english_clues(rest)) - _BROAD - _LOOKUP_EN) >= 2


def supports_chinese(
    terms: tuple[str, ...], text: str, *, semantic: float | None, query: str = "",
    requirements: GuideRequirements | None = None, concepts: frozenset[int] | None = None,
) -> bool:
    clues = {term for term in terms if not term.isdecimal()} - _FILLER
    literal = {term for term in clues if term in text}
    if concepts is None:
        concepts = _concepts(query)
    shared = concepts & _passage_concepts(text) if concepts else ()
    timestamp = requirements and any(q.unit == "time" for q in requirements.quantities)
    if not (literal or shared or timestamp) or (requirements and not requirements.matches(text)):
        return False
    if literal and len(shared) >= 2:
        return True
    # A cut between two segments belongs to both. A timestamp alone answers
    # a video lookup only if the question has no additional combat clue.
    if (timestamp and not concepts and not any(marker in query for marker in _WEAPON_MARKERS)
            and _MEDIA.search(query) and _MEDIA.search(text)):
        return True
    # A word and its synonym provide one clue, even if repeated in the heading.
    literal.difference_update(word for i in shared for word in _ZH_CONCEPTS[i])
    hits = len(literal) + len(shared)
    specific = requirements and (requirements.measured or any(
        flag.startswith(("cost_", "free_")) for flag in requirements.flags))
    if specific and hits:
        # Exact cost and its unit can describe unrelated equipment.
        if (all(_METRIC.fullmatch(s) for s in literal)
                and all(_METRIC.fullmatch(_ZH_CONCEPTS[i][0]) for i in shared)):
            weapons = [marker for marker in _WEAPON_MARKERS if marker in query]
            if weapons and not any(marker in text for marker in weapons):
                return False
        return True
    if not hits:
        return False
    if hits >= 3 or (len(clues) == 1 and literal):
        return True
    if semantic is None:
        return hits >= 2
    return (hits >= 2 and semantic >= 0.50) or semantic >= 0.65


_TARGETS = {
    "class": ("职业", "出身", "class", "starting class"),
    "shield": ("盾牌", "小盾", "中盾", "大盾", "shield", "small shield", "medium shield", "greatshield"),
    "weapon": ("武器", "兵器", "长枪", "长剑", "大剑", "镰刀", "战锤", "weapon"),
    "armor": ("防具", "铠甲", "盔甲", "套装", "衣服", "头盔", "armor", "armour", "clothing", "outfit"),
    "skill": ("战技", "技能", "武器招式", "skill"),
    "ash_of_war": ("战灰", "ash of war"),
    "talisman": ("护符", "戒指", "talisman", "ring"),
    "incantation": ("祷告", "祈祷", "incantation", "prayer"),
    "sorcery": ("魔法", "sorcery"),
    "spirit_ash": ("骨灰", "spirit ashes", "spirit ash"),
    "boss": ("首领", "头目", "boss"),
}


def preferred_kind(query: str) -> str | None:
    """Prefer the requested category over an incidental mention of what it equips."""
    for kind, words in _TARGETS.items():
        for word in words:
            if word.isascii():
                if re.search(rf"\b(?:which|what) {word}\b", query):
                    return kind
            elif re.search(rf"哪一?[个项种名位批类把套件枚张些只面]?(?:初始|起始)?{word}", query):
                return kind
    return None


class GuideTarget(NamedTuple):
    """An explicit result category and the context that has to occur together."""

    kind: str
    required: tuple[str, ...]


_STARTING_GEAR = re.compile(
    r"哪一?[个种些]?(?:初始|起始)?(?:出身|职业)(?:一开始|开局|起始|初始|出生时?)?"
    r"(?:就|能|可以|会)?(?:同时)?(?:自带|带有|配有|拥有|有|携带|拿到|获得|装备了?)\s*(.+)"
)
_STARTING_GEAR_EN = re.compile(
    r"(?:which|what) (?:starting |initial )?class (?:starts? (?:out )?with|comes? with|has|carries) (.+)"
)
_VARIANTS = re.compile(
    r"\b(?:versions|variants|forms) of (?:the )?([a-z][a-z'’ -]{1,60}?) (?:spirit )?ashes\b(?! of war)"
)
_SHIELD = re.compile(
    r"\b(?:which|what) (small shield|medium shield|greatshield|shield) (?:is )?(?:near|at|in|by) "
    r"(?:the )?([a-z][a-z'’ -]{2,64}?)(?= (?:does|is|has|lets|can|allows|comes|with|that)\b|$)"
)


def guide_target(query: str, *, original: str | None = None) -> GuideTarget | None:
    """Distinguish a class from its weapons and a summon from its namesake."""
    if owner := guide_owner(original or query):
        return GuideTarget(owner.kind, owner.required)
    text = query.rstrip(" ?？。!")
    if re.search(r"\b(?:or|except|without|not)\b|或|不|除了|没有", text):
        return None
    if gear := _STARTING_GEAR.fullmatch(text) or _STARTING_GEAR_EN.fullmatch(text):
        names = tuple(
            re.sub(r"^(?:a |an |the )", "", name.strip())
            for name in re.split(r"\s*(?:[和与及、,]|\band\b)\s*", gear[1])
        )
        if 1 <= len(names) <= 4 and all(2 <= len(name) <= 42 for name in names):
            return GuideTarget("class", names)
    if variants := _VARIANTS.search(text):
        return GuideTarget("spirit_ash", (variants[1],))
    if shield := _SHIELD.search(text):
        return GuideTarget("shield", (shield[1], shield[2]))
    return None


def has_guide_terms(text: str, terms: tuple[str, ...]) -> bool:
    for term in terms:
        if term.isascii():
            if not re.search(rf"(?<![a-z0-9]){re.escape(term)}(?![a-z0-9])", text):
                return False
        elif term not in text:
            return False
    return True
