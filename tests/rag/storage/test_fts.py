from __future__ import annotations

import sqlite3

from elden_rag.retrieval.tokenization import CANDIDATES, get_candidate
from elden_rag.storage.fts_builder import build_fts_index, load_lexical_config


def test_lexical_config_declares_exactly_three_candidates_and_one_selection() -> None:
    config = load_lexical_config("config/rag/lexical.toml")

    assert tuple(candidate.candidate_id for candidate in config.candidates) == tuple(
        candidate.candidate_id for candidate in CANDIDATES
    )
    assert config.selected_candidate.candidate_id == "cjk-bigram-v1"
    assert config.tokenizer == "unicode61 remove_diacritics 0"


def test_candidates_have_deterministic_chinese_boundaries() -> None:
    bigram = get_candidate("cjk-bigram-v1")
    hybrid = get_candidate("cjk-hybrid-v1")

    assert bigram.index_tokens("红琥珀链坠") == ("红琥", "琥珀", "珀链", "链坠")
    hybrid_tokens = hybrid.index_tokens("红琥珀链坠", lexicon=("红琥珀链坠",))
    assert hybrid_tokens[0] == "红琥珀链坠"
    assert {"红琥", "琥珀", "珀链", "链坠"} <= set(hybrid_tokens)
    assert bigram.match_query("黑刀") == '"黑刀"'


def test_external_fts_build_uses_bm25_and_preserves_original_content() -> None:
    connection = sqlite3.connect(":memory:")
    connection.execute(
        "CREATE TABLE chunks(rowid INTEGER PRIMARY KEY, chunk_id TEXT, title TEXT, text TEXT)"
    )
    connection.executemany(
        "INSERT INTO chunks(rowid, chunk_id, title, text) VALUES (?, ?, ?, ?)",
        (
            (1, "chunk:a", "黑刀", "黑刀的说明"),
            (2, "chunk:b", "别的物品", "完全不同的说明"),
        ),
    )
    candidate = get_candidate("cjk-bigram-v1")
    stats = build_fts_index(connection, candidate, lexicon=("黑刀",))
    rows = connection.execute(
        """
        SELECT c.chunk_id, c.text, bm25(chunks_fts)
        FROM chunks_fts AS f
        JOIN chunks AS c ON c.rowid = f.rowid
        WHERE chunks_fts MATCH ?
        ORDER BY bm25(chunks_fts), c.rowid
        """,
        (candidate.match_query("黑刀", lexicon=("黑刀",)),),
    ).fetchall()

    assert stats.rows == 2
    assert rows[0][0] == "chunk:a"
    assert rows[0][1] == "黑刀的说明"
    assert isinstance(rows[0][2], float)
    connection.close()

