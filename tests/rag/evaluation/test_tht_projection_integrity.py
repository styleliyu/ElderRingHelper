"""A sparse standard store must account for its live members before projection."""
from __future__ import annotations

from collections.abc import Iterator
from contextlib import closing
import json
from pathlib import Path
import sqlite3

import pytest
from test_overlay_builder_paths import _standard

from elden_rag.domain.dataset import Release
from elden_rag.evaluation.build import tht_projection
from elden_rag.evaluation.build.overlay_builder import OVERLAY_BUILDER_RULES_VERSION, _compute_standard_deltas
from elden_rag.evaluation.build.tht_projection import project_tht_from_standard
from elden_rag.ingest import tht_snapshot
from elden_rag.ingest.knowledge import release_id
from elden_rag.ingest.tht_snapshot import load_standard_snapshot
from elden_rag.storage import DetailReadOnlyRepository, ReadOnlyRepository
from elden_rag.storage import overlay_standard_validation
from elden_rag.storage.overlay import OverlayBaselineError, build_overlay_standard_db, open_standard_store_ro, sha256_file


@pytest.fixture
def staged(tmp_path: Path) -> Iterator[dict]:
    root = tmp_path / "资料%20 # %23"
    base, stage, output = root / "base.db", root / "stage.db", root / "standard.sqlite3"
    vanilla = Release(game="eldenring", dataset="eldenring", release="fixture")
    mod = Release(game="eldenring", dataset="the-hollow-throne", release="fixture")
    base_key = _standard(base, vanilla, 0.25)
    mod_key = _standard(stage, mod, 1.5)
    plans = {"weapon:1": {
        "storage_mode": "local_full", "base_entity_id": None,
        "diff_status": "modified", "mapping_status": "matched", "reuse_reason": "test",
    }}
    with closing(open_standard_store_ro(stage)) as db:
        delta = _compute_standard_deltas(
            staging_db=db, base_std_path=base, mod_rel_key=mod_key, base_rel_key=base_key, member_plans=plans,
        )
        db.row_factory = None
        yield dict(
            output_path=output, base_standard_path=base, base_release_id=base_key,
            base_release=vanilla.model_dump(), mod_release_id=mod_key, mod_release=mod.model_dump(),
            rag_hash="a" * 64, detail_hash="b" * 64, mode="standard", rules_version="test",
            baseline_manifest_sha256=None, staging_db=db, member_plans=plans,
            entity_field_overrides={}, delta_tables=delta,
        )


@pytest.fixture
def sparse(staged: dict) -> Path:
    build_overlay_standard_db(**staged)
    assert staged["staging_db"].row_factory is None
    return staged["output_path"]


@pytest.mark.parametrize("race", [False, True])
def test_standard_output_survives_failed_verification_and_competing_creator(
    staged: dict, monkeypatch: pytest.MonkeyPatch, race: bool,
) -> None:
    target = staged["output_path"]
    verify = overlay_standard_validation.verify_standard_rows

    def intercept(stage: sqlite3.Connection, effective: sqlite3.Connection, release: str) -> None:
        assert not target.exists()
        assert effective.execute("PRAGMA query_only").fetchone()[0] == 1
        verify(stage, effective, release)
        if race:
            with target.open("xb") as stream:
                stream.write(b"winner")
        else:
            raise ValueError("injected verification failure")

    with monkeypatch.context() as scope:
        scope.setattr(overlay_standard_validation, "verify_standard_rows", intercept)
        with pytest.raises(FileExistsError if race else ValueError):
            build_overlay_standard_db(**staged)
    assert staged["staging_db"].row_factory is None
    assert not list(target.parent.glob(".standard-*"))
    if race:
        with pytest.raises(FileExistsError):
            build_overlay_standard_db(**staged)
        assert target.read_bytes() == b"winner"
    else:
        assert not target.exists()
        build_overlay_standard_db(**staged)
        assert target.exists()


def test_standard_and_baseline_remain_read_only_after_query_only_disabled(sparse: Path) -> None:
    saved = {p: sha256_file(p) for p in sparse.parent.iterdir()}
    with closing(open_standard_store_ro(sparse)) as db:
        assert db.execute("PRAGMA query_only").fetchone()[0] == 1
        db.execute("PRAGMA query_only=OFF")
        for schema in ("main", "base"):
            with pytest.raises(sqlite3.OperationalError, match="readonly"):
                db.execute(f"UPDATE {schema}.releases SET scope=scope")
        assert load_standard_snapshot(None, {}, "rehearsal", standard_db=db)["entity_map"]["weapon:1"]["name_en"]
    assert {p: sha256_file(p) for p in sparse.parent.iterdir()} == saved


