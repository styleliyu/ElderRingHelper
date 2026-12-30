"""Offline fail-closed audit of preserved synthetic public test assets."""

from __future__ import annotations

from dataclasses import dataclass
import json
import re
from pathlib import Path
import sqlite3
import subprocess
from typing import Any


RELEASE_AUDIT_VERSION = "p3-release-audit-v1"
_REQUIRED_FILES = (
    "tests/fixtures/synthetic_release/catalog.json",
    "tests/fixtures/synthetic_release/release-manifest.json",
    "tests/fixtures/synthetic_release/public-demo.sqlite3",
)
_TEXT_SUFFIXES = {".css", ".html", ".js", ".json", ".py", ".toml", ".txt"}
_SENSITIVE_PATTERNS = (
    re.compile(r"(?i)\b(?:api[_-]?key|authorization|bearer)\s*[:=]"),
    re.compile(r"(?i)\bpassword\s*[:=]"),
    re.compile(r"(?i)\bsecret\s*[:=]"),
    re.compile(r"(?i)\btoken\s*[:=]\s*[A-Za-z0-9_-]{16,}"),
    re.compile(r"(?i)(?<![A-Za-z0-9])(?:[A-Z]:[\\/]|\\\\|/(?:Users|home|mnt|private|var|tmp)/)"),
    re.compile(r"(?i)(?:ELDEN_RAG_DATA_ROOT|data[\\/]p0|regulation\.bin|\.msgbnd(?:\.dcx)?)"),
)
_OPTIONAL_DETAIL_TABLES = ("detail_records", "recipes", "recipe_ingredients")


@dataclass(frozen=True, slots=True)
class ReleaseAuditReport:
    """JSON-safe result of one public release audit."""

    status: str
    audit_version: str
    checked_files: int
    database_counts: dict[str, int]
    violations: tuple[dict[str, str], ...]

    @property
    def ok(self) -> bool:
        return self.status == "passed"

    def as_dict(self) -> dict[str, Any]:
        return {
            "status": self.status,
            "audit_version": self.audit_version,
            "checked_files": self.checked_files,
            "database_counts": dict(self.database_counts),
            "violations": [dict(item) for item in self.violations],
        }


def _relative(root: Path, path: Path) -> str:
    try:
        return path.resolve().relative_to(root.resolve()).as_posix()
    except ValueError:
        return path.name


def _violation(violations: list[dict[str, str]], code: str, path: str, detail: str) -> None:
    violations.append({"code": code, "path": path, "detail": detail[:240]})


def _read_json(path: Path, violations: list[dict[str, str]], root: Path) -> dict[str, Any] | None:
    try:
        value = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, UnicodeError, json.JSONDecodeError) as exc:
        _violation(violations, "invalid_json", _relative(root, path), str(exc))
        return None
    if not isinstance(value, dict):
        _violation(violations, "json_not_object", _relative(root, path), "expected an object")
        return None
    return value


def _tracked_paths(root: Path) -> tuple[str, ...]:
    try:
        result = subprocess.run(
            ["git", "-C", str(root), "ls-files", "-z"],
            check=True,
            capture_output=True,
            text=False,
        )
    except (OSError, subprocess.CalledProcessError):
        return ()
    return tuple(item.decode("utf-8") for item in result.stdout.split(b"\0") if item)


def _audit_tracked_boundary(root: Path, violations: list[dict[str, str]]) -> None:
    forbidden_prefixes = ("data/", "artifacts/", "logs/")
    for path in _tracked_paths(root):
        normalized = path.replace("\\", "/")
        name = normalized.rsplit("/", 1)[-1]
        if normalized.startswith(forbidden_prefixes) or name == ".env" or name.endswith(".local.toml"):
            _violation(violations, "tracked_private_asset", normalized, "private/generated asset is tracked")


def _audit_text_files(root: Path, paths: list[Path], violations: list[dict[str, str]]) -> int:
    checked = 0
    for path in paths:
        if not path.is_file() or path.suffix.casefold() not in _TEXT_SUFFIXES:
            continue
        try:
            text = path.read_text(encoding="utf-8")
        except (OSError, UnicodeError) as exc:
            _violation(violations, "unreadable_release_file", _relative(root, path), str(exc))
            continue
        checked += 1
        for pattern in _SENSITIVE_PATTERNS:
            if pattern.search(text):
                _violation(
                    violations,
                    "sensitive_text",
                    _relative(root, path),
                    f"matched release boundary pattern: {pattern.pattern}",
                )
    return checked


