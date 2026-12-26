"""Named actions whose damage can be explicitly strengthened in owned item prose."""
from __future__ import annotations

from collections.abc import Collection, Iterator, Mapping
import re


_ACTIONS = {
    "jump": ("强化跳跃攻击", r"跳跃攻击|跳劈|跳斩|跳砍",
             r"jump(?:ing)? attacks?|jump(?:ing)?(?= (?:and|or) charged? attacks?)"),
    "charge": ("强化蓄力攻击", r"蓄力攻击|蓄力重击",
               r"charged? (?:heavy )?attacks?|charged?(?= (?:and|or) jump(?:ing)? attacks?)"),
    "critical": ("强化致命一击", r"致命一击|处决", r"critical (?:hits?|attacks?)"),
    "guard_counter": ("强化防御反击", r"防御反击|格挡反击", r"guard[ -]counters?"),
    "skill": ("提升战技攻击力", r"战技|武器技能", r"(?:weapon )?skills?"),
    "sorcery": ("提升魔法威力", r"魔法", r"sorcer(?:y|ies)"),
    "incantation": ("提升祷告威力", r"祷告", r"incantations?"),
}
COMBAT_EFFECTS = {name: value[0] for name, value in _ACTIONS.items()}
_CN_ACTION = "(?:" + "|".join(value[1] for value in _ACTIONS.values()) + ")"
_EN_ACTION = "(?:" + "|".join(value[2] for value in _ACTIONS.values()) + ")"
_ACTION = re.compile("|".join(f"(?P<{name}>{cn}|{en})" for name, (_, cn, en) in _ACTIONS.items()), re.I)
_CN_JOIN = r"(?:和|与|及|以及|、|或者|或是|或)"
_EN_JOIN = r"(?:,? (?:and|or|as well as) |, )"
_JOIN = re.compile(rf"{_CN_JOIN}|{_EN_JOIN}", re.I)
_CN_POWER = r"(?:(?:所)?造成)?的?(?:攻击力|威力|伤害|输出)"
_EN_POWER = r"(?:attack power|damage|potency|power)"
_CN_BOOST = r"(?:提升|提高|增强|增加|强化|加强)"
_CN_END = (
    rf"(?=$|[\s，,。.！!？?；;：:（）()、+\d]|{_CN_JOIN}|并|且|但|同时|吗|呢|吧|了|"
    r"护符|戒指|的(?:护符|武器|装备|道具|物品|防具|头盔|戒指|同时|是哪|有哪))"
)
# The source can already contain an exact label. Apply the same boundary
# checks there as in the paraphrase matcher, including unexpanded lists.
COMBAT_PATTERNS = {
    name: rf"{re.escape(label)}{_CN_END}(?!{_CN_JOIN}{_CN_ACTION})"
    for name, label in COMBAT_EFFECTS.items()
}
_CN_PHRASE = re.compile(
    rf"(?P<verb>{_CN_BOOST}|加|使|让)?"
    rf"(?P<actions>{_CN_ACTION}(?:(?:{_CN_POWER})?{_CN_JOIN}{_CN_ACTION}){{0,6}})"
    rf"(?P<power>{_CN_POWER})?"
    rf"(?P<result>(?:都|同时)?(?:能|会)?(?:{_CN_BOOST}|更高|加成|增伤|更有威力|打得更(?:疼|痛)|造成更多伤害))?"
)
_EN_PHRASE = re.compile(
    r"\b(?:(?P<verb>(?:boost|enhance|increase|raise|improve|strengthen|buff|make)s?|damage (?:boost|bonus) (?:to|for)) "
    rf"(?:the )?(?:(?:{_EN_POWER})(?: dealt| inflicted| done)? (?:of|from|with|by) )?(?:both )?)?"
    rf"(?P<actions>{_EN_ACTION}(?:(?: {_EN_POWER})?{_EN_JOIN}{_EN_ACTION}){{0,6}})"
    rf"(?: (?P<power>{_EN_POWER}))?"
    r"(?: (?P<result>(?:deals?|inflicts?) (?:more|increased|extra) damage|stronger|boost|bonus|"
    r"(?:is |are )?(?:increased|boosted|enhanced)))?\b", re.I,
)
_ACTION_PATTERNS = (
    (re.compile(_CN_ACTION), _CN_PHRASE),
    (re.compile(_EN_ACTION, re.I), _EN_PHRASE),
)
_EN_END = re.compile(
    r"$|[.,?!;:()+\d]|\s+(?:[+\d]|and|or|but|while|when|by|for|with|instead|only|talismans?|weapons?|items?)\b",
    re.I,
)
_CN_ENDING = re.compile(_CN_END)
_INCOMING = re.compile(
    r"(?:所受|受到|承受|遭受)的?\s*$|\b(?:incoming|(?:taken|received) from|resistance to)"
    r"\s*(?:the )?$", re.I,
)
_NEGATED = re.compile(
    r"(?:无法|不能|不会|没有|并非|不再|未能|从未|不要|不|取消|移除|降低|减少)"
    r"(?:明显|大幅|额外|直接|同时|实际|显著|有效|再|提供|享受|获得|给予|触发|通过其他方式){0,2}\s*$"
    r"|\b(?:cannot|never|not|neither|nor|no(?: longer)?|without|(?:is|does|do|wo|ca|could)n['’]t|"
    r"removes?|reduces?|lowers?)(?: (?:directly|actually|also|significantly|greatly|further|both|"
    r"added|grants?|provides?|gives?|able to|an?|the|any)){0,3}\s*$", re.I,
)
_SHARED_NEGATION = re.compile(
    r"(?:(?:" + "|".join(COMBAT_EFFECTS.values()) +
    r"|恢复(?:生命值?|专注值?|血量)|回[血蓝]|(?:restores?|replenish(?:es)?|recovers?) "
    r"(?:your )?(?:hp|health|hit points?|fp|focus points?))\s*(?:" + _CN_JOIN + r"|and|or)\s*){1,6}$", re.I,
)
_OR = re.compile(r"或者|或是|或(?!许)|\bor\b", re.I)
_AND = re.compile(r"和|与|及|\band\b|\bas well as\b", re.I)
_SOURCE_BOUNDARY = re.compile(rf"(?P<alternative>{_OR.pattern})|[。！？!?；;\n]|\.(?!\d)|\Z", re.I)