def _lose_display_name(path: Path) -> None:
    # The historical split retained a traditional Chinese variant, but no display name.
    with closing(sqlite3.connect(path)) as db, db:
        db.execute("UPDATE ov_names_local SET role='variant_zh_hant', language='zh-Hant'")


@pytest.mark.parametrize("statement", [
    "UPDATE ov_std_binding SET release_id='other'",
    "UPDATE ov_std_binding SET release_version='other'",
    "UPDATE ov_std_binding SET base_release_id='other'",
    "UPDATE ov_std_binding SET dataset_id='other'",
    "INSERT INTO ov_std_binding SELECT * FROM ov_std_binding",
    "UPDATE ov_members SET release='other'",
])
def test_mismatched_sparse_input_identity_cannot_bypass_membership(sparse: Path, statement: str) -> None:
    with closing(sqlite3.connect(sparse)) as db, db:
        db.execute(statement)
    with closing(open_standard_store_ro(sparse)) as db:
        with pytest.raises(ValueError, match="overlay release"):
            load_standard_snapshot(None, {}, "fixture", standard_db=db)


@pytest.mark.parametrize("change", ["verification='address_only'", "kind='reference'"])
def test_partial_address_marker_does_not_excuse_an_unnamed_article(sparse: Path, change: str) -> None:
    _lose_display_name(sparse)
    with closing(sqlite3.connect(sparse)) as db, db:
        db.execute(f"UPDATE ov_entities_local SET {change}")
    with closing(open_standard_store_ro(sparse)) as db:
        with pytest.raises(ValueError, match="display name.*weapon:1"):
            load_standard_snapshot(None, {}, "fixture", standard_db=db)


@pytest.mark.parametrize("field", ["target_release", "base_release"])
def test_inherited_label_is_bound_to_the_source_pair_even_in_rehearsals(sparse: Path, field: str) -> None:
    _lose_display_name(sparse)
    review = {
        "base_release": {"game": "eldenring", "dataset": "eldenring", "release": "fixture"},
        "target_release": {"game": "eldenring", "dataset": "the-hollow-throne", "release": "fixture"},
        "entities": {"weapon:1": {"inherited_name_en": "Reviewed Sword"}},
    }
    with closing(open_standard_store_ro(sparse)) as db:
        snapshot = load_standard_snapshot(None, review, "rehearsal", standard_db=db)
        assert snapshot["entity_map"]["weapon:1"]["name_en"] == "Reviewed Sword"
        review[field]["release"] = "rehearsal"
        with pytest.raises(ValueError, match="review does not match overlay release"):
            load_standard_snapshot(None, review, "rehearsal", standard_db=db)


def test_non_scalar_diff_status_remains_outside_the_comparison(sparse: Path) -> None:
    review = {"entities": {"weapon:1": {"diff_status": ["modified"], "original_entity_id": "weapon:1"}}}
    with closing(open_standard_store_ro(sparse)) as db:
        snapshot = load_standard_snapshot(None, review, "fixture", standard_db=db)
    assert snapshot["entity_map"]["weapon:1"]["name_en"] == "Test Sword"
    assert all(item["kind"] != "dataset_diff" for item in snapshot["enrichments"])


def test_sparse_diff_uses_the_mounted_baseline_name_only_for_the_reviewed_endpoint(staged: dict) -> None:
    with closing(sqlite3.connect(staged["base_standard_path"])) as db, db:
        db.execute("UPDATE names SET value='Original Sword', normalized='original sword'")
    build_overlay_standard_db(**staged)
    target = staged["output_path"]
    record = {"diff_status": "modified", "original_entity_id": "weapon:1", "mapping_status": "matched"}
    review = {"entities": {"weapon:1": record}, "base_release": staged["base_release"],
              "target_release": staged["mod_release"]}
    with closing(open_standard_store_ro(target)) as db:
        snapshot = load_standard_snapshot(None, review, "fixture", standard_db=db)
    assert snapshot["entity_map"]["weapon:1"]["name_en"] == "Test Sword"
    diff, = [json.loads(item["section_json"])["data"] for item in snapshot["enrichments"]
             if item["kind"] == "dataset_diff"]
    assert diff["paired_entity_id"] == "weapon:1"
    assert diff["paired_name_en"] == "Original Sword" and diff["paired_name_zh"] is None
    _lose_display_name(target)
    with closing(open_standard_store_ro(target)) as db:
        with pytest.raises(ValueError, match="display name.*weapon:1"):
            load_standard_snapshot(None, review, "fixture", standard_db=db)


