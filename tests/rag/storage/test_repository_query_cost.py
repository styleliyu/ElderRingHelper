"""Cost and isolation contracts for lookups over the existing immutable schema."""
from __future__ import annotations

import hashlib
import json
import sqlite3
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
from pathlib import Path
from threading import Barrier

import pytest

from elden_rag.storage import repository as storage
from elden_rag.storage.repository import ReadOnlyRepository

pytestmark = pytest.mark.synthetic_contract
_GROUP = "er:identity:entry:convergence:weapon:7"
_MEMBERS = ("owner", "variant-a", "variant-z")


def _build(
    root: Path, *, extra_member: str = "variant-z", indexed: bool = True, noise: int = 0,
    with_evidence: bool = False,
) -> Path:
    root.mkdir(exist_ok=True)
    schema = Path(storage.__file__).with_name("schema.sql").read_text(encoding="utf-8")
    database = root / "knowledge.sqlite3"
    digest = hashlib.sha256(b"{}").hexdigest()
    with closing(sqlite3.connect(database)) as db:
        db.executescript(schema)
        if not indexed:
            db.execute("DROP INDEX idx_chunk_entities_entity")
        db.execute("INSERT INTO build_manifest VALUES('active',1,?,'{}')", (digest,))
        db.execute("INSERT INTO build_manifest VALUES('previous',1,'other','{}')")
        insert = (
            "INSERT INTO entities(entity_id,build_id,entity_type,identity_id,identity_primary,"
            "subcategory,verification_status,source_refs_json) VALUES(?,?,?,?,?,'test','verified','[]')"
        )
        db.executemany(insert, [
            (extra_member, "active", "weapon", _GROUP, 0),
            ("owner", "active", "weapon", _GROUP, 1),
            ("variant-a", "active", "weapon", _GROUP, 0),
            ("shield", "active", "shield", _GROUP, 1),
            ("previous", "previous", "weapon", _GROUP, 0),
            ("other", "active", "weapon", _GROUP + "0", 1),
            ("legacy", "active", "weapon", _GROUP.upper(), 1),
            ("legacy-variant", "active", "weapon", _GROUP.upper(), 0),
        ])
        db.executemany(insert, ((f"n{i}", "active", "item", None, 1) for i in range(noise)))
        db.execute("UPDATE entities SET name_zh_normalized = 'the gate' WHERE entity_id IN ('owner','shield','previous')")
        db.execute("UPDATE entities SET name_en_normalized = 'the gate' WHERE entity_id IN ('owner','variant-a')")
        db.execute("UPDATE entities SET source_refs_json=? WHERE entity_id='owner'",
                   (json.dumps([{"source_id": "detail_recipe_ammo_candidates"}]),))
        for key, public in (("z", 1), ("a", 0), ("b", 1), ("unrelated", 1)):
            db.execute(
                "INSERT INTO chunks VALUES(?,'active',?,'text','test','test','title','text','en',"
                "'[]','[]','[]',0,1,NULL,NULL,'[]','original_text','direct','[]',NULL,'v1','test','hash',0,?)",
                (key, f"evidence-{key}", public),
            )
        link = "INSERT INTO chunk_entities VALUES('active',?,?,'direct','',1.0)"
        db.executemany(link, [("z", "owner"), ("a", "owner"), ("b", "owner"), ("b", "shield")])
        if with_evidence:
            db.execute(insert, ("er:item:1", "active", "item", "er:identity:entry:eldenring:item:1", 1))
            db.execute("UPDATE entities SET name_zh='物品' WHERE entity_id='er:item:1'")
            db.execute("UPDATE chunks SET entity_ids_json=? WHERE chunk_id='unrelated'",
                       (json.dumps(["er:item:1"]),))
            db.execute(link, ("unrelated", "er:item:1"))
            db.executemany(link, [("z", "shield"), ("a", "shield")])
            db.execute("UPDATE chunks SET entity_ids_json=? WHERE chunk_id IN ('z','a')",
                       (json.dumps(["owner", "shield"]),))
            # The index mentions the shield on b but the evidence does not support that entity.
            db.execute("UPDATE chunks SET entity_ids_json=? WHERE chunk_id='b'", (json.dumps(["owner"]),))
        db.executemany(link, (("unrelated", f"n{i}") for i in range(noise)))
        db.commit()
    manifest = {"active_build_id": "active", "database_path": database.name, "manifest_sha256": digest,
                "database_sha256": hashlib.sha256(database.read_bytes()).hexdigest()}
    (root / "current-manifest.json").write_text(json.dumps(manifest), encoding="utf-8")
    return root


