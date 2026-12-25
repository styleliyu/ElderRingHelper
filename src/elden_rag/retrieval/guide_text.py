"""Lexical clues for independently sourced, bilingual gameplay guides."""
from __future__ import annotations

from functools import lru_cache
import re


_WORD = re.compile(r"[a-z0-9]+(?:'[a-z]+)?")
_STOP = frozenset("""
a about after all also am an and any are around as at be been before being by can could did do does
each for from game get gets give gives got had has have how if in into is it its just know like me my
now of on one or our out put same should some something still than that the their them then there
these they thing this those to up us use used using was were what when where which while who why
will with would you your i please tell show help find want need looking called lets let make makes
elden ring mod player guide item items weapon weapons skill skills
""".split())
# General combat words help order related results but carry little identity on their own.
_BROAD = frozenset("""
attack attacks hit hits heavy light move moves moving long pair paired combo damage fighting fight
enemy enemies class boss effect effects cast casting open first second third new next good better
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
)
_EQUIVALENT = {term: group for group in _CONCEPTS for term in group}


def english_clues(query: str) -> tuple[str, ...]:
    """Preserve mixed-script identifiers and single-name corrections."""
    if re.search(r"[\u3400-\u9fff]", query):
        return ()
    words = _WORD.findall(query.replace("’", "'"))
    if len(words) < 2 or not any(word.isalpha() for word in words):
        return ()
    terms = []
    seen = set()
    for token in words:
        word = token.removesuffix("'s")
        if word in _STOP or "'" in word or len(word) < 2:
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


def supports_english(clues: tuple[str, ...], text: str) -> bool:
    hits = english_hits(clues, text)
    meaningful = hits - _BROAD
    if not meaningful:
        return False
    if len(hits) == 1:
        return len(clues) == 1
    return len(meaningful) >= 2 or len(hits) >= 3 or len(clues) <= 4


_FILLER = frozenset('''
这个 那个 哪个 有个 这种 那种 哪种 有种 一种 一把 一件 一张 一个 一套 一枚 一次 一下
什么 怎么 怎样 能否 可以 是谁 哪里 在哪 找到 拿到 我想 麻烦 请问 游戏 自己 时候
还有 就是 需要 直接 通过 关于 以及 想要 有没有 能够 想问 东西 里面 之后 之前
'''.split())


def chinese_question(query: str) -> bool:
    # Short Latin abbreviations such as NPC often occur inside Chinese questions.
    return bool(re.search(r"怎么|如何|什么|哪个|哪里|怎样|哪种|为什么", query) and
                len(re.findall(r"[\u3400-\u9fff]", query)) >= 6)


def supports_chinese(terms: tuple[str, ...], text: str, *, semantic: float | None) -> bool:
    clues = set(terms) - _FILLER
    hits = sum(term in text for term in clues)
    if not hits:
        return False
    if hits >= 3 or len(clues) == 1:
        return True
    if semantic is None:
        return hits >= 2
    return (hits >= 2 and semantic >= 0.50) or semantic >= 0.65


_TARGETS = {
    "class": ("职业", "出身", "class", "starting class"),
    "weapon": ("武器", "weapon"),
    "armor": ("防具", "铠甲", "盔甲", "套装", "armor", "armour", "armor set", "armour set"),
    "skill": ("战技", "技能", "skill"),
    "ash_of_war": ("战灰", "ash of war"),
    "talisman": ("护符", "talisman"),
    "boss": ("首领", "boss"),
}


def preferred_kind(query: str) -> str | None:
    """Prefer the requested category over an incidental mention of what it equips."""
    for kind, words in _TARGETS.items():
        for word in words:
            if word.isascii():
                if re.search(rf"\b(?:which|what) {word}\b", query):
                    return kind
            elif re.search(rf"哪一?[个项种名位批类把套件枚张]?(?:初始|起始)?{word}", query):
                return kind
    return None