def test_late_failure_keeps_both_roots_private_and_allows_retry(
    sparse: Path, monkeypatch: pytest.MonkeyPatch,
) -> None:
    candidate = sparse.parent / "candidate"
    candidate.mkdir()
    review = candidate / "review.json"
    review.write_bytes(b"{}")
    options = dict(standard_store_path=sparse, review_manifest_path=review, output_dir=candidate,
                   release_version="fixture", prepare_serving=True, build_vectors=False)

    def fail(root: Path, *, detail: bool) -> None:
        assert detail and (root / "current-manifest.json").is_file()
        raise OSError("catalog interrupted")

    with monkeypatch.context() as scope:
        scope.setattr(tht_projection, "prepare_catalog", fail)
        with pytest.raises(OSError, match="catalog interrupted"):
            project_tht_from_standard(**options)
    assert list(candidate.iterdir()) == [review]
    assert review.read_bytes() == b"{}"
    project_tht_from_standard(**options)
    with DetailReadOnlyRepository.open_current(candidate / "detail") as repo:
        assert repo._serving_reads and repo.get_entity("weapon:1")


@pytest.mark.parametrize("changed", ["review", "standard", "baseline", "mechanics", "claims", "manifest"])
def test_source_drift_during_snapshot_read_cannot_bind_a_different_file(
    sparse: Path, changed: str, monkeypatch: pytest.MonkeyPatch,
) -> None:
    review = sparse.parent / "review.json"
    review.write_bytes(b"{}")
    output = sparse.parent / "candidate"
    inject = tht_projection.inject_mechanics_into_snapshot
    extras = {
        "mechanics": sparse.parent / "declarations.jsonl",
        "claims": sparse.parent / "tutorial-claims.jsonl",
        "manifest": sparse.parent / "manifest.json",
    }
    extras["mechanics"].write_bytes(b"[]")
    extras["claims"].write_bytes(b"")
    extras["manifest"].write_bytes(b'{"dataset_id":"the-hollow-throne","release":"fixture","manual_source_digest":"x"}')

    def drift(*args, **kwargs):
        result = inject(*args, **kwargs)
        if changed == "review":
            review.write_bytes(b'{"entities": {}}')
        elif changed == "baseline":
            with closing(sqlite3.connect(sparse.with_name("base.db"))) as db, db:
                db.execute("UPDATE names SET value='new base label'")
        elif changed in extras:
            path = extras[changed]
            path.write_bytes(path.read_bytes() + b" ")
        else:
            _lose_display_name(sparse)
        return result

    monkeypatch.setattr(tht_projection, "inject_mechanics_into_snapshot", drift)
    with pytest.raises(ValueError, match="projection input changed"):
        project_tht_from_standard(
            standard_store_path=sparse, review_manifest_path=review, output_dir=output,
            release_version="fixture", prepare_serving=False, build_vectors=False,
            mechanics_declarations_path=extras["mechanics"],
        )
    assert not (output / "rag").exists() and not (output / "detail").exists()


