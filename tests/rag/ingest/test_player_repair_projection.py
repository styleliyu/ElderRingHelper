from __future__ import annotations

from contextlib import closing, contextmanager
from hashlib import sha256
import importlib
from pathlib import Path
import sqlite3
from types import SimpleNamespace

import numpy as np
import pytest

from elden_rag.domain.embedding import EmbeddingCandidate, EmbeddingProtocol
from elden_rag.ingest.content_projection import digest
from elden_rag.storage.vector_store import P22NumpyVectorIndexBuilder


@pytest.fixture
def builder(monkeypatch):
    monkeypatch.syspath_prepend(str(Path(__file__).resolve().parents[3] / "scripts"))
    return importlib.import_module("build_player_repair_v2_candidates")


@pytest.mark.parametrize(("rows", "batch_rows", "batch_bytes"), [
    (0, 10, 1_000_000),
    (1, 10, 1_000_000),
    (9, 10, 1_000_000),
    (17, 1, 1_000_000),
    (35, 10, 120),
    (36, 3, 1_000_000),
])
def test_table_hash_preserves_sorted_tuple_json(builder, monkeypatch, tmp_path, rows, batch_rows, batch_bytes):
    hashes = builder.player_repair_hashes
    monkeypatch.setattr(hashes, "_BATCH_ROWS", batch_rows)
    monkeypatch.setattr(hashes, "_BATCH_BYTES", batch_bytes)
    monkeypatch.setattr(hashes, "_FAN_IN", 2)
    records = [
        (10, "夜\n曲\t\r\0\\", None), (2, "'\"\u2028\u2029💠", -0.0),
        (1, "A", 1.5), (None, "", 1.4e-17), ("9", "片" * 80, 9),
        ("a", "ˀ", 1), ("a", "早", 1), ("a", "ǽ", 1), (12, "全角「名」", 0),
    ]
    with closing(sqlite3.connect(":memory:")) as db:
        db.execute('CREATE TABLE "test""table" (a,b,c)')
        db.executemany('INSERT INTO "test""table" VALUES(?,?,?)', (records[i % 9] for i in range(rows)))
        before = db.total_changes
        expected = digest(sorted(db.execute('SELECT * FROM "test""table"').fetchall(), key=str))
        assert hashes.table_digest(db, 'test"table', scratch=tmp_path) == expected
        assert db.total_changes == before
    assert not list(tmp_path.iterdir())


def test_failure_after_spill_preserves_input_and_removes_runs(builder, monkeypatch, tmp_path):
    hashes = builder.player_repair_hashes
    monkeypatch.setattr(hashes, "_BATCH_ROWS", 1)
    with closing(sqlite3.connect(":memory:")) as db:
        db.execute("CREATE TABLE sample (value)")
        db.executemany("INSERT INTO sample VALUES(?)", [("text",), (b"not JSON",)])
        with pytest.raises(TypeError):
            hashes.table_digest(db, "sample", scratch=tmp_path)
        assert db.execute("SELECT * FROM sample").fetchall() == [("text",), (b"not JSON",)]
    assert not list(tmp_path.iterdir())


def test_reviewed_rules_cover_the_sort_helper(builder, monkeypatch):
    original = builder._title_seed([])
    file_hash = builder.content_builder.file_hash
    helper = Path(builder.player_repair_hashes.__file__)
    monkeypatch.setattr(builder.content_builder, "file_hash", lambda p: "0" * 64 if p == helper else file_hash(p))
    assert builder._title_seed([])["rules_sha256"] != original["rules_sha256"]


def _chunk(cid, text):
    return {
        "chunk_id": cid, "evidence_id": f"ev-{cid}", "entity_ids": ["A", "B", "A"],
        "publicly_releasable": cid == "b", "title": "示例", "text": text, "sources": ["private"],
    }


