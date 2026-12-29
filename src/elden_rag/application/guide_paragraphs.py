"""Recover boundaries between verbatim, already visible guide quotations."""
from __future__ import annotations

from collections.abc import Iterable

from elden_rag.domain.guide import guide_link_text


_MAX_NOTE = 4096  # One complete mod-guide summary.
_MAX_QUOTES = 512


def split_quotes(note: str, quotes: Iterable[str]) -> tuple[str, ...]:
    """Split only when the visible quotes have exactly one space-joined reading."""
    if not note:
        return ()
    if len(note) > _MAX_NOTE or isinstance(quotes, str):
        return (note,)

    # Bound input even for duplicate or non-terminating iterators. Truncating
    # the evidence could conceal a second reading, so keep the whole note.
    candidates: dict[str, set[str]] = {}
    for index, quote in enumerate(quotes):
        if index >= _MAX_QUOTES or not guide_link_text(quote) or quote == note:
            return (note,)
        if quote in note:
            candidates.setdefault(quote[0], set()).add(quote + " ")

    # An extra separator makes the last quote obey the same boundary rule.
    # Each suffix stores no path (0), ambiguity (-1), or its unique next offset.
    text = note + " "
    successor = [0] * (len(text) + 1)
    successor[-1] = len(text)
    for start in range(len(note) - 1, -1, -1):
        if start and text[start - 1] != " ":
            continue
        for token in candidates.get(text[start], ()):
            end = start + len(token)
            if end > len(text) or not successor[end] or not text.startswith(token, start):
                continue
            if successor[start] or successor[end] < 0:
                successor[start] = -1
                break
            successor[start] = end

    if successor[0] <= 0:
        return (note,)
    result = []
    start = 0
    while start < len(text):
        end = successor[start]
        result.append(text[start:end - 1])
        start = end
    return tuple(result)
