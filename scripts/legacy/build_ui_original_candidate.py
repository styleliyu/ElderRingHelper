"""Complete sourced original-game UI metadata and missing native text.

Build a new local pair from the selected immutable pair, preserving all existing
content and adding source-bound native chunks and parameter-backed categories.
"""
from __future__ import annotations

import argparse
from contextlib import closing
import hashlib
import json
from pathlib import Path
import sqlite3
import sys

ROOT = Path(__file__).resolve().parents[2]
if __name__ == "__main__" and str(ROOT / "scripts") not in sys.path:
    sys.path.insert(0, str(ROOT / "scripts"))

from build_content_candidate import dump, file_hash, finalize, prepare_database, tables
from elden_rag.domain.evidence import DocumentSpan, EvidenceChunk
from elden_rag.domain.item_categories import item_category
from elden_rag.domain.p0 import SourceRef, DocumentSource
from elden_rag.ingest.content_projection import digest
from elden_rag.ingest.convergence import display_text, read_param, read_text_directory
from elden_rag.ingest.tht_placeholders import is_placeholder_text
from elden_rag.retrieval.base import normalize_query
from elden_rag.storage import ReadOnlyRepository, DetailReadOnlyRepository
from elden_rag.storage.detail_builder import DetailSQLiteBuildManifest, activate_detail_build
from elden_rag.storage.fts_builder import aliases_lexicon, build_fts_index, load_lexical_config
from elden_rag.storage.sqlite_builder import SQLiteBuildManifest

FAMILIES = {'weapon': 'Weapon', 'goods': 'Goods', 'protector': 'Protector', 'accessory': 'Accessory', 'gem': 'Gem', 'skill': 'Arts'}


def supplement_chinese(repository, text_root: Path):
    """Recover existing entries omitted by the older named-document import.

    A native table family and record ID identify the owner, including duplicate
    names. Incidental text links and English chunks do not cover Chinese prose.
    """
    native, issues = read_text_directory(text_root, text_root.parent)
    if issues:
        raise ValueError(f'ambiguous original Chinese records: {issues[:3]}')
    entities = {e['entity_id']: e for e in repository.iter_entities()}
    expected = {ref['revision'].removeprefix('sha256:') for e in entities.values()
                for ref in e['source_refs'] if ref.get('source_id') == 'local_game_zh_text' and ref.get('revision')}
    archive = text_root.parent / 'item_dlc02.msgbnd.dcx'
    if file_hash(archive) not in expected:
        raise ValueError('Chinese source archive differs from the selected original dataset')
    covered = set()
    for chunk in repository.iter_chunks():
        if chunk.get('language') not in {'zh-CN', 'zhocn'} or chunk.get('content_type') != 'item_description':
            continue
        for eid in chunk.get('entity_ids') or ():
            if chunk.get('title') == entities.get(eid, {}).get('name_zh'):
                covered.add(eid)
    additions, inputs = [], {archive}
    for eid, entity in entities.items():
        parts = eid.split(':')
        if len(parts) != 3 or parts[1] not in FAMILIES or eid in covered:
            continue
        family, record_id = FAMILIES[parts[1]], parts[2]
        name = native.get((family + 'Name', record_id))
        if not name or display_text(name.text or '') != entity.get('name_zh'):
            continue
        fragments = [native[family + suffix, record_id] for suffix in ('Info', 'Caption', 'Info2', 'Effect', 'Dialog')
                     if (family + suffix, record_id) in native and (native[family + suffix, record_id].text or '').strip()]
        if not fragments:
            continue
        sources, texts = [], []
        for row in [name, *fragments]:
            path = text_root.parent / row.source_file
            inputs.add(path)
            document_id = f'original-ui-zh:{row.table}:{record_id}:{row.layer}'
            texts.append((document_id, display_text(row.text or '')))
            sources.append(DocumentSource(dataset='eldenring-local-game', file=row.source_file,
                table=row.table + '.fmg', record_ids=(record_id,), revision='sha256:' + file_hash(path),
                license='游戏专有内容', repository_url=None, url=''))
        text = '\n\n'.join(value for _, value in texts)
        key = digest({'owner': eid, 'parts': texts, 'sources': [s.model_dump(mode='json') for s in sources]})
        additions.append(EvidenceChunk(evidence_id='evidence:' + key[:32], chunk_id='chunk:' + key[:32],
            content_type='item_description', category='物品原文', subcategory=entity['entity_type'],
            title=entity['name_zh'], text=text, language='zh-CN', document_ids=tuple(doc for doc, _ in texts),
            document_spans=tuple(DocumentSpan(document_id=doc, document_sequence=i, start=0, end=len(value))
                                 for i, (doc, value) in enumerate(texts)), sequence_index=0, sequence_count=1,
            scene_id=None, speaker=None, entity_ids=(eid,), sources=tuple(sources), game_version=None,
            data_version='sha256:' + key, content_hash='sha256:' + hashlib.sha256(text.encode()).hexdigest(),
            rule_version='original-ui-native-text-v2', is_dlc=entity.get('is_dlc'), publicly_releasable=False))
    return additions, inputs


