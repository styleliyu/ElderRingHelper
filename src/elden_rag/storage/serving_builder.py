"""Offline materialization of source-bound read projections and sparse overlays."""

from __future__ import annotations

from collections.abc import Iterator, Mapping
from contextlib import closing, contextmanager
from itertools import groupby
import json
import math
import os
from pathlib import Path
import sqlite3
import tempfile
from typing import Any
import zlib

from elden_rag.domain.tokenization import normalize_text
from elden_rag.storage.equipment_filtering import COLUMNS as _COLUMNS
from elden_rag.storage.overlay import file_identity, relative_base_path, sha256_file
from elden_rag.storage.repository import ReadOnlyRepository
from elden_rag.storage.serving_contract import EQUIPMENT_COLUMNS, _RULES, _binding, _check_base, _valid_source


_CHUNK_JSON_KEYS = tuple(sorted(column.removesuffix("_json") for column in ReadOnlyRepository._JSON_COLUMNS["chunks"]))
_PAYLOAD_KEYS = ("affinity", "upgrade_level", "weight", "requirements", "fp_cost", "stamina_cost", "status_buildup")
_NUMBER_PATHS = tuple(field.split(".") for field in _COLUMNS)
_VALUES = ",".join("?" for _ in EQUIPMENT_COLUMNS)


def _source_state(repository: Any) -> tuple[dict[str, Any], int, tuple[int, ...]]:
    # Use the identities verified at mount, not a new baseline taken after
    # the source could already have changed. data_version also covers WAL.
    files = []
    primary = getattr(repository, "verified_database_identity", None)
    if primary is not None:
        files.append(("main", repository.database_path, primary))
    base = getattr(repository, "_overlay_base_info", None)
    if base:
        files.append(("base", base["database_path"], base["database_identity"]))
    versions = []
    for schema, path, expected in files:
        if file_identity(path) != expected:
            raise ValueError("serving source binding changed since mount")
        versions.append(repository._connection.execute(f"PRAGMA {schema}.data_version").fetchone()[0])
    return _binding(repository), repository._connection.total_changes, tuple(versions)


@contextmanager
def _staged_output(
    repository: Any, target: Path, *, kind: str, overlay: bool,
) -> Iterator[Path]:
    if target.resolve() == repository.database_path.resolve():
        raise ValueError("serving projection cannot overwrite its source database")
    source = _source_state(repository)

    def check_source() -> None:
        if (getattr(repository, "_closed", False)
                or not _valid_source(repository, kind=kind, overlay=overlay)
                or repository.public_only is not source[0]["public_only"]
                or _source_state(repository) != source):
            raise ValueError("serving source binding changed during generation")

    fd, temporary = tempfile.mkstemp(prefix=".serving-reads-", suffix=".sqlite3", dir=target.parent)
    try:
        os.close(fd)
        yield Path(temporary)
        check_source()
        # Keep the old mount usable through generation. Windows needs all handles
        # closed only when replacing the completed file.
        previous = getattr(repository, "_serving_reads", None)
        if previous is not None:
            try:
                previous.close()
            finally:
                repository._serving_reads = None
                repository._serving_reads_status = None
            check_source()
        os.replace(temporary, target)
    finally:
        Path(temporary).unlink(missing_ok=True)


@contextmanager
def _write_projection(path: Path) -> Iterator[sqlite3.Connection]:
    with closing(sqlite3.connect(path)) as db, db:
        db.execute("CREATE TABLE metadata(payload TEXT NOT NULL)")
        yield db
        db.execute("ANALYZE")


def _equipment(value: Mapping[str, Any]) -> tuple[dict[str, Any], tuple[float | int | None, ...]]:
    numbers = []
    for path in _NUMBER_PATHS:
        number = value
        for key in path:
            number = number.get(key) if isinstance(number, dict) else None
        numbers.append(number if type(number) in (int, float) and math.isfinite(number) else None)
    return {key: value.get(key) for key in _PAYLOAD_KEYS}, tuple(numbers)


def _axes(payload: Mapping[str, Any]) -> tuple[str | None, int | None]:
    affinity, level = payload.get("affinity"), payload.get("upgrade_level")
    return (
        affinity if type(affinity) is str else None,
        level if type(level) is int and -(1 << 63) <= level < 1 << 63 else None,
    )


def _equipment_table(db: sqlite3.Connection, table: str) -> None:
    numeric = ",".join(f"{column} REAL" for column in _COLUMNS.values())
    db.execute(
        f"CREATE TABLE {table}(entity_id TEXT,context TEXT,ordinal INTEGER,payload BLOB,{numeric},"
        "affinity TEXT,upgrade_level INTEGER,PRIMARY KEY(entity_id,context,ordinal)) WITHOUT ROWID"
    )


