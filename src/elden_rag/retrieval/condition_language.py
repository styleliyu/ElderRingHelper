"""Parse connective structure around already recognized, sourced conditions."""
from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
import re
from typing import Any

from elden_rag.retrieval.base import MAX_CONDITION_BRANCHES
from elden_rag.retrieval.combat_effects import COMBAT_EFFECTS, COMBAT_PATTERNS, normalize_combat_effects


_RECOVER = r"\b(?:restores?|replenish(?:es)?|recovers?) "
_AMOUNT = r"(?:(?:all|some|a (?:small|large) amount of|\d+(?:\.\d+)?%?(?: of)?) )?"
_RECOVERY_NOUNS = {"hp": r"(?:hp|health|hit points?)", "fp": r"(?:fp|focus points?)"}
_RESOURCE_END = r"\b(?!\s+(?:recovery|regen(?:eration)?|costs?|consumption|capacity|max(?:imum)?|limits?|speed)\b)"
_NOT_RATE = r"(?!值|的?(?:恢复速度|恢复量|上限|消耗|速度))"
_RECOVERY_QUERY = {"hp": r"回血|恢复(?:生命值?|血量|hp)", "fp": r"回蓝|恢复(?:专注值?|fp)"}
_RECOVERY_SOURCE = {"hp": r"(?:血量|生命值?|hp)", "fp": r"(?:专注值?|fp)"}
_RESOURCE = "(?:" + "|".join(_RECOVERY_NOUNS.values()) + ")"
_SHARED_RECOVERY = re.compile(
    rf"({_RECOVER}(?:your )?)({_RESOURCE}) (and|or) ({_RESOURCE}){_RESOURCE_END}", re.I,
)
RECOVERY_SOURCE_PATTERNS = {
    key: rf"恢复(?:全部|所有|大量|少量|一定量的|部分)?{_RECOVERY_SOURCE[key]}{_NOT_RATE}"
         rf"|(?i:{_RECOVER}{_AMOUNT}(?:your )?{noun}{_RESOURCE_END})"
    for key, noun in _RECOVERY_NOUNS.items()
}
EFFECTS = {
    **{key: ("恢复生命" if key == "hp" else "恢复专注",
             rf"(?:{_RECOVERY_QUERY[key]}){_NOT_RATE}|(?i:{_RECOVER}(?:your )?{noun}{_RESOURCE_END})")
       for key, noun in _RECOVERY_NOUNS.items()},
    **{key: (label, COMBAT_PATTERNS[key]) for key, label in COMBAT_EFFECTS.items()},
}
EFFECT_PATTERN = re.compile('|'.join(f'(?P<{key}>{pattern})' for key, (_, pattern) in EFFECTS.items()))


def expand_shared_recovery(text: str) -> str:
    """Repeat only an explicit restoration verb, keeping its original connective."""
    return _SHARED_RECOVERY.sub(r"\1\2 \3 \1\4", text)


