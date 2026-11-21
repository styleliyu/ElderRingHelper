"""Parse connective structure around already recognized, sourced conditions."""
from __future__ import annotations

import re
from typing import Any


EFFECTS = {
    'hp': ('恢复生命', r'回血|恢复(?:生命(?:值)?|血量|hp)'),
    'fp': ('恢复专注', r'回蓝|恢复(?:专注值|专注|fp)'),
}
EFFECT_PATTERN = re.compile('|'.join(f'(?P<{key}>{pattern})' for key, (_, pattern) in EFFECTS.items()))


def fall_effect_text(value: str) -> str:
    """Normalize explicit landing effects without changing unrelated exclusions."""
    falling = r"(?:(?:从)?(?:高处|高空|再高的地方|很高的地方)(?:跳下来|跳下|掉下来|落下)|摔下去|坠落|落下)"
    connector = r"(?:之后|的时候|时|后)?(?:也|能|可以)?"
    value = re.sub(falling + connector + r"(?:不会死(?:亡)?|不至于死|不摔死)", "防止落下死亡", value)
    value = re.sub(falling + connector + r"(?:不掉血|不扣血)", "免除落下伤害", value)
    return re.sub(falling + connector + r"(?:少掉血|少扣血)", "减少落下伤害", value)


def chinese_numbers(text: str) -> str:
    """Normalize integer words only beside a numeric comparator, never names."""
    digits = dict(zip('零〇一二两三四五六七八九', (0, 0, 1, 2, 2, 3, 4, 5, 6, 7, 8, 9)))
    def number(match):
        integer, _, decimal = match[2].partition('点')
        value, total, current = integer, 0, 0
        for char in value:
            if char in digits:
                current = digits[char]
            else:
                total += (current or 1) * {'十': 10, '百': 100, '千': 1000}[char]
                current = 0
        whole = str(total + current) if any(unit in integer for unit in '十百千') else ''.join(str(digits[c]) for c in integer)
        return match[1] + whole + ('.'+''.join(str(digits[c]) for c in decimal) if decimal else '')
    text = re.sub(r'([零〇一二两三四五六七八九十百千]+(?:点[零〇一二两三四五六七八九]+)?)(以下|以内|以上)',
                  lambda m: chinese_numbers('等于'+m[1])[2:] + m[2], text)
    return re.sub(r'(超过|低于|高于|小于|大于|等于|至少|最多|最少|至多|[<>≤≥=])\s*([零〇一二两三四五六七八九十百千]+(?:点[零〇一二两三四五六七八九]+)?)', number, text)


def grouped_branches(text: str, spans: list[tuple[int, int, dict[str, Any]]], *, or_first: bool = False):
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
        tokens.append(atom)
        previous = end
    tokens.extend('(' if m[0] in '(（' else ')' for m in re.finditer(r'[()（）]', text[previous:]))
    cleaned = []
    for token in tokens:
        if isinstance(token, str) and token in ('and', 'or', 'sentence'):
            if not cleaned or cleaned[-1] == '(':
                continue
        if cleaned and (isinstance(cleaned[-1], dict) or cleaned[-1] == ')') and (isinstance(token, dict) or token == '('):
            cleaned.append('and')
        cleaned.append(token)
    while cleaned and cleaned[-1] in ('and', 'or', 'sentence'):
        cleaned.pop()
    if not cleaned:
        return (), '', False
    # Mixed unpunctuated connectives have another plausible reading. Keep a
    # selectable alternative instead of silently imposing a grouping.
    segment = []
    depth = 0
    for token in cleaned:
        if token == '(':
            depth += 1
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
        elif isinstance(token, dict):
            node = ('atom', token)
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
    def expand(node):
        if node[0] == 'atom':
            return [[node[1]]]
        left, right = expand(node[1]), expand(node[2])
        if (len(left) + len(right) if node[0]=='or' else len(left) * len(right)) > 128:
            raise ValueError('条件分组过多，请缩小本次搜索范围。')
        return left + right if node[0] == 'or' else [a+b for a in left for b in right]
    def label(node):
        if node[0] == 'atom':
            return node[1]['label']
        return '(' + label(node[1]) + (' 或 ' if node[0] == 'or' else ' 且 ') + label(node[2]) + ')'
    return tuple(tuple(branch) for branch in expand(tree)), label(tree), ambiguous
