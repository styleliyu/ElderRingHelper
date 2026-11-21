"""Project verified Mod healthbar names onto an existing immutable RAG/detail pair."""
from __future__ import annotations

import argparse
from collections import defaultdict
from contextlib import closing
import hashlib
import json
from pathlib import Path
import sqlite3
from zipfile import ZipFile

from build_content_candidate import dump, file_hash, finalize, load, prepare_database, tables
from elden_rag.ingest.content_projection import digest
from elden_rag.ingest.convergence_sources import local_boss_healthbars
from elden_rag.storage import DetailReadOnlyRepository, ReadOnlyRepository
from elden_rag.storage.detail_builder import DetailSQLiteBuildManifest, activate_detail_build
from elden_rag.storage.sqlite_builder import SQLiteBuildManifest


def verified_sources(archive: Path, expected_npc: str, names: set[str], version: str) -> dict:
    refs = defaultdict(dict)
    with ZipFile(archive) as source:
        members = set(source.namelist())
        npc_files = [name for name in members if name.endswith('/decoded/regulation-bin/NpcParam.param.xml')]
        if len(npc_files) != 1 or hashlib.sha256(source.read(npc_files[0])).hexdigest() != expected_npc:
            raise ValueError('Mod archive does not match the selected NPC parameter snapshot')
        for member in sorted(members):
            if '/decoded-assets/event/m' not in member or not member.endswith('.emevd.dcx.json'):
                continue
            map_member = member.replace('/event/', '/map/MapStudio/').replace('.emevd.dcx.json', '.msb.dcx.json')
            if map_member not in members:
                continue
            events = source.read(member)
            map_data = source.read(map_member)
            enemies = json.loads(map_data)['data']['Parts'].get('Enemies', ())
            indices = {e['EntityID']: i for i,e in enumerate(enemies) if type(e.get('EntityID')) is int and e['EntityID'] > 0}
            for name, call, target, command, actor in local_boss_healthbars(json.loads(events)['data']['Events'], set(indices)):
                if name not in names:
                    continue
                for filename, content, locator in ((member, events, f'event:0:instruction:{call}'),
                    (member, events, f'event:{target}:instruction:{command}'), (map_member, map_data, f'enemy:{indices[actor]}')):
                    relative = filename.split('/decoded-assets/', 1)[1]
                    key = f'{relative}:{locator}'
                    refs[f'er:npc:{name}'][key] = {'source_id': f'convergence:asset:{key}', 'kind': 'fact',
                        'path': f'local://convergence/decoded-assets/{relative}#{locator}',
                        'revision': 'sha256:' + hashlib.sha256(content).hexdigest(), 'game_version': version,
                        'license': '专有游戏与 Mod 地图和事件', 'usage_restrictions': 'local-full'}
    return {eid: list(rows.values()) for eid,rows in refs.items()}


def update_entities(path: Path, refs: dict) -> None:
    with closing(sqlite3.connect(path)) as db:
        for entity_id, sources in refs.items():
            row = db.execute('SELECT entity_type, source_refs_json FROM entities WHERE entity_id=?', (entity_id,)).fetchone()
            if not row or row[0] != 'npc':
                raise ValueError(f'NPC candidate differs from selected baseline: {entity_id}')
            merged = [*json.loads(row[1]), *sources]
            db.execute("UPDATE entities SET entity_type='boss', subcategory='boss', source_refs_json=? WHERE entity_id=?",
                       (json.dumps(merged, ensure_ascii=False), entity_id))
        db.commit()


