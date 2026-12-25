"""Offline materialization of source-bound read projections and sparse overlays."""

from __future__ import annotations

from collections.abc import Iterator, Mapping
from contextlib import closing, contextmanager
import json
import math
import os
from pathlib import Path
import sqlite3
import tempfile
from typing import Any
from urllib.parse import quote
import zlib

from elden_rag.domain.tokenization import normalize_text
from elden_rag.storage.equipment_filtering import COLUMNS as _COLUMNS
from elden_rag.storage.serving_contract import _binding


_PAYLOAD_KEYS = ("affinity", "upgrade_level", "weight", "requirements", "fp_cost", "stamina_cost", "status_buildup")
_NUMBER_PATHS = tuple(field.split(".") for field in _COLUMNS)
EQUIPMENT_COLUMNS = ("entity_id", "context", "ordinal", "payload", *_COLUMNS.values(), "affinity", "upgrade_level")
_VALUES = ",".join("?" for _ in EQUIPMENT_COLUMNS)


@contextmanager
def _output(repository: Any, target: Path) -> Iterator[sqlite3.Connection]:
    previous = getattr(repository, "_serving_reads", None)
    if previous is not None:
        previous.close()
        repository._serving_reads = None
    fd, temporary = tempfile.mkstemp(prefix=".serving-reads-", suffix=".sqlite3", dir=target.parent)
    os.close(fd)
    try:
        with closing(sqlite3.connect(temporary)) as db, db:
            db.execute("CREATE TABLE metadata(payload TEXT NOT NULL)")
            yield db
            db.execute("ANALYZE")
        os.replace(temporary, target)
    finally:
        Path(temporary).unlink(missing_ok=True)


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


def _pack(value: Any) -> bytes:
    return zlib.compress(json.dumps(value, ensure_ascii=False, separators=(',', ':')).encode('utf-8'), 3)



def prepare(repository: Any, *, detail: bool = False) -> Path:
    """Atomically publish the selected repository's complete read projection."""
    target = repository.database_path.with_name("serving-reads.sqlite3")
    with _output(repository, target) as db:
        if detail:
            _detail(repository, db)
        else:
            _rag(repository, db)
        metadata = {**_binding(repository), "kind": "detail" if detail else "rag"}
        db.execute("INSERT INTO metadata VALUES(?)", (json.dumps(metadata),))
    return target


def prepare_overlay(repository: Any, *, base_serving_path: Path, detail: bool = False) -> Path:
    """Publish a sparse projection tied to the exact base serving file."""
    from elden_rag.storage.overlay import relative_base_path, sha256_file

    target = repository.database_path.with_name("serving-reads.sqlite3")
    base = base_serving_path.resolve()
    if base == target.resolve():
        raise ValueError("overlay projection cannot replace its own base")
    base_sha = sha256_file(base)
    with _output(repository, target) as db:
        if detail:
            _overlay_detail(repository, db, base)
        else:
            _overlay_rag(repository, db)
        metadata = {
            **_binding(repository),
            "version": 2,
            "overlay": True,
            "kind": "detail" if detail else "rag",
            "overlay_base": {"path": relative_base_path(base, target.parent), "sha256": base_sha},
        }
        db.execute("INSERT INTO metadata VALUES(?)", (json.dumps(metadata),))
    return target


def _detail(repository: Any, db: sqlite3.Connection) -> None:
    db.execute('CREATE TABLE equipment_entities(entity_id TEXT PRIMARY KEY) WITHOUT ROWID')
    _equipment_table(db, "equipment")
    cursor = repository._connection.execute(
        "SELECT entity_id,context,computed_json FROM detail_records "
        "WHERE build_id=? AND detail_kind IN ('weapon','shield','ammo') "
        "ORDER BY entity_id,context,rowid", (repository.build_id,))
    ordinal = 0
    for row in cursor:
        db.execute('INSERT OR IGNORE INTO equipment_entities VALUES(?)', (row[0],))
        for value in ((json.loads(row[2]) or {}).get('equipment') or {}).get('rows') or ():
            payload, numbers = _equipment(value)
            db.execute(f"INSERT INTO equipment VALUES({_VALUES})",
                       (row[0], row[1], ordinal, _pack(payload), *numbers, *_axes(payload)))
            ordinal += 1
    for column in _COLUMNS.values():
        db.execute(f'CREATE INDEX equipment_{column} ON equipment({column},entity_id,context) WHERE {column} IS NOT NULL')


