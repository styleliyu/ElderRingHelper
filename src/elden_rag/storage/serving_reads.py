"""Rebuildable, source-bound read projections prepared outside serving requests."""
from __future__ import annotations

import hashlib
import json
import logging
import math
import os
from pathlib import Path
import sqlite3
import tempfile
from typing import Any
from urllib.parse import quote
import zlib
from collections.abc import Iterable, Sequence

from elden_rag.retrieval.conditions import FIELD_LABELS, NumericPredicate


_FIELDS = tuple(FIELD_LABELS)
_COLUMNS = {field: 'n' + str(i) for i, field in enumerate(_FIELDS)}
_RULES = hashlib.sha256((''.join(path.read_text(encoding='utf-8') for path in (
    Path(__file__),Path(__file__).with_name('repository.py'),Path(__file__).with_name('detail_repository.py')))
    + json.dumps(_FIELDS)).encode('utf-8')).hexdigest()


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
            for value in repository.iter_chunks():
                db.execute('INSERT INTO chunk_payloads VALUES(?,?,?)',(value['chunk_id'],value['evidence_id'],_pack(value)))
            for row in repository._connection.execute(
                "SELECT ce.entity_id,c.chunk_id,c.content_type,c.publicly_releasable FROM chunk_entities ce "
                "JOIN chunks c ON c.build_id=ce.build_id AND c.chunk_id=ce.chunk_id "
                "WHERE ce.build_id=? ORDER BY ce.entity_id,c.chunk_id", (repository.build_id,)):
                db.execute('INSERT INTO chunks VALUES(?,?,?,?)',tuple(row))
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


class ServingReads:
    def __init__(self, db: sqlite3.Connection, kind: str):
        self.db, self.kind = db, kind

    @classmethod
    def open(cls, repository: Any) -> ServingReads | None:
        path = repository.database_path.with_name('serving-reads.sqlite3')
        if not path.is_file():
            return None
        db = None
        try:
            db = sqlite3.connect('file:'+quote(path.as_posix(),safe='/:%')+'?mode=ro',uri=True,check_same_thread=False)
            db.row_factory = sqlite3.Row
            db.execute('PRAGMA query_only=ON')
            metadata = json.loads(db.execute('SELECT payload FROM metadata').fetchone()[0])
            if not isinstance(metadata, dict):
                raise ValueError('invalid serving read projection metadata')
            if {k:metadata.get(k) for k in _binding(repository)} != _binding(repository):
                db.close()
                logging.getLogger(__name__).info('Serving read projection binding changed; using source repository')
                return None
            kind = metadata['kind']
            required = {'equipment','equipment_entities'} if kind=='detail' else {'chunks','chunk_payloads'} if kind=='rag' else set()
            tables = {r[0] for r in db.execute("SELECT name FROM sqlite_schema WHERE type='table'")}
            if not required or not required <= tables:
                raise ValueError('incomplete serving read projection')
            return cls(db,kind)
        except (sqlite3.Error, ValueError, KeyError, TypeError, OSError):
            if db is not None:
                db.close()
            logging.getLogger(__name__).warning('Serving read projection is unavailable; using source repository')
            return None

    def chunks(self, entity_ids: Iterable[str], *, limit: int, public_only: bool,
               content_types: frozenset[str] | None = None) -> dict[str, tuple[dict[str, Any], ...]]:
        ids = tuple(entity_ids)
        result = {eid:[] for eid in ids}
        if not ids:
            return {}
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
        return {row[0]:json.loads(zlib.decompress(row[1])) for row in self.db.execute(
            'SELECT chunk_id,payload FROM chunk_payloads WHERE chunk_id IN (SELECT value FROM json_each(?))',
            (json.dumps(tuple(chunk_ids)),))}

    def chunk_evidence(self, ids: Iterable[str], *, public_only: bool) -> dict[str, dict[str, Any]]:
        ids = tuple(ids)
        requested = json.dumps(ids)
        result = {}
        for row in self.db.execute(
            'SELECT payload FROM chunk_payloads WHERE chunk_id IN (SELECT value FROM json_each(?)) '
            'UNION ALL SELECT payload FROM chunk_payloads WHERE evidence_id IN (SELECT value FROM json_each(?))',
            (requested,requested)):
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
        equipment_ids = frozenset(r[0] for r in self.db.execute('SELECT entity_id FROM equipment_entities'))
        if not include_configurations:
            return {r[0]:() for r in self.db.execute('SELECT DISTINCT entity_id FROM equipment WHERE '+scope+' ORDER BY entity_id',args)},equipment_ids
        matches = {}
        # Select at most the existing eight rows per entity before loading BLOBs.
        sql = ('WITH eligible AS (SELECT entity_id,context,ordinal,ROW_NUMBER() OVER '
               '(PARTITION BY entity_id ORDER BY context,ordinal) AS n FROM equipment WHERE '+scope+') '
               'SELECT e.entity_id,e.context,e.payload FROM eligible x JOIN equipment e ON '
               'e.entity_id=x.entity_id AND e.context=x.context AND e.ordinal=x.ordinal '
               'WHERE x.n<=8 ORDER BY e.entity_id,e.context,e.ordinal')
        for row in self.db.execute(sql,args):
            value = json.loads(zlib.decompress(row[2]))
            hits = [i for i,branch in enumerate(branches) if all(p.matches(value) for p in branch)]
            matches.setdefault(row[0],[]).append({'context':row[1],'affinity':value['affinity'],
                'upgrade_level':value['upgrade_level'],'branches':hits,
                'values':{k:value[k] for k in ('weight','requirements','fp_cost','stamina_cost','status_buildup')}})
        return {eid:tuple(rows) for eid,rows in matches.items()},equipment_ids