def _audit_database_boundary(
    connection: sqlite3.Connection,
    *,
    root: Path,
    database_path: Path,
    violations: list[dict[str, str]],
) -> None:
    tables = {
        str(row[0])
        for row in connection.execute("SELECT name FROM sqlite_master WHERE type = 'table'")
    }
    for table in _OPTIONAL_DETAIL_TABLES:
        if table not in tables:
            continue
        columns = {
            str(row[1]) for row in connection.execute(f'PRAGMA table_info("{table}")')
        }
        if "visibility" not in columns:
            _violation(
                violations,
                "invalid_detail_table",
                _relative(root, database_path),
                f"{table} has no visibility boundary",
            )
            continue
        restricted = connection.execute(
            f'SELECT COUNT(*) FROM "{table}" WHERE visibility <> \'public_only\''
        ).fetchone()[0]
        if restricted:
            _violation(
                violations,
                "restricted_detail_rows",
                _relative(root, database_path),
                f"{table} contains {restricted} non-public rows",
            )

    if "acquisitions" in tables:
        acquisition_columns = {
            str(row[1])
            for row in connection.execute('PRAGMA table_info("acquisitions")')
        }
        if "local_param_row_id" in acquisition_columns:
            local_record_ids = connection.execute(
                "SELECT COUNT(*) FROM acquisitions "
                "WHERE local_param_row_id IS NOT NULL "
                "AND trim(local_param_row_id) <> '' "
                "AND local_param_row_id NOT LIKE 'demo-%'"
            ).fetchone()[0]
            if local_record_ids:
                _violation(
                    violations,
                    "local_record_ids",
                    _relative(root, database_path),
                    f"acquisitions contains {local_record_ids} local Param record IDs",
                )

    scanned_tables = tuple(table for table in ("sources", *_OPTIONAL_DETAIL_TABLES) if table in tables)
    for table in scanned_tables:
        text_columns = [
            str(row[1])
            for row in connection.execute(f'PRAGMA table_info("{table}")')
            if "TEXT" in str(row[2]).upper()
        ]
        if not text_columns:
            continue
        projection = ", ".join(f'"{column}"' for column in text_columns)
        for row in connection.execute(f'SELECT {projection} FROM "{table}"'):
            wire = "\n".join(str(value) for value in row if value is not None)
            if any(pattern.search(wire) for pattern in _SENSITIVE_PATTERNS):
                _violation(
                    violations,
                    "sensitive_database_text",
                    _relative(root, database_path),
                    f"sensitive local marker found in {table}",
                )
                break


def _audit_database(root: Path, manifest: dict[str, Any], violations: list[dict[str, str]]) -> dict[str, int]:
    counts: dict[str, int] = {}
    database_value = manifest.get("database_path")
    manifest_path = root / "tests" / "fixtures" / "synthetic_release" / "release-manifest.json"
    if not isinstance(database_value, str) or not database_value or Path(database_value).is_absolute() or ".." in Path(database_value).parts:
        _violation(violations, "invalid_database_path", _relative(root, manifest_path), "database_path must be repository-relative")
        return counts
    database_path = (manifest_path.parent / database_value).resolve()
    if not database_path.is_relative_to(manifest_path.parent) or not database_path.is_file():
        _violation(violations, "missing_database", _relative(root, database_path), "public database is missing or escapes release directory")
        return counts
    try:
        from elden_rag.storage import ReadOnlyRepository

        repository = ReadOnlyRepository.open_manifest(manifest_path, public_only=True)
    except Exception as exc:
        _violation(violations, "invalid_database", _relative(root, database_path), "public database failed read-only validation")
        return counts
    try:
        counts = repository.counts()
        if repository.manifest.get("active_build_id") != manifest.get("active_build_id"):
            _violation(violations, "manifest_build_mismatch", _relative(root, manifest_path), "release and database build IDs differ")
        for chunk in repository.iter_chunks():
            if not bool(chunk.get("publicly_releasable")):
                _violation(violations, "restricted_chunk", _relative(root, database_path), str(chunk.get("chunk_id")))
            text = str(chunk.get("text") or "")
            if len(text) > 240:
                _violation(violations, "long_public_excerpt", _relative(root, database_path), str(chunk.get("chunk_id")))
            for source in chunk.get("sources") or []:
                if isinstance(source, dict) and (source.get("path") or "").__class__ is str:
                    source_path = str(source.get("path") or "")
                    if Path(source_path).is_absolute() or ".." in Path(source_path).parts:
                        _violation(violations, "absolute_source_path", _relative(root, database_path), source_path)
        connection = sqlite3.connect(database_path.resolve().as_uri() + "?mode=ro", uri=True)
        try:
            restricted = connection.execute(
                "SELECT COUNT(*) FROM chunks WHERE publicly_releasable = 0"
            ).fetchone()[0]
            if restricted:
                _violation(violations, "restricted_database_rows", _relative(root, database_path), str(restricted))
            _audit_database_boundary(
                connection,
                root=root,
                database_path=database_path,
                violations=violations,
            )
        finally:
            connection.close()
    finally:
        repository.close()
    expected_hash = manifest.get("database_sha256")
    if isinstance(expected_hash, str):
        import hashlib

        if hashlib.sha256(database_path.read_bytes()).hexdigest() != expected_hash:
            _violation(violations, "database_hash_mismatch", _relative(root, database_path), "database_sha256 does not match")
    return counts