@pytest.mark.parametrize("phase", ["read", "staged", "unchanged"])
def test_projection_guards_caller_savepoint_until_both_stores_are_ready(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, phase: str,
) -> None:
    path = tmp_path / "source.db"
    _standard(path, Release(game="eldenring", dataset="the-hollow-throne", release="fixture"), 1.5)
    review = tmp_path / "review.json"
    review.write_bytes(b"{}")
    output = tmp_path / "candidate"
    with closing(sqlite3.connect(path)) as db:
        db.execute("BEGIN")
        db.execute("SAVEPOINT caller")
        db.execute("UPDATE names SET value='Transient'")
        options = dict(standard_db=db, review_manifest_path=review, output_dir=output,
                       release_version="fixture", prepare_serving=False, build_vectors=False)
        if phase == "unchanged":
            assert project_tht_from_standard(**options)["counts"]["entities"] == 1
            assert db.execute("SELECT value FROM names").fetchone()[0] == "Transient"
        else:
            target = "inject_mechanics_into_snapshot" if phase == "read" else "write_snapshot_pair"
            original = getattr(tht_projection, target)

            def rollback(*args, **kwargs):
                db.execute("ROLLBACK TO caller")
                return original(*args, **kwargs)

            monkeypatch.setattr(tht_projection, target, rollback)
            with pytest.raises(ValueError, match="projection input changed"):
                project_tht_from_standard(**options)
            assert not (output / "rag").exists() and not (output / "detail").exists()
        assert db.in_transaction
        db.execute("ROLLBACK TO caller")
        assert db.execute("SELECT value FROM names").fetchone()[0] == "Test Sword"


@pytest.mark.parametrize("changed", ["main", "base", "connection", "path"])
def test_borrowed_projection_pins_both_sources_without_taking_ownership(
    sparse: Path, changed: str, monkeypatch: pytest.MonkeyPatch,
) -> None:
    review = sparse.parent / "review.json"
    review.write_bytes(b"{}")
    output = sparse.parent / "candidate"
    inject = tht_projection.inject_mechanics_into_snapshot
    source = sqlite3.connect(sparse.with_name("stage.db")) if changed == "connection" else open_standard_store_ro(sparse)
    with closing(source) as db:
        db.row_factory = lambda _, row: ("caller", *row)

        def change(*args, **kwargs):
            result = inject(*args, **kwargs)
            if changed == "connection":
                db.execute("UPDATE names SET value='updated'")
            elif changed == "base":
                with closing(sqlite3.connect(sparse.with_name("base.db"))) as base, base:
                    base.execute("UPDATE names SET value='updated'")
            elif changed == "main":
                _lose_display_name(sparse)
            return result

        monkeypatch.setattr(tht_projection, "inject_mechanics_into_snapshot", change)
        with pytest.raises(ValueError, match="projection input changed|standard_store_path"):
            project_tht_from_standard(
                standard_db=db, standard_store_path=sparse.with_name("stage.db") if changed == "path" else None,
                review_manifest_path=review, output_dir=output, release_version="fixture",
                prepare_serving=False, build_vectors=False,
            )
        assert db.execute("SELECT 1").fetchone() == ("caller", 1)
        if changed == "connection":
            assert db.in_transaction
            db.rollback()
    assert not (output / "rag").exists() and not (output / "detail").exists()


def test_vector_callback_has_private_roots_and_returns_the_final_manifest_location(
    sparse: Path, monkeypatch: pytest.MonkeyPatch,
) -> None:
    review = sparse.parent / "review.json"
    review.write_bytes(b"{}")
    output = sparse.parent / "candidate"
    options = dict(standard_store_path=sparse, review_manifest_path=review, output_dir=output,
                   release_version="fixture", prepare_serving=False, build_vectors=True)
    attempts = 0

    def vectors(root: Path, *args, **kwargs) -> dict:
        nonlocal attempts
        attempts += 1
        assert not (output / "rag").exists() and not (output / "detail").exists()
        active = json.loads((root / "current-manifest.json").read_bytes())["active_build_id"]
        manifest = root / active / "hybrid/vector-manifest.json"
        manifest.parent.mkdir()
        manifest.write_bytes(b"{}")
        if attempts == 1:
            review.write_bytes(b'{"entities": {}}')
        return {"vector_manifest_path": manifest.as_posix()}

    monkeypatch.setattr(tht_projection, "build_vector_index", vectors)
    monkeypatch.setattr(tht_projection, "vector_path", lambda _: review)
    with pytest.raises(ValueError, match="projection input changed"):
        project_tht_from_standard(**options)
    assert not list(output.iterdir())
    result = project_tht_from_standard(**options)
    expected = output / "rag" / result["rag"]["active_build_id"] / "hybrid/vector-manifest.json"
    assert Path(result["vectors"]["vector_manifest_path"]) == expected
    assert expected.read_bytes() == b"{}"