@pytest.mark.parametrize("public", [False, True])
def test_entry_projects_loaded_chunks_without_extra_point_reads(tmp_path: Path, public: bool) -> None:
    from elden_rag.application.search_service import SearchService

    with ReadOnlyRepository.open_current(_build(tmp_path, with_evidence=True), public_only=public) as repo:
        service = SearchService(repo, defer_retrieval=True)
        expected = [service._project_evidence("evidence-" + key, entity_id="shield")
                    for key in (["z"] if public else ["a", "z"])]
        statements = []
        repo._connection.set_trace_callback(statements.append)
        try:
            actual = service.get_entity("shield").evidence
        finally:
            repo._connection.set_trace_callback(None)
        assert actual == expected
        assert len([sql for sql in statements if "FROM chunks " in sql]) == 1


@pytest.mark.parametrize("public", [False, True])
def test_typed_overview_uses_the_same_fact_rows_without_loading_unrelated_data(tmp_path: Path, public: bool) -> None:
    from elden_rag.application.entry_detail_service import EntryDetailService
    from elden_rag.application.search_service import SearchService
    from elden_rag.domain.entry_detail import EntryDetailRequest

    with ReadOnlyRepository.open_current(_build(tmp_path, with_evidence=True), public_only=public) as repo:
        service = SearchService(repo, defer_retrieval=True)
        assert service.get_entity("er:item:1").evidence
        details = EntryDetailService(service)
        expected = details.get_detail("er:item:1")
        statements = []
        repo._connection.set_trace_callback(statements.append)
        try:
            actual = details.get_detail(EntryDetailRequest(entity_id="er:item:1", include=("overview",)))
        finally:
            repo._connection.set_trace_callback(None)
        assert actual == expected.model_copy(update={"sections": (expected.sections[0],)})
        statements = [" ".join(sql.split()) for sql in statements]
        assert any("FROM facts " in sql for sql in statements) is (not public)
        if public:
            assert not repo.verified_public_release
            assert all("FROM acquisitions " not in sql for sql in statements)
        for table in ("chunks", "chunk_entities", "relations", "stats"):
            assert all(f"FROM {table} " not in sql for sql in statements)
        assert service.get_entity("er:item:1").evidence


def test_primary_article_lookup_reads_the_owner_only_once(tmp_path: Path) -> None:
    with ReadOnlyRepository.open_current(_build(tmp_path, with_evidence=True)) as repo:
        statements = []
        repo._connection.set_trace_callback(statements.append)
        try:
            assert repo.article_member_ids("er:item:1") == ("er:item:1",)
        finally:
            repo._connection.set_trace_callback(None)
        assert len([sql for sql in statements if "SELECT * FROM entities" in sql]) == 1


