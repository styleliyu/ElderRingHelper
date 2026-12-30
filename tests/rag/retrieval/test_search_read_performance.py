import json
import shutil
import sqlite3
from contextlib import closing
from pathlib import Path
from types import SimpleNamespace

import pytest

from elden_rag.application import search_projection
from elden_rag.storage import ReadOnlyRepository
from elden_rag.storage.serving_reads import ServingReads, prepare


@pytest.mark.parametrize("field", [None, "rules", "database_sha256", "build_id", "public_only"])
def test_v028_read_projection_requires_complete_binding(tmp_path, field):
    release = Path(__file__).resolve().parents[2] / "fixtures/synthetic_release/release-manifest.json"
    shutil.copytree(release.parent, tmp_path, dirs_exist_ok=True)
    with ReadOnlyRepository.open_manifest(tmp_path / release.name) as source:
        path = prepare(source)
        expected = next(source.iter_chunks())
        repo = SimpleNamespace(database_path=source.database_path, public_only=source.public_only,
                               manifest=source.manifest, build_id=source.build_id)
    with closing(sqlite3.connect(path)) as db, db:
        meta = json.loads(db.execute("SELECT payload FROM metadata").fetchone()[0])
        meta["rules"] = "84f4340451007c18418e2d319bcd94a7b1638e94822407681081b9b2d68a82c4"
        if field:
            meta[field] = "other"
        db.execute("UPDATE metadata SET payload=?", (json.dumps(meta),))
    projection = ServingReads.open(repo)
    if field:
        assert projection is None
    else:
        assert projection is not None
        try:
            assert projection.db.execute("PRAGMA query_only").fetchone()[0] == 1
            assert projection.chunk_rows([expected["chunk_id"]]) == {expected["chunk_id"]: expected}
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