@pytest.mark.parametrize("stream", [False, True])
def test_missing_display_name_rejected_before_details_are_consumed(sparse: Path, stream: bool) -> None:
    _lose_display_name(sparse)
    with closing(open_standard_store_ro(sparse)) as db:
        with pytest.raises(ValueError, match="display name.*weapon:1"):
            load_standard_snapshot(None, {}, "fixture", standard_db=db, stream_detail_records=stream)
        assert db.execute("SELECT count(*) FROM entities").fetchone()[0] == 1


@pytest.mark.parametrize("label", ["   ", ["not a name"], 7])
def test_blank_display_and_malformed_review_cannot_mask_missing_names(sparse: Path, label: object) -> None:
    with closing(sqlite3.connect(sparse)) as db, db:
        db.execute("UPDATE ov_names_local SET value='   '")
    review = {"entities": {"weapon:1": {"inherited_name_en": label}}}
    with closing(open_standard_store_ro(sparse)) as db:
        with pytest.raises(ValueError, match="display name.*weapon:1"):
            load_standard_snapshot(None, review, "fixture", standard_db=db)


def test_active_member_with_missing_entity_fails_even_when_a_name_survives(sparse: Path) -> None:
    with closing(sqlite3.connect(sparse)) as db, db:
        db.execute("DELETE FROM ov_entities_local")
    with closing(open_standard_store_ro(sparse)) as db:
        assert db.execute("SELECT count(*) FROM names").fetchone()[0] == 1
        with pytest.raises(ValueError, match="missing overlay entity.*weapon:1"):
            load_standard_snapshot(None, {}, "fixture", standard_db=db)


def test_sparse_path_requires_a_validated_mount_and_matching_baseline(sparse: Path) -> None:
    with pytest.raises(ValueError, match="mounted standard_db"):
        load_standard_snapshot(sparse, {}, "fixture")
    with closing(sqlite3.connect(sparse.with_name("base.db"))) as db, db:
        db.execute("UPDATE names SET value='Changed Sword'")
    review = sparse.parent / "review.json"
    review.write_text("{}", encoding="utf-8")
    candidate = sparse.parent / "candidate"
    with pytest.raises(OverlayBaselineError):
        project_tht_from_standard(
            standard_store_path=sparse, review_manifest_path=review, output_dir=candidate,
            release_version="fixture", prepare_serving=False, build_vectors=False,
        )
    assert not candidate.exists()


def test_validated_overlay_path_and_failed_rebuild_preserve_both_active_versions(sparse: Path) -> None:
    root = sparse.parent
    review = root / "review.json"
    review.write_text('{"entities": {}}', encoding="utf-8")

    def rebuild(target: Path) -> None:
        project_tht_from_standard(
            standard_store_path=sparse, review_manifest_path=review, output_dir=target,
            release_version="fixture", prepare_serving=True, build_vectors=False,
        )

    active = root / "active"
    rebuild(active)
    saved = {p: sha256_file(p) for p in active.rglob("*") if p.is_file()}
    _lose_display_name(sparse)
    fresh = root / "candidate"
    for target in (fresh, active):
        with pytest.raises(ValueError, match="display name.*weapon:1"):
            rebuild(target)
    assert not fresh.exists()
    assert {p: sha256_file(p) for p in active.rglob("*") if p.is_file()} == saved
    for layer, cls in (("rag", ReadOnlyRepository), ("detail", DetailReadOnlyRepository)):
        with cls.open_current(active / layer) as repo:
            assert repo._serving_reads is not None
            assert repo.get_entity("weapon:1")["name_en"] == "Test Sword"


@pytest.mark.parametrize("source", ["review", "resolved"])
def test_authorized_english_name_still_satisfies_display_requirement(sparse: Path, source: str) -> None:
    _lose_display_name(sparse)
    review = {}
    if source == "review":
        review = {"entities": {"weapon:1": {"inherited_name_en": "Reviewed Sword"}}}
    else:
        with closing(sqlite3.connect(sparse)) as db, db:
            db.execute(
                "INSERT INTO resolved_fields SELECT release,entity_id,?,'known',?,release,entity_id,proof,NULL "
                "FROM ov_members", (json.dumps({"field": "name_en"}), json.dumps("Reviewed Sword")),
            )
    with closing(open_standard_store_ro(sparse)) as db:
        snapshot = load_standard_snapshot(None, review, "fixture", standard_db=db)
    assert snapshot["entity_map"]["weapon:1"]["name_en"] == "Reviewed Sword"