@pytest.mark.parametrize("public", [False, True])
def test_entities_for_chunks_limits_after_redaction_and_reads_shared_entities_once(
    tmp_path: Path, public: bool
) -> None:
    with ReadOnlyRepository.open_current(_build(tmp_path, with_evidence=True), public_only=public) as repo:
        ids = ["z", "a", "absent", "b"]
        expected = {key: repo.entities_for_chunk(key, limit=1) for key in ids}
        assert expected["b"][0]["entity_id"] == ("shield" if public else "owner")
        statements = []
        repo._connection.set_trace_callback(statements.append)
        try:
            actual = repo.entities_for_chunks([*ids, "b", ""], limit=1)
        finally:
            repo._connection.set_trace_callback(None)
        assert list(actual) == ids
        assert actual == expected
        assert len([sql for sql in statements if "SELECT " in sql]) == 2
        across_batches = ["a", *(f"none{i}" for i in range(399)), "z"]
        linked = repo.entities_for_chunks(across_batches)
        assert all(linked[key] == repo.entities_for_chunk(key) for key in ("a", "z"))
        assert linked["none100"] == ()
        with pytest.raises(ValueError):
            repo.entities_for_chunks([], limit=0)


def test_identity_members_keep_build_type_prefix_and_navigation_boundaries(tmp_path: Path) -> None:
    root = _build(tmp_path / "one")
    with ReadOnlyRepository.open_current(root) as repo:
        for key in ("missing", "legacy", "legacy-variant"):
            assert repo.identity_member_ids(key) == (key,)
        assert repo._identity_members is None
        assert repo.identity_member_ids("variant-a") == repo.identity_member_ids("owner") == _MEMBERS
        assert repo.identity_member_ids("shield") == ("shield",)
        assert repo.identity_member_ids("other") == ("other",)
        assert repo.article_member_ids("owner") == ("owner",)
        assert repo.article_member_ids("variant-z") == ("variant-z",)
        second = _build(tmp_path / "two", extra_member="variant-b")
        with ReadOnlyRepository.open_current(second) as other:
            assert other.identity_member_ids("owner") == ("owner", "variant-a", "variant-b")
        assert repo.identity_member_ids("variant-z") == _MEMBERS
    assert repo._identity_members is None
    with ReadOnlyRepository.open_current(root, public_only=True) as public:
        assert public.identity_member_ids("owner") == ("owner",)
        assert public.identity_member_ids("variant-z") == ("variant-z",)
        assert public._identity_members is None


def test_cold_concurrent_membership_publishes_one_complete_index(tmp_path: Path, monkeypatch) -> None:
    calls = []
    original = storage._load_identity_members

    def record_load(db, build_id):
        calls.append(build_id)
        return original(db, build_id)

    monkeypatch.setattr(storage, "_load_identity_members", record_load)
    with ReadOnlyRepository.open_current(_build(tmp_path)) as repo:
        barrier = Barrier(len(_MEMBERS))

        def lookup(key: str) -> tuple[str, ...]:
            barrier.wait(timeout=5)
            return repo.identity_member_ids(key)

        with ThreadPoolExecutor(max_workers=len(_MEMBERS)) as pool:
            assert list(pool.map(lookup, _MEMBERS)) == [_MEMBERS] * len(_MEMBERS)
        assert calls == ["active"]


@pytest.mark.parametrize("cap", ["_IDENTITY_MEMBER_LIMIT", "_IDENTITY_TEXT_LIMIT"])
def test_oversized_identity_index_falls_back_without_rebuilding_or_partial_rows(
    tmp_path: Path, monkeypatch, cap: str
) -> None:
    monkeypatch.setattr(storage, cap, 2)
    with ReadOnlyRepository.open_current(_build(tmp_path)) as repo:
        assert repo.identity_member_ids("owner") == _MEMBERS
        fallback = repo._identity_members
        assert fallback == {}
        assert repo.identity_member_ids("variant-z") == _MEMBERS
        assert repo._identity_members is fallback


def test_overlay_stays_on_the_original_membership_and_chunk_paths(tmp_path: Path, monkeypatch) -> None:
    with ReadOnlyRepository.open_current(_build(tmp_path)) as repo:
        owner = repo.get_entity("owner")
        monkeypatch.setattr(repo, "_overlay_mode", True)
        monkeypatch.setattr(repo, "get_entity", lambda key: owner)
        assert repo.identity_member_ids("owner") == _MEMBERS
        assert repo._identity_members is None
        assert [c["chunk_id"] for c in repo.chunks_for_entities(["owner"])["owner"]] == ["a", "b", "z"]


