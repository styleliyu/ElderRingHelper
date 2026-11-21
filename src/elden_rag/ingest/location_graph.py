"""Source-bound dungeon membership; never infer containment from proximity."""
from __future__ import annotations

from collections import defaultdict
from copy import deepcopy
import json
import re

from elden_rag.domain.entry_detail import GeographySection
from elden_rag.ingest.player_acquisition import ITEM_LOT_TYPES, event_lot_groups


def scripted_boss_awards(*, maps, reward_lots, defeat_entities, lots, awards, healthbars):
    """Locate shared award handlers using a pinned map mapping and local assets."""
    common_awards = defaultdict(set)
    for row in awards:
        if row['map_id'] == 'common' and row.get('asset_sha256'):
            common_awards[int(row['lot'])].add(row['asset_sha256'])
    boss_maps = defaultdict(set)
    for row in healthbars:
        if row.get('asset_sha256') and type(row.get('entity_id')) is int:
            boss_maps[row['entity_id']].add(row['map_id'])

    groups = event_lot_groups(lots, set(reward_lots.values()))
    result = []
    for flag, first_lot in sorted(reward_lots.items()):
        root = lots.get(str(first_lot))
        common_sources = common_awards.get(first_lot, set())
        matched_maps = boss_maps.get(defeat_entities.get(flag), set())
        if not root or root.get('getItemFlagId') != str(flag) or len(common_sources) != 1 or len(matched_maps) != 1:
            continue
        map_id = next(iter(matched_maps))
        if not maps.get(flag) or not map_id.startswith(maps[flag] + '_'):
            continue
        for lot_id in groups.get(first_lot, ()):
            result.append({'map_id': map_id, 'lot': lot_id, 'asset_sha256': next(iter(common_sources)),
                           'reward_flag': flag, 'boss_entity_id': defeat_entities[flag]})
    return result


