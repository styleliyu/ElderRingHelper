"""Exercise publication and invalidation without the archived P1 input corpus."""

from __future__ import annotations

from pathlib import Path
from types import SimpleNamespace

import pytest

from elden_rag.storage import BuildIntegrityError, DetailSQLiteBuilder, ReadOnlyRepository, SQLiteBuilder
from elden_rag.storage import sqlite_builder
from elden_rag.storage.overlay import file_identity


@pytest.fixture
def builder(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> SQLiteBuilder:
    # Inject only the already-validated input records. Keep SQLite, FTS, the
    # internal manifest, digests, publication and reopening on their real paths.
    snapshot = SimpleNamespace(
        report=SimpleNamespace(input_manifest={"schema_version": 1, "files": []}),
        documents=(), entities=(), numeric_stats=(), acquisitions=(), theme_tags=(),
        relationships=(), weapon_skill_bindings=(), skill_reference_values=(), creature_drop_relations=(),
    )
    artifact = tmp_path / "inputs" / "chunk-build" / "chunks.jsonl"
    artifact.parent.mkdir(parents=True)
    artifact.write_bytes(b"")
    assets = sqlite_builder._LoadedAssets(
        snapshot=snapshot, build_id="p1-test", chunks=(), diagnostics=(), candidates=(),
        link_report=None, source_paths=(artifact,),
    )
    monkeypatch.setattr(SQLiteBuilder, "_load_assets", lambda self: assets)
    return SQLiteBuilder(output_root=tmp_path / "output", rag_build_dir=artifact.parent)


def test_identical_build_reuses_files_even_with_a_pinned_reader(builder: SQLiteBuilder) -> None:
    first = builder.build()
    before = file_identity(first.database_path)
    with ReadOnlyRepository.open_current(builder.output_root) as reader:
        again = builder.build()
        assert reader.build_id == again.build_id == first.build_id
        assert file_identity(again.database_path) == before


@pytest.mark.parametrize(("field", "changed"), [
    ("rag_baseline", {"chunks_sha256": "b" * 64}),
    ("lexical_config", {"sha256": "d" * 64}),
    ("contexts", ("shared", "pvp")),
    ("include_pvp", True),
])
def test_detail_identity_tracks_the_selected_baseline_and_build_options(field: str, changed: object) -> None:
    manifest = SimpleNamespace(model_dump=lambda **_: {})
    detail = SimpleNamespace(manifest=manifest, records=())
    structured = SimpleNamespace(manifest=manifest, entities=(), facts=(), issues=())
    inputs = dict(rag_baseline={"chunks_sha256": "a" * 64}, lexical_config={"sha256": "c" * 64},
                  contexts=("shared",), include_pvp=False)
    original = DetailSQLiteBuilder._detail_build_id("p1", detail, structured, **inputs)
    assert DetailSQLiteBuilder._detail_build_id("p1", detail, structured, **inputs) == original
    inputs[field] = changed
    assert DetailSQLiteBuilder._detail_build_id("p1", detail, structured, **inputs) != original


def test_existing_detail_quality_report_cannot_be_overwritten(tmp_path: Path) -> None:
    for name in ("original", "other"):
        staging = tmp_path / name
        (staging / "reports").mkdir(parents=True)
        (staging / "knowledge.sqlite3").write_bytes(b"same database")
        (staging / "build-manifest.json").write_bytes(b"same manifest")
        (staging / "reports/data-quality.json").write_text(name, encoding="utf-8")
    target = sqlite_builder._publish_immutable_build(tmp_path, tmp_path / "original", "p5-fixture", version=2)
    with pytest.raises(BuildIntegrityError, match="immutable schema-v2"):
        sqlite_builder._publish_immutable_build(tmp_path, tmp_path / "other", "p5-fixture", version=2)
    assert (target / "reports/data-quality.json").read_text(encoding="utf-8") == "original"


@pytest.mark.parametrize("change", ["schema", "lexical", "pvp", "source_artifact"])
def test_output_affecting_inputs_get_separate_immutable_builds(
    tmp_path: Path, builder: SQLiteBuilder, change: str,
) -> None:
    first = builder.build()
    old = first.database_path.read_bytes()
    extra = {}
    if change == "pvp":
        extra["include_pvp"] = True
    elif change == "lexical":
        config = tmp_path / "lexical.toml"
        config.write_bytes(builder.lexical_config_path.read_bytes().replace(b"index_title = true", b"index_title = false"))
        extra["lexical_config_path"] = config
    elif change == "schema":
        schema = tmp_path / "schema.sql"
        schema.write_bytes(builder.schema_sql_path.read_bytes() + b"\nCREATE TABLE extra(value);\n")
        extra["schema_sql_path"] = schema
    else:
        (builder.rag_build_dir / "chunks.jsonl").write_bytes(b"\n")
    second = SQLiteBuilder(output_root=builder.output_root, rag_build_dir=builder.rag_build_dir, **extra).build()
    assert second.build_id != first.build_id
    assert first.database_path.read_bytes() == old
    with ReadOnlyRepository.open_manifest(first.build_manifest_path) as pinned:
        assert pinned.build_id == first.build_id
    with ReadOnlyRepository.open_current(builder.output_root) as current:
        assert current.build_id == second.build_id


def test_same_id_different_content_never_replaces_immutable_files(builder: SQLiteBuilder) -> None:
    first = builder.build()
    first.build_manifest_path.write_bytes(b"existing, different manifest")
    before = first.current_manifest_path.read_bytes()
    with pytest.raises(BuildIntegrityError, match="immutable"):
        builder.build()
    assert first.build_manifest_path.read_bytes() == b"existing, different manifest"
    assert first.current_manifest_path.read_bytes() == before
    assert not list(builder.output_root.glob(".*"))


def test_pointer_failure_leaves_previous_build_and_no_temporary_pointer(
    builder: SQLiteBuilder, monkeypatch: pytest.MonkeyPatch,
) -> None:
    first = builder.build()
    before = first.current_manifest_path.read_bytes()
    builder.include_pvp = True
    replace = sqlite_builder.os.replace

    def interrupt(source, dest):
        if Path(dest) == first.current_manifest_path:
            raise OSError("pointer interrupted")
        return replace(source, dest)

    with monkeypatch.context() as mp:
        mp.setattr(sqlite_builder.os, "replace", interrupt)
        with pytest.raises(OSError, match="pointer interrupted"):
            builder.build()
    assert first.current_manifest_path.read_bytes() == before
    assert not list(builder.output_root.glob(".*"))
    with ReadOnlyRepository.open_current(builder.output_root) as reader:
        assert reader.build_id == first.build_id
    assert builder.build().build_id != first.build_id
