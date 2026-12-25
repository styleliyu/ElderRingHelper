"""Build and validate the configured SQLite FTS5 projection.

This module owns only tokenizer selection and index construction.  Exact
entity/name/alias indexes remain ordinary SQLite indexes and are never
replaced by FTS5.
"""

from __future__ import annotations

from dataclasses import dataclass
import re
import sqlite3

from elden_rag.config.lexical import FTSConfigError, LexicalConfig, load_lexical_config
from elden_rag.domain.tokenization import LexicalCandidate, lexicon_from_aliases


_IDENTIFIER = re.compile(r"^[A-Za-z_][A-Za-z0-9_]*$")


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
