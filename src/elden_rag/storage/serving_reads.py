"""Rebuildable, source-bound read projections prepared outside serving requests."""
from __future__ import annotations

from contextlib import closing
import hashlib
import json
import logging
import math
import heapq
import os
from pathlib import Path
import sqlite3
import tempfile
import threading
from typing import Any
from urllib.parse import quote
import zlib
from collections.abc import Iterable, Sequence

from elden_rag.retrieval.conditions import FIELD_LABELS, NumericPredicate


_FIELDS = tuple(FIELD_LABELS)
_COLUMNS = {field: 'n' + str(i) for i, field in enumerate(_FIELDS)}
_RULES = hashlib.sha256((''.join(path.read_text(encoding='utf-8') for path in (
    Path(__file__),Path(__file__).with_name('repository.py'),Path(__file__).with_name('detail_repository.py'),
    Path(__file__).parents[1]/'retrieval'/'evidence_hydrator.py',
    Path(__file__).parents[1]/'retrieval'/'tokenization.py'))
    + json.dumps(_FIELDS)).encode('utf-8')).hexdigest()
# The 2026-10-28 projection contains the same v1 payloads and selection
# metadata. The v0.2 reader changes only how those rows are queried.
_COMPATIBLE_V1_RULES = (
    '64db62a2e53bc57c9ecc3be632b76192c93c36cc95ce6a5291dcdc3ff7a645ef',
    '84f4340451007c18418e2d319bcd94a7b1638e94822407681081b9b2d68a82c4',
    'aa7c90217cb33ebd9d6a76d227a02120c82e894d058a9014c03bd660962728d1',
    '9c6c542e66eddca88820b8739dc26213816dd7a575995c588500badecf5400ac',
    'b3d4af21d9fa31cfdbb9b81573c61924842270e18554fb6c5dd98de3ee94b777',
    '56a0bcc3336077b1ca2d4a42ea70f47c3d295472ec97db96891fc80ee12f24e0',
)


def _binding(repository: Any) -> dict[str, Any]:
    return {'version': 1, 'rules': _RULES, 'build_id': repository.build_id,
            'database_sha256': repository.manifest.get('database_sha256'),
            'public_only': repository.public_only}


def _pack(value: Any) -> bytes:
    return zlib.compress(json.dumps(value, ensure_ascii=False, separators=(',', ':')).encode('utf-8'), 3)


def prepare(repository: Any, *, detail: bool = False) -> Path:
    """Build only derived files, publishing a complete SQLite file atomically."""
    target = repository.database_path.with_name('serving-reads.sqlite3')
    previous = getattr(repository, '_serving_reads', None)
    if previous is not None:
        previous.db.close()
        repository._serving_reads = None
    fd, temporary = tempfile.mkstemp(prefix='.serving-reads-', suffix='.sqlite3', dir=target.parent)
    os.close(fd)
    db = sqlite3.connect(temporary)
    try:
        db.execute('CREATE TABLE metadata(payload TEXT NOT NULL)')
        if detail:
            db.execute('CREATE TABLE equipment_entities(entity_id TEXT PRIMARY KEY) WITHOUT ROWID')
            db.execute('CREATE TABLE equipment(entity_id TEXT, context TEXT, ordinal INTEGER, payload BLOB,'
                       + ','.join(column+' REAL' for column in _COLUMNS.values())
                       + ', PRIMARY KEY(entity_id,context,ordinal)) WITHOUT ROWID')
            cursor = repository._connection.execute(
                "SELECT entity_id,context,computed_json FROM detail_records "
                "WHERE build_id=? AND detail_kind IN ('weapon','shield','ammo') "
                "ORDER BY entity_id,context,rowid", (repository.build_id,))
            ordinal = 0
            for row in cursor:
                db.execute('INSERT OR IGNORE INTO equipment_entities VALUES(?)', (row[0],))
                for value in ((json.loads(row[2]) or {}).get('equipment') or {}).get('rows') or ():
                    numbers = []
                    for field in _FIELDS:
                        number = value
                        for key in field.split('.'):
                            number = number.get(key) if isinstance(number, dict) else None
                        numbers.append(number if type(number) in (int,float) and math.isfinite(number) else None)
                    payload = {key: value.get(key) for key in ('affinity','upgrade_level',
                               'weight','requirements','fp_cost','stamina_cost','status_buildup')}
                    db.execute('INSERT INTO equipment VALUES('+','.join('?' for _ in range(4+len(numbers)))+')',
                               (row[0],row[1],ordinal,_pack(payload),*numbers))
                    ordinal += 1
            for column in _COLUMNS.values():
                db.execute(f'CREATE INDEX equipment_{column} ON equipment({column},entity_id,context) WHERE {column} IS NOT NULL')
        else:
            db.execute('CREATE TABLE chunk_payloads(chunk_id TEXT PRIMARY KEY,evidence_id TEXT,payload BLOB) WITHOUT ROWID')
            db.execute('CREATE INDEX payload_evidence ON chunk_payloads(evidence_id)')
            db.execute('CREATE TABLE chunks(entity_id TEXT,chunk_id TEXT,content_type TEXT,public INTEGER,'
                       'PRIMARY KEY(entity_id,chunk_id)) WITHOUT ROWID')
            db.execute('CREATE INDEX chunks_scope ON chunks(entity_id,chunk_id,public,content_type)')
            db.execute('CREATE TABLE evidence_selection(chunk_id TEXT PRIMARY KEY,evidence_id TEXT,title TEXT,'
                       'search_text TEXT,content_type TEXT,public INTEGER,sourced INTEGER,owners TEXT) WITHOUT ROWID')
            db.execute('CREATE INDEX selection_evidence ON evidence_selection(evidence_id)')
            from elden_rag.retrieval.tokenization import normalize_text
            for value in repository.iter_chunks():
                db.execute('INSERT INTO chunk_payloads VALUES(?,?,?)',(value['chunk_id'],value['evidence_id'],_pack(value)))
                db.execute('INSERT INTO evidence_selection VALUES(?,?,?,?,?,?,?,?)',
                           (value['chunk_id'],value['evidence_id'],value.get('title') or '',
                            normalize_text(str(value.get('text') or '')),value['content_type'],
                            int(bool(value['publicly_releasable'])),
                            int(bool(value.get('sources') or value.get('source_refs') or value.get('source_ref'))),
                            json.dumps(value.get('entity_ids') or ())))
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
        db.execute('INSERT INTO metadata VALUES(?)', (json.dumps({**_binding(repository), 'kind': 'detail' if detail else 'rag'}),))
        db.execute('ANALYZE')
        db.commit()
        db.close()
        os.replace(temporary, target)
    finally:
        db.close()
        if Path(temporary).exists():
            Path(temporary).unlink()
    return target