def negated_action(text: str, start: int) -> bool:
    prefix = text[max(0, start - 112):start]
    if previous := _SHARED_NEGATION.search(prefix):
        prefix = prefix[:previous.start()]
    return bool(_NEGATED.search(prefix))


def supports_effect_group(text: str, effects: Collection[str], other_patterns: Mapping[str, str]) -> bool:
    """A single passage can assert separate facts, but alternatives cannot be pooled."""
    wanted = frozenset(effects)

    def positions(effect: str) -> Iterator[int]:
        pattern = COMBAT_PATTERNS.get(effect) or other_patterns[effect]
        for match in re.finditer(pattern, text):
            if not negated_action(text, match.start()):
                yield match.start()

    if len(wanted) < 2 or not _OR.search(text):
        return all(next(positions(effect), None) is not None for effect in wanted)

    hits = {key: tuple(positions(key)) for key in wanted}
    if not all(hits.values()):
        return False
    # Keep one choice per sentence. The state is bounded by the small effect vocabulary.
    possible: set[frozenset[str]] = {frozenset()}
    events = iter(sorted((pos, key) for key, points in hits.items() for pos in points))
    hit = next(events, None)
    choices = []
    for boundary in _SOURCE_BOUNDARY.finditer(text):
        choice = set()
        while hit and hit[0] < boundary.start():
            choice.add(hit[1])
            hit = next(events, None)
        choices.append(frozenset(choice))
        if not boundary["alternative"]:
            possible = {previous | choice for previous in possible for choice in choices}
            if wanted in possible:
                return True
            choices.clear()
    return False


def _explicit_boost(match: re.Match[str]) -> bool:
    verb, power, result = match["verb"], match["power"], match["result"]
    if not (verb or result):
        return False
    if _INCOMING.search(match.string[max(0, match.start() - 40):match.start()]):
        return False
    tail = match.string[match.end():match.end() + 24]
    if match.re is _CN_PHRASE:
        if not _CN_ENDING.match(tail):
            return False
        if result:
            return bool(power or result.endswith(("增伤", "更有威力", "更疼", "更痛", "更多伤害"))
                        or (verb in ("使", "让") and re.match(r"\s*\d+%", tail)))
        return verb not in ("使", "让") and bool(power or verb in ("强化", "增强", "加强"))
    if not _EN_END.match(tail):
        return False
    if verb:
        return bool(result) or verb.casefold() not in ("make", "makes")
    return bool(power or result.casefold().startswith(("deal", "inflict")))


def _leading_power(match: re.Match[str]) -> tuple[int, int, str] | None:
    """Keep the complete first claim in 'jump attack damage and critical hit chance'."""
    if not match["verb"] or not (join := _JOIN.search(match["actions"])):
        return None
    first = match.re.fullmatch(match.string, match.start(), match.start("actions") + join.start())
    if not first or not first["power"] or not _explicit_boost(first):
        return None
    action = _ACTION.fullmatch(first["actions"])
    if not action:
        return None
    return first.start(), first.end(), COMBAT_EFFECTS[action.lastgroup] + " "


def _boosts(text: str) -> Iterator[tuple[int, int, str]]:
    """Expand only verbs shared by a list of explicit offensive actions."""
    for action_pattern, pattern in _ACTION_PATTERNS:
        if not action_pattern.search(text):
            continue
        for match in pattern.finditer(text):
            if not _explicit_boost(match):
                if first := _leading_power(match):
                    yield first
                continue
            actions = match["actions"]
            alternatives = _OR.search(actions) and not _AND.search(actions)
            parts = []
            end = 0
            for action in _ACTION.finditer(actions):
                if parts:
                    parts.append("或" if alternatives or _OR.search(actions[end:action.start()]) else "和")
                parts.append(COMBAT_EFFECTS[action.lastgroup])
                end = action.end()
            yield match.start(), match.end(), "".join(parts)


def normalize_combat_effects(text: str) -> str:
    parts = []
    previous = 0
    for start, end, label in sorted(_boosts(text)):
        parts.extend((text[previous:start], label))
        previous = end
    return "".join((*parts, text[previous:])) if parts else text


def combat_spans(text: str) -> tuple[tuple[int, int], ...]:
    return tuple(sorted((start, end) for start, end, _ in _boosts(text)))
