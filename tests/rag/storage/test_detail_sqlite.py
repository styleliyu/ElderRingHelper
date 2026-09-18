from __future__ import annotations

import json
import sqlite3
from pathlib import Path

import pytest

from elden_rag.evaluation.detail_migration import audit_detail_migration
from elden_rag.storage import (
    BuildIntegrityError,
    CraftingSQLiteBuilder,
    DetailDataQualityReport,
    DetailReadOnlyRepository,
    DetailSQLiteBuilder,
    ReadOnlyRepository,
    RepositoryVersionError,
    activate_detail_build,
)


REPO_ROOT = Path(__file__).resolve().parents[3]
P0_ROOT = REPO_ROOT / "data" / "p0"
DOCUMENTS = REPO_ROOT / "data" / "normalized" / "documents.jsonl"
P0_SCHEMA = REPO_ROOT / "schemas" / "p0.schema.json"
RAG_BUILD = REPO_ROOT / "artifacts" / "rag" / "p1-4529453fc01e697b"
RAG_MANIFEST = RAG_BUILD / "build-manifest.json"


def _builder(output_root: Path) -> DetailSQLiteBuilder:
    return DetailSQLiteBuilder(
        p0_root=P0_ROOT,
        documents_path=DOCUMENTS,
        schema_path=P0_SCHEMA,
        rag_build_dir=RAG_BUILD,
        output_root=output_root,
    )


def _crafting_builder(
    output_root: Path, *, contexts: tuple[str, ...] = ("shared",)
) -> CraftingSQLiteBuilder:
    return CraftingSQLiteBuilder(
        p0_root=P0_ROOT,
        documents_path=DOCUMENTS,
        schema_path=P0_SCHEMA,
        rag_build_dir=RAG_BUILD,
        output_root=output_root,
        contexts=contexts,
    )


def _detail_hashes(result: object) -> dict[str, str]:
    database_path = result.database_path  # type: ignore[attr-defined]
    connection = sqlite3.connect(database_path)
    try:
        return dict(
            connection.execute(
                "SELECT detail_record_id, record_hash FROM detail_records ORDER BY detail_record_id"
            ).fetchall()
        )
    finally:
        connection.close()


def test_schema_v2_build_is_reproducible_read_only_and_rejects_v1(tmp_path: Path) -> None:
    rag_before = RAG_MANIFEST.read_bytes()
    first = _builder(tmp_path).build()
    first_manifest = first.manifest.model_dump(mode="json")
    first_hashes = _detail_hashes(first)

    second = _builder(tmp_path).build()
    second_manifest = second.manifest.model_dump(mode="json")
    assert first.build_id == second.build_id
    assert first_manifest == second_manifest
    assert first_hashes == _detail_hashes(second)
    assert RAG_MANIFEST.read_bytes() == rag_before
    assert second.manifest.schema_version == 2
    assert second.manifest.counts["detail_records"] == 1587
    assert second.manifest.counts["entities"] == 4514
    assert second.manifest.counts["chunks"] == 13988

    with DetailReadOnlyRepository.open_current(tmp_path) as repository:
        record = repository.get_detail_record(
            "er:weapon:9060000", game_version="1.17.1", context="shared"
        )
        assert record is not None
        assert record["detail_kind"] == "weapon"
        assert record["base"]["attack"]["physical"] == 73.0
        assert record["computed"]["inputs"]["player_attributes"] is None
        assert record["computed"]["formula_version"] == "p5-t2-base-projection-v1"
        assert all("path" not in source for source in record["source_refs"])
        assert repository.counts()["detail_records"] == 1587
        assert repository._connection.execute("PRAGMA query_only").fetchone()[0] == 1
        with pytest.raises(sqlite3.OperationalError):
            repository._connection.execute("DELETE FROM detail_records")

    with DetailReadOnlyRepository.open_current(tmp_path, public_only=True) as repository:
        assert repository.counts()["detail_records"] == 0
        assert repository.get_detail_record("er:weapon:9060000") is None

    with pytest.raises(RepositoryVersionError):
        ReadOnlyRepository.open_current(tmp_path)
    with pytest.raises(RepositoryVersionError):
        DetailReadOnlyRepository.open_current(RAG_BUILD.parent)

    connection = sqlite3.connect(second.database_path)
    try:
        assert connection.execute("PRAGMA integrity_check").fetchone()[0] == "ok"
        assert not connection.execute("PRAGMA foreign_key_check").fetchall()
        table_names = {
            row[0]
            for row in connection.execute(
                "SELECT name FROM sqlite_master WHERE type IN ('table', 'virtual table')"
            )
        }
        assert {"detail_records", "chunks_fts"} <= table_names
    finally:
        connection.close()


def test_schema_v2_current_manifest_points_to_the_published_build(tmp_path: Path) -> None:
    result = _builder(tmp_path).build()
    current = json.loads(result.current_manifest_path.read_text(encoding="utf-8"))

    assert current["schema_version"] == 2
    assert current["active_build_id"] == result.build_id
    assert current["database_path"] == f"{result.build_id}/knowledge.sqlite3"
    assert current["manifest_sha256"] == result.manifest.manifest_sha256


@pytest.fixture(scope="module")
def migration_build(tmp_path_factory: pytest.TempPathFactory):
    output_root = tmp_path_factory.mktemp("p5-migration") / "detail-v2"
    result = _crafting_builder(output_root).build()
    return output_root, result


