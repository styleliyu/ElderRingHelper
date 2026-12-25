"""Resolve one content scope for a whole query, outside names and quoted source text."""
from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from functools import lru_cache
import re

from elden_rag.retrieval.base import normalize_query


_CONFLICT = (
    "本体和 DLC 的范围要求不一致，请明确选择一种范围，或分开查询。",
    "The base game and DLC filters conflict. Choose one scope or search each separately.",
)
_MANUAL = (
    "输入中的本体／DLC条件与手动范围冲突，请调整其中一项。",
    "The base game or DLC condition conflicts with your selected scope. Change one of them.",
)
_UNAVAILABLE = (
    "当前库无法可靠区分本体和 DLC，撤销范围条件后可按原句搜索。",
    "This dataset cannot reliably separate the base game and DLC. Remove the scope filter to search the text.",
)
_QUOTED = re.compile(r'「[^」]*」|“[^”]*”|"[^"]*"|《[^》]*》')
_PREFIX = re.compile(
    r"(?:(?P<exclude>不属于|不包含|不含|不包括|不算|不要|排除|去掉|非|除了?|不是|并非|"
    r"\bnon[- ]|\b(?:no|not(?: from| in)?|outside(?: of)?|without|exclude|excluding|except(?: for)?)\b"
    r"(?:\s+the)?)|(?P<include>包括|包含|含|\bincluding(?: the)?)|"
    r"(?P<only>只看|仅看|限定|仅限|只要|只限|仅|\bonly(?: in)?(?: the)?))\s*$"
)
_SUFFIX = re.compile(
    r"\s*(?:(?P<outside>以外|之外|除外)|(?P<only>限定|专属|[- ]?only\b)|在内|里|中(?!盾|型|毒)|内)"
)
_JOIN = re.compile(r"\s*(?:与|和|及|、|或者?|以及|/|\+|and|or|and/or)\s*(?:the\s+)?")
_BOTH = re.compile(r"^\s*(?:都可以|均可以|都行|均可|都有|都要|都算|都包括)")
_OPPOSITE = {"dlc": "base", "base": "dlc"}


@dataclass(frozen=True, slots=True)
class ScopeTerms:
    text: str
    scope: str | None = None
    words: tuple[str, ...] = ()
    conflict: bool = False
    exclusive: bool = False

    def issue(self, manual: str | None, *, supported: bool) -> tuple[str, str] | None:
        if self.conflict:
            return _CONFLICT
        if self.scope and not supported:
            return _UNAVAILABLE
        if self.scope and manual not in (None, "all", self.scope):
            return _MANUAL
        return None


@dataclass(frozen=True, slots=True)
class _Mention:
    start: int
    end: int
    scope: str
    exclusive: bool
    conflict: bool


@lru_cache(maxsize=16)
def _pattern(aliases: tuple[tuple[str, str], ...]) -> re.Pattern[str]:
    terms = "|".join(re.escape(word) for word, _ in aliases)
    return re.compile(rf"(?<![a-z])(?:{terms})(?![a-z])" if terms else r"(?!)")


def _mention(text: str, match: re.Match[str], scope: str) -> _Mention:
    start, end = match.span()
    before = _PREFIX.search(text, max(0, start - 48), start)
    after = _SUFFIX.match(text, end)
    exclude = bool(before and before["exclude"] or after and after["outside"])
    include = bool(before and before["include"])
    only = bool(before and before["only"] or after and after["only"])
    return _Mention(
        before.start() if before else start, after.end() if after else end,
        _OPPOSITE[scope] if exclude else "all" if include else scope,
        exclude or only, include and (exclude or only),
    )


def scope_terms(text: str, table: Mapping[str, Sequence[str]]) -> ScopeTerms:
    aliases = {normalize_query(term): key for key in _OPPOSITE for term in table.get(key, ()) if term.strip()}
    aliases.update({"base game": "base", "base-game": "base"})
    pattern = _pattern(tuple(sorted(aliases.items(), key=lambda pair: -len(pair[0]))))
    if not pattern.search(text):
        return ScopeTerms(text)
    # Match the same retraction as the condition parser before deciding scope.
    text = re.sub(r"(?:不是|并非).*?而是", "", text)
    unquoted = _QUOTED.sub(lambda match: " " * len(match[0]), text)
    found = [_mention(text, m, aliases[m[0]]) for m in pattern.finditer(unquoted)]
    if not found:
        return ScopeTerms(text)
    words = tuple(dict.fromkeys(text[m.start:m.end].strip() for m in found))
    masked = list(text)
    for item in found:
        masked[item.start:item.end] = " " * (item.end - item.start)
    choices = {item.scope for item in found}
    if len(choices) == 1 and not any(item.conflict for item in found):
        scope = found[0].scope
        return ScopeTerms(
            "".join(masked), None if scope == "all" else scope, words,
            exclusive=any(m.exclusive for m in found),
        )
    # A local list applies one condition to both pools. A different predicate
    # per scope cannot be represented by one request-wide content_scope.
    if len(found) == 2 and choices == {"base", "dlc"} and not any(item.exclusive for item in found):
        first, second = found
        if _JOIN.fullmatch(text[first.end:second.start]):
            suffix = _BOTH.match(text[second.end:])
            end = second.end + (suffix.end() if suffix else 0)
            return ScopeTerms(text[:first.start] + " " * (end - first.start) + text[end:], words=words)
    return ScopeTerms("".join(masked), conflict=True)
