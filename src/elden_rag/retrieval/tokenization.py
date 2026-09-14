"""Deterministic Chinese pre-tokenization candidates for the P1 FTS experiment.

SQLite's built-in ``unicode61`` tokenizer is deliberately retained as the
second half of the pipeline.  This module only inserts stable whitespace
boundaries before SQLite tokenizes the text; it does not implement ranking or
query intent.  Exact name/alias lookup remains a separate indexed path.
"""

from __future__ import annotations

from dataclasses import dataclass
from functools import lru_cache
import re
import unicodedata
from collections.abc import Iterable, Mapping, Sequence


_CJK_RANGES = (
    (0x3400, 0x4DBF),
    (0x4E00, 0x9FFF),
    (0xF900, 0xFAFF),
    (0x20000, 0x2FA1F),
)
_NON_WORD_RE = re.compile(r"[^\w\u3400-\u4dbf\u4e00-\u9fff\uf900-\ufaff\U00020000-\U0002FA1F]+", re.UNICODE)


def normalize_text(value: str) -> str:
    """Apply the same Unicode normalization used by exact lookup."""

    return " ".join(unicodedata.normalize("NFKC", value).casefold().split())


def is_cjk(character: str) -> bool:
    codepoint = ord(character)
    return any(start <= codepoint <= end for start, end in _CJK_RANGES)


def _script_runs(value: str) -> tuple[tuple[str, bool], ...]:
    """Split text into CJK runs and non-CJK word-like runs."""

    normalized = normalize_text(value)
    result: list[tuple[str, bool]] = []
    current: list[str] = []
    current_cjk: bool | None = None

    def flush() -> None:
        nonlocal current, current_cjk
        if current:
            result.append(("".join(current), bool(current_cjk)))
        current = []
        current_cjk = None

    for character in normalized:
        if character.isspace() or _NON_WORD_RE.fullmatch(character):
            flush()
            continue
        cjk = is_cjk(character)
        if current_cjk is not None and current_cjk != cjk:
            flush()
        current_cjk = cjk
        current.append(character)
    flush()
    return tuple(result)


def _cjk_ngrams(run: str) -> tuple[str, ...]:
    if len(run) < 2:
        return (run,) if run else ()
    return tuple(run[index : index + 2] for index in range(len(run) - 1))


@lru_cache(maxsize=8)
def _prepared_lexicon(lexicon: tuple[str, ...]) -> dict[str, tuple[str, ...]]:
    """Prepare the alias dictionary once per build, not once per Chunk run."""

    terms = tuple(
        sorted(
            {term for term in lexicon if term and all(is_cjk(char) for char in term)},
            key=lambda item: (-len(item), item),
        )
    )
    by_first: dict[str, list[str]] = {}
    for term in terms:
        by_first.setdefault(term[0], []).append(term)
    return {character: tuple(values) for character, values in by_first.items()}


def _word_tokens(run: str, lexicon: Mapping[str, Sequence[str]]) -> tuple[str, ...]:
    """Greedily use known names/aliases, preserving unknown spans as words."""

    if not run:
        return ()
    if not lexicon:
        return (run,)
    result: list[str] = []
    cursor = 0
    unknown_start = 0
    while cursor < len(run):
        match = next((term for term in lexicon.get(run[cursor], ()) if run.startswith(term, cursor)), None)
        if match is None:
            cursor += 1
            continue
        if unknown_start < cursor:
            result.append(run[unknown_start:cursor])
        result.append(match)
        cursor += len(match)
        unknown_start = cursor
    if unknown_start < len(run):
        result.append(run[unknown_start:])
    return tuple(result)


def _deduplicate(tokens: Iterable[str]) -> tuple[str, ...]:
    result: list[str] = []
    seen: set[str] = set()
    for token in tokens:
        token = token.strip()
        if not token or token in seen:
            continue
        seen.add(token)
        result.append(token)
    return tuple(result)


@dataclass(frozen=True, slots=True)
class LexicalCandidate:
    """One bounded, versioned tokenizer candidate."""

    candidate_id: str
    label: str
    strategy: str
    tokenizer: str = "unicode61 remove_diacritics 0"

    def index_tokens(self, value: str, *, lexicon: Sequence[str] = ()) -> tuple[str, ...]:
        tokens: list[str] = []
        prepared_lexicon = _prepared_lexicon(tuple(lexicon))
        for run, cjk in _script_runs(value):
            if not cjk:
                tokens.append(run)
                continue
            words = _word_tokens(run, prepared_lexicon)
            if self.strategy == "word":
                tokens.extend(words)
            elif self.strategy == "bigram":
                tokens.extend(_cjk_ngrams(run))
            elif self.strategy == "hybrid":
                tokens.extend(words)
                tokens.extend(_cjk_ngrams(run))
            else:
                raise ValueError(f"unsupported lexical strategy: {self.strategy}")
        return _deduplicate(tokens)

    def index_text(
        self,
        title: str,
        text: str,
        *,
        lexicon: Sequence[str] = (),
    ) -> str:
        """Return the tokenized document fed to FTS5.

        Titles are intentionally included because they are part of the
        evidence-facing Chunk identity.  The original title/text remain in the
        external ``chunks`` content table.
        """

        return " ".join(self.index_tokens(f"{title}\n{text}", lexicon=lexicon))

    def query_terms(self, value: str, *, lexicon: Sequence[str] = ()) -> tuple[str, ...]:
        return self.index_tokens(value, lexicon=lexicon)

    def match_query(self, value: str, *, lexicon: Sequence[str] = ()) -> str:
        """Build a quoted OR query suitable for ``fts5 MATCH``."""

        terms = self.query_terms(value, lexicon=lexicon)
        if not terms:
            return ""
        return " OR ".join('"' + term.replace('"', '""') + '"' for term in terms)


CANDIDATES: tuple[LexicalCandidate, ...] = (
    LexicalCandidate(
        candidate_id="unicode61-word-v1",
        label="词语/名称词边界",
        strategy="word",
    ),
    LexicalCandidate(
        candidate_id="cjk-bigram-v1",
        label="中文双字重叠切分",
        strategy="bigram",
    ),
    LexicalCandidate(
        candidate_id="cjk-hybrid-v1",
        label="词语加中文双字组合",
        strategy="hybrid",
    ),
)

CANDIDATES_BY_ID = {candidate.candidate_id: candidate for candidate in CANDIDATES}


def get_candidate(candidate_id: str) -> LexicalCandidate:
    try:
        return CANDIDATES_BY_ID[candidate_id]
    except KeyError as exc:
        raise ValueError(f"unknown lexical candidate: {candidate_id}") from exc


def lexicon_from_aliases(aliases: Iterable[str]) -> tuple[str, ...]:
    """Return stable multi-character CJK names/aliases for word boundaries."""

    values = {
        normalize_text(alias)
        for alias in aliases
        if alias and len(normalize_text(alias)) >= 2 and all(is_cjk(char) for char in normalize_text(alias))
    }
    return tuple(sorted(values, key=lambda item: (-len(item), item)))