def _selection(value: Mapping[str, Any]) -> tuple[Any, ...]:
    return (
        value["chunk_id"], value["evidence_id"], value.get("title") or "",
        normalize_text(str(value.get("text") or "")), value["content_type"],
        int(bool(value["publicly_releasable"])),
        int(bool(value.get("sources") or value.get("source_refs") or value.get("source_ref"))),
        json.dumps(value.get("entity_ids") or ()),
    )


def _pack(value: dict[str, Any]) -> bytes:
    # The decoder appends JSON fields in frozenset order. Stabilize only that
    # suffix on disk, keeping source references and equipment in display order.
    if "chunk_id" in value:
        value = value.copy()
        for key in _CHUNK_JSON_KEYS:
            if key in value:
                value[key] = value.pop(key)
    return zlib.compress(json.dumps(value, ensure_ascii=False, separators=(',', ':')).encode('utf-8'), 3)


@contextmanager
def stage(repository: Any, *, detail: bool = False) -> Iterator[Path]:
    """Finish generation before a companion write, then publish on successful exit."""
    kind = "detail" if detail else "rag"
    if not _valid_source(repository, kind=kind, overlay=False):
        raise ValueError("invalid source binding or overlay requires prepare_overlay")
    target = repository.database_path.with_name("serving-reads.sqlite3")
    with _staged_output(repository, target, kind=kind, overlay=False) as temporary:
        with _write_projection(temporary) as db:
            if detail:
                _detail(repository, db)
            else:
                _rag(repository, db)
            metadata = {**_binding(repository), "kind": kind}
            db.execute("INSERT INTO metadata VALUES(?)", (json.dumps(metadata),))
        yield target


def prepare(repository: Any, *, detail: bool = False) -> Path:
    """Atomically publish the selected repository's complete read projection."""
    with stage(repository, detail=detail) as target:
        return target


def prepare_overlay(repository: Any, *, base_serving_path: Path, detail: bool = False) -> Path:
    """Publish a sparse projection tied to the exact base serving file."""
    target = repository.database_path.with_name("serving-reads.sqlite3")
    base = base_serving_path.resolve()
    if base == target.resolve():
        raise ValueError("overlay projection cannot replace its own base")
    kind = "detail" if detail else "rag"
    if not _valid_source(repository, kind=kind, overlay=True):
        raise ValueError("invalid overlay source binding; rebuild the base and overlay together")
    identity = file_identity(base)
    with _staged_output(repository, target, kind=kind, overlay=True) as temporary, _write_projection(temporary) as db:
        with closing(sqlite3.connect(base.as_uri() + "?mode=ro", uri=True)) as base_db:
            _check_base(base_db, repository, schema="main", kind=kind, rules=_RULES)
            base_sha = sha256_file(base)
            if detail:
                _overlay_detail(repository, db, base_db)
            else:
                _overlay_rag(repository, db)
        if file_identity(base) != identity:
            raise ValueError("base projection changed during overlay generation")
        metadata = {
            **_binding(repository),
            "version": 2,
            "overlay": True,
            "kind": kind,
            "overlay_base": {"path": relative_base_path(base, target.parent), "sha256": base_sha},
        }
        db.execute("INSERT INTO metadata VALUES(?)", (json.dumps(metadata),))
    return target


def _detail(repository: Any, db: sqlite3.Connection) -> None:
    db.execute('CREATE TABLE equipment_entities(entity_id TEXT PRIMARY KEY) WITHOUT ROWID')
    _equipment_table(db, "equipment")
    visibility = " AND visibility='public_only'" if repository.public_only else ""
    cursor = repository._connection.execute(
        "SELECT entity_id,context,computed_json FROM detail_records "
        "WHERE build_id=? AND detail_kind IN ('weapon','shield','ammo') "
        f"{visibility} ORDER BY entity_id,context,rowid", (repository.build_id,))
    ordinal = 0
    for row in cursor:
        db.execute('INSERT OR IGNORE INTO equipment_entities VALUES(?)', (row[0],))
        computed = json.loads(row[2]) if row[2] is not None else None
        for value in ((computed or {}).get('equipment') or {}).get('rows') or ():
            payload, numbers = _equipment(value)
            db.execute(f"INSERT INTO equipment VALUES({_VALUES})",
                       (row[0], row[1], ordinal, _pack(payload), *numbers, *_axes(payload)))
            ordinal += 1
    for column in _COLUMNS.values():
        db.execute(f'CREATE INDEX equipment_{column} ON equipment({column},entity_id,context) WHERE {column} IS NOT NULL')


