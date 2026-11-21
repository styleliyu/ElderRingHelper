import json

from elden_rag.ingest.location_graph import complete_location_graph, scripted_boss_awards


def test_shared_boss_award_requires_a_confirmed_map_and_preserves_same_flag_rows():
    kwargs = dict(maps={5:'m31_00'}, reward_lots={5:10}, defeat_entities={5:90},
                  lots={'10':{'getItemFlagId':'5'}, '11':{'getItemFlagId':'5'}, '12':{'getItemFlagId':'6'}},
                  awards=[{'map_id':'common','lot':10,'asset_sha256':'source'}])
    healthbar = {'map_id':'m31_00_00_00','entity_id':90,'asset_sha256':'map'}
    assert [x['lot'] for x in scripted_boss_awards(**kwargs, healthbars=[healthbar])] == ['10','11']
    assert not scripted_boss_awards(**kwargs, healthbars=[{**healthbar,'map_id':'m31_01_00_00'}])


def build(extra_treasure=None):
    entities = [dict(entity_id='er:place:1',entity_type='location',name_en='Test Cave',name_zh='洞窟'),
                dict(entity_id='er:place:2',entity_type='location',name_en='Test Region',name_zh='区域'),
                dict(entity_id='er:goods:3',entity_type='item',name_en='Item',name_zh='道具')]
    row = dict(map_id='m31_00_00_00',lot=10,asset_sha256='a'*64,part='treasure',in_chest=1)
    lot = {f'lotItem{field}{slot:02}':str(value) for slot in range(1,9)
           for field,value in [('Category',1),('Id',3),('BasePoint',1 if slot==1 else 0)]}
    acquisitions = [dict(acquisition_id='a',entity_id='er:goods:3',local_param_row_id='10',location=None,region=None,acquisition_type='chest')]
    return complete_location_graph(entities, [], acquisitions,
        warps={'1':dict(id='1',textId1='1',bonfireEntityId='50',paramdexName='[Test Region] Test Cave')},
        graces=[dict(entity_id=50,map_id='m31_00_00_00')], treasures=[row]+([extra_treasure] if extra_treasure else []),
        awards=[], lots={'10':lot}, enemy_records=[])


def test_dungeon_links_are_bidirectional_and_region_is_not_inferred_by_distance():
    sections, changes, report = build()
    sections = {r['entity_id']:json.loads(r['section_json'])['data']['links'] for r in sections}
    assert any(r['relation']=='item' and r['entity_id']=='er:goods:3' for r in sections['er:place:1'])
    assert any(r['relation']=='location' and r['entity_id']=='er:place:1' for r in sections['er:goods:3'])
    assert changes[0]['location']=='洞窟' and changes[0]['region']=='Test Region'
    assert report['item_place_pairs']==1


def test_shared_lot_outside_dungeon_does_not_rewrite_acquisition():
    _, changes, _ = build(dict(map_id='m60_01_01_00',lot=10,asset_sha256='b'*64,part='outside'))
    assert not changes


def test_alias_forwarding_preserves_distinct_original_coordinates():
    entities = [dict(entity_id='er:goods:'+str(i), entity_type='item', name_en='Item', name_zh='物品',
                     identity_id='er:identity:item',identity_primary=i==1) for i in (1,2)]
    enrichments = []
    for i in (1,2):
        section = dict(kind='geography',availability='partial',context={},source_refs=[dict(source_id='original',kind='fact')],
                       data=dict(links=[],positions=[dict(label='位置',map_id='m60_01_01_00',x=i,y=0,z=0,
                                                          role='pickup',note='原版坐标')],coverage_note='部分'))
        enrichments.append(dict(entity_id='er:goods:'+str(i),kind='geography',section_json=json.dumps(section)))
    out, _, _ = complete_location_graph(entities,enrichments,[],warps={},graces=[],treasures=[],awards=[],lots={},enemy_records=[])
    assert all({p['x'] for p in json.loads(row['section_json'])['data']['positions']}=={1,2} for row in out)
