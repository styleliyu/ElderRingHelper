"""Create an immutable, aligned retrieval/detail pair from selected entry content.

No selected input or production pointer is modified. Reports distinguish
retained original records from new text projections and presentation metadata.
"""
from __future__ import annotations

import argparse
from collections import defaultdict
from contextlib import closing
import hashlib
import json
import os
from pathlib import Path
import sqlite3
import tempfile

from elden_rag.ingest.content_projection import digest, project_entry_chunks, reviewed_identity_updates
from elden_rag.ingest.player_acquisition import ITEM_LOT_TYPES, read_param
from elden_rag.ingest.map_projection import project_landmark
from elden_rag.storage import ReadOnlyRepository, DetailReadOnlyRepository
from elden_rag.storage.fts_builder import aliases_lexicon, build_fts_index, load_lexical_config
from elden_rag.storage.detail_builder import DetailSQLiteBuildManifest, activate_detail_build
from elden_rag.storage.sqlite_builder import SQLiteBuildManifest

ROOT = Path(__file__).resolve().parents[1]


def load(path: Path):
    return json.loads(path.read_text(encoding='utf-8'))


def dump(path: Path, value):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(',', ':')) + '\n', encoding='utf-8')


def file_hash(path: Path) -> str:
    result = hashlib.sha256()
    with path.open('rb') as stream:
        for block in iter(lambda: stream.read(1024 * 1024), b''):
            result.update(block)
    return result.hexdigest()


def tables(db):
    return [row[0] for row in db.execute("SELECT name FROM sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite_%' AND name NOT LIKE '%_fts%' AND name<>'build_manifest'")]


def columns(db, table):
    return [row[1] for row in db.execute(f'PRAGMA table_info("{table}")')]


def normalize_locations(entities, enrichments, updates, report):
    """Distinguish separate physical locations and merge world-state aliases."""
    by_id = {row['entity_id']: row for row in enrichments if row['kind'] == 'geography'}
    # These original FMG names denote the same place in the two Leyndell states.
    phase_places = {'East Capital Rampart', "Queen's Bedchamber", 'Erdtree Sanctuary', 'Elden Throne', 'Divine Bridge'}
    for group in report['location_groups_for_disambiguation']:
        ids, name = group['entity_ids'], group['name_en']
        if name in phase_places:
            identity = 'er:identity:place:' + digest(name)[:16]
            primary = min(ids, key=lambda eid: (len(eid), eid))
            for eid in ids:
                updates.setdefault(eid, {}).update(identity_id=identity, identity_primary=int(eid == primary), is_dlc=0)
            merged = {'links': [], 'positions': [], 'map_images': []}
            seed = None
            for eid in ids:
                if eid not in by_id:
                    continue
                section = load_section(by_id[eid]); seed = section
                for key in merged:
                    for entry in section['data'].get(key, []):
                        if entry not in merged[key]: merged[key].append(entry)
            if seed:
                seed['data'].update(merged)
                for eid in ids:
                    by_id[eid] = {'entity_id': eid, 'kind': 'geography', 'section_json': json.dumps(seed, ensure_ascii=False)}
            report['groups'].append({'canonical_id': primary, 'entity_ids': ids, 'basis': 'original_leyndell_world_state_place'})
    known_unique = {'Agheel Lake', 'Woodfolk Ruins', 'Finger Ruins of Dheo'}
    for group in report['location_groups_for_disambiguation']:
        ids, name = group['entity_ids'], group['name_en']
        if name in known_unique:
            primary = min(ids, key=lambda eid: (len(eid), eid))
            identity = 'er:identity:place:' + digest(name)[:16]
            existing = next((by_id[eid] for eid in ids if eid in by_id), None)
            for eid in ids:
                updates.setdefault(eid, {}).update(identity_id=identity, identity_primary=int(eid == primary))
                if existing: by_id[eid] = {**existing, 'entity_id': eid}
            report['groups'].append({'canonical_id': primary, 'entity_ids': ids, 'basis': 'reviewed_unique_original_named_place'})
    # Remaining names denote multiple actual places. Region links and original
    # parameter labels supply names; never collapse an artist's shack globally.
    point_rows = read_param(ROOT / 'data/sources/eldenring-local-params/regulation-bin/WorldMapPointParam.param.xml')
    point_regions = {}
    import re
    for row in point_rows.values():
        text_id = 'er:place:' + row.get('textId1', '')
        match = re.match(r'\[([^\]]+)\]', row.get('paramdexName', ''))
        if match: point_regions[text_id] = match[1]
    english_regions = {e.get('name_en'): e.get('name_zh') for e in entities.values() if e['entity_type'] == 'location'}
    english_regions.update({'Liurnia': '利耶尼亚', 'Limgrave': '宁姆格福', 'Altus': '亚坛高原', 'Caelid': '盖利德', 'Weeping Peninsula': '啜泣半岛', 'Gravesite Plain': '墓地平原'})
    for group in report['location_groups_for_disambiguation']:
        ids = group['entity_ids']
        active_groups = defaultdict(list)
        for eid in ids:
            active_groups[updates.get(eid, {}).get('identity_id') or eid].append(eid)
        if len(active_groups) <= 1: continue
        labels = defaultdict(list)
        for key, members in active_groups.items():
            primary = min(members, key=lambda eid: (not updates.get(eid, {}).get('identity_primary', False), len(eid), eid))
            section = load_section(by_id[primary]) if primary in by_id else {'data': {}}
            region = next((link['name'] for link in section['data'].get('links', []) if link['relation'] == 'region'), None)
            region = region or english_regions.get(point_regions.get(primary), point_regions.get(primary))
            positions = section['data'].get('positions', [])
            layer = positions[0].get('map_layer') if positions else None
            if not region:
                region = {'realm_of_shadow': '幽影之地', 'underground': '地下区域'}.get(layer, '交界地')
            labels[region].append((key, members, primary, positions))
        for region, entries in labels.items():
            for index, (_, members, primary, positions) in enumerate(entries):
                # A retained named map marker can lack a region link. It is
                # kept separate with a player-facing location ordinal.
                suffix = region + (f'·第{index + 1}处' if len(entries) > 1 else '')
                for eid in members:
                    updates.setdefault(eid, {})['name_zh'] = entities[eid]['name_zh'] + '（' + suffix + '）'
    retained = [row for row in enrichments if row['kind'] != 'geography']
    return retained + list(by_id.values())