def _rag(repository: Any, db: sqlite3.Connection) -> None:
    visibility = " AND c.publicly_releasable=1" if repository.public_only else ""
    db.execute('CREATE TABLE chunk_payloads(chunk_id TEXT PRIMARY KEY,evidence_id TEXT,payload BLOB) WITHOUT ROWID')
    db.execute('CREATE INDEX payload_evidence ON chunk_payloads(evidence_id)')
    db.execute('CREATE TABLE chunks(entity_id TEXT,chunk_id TEXT,content_type TEXT,public INTEGER,'
               'PRIMARY KEY(entity_id,chunk_id)) WITHOUT ROWID')
    db.execute('CREATE INDEX chunks_scope ON chunks(entity_id,chunk_id,public,content_type)')
    db.execute('CREATE TABLE evidence_selection(chunk_id TEXT PRIMARY KEY,evidence_id TEXT,title TEXT,'
               'search_text TEXT,content_type TEXT,public INTEGER,sourced INTEGER,owners TEXT) WITHOUT ROWID')
    db.execute('CREATE INDEX selection_evidence ON evidence_selection(evidence_id)')
    for value in repository.iter_chunks():
        db.execute('INSERT INTO chunk_payloads VALUES(?,?,?)',(value['chunk_id'],value['evidence_id'],_pack(value)))
        db.execute("INSERT INTO evidence_selection VALUES(?,?,?,?,?,?,?,?)", _selection(value))
    for row in repository._connection.execute(
        "SELECT ce.entity_id,c.chunk_id,c.content_type,c.publicly_releasable FROM chunk_entities ce "
        "JOIN chunks c ON c.build_id=ce.build_id AND c.chunk_id=ce.chunk_id "
        f"WHERE ce.build_id=?{visibility} ORDER BY ce.entity_id,c.chunk_id", (repository.build_id,)):
        db.execute('INSERT INTO chunks VALUES(?,?,?,?)',tuple(row))
    db.execute('CREATE TABLE fts_links(chunk_rowid INTEGER,chunk_id TEXT,entity_id TEXT,entity_type TEXT,'
               'is_dlc INTEGER,method TEXT,matched_value TEXT,public INTEGER)')
    db.execute('CREATE INDEX fts_link_row ON fts_links(chunk_rowid)')
    for row in repository._connection.execute(
        'SELECT c.rowid,c.chunk_id,e.entity_id,e.entity_type,e.is_dlc,ce.method,ce.matched_value,c.publicly_releasable '
        'FROM chunks c LEFT JOIN chunk_entities ce ON ce.build_id=c.build_id AND ce.chunk_id=c.chunk_id '
        f'LEFT JOIN entities e ON e.build_id=ce.build_id AND e.entity_id=ce.entity_id WHERE c.build_id=?{visibility}',
        (repository.build_id,)):
        db.execute('INSERT INTO fts_links VALUES(?,?,?,?,?,?,?,?)',tuple(row))


def _equipment_groups(repository: Any, base_db: sqlite3.Connection) -> Iterator[tuple[str, list, dict, list]]:
    """Merge ordered cursors one owner at a time, including owners with no configurations."""
    visibility = " AND visibility='public_only'" if repository.public_only else ""
    records = repository._connection.execute(
        "SELECT * FROM detail_records WHERE build_id=? AND detail_kind IN ('weapon','shield','ammo')"
        f"{visibility} ORDER BY entity_id,detail_record_id", (repository.build_id,),
    )
    base_rows = base_db.execute(
        f"SELECT entity_id,context,ordinal,payload,{','.join(_COLUMNS.values())} "
        "FROM equipment ORDER BY entity_id,context,ordinal"
    )
    groups = groupby(base_rows, key=lambda row: row[0])
    current = next(groups, None)
    for owner, group in groupby(records, key=lambda row: row["entity_id"]):
        while current is not None and current[0] < owner:
            current = next(groups, None)
        base_map, ordinals = {}, []
        if current is not None and current[0] == owner:
            for row in current[1]:
                context, ordinal = row[1], row[2]
                payload = json.loads(zlib.decompress(row[3]))
                key = (context, payload.get("affinity"), payload.get("upgrade_level"))
                base_map[key] = (ordinal, payload, tuple(row[4:]))
                ordinals.append((context, ordinal))
            current = next(groups, None)
        entries = []
        for row in group:
            record = repository._decode_row("detail_records", row)
            equipment = (record.get("computed") or {}).get("equipment") or {}
            for value in equipment.get("rows") or ():
                entries.append((record["context"], *_equipment(value)))
        yield owner, entries, base_map, ordinals


