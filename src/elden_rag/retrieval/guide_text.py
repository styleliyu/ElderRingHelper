"""Lexical clues for independently sourced, bilingual gameplay guides."""
from __future__ import annotations

from functools import lru_cache
import re

from elden_rag.retrieval.guide_evidence import ENGLISH_NUMBERS, GuideRequirements


_WORD = re.compile(r"[a-z0-9]+(?:'[a-z]+)?")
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
""".split())
_MEASUREMENT_WORDS = ENGLISH_NUMBERS | frozenset("""
fp hp fps percent frame second safe invulnerable range distance boost bonus add increase extra
cost spend consume require drain allows include power exact number total
""".split())
_CONCEPTS = (
    ("str", "strength"), ("dex", "dexterity"), ("int", "intelligence"),
    ("fai", "faith"), ("arc", "arcane"), ("vig", "vigor", "vigour"), ("mnd", "mind"),
    ("hp", "health"), ("fp", "focus"), ("armor", "armour"),
    ("hemorrhage", "haemorrhage", "bleed", "bleeding", "blood"),
    ("poison", "poisoning"), ("frost", "frostbite"), ("parry", "parrying", "parries"),
    ("purchase", "buy", "bought"), ("merchant", "vendor", "shop"),
    ("bonus", "bonuses", "boost", "buff"), ("pool", "pools", "puddle", "puddles"),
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
    if re.search(r"[\u3400-\u9fff]", query):
        return ()
    words = _WORD.findall(query.casefold().replace("’", "'"))
    if len(words) < 2 or not any(word.isalpha() for word in words):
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


def english_hits(clues: tuple[str, ...], text: str) -> frozenset[str]:
    words = _passage_forms(text)
    return frozenset(clue for clue in clues if not words.isdisjoint(_alternatives(clue)))


def supports_english(
    clues: tuple[str, ...], text: str, *, requirements: GuideRequirements | None = None,
) -> bool:
    if requirements and not requirements.matches(text):
        return False
    hits = english_hits(clues, text)
    meaningful = hits - _BROAD
    distinct = set(clues) - _BROAD
    if requirements and requirements.measured and hits:
        subjects = {word for word in distinct if _MEASUREMENT_WORDS.isdisjoint(_forms(word))}
        return not subjects or not subjects.isdisjoint(hits)
    return bool(meaningful) and (len(meaningful) >= 2 or len(distinct) == 1)


_FILLER = frozenset('''
这个 那个 哪个 有个 这种 那种 哪种 有种 一种 一把 一件 一张 一个 一套 一枚 一次 一下
什么 怎么 怎样 能否 可以 是谁 哪里 在哪 找到 拿到 我想 麻烦 请问 游戏 自己 时候
还有 就是 需要 直接 通过 关于 以及 想要 有没有 能够 想问 东西 里面 之后 之前
如何 哪把 哪件 哪枚 啥叫 为啥 还是 哪些 是啥 不是 出来 作者 视频 演示 合集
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
    ("坠子", "吊坠", "坠饰", "挂坠"), ("隐身", "消失", "隐形"), ("受击", "挨打", "命中"),
)
_MEDIA = re.compile(r"视频|合集|演示|实录|展示|出场|登场|录像|片段|剪辑|指南")
_WEAPON_MARKERS = ("剑", "刀", "斧", "锤", "弓", "弩", "盾", "枪", "矛", "杖", "镰", "匕首")
_METRIC = re.compile(r"[点蓝消耗专注值精力法生命血伤害攻击射程提升加帧秒费时长量距离\d]+")


def _concepts(query: str) -> frozenset[int]:
    return frozenset(i for i, words in enumerate(_ZH_CONCEPTS) if any(w in query for w in words))


@lru_cache(maxsize=512)
def _passage_concepts(text: str) -> frozenset[int]:
    return _concepts(text)


def chinese_question(query: str) -> bool:
    # Short Latin abbreviations such as NPC often occur inside Chinese questions.
    return bool(re.search(r"怎么|如何|什么|哪|怎样|为啥|为什么|啥|谁|能否|有没有|[吗呢么][?？]?$", query)
                and len(re.findall(r"[\u3400-\u9fff]", query)) >= 5)


def supports_chinese(
    terms: tuple[str, ...], text: str, *, semantic: float | None, query: str = "",
    requirements: GuideRequirements | None = None,
) -> bool:
    if requirements and not requirements.matches(text):
        return False
    clues = {term for term in terms if not term.isdecimal()} - _FILLER
    literal = {term for term in clues if term in text}
    concepts = _concepts(query)
    shared = concepts & _passage_concepts(text) if concepts else ()
    if literal and len(shared) >= 2:
        return True
    # A cut between two segments belongs to both. A timestamp alone answers
    # a video lookup only if the question has no additional combat clue.
    if (not concepts and not any(marker in query for marker in _WEAPON_MARKERS)
            and requirements and any(q.unit == "time" for q in requirements.quantities)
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
    "weapon": ("武器", "兵器", "长枪", "长剑", "大剑", "镰刀", "战锤", "weapon"),
    "armor": ("防具", "铠甲", "盔甲", "套装", "衣服", "头盔", "armor", "armour", "clothing", "outfit"),
    "skill": ("战技", "技能", "武器招式", "skill"),
    "ash_of_war": ("战灰", "ash of war"),
    "talisman": ("护符", "talisman"),
    "boss": ("首领", "头目", "boss"),
}


def preferred_kind(query: str) -> str | None:
    """Prefer the requested category over an incidental mention of what it equips."""
    for kind, words in _TARGETS.items():
        for word in words:
            if word.isascii():
                if re.search(rf"\b(?:which|what) {word}\b", query):
                    return kind
            elif re.search(rf"哪一?[个项种名位批类把套件枚张些只]?(?:初始|起始)?{word}", query):
                return kind
    return None
