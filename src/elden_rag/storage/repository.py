"""Read-only access to one validated SQLite build."""

from __future__ import annotations

import hashlib
import json
import sqlite3
import threading
import unicodedata
from collections.abc import Iterable, Mapping, Sequence
from concurrent.futures import ThreadPoolExecutor
from contextlib import ExitStack, closing
from copy import deepcopy
from functools import cached_property
from pathlib import Path
from typing import TYPE_CHECKING, Any, Iterator

from elden_rag.domain.alias_keys import alias_lookup_key, name_lookup_key
from elden_rag.domain.vector import VectorQueryStore
from elden_rag.storage.guide_links import guide_dataset_id, guide_evidence_languages
from elden_rag.storage.local_repairs import active_repairs
from elden_rag.storage.relation_reads import (
    RemembranceOffers,
    build_remembrance_reward_index,
    chunks_for_entity_fast,
    creatures_for_drop_fast,
    drops_for_creature_fast,
    entities_for_chunk_fast,
    entities_for_chunks_fast,
    remembrance_offers,
    same_named_entity_ids_fast,
    skills_for_weapon_fast,
    weapons_for_skill_fast,
)

if TYPE_CHECKING:
    from elden_rag.storage.acquisition_repairs import AcquisitionRepairs


class RepositoryVersionError(RuntimeError):
    """Raised when a database and its selected manifest do not agree."""


def active_manifest(manifest: Mapping[str, Any], build: str | None) -> bool:
    """Explicit withdrawals apply to both layers. Older editions omit these flags."""
    if manifest.get("active_build_id", build) != build or manifest.get("build_id", build) != build:
        return False
    for scope in (manifest, manifest.get("options"), manifest.get("rag_baseline"), manifest.get("overlay_base")):
        if scope is not None and (
            not isinstance(scope, Mapping) or scope.get("withdrawn", False) is not False
            or scope.get("revoked", False) is not False
        ):
            return False
    return True


def _read_json(path: Path) -> dict[str, Any]:
    try:
        value = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, UnicodeError, json.JSONDecodeError) as exc:
        raise RepositoryVersionError(f"invalid manifest {path}: {exc}") from exc
    if not isinstance(value, dict):
        raise RepositoryVersionError(f"manifest must be an object: {path}")
    return value


def _hash_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for block in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


_IDENTITY_MEMBER_LIMIT = 8192
_IDENTITY_TEXT_LIMIT = 1024 * 1024
_OVERLAY_NAME_ROW_LIMIT = 16384
_OVERLAY_NAME_TEXT_LIMIT = 1024 * 1024
_NameLabel = tuple[str, str, str | None]


def _load_overlay_names(
    db: sqlite3.Connection, build_id: str,
) -> dict[str, tuple[_NameLabel, ...]]:
    """Index both effective spellings without losing spaces, ties or missing translations."""
    by_name: dict[str, list[_NameLabel]] = {}
    size = 0
    seen: set[str] = set()
    with closing(db.execute(
        "SELECT entity_id, entity_type, name_zh, name_zh_normalized, name_en_normalized "
        "FROM entities WHERE build_id=? LIMIT ?",
        (build_id, _OVERLAY_NAME_ROW_LIMIT + 1),
    )) as rows:
        for count, (eid, kind, label, zh, en) in enumerate(rows, 1):
            if (count > _OVERLAY_NAME_ROW_LIMIT or not isinstance(eid, str) or eid in seen
                    or not isinstance(kind, str)
                    or any(v is not None and not isinstance(v, str) for v in (label, zh, en))):
                return {}
            size += len(eid) + len(kind) + len(label or "") + len(zh or "") + len(en or "")
            if size > _OVERLAY_NAME_TEXT_LIMIT:
                return {}
            seen.add(eid)
            item = (eid, kind, label)
            for name in {zh, en}:
                if name is not None:
                    by_name.setdefault(name, []).append(item)
    return {name: tuple(sorted(items)) for name, items in by_name.items()}


def _exact_spellings(name: str) -> tuple[str, str]:
    return " ".join(unicodedata.normalize("NFKC", name).casefold().split()), " ".join(name.split()).lower()


def _load_identity_members(
    db: sqlite3.Connection, build_id: str,
) -> dict[tuple[str, str], tuple[str, ...]]:
    """Index immutable article groups once. Oversized builds retain the exact SQL lookup."""
    groups: dict[tuple[str, str], list[str]] = {}
    characters = 0
    with closing(db.execute(
        "SELECT identity_id, entity_type, entity_id FROM entities "
        "WHERE build_id = ? AND identity_id GLOB 'er:identity:entry:*' "
        "ORDER BY entity_id LIMIT ?",
        (build_id, _IDENTITY_MEMBER_LIMIT + 1),
    )) as rows:
        for count, (identity, kind, eid) in enumerate(rows, 1):
            # An overlay can explicitly clear or replace a field. Do not
            # publish a partial index or let one unrelated row break a lookup.
            if not isinstance(identity, str) or not isinstance(kind, str) or not isinstance(eid, str):
                return {}
            characters += len(identity) + len(kind) + len(eid)
            if count > _IDENTITY_MEMBER_LIMIT or characters > _IDENTITY_TEXT_LIMIT:
                return {}
            groups.setdefault((identity, kind), []).append(eid)
    return {key: tuple(ids) for key, ids in groups.items()}


