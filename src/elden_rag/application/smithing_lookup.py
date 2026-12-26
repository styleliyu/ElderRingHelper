"""Resolve a material or Hewg question against one reviewed upgrade schedule."""
from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
import re
from unicodedata import normalize

from elden_rag.domain.mod_items import GuideSmithing, ModItem, ModItemFact, SmithingTier


# Match the entire question. Unrecognised words may be another seller, a weapon
# with a different upgrade path, a version, or a condition outside this table.
_WORDS = {
    "regular": r"普通|常规|标准|regular|normal|standard",
    "somber": r"失色|somber|sombre",
    "weapon": r"武器|兵器|weapons?|armaments?",
    "ancient": r"古龙岩|ancient dragon",
    "beast": r"(?:击败|打完|打败)?(?:艾尔登之兽|艾兽)|(?:defeating |beating |killing )?(?:the )?elden beast",
    "stone": r"锻造石|锻石|smithing stones?",
    "rock": r"石头|石|stones?",
    "material": r"材料|素材|materials?",
    "hewg": r"(?:铁匠)?修古|(?:(?:smithing master|blacksmith) )?hewg(?:'s)?",
    "stock": r"无限(?:量|制)?|解锁|开放|供应|供货|上架|开卖|不限量|unlimited|infinite|unlock(?:s|ed|ing)?|stock(?:s|ing)?|supply",
    "shop": r"购买|买齐|买到|买|出售|卖|商店|售价|进货|purchas(?:e[ds]?|ing)|buys?|buying|bought|sell(?:s|ing)?|sold|shop",
    "price": r"单价|总价|价格|价钱|多少钱|几卢恩|卢恩|花费|预算|runes?|prices?|cost(?:s|ing)?|budget|how much",
    "full": r"满级|满强化|升满|强化满|最高级|(?:fully )?max(?:imum|ed)?(?: out)?|fully upgraded",
    "final": r"最后一级|最终一级|(?:final|last) upgrade",
    "total": r"全部|总共|合计|总计|全程|total|in all|all(?: the way)?|entire",
    "upgrade": r"强化|强(?=到|至)|升级|提升|升|upgrad(?:e[ds]?|ing)|reinforc(?:e[ds]?|ing|ement)|level up|raise|reach(?:ing)?",
    "range": r"区间|范围|上限|几级|多高|哪几级|多少级|range|how high",
    "need": r"需要|需求量|需|消耗量?|用量|数量|用到|用|要|几块|几个|多少|哪种|哪[个阶级]|几阶|"
            r"need(?:s|ed)?|requir(?:e[ds]?|ing|ements?)|uses?|used|how many|which|quantity|count",
    "to": r"到|至|→|to|through|into",
    "from": r"从|from",
    "tier": r"阶|号|第|档|tiers?|rank|number|no\.",
    "level": r"等级|级|levels?|lv\.?",
    "value": r"\[[0-9]+\]|\([0-9]+\)|#[0-9]+|\+[0-9]+|[0-9]+(?:st|nd|rd|th)?|"
             r"first|second|third|fourth|fifth|sixth|seventh|eighth|ninth|tenth",
    "skip": r"[\s,。:?!]+|重铸(?:版)?|请问|请查|请|问下|想知道|在|的|我|把|件|任意|每|"
            r"块|个|是|为|有|向|让|给|找|这种|这|怎么|如何|何时|条件|什么|后|才能|可以|才|"
            r"能|会|开始|时候|时|着|了|吗|呢|啊|呀|几|那里|对应|各|只|所|还|得|"
            r"elden ring reforged|reforged|err|please|show|me|how|what|when|do(?:es)?|can|could|will|is|are|for|of|"
            r"i|my|we|you|your|it|its|any|the|a|an|per|each|at|by|after|in|on|with|this|must|should|have|be|get|starts?",
}
_TOKEN = re.compile("|".join(
    rf"(?P<{kind}>{pattern})(?!(?<=[a-z])[a-z])" for kind, pattern in _WORDS.items()
))
_ORDINALS = "first second third fourth fifth sixth seventh eighth ninth tenth".split()
_DIGITS = "零一二三四五六七八九"
_ZH = {char: str(i) for i, char in enumerate(_DIGITS)} | {"两": "2", "〇": "0"}
_ZH.update({
    ("" if i == 1 else _DIGITS[i]) + "十" + ("" if j == 0 else _DIGITS[j]): str(10 * i + j)
    for i in range(1, 10) for j in range(10)
})


