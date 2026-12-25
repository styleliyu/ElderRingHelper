"""Read explicit attribute scaling grades without assuming any library's grade order."""
from __future__ import annotations

from dataclasses import dataclass
import re


_FIELDS = {
    "strength": ("力量", "力气", "strength", "str"),
    "dexterity": ("灵巧", "敏捷", "dexterity", "dex"),
    "intelligence": ("智力", "intelligence", "int"),
    "faith": ("信仰", "faith", "fai", "fth"),
    "arcane": ("感应", "arcane", "arc"),
}
_ALIASES = {name: field for field, names in _FIELDS.items() for name in names}
_NAME = "|".join(re.escape(name) if not name.isascii() else rf"(?<![a-z]){name}(?![a-z])"
                 for name in _ALIASES)
_ATTRIBUTE = re.compile(_NAME, re.I)
_OR = r"或(?:者|是)?|要么|\bor\b"
_JOIN = rf"(?:和|与|及|、|&|\band\b|{_OR})"
_GROUP = rf"(?P<fields>(?:{_NAME})(?:\s*{_JOIN}\s*(?:{_NAME})){{0,4}})"
# At the end of a grade-first phrase another attribute may begin a new
# requirement. Only share its grade across a complete, unqualified list.
_TAIL_GROUP = rf"(?P<fields>(?:{_NAME})(?:\s*{_JOIN}\s*(?:{_NAME})(?=\s*(?:[,，;；?？。.]|$)))?)"
_SCALE = r"(?:(?:属性|能力)?补正(?:等级|级别|档位|评级)?|(?<![a-z])(?:attribute )?(?:scaling|scales?)(?![a-z]))"
_MARKER = re.compile(_SCALE, re.I)
_MIN = r">=|≥|至少|最少|不低于|不小于|[高大]于或?等于|at least|no (?:lower|less|worse) than|at or above"
_UNSUPPORTED = (
    r"!=|≠|<=|≤|[<>]|不是|非|不为|至多|最多|不高于|不超过|[高低大小]于|超过|"
    r"at most|below|above|under|over|(?:lower|less|higher|better|more) than|not"
)
_GRADE = (
    rf"(?:(?P<min>{_MIN})|(?P<unsupported>{_UNSUPPORTED})|=|等于|exactly|equal to)?"
    r"\s*(?:(?:grade|rank|tier)\s+)?(?<![a-z'’])(?P<grade>[a-z](?:\+{1,2}|-(?![a-z]))?|-)"
    r"(?![a-z+\d])(?:\s*(?:级|档|[- ]?(?:grade|rank(?:ed)?|tier)\b))?"
    r"(?:\s*(?P<higher>(?:或|及)?以上|或更[高好]|or (?:higher|better|above)\b))?"
)
_LINK = r"\s*(?:均|都|\b(?:are )?both\b)?\s*(?:为|是|达到|要求|[:：]|\bis\b|\bof\b)?\s*"
_IN = r"\s*(?:(?:in|with|for)\s+)?"
# Require both the scaling marker and an attribute. No grade is inferred from
# the letters in an item name, an attribute requirement, or an upgrade level.
_PATTERNS = tuple(re.compile(pattern, re.I) for pattern in (
    rf"{_GROUP}\s*的?\s*{_SCALE}{_LINK}{_GRADE}",
    rf"{_GRADE}\s*{_GROUP}\s*{_SCALE}",
    rf"{_GROUP}{_LINK}{_GRADE}\s*{_SCALE}",
    rf"{_GRADE}\s*{_SCALE}{_IN}{_TAIL_GROUP}",
    rf"{_SCALE}{_IN}{_GROUP}{_LINK}{_GRADE}",
    rf"{_SCALE}{_LINK}{_GRADE}{_IN}{_TAIL_GROUP}",
))
_SHARED = re.compile(rf"(?P<fields>{_NAME}){_LINK}{_GRADE}", re.I)
_SEPARATOR = re.compile(rf"\s*(?:{_JOIN}|[，,;；]|并?且)\s*", re.I)
_MISSING = re.compile(
    rf"{_SCALE}{_LINK}(?:{_MIN}|{_UNSUPPORTED}|[=0-9]|[a-z]{{1,3}}[+-]{{3,}}"
    r"|(?:从|介于|from |between )\s*[a-z](?![a-z])|([a-z])\1+|[b-z](?![a-z])|a(?=\s*(?:级|档|的|$)))"
    rf"|(?<![a-z'’])[b-z]\s*{_SCALE}", re.I,
)
_PREFIX = re.compile(
    rf"(?:{_OR}|不要|不|无需|没有|排除|并非|不是|不含|不带|不需要|\b(?:not|without|except|exclude|excluding))"
    r"[\s,，(（]*$", re.I,
)
_SUFFIX = re.compile(
    rf"[\s,，)）]*(?:{_OR}|二选一|任选其一|(?:或|及)?以下|[/~-]|(?:[至到、和与及]|and\b|to\b)\s*[a-z](?![a-z]))",
    re.I,
)
_ARTICLE = re.compile(r"\s+(?!(?:at|in|with|and|or|on|for|but|from|to)\b)[a-z]", re.I)
_LOGIC = re.compile(rf"[()（）]|{_OR}", re.I)
_AMBIGUOUS = "补正条件请为每项属性明确指定一个等级或最低等级，多项属性须同时满足。"