_FALL = r"(?:跌落|摔(?:落|下(?:去|来)?)|坠落|落下(?:去|来)?|落地|着地|掉下(?:去|来)?|跳下(?:去|来)?)"
_DAMAGE = r"(?:伤害|损伤)"
_CONTACT = r"(?:后|时|的时候|之后|以后)?\s*[，,]?\s*(?:也|都|就)?(?:能|可以)?(?:完全)?"
_ACTIVE = r"(?<!不)(?<!无法)(?<!不能)(?<!不会)(?<!并非)(?<!cannot )(?<!not )"
_EFFECT_RULES = {
    "免除落下伤害": (
        rf"{_FALL}{_CONTACT}(?:不(?:会)?(?:掉|扣|减)(?:一点|一滴)?(?:血量|血|生命值)|不(?:会)?受(?:到)?{_DAMAGE}|零{_DAMAGE})",
        rf"(?:免疫|免除|无视|消除|不(?:会)?受(?:到)?)\s*{_FALL}(?:带来的|造成的)?{_DAMAGE}",
        r"(?:negates?|immune to|immunity to) fall damage",
    ),
    "减少落下伤害": (
        rf"{_FALL}{_CONTACT}(?:(?:少掉|少扣|少减)(?:一点|点)?(?:血量|血|生命值)|(?:减轻|降低|减少){_DAMAGE})",
        rf"(?:减轻|降低|减少)\s*(?:受到的)?{_FALL}(?:受到的|带来的|造成的)?{_DAMAGE}",
        r"(?:reduces?|lessens?) fall damage",
    ),
    "防止落下死亡": (
        rf"{_FALL}{_CONTACT}(?:不会(?:(?:被)?摔)?死(?:亡)?|不会挂掉|不至于死|不摔死|不致死|还能活|活下来|保命)",
        rf"(?:防止|避免|免于|防)\s*(?:{_FALL}(?:导致的|造成的)?(?:死亡|致死)|摔死)",
        r"摔不死|prevents? (?:death from (?:falling|falls)|fatal falls)",
    ),
    "解除中毒": (
        r"(?:解除|清除|治愈|消除|驱散)(?:已中的|自身的)?(?:中毒|毒素(?:异常)?)",
        r"解毒|(?:cures?|removes?) poison(?:ing)?\b",
    ),
    "解除猩红腐败": (
        r"(?:解除|清除|治愈|消除|驱散)(?:已中的|自身的)?(?:猩红腐败|腐败状态)",
        r"(?:cures?|removes?) scarlet rot\b",
    ),
    "降低所受伤害": (
        rf"(?:降低|减轻|减少)(?:自己|自身)?(?:受到|承受|所受)(?:的)?{_DAMAGE}",
        rf"(?:所受|受到|承受)(?:的)?{_DAMAGE}(?:会)?(?:降低|减轻|减少)",
        r"(?:reduces?|lessens?) (?:all )?(?:incoming damage|damage taken)\b",
    ),
    "提升精力恢复速度": (
        r"(?:暂时|短时间|一阵子|一段时间内?)?(?:大幅)?(?:提升|提高|加快|加速)(?:耐力|精力)(?:的)?恢复(?:速度)?",
        r"(?:耐力|精力)(?:恢复|回得?)(?:更快|变快|加速|加快)",
        r"(?:temporarily )?(?:boosts?|raises?|increases?) stamina recovery speed\b",
    ),
    "增加防御敌人精力消耗": (
        r"(?:对手|敌人)(?:举盾|持盾|格挡|防御)[^。！？；;\n]{0,18}(?:打|攻击|击)[^。！？；;\n]{0,14}(?:更费|消耗更多|增加[^。！？；;\n]{0,6}消耗)[^。！？；;\n]{0,6}(?:精力|耐力|体力)",
        r"(?:打|攻击)(?:举盾|持盾|防御中?的?)(?:对手|敌人)[^。！？；;\n]{0,14}(?:更费|消耗更多|增加[^。！？；;\n]{0,6}消耗)[^。！？；;\n]{0,6}(?:精力|耐力|体力)",
        r"当敌人防御[^。！？；;\n]{0,12}攻击时[^。！？；;\n]{0,10}(?:增加|提高)[^。！？；;\n]{0,10}(?:精力|耐力)",
        r"(?:对(?:于)?防御(?:的)?敌人|敌人防御时)[^。！？；;\n]{0,16}(?:增加|提高)[^。！？；;\n]{0,10}(?:精力|耐力)",
        r"enhances? stamina-reducing attacks? against (?:guarding|blocking) (?:foes|enemies|blockers)",
    ),
}
_ANY_HEIGHT = r"(?:无论多高|不论多高|不管多高|任何高度|任意高度|再高)(?:的?(?:地方|位置))?"
# Check negation once at a possible match, shared by every rule in priority order.
_EFFECT_PATTERN = re.compile(_ACTIVE + "(?:" + "|".join(
    f"(?P<{label}>{'|'.join(patterns)})"
    for label, patterns in _EFFECT_RULES.items()
) + ")", re.IGNORECASE)
# Every rule above concerns falling, an ailment, damage, or stamina. Most
# bilingual guide passages have none of these words.
_EFFECT_TOPIC = re.compile(
    rf"{_FALL}|摔死|摔不死|毒|腐败|{_DAMAGE}|耐力|精力|体力|fall|poison|scarlet|damage|stamina",
    re.IGNORECASE,
)
_STATUS_REFERENCE = re.compile(
    r"(?P<statuses>(?:中毒|猩红腐败)(?:(?:、|和|与|及)(?:中毒|猩红腐败))*)"
    r"(?:量表|量槽)?的累积[，,\s]+(?:并)?(?:解除|治愈|消除)(?:上述|这些|同样的)异常状态"
)


