import json
import sqlite3
from types import SimpleNamespace

import pytest

from elden_rag.application import search_projection
from elden_rag.storage.serving_reads import ServingReads


@pytest.mark.parametrize("field", [None, "rules", "database_sha256", "build_id", "public_only"])
def test_v028_read_projection_requires_complete_binding(tmp_path, field):
    repo = SimpleNamespace(database_path=tmp_path / "knowledge.sqlite3", public_only=False,
                           manifest={"database_sha256": "source"}, build_id="fixture")
    meta = dict(version=1, rules="84f4340451007c18418e2d319bcd94a7b1638e94822407681081b9b2d68a82c4",
                kind="rag", build_id="fixture", public_only=False, database_sha256="source")
    if field:
        meta[field] = "other"
    db = sqlite3.connect(tmp_path / "serving-reads.sqlite3")
    db.execute("CREATE TABLE metadata(payload TEXT)")
    db.execute("INSERT INTO metadata VALUES (?)", (json.dumps(meta),))
    for name in ("chunks", "chunk_payloads", "evidence_selection", "fts_links"):
        db.execute(f"CREATE TABLE {name}(id TEXT)")
    db.commit()
    db.close()
    projection = ServingReads.open(repo)
    if field:
        assert projection is None
    else:
        assert projection is not None
        try:
            assert projection.db.execute("PRAGMA query_only").fetchone()[0] == 1
            with pytest.raises(sqlite3.OperationalError):
                projection.db.execute("DELETE FROM metadata")
        finally:
            projection.db.close()


def test_normalization_reuse_preserves_evidence_ownership_and_content(monkeypatch):
    calls = []
    original = search_projection.description_text

    def observe(text):
        calls.append(text)
        return original(text)

    monkeypatch.setattr(search_projection, "description_text", observe)
    candidate = SimpleNamespace(entity_id="owner", evidence_ids=["first", "second"])
    chunk = dict(evidence_type="chunk", entity_ids=["owner"], text="测试复用 Ａ 回蓝")
    rows = {"first": chunk, "second": dict(chunk)}
    result = search_projection._description_texts(candidate, rows)
    assert result == (original("测试复用 a 回蓝"),) * 2
    assert calls == ["测试复用 a 回蓝"]
    rows["first"]["text"] = "不同内容"
    rows["second"]["entity_ids"] = ["other"]
    assert search_projection._description_texts(candidate, rows) == ("不同内容",)
