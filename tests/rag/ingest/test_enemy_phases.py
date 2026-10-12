import base64
import struct
import pytest

from elden_rag.ingest.enemy_phases import reviewed_phase_records


def fixture():
    def instruction(index, bank, code, *args):
        return dict(map_id='m11_05_00_00', event_id=1, instruction_index=index, bank=bank, instruction_id=code,
                    arguments=base64.b64encode(struct.pack('<'+'I'*len(args), *args)).decode(),
                    parameters=[], asset_path='/event/test', asset_sha256='a'*64)
    review = dict(entity_id='er:npc:90', map_id='m11_05_00_00', event_id=1, bar_index=2,
                  body=100, health_owner=101, phase='first_elden_lord_phase_1', shared_hp=True,
                  proof=[dict(index=1, bank=2004, id=33, arguments=[100, 101])])
    instructions = [instruction(1, 2004, 33, 100, 101), instruction(2, 2003, 11, 1, 101, 0, 90)]
    instances = [dict(map_id='m11_05_00_00', entity_id=i, npc_param_id=p, part='c'+str(i),
                      asset_path='/map/test', asset_sha256='b'*64) for i, p in [(100, 20), (101, 21)]]
    npc = {'20': {'hp': 100, 'superArmorDurability': 80, 'neutralDamageCutRate': .8},
           '21': {'hp': 200, 'superArmorDurability': 120, 'neutralDamageCutRate': .6}}
    return [review], instructions, instances, npc


def build(args):
    return reviewed_phase_records(*args, npc_hash='c'*64, asset_hashes={'/event/test':'a'*64, '/map/test':'b'*64})


def test_shared_hp_uses_health_owner_but_defenses_use_active_phase():
    record = build(fixture())[0]
    stat = record.computed['enemy']['rows'][0]
    assert stat['hp'] == 200 and stat['hp_shared']
    assert stat['stance'] == 80 and stat['damage_negation']['physical'] == 20
    assert stat['cycle'] is None and 'dynamic_effects_unverified' in stat['limitations']


@pytest.mark.parametrize('damage', ['missing_redirect', 'different_name', 'changed_source', 'ambiguous_instance'])
def test_phase_review_rejects_missing_or_conflicting_original_evidence(damage):
    args = fixture()
    if damage == 'missing_redirect': args[0][0]['proof'] = []
    if damage == 'different_name': args[0][0]['entity_id'] = 'er:npc:91'
    if damage == 'changed_source': args[1][0]['asset_sha256'] = 'd'*64
    if damage == 'ambiguous_instance': args[2].append(args[2][0])
    with pytest.raises(ValueError): build(args)