def _rag(repository: Any, db: sqlite3.Connection) -> None:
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
        "WHERE ce.build_id=? ORDER BY ce.entity_id,c.chunk_id", (repository.build_id,)):
        db.execute('INSERT INTO chunks VALUES(?,?,?,?)',tuple(row))
    db.execute('CREATE TABLE fts_links(chunk_rowid INTEGER,chunk_id TEXT,entity_id TEXT,entity_type TEXT,'
               'is_dlc INTEGER,method TEXT,matched_value TEXT,public INTEGER)')
    db.execute('CREATE INDEX fts_link_row ON fts_links(chunk_rowid)')
    for row in repository._connection.execute(
        'SELECT c.rowid,c.chunk_id,e.entity_id,e.entity_type,e.is_dlc,ce.method,ce.matched_value,c.publicly_releasable '
        'FROM chunks c LEFT JOIN chunk_entities ce ON ce.build_id=c.build_id AND ce.chunk_id=c.chunk_id '
        'LEFT JOIN entities e ON e.build_id=ce.build_id AND e.entity_id=ce.entity_id WHERE c.build_id=?',
        (repository.build_id,)):
        db.execute('INSERT INTO fts_links VALUES(?,?,?,?,?,?,?,?)',tuple(row))


def _overlay_detail(repository: Any, db: sqlite3.Connection, base_resolved: Path) -> None:
    # Row-level sparse equipment overlay against attached base serving-reads.sqlite3:
    # Reuse every unchanged (entity_id, context, affinity, upgrade_level) row from base
    # zero-copy; store ONLY changed/added rows in ov_equipment_local and exclude stale
    # base ordinals in ov_equipment_row_excluded.
    base_uri = 'file:' + quote(base_resolved.as_posix(), safe='/:%') + '?mode=ro'
    base_rows_by_ent: dict[str, dict[tuple[str, Any, Any], tuple[int, dict[str, Any], tuple[Any, ...]]]] = {}
    base_ordinals_by_ent: dict[str, list[tuple[str, int]]] = {}
    with closing(sqlite3.connect(base_uri, uri=True)) as bdb:
        columns = tuple(row[1] for row in bdb.execute("PRAGMA table_info(equipment)"))
        if columns != EQUIPMENT_COLUMNS:
            raise ValueError("rebuild the base equipment projection before building its overlay")
        num_cols = ','.join(_COLUMNS.values())
        for brow in bdb.execute(f'SELECT entity_id, context, ordinal, payload, {num_cols} FROM equipment'):
            eid_b, ctx_b, ord_b, p_blob = str(brow[0]), str(brow[1]), int(brow[2]), brow[3]
            p_dict = json.loads(zlib.decompress(p_blob))
            nums_b = tuple(brow[4:])
            base_rows_by_ent.setdefault(eid_b, {})[(ctx_b, p_dict.get('affinity'), p_dict.get('upgrade_level'))] = (
                ord_b, p_dict, nums_b
            )
            base_ordinals_by_ent.setdefault(eid_b, []).append((ctx_b, ord_b))

    db.execute('CREATE TABLE ov_base_equipment_entities(entity_id TEXT PRIMARY KEY) WITHOUT ROWID')
    db.execute('CREATE TABLE ov_equipment_row_excluded(entity_id TEXT, context TEXT, ordinal INTEGER, '
               'PRIMARY KEY(entity_id, context, ordinal)) WITHOUT ROWID')
    db.execute('CREATE TABLE ov_equipment_entities_local(entity_id TEXT PRIMARY KEY) WITHOUT ROWID')
    _equipment_table(db, "ov_equipment_local")

    base_reused_entities: set[str] = set()
    local_only_entities: set[str] = set()
    excluded_ordinals: list[tuple[str, str, int]] = []
    local_ordinal = 1_000_000

    mod_rows_by_ent: dict[str, list[tuple[str, dict[str, Any]]]] = {}
    for rec in repository.iter_detail_records():
        if rec.get('detail_kind') not in ('weapon', 'shield', 'ammo'):
            continue
        eid_m, ctx_m = str(rec['entity_id']), str(rec['context'])
        mod_rows_by_ent.setdefault(eid_m, [])
        for value in ((rec.get('computed') or {}).get('equipment') or {}).get('rows') or ():
            mod_rows_by_ent[eid_m].append((ctx_m, value))

    for eid_m, mod_entries in sorted(mod_rows_by_ent.items()):
        base_map = base_rows_by_ent.get(eid_m)
        if not base_map:
            local_only_entities.add(eid_m)
            for ctx_m, value in mod_entries:
                payload, numbers = _equipment(value)
                db.execute(f"INSERT INTO ov_equipment_local VALUES({_VALUES})",
                           (eid_m, ctx_m, local_ordinal, _pack(payload), *numbers, *_axes(payload)))
                local_ordinal += 1
            continue

        # Check whether every reused/overridden row preserves strict per-context
        # monotonic order against base ordinals; otherwise emit entity locally
        # so ORDER BY (context, ordinal) always matches detail_records exactly.
        per_ctx_max_base: dict[str, int] = {}
        for ctx_b, ord_b in base_ordinals_by_ent.get(eid_m, ()):
            if ctx_b not in per_ctx_max_base or ord_b > per_ctx_max_base[ctx_b]:
                per_ctx_max_base[ctx_b] = ord_b

        planned: list[tuple[str, int, bool, dict[str, Any], tuple[Any, ...]]] = []
        last_ord_by_ctx: dict[str, int] = {}
        order_preserved = True
        for ctx_m, value in mod_entries:
            payload, nums_tuple = _equipment(value)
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
            local_only_entities.add(eid_m)
            for ctx_m, value in mod_entries:
                payload, numbers = _equipment(value)
                db.execute(f"INSERT INTO ov_equipment_local VALUES({_VALUES})",
                           (eid_m, ctx_m, local_ordinal, _pack(payload), *numbers, *_axes(payload)))
                local_ordinal += 1
            continue

        matched_base_ords: set[tuple[str, int]] = set()
        local_any = False
        for ctx_m, assigned_ord, reused_row, payload, nums_tuple in planned:
            if reused_row:
                matched_base_ords.add((ctx_m, assigned_ord))
            else:
                local_any = True
                db.execute(f"INSERT INTO ov_equipment_local VALUES({_VALUES})",
                           (eid_m, ctx_m, assigned_ord, _pack(payload), *nums_tuple, *_axes(payload)))

        base_reused_entities.add(eid_m)
        for ctx_b, ord_b in base_ordinals_by_ent.get(eid_m, ()):
            if (ctx_b, ord_b) not in matched_base_ords:
                excluded_ordinals.append((eid_m, ctx_b, ord_b))
        if local_any:
            local_only_entities.add(eid_m)

    db.executemany('INSERT OR IGNORE INTO ov_base_equipment_entities VALUES(?)', [(e,) for e in sorted(base_reused_entities)])
    db.executemany('INSERT OR IGNORE INTO ov_equipment_entities_local VALUES(?)', [(e,) for e in sorted(local_only_entities - base_reused_entities)])
    db.executemany('INSERT OR IGNORE INTO ov_equipment_row_excluded VALUES(?,?,?)', excluded_ordinals)
    for column in _COLUMNS.values():
        db.execute(f'CREATE INDEX ov_equipment_{column} ON ov_equipment_local({column},entity_id,context) WHERE {column} IS NOT NULL')