def normalize_effect_text(value: str) -> str:
    """Share effect vocabulary between player phrasing and source passages."""
    value = normalize_combat_effects(value)
    value = re.sub(_ANY_HEIGHT + rf"(?=\s*{_FALL})", "任何高度", value)
    if not _EFFECT_TOPIC.search(value):
        return value
    return _EFFECT_PATTERN.sub(lambda match: match.lastgroup, value)


def requested_effects(value: str) -> tuple[str, ...]:
    return tuple(label for label in _EFFECT_RULES if re.search(_ACTIVE + label, value))


def requested_attack_boost(value: str) -> str | None:
    match = re.search(_ACTIVE + r'(?:提升|提高|增加|强化)(火|雷|魔力|圣|物理)(?:属性)?攻击力', value)
    return match[1] if match else None


def supports_effects(query: str, passages: tuple[str, ...]) -> bool:
    """Require evidence of the requested outcome and strength in owned prose."""
    effects = {effect for text in passages for effect in requested_effects(text)}
    for text in passages:
        for mention in _STATUS_REFERENCE.finditer(text):
            effects.update(f"解除{status}" for status in re.split(r"、|和|与|及", mention["statuses"]))
        if re.search(_ACTIVE + r"(?:提升|提高|增加)(?:物理|魔力|火|雷|圣)?(?:属性)?减伤率", text):
            effects.add("降低所受伤害")
    if "免除落下伤害" in effects:
        effects.add("减少落下伤害")
    requested = requested_effects(query)
    if not effects.issuperset(requested):
        return False
    for effect in ("免除落下伤害", "防止落下死亡"):
        if effect in requested and re.search(r"任何高度\s*" + effect, query):
            if not any(re.search(r"任何高度\s*" + effect, text) for text in passages):
                return False
    if "防止落下死亡" in requested and any(re.search(
        rf"(?:无法|不能|不会)(?:避免|防止|豁免)[^。！？;；]{{0,24}}{_FALL}[^。！？;；]{{0,16}}死亡"
        rf"|(?:无法|不能|不会)防止落下死亡|does not prevent death (?:from|by) fall",
        text,
    ) for text in passages):
        return False
    return True


_DIGITS = dict(zip('零〇一二两三四五六七八九', (0, 0, 1, 2, 2, 3, 4, 5, 6, 7, 8, 9)))
_UNITS = {'十': 10, '百': 100, '千': 1000}
_NONZERO = r"[一二两三四五六七八九]"
_TENS = rf"{_NONZERO}十{_NONZERO}?"
_HUNDREDS = rf"{_NONZERO}百(?:{_TENS}|[零〇]{_NONZERO})?"
_EXPLICIT_INTEGER = re.compile(
    rf"(?:[零〇]|{_NONZERO}|{_NONZERO}?十{_NONZERO}?|{_HUNDREDS}"
    rf"|{_NONZERO}千(?:{_HUNDREDS}|[零〇](?:{_TENS}|{_NONZERO}))?)"
)
_CN_NUMBER = r'[零〇一二两三四五六七八九十百千]+(?:点[零〇一二两三四五六七八九]+)?'
_RANGE_VALUE = rf'(?:{_CN_NUMBER}|\d+(?:\.\d+)?)'
_CN_RANGE = re.compile(
    rf'(介于|在)\s*({_RANGE_VALUE})\s*(?:点\s*)?(到|至|和|与|~|～|-)\s*({_RANGE_VALUE})'
)
_CN_SUFFIX = re.compile(rf'({_CN_NUMBER})\s*(?:点\s*)?(?:及|或)?(以下|以内|以上)')
CHINESE_UPGRADE = re.compile(
    rf'(强化\s*(?:等级)?\s*(?:到|为|至|[:：])?\s*\+?\s*)({_CN_NUMBER})(?=\s*(?:级|的|或|且|并|，|,|$))'
)
_CN_BOUND = re.compile(
    rf'(超过|低于|高于|小于|大于|等于|至少|最多|最少|至多|不到|不足|少于|多于|[<>≤≥=])\s*({_CN_NUMBER})'
)