def audit_release(project_root: str | Path = Path.cwd()) -> ReleaseAuditReport:
    """Offline audit of synthetic public fixtures, never a runtime product gate."""

    root = Path(project_root).resolve()
    violations: list[dict[str, str]] = []
    required_paths = [root / relative for relative in _REQUIRED_FILES]
    for path, relative in zip(required_paths, _REQUIRED_FILES):
        if not path.is_file():
            _violation(violations, "missing_required_file", relative, "required synthetic fixture is missing")

    manifest_path = root / "tests" / "fixtures" / "synthetic_release" / "release-manifest.json"
    catalog_path = root / "tests" / "fixtures" / "synthetic_release" / "catalog.json"
    manifest = _read_json(manifest_path, violations, root) if manifest_path.is_file() else None
    catalog = _read_json(catalog_path, violations, root) if catalog_path.is_file() else None
    if manifest is not None:
        if manifest.get("schema_version") != 1 or manifest.get("profile") != "public-demo" or manifest.get("public_only") is not True:
            _violation(violations, "invalid_release_manifest", _relative(root, manifest_path), "manifest must declare a public-only release")
        _audit_database(root, manifest, violations)
    if catalog is not None:
        if catalog.get("schema_version") != 1:
            _violation(violations, "invalid_catalog", _relative(root, catalog_path), "catalog schema_version must equal 1")
        chunks = catalog.get("chunks")
        if not isinstance(chunks, list):
            _violation(violations, "invalid_catalog", _relative(root, catalog_path), "catalog chunks must be an array")
        else:
            for chunk in chunks:
                if not isinstance(chunk, dict) or len(str(chunk.get("text") or "")) > 240:
                    _violation(violations, "long_public_excerpt", _relative(root, catalog_path), str(chunk.get("chunk_id", "unknown")) if isinstance(chunk, dict) else "unknown")
    _audit_tracked_boundary(root, violations)
    fixture_files = [path for path in (root / "tests/fixtures/synthetic_release").rglob("*") if path.is_file()]
    checked = _audit_text_files(root, fixture_files, violations)
    return ReleaseAuditReport(
        status="passed" if not violations else "failed",
        audit_version=RELEASE_AUDIT_VERSION,
        checked_files=checked,
        database_counts=_audit_database_counts(root),
        violations=tuple(violations),
    )


def _audit_database_counts(root: Path) -> dict[str, int]:
    manifest_path = root / "tests" / "fixtures" / "synthetic_release" / "release-manifest.json"
    if not manifest_path.is_file():
        return {}
    try:
        from elden_rag.storage import ReadOnlyRepository

        repository = ReadOnlyRepository.open_manifest(manifest_path, public_only=True)
    except Exception:
        return {}
    try:
        return repository.counts()
    finally:
        repository.close()


__all__ = ["RELEASE_AUDIT_VERSION", "ReleaseAuditReport", "audit_release"]
