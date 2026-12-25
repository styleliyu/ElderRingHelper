"""Compatibility exports for callers of the original tokenizer API."""

from elden_rag.domain.tokenization import (
    CANDIDATES,
    CANDIDATES_BY_ID,
    LexicalCandidate,
    get_candidate,
    is_cjk,
    lexicon_from_aliases,
    normalize_text,
)

__all__ = (
    "CANDIDATES",
    "CANDIDATES_BY_ID",
    "LexicalCandidate",
    "get_candidate",
    "is_cjk",
    "lexicon_from_aliases",
    "normalize_text",
)