def _decimal(text: str) -> str:
    integer, _, decimal = text.partition('点')
    # A missing place marker can change the amount tenfold. Do not convert
    # colloquial 二百五 into either 二百零五 or 二百五十 by guessing.
    if not _EXPLICIT_INTEGER.fullmatch(integer):
        raise ValueError("请写明完整数值或使用阿拉伯数字。")
    total = current = 0
    for char in integer:
        if char in _DIGITS:
            current = _DIGITS[char]
        else:
            total += (current or 1) * _UNITS[char]
            current = 0
    whole = str(total + current) if any(unit in integer for unit in _UNITS) else ''.join(str(_DIGITS[c]) for c in integer)
    return whole + ('.' + ''.join(str(_DIGITS[c]) for c in decimal) if decimal else '')


def chinese_integer(text: str) -> int:
    """Convert a bounded integer literal already isolated from a unit or name."""
    if not 1 <= len(text) <= 12 or any(char not in _DIGITS and char not in _UNITS for char in text):
        raise ValueError("请指定整数。")
    return int(_decimal(text))


def chinese_numbers(text: str) -> str:
    """Normalize numerals only in explicit comparison and upgrade positions."""
    def number(value: str) -> str:
        return value if value[0].isdigit() else _decimal(value)

    text = CHINESE_UPGRADE.sub(lambda m: m[1] + _decimal(m[2]), text)
    text = _CN_RANGE.sub(lambda m: m[1] + number(m[2]) + m[3] + number(m[4]), text)
    text = _CN_SUFFIX.sub(lambda m: _decimal(m[1]) + m[2], text)
    return _CN_BOUND.sub(lambda m: m[1] + _decimal(m[2]), text)


@dataclass(frozen=True, slots=True)
class ConditionGrouping:
    clauses: tuple[tuple[dict[str, Any], ...], ...] = ()
    interpretation: str = ""
    ambiguous: bool = False
    interpretation_en: str = ""


def grouped_branches(text: str, spans: list[tuple[int, int, dict[str, Any]]], *, or_first: bool = False):
    """Preserve the original three-value interface for callers without localized labels."""
    group = group_conditions(text, spans, labels_en={}, or_first=or_first)
    return group.clauses, group.interpretation, group.ambiguous


