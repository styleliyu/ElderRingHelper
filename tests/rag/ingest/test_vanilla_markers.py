import pytest

from elden_rag.ingest.vanilla_markers import verify_vanilla_markers


def marker(**fields):
    return {'row_id': 1, 'lot_type': 1, 'lot_id': 100,
            'fields': {'areaNo': 32, 'gridXNo': 7, 'gridZNo': 0, 'posX': 1, 'posY': 2, 'posZ': 3, **fields}}


def test_requires_original_lot_map_and_all_three_coordinates():
    original = {'map_id': 'm32_07_00_00', 'part': 'object', 'lot': 100, 'position': {'x': 1, 'y': 2, 'z': 3}}
    accepted, _ = verify_vanilla_markers([marker()], [original])
    assert accepted[0]['original'] == original
    assert verify_vanilla_markers([marker(posY=5)], [original])[0] == []
    assert verify_vanilla_markers([marker(gridXNo=8)], [original])[0] == []
    assert verify_vanilla_markers([marker()], [{**original, 'lot': 101}])[0] == []


def test_excludes_dlc_and_ambiguous_objects_even_at_matching_coordinates():
    original = {'map_id': 'm32_07_00_00', 'part': 'a', 'lot': 100, 'position': {'x': 1, 'y': 2, 'z': 3}}
    assert verify_vanilla_markers([marker(areaNo=61)], [{**original, 'map_id': 'm61_07_00_00'}])[0] == []
    accepted, report = verify_vanilla_markers([marker()], [original, {**original, 'part': 'b'}])
    assert accepted == [] and report['rejected']['ambiguous_original_instance'] == 1


@pytest.mark.parametrize("key", ["map_id", "area", "grid_x", "grid_z", "map_layer", "floor"])
def test_only_verified_xyz_may_be_forwarded_as_original_position(key):
    original = {"map_id": "m32_07_00_00", "part": "a", "lot": 100, "position": {"x": 1, "y": 2, "z": 3}}
    unexpected = dict(original, position={**original["position"], key: "unverified"})
    for group in ([unexpected], [original, unexpected], [unexpected, original]):
        accepted, report = verify_vanilla_markers([marker()], group)
        assert not accepted and report["rejected"] == {"unexpected_position_fields": 1}
    assert verify_vanilla_markers([marker()], [original])[0][0]["original"] == original
