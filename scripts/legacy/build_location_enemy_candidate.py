"""Add reviewed geography/phase records to a new immutable detail candidate."""
from __future__ import annotations

import argparse
import ast
from contextlib import closing
import json
from pathlib import Path
import sqlite3

from build_content_candidate import dump, file_hash, finalize, prepare_database, tables
from elden_rag.ingest.content_projection import digest
from elden_rag.ingest.enemy_phases import reviewed_phase_records
from elden_rag.ingest.location_graph import complete_location_graph, scripted_boss_awards
from elden_rag.ingest.player_acquisition import read_param, verify_snapshot
from elden_rag.storage import DetailReadOnlyRepository
from elden_rag.storage.detail_builder import DetailSQLiteBuilder, DetailSQLiteBuildManifest, activate_detail_build

ROOT = Path(__file__).resolve().parents[1]


def lines(path):
    return [json.loads(line) for line in path.read_text(encoding='utf-8').splitlines() if line.strip()]


def build(detail_root: Path, inspection: Path | None, output: Path):
    detail_root, output = detail_root.resolve(), output.resolve()
    inspection = inspection.resolve() if inspection else None
    if output.exists():
        raise FileExistsError('choose a new candidate root')
    snapshot = ROOT / 'data/sources/p10-acquisition/local-game-v13'
    enemy_snapshot = ROOT / 'data/sources/p10-acquisition/local-game-enemies-v1'
    mapping_snapshot = ROOT / 'data/sources/p10-acquisition/archipelago-b8173e6'
    mapping_relative = 'greenfield/eldenring/tables/boss_reward_lots.py'
    mapping_path = mapping_snapshot / mapping_relative
    params = ROOT / 'data/sources/eldenring-local-params/regulation-bin'
    inputs = [snapshot / (name + '.jsonl') for name in ('grace-instances', 'treasures', 'event-awards', 'npc-instances')]
    inputs += [params / (name + '.param.xml') for name in ('BonfireWarpParam', 'ItemLotParam_map')]
    inputs += [enemy_snapshot / 'boss-healthbars.jsonl', mapping_path]
    if inspection:
        inputs += [inspection / name for name in ('npc-instances.jsonl', 'raw-instructions.jsonl')]
        inputs += [ROOT / 'config/enemy_phase_reviews.json', enemy_snapshot / 'asset-manifest.jsonl', params / 'NpcParam.param.xml']
    # Bind every consumed original placement to its already captured manifest.
    for source in (snapshot, enemy_snapshot):
        manifest = json.loads((source / 'manifest.json').read_text(encoding='utf-8'))
        expected = {r['path']: r['sha256'] for r in manifest['files']}
        for path in inputs:
            if path.parent == source and file_hash(path) != expected[path.name]:
                raise ValueError('original snapshot input changed')
    verify_snapshot(mapping_snapshot, required=(mapping_relative,))
    literals = {}
    for node in ast.parse(mapping_path.read_text(encoding='utf-8')).body:
        if isinstance(node, ast.Assign) and len(node.targets) == 1 and isinstance(node.targets[0], ast.Name):
            key = node.targets[0].id
            if key in {'BOSS_REWARD_TILE', 'BOSS_REWARD_LOT', 'BOSS_REWARD_DEFEAT'}:
                literals[key] = ast.literal_eval(node.value)
    lots = read_param(params / 'ItemLotParam_map.param.xml')
    direct_awards = lines(snapshot / 'event-awards.jsonl')
    scripted = scripted_boss_awards(maps=literals['BOSS_REWARD_TILE'], reward_lots=literals['BOSS_REWARD_LOT'],
        defeat_entities=literals['BOSS_REWARD_DEFEAT'], lots=lots, awards=direct_awards,
        healthbars=lines(enemy_snapshot / 'boss-healthbars.jsonl'))
    phase_records = ()
    if inspection:
        npc = read_param(params / 'NpcParam.param.xml')
        assets = {r['path']: r['sha256'] for r in lines(enemy_snapshot / 'asset-manifest.jsonl')}
        phase_records = reviewed_phase_records(json.loads((ROOT / 'config/enemy_phase_reviews.json').read_text())['reviews'],
            lines(inspection / 'raw-instructions.jsonl'), lines(inspection / 'npc-instances.jsonl'), npc,
            npc_hash=file_hash(params / 'NpcParam.param.xml'), asset_hashes=assets)
    with DetailReadOnlyRepository.open_current(detail_root) as original:
        previous = json.loads((original.database_path.parent / 'build-manifest.json').read_text(encoding='utf-8'))
        if inspection:
            pinned_npc = next(r['sha256'] for r in previous['enemy_input_manifest']['files'] if r['role'] == 'npc')
            if file_hash(params / 'NpcParam.param.xml') != pinned_npc:
                raise ValueError('NPC parameters differ from the selected original regulation snapshot')
        with closing(sqlite3.connect(original.database_path)) as db:
            db.row_factory = sqlite3.Row
            read = lambda table: [dict(r) for r in db.execute('SELECT * FROM ' + table)]
            entities, enrichments, acquisitions, records = (read(t) for t in ('entities', 'entry_enrichments', 'acquisitions', 'detail_records'))
        projected, changes, report = complete_location_graph(entities, enrichments, acquisitions,
            warps=read_param(params / 'BonfireWarpParam.param.xml'), graces=lines(snapshot / 'grace-instances.jsonl'),
            treasures=lines(snapshot / 'treasures.jsonl'), awards=[*direct_awards, *scripted],
            lots=lots, enemy_records=records,
            npc_instances=lines(snapshot / 'npc-instances.jsonl'))
        seed = {'input_database': file_hash(original.database_path), 'sources': {str(p.relative_to(ROOT)): file_hash(p) for p in inputs},
                'implementation': {p: file_hash(ROOT / p) for p in ('scripts/build_location_enemy_candidate.py',
                    'src/elden_rag/ingest/location_graph.py', 'src/elden_rag/ingest/enemy_phases.py')},
                'phase_records': digest([r.model_dump(mode='json') for r in phase_records])}
        build_id = 'p5-' + digest(seed)[:16]
        destination = output / build_id
        destination.mkdir(parents=True)
        database = destination / 'knowledge.sqlite3'
        counts = prepare_database(original.database_path, database, build_id, enrichments=projected)
        with closing(sqlite3.connect(database)) as db:
            for row in changes:
                refs = json.loads(row['source_refs_json'])
                refs.append({'source_id': 'local_original_game', 'kind': 'fact',
                    'path': (snapshot / 'manifest.json').relative_to(ROOT).as_posix(),
                    'revision': 'sha256:' + file_hash(snapshot / 'manifest.json'), 'captured_at': '2026-09-27',
                    'game_version': '1.17.1', 'license': '游戏专有内容', 'usage_restrictions': '原版洞窟物品实例核对；仅限本地使用'})
                db.execute('UPDATE acquisitions SET location=?,region=?,source_refs_json=? WHERE acquisition_id=?',
                           (row['location'], row['region'], json.dumps(refs, ensure_ascii=False), row['acquisition_id']))
            for record in phase_records:
                if db.execute('SELECT 1 FROM detail_records WHERE entity_id=?', (record.entity_id,)).fetchone():
                    raise ValueError('phase supplement must not overwrite existing mechanics')
                values = DetailSQLiteBuilder._detail_record_row(build_id, record)
                db.execute('INSERT INTO detail_records VALUES(' + ','.join('?' for _ in values) + ')', values)
            db.commit()
            counts = {t: db.execute('SELECT count(*) FROM "' + t + '"').fetchone()[0] for t in tables(db)}
            hashes = {t: digest(sorted(db.execute('SELECT * FROM "' + t + '"').fetchall(), key=str)) for t in tables(db)}
        quality = json.loads((original.database_path.parent / 'reports/data-quality.json').read_text(encoding='utf-8'))
        quality.update(build_id=build_id, counts={**previous['counts'], **counts}, table_hashes=hashes)
        dump(destination / 'reports/data-quality.json', quality)
        manifest = {k: v for k, v in previous.items() if k not in ('manifest_sha256', 'database_sha256')}
        manifest.update(build_id=build_id, database_path=f'{build_id}/knowledge.sqlite3', counts=quality['counts'], table_hashes=hashes,
            quality_report_path=f'{build_id}/reports/data-quality.json', quality_report_sha256=file_hash(destination / 'reports/data-quality.json'),
            options={**previous['options'], 'location_enemy_completion': seed})
        enemy_meta = manifest.get('enemy_input_manifest')
        if enemy_meta:
            missing = enemy_meta['missing_reasons']
            for record in phase_records:
                missing.pop(record.entity_id, None)
            enemy_meta.update(mapped=enemy_meta['entities'] - len(missing), missing=len(missing))
        manifest = finalize(database, manifest, 2)
        dump(destination / 'build-manifest.json', DetailSQLiteBuildManifest.model_validate(manifest).model_dump(mode='json', exclude_none=True))
        activate_detail_build(output, build_id)
        with DetailReadOnlyRepository.open_current(output):
            pass
        report.update(build_id=build_id, added_enemy_phases=[r.entity_id for r in phase_records],
                      input_database_unchanged=file_hash(original.database_path) == seed['input_database'],
                      candidate_only=True)
        dump(output / 'report.json', report)
        return {k: v for k, v in report.items() if k not in ('evidence', 'dungeon_maps')}


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ('detail-root', 'output'):
        parser.add_argument('--' + name, type=Path, required=True)
    parser.add_argument('--inspection', type=Path, help='Include reviewed enemy phase data from this inspection directory.')
    args = parser.parse_args()
    print(json.dumps(build(args.detail_root, args.inspection, args.output)))