class ReadOnlyRepository:
    """A query-only repository bound to one immutable build manifest.

    The connection is opened with SQLite's ``mode=ro`` URI and
    ``PRAGMA query_only``.  No public method exposes an INSERT/UPDATE/DELETE
    interface; callers receive ordinary dictionaries with JSON columns decoded
    for convenience.
    """

    _JSON_COLUMNS: dict[str, frozenset[str]] = {
        "entities": frozenset({"source_refs_json"}),
        "aliases": frozenset(),
        "facts": frozenset({"payload_json", "source_refs_json"}),
        "stats": frozenset({
            "damage_types_json",
            "requirements_json",
            "scaling_json",
            "status_buildup_json",
            "source_refs_json",
        }),
        "acquisitions": frozenset({
            "requirements_json",
            "prerequisites_json",
            "source_tags_json",
            "source_refs_json",
        }),
        "relations": frozenset({"evidence_json", "source_refs_json"}),
        "chunks": frozenset({
            "document_ids_json",
            "document_spans_json",
            "overlap_document_ids_json",
            "entity_ids_json",
            "sources_json",
        }),
        "chunk_entities": frozenset(),
        "weapon_skill_relations": frozenset({"source_refs_json"}),
        "skill_reference_values": frozenset({"source_refs_json"}),
        "creature_drop_relations": frozenset(
            {"npc_param_ids_json", "item_lot_ids_json", "source_refs_json"}
        ),
        "sources": frozenset({"record_ids_json"}),
    }

    def __init__(
        self,
        database_path: Path | str,
        *,
        manifest_path: Path | str | None = None,
        public_only: bool = False,
        mount_context: Any | None = None,
    ) -> None:
        self.database_path = Path(database_path).resolve()
        self.public_only = public_only
        if not self.database_path.is_file():
            raise RepositoryVersionError(f"database does not exist: {self.database_path}")
        self.manifest_path = (
            Path(manifest_path).resolve()
            if manifest_path is not None
            else self.database_path.parent.parent / "current-manifest.json"
        )
        self._current_manifest = _read_json(self.manifest_path)
        self._manifest_root = self.manifest_path.parent
        if "active_build_id" not in self._current_manifest:
            # A per-build manifest is also a valid explicit selection.  Its
            # database_path is rooted at the output directory one level above
            # the build directory.
            build_id = self._current_manifest.get("build_id")
            if not isinstance(build_id, str):
                raise RepositoryVersionError("manifest has no build ID")
            self._manifest_root = self.manifest_path.parent.parent
            self._current_manifest = {
                **self._current_manifest,
                "active_build_id": build_id,
            }
        local_mount_ctx: Any | None = None
        active_mount_ctx = mount_context
        has_ov_manifest = "overlay_base" in self._current_manifest
        if has_ov_manifest:
            from elden_rag.storage.overlay import OverlayBaselineError, OverlayMountContext

            if active_mount_ctx is None:
                local_mount_ctx = OverlayMountContext()
                active_mount_ctx = local_mount_ctx
        self._overlay_mode = False
        self._overlay_base_info: dict[str, Any] | None = None
        self._overlay_source_defaults: dict[str, Any] | None = None
        self._overlay_field_defaults: dict[str, dict[str, Any]] = {}
        self._overlay_has_acq_linked: bool = False
        self._owner_tid = threading.get_ident()
        self._conn_tls = threading.local()
        self._conn_lock = threading.Lock()
        self._identity_members: dict[tuple[str, str], tuple[str, ...]] | None = None
        self._overlay_names: dict[str, tuple[_NameLabel, ...]] | None = None
        self._extra_connections: list[sqlite3.Connection] = []
        self._closed = False
        self._serving_reads = None
        self._serving_reads_status: dict[str, Any] | None = None
        uri = self.database_path.as_uri() + "?mode=ro"
        self._db_uri = uri
        try:
            if has_ov_manifest:
                self._prefetch_overlay_hashes(active_mount_ctx)
            self._validate_selected_path(mount_context=active_mount_ctx)
            # FastAPI executes synchronous handlers in worker threads.  This
            # connection is immutable/query-only, so cross-thread reads are
            # safe and never broaden the repository's write boundary.
            self._connection = sqlite3.connect(uri, uri=True, check_same_thread=False)
            self._connection.row_factory = sqlite3.Row
            from elden_rag.storage.overlay import (
                OverlayBaselineError,
                attach_overlay_runtime_db,
                file_identity,
                is_overlay_database,
            )
            if (self.verified_database_identity is not None
                    and file_identity(self.database_path) != self.verified_database_identity):
                raise RepositoryVersionError("selected database changed while opening")
            has_ov_table = is_overlay_database(self._connection)
            if has_ov_table or has_ov_manifest:
                if not has_ov_table:
                    raise OverlayBaselineError("manifest specifies overlay_base but database has no ov_binding")
                schema_ver = int(getattr(self, "database_schema_version", 1))
                self._overlay_base_info = attach_overlay_runtime_db(
                    self._connection,
                    manifest=self._current_manifest,
                    manifest_root=self._manifest_root,
                    build_id=self.build_id,
                    schema_version=schema_ver,
                    mount_context=active_mount_ctx,
                )
                self._overlay_source_defaults = self._overlay_base_info.get("source_defaults")
                self._overlay_field_defaults = dict(self._overlay_base_info.get("field_defaults") or {})
                self._overlay_has_acq_linked = bool(self._overlay_base_info.get("has_acq_linked", False))
                self._overlay_mode = True
            self._connection.execute("PRAGMA query_only = ON")
            self._connection.execute("PRAGMA foreign_keys = ON")
            self._validate_database()
            from elden_rag.storage.serving_reads import ServingReads
            self._serving_reads, self._serving_reads_status = ServingReads.open_with_status(
                self, mount_context=active_mount_ctx
            )
        except BaseException as exc:
            try:
                self.close()
            except BaseException as cleanup_error:
                raise exc from cleanup_error
            if isinstance(exc, sqlite3.Error):
                raise RepositoryVersionError(f"cannot open read-only database: {exc}") from exc
            raise
        finally:
            if local_mount_ctx is not None:
                local_mount_ctx.close()

    def _prefetch_overlay_hashes(self, mount_context: Any) -> None:
        """Hash independent read-only overlay files in parallel on the detail critical path (zero bytes skipped)."""
        from elden_rag.storage.overlay import OverlayBaselineError, resolve_base_path

        # Only fan out on schema_version==2 (large detail DB critical path); RAG opens concurrently
        # alongside detail in SearchService.open, so keeping max_workers=2 avoids thread oversubscription.
        if int(getattr(self, "database_schema_version", 1)) != 2:
            return
        targets: list[Path] = []
        if isinstance(self._current_manifest.get("database_sha256"), str) and self.database_path.is_file():
            targets.append(self.database_path)
        ov_base = self._current_manifest.get("overlay_base")
        if isinstance(ov_base, Mapping):
            for key in ("database_path", "baseline_manifest_path"):
                raw = ov_base.get(key)
                if isinstance(raw, str) and raw:
                    resolved = resolve_base_path(raw, self._manifest_root)
                    if resolved.is_file():
                        targets.append(resolved)
        sr_path = self.database_path.with_name("serving-reads.sqlite3")
        if sr_path.is_file():
            try:
                sr_uri = sr_path.as_uri() + "?mode=ro"
                with closing(sqlite3.connect(sr_uri, uri=True)) as sr_db:
                    row = sr_db.execute("SELECT payload FROM metadata").fetchone()
                    if row is not None and row[0]:
                        meta = json.loads(row[0])
                        if isinstance(meta, dict) and meta.get("overlay") and isinstance(meta.get("overlay_base"), Mapping):
                            sr_base = meta["overlay_base"].get("path")
                            if isinstance(sr_base, str) and sr_base:
                                resolved = resolve_base_path(sr_base, sr_path.parent)
                                if resolved.is_file():
                                    targets.append(resolved)
            except (sqlite3.Error, ValueError, TypeError, OSError):
                pass
        unique = list(dict.fromkeys(p.resolve() for p in targets))
        if len(unique) < 2:
            return
        # Schedule largest file first so the 2 workers balance (base_detail vs mod_detail + base_serving_reads)
        unique.sort(key=lambda p: p.stat().st_size, reverse=True)
        with ThreadPoolExecutor(max_workers=2) as pool:
            futures = [pool.submit(mount_context.verified_file_sha256, p) for p in unique]
            for fut in futures:
                try:
                    fut.result()
                except OverlayBaselineError:
                    raise
                except OSError:
                    pass

    def _worker_files_unchanged(self) -> bool:
        from elden_rag.storage.overlay import file_identity

        base = self._overlay_base_info
        if not base or not base.get("database_identity") or not self.verified_database_identity:
            return False
        try:
            return (file_identity(self.database_path) == self.verified_database_identity
                    and file_identity(base["database_path"]) == base["database_identity"])
        except OSError:
            return False

    def _ro_conn(self) -> sqlite3.Connection:
        """Return a thread-local read-only SQLite connection in overlay mode to avoid C-mutex contention."""
        if not self._overlay_mode or threading.get_ident() == self._owner_tid:
            return self._connection
        conn = getattr(self._conn_tls, "conn", None)
        if conn is not None:
            return conn
        with self._conn_lock:
            if self._closed or not self._worker_files_unchanged():
                return self._connection
            # A reload may replace either file after the owner was verified.
            # Only publish complete worker handles for the same pair.
            conn = None
            try:
                conn = sqlite3.connect(self._db_uri, uri=True, check_same_thread=False)
                conn.row_factory = sqlite3.Row
                base_info = self._overlay_base_info or {}
                base_uri = base_info.get("base_uri")
                views_sql = base_info.get("views_sql")
                if base_uri:
                    conn.execute("ATTACH DATABASE ? AS base", (base_uri,))
                if not self._worker_files_unchanged():
                    conn.close()
                    return self._connection
                if views_sql:
                    conn.executescript(views_sql)
                conn.execute("PRAGMA query_only = ON")
                conn.execute("PRAGMA foreign_keys = ON")
                conn.execute("PRAGMA cache_size = -2000")
            except BaseException as exc:
                if conn is not None:
                    conn.close()
                if isinstance(exc, (sqlite3.OperationalError, OSError)):
                    return self._connection
                raise
            self._conn_tls.conn = conn
            self._extra_connections.append(conn)
            return conn

    @classmethod
    def open_current(
        cls,
        output_root: Path | str,
        *,
        public_only: bool = False,
        mount_context: Any | None = None,
    ) -> "ReadOnlyRepository":
        root = Path(output_root).resolve()
        manifest = _read_json(root / "current-manifest.json")
        database = manifest.get("database_path")
        if not isinstance(database, str) or not database:
            raise RepositoryVersionError("current manifest has no database_path")
        database_path = (root / database).resolve()
        if not database_path.is_relative_to(root):
            raise RepositoryVersionError("current manifest database escapes output root")
        return cls(
            database_path,
            manifest_path=root / "current-manifest.json",
            public_only=public_only,
            mount_context=mount_context,
        )

    @classmethod
    def open_manifest(
        cls, manifest_path: Path | str, *, public_only: bool = False
    ) -> "ReadOnlyRepository":
        """Open an explicitly selected manifest without searching local data."""

        path = Path(manifest_path).resolve()
        manifest = _read_json(path)
        database = manifest.get("database_path")
        if not isinstance(database, str) or not database:
            raise RepositoryVersionError("selected manifest has no database_path")
        root = path.parent if "active_build_id" in manifest else path.parent.parent
        database_path = (root / database).resolve()
        if not database_path.is_relative_to(root):
            raise RepositoryVersionError("selected manifest database escapes manifest root")
        return cls(database_path, manifest_path=path, public_only=public_only)

    @staticmethod
    def open_vector_store(
        manifest_path: str | Path, *, mount_context: Any | None = None,
    ) -> VectorQueryStore:
        """Provide the default index reader for standalone retrieval clients."""
        from elden_rag.storage.vector_store import open_vector_store

        return open_vector_store(manifest_path, mount_context=mount_context)

    def resolve_projection_base(
        self, raw_path: str, *, sha256: str | None = None, mount_context: Any | None = None,
    ) -> Path:
        """Resolve a sibling projection using this build's relocation policy."""
        from elden_rag.storage.overlay import resolve_base_path

        base = resolve_base_path(raw_path, self.database_path.parent)
        if sha256 is not None:
            if not base.is_file():
                raise ValueError("missing projection base")
            actual = mount_context.verified_file_sha256(base) if mount_context is not None else _hash_file(base)
            if actual != sha256:
                raise ValueError("projection base digest mismatch")
        return base

    def relative_projection_base(self, path: Path) -> str:
        from elden_rag.storage.overlay import relative_base_path

        return relative_base_path(path, self.database_path.parent)

    @property
    def build_id(self) -> str:
        value = self._current_manifest.get("active_build_id")
        if not isinstance(value, str):
            raise RepositoryVersionError("current manifest has no active_build_id")
        return value

    @property
    def manifest(self) -> dict[str, Any]:
        return dict(self._current_manifest)

    @property
    def verified_public_release(self) -> bool:
        """A public reader bound to the same verified, standalone release."""
        return self._verified_public_binding(getattr(self, "_public_release_binding", None))

    def legacy_public_source(self, source: Mapping[str, Any]) -> bool:
        """Recognize the v1 catalogue's exact prose notice only on that live release."""
        return (
            source.get("usage_restrictions") == "Synthetic public-safe records; not a game text dump."
            and source.get("license") == "CC0-1.0"
            and source.get("source_id") == "demo:public-catalog"
            and source.get("dataset") == "elden-rag-public-demo"
            and source.get("revision") == self._current_manifest.get("release_id") == "p3-public-demo-v1"
            and self.verified_public_release
        )

    @property
    def public_titles_at_mount(self) -> bool:
        """A conflicting outer release ID permits titles only for the original, active catalogue."""
        if not self._verified_public_binding(getattr(self, "_titles_binding", None)):
            return False
        manifest = self.manifest
        manifest.pop("build_id", None)
        return active_manifest(manifest, self.build_id)

    def _verified_public_binding(self, binding: tuple[Any, ...] | None) -> bool:
        if (binding is None or self._closed or self.public_only is not True
                or self._current_manifest.get("public_only") is not True
                or binding != (self._current_manifest, self.verified_database_identity)
                or self._serving_reads is not None):
            return False
        from elden_rag.storage.overlay import file_identity

        try:
            return self.verified_database_identity == file_identity(self.database_path)
        except OSError:
            return False

    def close(self) -> None:
        # Detach while holding the same lock used to register worker readers.
        # Run callbacks outside it, even if the projection fails to shut down.
        with ExitStack() as cleanup:
            with self._conn_lock:
                if self._closed:
                    return
                self._closed = True
                self._identity_members = None
                self._overlay_names = None
                if hasattr(self._conn_tls, "conn"):
                    self._conn_tls.conn = None
                if getattr(self, "_connection", None) is not None:
                    cleanup.callback(self._connection.close)
                    self._connection = None
                for extra in self._extra_connections:
                    cleanup.callback(extra.close)
                self._extra_connections.clear()
                projection, self._serving_reads = self._serving_reads, None
                if projection is not None:
                    cleanup.callback(projection.close if hasattr(projection, "close") else projection.db.close)

    def __enter__(self) -> "ReadOnlyRepository":
        return self

    def __exit__(self, exc_type: object, exc: object, traceback: object) -> None:
        self.close()

    def get_entity(self, entity_id: str) -> dict[str, Any] | None:
        if getattr(self, "_overlay_mode", False):
            return self._overlay_get_entities_many((str(entity_id),)).get(str(entity_id))
        value = self._one("entities", "entity_id = ?", (entity_id,))
        return self._redact_entity(value)

    @cached_property
    def exchange_offers(self) -> RemembranceOffers | None:
        return remembrance_offers(self)

    @property
    def acquisition_repairs(self) -> AcquisitionRepairs | None:
        """Resolve the request's plan without binding it to this shared repository."""
        return active_repairs(self)

    @property
    def acquisition_revision(self) -> str:
        from elden_rag.storage.local_repairs import repair_revision

        return repair_revision(self)

    @property
    def acquisition_visibility(self) -> tuple[AcquisitionRepairs | None, frozenset[str]]:
        """Read the repair plan and its exclusions together for a single lookup."""
        repairs = self.acquisition_repairs
        offers = self.exchange_offers
        excluded = offers.excluded if offers else frozenset()
        if repairs:
            excluded = excluded | repairs.excluded
        return repairs, excluded

    @property
    def excluded_acquisition_ids(self) -> frozenset[str]:
        """Player-facing exclusions only. iter_acquisitions retains the raw audit rows."""
        return self.acquisition_visibility[1]

    def remembrance_rewards(
        self, entity_id: str, *, use_legacy_sql: bool = False
    ) -> tuple[dict[str, Any], ...]:
        """Reverse only explicit exchange-material references in this dataset."""
        if self.public_only:
            return ()
        if use_legacy_sql:
            return self._remembrance_rewards_legacy(entity_id)
        index = getattr(self, "_remembrance_reward_index", None)
        if index is None:
            lock = getattr(self, "_remembrance_reward_lock", None)
            if lock is None:
                lock = threading.Lock()
                self._remembrance_reward_lock = lock
            with lock:
                index = getattr(self, "_remembrance_reward_index", None)
                if index is None:
                    index = build_remembrance_reward_index(self)
                    self._remembrance_reward_index = index
        return index.get(str(entity_id), ())

    def _remembrance_rewards_legacy(self, entity_id: str) -> tuple[dict[str, Any], ...]:
        rows = self._connection.execute(
            "SELECT DISTINCT a.* FROM acquisitions a, json_each(a.requirements_json) r "
            "WHERE a.build_id=? AND a.acquisition_type='remembrance_exchange' "
            "AND json_extract(r.value,'$.entity_id')=? ORDER BY a.entity_id,a.acquisition_id",
            (self.build_id, entity_id),
        )
        excluded = self.excluded_acquisition_ids
        return tuple(self._decode_row('acquisitions', row) for row in rows
                     if row["acquisition_id"] not in excluded)

    @cached_property
    def _overlay_alias_removed_set(self) -> frozenset[tuple[str, str, str]]:
        """Cache immutable ov_alias_removed rows (~661 rows) to avoid correlated NOT EXISTS subqueries."""
        if not getattr(self, "_overlay_mode", False):
            return frozenset()
        rows = self._ro_conn().execute(
            "SELECT entity_id, alias_type, normalized_alias FROM main.ov_alias_removed"
        ).fetchall()
        return frozenset((str(r[0]), str(r[1]), str(r[2])) for r in rows)

    def _overlay_get_entity_headers_many(self, ids: tuple[str, ...]) -> dict[str, dict[str, Any]]:
        """Lightweight 6-column entity header point-lookup for alias mention resolution.

        Skips reading `description`, `ov_source_pool`, `source_refs_json`, and description recipes.
        """
        if not ids:
            return {}
        if self.public_only:
            full = self._overlay_get_entities_many(ids)
            return {
                eid: {
                    "entity_id": eid,
                    "identity_id": ent.get("identity_id"),
                    "form_id": ent.get("form_id"),
                    "identity_primary": bool(ent.get("identity_primary")),
                    "name_zh": ent.get("name_zh"),
                    "name_en": ent.get("name_en"),
                }
                for eid, ent in full.items()
            }
        base_bid = str((self._overlay_base_info or {}).get("build_id") or "")
        field_defaults = getattr(self, "_overlay_field_defaults", None) or {}
        conn = self._ro_conn()
        header_fields = ("identity_id", "form_id", "identity_primary", "name_zh", "name_en")
        header_defaults = [
            (col, rule.get("rule_kind"), rule.get("value"))
            for col in header_fields
            if (rule := field_defaults.get(col)) is not None and rule.get("rule_kind") in ("clear", "const")
        ]
        result: dict[str, dict[str, Any]] = {}
        for batch in self._batches(ids):
            ph = ",".join("?" for _ in batch)
            members = conn.execute(
                f"SELECT entity_id, base_entity_id, storage_mode "
                f"FROM main.ov_members WHERE entity_id IN ({ph}) AND storage_mode != 'tombstone'",
                batch,
            ).fetchall()
            if not members:
                continue
            local_ids = [str(m[0]) for m in members if m[2] in ("local_full", "standalone_unverified")]
            base_needed = [str(m[1]) for m in members if m[2] in ("inherited_full", "field_override") and m[1]]
            patch_ids = [str(m[0]) for m in members if m[2] == "field_override"]

            local_rows: dict[str, sqlite3.Row] = {}
            if local_ids:
                lph = ",".join("?" for _ in local_ids)
                for r in conn.execute(
                    f"SELECT entity_id, identity_id, form_id, identity_primary, name_zh, name_en "
                    f"FROM main.ov_entity_local WHERE entity_id IN ({lph})",
                    local_ids,
                ):
                    local_rows[str(r[0])] = r

            base_rows: dict[str, sqlite3.Row] = {}
            if base_needed:
                bph = ",".join("?" for _ in base_needed)
                for r in conn.execute(
                    f"SELECT entity_id, identity_id, form_id, identity_primary, name_zh, name_en "
                    f"FROM base.entities WHERE build_id = ? AND entity_id IN ({bph})",
                    (base_bid, *base_needed),
                ):
                    base_rows[str(r[0])] = r

            patch_rows: dict[str, tuple[dict[str, Any], dict[str, Any]]] = {}
            if patch_ids:
                pph = ",".join("?" for _ in patch_ids)
                for r in conn.execute(
                    f"SELECT entity_id, patch_json, cleared_fields_json "
                    f"FROM main.ov_entity_patches WHERE entity_id IN ({pph})",
                    patch_ids,
                ):
                    patch_rows[str(r[0])] = (json.loads(r[1]), json.loads(r[2]))

            for m in members:
                eid = str(m[0])
                smode = str(m[2])
                if smode in ("local_full", "standalone_unverified"):
                    lr = local_rows.get(eid)
                    if lr is None:
                        continue
                    result[eid] = {
                        "entity_id": eid,
                        "identity_id": lr[1],
                        "form_id": lr[2],
                        "identity_primary": bool(lr[3]),
                        "name_zh": lr[4],
                        "name_en": lr[5],
                    }
                else:
                    br = base_rows.get(str(m[1]))
                    if br is None:
                        continue
                    ent: dict[str, Any] = {
                        "entity_id": eid,
                        "identity_id": br[1],
                        "form_id": br[2],
                        "identity_primary": br[3],
                        "name_zh": br[4],
                        "name_en": br[5],
                    }
                    if header_defaults:
                        for fcol, rk, fval in header_defaults:
                            ent[fcol] = None if rk == "clear" else fval
                    if smode == "field_override" and eid in patch_rows:
                        pmap, cmap = patch_rows[eid]
                        for col in header_fields:
                            if col in cmap:
                                ent[col] = None
                            elif col in pmap:
                                ent[col] = pmap[col]
                    ent["identity_primary"] = bool(ent["identity_primary"])
                    result[eid] = ent
        return result

    def _overlay_get_entities_many(self, ids: tuple[str, ...]) -> dict[str, dict[str, Any]]:
        """Primary-key point-lookup over ov_members + base.entities + ov_entity_patches + ov_entity_local.

        Avoids SQLite materializing the 3-branch UNION ALL `entities` TEMP VIEW on small point/batch lookups.
        """
        if not ids:
            return {}
        from elden_rag.storage.overlay import (
            ENTITY_OVERLAY_FIELDS,
            decode_verbatim_description_recipe,
            expand_source_refs_list,
        )

        overlay_field_set = frozenset(ENTITY_OVERLAY_FIELDS)
        base_bid = str((self._overlay_base_info or {}).get("build_id") or "")
        ov_defaults = self._overlay_source_defaults
        field_defaults = getattr(self, "_overlay_field_defaults", None) or {}
        conn = self._ro_conn()
        result: dict[str, dict[str, Any]] = {}

        for batch in self._batches(ids):
            ph = ",".join("?" for _ in batch)
            members = conn.execute(
                f"SELECT entity_id, base_entity_id, storage_mode, source_ref_id "
                f"FROM main.ov_members WHERE entity_id IN ({ph}) AND storage_mode != 'tombstone'",
                batch,
            ).fetchall()
            if not members:
                continue

            ref_ids = sorted({int(m[3]) for m in members if m[3] is not None})
            src_by_ref: dict[int, list[Any]] = {}
            if ref_ids:
                rph = ",".join("?" for _ in ref_ids)
                for sr in conn.execute(
                    f"SELECT ref_id, payload_json FROM main.ov_source_pool WHERE ref_id IN ({rph})",
                    ref_ids,
                ):
                    parsed = json.loads(sr[1])
                    if ov_defaults is not None and isinstance(parsed, list) and parsed and isinstance(parsed[0], dict) and "i" in parsed[0]:
                        parsed = expand_source_refs_list(parsed, ov_defaults)
                    src_by_ref[int(sr[0])] = parsed

            local_ids = [str(m[0]) for m in members if m[2] in ("local_full", "standalone_unverified")]
            base_needed = [str(m[1]) for m in members if m[2] in ("inherited_full", "field_override") and m[1]]
            patch_ids = [str(m[0]) for m in members if m[2] == "field_override"]

            entity_cols = (
                "entity_id, game_id, entity_type, subcategory, name_zh, name_en, "
                "name_zh_normalized, name_en_normalized, identity_id, form_id, "
                "identity_primary, is_dlc, description, verification_status, source_refs_json"
            )
            local_rows: dict[str, sqlite3.Row] = {}
            if local_ids:
                lph = ",".join("?" for _ in local_ids)
                for r in conn.execute(f"SELECT {entity_cols} FROM main.ov_entity_local WHERE entity_id IN ({lph})", local_ids):
                    local_rows[str(r[0])] = r

            base_rows: dict[str, sqlite3.Row] = {}
            if base_needed:
                bph = ",".join("?" for _ in base_needed)
                for r in conn.execute(
                    f"SELECT {entity_cols} FROM base.entities WHERE build_id = ? AND entity_id IN ({bph})",
                    (base_bid, *base_needed),
                ):
                    base_rows[str(r[0])] = r

            patch_rows: dict[str, tuple[dict[str, Any], dict[str, Any]]] = {}
            if patch_ids:
                pph = ",".join("?" for _ in patch_ids)
                for r in conn.execute(
                    f"SELECT entity_id, patch_json, cleared_fields_json FROM main.ov_entity_patches WHERE entity_id IN ({pph})",
                    patch_ids,
                ):
                    patch_rows[str(r[0])] = (json.loads(r[1]), json.loads(r[2]))

            for m in members:
                eid = str(m[0])
                smode = str(m[2])
                sref_id = m[3]
                if smode in ("local_full", "standalone_unverified"):
                    lr = local_rows.get(eid)
                    if lr is None:
                        continue
                    ent: dict[str, Any] = {
                        "entity_id": eid,
                        "build_id": self.build_id,
                        "game_id": lr[1],
                        "entity_type": lr[2],
                        "subcategory": lr[3],
                        "name_zh": lr[4],
                        "name_en": lr[5],
                        "name_zh_normalized": lr[6],
                        "name_en_normalized": lr[7],
                        "identity_id": lr[8],
                        "form_id": lr[9],
                        "identity_primary": lr[10],
                        "is_dlc": lr[11],
                        "description": lr[12],
                        "verification_status": lr[13],
                        "source_refs": src_by_ref[int(sref_id)] if sref_id is not None and int(sref_id) in src_by_ref else json.loads(lr[14]),
                    }
                else:
                    beid = str(m[1])
                    br = base_rows.get(beid)
                    if br is None:
                        continue
                    ent = {
                        "entity_id": eid,
                        "build_id": self.build_id,
                        "game_id": br[1],
                        "entity_type": br[2],
                        "subcategory": br[3],
                        "name_zh": br[4],
                        "name_en": br[5],
                        "name_zh_normalized": br[6],
                        "name_en_normalized": br[7],
                        "identity_id": br[8],
                        "form_id": br[9],
                        "identity_primary": br[10],
                        "is_dlc": br[11],
                        "description": br[12],
                        "verification_status": br[13],
                        "source_refs": src_by_ref[int(sref_id)] if sref_id is not None and int(sref_id) in src_by_ref else json.loads(br[14]),
                    }
                    # Apply dataset-level field defaults (before per-entity sparse patches)
                    if field_defaults:
                        for fcol, frule in field_defaults.items():
                            rk = frule.get("rule_kind")
                            if rk == "clear":
                                ent[fcol] = None
                            elif rk == "const":
                                ent[fcol] = frule.get("value")
                    if smode == "field_override" and eid in patch_rows:
                        pmap, cmap = patch_rows[eid]
                        for col, pval in pmap.items():
                            if col in overlay_field_set and col not in cmap:
                                if col == "description" and isinstance(pval, dict) and "_ref" in pval:
                                    ent[col] = decode_verbatim_description_recipe(br[12], pval)
                                else:
                                    ent[col] = pval
                        for col in cmap:
                            if col in overlay_field_set:
                                ent[col] = None
                    # Derived field rule (runs after name_zh override, unless name_zh_normalized was explicitly patched/cleared)
                    zh_norm_rule = field_defaults.get("name_zh_normalized")
                    if zh_norm_rule and zh_norm_rule.get("rule_kind") == "derive_zh_norm":
                        explicit_norm = (
                            smode == "field_override"
                            and eid in patch_rows
                            and ("name_zh_normalized" in patch_rows[eid][0] or "name_zh_normalized" in patch_rows[eid][1])
                        )
                        if not explicit_norm:
                            eff_zh = ent.get("name_zh")
                            ent["name_zh_normalized"] = (
                                None if eff_zh is None else str(eff_zh).strip().lower()
                            )
                redacted = self._redact_entity(ent)
                if redacted is not None:
                    result[eid] = redacted
        return {eid: result[eid] for eid in ids if eid in result}

    def find_entities_by_name_substring(
        self,
        substring: str,
        *,
        entity_types: tuple[str, ...] = (),
        limit: int = 20,
    ) -> tuple[dict[str, Any], ...]:
        """Find entities whose Chinese name contains a given substring."""
        term = substring.strip()
        if not term:
            return ()
        self._validate_limit(limit)
        escaped = term.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")
        pattern = f"%{escaped}%"
        clauses = ["build_id = ?", "name_zh LIKE ? ESCAPE '\\'"]
        params: list[Any] = [self.build_id, pattern]
        if entity_types:
            placeholders = ",".join("?" for _ in entity_types)
            clauses.append(f"entity_type IN ({placeholders})")
            params.extend(entity_types)
        if self.public_only:
            clauses.append("publicly_releasable = 1")
        params.append(limit)
        rows = self._connection.execute(
            f"""
            SELECT *
            FROM entities
            WHERE {' AND '.join(clauses)}
            ORDER BY length(name_zh), entity_id
            LIMIT ?
            """,
            params,
        ).fetchall()
        return tuple(
            value
            for row in rows
            if (value := self._redact_entity(self._decode_row("entities", row))) is not None
        )

    def get_entities_many(self, entity_ids: Iterable[str]) -> dict[str, dict[str, Any]]:
        """Resolve a bounded set of entities with one query per SQL batch."""

        ids = self._normalise_id_batch(entity_ids)
        if getattr(self, "_overlay_mode", False):
            return self._overlay_get_entities_many(ids)
        result: dict[str, dict[str, Any]] = {}
        for batch in self._batches(ids):
            placeholders = ",".join("?" for _ in batch)
            rows = self._connection.execute(
                f"""
                SELECT * FROM entities
                WHERE build_id = ? AND entity_id IN ({placeholders})
                ORDER BY entity_id
                """,
                (self.build_id, *batch),
            ).fetchall()
            for row in rows:
                value = self._redact_entity(self._decode_row("entities", row))
                if value is not None:
                    result[str(value["entity_id"])] = value
        return {entity_id: result[entity_id] for entity_id in ids if entity_id in result}

    def entity_types_for_ids(self, entity_ids: Iterable[str]) -> tuple[str, ...]:
        """Native retrieval types for an already resolved display range."""
        values = set()
        for batch in self._batches(tuple(entity_ids)):
            placeholders = ','.join('?' for _ in batch)
            values.update(row[0] for row in self._connection.execute(
                f'SELECT DISTINCT entity_type FROM entities WHERE build_id=? AND entity_id IN ({placeholders})',
                (self.build_id, *batch)))
        return tuple(sorted(values))

    def aliases_for_entity(self, entity_id: str) -> tuple[dict[str, Any], ...]:
        """Return the stable display aliases used by an entity detail view."""

        rows = self._connection.execute(
            """
            SELECT alias_id, entity_id, alias, normalized_alias, alias_type
            FROM aliases
            WHERE build_id = ? AND entity_id = ?
            ORDER BY
              CASE alias_type
                WHEN 'name_zh' THEN 0
                WHEN 'name_en' THEN 1
                ELSE 2
              END,
              alias_type,
              alias_id
            """,
            (self.build_id, entity_id),
        ).fetchall()
        return tuple(dict(row) for row in rows)

    def get_chunk(self, chunk_id: str) -> dict[str, Any] | None:
        predicate = "chunk_id = ?"
        if self.public_only:
            predicate += " AND publicly_releasable = 1"
        return self._one("chunks", predicate, (chunk_id,))

    def guide_evidence_languages(
        self, entity_id: str, evidence: Sequence[Mapping[str, Any]],
    ) -> tuple[str, ...]:
        if self.public_only or not self.is_mod_guide or not self.guide_dataset_id or self._closed:
            return ("unknown",) * len(evidence)
        return guide_evidence_languages(self._connection, self.build_id, self.guide_dataset_id, entity_id, evidence)

    def article_member_ids(self, entity_id: str) -> tuple[str, ...]:
        """Expand only a new canonical article; concrete old links stay concrete."""
        return self._article_member_ids(entity_id, self.get_entity(entity_id))

    def _article_member_ids(self, entity_id: str, entity: Mapping[str, Any] | None) -> tuple[str, ...]:
        identity = str((entity or {}).get('identity_id') or '')
        if not entity or self.public_only or not identity.startswith('er:identity:entry:') or not entity.get('identity_primary'):
            return (entity_id,)
        parts = identity.split(":")
        if len(parts) >= 6 and parts[3] != "eldenring" and parts[4] in ("weapon", "npc"):
            # The article groups navigation, while stats, acquisitions and
            # active skills must describe only the selected affinity record.
            return (entity_id,)
        return self._identity_member_ids(identity, entity["entity_type"])

    def identity_member_ids(self, entity_id: str) -> tuple[str, ...]:
        """Read an explicit article identity from either a primary or concrete member."""
        entity = self.get_entity(entity_id)
        identity = str((entity or {}).get('identity_id') or '')
        if not entity or self.public_only or not identity.startswith('er:identity:entry:'):
            return (entity_id,)
        return self._identity_member_ids(identity, entity["entity_type"])

    def _identity_member_ids(self, identity: str, entity_type: str) -> tuple[str, ...]:
        # A bound overlay has a complete, read-only entities view. Index that
        # view rather than base rows so patches and tombstones stay effective.
        if not self._overlay_mode or self._overlay_base_info:
            with self._conn_lock:
                if self._closed:
                    raise RepositoryVersionError("identity lookup on a closed repository")
                if self._identity_members is None:
                    self._identity_members = _load_identity_members(self._connection, self.build_id)
                members = self._identity_members.get((identity, entity_type))
                if members is not None:
                    return members
        return tuple(row[0] for row in self._connection.execute(
            'SELECT entity_id FROM entities WHERE build_id=? AND identity_id=? AND entity_type=? ORDER BY entity_id',
            (self.build_id, identity, entity_type),
        ))

    def get_evidence(self, evidence_id: str) -> dict[str, Any] | None:
        """Resolve a stable evidence or structured-row ID for response projection."""

        visibility = " AND publicly_releasable = 1" if self.public_only else ""
        chunk = self._one("chunks", "evidence_id = ?" + visibility, (evidence_id,))
        if chunk is None:
            chunk = self._one("chunks", "chunk_id = ?" + visibility, (evidence_id,))
        if chunk is not None:
            return {"evidence_type": "chunk", **chunk}
        for table, key, evidence_type in (
            ("facts", "fact_id", "fact"),
            ("stats", "stat_id", "stat"),
            ("acquisitions", "acquisition_id", "acquisition"),
            ("relations", "relationship_id", "relation"),
        ):
            if table == "acquisitions":
                repairs, excluded = self.acquisition_visibility
                if evidence_id in excluded:
                    continue
                if repairs and evidence_id in repairs.by_id:
                    return {"evidence_type": evidence_type, **deepcopy(repairs.by_id[evidence_id])}
            value = self._one(table, f"{key} = ?", (evidence_id,))
            if value is not None:
                if table == "acquisitions" and repairs:
                    value = repairs.project(value)
                return {"evidence_type": evidence_type, **value}
        return None

    def get_evidence_many(self, evidence_ids: Iterable[str]) -> dict[str, dict[str, Any]]:
        """Resolve evidence IDs in bounded table batches, preserving precedence."""

        ids = self._normalise_id_batch(evidence_ids)
        if not ids:
            return {}
        projection = getattr(self, '_serving_reads', None)
        projected = projection is not None and projection.kind == 'rag'
        by_input: dict[str, dict[str, Any]] = {}
        # ``get_evidence`` gives chunks precedence over structured rows.  Do
        # the same here, while allowing callers to pass either evidence_id or
        # chunk_id.
        chunk_rows: dict[str, dict[str, Any]] = projection.chunk_evidence(ids,public_only=self.public_only) if projected else {}
        structured_rows: dict[str, dict[str, Any]] = {}
        for batch in (() if projected else self._batches(ids)):
            for row in self._evidence_rows("chunks", ("evidence_id", "chunk_id"), batch):
                value = {"evidence_type": "chunk", **self._decode_row("chunks", row)}
                chunk_rows[str(value.get("evidence_id") or "")] = value
                chunk_rows[str(value.get("chunk_id") or "")] = value

        unresolved = tuple(eid for eid in ids if eid not in chunk_rows)
        excluded: frozenset[str] = frozenset()
        for table, key, evidence_type in (
            ("facts", "fact_id", "fact"),
            ("stats", "stat_id", "stat"),
            ("acquisitions", "acquisition_id", "acquisition"),
            ("relations", "relationship_id", "relation"),
        ):
            if table == "acquisitions" and unresolved:
                repairs, excluded = self.acquisition_visibility
                if repairs:
                    for eid in unresolved:
                        if eid in repairs.by_id and eid not in excluded:
                            structured_rows.setdefault(eid, {
                                "evidence_type": evidence_type, **deepcopy(repairs.by_id[eid]),
                            })
                    unresolved = tuple(eid for eid in unresolved if eid not in structured_rows)
            for batch in self._batches(unresolved):
                for row in self._evidence_rows(table, (key,), batch):
                    if table == "acquisitions" and row[key] in excluded:
                        continue
                    decoded = self._decode_row(table, row)
                    if table == "acquisitions" and repairs:
                        decoded = repairs.project(decoded)
                    value = {"evidence_type": evidence_type, **decoded}
                    structured_rows[str(value.get(key) or "")] = value

        for evidence_id in ids:
            value = chunk_rows.get(evidence_id) or structured_rows.get(evidence_id)
            if value is not None:
                by_input[evidence_id] = value
        return by_input

    def _evidence_rows(
        self, table: str, keys: tuple[str, ...], batch: tuple[str, ...]
    ) -> Iterator[sqlite3.Row]:
        visibility = " AND record.publicly_releasable = 1" if table == "chunks" and self.public_only else ""
        if getattr(self, "_overlay_mode", False) and table in ("chunks", "stats", "acquisitions"):
            # Joining json_each materializes these compound views. Large IN lists
            # can also scan the baseline. Push an equality into every view arm,
            # keeping the statement cache bounded with three widths and NULL padding.
            widths = (1, 4, 16)
            for key in keys:
                for part in self._batches(batch, widths[-1]):
                    width = next(size for size in widths if size >= len(part))
                    sql = " UNION ALL ".join(
                        f"SELECT record.* FROM {table} AS record "
                        f"WHERE record.build_id = ?1 AND record.{key} = ?{slot}{visibility}"
                        for slot in range(2, width + 2)
                    )
                    parameters = (self.build_id, *part) + (None,) * (width - len(part))
                    yield from self._connection.execute(sql, parameters)
            return

        # A separate branch per chunk key avoids a build-only scan for OR.
        sql = " UNION ALL ".join(
            f"SELECT record.* FROM json_each(?) AS requested CROSS JOIN {table} AS record "
            f"WHERE record.{key} = requested.value AND record.build_id = ?{visibility}"
            for key in keys
        )
        yield from self._connection.execute(sql, (json.dumps(batch), self.build_id) * len(keys))

    def get_relation(self, relationship_id: str) -> dict[str, Any] | None:
        return self._one("relations", "relationship_id = ?", (relationship_id,))

    def find_entities_by_alias(self, alias: str, *, limit: int = 50) -> tuple[dict[str, Any], ...]:
        self._validate_limit(limit)
        normalized = " ".join(unicodedata.normalize("NFKC", alias).casefold().split())
        rows = self._connection.execute(
            """
            SELECT DISTINCT e.*
            FROM aliases AS a
            JOIN entities AS e ON e.entity_id = a.entity_id
            WHERE a.build_id = ? AND a.normalized_alias = ?
            ORDER BY e.entity_id
            LIMIT ?
            """,
            (self.build_id, normalized, limit),
        ).fetchall()
        result: list[dict[str, Any]] = []
        for row in rows:
            value = self._redact_entity(self._decode_row("entities", row))
            if value is not None:
                result.append(value)
        return tuple(result)

    def find_alias_matches(
        self, alias: str, *, limit: int = 100,
        entity_types: tuple[str, ...] = (), content_scope: str = "all",
        allowed_entity_ids: frozenset[str] | None = None,
    ) -> tuple[dict[str, Any], ...]:
        """Return exact alias hits with their alias type and matched spelling."""

        self._validate_limit(limit)
        normalized = " ".join(unicodedata.normalize("NFKC", alias).casefold().split())
        scope_sql, scope_parameters = self._entity_scope_sql(entity_types, content_scope, allowed_entity_ids)
        if getattr(self, "_overlay_mode", False):
            # Two-step index lookup avoids SQLite materializing `aliases JOIN entities` UNION ALL views.
            conn = self._ro_conn()
            base_bid = str((self._overlay_base_info or {}).get("build_id") or "")
            removed_aliases = self._overlay_alias_removed_set
            alias_rows: list[tuple[str, str, str, str]] = []
            for r in conn.execute(
                "SELECT m.entity_id, a.alias, a.alias_type, a.alias_id "
                "FROM base.aliases AS a "
                "JOIN main.ov_members AS m ON m.base_entity_id = a.entity_id "
                " AND m.storage_mode IN ('inherited_full', 'field_override') "
                "WHERE a.build_id = ? AND a.normalized_alias = ?",
                (base_bid, normalized),
            ):
                eid_s, a_val_s, a_type_s, aid_s = str(r[0]), str(r[1]), str(r[2]), str(r[3])
                if removed_aliases and (eid_s, a_type_s, normalized) in removed_aliases:
                    continue
                if allowed_entity_ids is not None and eid_s not in allowed_entity_ids:
                    continue
                alias_rows.append((eid_s, a_val_s, a_type_s, aid_s))
            for r in conn.execute(
                "SELECT entity_id, alias, alias_type, alias_id "
                "FROM main.ov_alias_local WHERE normalized_alias = ?",
                (normalized,),
            ):
                eid_s = str(r[0])
                if allowed_entity_ids is not None and eid_s not in allowed_entity_ids:
                    continue
                alias_rows.append((eid_s, str(r[1]), str(r[2]), str(r[3])))
            if not alias_rows:
                return ()
            alias_rows.sort(key=lambda x: (x[2], x[0], x[3]))
            if not entity_types and content_scope == "all" and not self.public_only:
                alias_rows = alias_rows[:limit]
            ent_map = self._overlay_get_entities_many(tuple(dict.fromkeys(x[0] for x in alias_rows)))
            type_set = set(entity_types) if entity_types else None
            out: list[dict[str, Any]] = []
            for eid, a_val, a_type, _aid in alias_rows:
                ent = ent_map.get(eid)
                if ent is None:
                    continue
                if type_set is not None and ent.get("entity_type") not in type_set:
                    continue
                if content_scope == "base" and ent.get("is_dlc") != 0:
                    continue
                if content_scope == "dlc" and ent.get("is_dlc") != 1:
                    continue
                out.append({
                    "entity_id": eid,
                    "alias": a_val,
                    "alias_type": a_type,
                    "entity": ent,
                })
                if len(out) >= limit:
                    break
            return tuple(out)
        rows = self._connection.execute(
            f"""
            SELECT a.entity_id AS matched_entity_id,
                   a.alias AS matched_alias,
                   a.alias_type AS matched_alias_type,
                   e.*
            FROM aliases AS a
            JOIN entities AS e ON e.entity_id = a.entity_id AND e.build_id = a.build_id
            WHERE a.build_id = ? AND a.normalized_alias = ?
              {scope_sql}
            ORDER BY a.alias_type, a.entity_id, a.alias_id
            LIMIT ?
            """,
            (self.build_id, normalized, *scope_parameters, limit),
        ).fetchall()
        result: list[dict[str, Any]] = []
        for row in rows:
            value = dict(row)
            value["entity"] = self._decode_row("entities", row)
            entity = self._redact_entity(value["entity"])
            if entity is not None:
                result.append(
                    {
                        "entity_id": str(value["matched_entity_id"]),
                        "alias": str(value["matched_alias"]),
                        "alias_type": str(value["matched_alias_type"]),
                        "entity": entity,
                    }
                )
        return tuple(result)

    def find_name_contains(
        self, query: str, *, limit: int = 100,
        entity_types: tuple[str, ...] = (), content_scope: str = "all",
        allowed_entity_ids: frozenset[str] | None = None,
    ) -> tuple[dict[str, Any], ...]:
        """Return bounded formal-name matches for a partial user query.

        This intentionally searches only ``name_zh``/``name_en``.  It gives
        short CJK queries such as ``龙`` a useful, low-noise route without
        turning one common character into an unbounded full-text scan.
        """

        self._validate_limit(limit)
        normalized = name_lookup_key(query)
        if not normalized:
            return ()
        self._entity_scope_sql(entity_types, content_scope, allowed_entity_ids)
        ranked = []
        for entity_id, zh, en, entity_type, is_dlc in self._name_contains_rows:
            if allowed_entity_ids is not None and entity_id not in allowed_entity_ids:
                continue
            if entity_types and entity_type not in entity_types:
                continue
            if content_scope != "all" and is_dlc != int(content_scope == "dlc"):
                continue
            if normalized not in zh and normalized not in en:
                continue
            alias_type = ("name_zh" if zh == normalized else "name_en" if en == normalized
                          else "name_zh" if normalized in zh else "name_en")
            kind = ("exact" if normalized in (zh, en) else "prefix"
                    if zh.startswith(normalized) or en.startswith(normalized) else "contains")
            length = min(len(value) if normalized in value else 100000 for value in (zh, en))
            ranked.append((("exact", "prefix", "contains").index(kind),
                           alias_type != "name_zh", length, entity_id, alias_type, kind))
        selected = sorted(ranked)[:limit]
        entities = self.get_entities_many(row[3] for row in selected)
        return tuple({"entity_id": entity_id, "alias": str(entities[entity_id].get(alias_type) or ""),
                      "alias_type": alias_type, "match_kind": kind,
                      "entity": {**entities[entity_id], "matched_name_type": alias_type, "name_match_kind": kind}}
                     for _, _, _, entity_id, alias_type, kind in selected if entity_id in entities)

    @cached_property
    def _name_contains_rows(self) -> tuple[tuple[Any, ...], ...]:
        table_expr = "entities" if getattr(self, "_overlay_mode", False) else "entities NOT INDEXED"
        rows = self._connection.execute(
            f"SELECT entity_id, name_zh_normalized, name_en_normalized, entity_type, is_dlc "
            f"FROM {table_expr} WHERE build_id=? AND (?=0 OR subcategory NOT IN ('arrow', 'bolt'))",
            (self.build_id, int(self.public_only)),
        )
        return tuple(
            (row[0], name_lookup_key(row[1] or ""), name_lookup_key(row[2] or ""), row[3], row[4])
            for row in rows
        )

    def find_alias_mentions(
        self,
        query: str,
        *,
        limit: int = 1000,
    ) -> tuple[dict[str, Any], ...]:
        """Keep compact alias keys, decoding entity metadata only for actual matches."""

        self._validate_limit(limit)
        normalized = alias_lookup_key(query)
        if not normalized:
            return ()
        if getattr(self, "_overlay_mode", False) and not self.public_only:
            keys, meta = self._overlay_alias_mention_index
            hit_indices = [idx for compact, idx in keys if compact in normalized]
            if not hit_indices:
                return ()
            raw_hits = [meta[idx] for idx in hit_indices]
            raw_hits.sort(key=lambda x: (-len(x[3].replace(" ", "")), x[3], x[2], x[0], x[4]))
            top_hits = raw_hits[:limit]
            ent_map = self._overlay_get_entity_headers_many(tuple(dict.fromkeys(x[0] for x in top_hits)))
            out_mentions: list[dict[str, Any]] = []
            for eid, a_val, a_type, _norm, _aid in top_hits:
                ent = ent_map.get(eid)
                if ent is None:
                    continue
                out_mentions.append({
                    "entity_id": eid,
                    "alias": a_val,
                    "alias_type": a_type,
                    "entity": ent,
                })
            return tuple(out_mentions)
        alias_ids = tuple(alias_id for compact, alias_id in self._alias_mention_keys if compact in normalized)
        if not alias_ids:
            return ()
        if getattr(self, "_overlay_mode", False):
            # Two-step index lookup avoids joining two UNION ALL TEMP VIEWs.
            conn = self._ro_conn()
            base_bid = str((self._overlay_base_info or {}).get("build_id") or "")
            removed_aliases = self._overlay_alias_removed_set
            raw_hits = []
            for batch in self._batches(alias_ids):
                ph = ",".join("?" for _ in batch)
                for r in conn.execute(
                    f"SELECT m.entity_id, a.alias, a.alias_type, a.normalized_alias, a.alias_id "
                    f"FROM base.aliases AS a "
                    f"JOIN main.ov_members AS m ON m.base_entity_id = a.entity_id "
                    f" AND m.storage_mode IN ('inherited_full', 'field_override') "
                    f"WHERE a.build_id = ? AND a.alias_id IN ({ph})",
                    (base_bid, *batch),
                ):
                    eid_s, a_val_s, a_type_s, norm_s, aid_s = str(r[0]), str(r[1]), str(r[2]), str(r[3]), str(r[4])
                    if removed_aliases and (eid_s, a_type_s, norm_s) in removed_aliases:
                        continue
                    raw_hits.append((eid_s, a_val_s, a_type_s, norm_s, aid_s))
                for r in conn.execute(
                    f"SELECT entity_id, alias, alias_type, normalized_alias, alias_id "
                    f"FROM main.ov_alias_local WHERE alias_id IN ({ph})",
                    batch,
                ):
                    raw_hits.append((str(r[0]), str(r[1]), str(r[2]), str(r[3]), str(r[4])))
            if not raw_hits:
                return ()
            raw_hits.sort(key=lambda x: (-len(x[3].replace(" ", "")), x[3], x[2], x[0], x[4]))
            top_hits = raw_hits[:limit]
            ent_map = self._overlay_get_entity_headers_many(tuple(dict.fromkeys(x[0] for x in top_hits)))
            out_mentions = []
            for eid, a_val, a_type, _norm, _aid in top_hits:
                ent = ent_map.get(eid)
                if ent is None:
                    continue
                out_mentions.append({
                    "entity_id": eid,
                    "alias": a_val,
                    "alias_type": a_type,
                    "entity": ent,
                })
            return tuple(out_mentions)
        # A file holds one build. Hint that the small alias-ID set is the selective predicate.
        rows = self._connection.execute(
            """
            SELECT a.entity_id AS matched_entity_id,
                   a.alias AS matched_alias,
                   a.alias_type AS matched_alias_type,
                   a.normalized_alias,
                   e.entity_id,
                   e.identity_id,
                   e.form_id,
                   e.identity_primary,
                   e.name_zh,
                   e.name_en
            FROM aliases AS a
            JOIN entities AS e ON e.entity_id = a.entity_id
            WHERE likely(a.build_id = ?)
              AND a.alias_id IN (SELECT value FROM json_each(?))
            ORDER BY length(replace(a.normalized_alias, ' ', '')) DESC,
                     a.normalized_alias,
                     a.alias_type,
                     a.entity_id,
                     a.alias_id
            LIMIT ?
            """,
            (self.build_id, json.dumps(alias_ids), limit),
        ).fetchall()
        return tuple(
            {
                "entity_id": str(row["matched_entity_id"]),
                "alias": str(row["matched_alias"]),
                "alias_type": str(row["matched_alias_type"]),
                "entity": {
                    "entity_id": str(row["entity_id"]),
                    "identity_id": row["identity_id"],
                    "form_id": row["form_id"],
                    "identity_primary": bool(row["identity_primary"]),
                    "name_zh": row["name_zh"],
                    "name_en": row["name_en"],
                },
            }
            for row in rows
        )

    @cached_property
    def _overlay_alias_mention_index(
        self,
    ) -> tuple[tuple[tuple[str, int], ...], tuple[tuple[str, str, str, str, str], ...]]:
        """Compact 2-tuple scan keys + parallel metadata table for zero-SQL alias mention matching."""
        conn = self._ro_conn()
        base_bid = str((self._overlay_base_info or {}).get("build_id") or "")
        removed_aliases = self._overlay_alias_removed_set
        keys: list[tuple[str, int]] = []
        meta: list[tuple[str, str, str, str, str]] = []
        idx = 0
        for r in conn.execute(
            "SELECT m.entity_id, a.alias, a.alias_type, a.normalized_alias, a.alias_id "
            "FROM main.ov_members AS m "
            "JOIN base.aliases AS a ON a.build_id = ? AND a.entity_id = m.base_entity_id "
            "WHERE m.storage_mode IN ('inherited_full', 'field_override')",
            (base_bid,),
        ):
            norm_s = str(r[3])
            compact = alias_lookup_key(norm_s)
            if len(compact) < 2:
                continue
            eid_s, a_val_s, a_type_s, aid_s = str(r[0]), str(r[1]), str(r[2]), str(r[4])
            if removed_aliases and (eid_s, a_type_s, norm_s) in removed_aliases:
                continue
            keys.append((compact, idx))
            meta.append((eid_s, a_val_s, a_type_s, norm_s, aid_s))
            idx += 1
        for r in conn.execute(
            "SELECT entity_id, alias, alias_type, normalized_alias, alias_id FROM main.ov_alias_local"
        ):
            norm_s = str(r[3])
            compact = alias_lookup_key(norm_s)
            if len(compact) < 2:
                continue
            keys.append((compact, idx))
            meta.append((str(r[0]), str(r[1]), str(r[2]), norm_s, str(r[4])))
            idx += 1
        return tuple(keys), tuple(meta)

    @cached_property
    def _alias_mention_keys(self) -> tuple[tuple[str, str], ...]:
        # Read all keys sequentially, preserving the stable order used by iter_alias_records.
        source = "aliases AS a" if getattr(self, "_overlay_mode", False) else "aliases AS a NOT INDEXED"
        scope = ""
        if self.public_only:
            source += " JOIN entities AS e ON e.entity_id = a.entity_id AND e.build_id = a.build_id"
            scope = " AND e.subcategory NOT IN ('arrow', 'bolt')"
        rows = self._connection.execute(
            f"SELECT a.normalized_alias, a.alias_id FROM {source} WHERE a.build_id = ?{scope} ORDER BY a.alias_id",
            (self.build_id,),
        )
        return tuple((compact, str(row[1])) for row in rows if len(compact := alias_lookup_key(str(row[0]))) >= 2)

    def non_primary_form_entities(self) -> tuple[dict[str, Any], ...]:
        """Return compact metadata needed for derived form suffix mentions."""

        rows = self._connection.execute(
            """
            SELECT entity_id, identity_id, form_id, identity_primary, name_zh, name_en
            FROM entities
            WHERE build_id = ? AND form_id IS NOT NULL AND identity_primary = 0
              AND form_id NOT LIKE 'affinity:%'
            ORDER BY entity_id
            """,
            (self.build_id,),
        ).fetchall()
        return tuple(
            {
                "entity_id": str(row["entity_id"]),
                "identity_id": row["identity_id"],
                "form_id": row["form_id"],
                "identity_primary": False,
                "name_zh": row["name_zh"],
                "name_en": row["name_en"],
            }
            for row in rows
        )

    def _indexed_name_labels(self, name: str, limit: int) -> tuple[_NameLabel, ...] | None:
        # Only a mounted local overlay has an immutable effective view and
        # no public redaction. Use the ordinary reader in every other case.
        if not getattr(self, "_overlay_mode", False) or self.public_only or not self._overlay_base_info:
            return None
        with self._conn_lock:
            if self._closed:
                raise RepositoryVersionError("name lookup on a closed repository")
            if self._overlay_names is None:
                self._overlay_names = _load_overlay_names(self._connection, self.build_id)
            index = self._overlay_names
        if not index:
            return None
        normalized, raw = _exact_spellings(name)
        items = index.get(normalized, ())
        if raw != normalized:
            items = tuple(sorted(set(items).union(index.get(raw, ()))))
        return items[:limit]

    def find_name_labels(self, name: str, *, limit: int = 50) -> tuple[dict[str, Any], ...]:
        """Look up display labels with the same ordering and visibility as exact names."""
        self._validate_limit(limit)
        labels = self._indexed_name_labels(name, limit)
        if labels is not None:
            return tuple({"entity_id": eid, "entity_type": kind, "name_zh": zh} for eid, kind, zh in labels)
        return tuple(
            {field: row.get(field) for field in ("entity_id", "entity_type", "name_zh")}
            for row in self.find_entities_by_name(name, limit=limit)
        )

    def find_entities_by_name(self, name: str, *, limit: int = 50) -> tuple[dict[str, Any], ...]:
        self._validate_limit(limit)
        labels = self._indexed_name_labels(name, limit)
        if labels is not None:
            entities = self.get_entities_many(eid for eid, _, _ in labels)
            return tuple(entities[eid] for eid, _, _ in labels if eid in entities)
        normalized, raw_norm = _exact_spellings(name)
        if getattr(self, "_overlay_mode", False):
            # Alias coverage can be partial even for exact formal-name ties.
            # Match the same effective columns as the bounded index, including
            # when a public or oversized reader cannot use it.
            ids = tuple(row[0] for row in self._ro_conn().execute(
                "SELECT entity_id FROM entities WHERE build_id = ? "
                "AND (name_zh_normalized IN (?, ?) OR name_en_normalized IN (?, ?)) "
                "ORDER BY entity_id LIMIT ?",
                (self.build_id, normalized, raw_norm, normalized, raw_norm, limit),
            ))
            entities = self.get_entities_many(ids)
            return tuple(entities[eid] for eid in ids if eid in entities)
        # Ordering the bilingual OR directly can make SQLite walk the whole build in ID order.
        # Find IDs with each name index first, then limit the combined, ordered candidates.
        rows = self._connection.execute(
            """
            SELECT * FROM entities
            WHERE build_id = ? AND entity_id IN (
                SELECT entity_id FROM entities WHERE build_id = ? AND name_zh_normalized = ?
                UNION
                SELECT entity_id FROM entities WHERE build_id = ? AND name_en_normalized = ?
            )
            ORDER BY entity_id
            LIMIT ?
            """,
            (self.build_id, self.build_id, normalized, self.build_id, normalized, limit),
        ).fetchall()
        result: list[dict[str, Any]] = []
        for row in rows:
            value = self._redact_entity(self._decode_row("entities", row))
            if value is not None:
                result.append(value)
        return tuple(result)

    def iter_aliases(self) -> Iterator[str]:
        """Yield normalized-source alias values in stable ID order."""

        for row in self._connection.execute(
            """
            SELECT a.alias
            FROM aliases AS a
            JOIN entities AS e
              ON e.build_id = a.build_id AND e.entity_id = a.entity_id
            WHERE a.build_id = ?
              AND (? = 0 OR e.subcategory NOT IN ('arrow', 'bolt'))
            ORDER BY a.alias_id
            """,
            (self.build_id, int(self.public_only)),
        ):
            yield str(row[0])

    def iter_alias_records(self, *, limit: int | None = None) -> Iterator[dict[str, Any]]:
        """Yield alias identity rows for deterministic structured anchoring."""

        sql = """
            SELECT a.alias_id, a.entity_id, a.alias, a.normalized_alias, a.alias_type,
                   e.entity_type, e.is_dlc
            FROM aliases AS a
            JOIN entities AS e
              ON e.build_id = a.build_id AND e.entity_id = a.entity_id
            WHERE a.build_id = ?
              AND (? = 0 OR e.subcategory NOT IN ('arrow', 'bolt'))
            ORDER BY a.alias_id
        """
        parameters: tuple[Any, ...] = (self.build_id, int(self.public_only))
        if limit is not None:
            self._validate_limit(limit)
            sql += " LIMIT ?"
            parameters += (limit,)
        for row in self._connection.execute(sql, parameters):
            yield dict(row)

    def iter_entities(self, *, limit: int | None = None) -> Iterator[dict[str, Any]]:
        """Iterate entities in stable ID order for offline channel indexes."""

        for entity in self._iter_table("entities", limit=limit):
            value = self._redact_entity(entity)
            if value is not None:
                yield value

    def iter_retrieval_aliases(self) -> Iterator[dict[str, Any]]:
        """Reuse the structured channel's alias pass for mention lookup keys."""
        keys = []
        for row in self.iter_alias_records():
            normalized = str(row["normalized_alias"])
            compact = alias_lookup_key(normalized)
            if len(compact) >= 2:
                keys.append((compact, str(row["alias_id"])))
            yield row
        self.__dict__["_alias_mention_keys"] = tuple(keys)

    def random_entry_candidates(
        self, *, entity_type: str | None = None, scope: str = "all",
        exclude_entity_id: str | None = None, public_only: bool = False,
    ) -> tuple[str, ...]:
        """Select IDs only, with the same public entity exclusion as get_entity."""
        clauses = ["build_id = ?"]
        parameters: list[Any] = [self.build_id]
        if entity_type is not None:
            clauses.append("entity_type = ?")
            parameters.append(entity_type)
        if scope != "all":
            clauses.append("is_dlc = ?")
            parameters.append(int(scope == "dlc"))
        if exclude_entity_id is not None:
            clauses.append("entity_id != ?")
            parameters.append(exclude_entity_id)
        if self.public_only or public_only:
            clauses.append("NOT EXISTS (SELECT 1 FROM json_each(entities.source_refs_json) "
                           "WHERE json_extract(value, '$.source_id') = 'detail_recipe_ammo_candidates')")
        rows = self._connection.execute(
            "SELECT DISTINCT entity_id FROM entities WHERE " + " AND ".join(clauses)
            + " ORDER BY entity_id", parameters,
        )
        return tuple(row[0] for row in rows)


    def iter_retrieval_entities(self) -> Iterator[dict[str, Any]]:
        """Yield entity ranking metadata without decoding unused source JSON."""

        rows = self._connection.execute(
            """
            SELECT entity_id, game_id, entity_type, subcategory, name_zh, name_en,
                   name_zh_normalized, name_en_normalized,
                   identity_id, form_id, identity_primary, is_dlc
            FROM entities
            WHERE build_id = ?
              AND (? = 0 OR subcategory NOT IN ('arrow', 'bolt'))
            ORDER BY """ + ("entity_id" if getattr(self, "_overlay_mode", False) else "rowid"),
            (self.build_id, int(self.public_only)),
        )
        name_rows = []
        for row in rows:
            value = dict(row)
            name_rows.append((value["entity_id"], name_lookup_key(value.pop("name_zh_normalized") or ""),
                              name_lookup_key(value.pop("name_en_normalized") or ""), value["entity_type"], value["is_dlc"]))
            value["identity_primary"] = bool(value["identity_primary"])
            value["is_dlc"] = None if value["is_dlc"] is None else bool(value["is_dlc"])
            yield value
        self.__dict__["_name_contains_rows"] = tuple(name_rows)

    def iter_catalog_entities(self) -> Iterator[dict[str, Any]]:
        """Catalog metadata without loading proprietary source/description JSON."""
        if self.public_only:
            yield from self.iter_entities()
            return
        is_ov = getattr(self, "_overlay_mode", False)
        if is_ov:
            from elden_rag.storage.overlay import decode_overlay_description
        for row in self._connection.execute(
            "SELECT entity_id, entity_type, subcategory, name_zh, name_en, "
            "identity_id, identity_primary, is_dlc, description FROM entities WHERE build_id=? ORDER BY entity_id",
            (self.build_id,),
        ):
            val = dict(row)
            if is_ov and val.get("description") is not None:
                val["description"] = decode_overlay_description(val["description"])
            yield val

    def iter_retrieval_facts(self) -> Iterator[dict[str, Any]]:
        """Yield only fact columns consumed by StructuredRetriever."""

        order_col = "fact_id" if getattr(self, "_overlay_mode", False) else "rowid"
        rows = self._connection.execute(
            f"""
            SELECT fact_id, entity_id, fact_type, theme, subtype, relation,
                   basis, evidence, include_in_build
            FROM facts
            WHERE build_id = ?
            ORDER BY {order_col}
            """,
            (self.build_id,),
        )
        for row in rows:
            yield dict(row)

    def iter_retrieval_acquisitions(self) -> Iterator[dict[str, Any]]:
        """Yield only acquisition columns consumed by StructuredRetriever."""

        order_col = "acquisition_id" if getattr(self, "_overlay_mode", False) else "rowid"
        rows = self._connection.execute(
            f"""
            SELECT acquisition_id, entity_id, region, location,
                   acquisition_type, source_entity_id, earliest_stage,
                   is_repeatable, local_param_row_id, source_flag_id,
                   source_record_id, verification_status
            FROM acquisitions
            WHERE build_id = ?
            ORDER BY {order_col}
            """,
            (self.build_id,),
        )
        for row in rows:
            yield dict(row)

    def iter_retrieval_stats(self) -> Iterator[dict[str, Any]]:
        """Yield numeric fields without decoding unused structured payloads."""

        order_col = "stat_id" if getattr(self, "_overlay_mode", False) else "rowid"
        rows = self._connection.execute(
            f"""
            SELECT stat_id, entity_id, game_version, context,
                   damage_types_json, requirements_json, weight, fp_cost, stamina_cost,
                   status_buildup_json,
                   upgrade_level, affinity
            FROM stats
            WHERE build_id = ?
            ORDER BY {order_col}
            """,
            (self.build_id,),
        )
        for row in rows:
            value = dict(row)
            raw_damage_types = value.pop("damage_types_json")
            raw_requirements = value.pop("requirements_json")
            raw_status_buildup = value.pop("status_buildup_json")
            value["damage_types"] = (
                None if raw_damage_types is None else json.loads(raw_damage_types)
            )
            value["requirements"] = (
                None if raw_requirements is None else json.loads(raw_requirements)
            )
            value["status_buildup"] = (
                None if raw_status_buildup is None else json.loads(raw_status_buildup)
            )
            yield value

    def skills_for_weapon(
        self, entity_id: str, *, use_legacy_sql: bool = False
    ) -> tuple[dict[str, Any], ...]:
        """Return canonical skills bound to one weapon or shield."""

        if not use_legacy_sql:
            return skills_for_weapon_fast(self, entity_id)
        if not self._table_exists("weapon_skill_relations"):
            return ()
        modern = self._column_exists("weapon_skill_relations", "slot_role")
        order_by = (
            "r.is_primary DESC, r.slot_role, e.name_zh_normalized, r.skill_entity_id"
            if modern
            else "r.is_primary DESC, r.skill_entity_id"
        )
        rows = self._connection.execute(
            f"""
            SELECT r.*, e.game_id, e.entity_type, e.subcategory,
                   e.name_zh, e.name_en, e.description, e.is_dlc,
                   e.source_refs_json AS entity_source_refs_json
            FROM weapon_skill_relations AS r
            JOIN entities AS e
              ON e.build_id = r.build_id AND e.entity_id = r.skill_entity_id
            WHERE r.build_id = ? AND r.weapon_entity_id = ?
            ORDER BY {order_by}
            """,
            (self.build_id, entity_id),
        ).fetchall()
        return tuple(self._decode_skill_relation_row(row) for row in rows)

    def weapons_for_skill(
        self, entity_id: str, *, use_legacy_sql: bool = False
    ) -> tuple[dict[str, Any], ...]:
        """Return canonical weapon identities bound to one skill."""

        if not use_legacy_sql:
            return weapons_for_skill_fast(self, entity_id)
        if not self._table_exists("weapon_skill_relations"):
            return ()
        active_filter = (
            "AND r.slot_role = 'default_active'"
            if self._column_exists("weapon_skill_relations", "slot_role")
            else ""
        )
        members = self.article_member_ids(entity_id)
        member_predicate = ','.join('?' for _ in members)
        rows = self._connection.execute(
            f"""
            SELECT r.*, e.game_id, e.entity_type, e.subcategory,
                   e.name_zh, e.name_en, e.description, e.is_dlc,
                   e.source_refs_json AS entity_source_refs_json
            FROM weapon_skill_relations AS r
            JOIN entities AS e
              ON e.build_id = r.build_id AND e.entity_id = r.weapon_entity_id
            WHERE r.build_id = ? AND r.skill_entity_id IN ({member_predicate})
              {active_filter}
            ORDER BY e.name_zh_normalized, e.entity_id
            """,
            (self.build_id, *members),
        ).fetchall()
        return tuple(self._decode_skill_relation_row(row) for row in rows)

    def skill_references(
        self,
        skill_entity_id: str,
        *,
        weapon_entity_id: str | None = None,
    ) -> tuple[dict[str, Any], ...]:
        if not self._table_exists("skill_reference_values"):
            return ()
        clauses = ["build_id = ?", "skill_entity_id = ?"]
        parameters: list[Any] = [self.build_id, skill_entity_id]
        if weapon_entity_id is not None:
            clauses.append("(weapon_entity_id IS NULL OR weapon_entity_id = ?)")
            parameters.append(weapon_entity_id)
        rows = self._connection.execute(
            "SELECT * FROM skill_reference_values WHERE "
            + " AND ".join(clauses)
            + " ORDER BY action_label, reference_id",
            parameters,
        ).fetchall()
        return tuple(self._decode_row("skill_reference_values", row) for row in rows)

    def drops_for_creature(
        self, creature_entity_id: str, *, limit: int = 100, use_legacy_sql: bool = False
    ) -> tuple[dict[str, Any], ...]:
        """Return item identities linked to one creature; probabilities are absent."""

        self._validate_limit(limit)
        if not use_legacy_sql:
            return drops_for_creature_fast(self, creature_entity_id, limit=limit)
        if not self._table_exists("creature_drop_relations"):
            return ()
        rows = self._connection.execute(
            """
            SELECT r.*, e.game_id, e.entity_type, e.subcategory,
                   e.name_zh, e.name_en, e.is_dlc,
                   e.source_refs_json AS entity_source_refs_json
            FROM creature_drop_relations AS r
            JOIN entities AS e
              ON e.build_id = r.build_id AND e.entity_id = r.item_entity_id
            WHERE r.build_id = ? AND r.creature_entity_id = ?
            ORDER BY e.name_zh_normalized, e.entity_id
            LIMIT ?
            """,
            (self.build_id, creature_entity_id, limit),
        ).fetchall()
        return tuple(self._decode_drop_relation_row(row) for row in rows)

    def creatures_for_drop(
        self, item_entity_id: str, *, limit: int = 100, use_legacy_sql: bool = False
    ) -> tuple[dict[str, Any], ...]:
        """Return creature identities linked to one item; probabilities are absent."""

        self._validate_limit(limit)
        if not use_legacy_sql:
            return creatures_for_drop_fast(self, item_entity_id, limit=limit)
        if not self._table_exists("creature_drop_relations"):
            return ()
        rows = self._connection.execute(
            """
            SELECT r.*, e.game_id, e.entity_type, e.subcategory,
                   e.name_zh, e.name_en, e.is_dlc,
                   e.source_refs_json AS entity_source_refs_json
            FROM creature_drop_relations AS r
            JOIN entities AS e
              ON e.build_id = r.build_id AND e.entity_id = r.creature_entity_id
            WHERE r.build_id = ? AND r.item_entity_id = ?
            ORDER BY e.name_zh_normalized, e.entity_id
            LIMIT ?
            """,
            (self.build_id, item_entity_id, limit),
        ).fetchall()
        return tuple(self._decode_drop_relation_row(row) for row in rows)

    @staticmethod
    def skill_canonical_target(
        skill: Mapping[str, Any],
        weapons: tuple[Mapping[str, Any], ...],
    ) -> str:
        """Return the safe UI target for a dedicated one-to-one skill."""

        skill_entity_id = str(skill.get("skill_entity_id") or skill.get("entity_id") or "")
        if skill.get("subcategory") == "dedicated" and len(weapons) == 1:
            return f"{weapons[0]['weapon_entity_id']}#skill-{skill_entity_id.rsplit(':', 1)[-1]}"
        return skill_entity_id

    @staticmethod
    def _decode_skill_relation_row(row: sqlite3.Row) -> dict[str, Any]:
        value = dict(row)
        if isinstance(value.get("description"), str) and value["description"].startswith('{"_ov_desc":1,'):
            from elden_rag.storage.overlay import decode_overlay_description
            value["description"] = decode_overlay_description(value["description"])
        value["source_refs"] = json.loads(value.pop("source_refs_json"))
        value["gem_entity_ids"] = json.loads(value.pop("gem_entity_ids_json", "[]"))
        value["entity_source_refs"] = json.loads(value.pop("entity_source_refs_json"))
        value["is_primary"] = bool(value["is_primary"])
        value["slot_role"] = value.get("slot_role", "default_active")
        value["is_default"] = bool(value.get("is_default", value["is_primary"]))
        value["is_replaceable"] = bool(value.get("is_replaceable", False))
        value["compatibility_category"] = value.get("compatibility_category")
        value["resolution_status"] = value.get("resolution_status", "unresolved")
        value["is_dlc"] = bool(value["is_dlc"])
        return value

    @staticmethod
    def _decode_drop_relation_row(row: sqlite3.Row) -> dict[str, Any]:
        value = dict(row)
        for column in (
            "npc_param_ids_json",
            "item_lot_ids_json",
            "source_refs_json",
            "entity_source_refs_json",
        ):
            value[column.removesuffix("_json")] = json.loads(value.pop(column))
        value["is_dlc"] = bool(value["is_dlc"])
        return value

    def _table_exists(self, table: str) -> bool:
        if getattr(self, "_overlay_mode", False):
            if self._connection.execute(
                "SELECT 1 FROM sqlite_temp_master WHERE type IN ('table', 'view') AND name = ?",
                (table,),
            ).fetchone() is not None:
                return True
        return self._connection.execute(
            "SELECT 1 FROM sqlite_master WHERE type IN ('table', 'view') AND name = ?",
            (table,),
        ).fetchone() is not None

    def _column_exists(self, table: str, column: str) -> bool:
        if not self._table_exists(table):
            return False
        return any(
            row[1] == column
            for row in self._connection.execute(f"PRAGMA table_info({table})").fetchall()
        )

    def iter_facts(self, *, limit: int | None = None) -> Iterator[dict[str, Any]]:
        yield from self._iter_table("facts", limit=limit)

    def iter_stats(self, *, limit: int | None = None) -> Iterator[dict[str, Any]]:
        yield from self._iter_table("stats", limit=limit)

    def iter_acquisitions(self, *, limit: int | None = None) -> Iterator[dict[str, Any]]:
        yield from self._iter_table("acquisitions", limit=limit)

    def search_chunks_fts(
        self, match_query: str, *, limit: int = 200,
        entity_types: tuple[str, ...] = (), content_scope: str = "all",
        entity_ids: tuple[str, ...] = (),
        allowed_entity_ids: frozenset[str] | None = None,
    ) -> tuple[dict[str, Any], ...]:
        """Read FTS candidates with their linked entity and BM25 diagnostic.

        FTS is an external-content projection, so the returned chunk is always
        joined back to ``chunks``.  No FTS row is allowed to become a fact on
        its own; callers may discard unlinked chunks while preserving the
        channel diagnostic.
        """

        self._validate_limit(limit)
        scope_sql, scope_parameters = self._entity_scope_sql(entity_types, content_scope, allowed_entity_ids)
        if not isinstance(match_query, str) or not match_query.strip():
            return ()
        # Filter linked result entities before the candidate budget, while
        # retaining chunks whose own source type differs (e.g. dialogue).
        clauses = ["chunks_fts MATCH ?", "(? = 0 OR c.publicly_releasable = 1)"]
        parameters: list[Any] = [self.build_id, match_query, int(self.public_only)]
        if scope_sql:
            clauses.append(scope_sql.removeprefix("AND "))
            parameters.extend(scope_parameters)
        if entity_ids:
            clauses.append(f"e.entity_id IN ({','.join('?' for _ in entity_ids)})")
            parameters.extend(entity_ids)
        parameters.append(limit)
        if getattr(self, "_overlay_mode", False):
            return self._search_overlay_chunks_fts(
                match_query,
                limit=limit,
                entity_types=entity_types,
                content_scope=content_scope,
                entity_ids=entity_ids,
                allowed_entity_ids=allowed_entity_ids,
            )
        projection = getattr(self, '_serving_reads', None)
        projected = projection is not None and projection.kind == 'rag'
        if projected:
            return self._ranked_fts_rows(match_query, limit=limit, entity_types=entity_types,
                                         content_scope=content_scope, entity_ids=entity_ids,
                                         allowed_entity_ids=allowed_entity_ids)
        try:
            rows = self._connection.execute(
                f"""
                SELECT c.*,
                       e.entity_id AS matched_entity_id,
                       e.entity_type AS matched_entity_type,
                       e.is_dlc AS matched_entity_is_dlc,
                       ce.method AS matched_link_method,
                       ce.matched_value AS matched_value,
                       bm25(chunks_fts) AS bm25_score
                FROM chunks_fts
                JOIN chunks AS c ON c.rowid = chunks_fts.rowid
                               AND c.build_id = ?
                LEFT JOIN chunk_entities AS ce
                       ON ce.build_id = c.build_id AND ce.chunk_id = c.chunk_id
                LEFT JOIN entities AS e
                       ON e.build_id = ce.build_id AND e.entity_id = ce.entity_id
                WHERE {' AND '.join(clauses)}
                ORDER BY bm25(chunks_fts), c.chunk_id, COALESCE(e.entity_id, '')
                LIMIT ?
                """,
                parameters,
            ).fetchall()
        except sqlite3.Error as exc:
            raise ValueError(f"invalid FTS query: {exc}") from exc
        result: list[dict[str, Any]] = []
        for row in rows:
            values = self._decode_row("chunks", row)
            values["matched_entity_id"] = row["matched_entity_id"]
            values["matched_entity_type"] = row["matched_entity_type"]
            values["matched_entity_is_dlc"] = row["matched_entity_is_dlc"]
            values["matched_link_method"] = row["matched_link_method"]
            values["matched_value"] = row["matched_value"]
            values["bm25_score"] = float(row["bm25_score"])
            result.append(values)
        return tuple(result)

    def _search_overlay_chunks_fts(
        self,
        match_query: str,
        *,
        limit: int,
        entity_types: tuple[str, ...],
        content_scope: str,
        entity_ids: tuple[str, ...],
        allowed_entity_ids: frozenset[str] | None,
    ) -> tuple[dict[str, Any], ...]:
        """Dual-channel FTS5 over inherited baseline chunks + local delta chunks.

        Stale, overridden, and tombstoned baseline chunks are excluded via the
        ``ov_chunks_inherited`` allowlist BEFORE Top-K truncation, and entity scope
        metadata is hydrated via primary-key point lookups (never joining the 3-way
        `entities` UNION ALL view).
        """
        base_bid = str((self._overlay_base_info or {}).get("build_id") or "")
        conn = self._ro_conn()
        has_inh_chunks = getattr(self, "_overlay_has_inherited_chunks", None)
        if has_inh_chunks is None:
            has_inh_chunks = (
                conn.execute("SELECT 1 FROM main.ov_chunks_inherited LIMIT 1").fetchone()
                is not None
            )
            self._overlay_has_inherited_chunks = has_inh_chunks

        has_scope_filter = bool(entity_types or content_scope != "all" or allowed_entity_ids is not None or entity_ids)
        fetch_limit = max(limit * 16, 400) if has_scope_filter else limit
        eid_filter_set: frozenset[str] | None = None
        if entity_ids and allowed_entity_ids is not None:
            eid_filter_set = frozenset(entity_ids) & allowed_entity_ids
        elif entity_ids:
            eid_filter_set = frozenset(entity_ids)
        elif allowed_entity_ids is not None:
            eid_filter_set = allowed_entity_ids

        base_rows: list[sqlite3.Row] = []
        local_rows: list[sqlite3.Row] = []
        try:
            if has_inh_chunks:
                base_rows = conn.execute(
                    """
                    SELECT ic.chunk_id AS chunk_id,
                           ? AS build_id,
                           ic.evidence_id AS evidence_id,
                           bc.content_type,
                           COALESCE(ic.category_override, bc.category) AS category,
                           bc.subcategory,
                           bc.title,
                           bc.text,
                           bc.language,
                           COALESCE(ic.document_ids_json, bc.document_ids_json) AS document_ids_json,
                           COALESCE(ic.document_spans_json, bc.document_spans_json) AS document_spans_json,
                           bc.overlap_document_ids_json,
                           bc.sequence_index,
                           bc.sequence_count,
                           bc.scene_id,
                           bc.speaker,
                           COALESCE(ic.entity_ids_json, bc.entity_ids_json) AS entity_ids_json,
                           bc.evidence_kind,
                           bc.evidence_strength,
                           COALESCE(sp.payload_json, ic.sources_json) AS sources_json,
                           COALESCE(ic.game_version_override, bc.game_version) AS game_version,
                           COALESCE(ic.data_version_override, bc.data_version) AS data_version,
                           bc.rule_version,
                           bc.content_hash,
                           CASE WHEN ic.has_is_dlc_override = 1 THEN ic.is_dlc_override ELSE bc.is_dlc END AS is_dlc,
                           bc.publicly_releasable,
                           ic.entity_id AS matched_entity_id,
                           ce.method AS matched_link_method,
                           ce.matched_value AS matched_value,
                           bm25(chunks_fts) AS bm25_score
                    FROM base.chunks_fts
                    JOIN base.chunks AS bc ON bc.rowid = base.chunks_fts.rowid AND bc.build_id = ?
                    JOIN main.ov_chunks_inherited AS ic ON ic.base_chunk_id = bc.chunk_id
                    LEFT JOIN main.ov_source_pool AS sp ON sp.ref_id = ic.source_ref_id
                    LEFT JOIN base.chunk_entities AS ce ON ce.build_id = bc.build_id AND ce.chunk_id = bc.chunk_id
                    WHERE chunks_fts MATCH ? AND (? = 0 OR bc.publicly_releasable = 1)
                    ORDER BY bm25(chunks_fts), ic.chunk_id, ic.entity_id
                    LIMIT ?
                    """,
                    (self.build_id, base_bid, match_query, int(self.public_only), fetch_limit),
                ).fetchall()

            local_rows = conn.execute(
                """
                SELECT c.chunk_id,
                       ? AS build_id,
                       c.evidence_id,
                       c.content_type,
                       c.category,
                       c.subcategory,
                       c.title,
                       c.text,
                       c.language,
                       c.document_ids_json,
                       c.document_spans_json,
                       c.overlap_document_ids_json,
                       c.sequence_index,
                       c.sequence_count,
                       c.scene_id,
                       c.speaker,
                       c.entity_ids_json,
                       c.evidence_kind,
                       c.evidence_strength,
                       COALESCE(sp.payload_json, c.sources_json) AS sources_json,
                       c.game_version,
                       c.data_version,
                       c.rule_version,
                       c.content_hash,
                       c.is_dlc,
                       c.publicly_releasable,
                       ce.entity_id AS matched_entity_id,
                       ce.method AS matched_link_method,
                       ce.matched_value AS matched_value,
                       bm25(ov_chunks_fts) AS bm25_score
                FROM main.ov_chunks_fts
                JOIN main.ov_chunks_local AS c ON c.rowid = main.ov_chunks_fts.rowid
                LEFT JOIN main.ov_source_pool AS sp ON sp.ref_id = c.source_ref_id
                LEFT JOIN main.ov_chunk_entities_local AS ce ON ce.chunk_id = c.chunk_id
                WHERE ov_chunks_fts MATCH ? AND (? = 0 OR c.publicly_releasable = 1)
                ORDER BY bm25(ov_chunks_fts), c.chunk_id, COALESCE(ce.entity_id, '')
                LIMIT ?
                """,
                (self.build_id, match_query, int(self.public_only), fetch_limit),
            ).fetchall()
        except sqlite3.Error as exc:
            raise ValueError(f"invalid FTS query: {exc}") from exc

        all_rows = (*base_rows, *local_rows)
        if not all_rows:
            return ()
        cand_eids = tuple(dict.fromkeys(str(r["matched_entity_id"]) for r in all_rows if r["matched_entity_id"]))
        ent_map = self._overlay_get_entities_many(cand_eids)
        type_set = set(entity_types) if entity_types else None

        combined: list[dict[str, Any]] = []
        for row in all_rows:
            eid = str(row["matched_entity_id"] or "")
            ent = ent_map.get(eid)
            if ent is None:
                continue
            if type_set is not None and ent.get("entity_type") not in type_set:
                continue
            if content_scope == "base" and ent.get("is_dlc") != 0:
                continue
            if content_scope == "dlc" and ent.get("is_dlc") != 1:
                continue
            if eid_filter_set is not None and eid not in eid_filter_set:
                continue
            values = self._decode_row("chunks", row)
            values["matched_entity_id"] = eid
            values["matched_entity_type"] = ent.get("entity_type")
            values["matched_entity_is_dlc"] = ent.get("is_dlc")
            values["matched_link_method"] = row["matched_link_method"]
            values["matched_value"] = row["matched_value"]
            values["bm25_score"] = float(row["bm25_score"])
            combined.append(values)

        combined.sort(
            key=lambda r: (
                float(r["bm25_score"]),
                str(r["chunk_id"]),
                str(r.get("matched_entity_id") or ""),
            )
        )
        return tuple(combined[:limit])

    def _ranked_fts_rows(self, match_query: str, *, limit: int, entity_types: tuple[str, ...],
                         content_scope: str, entity_ids: tuple[str, ...],
                         allowed_entity_ids: frozenset[str] | None) -> tuple[dict[str, Any], ...]:
        projection = self._serving_reads
        # Let FTS5 order its compact matches. Read all ties at the boundary,
        # then apply the existing chunk/entity tie breakers and row budget.
        # Scopes filter linked entities before counting towards that budget.
        cursor = None
        selected = []
        boundary = None
        try:
            cursor = self._connection.execute(
                "SELECT rowid,rank FROM chunks_fts WHERE chunks_fts MATCH ? AND rank MATCH 'bm25()' ORDER BY rank",
                (match_query,))
            done = False
            while not done:
                batch = cursor.fetchmany(128)
                if not batch:
                    break
                links = projection.fts_links([row[0] for row in batch],entity_types=entity_types,
                    content_scope=content_scope,entity_ids=entity_ids,allowed_entity_ids=allowed_entity_ids,
                    public_only=self.public_only)
                for rowid,score in batch:
                    if boundary is not None and score>boundary:
                        done = True
                        break
                    for link in links.get(rowid,()):
                        selected.append({**link,'bm25_score':float(score)})
                    if boundary is None and len(selected)>=limit:
                        boundary = score
        except sqlite3.Error as exc:
            raise ValueError(f'invalid FTS query: {exc}') from exc
        finally:
            if cursor is not None:
                cursor.close()
        selected.sort(key=lambda row:(row['bm25_score'],row['chunk_id'],row['entity_id'] or ''))
        selected = selected[:limit]
        chunks = projection.chunk_rows({row['chunk_id'] for row in selected})
        result = []
        for row in selected:
            if row['chunk_id'] not in chunks:
                raise RepositoryVersionError('Serving read projection is missing a selected chunk')
            result.append({**chunks[row['chunk_id']], 'matched_entity_id':row['entity_id'],
                           'matched_entity_type':row['entity_type'],'matched_entity_is_dlc':row['is_dlc'],
                           'matched_link_method':row['method'],'matched_value':row['matched_value'],
                           'bm25_score':row['bm25_score']})
        return tuple(result)

    def ranked_chunk_evidence(self, entities: dict[str, Any], **kwargs: Any
                              ) -> tuple[dict[str, tuple[str, ...]], dict[str, dict[str, Any]]] | None:
        projection = getattr(self, '_serving_reads', None)
        if projection is None or projection.kind!='rag':
            return None
        return projection.ranked_evidence(entities,public_only=self.public_only,**kwargs)

    @staticmethod
    def _entity_scope_sql(
        entity_types: tuple[str, ...], content_scope: str,
        allowed_entity_ids: frozenset[str] | None = None,
    ) -> tuple[str, tuple[Any, ...]]:
        """Internal SQL predicates for the linked result entity alias ``e``."""
        if content_scope not in {"all", "base", "dlc"}:
            raise ValueError("content_scope must be all, base, or dlc")
        clauses: list[str] = []
        parameters: list[Any] = []
        if allowed_entity_ids is not None:
            # One bound JSON parameter avoids SQLite variable-count limits.
            clauses.append("e.entity_id IN (SELECT value FROM json_each(?))")
            parameters.append(json.dumps(sorted(allowed_entity_ids)))
        if entity_types:
            clauses.append(f"e.entity_type IN ({','.join('?' for _ in entity_types)})")
            parameters.extend(entity_types)
        if content_scope != "all":
            clauses.append("e.is_dlc = ?")
            parameters.append(int(content_scope == "dlc"))
        return ("AND " + " AND ".join(clauses) if clauses else "", tuple(parameters))

    def chunks_for_entity(
        self, entity_id: str, *, limit: int = 100, use_legacy_sql: bool = False
    ) -> tuple[dict[str, Any], ...]:
        self._validate_limit(limit)
        if not use_legacy_sql:
            return chunks_for_entity_fast(self, entity_id, limit=limit)
        rows = self._connection.execute(
            """
            SELECT c.*
            FROM chunks AS c
            JOIN chunk_entities AS ce
              ON ce.build_id = c.build_id AND ce.chunk_id = c.chunk_id
            JOIN entities AS e
              ON e.build_id = ce.build_id AND e.entity_id = ce.entity_id
            WHERE ce.build_id = ? AND ce.entity_id = ?
              AND (? = 0 OR c.publicly_releasable = 1)
            ORDER BY
              CASE
                WHEN replace(lower(trim(c.title)), ' ', '') IN (
                  replace(e.name_zh_normalized, ' ', ''),
                  replace(e.name_en_normalized, ' ', '')
                ) THEN 0
                WHEN (
                  length(replace(e.name_zh_normalized, ' ', '')) > 0
                  AND instr(
                    replace(lower(trim(c.title)), ' ', ''),
                    replace(e.name_zh_normalized, ' ', '')
                  ) > 0
                ) OR (
                  length(replace(e.name_en_normalized, ' ', '')) > 0
                  AND instr(
                    replace(lower(trim(c.title)), ' ', ''),
                    replace(e.name_en_normalized, ' ', '')
                  ) > 0
                ) THEN 1
                ELSE 2
              END,
              c.chunk_id
            LIMIT ?
            """,
            (self.build_id, entity_id, int(self.public_only), limit),
        ).fetchall()
        return tuple(self._decode_row("chunks", row) for row in rows)

    def entities_for_chunks(
        self, chunk_ids: Iterable[str], *, limit: int = 12
    ) -> dict[str, tuple[dict[str, Any], ...]]:
        """Return visible entity identities in the same order as individual chunk lookups."""

        self._validate_limit(limit)
        return entities_for_chunks_fast(self, self._normalise_id_batch(chunk_ids), limit=limit)

    def entities_for_chunk(
        self, chunk_id: str, *, limit: int = 12, use_legacy_sql: bool = False
    ) -> tuple[dict[str, Any], ...]:
        """Return stable entity identities linked to one evidence chunk."""

        self._validate_limit(limit)
        if not use_legacy_sql:
            return entities_for_chunk_fast(self, chunk_id, limit=limit)
        rows = self._connection.execute(
            """
            SELECT e.*
            FROM chunk_entities AS ce
            JOIN entities AS e
              ON e.build_id = ce.build_id AND e.entity_id = ce.entity_id
            WHERE ce.build_id = ? AND ce.chunk_id = ?
            ORDER BY e.entity_id
            LIMIT ?
            """,
            (self.build_id, chunk_id, limit),
        ).fetchall()
        return tuple(
            value
            for row in rows
            if (value := self._redact_entity(self._decode_row("entities", row)))
            is not None
        )

    def chunks_for_entities(
        self,
        entity_ids: Iterable[str],
        *,
        limit: int = 100,
    ) -> dict[str, tuple[dict[str, Any], ...]]:
        """Read chunks for many entities with bounded SQL batches.

        ``limit`` is applied independently for each entity, matching
        ``chunks_for_entity`` while avoiding a query round trip per candidate.
        """

        self._validate_limit(limit)
        ids = self._normalise_id_batch(entity_ids)
        projection = getattr(self, '_serving_reads', None)
        if projection is not None and projection.kind == 'rag':
            return projection.chunks(ids, limit=limit, public_only=self.public_only)
        grouped: dict[str, list[dict[str, Any]]] = {entity_id: [] for entity_id in ids}
        if getattr(self, "_overlay_mode", False):
            # Two-step indexed lookup avoids SQLite materializing the entire
            # chunks UNION ALL overlay view when joining against chunk_entities.
            pairs_by_entity: dict[str, list[str]] = {entity_id: [] for entity_id in ids}
            needed_chunk_ids: list[str] = []
            seen_chunk_ids: set[str] = set()
            for batch in self._batches(ids):
                placeholders = ",".join("?" for _ in batch)
                pair_rows = self._connection.execute(
                    f"""
                    SELECT entity_id, chunk_id
                    FROM chunk_entities
                    WHERE build_id = ? AND entity_id IN ({placeholders})
                    ORDER BY entity_id, chunk_id
                    """,
                    (self.build_id, *batch),
                ).fetchall()
                for row in pair_rows:
                    eid = str(row["entity_id"])
                    cid = str(row["chunk_id"])
                    bucket = pairs_by_entity.get(eid)
                    if bucket is None:
                        continue
                    # Over-fetch slightly only when public_only may filter some chunks.
                    if not self.public_only and len(bucket) >= limit:
                        continue
                    bucket.append(cid)
                    if cid not in seen_chunk_ids:
                        seen_chunk_ids.add(cid)
                        needed_chunk_ids.append(cid)
            chunks_by_id: dict[str, dict[str, Any]] = {}
            for chunk_batch in self._batches(needed_chunk_ids):
                placeholders = ",".join("?" for _ in chunk_batch)
                chunk_rows = self._connection.execute(
                    f"""
                    SELECT *
                    FROM chunks
                    WHERE build_id = ? AND chunk_id IN ({placeholders})
                      AND (? = 0 OR publicly_releasable = 1)
                    """,
                    (self.build_id, *chunk_batch, int(self.public_only)),
                ).fetchall()
                for row in chunk_rows:
                    decoded = self._decode_row("chunks", row)
                    chunks_by_id[str(decoded["chunk_id"])] = decoded
            for eid in ids:
                out = grouped[eid]
                for cid in pairs_by_entity[eid]:
                    if len(out) >= limit:
                        break
                    chunk = chunks_by_id.get(cid)
                    if chunk is not None:
                        out.append(chunk)
            return {entity_id: tuple(grouped[entity_id]) for entity_id in ids}

        for batch in self._batches(ids):
            # A single literal lets SQLite walk the build in chunk order. A one-row
            # subquery allows the existing (build_id, entity_id) index to seek instead.
            placeholders = "SELECT ?" if len(batch) == 1 else ",".join("?" for _ in batch)
            rows = self._connection.execute(
                f"""
                SELECT ce.entity_id AS linked_entity_id, c.*
                FROM chunks AS c
                JOIN chunk_entities AS ce
                  ON ce.build_id = c.build_id AND ce.chunk_id = c.chunk_id
                WHERE ce.build_id = ? AND ce.entity_id IN ({placeholders})
                  AND (? = 0 OR c.publicly_releasable = 1)
                ORDER BY ce.entity_id, c.chunk_id
                """,
                (self.build_id, *batch, int(self.public_only)),
            ).fetchall()
            for row in rows:
                entity_id = str(row["linked_entity_id"])
                if entity_id in grouped and len(grouped[entity_id]) < limit:
                    value = self._decode_row("chunks", row)
                    value.pop("linked_entity_id", None)
                    grouped[entity_id].append(value)
        return {entity_id: tuple(grouped[entity_id]) for entity_id in ids}

    def chunks_for_evidence(self, entity_ids: Iterable[str], *, content_types: frozenset[str],
                            limit: int = 10000) -> dict[str, tuple[dict[str, Any], ...]]:
        self._validate_limit(limit)
        ids = self._normalise_id_batch(entity_ids)
        projection = getattr(self, '_serving_reads', None)
        if projection is not None and projection.kind == 'rag':
            return projection.chunks(ids,limit=limit,public_only=self.public_only,content_types=content_types)
        return {eid:tuple(row for row in rows if row['content_type'] in content_types)
                for eid,rows in self.chunks_for_entities(ids,limit=limit).items()}

    def entities_citing_any(self, references: Mapping[str, tuple[dict[str, Any], ...]]) -> frozenset[str]:
        """Check caller-supplied provenance without returning the owner's text or redacted references."""
        matched = set()
        for batch in self._batches(self._normalise_id_batch(references)):
            slots = ",".join("?" for _ in batch)
            rows = self._connection.execute(
                f"SELECT entity_id, source_refs_json FROM entities WHERE build_id=? AND entity_id IN ({slots})",
                (self.build_id, *batch),
            )
            for row in rows:
                entity = self._decode_row("entities", row)
                declared = entity.get("source_refs")
                if (isinstance(declared, list) and self._redact_entity(entity) is not None
                        and any(ref in declared for ref in references[row["entity_id"]])):
                    matched.add(row["entity_id"])
        return frozenset(matched)

    def registered_fact_sources(self, refs: tuple[dict[str, Any], ...]) -> tuple[dict[str, Any], ...]:
        """Confirm only submitted P0 references. Unrelated sources on the same build stay private."""
        result = []
        source_ids = (ref["source_id"] for ref in refs)
        for batch in self._batches(self._normalise_id_batch(source_ids)):
            slots = ",".join("?" for _ in batch)
            rows = self._connection.execute(
                f"""SELECT source_id, kind, path, revision, captured_at, game_version, license, usage_restrictions
                    FROM sources WHERE build_id=? AND dataset IS NULL AND kind='fact'
                    AND source_id IN ({slots})""", (self.build_id, *batch),
            )
            result.extend(dict(row) for row in rows)
        return tuple(ref for ref in refs if ref in result)

    def facts_for_entities(self, entity_ids: Iterable[str]) -> dict[str, tuple[dict[str, Any], ...]]:
        return self._structured_rows_for_entities("facts", "fact_id", entity_ids)

    def stats_for_entities(self, entity_ids: Iterable[str]) -> dict[str, tuple[dict[str, Any], ...]]:
        return self._structured_rows_for_entities("stats", "stat_id", entity_ids)

    def acquisitions_for_entities(
        self, entity_ids: Iterable[str]
    ) -> dict[str, tuple[dict[str, Any], ...]]:
        if getattr(self, "_overlay_mode", False):
            from elden_rag.storage.overlay import (
                overlay_linked_acquisitions_select_sql,
                overlay_linked_acquisitions_v2_select_sql,
            )

            conn = self._ro_conn()
            ids = self._normalise_id_batch(entity_ids)
            base_info = self._overlay_base_info or {}
            base_bid = str(base_info.get("build_id") or "")
            linked_queries = []
            if self._overlay_has_acq_linked:
                linked_queries.append(overlay_linked_acquisitions_select_sql("?", "?", by_entity=True))
            if base_info.get("has_acq_linked_v2"):
                linked_queries.append(overlay_linked_acquisitions_v2_select_sql("?", "?", by_entity=True))
            grouped: dict[str, list[dict[str, Any]]] = {eid: [] for eid in ids}
            for batch in self._batches(ids):
                ph = ",".join("?" for _ in batch)
                # Keep the requested IDs outermost. Even a single article with
                # eleven levels can otherwise trigger a full baseline scan.
                selected = ",".join("(?)" for _ in batch)
                base_rows = conn.execute(
                    f"""
                    WITH selected(entity_id) AS (VALUES {selected})
                    SELECT a.acquisition_id, ? AS build_id, m.entity_id AS entity_id,
                           a.region, a.location, a.acquisition_type, a.source_entity_id,
                           a.requirements_json, a.prerequisites_json, a.earliest_stage,
                           a.is_repeatable, a.local_param_row_id, a.source_flag_id,
                           a.source_record_id, a.source_tags_json, a.verification_status,
                           COALESCE(sp.payload_json, a.source_refs_json) AS source_refs_json
                    FROM selected
                    CROSS JOIN main.ov_members AS m ON m.entity_id = selected.entity_id
                    CROSS JOIN base.acquisitions AS a ON a.build_id = ? AND a.entity_id = m.base_entity_id
                    LEFT JOIN main.ov_source_pool AS sp ON sp.ref_id = m.source_ref_id
                    WHERE m.storage_mode IN ('inherited_full', 'field_override')
                      AND NOT EXISTS (
                          SELECT 1 FROM main.ov_acquisitions_removed AS r
                          WHERE r.acquisition_id = a.acquisition_id
                      )
                    """,
                    (*batch, self.build_id, base_bid),
                ).fetchall()
                local_rows = conn.execute(
                    f"""
                    SELECT l.acquisition_id, ? AS build_id, l.entity_id,
                           l.region, l.location, l.acquisition_type, l.source_entity_id,
                           l.requirements_json, l.prerequisites_json, l.earliest_stage,
                           l.is_repeatable, l.local_param_row_id, l.source_flag_id,
                           l.source_record_id, l.source_tags_json, l.verification_status,
                           COALESCE(sp.payload_json, l.source_refs_json) AS source_refs_json
                    FROM main.ov_acquisitions_local AS l
                    LEFT JOIN main.ov_source_pool AS sp ON sp.ref_id = l.source_ref_id
                    WHERE l.entity_id IN ({ph})
                    """,
                    (self.build_id, *batch),
                ).fetchall()
                linked_rows = [
                    row for sql in linked_queries
                    for row in conn.execute(
                        f"{sql} WHERE ln.entity_id IN ({ph})", (self.build_id, base_bid, *batch)
                    )
                ]
                for row in (*base_rows, *local_rows, *linked_rows):
                    val = self._decode_row("acquisitions", row)
                    eid = str(val.get("entity_id") or "")
                    if eid in grouped:
                        grouped[eid].append(val)
            for eid in grouped:
                grouped[eid].sort(key=lambda r: str(r.get("acquisition_id") or ""))
            return {eid: tuple(grouped[eid]) for eid in ids}
        return self._structured_rows_for_entities("acquisitions", "acquisition_id", entity_ids)

    def relations_for_entity(self, entity_id: str, *, limit: int = 100) -> tuple[dict[str, Any], ...]:
        self._validate_limit(limit)
        rows = self._connection.execute(
            """
            SELECT * FROM relations
            WHERE build_id = ? AND (source_entity_id = ? OR target_entity_id = ?)
            ORDER BY relationship_id
            LIMIT ?
            """,
            (self.build_id, entity_id, entity_id, limit),
        ).fetchall()
        return tuple(self._decode_row("relations", row) for row in rows)

    def relations_for_entities(
        self,
        entity_ids: Iterable[str],
        *,
        limit: int = 10000,
    ) -> dict[str, tuple[dict[str, Any], ...]]:
        self._validate_limit(limit)
        ids = self._normalise_id_batch(entity_ids)
        grouped: dict[str, list[dict[str, Any]]] = {entity_id: [] for entity_id in ids}
        for batch in self._batches(ids):
            placeholders = ",".join("?" for _ in batch)
            rows = self._connection.execute(
                f"""
                SELECT * FROM relations
                WHERE build_id = ?
                  AND (source_entity_id IN ({placeholders})
                       OR target_entity_id IN ({placeholders}))
                ORDER BY relationship_id
                """,
                (self.build_id, *batch, *batch),
            ).fetchall()
            for row in rows:
                value = self._decode_row("relations", row)
                endpoints = {
                    str(value.get("source_entity_id") or ""),
                    str(value.get("target_entity_id") or ""),
                }
                for entity_id in endpoints.intersection(grouped):
                    if len(grouped[entity_id]) < limit:
                        relationship_id = str(value.get("relationship_id") or "")
                        if relationship_id and all(
                            str(item.get("relationship_id") or "") != relationship_id
                            for item in grouped[entity_id]
                        ):
                            grouped[entity_id].append(value)
        return {entity_id: tuple(grouped[entity_id]) for entity_id in ids}

    def relation_adjacency(
        self,
        entity_ids: Iterable[str] | str,
        *,
        limit: int = 10000,
    ) -> dict[str, tuple[dict[str, Any], ...]]:
        """Return reviewed relation rows incident to each requested node.

        This is the graph-facing name for the existing batched relation
        lookup.  It deliberately returns stored rows under both endpoints;
        traversal decides how a directed or symmetric edge is walked while
        the row's original direction remains untouched.
        """

        values = (entity_ids,) if isinstance(entity_ids, str) else entity_ids
        return self.relations_for_entities(values, limit=limit)

    adjacent_relations = relation_adjacency
    relations_for_nodes = relation_adjacency
    adjacent_relations_for_entities = relation_adjacency
    adjacent_relations_for_entity = relations_for_entity

    def relation_count(self) -> int:
        """Return the number of reviewed relationship rows in this build."""

        return int(
            self._connection.execute(
                "SELECT COUNT(*) FROM relations WHERE build_id = ?",
                (self.build_id,),
            ).fetchone()[0]
        )

    def has_foreign_chunk_sources(self, dataset_id: str) -> bool:
        """Check source ownership without loading chunk text or other JSON fields."""
        ov_defaults = getattr(self, "_overlay_source_defaults", None)
        default_ds = ov_defaults.get("dataset") if isinstance(ov_defaults, dict) else None
        if default_ds is not None:
            sql = """
                  SELECT 1 FROM chunks AS c LEFT JOIN json_each(c.sources_json) AS source
                  WHERE c.build_id = ? AND (json_type(c.sources_json) != 'array'
                      OR source.value IS NULL
                      OR COALESCE(
                          json_extract(source.value, '$.dataset'),
                          CASE WHEN json_extract(source.value, '$.i') IS NOT NULL THEN ? ELSE NULL END
                      ) IS NOT ?)
            """
            params: tuple[Any, ...] = (self.build_id, default_ds, dataset_id)
        else:
            sql = """
                  SELECT 1 FROM chunks AS c LEFT JOIN json_each(c.sources_json) AS source
                  WHERE c.build_id = ? AND (json_type(c.sources_json) != 'array'
                      OR json_extract(source.value, '$.dataset') IS NOT ?)
            """
            params = (self.build_id, dataset_id)
        if self.public_only:
            sql += " AND c.publicly_releasable = 1"
        return self._connection.execute(sql + " LIMIT 1", params).fetchone() is not None

    def entity_ids_with_stats(self, contexts: frozenset[str]) -> frozenset[str]:
        return frozenset(row[0] for row in self._connection.execute(
            "SELECT DISTINCT entity_id FROM stats WHERE build_id=? AND context IN (SELECT value FROM json_each(?))",
            (self.build_id, json.dumps(sorted(contexts)))))

    def entity_weights(self, entity_ids: frozenset[str], contexts: frozenset[str]) -> dict[str, float]:
        return {row[0]: float(row[1]) for row in self._connection.execute(
            "SELECT entity_id,MIN(weight) FROM stats WHERE build_id=? "
            "AND entity_id IN (SELECT value FROM json_each(?)) AND context IN (SELECT value FROM json_each(?)) "
            "AND typeof(weight) IN ('integer','real') GROUP BY entity_id",
            (self.build_id, json.dumps(sorted(entity_ids)), json.dumps(sorted(contexts))))}

    def iter_chunks(self, *, limit: int | None = None) -> Iterator[dict[str, Any]]:
        sql = "SELECT * FROM chunks WHERE build_id = ?"
        parameters: tuple[Any, ...] = (self.build_id,)
        if self.public_only:
            sql += " AND publicly_releasable = 1"
        sql += " ORDER BY chunk_id"
        if limit is not None:
            self._validate_limit(limit)
            sql += " LIMIT ?"
            parameters += (limit,)
        for row in self._connection.execute(sql, parameters):
            yield self._decode_row("chunks", row)

    def iter_catalog_descriptions(self) -> Iterator[tuple[str, str]]:
        """English descriptions with explicit owners, excluding name mentions."""
        from elden_rag.domain.text_sources import native_text_prefix

        if self.public_only:
            return
        for row in self._connection.execute(
            "SELECT c.text,c.sources_json,(SELECT group_concat(ce.entity_id) FROM chunk_entities ce "
            "WHERE ce.build_id=c.build_id AND ce.chunk_id=c.chunk_id AND ce.method IN "
            "('reviewed_document_anchor','explicit_entry_owner')) AS owners FROM chunks c "
            "WHERE c.build_id=? AND c.language='en' AND c.content_type='item_description'", (self.build_id,),
        ):
            owners = set(str(row['owners']).split(',')) if row['owners'] else set()
            if not owners:
                for source in json.loads(row['sources_json']):
                    prefix = native_text_prefix(str(source.get('table') or ''))
                    ids = source.get('record_ids') or ()
                    if prefix and len(ids) == 1 and str(ids[0]).isdigit():
                        owners.add(f'er:{prefix}:{ids[0]}')
            for owner in owners:
                yield owner, row['text']

    def counts(self) -> dict[str, int]:
        tables = (
            "sources",
            "entities",
            "aliases",
            "facts",
            "stats",
            "acquisitions",
            "relations",
            "chunks",
            "chunk_entities",
        )
        return {
            table: int(
                self._connection.execute(
                    f"SELECT COUNT(*) FROM {table} WHERE build_id = ?", (self.build_id,)
                ).fetchone()[0]
            )
            for table in tables
        }

    def _validate_selected_path(self, *, mount_context: Any | None = None) -> None:
        expected = self._current_manifest.get("database_path")
        if not isinstance(expected, str):
            raise RepositoryVersionError("current manifest has no database_path")
        expected_path = (self._manifest_root / expected).resolve()
        if expected_path != self.database_path:
            raise RepositoryVersionError(
                f"database path/version mismatch: manifest={expected_path}, requested={self.database_path}"
            )
        expected_hash = self._current_manifest.get("database_sha256")
        self.verified_database_identity = None
        if isinstance(expected_hash, str):
            from elden_rag.storage.overlay import file_identity

            identity = file_identity(self.database_path)
            actual_hash = (
                mount_context.verified_file_sha256(self.database_path)
                if mount_context is not None
                else _hash_file(self.database_path)
            )
            if actual_hash != expected_hash:
                raise RepositoryVersionError("database hash does not match current manifest")
            if file_identity(self.database_path) != identity:
                raise RepositoryVersionError("database changed during verification")
            self.verified_database_identity = identity

    def _validate_database(self) -> None:
        row = self._connection.execute(
            "SELECT build_id, schema_version, manifest_sha256, manifest_json FROM build_manifest"
        ).fetchone()
        if row is None:
            raise RepositoryVersionError("database has no build_manifest row")
        if row["build_id"] != self.build_id or row["schema_version"] != 1:
            raise RepositoryVersionError("database build ID or schema version does not match current manifest")
        if row["manifest_sha256"] != self._current_manifest.get("manifest_sha256"):
            raise RepositoryVersionError("database semantic manifest hash does not match current manifest")
        try:
            payload = json.loads(row["manifest_json"])
        except (json.JSONDecodeError, UnicodeDecodeError, TypeError) as exc:
            raise RepositoryVersionError("database manifest_json is invalid") from exc
        semantic_hash = hashlib.sha256(
            json.dumps(payload, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode("utf-8")
        ).hexdigest()
        if semantic_hash != row["manifest_sha256"]:
            raise RepositoryVersionError("database semantic manifest hash is corrupt")
        # Matching build hashes alone do not bind the external public_only bit
        # to the data. Keep normal local mounts unchanged on any disagreement.
        self._public_release_binding = None
        self._titles_binding = None
        manifest = self._current_manifest
        if (self.public_only is True and self.verified_database_identity is not None
                and not self._overlay_mode and isinstance(payload, dict)
                and manifest.get("public_only") is True and payload.get("public_only") is True
                and manifest.get("profile") == payload.get("profile") == "public-demo"
                and manifest.get("schema_version") == payload.get("schema_version") == 1
                and payload.get("build_id") == self.build_id
                and isinstance(payload.get("release_id"), str) and payload["release_id"]
                and manifest.get("release_id") == payload["release_id"]
                and isinstance(payload.get("source_catalog"), dict)
                and isinstance(manifest.get("source_catalog_sha256"), str)
                and manifest["source_catalog_sha256"] == payload["source_catalog"].get("sha256")):
            binding = (deepcopy(manifest), self.verified_database_identity)
            if manifest.get("build_id") == self.build_id:
                self._public_release_binding = binding
            elif isinstance(manifest.get("build_id"), str) and manifest["build_id"]:
                self._titles_binding = binding
        self.guide_dataset_id = guide_dataset_id(payload)
        self.is_mod_guide = (
            isinstance(payload, dict) and payload.get("chunk_version") == "mod-guide-v1"
            and isinstance(payload.get("dataset_id"), str) and payload["dataset_id"].endswith("-guide")
        )
        if self._connection.execute("PRAGMA query_only").fetchone()[0] != 1:
            raise RepositoryVersionError("repository connection is not query-only")

    def _one(self, table: str, predicate: str, parameters: tuple[Any, ...]) -> dict[str, Any] | None:
        row = self._connection.execute(
            f"SELECT * FROM {table} WHERE build_id = ? AND {predicate}",
            (self.build_id, *parameters),
        ).fetchone()
        return self._decode_row(table, row) if row is not None else None

    def _iter_table(self, table: str, *, limit: int | None) -> Iterator[dict[str, Any]]:
        order_col = "rowid"
        if getattr(self, "_overlay_mode", False):
            order_col = {
                "entities": "entity_id",
                "aliases": "alias_id",
                "facts": "fact_id",
                "stats": "stat_id",
                "acquisitions": "acquisition_id",
                "relations": "relationship_id",
                "chunks": "chunk_id",
                "sources": "source_key",
            }.get(table, "1")
        sql = f"SELECT * FROM {table} WHERE build_id = ? ORDER BY {order_col}"
        parameters: tuple[Any, ...] = (self.build_id,)
        if limit is not None:
            self._validate_limit(limit)
            sql += " LIMIT ?"
            parameters += (limit,)
        for row in self._connection.execute(sql, parameters):
            yield self._decode_row(table, row)

    def _decode_row(self, table: str, row: sqlite3.Row) -> dict[str, Any]:
        values = dict(row)
        if table == "entities" and isinstance(values.get("description"), str) and values["description"].startswith('{"_ov_desc":1,'):
            from elden_rag.storage.overlay import decode_overlay_description
            values["description"] = decode_overlay_description(values["description"])
        ov_defaults = getattr(self, "_overlay_source_defaults", None)
        for column in self._JSON_COLUMNS.get(table, frozenset()):
            raw = values.get(column)
            decoded = None if raw is None else json.loads(raw)
            key = column.removesuffix("_json")
            if (
                ov_defaults is not None
                and key in ("source_refs", "sources")
                and isinstance(decoded, list)
                and decoded
                and isinstance(decoded[0], dict)
                and "i" in decoded[0]
            ):
                from elden_rag.storage.overlay import expand_source_refs_list
                decoded = expand_source_refs_list(decoded, ov_defaults)
            values[key] = decoded
            del values[column]
        return values

    def _redact_entity(self, value: dict[str, Any] | None) -> dict[str, Any] | None:
        if value is None or not self.public_only:
            return value
        source_refs = value.get("source_refs")
        if isinstance(source_refs, list) and any(
            isinstance(source, dict)
            and source.get("source_id") == "detail_recipe_ammo_candidates"
            for source in source_refs
        ):
            return None
        return {**value, "description": None, "source_refs": []}

    @staticmethod
    def _validate_limit(limit: int) -> None:
        if type(limit) is not int or limit < 1 or limit > 10000:
            raise ValueError("limit must be an integer between 1 and 10000")

    @staticmethod
    def _normalise_id_batch(values: Iterable[str]) -> tuple[str, ...]:
        result = tuple(dict.fromkeys(str(value) for value in values if str(value)))
        if len(result) > 10000:
            raise ValueError("batch ID count must not exceed 10000")
        return result

    def same_named_entity_ids(
        self, entity_id: str, *, use_legacy_sql: bool = False
    ) -> tuple[str, ...]:
        if not use_legacy_sql:
            return same_named_entity_ids_fast(self, entity_id)
        entity = self.get_entity(entity_id)
        if self.public_only or not entity or entity.get("entity_type") not in {"weapon", "shield"}:
            return ()
        name = entity.get("name_zh") or entity.get("name_en")
        if not name:
            return ()
        field = "name_zh" if entity.get("name_zh") else "name_en"
        return tuple(row[0] for row in self._connection.execute(
            f"SELECT entity_id FROM entities WHERE build_id=? AND entity_type=? AND {field}=? ORDER BY entity_id LIMIT 50",
            (self.build_id, entity["entity_type"], name)))

    @staticmethod
    def _batches(values: tuple[str, ...], size: int = 400) -> Iterator[tuple[str, ...]]:
        for offset in range(0, len(values), size):
            yield values[offset : offset + size]

    def _structured_rows_for_entities(
        self,
        table: str,
        id_column: str,
        entity_ids: Iterable[str],
    ) -> dict[str, tuple[dict[str, Any], ...]]:
        ids = self._normalise_id_batch(entity_ids)
        grouped: dict[str, list[dict[str, Any]]] = {entity_id: [] for entity_id in ids}
        repairs, excluded = self.acquisition_visibility if ids and table == "acquisitions" else (None, ())
        for batch in self._batches(ids):
            # IN (?) may scan the whole build in record-ID order. A one-row
            # subquery avoids that plan on tables but prevents predicate
            # pushdown through the overlay's joined views.
            if len(batch) == 1 and not getattr(self, "_overlay_mode", False):
                placeholders = "SELECT ?"
            else:
                placeholders = ",".join("?" for _ in batch)
            rows = self._connection.execute(
                f"""
                SELECT * FROM {table}
                WHERE build_id = ? AND entity_id IN ({placeholders})
                ORDER BY entity_id, {id_column}
                """,
                (self.build_id, *batch),
            ).fetchall()
            for row in rows:
                if row[id_column] in excluded:
                    continue
                value = self._decode_row(table, row)
                if repairs:
                    value = repairs.project(value)
                entity_id = str(value.get("entity_id") or "")
                if entity_id in grouped:
                    grouped[entity_id].append(value)
        if repairs:
            # A query for only the new owner never selects the old owner's row.
            # Merge the decoded additions once per requested owner, even across batches.
            for eid, additions in repairs.by_entity.items():
                if eid in grouped:
                    grouped[eid].extend(deepcopy(row) for row in additions if row[id_column] not in excluded)
                    grouped[eid].sort(key=lambda row: row[id_column])
        return {entity_id: tuple(grouped[entity_id]) for entity_id in ids}


# Keep the implementation name explicit while offering the neutral name used
# by callers that treat this as the project's SQLite repository boundary.
SQLiteRepository = ReadOnlyRepository