def build(baseline: Path, archive: Path, output: Path) -> None:
    if output.exists():
        raise FileExistsError('choose a new Mod candidate output directory')
    snapshot = load(baseline / 'source-manifest.json')
    if snapshot['dataset_id'] != 'convergence':
        raise ValueError('candidate requires a Convergence source snapshot')
    npc = next(row['sha256'] for row in snapshot['tables'] if row['name'] == 'NpcParam')
    with ReadOnlyRepository.open_current(baseline/'rag') as rag, DetailReadOnlyRepository.open_current(baseline/'detail') as detail:
        names = {row['entity_id'].removeprefix('er:npc:') for row in rag.iter_entities()
                 if row['entity_type'] == 'npc' and row['entity_id'].startswith('er:npc:')}
        refs = verified_sources(archive, npc, names, f"convergence-{snapshot['package_version']}")
        if not refs:
            raise ValueError('no newly verified Mod boss records')
        seed = {'rag': rag.manifest['database_sha256'], 'detail': detail.manifest['database_sha256'],
                'npc_parameter': npc, 'healthbar_sources': digest(refs), 'builder': file_hash(Path(__file__))}
        rag_id = 'p1-' + digest(seed)[:16]
        detail_id = 'p5-' + digest({**seed, 'kind': 'detail'})[:16]
        manifests = []
        for kind, repository, build_id, manifest_type in (('rag', rag, rag_id, SQLiteBuildManifest),
                                                         ('detail', detail, detail_id, DetailSQLiteBuildManifest)):
            directory = output/kind/build_id
            directory.mkdir(parents=True)
            database = directory/'knowledge.sqlite3'
            counts = prepare_database(repository.database_path, database, build_id)
            update_entities(database, refs)
            previous = load(repository.database_path.parent/'build-manifest.json')
            manifest = {k: v for k,v in previous.items() if k not in ('manifest_sha256','database_sha256')}
            manifest.update(build_id=build_id, database_path=f'{build_id}/knowledge.sqlite3', counts={**manifest['counts'], **counts},
                            options={**manifest['options'], 'verified_boss_classification': seed})
            if kind == 'detail':
                retrieval = manifests[0]
                manifest['rag_baseline'] = {**manifest['rag_baseline'], 'build_id': rag_id,
                    'database_sha256': retrieval['database_sha256'], 'manifest_sha256': retrieval['manifest_sha256'],
                    'build_manifest_sha256': file_hash(output/'rag'/rag_id/'build-manifest.json')}
                with closing(sqlite3.connect(database)) as db:
                    hashes = {table: digest(sorted(db.execute(f'SELECT * FROM "{table}"').fetchall(), key=str)) for table in tables(db)}
                quality = load(repository.database_path.parent/'reports/data-quality.json')
                quality.update(build_id=build_id, counts=manifest['counts'], table_hashes=hashes, rag_baseline=manifest['rag_baseline'])
                path = directory/'reports/data-quality.json'
                dump(path, quality)
                manifest.update(table_hashes=hashes, quality_report_path=f'{build_id}/reports/data-quality.json',
                                quality_report_sha256=file_hash(path))
            manifest = finalize(database, manifest, 1 if kind == 'rag' else 2)
            dump(directory/'build-manifest.json', manifest_type.model_validate(manifest).model_dump(mode='json', exclude_none=kind=='detail'))
            manifests.append(manifest)
        dump(output/'rag/current-manifest.json', {'schema_version': 1, 'active_build_id': rag_id,
            'build_manifest_path': f'{rag_id}/build-manifest.json', **{k: manifests[0][k] for k in ('database_path','database_sha256','manifest_sha256')}})
        activate_detail_build(output/'detail', detail_id)
        with ReadOnlyRepository.open_current(output/'rag'), DetailReadOnlyRepository.open_current(output/'detail'):
            pass
        report = {'rag_build_id': rag_id, 'detail_build_id': detail_id, 'new_bosses': len(refs), 'input_datasets_preserved': True}
        dump(output/'report.json', {**report, 'sources': refs})
        print(json.dumps(report), flush=True)


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ('baseline', 'archive', 'output'):
        parser.add_argument('--' + name, type=Path, required=True)
    args = parser.parse_args()
    build(args.baseline.resolve(), args.archive.resolve(), args.output.resolve())