def test_schema_v2_quality_report_and_migration_audit_cover_frozen_counts(
    migration_build: tuple[Path, object],
) -> None:
    output_root, result = migration_build
    quality = DetailDataQualityReport.model_validate_json(
        result.quality_report_path.read_text(encoding="utf-8")  # type: ignore[attr-defined]
    )

    assert quality.status == "passed"
    assert quality.crafting == {
        "enabled": True,
        "recipes": 187,
        "recipe_edges": 458,
        "supplemental_ammo": 39,
        "ammo_detail_records": 39,
        "unmapped_unlocks": 181,
    }
    assert quality.relations["total"] == 22
    assert quality.structured_data["raw_rows"] == 3697
    assert quality.structured_data["canonical_entities"] == 1069
    assert quality.structured_data["canonical_facts"] == 998
    assert quality.structured_data["buddy_stone_links"] == 0
    assert quality.structured_data["issue_missing_name"] == 19
    assert quality.counts["entities"] == 4553
    assert quality.counts["detail_records"] == 1626
    assert quality.table_hashes == result.manifest.table_hashes  # type: ignore[attr-defined]
    assert quality.rag_baseline["chunk_count"] == 13988
    assert quality.rag_baseline["document_count"] == 19618

    audit = audit_detail_migration(output_root, project_root=REPO_ROOT)
    assert audit.ok, audit.violations
    assert audit.build_id == result.build_id  # type: ignore[attr-defined]
    assert "table_counts_and_record_hashes" in audit.checks
    assert "rag_projection_unchanged" in audit.checks
    assert audit.public_release_status == "passed"


def test_schema_v2_exposes_canonical_structured_facts_without_raw_rows(
    migration_build: tuple[Path, object],
) -> None:
    output_root, _ = migration_build
    with DetailReadOnlyRepository.open_current(output_root) as repository:
        grace = repository.get_structured_entity("er:grace:61413500")
        assert grace is not None
        assert grace["name_en"] == "[Limgrave] Church of Dragon Communion"
        assert grace["payload"]["is_warp_destination"] is True
        assert "raw" not in grace["payload"]

        summons = repository.structured_facts_for_entity(
            "er:goods:203000", direction="outgoing"
        )
        assert {item["target_entity_key"] for item in summons} == {
            "er:buddy:20300000",
            "er:buddy:20300001",
        }
        assert repository.counts()["structured_entities"] == 1069
        assert repository.counts()["structured_facts"] == 998
        assert repository.counts()["structured_issues"] == 19

    with DetailReadOnlyRepository.open_current(
        output_root, public_only=True
    ) as repository:
        assert repository.get_structured_entity("er:grace:61413500") is None
        assert repository.structured_facts_for_entity("er:goods:203000") == ()


def test_schema_v2_rebuild_hashes_match_and_running_repository_stays_pinned(
    migration_build: tuple[Path, object], tmp_path: Path
) -> None:
    output_root, first = migration_build
    rag_before = RAG_MANIFEST.read_bytes()
    rebuilt = _crafting_builder(tmp_path / "second-detail-v2").build()

    assert rebuilt.manifest.model_dump(mode="json") == first.manifest.model_dump(  # type: ignore[attr-defined]
        mode="json"
    )
    assert rebuilt.database_path.read_bytes() == first.database_path.read_bytes()  # type: ignore[attr-defined]
    assert rebuilt.quality_report_path.read_bytes() == first.quality_report_path.read_bytes()  # type: ignore[attr-defined]
    assert RAG_MANIFEST.read_bytes() == rag_before

    with DetailReadOnlyRepository.open_manifest(first.build_manifest_path) as pinned:  # type: ignore[attr-defined]
        alternate = _crafting_builder(
            output_root, contexts=("shared", "pve")
        ).build()
        assert alternate.build_id != first.build_id  # type: ignore[attr-defined]
        assert pinned.build_id == first.build_id  # type: ignore[attr-defined]
        assert pinned.get_detail_record("er:weapon:9060000", context="shared") is not None
        assert pinned.get_detail_record("er:weapon:9060000", context="pve") is None

    current = json.loads(
        activate_detail_build(output_root, first.build_id).read_text(encoding="utf-8")  # type: ignore[attr-defined]
    )
    assert current["active_build_id"] == first.build_id  # type: ignore[attr-defined]
    with DetailReadOnlyRepository.open_current(output_root) as rolled_back:
        assert rolled_back.build_id == first.build_id  # type: ignore[attr-defined]


def test_schema_v2_activation_rejects_tampered_quality_report(
    migration_build: tuple[Path, object], tmp_path: Path
) -> None:
    _, result = migration_build
    copied_root = tmp_path / "detail-v2"
    copied_build = copied_root / result.build_id  # type: ignore[attr-defined]
    copied_build.parent.mkdir(parents=True)
    import shutil

    shutil.copytree(result.build_manifest_path.parent, copied_build)  # type: ignore[attr-defined]
    quality_path = copied_build / "reports" / "data-quality.json"
    quality_path.write_text("{}\n", encoding="utf-8")

    with pytest.raises(BuildIntegrityError, match="quality report hash"):
        activate_detail_build(copied_root, result.build_id)  # type: ignore[attr-defined]


def test_schema_v2_failed_quality_gate_does_not_switch_current(
    migration_build: tuple[Path, object], monkeypatch: pytest.MonkeyPatch
) -> None:
    output_root, result = migration_build
    activate_detail_build(output_root, result.build_id)  # type: ignore[attr-defined]
    current_path = output_root / "current-manifest.json"
    before = current_path.read_bytes()
    builder = _crafting_builder(output_root)

    def fail_quality_gate(**_: object) -> None:
        raise BuildIntegrityError("injected quality gate failure")

    monkeypatch.setattr(builder, "_quality_report", fail_quality_gate)
    with pytest.raises(BuildIntegrityError, match="injected quality gate failure"):
        builder.build()

    assert current_path.read_bytes() == before