def supplement(repository, english_root: Path):
    english, issues = read_text_directory(english_root, english_root.parent)
    if issues:
        raise ValueError(f'ambiguous original English records: {issues[:3]}')
    entities = list(repository.iter_entities())
    english_provenance = next(ref for entity in entities for ref in entity['source_refs']
                              if ref.get('source_id') == 'local_game_en_text')
    expected = {ref['revision'].removeprefix('sha256:') for entity in entities for ref in entity['source_refs']
                if ref.get('source_id') == 'local_game_en_text' and ref.get('revision')}
    if file_hash(english_root.parent / 'item_dlc02.msgbnd.dcx') not in expected:
        raise ValueError('English source archive differs from the selected original dataset')
    goods_root = ROOT / 'data/sources/eldenring-local-params/extracted'
    goods = read_param(goods_root, 'EquipParamGoods')
    snapshot = ROOT / 'data/sources/p10-acquisition/local-game-v13'
    manifest = json.loads((snapshot / 'manifest.json').read_text(encoding='utf-8'))
    gesture_path = snapshot / 'gesture-params.jsonl'
    pinned = next(row['sha256'] for row in manifest['files'] if row['path'] == gesture_path.name)
    if file_hash(gesture_path) != pinned or manifest['archive_headers']['regulation.bin'] != file_hash(ROOT / 'data/sources/eldenring-local-params/regulation.bin'):
        raise ValueError('gesture snapshot does not match the original regulation')
    gestures = {str(row['itemId']): str(row['id']) for row in
                (json.loads(line) for line in gesture_path.read_text(encoding='utf-8').splitlines()) if row['itemId'] >= 0}
    covered = {}
    for row in repository.iter_chunks():
        for source in row.get('sources') or ():
            table = str(source.get('table') or '')
            for prefix, family in FAMILIES.items():
                if not table.startswith(family):
                    continue
                for key in source.get('record_ids') or ():
                    eid = f'er:{prefix}:{key}'
                    if row.get('language') == 'en':
                        covered.setdefault(eid, set()).update(suffix for suffix in ('Name', 'Info', 'Caption', 'Info2', 'Effect', 'Dialog')
                            if family + suffix + '.fmg' in table or family + suffix + '_dlc' in table)
    updates, additions, source_files = {}, [], {goods.path, gesture_path, snapshot / 'manifest.json'}
    for entity in entities:
        eid = entity['entity_id']
        parts = eid.split(':')
        if len(parts) != 3 or parts[1] not in FAMILIES or not parts[2].isdigit():
            continue
        prefix, record_id = parts[1:]
        family = FAMILIES[prefix]
        update, refs = {}, list(entity['source_refs'])
        if prefix == 'goods':
            row = goods.rows.get(record_id)
            if row is not None and entity['entity_type'] in {'sorcery', 'incantation'} and row.values.get('goodsType') not in {5, 16, 17, 18}:
                kind = 'material' if row.values.get('goodsType') in {2, 14} else 'consumable' if row.values.get('isConsume') == 1 else 'item'
                update.update(entity_type=kind, subcategory=kind)
            if row is not None and row.values.get('goodsType') in (7, 8):
                update.update(entity_type='spirit_ash', subcategory='spirit_ash')
            elif record_id in gestures:
                update['subcategory'] = 'items.gestures'
                refs.append({'source_id': 'original-ui:GestureParam:' + gestures[record_id], 'kind': 'fact',
                    'path': 'local://original/gesture-params.jsonl#id=' + gestures[record_id], 'revision': 'sha256:' + pinned,
                    'captured_at': manifest['captured_at'], 'game_version': manifest['game_version'],
                    'license': '游戏专有内容', 'usage_restrictions': 'local-full'})
            category = item_category({**entity, **update})
            if category:
                update['subcategory'] = category
        name_row = english.get((family + 'Name', record_id))
        if name_row and is_placeholder_text(display_text(name_row.text or '')):
            name_row = None
        name = display_text(name_row.text or '') if name_row else entity.get('name_en')
        if is_placeholder_text(name):
            name = None
        if name and name != entity.get('name_en'):
            update['name_en'] = name
            if name_row:
                name_path = english_root.parent / name_row.source_file
                source_files.add(name_path)
                refs.append(SourceRef.model_validate({**english_provenance, 'source_id': f'original-ui-en:{name_row.table}:{record_id}:{name_row.layer}', 'kind': 'fact',
                    'path': 'local://original/' + name_row.source_file + '#id=' + record_id,
                    'revision': 'sha256:' + file_hash(name_path)}).model_dump(mode='json'))
        fragments = [english[family + suffix, record_id] for suffix in ('Info', 'Caption', 'Info2', 'Effect', 'Dialog')
                     if suffix not in covered.get(eid, ()) and (family + suffix, record_id) in english
                     and (english[family + suffix, record_id].text or '').strip()]
        if fragments:
            native = ([name_row] if name_row and (name_row.text or '').strip() else []) + fragments
            sources, parts_text = [], []
            for fragment in native:
                path = english_root.parent / fragment.source_file
                source_files.add(path)
                document_id = f'original-ui-en:{fragment.table}:{record_id}:{fragment.layer}'
                parts_text.append((document_id, display_text(fragment.text or '')))
                sources.append(DocumentSource(dataset='eldenring-local-game-en', file=fragment.source_file,
                    table=fragment.table + '.fmg', record_ids=(record_id,), revision='sha256:' + file_hash(path),
                    license='游戏专有内容', repository_url=None, url=''))
            text = '\n\n'.join(part for _, part in parts_text)
            key = digest({'owner': eid, 'parts': parts_text, 'sources': [source.model_dump(mode='json') for source in sources]})
            additions.append(EvidenceChunk(evidence_id='evidence:' + key[:32], chunk_id='chunk:' + key[:32],
                content_type='item_description', category='物品原文', subcategory=update.get('entity_type', entity['entity_type']),
                title=name or entity.get('name_zh') or eid, text=text, language='en',
                document_ids=tuple(doc for doc, _ in parts_text),
                document_spans=tuple(DocumentSpan(document_id=doc, document_sequence=index, start=0, end=len(part))
                                     for index, (doc, part) in enumerate(parts_text)), sequence_index=0, sequence_count=1,
                scene_id=None, speaker=None, entity_ids=(eid,), sources=tuple(sources), game_version=None,
                data_version='sha256:' + key, content_hash='sha256:' + hashlib.sha256(text.encode()).hexdigest(),
                rule_version='original-ui-native-text-v1', is_dlc=entity.get('is_dlc'), publicly_releasable=False))
        if refs != entity['source_refs']:
            update['source_refs_json'] = json.dumps(refs, ensure_ascii=False)
        if update:
            updates[eid] = update
    return updates, additions, source_files