def load_section(row):
    return json.loads(row['section_json'])


def add_vanilla_positions(entities, enrichments, markers_path: Path | None):
    if markers_path is None: return enrichments, {'positions_added': 0}
    markers = load(markers_path)
    lots = read_param(ROOT / 'data/sources/eldenring-local-params/regulation-bin/ItemLotParam_map.param.xml')
    conversions = [json.loads(line) for line in (ROOT / 'artifacts/rag/map-research-20261011/WorldMapLegacyConvParam.jsonl').read_text(encoding='utf-8').splitlines() if line]
    geo = {row['entity_id']: load_section(row) for row in enrichments if row['kind'] == 'geography'}
    additions = set()
    for marker in markers:
        original = marker['original']; lot = lots.get(str(marker['lot_id']))
        if lot is None: raise ValueError('verified marker has no original item lot')
        for slot in range(1, 9):
            prefix = ITEM_LOT_TYPES.get(int(lot[f'lotItemCategory{slot:02}']))
            eid = f"er:{prefix}:{lot[f'lotItemId{slot:02}']}"
            if eid not in entities or entities[eid]['is_dlc'] or int(lot[f'lotItemBasePoint{slot:02}']) <= 0:
                continue
            section = geo.setdefault(eid, {'kind': 'geography', 'availability': 'partial', 'context': {},
                'source_refs': [{'source_id': 'vanilla_verified_marker', 'kind': 'fact', 'license': 'local-only', 'usage_restrictions': '仅限本地使用'}],
                'data': {'links': [], 'positions': [], 'coverage_note': '已核对原版宝物对象的位置；动态出现条件参见获取方式。'}})
            position = {'label': entities[eid]['name_zh'] or entities[eid]['name_en'],
                        'map_id': original['map_id'], **original['position'], 'role': 'pickup',
                        'note': '与原版场景、掉落表和三维位置逐项一致的物品位置。'}
            if position not in section['data']['positions']:
                section['data']['positions'].append(position); additions.add((eid, original['map_id'], original['part']))
            area, gx, gz, _ = map(int, original['map_id'][1:].split('_'))
            projected = project_landmark(area, gx, gz, original['position'], conversions)
            # One reference map per item supplements the existing gallery;
            # every independently verified native position remains retained.
            if projected and not any(p['role'] == 'reference' for p in section['data']['positions']):
                section['data']['positions'].append({'label': position['label'],
                    'map_id': f"m{projected['area']:02}_{projected['grid_x']:02}_{projected['grid_z']:02}_00",
                    **{axis: projected[axis] for axis in ('x', 'y', 'z')}, 'role': 'reference',
                    'map_layer': 'underground' if area == 12 else 'lands_between',
                    'note': '已核对的原版物品位置在大地图上的投影。'})
    return [row for row in enrichments if row['kind'] != 'geography'] + [
        {'entity_id': eid, 'kind': 'geography', 'section_json': json.dumps(section, ensure_ascii=False)} for eid, section in geo.items()
    ], {'positions_added': len(additions), 'items_with_added_positions': len({eid for eid, _, _ in additions}), 'matched_markers': len(markers)}