def group_conditions(
    text: str, spans: list[tuple[int, int, dict[str, Any]]], *,
    labels_en: Mapping[int, str], or_first: bool = False,
) -> ConditionGrouping:
    """Return DNF clauses and an explicit reading; punctuation scopes a sentence."""
    tokens: list[Any] = []
    previous = 0
    ambiguous = False
    for start, end, atom in spans:
        gap = text[previous:start]
        # A comma separates sentence requirements, rather than becoming an
        # arbitrary precedence rule inside the preceding alternative group.
        for part in re.finditer(r'[()（）]|[，,；;]|并且|而且|同时|以及|或者|或是|或(?!许)|要么|且|并|和|与|及', gap):
            value = part[0]
            tokens.append('(' if value in '(（' else ')' if value in ')）' else
                          'sentence' if value in '，,；;' else 'or' if value.startswith('或') or value=='要么' else 'and')
        # Keep both readings on the same leaf without changing the predicate
        # dictionaries consumed by retrieval and evidence checks.
        tokens.append((atom, labels_en.get(start, "")))
        previous = end
    tokens.extend('(' if m[0] in '(（' else ')' for m in re.finditer(r'[()（）]', text[previous:]))
    cleaned = []
    for token in tokens:
        if isinstance(token, str) and token in ('and', 'or', 'sentence'):
            if not cleaned or cleaned[-1] == '(':
                continue
            if cleaned[-1] == 'sentence' and token in ('and', 'or'):
                if token == 'or':
                    cleaned[-1] = 'or'
                continue
        if cleaned and (isinstance(cleaned[-1], tuple) or cleaned[-1] == ')') and (isinstance(token, tuple) or token == '('):
            cleaned.append('and')
        cleaned.append(token)
    while cleaned and cleaned[-1] in ('and', 'or', 'sentence'):
        cleaned.pop()
    if not cleaned:
        return ConditionGrouping()
    # Mixed unpunctuated connectives have another plausible reading. Keep a
    # selectable alternative instead of silently imposing a grouping.
    segment = []
    depth = 0
    for token in cleaned:
        if token == '(':
            depth += 1
            if depth > 128:
                raise ValueError('条件分组嵌套过深，请分开查询。')
        elif token == ')':
            depth -= 1
        elif token == 'sentence':
            ambiguous |= 'and' in segment and 'or' in segment
            segment = []
        elif depth == 0 and isinstance(token, str):
            segment.append(token)
    ambiguous |= 'and' in segment and 'or' in segment
    at = 0
    precedence = {'sentence': 0, 'or': 2 if or_first else 1, 'and': 1 if or_first else 2}
    def parse(minimum=0):
        nonlocal at
        if at >= len(cleaned):
            raise ValueError('连接词后缺少条件。')
        token = cleaned[at]
        at += 1
        if token == '(':
            node = parse()
            if at >= len(cleaned) or cleaned[at] != ')':
                raise ValueError('条件分组的括号没有配对。')
            at += 1
        elif isinstance(token, tuple):
            node = ('atom', *token)
        else:
            raise ValueError('连接词附近缺少条件。')
        while at < len(cleaned) and cleaned[at] != ')':
            op = cleaned[at]
            if not isinstance(op, str) or op not in precedence:
                raise ValueError('条件分组不完整。')
            priority = precedence[op]
            if priority < minimum:
                break
            at += 1
            node = ('or' if op == 'or' else 'and', node, parse(priority + 1))
        return node
    tree = parse()
    if at != len(cleaned):
        raise ValueError('条件分组的括号没有配对。')
    # A removed condition still occupies its position while parsing. Prune
    # afterwards so cancelling B in A, (B or C) leaves A and C.
    def prune(node):
        if node[0] == 'atom':
            return None if node[1]['kind'] == 'ignored' else node
        left, right = prune(node[1]), prune(node[2])
        return (node[0], left, right) if left and right else left or right
    if any(atom['kind'] == 'ignored' for _, _, atom in spans):
        tree = prune(tree)
        if tree is None:
            return ConditionGrouping()
    def expand(node):
        if node[0] == 'atom':
            return [[node[1]]]
        left, right = expand(node[1]), expand(node[2])
        if (len(left) + len(right) if node[0]=='or' else len(left) * len(right)) > MAX_CONDITION_BRANCHES:
            raise ValueError('条件分组过多，请缩小本次搜索范围。')
        return left + right if node[0] == 'or' else [a+b for a in left for b in right]
    def label(node) -> tuple[str, str]:
        if node[0] == 'atom':
            return node[1]['label'], node[2]
        left, left_en = label(node[1])
        right, right_en = label(node[2])
        zh = '(' + left + (' 或 ' if node[0] == 'or' else ' 且 ') + right + ')'
        en = f"({left_en} {node[0]} {right_en})" if left_en and right_en else ""
        return zh, en
    clauses = tuple(tuple(branch) for branch in expand(tree))
    zh, en = label(tree)
    return ConditionGrouping(clauses, zh, ambiguous, en)