def _index(directory, *, build_id, database_sha256, selection=None):
    return P22NumpyVectorIndexBuilder(
        vectors_path=directory / "vectors.npy", sidecar_path=directory / "sidecar.json",
        manifest_path=directory / "vector-manifest.json", plan_id="synthetic", build_id=build_id,
        chunk_schema_sha256="0" * 64, database_sha256=database_sha256,
        candidate=EmbeddingCandidate("test", "local", "b" * 40, 3, 64),
        protocol=EmbeddingProtocol("test", "cpu", "float32", 64, 16, (), ("plain",), "test"),
        query_instruction_mode="plain", vector_top_k=200, selection=selection,
    )


@pytest.mark.parametrize("encode", [False, True])
def test_incremental_vectors_keep_the_original_matrix_and_metadata(builder, tmp_path, monkeypatch, encode):
    old, new, expected = tmp_path / "old", tmp_path / "new", tmp_path / "expected"
    for root in (old, new, expected):
        (root / "hybrid").mkdir(parents=True)
        (root / "knowledge.sqlite3").write_bytes(root.name.encode() * 400_000)
    runtime = tmp_path / "not-a-real-model.json"
    entities = {
        "A": {"entity_id": "A", "entity_type": "weapon", "description": "private", "is_dlc": False},
        "B": {"entity_id": "B", "entity_type": "skill", "is_dlc": None, "source_refs": ["private"]},
    }
    # Distinct vectors for duplicate text expose changes to last-in-sidecar precedence.
    source_chunks = [_chunk("a", "shared"), _chunk("b", " shared "), _chunk("c", "absent from old db")]
    source_vectors = np.eye(3, dtype=np.float32)
    _index(old / "hybrid", build_id="old", database_sha256="a" * 64).build(
        source_chunks, source_vectors, entities=entities,
    )
    old_chunks = [source_chunks[1], source_chunks[0], _chunk("unindexed", "absent from old db")]
    new_chunks = [_chunk("z", "shared"), _chunk("b", "shared")]
    if encode:
        new_chunks += [_chunk("y", "new"), _chunk("a", "new"), _chunk("c", "absent from old db")]
    encoded = np.asarray([[1, 0, 0], [0, 0, 1], [1, 2, 3]], dtype=np.float32)
    closed = set()

    @contextmanager
    def open_current(root):
        yield SimpleNamespace(
            database_path=root / "knowledge.sqlite3", build_id=root.name,
            iter_chunks=lambda: iter(old_chunks if root == old else new_chunks),
            iter_entities=lambda: iter(entities.values()),
        )
        closed.add(root)

    class Adapter:
        def __init__(self, candidate, protocol, *, runtime_manifest_path):
            assert encode and old in closed and runtime_manifest_path == runtime

        def encode(self, texts, *, batch_size):
            assert batch_size == 16 and texts == ["示例\nnew", "示例\nabsent from old db", "示例\nnew"]
            return encoded

    read = Path.read_bytes

    def read_bytes(path):
        assert path.name != "knowledge.sqlite3"
        return read(path)

    monkeypatch.setattr(Path, "read_bytes", read_bytes)
    monkeypatch.setattr(builder.ReadOnlyRepository, "open_current", staticmethod(open_current))
    monkeypatch.setattr(builder, "OnnxEmbeddingAdapter", Adapter)
    result = builder._build_incremental_vectors(
        new, source_rag_root=old, runtime_manifest=runtime, plan_id="synthetic",
    )
    assert closed == {old, new}
    assert result["reused"] == 2 and result["encoded"] == (3 if encode else 0)
    ordered = sorted(new_chunks, key=lambda c: c["chunk_id"])
    # The old algorithm encoded every missing row and let the last copy win.
    vectors = {"shared": source_vectors[1], "new": encoded[2], "absent from old db": encoded[1]}
    matrix = np.stack([vectors[c["text"]] for c in ordered])
    _index(
        expected / "hybrid", build_id="new", database_sha256=sha256(b"new" * 400_000).hexdigest(),
        selection={"source": "identical_document_text_reuse", "reused": 2, "encoded": len(ordered) - 2,
                   "runtime_manifest_path": str(runtime.resolve())},
    ).build(ordered, matrix, entities=entities)
    for filename in ("vectors.npy", "sidecar.json", "vector-manifest.json"):
        assert (new / "hybrid" / filename).read_bytes() == (expected / "hybrid" / filename).read_bytes()