def faction_rows(config: dict, entities: dict, enrichments: list[dict]):
    bios = {r['entity_id']: r for r in enrichments if r['kind'] == 'biography'}
    result, seen = [], set()
    for character in config['characters']:
        eid = character['entity_id']
        if eid in seen or eid not in bios or entities[eid]['name_en'] != character['name_en']:
            raise ValueError('faction review does not match the bound character biography')
        seen.add(eid)
        evidence = {'entity_id': eid, 'kind': 'biography', 'sha256': digest(load_section(bios[eid])),
                    'review_status': character['review_status']}
        memberships = set()
        for membership in character['memberships']:
            fid = membership['faction_id']
            if fid not in config['factions'] or fid in memberships or not membership['note']:
                raise ValueError('invalid faction membership')
            memberships.add(fid)
            result.append((eid, fid, config['factions'][fid], membership['affiliation'], membership['note'], json.dumps(evidence)))
    if set(bios) != seen:
        raise ValueError('faction review must cover every bound character biography')
    return result


def chunk_row(chunk, build_id):
    c = chunk.model_dump(mode='json')
    keys = ['chunk_id', 'build_id', 'evidence_id', 'content_type', 'category', 'subcategory', 'title', 'text', 'language',
            'document_ids_json', 'document_spans_json', 'overlap_document_ids_json', 'sequence_index', 'sequence_count',
            'scene_id', 'speaker', 'entity_ids_json', 'evidence_kind', 'evidence_strength', 'sources_json', 'game_version',
            'data_version', 'rule_version', 'content_hash', 'is_dlc', 'publicly_releasable']
    return [build_id if key == 'build_id' else json.dumps(c[key[:-5]], ensure_ascii=False) if key.endswith('_json') else c[key] for key in keys]


