"""Named actions whose damage can be explicitly strengthened in owned item prose."""
from __future__ import annotations

import re


_ACTIONS = {
    "jump": ("强化跳跃攻击", r"跳跃攻击|跳劈|跳斩|跳砍", r"jump(?:ing)? attacks?"),
    "charge": ("强化蓄力攻击", r"蓄力攻击|蓄力重击", r"charged attacks?"),
    "critical": ("强化致命一击", r"致命一击|处决", r"critical (?:hits?|attacks?)"),
    "guard_counter": ("强化防御反击", r"防御反击|格挡反击", r"guard counters?"),
    "skill": ("提升战技攻击力", r"战技|武器技能", r"(?:weapon )?skills?"),
    "sorcery": ("提升魔法威力", r"魔法", r"sorcer(?:y|ies)"),
    "incantation": ("提升祷告威力", r"祷告", r"incantations?"),
}
COMBAT_EFFECTS = {name: value[0] for name, value in _ACTIONS.items()}
COMBAT_PATTERNS = {
    name: re.escape(label) + r"(?!(?:的)?(?:速度|消耗|次数|持续时间|范围|后摇|距离))"
    for name, label in COMBAT_EFFECTS.items()
}
_CN_LABELS = {alias: label for label, names, _ in _ACTIONS.values() for alias in names.split("|")}
_SUBJECTS = "|".join(map(re.escape, sorted(_CN_LABELS, key=len, reverse=True)))
_PAIR = re.compile(
    rf"(?P<left>{_SUBJECTS})(?P<connector>和|与|及|或)(?P<right>{_SUBJECTS})"
    r"的?(?:攻击力|威力|伤害)(?:都|同时)?(?:能|会)?(?:提升|提高|增强|增加|加强)"
)


def _boost(chinese: str, english: str) -> str:
    subject, action = f"(?:{chinese})", f"(?:{english})"
    power = r"(?:攻击力|威力|伤害|输出)"
    return (
        rf"(?:提升|提高|增强|增加|强化|加强|加){subject}(?:造成)?的?{power}"
        rf"|强化{subject}(?![、和与及]|后|时|成功|命中|速度|消耗|次数|的(?:蓄力|速度|持续|消耗))"
        rf"|(?:使|让){subject}(?:的?{power})?(?:强化|增强|提高|提升)(?=\s*\d+%)"
        rf"|(?:让|使)?{subject}(?:的?{power}(?:更高|提高|提升|增加)|打得更(?:疼|痛))"
        rf"|\b(?:boost|enhance|increase|raise|improve)s? (?:the )?"
        rf"(?:(?:power|potency|damage|attack power) (?:of|from) {action}"
        rf"|{action}(?: damage| power| potency| attack power)?)\b"
        r"(?! (?:speed|range|cost|duration|recovery|resistance|defense|after)\b)"
    )


_ATTACK_BOOST = re.compile("|".join(
    f"(?P<{name}>{_boost(chinese, english)})"
    for name, (_, chinese, english) in _ACTIONS.items()
), re.I)
_NEGATED = re.compile(
    r"(?:无法|不能|不会|没有|并非|不再|未能|从未|不要|不)(?:明显|大幅|额外|直接|同时)?\s*$"
    r"|\b(?:cannot|never|not|no longer|doesn't|doesn’t|won't|won’t)(?: (?:directly|actually|also))?\s*$", re.I,
)


def negated_action(text: str, start: int) -> bool:
    return bool(_NEGATED.search(text[max(0, start - 32):start]))


def normalize_combat_effects(text: str) -> str:
    text = _PAIR.sub(lambda m: _CN_LABELS[m["left"]] + m["connector"] + _CN_LABELS[m["right"]], text)
    return _ATTACK_BOOST.sub(lambda match: COMBAT_EFFECTS[match.lastgroup], text)


def combat_spans(text: str) -> tuple[tuple[int, int], ...]:
    return tuple(match.span() for pattern in (_PAIR, _ATTACK_BOOST) for match in pattern.finditer(text))
