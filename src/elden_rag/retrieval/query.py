"""Deterministic query text normalization and keyword extraction helpers.

This module deliberately does not inspect the database.  It turns user text
into stable lexical pieces so intent rules and the later retrieval layers can
explain exactly what was kept or removed from a query.
"""

from __future__ import annotations

from collections.abc import Iterable, Sequence
import re
import unicodedata

from elden_rag.retrieval.base import normalize_query


_SEPARATOR_RE = re.compile(r"[\s,，、;；|/\\]+", re.UNICODE)
_EDGE_PUNCTUATION = "\"'`“”‘’()（）[]【】{}《》<>「」『』:：!?！？。"
_CJK_RE = re.compile(r"[\u3400-\u4dbf\u4e00-\u9fff\uf900-\ufaff\U00020000-\U0002FA1F]")


def normalize_user_query(value: str) -> str:
    """Normalize input without changing meaningful query symbols.

    NFKC turns full-width digits and plus signs into their searchable forms,
    while case folding and whitespace normalization keep English and Chinese
    requests deterministic.  Delimiters are converted to spaces for planning;
    the original normalized request is still retained by ``SearchPlan``.
    """

    normalized = normalize_query(value)
    if not normalized:
        return ""
    normalized = _SEPARATOR_RE.sub(" ", normalized)
    return normalized.strip()


def split_query_terms(value: str) -> tuple[str, ...]:
    """Split explicit lexical terms while preserving contiguous entity names."""

    normalized = normalize_user_query(value)
    if not normalized:
        return ()
    terms: list[str] = []
    for raw in normalized.split(" "):
        term = raw.strip(_EDGE_PUNCTUATION).strip()
        if term:
            terms.append(term)
    return tuple(terms)


def contains_cjk(value: str) -> bool:
    """Return whether a term contains at least one CJK character."""

    return bool(_CJK_RE.search(value))


def has_explicit_separator(value: str) -> bool:
    """Return whether the user supplied a separator useful for multi-search."""

    normalized = normalize_query(value)
    return bool(re.search(r"\s|[,，、;；|/\\]", normalized))


def replace_phrases(value: str, phrases: Iterable[str]) -> str:
    """Remove phrases longest-first and return normalized remaining text."""

    result = normalize_user_query(value)
    for phrase in sorted(
        (normalize_user_query(item) for item in phrases if item),
        key=lambda item: (-len(item), item),
    ):
        if phrase:
            result = result.replace(phrase, " ")
    return normalize_user_query(result)


def remove_standalone_terms(
    terms: Sequence[str],
    stopwords: Iterable[str],
) -> tuple[str, ...]:
    """Remove only standalone stopwords, never substrings of entity names."""

    blocked = {normalize_user_query(item) for item in stopwords if item}
    return tuple(term for term in terms if normalize_user_query(term) not in blocked)


def meaningful_terms(
    value: str,
    *,
    stopwords: Iterable[str] = (),
    remove_phrases: Iterable[str] = (),
) -> tuple[str, ...]:
    """Extract deterministic terms after removing explicit intent cues."""

    without_phrases = replace_phrases(value, remove_phrases)
    return remove_standalone_terms(split_query_terms(without_phrases), stopwords)


def looks_like_multi_keyword(
    value: str,
    *,
    stopwords: Iterable[str] = (),
) -> bool:
    """Detect an explicit CJK keyword list without splitting English names.

    ``Black Knife`` is a single searchable entity phrase, whereas ``黑刀
    阴谋之夜`` is an explicit multi-keyword request.  Punctuation separators
    always count; whitespace requires at least two CJK-bearing terms.
    """

    terms = remove_standalone_terms(split_query_terms(value), stopwords)
    if len(terms) < 2:
        return False
    if re.search(r"[,，、;；|/\\]", normalize_query(value)):
        return True
    return sum(contains_cjk(term) for term in terms) >= 2


def clean_relation_terms(value: str, *, stopwords: Iterable[str]) -> tuple[str, ...]:
    """Extract endpoints from a relationship query without guessing a type."""

    # Relationship connectors are safe to remove only after the classifier has
    # established that the query is a relationship request.  This prevents an
    # entity name such as ``黄金树的恩惠`` from being split during exact search.
    text = normalize_user_query(value)
    text = re.sub(r"(?:吗|呢|？|\?)$", "", text)
    text = re.sub(r"(?:是什么关系|什么关系|效忠谁|追随者|追随谁|是谁的孩子|共同参与的?事件|参与了什么关键事件|同一身份|敌对(?:关系)?|配偶(?:关系)?|关系)$", " ", text)
    text = re.sub(r"[和与及跟同、,，]", " ", text)
    return meaningful_terms(text, stopwords=stopwords)


__all__ = [
    "contains_cjk",
    "clean_relation_terms",
    "has_explicit_separator",
    "looks_like_multi_keyword",
    "meaningful_terms",
    "normalize_user_query",
    "remove_standalone_terms",
    "replace_phrases",
    "split_query_terms",
]