def test_address_only_entries_tombstones_and_ordinary_unnamed_rows_still_skip(sparse: Path) -> None:
    stage = sparse.with_name("stage.db")
    with closing(sqlite3.connect(stage)) as db, db:
        db.execute("DELETE FROM names")
    assert not load_standard_snapshot(stage, {}, "fixture")["entities"]
    _lose_display_name(sparse)
    with closing(sqlite3.connect(sparse)) as db, db:
        db.execute("UPDATE ov_entities_local SET kind='reference',verification='address_only'")
        db.execute(
            "INSERT INTO ov_members SELECT release,'removed',NULL,'tombstone','removed','removed','test',proof "
            "FROM ov_members"
        )
    with closing(open_standard_store_ro(sparse)) as db:
        assert not load_standard_snapshot(None, {}, "fixture", standard_db=db)["entities"]


@pytest.fixture
def full_standard(tmp_path: Path) -> Path:
    stage = tmp_path / "stage.db"
    _standard(stage, Release(game="eldenring", dataset="the-hollow-throne", release="fixture"), 1.5)
    return stage


@pytest.mark.parametrize("stream", [False, True])
def test_caller_row_factory_is_independent_of_detail_consumption(full_standard: Path, stream: bool) -> None:
    with closing(sqlite3.connect(full_standard)) as db:
        db.row_factory = lambda _, row: ("foreign", *row)
        snapshot = load_standard_snapshot(None, {}, "fixture", standard_db=db, stream_detail_records=stream)
        assert db.execute("SELECT 1").fetchone() == ("foreign", 1)
        db.row_factory = None
        rows = iter(snapshot["detail_records"])
        assert next(rows)["entity_id"] == "weapon:1"
        assert db.execute("SELECT 1").fetchone() == (1,)
        assert not list(rows)


@pytest.mark.parametrize("stream", [False, True])
def test_interrupted_reader_releases_borrowed_cursor_and_factory(
    full_standard: Path, monkeypatch: pytest.MonkeyPatch, stream: bool,
) -> None:
    def stop(*args):
        raise KeyboardInterrupt("interrupted")

    with closing(sqlite3.connect(full_standard)) as db:
        if stream:
            db.execute("INSERT INTO mechanics SELECT release, entity, version, 'pve', level, affinity, "
                       "kind, 'second', base, multipliers, scaling, computed, effects, proof FROM mechanics")
            db.commit()
        with pytest.raises(KeyboardInterrupt, match="interrupted") as held:
            if stream:
                result = load_standard_snapshot(None, {}, "fixture", standard_db=db, stream_detail_records=True)
                monkeypatch.setattr(tht_snapshot, "_normalize_runtime_source_ref", stop)
                next(result["detail_records"])
            else:
                monkeypatch.setattr(tht_snapshot, "_evidence_refs_by_bundle", stop)
                load_standard_snapshot(None, {}, "fixture", standard_db=db)
        assert held.value.__traceback__ is not None
        assert db.row_factory is None
        db.execute("DROP TABLE mechanics")
        assert db.execute("SELECT 1").fetchone() == (1,)


@pytest.mark.parametrize("change", [
    "UPDATE ov_std_binding SET mode='randomizer'",
    "UPDATE ov_std_binding SET format_version=99",
    "UPDATE ov_std_binding SET base_release_json=json_set(base_release_json, '$.release', 'other')",
    "UPDATE releases SET scope='excerpt'",
    "UPDATE releases SET game='other'",
    "UPDATE ov_members SET storage_mode='field_override', base_entity_id='weapon:1', entity_id='weapon:renamed'",
])
def test_borrowed_sparse_source_requires_consistent_binding(sparse: Path, change: str) -> None:
    # The caller may already have mounted the views before its metadata changed.
    with closing(open_standard_store_ro(sparse)) as db:
        with closing(sqlite3.connect(sparse)) as writer, writer:
            writer.execute(change)
        review = {"entities": {"weapon:renamed": {"inherited_name_en": "Reviewed"}}}
        with pytest.raises(ValueError, match="overlay release"):
            load_standard_snapshot(None, review, "rehearsal", standard_db=db)


