"""Reviewed phase references backed by original instructions and exact instances.

This supplements, never weakens, the generic shared-healthbar rejection. Values
remain base references: an event's active effects are not simulated here.
"""
from __future__ import annotations

import base64
import hashlib
import json
import struct

from elden_rag.domain.detail_mechanics import MechanicalRecord, ENEMY_PROJECTION_VERSION
from elden_rag.ingest.enemies import project_enemy


def reviewed_phase_records(reviews, instructions, instances, npc_rows, *, npc_hash, asset_hashes):
    indexed = {(r['map_id'], r['event_id'], r['instruction_index']): r for r in instructions}
    native = {}
    for row in instances:
        native.setdefault((row['map_id'], row['entity_id']), []).append(row)
    result = []
    for review in reviews:
        refs = []
        def instruction(index, event_id=None):
            row = indexed[(review['map_id'], event_id or review['event_id'], index)]
            if row['asset_sha256'] != asset_hashes.get(row['asset_path']) or row.get('parameters'):
                raise ValueError('phase instruction is not the pinned non-parameterized original')
            refs.append({'source_id': 'local_original_game', 'table': 'EMEVD',
                'record_id': f"{row['map_id']}:{row['event_id']}:{index}", 'revision': 'sha256:' + row['asset_sha256'],
                'game_version': '1.17.1', 'captured_at': '2026-10-12'})
            return row, base64.b64decode(row['arguments'], validate=True)
        bar, data = instruction(review['bar_index'])
        if (bar['bank'], bar['instruction_id']) != (2003, 11) or len(data) != 16:
            raise ValueError('expected a boss healthbar instruction')
        enabled, health_owner, slot, name_id = struct.unpack('<IIII', data)
        if enabled != 1 or health_owner != review['health_owner'] or str(name_id) != review['entity_id'].split(':')[-1]:
            raise ValueError('phase name/healthbar mismatch')
        for proof in review.get('proof', []):
            row, data = instruction(proof['index'], proof.get('event_id'))
            expected = struct.pack('<' + 'I' * len(proof['arguments']), *proof['arguments'])
            if (row['bank'], row['instruction_id']) != (proof['bank'], proof['id']) or data != expected:
                raise ValueError('phase enable/redirect proof mismatch')
        params = []
        for entity_id in (review['body'], review['health_owner']):
            matches = native.get((review['map_id'], entity_id), [])
            if len(matches) != 1:
                raise ValueError('phase instance is ambiguous or absent')
            row = matches[0]
            if row['asset_sha256'] != asset_hashes.get(row['asset_path']):
                raise ValueError('phase instance is not the pinned original')
            param_id = str(row['npc_param_id'])
            params.append(param_id)
            refs.extend([{'source_id': 'local_original_game', 'table': 'MSB',
                'record_id': f"{row['map_id']}:{entity_id}:{row['part']}", 'revision': 'sha256:' + row['asset_sha256'],
                'game_version': '1.17.1', 'captured_at': '2026-10-12'},
                {'source_id': 'local_regulation', 'table': 'NpcParam', 'record_id': param_id,
                 'revision': 'sha256:' + npc_hash, 'game_version': '1.17.1', 'captured_at': '2026-10-12'}])
        if review['body'] != review['health_owner'] and not any(
            p['bank'] == 2004 and p['id'] == 33 and p['arguments'] == [review['body'], review['health_owner']]
            for p in review.get('proof', [])
        ):
            raise ValueError('different health owner requires explicit damage redirection')
        for ref in refs:
            ref['extractor_version'] = 'p10-local-source-extractor' if ref['table'] != 'NpcParam' else 'WitchyBND 3.0.1.0 / bundled Paramdex'
        refs = list({json.dumps(r, sort_keys=True): r for r in refs}.values())
        stat = project_enemy(npc_rows[params[0]], {'regions': [review['map_id']]}, refs,
                             variant_id='phase:' + review['entity_id'], phase=review['phase'])
        # The visible health pool belongs to the redirect target; other base
        # defenses belong to the active body. Do not display the inactive body's HP.
        stat['hp'] = float(npc_rows[params[1]]['hp'])
        stat['hp_shared'] = review.get('shared_hp', False)
        if stat['hp_shared']:
            stat['limitations'].append('shared_health_pool_base_not_phase_remaining_hp')
        payload = {'entity_id': review['entity_id'], 'detail_kind': 'boss', 'game_version': '1.17.1', 'context': 'pve',
                   'computed': {'formula_version': ENEMY_PROJECTION_VERSION, 'inputs': {'cycle': None, 'multiplayer': None},
                                'enemy': {'schema_version': ENEMY_PROJECTION_VERSION, 'rows': [stat]}},
                   'source_refs': refs, 'visibility': 'local_only'}
        key = hashlib.sha256(json.dumps(payload, sort_keys=True, ensure_ascii=False).encode()).hexdigest()[:32]
        result.append(MechanicalRecord(record_id='detail:' + key, **payload))
    return result