def complete_location_graph(entities, enrichments, acquisitions, *, warps, graces,
                            treasures, awards, lots, enemy_records, npc_instances=()):
    entities = {e['entity_id']: e for e in entities}
    groups = defaultdict(list)
    for e in entities.values():
        groups[e.get('identity_id') or e['entity_id']].append(e)
    canonical = {}
    for members in groups.values():
        primary = min(members, key=lambda e: (not e.get('identity_primary'), len(e['entity_id']), e['entity_id']))
        for e in members:
            canonical[e['entity_id']] = primary['entity_id']
    names = defaultdict(set)
    for e in entities.values():
        if e['entity_type'] == 'location':
            for name in (e.get('name_en'), e.get('name_zh')):
                if name:
                    names[name.casefold()].add(canonical[e['entity_id']])
    sections = {r['entity_id']: json.loads(r['section_json']) for r in enrichments if r['kind'] == 'geography'}
    original_edges = sum(len(s['data']['links']) for s in sections.values())
    # Identity aliases may carry different acquisition positions/images. Union
    # them before forwarding any URL; choosing one page must not discard data.
    for members in groups.values():
        available = [sections[e['entity_id']] for e in members if e['entity_id'] in sections]
        if not available:
            continue
        primary = canonical[members[0]['entity_id']]
        merged = deepcopy(sections.get(primary, available[0]))
        for other in available:
            for key in ('links', 'positions', 'map_images'):
                target = merged['data'].setdefault(key, [])
                for value in other['data'].get(key, []):
                    if value not in target:
                        target.append(deepcopy(value))
            for ref in other.get('source_refs', []):
                if ref not in merged['source_refs']:
                    merged['source_refs'].append(ref)
            image = other['data'].get('map_image')
            if image and image != merged['data'].get('map_image') and image not in merged['data']['map_images']:
                merged['data']['map_images'].append(deepcopy(image))
        sections[primary] = merged
    evidence = []

    def section(eid):
        if eid not in sections:
            sections[eid] = {'kind': 'geography', 'availability': 'partial', 'context': {},
                'source_refs': [], 'data': {'links': [], 'positions': [], 'map_images': [],
                'coverage_note': '已收录有原版记录支持的地点与获取关系。'}}
        return sections[eid]

    def link(left, right, relation, note, basis):
        if left not in entities or right not in entities:
            return
        left, right = canonical[left], canonical[right]
        if left == right:
            return
        s = section(left)
        if not any(x['entity_id'] == right and x['relation'] == relation for x in s['data']['links']):
            s['data']['links'].append({'entity_id': right, 'name': entities[right]['name_zh'] or entities[right]['name_en'],
                                     'relation': relation, 'note': note})
        ref = {'source_id': 'local_original_game_geography', 'kind': 'fact', 'game_version': '1.17.1',
               'license': '游戏专有内容', 'usage_restrictions': '仅限本地使用'}
        if ref not in s['source_refs']:
            s['source_refs'].append(ref)
        evidence.append({'from': left, 'to': right, 'relation': relation, **basis})

    grace_maps = defaultdict(set)
    for g in graces:
        if g['map_id'].endswith('_00'):
            grace_maps[str(g['entity_id'])].add(g['map_id'])
    map_places = defaultdict(set)
    place_regions = {}
    # Only independent dungeon maps: overworld/legacy maps contain many places.
    for row in warps.values():
        eid = 'er:place:' + row['textId1']
        if eid not in entities:
            continue
        eid = canonical[eid]
        for map_id in grace_maps[row['bonfireEntityId']]:
            if int(map_id[1:3]) not in (30, 31, 32, 34):
                continue
            english = entities[eid].get('name_en') or ''
            if re.search(r'\b(entrance|depths|rear)\b', english, re.I):
                continue
            if not re.search(r'\b(cave|catacombs|tunnels?|grave|gaol|precipice|tomb|grotto|hideaway)\b|^Hidden Path to the Haligtree$', english, re.I):
                continue
            map_places[map_id].add(eid)
        match = re.match(r'\[([^\]]+)\]', row.get('paramdexName', ''))
        if match and len(names[match[1].casefold()]) == 1:
            parent = next(iter(names[match[1].casefold()]))
            if parent != eid:
                place_regions[eid] = parent
                basis = {'table': 'BonfireWarpParam', 'row': row['id']}
                link(eid, parent, 'region', None, basis)
                link(parent, eid, 'contains', None, basis)
    dungeon_maps = {m: next(iter(ids)) for m, ids in map_places.items() if len(ids) == 1}
    for row in warps.values():
        eid = 'er:place:' + row['textId1']
        if eid not in entities:
            continue
        for map_id in grace_maps[row['bonfireEntityId']]:
            place = dungeon_maps.get(map_id)
            if place and canonical[eid] != place:
                basis = {'map_id': map_id, 'table': 'BonfireWarpParam', 'row': row['id']}
                link(place, eid, 'contains', None, basis)
                link(eid, place, 'region', None, basis)
    lot_places = defaultdict(set)
    lot_maps = defaultdict(set)
    for row in [*treasures, *awards]:
        lot_maps[str(row['lot'])].add(row['map_id'])
    item_places = set()
    for rows, method in ((treasures, '宝箱/场景宝物'), (awards, '场景事件奖励')):
        for row in rows:
            place = dungeon_maps.get(row['map_id'])
            lot = lots.get(str(row['lot']))
            if place is None or lot is None:
                continue
            # Script awards retain their unknown conditions; do not label all as boss drops.
            note = ('宝箱；' if row.get('in_chest') else '场景宝物；') if rows is treasures else '场景事件奖励；'
            note += '触发条件参见获取方式'
            for slot in range(1, 9):
                key = f'{slot:02}'
                category = ITEM_LOT_TYPES.get(int(lot['lotItemCategory' + key]))
                eid = f"er:{category}:{lot['lotItemId' + key]}"
                if eid not in entities or int(lot['lotItemBasePoint' + key]) <= 0:
                    continue
                basis = {'map_id': row['map_id'], 'lot': row['lot'], 'asset_sha256': row['asset_sha256'],
                         'event_id': row.get('event_id'), 'part': row.get('part')}
                if 'boss_entity_id' in row:
                    basis.update(boss_entity_id=row['boss_entity_id'], reward_flag=row['reward_flag'])
                link(eid, place, 'location', note, basis)
                link(place, eid, 'item', note, basis)
                lot_places[(str(row['lot']), eid)].add(place)
                item_places.add((canonical[eid], place))
    changed_acquisitions = []
    for raw in acquisitions:
        row = dict(raw)
        places = lot_places.get((str(row['local_param_row_id']), row['entity_id']), set())
        # A shared item lot does not locate a particular occurrence. Enrich only
        # an unambiguous lot/item pair and never replace an existing description.
        source_maps = lot_maps.get(str(row['local_param_row_id']), set())
        uniquely_located = source_maps and all(dungeon_maps.get(m) in places for m in source_maps)
        if len(places) == 1 and uniquely_located and row['acquisition_type'] in ('pickup', 'chest', 'boss_reward', 'quest_reward'):
            place = next(iter(places))
            if not row.get('location'):
                row['location'] = entities[place]['name_zh'] or entities[place]['name_en']
            if not row.get('region') and place in place_regions:
                row['region'] = entities[place_regions[place]]['name_en']
        if row != raw:
            changed_acquisitions.append(row)
    # Verified source instances supply enemy -> dungeon links; one enemy can
    # inhabit several dungeons. No boss-name or nearest-grace guessing.
    instances_by_param = defaultdict(list)
    for instance in npc_instances:
        if instance['map_id'] in dungeon_maps:
            instances_by_param[str(instance['npc_param_id'])].append(instance)
    for row in enemy_records:
        for ref in json.loads(row['source_refs_json']):
            if ref.get('table') == 'NpcParam':
                for instance in instances_by_param[ref['record_id']]:
                    place = dungeon_maps[instance['map_id']]
                    basis = {'map_id': instance['map_id'], 'part': instance['part'],
                             'npc_param_id': instance['npc_param_id'], 'asset_sha256': instance['asset_sha256'],
                             'parameter_revision': ref.get('revision')}
                    link(row['entity_id'], place, 'location', '出现场所', basis)
                    link(place, row['entity_id'], 'enemy', None, basis)
            if ref.get('table') != 'MSB':
                continue
            map_id = ref['record_id'].split(':', 1)[0]
            if map_id in dungeon_maps:
                place = dungeon_maps[map_id]
                link(row['entity_id'], place, 'location', '出现场所', {'record_id': ref['record_id'], 'revision': ref.get('revision')})
                link(place, row['entity_id'], 'enemy', None, {'record_id': ref['record_id'], 'revision': ref.get('revision')})
    # All existing alias URLs expose the same reviewed identity's geography.
    for eid in entities:
        primary = canonical[eid]
        if primary in sections and eid != primary:
            sections[eid] = deepcopy(sections[primary])
    output = [r for r in enrichments if r['kind'] != 'geography']
    for eid, value in sorted(sections.items()):
        value['data']['links'] = sorted(value['data']['links'], key=lambda x: (x['relation'], x['entity_id'], x.get('note') or ''))
        output.append({'entity_id': eid, 'kind': 'geography', 'section_json': GeographySection.model_validate(value).model_dump_json()})
    return output, changed_acquisitions, {'dungeon_maps': dungeon_maps, 'item_place_pairs': len(item_places),
        'new_edges_including_aliases': sum(len(s['data']['links']) for s in sections.values()) - original_edges,
        'acquisitions_enriched': len(changed_acquisitions), 'evidence': evidence}