@pytest.mark.parametrize("table", [
    "entities", "configurations", "measurements", "mechanics", "routes", "conditions", "crafts", "ingredients",
])
def test_sparse_union_must_not_duplicate_consumed_primary_keys(sparse: Path, table: str) -> None:
    with closing(sqlite3.connect(sparse)) as db, db:
        key, proof = db.execute("SELECT release, proof FROM ov_members").fetchone()
        db.execute("INSERT INTO ov_measurements_local VALUES(?, 'weapon:1/12', 'requirements', 'strength', 1, 'pts')",
                   (key,))
        db.execute("INSERT INTO ov_routes_local VALUES(?, 'r', 'weapon:1', 'shop', NULL, NULL, NULL, NULL, "
                   "1, '8', NULL, 'shop:8', '[]', 'test', ?)", (key, proof))
        db.execute("INSERT INTO ov_conditions_local VALUES(?, 'r', 'requirements', 0, NULL, 1, NULL, NULL, "
                   "NULL, NULL, NULL, NULL, NULL)", (key,))
        db.execute("INSERT INTO ov_crafts_local VALUES(?, 'c', 'weapon:1', 1, 'v', NULL, 'known', NULL, ?)",
                   (key, proof))
        db.execute("INSERT INTO ov_ingredients_local VALUES(?, 'c', 'weapon:1', 1, ?)", (key, proof))
    with closing(open_standard_store_ro(sparse)) as db:
        assert load_standard_snapshot(None, {}, "fixture", standard_db=db)["acquisitions"]
        # Reproduce an inherited/local collision in the mounted view only.
        db.execute("PRAGMA query_only=OFF")
        db.execute(f"CREATE TEMP TABLE original AS SELECT * FROM {table}")
        assert db.execute("SELECT count(*) FROM original").fetchone()[0] == 1
        db.execute(f"DROP VIEW temp.{table}")
        db.execute(f"CREATE TEMP VIEW {table} AS SELECT * FROM original UNION ALL SELECT * FROM original")
        db.execute("PRAGMA query_only=ON")
        with pytest.raises(ValueError, match="duplicate"):
            snapshot = load_standard_snapshot(None, {}, "fixture", standard_db=db, stream_detail_records=True)
            list(snapshot["detail_records"])


@pytest.mark.parametrize("table", ["ov_mechanics_patches", "ov_configurations_excluded_ids"])
def test_current_sparse_rebuild_requires_its_patch_tables(sparse: Path, table: str) -> None:
    with closing(open_standard_store_ro(sparse)) as db:
        with closing(sqlite3.connect(sparse)) as writer, writer:
            writer.execute("UPDATE ov_std_binding SET rules_version=?", (OVERLAY_BUILDER_RULES_VERSION,))
            writer.execute(f"DROP TABLE {table}")
        # Check the binding before querying a previously mounted, now stale view.
        with pytest.raises(ValueError, match="incomplete overlay release"):
            load_standard_snapshot(None, {}, "fixture", standard_db=db)


def test_rehearsal_needs_an_unambiguous_source_or_an_explicit_review(full_standard: Path) -> None:
    source = Release(game="eldenring", dataset="the-hollow-throne", release="fixture")
    other = source.model_copy(update={"release": "z9"})
    with closing(sqlite3.connect(full_standard)) as db, db:
        db.execute("INSERT INTO releases SELECT ?, game, dataset, ?, scope, baseline, rag_hash, detail_hash "
                   "FROM releases", (release_id(other), other.release))
    with pytest.raises(ValueError, match="ambiguous"):
        load_standard_snapshot(full_standard, {}, "rehearsal")
    reviewed = load_standard_snapshot(full_standard, {"target_release": source.model_dump()}, "rehearsal")
    assert set(reviewed["entity_map"]) == {"weapon:1"}
    assert set(load_standard_snapshot(full_standard, {}, "fixture")["entity_map"]) == {"weapon:1"}
    with pytest.raises(ValueError, match="review does not match"):
        load_standard_snapshot(full_standard, {"target_release": other.model_dump()}, "fixture")


@pytest.mark.parametrize("header", [
    {"target_release": {"game": "eldenring", "dataset": "the-hollow-throne", "release": "rehearsal"}},
    {"base_release": {"game": "eldenring", "dataset": "eldenring", "release": "other"}},
    {"withdrawn": True}, {"mode": "randomizer"}, {"revoked": True},
    {"schema_version": True}, {"schema_version": 1.0}, {"schema_version": 2},
])
def test_full_standard_requires_the_review_of_the_actual_source(full_standard: Path, header: dict) -> None:
    valid = {"schema_version": 1,
             "target_release": {"game": "eldenring", "dataset": "the-hollow-throne", "release": "fixture"}}
    assert load_standard_snapshot(full_standard, valid, "rehearsal")["entities"]
    with pytest.raises(ValueError, match="review"):
        load_standard_snapshot(full_standard, valid | header, "rehearsal")