def prepare_database(seed, destination, build_id, *, source_detail=None, entities=None, enrichments=None, chunks=None, factions=None):
    with closing(sqlite3.connect(seed.resolve().as_uri() + '?mode=ro', uri=True)) as original, closing(sqlite3.connect(destination)) as db:
        original.backup(db); db.execute('PRAGMA foreign_keys=OFF')
        if source_detail:
            with closing(sqlite3.connect(source_detail.resolve().as_uri() + '?mode=ro', uri=True)) as source:
                for table in tables(db):
                    if table in tables(source) and columns(db, table) == columns(source, table):
                        db.execute(f'DELETE FROM "{table}"')
                        placeholders = ','.join('?' for _ in columns(db, table))
                        db.executemany(f'INSERT INTO "{table}" VALUES ({placeholders})', source.execute(f'SELECT * FROM "{table}"'))
        for table in tables(db):
            if 'build_id' in columns(db, table): db.execute(f'UPDATE "{table}" SET build_id=?', (build_id,))
        for eid, update in (entities or {}).items():
            values = {k: v for k, v in update.items() if k in {'identity_id', 'identity_primary', 'is_dlc', 'name_zh'}}
            db.execute('UPDATE entities SET ' + ','.join(k + '=?' for k in values) + ' WHERE entity_id=?', [*values.values(), eid])
            if 'name_zh' in values:
                from elden_rag.retrieval.base import normalize_query
                db.execute('UPDATE entities SET name_zh_normalized=? WHERE entity_id=?', (normalize_query(values['name_zh']), eid))
        if enrichments is not None:
            db.execute('DELETE FROM entry_enrichments')
            db.executemany('INSERT INTO entry_enrichments VALUES(?,?,?,?,?)',
                           [(r['entity_id'], build_id, r['kind'], r['section_json'], 'local_only') for r in enrichments])
        if factions is not None:
            db.executescript('CREATE TABLE IF NOT EXISTS character_factions(entity_id TEXT NOT NULL REFERENCES entities(entity_id),build_id TEXT NOT NULL REFERENCES build_manifest(build_id),faction_id TEXT NOT NULL,label TEXT NOT NULL,affiliation TEXT NOT NULL,note TEXT NOT NULL,evidence_json TEXT NOT NULL,PRIMARY KEY(entity_id,faction_id));CREATE INDEX IF NOT EXISTS faction_lookup ON character_factions(faction_id,entity_id);')
            db.execute('DELETE FROM character_factions')
            db.executemany('INSERT INTO character_factions VALUES(?,?,?,?,?,?,?)', [(eid, build_id, *rest) for eid, *rest in factions])
        for chunk in chunks or []:
            db.execute('INSERT OR IGNORE INTO chunks VALUES(' + ','.join('?' for _ in range(26)) + ')', chunk_row(chunk, build_id))
            for eid in chunk.entity_ids:
                db.execute('INSERT OR IGNORE INTO chunk_entities VALUES(?,?,?,?,?,?)',
                           (build_id, chunk.chunk_id, eid, 'explicit_entry_owner', eid, 1.0))
        lexical = load_lexical_config(ROOT / 'config/rag/lexical.toml')
        build_fts_index(db, lexical.selected_candidate, lexicon=aliases_lexicon(db, build_id=build_id), index_title=lexical.index_title)
        db.commit()
        return {table: db.execute(f'SELECT count(*) FROM "{table}"').fetchone()[0] for table in tables(db)}


def finalize(database, manifest, schema):
    semantic_hash = digest(manifest)
    with closing(sqlite3.connect(database)) as db:
        db.execute('DELETE FROM build_manifest')
        db.execute('INSERT INTO build_manifest VALUES(?,?,?,?)', (manifest['build_id'], schema, semantic_hash,
                   json.dumps(manifest, ensure_ascii=False, sort_keys=True, separators=(',', ':'))))
        db.commit(); db.execute('PRAGMA foreign_keys=ON')
        if db.execute('PRAGMA integrity_check').fetchone()[0] != 'ok' or db.execute('PRAGMA foreign_key_check').fetchall():
            raise ValueError('candidate integrity/reference validation failed')
    return {**manifest, 'manifest_sha256': semantic_hash, 'database_sha256': file_hash(database)}


