"""Build and mount an optional, independently pinned scaling projection."""
from __future__ import annotations

from collections.abc import Mapping, Sequence
from contextlib import closing
import json
import os
from pathlib import Path
import re
import sqlite3
import threading
from typing import Any

from elden_rag.domain.detail_mechanics import EQUIPMENT_PROJECTION_VERSION
from elden_rag.domain.equipment import NumericPredicate
from elden_rag.domain.weapon_scaling import ScalingTable
from elden_rag.storage.equipment_inheritance import mounted_baseline
from elden_rag.storage.overlay import file_identity, sha256_file
from elden_rag.storage.repository import ReadOnlyRepository, RepositoryVersionError
from elden_rag.storage.scaling_projection import ATTRS, SCHEMA, encode, populate, select_rows
from elden_rag.storage.scaling_rows import read_scaling_table


FORMAT_VERSION = 1
RULES_VERSION = "verified-weapon-scaling-v1"
_Identity = tuple[int, int, int, int]
_STORAGE_ERRORS = (OSError, sqlite3.Error, RepositoryVersionError, ValueError, TypeError, OverflowError, KeyError, IndexError)


class ScalingIndexError(ValueError):
    """A source, index or pin is unsuitable for this release."""


def _digest(value: Any) -> str:
    if not isinstance(value, str) or not re.fullmatch(r"[a-f0-9]{64}", value):
        raise ScalingIndexError("invalid_scaling_digest")
    return value


def _source(
    repository: ReadOnlyRepository, table: ScalingTable | None = None,
) -> tuple[dict[str, Any], tuple[_Identity, ...], ScalingTable]:
    manifest = repository.manifest
    if (repository.public_only or getattr(repository, "is_mod_guide", False)
            or getattr(repository, "_closed", False) or manifest.get("schema_version") != 2
            or repository._ro_conn().execute("PRAGMA query_only").fetchone()[0] != 1):
        raise ScalingIndexError("unverified_scaling_repository")
    identities = [file_identity(repository.database_path)]
    if identities[0] != getattr(repository, "verified_database_identity", None):
        raise ScalingIndexError("scaling_database_changed")
    table = table or read_scaling_table(repository)
    binding = {
        "format_version": FORMAT_VERSION, "rules_version": RULES_VERSION,
        "equipment_schema": EQUIPMENT_PROJECTION_VERSION, "attributes": list(ATTRS),
        "dataset": table.layout.dataset, "game_version": manifest["options"]["detail_game_version"],
        "build_id": repository.build_id, "database_sha256": _digest(manifest.get("database_sha256")),
        "manifest_sha256": _digest(manifest.get("manifest_sha256")),
        "thresholds": {"id": table.layout.source_id, "revision": table.revision,
                       "grades": table.layout.grades, "minima": table.minima},
    }
    if repository._overlay_mode or "overlay_base" in manifest:
        base = mounted_baseline(repository)
        if not base:
            raise ScalingIndexError("unverified_scaling_baseline")
        info = repository._overlay_base_info
        identities.extend(file_identity(info[key]) for key in ("database_path", "baseline_manifest_path"))
        binding["overlay_base"] = {
            "build_id": base["build_id"], "format_version": base["format_version"],
            "release": {key: base["release"][key] for key in ("game", "dataset", "release")},
            "database_sha256": _digest(base["database_sha256"]),
            "baseline_manifest_sha256": _digest(base["baseline_manifest_sha256"]),
        }
    return binding, tuple(identities), table


def _static(path: Path) -> bool:
    return not path.is_symlink() and not any(
        os.path.lexists(str(path) + suffix) for suffix in ("-wal", "-shm", "-journal")
    )


def _create(repository: ReadOnlyRepository, path: Path) -> dict[str, Any]:
    binding, originals, table = _source(repository)
    if not _static(path):
        raise ScalingIndexError("unsafe_scaling_output")
    with path.open("xb") as created:
        file = os.fstat(created.fileno())
    original = file.st_dev, file.st_ino
    complete = False
    try:
        if file_identity(path)[:2] != original:
            raise ScalingIndexError("scaling_output_replaced")
        with closing(sqlite3.connect(path.as_uri() + "?mode=rw", uri=True)) as db, db:
            db.execute("PRAGMA journal_mode=MEMORY")
            db.execute("PRAGMA temp_store=MEMORY")
            db.execute("PRAGMA cache_size=-2048")
            db.execute(f"PRAGMA user_version={FORMAT_VERSION}")
            for sql in SCHEMA:
                db.execute(sql)
            totals = populate(db, repository, table)
            if not totals["verified_configurations"]:
                raise ScalingIndexError("no_verified_scaling_configurations")
            db.execute("INSERT INTO metadata VALUES (?,?)", (encode(binding), encode(totals)))
        identity = file_identity(path)
        digest = sha256_file(path)
        if (identity[:2] != original or not _static(path) or identity != file_identity(path)
                or _source(repository)[:2] != (binding, originals)):
            raise ScalingIndexError("scaling_inputs_changed")
        complete = True
        return {**{k: binding[k] for k in ("format_version", "rules_version", "equipment_schema",
                                         "dataset", "build_id", "game_version")},
                "sha256": digest, "bytes": identity[2], **totals}
    finally:
        if not complete and path.is_file() and not path.is_symlink() and file_identity(path)[:2] == original:
            path.unlink()