def test_inactive_row_removes_its_claim_but_keeps_independently_named_articles(full_standard: Path) -> None:
    inactive = {"withdrawn": True, "diff_status": "modified", "inherited_name_en": "Stale"}
    review = {"entities": {"weapon:1": inactive, "unrelated": {"review_status": "pending"}}}
    snapshot = load_standard_snapshot(full_standard, review, "fixture")
    assert snapshot["entity_map"]["weapon:1"]["name_en"] == "Test Sword"
    assert not any(row["kind"] == "dataset_diff" for row in snapshot["enrichments"])


def test_withdrawing_a_reused_id_does_not_restore_an_unreachable_shop_row(full_standard: Path) -> None:
    with closing(sqlite3.connect(full_standard)) as db, db:
        for method in ("shop", "author_guide"):
            db.execute(
                "INSERT INTO routes SELECT release, ?, id, ?, NULL, NULL, NULL, NULL, NULL, '', NULL, "
                "?, '[]', 'verified_param_row', proof FROM entities",
                (method, method, method),
            )

    def methods(review):
        rows = load_standard_snapshot(full_standard, review, "fixture")["acquisitions"]
        return {row["acquisition_type"] for row in rows}

    assert methods({}) == {"shop", "author_guide"}
    for withdrawn in (False, True):
        meta = {"withdrawn": withdrawn, "compared_dimensions": ["reused_id_review"]}
        assert methods({"entities": {"weapon:1": meta}}) == {"author_guide"}


@pytest.mark.parametrize("metadata", [
    {"reviewed": False}, {"withdrawn": True}, {"revoked": True}, {"review_status": "pending"},
    {"mapping_status": "new", "diff_status": "added"}, {"compared_dimensions": ["reused_id_review"]},
    {"replacement_of": "weapon:1"}, {"mapping_status": "unknown"},
])
def test_conflicting_review_cannot_supply_a_missing_inherited_display_name(sparse: Path, metadata: dict) -> None:
    _lose_display_name(sparse)
    review = {"entities": {"weapon:1": {"inherited_name_en": "Stale name", **metadata}}}
    with closing(open_standard_store_ro(sparse)) as db:
        with pytest.raises(ValueError, match="display name|review"):
            load_standard_snapshot(None, review, "fixture", standard_db=db)


@pytest.mark.parametrize("source", ["review", "mechanics", "claims"])
def test_ambiguous_review_or_late_optional_input_cannot_commit_a_pair(
    full_standard: Path, source: str, monkeypatch: pytest.MonkeyPatch,
) -> None:
    folder = full_standard.parent
    review, declarations = folder / "review.json", folder / "declarations.jsonl"
    claims = folder / "tutorial-claims.jsonl"
    review.write_bytes(b'{"entities": {}, "entities": {}}' if source == "review" else b"{}")
    if source == "claims":
        declarations.write_bytes(b"[]")
        (folder / "manifest.json").write_bytes(
            b'{"dataset_id":"the-hollow-throne","release":"fixture","manual_source_digest":"sha256:fixture"}'
        )
    inject = tht_projection.inject_mechanics_into_snapshot

    def late(*args, **kwargs):
        if source == "mechanics":
            declarations.write_bytes(b"[]")
        if source == "claims":
            claims.write_bytes(b"")
        return inject(*args, **kwargs)

    output = folder / "fresh"
    options = dict(standard_store_path=full_standard, review_manifest_path=review, output_dir=output,
                   release_version="fixture", prepare_serving=False, build_vectors=False,
                   mechanics_declarations_path=declarations)
    with monkeypatch.context() as scope:
        scope.setattr(tht_projection, "inject_mechanics_into_snapshot", late)
        with pytest.raises(ValueError, match="duplicate JSON key|projection input changed"):
            project_tht_from_standard(**options)
    assert not (output / "rag").exists() and not (output / "detail").exists()
    review.write_bytes(b"{}")
    assert project_tht_from_standard(**options)["counts"]["entities"] == 1