@pytest.mark.parametrize("invalid", [None, 7])
def test_malformed_overlay_column_cannot_publish_an_incomplete_membership_index(invalid):
    with closing(sqlite3.connect(":memory:")) as db:
        db.execute("CREATE TABLE entities(build_id, identity_id, entity_type, entity_id)")
        db.executemany("INSERT INTO entities VALUES ('active', ?, ?, ?)", [
            (_GROUP, "weapon", "a"), (_GROUP, invalid, "b"), (_GROUP, "weapon", "c"),
        ])
        assert storage._load_identity_members(db, "active") == {}


@pytest.mark.parametrize("indexed", [False, True])
@pytest.mark.parametrize(("public", "expected"), [(True, ["b", "z"]), (False, ["a", "b"])])
def test_single_chunk_batch_preserves_visibility_order_and_per_entity_limit(
    tmp_path: Path, indexed: bool, public: bool, expected: list[str]
) -> None:
    with ReadOnlyRepository.open_current(_build(tmp_path, indexed=indexed), public_only=public) as repo:
        one = repo.chunks_for_entities(["owner", "", "owner"], limit=2)
        assert [c["chunk_id"] for c in one["owner"]] == expected
        assert all(c["sources"] == [] and "linked_entity_id" not in c for c in one["owner"])
        assert repo.chunks_for_entities(["shield", "owner"], limit=2)["owner"] == one["owner"]
        keys = ["shield", *(f"missing:{i}" for i in range(399)), "owner"]
        result = repo.chunks_for_entities(keys, limit=2)
        assert list(result) == keys and result["owner"] == one["owner"]
        assert [c["chunk_id"] for c in result["shield"]] == ["b"]
        assert all(result[key] == () for key in keys[1:-1])
        assert repo._connection.execute("PRAGMA query_only").fetchone()[0] == 1


def test_exact_name_keeps_bilingual_ties_unique_and_limits_before_public_projection(tmp_path: Path) -> None:
    root = _build(tmp_path)
    with ReadOnlyRepository.open_current(root) as repo:
        rows = repo.find_entities_by_name("  ＴＨＥ  Gate ")
        assert [row["entity_id"] for row in rows] == ["owner", "shield", "variant-a"]
        assert repo.find_entities_by_name("the gate", limit=2) == rows[:2]
        assert repo.find_entities_by_name("gate") == ()
    with ReadOnlyRepository.open_current(root, public_only=True) as repo:
        assert repo.find_entities_by_name("the gate", limit=1) == ()
        assert [r["entity_id"] for r in repo.find_entities_by_name("the gate", limit=2)] == ["shield"]


@pytest.mark.parametrize("operation", ["identity", "chunks", "names", "absent"])
def test_indexed_point_reads_do_not_walk_unrelated_build_rows(tmp_path: Path, operation: str) -> None:
    with ReadOnlyRepository.open_current(_build(tmp_path, noise=2048)) as repo:
        if operation == "identity":
            assert repo.identity_member_ids("owner") == _MEMBERS
        ticks = 0

        def count_steps() -> int:
            nonlocal ticks
            ticks += 1
            return 0

        repo._connection.set_progress_handler(count_steps, 100)
        try:
            if operation == "identity":
                assert repo.identity_member_ids("variant-a") == _MEMBERS
            elif operation == "names":
                assert len(repo.find_entities_by_name("The Gate", limit=10)) == 3
            elif operation == "absent":
                assert repo.find_entities_by_name("missing", limit=10) == ()
            else:
                assert len(repo.chunks_for_entities(["owner"])["owner"]) == 3
        finally:
            repo._connection.set_progress_handler(None, 0)
        # A single build scan needs at least 2,048 steps. Count work, not elapsed time or plan spelling.
        assert ticks < 20
        assert repo._connection.execute("PRAGMA query_only").fetchone()[0] == 1