def build_scaling_index(repository: ReadOnlyRepository, output: Path) -> dict[str, Any]:
    """Create exactly one new file. The caller owns the destination directory."""
    try:
        return _create(repository, output.absolute())
    except ScalingIndexError:
        raise
    except _STORAGE_ERRORS as exc:
        raise ScalingIndexError("scaling_index_build_failed") from exc


def _validate(db: sqlite3.Connection, binding: dict[str, Any]) -> None:
    if db.execute("PRAGMA user_version").fetchone()[0] != FORMAT_VERSION:
        raise ScalingIndexError("unsupported_scaling_format")
    schema = {row[0] for row in db.execute("SELECT sql FROM sqlite_schema WHERE sql IS NOT NULL")}
    if schema != set(SCHEMA):
        raise ScalingIndexError("unexpected_scaling_schema")
    metadata = db.execute("SELECT binding,summary FROM metadata LIMIT 2").fetchall()
    if len(metadata) != 1 or metadata[0][0] != encode(binding):
        raise ScalingIndexError("scaling_source_mismatch")
    summary = json.loads(metadata[0][1])
    if (not isinstance(summary, dict) or summary.keys() !=
            {"owners", "configurations", "verified_configurations", "max_configurations"}
            or any(type(value) is not int or value < 0 for value in summary.values())
            or not summary["verified_configurations"] or summary["configurations"] < summary["verified_configurations"]
            or db.execute("SELECT count(*) FROM owners").fetchone()[0] != summary["owners"]
            or db.execute("SELECT count(*),sum(c.highest) FROM configs c JOIN owners o ON o.id=c.owner "
                          "JOIN measurements m ON m.id=c.measurement WHERE c.highest IN (0,1) "
                          "AND c.level>=0 AND c.context IN ('shared','pve','pvp')").fetchone()
            != (summary["verified_configurations"], summary["max_configurations"])):
        raise ScalingIndexError("incomplete_scaling_index")


class ScalingIndex:
    """One bounded, read-only connection. A query and close never overlap."""

    def __init__(
        self, db: sqlite3.Connection, repository: ReadOnlyRepository, path: Path,
        identity: _Identity, binding: dict[str, Any], sources: tuple[_Identity, ...],
    ) -> None:
        self._lock = threading.Lock()
        self._db: sqlite3.Connection | None = db
        self._repository_db = repository._connection
        self._path = path
        self._identity = identity
        self._binding = binding
        self._sources = sources

    def close(self) -> None:
        with self._lock:
            if self._db is not None:
                self._db.close()
                self._db = None

    def matching(
        self, repository: ReadOnlyRepository, *, table: ScalingTable | None, eligible: frozenset[str],
        contexts: frozenset[str], terms: Mapping[str, str], ordinary: Mapping[str, str | int],
        maximum: bool, branches: Sequence[Sequence[NumericPredicate]], manual: Sequence[NumericPredicate],
        include_configurations: bool,
    ) -> dict[str, tuple[dict[str, Any], ...]] | None:
        """Never leak partial output from an unusable optional index."""
        try:
            if repository._connection is not self._repository_db:
                return None
            binding, sources, table = _source(repository, table)
            if self._binding != binding or self._sources != sources:
                return None
            with self._lock:
                if not self._db or not _static(self._path) or file_identity(self._path) != self._identity:
                    return None
                result = select_rows(self._db, table, repository, eligible=eligible, contexts=contexts, terms=terms,
                                     ordinary=ordinary, maximum=maximum, branches=branches, manual=manual,
                                     include_configurations=include_configurations)
                return result if file_identity(self._path) == self._identity else None
        except _STORAGE_ERRORS:
            return None


def open_scaling_index(repository: ReadOnlyRepository, path: Path, sha256: str) -> ScalingIndex:
    """Require an external file pin, verified release identity and matching grade table."""
    db = None
    try:
        binding, sources, _ = _source(repository)
        path = path.absolute()
        pin = _digest(sha256)
        if not _static(path) or not path.is_file():
            raise ScalingIndexError("unsafe_scaling_index")
        identity = file_identity(path)
        if sha256_file(path) != pin or identity != file_identity(path):
            raise ScalingIndexError("scaling_index_pin_mismatch")
        db = sqlite3.connect(path.as_uri() + "?mode=ro&immutable=1", uri=True, check_same_thread=False)
        db.execute("PRAGMA query_only=ON")
        db.execute("PRAGMA trusted_schema=OFF")
        db.execute("PRAGMA cache_size=-1024")
        db.execute("PRAGMA temp_store=MEMORY")
        _validate(db, binding)
        if identity != file_identity(path) or not _static(path):
            raise ScalingIndexError("scaling_index_changed")
        index = ScalingIndex(db, repository, path, identity, binding, sources)
        db = None
        return index
    except ScalingIndexError:
        raise
    except _STORAGE_ERRORS as exc:
        raise ScalingIndexError("scaling_index_open_failed") from exc
    finally:
        if db is not None:
            db.close()