def apply_updates(database: Path, build_id: str, updates: dict):
    with closing(sqlite3.connect(database)) as db:
        for eid, values in updates.items():
            previous = db.execute('SELECT entity_type FROM entities WHERE entity_id=?', (eid,)).fetchone()[0]
            if previous in {'sorcery', 'incantation'} and values.get('entity_type', previous) not in {'sorcery', 'incantation'}:
                db.execute('DELETE FROM stats WHERE entity_id=?', (eid,))
                if 'detail_records' in tables(db):
                    db.execute("DELETE FROM detail_records WHERE entity_id=? AND detail_kind IN ('spell','sorcery','incantation')", (eid,))
            db.execute('UPDATE entities SET ' + ','.join(key + '=?' for key in values) + ' WHERE entity_id=?', (*values.values(), eid))
            if values.get('name_en'):
                value = values['name_en']; normalized = normalize_query(value)
                db.execute('UPDATE entities SET name_en_normalized=? WHERE entity_id=?', (normalized, eid))
                if not db.execute('SELECT 1 FROM aliases WHERE entity_id=? AND normalized_alias=?', (eid, normalized)).fetchone():
                    aid = 'alias:' + hashlib.sha256((eid + ':name_en:' + value).encode()).hexdigest()[:32]
                    db.execute('INSERT INTO aliases VALUES(?,?,?,?,?,?)', (aid, build_id, eid, value, normalized, 'name_en'))
        lexical = load_lexical_config(ROOT / 'config/rag/lexical.toml')
        build_fts_index(db, lexical.selected_candidate, lexicon=aliases_lexicon(db, build_id=build_id), index_title=lexical.index_title)
        db.commit()
        return {table: db.execute(f'SELECT count(*) FROM "{table}"').fetchone()[0] for table in tables(db)}