def build(args):
    with ReadOnlyRepository.open_current(args.rag_root) as rag, DetailReadOnlyRepository.open_current(args.detail_root) as detail:
        entities = {e['entity_id']: e for e in detail.iter_entities()}
        with closing(sqlite3.connect(detail.database_path)) as db:
            db.row_factory = sqlite3.Row
            enrichments = [dict(row) for row in db.execute('SELECT * FROM entry_enrichments')]
            actors = {r[0] for r in db.execute("SELECT entity_id FROM character_directory_reviews WHERE classification='story_actor'")}
        config = load(args.factions)
        if {r['entity_id'] for r in config['characters']} != actors: raise ValueError('faction directory coverage mismatch')
        profiles = load(ROOT / 'config/character_biography_reviews.json')
        profiles['profiles'] += load(ROOT / 'config/character_identity_reviews.json')['profiles']
        updates, identity_report = reviewed_identity_updates(entities, enrichments, profiles)
        enrichments = normalize_locations(entities, enrichments, updates, identity_report)
        # These are different objects with colliding official Chinese labels.
        # Keep the original Chinese aliases and use the bilingual distinction.
        updates.setdefault('er:protector:530300', {})['name_zh'] = '神皮贵族长裤'
        collisions = defaultdict(list)
        for eid, entity in entities.items():
            if entity['entity_type'] == 'location':
                collisions[updates.get(eid, {}).get('name_zh', entity['name_zh'])].append(eid)
        for name, ids in collisions.items():
            if len({entities[eid].get('name_en') for eid in ids}) > 1:
                for eid in ids:
                    updates.setdefault(eid, {})['name_zh'] = name + '（' + entities[eid]['name_en'] + '）'
        enrichments, map_report = add_vanilla_positions(entities, enrichments, args.markers)
        if args.map_images:
            from elden_rag.domain.entry_detail import GeographySection
            images = {entry['entity_id']: entry['section']['data']['map_images'] for entry in load(args.map_images)}
            for row in enrichments:
                if row['kind'] != 'geography' or row['entity_id'] not in images:
                    continue
                section = load_section(row)
                if not any(p['role'] == 'reference' and '物品位置' in p['note'] for p in section['data']['positions']):
                    raise ValueError('map image is not bound to a verified original pickup position')
                for image in images[row['entity_id']]:
                    image['alt'] = image['alt'].replace('大地图地标', '物品位置')
                    image['caption'] = image['caption'].replace('红圈为大地图地标；具体入口路线需结合地形。', '红圈标示已核对的原版物品位置；动态条件参见获取方式。')
                section['data']['map_images'] = images[row['entity_id']]
                row['section_json'] = GeographySection.model_validate(section).model_dump_json()
            map_report['new_item_map_images'] = len(images)
        faction_values = faction_rows(config, entities, enrichments)
        from elden_rag.ingest.original_dialogue import read_original_dialogue, read_original_lore
        documents = {doc['id']: doc['text'] for doc in (json.loads(line) for line in
            (ROOT / 'data/normalized/documents.jsonl').read_text(encoding='utf-8').splitlines() if line)}
        dialogue_docs, _, _, _ = read_original_dialogue(ROOT / 'data/sources/eldenring-local-game/zhocn/menu_dlc02-msgbnd-dcx')
        lore_docs, _, _ = read_original_lore(ROOT / 'data/sources/eldenring-local-game/zhocn/item_dlc02-msgbnd-dcx')
        documents.update(dialogue_docs); documents.update(lore_docs)
        chunks = project_entry_chunks(entities, enrichments, documents=documents)
        seed = {'version': 'entry-content-build-v1', 'rag': file_hash(rag.database_path), 'detail': file_hash(detail.database_path),
                'factions': file_hash(args.factions), 'identity_reviews': file_hash(ROOT / 'config/character_identity_reviews.json'),
                'markers': file_hash(args.markers) if args.markers else None,
                'maps': file_hash(args.map_images) if args.map_images else None,
                'chunks': digest([c.model_dump(mode='json') for c in chunks]),
                'updates': digest(updates), 'enrichments': digest([load_section(r) for r in enrichments]),
                'builder': file_hash(Path(__file__)), 'projection': file_hash(ROOT / 'src/elden_rag/ingest/content_projection.py')}
        rag_id, detail_id = 'p1-' + digest(seed)[:16], 'p5-' + digest({**seed, 'kind': 'detail'})[:16]
        if args.output.exists(): raise FileExistsError('use a new candidate output root')
        args.output.parent.mkdir(parents=True, exist_ok=True)
        stage = Path(tempfile.mkdtemp(prefix='.content-', dir=args.output.parent))
        try:
            rd, dd = stage / 'rag' / rag_id, stage / 'detail' / detail_id
            rd.mkdir(parents=True); dd.mkdir(parents=True)
            root_manifest = load(rag.database_path.parent / 'build-manifest.json')
            detail_manifest = load(detail.database_path.parent / 'build-manifest.json')
            rc = prepare_database(rag.database_path, rd / 'knowledge.sqlite3', rag_id, source_detail=detail.database_path, entities=updates, chunks=chunks)
            rm = {k: v for k, v in root_manifest.items() if k not in {'manifest_sha256', 'database_sha256'}}
            rm.update(build_id=rag_id, database_path=f'{rag_id}/knowledge.sqlite3', counts={**root_manifest['counts'], **rc},
                      options={**rm['options'], 'entry_content': seed})
            rm = finalize(rd / 'knowledge.sqlite3', rm, 1)
            dump(rd / 'build-manifest.json', SQLiteBuildManifest.model_validate(rm).model_dump(mode='json'))
            dump(stage / 'rag/current-manifest.json', {'schema_version': 1, 'active_build_id': rag_id,
                 'build_manifest_path': f'{rag_id}/build-manifest.json', 'database_path': rm['database_path'],
                 'database_sha256': rm['database_sha256'], 'manifest_sha256': rm['manifest_sha256']})
            dc = prepare_database(detail.database_path, dd / 'knowledge.sqlite3', detail_id, entities=updates, enrichments=enrichments, chunks=chunks, factions=faction_values)
            baseline = {**detail_manifest['rag_baseline'], 'build_id': rag_id, 'database_sha256': rm['database_sha256'],
                        'build_manifest_sha256': file_hash(rd / 'build-manifest.json'), 'manifest_sha256': rm['manifest_sha256'],
                        'chunk_count': rc['chunks'], 'chunks_sha256': digest([c.model_dump(mode='json') for c in chunks])}
            with closing(sqlite3.connect(dd / 'knowledge.sqlite3')) as db:
                hashes = {table: digest(sorted(db.execute(f'SELECT * FROM "{table}"').fetchall(), key=str)) for table in tables(db)}
            quality = load(detail.database_path.parent / detail_manifest['quality_report_path'].split('/', 1)[1])
            quality.update(build_id=detail_id, counts={**detail_manifest['counts'], **dc}, table_hashes=hashes, rag_baseline=baseline)
            dump(dd / 'reports/data-quality.json', quality)
            dm = {k: v for k, v in detail_manifest.items() if k not in {'manifest_sha256', 'database_sha256'}}
            dm.update(build_id=detail_id, database_path=f'{detail_id}/knowledge.sqlite3', counts={**detail_manifest['counts'], **dc},
                      table_hashes=hashes, rag_baseline=baseline, quality_report_path=f'{detail_id}/reports/data-quality.json',
                      quality_report_sha256=file_hash(dd / 'reports/data-quality.json'),
                      options={**dm['options'], 'base_build_id': rag_id, 'entry_content': seed})
            dm = finalize(dd / 'knowledge.sqlite3', dm, 2)
            dump(dd / 'build-manifest.json', DetailSQLiteBuildManifest.model_validate(dm).model_dump(mode='json', exclude_none=True))
            activate_detail_build(stage / 'detail', detail_id)
            with ReadOnlyRepository.open_current(stage / 'rag'), DetailReadOnlyRepository.open_current(stage / 'detail'):
                pass
            report = {'status': 'passed', 'rag_build': rag_id, 'detail_build': detail_id, 'new_projected_chunks': len(chunks),
                      'faction_characters': len(config['characters']), 'faction_memberships': len(faction_values),
                      'identity_groups': len(identity_report['groups']), 'maps': map_report,
                      'input_immutable': True, 'activated_in_production': False}
            dump(stage / 'report.json', report); dump(stage / 'identity-report.json', identity_report)
            os.replace(stage, args.output); return report
        except BaseException:
            # Preserve staging evidence for inspection; selected inputs are untouched.
            raise


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ('rag-root', 'detail-root', 'output', 'factions'):
        parser.add_argument('--' + name, type=Path, required=True)
    parser.add_argument('--markers', type=Path)
    parser.add_argument('--map-images', type=Path)
    print(json.dumps(build(parser.parse_args())))


if __name__ == '__main__':
    main()
