"""Runtime lookup and validation of source-bound read projections."""

from __future__ import annotations

from collections.abc import Iterable, Mapping, Sequence
import heapq
import json
import logging
import sqlite3
import threading
from typing import Any
from urllib.parse import quote
import zlib

from elden_rag.domain.equipment import NumericPredicate
from elden_rag.domain.evidence_priority import EvidencePriority
from elden_rag.storage.equipment_filtering import read_equipment
from elden_rag.storage.serving_builder import EQUIPMENT_COLUMNS, prepare, prepare_overlay
from elden_rag.storage.serving_contract import _COMPATIBLE_V1_RULES, _RULES, _binding


__all__ = ("ServingReads", "prepare", "prepare_overlay")


def _check_equipment_axes(db: sqlite3.Connection, *, overlay: bool) -> None:
    schemas = ("base.table_info(equipment)", "main.table_info(ov_equipment_local)") if overlay else (
        "main.table_info(equipment)",
    )
    for table in schemas:
        if tuple(row[1] for row in db.execute("PRAGMA " + table)) != EQUIPMENT_COLUMNS:
            raise ValueError("invalid equipment projection column order")


class ServingReads:
    def __init__(
        self,
        db: sqlite3.Connection,
        kind: str,
        *,
        overlay: bool = False,
        build_id: str | None = None,
        has_inherited_chunks: bool = True,
        has_equipment_axes: bool = False,
        uri: str | None = None,
        base_uri: str | None = None,
        views_sql: str | None = None,
    ):
        self.db, self.kind, self.overlay, self.build_id = db, kind, overlay, build_id
        self._has_inherited_chunks = bool(has_inherited_chunks)
        self.has_equipment_axes = has_equipment_axes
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
            records = db.execute("SELECT payload FROM metadata LIMIT 2").fetchall()
            metadata = json.loads(records[0][0]) if len(records) == 1 else None
            if (not isinstance(metadata, dict) or metadata.get("kind") not in ("rag", "detail")
                    or type(metadata.get("overlay", False)) is not bool):
                status['fallback_reason'] = 'invalid_metadata'
                raise ValueError('invalid serving read projection metadata')
            is_overlay = metadata.get('overlay', False)
            status['overlay'] = is_overlay
            status['kind'] = metadata.get('kind')
            status['actual_rules'] = metadata.get('rules')
            status['actual_build_id'] = metadata.get('build_id')
            status['actual_database_sha256'] = metadata.get('database_sha256')
            expected = {**expected_base, 'version': 2} if is_overlay else expected_base
            actual = {key: metadata.get(key) for key in expected}
            binding_matches = all(
                type(actual[key]) is type(value) and actual[key] == value
                for key, value in expected.items() if key != "rules"
            )
            if not binding_matches or actual["rules"] not in (expected["rules"], *_COMPATIBLE_V1_RULES):
                db.close()
                db = None
                status['fallback_reason'] = 'rules_mismatch' if binding_matches else 'binding_mismatch'
                logging.getLogger(__name__).info('Serving read projection binding changed; using source repository')
                return None, status
            kind = metadata['kind']
            has_axes = kind == 'detail' and actual['rules'] == _RULES
            if is_overlay:
                from elden_rag.storage.overlay import resolve_base_path, sha256_file
                ov_base = metadata.get('overlay_base')
                if not isinstance(ov_base, dict):
                    status['fallback_reason'] = 'overlay_base_incomplete'
                    raise ValueError('missing overlay serving_reads base binding')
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
                    if has_axes:
                        _check_equipment_axes(db, overlay=True)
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
                        has_equipment_axes=has_axes,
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
            if has_axes:
                _check_equipment_axes(db, overlay=False)
            status['loaded'] = True
            return cls(db, kind, has_equipment_axes=has_axes), status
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
            priority = EvidencePriority.for_entity(entity)

            def rank(key: str) -> tuple[int, int, int, str]:
                value = valid[key]
                return (priority.chunk(value['title']),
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

    def equipment(
        self, *, branches: Sequence[Sequence[NumericPredicate]], manual: Sequence[NumericPredicate],
        entity_ids: frozenset[str], contexts: frozenset[str], include_configurations: bool = True,
        selected: Mapping[str, str | int] | None = None,
    ) -> tuple[dict[str, tuple[dict[str, Any], ...]], frozenset[str]]:
        return read_equipment(self._conn(), branches=branches, manual=manual, entity_ids=entity_ids,
                              contexts=contexts, include_configurations=include_configurations,
                              selected=selected, projected_axes=self.has_equipment_axes)