def prepare_overlay(
    repository: Any,
    *,
    base_serving_path: Path,
    detail: bool = False,
) -> Path:
    """Build a sparse overlay serving-reads.sqlite3 that ATTACHes base serving-reads read-only."""
    from elden_rag.storage.overlay import sha256_file

    target = repository.database_path.with_name('serving-reads.sqlite3')
    previous = getattr(repository, '_serving_reads', None)
    if previous is not None:
        previous.db.close()
        repository._serving_reads = None

    base_resolved = base_serving_path.resolve()
    base_sha = sha256_file(base_resolved)
    try:
        rel_base = Path(os.path.relpath(base_resolved, target.parent)).as_posix()
    except ValueError:
        rel_base = str(base_resolved)

    fd, temporary = tempfile.mkstemp(prefix='.serving-reads-', suffix='.sqlite3', dir=target.parent)
    os.close(fd)
    db = sqlite3.connect(temporary)
    try:
        db.execute('CREATE TABLE metadata(payload TEXT NOT NULL)')
        if detail:
            # Row-level sparse equipment overlay against attached base serving-reads.sqlite3:
            # Reuse every unchanged (entity_id, context, affinity, upgrade_level) row from base
            # zero-copy; store ONLY changed/added rows in ov_equipment_local and exclude stale
            # base ordinals in ov_equipment_row_excluded.
            base_uri = 'file:' + quote(base_resolved.as_posix(), safe='/:%') + '?mode=ro'
            base_rows_by_ent: dict[str, dict[tuple[str, Any, Any], tuple[int, dict[str, Any], tuple[Any, ...]]]] = {}
            base_ordinals_by_ent: dict[str, list[tuple[str, int]]] = {}
            with closing(sqlite3.connect(base_uri, uri=True)) as bdb:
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
            db.execute('CREATE TABLE ov_equipment_local(entity_id TEXT, context TEXT, ordinal INTEGER, payload BLOB,'
                       + ','.join(column + ' REAL' for column in _COLUMNS.values())
                       + ', PRIMARY KEY(entity_id,context,ordinal)) WITHOUT ROWID')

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
                        numbers = []
                        for field in _FIELDS:
                            number = value
                            for key in field.split('.'):
                                number = number.get(key) if isinstance(number, dict) else None
                            numbers.append(number if type(number) in (int, float) and math.isfinite(number) else None)
                        payload = {key: value.get(key) for key in ('affinity', 'upgrade_level',
                                   'weight', 'requirements', 'fp_cost', 'stamina_cost', 'status_buildup')}
                        db.execute('INSERT INTO ov_equipment_local VALUES(' + ','.join('?' for _ in range(4 + len(numbers))) + ')',
                                   (eid_m, ctx_m, local_ordinal, _pack(payload), *numbers))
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
                    numbers = []
                    for field in _FIELDS:
                        number = value
                        for key in field.split('.'):
                            number = number.get(key) if isinstance(number, dict) else None
                        numbers.append(number if type(number) in (int, float) and math.isfinite(number) else None)
                    payload = {key: value.get(key) for key in ('affinity', 'upgrade_level',
                               'weight', 'requirements', 'fp_cost', 'stamina_cost', 'status_buildup')}
                    nums_tuple = tuple(numbers)
                    b_hit = base_map.get((ctx_m, payload.get('affinity'), payload.get('upgrade_level')))
                    prev_ord = last_ord_by_ctx.get(ctx_m, -1)
                    if b_hit is not None:
                        assigned_ord = b_hit[0]
                        if assigned_ord <= prev_ord:
                            order_preserved = False
                            break
                        reused_row = (b_hit[1] == payload and b_hit[2] == nums_tuple)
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
                        numbers = []
                        for field in _FIELDS:
                            number = value
                            for key in field.split('.'):
                                number = number.get(key) if isinstance(number, dict) else None
                            numbers.append(number if type(number) in (int, float) and math.isfinite(number) else None)
                        payload = {key: value.get(key) for key in ('affinity', 'upgrade_level',
                                   'weight', 'requirements', 'fp_cost', 'stamina_cost', 'status_buildup')}
                        db.execute('INSERT INTO ov_equipment_local VALUES(' + ','.join('?' for _ in range(4 + len(numbers))) + ')',
                                   (eid_m, ctx_m, local_ordinal, _pack(payload), *numbers))
                        local_ordinal += 1
                    continue

                matched_base_ords: set[tuple[str, int]] = set()
                local_any = False
                for ctx_m, assigned_ord, reused_row, payload, nums_tuple in planned:
                    if reused_row:
                        matched_base_ords.add((ctx_m, assigned_ord))
                    else:
                        local_any = True
                        db.execute('INSERT INTO ov_equipment_local VALUES(' + ','.join('?' for _ in range(4 + len(nums_tuple))) + ')',
                                   (eid_m, ctx_m, assigned_ord, _pack(payload), *nums_tuple))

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
        else:
            # RAG overlay serving-reads: reuse base chunk_payloads/evidence_selection for inherited chunks
            # and store ONLY local delta chunks! Use regular rowid table for BLOB payloads to avoid B-Tree bloat.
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
            from elden_rag.retrieval.tokenization import normalize_text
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
                db.execute('INSERT INTO ov_evidence_selection_local VALUES(?,?,?,?,?,?,?,?)',
                           (value['chunk_id'], value['evidence_id'], value.get('title') or '',
                            normalize_text(str(value.get('text') or '')), value['content_type'],
                            int(bool(value['publicly_releasable'])),
                            int(bool(value.get('sources') or value.get('source_refs') or value.get('source_ref'))),
                            json.dumps(value.get('entity_ids') or ())))
            for row in repository._connection.execute(
                "SELECT ce.entity_id, c.chunk_id, c.content_type, c.publicly_releasable "
                "FROM main.ov_chunk_entities_local ce JOIN main.ov_chunks_local c ON c.chunk_id=ce.chunk_id "
                "ORDER BY ce.entity_id, c.chunk_id"
            ):
                db.execute('INSERT INTO ov_chunks_local VALUES(?,?,?,?)', tuple(row))

        db.execute('INSERT INTO metadata VALUES(?)', (json.dumps({
            **_binding(repository),
            'version': 2,
            'overlay': True,
            'kind': 'detail' if detail else 'rag',
            'overlay_base': {'path': rel_base, 'sha256': base_sha},
        }),))
        db.execute('ANALYZE')
        db.commit()
        db.close()
        os.replace(temporary, target)
    finally:
        db.close()
        if Path(temporary).exists():
            Path(temporary).unlink()
    return target