def _value(raw: str) -> str | None:
    if raw in _ORDINALS:
        return "#" + str(_ORDINALS.index(raw) + 1)
    digits = raw.lstrip("+#[(").rstrip("])")
    ordinal = digits[-2:].isalpha()
    if ordinal:
        digits = digits[:-2]
        if raw[-2:] != {"1": "st", "2": "nd", "3": "rd"}.get(digits, "th"):
            return None
    if len(digits) > 3 or (digits.startswith("0") and digits != "0"):
        return None
    prefix = "+" if raw.startswith("+") else "#" if ordinal or raw[0] in "#[(" else ""
    return prefix + digits


def _tokens(query: str) -> list[str]:
    if len(query) > 256:
        return []
    text = " ".join(normalize("NFKC", query).casefold().split()).rstrip(".?!。")
    text = text.translate(str.maketrans("【】’", "[]'")).replace("每一", "每").replace("一共", "总共")
    text = re.sub(r"一(?=把|块|件|个)|(?<=哪)一|(?<=问)一下", "", text)
    text = re.sub(r"(?<!最后)(?<!最终)[零〇一二两三四五六七八九十]+", lambda m: _ZH.get(m[0], "×"), text)
    text = re.sub(r"\+ *(?:几|多少)级?", "几级", text)
    if re.search(r"[0-9] *(?:块|个|把|件|runes?\b)", text):
        return []
    text = re.sub(r"([+#\[(]) +(?=[0-9])|(?<=[0-9]) +(?=[]\)])", r"\1", text)
    text = re.sub(r"(?<=[0-9]) *(?:->|[-~–—]) *(?=\+?[0-9])", "→", text.replace("tier-", "tier "))
    tokens = []
    pos = 0
    while pos < len(text):
        found = _TOKEN.match(text, pos)
        if not found or not found.lastgroup:
            return []
        kind, pos = found.lastgroup, found.end()
        if kind == "value":
            value = _value(found[0])
            if not value:
                return []
            tokens.append(value)
        elif kind != "skip":
            if kind == "hewg" and tokens[-1:] == ["from"]:
                tokens.pop()
            tokens.append(kind)
    return tokens


@dataclass(frozen=True, slots=True)
class _Request:
    track: str | None
    number: int | None
    levels: tuple[int, ...]
    cues: set[str]


def _request(query: str) -> _Request | None:
    tokens = _tokens(query)
    cues = set(tokens)
    tracks = cues & {"regular", "somber"}
    has_material = cues & {"stone", "rock", "ancient", "material"}
    if len(tracks) > 1 or tokens.count("stone") > 1:
        return None
    if not (has_material or cues & {"weapon", "upgrade"} and "price" in cues):
        return None
    if "beast" in cues and not ("ancient" in cues and cues & {"stock", "shop", "hewg"}):
        return None
    track = next(iter(tracks), None)
    tokens = [word for word in tokens if word not in tracks]
    number = None
    levels: list[tuple[int, int]] = []
    for i, token in enumerate(tokens):
        if token[0] not in "+#0123456789":
            continue
        n = int(token.lstrip("+#"))
        prev = tokens[i - 1] if i else ""
        after = tokens[i + 1:i + 3]
        is_stone = (token.startswith("#") or prev in {"stone", "rock", "tier"} or after[:1] == ["tier"]
                    or after in (["level", "stone"], ["level", "rock"]))
        if not token.startswith("+") and is_stone:
            if not n or number is not None or "ancient" in cues or not cues & {"stone", "rock", "tier"}:
                return None
            number = n
        else:
            if token.startswith("+") and prev in {"stone", "rock"} and not cues & {"weapon", "upgrade", "need"}:
                return None
            if (not token.startswith("+") and prev not in {"level", "from", "to", "upgrade"}
                    and after[:1] not in (["level"], ["to"], ["upgrade"])):
                return None
            levels.append((i, n))
    if not levels and not cues & {"stock", "shop", "price", "need", "range", "upgrade", "hewg", "level"}:
        return None
    if number and levels and not cues & {"weapon", "upgrade", "level", "need", "stock"}:
        return None
    if len(levels) > 2 or (len(levels) == 1 and "from" in cues and "full" not in cues):
        return None
    if len(levels) == 2:
        (a, start), (b, end) = levels
        between = tokens[a + 1:b]
        if start >= end or not set(between) & {"to", "upgrade"} or set(between) - {"level", "upgrade", "to"}:
            return None
    # The unqualified proper name "Smithing Stone [n]" is the regular item.
    if not track and "stone" in cues and (number or "ancient" in cues):
        track = "regular"
    return _Request(track, number, tuple(n for _, n in levels), cues)


