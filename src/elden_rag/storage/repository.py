"""Read-only access to one validated SQLite build."""

from __future__ import annotations

import hashlib
import json
import sqlite3
import unicodedata
from collections.abc import Iterable, Mapping
from functools import cached_property
from pathlib import Path
from typing import Any, Iterator
from urllib.parse import quote


class RepositoryVersionError(RuntimeError):
    """Raised when a database and its selected manifest do not agree."""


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
        self._validate_selected_path()
        uri = f"file:{quote(self.database_path.as_posix(), safe='/:%') }?mode=ro"
        try:
            # FastAPI executes synchronous handlers in worker threads.  This
            # connection is immutable/query-only, so cross-thread reads are
            # safe and never broaden the repository's write boundary.
            self._connection = sqlite3.connect(uri, uri=True, check_same_thread=False)
            self._connection.row_factory = sqlite3.Row
            self._connection.execute("PRAGMA query_only = ON")
            self._connection.execute("PRAGMA foreign_keys = ON")
            self._validate_database()
            from elden_rag.storage.serving_reads import ServingReads
            self._serving_reads = ServingReads.open(self)
        except RepositoryVersionError:
            self.close()
            raise
        except sqlite3.Error as exc:
            self.close()
            raise RepositoryVersionError(f"cannot open read-only database: {exc}") from exc

    @classmethod
    def open_current(
        cls, output_root: Path | str, *, public_only: bool = False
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

    @property
    def build_id(self) -> str:
        value = self._current_manifest.get("active_build_id")
        if not isinstance(value, str):
            raise RepositoryVersionError("current manifest has no active_build_id")
        return value

    @property
    def manifest(self) -> dict[str, Any]:
        return dict(self._current_manifest)

    def close(self) -> None:
        projection = getattr(self, '_serving_reads', None)
        if projection is not None:
            projection.db.close()
            self._serving_reads = None
        connection = getattr(self, "_connection", None)
        if connection is not None:
            connection.close()
            self._connection = None

    def __enter__(self) -> "ReadOnlyRepository":
        return self

    def __exit__(self, exc_type: object, exc: object, traceback: object) -> None:
        self.close()

    def get_entity(self, entity_id: str) -> dict[str, Any] | None:
        value = self._one("entities", "entity_id = ?", (entity_id,))
        return self._redact_entity(value)

    def remembrance_rewards(self, entity_id: str) -> tuple[dict[str, Any], ...]:
        """Reverse only explicit exchange-material references in this dataset."""
        if self.public_only:
            return ()
        rows = self._connection.execute(
            "SELECT DISTINCT a.* FROM acquisitions a, json_each(a.requirements_json) r "
            "WHERE a.build_id=? AND a.acquisition_type='remembrance_exchange' "
            "AND json_extract(r.value,'$.entity_id')=? ORDER BY a.entity_id,a.acquisition_id",
            (self.build_id, entity_id),
        )
        return tuple(self._decode_row('acquisitions', row) for row in rows)

    def get_entities_many(self, entity_ids: Iterable[str]) -> dict[str, dict[str, Any]]:
        """Resolve a bounded set of entities with one query per SQL batch."""

        ids = self._normalise_id_batch(entity_ids)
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
        for batch in self._batches(self._normalise_id_batch(entity_ids)):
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

    def article_member_ids(self, entity_id: str) -> tuple[str, ...]:
        """Expand only a new canonical article; concrete old links stay concrete."""
        entity = self.get_entity(entity_id)
        identity = str((entity or {}).get('identity_id') or '')
        if self.public_only or not identity.startswith('er:identity:entry:') or not entity.get('identity_primary'):
            return (entity_id,)
        if identity.startswith(('er:identity:entry:convergence:weapon:', 'er:identity:entry:convergence:npc:')):
            # The article groups navigation, while stats, acquisitions and
            # active skills must describe only the selected affinity record.
            return (entity_id,)
        return self.identity_member_ids(entity_id)

    def identity_member_ids(self, entity_id: str) -> tuple[str, ...]:
        """Read an explicit article identity from either a primary or concrete member."""
        entity = self.get_entity(entity_id)
        identity = str((entity or {}).get('identity_id') or '')
        if self.public_only or not identity.startswith('er:identity:entry:'):
            return (entity_id,)
        return tuple(row[0] for row in self._connection.execute(
            'SELECT entity_id FROM entities WHERE build_id=? AND identity_id=? AND entity_type=? ORDER BY entity_id',
            (self.build_id, identity, entity['entity_type']),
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
            value = self._one(table, f"{key} = ?", (evidence_id,))
            if value is not None:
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
            requested = json.dumps(batch)
            visibility = " AND c.publicly_releasable = 1" if self.public_only else ""
            # OR makes SQLite choose the build-only index and scan every
            # chunk. Each branch below uses its unique ID index instead.
            rows = self._connection.execute(
                f"SELECT c.* FROM json_each(?) AS requested CROSS JOIN chunks AS c "
                f"WHERE c.evidence_id = requested.value AND c.build_id = ?{visibility} "
                f"UNION ALL SELECT c.* FROM json_each(?) AS requested CROSS JOIN chunks AS c "
                f"WHERE c.chunk_id = requested.value AND c.build_id = ?{visibility}",
                (requested, self.build_id, requested, self.build_id),
            ).fetchall()
            for row in rows:
                value = {"evidence_type": "chunk", **self._decode_row("chunks", row)}
                chunk_rows[str(value.get("evidence_id") or "")] = value
                chunk_rows[str(value.get("chunk_id") or "")] = value

        for table, key, evidence_type in (
            ("facts", "fact_id", "fact"),
            ("stats", "stat_id", "stat"),
            ("acquisitions", "acquisition_id", "acquisition"),
            ("relations", "relationship_id", "relation"),
        ):
            for batch in self._batches(tuple(eid for eid in ids if eid not in chunk_rows)):
                rows = self._connection.execute(
                    f"SELECT record.* FROM json_each(?) AS requested CROSS JOIN {table} AS record "
                    f"WHERE record.{key} = requested.value AND record.build_id = ?",
                    (json.dumps(batch), self.build_id),
                ).fetchall()
                for row in rows:
                    value = {"evidence_type": evidence_type, **self._decode_row(table, row)}
                    structured_rows[str(value.get(key) or "")] = value

        for evidence_id in ids:
            value = chunk_rows.get(evidence_id) or structured_rows.get(evidence_id)
            if value is not None:
                by_input[evidence_id] = value
        return by_input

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
        normalized = "".join(
            " ".join(unicodedata.normalize("NFKC", query).casefold().split()).split()
        )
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
        rows = self._connection.execute(
            "SELECT entity_id, name_zh_normalized, name_en_normalized, entity_type, is_dlc "
            "FROM entities NOT INDEXED WHERE build_id=? AND (?=0 OR subcategory NOT IN ('arrow', 'bolt'))",
            (self.build_id, int(self.public_only)),
        )
        return tuple((row[0], str(row[1] or "").replace(" ", ""),
                      str(row[2] or "").replace(" ", ""), row[3], row[4]) for row in rows)

    def find_alias_mentions(
        self,
        query: str,
        *,
        limit: int = 1000,
    ) -> tuple[dict[str, Any], ...]:
        """Keep compact alias keys, decoding entity metadata only for actual matches."""

        self._validate_limit(limit)
        normalized = "".join(
            " ".join(unicodedata.normalize("NFKC", query).casefold().split()).split()
        )
        if not normalized:
            return ()
        alias_ids = tuple(alias_id for compact, alias_id in self._alias_mention_keys if compact in normalized)
        if not alias_ids:
            return ()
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
    def _alias_mention_keys(self) -> tuple[tuple[str, str], ...]:
        # Read all keys sequentially, preserving the stable order used by iter_alias_records.
        source = "aliases AS a NOT INDEXED"
        scope = ""
        if self.public_only:
            source += " JOIN entities AS e ON e.entity_id = a.entity_id AND e.build_id = a.build_id"
            scope = " AND e.subcategory NOT IN ('arrow', 'bolt')"
        rows = self._connection.execute(
            f"SELECT a.normalized_alias, a.alias_id FROM {source} WHERE a.build_id = ?{scope} ORDER BY a.alias_id",
            (self.build_id,),
        )
        return tuple((compact, str(row[1])) for row in rows if len(compact := str(row[0]).replace(" ", "")) >= 2)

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

    def find_entities_by_name(self, name: str, *, limit: int = 50) -> tuple[dict[str, Any], ...]:
        self._validate_limit(limit)
        normalized = " ".join(unicodedata.normalize("NFKC", name).casefold().split())
        rows = self._connection.execute(
            """
            SELECT * FROM entities
            WHERE build_id = ? AND (name_zh_normalized = ? OR name_en_normalized = ?)
            ORDER BY entity_id
            LIMIT ?
            """,
            (self.build_id, normalized, normalized, limit),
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
            compact = normalized.replace(" ", "")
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
            ORDER BY rowid
            """,
            (self.build_id, int(self.public_only)),
        )
        name_rows = []
        for row in rows:
            value = dict(row)
            name_rows.append((value["entity_id"], str(value.pop("name_zh_normalized") or "").replace(" ", ""),
                              str(value.pop("name_en_normalized") or "").replace(" ", ""), value["entity_type"], value["is_dlc"]))
            value["identity_primary"] = bool(value["identity_primary"])
            value["is_dlc"] = None if value["is_dlc"] is None else bool(value["is_dlc"])
            yield value
        self.__dict__["_name_contains_rows"] = tuple(name_rows)

    def iter_catalog_entities(self) -> Iterator[dict[str, Any]]:
        """Catalog metadata without loading proprietary source/description JSON."""
        if self.public_only:
            yield from self.iter_entities()
            return
        for row in self._connection.execute(
            "SELECT entity_id, entity_type, subcategory, name_zh, name_en, "
            "identity_id, identity_primary, is_dlc, description FROM entities WHERE build_id=? ORDER BY entity_id",
            (self.build_id,),
        ):
            yield dict(row)

    def iter_retrieval_facts(self) -> Iterator[dict[str, Any]]:
        """Yield only fact columns consumed by StructuredRetriever."""

        rows = self._connection.execute(
            """
            SELECT fact_id, entity_id, fact_type, theme, subtype, relation,
                   basis, evidence, include_in_build
            FROM facts
            WHERE build_id = ?
            ORDER BY rowid
            """,
            (self.build_id,),
        )
        for row in rows:
            yield dict(row)

    def iter_retrieval_acquisitions(self) -> Iterator[dict[str, Any]]:
        """Yield only acquisition columns consumed by StructuredRetriever."""

        rows = self._connection.execute(
            """
            SELECT acquisition_id, entity_id, region, location,
                   acquisition_type, source_entity_id, earliest_stage,
                   is_repeatable, local_param_row_id, source_flag_id,
                   source_record_id, verification_status
            FROM acquisitions
            WHERE build_id = ?
            ORDER BY rowid
            """,
            (self.build_id,),
        )
        for row in rows:
            yield dict(row)

    def iter_retrieval_stats(self) -> Iterator[dict[str, Any]]:
        """Yield numeric fields without decoding unused structured payloads."""

        rows = self._connection.execute(
            """
            SELECT stat_id, entity_id, game_version, context,
                   damage_types_json, requirements_json, weight, fp_cost, stamina_cost,
                   status_buildup_json,
                   upgrade_level, affinity
            FROM stats
            WHERE build_id = ?
            ORDER BY rowid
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

    def skills_for_weapon(self, entity_id: str) -> tuple[dict[str, Any], ...]:
        """Return canonical skills bound to one weapon or shield."""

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

    def weapons_for_skill(self, entity_id: str) -> tuple[dict[str, Any], ...]:
        """Return canonical weapon identities bound to one skill."""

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
        self, creature_entity_id: str, *, limit: int = 100
    ) -> tuple[dict[str, Any], ...]:
        """Return item identities linked to one creature; probabilities are absent."""

        self._validate_limit(limit)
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
        self, item_entity_id: str, *, limit: int = 100
    ) -> tuple[dict[str, Any], ...]:
        """Return creature identities linked to one item; probabilities are absent."""

        self._validate_limit(limit)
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
        return self._connection.execute(
            "SELECT 1 FROM sqlite_master WHERE type = 'table' AND name = ?",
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

    def chunks_for_entity(self, entity_id: str, *, limit: int = 100) -> tuple[dict[str, Any], ...]:
        self._validate_limit(limit)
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

    def entities_for_chunk(
        self, chunk_id: str, *, limit: int = 12
    ) -> tuple[dict[str, Any], ...]:
        """Return stable entity identities linked to one evidence chunk."""

        self._validate_limit(limit)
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
        for batch in self._batches(ids):
            placeholders = ",".join("?" for _ in batch)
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

    def facts_for_entities(self, entity_ids: Iterable[str]) -> dict[str, tuple[dict[str, Any], ...]]:
        return self._structured_rows_for_entities("facts", "fact_id", entity_ids)

    def stats_for_entities(self, entity_ids: Iterable[str]) -> dict[str, tuple[dict[str, Any], ...]]:
        return self._structured_rows_for_entities("stats", "stat_id", entity_ids)

    def acquisitions_for_entities(
        self, entity_ids: Iterable[str]
    ) -> dict[str, tuple[dict[str, Any], ...]]:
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
        sql = """
              SELECT 1 FROM chunks AS c LEFT JOIN json_each(c.sources_json) AS source
              WHERE c.build_id = ? AND (json_type(c.sources_json) != 'array'
                  OR json_extract(source.value, '$.dataset') IS NOT ?)
        """
        if self.public_only:
            sql += " AND c.publicly_releasable = 1"
        return self._connection.execute(sql + " LIMIT 1", (self.build_id, dataset_id)).fetchone() is not None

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

    def _validate_selected_path(self) -> None:
        expected = self._current_manifest.get("database_path")
        if not isinstance(expected, str):
            raise RepositoryVersionError("current manifest has no database_path")
        expected_path = (self._manifest_root / expected).resolve()
        if expected_path != self.database_path:
            raise RepositoryVersionError(
                f"database path/version mismatch: manifest={expected_path}, requested={self.database_path}"
            )
        expected_hash = self._current_manifest.get("database_sha256")
        if isinstance(expected_hash, str) and _hash_file(self.database_path) != expected_hash:
            raise RepositoryVersionError("database hash does not match current manifest")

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
        except json.JSONDecodeError as exc:
            raise RepositoryVersionError("database manifest_json is invalid") from exc
        semantic_hash = hashlib.sha256(
            json.dumps(payload, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode("utf-8")
        ).hexdigest()
        if semantic_hash != row["manifest_sha256"]:
            raise RepositoryVersionError("database semantic manifest hash is corrupt")
        if self._connection.execute("PRAGMA query_only").fetchone()[0] != 1:
            raise RepositoryVersionError("repository connection is not query-only")

    def _one(self, table: str, predicate: str, parameters: tuple[Any, ...]) -> dict[str, Any] | None:
        row = self._connection.execute(
            f"SELECT * FROM {table} WHERE build_id = ? AND {predicate}",
            (self.build_id, *parameters),
        ).fetchone()
        return self._decode_row(table, row) if row is not None else None

    def _iter_table(self, table: str, *, limit: int | None) -> Iterator[dict[str, Any]]:
        sql = f"SELECT * FROM {table} WHERE build_id = ? ORDER BY rowid"
        parameters: tuple[Any, ...] = (self.build_id,)
        if limit is not None:
            self._validate_limit(limit)
            sql += " LIMIT ?"
            parameters += (limit,)
        for row in self._connection.execute(sql, parameters):
            yield self._decode_row(table, row)

    def _decode_row(self, table: str, row: sqlite3.Row) -> dict[str, Any]:
        values = dict(row)
        for column in self._JSON_COLUMNS.get(table, frozenset()):
            raw = values.get(column)
            values[column.removesuffix("_json")] = None if raw is None else json.loads(raw)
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

    def same_named_entity_ids(self, entity_id: str) -> tuple[str, ...]:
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
        for batch in self._batches(ids):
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
                value = self._decode_row(table, row)
                entity_id = str(value.get("entity_id") or "")
                if entity_id in grouped:
                    grouped[entity_id].append(value)
        return {entity_id: tuple(grouped[entity_id]) for entity_id in ids}


# Keep the implementation name explicit while offering the neutral name used
# by callers that treat this as the project's SQLite repository boundary.
SQLiteRepository = ReadOnlyRepository
