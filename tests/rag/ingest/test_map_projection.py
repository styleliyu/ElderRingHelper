from itertools import permutations

import pytest

from elden_rag.ingest.map_projection import project_landmark


def anchor(gz=39, z=0):
    return dict(srcAreaNo=32, srcGridXNo=7, srcGridZNo=0, isBasePoint=1,
                srcPosX=0, srcPosY=0, srcPosZ=0, dstAreaNo=60,
                dstGridXNo=46, dstGridZNo=gz, dstPosX=0, dstPosY=0, dstPosZ=z)


def test_equivalent_anchors_preserve_landmark_and_layer():
    result = project_landmark(32, 7, 0, dict(x=62.05, y=150.63, z=48.65), [anchor(), anchor(40, -256)])
    assert result["pixel_x"] == pytest.approx(4798.05)
    assert result["pixel_y"] == pytest.approx(6479.35)
    assert result["area"] == 60
    assert project_landmark(61, 48, 41, dict(x=0, y=0, z=0), [])["area"] == 61


def test_ambiguous_or_missing_anchors_do_not_guess():
    xyz = dict(x=0, y=0, z=0)
    assert project_landmark(32, 7, 0, xyz, []) is None
    assert project_landmark(32, 7, 0, xyz, [anchor(), anchor(40, 0)]) is None
    with pytest.raises(ValueError, match="non-finite"):
        project_landmark(60, 40, 40, dict(x=float("nan"), y=0, z=0), [])


@pytest.mark.parametrize("axis", "XYZ")
def test_all_anchor_pairs_must_agree_including_height(axis):
    values = [dict(anchor(), **{"dstPos" + axis: n}) for n in (0, -0.08, 0.08)]
    for rows in permutations(values):
        assert project_landmark(32, 7, 0, dict(x=0, y=0, z=0), rows) is None


@pytest.mark.parametrize("invalid", [
    {"srcPosX": float("nan")}, {"dstPosY": float("nan")}, {"srcPosZ": float("nan")},
    {"srcPosY": -1e308, "dstPosY": 1e308}, {"isBasePoint": 2},
])
def test_invalid_anchor_cannot_be_hidden_by_a_valid_first_row(invalid):
    for rows in permutations([anchor(), dict(anchor(), **invalid)]):
        with pytest.raises(ValueError):
            project_landmark(32, 7, 0, dict(x=0, y=0, z=0), rows)


def test_anchors_straddling_the_canvas_boundary_cannot_select_a_pixel_by_order():
    inside = dict(anchor(), dstGridXNo=28, dstPosX=-127.98)
    for rows in permutations([inside, dict(inside, dstPosX=-128.02)]):
        assert project_landmark(32, 7, 0, dict(x=0, y=0, z=0), rows) is None


def test_direct_position_cannot_supply_a_different_tile_layer_or_floor():
    xyz = dict(x=1, y=2, z=3)
    extra = dict(xyz, area=61, grid_x=1, grid_z=1, map_id="m61_01_01_00", map_layer="other", floor="absent")
    assert project_landmark(60, 46, 39, extra, []) == project_landmark(60, 46, 39, xyz, [])