class SmithingLookup:
    """Bind the already checked guide to its own card objects at mount time."""

    def __init__(self, *, items: Mapping[str, ModItem], schedule: GuideSmithing | None) -> None:
        self._tracks: dict[str, tuple[SmithingTier, ...]] = {}
        if not schedule:
            return
        self._guide = schedule.guide_id
        self._facts: dict[tuple[str, str], ModItemFact] = {}
        for eid in (self._guide, *(row.entity_id for row in schedule.tiers)):
            item = items.get(eid)
            if not item or [s.revision for s in item.sources if s.url == schedule.source_url] != [schedule.revision]:
                return
            for fact in item.facts:
                if fact.label_en in {"Upgrade range", "Merchant", "Unlimited stock", "Full purchase cost"}:
                    key = (eid, fact.label_en)
                    if key in self._facts:
                        return
                    self._facts[key] = fact
        self._tracks = {key: tuple(t for t in schedule.tiers if t.track == key) for key in ("regular", "somber")}

    def _answer(self, eid: str, label: str) -> tuple[str, ModItemFact] | None:
        fact = self._facts.get((eid, label))
        return (eid, fact) if fact else None

    def match(self, query: str) -> tuple[str, ModItemFact] | None:
        if not self._tracks or not (request := _request(query)):
            return None
        cues, levels, number = request.cues, request.levels, request.number
        sale = bool(cues & {"shop", "stock", "price", "hewg"})
        named = number is not None or "ancient" in cues
        if not levels and not named and not cues & {"full", "final"}:
            if "stock" in cues and cues & {"stone", "rock"} and "price" not in cues:
                return self._answer(self._guide, "Unlimited stock")
            return None
        candidates = [rows for track, rows in self._tracks.items()
                      if rows and request.track in (None, track) and (not levels or max(levels) <= rows[-1].last_level)]
        if len(candidates) != 1:
            return None
        rows = candidates[0]
        maximum = rows[-1].last_level
        if number and number > sum(not row.requires_elden_beast for row in rows):
            return None
        tier = rows[number - 1] if number else rows[-1] if "ancient" in cues else None
        if cues & {"full", "final"}:
            if len(levels) == 1 and "from" in cues:
                levels = (*levels, maximum)
            if levels and levels[-1] != maximum:
                return None
            if not levels:
                levels = (maximum,)
        if levels:
            last = levels[-1]
            # A player going +3 -> +6 pays for +4, +5, +6; +3 is already owned.
            first = levels[0] + 1 if len(levels) == 2 else last
            if not first or first > last or (tier and not tier.first_level <= first <= last <= tier.last_level):
                return None
            if not tier and "stock" in cues and (len(levels) != 1 or not cues & {"stone", "rock", "material"}):
                return None
            tier = next(row for row in rows if row.first_level <= last <= row.last_level)
            if "stock" in cues and (tier.requires_elden_beast or last != tier.last_level):
                return None
            complete = first == 1 or len(levels) == 1 and cues & {"full", "total", "price"}
            if not named and "final" not in cues and last == maximum and complete:
                return self._answer(self._guide, "Full purchase cost")
            if first < tier.first_level:
                if "stock" in cues or not cues & {"material", "stone", "rock", "price"}:
                    return None
                return self._answer(self._guide, "Unlimited stock")
        if not tier:
            return None
        return self._answer(tier.entity_id, "Merchant" if sale or tier.requires_elden_beast else "Upgrade range")
