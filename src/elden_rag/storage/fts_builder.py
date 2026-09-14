"""Build and validate the configured SQLite FTS5 projection.

This module owns only tokenizer selection and index construction.  Exact
entity/name/alias indexes remain ordinary SQLite indexes and are never
replaced by FTS5.
"""

from __future__ import annotations

from dataclasses import dataclass
import hashlib
import re
from pathlib import Path
import sqlite3
import tomllib

from elden_rag.retrieval.tokenization import CANDIDATES, LexicalCandidate, get_candidate, lexicon_from_aliases


_IDENTIFIER = re.compile(r"^[A-Za-z_][A-Za-z0-9_]*$")


class FTSConfigError(ValueError):
    """Raised when a lexical configuration is incomplete or unsafe."""


@dataclass(frozen=True, slots=True)
class LexicalConfig:
    schema_version: int
    config_version: str
    selected_candidate: LexicalCandidate
    candidates: tuple[LexicalCandidate, ...]
    tokenizer: str
    index_title: bool
    benchmark_k: int
    cold_repetitions: int
    warm_repetitions: int
    path: Path
    sha256: str

    @classmethod
    def from_toml(cls, path: Path | str) -> "LexicalConfig":
        config_path = Path(path).resolve()
        try:
            raw_bytes = config_path.read_bytes()
            raw = tomllib.loads(raw_bytes.decode("utf-8"))
        except (OSError, UnicodeError, tomllib.TOMLDecodeError) as exc:
            raise FTSConfigError(f"invalid lexical config {config_path}: {exc}") from exc
        if raw.get("schema_version") != 1:
            raise FTSConfigError("lexical config schema_version must equal 1")
        config_version = raw.get("config_version")
        if not isinstance(config_version, str) or not config_version:
            raise FTSConfigError("lexical config config_version must be non-empty")
        tokenizer = raw.get("fts5", {}).get("tokenizer")
        if tokenizer != "unicode61 remove_diacritics 0":
            raise FTSConfigError("only the pinned unicode61 tokenizer is supported")
        selected_id = raw.get("selected_candidate")
        if not isinstance(selected_id, str):
            raise FTSConfigError("selected_candidate must be a string")
        candidates_table = raw.get("candidates")
        if not isinstance(candidates_table, dict):
            raise FTSConfigError("candidates must be a TOML table")
        declared: list[LexicalCandidate] = []
        for candidate in CANDIDATES:
            entry = candidates_table.get(candidate.candidate_id)
            if not isinstance(entry, dict) or entry.get("strategy") != candidate.strategy:
                raise FTSConfigError(f"candidate {candidate.candidate_id} is missing or mismatched")
            declared.append(candidate)
        unknown = set(candidates_table) - {candidate.candidate_id for candidate in CANDIDATES}
        if unknown:
            raise FTSConfigError(f"unsupported candidate(s): {', '.join(sorted(unknown))}")
        if selected_id not in {candidate.candidate_id for candidate in declared}:
            raise FTSConfigError(f"selected_candidate is not one of the three candidates: {selected_id}")

        def positive_int(name: str, default: int) -> int:
            value = raw.get(name, default)
            if type(value) is not int or value < 1:
                raise FTSConfigError(f"{name} must be a positive integer")
            return value

        index_title = raw.get("index_title", True)
        if type(index_title) is not bool:
            raise FTSConfigError("index_title must be boolean")
        return cls(
            schema_version=1,
            config_version=config_version,
            selected_candidate=get_candidate(selected_id),
            candidates=tuple(declared),
            tokenizer=tokenizer,
            index_title=index_title,
            benchmark_k=positive_int("benchmark_k", 20),
            cold_repetitions=positive_int("cold_repetitions", 1),
            warm_repetitions=positive_int("warm_repetitions", 5),
            path=config_path,
            sha256=hashlib.sha256(raw_bytes).hexdigest(),
        )


def load_lexical_config(path: Path | str) -> LexicalConfig:
    return LexicalConfig.from_toml(path)


def _quote_identifier(value: str) -> str:
    if not _IDENTIFIER.fullmatch(value):
        raise FTSConfigError(f"unsafe SQLite identifier: {value}")
    return '"' + value + '"'


def create_fts_table(
    connection: sqlite3.Connection,
    candidate: LexicalCandidate,
    *,
    table_name: str = "chunks_fts",
    content_table: str = "chunks",
) -> None:
    """Create one external-content FTS5 table for a validated candidate."""

    table = _quote_identifier(table_name)
    tokenizer = candidate.tokenizer.replace("'", "''")
    connection.execute(f"DROP TABLE IF EXISTS {table}")
    connection.execute(
        f"""CREATE VIRTUAL TABLE {table} USING fts5(
            chunk_id UNINDEXED,
            text,
            content='{content_table}',
            content_rowid='rowid',
            tokenize='{tokenizer}'
        )"""
    )


@dataclass(frozen=True, slots=True)
class FTSBuildStats:
    candidate_id: str
    rows: int
    indexed_tokens: int


def build_fts_index(
    connection: sqlite3.Connection,
    candidate: LexicalCandidate,
    *,
    lexicon: tuple[str, ...] = (),
    table_name: str = "chunks_fts",
    content_table: str = "chunks",
    index_title: bool = True,
) -> FTSBuildStats:
    """Recreate and populate the FTS projection in deterministic rowid order."""

    create_fts_table(connection, candidate, table_name=table_name, content_table=content_table)
    table = _quote_identifier(table_name)
    content = _quote_identifier(content_table)
    rows = connection.execute(
        f"SELECT rowid, chunk_id, title, text FROM {content} ORDER BY rowid"
    ).fetchall()
    payload: list[tuple[int, str, str]] = []
    token_count = 0
    for rowid, chunk_id, title, text in rows:
        indexed_title = title if index_title else ""
        indexed = candidate.index_text(indexed_title, text, lexicon=lexicon)
        token_count += len(indexed.split())
        payload.append((int(rowid), str(chunk_id), indexed))
    connection.executemany(
        f"INSERT INTO {table}(rowid, chunk_id, text) VALUES (?, ?, ?)", payload
    )
    connection.execute(f"INSERT INTO {table}({table}) VALUES ('optimize')")
    return FTSBuildStats(candidate_id=candidate.candidate_id, rows=len(payload), indexed_tokens=token_count)


def aliases_lexicon(connection: sqlite3.Connection, *, build_id: str) -> tuple[str, ...]:
    rows = connection.execute(
        "SELECT alias FROM aliases WHERE build_id = ? ORDER BY alias_id", (build_id,)
    ).fetchall()
    return lexicon_from_aliases(str(row[0]) for row in rows)


def fts_query(
    candidate: LexicalCandidate,
    query: str,
    *,
    lexicon: tuple[str, ...] = (),
) -> str:
    return candidate.match_query(query, lexicon=lexicon)