def build(baseline: Path, output: Path):
    if output.exists():
        raise FileExistsError('choose a new local candidate directory')
    with ReadOnlyRepository.open_current(baseline / 'rag') as rag, DetailReadOnlyRepository.open_current(baseline / 'detail') as detail:
        updates, additions, inputs = supplement(detail, ROOT / 'data/sources/eldenring-local-game-en/engus/item_dlc02-msgbnd-dcx')
        chinese, chinese_inputs = supplement_chinese(detail, ROOT / 'data/sources/eldenring-local-game/zhocn/item_dlc02-msgbnd-dcx')
        additions.extend(chinese)
        inputs.update(chinese_inputs)
        seed = {'kind': 'ui-original-20261027', 'rag': file_hash(rag.database_path), 'detail': file_hash(detail.database_path),
                'inputs': {path.relative_to(ROOT).as_posix(): file_hash(path) for path in sorted(inputs)},
                'updates': digest(updates), 'supplements': digest([chunk.model_dump(mode='json') for chunk in additions]), 'builder': file_hash(Path(__file__))}
        rag_id, detail_id = 'p1-' + digest(seed)[:16], 'p5-' + digest({**seed, 'kind': 'detail'})[:16]
        rd, dd = output / 'rag' / rag_id, output / 'detail' / detail_id
        rd.mkdir(parents=True); dd.mkdir(parents=True)
        rm = json.loads((rag.database_path.parent / 'build-manifest.json').read_text(encoding='utf-8'))
        dm = json.loads((detail.database_path.parent / 'build-manifest.json').read_text(encoding='utf-8'))
        with closing(sqlite3.connect(detail.database_path)) as db:
            db.row_factory = sqlite3.Row
            enrichments = [dict(row) for row in db.execute('SELECT * FROM entry_enrichments')]
        prepare_database(rag.database_path, rd / 'knowledge.sqlite3', rag_id, source_detail=detail.database_path, chunks=additions)
        rc = apply_updates(rd / 'knowledge.sqlite3', rag_id, updates)
        rm = {k: v for k, v in rm.items() if k not in ('manifest_sha256', 'database_sha256')}
        rm.update(build_id=rag_id, database_path=f'{rag_id}/knowledge.sqlite3', counts={**rm['counts'], **rc},
                  options={**rm['options'], 'ui_completion': seed})
        rm = finalize(rd / 'knowledge.sqlite3', rm, 1)
        dump(rd / 'build-manifest.json', SQLiteBuildManifest.model_validate(rm).model_dump(mode='json'))
        dump(output / 'rag/current-manifest.json', {'schema_version': 1, 'active_build_id': rag_id,
            'build_manifest_path': f'{rag_id}/build-manifest.json', 'database_path': rm['database_path'],
            'database_sha256': rm['database_sha256'], 'manifest_sha256': rm['manifest_sha256']})
        prepare_database(detail.database_path, dd / 'knowledge.sqlite3', detail_id, enrichments=enrichments, chunks=additions)
        dc = apply_updates(dd / 'knowledge.sqlite3', detail_id, updates)
        baseline_binding = {**dm['rag_baseline'], 'build_id': rag_id, 'database_sha256': rm['database_sha256'],
            'build_manifest_sha256': file_hash(rd / 'build-manifest.json'), 'manifest_sha256': rm['manifest_sha256'],
            'chunk_count': rc['chunks'], 'chunks_sha256': digest([chunk.model_dump(mode='json') for chunk in additions])}
        with closing(sqlite3.connect(dd / 'knowledge.sqlite3')) as db:
            hashes = {table: digest(sorted(db.execute(f'SELECT * FROM "{table}"').fetchall(), key=str)) for table in tables(db)}
        quality = json.loads((detail.database_path.parent / 'reports/data-quality.json').read_text(encoding='utf-8'))
        quality.update(build_id=detail_id, counts={**dm['counts'], **dc}, table_hashes=hashes, rag_baseline=baseline_binding)
        dump(dd / 'reports/data-quality.json', quality)
        dm = {k: v for k, v in dm.items() if k not in ('manifest_sha256', 'database_sha256')}
        dm.update(build_id=detail_id, database_path=f'{detail_id}/knowledge.sqlite3', counts={**dm['counts'], **dc},
            table_hashes=hashes, rag_baseline=baseline_binding, quality_report_path=f'{detail_id}/reports/data-quality.json',
            quality_report_sha256=file_hash(dd / 'reports/data-quality.json'), options={**dm['options'], 'ui_completion': seed})
        dm = finalize(dd / 'knowledge.sqlite3', dm, 2)
        dump(dd / 'build-manifest.json', DetailSQLiteBuildManifest.model_validate(dm).model_dump(mode='json', exclude_none=True))
        activate_detail_build(output / 'detail', detail_id)
        from prepare_serving_catalog import prepare, prepare_search
        prepare(output / 'detail', detail=True)
        prepare_search(output / 'rag')
        report = {'rag_build_id': rag_id, 'detail_build_id': detail_id, 'metadata_updates': len(updates),
                  'english_supplements': len(additions) - len(chinese), 'chinese_supplements': len(chinese),
                  'vector_status': 'pending_reuse_and_new_inputs', 'serving_activated': False}
        dump(output / 'dataset.json', report)
        return report


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--baseline', type=Path, required=True)
    parser.add_argument('--output', type=Path, required=True)
    args = parser.parse_args()
    print(json.dumps(build(args.baseline.resolve(), args.output.resolve())), flush=True)
