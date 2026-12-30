"""Schema-v2 migration gate for deterministic builds and release isolation."""

from __future__ import annotations

from dataclasses import dataclass
import hashlib
import json
from pathlib import Path
import sqlite3
from typing import Any

from elden_rag.evaluation.release_audit import audit_release
from elden_rag.storage.detail_builder import (
    DetailDataQualityReport,
    DetailSQLiteBuildManifest,
)
from elden_rag.storage.detail_repository import DetailReadOnlyRepository


DETAIL_MIGRATION_AUDIT_VERSION = "p5-detail-migration-audit-v1"


@dataclass(frozen=True, slots=True)
class DetailMigrationAuditReport:
    """JSON-safe result of one schema-v2 migration audit."""

    status: str
    audit_version: str
    build_id: str | None
    checks: tuple[str, ...]
    counts: dict[str, int]
    table_hashes: dict[str, str]
    rag_baseline: dict[str, Any]
    public_release_status: str
    violations: tuple[dict[str, str], ...]

    @property
    def ok(self) -> bool:
        return self.status == "passed"

    def as_dict(self) -> dict[str, Any]:
        return {
            "status": self.status,
            "audit_version": self.audit_version,
            "build_id": self.build_id,
            "checks": list(self.checks),
            "counts": dict(self.counts),
            "table_hashes": dict(self.table_hashes),
            "rag_baseline": dict(self.rag_baseline),
            "public_release_status": self.public_release_status,
            "violations": [dict(item) for item in self.violations],
        }


def _sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for block in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def _canonical(value: Any) -> str:
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"))


def _violation(
    violations: list[dict[str, str]], code: str, detail: str
) -> None:
    violations.append({"code": code, "detail": detail[:240]})


def _read_object(path: Path) -> dict[str, Any]:
    value = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(value, dict):
        raise ValueError("expected a JSON object")
    return value


def _database_table_hashes(
    database_path: Path, table_names: tuple[str, ...]
) -> dict[str, str]:
    connection = sqlite3.connect(database_path.resolve().as_uri() + "?mode=ro", uri=True)
    try:
        hashes: dict[str, str] = {}
        for table in table_names:
            if not table.replace("_", "").isalnum():
                raise ValueError("unsafe table name in manifest")
            rows = [tuple(row) for row in connection.execute(f'SELECT * FROM "{table}"')]
            rows.sort(key=lambda row: tuple("" if value is None else str(value) for value in row))
            hashes[table] = hashlib.sha256(_canonical(rows).encode("utf-8")).hexdigest()
        return hashes
    finally:
        connection.close()


def audit_detail_migration(
    output_root: str | Path,
    *,
    project_root: str | Path = Path.cwd(),
    build_id: str | None = None,
) -> DetailMigrationAuditReport:
    """Audit one immutable v2 build, its RAG binding and public boundary."""

    root = Path(output_root).resolve()
    project = Path(project_root).resolve()
    violations: list[dict[str, str]] = []
    checks: list[str] = []
    counts: dict[str, int] = {}
    table_hashes: dict[str, str] = {}
    rag_baseline: dict[str, Any] = {}
    selected_build_id = build_id
    manifest: DetailSQLiteBuildManifest | None = None

    try:
        if selected_build_id is None:
            current = _read_object(root / "current-manifest.json")
            if current.get("schema_version") != 2:
                raise ValueError("current manifest is not schema version 2")
            selected_build_id = str(current["active_build_id"])
        manifest_path = root / selected_build_id / "build-manifest.json"
        manifest = DetailSQLiteBuildManifest.model_validate_json(
            manifest_path.read_text(encoding="utf-8")
        )
        if manifest.build_id != selected_build_id:
            raise ValueError("selected build ID does not match manifest")
        checks.append("schema_version_and_manifest")

        quality_path = (root / manifest.quality_report_path).resolve()
        if not quality_path.is_relative_to(root):
            raise ValueError("quality report escapes output root")
        if _sha256(quality_path) != manifest.quality_report_sha256:
            raise ValueError("quality report hash mismatch")
        quality = DetailDataQualityReport.model_validate_json(
            quality_path.read_text(encoding="utf-8")
        )
        if quality.build_id != manifest.build_id or quality.status != "passed":
            raise ValueError("quality report is not bound to the selected build")
        checks.append("quality_report")

        with DetailReadOnlyRepository.open_manifest(manifest_path) as repository:
            counts = repository.counts()
            database_path = repository.database_path
            integrity = repository._connection.execute("PRAGMA integrity_check").fetchone()[0]
            foreign = repository._connection.execute("PRAGMA foreign_key_check").fetchall()
            if integrity != "ok" or foreign:
                raise ValueError("SQLite integrity or foreign-key check failed")
        checks.append("sqlite_integrity_and_foreign_keys")

        for table, expected in manifest.counts.items():
            if table in counts and counts[table] != expected:
                raise ValueError(f"table count mismatch: {table}")
        table_hashes = _database_table_hashes(
            database_path, tuple(sorted(manifest.table_hashes))
        )
        if table_hashes != manifest.table_hashes or table_hashes != quality.table_hashes:
            raise ValueError("database table hashes do not match migration manifests")
        checks.append("table_counts_and_record_hashes")

        rag_baseline = dict(manifest.rag_baseline)
        rag_build_id = str(rag_baseline.get("build_id") or "")
        rag_manifest_path = project / "artifacts" / "rag" / rag_build_id / "build-manifest.json"
        if _sha256(rag_manifest_path) != rag_baseline.get("build_manifest_sha256"):
            raise ValueError("RAG build manifest changed after detail migration")
        if _sha256(project / "data" / "normalized" / "documents.jsonl") != rag_baseline.get(
            "documents_sha256"
        ):
            raise ValueError("RAG documents changed after detail migration")
        if _sha256(project / "artifacts" / "rag" / rag_build_id / "chunks.jsonl") != rag_baseline.get(
            "chunks_sha256"
        ):
            raise ValueError("RAG chunks changed after detail migration")
        checks.append("rag_projection_unchanged")
    except (OSError, UnicodeError, json.JSONDecodeError, KeyError, ValueError) as exc:
        _violation(violations, "detail_build_invalid", str(exc))
    except Exception as exc:
        _violation(violations, "detail_build_unavailable", type(exc).__name__)

    release = audit_release(project)
    if release.ok:
        checks.append("public_release_boundary")
    else:
        _violation(violations, "public_release_failed", "synthetic public fixture audit failed")

    return DetailMigrationAuditReport(
        status="passed" if not violations else "failed",
        audit_version=DETAIL_MIGRATION_AUDIT_VERSION,
        build_id=selected_build_id,
        checks=tuple(checks),
        counts=counts,
        table_hashes=table_hashes,
        rag_baseline=rag_baseline,
        public_release_status=release.status,
        violations=tuple(violations),
    )


__all__ = [
    "DETAIL_MIGRATION_AUDIT_VERSION",
    "DetailMigrationAuditReport",
    "audit_detail_migration",
]