class ServingReads:
    def __init__(
        self,
        db: sqlite3.Connection,
        kind: str,
        *,
        overlay: bool = False,
        build_id: str | None = None,
        has_inherited_chunks: bool = True,
        uri: str | None = None,
        base_uri: str | None = None,
        views_sql: str | None = None,
    ):
        self.db, self.kind, self.overlay, self.build_id = db, kind, overlay, build_id
        self._has_inherited_chunks = bool(has_inherited_chunks)
        self._uri = uri
        self._base_uri = base_uri
        self._views_sql = views_sql
        self._owner_tid = threading.get_ident()
        self._tls = threading.local()
        self._conn_lock = threading.Lock()
        self._extra_dbs: list[sqlite3.Connection] = []
        self._closed = False

    def _conn(self) -> sqlite3.Connection:
        """Return a thread-local read-only SQLite connection for overlay concurrency."""
        if not self.overlay or self._uri is None or threading.get_ident() == self._owner_tid:
            return self.db
        conn = getattr(self._tls, 'db', None)
        if conn is not None:
            return conn
        with self._conn_lock:
            if self._closed:
                return self.db
            conn = sqlite3.connect(self._uri, uri=True, check_same_thread=False)
            conn.row_factory = sqlite3.Row
            try:
                if self._base_uri:
                    conn.execute('ATTACH DATABASE ? AS base', (self._base_uri,))
                if self._views_sql:
                    conn.executescript(self._views_sql)
                conn.execute('PRAGMA query_only=ON')
                conn.execute('PRAGMA cache_size=-1000')
                if self.kind == 'rag':
                    try:
                        conn.execute('PRAGMA mmap_size=134217728').fetchone()
                    except sqlite3.OperationalError:
                        pass
            except Exception:
                conn.close()
                raise
            self._tls.db = conn
            self._extra_dbs.append(conn)
            return conn

    def close(self) -> None:
        with self._conn_lock:
            self._closed = True
            for conn in self._extra_dbs:
                try:
                    conn.close()
                except Exception:
                    pass
            self._extra_dbs.clear()
        if hasattr(self._tls, 'db'):
            self._tls.db = None
        if self.db is not None:
            try:
                self.db.close()
            except Exception:
                pass

    @classmethod
    def open_with_status(
        cls, repository: Any, *, mount_context: Any | None = None
    ) -> tuple[ServingReads | None, dict[str, Any]]:
        path = repository.database_path.with_name('serving-reads.sqlite3')
        expected_base = _binding(repository)
        status: dict[str, Any] = {
            'exists': path.is_file(),
            'expected_rules': expected_base['rules'],
            'actual_rules': None,
            'expected_build_id': expected_base['build_id'],
            'actual_build_id': None,
            'expected_database_sha256': expected_base['database_sha256'],
            'actual_database_sha256': None,
            'kind': None,
            'overlay': False,
            'overlay_base_path': None,
            'overlay_base_expected_sha256': None,
            'overlay_base_actual_sha256': None,
            'loaded': False,
            'fallback_reason': None,
        }
        if not status['exists']:
            status['fallback_reason'] = 'file_missing'
            return None, status
        db = None
        try:
            uri = 'file:' + quote(path.as_posix(), safe='/:%') + '?mode=ro'
            db = sqlite3.connect(uri, uri=True, check_same_thread=False)
            db.row_factory = sqlite3.Row
            metadata = json.loads(db.execute('SELECT payload FROM metadata').fetchone()[0])
            if not isinstance(metadata, dict):
                status['fallback_reason'] = 'invalid_metadata'
                raise ValueError('invalid serving read projection metadata')
            is_overlay = bool(metadata.get('overlay'))
            status['overlay'] = is_overlay
            status['kind'] = metadata.get('kind')
            status['actual_rules'] = metadata.get('rules')
            status['actual_build_id'] = metadata.get('build_id')
            status['actual_database_sha256'] = metadata.get('database_sha256')
            expected = {**expected_base, 'version': 2} if is_overlay else expected_base
            actual = {key: metadata.get(key) for key in expected}
            if actual != expected and not any(actual == {**expected, 'rules': rules} for rules in _COMPATIBLE_V1_RULES):
                db.close()
                db = None
                non_rules_match = {k: v for k, v in actual.items() if k != 'rules'} == {
                    k: v for k, v in expected.items() if k != 'rules'
                }
                status['fallback_reason'] = 'rules_mismatch' if non_rules_match else 'binding_mismatch'
                logging.getLogger(__name__).info('Serving read projection binding changed; using source repository')
                return None, status
            kind = metadata['kind']
            if is_overlay:
                from elden_rag.storage.overlay import resolve_base_path, sha256_file
                ov_base = metadata.get('overlay_base') or {}
                raw_bp = ov_base.get('path')
                exp_sha = ov_base.get('sha256')
                status['overlay_base_path'] = raw_bp if isinstance(raw_bp, str) else None
                status['overlay_base_expected_sha256'] = exp_sha if isinstance(exp_sha, str) else None
                if not isinstance(raw_bp, str) or not isinstance(exp_sha, str):
                    status['fallback_reason'] = 'overlay_base_incomplete'
                    raise ValueError('incomplete overlay serving_reads base binding')
                bp = resolve_base_path(raw_bp, path.parent)
                if not bp.is_file():
                    status['fallback_reason'] = 'overlay_base_missing'
                    raise ValueError('overlay serving_reads base file missing')
                actual_bp_sha = (
                    mount_context.verified_file_sha256(bp)
                    if mount_context is not None
                    else sha256_file(bp)
                )
                status['overlay_base_actual_sha256'] = actual_bp_sha
                if actual_bp_sha != exp_sha:
                    status['fallback_reason'] = 'overlay_base_sha256_mismatch'
                    raise ValueError('overlay serving_reads base file sha256 mismatch')
                base_uri = 'file:' + quote(bp.as_posix(), safe='/:%') + '?mode=ro'
                db.execute('ATTACH DATABASE ? AS base', (base_uri,))
                views_sql = ''
                has_inherited_chunks = False
                if kind == 'detail':
                    has_row_excl = db.execute(
                        "SELECT 1 FROM sqlite_master WHERE type='table' AND name='ov_equipment_row_excluded'"
                    ).fetchone() is not None
                    excl_clause = (
                        'WHERE NOT EXISTS (SELECT 1 FROM main.ov_equipment_row_excluded ex '
                        'WHERE ex.entity_id = e.entity_id AND ex.context = e.context AND ex.ordinal = e.ordinal) '
                        if has_row_excl
                        else ''
                    )
                    views_sql = (
                        'CREATE TEMP VIEW equipment_entities AS '
                        'SELECT entity_id FROM main.ov_base_equipment_entities '
                        'UNION ALL SELECT entity_id FROM main.ov_equipment_entities_local;'
                        'CREATE TEMP VIEW equipment AS '
                        'SELECT e.* FROM base.equipment e '
                        'JOIN main.ov_base_equipment_entities b ON b.entity_id = e.entity_id '
                        + excl_clause
                        + 'UNION ALL SELECT * FROM main.ov_equipment_local;'
                    )
                    db.executescript(views_sql)
                elif kind == 'rag':
                    views_sql = (
                        'CREATE TEMP VIEW chunks AS '
                        'SELECT ic.entity_id, ic.chunk_id, bc.content_type, bc.public '
                        'FROM main.ov_inherited_chunks ic JOIN base.chunks bc ON bc.chunk_id = ic.base_chunk_id '
                        'UNION ALL SELECT entity_id, chunk_id, content_type, public FROM main.ov_chunks_local;'
                        'CREATE TEMP VIEW evidence_selection AS '
                        'SELECT ic.chunk_id, ic.evidence_id, es.title, es.search_text, es.content_type, '
                        'es.public, 1 AS sourced, json_array(ic.entity_id) AS owners '
                        'FROM main.ov_inherited_chunks ic '
                        'JOIN base.evidence_selection es ON es.chunk_id = ic.base_chunk_id '
                        'UNION ALL SELECT * FROM main.ov_evidence_selection_local;'
                    )
                    db.executescript(views_sql)
                    has_inherited_chunks = db.execute('SELECT 1 FROM main.ov_inherited_chunks LIMIT 1').fetchone() is not None
                    try:
                        db.execute('PRAGMA mmap_size=134217728').fetchone()
                    except sqlite3.OperationalError:
                        logging.getLogger(__name__).debug('SQLite memory mapping unavailable')
                db.execute('PRAGMA query_only=ON')
                status['loaded'] = True
                return (
                    cls(
                        db,
                        kind,
                        overlay=True,
                        build_id=repository.build_id,
                        has_inherited_chunks=has_inherited_chunks,
                        uri=uri,
                        base_uri=base_uri,
                        views_sql=views_sql,
                    ),
                    status,
                )

            db.execute('PRAGMA query_only=ON')
            required = {'equipment','equipment_entities'} if kind=='detail' else {'chunks','chunk_payloads','evidence_selection','fts_links'} if kind=='rag' else set()
            tables = {r[0] for r in db.execute("SELECT name FROM sqlite_schema WHERE type='table'")}
            if not required or not required <= tables:
                status['fallback_reason'] = 'incomplete_tables'
                raise ValueError('incomplete serving read projection')
            if kind == 'rag':
                # SQLite falls back to ordinary reads for unmapped pages.
                try:
                    db.execute('PRAGMA mmap_size=134217728').fetchone()
                except sqlite3.OperationalError:
                    logging.getLogger(__name__).debug('SQLite memory mapping unavailable')
            status['loaded'] = True
            return cls(db, kind), status
        except (sqlite3.Error, ValueError, KeyError, TypeError, OSError):
            if db is not None:
                db.close()
            if status['fallback_reason'] is None:
                status['fallback_reason'] = 'open_error'
            logging.getLogger(__name__).warning('Serving read projection is unavailable; using source repository')
            return None, status

    @classmethod
    def open(cls, repository: Any, *, mount_context: Any | None = None) -> ServingReads | None:
        projection, _ = cls.open_with_status(repository, mount_context=mount_context)
        return projection

    def _overlay_unpack_inherited(self, base_payload: bytes, row: sqlite3.Row) -> dict[str, Any]:
        value = json.loads(zlib.decompress(base_payload))
        value['build_id'] = self.build_id
        value['chunk_id'] = row['chunk_id']
        value['evidence_id'] = row['evidence_id']
        value['entity_ids'] = [row['entity_id']]
        value['sources'] = json.loads(row['sources_json'])
        if row['game_version'] is not None:
            value['game_version'] = row['game_version']
        if row['data_version'] is not None:
            value['data_version'] = row['data_version']
        value['is_dlc'] = row['is_dlc']
        return value

    def chunks(self, entity_ids: Iterable[str], *, limit: int, public_only: bool,
               content_types: frozenset[str] | None = None) -> dict[str, tuple[dict[str, Any], ...]]:
        ids = tuple(entity_ids)
        result = {eid:[] for eid in ids}
        if not ids:
            return {}
        if self.overlay:
            # Direct primary-key lookups on physical tables (avoids full-scan UNION ALL view self-joins!)
            conn = self._conn()
            pub_flag = int(public_only)
            by_entity: dict[str, list[tuple[str, str]]] = {}
            for offset in range(0, len(ids), 400):
                batch = ids[offset : offset + 400]
                ph = ','.join('?' for _ in batch)
                for eid, cid, ctype in conn.execute(
                    f'SELECT entity_id, chunk_id, content_type FROM main.ov_chunks_local '
                    f'WHERE entity_id IN ({ph}) AND (?=0 OR public=1)',
                    (*batch, pub_flag),
                ):
                    by_entity.setdefault(eid, []).append((cid, ctype))
                if self._has_inherited_chunks:
                    for eid, cid, ctype in conn.execute(
                        f'SELECT ic.entity_id, ic.chunk_id, bc.content_type '
                        f'FROM main.ov_inherited_chunks ic '
                        f'JOIN base.chunks bc ON bc.chunk_id = ic.base_chunk_id '
                        f'WHERE ic.entity_id IN ({ph}) AND (?=0 OR bc.public=1)',
                        (*batch, pub_flag),
                    ):
                        by_entity.setdefault(eid, []).append((cid, ctype))
            selected_pairs: list[tuple[str, str]] = []
            for eid in sorted(by_entity):
                rows_e = by_entity[eid]
                rows_e.sort(key=lambda pair: pair[0])
                # Preserve original semantics: per-entity limit applies BEFORE content_types filter!
                for cid, ctype in rows_e[:limit]:
                    if content_types is None or ctype in content_types:
                        selected_pairs.append((eid, cid))
            if not selected_pairs:
                return {eid: () for eid in ids}
            payload_map = self.chunk_rows({cid for _, cid in selected_pairs})
            for eid, cid in selected_pairs:
                if cid in payload_map:
                    result[eid].append(payload_map[cid])
            return {eid: tuple(rows) for eid, rows in result.items()}
        args = [json.dumps(ids),int(public_only),limit]
        type_filter = ''
        if content_types is not None:
            type_filter = ' AND c.content_type IN (SELECT value FROM json_each(?))'
            args.append(json.dumps(sorted(content_types)))
        # Rank only metadata before applying type restrictions, retaining the
        # source method's per-entity limit and public visibility semantics.
        for row in self.db.execute(
            'WITH selected AS (SELECT entity_id,chunk_id,ROW_NUMBER() OVER '
            '(PARTITION BY entity_id ORDER BY chunk_id) AS n FROM chunks INDEXED BY chunks_scope '
            'WHERE entity_id IN (SELECT value FROM json_each(?)) AND (?=0 OR public=1)) '
            'SELECT c.entity_id,p.payload FROM selected s JOIN chunks c '
            'ON c.entity_id=s.entity_id AND c.chunk_id=s.chunk_id '
            'JOIN chunk_payloads p ON p.chunk_id=c.chunk_id WHERE s.n<=?'+type_filter+
            ' ORDER BY c.entity_id,c.chunk_id', args):
            result[row[0]].append(json.loads(zlib.decompress(row[1])))
        return {eid:tuple(rows) for eid,rows in result.items()}

    def chunk_rows(self, chunk_ids: Iterable[str]) -> dict[str, dict[str, Any]]:
        cids = tuple(dict.fromkeys(chunk_ids))
        if not cids:
            return {}
        if self.overlay:
            conn = self._conn()
            out: dict[str, dict[str, Any]] = {}
            for offset in range(0, len(cids), 400):
                batch = cids[offset : offset + 400]
                ph = ','.join('?' for _ in batch)
                for row in conn.execute(
                    f'SELECT chunk_id, payload FROM main.ov_chunk_payloads_local WHERE chunk_id IN ({ph})',
                    batch,
                ):
                    out[row[0]] = json.loads(zlib.decompress(row[1]))
                if self._has_inherited_chunks:
                    for row in conn.execute(
                        f'SELECT ic.*, bp.payload FROM main.ov_inherited_chunks ic '
                        f'JOIN base.chunk_payloads bp ON bp.chunk_id = ic.base_chunk_id '
                        f'WHERE ic.chunk_id IN ({ph})',
                        batch,
                    ):
                        out[row['chunk_id']] = self._overlay_unpack_inherited(row['payload'], row)
            return out
        ids_json = json.dumps(cids)
        return {row[0]:json.loads(zlib.decompress(row[1])) for row in self.db.execute(
            'SELECT chunk_id,payload FROM chunk_payloads WHERE chunk_id IN (SELECT value FROM json_each(?))',
            (ids_json,))}

    def ranked_evidence(self, entities: dict[str, Any], *, query_terms: Sequence[str],
                        supplied: dict[str, Sequence[str]], content_types: frozenset[str],
                        public_only: bool, source_required: bool, limit: int
                        ) -> tuple[dict[str, tuple[str, ...]], dict[str, dict[str, Any]]]:
        """Choose the same validated chunk IDs before decoding full payloads.

        Supplied IDs keep their original order and aliases. Supplemental IDs
        retain the existing 10,000 linked chunks per entity, before type or
        ownership restrictions. No entity/candidate budget is reduced here.
        """
        from elden_rag.retrieval.evidence_hydrator import EvidenceHydrator
        ids = tuple(entities)
        options: dict[str, dict[str, Any]] = {eid:{} for eid in ids}
        requested = tuple(dict.fromkeys(key for values in supplied.values() for key in values))
        metadata = {}
        if self.overlay:
            # Direct primary-key lookups on physical tables (eliminates UNION ALL view full scans!)
            conn = self._conn()
            pub_flag = int(public_only)
            src_flag = int(source_required)
            by_ent_cids: dict[str, list[str]] = {}
            for offset in range(0, len(ids), 400):
                batch = ids[offset : offset + 400]
                ph = ','.join('?' for _ in batch)
                for eid, cid in conn.execute(
                    f'SELECT entity_id, chunk_id FROM main.ov_chunks_local '
                    f'WHERE entity_id IN ({ph}) AND (?=0 OR public=1)',
                    (*batch, pub_flag),
                ):
                    by_ent_cids.setdefault(eid, []).append(cid)
                if self._has_inherited_chunks:
                    for eid, cid in conn.execute(
                        f'SELECT ic.entity_id, ic.chunk_id FROM main.ov_inherited_chunks ic '
                        f'JOIN base.chunks bc ON bc.chunk_id = ic.base_chunk_id '
                        f'WHERE ic.entity_id IN ({ph}) AND (?=0 OR bc.public=1)',
                        (*batch, pub_flag),
                    ):
                        by_ent_cids.setdefault(eid, []).append(cid)
            capped_pairs: list[tuple[str, str]] = []
            needed_cids: set[str] = set()
            for eid, cids_e in by_ent_cids.items():
                if len(cids_e) > 10000:
                    cids_e.sort()
                    cids_e = cids_e[:10000]
                for cid in cids_e:
                    capped_pairs.append((eid, cid))
                    needed_cids.add(cid)
            all_lookup_cids = tuple(needed_cids | set(requested))
            if all_lookup_cids:
                for offset in range(0, len(all_lookup_cids), 400):
                    batch = all_lookup_cids[offset : offset + 400]
                    ph = ','.join('?' for _ in batch)
                    for row in conn.execute(
                        f'SELECT * FROM main.ov_evidence_selection_local WHERE chunk_id IN ({ph})',
                        batch,
                    ):
                        metadata.setdefault(row['chunk_id'], dict(row))
                    if self._has_inherited_chunks:
                        for row in conn.execute(
                            f'SELECT ic.chunk_id, ic.evidence_id, es.title, es.search_text, es.content_type, '
                            f'es.public, 1 AS sourced, json_array(ic.entity_id) AS owners '
                            f'FROM main.ov_inherited_chunks ic '
                            f'JOIN base.evidence_selection es ON es.chunk_id = ic.base_chunk_id '
                            f'WHERE ic.chunk_id IN ({ph})',
                            batch,
                        ):
                            metadata.setdefault(row['chunk_id'], dict(row))
            missing_req = tuple(k for k in requested if k not in metadata)
            if missing_req:
                for offset in range(0, len(missing_req), 400):
                    batch = missing_req[offset : offset + 400]
                    ph = ','.join('?' for _ in batch)
                    for row in conn.execute(
                        f'SELECT * FROM main.ov_evidence_selection_local WHERE evidence_id IN ({ph})',
                        batch,
                    ):
                        metadata.setdefault(row['chunk_id'], dict(row))
                    if self._has_inherited_chunks:
                        for row in conn.execute(
                            f'SELECT ic.chunk_id, ic.evidence_id, es.title, es.search_text, es.content_type, '
                            f'es.public, 1 AS sourced, json_array(ic.entity_id) AS owners '
                            f'FROM main.ov_inherited_chunks ic '
                            f'JOIN base.evidence_selection es ON es.chunk_id = ic.base_chunk_id '
                            f'WHERE ic.evidence_id IN ({ph})',
                            batch,
                        ):
                            metadata.setdefault(row['chunk_id'], dict(row))
            for eid, cid in capped_pairs:
                val = metadata.get(cid)
                if (
                    val is not None
                    and val['content_type'] in content_types
                    and (not src_flag or val['sourced'])
                    and (not pub_flag or val['public'])
                ):
                    options[eid][val['evidence_id']] = val
        else:
            linked = self.db.execute(
                'WITH selected AS (SELECT entity_id,chunk_id,ROW_NUMBER() OVER '
                '(PARTITION BY entity_id ORDER BY chunk_id) AS n FROM chunks INDEXED BY chunks_scope '
                'WHERE entity_id IN (SELECT value FROM json_each(?)) AND (?=0 OR public=1)) '
                'SELECT s.entity_id,p.* FROM selected s JOIN evidence_selection p ON p.chunk_id=s.chunk_id '
                'WHERE s.n<=10000 AND p.content_type IN (SELECT value FROM json_each(?)) '
                'AND (?=0 OR p.sourced=1) AND (?=0 OR p.public=1)',
                (json.dumps(ids), int(public_only), json.dumps(sorted(content_types)), int(source_required), int(public_only)))
            for row in linked:
                value = metadata.setdefault(row['chunk_id'],dict(row))
                options[row['entity_id']][row['evidence_id']] = value
            for row in self.db.execute(
                'SELECT * FROM evidence_selection WHERE chunk_id IN ('
                'SELECT value FROM json_each(?) UNION SELECT chunk_id FROM evidence_selection '
                'WHERE evidence_id IN (SELECT value FROM json_each(?)))',
                (json.dumps(requested),json.dumps(requested))):
                metadata.setdefault(row['chunk_id'],dict(row))
        by_id = {key:value for value in metadata.values() for key in (value['chunk_id'],value['evidence_id'])}
        relevance = {key:sum(term in value['search_text'] for term in query_terms) for key,value in metadata.items()}
        owners = {key:frozenset(json.loads(value['owners'])) for key,value in metadata.items()}
        selected = {}
        for eid,entity in entities.items():
            order = {key:i for i,key in enumerate(supplied.get(eid,()))}
            for key in order:
                if key in by_id:
                    options[eid][key] = by_id[key]
            valid = {key:value for key,value in options[eid].items()
                     if eid in owners[value['chunk_id']] and value['content_type'] in content_types
                     and (not source_required or value['sourced']) and (not public_only or value['public'])}
            def rank(key):
                value = valid[key]
                return (EvidenceHydrator._entity_evidence_priority({'evidence_type':'chunk','title':value['title']},entity),
                        -relevance[value['chunk_id']], order.get(key,len(order)),key)
            selected[eid] = tuple(heapq.nsmallest(limit,valid,key=rank))
        rows = self.chunk_evidence((key for values in selected.values() for key in values),public_only=public_only)
        return selected,rows

    def fts_links(self, rowids: Sequence[int], *, entity_types: tuple[str, ...], content_scope: str,
                  entity_ids: tuple[str, ...], allowed_entity_ids: frozenset[str] | None,
                  public_only: bool) -> dict[int, list[dict[str, Any]]]:
        clauses = ['chunk_rowid IN (SELECT value FROM json_each(?))','(?=0 OR public=1)']
        args: list[Any] = [json.dumps(rowids),int(public_only)]
        for column,values,enabled in (('entity_type',entity_types,bool(entity_types)),
                                      ('entity_id',entity_ids,bool(entity_ids)),
                                      ('entity_id',allowed_entity_ids,allowed_entity_ids is not None)):
            if enabled:
                clauses.append(column+' IN (SELECT value FROM json_each(?))')
                args.append(json.dumps(sorted(values)))
        if content_scope!='all':
            clauses.append('is_dlc=?');args.append(int(content_scope=='dlc'))
        result: dict[int,list[dict[str,Any]]] = {}
        for row in self.db.execute('SELECT * FROM fts_links WHERE '+' AND '.join(clauses),args):
            result.setdefault(row['chunk_rowid'],[]).append(dict(row))
        return result

    def chunk_evidence(self, ids: Iterable[str], *, public_only: bool) -> dict[str, dict[str, Any]]:
        ids = tuple(dict.fromkeys(ids))
        if not ids:
            return {}
        result = {}
        if self.overlay:
            conn = self._conn()
            for offset in range(0, len(ids), 400):
                batch = ids[offset : offset + 400]
                ph = ','.join('?' for _ in batch)
                for row in conn.execute(
                    f'SELECT payload FROM main.ov_chunk_payloads_local WHERE chunk_id IN ({ph}) '
                    f'UNION ALL SELECT payload FROM main.ov_chunk_payloads_local WHERE evidence_id IN ({ph}) '
                    f'AND chunk_id NOT IN ({ph})',
                    (*batch, *batch, *batch),
                ):
                    value = json.loads(zlib.decompress(row[0]))
                    if not public_only or value['publicly_releasable']:
                        value = {'evidence_type': 'chunk', **value}
                        result[value['chunk_id']] = value
                        result[value['evidence_id']] = value
                if self._has_inherited_chunks:
                    for row in conn.execute(
                        f'SELECT ic.*, bp.payload FROM main.ov_inherited_chunks ic '
                        f'JOIN base.chunk_payloads bp ON bp.chunk_id = ic.base_chunk_id '
                        f'WHERE ic.chunk_id IN ({ph}) OR ic.evidence_id IN ({ph})',
                        (*batch, *batch),
                    ):
                        value = self._overlay_unpack_inherited(row['payload'], row)
                        if not public_only or value['publicly_releasable']:
                            value = {'evidence_type': 'chunk', **value}
                            result[value['chunk_id']] = value
                            result[value['evidence_id']] = value
            return {key: result[key] for key in ids if key in result}
        requested = json.dumps(ids)
        for row in self.db.execute(
            'SELECT payload FROM chunk_payloads WHERE chunk_id IN (SELECT value FROM json_each(?)) '
            'UNION ALL SELECT payload FROM chunk_payloads WHERE evidence_id IN (SELECT value FROM json_each(?)) '
            'AND chunk_id NOT IN (SELECT value FROM json_each(?))',
            (requested, requested, requested)):
            value = json.loads(zlib.decompress(row[0]))
            if not public_only or value['publicly_releasable']:
                value = {'evidence_type':'chunk',**value}
                result[value['chunk_id']] = value
                result[value['evidence_id']] = value
        return {key:result[key] for key in ids if key in result}

    def equipment(self, *, branches: Sequence[Sequence[NumericPredicate]], manual: Sequence[NumericPredicate],
                  entity_ids: frozenset[str], contexts: frozenset[str], include_configurations: bool = True
                  ) -> tuple[dict[str, tuple[dict[str, Any], ...]], frozenset[str]]:
        def clause(predicates: Sequence[NumericPredicate]) -> tuple[str, list[Any]]:
            checks, args = [], []
            for p in predicates:
                column = _COLUMNS[p.field]
                if p.operator=='between':
                    checks.append(f'{column} BETWEEN ? AND ?'); args.extend([p.value,p.upper])
                elif p.operator=='not_gt':
                    checks.append(f'({column} IS NULL OR {column}<=?)'); args.append(p.value)
                else:
                    checks.append(column+{'gt':'>','lt':'<','eq':'='}[p.operator]+'?'); args.append(p.value)
            return '('+(' AND '.join(checks) or '1')+')',args
        base,base_args = clause(manual)
        alternatives = [clause(branch) for branch in branches]
        condition = base + (' AND ('+' OR '.join(c[0] for c in alternatives)+')' if alternatives else '')
        args = [*base_args,*(x for _,values in alternatives for x in values),json.dumps(sorted(entity_ids)),json.dumps(sorted(contexts))]
        scope = condition+' AND entity_id IN (SELECT value FROM json_each(?)) AND context IN (SELECT value FROM json_each(?))'
        conn = self._conn()
        equipment_ids = frozenset(r[0] for r in conn.execute('SELECT entity_id FROM equipment_entities'))
        if not include_configurations:
            return {r[0]:() for r in conn.execute('SELECT DISTINCT entity_id FROM equipment WHERE '+scope+' ORDER BY entity_id',args)},equipment_ids
        matches = {}
        # Select at most the existing eight rows per entity before loading BLOBs.
        sql = ('WITH eligible AS (SELECT entity_id,context,ordinal,ROW_NUMBER() OVER '
               '(PARTITION BY entity_id ORDER BY context,ordinal) AS n FROM equipment WHERE '+scope+') '
               'SELECT e.entity_id,e.context,e.payload FROM eligible x JOIN equipment e ON '
               'e.entity_id=x.entity_id AND e.context=x.context AND e.ordinal=x.ordinal '
               'WHERE x.n<=8 ORDER BY e.entity_id,e.context,e.ordinal')
        for row in conn.execute(sql,args):
            value = json.loads(zlib.decompress(row[2]))
            hits = [i for i,branch in enumerate(branches) if all(p.matches(value) for p in branch)]
            matches.setdefault(row[0],[]).append({'context':row[1],'affinity':value['affinity'],
                'upgrade_level':value['upgrade_level'],'branches':hits,
                'values':{k:value[k] for k in ('weight','requirements','fp_cost','stamina_cost','status_buildup')}})
        return {eid:tuple(rows) for eid,rows in matches.items()},equipment_ids