def _overlay_detail(repository: Any, db: sqlite3.Connection, base_db: sqlite3.Connection) -> None:
    db.execute('CREATE TABLE ov_base_equipment_entities(entity_id TEXT PRIMARY KEY) WITHOUT ROWID')
    db.execute('CREATE TABLE ov_equipment_row_excluded(entity_id TEXT, context TEXT, ordinal INTEGER, '
               'PRIMARY KEY(entity_id, context, ordinal)) WITHOUT ROWID')
    db.execute('CREATE TABLE ov_equipment_entities_local(entity_id TEXT PRIMARY KEY) WITHOUT ROWID')
    _equipment_table(db, "ov_equipment_local")

    local_ordinal = 1_000_000
    for eid_m, mod_entries, base_map, ordinals in _equipment_groups(repository, base_db):
        # Check whether every reused/overridden row preserves strict per-context
        # monotonic order against base ordinals; otherwise emit entity locally
        # so ORDER BY (context, ordinal) always matches detail_records exactly.
        per_ctx_max_base: dict[str, int] = {}
        for ctx_b, ord_b in ordinals:
            per_ctx_max_base[ctx_b] = ord_b

        planned: list[tuple[str, int, bool, dict[str, Any], tuple[Any, ...]]] = []
        last_ord_by_ctx: dict[str, int] = {}
        order_preserved = True
        for ctx_m, payload, nums_tuple in (mod_entries if base_map else ()):
            b_hit = base_map.get((ctx_m, payload.get('affinity'), payload.get('upgrade_level')))
            prev_ord = last_ord_by_ctx.get(ctx_m, -1)
            if b_hit is not None:
                assigned_ord = b_hit[0]
                if assigned_ord <= prev_ord:
                    order_preserved = False
                    break
                reused_row = (b_hit[1] == payload and b_hit[2] == nums_tuple
                              and _axes(b_hit[1]) == _axes(payload))
                planned.append((ctx_m, assigned_ord, reused_row, payload, nums_tuple))
                last_ord_by_ctx[ctx_m] = assigned_ord
            else:
                assigned_ord = max(prev_ord, per_ctx_max_base.get(ctx_m, -1), local_ordinal - 1) + 1
                local_ordinal = max(local_ordinal, assigned_ord + 1)
                planned.append((ctx_m, assigned_ord, False, payload, nums_tuple))
                last_ord_by_ctx[ctx_m] = assigned_ord

        if not order_preserved or not any(item[2] for item in planned):
            db.execute('INSERT INTO ov_equipment_entities_local VALUES(?)', (eid_m,))
            for ctx_m, payload, numbers in mod_entries:
                db.execute(f"INSERT INTO ov_equipment_local VALUES({_VALUES})",
                           (eid_m, ctx_m, local_ordinal, _pack(payload), *numbers, *_axes(payload)))
                local_ordinal += 1
            continue

        matched_base_ords: set[tuple[str, int]] = set()
        for ctx_m, assigned_ord, reused_row, payload, nums_tuple in planned:
            if reused_row:
                matched_base_ords.add((ctx_m, assigned_ord))
            else:
                db.execute(f"INSERT INTO ov_equipment_local VALUES({_VALUES})",
                           (eid_m, ctx_m, assigned_ord, _pack(payload), *nums_tuple, *_axes(payload)))

        db.execute('INSERT INTO ov_base_equipment_entities VALUES(?)', (eid_m,))
        db.executemany('INSERT INTO ov_equipment_row_excluded VALUES(?,?,?)', (
            (eid_m, ctx, ordinal) for ctx, ordinal in ordinals if (ctx, ordinal) not in matched_base_ords
        ))
    for column in _COLUMNS.values():
        db.execute(f'CREATE INDEX ov_equipment_{column} ON ov_equipment_local({column},entity_id,context) WHERE {column} IS NOT NULL')


