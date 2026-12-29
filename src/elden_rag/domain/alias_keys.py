"""Search keys for stored names and mention spans over normalized query text."""

from __future__ import annotations

import re
from bisect import bisect_left
from dataclasses import dataclass

from elden_rag.domain.tokenization import normalize_text


CJK_CHAR = re.compile(r"[\u3400-\u4dbf\u4e00-\u9fff\uf900-\ufaff\U00020000-\U0002FA1F]")
_PAIRS = ("“”", "‘’", "「」", "『』", "《》", "〈〉", '""', "''")
_MARK = re.compile("[" + "".join(left for left, _ in _PAIRS) + "’ʼ]")
_TITLE = re.compile("|".join(left + r"[\w ·-]+" + right for left, right in _PAIRS))
_APOSTROPHE = str.maketrans("‘’ʼ", "'''")


def _word_apostrophe(text: str, index: int) -> bool:
    if text[index] not in "'‘’" or not 0 < index < len(text) - 1:
        return False
    pair = text[index - 1] + text[index + 1]
    return pair.isalnum() and not CJK_CHAR.search(pair)


@dataclass(frozen=True, slots=True)
class AliasText:
    key: str
    positions: tuple[int, ...]
    titles: tuple[tuple[int, int, int, int], ...]

    def span(self, start: int, end: int) -> tuple[int, int] | None:
        """Include complete title delimiters and reject partial matches crossing just one."""
        left, right = self.positions[start], self.positions[end - 1] + 1
        for first, stop, opening, closing in self.titles:
            if start <= first and stop <= end:
                left, right = min(left, opening), max(right, closing)
            elif start < first < end or start < stop < end:
                return None
        return left, right

    @property
    def title_ranges(self) -> tuple[tuple[int, int], ...]:
        return tuple((first, stop) for first, stop, _, _ in self.titles)


def alias_text(text: str) -> AliasText:
    pairs = []
    cursor = 0
    while match := _TITLE.search(text, cursor):
        left, right = match.start(), match.end() - 1
        if CJK_CHAR.search(match[0]) and not _word_apostrophe(text, left) and not _word_apostrophe(text, right):
            pairs.append((left, right))
            cursor = match.end()
        else:
            # A failed pair can end at the opening quote of the next title.
            cursor = right
    marks = {position for pair in pairs for position in pair}
    positions = tuple(i for i, char in enumerate(text) if char != " " and i not in marks)
    titles = tuple(
        (bisect_left(positions, left), bisect_left(positions, right), left, right + 1)
        for left, right in pairs
    )
    key = "".join(text[i] for i in positions).translate(_APOSTROPHE)
    return AliasText(key, positions, titles)


def compact_alias_key(text: str) -> str:
    """Avoid position maps for the common case when preparing repository keys."""
    if not _MARK.search(text):
        return text.replace(" ", "")
    if not CJK_CHAR.search(text):
        return text.replace(" ", "").translate(_APOSTROPHE)
    return alias_text(text).key


def alias_lookup_key(value: str) -> str:
    """Some Mod indexes preserve full-width punctuation in normalized_alias."""
    return compact_alias_key(normalize_text(value))


def name_lookup_key(value: str) -> str:
    """Partial formal-name matching keeps title marks and ignores whitespace."""
    return normalize_text(value).replace(" ", "")