@dataclass(frozen=True, slots=True)
class ScalingTerms:
    text: str
    selected: dict[str, str]
    applied: tuple[dict[str, str], ...]
    issues: tuple[str, ...]


def _share_marker(text: str, found: list[re.Match[str]]) -> tuple[re.Match[str], ...]:
    """An adjacent named grade may inherit the marker, never a numeric requirement."""
    if not found:
        return ()
    for other in _SHARED.finditer(text):
        if any(other.start() < m.end() and m.start() < other.end() for m in found):
            continue
        if any(_SEPARATOR.fullmatch(text, m.end(), other.start()) or
               _SEPARATOR.fullmatch(text, other.end(), m.start()) for m in found):
            found.append(other)
    return tuple(sorted(found, key=lambda m: m.start()))


def _matches(text: str) -> tuple[re.Match[str], ...]:
    matches = sorted((m for pattern in _PATTERNS for m in pattern.finditer(text)),
                     key=lambda m: (m.start(), -m.end()))
    found = []
    for match in matches:
        if found and match.start() < found[-1].end():
            # A preceding phrase can end in the first field of a possible
            # list, e.g. "S scaling in Faith and INT scaling B".
            if match.end() <= found[-1].end():
                continue
            match = match.re.search(text, found[-1].end(), match.end())
            if match is None:
                continue
        if (match["grade"].casefold() == "a" and not match["min"] and not match["higher"]
                and _ARTICLE.match(text, match.end())
                and (match[0].lstrip().casefold().startswith("a ") or " of a" in match[0].casefold())):
            continue
        found.append(match)
    return _share_marker(text, found)


def scaling_spans(text: str) -> tuple[tuple[int, int], ...]:
    if not _MARKER.search(text):
        return ()
    return tuple(match.span() for match in _matches(text))


def scaling_alternatives(text: str) -> int:
    """Count ORs whose own enclosing group contains a grade, excluding grade suffixes."""
    spans = scaling_spans(text)
    groups = [(0, 0)]
    count = 0
    for token in _LOGIC.finditer(text):
        if token[0] in "(（":
            groups.append((token.end(), 0))
        elif token[0] in ")）":
            if len(groups) > 1:
                start, alternatives = groups.pop()
                if any(start <= left < token.start() for left, _ in spans):
                    count += alternatives
        elif not any(left <= token.start() < right for left, right in spans):
            start, alternatives = groups[-1]
            groups[-1] = (start, alternatives + 1)
    return count + sum(alternatives for _, alternatives in groups)


def scaling_terms(text: str, ignored: tuple[str, ...]) -> ScalingTerms:
    """Bind grades to fields. The repository validates available grades and their order."""
    if not _MARKER.search(text):
        return ScalingTerms(text, {}, (), ())
    selected: dict[str, str] = {}
    applied = []
    issues = []
    residual = list(text)
    matches = _matches(text)
    for match in matches:
        residual[match.start():match.end()] = " " * len(match[0])
    remaining = "".join(residual)
    for match in matches:
        fields = tuple(_ALIASES[name.casefold()] for name in _ATTRIBUTE.findall(match["fields"]))
        if (match["unsupported"] or re.search(_OR, match["fields"], re.I)
                or _PREFIX.search(text[:match.start()]) or _SUFFIX.match(remaining, match.end())):
            issues.append(_AMBIGUOUS)
            continue
        lower = bool(match["min"] or match["higher"])
        grade = match["grade"].upper()
        value = (">=" if lower else "") + grade
        for field in fields:
            key = f"scaling.{field}"
            token = f"equipment:scaling:{field}"
            if token in ignored:
                continue
            if key in selected:
                if selected[key] != value:
                    issues.append(_AMBIGUOUS)
                continue
            selected[key] = value
            rank = ("≥ " if lower else "") + grade
            applied.append({"id": token, "label": f"{_FIELDS[field][0]}补正 {rank}",
                            "label_en": f"{field.title()} scaling {rank}"})
    if _MISSING.search(remaining):
        issues.append(_AMBIGUOUS)
    return ScalingTerms(remaining, selected, tuple(applied), tuple(dict.fromkeys(issues)))