def _overlay_rag(repository: Any, db: sqlite3.Connection) -> None:
    visibility = " WHERE c.publicly_releasable=1" if repository.public_only else ""
    db.execute('CREATE TABLE ov_inherited_chunks(base_chunk_id TEXT PRIMARY KEY, chunk_id TEXT NOT NULL UNIQUE, '
               'evidence_id TEXT NOT NULL UNIQUE, entity_id TEXT NOT NULL, entity_type TEXT NOT NULL, '
               'is_dlc INTEGER, sources_json TEXT NOT NULL, game_version TEXT, data_version TEXT, '
               'category TEXT, document_ids TEXT, document_spans TEXT, owners TEXT NOT NULL) WITHOUT ROWID')
    db.execute('CREATE INDEX ov_inh_ent ON ov_inherited_chunks(entity_id, chunk_id)')
    db.execute('CREATE INDEX ov_inh_ev ON ov_inherited_chunks(evidence_id)')
    from elden_rag.storage.overlay import expand_source_refs_json
    ov_defaults = getattr(repository, '_overlay_source_defaults', None)
    for row in repository._connection.execute(
        "SELECT ic.base_chunk_id, ic.chunk_id, ic.evidence_id, ic.entity_id, e.entity_type, "
        "CASE WHEN ic.has_is_dlc_override=1 THEN ic.is_dlc_override ELSE c.is_dlc END, "
        "COALESCE(sp.payload_json, ic.sources_json), ic.game_version_override, ic.data_version_override, "
        "ic.category_override, ic.document_ids_json, ic.document_spans_json, COALESCE(ic.entity_ids_json,c.entity_ids_json) "
        "FROM main.ov_chunks_inherited ic "
        "JOIN entities e ON e.build_id=? AND e.entity_id=ic.entity_id "
        "JOIN base.chunks c ON c.build_id=? AND c.chunk_id=ic.base_chunk_id "
        f"LEFT JOIN main.ov_source_pool sp ON sp.ref_id=ic.source_ref_id{visibility}",
        (repository.build_id, repository.manifest["overlay_base"]["build_id"]),
    ):
        vals = list(row)
        vals[6] = expand_source_refs_json(vals[6], ov_defaults)
        db.execute('INSERT INTO ov_inherited_chunks VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?)', tuple(vals))

    db.execute('CREATE TABLE ov_chunk_payloads_local(chunk_id TEXT PRIMARY KEY,evidence_id TEXT,payload BLOB)')
    db.execute('CREATE INDEX ov_payload_ev ON ov_chunk_payloads_local(evidence_id)')
    db.execute('CREATE TABLE ov_chunks_local(entity_id TEXT,chunk_id TEXT,content_type TEXT,public INTEGER,'
               'PRIMARY KEY(entity_id,chunk_id)) WITHOUT ROWID')
    db.execute('CREATE INDEX ov_chunks_scope ON ov_chunks_local(entity_id,chunk_id,public,content_type)')
    db.execute('CREATE TABLE ov_evidence_selection_local(chunk_id TEXT PRIMARY KEY,evidence_id TEXT,title TEXT,'
               'search_text TEXT,content_type TEXT,public INTEGER,sourced INTEGER,owners TEXT) WITHOUT ROWID')
    db.execute('CREATE INDEX ov_sel_ev ON ov_evidence_selection_local(evidence_id)')
    for row in repository._connection.execute(
        "SELECT c.chunk_id, ? AS build_id, c.evidence_id, c.content_type, c.category, c.subcategory, "
        "c.title, c.text, c.language, c.document_ids_json, c.document_spans_json, c.overlap_document_ids_json, "
        "c.sequence_index, c.sequence_count, c.scene_id, c.speaker, c.entity_ids_json, c.evidence_kind, "
        "c.evidence_strength, COALESCE(sp.payload_json, c.sources_json) AS sources_json, c.game_version, "
        "c.data_version, c.rule_version, c.content_hash, c.is_dlc, c.publicly_releasable "
        "FROM main.ov_chunks_local c LEFT JOIN main.ov_source_pool sp ON sp.ref_id=c.source_ref_id "
        f"{visibility} ORDER BY c.chunk_id",
        (repository.build_id,),
    ):
        value = repository._decode_row('chunks', row)
        db.execute('INSERT INTO ov_chunk_payloads_local VALUES(?,?,?)', (value['chunk_id'], value['evidence_id'], _pack(value)))
        db.execute("INSERT INTO ov_evidence_selection_local VALUES(?,?,?,?,?,?,?,?)", _selection(value))
    for row in repository._connection.execute(
        "SELECT ce.entity_id, c.chunk_id, c.content_type, c.publicly_releasable "
        "FROM main.ov_chunk_entities_local ce JOIN main.ov_chunks_local c ON c.chunk_id=ce.chunk_id "
        f"{visibility} ORDER BY ce.entity_id, c.chunk_id"
    ):
        db.execute('INSERT INTO ov_chunks_local VALUES(?,?,?,?)', tuple(row))