def _overlay_rag(repository: Any, db: sqlite3.Connection) -> None:
    db.execute('CREATE TABLE ov_inherited_chunks(base_chunk_id TEXT PRIMARY KEY, chunk_id TEXT NOT NULL UNIQUE, '
               'evidence_id TEXT NOT NULL UNIQUE, entity_id TEXT NOT NULL, entity_type TEXT NOT NULL, '
               'is_dlc INTEGER, sources_json TEXT NOT NULL, game_version TEXT, data_version TEXT) WITHOUT ROWID')
    db.execute('CREATE INDEX ov_inh_ent ON ov_inherited_chunks(entity_id, chunk_id)')
    db.execute('CREATE INDEX ov_inh_ev ON ov_inherited_chunks(evidence_id)')
    from elden_rag.storage.overlay import expand_source_refs_json
    ov_defaults = getattr(repository, '_overlay_source_defaults', None)
    for row in repository._connection.execute(
        "SELECT ic.base_chunk_id, ic.chunk_id, ic.evidence_id, ic.entity_id, e.entity_type, "
        "e.is_dlc, COALESCE(sp.payload_json, ic.sources_json), ic.game_version_override, ic.data_version_override "
        "FROM main.ov_chunks_inherited ic "
        "JOIN entities e ON e.build_id=? AND e.entity_id=ic.entity_id "
        "LEFT JOIN main.ov_source_pool sp ON sp.ref_id=ic.source_ref_id",
        (repository.build_id,),
    ):
        vals = list(row)
        vals[6] = expand_source_refs_json(vals[6], ov_defaults)
        db.execute('INSERT INTO ov_inherited_chunks VALUES(?,?,?,?,?,?,?,?,?)', tuple(vals))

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
        "ORDER BY c.chunk_id",
        (repository.build_id,),
    ):
        value = repository._decode_row('chunks', row)
        db.execute('INSERT INTO ov_chunk_payloads_local VALUES(?,?,?)', (value['chunk_id'], value['evidence_id'], _pack(value)))
        db.execute("INSERT INTO ov_evidence_selection_local VALUES(?,?,?,?,?,?,?,?)", _selection(value))
    for row in repository._connection.execute(
        "SELECT ce.entity_id, c.chunk_id, c.content_type, c.publicly_releasable "
        "FROM main.ov_chunk_entities_local ce JOIN main.ov_chunks_local c ON c.chunk_id=ce.chunk_id "
        "ORDER BY ce.entity_id, c.chunk_id"
    ):
        db.execute('INSERT INTO ov_chunks_local VALUES(?,?,?,?)', tuple(row))
